import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np

from app.servicios.umbral_clase import calcular_umbral_por_clase

ESQUEMA_METADATOS = 1
ENV_MODO = "MODO_ENTRENAMIENTO"
ETIQUETA_TODAS = "ALL"

NOTA_UNIDADES = (
    "El modelo es una LSTM sobre keypoints de manos, no un modelo de lenguaje: no existen tokens. "
    "La unidad equivalente es el frame (timestep) de una secuencia. 'frames_vistos' cuenta "
    "secuencias x frames_por_secuencia; 'timesteps_lstm' cuenta los pasos que realmente "
    "procesa la LSTM (la rama estática solo usa los frames centrales). El tamaño del modelo "
    "se reporta aparte en 'parametros'."
)


class ModoEntrenamiento(str, Enum):
    MULTI_MODELO = "multi_modelo"
    MODELO_UNICO = "modelo_unico"


def resolver_modo(modo: Optional[str] = None) -> ModoEntrenamiento:
    valor = modo or os.getenv(ENV_MODO) or ModoEntrenamiento.MODELO_UNICO.value
    if isinstance(valor, ModoEntrenamiento):
        return valor
    try:
        return ModoEntrenamiento(str(valor).strip().lower())
    except ValueError:
        validos = ", ".join(m.value for m in ModoEntrenamiento)
        raise ValueError(f"Modo de entrenamiento inválido: {valor!r}. Válidos: {validos}")


@dataclass(frozen=True)
class GrupoEntrenamiento:
    etiqueta: str
    categoria_ids: Tuple[int, ...]


def construir_grupos(
    modo: ModoEntrenamiento,
    categoria_ids: Iterable[int],
    nombres: Optional[Dict[int, str]] = None,
) -> List[GrupoEntrenamiento]:
    ids = list(dict.fromkeys(int(c) for c in categoria_ids))
    if not ids:
        raise ValueError("Se requiere al menos una categoría para entrenar")

    if modo is ModoEntrenamiento.MODELO_UNICO:
        return [GrupoEntrenamiento(ETIQUETA_TODAS, tuple(ids))]

    nombres = nombres or {}
    return [GrupoEntrenamiento(nombres.get(i) or f"categoria_{i}", (i,)) for i in ids]


def slug(texto: str) -> str:
    t = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_") or "sin_nombre"


def huella_dataset(muestras: Iterable[Tuple[int, str]], version_extractor: Any) -> str:
    h = hashlib.sha256()
    h.update(f"extractor={version_extractor}\n".encode("utf-8"))
    for linea in sorted(f"{int(i)}:{s}" for i, s in muestras):
        h.update((linea + "\n").encode("utf-8"))
    return h.hexdigest()


