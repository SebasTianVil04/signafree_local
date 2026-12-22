import os
import time
import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple

import numpy as np
import torch
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from ..utilidades.base_datos import obtener_bd
from ..utilidades.seguridad import obtener_usuario_actual
from ..utilidades.metricas_reco import (
    registrar_reconocimiento,
    registrar_fallo,
    registrar_percibido,
)
from ..dependencias.permisos import requiere_permiso
from ..modelos.usuario import Usuario
from ..modelos.entrenamiento import ModeloIA
from ..modelos.categoria import Categoria
from ..modelos.dataset import CategoriaDataset
from ..servicios.gestor_reconocimiento import (
    obtener_reconocedor,
    obtener_reconocedor_por_modelo,
    obtener_reconocedor_cacheado,
    determinar_tipo_sena,
    procesar_frame_base64,
    limpiar_cache,
    cerrar_mediapipe_hands,
    info_cache,
)
from ..servicios.config_tipo_senas import detectar_tipo_sena, es_confusion_numerica
from ..servicios.extractor_secuencias import normalizar_fila, VERSION_SECUENCIAS
from ..servicios.umbral_clase import (
    cargar_umbrales,
    combinar_umbrales,
    supera_umbral,
    umbral_habilitado,
)
from ..utilidades.normalizar_manos import normalizar_para_sena, listar_senas_una_mano
from ..servicios.precalentamiento import precalentar_modelos_activos

router = APIRouter(prefix="/reconocimiento-video", tags=["Reconocimiento Video"])
logger = logging.getLogger(__name__)

FEATURES_POR_MANO = 63
FEATURES_TOTALES = 126

NUMEROS_TEXTO = {
    "CERO": "0",
    "ZERO": "0",
    "UNO": "1",
    "UN": "1",
    "ONE": "1",
    "DOS": "2",
    "TWO": "2",
    "TRES": "3",
    "THREE": "3",
    "CUATRO": "4",
    "FOUR": "4",
    "CINCO": "5",
    "FIVE": "5",
    "SEIS": "6",
    "SIX": "6",
    "SIETE": "7",
    "SEVEN": "7",
    "OCHO": "8",
    "EIGHT": "8",
    "NUEVE": "9",
    "NINE": "9",
    "DIEZ": "10",
    "TEN": "10",
}


def _canonica(valor: Optional[str]) -> Optional[str]:
    if valor is None:
        return None
    texto = " ".join(str(valor).strip().upper().split())
    if not texto:
        return None
    return NUMEROS_TEXTO.get(texto, texto)


class FrameData(BaseModel):
    frame_base64: str
    timestamp: int
    landmarks: Optional[List[Any]] = None


class SolicitudVideoSecuencia(BaseModel):
    frames: List[FrameData]
    configuracion: Dict[str, Any] = {}
    sena_esperada: Optional[str] = None
    categoria_id: Optional[int] = None
    modelo_id: Optional[int] = None
    tipo_sena: Optional[str] = None


class SolicitudPrecalentar(BaseModel):
    categoria_id: Optional[int] = None


class MetricaCliente(BaseModel):
    t_total_ms: float = Field(ge=0, le=60000)
    modo: Optional[str] = "DINAMICA"
    correcto: Optional[bool] = None


CATEGORIAS_CALIDAD = (
    (0.80, "excelente", "Alta confianza"),
    (0.70, "buena", "Buena confianza"),
    (0.60, "moderada", "Confianza moderada"),
    (0.50, "baja", "Baja confianza"),
)

MAX_FRAMES_ENTRADA = 120
MIN_FRAMES_CON_MANO = 4
TIPOS_SENA = ("DINAMICA", "ESTATICA")

VENTANA_QUIETA = 0.4
UMBRAL_QUIETA_DINAMICA = 0.08
UMBRAL_QUIETA_ESTATICA = 0.04
CONF_SATURADA = 0.90
DIF_CONF_DECISIVA = 0.15
CONFIANZA_MINIMA_PREFERIDO = 0.35


def _landmarks_a_fila(landmarks: Any) -> Optional[np.ndarray]:
    if not landmarks or not isinstance(landmarks, (list, tuple)):
        return None

    fila = np.zeros(FEATURES_TOTALES, dtype=np.float32)
    hay_datos = False

    for idx, mano in enumerate(landmarks[:2]):
        if not isinstance(mano, (list, tuple)) or len(mano) < 21:
            continue

        base = idx * FEATURES_POR_MANO
        for j in range(21):
            punto = mano[j]
            if isinstance(punto, dict):
                x = float(punto.get('x', 0.0) or 0.0)
                y = float(punto.get('y', 0.0) or 0.0)
                z = float(punto.get('z', 0.0) or 0.0)
            else:
                x = float(getattr(punto, 'x', 0.0) or 0.0)
                y = float(getattr(punto, 'y', 0.0) or 0.0)
                z = float(getattr(punto, 'z', 0.0) or 0.0)
            fila[base + j * 3] = x
            fila[base + j * 3 + 1] = y
            fila[base + j * 3 + 2] = z
        hay_datos = True

    if not hay_datos:
        return None

    return fila


