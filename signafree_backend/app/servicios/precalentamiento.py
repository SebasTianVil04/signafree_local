import time
import logging
import threading
from typing import Any, Dict, List, Optional

import numpy as np
from sqlalchemy.orm import Session

from ..modelos.entrenamiento import ModeloIA
from ..servicios.gestor_reconocimiento import (
    obtener_reconocedor,
    obtener_reconocedor_por_modelo,
)
from ..utilidades.normalizar_manos import normalizar_keypoints

logger = logging.getLogger(__name__)

FEATURES_TOTALES = 126
MIN_FRAMES_CON_MANO = 4
TIPOS_SENA = ("ESTATICA", "DINAMICA")
PASADAS_CALENTAMIENTO = 2

_lock_precalentamiento = threading.Lock()
_ultimo_resultado: Dict[str, Any] = {}
# Categorías (None = global) ya calentadas en ESTE proceso worker.
_categorias_calentadas: set = set()


def _secuencia_sintetica(num_frames: int = 20) -> List[np.ndarray]:
    rng = np.random.default_rng(7)
    base = np.zeros(FEATURES_TOTALES, dtype=np.float32)
    for j in range(21):
        base[j * 3] = 0.40 + 0.015 * (j % 5) + 0.01 * (j // 5)
        base[j * 3 + 1] = 0.75 - 0.025 * j
        base[j * 3 + 2] = -0.002 * j
    return [
        base + rng.normal(0.0, 0.002, FEATURES_TOTALES).astype(np.float32)
        for _ in range(num_frames)
    ]


def calentar_reconocedor(reconocedor) -> bool:
    try:
        for _ in range(PASADAS_CALENTAMIENTO):
            resultado = reconocedor._resultado_desde_keypoints(_secuencia_sintetica())
            if getattr(resultado, "frames_detectados", 0) < MIN_FRAMES_CON_MANO:
                return False
            resultado.secuencia = normalizar_keypoints(np.array(resultado.secuencia))
            tensor = reconocedor._tensor_desde_resultado(resultado)
            for tipo in TIPOS_SENA:
                try:
                    reconocedor.predecir(tensor, tipo, None)
                except Exception as e:
                    logger.debug(f"[PRECALENTAR] predecir({tipo}) fallo: {e}")
        return True
    except Exception as e:
        logger.warning(f"[PRECALENTAR] No se pudo calentar el reconocedor: {e}")
        return False


def precalentar_modelos_activos(db: Session, categoria_id: Optional[int] = None) -> Dict[str, Any]:
    # Si este worker ya calentó esta categoría, no repetir la inferencia.
    if categoria_id in _categorias_calentadas:
        return {"estado": "ya_calentado", **_ultimo_resultado}

    if not _lock_precalentamiento.acquire(blocking=False):
        return {"estado": "en_curso", **_ultimo_resultado}

    inicio = time.perf_counter()
    detalle: List[Dict[str, Any]] = []

    try:
        modelos = db.query(ModeloIA).filter(
            ModeloIA.activo == True,
            ModeloIA.ruta_archivo.isnot(None),
        ).all()

        for modelo in modelos:
            t0 = time.perf_counter()
            try:
                reconocedor, modelo_id = obtener_reconocedor_por_modelo(db, modelo.id)
                calentado = calentar_reconocedor(reconocedor)
                detalle.append({
                    "modelo_id": modelo_id,
                    "nombre": modelo.nombre,
                    "calentado": calentado,
                    "ms": round((time.perf_counter() - t0) * 1000),
                })
            except Exception as e:
                logger.warning(f"[PRECALENTAR] Modelo {modelo.id} fallo: {e}")
                detalle.append({"modelo_id": modelo.id, "nombre": modelo.nombre, "calentado": False, "error": str(e)})

        try:
            t0 = time.perf_counter()
            reconocedor, modelo_id = obtener_reconocedor(db, categoria_id)
            calentado = calentar_reconocedor(reconocedor)
            detalle.append({
                "modelo_id": modelo_id,
                "nombre": "fallback/ensemble",
                "calentado": calentado,
                "ms": round((time.perf_counter() - t0) * 1000),
            })
        except Exception as e:
            logger.debug(f"[PRECALENTAR] Fallback no disponible: {e}")

        resultado = {
            "estado": "listo",
            "modelos": detalle,
            "ms_total": round((time.perf_counter() - inicio) * 1000),
        }
        _ultimo_resultado.clear()
        _ultimo_resultado.update(resultado)
        if any(d.get("calentado") for d in detalle):
            _categorias_calentadas.add(categoria_id)
        logger.info(f"[PRECALENTAR] {len(detalle)} modelos en {resultado['ms_total']} ms")
        return resultado
    finally:
        _lock_precalentamiento.release()


def precalentar_en_segundo_plano(categoria_id: Optional[int] = None) -> None:
    def _tarea():
        db = None
        try:
            from ..utilidades import base_datos
            fabrica = getattr(base_datos, "SessionOwner", None) or getattr(base_datos, "SessionLocal", None)
            if fabrica is None:
                logger.warning("[PRECALENTAR] No hay fabrica de sesiones; se omite el precalentamiento")
                return
            db = fabrica()
            precalentar_modelos_activos(db, categoria_id)
        except Exception as e:
            logger.warning(f"[PRECALENTAR] Fallo en segundo plano: {e}")
        finally:
            if db is not None:
                try:
                    db.close()
                except Exception:
                    pass

    threading.Thread(target=_tarea, daemon=True, name="precalentar-modelos").start()