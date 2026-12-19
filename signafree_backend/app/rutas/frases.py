from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import List, Optional, Any
from sqlalchemy.orm import Session
import numpy as np
import time
import logging

from ..utilidades.base_datos import obtener_bd
from ..dependencias.permisos import requiere_permiso
from ..modelos.usuario import Usuario
from ..servicios.gestor_reconocimiento import (
    obtener_reconocedor,
    procesar_frame_base64,
    extraer_keypoints_frame,
)
from ..servicios.buffer_letras import BufferLetras
from ..servicios.detector_transiciones import detectar_fin_de_letra, detectar_fin_de_palabra
from ..servicios.compositor_palabras import componer_palabra

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/reconocimiento-video", tags=["Deletreo"])

FEATURES_POR_MANO = 63
FEATURES_TOTALES = 126
MIN_FRAMES_CON_MANO = 4
MAX_FRAMES_ENTRADA = 60
PAUSA_FIN_PALABRA_MS = 1500
MIN_LETRAS_PARA_SUGERIR = 3


class FrameData(BaseModel):
    frame_base64: str = ""
    timestamp: int
    landmarks: Optional[List[Any]] = None


class SolicitudDeletreo(BaseModel):
    frames: List[FrameData]
    session_id: str = Field(..., min_length=1, max_length=128)
    categoria_id: Optional[int] = None
    modelo_id: Optional[int] = None
    sena_esperada: Optional[str] = Field(default=None, max_length=10)


class ResetDeletreo(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=128)


DICCIONARIO: List[str] = []
try:
    with open("catalogos/diccionario_deletreo.txt", "r", encoding="utf-8") as f:
        DICCIONARIO = [line.strip().upper() for line in f if line.strip()]
    logger.info(f"[DELETREO] Diccionario cargado: {len(DICCIONARIO)} palabras")
except FileNotFoundError:
    logger.warning(
        "[DELETREO] Diccionario no encontrado en catalogos/diccionario_deletreo.txt. "
        "Ejecuta scripts/generar_diccionario.py"
    )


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
                x = float(punto.get("x", 0.0) or 0.0)
                y = float(punto.get("y", 0.0) or 0.0)
                z = float(punto.get("z", 0.0) or 0.0)
            else:
                x = float(getattr(punto, "x", 0.0) or 0.0)
                y = float(getattr(punto, "y", 0.0) or 0.0)
                z = float(getattr(punto, "z", 0.0) or 0.0)
            fila[base + j * 3] = x
            fila[base + j * 3 + 1] = y
            fila[base + j * 3 + 2] = z
        hay_datos = True

    return fila if hay_datos else None


def _extraer_keypoints(frames: List[FrameData]) -> List[np.ndarray]:
    keypoints: List[np.ndarray] = []

    for f in frames:
        if f.landmarks:
            fila = _landmarks_a_fila(f.landmarks)
            if fila is not None:
                keypoints.append(fila)
                continue

        if f.frame_base64 and len(f.frame_base64) > 50:
            frame = procesar_frame_base64(f.frame_base64)
            if frame is not None:
                kp = extraer_keypoints_frame(frame)
                if kp is not None:
                    keypoints.append(kp)

    return keypoints


def _respuesta_error(mensaje: str) -> dict:
    return {
        "exito": False,
        "mensaje": mensaje,
        "letras_detectadas": [],
        "palabra_actual": "",
        "palabra_sugerida": "",
        "fin_de_palabra": False,
        "confianza_global": 0.0,
        "alternativas": [],
        "coincide_con_esperada": None,
    }


