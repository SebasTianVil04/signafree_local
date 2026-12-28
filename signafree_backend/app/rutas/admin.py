import os
import re
import gc
import time
import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status, UploadFile, File, BackgroundTasks
from pydantic import BaseModel
from pydantic import BaseModel as _PydanticCanaryBase
from sqlalchemy import func, and_, or_
from sqlalchemy.orm import Session
from fastapi.responses import FileResponse

from app.rutas.diagnostico_confusiones import _directorio_catalogos, _ruta_meta_de

from app.modelos.dataset import VideoDataset, EstadoVideo
from app.utilidades.base_datos import obtener_bd
from app.dependencias.permisos import requiere_permiso
from app.modelos.usuario import Usuario
from app.modelos.rol import Rol
from app.modelos.leccion import Leccion
from app.modelos.examen import Examen, ResultadoExamen
from app.modelos.progreso import ProgresoLeccion as Progreso
from app.modelos.practica import Practica
from app.modelos.progreso import ProgresoClase
from app.modelos.sesion_usuario import SesionUsuario
from app.modelos.entrenamiento import ModeloIA
from app.modelos.estudio import SesionEstudio
from app.servicios.servicio_entrenamiento import servicio_entrenamiento, progresos_entrenamiento
from app.servicios.gestor_versiones import activar_con_reemplazo_por_categoria
from app.servicios.dataset_service import dataset_service
from app.servicios.archivos import archivo_service
from app.servicios.trazabilidad_entrenamiento import ModoEntrenamiento, resolver_modo, slug
from app.esquemas.usuario_schemas import UsuarioRespuesta, EstadisticasUsuario
from app.esquemas.respuestas import RespuestaAPI, RespuestaLista
from app.utilidades.paginacion import (
    POR_PAGINA_DEFECTO,
    POR_PAGINA_MAXIMO,
    aplicar_paginacion,
    respuesta_paginada,
)


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["Administracion"])

_lock_inicio_entrenamiento = threading.Lock()


class ActivarModeloRequest(BaseModel):
    modelo_id: Optional[int] = None
    nombre_modelo: Optional[str] = None
    exclusivo: bool = True


class ActivarMultiplesRequest(BaseModel):
    nombres_modelos: List[str] = []
    pesos: Optional[List[float]] = None


class IniciarEntrenamientoRequest(BaseModel):
    categoria_ids: Optional[List[int]] = None
    epochs: int = 150
    desactivar_otros: bool = True
    nombre_modelo: Optional[str] = None
    modo_entrenamiento: str = "modelo_unico"

class IniciarCanaryRequest(_PydanticCanaryBase):
    porcentaje: int = 10
    horas: int = 24
    categoria_id: Optional[int] = None
    razon: Optional[str] = None


class RazonCanaryRequest(_PydanticCanaryBase):
    razon: str


def _serializar_canary(c) -> Dict[str, Any]:
    return {
        "id": c.id,
        "modelo_id": c.modelo_id,
        "categoria_id": c.categoria_id,
        "modelo_control_id": c.modelo_control_id,
        "porcentaje_usuarios": c.porcentaje_usuarios,
        "estado": c.estado,
        "accuracy_viejo": c.accuracy_viejo,
        "accuracy_nuevo": c.accuracy_nuevo,
        "muestras_viejo": c.muestras_viejo,
        "muestras_nuevo": c.muestras_nuevo,
        "fecha_inicio": _iso(c.fecha_inicio),
        "fecha_fin_planeada": _iso(c.fecha_fin_planeada),
        "fecha_cierre": _iso(c.fecha_cierre),
        "creado_por": c.creado_por,
        "razon_reversion": c.razon_reversion,
        "razon_promocion": c.razon_promocion,
    }


def _liberar_memoria() -> None:
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
    except Exception:
        pass


def _eliminar_archivo(ruta: str, intentos: int = 5, espera: float = 2.0) -> bool:
    for intento in range(intentos):
        try:
            os.remove(ruta)
            return True
        except FileNotFoundError:
            return True
        except OSError as e:
            logger.warning(f"[ELIMINAR] Intento {intento + 1}/{intentos} fallido para {ruta}: {e}")
            if intento < intentos - 1:
                _liberar_memoria()
                time.sleep(espera)
    return False


def _evaluar_calidad_modelo(accuracy: float) -> str:
    if accuracy >= 0.95:
        return "Excelente"
    elif accuracy >= 0.90:
        return "Muy Bueno"
    elif accuracy >= 0.85:
        return "Bueno"
    elif accuracy >= 0.75:
        return "Regular"
    else:
        return "Necesita Mejora"


def _iso(valor) -> Optional[str]:
    return valor.isoformat() if valor else None


def _datos_usuario(usuario: Usuario) -> Dict[str, Any]:
    return {
        "id": usuario.id,
        "nombre_usuario": usuario.nombre_usuario,
        "email": usuario.email,
        "activo": usuario.activo,
        "verificado": usuario.verificado,
        "rol_id": usuario.rol_id,
    }


def _categorias_con_videos(bd: Session) -> List[int]:
    filas = bd.query(VideoDataset.categoria_id).filter(VideoDataset.estado == EstadoVideo.APROBADO).distinct().all()
    return [fila[0] for fila in filas if fila[0] is not None]


def _hay_entrenamiento_activo() -> bool:
    return any(p.get("entrenando") for p in list(progresos_entrenamiento.values()))


def _buscar_modelo(bd: Session, solicitud: ActivarModeloRequest) -> Optional[ModeloIA]:
    if solicitud.modelo_id:
        return bd.query(ModeloIA).filter(ModeloIA.id == solicitud.modelo_id).first()
    if solicitud.nombre_modelo:
        return bd.query(ModeloIA).filter(ModeloIA.nombre == solicitud.nombre_modelo).first()
    return None


def _buscar_modelo_por_nombre(bd: Session, nombre: str) -> ModeloIA:
    """Helper para rutas que reciben el nombre en el path (no un ActivarModeloRequest)."""
    modelo = bd.query(ModeloIA).filter(ModeloIA.nombre == nombre).first()
    if modelo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Modelo '{nombre}' no encontrado",
        )
    return modelo


def _resumen_modelo(modelo: ModeloIA) -> Dict[str, Any]:
    accuracy = modelo.accuracy or 0
    return {
        "id": modelo.id,
        "nombre": modelo.nombre,
        "version": modelo.version or "1.0",
        "descripcion": modelo.descripcion,
        "accuracy": modelo.accuracy,
        "precision": getattr(modelo, "precision", None),
        "recall": getattr(modelo, "recall", None),
        "f1_score": getattr(modelo, "f1_score", None),
        "num_clases": modelo.num_clases,
        "total_imagenes": modelo.total_imagenes,
        "epocas_entrenamiento": modelo.epocas_entrenamiento,
        "activo": modelo.activo,
        "entrenando": getattr(modelo, "entrenando", False),
        "estado_texto": "Activo" if modelo.activo else "Inactivo",
        "calidad": _evaluar_calidad_modelo(accuracy),
        "accuracy_porcentaje": f"{accuracy * 100:.2f}%",
        "fecha_creacion": _iso(getattr(modelo, "fecha_creacion", None)),
        "fecha_entrenamiento": _iso(modelo.fecha_entrenamiento),
        "fecha_activacion": _iso(getattr(modelo, "fecha_activacion", None)),
        "arquitectura": getattr(modelo, "arquitectura", None),
        "tamaño_mb": getattr(modelo, "tamaño_mb", 0.0),
        "parametros": getattr(modelo, "parametros", 0),
        "ruta_modelo": getattr(modelo, "ruta_archivo", None)
    }


