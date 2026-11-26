import os
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional

import numpy as np

FEATURES_POR_MANO = 63
NUM_MANOS = 2
NUM_PUNTOS = 21
FEATURES_TOTALES = FEATURES_POR_MANO * NUM_MANOS
INDICE_MUNECA = 0
CENTRO_IMAGEN = 0.5
UMBRAL_POSICION_CONSERVADA = 1e-4

PROB_ESPACIAL = 0.6
PROB_ESCALA_SUAVE = 0.30
PROB_ESCALA_Z = 0.05
ESCALA_SUAVE = (0.95, 1.05)
RANGO_DISTANCIA_DEFECTO = (0.90, 1.10)
TRASLACION_MAX_DEFECTO = 0.04
ROTACION_MAX_DEFECTO = 12.0
RUIDO_DEFECTO = 0.02
PROB_DETECCION_IMPERFECTA_DEFECTO = 0.0
RANGO_Z_ESTATICA = (0.98, 1.02)
RANGO_Z_DINAMICA = (0.95, 1.05)
INTENSIDAD_DEFECTO = 0.5
PROB_TEMPORAL = 0.5
AMPLITUD_TIEMPO_MAX = 0.12


def _leer_probabilidad(nombre: str, defecto: float) -> float:
    try:
        valor = float(os.getenv(nombre, defecto))
    except (TypeError, ValueError):
        return defecto
    return min(1.0, max(0.0, valor))


PROB_DISTANCIA_DEFECTO = _leer_probabilidad("AUGMENTATION_PROB_DISTANCIA", 0.30)


@dataclass(frozen=True)
class Transformacion:
    giro_grados: float = 0.0
    escala: float = 1.0
    dx: float = 0.0
    dy: float = 0.0
    escala_z: float = 1.0


TRANSFORMACIONES_ROBUSTEZ: Dict[str, Transformacion] = {
    "original": Transformacion(),
    "lejos": Transformacion(escala=0.85),
    "muy_lejos": Transformacion(escala=0.75),
    "desplazada_izquierda": Transformacion(dx=-0.05),
    "desplazada_derecha": Transformacion(dx=0.05),
    "lejos_en_esquina": Transformacion(escala=0.85, dx=0.06, dy=0.06),
}


def descripcion_aumento() -> Dict[str, Any]:
    return {
        "nivel": "moderado",
        "intensidad_defecto": INTENSIDAD_DEFECTO,
        "prob_espacial": PROB_ESPACIAL,
        "prob_distancia": PROB_DISTANCIA_DEFECTO,
        "rango_distancia": list(RANGO_DISTANCIA_DEFECTO),
        "escala_suave": list(ESCALA_SUAVE),
        "traslacion_max": TRASLACION_MAX_DEFECTO,
        "rotacion_max_grados": ROTACION_MAX_DEFECTO,
        "ruido_por_punto": RUIDO_DEFECTO,
        "prob_deteccion_imperfecta": PROB_DETECCION_IMPERFECTA_DEFECTO,
        "rango_z_estatica": list(RANGO_Z_ESTATICA),
        "rango_z_dinamica": list(RANGO_Z_DINAMICA),
        "prob_deformacion_temporal": PROB_TEMPORAL,
        "amplitud_deformacion_temporal": AMPLITUD_TIEMPO_MAX,
    }


def _forma_valida(secuencia: np.ndarray) -> bool:
    return secuencia.ndim == 2 and secuencia.shape[1] == FEATURES_TOTALES


def _vista_manos(secuencia: np.ndarray) -> np.ndarray:
    return secuencia.reshape(secuencia.shape[0], NUM_MANOS, NUM_PUNTOS, 3)


def _copia(secuencia: np.ndarray) -> np.ndarray:
    return np.array(secuencia, dtype=np.float32, order="C", copy=True)


def mascara_presencia(manos: np.ndarray) -> np.ndarray:
    return np.any(manos != 0, axis=(2, 3))


def posicion_conservada(manos: np.ndarray, presencia: np.ndarray) -> bool:
    if not presencia.any():
        return False
    munecas = manos[:, :, INDICE_MUNECA, :2][presencia]
    return bool(np.abs(munecas).max() > UMBRAL_POSICION_CONSERVADA)


def _escalar_transformacion(t: Transformacion, factor: float) -> Transformacion:
    factor = max(0.0, min(1.0, float(factor)))
    return Transformacion(
        giro_grados=t.giro_grados * factor,
        escala=1.0 + (t.escala - 1.0) * factor,
        dx=t.dx * factor,
        dy=t.dy * factor,
        escala_z=1.0 + (t.escala_z - 1.0) * factor,
    )


def deformar_tiempo(
    secuencia: np.ndarray,
    rng: np.random.Generator,
    amplitud_max: float = AMPLITUD_TIEMPO_MAX,
) -> np.ndarray:
    resultado = _copia(secuencia)
    n = resultado.shape[0]
    if n < 3 or amplitud_max <= 0:
        return resultado

    amplitud = float(rng.uniform(-amplitud_max, amplitud_max))
    u = np.linspace(0.0, 1.0, n)
    u_deformado = u + amplitud * np.sin(np.pi * u)
    indices = np.clip(np.rint(u_deformado * (n - 1)).astype(int), 0, n - 1)
    return resultado[indices]


