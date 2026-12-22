import json
import logging
import os
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.modelos.categoria import Categoria
from app.modelos.dataset import CategoriaDataset
from app.modelos.entrenamiento import ModeloIA
from app.modelos.version_modelo import VersionModelo

logger = logging.getLogger(__name__)

UMBRAL_REGRESION_DEFECTO = 0.05


class ModeloRegresionError(Exception):
    def __init__(self, regresiones: List[Dict]):
        self.regresiones = regresiones
        super().__init__("Regresión detectada en la precisión del modelo")


def _umbral_regresion(override: Optional[float] = None) -> float:
    if override is not None:
        return float(override)
    try:
        return float(os.getenv("ROLLBACK_UMBRAL_REGRESION", UMBRAL_REGRESION_DEFECTO))
    except (TypeError, ValueError):
        return UMBRAL_REGRESION_DEFECTO


def _modelo_activo_de_las_categorias(
    db: Session,
    categoria_ids: Optional[List[int]] = None,
    excluir_modelo_id: Optional[int] = None,
) -> Optional[ModeloIA]:
    if categoria_ids:
        filas = db.query(CategoriaDataset.categoria_id).filter(
            CategoriaDataset.id.in_(categoria_ids),
            CategoriaDataset.categoria_id.isnot(None),
        ).all()
        ids_cat = sorted({int(f[0]) for f in filas})
        if ids_cat:
            query = db.query(ModeloIA).join(
                Categoria, Categoria.modelo_ia_id == ModeloIA.id
            ).filter(
                Categoria.id.in_(ids_cat),
                ModeloIA.activo == True,
            )
            if excluir_modelo_id is not None:
                query = query.filter(ModeloIA.id != excluir_modelo_id)
            modelo = query.first()
            if modelo:
                return modelo

    query = db.query(ModeloIA).filter(ModeloIA.activo == True)
    if excluir_modelo_id is not None:
        query = query.filter(ModeloIA.id != excluir_modelo_id)
    return query.order_by(ModeloIA.id.desc()).first()


def _accuracy_por_clase_de_modelo(
    db: Session,
    modelo: ModeloIA,
) -> Optional[Dict[str, float]]:
    version = db.query(VersionModelo).filter(
        VersionModelo.modelo_id == modelo.id,
        VersionModelo.activa == True,
    ).order_by(VersionModelo.fecha.desc()).first()

    if version and version.accuracy_por_clase:
        return version.accuracy_por_clase

    if modelo.ruta_archivo and os.path.exists(modelo.ruta_archivo):
        try:
            import torch
            checkpoint = torch.load(modelo.ruta_archivo, map_location="cpu", weights_only=True)
            acc = checkpoint.get("accuracy_por_clase")
            if acc:
                return acc
        except Exception as e:
            logger.warning(f"No se pudo leer accuracy_por_clase de {modelo.nombre}: {e}")

    return None


def validar_antes_de_activar(
    db: Session,
    nombre_modelo: str,
    accuracy_por_clase: Dict[str, float],
    umbral_regresion: Optional[float] = None,
    categoria_ids: Optional[List[int]] = None,
) -> List[Dict]:
    umbral = _umbral_regresion(umbral_regresion)

    modelo_nuevo = db.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first()
    if not modelo_nuevo:
        return []

    modelo_viejo = _modelo_activo_de_las_categorias(
        db, categoria_ids, excluir_modelo_id=modelo_nuevo.id
    )
    if not modelo_viejo:
        logger.info(
            f"[ROLLBACK] Sin modelo activo previo para '{nombre_modelo}' "
            f"(primer entrenamiento o categoría nueva). Se omite validación."
        )
        return []

    acc_vieja = _accuracy_por_clase_de_modelo(db, modelo_viejo)
    if not acc_vieja:
        logger.info(
            f"[ROLLBACK] Modelo viejo '{modelo_viejo.nombre}' sin accuracy_por_clase. "
            f"Se omite validación."
        )
        return []

    regresiones: List[Dict] = []
    for clase, acc_nueva in (accuracy_por_clase or {}).items():
        acc_ant = acc_vieja.get(clase)
        if acc_ant is None:
            continue
        try:
            acc_nueva_f = float(acc_nueva)
            acc_ant_f = float(acc_ant)
        except (TypeError, ValueError):
            continue
        delta = acc_nueva_f - acc_ant_f
        if delta < -umbral:
            regresiones.append({
                "clase": clase,
                "delta": round(delta, 4),
                "acc_vieja": round(acc_ant_f, 4),
                "acc_nueva": round(acc_nueva_f, 4),
            })

    if regresiones:
        logger.warning(
            f"[ROLLBACK] '{nombre_modelo}' regresionó en {len(regresiones)} clase(s) "
            f"vs '{modelo_viejo.nombre}' (umbral={umbral:.2%}): "
            + ", ".join(f"{r['clase']} {r['delta']:+.2%}" for r in regresiones)
        )
    return regresiones