def _detalle_modelo(modelo: ModeloIA) -> Dict[str, Any]:
    clases: List[str] = []
    if modelo.clases_json:
        try:
            clases = json.loads(modelo.clases_json)
        except (ValueError, TypeError):
            clases = []

    accuracy = modelo.accuracy or 0
    return {
        "id": modelo.id,
        "nombre": modelo.nombre,
        "version": modelo.version or "1.0",
        "descripcion": modelo.descripcion or "Modelo de reconocimiento de senas",
        "accuracy": modelo.accuracy,
        "loss": getattr(modelo, "loss", None),
        "precision": getattr(modelo, "precision", None),
        "recall": getattr(modelo, "recall", None),
        "f1_score": getattr(modelo, "f1_score", None),
        "num_clases": modelo.num_clases,
        "total_imagenes": modelo.total_imagenes,
        "epocas_entrenamiento": modelo.epocas_entrenamiento,
        "activo": modelo.activo,
        "origen": modelo.origen or "entrenado_local",
        "fecha_creacion": _iso(getattr(modelo, "fecha_creacion", None)),
        "fecha_entrenamiento": _iso(modelo.fecha_entrenamiento),
        "fecha_activacion": _iso(getattr(modelo, "fecha_activacion", None)),
        "ruta_archivo": getattr(modelo, "ruta_archivo", None),
        "arquitectura": modelo.arquitectura or "LSTM_Keypoints_Unificado",
        "tamaño_mb": getattr(modelo, "tamaño_mb", 0.0),
        "parametros": getattr(modelo, "parametros", 0),
        "clases": clases,
        "estado": "activo" if modelo.activo else "inactivo",
        "calidad": _evaluar_calidad_modelo(accuracy),
        "disponible": True
    }


# ═══════════════════════════════════════════════════════════════════════
# NOTA: rutas de catálogos de confusiones y descarga de modelos van
# ANTES de las rutas genéricas /modelos/{nombre}/... para evitar que
# "catalogos" se interprete como un {nombre}.
# ═══════════════════════════════════════════════════════════════════════

@router.get("/modelos/catalogos")
def listar_catalogos_confusiones(
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
):
    """Lista los archivos catalogo_*.json (pares de confusiones) disponibles."""
    directorio = _directorio_catalogos()
    if not directorio.exists():
        return {"exito": True, "datos": {"catalogos": []}}
    archivos = sorted(directorio.glob("*.json"))
    return {
        "exito": True,
        "datos": {
            "catalogos": [
                {"nombre": a.stem, "archivo": a.name, "bytes": a.stat().st_size}
                for a in archivos
            ]
        },
    }


