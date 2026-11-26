import hashlib
import logging
import os
from datetime import datetime, timedelta
from typing import Optional

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..modelos.categoria import Categoria
from ..modelos.deployment_modelo import CanaryDeployment
from ..modelos.entrenamiento import ModeloIA
from .gestor_versiones import activar_modelo

logger = logging.getLogger(__name__)

UMBRAL_REGRESION_CANARY = float(os.getenv("CANARY_UMBRAL_REGRESION", "0.05"))
UMBRAL_ACCURACY_MINIMA = float(os.getenv("CANARY_ACCURACY_MINIMA", "0.70"))
MIN_MUESTRAS_DECISION = int(os.getenv("CANARY_MIN_MUESTRAS", "30"))
ESTADOS = ("activo", "promovido", "revertido")


class EvaluacionCanary(BaseModel):
    canary_id: int
    estado: str
    accuracy_viejo: Optional[float] = None
    accuracy_nuevo: Optional[float] = None
    muestras_viejo: int = 0
    muestras_nuevo: int = 0
    debe_promover: bool = False
    debe_revertir: bool = False
    razon: str = ""


def _hash_bucket(usuario_id: int, categoria_id: Optional[int]) -> int:
    clave = f"{usuario_id}:{categoria_id if categoria_id is not None else 'global'}"
    h = hashlib.sha256(clave.encode()).hexdigest()
    return int(h[:8], 16) % 100


def _obtener_canary_activo(db: Session, categoria_id: Optional[int]) -> Optional[CanaryDeployment]:
    if categoria_id is not None:
        canary = db.query(CanaryDeployment).filter(
            CanaryDeployment.estado == "activo",
            CanaryDeployment.categoria_id == categoria_id,
        ).order_by(CanaryDeployment.fecha_inicio.desc()).first()
        if canary:
            return canary

    return db.query(CanaryDeployment).filter(
        CanaryDeployment.estado == "activo",
        CanaryDeployment.categoria_id.is_(None),
    ).order_by(CanaryDeployment.fecha_inicio.desc()).first()


def asignar_modelo_a_usuario(
    db: Session,
    usuario_id: int,
    categoria_id: Optional[int],
) -> Optional[int]:
    canary = _obtener_canary_activo(db, categoria_id)
    if not canary:
        return None
    if _hash_bucket(usuario_id, categoria_id) < canary.porcentaje_usuarios:
        return canary.modelo_id
    return None


def _modelo_control_para_categoria(db: Session, canary: CanaryDeployment) -> Optional[ModeloIA]:
    if canary.modelo_control_id:
        return db.query(ModeloIA).filter(ModeloIA.id == canary.modelo_control_id).first()

    if canary.categoria_id:
        cat = db.query(Categoria).filter(Categoria.id == canary.categoria_id).first()
        if cat and cat.modelo_ia_id and cat.modelo_ia_id != canary.modelo_id:
            modelo = db.query(ModeloIA).filter(ModeloIA.id == cat.modelo_ia_id).first()
            if modelo:
                return modelo

    return db.query(ModeloIA).filter(
        ModeloIA.activo == True,
        ModeloIA.id != canary.modelo_id,
    ).order_by(ModeloIA.id.desc()).first()


def _metricas_por_modelo(db: Session, modelo_nombre: str, desde: datetime):
    try:
        sql = text("""
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN sena_detectada = sena_esperada THEN 1 ELSE 0 END) AS aciertos
            FROM registro_reconocimiento
            WHERE modelo = :modelo AND fecha >= :desde
        """)
        row = db.execute(sql, {"modelo": modelo_nombre, "desde": desde}).first()
        if row and row[0] and int(row[0]) > 0:
            return float(row[1] or 0) / float(row[0]), int(row[0])
    except Exception as e:
        logger.debug(f"[CANARY] No se pudo leer registro_reconocimiento: {e}")

    modelo = db.query(ModeloIA).filter(ModeloIA.nombre == modelo_nombre).first()
    if modelo and modelo.accuracy is not None:
        return float(modelo.accuracy), 0
    return None, 0


def iniciar_canary(
    db: Session,
    modelo_nuevo_id: int,
    porcentaje: int = 10,
    horas: int = 24,
    categoria_id: Optional[int] = None,
    creado_por: Optional[int] = None,
    razon: Optional[str] = None,
) -> CanaryDeployment:
    if porcentaje < 1 or porcentaje > 99:
        raise ValueError("porcentaje debe estar entre 1 y 99")
    if horas < 1 or horas > 24 * 30:
        raise ValueError("horas debe estar entre 1 y 720")

    modelo = db.query(ModeloIA).filter(ModeloIA.id == modelo_nuevo_id).first()
    if not modelo:
        raise ValueError(f"Modelo {modelo_nuevo_id} no encontrado")
    if not modelo.ruta_archivo or not os.path.exists(modelo.ruta_archivo):
        raise ValueError(f"El archivo de '{modelo.nombre}' no existe en disco")

    existente = db.query(CanaryDeployment).filter(
        CanaryDeployment.estado == "activo",
        CanaryDeployment.categoria_id == categoria_id,
    ).first()
    if existente:
        raise ValueError(
            f"Ya hay un canary activo (id={existente.id}) para categoria_id={categoria_id}. Reviértelo o promuévelo primero."
        )

    if categoria_id is not None:
        cat = db.query(Categoria).filter(Categoria.id == categoria_id).first()
        if not cat:
            raise ValueError(f"Categoria {categoria_id} no encontrada")

    control = db.query(ModeloIA).filter(
        ModeloIA.activo == True,
        ModeloIA.id != modelo_nuevo_id,
    ).order_by(ModeloIA.id.desc()).first()

    ahora = datetime.utcnow()
    canary = CanaryDeployment(
        modelo_id=modelo_nuevo_id,
        categoria_id=categoria_id,
        modelo_control_id=control.id if control else None,
        porcentaje_usuarios=porcentaje,
        fecha_inicio=ahora,
        fecha_fin_planeada=ahora + timedelta(hours=horas),
        estado="activo",
        creado_por=creado_por,
        razon_promocion=razon,
    )
    db.add(canary)
    db.commit()
    db.refresh(canary)

    logger.info(
        f"[CANARY] Iniciado id={canary.id} modelo={modelo.nombre} "
        f"pct={porcentaje}% control={control.nombre if control else 'None'} horas={horas}"
    )
    return canary