def _xy(punto) -> Tuple[float, float]:
    if isinstance(punto, dict):
        return float(punto.get('x', 0.0) or 0.0), float(punto.get('y', 0.0) or 0.0)
    return float(getattr(punto, 'x', 0.0) or 0.0), float(getattr(punto, 'y', 0.0) or 0.0)


def _minimo_ventana(pasos: np.ndarray, fraccion: float) -> float:
    n = len(pasos)
    if n == 0:
        return 0.0
    w = min(n, max(2, int(round(n * fraccion))))
    medias = np.convolve(pasos, np.ones(w, dtype=np.float32) / w, mode="valid")
    return float(medias.min())


def _movimiento_manos(frames: List[FrameData]) -> Dict[str, float]:
    series: List[List[np.ndarray]] = [[], []]

    for frame in frames:
        manos = frame.landmarks
        if not manos or not isinstance(manos, (list, tuple)):
            continue
        for slot, mano in enumerate(manos[:2]):
            if not isinstance(mano, (list, tuple)) or len(mano) < 21:
                continue
            series[slot].append(np.asarray([_xy(p) for p in mano[:21]], dtype=np.float32))

    resultado = {"quieta": 0.0, "forma_quieta": 0.0, "medio": 0.0, "pico": 0.0, "frames_mano": 0}

    for serie in series:
        if len(serie) < MIN_FRAMES_CON_MANO:
            continue
        arr = np.stack(serie)
        extension = arr.max(axis=1) - arr.min(axis=1)
        escala = float(np.median(np.linalg.norm(extension, axis=1)))
        if escala < 1e-4:
            continue
        arr = arr / escala
        rel = arr - arr[:, :1, :]

        pasos = np.linalg.norm(np.diff(arr, axis=0), axis=2).mean(axis=1)
        pasos_forma = np.linalg.norm(np.diff(rel, axis=0), axis=2).mean(axis=1)

        resultado["quieta"] = max(resultado["quieta"], _minimo_ventana(pasos, VENTANA_QUIETA))
        resultado["forma_quieta"] = max(resultado["forma_quieta"], _minimo_ventana(pasos_forma, VENTANA_QUIETA))
        resultado["medio"] = max(resultado["medio"], float(pasos.mean()))
        resultado["pico"] = max(resultado["pico"], float(pasos.max()))
        resultado["frames_mano"] = max(resultado["frames_mano"], len(serie))

    return resultado


def _evaluar_calidad(confianza: float, sena_detectada: str) -> Dict[str, str]:
    for umbral, calidad, etiqueta in CATEGORIAS_CALIDAD:
        if confianza >= umbral:
            return {"calidad": calidad, "mensaje": f"{etiqueta}: {sena_detectada}"}
    return {"calidad": "muy_baja", "mensaje": "Seña no reconocida claramente"}


def _respuesta_fallida(mensaje, categoria_id, frames_procesados=0, errores=None):
    r = {
        "exito": False,
        "mensaje": mensaje,
        "datos": {
            "confianza": 0.0,
            "sena_detectada": "",
            "num_frames_procesados": frames_procesados,
            "categoria_id": categoria_id
        }
    }
    if errores:
        r["errores"] = errores
    return r


def _iso(valor) -> Optional[str]:
    return valor.isoformat() if valor else None


def _umbrales_del_reconocedor(db: Session, reconocedor, modelo_id) -> Dict[str, float]:
    try:
        ids: List[int] = []
        if getattr(reconocedor, "es_ensemble", False):
            ids = [m.modelo_id for m in getattr(reconocedor, "miembros", [])]
        if not ids and modelo_id is not None:
            ids = [modelo_id]

        tablas = []
        for mid in ids:
            ruta = db.query(ModeloIA.ruta_metadatos).filter(ModeloIA.id == mid).scalar()
            if ruta:
                tablas.append(cargar_umbrales(ruta))
        return combinar_umbrales(tablas)
    except Exception as e:
        logger.warning(f"No se pudieron cargar los umbrales por clase: {e}")
        return {}


def _tipo_por_nombre(sena: str, reconocedor, tipo_defecto: str) -> str:
    tipo = None
    try:
        tipo = (getattr(reconocedor, "tipos_senas", None) or {}).get(sena)
    except Exception:
        tipo = None
    if not tipo:
        try:
            tipo = detectar_tipo_sena(sena)
        except Exception:
            tipo = None
    tipo_final = str(tipo or tipo_defecto).upper()
    return "DINAMICA" if tipo_final == "EMERGENCIA" else tipo_final


def _logits_cabeza(reconocedor, tensor, tipo: str) -> Tuple[Optional[float], Optional[float]]:
    try:
        with torch.no_grad():
            salida = reconocedor._ejecutar_forward(tensor, [tipo])
        valores = np.sort(salida[0].float().cpu().numpy())[::-1]
        margen = float(valores[0] - valores[1]) if len(valores) > 1 else 0.0
        return float(valores[0]), margen
    except Exception:
        return None, None


