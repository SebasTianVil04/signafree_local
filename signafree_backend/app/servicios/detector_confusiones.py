import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple, Union

UMBRAL_CONFUSION_DEFECTO = 0.15


class MetaConfusionError(ValueError):
    pass


@dataclass(frozen=True)
class ConfusionPar:
    clase_origen: str
    clase_confundida: str
    frecuencia: float
    severidad: float
    conteo: int = 0
    total_origen: int = 0

    def a_dict(self) -> Dict[str, Any]:
        return {
            "clase_origen": self.clase_origen,
            "clase_confundida": self.clase_confundida,
            "frecuencia": round(self.frecuencia, 4),
            "severidad": round(self.severidad, 4),
            "conteo": self.conteo,
            "total_origen": self.total_origen,
        }


def _normalizar(nombre: Any) -> str:
    return " ".join(str(nombre).strip().split())


def cargar_meta(meta_json_path: Union[str, Path]) -> Dict[str, Any]:
    ruta = Path(meta_json_path)
    if not ruta.is_file():
        raise FileNotFoundError(f"No existe el archivo de metadatos: {ruta}")
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except ValueError as e:
        raise MetaConfusionError(f"El .meta.json no es un JSON válido: {e}")
    if not isinstance(meta, dict):
        raise MetaConfusionError("El .meta.json no tiene la estructura esperada")
    return meta


def _extraer_datos(meta: Mapping[str, Any]) -> Tuple[List[str], List[List[int]], Dict[str, Any]]:
    resultados = meta.get("resultados") or {}
    dataset = meta.get("dataset") or {}

    clases = meta.get("clases") or dataset.get("clases")
    matriz = meta.get("matriz_confusion") or resultados.get("matriz_confusion")
    accuracy = meta.get("accuracy_por_clase") or resultados.get("accuracy_por_clase") or {}

    if not clases or not isinstance(clases, list):
        raise MetaConfusionError("El .meta.json no contiene la lista de clases")
    if not matriz or not isinstance(matriz, list):
        raise MetaConfusionError(
            "El .meta.json no contiene 'matriz_confusion'. Los modelos entrenados antes de este "
            "cambio solo la guardan dentro del .pth; hay que reentrenar para generarla."
        )
    if not isinstance(accuracy, dict):
        accuracy = {}

    n = len(clases)
    if len(matriz) != n:
        raise MetaConfusionError(f"La matriz tiene {len(matriz)} filas y hay {n} clases")

    filas: List[List[int]] = []
    for i, fila in enumerate(matriz):
        if not isinstance(fila, list) or len(fila) != n:
            raise MetaConfusionError(f"La fila {i} de la matriz no tiene {n} columnas")
        try:
            valores = [int(round(float(v))) for v in fila]
        except (TypeError, ValueError):
            raise MetaConfusionError(f"La fila {i} de la matriz contiene valores no numéricos")
        if any(v < 0 for v in valores):
            raise MetaConfusionError(f"La fila {i} de la matriz contiene valores negativos")
        filas.append(valores)

    return [str(c) for c in clases], filas, accuracy


def _accuracy_clase(clase: str, accuracy: Mapping[str, Any], aciertos: int, total: int) -> float:
    valor = accuracy.get(clase)
    try:
        acc = float(valor)
    except (TypeError, ValueError):
        acc = aciertos / total
    if acc != acc:
        acc = aciertos / total
    return max(0.0, min(1.0, acc))


def detectar_confusiones_desde_meta(meta: Mapping[str, Any],
                                    umbral: float = UMBRAL_CONFUSION_DEFECTO) -> List[ConfusionPar]:
    if not 0.0 <= umbral < 1.0:
        raise ValueError("El umbral debe estar en el rango [0, 1)")

    clases, matriz, accuracy = _extraer_datos(meta)
    pares: List[ConfusionPar] = []

    for i, origen in enumerate(clases):
        fila = matriz[i]
        total = sum(fila)
        if total <= 0:
            continue

        acc = _accuracy_clase(origen, accuracy, fila[i], total)

        for j, destino in enumerate(clases):
            if i == j or fila[j] <= 0:
                continue
            frecuencia = fila[j] / total
            if frecuencia > umbral:
                pares.append(ConfusionPar(
                    clase_origen=origen,
                    clase_confundida=destino,
                    frecuencia=frecuencia,
                    severidad=frecuencia * (1 - acc),
                    conteo=fila[j],
                    total_origen=total,
                ))

    pares.sort(key=lambda p: (-p.severidad, -p.frecuencia, p.clase_origen, p.clase_confundida))
    return pares


def detectar_confusiones(meta_json_path: Union[str, Path],
                         umbral: float = UMBRAL_CONFUSION_DEFECTO) -> List[ConfusionPar]:
    return detectar_confusiones_desde_meta(cargar_meta(meta_json_path), umbral)