@router.get("/modelos/catalogos/{nombre}")
def ver_catalogo_confusiones(
    nombre: str,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
):
    ruta = _directorio_catalogos() / f"{slug(nombre)}.json"
    if not ruta.exists():
        raise HTTPException(status_code=404, detail=f"Catálogo '{nombre}' no encontrado")
    try:
        contenido = json.loads(ruta.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Catálogo ilegible: {e}")
    return {"exito": True, "datos": contenido}


@router.get("/modelos/catalogos/{nombre}/descargar")
def descargar_catalogo_confusiones(
    nombre: str,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
):
    ruta = _directorio_catalogos() / f"{slug(nombre)}.json"
    if not ruta.exists():
        raise HTTPException(status_code=404, detail=f"Catálogo '{nombre}' no encontrado")
    return FileResponse(path=str(ruta), filename=ruta.name, media_type="application/json")


@router.get("/modelos/{nombre}/descargar")
def descargar_modelo(
    nombre: str,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
):
    """Descarga el .pth del modelo para compartirlo externamente."""
    modelo = _buscar_modelo_por_nombre(db, nombre)

    if not modelo.ruta_archivo:
        raise HTTPException(status_code=404, detail="El modelo no tiene archivo asociado")

    ruta = Path(modelo.ruta_archivo)
    if not ruta.exists():
        raise HTTPException(status_code=404, detail="El archivo del modelo no existe en disco")

    return FileResponse(
        path=str(ruta),
        filename=ruta.name,
        media_type="application/octet-stream",
    )


@router.get("/modelos/{nombre}/metadatos-json")
def ver_metadatos_json(
    nombre: str,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
):
    """Devuelve el .meta.json como JSON para mostrarlo en la UI."""
    modelo = _buscar_modelo_por_nombre(db, nombre)

    if not modelo.ruta_archivo and not getattr(modelo, "ruta_metadatos", None):
        raise HTTPException(status_code=404, detail="El modelo no tiene archivo ni metadatos asociados")

    ruta = _ruta_meta_de(modelo)
    if not ruta.exists():
        raise HTTPException(status_code=404, detail=f"Metadatos no encontrados para '{nombre}'")

    try:
        contenido = json.loads(ruta.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Metadatos ilegibles: {e}")

    return {"exito": True, "datos": contenido}


@router.get("/modelos/{nombre}/descargar-metadatos")
def descargar_metadatos(
    nombre: str,
    db: Session = Depends(obtener_bd),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
):
    modelo = _buscar_modelo_por_nombre(db, nombre)

    if not modelo.ruta_archivo and not getattr(modelo, "ruta_metadatos", None):
        raise HTTPException(status_code=404, detail="El modelo no tiene archivo ni metadatos asociados")

    ruta = _ruta_meta_de(modelo)
    if not ruta.exists():
        raise HTTPException(status_code=404, detail=f"Metadatos no encontrados para '{nombre}'")

    return FileResponse(path=str(ruta), filename=ruta.name, media_type="application/json")


# ═══════════════════════════════════════════════════════════════════════
# DASHBOARD
# ═══════════════════════════════════════════════════════════════════════

@router.get("/dashboard", response_model=Dict[str, Any])
def obtener_dashboard(
    usuario_actual: Usuario = Depends(requiere_permiso("admin.dashboard.ver")),
    bd: Session = Depends(obtener_bd)
):
    try:
        ahora = datetime.now(timezone.utc)
        inicio_mes = ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        hace_7_dias = ahora - timedelta(days=7)
        hace_30_dias = ahora - timedelta(days=30)
        inicio_14_dias = (ahora - timedelta(days=13)).replace(hour=0, minute=0, second=0, microsecond=0)

        # Usuarios
        total_usuarios = bd.query(Usuario).count()
        usuarios_activos = bd.query(Usuario).filter(Usuario.activo == True).count()
        nuevos_mes = bd.query(Usuario).filter(Usuario.fecha_creacion >= inicio_mes).count()
        activos_7_dias = bd.query(
            func.count(func.distinct(SesionUsuario.usuario_id))
        ).filter(
            SesionUsuario.ultimo_uso >= hace_7_dias,
            SesionUsuario.revocada == False
        ).scalar() or 0

        # Lecciones
        total_lecciones = bd.query(Leccion).count()
        lecciones_activas = bd.query(Leccion).filter(Leccion.activa == True).count()

        # Autoevaluaciones
        total_examenes = bd.query(Examen).count()
        # Exámenes distintos con al menos un resultado: nunca supera total_examenes.
        examenes_completados = bd.query(ResultadoExamen.examen_id).distinct().count()
        resultados_total = bd.query(ResultadoExamen).count()
        resultados_aprobados = bd.query(ResultadoExamen).filter(ResultadoExamen.aprobado == True).count()
        intentos_30_dias = bd.query(ResultadoExamen).filter(
            ResultadoExamen.fecha_finalizacion >= hace_30_dias
        ).count()

        # Rendimiento de lecciones
        progreso_promedio_query = bd.query(func.avg(Progreso.mejor_precision)).filter(
            Progreso.mejor_precision != None
        ).scalar()
        progreso_promedio = float(progreso_promedio_query * 100) if progreso_promedio_query else 0.0

        # Práctica con cámara
        # Total histórico: intentos acumulados por clase (incluye lo registrado antes del historial diario).
        practicas_total = int(bd.query(
            func.coalesce(func.sum(ProgresoClase.intentos_realizados), 0)
        ).scalar() or 0)
        practicas_7_dias = bd.query(Practica).filter(Practica.fecha_practica >= hace_7_dias).count()
        precision_30_dias = bd.query(func.avg(Practica.precision)).filter(
            Practica.fecha_practica >= hace_30_dias
        ).scalar()

        dia_practica = func.date(Practica.fecha_practica)
        conteo_por_dia = {
            str(fecha): cantidad
            for fecha, cantidad in bd.query(dia_practica, func.count(Practica.id))
            .filter(Practica.fecha_practica >= inicio_14_dias)
            .group_by(dia_practica)
            .all()
        }
        actividad_diaria = []
        for desplazamiento in range(14):
            dia = (inicio_14_dias + timedelta(days=desplazamiento)).date()
            actividad_diaria.append({
                "fecha": dia.isoformat(),
                "cantidad": int(conteo_por_dia.get(dia.isoformat(), 0))
            })

        prec_expr = func.avg(Practica.precision)
        senas_dificiles = [
            {
                "sena": sena,
                "precision": round(float(prec or 0) * 100, 1),
                "intentos": int(intentos)
            }
            for sena, prec, intentos in bd.query(
                Practica.sena_esperada, prec_expr, func.count(Practica.id)
            ).filter(
                Practica.fecha_practica >= hace_30_dias
            ).group_by(
                Practica.sena_esperada
            ).having(
                func.count(Practica.id) >= 5
            ).order_by(
                prec_expr.asc()
            ).limit(5).all()
        ]

        return {
            "usuarios": {
                "total": total_usuarios,
                "activos": usuarios_activos,
                "nuevos_mes": nuevos_mes,
                "activos_7_dias": activos_7_dias
            },
            "lecciones": {
                "total": total_lecciones,
                "activas": lecciones_activas
            },
            "examenes": {
                "total": total_examenes,
                "completados": examenes_completados,
                "aprobados": resultados_aprobados,
                "reprobados": max(0, resultados_total - resultados_aprobados),
                "intentos_30_dias": intentos_30_dias
            },
            "practicas": {
                "total": practicas_total,
                "ultimos_7_dias": practicas_7_dias,
                "precision_promedio_30_dias": round(float(precision_30_dias or 0) * 100, 1)
            },
            "actividad_diaria": actividad_diaria,
            "senas_dificiles": senas_dificiles,
            "rendimiento": {
                "progreso_promedio": round(progreso_promedio, 2)
            }
        }

    except Exception as e:
        logger.error(f"Error en dashboard: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener estadisticas: {str(e)}"
        )


@router.delete("/modelos/{nombre_modelo}", response_model=RespuestaAPI, status_code=200)
def eliminar_modelo(
    nombre_modelo: str,
    eliminar_videos: bool = Query(False),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    db: Session = Depends(obtener_bd)
):
    try:
        modelo = db.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first()

        if not modelo:
            logger.warning(f"[ELIMINAR] Modelo '{nombre_modelo}' no encontrado en BD")
            raise HTTPException(status_code=404, detail=f"Modelo '{nombre_modelo}' no encontrado")

        logger.info(f"[ELIMINAR] Iniciando eliminacion de modelo: {nombre_modelo}")

        archivos_eliminados: List[str] = []
        ruta_archivo = getattr(modelo, "ruta_archivo", None)

        try:
            from app.servicios.gestor_reconocimiento import limpiar_cache
            limpiar_cache()
        except Exception as e:
            logger.warning(f"[ELIMINAR] No se pudo limpiar la cache de reconocimiento: {e}")

        if ruta_archivo and os.path.exists(ruta_archivo):
            _liberar_memoria()
            if _eliminar_archivo(ruta_archivo):
                archivos_eliminados.append(ruta_archivo)
                logger.info(f"[ELIMINAR] Archivo eliminado: {ruta_archivo}")
            else:
                logger.error(f"[ELIMINAR] No se pudo eliminar el archivo: {ruta_archivo}")

        videos_eliminados = 0
        errores_videos: List[int] = []

        if eliminar_videos:
            videos = list(getattr(modelo, "videos_entrenamiento", None) or [])
            logger.info(f"[ELIMINAR] Eliminando {len(videos)} videos asociados")

            for video in videos:
                try:
                    if video.ruta_video and os.path.exists(video.ruta_video):
                        if _eliminar_archivo(video.ruta_video, intentos=3, espera=1.0):
                            archivos_eliminados.append(video.ruta_video)
                            videos_eliminados += 1
                        else:
                            errores_videos.append(video.id)

                    secuencia = dataset_service.secuencias_dir / f"{video.id}.npz"
                    if secuencia.exists():
                        secuencia.unlink()

                    db.delete(video)
                except Exception as e:
                    logger.warning(f"[ELIMINAR] Error eliminando video {video.id}: {str(e)}")
                    errores_videos.append(video.id)

            db.flush()

        db.delete(modelo)
        db.commit()
        logger.info("[ELIMINAR] Modelo eliminado exitosamente de BD")

        progresos_entrenamiento.pop(nombre_modelo, None)

        _liberar_memoria()

        mensaje = f"Modelo '{nombre_modelo}' eliminado correctamente"
        if videos_eliminados > 0:
            mensaje += f" junto con {videos_eliminados} videos"

        return RespuestaAPI(
            exito=True,
            mensaje=mensaje,
            datos={
                "modelo_eliminado": True,
                "nombre_modelo": nombre_modelo,
                "archivos_eliminados": len(archivos_eliminados),
                "videos_eliminados": videos_eliminados,
                "errores_videos": errores_videos if errores_videos else None,
                "rutas_eliminadas": archivos_eliminados[:5] if len(archivos_eliminados) <= 5 else f"{len(archivos_eliminados)} archivos"
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[ELIMINAR] Error crítico eliminando modelo '{nombre_modelo}': {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al eliminar modelo: {str(e)}")


@router.get("/usuarios", response_model=RespuestaLista)
def listar_usuarios(
    q: Optional[str] = Query(None, max_length=100),
    activo: Optional[bool] = None,
    pagina: int = Query(1, ge=1),
    por_pagina: int = Query(POR_PAGINA_DEFECTO, ge=1, le=POR_PAGINA_MAXIMO),
    usuario_actual: Usuario = Depends(requiere_permiso("admin.usuarios.listar")),
    bd: Session = Depends(obtener_bd)
):
    consulta = (
        bd.query(Usuario)
        .join(Rol, Usuario.rol_id == Rol.id)
        .filter(Rol.codigo != "admin")
    )

    if activo is not None:
        consulta = consulta.filter(Usuario.activo.is_(activo))

    if q and q.strip():
        patron = f"%{q.strip().replace('%', '').replace('_', '')}%"
        consulta = consulta.filter(
            or_(Usuario.nombre_usuario.ilike(patron), Usuario.email.ilike(patron))
        )

    total = consulta.count()
    usuarios = aplicar_paginacion(consulta.order_by(Usuario.id), pagina, por_pagina).all()

    resultado = []
    for usuario in usuarios:
        datos = _datos_usuario(usuario)
        datos["rol"] = usuario.rol
        datos["permisos"] = usuario.permisos
        resultado.append(UsuarioRespuesta.model_validate(datos, from_attributes=True).model_dump(mode="json"))

    return respuesta_paginada(
        mensaje=f"Se encontraron {total} usuarios",
        datos=resultado,
        total=total,
        pagina=pagina,
        por_pagina=por_pagina,
    )


@router.get("/usuarios/{usuario_id}", response_model=UsuarioRespuesta)
def obtener_usuario_por_id(
    usuario_id: int,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.usuarios.ver")),
    db: Session = Depends(obtener_bd)
):
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()

    if not usuario:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    datos = _datos_usuario(usuario)
    datos["rol"] = usuario.rol
    datos["permisos"] = usuario.permisos
    return datos


@router.put("/usuarios/{usuario_id}", response_model=RespuestaAPI)
def actualizar_usuario(
    usuario_id: int,
    nombre_usuario: Optional[str] = None,
    email: Optional[str] = None,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.usuarios.editar")),
    db: Session = Depends(obtener_bd)
):
    try:
        usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()

        if not usuario:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

        campos_actualizados = []

        if nombre_usuario is not None and nombre_usuario.strip():
            existente = db.query(Usuario).filter(
                Usuario.nombre_usuario == nombre_usuario.strip(),
                Usuario.id != usuario_id
            ).first()
            if existente:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El nombre de usuario ya está en uso"
                )
            usuario.nombre_usuario = nombre_usuario.strip()
            campos_actualizados.append("nombre_usuario")

        if email is not None and email.strip():
            email_lower = email.strip().lower()
            existente = db.query(Usuario).filter(
                Usuario.email == email_lower,
                Usuario.id != usuario_id
            ).first()
            if existente:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El email ya está en uso por otro usuario"
                )
            usuario.email = email_lower
            campos_actualizados.append("email")

        db.commit()
        db.refresh(usuario)

        datos = _datos_usuario(usuario)
        datos["rol"] = usuario.rol.codigo if usuario.rol else None

        mensaje = "Usuario actualizado exitosamente"
        if campos_actualizados:
            mensaje += f". Campos actualizados: {', '.join(campos_actualizados)}"

        return RespuestaAPI(exito=True, mensaje=mensaje, datos=datos)

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al actualizar usuario: {str(e)}"
        )


@router.put("/usuarios/{usuario_id}/rol", response_model=RespuestaAPI)
def asignar_rol(
    usuario_id: int,
    rol_id: int = Query(...),
    usuario_actual: Usuario = Depends(requiere_permiso("admin.usuarios.asignar_rol")),
    db: Session = Depends(obtener_bd)
):
    try:
        usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()

        if not usuario:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

        nuevo_rol = db.query(Rol).filter(Rol.id == rol_id, Rol.activo == True).first()

        if not nuevo_rol:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El rol con id '{rol_id}' no existe o está inactivo"
            )

        if usuario.id == usuario_actual.id and nuevo_rol.codigo != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No puedes quitarte el rol de administrador a ti mismo"
            )

        usuario.rol_id = nuevo_rol.id
        db.commit()

        return RespuestaAPI(
            exito=True,
            mensaje=f"Rol actualizado a {nuevo_rol.codigo} exitosamente",
            datos={"usuario_id": usuario_id, "rol_id": nuevo_rol.id, "rol": nuevo_rol.codigo}
        )

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al asignar rol: {str(e)}"
        )