def aplicar_transformacion(
    secuencia: np.ndarray,
    transformacion: Transformacion,
    rng: Optional[np.random.Generator] = None,
    ruido: float = 0.0,
) -> np.ndarray:
    resultado = _copia(secuencia)
    if not _forma_valida(resultado) or resultado.shape[0] == 0:
        return resultado
    if transformacion == Transformacion() and ruido <= 0:
        return resultado

    manos = _vista_manos(resultado)
    presencia = mascara_presencia(manos)
    if not presencia.any():
        return resultado

    absoluta = posicion_conservada(manos, presencia)
    xy = manos[..., :2].copy()

    angulo = np.deg2rad(transformacion.giro_grados)
    cos_a, sin_a = float(np.cos(angulo)), float(np.sin(angulo))

    if absoluta:
        pivote = xy[presencia].reshape(-1, 2).mean(axis=0)
    else:
        pivote = np.zeros(2, dtype=np.float32)

    relativo = xy - pivote
    rotado = np.stack(
        (
            relativo[..., 0] * cos_a - relativo[..., 1] * sin_a,
            relativo[..., 0] * sin_a + relativo[..., 1] * cos_a,
        ),
        axis=-1,
    )

    if absoluta:
        centro = np.array([CENTRO_IMAGEN, CENTRO_IMAGEN], dtype=np.float32)
        desplazamiento = np.array([transformacion.dx, transformacion.dy], dtype=np.float32)
        nuevo = centro + transformacion.escala * (rotado + pivote - centro) + desplazamiento
    else:
        nuevo = transformacion.escala * rotado

    manos[..., :2] = np.where(presencia[:, :, None, None], nuevo, xy)
    manos[..., 2] = np.where(
        presencia[:, :, None],
        manos[..., 2] * transformacion.escala * transformacion.escala_z,
        manos[..., 2],
    )

    if ruido > 0 and rng is not None:
        ruido_puntos = rng.normal(0.0, ruido, manos.shape).astype(np.float32)
        manos += ruido_puntos * presencia[:, :, None, None]

    return resultado


def muestrear_transformacion(config: Mapping[str, Any], rng: np.random.Generator) -> Transformacion:
    rotacion_max = float(config.get("augmentation_rotation", ROTACION_MAX_DEFECTO))
    permite_zoom = bool(config.get("permite_zoom", True))
    permite_traslacion = bool(config.get("permite_traslacion", True))
    prob_distancia = float(config.get("augmentation_prob_distancia", PROB_DISTANCIA_DEFECTO))
    rango_distancia = tuple(config.get("augmentation_rango_distancia", RANGO_DISTANCIA_DEFECTO))
    traslacion_max = float(config.get("augmentation_traslacion_max", TRASLACION_MAX_DEFECTO))

    giro = float(rng.uniform(-rotacion_max, rotacion_max))

    escala = 1.0
    if permite_zoom:
        if rng.random() < prob_distancia:
            escala = float(rng.uniform(rango_distancia[0], rango_distancia[1]))
        elif rng.random() < PROB_ESCALA_SUAVE:
            escala = float(rng.uniform(ESCALA_SUAVE[0], ESCALA_SUAVE[1]))

    dx = dy = 0.0
    if permite_traslacion and rng.random() < prob_distancia:
        dx = float(rng.uniform(-traslacion_max, traslacion_max))
        dy = float(rng.uniform(-traslacion_max, traslacion_max))

    escala_z = 1.0
    if rng.random() < PROB_ESCALA_Z:
        rango_z = config.get("augmentation_escala_z")
        if rango_z is None:
            rango_z = RANGO_Z_ESTATICA if config.get("tipo_detectado") == "ESTATICA" else RANGO_Z_DINAMICA
        escala_z = float(rng.uniform(rango_z[0], rango_z[1]))

    return Transformacion(giro, escala, dx, dy, escala_z)


def aplicar_aumento(
    secuencia: np.ndarray,
    config: Mapping[str, Any],
    rng: np.random.Generator,
) -> np.ndarray:
    intensidad = float(config.get("augmentation_intensidad", INTENSIDAD_DEFECTO))
    intensidad = max(0.0, min(1.0, intensidad))

    if intensidad <= 0.0:
        return _copia(secuencia)

    transformacion = _escalar_transformacion(
        muestrear_transformacion(config, rng), intensidad
    )
    ruido = float(config.get("augmentation_ruido", RUIDO_DEFECTO)) * intensidad

    if rng.random() >= PROB_ESPACIAL:
        transformacion = Transformacion(escala_z=transformacion.escala_z)
        ruido = 0.0

    return aplicar_transformacion(secuencia, transformacion, rng, ruido)