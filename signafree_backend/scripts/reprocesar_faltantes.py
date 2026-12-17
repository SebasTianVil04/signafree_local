from datetime import datetime
from pathlib import Path
import os

import numpy as np
from sqlalchemy import text

from app.modelos.dataset import VideoDataset, EstadoVideo
from app.servicios.dataset_service import dataset_service
from app.servicios.extractor_secuencias import VERSION_SECUENCIAS, detectar_lateralidad
from app.utilidades.base_datos import SessionLocal

DIR = Path("archivos_subidos") / "secuencias_dataset"


def es_pendiente(video_id: int) -> bool:
    ruta = DIR / f"{video_id}.npz"
    if not ruta.exists():
        return True
    try:
        with np.load(ruta) as z:
            return "version" not in z or int(z["version"]) != VERSION_SECUENCIAS
    except Exception:
        return True


def reprocesar_sin_commit(db, video_id):
    video = db.query(VideoDataset).filter(VideoDataset.id == video_id).first()
    if not video:
        raise Exception("Video no encontrado en BD (RLS)")

    keypoints_cliente = dataset_service._cargar_keypoints_cliente(video_id)
    if keypoints_cliente is None and (not video.ruta_video or not os.path.exists(video.ruta_video)):
        raise Exception("Archivo de video no disponible")

    (kp, calidad, fps, total, dur, secuencia, err) = dataset_service._procesar_secuencia(
        video.sena, video.ruta_video, keypoints_cliente
    )

    if secuencia is None or err is not None:
        raise Exception(f"Extraccion fallida: {err}")

    video.mano_detectada = detectar_lateralidad(secuencia)
    aprobado, _ = dataset_service._calcular_aprobacion(kp, secuencia, video.sena)

    video.frames_extraidos = kp
    video.calidad_promedio = calidad
    video.fps = fps
    video.duracion_segundos = dur
    video.registrar_procesamiento(aprobado, datetime.utcnow())
    video.fecha_procesado = datetime.utcnow()
    video.notas = (
        f"Reprocesado: {kp}/{dataset_service.num_frames} keypoints, "
        f"Calidad: {calidad:.2f}, Mano: {video.mano_detectada}"
    )
    if aprobado:
        video.fecha_aprobado = datetime.utcnow()

    return secuencia


def main():
    db = SessionLocal()
    try:
        db.execute(text("SET LOCAL ROLE rol_bd_admin"))
        aprobados = db.query(VideoDataset).filter(VideoDataset.estado == EstadoVideo.APROBADO).all()
        pendientes = [(v.id, v.sena) for v in aprobados if es_pendiente(v.id)]
        db.rollback()

        print(f"Aprobados: {len(aprobados)} | Pendientes: {len(pendientes)}")
        if not pendientes:
            print("Nada que reprocesar.")
            return

        ok = 0
        fallos = []
        for vid, sena in pendientes:
            db.execute(text("SET LOCAL ROLE rol_bd_admin"))
            try:
                secuencia = reprocesar_sin_commit(db, vid)
                db.commit()
                dataset_service._guardar_secuencia(vid, secuencia)
                print(f"  OK  {vid} ({sena})")
                ok += 1
            except Exception as e:
                db.rollback()
                print(f"  FALLO {vid} ({sena}): {e}")
                fallos.append((vid, sena, str(e)))

        print(f"\nReprocesados OK: {ok} | Fallos: {len(fallos)}")
        for vid, sena, err in fallos:
            print(f"  id={vid} sena={sena}: {err}")
    finally:
        db.close()


if __name__ == "__main__":
    main()