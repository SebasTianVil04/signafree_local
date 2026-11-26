from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from app.utilidades.base_datos import obtener_bd
from app.dependencias.permisos import requiere_permiso
from app.modelos.usuario import Usuario
from app.esquemas.catalogo_schemas import (
    ActualizarCatalogoRequest,
    ParConfusionSchema,
    ParConfusionRespuesta,
    CatalogoConfig
)
from app.servicios import catalogo_categorias as svc
from app.servicios.trazabilidad_entrenamiento import slug

router = APIRouter(prefix="/admin/catalogos", tags=["Catálogos"])


@router.get("")
def listar_catalogos(
    db: Session = Depends(obtener_bd),
    usuario: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    filas = svc.listar_catalogos(db)
    return {
        "exito": True,
        "mensaje": "Catálogos obtenidos",
        "datos": [
            {
                "id": f.id,
                "categoria_id": f.categoria_id,
                "nombre": f.nombre,
                "version": f.version,
                "activo": f.activo,
                "fecha_actualizacion": f.fecha_actualizacion.isoformat() if f.fecha_actualizacion else None
            } for f in filas
        ]
    }


@router.get("/{categoria_id}")
def obtener_catalogo(
    categoria_id: int,
    db: Session = Depends(obtener_bd),
    usuario: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    try:
        fila = svc.obtener_fila_catalogo(db, categoria_id)
        return {
            "exito": True,
            "mensaje": "Catálogo obtenido",
            "datos": {
                "id": fila.id,
                "categoria_id": fila.categoria_id,
                "nombre": fila.nombre,
                "version": fila.version,
                "yaml": fila.yaml_raw,
                "config": fila.config_json,
                "pares_confusion": [
                    {
                        "id": p.id,
                        "clase_origen": p.clase_origen,
                        "clase_confundida": p.clase_confundida,
                        "origen": p.origen,
                        "activo": p.activo
                    } for p in fila.pares_confusion
                ]
            }
        }
    except svc.CatalogoNoEncontradoError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.put("/{categoria_id}")
def actualizar_catalogo(
    categoria_id: int,
    request: ActualizarCatalogoRequest,
    db: Session = Depends(obtener_bd),
    usuario: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    try:
        fila, yaml_ok = svc.actualizar_catalogo_desde_yaml(db, categoria_id, request.yaml)
        return {
            "exito": True,
            "mensaje": f"Catálogo actualizado a v{fila.version}. YAML escrito: {yaml_ok}",
            "datos": {"id": fila.id, "version": fila.version}
        }
    except svc.CatalogoNoEncontradoError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except svc.CatalogoInvalidoError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except svc.ConflictoCatalogoError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post("/{categoria_id}/confusiones")
def agregar_confusion(
    categoria_id: int,
    par: ParConfusionSchema,
    db: Session = Depends(obtener_bd),
    usuario: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    try:
        nueva = svc.agregar_par_confusion(db, categoria_id, par)
        return {
            "exito": True,
            "mensaje": "Par de confusión agregado",
            "datos": {"id": nueva.id}
        }
    except svc.CatalogoNoEncontradoError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except svc.CatalogoInvalidoError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except svc.ConflictoCatalogoError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.delete("/{categoria_id}/confusiones/{par_id}")
def eliminar_confusion(
    categoria_id: int,
    par_id: int,
    db: Session = Depends(obtener_bd),
    usuario: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    try:
        svc.eliminar_par_confusion(db, categoria_id, par_id)
        return {"exito": True, "mensaje": "Par de confusión eliminado"}
    except svc.CatalogoNoEncontradoError as e:
        raise HTTPException(status_code=404, detail=str(e))