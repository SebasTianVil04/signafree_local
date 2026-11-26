import numpy as np
from typing import List

UMBRAL_CONFIANZA_BAJA = 0.5
FRAMES_CONFIANZA_BAJA = 3
UMBRAL_DELTA_LANDMARKS = 0.15
UMBRAL_VARIANZA_PAUSA = 0.005


def detectar_fin_de_letra(confianza_buffer: List[float], landmarks_buffer: List[np.ndarray]) -> bool:
    if len(confianza_buffer) < FRAMES_CONFIANZA_BAJA:
        return False
    if all(c < UMBRAL_CONFIANZA_BAJA for c in confianza_buffer[-FRAMES_CONFIANZA_BAJA:]):
        return True
    if len(landmarks_buffer) >= 2:
        delta = np.linalg.norm(landmarks_buffer[-1] - landmarks_buffer[-2])
        if delta > UMBRAL_DELTA_LANDMARKS:
            return True
    if len(landmarks_buffer) >= 5:
        ultimos_5 = np.array(landmarks_buffer[-5:])
        if np.var(ultimos_5) < UMBRAL_VARIANZA_PAUSA:
            return True
    return False


def detectar_fin_de_palabra(pausa_ms: int) -> bool:
    return pausa_ms > 1500