@router.delete("/usuarios/{usuario_id}", response_model=RespuestaAPI)
def eliminar_usuario(
    usuario_id: int,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.usuarios.eliminar")),
    db: Session = Depends(obtener_bd)
):
    try:
        usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()

        if not usuario:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

        if usuario.id == usuario_actual.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No puedes eliminar tu propia cuenta"
            )

        nombre_usuario = usuario.nombre_usuario
        email_usuario = usuario.email

        db.delete(usuario)
        db.commit()

        return RespuestaAPI(
            exito=True,
            mensaje=f"Usuario '{nombre_usuario}' eliminado exitosamente",
            datos={
                "usuario_eliminado": email_usuario,
                "fecha_eliminacion": datetime.utcnow().isoformat()
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al eliminar usuario: {str(e)}"
        )


@router.get("/usuarios/{usuario_id}/estadisticas", response_model=EstadisticasUsuario)
def obtener_estadisticas_usuario(
    usuario_id: int,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.usuarios.ver_estadisticas")),
    bd: Session = Depends(obtener_bd)
):
    usuario = bd.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not usuario:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    progresos = bd.query(Progreso).filter(Progreso.usuario_id == usuario_id).all()
    resultados_examenes = bd.query(ResultadoExamen).filter(ResultadoExamen.usuario_id == usuario_id).all()

    total_lecciones_completadas = sum(1 for p in progresos if p.completada)
    total_lecciones_disponibles = bd.query(Leccion).filter(Leccion.activa == True).count()

    precisiones = [p.mejor_precision for p in progresos if p.mejor_precision]
    precision_promedio = (sum(precisiones) / len(precisiones) * 100) if precisiones else 0
    precision_maxima = (max(precisiones) * 100) if precisiones else 0
    precision_minima = (min(precisiones) * 100) if precisiones else 0

    tiempo_total = 0
    for p in progresos:
        if p.fecha_inicio and p.fecha_completada:
            tiempo_total += (p.fecha_completada - p.fecha_inicio).total_seconds() / 60

    examenes_completados = len(resultados_examenes)
    examenes_aprobados = sum(1 for r in resultados_examenes if r.aprobado)
    tasa_aprobacion = (examenes_aprobados / examenes_completados * 100) if examenes_completados > 0 else 0

    experiencia_total = sum(p.total_puntos or 0 for p in progresos)

    ultima_actividad = None
    ultimas_practicas = [p.ultima_practica for p in progresos if p.ultima_practica]
    if ultimas_practicas:
        ultima_actividad = max(ultimas_practicas).isoformat()

    ultima_leccion_completada = None
    lecciones_completadas = [p for p in progresos if p.completada and p.fecha_completada]
    if lecciones_completadas:
        ultima_leccion = max(lecciones_completadas, key=lambda x: x.fecha_completada)
        ultima_leccion_completada = ultima_leccion.leccion.titulo if ultima_leccion.leccion else None

    return {
        "usuario_id": usuario.id,
        "nombre_completo": usuario.nombre_usuario,
        "email": usuario.email,
        "total_lecciones_completadas": total_lecciones_completadas,
        "total_lecciones_disponibles": total_lecciones_disponibles,
        "porcentaje_progreso": (total_lecciones_completadas / total_lecciones_disponibles * 100) if total_lecciones_disponibles > 0 else 0,
        "puntuacion_promedio": round(precision_promedio, 2),
        "puntuacion_maxima": round(precision_maxima, 2),
        "puntuacion_minima": round(precision_minima, 2),
        "tiempo_total_estudio": round(tiempo_total, 2),
        "tiempo_promedio_sesion": round(tiempo_total / len(progresos), 2) if progresos else 0,
        "sesiones_totales": len(progresos),
        "racha_actual": 0,
        "racha_maxima": 0,
        "nivel_actual": 1,
        "experiencia_total": experiencia_total,
        "examenes_completados": examenes_completados,
        "examenes_aprobados": examenes_aprobados,
        "tasa_aprobacion": round(tasa_aprobacion, 2),
        "fecha_registro": None,
        "ultima_actividad": ultima_actividad,
        "ultima_leccion_completada": ultima_leccion_completada,
        "categorias_dominadas": 0,
        "categoria_favorita": None,
        "dias_consecutivos_activo": 0,
        "logros_desbloqueados": 0,
        "posicion_ranking": None,
        "percentil_rendimiento": None
    }


@router.patch("/usuarios/{usuario_id}/estado", response_model=RespuestaAPI)
def cambiar_estado_usuario(
    usuario_id: int,
    activo: bool,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.usuarios.cambiar_estado")),
    bd: Session = Depends(obtener_bd)
):
    usuario = bd.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not usuario:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    if usuario.id == usuario_actual.id and not activo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No puedes desactivar tu propia cuenta"
        )

    usuario.activo = activo
    bd.commit()

    return RespuestaAPI(
        exito=True,
        mensaje=f"Usuario {'activado' if activo else 'desactivado'} exitosamente"
    )