def _aplicar_prior_esperada(
    probabilidades: np.ndarray,
    clases: List[str],
    sena_esperada: Optional[str],
    factor_positivo: float = 3.0,
    factor_negativo: float = 0.5,
) -> np.ndarray:
    if not sena_esperada or probabilidades is None or len(probabilidades) != len(clases):
        return probabilidades

    esperada = _canonica(sena_esperada)
    if not esperada:
        return probabilidades

    probs = np.array(probabilidades, dtype=np.float64)

    for i, clase in enumerate(clases):
        clase_canonica = _canonica(clase)
        if clase_canonica == esperada:
            probs[i] *= factor_positivo
        elif es_confusion_numerica(esperada, clase_canonica) or es_confusion_numerica(clase_canonica, esperada):
            probs[i] *= factor_negativo

    if probs.sum() > 1e-9:
        probs = probs / probs.sum()
    return probs


def _predecir_probando_ambos_tipos(
    reconocedor,
    tensor,
    movimiento: Optional[Dict[str, float]] = None,
) -> Tuple[str, float, Dict[str, Any], str]:
    movimiento = movimiento or {}
    candidatos = []

    for tipo in TIPOS_SENA:
        sena, conf, detalles = reconocedor.predecir(tensor, tipo, None)
        if not sena or sena == "desconocido":
            continue

        tipo_nombre = _tipo_por_nombre(sena, reconocedor, tipo)
        logit_max, margen_logit = _logits_cabeza(reconocedor, tensor, tipo)
        candidatos.append({
            "coherente": tipo_nombre == tipo,
            "confianza": conf,
            "tipo": tipo,
            "sena": sena,
            "tipo_modelo": reconocedor.tipos_senas.get(sena),
            "logit_max": logit_max,
            "margen_logit": margen_logit,
            "score": logit_max if logit_max is not None else 0.0,
            "detalles": detalles,
        })

    if not candidatos:
        return "desconocido", 0.0, {"error": "No se pudo reconocer la seña", "alternativas": []}, "DINAMICA"

    quieta = float(movimiento.get("quieta", 0.0))
    if quieta >= UMBRAL_QUIETA_DINAMICA:
        tipo_favorecido = "DINAMICA"
    elif quieta <= UMBRAL_QUIETA_ESTATICA:
        tipo_favorecido = "ESTATICA"
    else:
        tipo_favorecido = None

    elegido = None
    motivo = ""

    if tipo_favorecido:
        del_tipo = [
            c for c in candidatos
            if c["tipo"] == tipo_favorecido and c["confianza"] >= CONFIANZA_MINIMA_PREFERIDO
        ]
        if del_tipo:
            elegido = max(del_tipo, key=lambda c: c["confianza"])
            motivo = "movimiento"

    if elegido is None:
        coherentes = [c for c in candidatos if c["coherente"]]
        pool = coherentes or candidatos
        ordenados = sorted(pool, key=lambda c: c["confianza"], reverse=True)
        elegido = ordenados[0]
        motivo = "confianza"
        if len(ordenados) > 1:
            segundo = ordenados[1]
            ambos_saturados = (
                elegido["confianza"] >= CONF_SATURADA and segundo["confianza"] >= CONF_SATURADA
            )
            if ambos_saturados or (elegido["confianza"] - segundo["confianza"]) < DIF_CONF_DECISIVA:
                elegido = max(pool, key=lambda c: c["score"])
                motivo = "logit"

    detalles = elegido["detalles"]

    alternativas = list(detalles.get("alternativas", []))
    for otro in candidatos:
        if otro is elegido or otro["sena"] == elegido["sena"]:
            continue
        alternativas = [a for a in alternativas if a.get("sena") != otro["sena"]]
        alternativas.append({
            "sena": otro["sena"],
            "confianza": otro["confianza"],
            "tipo": otro["tipo"],
        })
    detalles["alternativas"] = alternativas

    detalles["diagnostico_auto"] = {
        "movimiento_quieto": round(quieta, 4),
        "forma_quieta": round(float(movimiento.get("forma_quieta", 0.0)), 4),
        "movimiento_medio": round(float(movimiento.get("medio", 0.0)), 4),
        "movimiento_pico": round(float(movimiento.get("pico", 0.0)), 4),
        "umbral_dinamica": UMBRAL_QUIETA_DINAMICA,
        "umbral_estatica": UMBRAL_QUIETA_ESTATICA,
        "tipo_favorecido": tipo_favorecido,
        "motivo": motivo,
        "tipo_elegido": elegido["tipo"],
        "candidatos": [
            {
                "tipo": c["tipo"],
                "sena": c["sena"],
                "confianza": round(float(c["confianza"]), 3),
                "coherente": c["coherente"],
                "tipo_modelo": c["tipo_modelo"],
                "logit_max": round(c["logit_max"], 2) if c["logit_max"] is not None else None,
                "margen_logit": round(c["margen_logit"], 2) if c["margen_logit"] is not None else None,
            }
            for c in candidatos
        ],
    }
    detalles["reevaluado"] = True
    detalles["tipo_inicial"] = "AUTO"

    logger.info(
        f"[AUTO-TIPO] quieta={quieta:.4f} (estatica<={UMBRAL_QUIETA_ESTATICA}, dinamica>={UMBRAL_QUIETA_DINAMICA}) "
        f"medio={movimiento.get('medio', 0.0):.4f} forma_quieta={movimiento.get('forma_quieta', 0.0):.4f} "
        f"favorecido={tipo_favorecido} motivo={motivo} | " + " | ".join(
            f"{c['tipo']}->{c['sena']} ({c['confianza'] * 100:.1f}%, coherente={c['coherente']}, "
            f"tipo_modelo={c['tipo_modelo']}, logit={c['logit_max']})"
            for c in candidatos
        ) + f" => {elegido['tipo']}:{elegido['sena']}"
    )

    return elegido["sena"], elegido["confianza"], detalles, elegido["tipo"]


