import os
import gc
import json
import uuid
import asyncio
import threading
import subprocess
import logging
from pathlib import Path
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session
from sqlalchemy import case, func

from ..modelos.dataset import CategoriaDataset, VideoDataset, EstadoVideo
from ..servicios.config_tipo_senas import detectar_tipo_sena
from ..servicios.drive_service import (
    subir_archivo_a_drive,
    eliminar_archivo_de_drive,
    descargar_videos_temporalmente,
    limpiar_carpeta_temporal,
)
from ..servicios.extractor_secuencias import (
    crear_detector_manos,
    landmarks_de_frame,
    construir_secuencia,
    extraer_secuencia_landmarks,
    secuencia_desde_keypoints,
    detectar_lateralidad,
    ResultadoSecuencia,
    VERSION_SECUENCIAS,
)
from ..utilidades.redis_cliente import obtener_redis

logger = logging.getLogger(__name__)

MAX_COPIAS_POR_VIDEO = 6

CLAVE_ESTADO_COPIAS = "signafree:copias:estado"
TTL_EN_CURSO = 900
TTL_FINAL = 3600

_LUA_RESERVAR = """
local cur = redis.call('GET', KEYS[1])
if cur then
  local ok, d = pcall(cjson.decode, cur)
  if ok and d.en_curso then return 0 end
end
redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
return 1
"""


def _leer_copias_por_video() -> int:
    try:
        valor = int(os.getenv("COPIAS_AUMENTADAS_POR_VIDEO", "3"))
    except (TypeError, ValueError):
        valor = 3
    return max(0, min(MAX_COPIAS_POR_VIDEO, valor))


def _estado_copias_inicial() -> Dict[str, Any]:
    return {
        "en_curso": False,
        "total": 0,
        "procesados": 0,
        "videos_con_copias": 0,
        "copias_generadas": 0,
        "omitidos_keypoints_cliente": 0,
        "omitidos_con_copias": 0,
        "sin_archivo": [],
        "sin_copias_validas": [],
        "mensaje": "Sin procesos de copias",
        "fecha_inicio": None,
        "fecha_fin": None,
        "iniciado_en": None,
    }