@router.post("/secuencia-deletreo")
def reconocer_deletreo(
    solicitud: SolicitudDeletreo,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("deletreo.usar")),
):
    if not solicitud.frames:
        return _respuesta_error("No se enviaron frames")

    if len(solicitud.frames) > MAX_FRAMES_ENTRADA:
        return _respuesta_error(
            f"Demasiados frames ({len(solicitud.frames)} > {MAX_FRAMES_ENTRADA})"
        )

    modelo_id_forzado = solicitud.modelo_id
    try:
        if modelo_id_forzado:
            from ..servicios.gestor_reconocimiento import obtener_reconocedor_por_modelo
            reconocedor, modelo_id = obtener_reconocedor_por_modelo(
                db, modelo_id_forzado, permitir_inactivo=False
            )
        else:
            if not solicitud.categoria_id:
                raise HTTPException(
                    status_code=400,
                    detail="Falta categoria_id: selecciona una categoría antes de reconocer."
                )
            reconocedor, modelo_id = obtener_reconocedor(db, solicitud.categoria_id)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"[DELETREO] Error cargando modelo: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Modelo de reconocimiento no disponible")

    keypoints = _extraer_keypoints(solicitud.frames)

    if len(keypoints) < MIN_FRAMES_CON_MANO:
        return _respuesta_error(
            f"Frames con mano insuficientes ({len(keypoints)}/{MIN_FRAMES_CON_MANO})"
        )

    try:
        resultado_secuencia = reconocedor._resultado_desde_keypoints(keypoints)
        if resultado_secuencia.frames_detectados < MIN_FRAMES_CON_MANO:
            return _respuesta_error(
                f"Frames detectados insuficientes "
                f"({resultado_secuencia.frames_detectados}/{MIN_FRAMES_CON_MANO})"
            )
        tensor = reconocedor._tensor_desde_resultado(resultado_secuencia)
        sena, confianza, detalles = reconocedor.predecir(tensor, "ESTATICA", None)
    except Exception as e:
        logger.error(f"[DELETREO] Error en inferencia: {e}", exc_info=True)
        return _respuesta_error("Error procesando la seña")

    detalles = detalles or {}
    if not sena or sena == "desconocido":
        sena = ""
        confianza = 0.0

    confianza = max(0.0, min(1.0, float(confianza)))
    es_letra = bool(sena) and len(sena) == 1 and sena.isalpha()

    buffer = BufferLetras(solicitud.session_id)
    timestamp_actual = time.time()

    if es_letra:
        buffer.agregar(sena, confianza, timestamp_actual)

    palabra_actual = buffer.obtener_palabra_actual()
    letras_detectadas = list(palabra_actual)
    palabra_sugerida = ""
    fin_de_palabra = False
    alternativas_respuesta: List[dict] = []

    pausa_ms = buffer.tiempo_desde_ultima_letra() * 1000
    if palabra_actual and detectar_fin_de_palabra(int(pausa_ms)):
        palabra_cerrada = buffer.cerrar_palabra()
        fin_de_palabra = True
        letras_detectadas = list(palabra_cerrada)
        palabra_actual = palabra_cerrada

        if palabra_cerrada:
            composicion = componer_palabra(list(palabra_cerrada), DICCIONARIO)
            palabra_sugerida = composicion.palabra_sugerida
            alternativas_respuesta = [
                {"palabra": alt[0], "confianza": round(float(alt[2]), 3)}
                for alt in composicion.alternativas
            ]
    elif len(palabra_actual) >= MIN_LETRAS_PARA_SUGERIR:
        composicion = componer_palabra(list(palabra_actual), DICCIONARIO)
        palabra_sugerida = composicion.palabra_sugerida
        if composicion.alternativas:
            alternativas_respuesta = [
                {"palabra": alt[0], "confianza": round(float(alt[2]), 3)}
                for alt in composicion.alternativas
            ]

    sena_esperada_norm = (
        solicitud.sena_esperada.strip().upper() if solicitud.sena_esperada else None
    )
    coincide_con_esperada: Optional[bool] = None
    if sena_esperada_norm and sena:
        coincide_con_esperada = sena.upper() == sena_esperada_norm

    logger.info(
        f"[DELETREO] user={usuario_actual.id} session={solicitud.session_id} "
        f"modelo={modelo_id} sena={sena!r} conf={confianza:.2f} "
        f"palabra={palabra_actual!r} fin_palabra={fin_de_palabra} "
        f"pausa_ms={int(pausa_ms)}"
    )

    return {
        "exito": True,
        "mensaje": "OK",
        "letras_detectadas": letras_detectadas,
        "palabra_actual": palabra_actual,
        "palabra_sugerida": palabra_sugerida,
        "fin_de_palabra": fin_de_palabra,
        "confianza_global": round(confianza, 3),
        "alternativas": alternativas_respuesta,
        "coincide_con_esperada": coincide_con_esperada,
    }


@router.post("/deletreo/reset")
def reset_deletreo(
    solicitud: ResetDeletreo,
    usuario_actual: Usuario = Depends(requiere_permiso("deletreo.usar")),
):
    buffer = BufferLetras(solicitud.session_id)
    buffer.reset()

    logger.info(
        f"[DELETREO] Reset session={solicitud.session_id} user={usuario_actual.id}"
    )

    return {
        "exito": True,
        "mensaje": "Buffer de deletreo limpiado",
    }


@router.get("/deletreo/estado/{session_id}")
def estado_deletreo(
    session_id: str,
    usuario_actual: Usuario = Depends(requiere_permiso("deletreo.usar")),
):
    buffer = BufferLetras(session_id)
    palabra = buffer.obtener_palabra_actual()

    return {
        "exito": True,
        "session_id": session_id,
        "palabra_actual": palabra,
        "letras": list(palabra),
        "tiempo_inactivo_ms": int(buffer.tiempo_desde_ultima_letra() * 1000),
        "diccionario_cargado": len(DICCIONARIO),
    }