def sha256_archivo(ruta: Any, bloque: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        while True:
            datos = f.read(bloque)
            if not datos:
                break
            h.update(datos)
    return h.hexdigest()


_RAMA_ESTATICA = {"lstm_estatico", "temporal_attention_estatico", "classifier_estatico"}
_RAMA_DINAMICA = {"lstm_dinamico", "temporal_attention", "classifier_dinamico"}


def resumen_parametros(model: Any, tipos_senas: Dict[str, str]) -> Dict[str, Any]:
    usa_estatica = any(t == "ESTATICA" for t in tipos_senas.values())
    usa_dinamica = any(t != "ESTATICA" for t in tipos_senas.values())

    total = entrenables = con_gradiente = 0
    por_rama = {"estatica": 0, "dinamica": 0, "compartidos": 0}

    for nombre, p in model.named_parameters():
        n = int(p.numel())
        raiz = nombre.split(".", 1)[0]
        total += n
        if p.requires_grad:
            entrenables += n

        if raiz in _RAMA_ESTATICA:
            por_rama["estatica"] += n
            activa = usa_estatica
        elif raiz in _RAMA_DINAMICA:
            por_rama["dinamica"] += n
            activa = usa_dinamica
        else:
            por_rama["compartidos"] += n
            activa = True

        if p.requires_grad and activa:
            con_gradiente += n

    return {
        "totales": total,
        "entrenables": entrenables,
        "congelados": total - entrenables,
        "entrenables_con_gradiente_en_este_modelo": con_gradiente,
        "por_rama": por_rama,
        "ramas_activas": {"estatica": usa_estatica, "dinamica": usa_dinamica},
    }


class ContadorUnidades:

    def __init__(self, num_frames: int, frames_estaticos: int):
        self.num_frames = int(num_frames)
        self.frames_estaticos = min(int(frames_estaticos), self.num_frames)
        self._tot = {s: self._vacio() for s in ("train", "val")}
        self._mejor: Optional[Dict[str, Any]] = None
        self.epocas_ejecutadas = 0

    @staticmethod
    def _vacio() -> Dict[str, int]:
        return {"secuencias_vistas": 0, "frames_vistos": 0, "timesteps_lstm": 0}

    def registrar(self, split: str, tipos_batch: Iterable[str]) -> None:
        tipos = list(tipos_batch)
        n = len(tipos)
        estaticas = sum(1 for t in tipos if t == "ESTATICA")
        a = self._tot[split]
        a["secuencias_vistas"] += n
        a["frames_vistos"] += n * self.num_frames
        a["timesteps_lstm"] += estaticas * self.frames_estaticos + (n - estaticas) * self.num_frames

    def cerrar_epoca(self, epoca: int) -> None:
        self.epocas_ejecutadas = int(epoca)

    def marcar_mejor(self, epoca: int) -> None:
        self._mejor = {"epoca": int(epoca), **{s: dict(v) for s, v in self._tot.items()}}

    def resumen(self) -> Dict[str, Any]:
        return {
            "nota": NOTA_UNIDADES,
            "frames_por_secuencia": self.num_frames,
            "timesteps_rama_estatica": self.frames_estaticos,
            "epocas_ejecutadas": self.epocas_ejecutadas,
            "total_ejecutado": {s: dict(v) for s, v in self._tot.items()},
            "hasta_mejor_epoca": self._mejor,
            "test": None,
        }


def _json_default(o: Any) -> Any:
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, Path):
        return str(o)
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if isinstance(o, datetime):
        return o.isoformat()
    raise TypeError(f"No serializable a JSON: {type(o).__name__}")


def ruta_metadatos(ruta_checkpoint: Any) -> Path:
    return Path(ruta_checkpoint).with_suffix(".meta.json")


def construir_metadatos(
    *,
    nombre_modelo: str,
    version_modelo: str,
    arquitectura: str,
    ruta_checkpoint: Any,
    modo: str,
    etiqueta: str,
    categoria_ids: Iterable[int],
    seed: int,
    hiperparametros: Dict[str, Any],
    dataset: Dict[str, Any],
    parametros: Dict[str, Any],
    unidades: Dict[str, Any],
    resultados: Dict[str, Any],
    entorno: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    ruta = Path(ruta_checkpoint)
    resultados = {
        **resultados,
        "umbral_por_clase": calcular_umbral_por_clase(resultados.get("accuracy_por_clase") or {}),
    }
    return {
        "esquema_version": ESQUEMA_METADATOS,
        "fecha_entrenamiento": datetime.now().isoformat(),
        "modelo": {
            "nombre": nombre_modelo,
            "version": version_modelo,
            "arquitectura": arquitectura,
            "ruta_checkpoint": str(ruta),
            "sha256_checkpoint": sha256_archivo(ruta),
            "tamano_mb": round(ruta.stat().st_size / (1024 ** 2), 3),
        },
        "alcance": {
            "modo": modo,
            "categoria": etiqueta,
            "categoria_ids": [int(c) for c in categoria_ids],
        },
        "seed": int(seed),
        "dataset": dataset,
        "parametros": parametros,
        "unidades_entrenamiento": unidades,
        "hiperparametros": hiperparametros,
        "resultados": resultados,
        "entorno": entorno or {},
    }


def escribir_metadatos(ruta_checkpoint: Any, metadatos: Dict[str, Any]) -> Path:
    destino = ruta_metadatos(ruta_checkpoint)
    tmp = destino.with_name(destino.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(metadatos, f, indent=2, ensure_ascii=False, default=_json_default)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, destino)
    return destino