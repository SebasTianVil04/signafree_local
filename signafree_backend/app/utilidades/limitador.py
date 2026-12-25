"""Límite de peticiones por IP para endpoints sensibles (login, registro, recuperación).

El contador vive en Redis para que sea compartido entre los workers de uvicorn.
Si Redis no responde, slowapi cae a memoria en vez de bloquear la app.

Detrás de Cloudflare y Caddy, request.client.host es la IP del proxy (y uvicorn
con --forwarded-allow-ips='*' la reemplaza por el primer valor de X-Forwarded-For,
que el cliente puede falsificar). Por eso no se usa request.client:
  1. CF-Connecting-IP: Cloudflare la fija en el borde y sobrescribe cualquier valor del cliente.
  2. Última entrada de X-Forwarded-For: es la que añade el proxy más cercano al backend.
"""
import os

from fastapi import Request
from slowapi import Limiter


def ip_del_cliente(request: Request) -> str:
    cloudflare = request.headers.get("cf-connecting-ip")
    if cloudflare:
        return cloudflare.strip()
    reenviada = request.headers.get("x-forwarded-for")
    if reenviada:
        return reenviada.split(",")[-1].strip()
    return request.client.host if request.client else "desconocida"


limiter = Limiter(
    key_func=ip_del_cliente,
    storage_uri=os.getenv("REDIS_URL", "memory://"),
    in_memory_fallback_enabled=True,
    swallow_errors=True,
)
