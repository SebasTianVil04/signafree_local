"""Utilidades de paginación del lado del servidor para endpoints de listas.

Convención compartida:
- `pagina` (>=1, por defecto 1) y `por_pagina` (1..100, por defecto 10).
- El total se calcula con un COUNT que aplica los mismos filtros que la consulta de datos.
- `total_paginas` = max(1, ceil(total / por_pagina)).
"""
import math
from typing import Any, List, Optional

from sqlalchemy.orm import Query as QueryORM

from ..esquemas.respuestas import RespuestaLista

POR_PAGINA_DEFECTO = 10
POR_PAGINA_MAXIMO = 100


def calcular_total_paginas(total: int, por_pagina: int) -> int:
    return max(1, math.ceil(total / por_pagina)) if por_pagina > 0 else 1


def aplicar_paginacion(query: QueryORM, pagina: int, por_pagina: int) -> QueryORM:
    """Aplica offset/limit a una consulta SQLAlchemy ya ordenada."""
    return query.offset((pagina - 1) * por_pagina).limit(por_pagina)


def respuesta_paginada(
    mensaje: str,
    datos: List[Any],
    total: int,
    pagina: int,
    por_pagina: int,
) -> RespuestaLista:
    return RespuestaLista(
        exito=True,
        mensaje=mensaje,
        datos=datos,
        total=total,
        pagina=pagina,
        por_pagina=por_pagina,
        total_paginas=calcular_total_paginas(total, por_pagina),
    )


def paginacion_solicitada(pagina: Optional[int], por_pagina: Optional[int]) -> bool:
    """True si el cliente pidió paginar. Sin parámetros se conserva la lista completa (compatibilidad)."""
    return pagina is not None or por_pagina is not None