def _clases_canonicas_modelo(modelo: Optional[ModeloIA]) -> Optional[set]:
    if modelo is None or not modelo.clases_json:
        return None
    try:
        clases = json.loads(modelo.clases_json)
        canonicas = {_canonica(c) for c in clases}
        canonicas.discard(None)
        return canonicas or None
    except Exception:
        return None


def _modelo_sirve_para_sena(db: Session, modelo_id: Optional[int], sena_esperada: Optional[str]) -> Optional[bool]:
    esperada = _canonica(sena_esperada)
    if not esperada or modelo_id is None:
        return None
    modelo = db.query(ModeloIA).filter(ModeloIA.id == modelo_id).first()
    clases = _clases_canonicas_modelo(modelo)
    if clases is None:
        return None
    return esperada in clases


def _resolver_categoria(
    db: Session,
    categoria_id: Optional[int],
    sena_esperada: Optional[str],
) -> Tuple[Optional[Categoria], Optional[int]]:
    if not categoria_id:
        return None, None

    candidatas: List[Categoria] = []

    directa = db.query(Categoria).filter(Categoria.id == categoria_id).first()
    if directa:
        candidatas.append(directa)

    cat_dataset = db.query(CategoriaDataset).filter(CategoriaDataset.id == categoria_id).first()
    if cat_dataset and cat_dataset.categoria_id:
        via_dataset = db.query(Categoria).filter(Categoria.id == cat_dataset.categoria_id).first()
        if via_dataset and all(via_dataset.id != c.id for c in candidatas):
            candidatas.append(via_dataset)

    con_modelo = [c for c in candidatas if c.modelo_ia_id]
    if not con_modelo:
        return (candidatas[0] if candidatas else None), None

    if sena_esperada:
        indeterminadas = []
        for cat in con_modelo:
            sirve = _modelo_sirve_para_sena(db, cat.modelo_ia_id, sena_esperada)
            if sirve is True:
                return cat, cat.modelo_ia_id
            if sirve is None:
                indeterminadas.append(cat)
        if indeterminadas:
            return indeterminadas[0], indeterminadas[0].modelo_ia_id
        logger.warning(
            f"[RECO] Ningún modelo de las categorías candidatas {[c.id for c in con_modelo]} "
            f"contiene la seña '{sena_esperada}'"
        )
        return con_modelo[0], None

    return con_modelo[0], con_modelo[0].modelo_ia_id


def _buscar_modelo_por_sena(db: Session, sena_esperada: str) -> Optional[int]:
    esperada = _canonica(sena_esperada)
    if not esperada:
        return None

    modelos_activos = db.query(ModeloIA).filter(
        ModeloIA.activo == True,
        ModeloIA.ruta_archivo.isnot(None)
    ).all()
    modelos_activos.sort(key=lambda m: m.fecha_entrenamiento or datetime.min, reverse=True)

    for modelo in modelos_activos:
        clases = _clases_canonicas_modelo(modelo)
        if clases and esperada in clases:
            logger.info(f"[RECO] Modelo encontrado para '{esperada}': {modelo.nombre}")
            return modelo.id
    return None


@router.get("/modelos-activos")
def listar_modelos_activos(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(obtener_usuario_actual)
):
    try:
        activos = db.query(ModeloIA).filter(ModeloIA.activo == True).all()

        disponibles = [
            m for m in activos
            if m.ruta_archivo and os.path.exists(m.ruta_archivo)
        ]
        disponibles.sort(key=lambda m: m.fecha_entrenamiento or datetime.min, reverse=True)

        modelos = [
            {
                "id": m.id,
                "nombre": m.nombre,
                "accuracy": m.accuracy or 0.0,
                "num_clases": m.num_clases or 0,
                "arquitectura": getattr(m, "arquitectura", None),
                "tipo": getattr(m, "tipo_modelo", None),
                "fecha_activacion": _iso(getattr(m, "fecha_activacion", None)),
            }
            for m in disponibles
        ]

        return {
            "exito": True,
            "mensaje": f"{len(modelos)} modelos activos",
            "datos": {
                "total": len(modelos),
                "modelos": modelos,
            }
        }

    except Exception as e:
        logger.error(f"Error listando modelos activos: {e}", exc_info=True)
        return {
            "exito": False,
            "mensaje": f"Error: {e}",
            "datos": {"total": 0, "es_ensemble": False, "modelos": []}
        }


