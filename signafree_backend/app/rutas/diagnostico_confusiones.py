import json
import logging
import os
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..utilidades.base_datos import obtener_bd
from ..dependencias.permisos import requiere_permiso
from ..modelos.usuario import Usuario
from ..modelos.entrenamiento import ModeloIA
from ..servicios.catalogo_categorias import (
    CatalogoError,
    ConflictoCatalogoError,
    aplicar_pares_auto_detectados,
)
from ..servicios.detector_confusiones import (
    UMBRAL_CONFUSION_DEFECTO,
    MetaConfusionError,
    detectar_confusiones,
)
from ..servicios.trazabilidad_entrenamiento import ruta_metadatos
from ..servicios.umbral_clase import clave_clase

router = APIRouter(prefix="/admin/modelos", tags=["Diagnóstico de confusiones"])
logger = logging.getLogger(__name__)

MAX_PARES_POR_SOLICITUD = 500


def _directorio_catalogos() -> Path:
    return Path(os.getenv("CATALOGOS_DIR", "catalogos"))


class ParConfusionEntrada(BaseModel):
    clase_origen: str
    clase_confundida: str
    frecuencia: Optional[float] = Field(default=None, ge=0, le=1)
    severidad: Optional[float] = Field(default=None, ge=0)


class SolicitudAplicarConfusiones(BaseModel):
    categoria: str
    pares: List[ParConfusionEntrada]


def _buscar_modelo(db: Session, nombre: str) -> ModeloIA:
    modelo = db.query(ModeloIA).filter(ModeloIA.nombre == nombre).first()
    if modelo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Modelo '{nombre}' no encontrado")
    return modelo


def _ruta_meta_de(modelo: ModeloIA) -> Path:
    if modelo.ruta_metadatos:
        return Path(modelo.ruta_metadatos)
    return ruta_metadatos(modelo.ruta_archivo)


@router.get("/{nombre}/confusiones-detectadas")
def obtener_confusiones_detectadas(
    nombre: str,
    umbral: float = Query(UMBRAL_CONFUSION_DEFECTO, ge=0.0, lt=1.0),
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
):
    modelo = _buscar_modelo(db, nombre)
    ruta_meta = _ruta_meta_de(modelo)

    try:
        pares = detectar_confusiones(ruta_meta, umbral)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"El modelo '{nombre}' no tiene archivo .meta.json")
    except MetaConfusionError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))

    return {
        "exito": True,
        "mensaje": f"{len(pares)} confusiones detectadas",
        "datos": {
            "modelo": modelo.nombre,
            "umbral": umbral,
            "total": len(pares),
            "confusiones": [p.a_dict() for p in pares],
        },
    }


@router.post("/{nombre}/aplicar-confusiones")
def aplicar_confusiones(
    nombre: str,
    solicitud: SolicitudAplicarConfusiones,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
):
    modelo = _buscar_modelo(db, nombre)

    categoria = solicitud.categoria.strip()
    if not categoria:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La categoría es obligatoria")
    if not solicitud.pares:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Se requiere al menos un par")
    if len(solicitud.pares) > MAX_PARES_POR_SOLICITUD:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Máximo {MAX_PARES_POR_SOLICITUD} pares por solicitud")

    try:
        clases_modelo = {clave_clase(c) for c in json.loads(modelo.clases_json or "[]")}
    except ValueError:
        clases_modelo = set()

    if clases_modelo:
        desconocidas = sorted({
            c for p in solicitud.pares for c in (p.clase_origen, p.clase_confundida)
            if clave_clase(c) not in clases_modelo
        })
        if desconocidas:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Clases que no pertenecen al modelo '{nombre}': {', '.join(desconocidas)}",
            )

    pares = [p.dict() if hasattr(p, "dict") else p.model_dump() for p in solicitud.pares]

    try:
        resultado = aplicar_pares_auto_detectados(db, categoria, pares, modelo_origen=modelo.nombre)
    except ConflictoCatalogoError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except (CatalogoError, ValueError) as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    if resultado.get("motivo") == "sin catálogo activo":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"La categoría '{categoria}' no tiene un catálogo activo.",
        )

    aplicados = resultado["aplicados"]
    logger.info(f"Confusiones aplicadas al catálogo '{categoria}' desde el modelo '{modelo.nombre}': "
                f"{len(aplicados)} pares")

    return {
        "exito": True,
        "mensaje": f"{len(aplicados)} pares añadidos al catálogo '{categoria}'",
        "datos": {
            "modelo": modelo.nombre,
            "categoria": categoria,
            "version": resultado.get("version"),
            "total_aplicados": len(aplicados),
            "aplicados": aplicados,
            "omitidos": resultado["omitidos"],
        },
    }