def registrar_version(
    db: Session,
    modelo: ModeloIA,
    accuracy_por_clase: Optional[Dict[str, float]] = None,
    motivo_inactividad: Optional[str] = None,
) -> VersionModelo:
    db.query(VersionModelo).filter(
        VersionModelo.modelo_id == modelo.id,
        VersionModelo.activa == True,
    ).update(
        {
            "activa": False,
            "motivo_inactividad": motivo_inactividad or "Reemplazada por nuevo entrenamiento",
        },
        synchronize_session=False,
    )

    version = VersionModelo(
        modelo_id=modelo.id,
        nombre_modelo=modelo.nombre,
        accuracy_por_clase=accuracy_por_clase or {},
        accuracy_global=float(modelo.accuracy) if modelo.accuracy else None,
        activa=True,
    )
    db.add(version)
    db.flush()
    return version


def _categorias_del_modelo(db: Session, modelo: ModeloIA) -> List[int]:
    """IDs de Categoria que el modelo sirve: las vinculadas o, si no tiene, las de sus clases."""
    vinculadas = [f[0] for f in db.query(Categoria.id).filter(Categoria.modelo_ia_id == modelo.id).all()]
    if vinculadas:
        return sorted(vinculadas)

    cpc = modelo.clases_por_categoria or {}
    if isinstance(cpc, str):
        try:
            cpc = json.loads(cpc)
        except Exception:
            cpc = {}
    ids_dataset = [int(k) for k in cpc.keys() if str(k).isdigit()] if isinstance(cpc, dict) else []
    if not ids_dataset:
        return []
    filas = db.query(CategoriaDataset.categoria_id).filter(
        CategoriaDataset.id.in_(ids_dataset),
        CategoriaDataset.categoria_id.isnot(None),
    ).all()
    return sorted({int(f[0]) for f in filas})


def activar_con_reemplazo_por_categoria(db: Session, modelo: ModeloIA) -> List[int]:
    """Activa el modelo para sus categorías y desactiva solo los modelos previos que ninguna
    otra categoría sigue usando. Nunca desactiva modelos de categorías no relacionadas."""
    ids_cat = _categorias_del_modelo(db, modelo)
    if not ids_cat:
        return []

    db.query(Categoria).filter(Categoria.id.in_(ids_cat)).update(
        {"modelo_ia_id": modelo.id}, synchronize_session=False
    )

    previos = {
        int(f[0]) for f in db.query(Categoria.modelo_ia_id).filter(
            Categoria.id.in_(ids_cat),
            Categoria.modelo_ia_id.isnot(None),
            Categoria.modelo_ia_id != modelo.id,
        ).all()
    }

    desactivados: List[int] = []
    for previo_id in sorted(previos):
        usado_fuera = db.query(Categoria.id).filter(
            Categoria.modelo_ia_id == previo_id,
            ~Categoria.id.in_(ids_cat),
        ).first()
        if usado_fuera is None:
            db.query(ModeloIA).filter(ModeloIA.id == previo_id).update(
                {"activo": False}, synchronize_session=False
            )
            desactivados.append(previo_id)
    return desactivados