def _promover(db: Session, canary: CanaryDeployment) -> None:
    modelo = db.query(ModeloIA).filter(ModeloIA.id == canary.modelo_id).first()
    if not modelo:
        canary.estado = "revertido"
        canary.fecha_cierre = datetime.utcnow()
        canary.razon_reversion = "Modelo nuevo desaparecio al promover"
        return

    try:
        activar_modelo(
            db,
            nombre_modelo=modelo.nombre,
            accuracy_por_clase={},
            forzar=True,
            razon=(
                f"Canary #{canary.id} promovido: "
                f"nuevo={canary.accuracy_nuevo} viejo={canary.accuracy_viejo} "
                f"n={canary.muestras_nuevo}"
            ),
        )
    except Exception as e:
        logger.error(f"[CANARY] Error promoviendo {canary.id}: {e}", exc_info=True)
        canary.estado = "revertido"
        canary.fecha_cierre = datetime.utcnow()
        canary.razon_reversion = f"Error al promover: {e}"
        return

    canary.estado = "promovido"
    canary.fecha_cierre = datetime.utcnow()
    canary.razon_promocion = f"Accuracy runtime {canary.accuracy_nuevo} sobre {canary.muestras_nuevo} muestras"


def _revertir(db: Session, canary: CanaryDeployment, motivo: str) -> None:
    canary.estado = "revertido"
    canary.fecha_cierre = datetime.utcnow()
    canary.razon_reversion = motivo


def _evaluacion(canary: CanaryDeployment, promover: bool, revertir: bool, razon: str) -> EvaluacionCanary:
    return EvaluacionCanary(
        canary_id=canary.id,
        estado=canary.estado,
        accuracy_viejo=canary.accuracy_viejo,
        accuracy_nuevo=canary.accuracy_nuevo,
        muestras_viejo=canary.muestras_viejo,
        muestras_nuevo=canary.muestras_nuevo,
        debe_promover=promover,
        debe_revertir=revertir,
        razon=razon,
    )


def evaluar_canary(db: Session, canary_id: int) -> EvaluacionCanary:
    canary = db.query(CanaryDeployment).filter(
        CanaryDeployment.id == canary_id
    ).with_for_update().first()

    if canary is None:
        raise ValueError(f"Canary {canary_id} no encontrado")
    if canary.estado != "activo":
        return _evaluacion(canary, False, False, "no_activo")

    modelo_nuevo = db.query(ModeloIA).filter(ModeloIA.id == canary.modelo_id).first()
    if modelo_nuevo is None:
        _revertir(db, canary, "Modelo nuevo eliminado")
        db.commit()
        return _evaluacion(canary, False, True, "modelo_nuevo_no_existe")

    modelo_control = _modelo_control_para_categoria(db, canary)

    acc_nuevo, n_nuevo = _metricas_por_modelo(db, modelo_nuevo.nombre, canary.fecha_inicio)
    acc_viejo, n_viejo = (None, 0)
    if modelo_control:
        acc_viejo, n_viejo = _metricas_por_modelo(db, modelo_control.nombre, canary.fecha_inicio)

    canary.accuracy_nuevo = acc_nuevo
    canary.accuracy_viejo = acc_viejo
    canary.muestras_nuevo = n_nuevo
    canary.muestras_viejo = n_viejo
    db.flush()

    if n_nuevo < MIN_MUESTRAS_DECISION:
        db.commit()
        return _evaluacion(canary, False, False, "muestras_insuficientes")

    debe_revertir = False
    razon = "criterios_ok"

    if acc_nuevo is not None and acc_nuevo < UMBRAL_ACCURACY_MINIMA:
        debe_revertir = True
        razon = f"accuracy_nuevo_{acc_nuevo:.2%}_bajo_minimo"

    if (
        acc_nuevo is not None and acc_viejo is not None
        and acc_nuevo < acc_viejo - UMBRAL_REGRESION_CANARY
    ):
        debe_revertir = True
        razon = f"regresion_{(acc_nuevo - acc_viejo):+.2%}"

    debe_promover = (
        not debe_revertir
        and datetime.utcnow() >= canary.fecha_fin_planeada
    )

    if debe_revertir:
        _revertir(db, canary, razon)
    elif debe_promover:
        _promover(db, canary)

    db.commit()
    return _evaluacion(canary, debe_promover, debe_revertir, razon)


def evaluar_todos_los_canarys() -> int:
    from ..utilidades.base_datos import SessionOwner

    db = SessionOwner()
    evaluados = 0
    try:
        ids = [
            r[0] for r in db.query(CanaryDeployment.id).filter(
                CanaryDeployment.estado == "activo"
            ).all()
        ]
        for cid in ids:
            try:
                evaluar_canary(db, cid)
                evaluados += 1
            except Exception as e:
                logger.error(f"[CANARY] Error evaluando {cid}: {e}", exc_info=True)
                db.rollback()
    finally:
        db.close()

    if evaluados:
        logger.info(f"[CANARY] Evaluados {evaluados} canarys activos")
    return evaluados