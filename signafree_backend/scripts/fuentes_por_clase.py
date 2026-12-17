import os
import sys
from collections import defaultdict
from pathlib import Path

from sqlalchemy import text

from app.modelos.dataset import VideoDataset, EstadoVideo
from app.utilidades.base_datos import SessionLocal

DIRECTORIO = Path("archivos_subidos") / "secuencias_dataset"
UMBRAL_DESBALANCE = 0.4
MINIMO_VIDEOS_PARA_ALERTA = 10


def obtener_videos(categoria_ids):
    db = SessionLocal()
    try:
        db.execute(text("SET LOCAL ROLE rol_bd_admin"))
        consulta = db.query(
            VideoDataset.id, VideoDataset.sena, VideoDataset.ruta_video, VideoDataset.drive_file_id
        ).filter(VideoDataset.estado == EstadoVideo.APROBADO)
        if categoria_ids:
            consulta = consulta.filter(VideoDataset.categoria_id.in_(categoria_ids))
        return consulta.all()
    finally:
        db.close()


def main():
    categoria_ids = [int(a) for a in sys.argv[1:]]
    videos = obtener_videos(categoria_ids)
    if not videos:
        print("No hay videos aprobados para esas categorías.")
        sys.exit(1)

    resumen = defaultdict(lambda: {"total": 0, "cliente": 0, "archivo": 0, "sin_fuente": 0, "copias": 0})

    for v in videos:
        sena = str(v.sena or "sin_clasificar").upper()
        fila = resumen[sena]
        fila["total"] += 1

        tiene_cliente = (DIRECTORIO / f"{v.id}_kp_cliente.npz").exists()
        tiene_video = bool((v.ruta_video and os.path.exists(v.ruta_video)) or v.drive_file_id)
        tiene_secuencia = (DIRECTORIO / f"{v.id}.npz").exists()

        if tiene_cliente:
            fila["cliente"] += 1
        elif tiene_video or tiene_secuencia:
            fila["archivo"] += 1
        else:
            fila["sin_fuente"] += 1

        fila["copias"] += len(list(DIRECTORIO.glob(f"{v.id}_aug*.npz")))

    total_global = sum(f["total"] for f in resumen.values())
    cliente_global = sum(f["cliente"] for f in resumen.values())
    proporcion_global = cliente_global / total_global if total_global else 0.0

    print(f"Videos aprobados: {total_global} | con keypoints del navegador: {cliente_global} "
          f"({proporcion_global:.0%}) | resto procesado en Python\n")
    print(f"{'SEÑA':<28}{'TOTAL':>6}{'NAVEGADOR':>11}{'PYTHON':>8}{'SIN FUENTE':>12}{'COPIAS AUG':>12}")

    alertas = []
    for sena in sorted(resumen):
        f = resumen[sena]
        porcentaje = f["cliente"] / f["total"] if f["total"] else 0.0
        print(f"{sena:<28}{f['total']:>6}{f['cliente']:>6} ({porcentaje:>4.0%}){f['archivo']:>8}"
              f"{f['sin_fuente']:>12}{f['copias']:>12}")
        if (f["total"] >= MINIMO_VIDEOS_PARA_ALERTA
                and abs(porcentaje - proporcion_global) > UMBRAL_DESBALANCE):
            alertas.append((sena, porcentaje))

    if alertas:
        print("\nSeñas cuya mezcla de fuentes se aleja mucho del resto del dataset:")
        for sena, porcentaje in alertas:
            print(f"  {sena}: {porcentaje:.0%} del navegador (global {proporcion_global:.0%})")
    else:
        print("\nLa mezcla de fuentes es parecida entre señas.")


if __name__ == "__main__":
    main()