def activar_modelo(
    db: Session,
    nombre_modelo: str,
    accuracy_por_clase: Optional[Dict[str, float]] = None,
    forzar: bool = False,
    razon: Optional[str] = None,
    categoria_ids: Optional[List[int]] = None,
) -> ModeloIA:
    modelo = db.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first()
    if not modelo:
        raise ValueError(f"Modelo '{nombre_modelo}' no encontrado")

    if not modelo.ruta_archivo or not os.path.exists(modelo.ruta_archivo):
        raise ValueError(f"El archivo .pth de '{nombre_modelo}' no existe en disco")

    if not forzar:
        regresiones = validar_antes_de_activar(
            db, nombre_modelo, accuracy_por_clase or {},
            categoria_ids=categoria_ids,
        )
        if regresiones:
            raise ModeloRegresionError(regresiones)
    else:
        if not razon or len(razon.strip()) < 10:
            raise ValueError("La razón de activación forzada debe tener al menos 10 caracteres")
        logger.warning(f"[ROLLBACK] Activación FORZADA de '{nombre_modelo}': {razon}")

    activar_con_reemplazo_por_categoria(db, modelo)

    modelo.activo = True
    modelo.fecha_activacion = __import__("datetime").datetime.now()
    registrar_version(
        db, modelo, accuracy_por_clase or {},
        motivo_inactividad=(f"Forzado: {razon}" if forzar else None),
    )
    db.commit()
    db.refresh(modelo)
    return modelo


def listar_versiones(
    db: Session,
    categoria_id: Optional[int] = None,
) -> List[Dict]:
    query = db.query(VersionModelo).order_by(VersionModelo.fecha.desc())

    if categoria_id:
        from app.modelos.categoria import Categoria
        modelo_ids = [
            r[0] for r in db.query(Categoria.modelo_ia_id).filter(
                Categoria.id == categoria_id,
                Categoria.modelo_ia_id.isnot(None),
            ).all()
        ]
        if modelo_ids:
            query = query.filter(VersionModelo.modelo_id.in_(modelo_ids))
        else:
            return []

    resultado = []
    for v in query.all():
        modelo = db.query(ModeloIA).filter(ModeloIA.id == v.modelo_id).first()
        resultado.append({
            "id": v.id,
            "modelo_id": v.modelo_id,
            "nombre_modelo": v.nombre_modelo,
            "accuracy_global": v.accuracy_global,
            "accuracy_por_clase": v.accuracy_por_clase or {},
            "activa": v.activa,
            "motivo_inactividad": v.motivo_inactividad,
            "fecha": v.fecha.isoformat() if v.fecha else None,
            "modelo_activo_actual": bool(modelo.activo) if modelo else False,
        })
    return resultado


def restaurar_version(
    db: Session,
    version_id: int,
    razon: str,
) -> ModeloIA:
    if not razon or len(razon.strip()) < 10:
        raise ValueError("La razón de restauración debe tener al menos 10 caracteres")

    version = db.query(VersionModelo).filter(VersionModelo.id == version_id).first()
    if not version:
        raise ValueError(f"Versión {version_id} no encontrada")

    modelo = db.query(ModeloIA).filter(ModeloIA.id == version.modelo_id).first()
    if not modelo:
        raise ValueError(f"El modelo de la versión {version_id} ya no existe")

    if not modelo.ruta_archivo or not os.path.exists(modelo.ruta_archivo):
        raise ValueError(f"El archivo .pth de '{modelo.nombre}' ya no está en disco")

    logger.warning(
        f"[ROLLBACK] Restaurando versión {version_id} ('{modelo.nombre}'): {razon}"
    )
    return activar_modelo(
        db,
        nombre_modelo=modelo.nombre,
        accuracy_por_clase=version.accuracy_por_clase or {},
        forzar=True,
        razon=f"Restauración v{version_id}: {razon}",
    )