import os
import re
import json
import zipfile
import tempfile
import logging
import threading
from pathlib import Path as PathLib
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import List, Optional

import torch
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status, UploadFile, File, Form
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from sqlalchemy import func, case
from sqlalchemy.orm import Session, joinedload
from pydantic import BaseModel, Field

from app.utilidades import cache_lecturas
from app.modelos.entrenamiento import ModeloIA
from app.servicios.servicio_entrenamiento import servicio_entrenamiento, progresos_entrenamiento
from app.servicios.dataset_service import dataset_service
from app.servicios.drive_service import eliminar_archivo_de_drive
from app.servicios.trazabilidad_entrenamiento import ModoEntrenamiento, resolver_modo
from ..utilidades.base_datos import obtener_bd
from ..dependencias.permisos import requiere_permiso
from ..modelos.usuario import Usuario
from ..modelos.dataset import CategoriaDataset, VideoDataset, EstadoVideo
from ..modelos.categoria import Categoria
from ..modelos.tipo_categoria import TipoCategoria
from ..esquemas.respuestas import RespuestaAPI, RespuestaLista
from ..utilidades.paginacion import (
    POR_PAGINA_DEFECTO,
    POR_PAGINA_MAXIMO,
    aplicar_paginacion,
    paginacion_solicitada,
    respuesta_paginada,
)
from app.servicios.detector_clases_faltantes import detectar_clases_faltantes
from app.servicios.precalentamiento import precalentar_en_segundo_plano

VENTANA_DEDUP_SEGUNDOS = 30
PATRON_NOMBRE_MODELO = re.compile(r"^[A-Za-z0-9_\-]{3,60}$")
EXTENSIONES_VIDEO = {"webm", "mp4"}
EXTENSIONES_MODELO = {"pth", "pt"}
TAMANO_MINIMO_ARCHIVO = 1024
TAMANO_MAXIMO_VIDEO = 50 * 1024 * 1024
TAMANO_MAXIMO_MODELO = 200 * 1024 * 1024

_lock_inicio_entrenamiento = threading.Lock()
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/dataset", tags=["Dataset de Entrenamiento"])


class CategoriaDatasetCrear(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100)
    descripcion: Optional[str] = Field(default=None, max_length=500)
    tipo_id: Optional[int] = 1
    nivel_requerido: Optional[int] = 1


class VideoDatasetAprobar(BaseModel):
    aprobar: bool
    notas: Optional[str] = Field(default=None, max_length=1000)


class ModoEntrenamientoEnum(str, Enum):
    MODELO_UNICO = "modelo_unico"
    MULTI_MODELO = "multi_modelo"


class ConfiguracionEntrenamiento(BaseModel):
    nombre_modelo: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_\-]{3,60}$")
    categoria_ids: List[int] = Field(..., min_length=1)
    epochs: int = Field(default=150, ge=10, le=500)
    desactivar_otros: bool = True
    modo_entrenamiento: ModoEntrenamientoEnum = Field(default=ModoEntrenamientoEnum.MODELO_UNICO)


class AprobacionMasivaRequest(BaseModel):
    video_ids: List[int] = Field(..., min_length=1, max_length=500)
    aprobar: bool = True
    notas: Optional[str] = Field(default=None, max_length=1000)


class GenerarCopiasRequest(BaseModel):
    categoria_ids: Optional[List[int]] = None
    sena: Optional[str] = Field(default=None, max_length=100)
    copias: int = Field(default=3, ge=1, le=6)
    sobrescribir: bool = False


def _ejecutar_generacion_copias_en_hilo(videos, copias, sobrescribir):
    try:
        dataset_service.generar_copias_lote(videos, copias, sobrescribir)
    except Exception as e:
        logger.error(f"Error en hilo de generación de copias: {e}", exc_info=True)
        try:
            dataset_service.marcar_error_copias(str(e))
        except Exception as inner:
            logger.error(f"No se pudo registrar el error en el estado: {inner}")


def _error_interno(mensaje: str, error: Exception) -> HTTPException:
    logger.error(f"{mensaje}: {error}", exc_info=True)
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"{mensaje}: {str(error)}")


def _extension(archivo: UploadFile) -> str:
    return (archivo.filename or "").rsplit(".", 1)[-1].lower()


def _tamano_archivo(archivo: UploadFile) -> int:
    archivo.file.seek(0, os.SEEK_END)
    tamano = archivo.file.tell()
    archivo.file.seek(0)
    return tamano


def _eliminar_archivo_video(video: VideoDataset):
    if video.drive_file_id:
        try:
            eliminar_archivo_de_drive(video.drive_file_id)
        except Exception as e:
            logger.warning(f"[Drive] Error eliminando {video.drive_file_id}: {e}")

    if video.ruta_video and os.path.exists(video.ruta_video):
        try:
            os.remove(video.ruta_video)
        except Exception as e:
            logger.warning(f"No se pudo eliminar archivo físico: {e}")

    try:
        dataset_service.eliminar_copias(video.id)
    except Exception as e:
        logger.warning(f"No se pudieron eliminar las copias aumentadas del video {video.id}: {e}")


def _hay_entrenamiento_activo() -> bool:
    ahora = datetime.now()
    for nombre, p in list(progresos_entrenamiento.items()):
        if p.get("entrenando"):
            inicio = p.get("fecha_inicio")
            if inicio:
                try:
                    fecha_inicio = datetime.fromisoformat(inicio)
                    if (ahora - fecha_inicio).total_seconds() > 7200:
                        progresos_entrenamiento[nombre]["entrenando"] = False
                        progresos_entrenamiento[nombre]["estado"] = "error"
                        progresos_entrenamiento[nombre]["mensaje"] = "Timeout: el entrenamiento se quedó colgado"
                except Exception:
                    pass
    return any(p.get("entrenando") for p in list(progresos_entrenamiento.values()))


def _normalizar_sena(sena: Optional[str]) -> Optional[str]:
    valor = (sena or "").strip().upper()
    return valor or None


def _aplicar_filtro_estado(query, estado: Optional[str]):
    if not estado:
        return query
    if estado == 'aprobado':
        return query.filter(VideoDataset.estado == EstadoVideo.APROBADO)
    if estado == 'pendiente':
        return query.filter(VideoDataset.estado.in_((EstadoVideo.PENDIENTE, EstadoVideo.PROCESADO)))
    if estado == 'rechazado':
        return query.filter(VideoDataset.estado == EstadoVideo.RECHAZADO)
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Estado inválido. Use: 'aprobado', 'pendiente' o 'rechazado'"
    )


def _aplicar_filtros_video(query, categoria_id: Optional[int], sena: Optional[str], estado: Optional[str]):
    if categoria_id:
        query = query.filter(VideoDataset.categoria_id == categoria_id)

    sena_normalizada = _normalizar_sena(sena)
    if sena_normalizada:
        query = query.filter(func.upper(VideoDataset.sena) == sena_normalizada)

    return _aplicar_filtro_estado(query, estado)


def _nombre_seguro(texto: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]+", "_", texto or "").strip("_") or "sin_nombre"