@router.post("/secuencia", response_model=Dict[str, Any])
def reconocer_secuencia_video(
    solicitud: SolicitudVideoSecuencia,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(obtener_usuario_actual)
):
    start_time = time.time()

    try:
        num_frames_recibidos = len(solicitud.frames)

        if num_frames_recibidos == 0:
            return _respuesta_fallida("No se recibieron frames", solicitud.categoria_id)

        if num_frames_recibidos > MAX_FRAMES_ENTRADA:
            return _respuesta_fallida(
                f"Demasiados frames ({num_frames_recibidos}, máx {MAX_FRAMES_ENTRADA})",
                solicitud.categoria_id
            )

        modelo_id_a_usar = solicitud.modelo_id
        canary_id_aplicado: Optional[int] = None
        categoria_resuelta: Optional[Categoria] = None
        modelo_de_categoria: Optional[int] = None

        if not modelo_id_a_usar and not solicitud.categoria_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Falta categoria_id: selecciona una categoría antes de reconocer."
            )

        if not modelo_id_a_usar and solicitud.categoria_id:
            categoria_resuelta, modelo_de_categoria = _resolver_categoria(
                db, solicitud.categoria_id, solicitud.sena_esperada
            )

        categoria_efectiva = categoria_resuelta.id if categoria_resuelta else solicitud.categoria_id

        if not modelo_id_a_usar and solicitud.categoria_id:
            try:
                from ..servicios.canary import asignar_modelo_a_usuario
                modelo_canary = asignar_modelo_a_usuario(db, usuario_actual.id, categoria_efectiva)
                if modelo_canary:
                    sirve_canary = _modelo_sirve_para_sena(db, modelo_canary, solicitud.sena_esperada)
                    if sirve_canary is False:
                        logger.warning(
                            f"[CANARY] modelo {modelo_canary} descartado: no contiene la seña "
                            f"'{solicitud.sena_esperada}'"
                        )
                    else:
                        modelo_id_a_usar = modelo_canary
                        canary_id_aplicado = modelo_canary
                        logger.info(
                            f"[CANARY] usuario={usuario_actual.id} cat={categoria_efectiva} "
                            f"-> modelo {modelo_canary}"
                        )
            except Exception as e:
                # Un error SQL deja la transacción abortada; sin rollback, las
                # consultas siguientes (p. ej. modelos_ia) también fallan.
                db.rollback()
                logger.warning(f"[CANARY] Fallo asignacion (se ignora): {e}")

        if not modelo_id_a_usar and modelo_de_categoria:
            modelo_id_a_usar = modelo_de_categoria
            logger.info(
                f"[RECO] Categoría '{getattr(categoria_resuelta, 'nombre', categoria_efectiva)}' "
                f"-> modelo ID={modelo_id_a_usar}"
            )

        if not modelo_id_a_usar and solicitud.sena_esperada:
            modelo_id_a_usar = _buscar_modelo_por_sena(db, solicitud.sena_esperada)

        try:
            if modelo_id_a_usar:
                logger.info(f"[RECO] Usando modelo ID={modelo_id_a_usar} para sena='{solicitud.sena_esperada}' categoria={categoria_efectiva}")
                reconocedor, modelo_id = obtener_reconocedor_por_modelo(
                    db, modelo_id_a_usar,
                    permitir_inactivo=(canary_id_aplicado is not None),
                )
            else:
                logger.info(f"[RECO] No se encontró modelo específico. Usando fallback/ensemble para categoria={categoria_efectiva}")
                reconocedor, modelo_id = obtener_reconocedor(db, categoria_efectiva)
        except ValueError as e:
            return _respuesta_fallida(str(e), solicitud.categoria_id)

        if not solicitud.modelo_id and solicitud.sena_esperada:
            try:
                esperada_canonica = _canonica(solicitud.sena_esperada)
                clases_cargadas = {_canonica(c) for c in (getattr(reconocedor, "clases", None) or [])}
                clases_cargadas.discard(None)
                if clases_cargadas and esperada_canonica and esperada_canonica not in clases_cargadas:
                    modelo_correcto = _buscar_modelo_por_sena(db, solicitud.sena_esperada)
                    if modelo_correcto and modelo_correcto != modelo_id:
                        logger.warning(
                            f"[RECO] El modelo {modelo_id} no contiene '{solicitud.sena_esperada}'. "
                            f"Se corrige al modelo {modelo_correcto}."
                        )
                        reconocedor, modelo_id = obtener_reconocedor_por_modelo(db, modelo_correcto)
                        modelo_id_a_usar = modelo_correcto
                        canary_id_aplicado = None
            except Exception as e:
                logger.warning(f"[RECO] No se pudo validar el modelo contra la seña esperada: {e}")

        modelo_db_check = db.query(ModeloIA).filter(ModeloIA.id == modelo_id).first()
        if modelo_db_check:
            version_modelo = modelo_db_check.extractor_version
            if version_modelo is not None and str(version_modelo) != str(VERSION_SECUENCIAS):
                logger.warning(f"[RECO] Modelo {modelo_db_check.nombre} obsoleto (extractor v{version_modelo} != v{VERSION_SECUENCIAS}).")

                if modelo_id_a_usar:
                    logger.error(
                        f"[RECO] El modelo '{modelo_db_check.nombre}' fue elegido de forma dirigida "
                        f"(modelo/categoría/seña) y está obsoleto; no se cambia por otro modelo."
                    )
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"El modelo '{modelo_db_check.nombre}' usa una versión anterior del extractor. Re-entrenar."
                    )

                modelos_validos = db.query(ModeloIA).filter(
                    ModeloIA.activo == True,
                    ModeloIA.id != modelo_id,
                    ModeloIA.ruta_archivo.isnot(None)
                ).all()

                fallback_encontrado = None
                for m in modelos_validos:
                    if m.extractor_version is None or str(m.extractor_version) == str(VERSION_SECUENCIAS):
                        fallback_encontrado = m
                        break

                if fallback_encontrado:
                    logger.info(f"[RECO] Haciendo fallback al modelo {fallback_encontrado.nombre} (válido).")
                    modelo_id_a_usar = fallback_encontrado.id
                    canary_id_aplicado = None
                    reconocedor, modelo_id = obtener_reconocedor_por_modelo(db, modelo_id_a_usar)
                    modelo_db_check = fallback_encontrado
                else:
                    logger.error("[RECO] No hay modelos compatibles activos.")
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Modelo incompatible con la versión actual del extractor. Re-entrenar."
                    )

        modelo_db_nombre = modelo_db_check.nombre if modelo_db_check else f"id_{modelo_id}"
        nombre_modelo_metrica = modelo_db_nombre

        aplicar_umbral_clase = umbral_habilitado()
        umbrales_clase = _umbrales_del_reconocedor(db, reconocedor, modelo_id) if aplicar_umbral_clase else {}

        keypoints_cliente: List[np.ndarray] = []
        for frame_data in solicitud.frames:
            if frame_data.landmarks:
                fila = _landmarks_a_fila(frame_data.landmarks)
                if fila is not None:
                    keypoints_cliente.append(fila)

        usar_landmarks = len(keypoints_cliente) >= MIN_FRAMES_CON_MANO
        fuente_keypoints = "cliente" if usar_landmarks else "servidor"

        if usar_landmarks:
            resultado_secuencia = reconocedor._resultado_desde_keypoints(keypoints_cliente)
        else:
            frames_validos: List[np.ndarray] = []
            for frame_data in solicitud.frames:
                frame = procesar_frame_base64(frame_data.frame_base64)
                if frame is not None:
                    frames_validos.append(frame)

            if len(frames_validos) < MIN_FRAMES_CON_MANO:
                registrar_fallo(usuario_actual, fuente_keypoints)
                return _respuesta_fallida(
                    f"Frames inválidos ({len(frames_validos)}/{MIN_FRAMES_CON_MANO})",
                    solicitud.categoria_id, len(frames_validos)
                )
            resultado_secuencia = reconocedor._resultado_desde_frames(frames_validos)

        frames_exitosos = resultado_secuencia.frames_detectados

        if frames_exitosos < MIN_FRAMES_CON_MANO:
            registrar_fallo(usuario_actual, fuente_keypoints)
            return _respuesta_fallida(
                f"Frames con mano insuficientes ({frames_exitosos}/{MIN_FRAMES_CON_MANO})",
                solicitud.categoria_id, frames_exitosos
            )

        resultado_secuencia.secuencia = normalizar_para_sena(
            np.array(resultado_secuencia.secuencia), solicitud.sena_esperada
        )

        keypoints_secuencia = [
            fila for fila, estado in zip(resultado_secuencia.secuencia, resultado_secuencia.estado)
            if estado > 0
        ]

        tensor = reconocedor._tensor_desde_resultado(resultado_secuencia)

        tipo_forzado = (solicitud.tipo_sena or "").strip().upper()

        t_inferencia_inicio = time.perf_counter()

        if tipo_forzado in TIPOS_SENA:
            tipo_sena_inicial = tipo_forzado
            sena_detectada, confianza, detalles = reconocedor.predecir(
                tensor, tipo_sena_inicial, solicitud.sena_esperada
            )
            tipo_sena = detalles.get("tipo_sena", tipo_sena_inicial)

        elif solicitud.sena_esperada:
            tipo_sena_inicial = determinar_tipo_sena(
                db, solicitud.sena_esperada, categoria_efectiva, reconocedor,
                keypoints_secuencia=keypoints_secuencia
            )
            sena_detectada, confianza, detalles = reconocedor.predecir(
                tensor, tipo_sena_inicial, solicitud.sena_esperada
            )
            tipo_sena = detalles.get("tipo_sena", tipo_sena_inicial)

            if hasattr(reconocedor, "probabilidades") and solicitud.sena_esperada:
                try:
                    probs = reconocedor.probabilidades(tensor, tipo_sena)
                    probs_ajustadas = _aplicar_prior_esperada(probs, reconocedor.clases, solicitud.sena_esperada)
                    idx_prior = int(np.argmax(probs_ajustadas))
                    sena_prior = reconocedor.clases[idx_prior]
                    confianza_prior = float(probs_ajustadas[idx_prior])

                    if sena_prior != sena_detectada:
                        detalles["reajuste_por_prior"] = {
                            "antes": sena_detectada,
                            "despues": sena_prior,
                            "confianza_antes": round(float(confianza), 4),
                            "confianza_despues": round(confianza_prior, 4),
                        }
                        sena_detectada = sena_prior
                        confianza = confianza_prior
                        detalles["alternativas"] = [
                            {"sena": c, "confianza": float(probs_ajustadas[i])}
                            for i, c in sorted(
                                enumerate(reconocedor.clases),
                                key=lambda x: -probs_ajustadas[x[0]]
                            )[:5]
                        ]
                except Exception as e:
                    logger.debug(f"No se pudo aplicar prior: {e}")

        else:
            movimiento = _movimiento_manos(solicitud.frames)
            sena_detectada, confianza, detalles, tipo_sena = _predecir_probando_ambos_tipos(
                reconocedor, tensor, movimiento
            )
            tipo_sena_inicial = "AUTO"

        t_inferencia = time.perf_counter() - t_inferencia_inicio

        if not sena_detectada or sena_detectada == "desconocido":
            registrar_fallo(usuario_actual, fuente_keypoints)
            return _respuesta_fallida(
                detalles.get("error") or "No se pudo reconocer la seña",
                solicitud.categoria_id, frames_exitosos
            )

        confianza_validada = max(0.0, min(1.0, confianza))
        processing_time = time.time() - start_time
        evaluacion = _evaluar_calidad(confianza_validada, sena_detectada)

        alternativas_filtradas = sorted(
            [alt for alt in detalles.get("alternativas", []) if alt.get("confianza", 0) >= 0.2],
            key=lambda x: x.get("confianza", 0),
            reverse=True
        )[:3]

        es_ensemble = bool(getattr(reconocedor, "es_ensemble", False))

        resultado = {
            "sena_detectada": sena_detectada,
            "texto_traducido": sena_detectada,
            "confianza": round(confianza_validada, 4),
            "confianza_raw": round(confianza_validada, 4),
            "porcentaje": round(confianza_validada * 100, 2),
            "calidad": evaluacion["calidad"],
            "mensaje": evaluacion["mensaje"],
            "modo": tipo_sena,
            "modo_inicial": tipo_sena_inicial,
            "reevaluado": detalles.get("reevaluado", False),
            "diagnostico_auto": detalles.get("diagnostico_auto"),
            "num_frames_procesados": frames_exitosos,
            "num_frames_usados_prediccion": detalles.get("num_frame_usado", detalles.get("num_frames_usado", reconocedor.num_frames)),
            "tiempo_procesamiento_ms": round(processing_time * 1000, 2),
            "tiempo_inferencia_ms": round(t_inferencia * 1000, 2),
            "fps": round(num_frames_recibidos / processing_time, 2) if processing_time > 0 else 0,
            "fuente_keypoints": fuente_keypoints,
            "alternativas": alternativas_filtradas,
            "modelo_usado": {
                "modelo_id": modelo_id,
                "categoria_id": categoria_efectiva,
                "modelo_nombre": reconocedor.arquitectura,
                "modo_usado": tipo_sena,
                "es_ensemble": es_ensemble,
                "ensemble": detalles.get("modelos_ensemble"),
                "seleccion_manual": bool(solicitud.modelo_id),
            },
            "timestamp": datetime.now().isoformat(),
            "canary": (
                {"aplicado": True, "modelo_id": canary_id_aplicado}
                if canary_id_aplicado else {"aplicado": False}
            )
        }

        if aplicar_umbral_clase:
            supera, umbral_clase = supera_umbral(umbrales_clase, sena_detectada, confianza_validada)
            if not supera:
                logger.info(f"Umbral clase '{sena_detectada}': "
                            f"{confianza_validada:.2f} < {umbral_clase}")
                try:
                    registrar_fallo(usuario_actual, fuente_keypoints)
                    registrar_reconocimiento(
                        usuario_actual, tipo_sena, fuente_keypoints, processing_time, t_inferencia,
                        _canonica(solicitud.sena_esperada), _canonica(sena_detectada),
                        modelo=nombre_modelo_metrica, confianza=confianza_validada, rechazado=True
                    )
                except Exception as e:
                    logger.warning(f"No se pudo registrar el fallo por umbral: {e}", exc_info=True)
                resultado["rechazo_por_umbral"] = {
                    "sena_candidata": sena_detectada,
                    "umbral": umbral_clase,
                }
                resultado["sena_detectada"] = ""
                resultado["texto_traducido"] = ""
                resultado["calidad"] = "muy_baja"
                resultado["mensaje"] = "Confianza insuficiente"
                return {"exito": False, "mensaje": "Confianza insuficiente", "datos": resultado}

        try:
            registrar_reconocimiento(
                usuario_actual,
                tipo_sena,
                fuente_keypoints,
                processing_time,
                t_inferencia,
                _canonica(solicitud.sena_esperada),
                _canonica(sena_detectada),
                modelo=nombre_modelo_metrica,
                confianza=confianza_validada,
                rechazado=False
            )
        except Exception as e:
            logger.warning(f"No se pudo registrar la métrica de reconocimiento: {e}", exc_info=True)

        logger.info(
            f"Reconocimiento [Cat:{categoria_efectiva}] [Modelo:{modelo_id}"
            f"{' (manual)' if solicitud.modelo_id else ''}] "
            f"[keypoints={resultado['fuente_keypoints']}] [ensemble={es_ensemble}]: {sena_detectada} "
            f"({confianza_validada * 100:.1f}%) - Modo: {tipo_sena} "
            f"[total={processing_time * 1000:.0f}ms inferencia={t_inferencia * 1000:.0f}ms]"
        )

        return {"exito": True, "mensaje": "Reconocimiento completado", "datos": resultado}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en reconocimiento: {e}", exc_info=True)
        return _respuesta_fallida(
            "Error en el reconocimiento", solicitud.categoria_id, errores=[f"Error interno: {e}"]
        )


