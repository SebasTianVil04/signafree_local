import os
import redis
import json
import time
from typing import Dict, Any

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
_pool = redis.ConnectionPool.from_url(REDIS_URL, decode_responses=True, max_connections=50)
_redis = redis.Redis(connection_pool=_pool)

TTL_BUFFER = 30


class BufferLetras:
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.key = f"deletreo:buffer:{session_id}"

    def _get_data(self) -> Dict[str, Any]:
        data = _redis.get(self.key)
        if data:
            _redis.expire(self.key, TTL_BUFFER)
            return json.loads(data)
        return {"letras": [], "ultimo_timestamp": time.time()}

    def _save_data(self, data: Dict[str, Any]):
        _redis.setex(self.key, TTL_BUFFER, json.dumps(data))

    def agregar(self, letra: str, confianza: float, timestamp: float):
        data = self._get_data()
        data["letras"].append(letra.upper())
        data["ultimo_timestamp"] = timestamp
        self._save_data(data)

    def confirmar_letra(self, letra: str) -> bool:
        data = self._get_data()
        return data["letras"].count(letra.upper()) >= 2

    def obtener_palabra_actual(self) -> str:
        data = self._get_data()
        letras = data["letras"]
        vistas = set()
        confirmadas = []
        for letra in letras:
            if letra in vistas:
                continue
            if letras.count(letra) >= 2:
                confirmadas.append(letra)
                vistas.add(letra)
        return "".join(confirmadas)

    def tiempo_desde_ultima_letra(self) -> float:
        data = self._get_data()
        return time.time() - data.get("ultimo_timestamp", time.time())

    def cerrar_palabra(self) -> str:
        palabra = self.obtener_palabra_actual()
        self.reset()
        return palabra

    def reset(self):
        _redis.delete(self.key)