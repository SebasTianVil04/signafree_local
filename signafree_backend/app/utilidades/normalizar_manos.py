import os
import re
import json
import logging
from pathlib import Path
from typing import List, Optional

import numpy as np

logger = logging.getLogger(__name__)

UMBRAL_DOS_MANOS = 0.3
FEATURES_POR_MANO = 63
INDICE_MUNECA = 0
INDICE_REFERENCIA_ESCALA = 9
RATIO_MOVIMIENTO_DOMINANTE = 1.5

PATRON_UNA_MANO = re.compile(r"^[A-ZÑ]$")
RUTA_REGISTRO_UNA_MANO = Path(os.getenv("SENAS_UNA_MANO_RUTA", "catalogos/senas_una_mano.json"))

_cache_registro = {"mtime": None, "una": frozenset(), "dos": frozenset()}


def _canonica(nombre: Optional[str]) -> str:
    return " ".join(str(nombre or "").strip().upper().split())


def _leer_registro():
    try:
        mtime = RUTA_REGISTRO_UNA_MANO.stat().st_mtime
    except OSError:
        _cache_registro.update({"mtime": None, "una": frozenset(), "dos": frozenset()})
        return _cache_registro["una"], _cache_registro["dos"]

    if _cache_registro["mtime"] == mtime:
        return _cache_registro["una"], _cache_registro["dos"]

    una, dos = frozenset(), frozenset()
    try:
        with open(RUTA_REGISTRO_UNA_MANO, "r", encoding="utf-8") as f:
            datos = json.load(f)
        if isinstance(datos, dict):
            una = frozenset(_canonica(s) for s in datos.get("senas", []) if _canonica(s))
            dos = frozenset(_canonica(s) for s in datos.get("dos_manos", []) if _canonica(s))
        elif isinstance(datos, list):
            una = frozenset(_canonica(s) for s in datos if _canonica(s))
    except Exception as e:
        logger.warning(f"No se pudo leer {RUTA_REGISTRO_UNA_MANO}: {e}")

    _cache_registro.update({"mtime": mtime, "una": una, "dos": dos})
    return una, dos


def listar_senas_una_mano() -> List[str]:
    return sorted(_leer_registro()[0])


def listar_senas_dos_manos() -> List[str]:
    return sorted(_leer_registro()[1])


def es_sena_una_mano(nombre: Optional[str]) -> bool:
    texto = _canonica(nombre)
    if not texto:
        return False
    if PATRON_UNA_MANO.fullmatch(texto):
        return True
    return texto in _leer_registro()[0]


def es_sena_dos_manos(nombre: Optional[str]) -> bool:
    texto = _canonica(nombre)
    if not texto or PATRON_UNA_MANO.fullmatch(texto):
        return False
    una, dos = _leer_registro()
    return texto in dos and texto not in una


def _slot_dominante(manos: np.ndarray, p0: np.ndarray, p1: np.ndarray) -> int:
    if not bool((p0 & p1).any()):
        return 0

    movimientos = []
    for slot, presente in enumerate((p0, p1)):
        pares = presente[:-1] & presente[1:]
        if not bool(pares.any()):
            movimientos.append(0.0)
            continue
        delta = np.linalg.norm(manos[1:, slot, :, :2] - manos[:-1, slot, :, :2], axis=2).mean(axis=1)
        tam = np.linalg.norm(
            manos[:, slot, INDICE_REFERENCIA_ESCALA, :2] - manos[:, slot, INDICE_MUNECA, :2], axis=1
        )
        ref = float(tam[presente].mean())
        if ref < 1e-5:
            ref = 1.0
        movimientos.append(float(delta[pares].sum()) / ref)

    if movimientos[1] > movimientos[0] * RATIO_MOVIMIENTO_DOMINANTE + 1e-6:
        return 1
    return 0


def normalizar_keypoints(
    secuencia: np.ndarray,
    forzar_una_mano: bool = False,
    forzar_dos_manos: bool = False,
) -> np.ndarray:
    seq = np.asarray(secuencia, dtype=np.float32)
    if seq.ndim != 2 or seq.shape[1] != 126:
        return seq

    p0 = np.any(seq[:, :FEATURES_POR_MANO] != 0, axis=1)
    p1 = np.any(seq[:, FEATURES_POR_MANO:] != 0, axis=1)
    con_mano = int((p0 | p1).sum())

    if con_mano == 0:
        return seq

    if forzar_una_mano:
        es_dos_manos = False
    elif forzar_dos_manos:
        es_dos_manos = True
    else:
        simultaneos = int((p0 & p1).sum())
        es_dos_manos = (simultaneos / con_mano) > UMBRAL_DOS_MANOS

    manos = seq.reshape(len(seq), 2, 21, 3)

    if es_dos_manos:
        usadas = np.stack([p0, p1], axis=1)
    elif _slot_dominante(manos, p0, p1) == 1:
        usadas = np.stack([p0 & ~p1, p1], axis=1)
    else:
        usadas = np.stack([p0, p1 & ~p0], axis=1)

    tamanos = np.linalg.norm(
        manos[:, :, INDICE_REFERENCIA_ESCALA, :2] - manos[:, :, INDICE_MUNECA, :2], axis=2
    )
    tamanos_usados = tamanos[usadas]
    escala = float(tamanos_usados.mean()) if tamanos_usados.size else 1.0
    if escala < 1e-5:
        escala = 1.0

    munecas = manos[:, :, INDICE_MUNECA, :2][usadas]
    origen = munecas.mean(axis=0)

    manos_norm = manos.copy()
    manos_norm[:, :, :, :2] = (manos[:, :, :, :2] - origen) / escala
    manos_norm[:, :, :, 2] = manos[:, :, :, 2] / escala

    resultado = np.zeros_like(seq)

    if es_dos_manos:
        for slot in range(2):
            sel = usadas[:, slot]
            inicio = slot * FEATURES_POR_MANO
            resultado[sel, inicio:inicio + FEATURES_POR_MANO] = manos_norm[sel, slot].reshape(-1, FEATURES_POR_MANO)
    else:
        sel0 = usadas[:, 0]
        resultado[sel0, :FEATURES_POR_MANO] = manos_norm[sel0, 0].reshape(-1, FEATURES_POR_MANO)

        sel1 = usadas[:, 1]
        espejo = manos_norm[sel1, 1].copy()
        espejo[:, :, 0] = -espejo[:, :, 0]
        resultado[sel1, :FEATURES_POR_MANO] = espejo.reshape(-1, FEATURES_POR_MANO)

    return resultado.astype(np.float32)


def normalizar_para_sena(secuencia: np.ndarray, nombre_sena: Optional[str] = None) -> np.ndarray:
    return normalizar_keypoints(
        secuencia,
        forzar_una_mano=es_sena_una_mano(nombre_sena),
        forzar_dos_manos=es_sena_dos_manos(nombre_sena),
    )


def normalizar_una_mano(secuencia: np.ndarray) -> np.ndarray:
    return normalizar_keypoints(secuencia, forzar_una_mano=True)