@router.post("/precalentar", response_model=Dict[str, Any])
def precalentar_modelos(
    solicitud: SolicitudPrecalentar = SolicitudPrecalentar(),
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(obtener_usuario_actual)
):
    try:
        resultado = precalentar_modelos_activos(db, solicitud.categoria_id)
        return {"exito": True, "mensaje": "Modelos precalentados", "datos": resultado}
    except Exception as e:
        logger.warning(f"Error precalentando modelos: {e}", exc_info=True)
        return {"exito": False, "mensaje": f"Error: {e}", "datos": {}}


@router.get("/senas-una-mano", response_model=Dict[str, Any])
def obtener_senas_una_mano(
    usuario_actual: Usuario = Depends(obtener_usuario_actual)
):
    return {"exito": True, "datos": {"senas": listar_senas_una_mano()}}


@router.post("/metricas-cliente")
def registrar_metricas_cliente(
    metrica: MetricaCliente,
    usuario_actual: Usuario = Depends(obtener_usuario_actual)
):
    try:
        modo = (metrica.modo or "").strip().upper()
        if modo not in TIPOS_SENA:
            modo = "DINAMICA"

        registrar_percibido(
            usuario_actual,
            modo,
            metrica.t_total_ms / 1000,
            metrica.correcto,
        )
        return {"exito": True}
    except Exception as e:
        logger.error(f"Error registrando métrica de cliente: {e}", exc_info=True)
        return {"exito": False}


