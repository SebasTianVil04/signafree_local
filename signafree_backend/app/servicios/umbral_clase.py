import json
import os
import threading
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple

ENV_UMBRAL_POR_CLASE = "ENABLE_UMBRAL_POR_CLASE"
UMBRAL_DEFECTO = 0.30
UMBRAL_MINIMO = 0.25
UMBRAL_MAXIMO = 0.55
PENDIENTE_UMBRAL = 0.4

_VALORES_FALSOS = {"0", "false", "no", "off", "n", "f"}

_cache_umbrales: Dict[str, Tuple[float, Dict[str, float]]] = {}
_lock_cache = threading.Lock()


def umbral_habilitado() -> bool:
    valor = os.getenv(ENV_UMBRAL_POR_CLASE, "true")
    return str(valor).strip().lower() not in _VALORES_FALSOS


def clave_clase(nombre: Any) -> str:
    return " ".join(str(nombre).strip().upper().split())


def umbral_para_accuracy(accuracy: float) -> float:
    acc = max(0.0, min(1.0, float(accuracy)))
    bruto = UMBRAL_DEFECTO + (1 - acc) * PENDIENTE_UMBRAL
    return round(max(UMBRAL_MINIMO, min(UMBRAL_MAXIMO, bruto)), 3)


def calcular_umbral_por_clase(accuracy_por_clase: Mapping[str, float]) -> Dict[str, float]:
    return {clase: umbral_para_accuracy(acc) for clase, acc in accuracy_por_clase.items()}


def _a_umbral_valido(valor: Any) -> Optional[float]:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    if not 0.0 < numero <= 1.0:
        return None
    return numero


def _leer_umbrales(ruta: str) -> Dict[str, float]:
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            meta = json.load(f)
        bruto = (meta.get("resultados") or {}).get("umbral_por_clase") or {}
        if not isinstance(bruto, dict):
            return {}
    except (OSError, ValueError, AttributeError):
        return {}

    umbrales: Dict[str, float] = {}
    for clase, valor in bruto.items():
        numero = _a_umbral_valido(valor)
        if numero is not None:
            umbrales[clave_clase(clase)] = numero
    return umbrales


def cargar_umbrales(ruta_meta: Optional[Any]) -> Dict[str, float]:
    if not ruta_meta:
        return {}
    ruta = str(ruta_meta)
    try:
        mtime = os.path.getmtime(ruta)
    except OSError:
        return {}

    with _lock_cache:
        guardado = _cache_umbrales.get(ruta)
        if guardado and guardado[0] == mtime:
            return guardado[1]

    umbrales = _leer_umbrales(ruta)

    with _lock_cache:
        _cache_umbrales[ruta] = (mtime, umbrales)
    return umbrales


def limpiar_cache_umbrales() -> None:
    with _lock_cache:
        _cache_umbrales.clear()


def combinar_umbrales(lista: Iterable[Mapping[str, float]]) -> Dict[str, float]:
    combinado: Dict[str, float] = {}
    for umbrales in lista:
        for clase, valor in umbrales.items():
            if clase not in combinado or valor > combinado[clase]:
                combinado[clase] = valor
    return combinado


def resolver_umbral(umbrales: Optional[Mapping[str, float]], sena: Any) -> float:
    if not umbrales:
        return UMBRAL_DEFECTO
    return float(umbrales.get(clave_clase(sena), UMBRAL_DEFECTO))


def supera_umbral(umbrales: Optional[Mapping[str, float]], sena: Any,
                  confianza: float) -> Tuple[bool, float]:
    umbral = resolver_umbral(umbrales, sena)
    return float(confianza) >= umbral, umbral