@router.post("/lecciones/{leccion_id}/contenido", response_model=RespuestaAPI)
async def subir_contenido_leccion(
    leccion_id: int,
    archivo: UploadFile = File(...),
    usuario_actual: Usuario = Depends(requiere_permiso("admin.lecciones.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    leccion = bd.query(Leccion).filter(Leccion.id == leccion_id).first()
    if not leccion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leccion no encontrada")

    try:
        if not (archivo.content_type or "").startswith(('image/', 'video/')):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Solo se permiten archivos de imagen o video"
            )

        ruta_relativa, ruta_completa = await archivo_service.subir_video_leccion(archivo)

        leccion.video_url = ruta_relativa
        bd.commit()

        return RespuestaAPI(
            exito=True,
            mensaje="Contenido subido exitosamente",
            datos={"ruta": ruta_relativa}
        )

    except HTTPException:
        raise
    except Exception as e:
        bd.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al subir contenido: {str(e)}"
        )


@router.post("/modelo/entrenar", response_model=RespuestaAPI)
def iniciar_entrenamiento_modelo(
    background_tasks: BackgroundTasks,
    solicitud: Optional[IniciarEntrenamientoRequest] = None,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    try:
        solicitud = solicitud or IniciarEntrenamientoRequest()
        categoria_ids = solicitud.categoria_ids or _categorias_con_videos(bd)

        if not categoria_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No hay videos aprobados para entrenar"
            )

        validacion = servicio_entrenamiento.validar_dataset_entrenamiento(categoria_ids, bd)
        if not validacion.get("valido"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Dataset insuficiente: {validacion.get('total_videos', 0)} videos válidos y "
                    f"{len(validacion.get('senas_con_minimo', []))} señas con al menos "
                    f"{servicio_entrenamiento.min_videos_por_sena} videos "
                    f"(se requieren {validacion.get('minimo_videos_requerido', 40)} videos y 2 señas)"
                )
            )

        modo_resuelto = resolver_modo(solicitud.modo_entrenamiento)
        plan = servicio_entrenamiento.planificar_segun_modo(
            categoria_ids=categoria_ids,
            modo=solicitud.modo_entrenamiento,
            nombre_base=solicitud.nombre_modelo
        )

        with _lock_inicio_entrenamiento:
            if _hay_entrenamiento_activo():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Ya hay un entrenamiento en curso"
                )

            for item in plan["modelos"]:
                nombre = item["nombre"]
                progresos_entrenamiento[nombre] = {
                    "nombre_modelo": nombre,
                    "estado": "iniciando",
                    "entrenando": True,
                    "progreso": 0.0,
                    "mensaje": "Entrenamiento en cola...",
                    "total_epochs": solicitud.epochs,
                    "fecha_inicio": datetime.now().isoformat()
                }

        logger.info(
            f"Entrenamiento iniciado: modo={modo_resuelto.value}, {validacion.get('total_videos', 0)} videos, "
            f"{solicitud.epochs} épocas, desactivar_otros={solicitud.desactivar_otros}, modelos={len(plan['modelos'])}"
        )

        def tarea_entrenamiento():
            try:
                servicio_entrenamiento.ejecutar_plan(
                    plan=plan,
                    epochs=solicitud.epochs,
                    desactivar_otros=solicitud.desactivar_otros,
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
                "epocas": solicitud.epochs,
                "modelos": plan["modelos"],
                "total_videos": validacion.get("total_videos", 0),
                "desactivar_otros": solicitud.desactivar_otros
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al iniciar entrenamiento: {str(e)}"
        )


@router.get("/modelo/estado", response_model=RespuestaAPI)
def obtener_estado_modelo(
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    try:
        estadisticas = dataset_service.obtener_estadisticas_dataset(bd)
        modelos_serializados = [_resumen_modelo(modelo) for modelo in bd.query(ModeloIA).all()]

        return RespuestaAPI(
            exito=True,
            mensaje="Estado del modelo obtenido",
            datos={
                "dataset": estadisticas,
                "modelos_disponibles": modelos_serializados
            }
        )
    except Exception as e:
        logger.error(f"Error obteniendo estado: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error obteniendo estado del modelo: {str(e)}"
        )


@router.post("/modelo/toggle", response_model=RespuestaAPI)
def toggle_modelo(
    request: ActivarModeloRequest,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    try:
        modelo = _buscar_modelo(bd, request)

        if not modelo:
            raise HTTPException(status_code=404, detail="Modelo no encontrado")

        if modelo.activo:
            modelo.activo = False
            mensaje = f"Modelo '{modelo.nombre}' desactivado"
        else:
            if request.exclusivo:
                activar_con_reemplazo_por_categoria(bd, modelo)
                bd.flush()
                bd.expire_all()
            modelo.activo = True
            modelo.fecha_activacion = datetime.now()
            mensaje = f"Modelo '{modelo.nombre}' activado"
            if not request.exclusivo:
                mensaje += " (sin desactivar los demás)"

        bd.commit()

        try:
            from app.servicios.gestor_reconocimiento import limpiar_cache
            limpiar_cache()
            logger.info(f"[TOGGLE] Cache de reconocimiento limpiada tras {mensaje}")
        except Exception as e:
            logger.warning(f"[TOGGLE] No se pudo limpiar cache: {e}")

        total_activos = bd.query(ModeloIA).filter(ModeloIA.activo == True).count()

        return RespuestaAPI(
            exito=True, mensaje=mensaje,
            datos={"activo": modelo.activo, "exclusivo": request.exclusivo, "total_activos": total_activos}
        )

    except HTTPException:
        bd.rollback()
        raise
    except Exception as e:
        bd.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/modelos", response_model=RespuestaAPI)
def listar_modelos(
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    try:
        modelos_completos = [_detalle_modelo(modelo) for modelo in bd.query(ModeloIA).all()]

        modelos_completos.sort(key=lambda x: x.get("fecha_entrenamiento") or "", reverse=True)

        logger.info(f"Respuesta final con {len(modelos_completos)} modelos")

        return RespuestaAPI(
            exito=True,
            mensaje=f"Se encontraron {len(modelos_completos)} modelos",
            datos=modelos_completos
        )

    except Exception as e:
        logger.error(f"Error listando modelos: {e}")
        return RespuestaAPI(exito=False, mensaje=f"Error listando modelos: {str(e)}")


@router.post("/modelo/activar", response_model=RespuestaAPI)
def activar_modelo(
    request: ActivarModeloRequest,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    try:
        modelo = _buscar_modelo(bd, request)

        if not modelo:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Modelo '{request.nombre_modelo or request.modelo_id}' no encontrado en la base de datos"
            )

        if not modelo.ruta_archivo or not os.path.exists(modelo.ruta_archivo):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El archivo del modelo no existe en disco: {modelo.ruta_archivo}"
            )

        if request.exclusivo:
            activar_con_reemplazo_por_categoria(bd, modelo)
            bd.flush()
            bd.expire_all()

        modelo.activo = True
        modelo.fecha_activacion = datetime.now()
        bd.commit()
        bd.refresh(modelo)

        try:
            from app.servicios.gestor_reconocimiento import limpiar_cache
            limpiar_cache()
            logger.info(f"[ACTIVAR] Cache de reconocimiento limpiada tras activar '{modelo.nombre}'")
        except Exception as e:
            logger.warning(f"[ACTIVAR] No se pudo limpiar cache: {e}")

        total_activos = bd.query(ModeloIA).filter(ModeloIA.activo == True).count()

        return RespuestaAPI(
            exito=True,
            mensaje=f"Modelo '{modelo.nombre}' activado exitosamente",
            datos={
                "modelo_id": modelo.id,
                "nombre": modelo.nombre,
                "accuracy": modelo.accuracy,
                "num_clases": modelo.num_clases,
                "activo": modelo.activo,
                "exclusivo": request.exclusivo,
                "total_activos": total_activos,
                "estado_texto": "Activo" if modelo.activo else "Inactivo"
            }
        )

    except HTTPException:
        bd.rollback()
        raise
    except Exception as e:
        bd.rollback()
        logger.error(f"Error activando modelo: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error activando modelo: {str(e)}"
        )


@router.post("/datos-entrenamiento/subir", response_model=RespuestaAPI)
async def subir_datos_entrenamiento(
    archivos: List[UploadFile] = File(...),
    categoria: str = "general",
    usuario_actual: Usuario = Depends(requiere_permiso("dataset.videos.gestionar"))
):
    if not re.fullmatch(r"[\w\-]{1,50}", categoria):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Categoria invalida: use solo letras, numeros, guion y guion bajo"
        )

    try:
        rutas_guardadas = []

        for archivo in archivos:
            if not (archivo.content_type or "").startswith('image/'):
                continue

            ruta_relativa, ruta_completa = await archivo_service.subir_imagen_entrenamiento(
                archivo, categoria
            )
            rutas_guardadas.append(ruta_relativa)

        return RespuestaAPI(
            exito=True,
            mensaje=f"Se subieron {len(rutas_guardadas)} archivos para entrenamiento",
            datos={"archivos_subidos": rutas_guardadas}
        )

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al subir datos de entrenamiento: {str(e)}"
        )