@router.get("/info-modelo")
def obtener_info_modelo(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(obtener_usuario_actual)
):
    try:
        reconocedor, modelo_id = obtener_reconocedor(db)
        modelo_db = db.query(ModeloIA).filter(ModeloIA.id == modelo_id).first()
        es_ensemble = bool(getattr(reconocedor, "es_ensemble", False))

        miembros = None
        if es_ensemble:
            miembros = [
                {"modelo_id": m.modelo_id, "nombre": m.nombre, "peso": m.peso,
                 "accuracy": round((m.reconocedor.accuracy or 0.0) * 100, 2)}
                for m in reconocedor.miembros
            ]

        return {
            "exito": True,
            "modelo": {
                "id": modelo_db.id if modelo_db else None,
                "nombre": modelo_db.nombre if modelo_db else "desconocido",
                "arquitectura": reconocedor.arquitectura,
                "num_clases": reconocedor.num_clases,
                "clases": reconocedor.clases,
                "num_frames": reconocedor.num_frames,
                "accuracy_entrenamiento": round(reconocedor.accuracy * 100, 2),
                "fecha_entrenamiento": modelo_db.fecha_entrenamiento.isoformat() if modelo_db and modelo_db.fecha_entrenamiento else None,
                "tipos_senas": reconocedor.tipos_senas,
                "extractor_version": getattr(reconocedor, "extractor_version", None),
                "es_ensemble": es_ensemble,
                "miembros_ensemble": miembros,
            },
            "sistema": {
                "device": str(reconocedor.device),
                "cuda_disponible": str(reconocedor.device).startswith('cuda'),
                "amp_enabled": reconocedor.enable_amp,
                "modo": "ensemble_keypoints_lstm" if es_ensemble else "keypoints_lstm"
            }
        }

    except Exception as e:
        logger.error(f"Error obteniendo info: {e}")
        return {"exito": False, "mensaje": f"Error: {e}"}


