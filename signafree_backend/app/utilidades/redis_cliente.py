import os
import redis

_cliente = None


def obtener_redis() -> redis.Redis:
    global _cliente
    if _cliente is None:
        _cliente = redis.Redis.from_url(
            os.getenv("REDIS_URL", "redis://localhost:6379/0"),
            decode_responses=True,
            socket_timeout=2,
            socket_connect_timeout=2,
        )
    return _cliente