@router.get("/reportes/uso", response_model=RespuestaAPI)
def generar_reporte_uso(
    fecha_inicio: str = None,
    fecha_fin: str = None,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.reportes.ver")),
    bd: Session = Depends(obtener_bd)
):
    try:
        from datetime import timedelta

        condiciones_fecha = []

        if fecha_inicio:
            try:
                fecha_inicio_dt = datetime.fromisoformat(fecha_inicio.replace('Z', '+00:00'))
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Formato de fecha inicio invalido"
                )
            condiciones_fecha.append(SesionEstudio.fecha_inicio >= fecha_inicio_dt)

        if fecha_fin:
            try:
                fecha_fin_dt = datetime.fromisoformat(fecha_fin.replace('Z', '+00:00'))
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Formato de fecha fin invalido"
                )
            fecha_fin_dt = fecha_fin_dt.replace(hour=23, minute=59, second=59)
            condiciones_fecha.append(SesionEstudio.fecha_inicio <= fecha_fin_dt)

        base = bd.query(SesionEstudio)
        if condiciones_fecha:
            base = base.filter(and_(*condiciones_fecha))

        total_sesiones = base.count()
        sesiones_completadas = base.filter(SesionEstudio.duracion_segundos > 0).count()
        tiempo_total_segundos = base.with_entities(
            func.coalesce(func.sum(SesionEstudio.duracion_segundos), 0)
        ).scalar() or 0
        usuarios_unicos = base.with_entities(
            func.count(func.distinct(SesionEstudio.usuario_id))
        ).scalar() or 0
        tiempo_promedio_segundos = tiempo_total_segundos / total_sesiones if total_sesiones > 0 else 0

        lecciones_populares = base.filter(SesionEstudio.leccion_id.isnot(None)).with_entities(
            SesionEstudio.leccion_id,
            func.count(SesionEstudio.id).label('total_sesiones'),
            func.avg(SesionEstudio.duracion_segundos).label('tiempo_promedio')
        ).group_by(SesionEstudio.leccion_id).order_by(func.count(SesionEstudio.id).desc()).limit(10).all()

        sesiones_por_tipo = base.with_entities(
            SesionEstudio.tipo_sesion,
            func.count(SesionEstudio.id).label('cantidad'),
            func.sum(SesionEstudio.duracion_segundos).label('tiempo_total')
        ).group_by(SesionEstudio.tipo_sesion).all()

        fecha_limite = datetime.now() - timedelta(days=7)
        actividad_por_dia = bd.query(
            func.date(SesionEstudio.fecha_inicio).label('fecha'),
            func.count(SesionEstudio.id).label('sesiones'),
            func.sum(SesionEstudio.duracion_segundos).label('tiempo_total')
        ).filter(
            SesionEstudio.fecha_inicio >= fecha_limite
        ).group_by(
            func.date(SesionEstudio.fecha_inicio)
        ).order_by(
            func.date(SesionEstudio.fecha_inicio).desc()
        ).all()

        consulta_precision = bd.query(func.avg(Progreso.mejor_precision)).filter(
            Progreso.mejor_precision.isnot(None)
        )
        if condiciones_fecha:
            usuarios_periodo = base.with_entities(SesionEstudio.usuario_id).distinct().subquery()
            consulta_precision = consulta_precision.filter(
                Progreso.usuario_id.in_(bd.query(usuarios_periodo.c.usuario_id))
            )
        precision_promedio = consulta_precision.scalar()
        puntuacion_promedio = float(precision_promedio) * 100 if precision_promedio else 0

        reporte = {
            "total_sesiones": total_sesiones,
            "sesiones_completadas": sesiones_completadas,
            "usuarios_activos": usuarios_unicos,
            "tiempo_promedio_sesion": round(tiempo_promedio_segundos, 2),
            "tiempo_total_estudio": tiempo_total_segundos,
            "puntuacion_promedio": round(puntuacion_promedio, 2),
            "lecciones_mas_populares": [
                {
                    "leccion_id": lp.leccion_id,
                    "completadas": lp.total_sesiones,
                    "tiempo_promedio": lp.tiempo_promedio or 0
                }
                for lp in lecciones_populares
            ],
            "sesiones_por_tipo": [
                {
                    "tipo": st.tipo_sesion,
                    "cantidad": st.cantidad,
                    "tiempo_total": st.tiempo_total or 0
                }
                for st in sesiones_por_tipo
            ],
            "actividad_por_dia": [
                {
                    "fecha": str(ad.fecha),
                    "sesiones": ad.sesiones,
                    "tiempo_total": ad.tiempo_total or 0
                }
                for ad in actividad_por_dia
            ],
            "fecha_inicio": fecha_inicio,
            "fecha_fin": fecha_fin,
            "periodo_analizado": f"{fecha_inicio} a {fecha_fin}" if fecha_inicio and fecha_fin else "Todo el periodo"
        }

        logger.info(f"Reporte generado: {total_sesiones} sesiones, {usuarios_unicos} usuarios")

        return RespuestaAPI(exito=True, mensaje="Reporte generado exitosamente", datos=reporte)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al generar reporte: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al generar reporte: {str(e)}"
        )


@router.delete("/limpiar-archivos-temp", response_model=RespuestaAPI)
def limpiar_archivos_temporales(
    usuario_actual: Usuario = Depends(requiere_permiso("admin.archivos.limpiar"))
):
    try:
        temp_dir = "archivos_subidos/temp"
        if not os.path.exists(temp_dir):
            return RespuestaAPI(exito=True, mensaje="No hay archivos temporales para eliminar")

        archivos_eliminados = 0
        for archivo in os.listdir(temp_dir):
            ruta_archivo = os.path.join(temp_dir, archivo)
            if os.path.isfile(ruta_archivo):
                os.remove(ruta_archivo)
                archivos_eliminados += 1

        return RespuestaAPI(
            exito=True,
            mensaje=f"Se eliminaron {archivos_eliminados} archivos temporales"
        )

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al limpiar archivos temporales: {str(e)}"
        )