@router.get("/estado")
def obtener_estado_reconocimiento(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(obtener_usuario_actual)
):
    try:
        cache_info = info_cache()
        reconocedor = None
        modelo_id = None

        if cache_info['modelos_cargados']:
            modelo_id = cache_info['modelos_cargados'][0]
            reconocedor = obtener_reconocedor_cacheado(modelo_id)
        else:
            try:
                reconocedor, modelo_id = obtener_reconocedor(db)
            except Exception as e:
                logger.warning(f"No se pudo cargar reconocedor: {e}")

        return {
            "estado": "activo" if reconocedor is not None else "inactivo",
            "modelo_cargado": reconocedor is not None,
            "arquitectura": reconocedor.arquitectura if reconocedor else "ninguna",
            "clases_cargadas": len(reconocedor.clases) if reconocedor else 0,
            "clases": reconocedor.clases if reconocedor else [],
            "num_frames": reconocedor.num_frames if reconocedor else 0,
            "device": str(reconocedor.device) if reconocedor else "ninguno",
            "ultimo_uso": cache_info['ultimo_acceso'].get(modelo_id) if modelo_id else None,
            "modo": "keypoints_lstm",
            "modelos_en_cache": cache_info['modelos_cargados'],
            "ensemble_activo": cache_info.get('ensemble_activo', False),
            "ensemble_modelos": cache_info.get('ensemble_modelos', []),
            "timestamp": datetime.now().isoformat()
        }

    except Exception as e:
        logger.error(f"Error obteniendo estado: {e}")
        return {"estado": "error", "error": str(e), "timestamp": datetime.now().isoformat()}


@router.post("/limpiar-cache")
def limpiar_cache_modelo(
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    try:
        mensaje = limpiar_cache()
        cerrar_mediapipe_hands()

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.synchronize()

        logger.info("Cache del modelo limpiado")
        return {"exito": True, "mensaje": mensaje}
    except Exception as e:
        logger.error(f"Error limpiando cache: {e}")
        return {"exito": False, "mensaje": f"Error: {e}"}