class DatasetService:

    def __init__(self):
        self.video_dir = Path("archivos_subidos") / "videos_dataset"
        self.video_dir.mkdir(parents=True, exist_ok=True)

        self.secuencias_dir = Path("archivos_subidos") / "secuencias_dataset"
        self.secuencias_dir.mkdir(parents=True, exist_ok=True)

        self.num_frames = 20

        self.max_procesos_simultaneos = max(1, int(os.getenv("DATASET_MAX_PROCESOS", "2")))
        self._semaforo: Optional[asyncio.Semaphore] = None

        self._lock_extraccion = threading.Lock()
        self.reintentos_extraccion = max(0, int(os.getenv("DATASET_REINTENTOS_EXTRACCION", "1")))

        self.copias_por_video = _leer_copias_por_video()

        self.ffmpeg_disponible = self._verificar_ffmpeg()

        logger.info(f"DatasetService inicializado - FFmpeg: {'Disponible' if self.ffmpeg_disponible else 'No disponible'}")

    def _obtener_semaforo(self) -> asyncio.Semaphore:
        if self._semaforo is None:
            self._semaforo = asyncio.Semaphore(self.max_procesos_simultaneos)
        return self._semaforo

    def _verificar_ffmpeg(self) -> bool:
        try:
            result = subprocess.run(
                ['ffmpeg', '-version'],
                capture_output=True,
                text=True,
                timeout=5
            )
            return result.returncode == 0
        except Exception:
            return False

    @staticmethod
    def _borrar_si_existe(ruta: Any) -> None:
        if not ruta:
            return
        try:
            if os.path.exists(ruta):
                os.remove(ruta)
        except Exception as e:
            logger.warning(f"No se pudo eliminar {ruta}: {e}")

    @staticmethod
    def _parsear_keypoints(keypoints: Optional[str]) -> Optional[list]:
        if not keypoints:
            return None
        try:
            datos_kp = json.loads(keypoints)
            if isinstance(datos_kp, list) and datos_kp:
                return datos_kp
        except Exception as e:
            logger.warning(f"No se pudo parsear 'keypoints' del cliente, se usará extracción por video: {e}")
        return None

    def _convertir_a_mp4(self, ruta_origen: str, ruta_mp4: str) -> bool:
        if not self.ffmpeg_disponible:
            logger.warning("FFmpeg no disponible, saltando conversión")
            return False

        try:
            cmd = [
                'ffmpeg',
                '-i', ruta_origen,
                '-c:v', 'libx264',
                '-preset', 'veryfast',
                '-crf', '20',
                '-pix_fmt', 'yuv420p',
                '-movflags', '+faststart',
                '-an',
                '-y',
                ruta_mp4
            ]

            logger.info(f"Convirtiendo a MP4: {os.path.basename(ruta_origen)}")

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60
            )

            if result.returncode == 0 and os.path.exists(ruta_mp4):
                tamaño_mp4 = os.path.getsize(ruta_mp4)
                if tamaño_mp4 > 1024:
                    logger.info(f"Conversión exitosa: {tamaño_mp4:,} bytes")
                    return True
                logger.error(f"MP4 muy pequeño: {tamaño_mp4} bytes")
                self._borrar_si_existe(ruta_mp4)
                return False

            logger.error(f"FFmpeg falló con código {result.returncode}")
            if result.stderr:
                logger.error(f"Error FFmpeg: {result.stderr[:500]}")
            self._borrar_si_existe(ruta_mp4)
            return False

        except subprocess.TimeoutExpired:
            logger.error("Timeout en conversión FFmpeg (60s)")
            self._borrar_si_existe(ruta_mp4)
            return False
        except Exception as e:
            logger.error(f"Error en conversión: {e}")
            self._borrar_si_existe(ruta_mp4)
            return False

    def _procesar_secuencia(
        self,
        nombre_sena: str,
        ruta_video: Optional[str] = None,
        keypoints_cliente: Optional[list] = None,
    ) -> Tuple[int, float, float, int, float, Optional[ResultadoSecuencia], Optional[str]]:
        num_frames = self.num_frames
        usa_keypoints_cliente = keypoints_cliente is not None and len(keypoints_cliente) > 0
        intentos = 1 if usa_keypoints_cliente else 1 + self.reintentos_extraccion
        ultimo_error: Optional[str] = None

        for intento in range(1, intentos + 1):
            try:
                if usa_keypoints_cliente:
                    arrs = [np.asarray(k, dtype=np.float32) for k in keypoints_cliente]
                    resultado = secuencia_desde_keypoints(arrs, num_frames, fps=30.0)
                else:
                    with self._lock_extraccion:
                        resultado = extraer_secuencia_landmarks(ruta_video, num_frames)

                if resultado is None:
                    ultimo_error = "El extractor no devolvió ninguna secuencia"
                    logger.warning(f"Extracción sin resultado ({nombre_sena}), intento {intento}/{intentos}")
                    continue

                duracion = resultado.frames_totales / resultado.fps if resultado.fps > 0 else 1.0

                return (
                    resultado.keypoints_validos,
                    resultado.calidad,
                    resultado.fps,
                    resultado.frames_totales,
                    duracion,
                    resultado,
                    None
                )

            except Exception as e:
                ultimo_error = f"{type(e).__name__}: {str(e)[:200]}"
                logger.error(
                    f"Error procesando secuencia ({nombre_sena}), intento {intento}/{intentos}: {e}",
                    exc_info=True
                )

        return 0, 0.5, 30.0, 0, 1.0, None, ultimo_error

    def _calcular_aprobacion(
        self,
        keypoints_extraidos: int,
        resultado: Optional[ResultadoSecuencia],
        nombre_sena: str,
    ) -> Tuple[bool, int]:
        umbral_densidad = max(3, int(self.num_frames * 0.6))

        if resultado is None:
            return False, umbral_densidad

        fps = resultado.fps if resultado.fps and resultado.fps > 0 else 30.0
        frames_detectados_minimos = max(5, int(fps * 0.3))

        aprobado = (
            keypoints_extraidos >= umbral_densidad
            and resultado.frames_detectados >= frames_detectados_minimos
        )
        return aprobado, umbral_densidad

    def _guardar_secuencia(self, video_id: int, resultado: Optional[ResultadoSecuencia]) -> None:
        if resultado is None:
            return

        try:
            np.savez_compressed(
                self.secuencias_dir / f"{video_id}.npz",
                secuencia=resultado.secuencia,
                estado=resultado.estado,
                version=np.array(VERSION_SECUENCIAS),
            )
            logger.info(f"Secuencia guardada: {video_id}.npz {resultado.secuencia.shape}")
        except Exception as e:
            logger.warning(f"No se pudo guardar la secuencia del video {video_id}: {e}")

    def _guardar_keypoints_cliente(self, video_id: int, keypoints_cliente: Optional[list]) -> None:
        if not keypoints_cliente:
            return

        try:
            arr = np.array(keypoints_cliente, dtype=np.float32)
            np.savez_compressed(self.secuencias_dir / f"{video_id}_kp_cliente.npz", keypoints=arr)
            logger.info(f"Keypoints del cliente guardados: {video_id}_kp_cliente.npz {arr.shape}")
        except Exception as e:
            logger.warning(f"No se pudieron guardar los keypoints del cliente del video {video_id}: {e}")

    def _cargar_keypoints_cliente(self, video_id: int) -> Optional[list]:
        ruta = self.secuencias_dir / f"{video_id}_kp_cliente.npz"
        if not ruta.exists():
            return None

        try:
            with np.load(ruta) as datos:
                return list(datos["keypoints"])
        except Exception as e:
            logger.warning(f"No se pudieron leer los keypoints del cliente del video {video_id}: {e}")
            return None

    def _rutas_copias(self, video_id: int) -> List[Path]:
        return sorted(self.secuencias_dir.glob(f"{video_id}_aug*.npz"))

    def contar_copias(self, video_id: int) -> int:
        return len(self._rutas_copias(video_id))

    def eliminar_copias(self, video_id: int) -> int:
        eliminadas = 0
        for ruta in self._rutas_copias(video_id):
            try:
                ruta.unlink()
                eliminadas += 1
            except Exception as e:
                logger.warning(f"No se pudo eliminar la copia {ruta.name}: {e}")
        return eliminadas

    def _guardar_copias(self, video_id: int, copias: List[Tuple[int, ResultadoSecuencia]]) -> int:
        if not copias:
            return 0

        self.eliminar_copias(video_id)
        guardadas = 0
        for indice, resultado in copias:
            try:
                np.savez_compressed(
                    self.secuencias_dir / f"{video_id}_aug{indice}.npz",
                    secuencia=resultado.secuencia,
                    estado=resultado.estado,
                    version=np.array(VERSION_SECUENCIAS),
                )
                guardadas += 1
            except Exception as e:
                logger.warning(f"No se pudo guardar la copia {indice} del video {video_id}: {e}")

        if guardadas:
            logger.info(f"Video {video_id}: {guardadas} copias aumentadas guardadas")
        return guardadas

    @staticmethod
    def _especificaciones_copias(semilla: int, sena: str, cantidad: int) -> List[Dict[str, Any]]:
        if cantidad <= 0:
            return []

        estatica = detectar_tipo_sena(sena) == 'ESTATICA'
        rng = np.random.default_rng(int(semilla) * 7919 + 13)
        especificaciones: List[Dict[str, Any]] = []

        for k in range(cantidad):
            if k == 0 and estatica:
                especificaciones.append({
                    "espejo": True, "angulo": 0.0, "escala": 1.0,
                    "tx": 0.0, "ty": 0.0, "alfa": 1.0, "beta": 0.0,
                })
                continue

            especificaciones.append({
                "espejo": bool(estatica and k % 2 == 0),
                "angulo": float(rng.uniform(-8.0, 8.0)),
                "escala": float(rng.uniform(0.9, 1.12)),
                "tx": float(rng.uniform(-0.05, 0.05)),
                "ty": float(rng.uniform(-0.05, 0.05)),
                "alfa": float(rng.uniform(0.8, 1.25)),
                "beta": float(rng.uniform(-20.0, 20.0)),
            })

        return especificaciones

    @staticmethod
    def _crear_transformacion_frame(
        espejo: bool, angulo: float, escala: float,
        tx: float, ty: float, alfa: float, beta: float,
    ):
        def transformar(frame: np.ndarray) -> np.ndarray:
            resultado = frame
            alto, ancho = resultado.shape[:2]

            if espejo:
                resultado = cv2.flip(resultado, 1)

            if angulo != 0.0 or escala != 1.0 or tx != 0.0 or ty != 0.0:
                matriz = cv2.getRotationMatrix2D((ancho / 2.0, alto / 2.0), angulo, escala)
                matriz[0, 2] += tx * ancho
                matriz[1, 2] += ty * alto
                resultado = cv2.warpAffine(
                    resultado, matriz, (ancho, alto), borderMode=cv2.BORDER_REPLICATE
                )

            if alfa != 1.0 or beta != 0.0:
                resultado = cv2.convertScaleAbs(resultado, alpha=alfa, beta=beta)

            return resultado

        return transformar

    def _extraer_secuencia_transformada(self, ruta_video: str, transformar) -> Optional[ResultadoSecuencia]:
        cap = cv2.VideoCapture(ruta_video)
        if not cap.isOpened():
            return None

        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps or fps <= 0 or fps > 500:
            fps = 30.0

        filas: List[np.ndarray] = []
        presencias: List[np.ndarray] = []
        total = 0

        try:
            with crear_detector_manos(False, 0.5, 0.5) as hands:
                while True:
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        break
                    fila, presencia = landmarks_de_frame(transformar(frame), hands)
                    filas.append(fila)
                    presencias.append(presencia)
                    total += 1
        finally:
            cap.release()

        if not filas:
            return None

        return construir_secuencia(
            np.array(filas, dtype=np.float32),
            np.array(presencias, dtype=bool),
            self.num_frames, 8, fps, total,
        )

    def _generar_copias_desde_ruta(
        self, ruta_video: Optional[str], semilla: int, sena: str, cantidad: int
    ) -> List[Tuple[int, ResultadoSecuencia]]:
        copias: List[Tuple[int, ResultadoSecuencia]] = []

        if cantidad <= 0 or not ruta_video or not os.path.exists(ruta_video):
            return copias

        especificaciones = self._especificaciones_copias(semilla, sena, cantidad)

        for indice, especificacion in enumerate(especificaciones, start=1):
            try:
                transformar = self._crear_transformacion_frame(**especificacion)
                with self._lock_extraccion:
                    resultado = self._extraer_secuencia_transformada(ruta_video, transformar)
            except Exception as e:
                logger.warning(f"Copia {indice} de '{sena}' falló: {e}")
                continue

            if resultado is None:
                continue

            aprobado, _ = self._calcular_aprobacion(resultado.keypoints_validos, resultado, sena)
            if not aprobado:
                logger.info(f"Copia {indice} de '{sena}' descartada por baja detección de manos")
                continue

            copias.append((indice, resultado))

        return copias

    def reservar_generacion_copias(self, total: int) -> bool:
        estado = _estado_copias_inicial()
        ahora = datetime.now().isoformat()
        estado.update({
            "en_curso": True,
            "total": int(total),
            "mensaje": "Iniciando generación de copias...",
            "fecha_inicio": ahora,
            "iniciado_en": ahora,
        })
        script = obtener_redis().register_script(_LUA_RESERVAR)
        return bool(script(
            keys=[CLAVE_ESTADO_COPIAS],
            args=[json.dumps(estado), TTL_EN_CURSO],
        ))

    def obtener_estado_copias(self) -> Dict[str, Any]:
        crudo = obtener_redis().get(CLAVE_ESTADO_COPIAS)
        if not crudo:
            return _estado_copias_inicial()
        return json.loads(crudo)

    def _actualizar_estado_copias(self, **campos) -> None:
        estado = self.obtener_estado_copias()
        estado.update(campos)
        ttl = TTL_EN_CURSO if estado.get("en_curso") else TTL_FINAL
        obtener_redis().set(CLAVE_ESTADO_COPIAS, json.dumps(estado), ex=ttl)

    def marcar_error_copias(self, mensaje: str) -> None:
        self._actualizar_estado_copias(
            en_curso=False,
            mensaje=f"Error: {mensaje[:200]}",
            fecha_fin=datetime.now().isoformat(),
        )

    def generar_copias_lote(
        self,
        videos: List[VideoDataset],
        cantidad: Optional[int] = None,
        sobrescribir: bool = False,
    ) -> None:
        if cantidad is None:
            cantidad = self.copias_por_video
        cantidad = max(0, min(MAX_COPIAS_POR_VIDEO, int(cantidad)))

        carpeta_temporal = f"temp_copias_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        descargo_drive = False

        procesados = 0
        videos_con_copias = 0
        copias_generadas = 0
        omitidos_kp = 0
        omitidos_con_copias = 0
        sin_archivo: List[int] = []
        sin_copias_validas: List[int] = []

        def publicar(mensaje: str) -> None:
            self._actualizar_estado_copias(
                procesados=procesados,
                videos_con_copias=videos_con_copias,
                copias_generadas=copias_generadas,
                omitidos_keypoints_cliente=omitidos_kp,
                omitidos_con_copias=omitidos_con_copias,
                sin_archivo=list(sin_archivo),
                sin_copias_validas=list(sin_copias_validas),
                mensaje=mensaje,
            )

        try:
            if cantidad <= 0:
                publicar("Número de copias en 0, no hay nada que generar")
                return

            candidatos: List[VideoDataset] = []
            for video in videos:
                if (self.secuencias_dir / f"{video.id}_kp_cliente.npz").exists():
                    omitidos_kp += 1
                    procesados += 1
                    continue
                if not sobrescribir and self.contar_copias(video.id) > 0:
                    omitidos_con_copias += 1
                    procesados += 1
                    continue
                candidatos.append(video)

            publicar(f"{len(candidatos)} videos por procesar")

            locales = {
                v.id: v.ruta_video for v in candidatos
                if v.ruta_video and os.path.exists(v.ruta_video)
            }
            solo_drive = [v for v in candidatos if v.id not in locales and v.drive_file_id]

            rutas_temporales: Dict[int, str] = {}
            if solo_drive:
                publicar(f"Descargando {len(solo_drive)} videos desde Drive...")
                descargo_drive = True
                rutas_temporales = descargar_videos_temporalmente(
                    solo_drive, carpeta_temporal=carpeta_temporal
                )

            for video in candidatos:
                ruta = locales.get(video.id) or rutas_temporales.get(video.id)

                if not ruta or not os.path.exists(ruta):
                    sin_archivo.append(video.id)
                    procesados += 1
                    publicar(f"Procesando copias {procesados}/{len(videos)}...")
                    continue

                copias = self._generar_copias_desde_ruta(ruta, video.id, video.sena, cantidad)
                guardadas = self._guardar_copias(video.id, copias)

                if guardadas:
                    videos_con_copias += 1
                    copias_generadas += guardadas
                else:
                    sin_copias_validas.append(video.id)

                procesados += 1
                publicar(f"Procesando copias {procesados}/{len(videos)}...")

            publicar(
                f"Terminado: {copias_generadas} copias para {videos_con_copias} videos. "
                f"Ya puedes reentrenar el modelo."
            )
        except Exception as e:
            logger.error(f"Error generando copias aumentadas: {e}", exc_info=True)
            publicar(f"Error: {e}")
        finally:
            if descargo_drive:
                try:
                    limpiar_carpeta_temporal(carpeta_temporal)
                except Exception as e:
                    logger.warning(f"No se pudo limpiar carpeta temporal '{carpeta_temporal}': {e}")
            try:
                self._actualizar_estado_copias(en_curso=False, fecha_fin=datetime.now().isoformat())
            except Exception as e:
                logger.error(f"No se pudo cerrar el estado de copias en Redis: {e}")
            gc.collect()

    def _subir_video_a_drive_y_limpiar(self, ruta_video_local: str, formato: str) -> Dict[str, Optional[str]]:
        resultado = {"drive_file_id": None, "drive_url": None}
        ruta = Path(ruta_video_local)

        if not ruta.exists():
            logger.warning(f"[Drive] Archivo no encontrado: {ruta_video_local}")
            return resultado

        try:
            mime_type = "video/mp4" if formato == "mp4" else "video/webm"

            with open(ruta, "rb") as f:
                contenido = f.read()

            subida = subir_archivo_a_drive(
                contenido,
                ruta.name,
                mime_type,
                subcarpeta="videos_dataset",
            )

            resultado["drive_file_id"] = subida["id"]
            resultado["drive_url"] = subida["url_ver"]

            logger.info(f"[Drive] Subido correctamente: {ruta.name} -> {subida['url_ver']}")

            try:
                ruta.unlink()
                logger.info(f"[Drive] Archivo local eliminado: {ruta.name}")
            except Exception as e_del:
                logger.warning(f"[Drive] No se pudo eliminar el archivo local (no crítico): {e_del}")

        except Exception as e:
            logger.warning(f"[Drive] Falló la subida, se mantiene el archivo local como respaldo: {e}")

        return resultado

    def _limpiar_tras_error(self, rutas: List[Any], drive_file_id: Optional[str]) -> None:
        for ruta in rutas:
            self._borrar_si_existe(ruta)

        if drive_file_id:
            try:
                eliminar_archivo_de_drive(drive_file_id)
            except Exception as e:
                logger.warning(f"[Drive] No se pudo eliminar el archivo huérfano {drive_file_id}: {e}")

    async def subir_video_dataset(
        self,
        db: Session,
        archivo: Any,
        categoria_id: int,
        sena: str,
        usuario_id: int,
        keypoints: Optional[str] = None,
        generar_copias: bool = True,
    ) -> VideoDataset:
        if hasattr(archivo, 'read'):
            contenido_video = await archivo.read()
        else:
            contenido_video = archivo

        nombre_archivo = getattr(archivo, 'filename', '') or ''

        async with self._obtener_semaforo():
            return await run_in_threadpool(
                self._procesar_y_guardar_video,
                db,
                contenido_video,
                nombre_archivo,
                categoria_id,
                sena,
                usuario_id,
                keypoints,
                generar_copias,
            )

    def _procesar_y_guardar_video(
        self,
        db: Session,
        contenido_video: bytes,
        nombre_archivo: str,
        categoria_id: int,
        sena: str,
        usuario_id: int,
        keypoints: Optional[str],
        generar_copias: bool = True,
    ) -> VideoDataset:
        ruta_original: Optional[Path] = None
        ruta_conversion: Optional[Path] = None
        ruta_mp4_final: Optional[Path] = None
        drive_file_id: Optional[str] = None
        video_guardado = False

        try:
            if len(contenido_video) < 1024:
                raise ValueError("Archivo de video demasiado pequeño")

            logger.info(f"Procesando video: {sena}, {len(contenido_video):,} bytes")

            keypoints_cliente = self._parsear_keypoints(keypoints)

            extension_original = Path(nombre_archivo).suffix.lower()
            if extension_original not in ('.webm', '.mp4'):
                extension_original = '.webm'

            base = uuid.uuid4().hex

            ruta_original = self.video_dir / f"{base}{extension_original}"
            ruta_original.write_bytes(contenido_video)

            logger.info(f"Video original guardado: {ruta_original}")

            formato_guardado = extension_original.lstrip('.')
            ruta_video_final = ruta_original

            if self.ffmpeg_disponible:
                ruta_mp4_final = self.video_dir / f"{base}.mp4"
                ruta_conversion = self.video_dir / f"{base}_conv.mp4"

                if self._convertir_a_mp4(str(ruta_original), str(ruta_conversion)):
                    os.replace(ruta_conversion, ruta_mp4_final)
                    if ruta_original != ruta_mp4_final:
                        self._borrar_si_existe(ruta_original)
                    formato_guardado = "mp4"
                    ruta_video_final = ruta_mp4_final
                    logger.info(f"MP4 guardado exitosamente: {ruta_mp4_final}")
                else:
                    logger.warning("Conversión a MP4 falló, se usa el video original")
            else:
                logger.warning("FFmpeg no disponible, se procesa el video original directamente")

            logger.info(
                "Extrayendo secuencia "
                + ("(keypoints del cliente)" if keypoints_cliente else f"de {formato_guardado.upper()}")
            )
            (keypoints_extraidos, calidad_promedio, fps_real,
             total_frames, duracion_real, secuencia, error_extraccion) = self._procesar_secuencia(
                sena, str(ruta_video_final), keypoints_cliente
            )

            extraccion_ok = secuencia is not None and error_extraccion is None

            mano_detectada = detectar_lateralidad(secuencia) if secuencia is not None else "no_detectada"

            aprobado, umbral_densidad = self._calcular_aprobacion(keypoints_extraidos, secuencia, sena)

            copias: List[Tuple[int, ResultadoSecuencia]] = []
            if generar_copias and aprobado and not keypoints_cliente and self.copias_por_video > 0:
                copias = self._generar_copias_desde_ruta(
                    str(ruta_video_final), int(base[:8], 16), sena.upper(), self.copias_por_video
                )

            advertencias: List[str] = []
            if not extraccion_ok:
                advertencias.append(
                    f"No se pudieron extraer los keypoints ({error_extraccion or 'sin detalle'})"
                )
            elif not aprobado:
                advertencias.append(
                    f"No aprobado automáticamente: {keypoints_extraidos}/{self.num_frames} keypoints "
                    f"(mínimo {umbral_densidad}) y {secuencia.frames_detectados} frames con detección"
                )

            drive_info = self._subir_video_a_drive_y_limpiar(str(ruta_video_final), formato_guardado)
            drive_file_id = drive_info["drive_file_id"]
            subio_a_drive = drive_file_id is not None

            ruta_para_bd = None if subio_a_drive else str(ruta_video_final)

            if not subio_a_drive:
                advertencias.append("No se pudo subir a Drive, archivo conservado localmente")

            notas_extra = ""
            if advertencias:
                notas_extra = " | ADVERTENCIA: " + "; ".join(advertencias)

            notas = (
                f"Formato: {formato_guardado.upper()}, Keypoints: {keypoints_extraidos}/{self.num_frames}, "
                f"Calidad: {calidad_promedio:.2f}, Mano: {mano_detectada}{notas_extra}"
            )[:1000]

            video_db = VideoDataset(
                categoria_id=categoria_id,
                usuario_id=usuario_id,
                sena=sena.upper(),
                ruta_video=ruta_para_bd,
                drive_file_id=drive_file_id,
                drive_url=drive_info["drive_url"],
                duracion_segundos=duracion_real,
                fps=fps_real,
                resolucion=json.dumps({"ancho": 640, "alto": 480}),
                tamaño_bytes=len(contenido_video),
                formato=formato_guardado,
                mano_detectada=mano_detectada,
                frames_extraidos=keypoints_extraidos,
                calidad_promedio=calidad_promedio,
                estado=(
                    EstadoVideo.APROBADO if aprobado
                    else EstadoVideo.PROCESADO if extraccion_ok
                    else EstadoVideo.PENDIENTE
                ),
                fecha_procesado=datetime.utcnow(),
                notas=notas
            )

            if aprobado:
                video_db.fecha_aprobado = datetime.utcnow()

            db.add(video_db)
            db.commit()
            video_guardado = True
            db.refresh(video_db)

            self._guardar_secuencia(video_db.id, secuencia)
            self._guardar_keypoints_cliente(video_db.id, keypoints_cliente)
            copias_guardadas = self._guardar_copias(video_db.id, copias)

            video_db.advertencia = " | ".join(advertencias) if advertencias else None
            video_db.copias_generadas = copias_guardadas

            estado = "APROBADO" if aprobado else "PENDIENTE"
            drive_estado = "Drive OK" if subio_a_drive else "Solo local"
            logger.info(
                f"{estado} - Video {video_db.id} - {keypoints_extraidos} keypoints - "
                f"{formato_guardado.upper()} - Mano: {mano_detectada} - {drive_estado} - "
                f"Copias: {copias_guardadas}"
            )

            return video_db

        except Exception as e:
            db.rollback()
            logger.error(f"Error procesando video: {str(e)}", exc_info=True)

            if not video_guardado:
                self._limpiar_tras_error(
                    [ruta_original, ruta_conversion, ruta_mp4_final],
                    drive_file_id,
                )
            raise

        finally:
            gc.collect()

    def cargar_secuencias_entrenamiento(
        self,
        db: Session,
        categoria_ids: Optional[List[int]] = None
    ) -> Tuple[np.ndarray, List[str]]:
        query = db.query(VideoDataset).filter(VideoDataset.estado == EstadoVideo.APROBADO)

        if categoria_ids:
            query = query.filter(VideoDataset.categoria_id.in_(categoria_ids))

        X: List[np.ndarray] = []
        y: List[str] = []

        for video in query.all():
            ruta = self.secuencias_dir / f"{video.id}.npz"
            if not ruta.exists():
                continue

            with np.load(ruta) as datos:
                if "version" not in datos or int(datos["version"]) != VERSION_SECUENCIAS:
                    continue
                if not (datos["estado"] > 0).any():
                    continue
                secuencia = datos["secuencia"]

            if secuencia.shape[0] != self.num_frames:
                logger.warning(
                    f"Secuencia del video {video.id} tiene {secuencia.shape[0]} frames, "
                    f"se esperaban {self.num_frames}. Video descartado (reprocesar_video corrige esto)."
                )
                continue

            X.append(secuencia)
            y.append(video.sena)

        logger.info(f"Secuencias cargadas: {len(X)} de {len(set(y))} señas")

        if not X:
            return np.zeros((0, self.num_frames, 126), dtype=np.float32), []

        return np.array(X, dtype=np.float32), y

    def preparar_dataset_entrenamiento(
        self,
        db: Session,
        categoria_ids: Optional[List[int]] = None
    ) -> Dict[str, List[str]]:
        query = db.query(VideoDataset).filter(VideoDataset.estado == EstadoVideo.APROBADO)

        if categoria_ids:
            query = query.filter(VideoDataset.categoria_id.in_(categoria_ids))

        dataset = {}
        videos = query.all()

        for video in videos:
            sena = video.sena
            if sena not in dataset:
                dataset[sena] = []
            if video.ruta_video and os.path.exists(video.ruta_video):
                dataset[sena].append(video.ruta_video)

        logger.info(f"Dataset preparado (solo locales): {len(dataset)} señas, {sum(len(v) for v in dataset.values())} videos")
        return dataset

    def obtener_estadisticas_dataset(self, db: Session) -> Dict[str, Any]:
        try:
            # Una sola consulta agregada (COUNT/SUM con CASE): no carga filas de videos.
            # "pendientes" agrupa PENDIENTE y PROCESADO, igual que el filtro de estado de la API.
            totales = db.query(
                func.count(VideoDataset.id),
                func.coalesce(func.sum(case((VideoDataset.estado == EstadoVideo.APROBADO, 1), else_=0)), 0),
                func.coalesce(func.sum(case(
                    (VideoDataset.estado.in_((EstadoVideo.PENDIENTE, EstadoVideo.PROCESADO)), 1), else_=0
                )), 0),
                func.coalesce(func.sum(case((VideoDataset.estado == EstadoVideo.RECHAZADO, 1), else_=0)), 0),
                func.coalesce(func.sum(VideoDataset.frames_extraidos), 0),
            ).one()
            total_videos = int(totales[0])
            videos_aprobados = int(totales[1])
            total_pendientes = int(totales[2])
            total_rechazados = int(totales[3])
            total_frames = int(totales[4])

            por_sena = db.query(
                VideoDataset.sena,
                func.count(VideoDataset.id).label('videos'),
                func.sum(VideoDataset.frames_extraidos).label('keypoints'),
                func.avg(VideoDataset.calidad_promedio).label('calidad_promedio')
            ).group_by(VideoDataset.sena).all()

            por_sena_list = []
            for item in por_sena:
                por_sena_list.append({
                    "sena": str(item[0]),
                    "videos": int(item[1]),
                    "frames": int(item[2]) if item[2] else 0,
                    "calidad_promedio": float(item[3]) if item[3] else 0.0
                })

            return {
                "total_videos": total_videos,
                "videos_aprobados": videos_aprobados,
                "total_pendientes": total_pendientes,
                "total_rechazados": total_rechazados,
                "total_frames": total_frames,
                "por_sena": sorted(por_sena_list, key=lambda x: x['videos'], reverse=True),
                "total_senas": len(por_sena_list),
                "tasa_aprobacion": round(videos_aprobados / total_videos * 100, 2) if total_videos > 0 else 0
            }

        except Exception as e:
            logger.error(f"Error obteniendo estadísticas: {str(e)}")
            return {
                "total_videos": 0,
                "videos_aprobados": 0,
                "total_pendientes": 0,
                "total_rechazados": 0,
                "total_frames": 0,
                "por_sena": [],
                "total_senas": 0,
                "tasa_aprobacion": 0
            }

    def aprobar_video(self, db: Session, video_id: int, aprobar: bool, notas: str = None) -> VideoDataset:
        try:
            video = db.query(VideoDataset).filter(VideoDataset.id == video_id).first()

            if not video:
                raise Exception("Video no encontrado")

            if aprobar:
                video.aprobar(datetime.utcnow())
            else:
                video.quitar_aprobacion()
                video.fecha_aprobado = None

            if notas is not None and hasattr(video, 'notas'):
                video.notas = notas

            db.commit()
            db.refresh(video)

            logger.info(f"Video {video_id} {'aprobado' if aprobar else 'rechazado'}")

            return video

        except Exception as e:
            db.rollback()
            logger.error(f"Error aprobando video: {str(e)}")
            raise Exception(f"Error aprobando video: {str(e)}")

    def reprocesar_video(self, db: Session, video_id: int) -> VideoDataset:
        try:
            video = db.query(VideoDataset).filter(VideoDataset.id == video_id).first()

            if not video:
                raise Exception("Video no encontrado")

            keypoints_cliente = self._cargar_keypoints_cliente(video_id)

            if keypoints_cliente is None and (not video.ruta_video or not os.path.exists(video.ruta_video)):
                raise Exception(
                    "Archivo de video no encontrado localmente y no hay keypoints del cliente guardados. "
                    "El video probablemente ya se subió a Drive y se eliminó localmente."
                )

            logger.info(f"Reprocesando video {video_id}: {video.sena}")

            (keypoints_extraidos, calidad_promedio, fps_real,
             total_frames, duracion_real, secuencia, error_extraccion) = self._procesar_secuencia(
                video.sena, video.ruta_video, keypoints_cliente
            )

            if secuencia is None or error_extraccion is not None:
                raise Exception(
                    f"No se pudo extraer la secuencia ({error_extraccion or 'sin detalle'}). "
                    "El video no se modificó."
                )

            video.mano_detectada = detectar_lateralidad(secuencia)

            aprobado, _ = self._calcular_aprobacion(keypoints_extraidos, secuencia, video.sena)

            video.frames_extraidos = keypoints_extraidos
            video.calidad_promedio = calidad_promedio
            video.fps = fps_real
            video.duracion_segundos = duracion_real
            video.registrar_procesamiento(aprobado, datetime.utcnow())
            video.notas = f"Reprocesado: {keypoints_extraidos}/{self.num_frames} keypoints, Calidad: {calidad_promedio:.2f}, Mano: {video.mano_detectada}"

            if video.aprobado:
                video.fecha_aprobado = datetime.utcnow()

            db.commit()
            db.refresh(video)

            self._guardar_secuencia(video.id, secuencia)

            logger.info(f"Video {video_id} reprocesado: {keypoints_extraidos} keypoints")

            return video

        except Exception as e:
            db.rollback()
            logger.error(f"Error reprocesando video: {str(e)}")
            raise Exception(f"Error reprocesando video: {str(e)}")

    def reprocesar_todos(
        self,
        db: Session,
        categoria_ids: Optional[List[int]] = None,
        incluir_no_aprobados: bool = True,
        incluir_aprobados: bool = True,
    ) -> Dict[str, Any]:
        query = db.query(VideoDataset)
        if categoria_ids:
            query = query.filter(VideoDataset.categoria_id.in_(categoria_ids))

        if incluir_aprobados and not incluir_no_aprobados:
            query = query.filter(VideoDataset.estado == EstadoVideo.APROBADO)
        elif incluir_no_aprobados and not incluir_aprobados:
            query = query.filter(VideoDataset.estado != EstadoVideo.APROBADO)

        videos = query.all()

        ids_con_kp = {
            v.id for v in videos
            if (self.secuencias_dir / f"{v.id}_kp_cliente.npz").exists()
        }
        ids_locales = {
            v.id for v in videos
            if v.id not in ids_con_kp and v.ruta_video and os.path.exists(v.ruta_video)
        }
        solo_drive = [
            v for v in videos
            if v.id not in ids_con_kp and v.id not in ids_locales and v.drive_file_id
        ]
        ids_drive = {v.id for v in solo_drive}
        sin_archivo = [
            v for v in videos
            if v.id not in ids_con_kp and v.id not in ids_locales and v.id not in ids_drive
        ]
        ids_sin_archivo = {v.id for v in sin_archivo}

        logger.info(
            f"Reprocesamiento masivo: {len(videos)} videos totales | "
            f"{len(ids_con_kp)} con keypoints de cliente | {len(ids_locales)} locales | "
            f"{len(solo_drive)} solo en Drive | {len(sin_archivo)} sin archivo disponible"
        )

        rutas_temporales: Dict[int, str] = {}
        carpeta_temporal = f"temp_reproceso_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        if solo_drive:
            logger.info(f"Descargando {len(solo_drive)} videos desde Drive para reprocesar...")
            rutas_temporales = descargar_videos_temporalmente(
                solo_drive, carpeta_temporal=carpeta_temporal
            )

        resumen = {
            "total": len(videos),
            "reprocesados_ok": 0,
            "pasaron_a_aprobado": 0,
            "pasaron_a_no_aprobado": 0,
            "sin_cambio": 0,
            "fallidos": [],
            "sin_archivo_disponible": [v.id for v in sin_archivo],
        }

        try:
            for video in videos:
                if video.id in ids_sin_archivo:
                    continue

                keypoints_cliente = (
                    self._cargar_keypoints_cliente(video.id) if video.id in ids_con_kp else None
                )
                ruta = None

                if keypoints_cliente is None:
                    if video.ruta_video and os.path.exists(video.ruta_video):
                        ruta = video.ruta_video
                    else:
                        ruta = rutas_temporales.get(video.id)

                    if not ruta or not os.path.exists(ruta):
                        resumen["fallidos"].append({"id": video.id, "motivo": "archivo no disponible"})
                        continue

                try:
                    aprobado_antes = video.aprobado

                    (keypoints_extraidos, calidad_promedio, fps_real,
                     total_frames, duracion_real, secuencia, error_extraccion) = self._procesar_secuencia(
                        video.sena, ruta, keypoints_cliente
                    )

                    if secuencia is None or error_extraccion is not None:
                        resumen["fallidos"].append({
                            "id": video.id,
                            "motivo": f"extracción fallida: {error_extraccion or 'sin detalle'}"
                        })
                        continue

                    video.mano_detectada = detectar_lateralidad(secuencia)

                    aprobado_nuevo, _ = self._calcular_aprobacion(keypoints_extraidos, secuencia, video.sena)

                    video.frames_extraidos = keypoints_extraidos
                    video.calidad_promedio = calidad_promedio
                    video.fps = fps_real
                    video.duracion_segundos = duracion_real
                    video.registrar_procesamiento(aprobado_nuevo, datetime.utcnow())
                    video.notas = (
                        f"Reprocesado (lote): {keypoints_extraidos}/{self.num_frames} "
                        f"keypoints, Calidad: {calidad_promedio:.2f}, Mano: {video.mano_detectada}"
                    )

                    if video.aprobado:
                        video.fecha_aprobado = datetime.utcnow()
                    else:
                        video.fecha_aprobado = None

                    db.commit()
                    db.refresh(video)

                    self._guardar_secuencia(video.id, secuencia)

                    resumen["reprocesados_ok"] += 1
                    if aprobado_antes == video.aprobado:
                        resumen["sin_cambio"] += 1
                    elif video.aprobado:
                        resumen["pasaron_a_aprobado"] += 1
                    else:
                        resumen["pasaron_a_no_aprobado"] += 1

                    logger.info(
                        f"Video {video.id} reprocesado: {keypoints_extraidos} keypoints, "
                        f"aprobado {aprobado_antes} -> {video.aprobado}"
                    )
                except Exception as e:
                    db.rollback()
                    logger.error(f"Error reprocesando video {video.id}: {e}")
                    resumen["fallidos"].append({"id": video.id, "motivo": str(e)})
        finally:
            if solo_drive:
                try:
                    limpiar_carpeta_temporal(carpeta_temporal)
                except Exception as e:
                    logger.warning(f"No se pudo limpiar carpeta temporal '{carpeta_temporal}': {e}")
            gc.collect()

        logger.info(f"Reprocesamiento masivo terminado: {resumen}")
        return resumen


dataset_service = DatasetService()