@router.get("/usuarios/{usuario_id}/progreso-detallado", response_model=RespuestaAPI)
def obtener_progreso_detallado_usuario(
    usuario_id: int,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.usuarios.ver_estadisticas")),
    bd: Session = Depends(obtener_bd)
):
    try:
        usuario = bd.query(Usuario).filter(Usuario.id == usuario_id).first()
        if not usuario:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

        progresos = bd.query(Progreso).join(Leccion).filter(
            Progreso.usuario_id == usuario_id
        ).all()

        progreso_detallado = []
        for progreso in progresos:
            tiempo_empleado = 0
            if progreso.fecha_inicio and progreso.fecha_completada:
                tiempo_empleado = (progreso.fecha_completada - progreso.fecha_inicio).total_seconds() / 60

            progreso_detallado.append({
                "leccion_id": progreso.leccion_id,
                "titulo_leccion": progreso.leccion.titulo if progreso.leccion else "Sin titulo",
                "completado": progreso.completada,
                "puntuacion": round(progreso.mejor_precision * 100, 2) if progreso.mejor_precision else 0,
                "total_puntos": progreso.total_puntos or 0,
                "total_intentos": progreso.total_intentos or 0,
                "tiempo_completado": round(tiempo_empleado, 2),
                "fecha_inicio": _iso(progreso.fecha_inicio),
                "fecha_completado": _iso(progreso.fecha_completada),
                "ultima_practica": _iso(progreso.ultima_practica),
                "estrella_dorada": progreso.tiene_estrella_dorada
            })

        return RespuestaAPI(
            exito=True,
            mensaje="Progreso detallado obtenido exitosamente",
            datos={
                "usuario": {
                    "id": usuario.id,
                    "nombre_completo": usuario.nombre_usuario,
                    "email": usuario.email
                },
                "progreso": progreso_detallado,
                "resumen": {
                    "total_lecciones": len(progreso_detallado),
                    "completadas": sum(1 for p in progreso_detallado if p["completado"]),
                    "puntos_totales": sum(p["total_puntos"] for p in progreso_detallado),
                    "precision_promedio": round(
                        sum(p["puntuacion"] for p in progreso_detallado) / len(progreso_detallado), 2
                    ) if progreso_detallado else 0
                }
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en progreso detallado: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error obteniendo progreso detallado: {str(e)}"
        )


@router.get("/estadisticas-entrenamiento", response_model=RespuestaAPI)
def obtener_estadisticas_entrenamiento(
    categoria_ids: Optional[List[int]] = Query(None),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    try:
        ids = categoria_ids or _categorias_con_videos(bd)
        estadisticas = dataset_service.obtener_estadisticas_dataset(bd)
        validacion = servicio_entrenamiento.validar_dataset_entrenamiento(ids, bd)

        return RespuestaAPI(
            exito=True,
            mensaje="Estadisticas obtenidas exitosamente",
            datos={
                "estadisticas": estadisticas,
                "validacion": validacion
            }
        )

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error obteniendo estadisticas: {str(e)}"
        )


@router.post("/modelos/activar-multiples")
def activar_multiples_modelos(
    solicitud: ActivarMultiplesRequest,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    db: Session = Depends(obtener_bd)
):
    try:
        nombres = solicitud.nombres_modelos

        logger.info(f"[ACTIVAR-MULTIPLES] Activando: {nombres}")

        if len(nombres) < 1:
            raise HTTPException(status_code=400, detail="Debes indicar al menos un modelo")

        modelos = {
            m.nombre: m for m in db.query(ModeloIA).filter(ModeloIA.nombre.in_(nombres)).all()
        }
        no_encontrados = [n for n in nombres if n not in modelos]

        if not modelos:
            raise HTTPException(
                status_code=404,
                detail=f"No se encontró ningún modelo de {nombres}; no se cambió nada"
            )

        sin_archivo = [
            m.nombre for m in modelos.values()
            if not m.ruta_archivo or not os.path.exists(m.ruta_archivo)
        ]
        if sin_archivo:
            raise HTTPException(
                status_code=400,
                detail=f"Falta el archivo .pth de: {sin_archivo}; no se cambió nada"
            )

        ids_objetivo = {modelos[n].id for n in nombres if n in modelos}

        db.query(ModeloIA).filter(~ModeloIA.id.in_(ids_objetivo)).update(
            {"activo": False}, synchronize_session=False
        )
        db.flush()
        db.expire_all()

        modelos_activados = []
        for nombre in nombres:
            modelo = modelos.get(nombre)
            if not modelo:
                continue

            modelo.activo = True
            modelo.fecha_activacion = datetime.now()
            modelos_activados.append(nombre)

        db.commit()

        try:
            from app.servicios.gestor_reconocimiento import limpiar_cache
            limpiar_cache()
        except Exception as e:
            logger.warning(f"[ACTIVAR-MULTIPLES] No se pudo limpiar cache: {e}")

        return {
            "exito": True,
            "mensaje": f"Se activaron {len(modelos_activados)} modelos correctamente",
            "datos": {
                "modelos_activados": modelos_activados,
                "modelos_no_encontrados": no_encontrados,
                "total_modelos": len(modelos_activados)
            }
        }

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error activando modelos: {str(e)}")


@router.post("/modelos/desactivar-todos")
def desactivar_todos_modelos(
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    db: Session = Depends(obtener_bd)
):
    try:
        total = db.query(ModeloIA).filter(ModeloIA.activo == True).count()

        db.query(ModeloIA).update({"activo": False}, synchronize_session=False)
        db.commit()

        try:
            from app.servicios.gestor_reconocimiento import limpiar_cache
            limpiar_cache()
        except Exception as e:
            logger.warning(f"[DESACTIVAR-TODOS] No se pudo limpiar cache: {e}")

        return {
            "exito": True,
            "mensaje": f"Se desactivaron {total} modelos",
            "datos": {"modelos_desactivados": total}
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@router.get("/modelos/activos")
def obtener_modelos_activos(
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    db: Session = Depends(obtener_bd)
):
    try:
        modelos = db.query(ModeloIA).filter(ModeloIA.activo == True).all()

        config = [
            {
                "nombre": modelo.nombre,
                "accuracy": modelo.accuracy or 0.0,
                "num_clases": modelo.num_clases or 0,
                "tipo": getattr(modelo, 'tipo_modelo', 'LSTM'),
                "fecha_activacion": _iso(getattr(modelo, "fecha_activacion", None))
            }
            for modelo in modelos
        ]

        return {
            "exito": True,
            "mensaje": f"{len(modelos)} modelos activos",
            "datos": {
                "total_modelos": len(modelos),
                "modelos": config
            }
        }
    except Exception as e:
        return {
            "exito": False,
            "mensaje": f"Error: {str(e)}",
            "datos": {"total_modelos": 0, "modelos": []}
        }


@router.get("/modelos/{nombre_modelo}/videos")
def obtener_videos_modelo(
    nombre_modelo: str,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    db: Session = Depends(obtener_bd)
):
    modelo = db.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first()

    if not modelo:
        raise HTTPException(status_code=404, detail=f"Modelo '{nombre_modelo}' no encontrado")

    videos = [
        {
            "id": v.id,
            "sena": v.sena,
            "duracion_segundos": v.duracion_segundos,
            "frames_extraidos": v.frames_extraidos,
            "fecha_subida": _iso(v.fecha_subida)
        }
        for v in modelo.videos_entrenamiento
    ]

    return {
        "exito": True,
        "mensaje": f"Videos del modelo '{nombre_modelo}'",
        "datos": {
            "total": len(videos),
            "videos": videos
        }
    }


@router.get("/diagnostico/seleccion-modelos")
def diagnostico_seleccion_modelos(
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    db: Session = Depends(obtener_bd)
):
    from app.modelos.categoria import Categoria
    from app.modelos.dataset import CategoriaDataset

    categorias = db.query(Categoria).order_by(Categoria.id).all()
    dataset_cats = db.query(CategoriaDataset).order_by(CategoriaDataset.id).all()
    modelos = db.query(ModeloIA).order_by(ModeloIA.id).all()

    modelos_por_id = {m.id: m for m in modelos}

    cat_info = []
    for c in categorias:
        modelo = modelos_por_id.get(c.modelo_ia_id) if c.modelo_ia_id else None
        cat_info.append({
            "categoria_id": c.id,
            "nombre": c.nombre,
            "modelo_ia_id": c.modelo_ia_id,
            "modelo_nombre": modelo.nombre if modelo else None,
            "modelo_activo": modelo.activo if modelo else None,
        })

    ds_info = []
    for dc in dataset_cats:
        ds_info.append({
            "dataset_id": dc.id,
            "nombre": dc.nombre,
            "categoria_id": dc.categoria_id,
        })

    mod_info = []
    for m in modelos:
        mod_info.append({
            "id": m.id,
            "nombre": m.nombre,
            "activo": m.activo,
            "num_clases": m.num_clases,
            "fecha_entrenamiento": _iso(m.fecha_entrenamiento),
            "fecha_activacion": _iso(getattr(m, "fecha_activacion", None)),
        })

    activos = [m for m in modelos if m.activo]
    mas_reciente = None
    if activos:
        mas_reciente = max(
            activos,
            key=lambda m: (m.fecha_entrenamiento or datetime.min, m.id)
        )

    return {
        "exito": True,
        "mensaje": "Diagnóstico generado",
        "datos": {
            "categorias": cat_info,
            "dataset_categorias": ds_info,
            "modelos": mod_info,
            "fallback_actual": {
                "modelo_id": mas_reciente.id if mas_reciente else None,
                "modelo_nombre": mas_reciente.nombre if mas_reciente else None,
            }
        }
    }


@router.post("/modelos/{nombre_modelo}/activar-forzado")
def activar_modelo_forzado(
    nombre_modelo: str,
    razon: str = Query(..., min_length=10),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    from app.servicios.gestor_versiones import activar_modelo

    try:
        modelo = activar_modelo(bd, nombre_modelo, forzar=True, razon=razon)
        return RespuestaAPI(
            exito=True,
            mensaje=f"Modelo '{nombre_modelo}' activado forzadamente",
            datos={
                "id": modelo.id,
                "nombre": modelo.nombre,
                "activo": True,
                "razon_registrada": razon,
            },
        )
    except ValueError as e:
        bd.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        bd.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/modelos/{nombre_modelo}/validar-antes-de-activar")
def validar_activacion_dry_run(
    nombre_modelo: str,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    from app.servicios.gestor_versiones import validar_antes_de_activar

    modelo = bd.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first()
    if not modelo:
        raise HTTPException(status_code=404, detail="Modelo no encontrado")

    acc_por_clase = {}
    if modelo.ruta_archivo and os.path.exists(modelo.ruta_archivo):
        try:
            import torch
            checkpoint = torch.load(modelo.ruta_archivo, map_location="cpu", weights_only=True)
            acc_por_clase = checkpoint.get("accuracy_por_clase", {})
        except Exception as e:
            logger.warning(f"No se pudo leer checkpoint: {e}")

    regresiones = validar_antes_de_activar(bd, nombre_modelo, acc_por_clase)

    return RespuestaAPI(
        exito=True,
        mensaje=(
            "Se puede activar sin problemas" if not regresiones
            else f"Regresión detectada en {len(regresiones)} clase(s)"
        ),
        datos={
            "nombre_modelo": nombre_modelo,
            "valido": not regresiones,
            "regresiones": regresiones,
            "accuracy_por_clase": acc_por_clase,
        }
    )


@router.get("/versiones")
def obtener_versiones(
    categoria_id: Optional[int] = Query(None),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    from app.servicios.gestor_versiones import listar_versiones

    versiones = listar_versiones(bd, categoria_id)
    return RespuestaAPI(
        exito=True,
        mensaje=f"{len(versiones)} versión(es) encontrada(s)",
        datos={"versiones": versiones, "total": len(versiones)},
    )


@router.post("/versiones/{version_id}/restaurar")
def restaurar_version_modelo(
    version_id: int,
    razon: str = Query(..., min_length=10),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd)
):
    from app.servicios.gestor_versiones import restaurar_version

    try:
        modelo = restaurar_version(bd, version_id, razon)
        return RespuestaAPI(
            exito=True,
            mensaje=f"Versión {version_id} restaurada. Modelo '{modelo.nombre}' activo",
            datos={"modelo_id": modelo.id, "nombre": modelo.nombre, "activo": True},
        )
    except ValueError as e:
        bd.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        bd.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/modelos/{nombre_modelo}/canary", response_model=RespuestaAPI)
def crear_canary(
    nombre_modelo: str,
    request: IniciarCanaryRequest,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd),
):
    from app.servicios.canary import iniciar_canary

    modelo = bd.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first()
    if not modelo:
        raise HTTPException(status_code=404, detail=f"Modelo '{nombre_modelo}' no encontrado")

    try:
        canary = iniciar_canary(
            bd,
            modelo_nuevo_id=modelo.id,
            porcentaje=request.porcentaje,
            horas=request.horas,
            categoria_id=request.categoria_id,
            creado_por=usuario_actual.id,
            razon=request.razon,
        )
    except ValueError as e:
        bd.rollback()
        raise HTTPException(status_code=400, detail=str(e))

    return RespuestaAPI(
        exito=True,
        mensaje=f"Canary #{canary.id} iniciado para '{nombre_modelo}'",
        datos=_serializar_canary(canary),
    )


@router.get("/canary", response_model=RespuestaAPI)
def listar_canarys(
    estado: Optional[str] = Query(None),
    categoria_id: Optional[int] = Query(None),
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd),
):
    from app.modelos.deployment_modelo import CanaryDeployment

    q = bd.query(CanaryDeployment)
    if estado:
        q = q.filter(CanaryDeployment.estado == estado)
    if categoria_id is not None:
        q = q.filter(CanaryDeployment.categoria_id == categoria_id)

    canarys = q.order_by(CanaryDeployment.fecha_inicio.desc()).all()
    return RespuestaAPI(
        exito=True,
        mensaje=f"{len(canarys)} canary(s)",
        datos=[_serializar_canary(c) for c in canarys],
    )


@router.get("/canary/{canary_id}", response_model=RespuestaAPI)
def obtener_canary(
    canary_id: int,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd),
):
    from app.modelos.deployment_modelo import CanaryDeployment

    canary = bd.query(CanaryDeployment).filter(CanaryDeployment.id == canary_id).first()
    if not canary:
        raise HTTPException(status_code=404, detail="Canary no encontrado")
    return RespuestaAPI(exito=True, mensaje="Canary", datos=_serializar_canary(canary))


@router.post("/canary/{canary_id}/promover", response_model=RespuestaAPI)
def promover_canary(
    canary_id: int,
    request: RazonCanaryRequest,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd),
):
    from app.modelos.deployment_modelo import CanaryDeployment
    from app.servicios.canary import _promover

    if len((request.razon or "").strip()) < 10:
        raise HTTPException(status_code=400, detail="La razon debe tener al menos 10 caracteres")

    canary = bd.query(CanaryDeployment).filter(CanaryDeployment.id == canary_id).first()
    if not canary:
        raise HTTPException(status_code=404, detail="Canary no encontrado")
    if canary.estado != "activo":
        raise HTTPException(status_code=400, detail=f"Canary en estado '{canary.estado}', no activo")

    _promover(bd, canary)
    canary.razon_promocion = f"Manual: {request.razon}"
    bd.commit()
    bd.refresh(canary)

    return RespuestaAPI(
        exito=True,
        mensaje=f"Canary #{canary_id} {canary.estado}",
        datos=_serializar_canary(canary),
    )


@router.post("/canary/{canary_id}/revertir", response_model=RespuestaAPI)
def revertir_canary(
    canary_id: int,
    request: RazonCanaryRequest,
    usuario_actual: Usuario = Depends(requiere_permiso("modelos.gestionar")),
    bd: Session = Depends(obtener_bd),
):
    from app.modelos.deployment_modelo import CanaryDeployment
    from app.servicios.canary import _revertir

    if len((request.razon or "").strip()) < 10:
        raise HTTPException(status_code=400, detail="La razon debe tener al menos 10 caracteres")

    canary = bd.query(CanaryDeployment).filter(CanaryDeployment.id == canary_id).first()
    if not canary:
        raise HTTPException(status_code=404, detail="Canary no encontrado")
    if canary.estado != "activo":
        raise HTTPException(status_code=400, detail=f"Canary en estado '{canary.estado}', no activo")

    _revertir(bd, canary, f"Manual: {request.razon}")
    bd.commit()
    bd.refresh(canary)

    return RespuestaAPI(
        exito=True,
        mensaje=f"Canary #{canary_id} revertido (datos conservados)",
        datos=_serializar_canary(canary),
    )