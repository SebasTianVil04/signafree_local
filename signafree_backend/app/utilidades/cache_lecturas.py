"""Caché en Redis para las respuestas de lectura del dataset.

Cada respuesta se guarda por (nombre, parámetros) bajo una versión global.
Invalidar es incrementar la versión: las claves anteriores quedan sin uso y
caducan solas por TTL. Si Redis no responde, se consulta la base directamente.
"""
import json
import logging

from app.utilidades.redis_cliente import obtener_redis

logger = logging.getLogger("signafree.cache")

CLAVE_VERSION = "cache:dataset:version"
TTL_LECTURA_SEGUNDOS = 60


def leer(nombre: str, parametros: dict, calcular):
    """Devuelve la respuesta cacheada o la calcula, la guarda y la devuelve.

    `calcular` debe devolver un modelo Pydantic; se guarda como JSON.
    """
    clave = None
    try:
        redis = obtener_redis()
        version = redis.get(CLAVE_VERSION) or "0"
        serializados = json.dumps(parametros, sort_keys=True, default=str)
        clave = f"cache:dataset:{version}:{nombre}:{serializados}"
        cacheado = redis.get(clave)
        if cacheado is not None:
            return json.loads(cacheado)
    except Exception as e:
        logger.warning("Caché de lectura no disponible (%s); consultando la base", e)
        clave = None

    datos = calcular().model_dump(mode="json")

    if clave is not None:
        try:
            obtener_redis().set(clave, json.dumps(datos), ex=TTL_LECTURA_SEGUNDOS)
        except Exception as e:
            logger.warning("No se pudo guardar en caché (%s)", e)
    return datos


def invalidar() -> None:
    """Invalida todas las lecturas cacheadas del dataset."""
    try:
        obtener_redis().incr(CLAVE_VERSION)
    except Exception as e:
        logger.warning("No se pudo invalidar el caché del dataset (%s)", e)