def _crear_zip_videos(videos: List[VideoDataset]):
    descriptor, ruta_zip = tempfile.mkstemp(suffix=".zip")
    os.close(descriptor)

    incluidos = 0
    omitidos: List[VideoDataset] = []

    try:
        with zipfile.ZipFile(ruta_zip, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
            for video in videos:
                if video.ruta_video and os.path.isfile(video.ruta_video):
                    carpeta = _nombre_seguro(video.sena)
                    extension = os.path.splitext(video.ruta_video)[1] or ".mp4"
                    zf.write(video.ruta_video, arcname=f"{carpeta}/{carpeta}_{video.id}{extension}")
                    incluidos += 1
                else:
                    omitidos.append(video)

            if omitidos:
                lineas = ["Videos que no están en el servidor y no se incluyeron en el ZIP:", ""]
                for video in omitidos:
                    lineas.append(f"id={video.id} | seña={video.sena} | drive_url={video.drive_url or 'no disponible'}")
                zf.writestr("LEEME.txt", "\n".join(lineas))
    except Exception:
        if os.path.exists(ruta_zip):
            os.remove(ruta_zip)
        raise

    return ruta_zip, incluidos, len(omitidos)


@router.post("/categorias", response_model=RespuestaAPI)
async def crear_categoria_dataset(
    categoria: CategoriaDatasetCrear,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.categorias.gestionar"))
):
    try:
        nombre_normalizado = categoria.nombre.strip().lower()

        categoria_dataset_existente = db.query(CategoriaDataset).filter(
            func.lower(CategoriaDataset.nombre) == nombre_normalizado
        ).first()

        if categoria_dataset_existente:
            total_videos, total_frames = db.query(
                func.count(VideoDataset.id),
                func.coalesce(func.sum(VideoDataset.frames_extraidos), 0)
            ).filter(
                VideoDataset.categoria_id == categoria_dataset_existente.id
            ).one()

            return RespuestaAPI(
                exito=True,
                mensaje=f"La categoría '{categoria.nombre}' ya existe",
                datos={
                    "id": categoria_dataset_existente.id,
                    "categoria_id": categoria_dataset_existente.categoria_id,
                    "nombre": categoria_dataset_existente.nombre,
                    "descripcion": categoria_dataset_existente.descripcion,
                    "total_videos": int(total_videos),
                    "total_frames": int(total_frames),
                    "activa": categoria_dataset_existente.activa
                }
            )

        categoria_principal = db.query(Categoria).filter(
            func.lower(Categoria.nombre) == nombre_normalizado,
            Categoria.activa == True
        ).first()

        if not categoria_principal:
            tipo_id = categoria.tipo_id or 1
            tipo_categoria = db.query(TipoCategoria).filter(TipoCategoria.id == tipo_id).first()

            if not tipo_categoria:
                tipo_categoria = db.query(TipoCategoria).first()
                if not tipo_categoria:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="No existe ningún tipo de categoría en el sistema. Configure los tipos primero."
                    )
                tipo_id = tipo_categoria.id

            max_orden = db.query(func.max(Categoria.orden)).scalar() or 0

            categoria_principal = Categoria(
                nombre=categoria.nombre.strip().title(),
                tipo_id=tipo_id,
                descripcion=categoria.descripcion.strip() if categoria.descripcion else f"Categoría {categoria.nombre}",
                nivel_requerido=categoria.nivel_requerido or 1,
                orden=max_orden + 1,
                activa=True
            )
            db.add(categoria_principal)
            db.flush()

        max_orden_dataset = db.query(func.max(CategoriaDataset.orden)).scalar() or 0

        nueva_categoria_dataset = CategoriaDataset(
            categoria_id=categoria_principal.id,
            nombre=nombre_normalizado,
            descripcion=categoria.descripcion.strip() if categoria.descripcion else f"Dataset para {categoria.nombre}",
            activa=True,
            orden=max_orden_dataset + 1
        )
        db.add(nueva_categoria_dataset)
        db.commit()
        cache_lecturas.invalidar()
        db.refresh(nueva_categoria_dataset)

        return RespuestaAPI(
            exito=True,
            mensaje=f"Categoría '{categoria.nombre}' creada exitosamente",
            datos={
                "id": nueva_categoria_dataset.id,
                "categoria_id": nueva_categoria_dataset.categoria_id,
                "nombre": nueva_categoria_dataset.nombre,
                "descripcion": nueva_categoria_dataset.descripcion,
                "total_videos": 0,
                "total_frames": 0,
                "activa": nueva_categoria_dataset.activa
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise _error_interno("Error al crear categoría", e)


@router.get("/categorias", response_model=RespuestaLista)
def listar_categorias_dataset(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver"))
):
    return cache_lecturas.leer("categorias", {}, lambda: _calcular_categorias(db))


def _calcular_categorias(db):
    try:
        categorias = (
            db.query(CategoriaDataset)
            .options(joinedload(CategoriaDataset.categoria_rel))
            .filter(CategoriaDataset.activa == True)
            .order_by(CategoriaDataset.orden)
            .all()
        )

        filas = (
            db.query(
                VideoDataset.categoria_id,
                func.count(VideoDataset.id),
                func.coalesce(func.sum(case((VideoDataset.estado == EstadoVideo.APROBADO, 1), else_=0)), 0),
                func.coalesce(func.sum(VideoDataset.frames_extraidos), 0),
            )
            .group_by(VideoDataset.categoria_id)
            .all()
        )
        stats = {f[0]: (int(f[1]), int(f[2]), int(f[3])) for f in filas}

        categorias_data = []
        for cat in categorias:
            if not cat.categoria_rel:
                continue

            total_videos, videos_aprobados, total_frames = stats.get(cat.id, (0, 0, 0))

            categorias_data.append({
                "id": cat.id,
                "categoria_id": cat.categoria_id,
                "nombre": cat.nombre,
                "descripcion": cat.descripcion,
                "total_videos": total_videos,
                "videos_aprobados": videos_aprobados,
                "total_frames": total_frames,
                "activa": cat.activa,
                "fecha_creacion": cat.fecha_creacion.isoformat() if cat.fecha_creacion else None
            })

        return RespuestaLista(
            exito=True,
            mensaje=f"Se encontraron {len(categorias_data)} categorías",
            datos=categorias_data,
            total=len(categorias_data),
            pagina=1,
            por_pagina=len(categorias_data)
        )
    except Exception as e:
        raise _error_interno("Error al listar categorías", e)


@router.post("/videos/subir", response_model=RespuestaAPI)
async def subir_video_dataset(
    archivo: UploadFile = File(...),
    categoria_id: int = Form(...),
    sena: str = Form(...),
    generar_copias: bool = Form(True),
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.videos.gestionar"))
):
    try:
        nombre_sena = (sena or "").strip()
        if not nombre_sena or len(nombre_sena) > 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El nombre de la seña es requerido y debe tener máximo 100 caracteres"
            )

        if _extension(archivo) not in EXTENSIONES_VIDEO:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Formato de video no permitido")

        tamano = _tamano_archivo(archivo)
        if tamano < TAMANO_MINIMO_ARCHIVO:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El archivo de video está vacío o es demasiado pequeño"
            )
        if tamano > TAMANO_MAXIMO_VIDEO:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="El video supera el tamaño máximo permitido"
            )

        categoria = db.query(CategoriaDataset).filter(
            CategoriaDataset.id == categoria_id, CategoriaDataset.activa == True
        ).first()

        if not categoria:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Categoría no encontrada o inactiva")

        limite_tiempo = datetime.now(timezone.utc) - timedelta(seconds=VENTANA_DEDUP_SEGUNDOS)
        duplicado = db.query(VideoDataset).filter(
            VideoDataset.usuario_id == usuario_actual.id,
            VideoDataset.categoria_id == categoria_id,
            VideoDataset.sena == nombre_sena.upper(),
            VideoDataset.tamaño_bytes == tamano,
            VideoDataset.fecha_subida >= limite_tiempo
        ).first()

        if duplicado:
            logger.warning(
                f"Subida duplicada detectada y bloqueada: video_id={duplicado.id}, "
                f"usuario={usuario_actual.id}, sena={nombre_sena}"
            )
            return RespuestaAPI(
                exito=True,
                mensaje="Video duplicado: no se subió",
                datos={
                    "id": duplicado.id,
                    "duplicado": True,
                    "sena": duplicado.sena,
                    "categoria_id": duplicado.categoria_id,
                    "duracion": duplicado.duracion_segundos,
                    "frames_extraidos": duplicado.frames_extraidos,
                    "aprobado": duplicado.aprobado,
                    "requiere_aprobacion": not duplicado.aprobado,
                    "advertencia": None,
                    "copias_generadas": 0
                }
            )

        video = await dataset_service.subir_video_dataset(
            db=db, archivo=archivo, categoria_id=categoria_id, sena=nombre_sena,
            usuario_id=usuario_actual.id, generar_copias=generar_copias
        )

        advertencia = getattr(video, "advertencia", None)

        return RespuestaAPI(
            exito=True,
            mensaje="Video subido exitosamente" if not advertencia else f"Video guardado con aviso: {advertencia}",
            datos={
                "id": video.id,
                "duplicado": False,
                "sena": video.sena,
                "categoria_id": video.categoria_id,
                "duracion": video.duracion_segundos,
                "frames_extraidos": video.frames_extraidos,
                "aprobado": video.aprobado,
                "requiere_aprobacion": not video.aprobado,
                "advertencia": advertencia,
                "copias_generadas": getattr(video, "copias_generadas", 0)
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise _error_interno("Error al subir video", e)


@router.post("/videos/generar-copias", status_code=status.HTTP_202_ACCEPTED, response_model=RespuestaAPI)
async def generar_copias_aumentadas(
    datos: GenerarCopiasRequest,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.videos.gestionar"))
):
    try:
        if _hay_entrenamiento_activo():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Hay un entrenamiento en curso. Espera a que termine para generar copias"
            )

        query = db.query(VideoDataset).filter(VideoDataset.estado == EstadoVideo.APROBADO)
        if datos.categoria_ids:
            query = query.filter(VideoDataset.categoria_id.in_(datos.categoria_ids))

        sena_normalizada = _normalizar_sena(datos.sena)
        if sena_normalizada:
            query = query.filter(func.upper(VideoDataset.sena) == sena_normalizada)

        videos = query.order_by(VideoDataset.id).all()
        if not videos:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No hay videos aprobados que coincidan con los filtros"
            )

        db.expunge_all()

        reservado = await run_in_threadpool(dataset_service.reservar_generacion_copias, len(videos))
        if not reservado:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya hay una generación de copias en curso"
            )

        hilo = threading.Thread(
            target=_ejecutar_generacion_copias_en_hilo,
            args=(videos, datos.copias, datos.sobrescribir),
            daemon=True,
            name=f"generacion-copias-{int(datetime.now().timestamp())}"
        )
        hilo.start()

        logger.info(
            f"Generación de copias iniciada por usuario {usuario_actual.id}: "
            f"{len(videos)} videos, {datos.copias} copias por video, "
            f"hilo={hilo.name} (daemon)"
        )

        return RespuestaAPI(
            exito=True,
            mensaje="Generación de copias iniciada",
            datos={
                "total_videos": len(videos),
                "copias_por_video": datos.copias,
                "sobrescribir": datos.sobrescribir,
                "estado_inicial": {
                    "en_curso": True,
                    "total": len(videos),
                    "procesados": 0,
                    "copias_generadas": 0
                }
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _error_interno("Error al iniciar la generación de copias", e)


@router.get("/videos/generar-copias/estado", response_model=RespuestaAPI)
async def estado_generacion_copias(
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver"))
):
    try:
        estado = await run_in_threadpool(dataset_service.obtener_estado_copias)
        return RespuestaAPI(
            exito=True,
            mensaje="Estado obtenido",
            datos=estado
        )
    except Exception as e:
        raise _error_interno("Error obteniendo el estado de las copias", e)


@router.get("/videos/pendientes", response_model=RespuestaLista)
def listar_videos_pendientes(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.videos.gestionar")),
    categoria_id: Optional[int] = None
):
    try:
        query = db.query(VideoDataset).options(
            joinedload(VideoDataset.categoria),
            joinedload(VideoDataset.usuario)
        ).filter(VideoDataset.estado != EstadoVideo.APROBADO)
        if categoria_id:
            query = query.filter(VideoDataset.categoria_id == categoria_id)

        videos = query.order_by(VideoDataset.fecha_subida.desc()).all()

        videos_data = [{
            "id": v.id,
            "sena": v.sena,
            "categoria": v.categoria.nombre if v.categoria else "Sin categoría",
            "categoria_id": v.categoria_id,
            "almacenado_localmente": bool(v.ruta_video),
            "drive_url": v.drive_url,
            "drive_file_id": v.drive_file_id,
            "duracion": v.duracion_segundos,
            "frames_extraidos": v.frames_extraidos,
            "fecha_subida": v.fecha_subida.isoformat() if v.fecha_subida else None,
            "subido_por": v.usuario.nombre_usuario if v.usuario else "Usuario desconocido"
        } for v in videos]

        return RespuestaLista(
            exito=True,
            mensaje=f"Se encontraron {len(videos_data)} videos pendientes",
            datos=videos_data,
            total=len(videos_data),
            pagina=1,
            por_pagina=len(videos_data)
        )
    except Exception as e:
        raise _error_interno("Error al listar videos", e)


@router.put("/videos/{video_id}/aprobar", response_model=RespuestaAPI)
async def aprobar_video_dataset(
    video_id: int,
    datos: VideoDatasetAprobar,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.videos.gestionar"))
):
    try:
        video = db.query(VideoDataset).filter(VideoDataset.id == video_id).first()
        if not video:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video no encontrado")

        if datos.aprobar:
            video.aprobar(datetime.now(timezone.utc))
        else:
            video.quitar_aprobacion()

        if datos.notas:
            video.notas = datos.notas

        db.commit()
        cache_lecturas.invalidar()
        db.refresh(video)

        estado = "aprobado" if datos.aprobar else "desaprobado"
        logger.info(f"Video {video_id} {estado} por usuario {usuario_actual.id}")

        return RespuestaAPI(
            exito=True,
            mensaje=f"Video {estado} exitosamente",
            datos={
                "id": video.id,
                "sena": video.sena,
                "estado": estado,
                "aprobado": video.aprobado,
                "rechazado": video.rechazado,
                "fecha_aprobado": video.fecha_aprobado.isoformat() if video.fecha_aprobado else None
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise _error_interno("Error al aprobar video", e)


@router.put("/videos/{video_id}/rechazar", response_model=RespuestaAPI)
async def rechazar_video_dataset(
    video_id: int,
    notas: Optional[str] = None,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.videos.gestionar"))
):
    try:
        video = db.query(VideoDataset).filter(VideoDataset.id == video_id).first()
        if not video:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video no encontrado")

        video.rechazar(datetime.now(timezone.utc))

        if notas:
            video.notas = notas[:1000]

        db.commit()
        cache_lecturas.invalidar()
        db.refresh(video)

        logger.info(f"Video {video_id} rechazado por usuario {usuario_actual.id}")

        return RespuestaAPI(
            exito=True,
            mensaje="Video rechazado exitosamente",
            datos={
                "id": video.id,
                "sena": video.sena,
                "estado": "rechazado",
                "rechazado": video.rechazado,
                "aprobado": video.aprobado,
                "fecha_rechazado": video.fecha_rechazado.isoformat() if video.fecha_rechazado else None,
                "notas": video.notas
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise _error_interno("Error al rechazar video", e)


@router.delete("/videos/eliminar-todos", response_model=RespuestaAPI)
async def eliminar_todos_videos_pendientes(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.videos.gestionar"))
):
    try:
        videos = db.query(VideoDataset).filter(VideoDataset.estado != EstadoVideo.APROBADO).all()
        if not videos:
            return RespuestaAPI(exito=True, mensaje="No hay videos pendientes", datos={"total_eliminados": 0})

        videos_eliminados = []
        for video in videos:
            try:
                _eliminar_archivo_video(video)
                videos_eliminados.append({"id": video.id, "sena": video.sena})
                db.delete(video)
            except Exception as e:
                logger.error(f"Error eliminando video {video.id}: {e}")

        db.commit()
        cache_lecturas.invalidar()

        logger.warning(
            f"Eliminación masiva de {len(videos_eliminados)} videos pendientes por usuario {usuario_actual.id}"
        )

        return RespuestaAPI(
            exito=True,
            mensaje=f"Se eliminaron {len(videos_eliminados)} videos",
            datos={"total_eliminados": len(videos_eliminados), "videos_eliminados": videos_eliminados}
        )
    except Exception as e:
        db.rollback()
        raise _error_interno("Error al eliminar videos", e)


@router.delete("/videos/{video_id}", response_model=RespuestaAPI)
async def eliminar_video_dataset(
    video_id: int,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.videos.gestionar"))
):
    try:
        video = db.query(VideoDataset).filter(VideoDataset.id == video_id).first()
        if not video:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video no encontrado")

        sena = video.sena
        _eliminar_archivo_video(video)

        db.delete(video)
        db.commit()
        cache_lecturas.invalidar()

        return RespuestaAPI(exito=True, mensaje="Video eliminado exitosamente", datos={"id": video_id, "sena": sena})
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise _error_interno("Error al eliminar video", e)


@router.get("/videos/categoria/{categoria_id}", response_model=RespuestaLista)
def listar_videos_categoria(
    categoria_id: int,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver")),
    solo_aprobados: bool = True
):
    try:
        categoria = db.query(CategoriaDataset).filter(CategoriaDataset.id == categoria_id).first()
        if not categoria:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Categoría no encontrada")

        query = db.query(VideoDataset).options(
            joinedload(VideoDataset.usuario)
        ).filter(VideoDataset.categoria_id == categoria_id)
        if solo_aprobados:
            query = query.filter(VideoDataset.estado == EstadoVideo.APROBADO)

        videos = query.order_by(VideoDataset.sena, VideoDataset.fecha_subida).all()

        videos_data = [{
            "id": v.id,
            "sena": v.sena,
            "almacenado_localmente": bool(v.ruta_video),
            "drive_url": v.drive_url,
            "drive_file_id": v.drive_file_id,
            "duracion": v.duracion_segundos,
            "frames_extraidos": v.frames_extraidos,
            "aprobado": v.aprobado,
            "fecha_subida": v.fecha_subida.isoformat() if v.fecha_subida else None
        } for v in videos]

        return RespuestaLista(
            exito=True,
            mensaje=f"Se encontraron {len(videos_data)} videos",
            datos=videos_data,
            total=len(videos_data),
            pagina=1,
            por_pagina=len(videos_data)
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _error_interno("Error al listar videos", e)


@router.get("/videos/senas", response_model=RespuestaLista)
def listar_senas_dataset(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver")),
    categoria_id: Optional[int] = None,
    estado: Optional[str] = None
):
    return cache_lecturas.leer("senas", {"categoria_id": categoria_id, "estado": estado}, lambda: _calcular_senas(db, categoria_id, estado))


def _calcular_senas(db, categoria_id, estado):
    try:
        sena_mayuscula = func.upper(VideoDataset.sena)

        query = db.query(
            sena_mayuscula,
            func.count(VideoDataset.id),
            func.coalesce(func.sum(case((VideoDataset.estado == EstadoVideo.APROBADO, 1), else_=0)), 0),
            func.coalesce(func.sum(case(
                (VideoDataset.estado.in_((EstadoVideo.PENDIENTE, EstadoVideo.PROCESADO)), 1), else_=0
            )), 0),
            func.coalesce(func.sum(case((VideoDataset.estado == EstadoVideo.RECHAZADO, 1), else_=0)), 0),
        )
        query = _aplicar_filtros_video(query, categoria_id, None, estado)

        filas = query.group_by(sena_mayuscula).order_by(sena_mayuscula).all()

        senas_data = [{
            "sena": f[0],
            "total_videos": int(f[1]),
            "aprobados": int(f[2]),
            "pendientes": int(f[3]),
            "rechazados": int(f[4])
        } for f in filas if f[0]]

        return RespuestaLista(
            exito=True,
            mensaje=f"Se encontraron {len(senas_data)} señas",
            datos=senas_data,
            total=len(senas_data),
            pagina=1,
            por_pagina=len(senas_data)
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _error_interno("Error al listar señas", e)


@router.get("/videos/descargar")
async def descargar_videos_dataset(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver")),
    sena: Optional[str] = None,
    categoria_id: Optional[int] = None,
    estado: Optional[str] = None
):
    ruta_zip = None
    try:
        query = _aplicar_filtros_video(db.query(VideoDataset), categoria_id, sena, estado)
        videos = query.order_by(VideoDataset.sena, VideoDataset.fecha_subida).all()

        if not videos:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No hay videos que coincidan con los filtros seleccionados"
            )

        ruta_zip, incluidos, omitidos = await run_in_threadpool(_crear_zip_videos, videos)

        if incluidos == 0:
            os.remove(ruta_zip)
            ruta_zip = None
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Los videos encontrados no están almacenados en el servidor"
            )

        sena_normalizada = _normalizar_sena(sena)
        nombre_base = _nombre_seguro(sena_normalizada) if sena_normalizada else "dataset_completo"
        marca_tiempo = datetime.now().strftime('%Y%m%d_%H%M%S')

        logger.info(
            f"Descarga de videos por usuario {usuario_actual.id}: sena={sena_normalizada or 'todas'}, "
            f"incluidos={incluidos}, omitidos={omitidos}"
        )

        return FileResponse(
            ruta_zip,
            media_type="application/zip",
            filename=f"videos_{nombre_base}_{marca_tiempo}.zip",
            headers={
                "X-Videos-Incluidos": str(incluidos),
                "X-Videos-Omitidos": str(omitidos)
            },
            background=BackgroundTask(os.remove, ruta_zip)
        )
    except HTTPException:
        raise
    except Exception as e:
        if ruta_zip and os.path.exists(ruta_zip):
            try:
                os.remove(ruta_zip)
            except Exception as cleanup_error:
                logger.error(f"Error al limpiar ZIP temporal: {cleanup_error}")
        raise _error_interno("Error al descargar videos", e)


@router.get("/videos/todos", response_model=RespuestaLista)
def listar_todos_los_videos(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver")),
    categoria_id: Optional[int] = None,
    estado: Optional[str] = None,
    sena: Optional[str] = None,
    pagina: Optional[int] = Query(None, ge=1),
    por_pagina: Optional[int] = Query(None, ge=1, le=POR_PAGINA_MAXIMO),
):
    return cache_lecturas.leer("todos", {"categoria_id": categoria_id, "estado": estado, "sena": sena, "pagina": pagina, "por_pagina": por_pagina}, lambda: _calcular_todos(db, categoria_id, estado, sena, pagina, por_pagina))


def _calcular_todos(db, categoria_id, estado, sena, pagina, por_pagina):
    """Lista videos del dataset. Sin `pagina`/`por_pagina` devuelve la lista completa (estadísticas y señas)."""
    try:
        query = db.query(VideoDataset).options(
            joinedload(VideoDataset.categoria),
            joinedload(VideoDataset.usuario)
        )
        query = _aplicar_filtros_video(query, categoria_id, sena, estado)
        query = query.order_by(VideoDataset.fecha_subida.desc(), VideoDataset.id.desc())

        paginada = paginacion_solicitada(pagina, por_pagina)
        if paginada:
            pagina = pagina or 1
            por_pagina = por_pagina or POR_PAGINA_DEFECTO
            total = _aplicar_filtros_video(db.query(VideoDataset), categoria_id, sena, estado).count()
            videos = aplicar_paginacion(query, pagina, por_pagina).all()
        else:
            videos = query.all()

        videos_data = []
        for video in videos:
            if video.aprobado:
                estado_video = 'aprobado'
            elif video.rechazado:
                estado_video = 'rechazado'
            else:
                estado_video = 'pendiente'

            videos_data.append({
                "id": video.id,
                "sena": video.sena,
                "categoria_id": video.categoria_id,
                "categoria_nombre": video.categoria.nombre if video.categoria else None,
                "almacenado_localmente": bool(video.ruta_video),
                "drive_url": video.drive_url,
                "drive_file_id": video.drive_file_id,
                "duracion_segundos": video.duracion_segundos,
                "fps": video.fps,
                "resolucion": video.resolucion,
                "formato": video.formato,
                "tamaño_bytes": video.tamaño_bytes,
                "frames_extraidos": video.frames_extraidos,
                "calidad_promedio": video.calidad_promedio,
                "aprobado": video.aprobado,
                "rechazado": video.rechazado,
                "estado": estado_video,
                "usado_entrenamiento": video.usado_entrenamiento,
                "procesado": video.procesado,
                "fecha_subida": video.fecha_subida.isoformat() if video.fecha_subida else None,
                "fecha_procesado": video.fecha_procesado.isoformat() if video.fecha_procesado else None,
                "fecha_aprobado": video.fecha_aprobado.isoformat() if video.fecha_aprobado else None,
                "fecha_rechazado": video.fecha_rechazado.isoformat() if video.fecha_rechazado else None,
                "usuario_id": video.usuario_id,
                "subido_por": video.usuario.nombre_usuario if video.usuario else None,
                "notas": video.notas
            })

        if paginada:
            return respuesta_paginada(
                mensaje=f"Se encontraron {total} videos",
                datos=videos_data,
                total=total,
                pagina=pagina,
                por_pagina=por_pagina,
            )

        return RespuestaLista(
            exito=True,
            mensaje=f"Se encontraron {len(videos_data)} videos",
            datos=videos_data,
            total=len(videos_data),
            pagina=1,
            por_pagina=len(videos_data)
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _error_interno("Error al listar videos", e)


@router.post("/aprobacion-masiva", response_model=RespuestaAPI)
async def aprobar_videos_masivamente(
    datos: AprobacionMasivaRequest,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.videos.gestionar"))
):
    try:
        ids = list(set(datos.video_ids))
        videos = db.query(VideoDataset).filter(VideoDataset.id.in_(ids)).all()
        encontrados = {v.id for v in videos}
        ahora = datetime.now(timezone.utc)

        for v in videos:
            if datos.aprobar:
                v.aprobar(ahora)
            else:
                v.rechazar(ahora)
            if datos.notas:
                v.notas = datos.notas
        db.commit()
        cache_lecturas.invalidar()

        videos_error = [
            {"id": i, "error": "Video no encontrado"} for i in ids if i not in encontrados
        ]
        estado = "aprobados" if datos.aprobar else "rechazados"

        return RespuestaAPI(
            exito=True,
            mensaje=f"{len(videos)} videos {estado} correctamente",
            datos={
                "videos_procesados": len(videos),
                "videos_error": videos_error,
                "total_solicitados": len(datos.video_ids)
            }
        )
    except Exception as e:
        db.rollback()
        raise _error_interno("Error en aprobación masiva", e)


@router.get("/estadisticas", response_model=RespuestaAPI)
def obtener_estadisticas_dataset(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver"))
):
    return cache_lecturas.leer("estadisticas", {}, lambda: _calcular_estadisticas(db))


def _calcular_estadisticas(db):
    try:
        estadisticas = dataset_service.obtener_estadisticas_dataset(db)
        return RespuestaAPI(exito=True, mensaje="Estadísticas obtenidas exitosamente", datos=estadisticas)
    except Exception as e:
        raise _error_interno("Error al obtener estadísticas", e)


@router.post("/entrenar-modelo", status_code=status.HTTP_202_ACCEPTED, response_model=RespuestaAPI)
async def entrenar_modelo_endpoint(
    configuracion: ConfiguracionEntrenamiento,
    background_tasks: BackgroundTasks,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    try:
        categoria_ids = configuracion.categoria_ids
        epocas = configuracion.epochs
        desactivar_otros = configuracion.desactivar_otros
        nombre_base = configuracion.nombre_modelo
        modo_str = configuracion.modo_entrenamiento.value

        if nombre_base and not PATRON_NOMBRE_MODELO.fullmatch(nombre_base):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El nombre del modelo solo puede contener letras, números, guiones y guiones bajos (3 a 60 caracteres)"
            )

        ids_validos = {
            r[0] for r in db.query(CategoriaDataset.id).filter(
                CategoriaDataset.id.in_(categoria_ids), CategoriaDataset.activa == True
            ).all()
        }
        for cat_id in categoria_ids:
            if cat_id not in ids_validos:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Categoría {cat_id} no encontrada o inactiva"
                )

        validacion = servicio_entrenamiento.validar_dataset_entrenamiento(categoria_ids, db)

        if not validacion.get("valido"):
            cumple = validacion.get("cumple_requisitos", {})
            error_msg = "Dataset no válido: "
            if not cumple.get("videos_totales", False):
                error_msg += f"{validacion.get('total_videos', 0)} videos (mín. {validacion.get('minimo_videos_requerido', 40)}). "
            if not cumple.get("senas_suficientes", False):
                error_msg += f"{len(validacion.get('senas_con_minimo', []))} señas (mín. 2). "
            if validacion.get("senas_sin_minimo"):
                error_msg += f"Señas insuficientes: [{', '.join(validacion['senas_sin_minimo'])}]. "
            if "error" in validacion:
                error_msg += f"Detalle: {validacion['error']}"
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=error_msg.strip())

        modo_resuelto = resolver_modo(modo_str)
        plan = servicio_entrenamiento.planificar_segun_modo(
            categoria_ids=categoria_ids,
            modo=modo_str,
            nombre_base=nombre_base
        )

        with _lock_inicio_entrenamiento:
            if _hay_entrenamiento_activo():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Ya hay un entrenamiento en curso"
                )

            if dataset_service.obtener_estado_copias().get("en_curso"):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Se están generando copias aumentadas. Espera a que termine para entrenar"
                )

            for item in plan["modelos"]:
                nombre = item["nombre"]
                progresos_entrenamiento[nombre] = {
                    "nombre_modelo": nombre,
                    "estado": "iniciando",
                    "entrenando": True,
                    "progreso": 0.0,
                    "mensaje": "Entrenamiento en cola...",
                    "total_epochs": epocas,
                    "fecha_inicio": datetime.now().isoformat()
                }

        logger.info(
            f"Entrenamiento iniciado: modo={modo_resuelto.value}, {validacion.get('total_videos', 0)} videos, "
            f"{epocas} épocas, desactivar_otros={desactivar_otros}, modelos={len(plan['modelos'])}"
        )

        def tarea_entrenamiento():
            try:
                servicio_entrenamiento.ejecutar_plan(
                    plan=plan,
                    epochs=epocas,
                    desactivar_otros=desactivar_otros,
                    vincular_categorias=(modo_resuelto is ModoEntrenamiento.MULTI_MODELO)
                )
            except Exception as e:
                logger.error(f"Error en ejecucion del plan de entrenamiento: {e}", exc_info=True)
                for item in plan["modelos"]:
                    nombre = item["nombre"]
                    if nombre in progresos_entrenamiento:
                        progresos_entrenamiento[nombre].update({
                            "estado": "error",
                            "entrenando": False,
                            "mensaje": f"Error fatal: {str(e)}"
                        })

        background_tasks.add_task(tarea_entrenamiento)

        return RespuestaAPI(
            exito=True,
            mensaje=f"Entrenamiento iniciado en modo {modo_resuelto.value}",
            datos={
                "modo": modo_resuelto.value,
                "epocas": epocas,
                "modelos": plan["modelos"],
                "total_videos": validacion.get("total_videos", 0),
                "senas": validacion.get("senas_con_minimo", []),
                "desactivar_otros": desactivar_otros
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _error_interno("Error al iniciar entrenamiento", e)


# Síncrono a propósito: el getter toma _lock_progresos y Redis; en un endpoint async
# bloquearía el event loop mientras el entrenamiento (en hilo) mantiene el lock.
@router.get("/entrenamiento/progreso/{nombre_modelo}", response_model=RespuestaAPI)
def obtener_progreso_entrenamiento_endpoint(
    nombre_modelo: str,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    try:
        if not PATRON_NOMBRE_MODELO.fullmatch(nombre_modelo or ""):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nombre de modelo no válido")

        progreso = servicio_entrenamiento.obtener_progreso_entrenamiento(nombre_modelo)
        return RespuestaAPI(exito=True, mensaje="Progreso obtenido exitosamente", datos=progreso)
    except HTTPException:
        raise
    except Exception as e:
        raise _error_interno("Error obteniendo progreso", e)


@router.get("/modelos", response_model=RespuestaLista)
def listar_modelos(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver"))
):
    try:
        modelos = db.query(ModeloIA).order_by(
            ModeloIA.activo.desc(),
            ModeloIA.fecha_entrenamiento.desc().nullslast(),
            ModeloIA.id.desc()
        ).all()

        data = [{
            "id": m.id,
            "nombre": m.nombre,
            "descripcion": m.descripcion,
            "num_clases": m.num_clases,
            "clases": json.loads(m.clases_json) if m.clases_json else [],
            "accuracy": float(m.accuracy) if m.accuracy else 0.0,
            "activo": m.activo,
            "arquitectura": m.arquitectura,
            "version": m.version,
            "existe_archivo": bool(m.ruta_archivo and os.path.exists(m.ruta_archivo)),
            "epocas_entrenamiento": m.epocas_entrenamiento,
            "total_imagenes": m.total_imagenes,
            "parametros": getattr(m, "parametros", 0),
            "tamaño_mb": getattr(m, "tamaño_mb", 0.0),
            "origen": m.origen or "entrenado_local",
            "fecha_entrenamiento": m.fecha_entrenamiento.isoformat() if m.fecha_entrenamiento else None,
            "fecha_creacion": m.fecha_creacion.isoformat() if getattr(m, 'fecha_creacion', None) else None
        } for m in modelos]

        return RespuestaLista(
            exito=True,
            mensaje=f"Se encontraron {len(data)} modelos",
            datos=data,
            total=len(data),
            pagina=1,
            por_pagina=len(data)
        )
    except Exception as e:
        raise _error_interno("Error listando modelos", e)


@router.post("/sincronizar-modelos", response_model=RespuestaAPI)
async def sincronizar_modelos_desde_disco(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    try:
        modelos_dir = PathLib("modelos_entrenados")
        if not modelos_dir.exists():
            return RespuestaAPI(exito=True, mensaje="No hay carpeta modelos_entrenados", datos={"registrados": []})

        archivos = sorted(
            modelos_dir.glob("*.pth"),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )

        rutas_en_bd = {
            str(PathLib(r[0]).resolve())
            for r in db.query(ModeloIA.ruta_archivo).filter(ModeloIA.ruta_archivo.isnot(None)).all()
        }

        registrados = []
        for archivo in archivos:
            ruta_abs = str(archivo.resolve())
            if ruta_abs in rutas_en_bd:
                continue

            try:
                checkpoint = torch.load(ruta_abs, map_location='cpu', weights_only=True)
                clases = checkpoint.get('clases', [])
                if not clases:
                    continue

                nuevo = ModeloIA(
                    nombre=archivo.stem,
                    descripcion=f"Modelo recuperado desde disco ({archivo.name})",
                    ruta_archivo=ruta_abs,
                    tipo_modelo="LSTM",
                    num_clases=len(clases),
                    clases_json=json.dumps(clases, ensure_ascii=False),
                    accuracy=float(checkpoint.get('accuracy', 0.0)),
                    activo=False,
                    fecha_entrenamiento=datetime.now(),
                    epocas_entrenamiento=0,
                    total_imagenes=0,
                    arquitectura=checkpoint.get('arquitectura', 'ModeloAdaptativoSenas_LSTM'),
                    version=checkpoint.get('version', '8.0'),
                )
                db.add(nuevo)
                db.commit()
                db.refresh(nuevo)
                registrados.append({"id": nuevo.id, "nombre": nuevo.nombre, "accuracy": nuevo.accuracy})
            except Exception as e:
                db.rollback()
                logger.warning(f"No se pudo registrar {archivo.name}: {e}")

        return RespuestaAPI(
            exito=True,
            mensaje=f"Se registraron {len(registrados)} modelos desde disco",
            datos={"registrados": registrados}
        )
    except Exception as e:
        db.rollback()
        raise _error_interno("Error sincronizando modelos", e)


@router.post("/modelos/{modelo_id}/activar", response_model=RespuestaAPI)
async def activar_modelo(
    modelo_id: int,
    exclusivo: bool = True,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    try:
        modelo = db.query(ModeloIA).filter(ModeloIA.id == modelo_id).first()
        if not modelo:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Modelo no encontrado")

        if not modelo.ruta_archivo or not os.path.exists(modelo.ruta_archivo):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El archivo del modelo no existe en el servidor"
            )

        if exclusivo:
            from app.servicios.gestor_versiones import activar_con_reemplazo_por_categoria
            activar_con_reemplazo_por_categoria(db, modelo)
        modelo.activo = True
        db.commit()
        db.refresh(modelo)

        total_activos = db.query(ModeloIA).filter(ModeloIA.activo == True).count()

        try:
            from app.servicios.gestor_reconocimiento import limpiar_cache
            limpiar_cache()
        except Exception as e:
            logger.warning(f"No se pudo limpiar cache tras activar: {e}")

        precalentar_en_segundo_plano()

        return RespuestaAPI(
            exito=True,
            mensaje=f"Modelo '{modelo.nombre}' activado",
            datos={"id": modelo.id, "nombre": modelo.nombre, "activo": True,
                   "exclusivo": exclusivo, "total_activos": total_activos}
        )
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise _error_interno("Error activando modelo", e)


def _detectar_clases_y_metricas(estado, clases_manual: Optional[str]):
    accuracy = 0.0
    loss = 0.0

    if isinstance(estado, dict):
        for clave in ('accuracy', 'val_accuracy', 'test_accuracy', 'best_accuracy', 'top1_acc'):
            if clave in estado:
                accuracy = round(float(estado[clave]), 4)
                break
        for clave in ('loss', 'val_loss', 'test_loss'):
            if clave in estado:
                loss = round(float(estado[clave]), 4)
                break

    clases_detectadas = None
    num_clases_detectadas = None

    if isinstance(estado, dict):
        if 'clases' in estado:
            clases_detectadas = estado['clases']
        elif 'class_names' in estado:
            clases_detectadas = estado['class_names']
        elif 'idx_to_class' in estado:
            clases_detectadas = list(estado['idx_to_class'].values())
        elif 'num_classes' in estado:
            num_clases_detectadas = estado['num_classes']

        if clases_detectadas is None and num_clases_detectadas is None:
            model_state = estado.get('model_state_dict', estado)
            for key in reversed(list(model_state.keys())):
                if any(term in key.lower() for term in ('fc.weight', 'classifier.weight', 'head.weight', 'out.weight')):
                    num_clases_detectadas = model_state[key].shape[0]
                    break

    if clases_manual and clases_manual.strip():
        try:
            lista_manual = json.loads(clases_manual)
        except json.JSONDecodeError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='El formato de clases debe ser un JSON válido. Ejemplo: ["hola", "gracias", "adios"]'
            )

        esperadas = len(clases_detectadas) if clases_detectadas else num_clases_detectadas
        if esperadas and len(lista_manual) != esperadas:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El modelo tiene {esperadas} clases, pero proporcionaste {len(lista_manual)}"
            )
        lista_clases = lista_manual
    elif clases_detectadas:
        lista_clases = clases_detectadas
    elif num_clases_detectadas:
        lista_clases = [f"clase_{i}" for i in range(num_clases_detectadas)]
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='No se pudieron detectar las clases automáticamente. Proporciónalas en formato JSON. '
                   'Ejemplo: ["hola", "gracias", "adios"]'
        )

    if not isinstance(lista_clases, list) or len(lista_clases) < 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Debe haber al menos 2 clases")

    return lista_clases, accuracy, loss


@router.post("/cargar-modelo", response_model=RespuestaAPI)
async def cargar_modelo_preentrenado(
    archivo: UploadFile = File(...),
    nombre_modelo: str = Form(...),
    descripcion: Optional[str] = Form(None),
    clases: Optional[str] = Form(None),
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    ruta_modelo = None
    try:
        extension = _extension(archivo)
        if extension not in EXTENSIONES_MODELO:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo debe ser .pth o .pt")

        nombre_modelo = (nombre_modelo or "").strip()
        if not PATRON_NOMBRE_MODELO.fullmatch(nombre_modelo):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El nombre del modelo solo puede contener letras, números, guiones y guiones bajos (3 a 60 caracteres)"
            )

        tamano = _tamano_archivo(archivo)
        if tamano < TAMANO_MINIMO_ARCHIVO:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El archivo del modelo es demasiado pequeño o está corrupto"
            )
        if tamano > TAMANO_MAXIMO_MODELO:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="El archivo del modelo supera el tamaño máximo permitido"
            )

        if db.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ya existe un modelo con el nombre '{nombre_modelo}'"
            )

        modelos_dir = PathLib("modelos_entrenados")
        modelos_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        ruta_modelo = modelos_dir / f"{nombre_modelo}_{timestamp}.{extension}"

        contenido = await archivo.read()

        with open(ruta_modelo, 'wb') as f:
            f.write(contenido)

        try:
            estado = torch.load(str(ruta_modelo), map_location='cpu', weights_only=True)
            lista_clases, accuracy_detectado, loss_detectado = _detectar_clases_y_metricas(estado, clases)
        except HTTPException:
            os.remove(ruta_modelo)
            raise
        except Exception as e:
            os.remove(ruta_modelo)
            logger.warning(f"Modelo rechazado al cargar: {e}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El archivo no es un checkpoint válido (solo se aceptan pesos y metadatos simples)"
            )

        nuevo_modelo = ModeloIA(
            nombre=nombre_modelo,
            descripcion=(descripcion or f"Modelo pre-entrenado cargado el {datetime.now().strftime('%Y-%m-%d')}")[:500],
            ruta_archivo=str(ruta_modelo),
            tipo_modelo="video_cnn",
            num_clases=len(lista_clases),
            clases_json=json.dumps(lista_clases, ensure_ascii=False),
            accuracy=accuracy_detectado,
            loss=loss_detectado,
            activo=False,
            fecha_creacion=datetime.now(),
            fecha_entrenamiento=datetime.now(),
            epocas_entrenamiento=0,
            total_imagenes=0,
            tamaño_mb=round(len(contenido) / (1024 * 1024), 2),
            origen="cargado_manualmente"
        )
        db.add(nuevo_modelo)
        db.commit()
        db.refresh(nuevo_modelo)

        mensaje = f"Modelo '{nombre_modelo}' cargado exitosamente con {len(lista_clases)} clases"
        if accuracy_detectado > 0:
            mensaje += f" y accuracy de {accuracy_detectado:.2%}"

        return RespuestaAPI(
            exito=True,
            mensaje=mensaje,
            datos={
                "id": nuevo_modelo.id,
                "nombre": nuevo_modelo.nombre,
                "num_clases": nuevo_modelo.num_clases,
                "clases": lista_clases,
                "accuracy": nuevo_modelo.accuracy,
                "loss": nuevo_modelo.loss,
                "tamaño_mb": nuevo_modelo.tamaño_mb,
                "activo": nuevo_modelo.activo,
                "fecha_carga": nuevo_modelo.fecha_creacion.isoformat(),
                "origen": nuevo_modelo.origen
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        if ruta_modelo and os.path.exists(ruta_modelo):
            try:
                os.remove(ruta_modelo)
            except Exception as cleanup_error:
                logger.error(f"Error al limpiar archivo: {cleanup_error}")
        raise _error_interno("Error al cargar modelo", e)


@router.post("/validar-modelo", response_model=RespuestaAPI)
async def validar_modelo_preentrenado(
    archivo: UploadFile = File(...),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar"))
):
    temp_path = None
    try:
        extension = _extension(archivo)
        if extension not in EXTENSIONES_MODELO:
            return RespuestaAPI(
                exito=False, mensaje="Extensión inválida. Use .pth o .pt",
                datos={"valido": False, "error": "extension_invalida"}
            )

        tamano = _tamano_archivo(archivo)
        if tamano < TAMANO_MINIMO_ARCHIVO:
            return RespuestaAPI(
                exito=False, mensaje="Archivo demasiado pequeño (menos de 1KB)",
                datos={"valido": False, "error": "archivo_pequeno"}
            )
        if tamano > TAMANO_MAXIMO_MODELO:
            return RespuestaAPI(
                exito=False, mensaje="El archivo supera el tamaño máximo permitido",
                datos={"valido": False, "error": "archivo_grande"}
            )

        contenido = await archivo.read()

        with tempfile.NamedTemporaryFile(delete=False, suffix=f'.{extension}') as temp_file:
            temp_file.write(contenido)
            temp_path = temp_file.name

        try:
            estado = torch.load(temp_path, map_location='cpu', weights_only=True)

            info = {
                "valido": True,
                "tipo": type(estado).__name__,
                "tamaño_mb": round(len(contenido) / (1024 * 1024), 2),
                "nombre_archivo": os.path.basename(archivo.filename or "")
            }

            if isinstance(estado, dict):
                info["keys"] = list(estado.keys())[:20]

                if 'model_state_dict' in estado:
                    info["estructura"] = "checkpoint_completo"
                    state_dict = estado['model_state_dict']
                elif any(k.startswith(('conv', 'fc', 'layer')) for k in estado.keys()):
                    info["estructura"] = "state_dict"
                    state_dict = estado
                else:
                    info["estructura"] = "formato_personalizado"
                    state_dict = estado

                info["num_parametros"] = len(state_dict)

                if 'clases' in estado:
                    info["clases_detectadas"] = estado['clases']
                    info["num_clases"] = len(estado['clases'])
                elif 'class_names' in estado:
                    info["clases_detectadas"] = estado['class_names']
                    info["num_clases"] = len(estado['class_names'])
                elif 'idx_to_class' in estado:
                    info["clases_detectadas"] = list(estado['idx_to_class'].values())
                    info["num_clases"] = len(info["clases_detectadas"])
                elif 'num_classes' in estado:
                    info["num_clases"] = estado['num_classes']
                    info["clases_detectadas"] = None
                else:
                    info["clases_detectadas"] = None
                    for key in reversed(list(state_dict.keys())):
                        if any(term in key.lower() for term in ('fc.weight', 'classifier.weight', 'head.weight', 'out.weight')):
                            info["num_clases"] = state_dict[key].shape[0]
                            info["capa_salida"] = key
                            break

                if 'epoch' in estado:
                    info["epochs_entrenadas"] = estado['epoch']
                if 'accuracy' in estado:
                    info["accuracy"] = round(float(estado['accuracy']), 4)
                if 'loss' in estado:
                    info["loss"] = round(float(estado['loss']), 4)

                for key in list(state_dict.keys())[:10]:
                    key_lower = key.lower()
                    if 'lstm' in key_lower:
                        info["arquitectura_detectada"] = "LSTM"
                        break
                    if 'gru' in key_lower:
                        info["arquitectura_detectada"] = "GRU"
                        break
                    if 'conv3d' in key_lower:
                        info["arquitectura_detectada"] = "Conv3D (Video)"
                        break
                    if 'conv' in key_lower:
                        info["arquitectura_detectada"] = "CNN"
                        break
            else:
                info["estructura"] = "modelo_directo"
                info["arquitectura_detectada"] = type(estado).__name__

            mensaje = "Modelo válido y compatible"
            if info.get("num_clases"):
                mensaje += f" - {info['num_clases']} clases detectadas"

            return RespuestaAPI(exito=True, mensaje=mensaje, datos=info)
        except Exception as e:
            logger.warning(f"Modelo inválido en validación: {e}")
            return RespuestaAPI(
                exito=False, mensaje="Modelo inválido o corrupto",
                datos={"valido": False, "error": "modelo_invalido"}
            )
    except Exception as e:
        logger.error(f"Error en validación: {e}", exc_info=True)
        return RespuestaAPI(
            exito=False, mensaje="Error en validación",
            datos={"valido": False, "error": "error_validacion"}
        )
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception as cleanup_error:
                logger.error(f"Error al limpiar archivo temporal: {cleanup_error}")


@router.get("/categorias/clases-faltantes")
def obtener_clases_faltantes_todas(
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver"))
):
    """Cantidad de clases faltantes por categoría en una sola petición (antes: una por categoría)."""
    try:
        faltantes_por_categoria = {}
        for (cid,) in db.query(CategoriaDataset.id).all():
            try:
                resultado = detectar_clases_faltantes(db, cid)
            except Exception as e:
                db.rollback()
                logger.warning(f"Clases faltantes omitidas para categoría {cid}: {e}")
                continue
            cantidad = len(resultado.get("faltantes") or [])
            if cantidad:
                faltantes_por_categoria[str(cid)] = cantidad
        return RespuestaAPI(exito=True, mensaje="Análisis completado",
                            datos={"faltantes_por_categoria": faltantes_por_categoria})
    except Exception as e:
        raise _error_interno("Error al detectar clases faltantes", e)


@router.get("/categorias/{categoria_id}/clases-faltantes")
def obtener_clases_faltantes(
    categoria_id: int,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.ver"))
):
    try:
        resultado = detectar_clases_faltantes(db, categoria_id)
        return RespuestaAPI(exito=True, mensaje="Análisis completado", datos=resultado)
    except Exception as e:
        raise _error_interno("Error al detectar clases faltantes", e)