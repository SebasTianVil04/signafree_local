from pathlib import Path

import numpy as np
from sqlalchemy import text

from app.modelos.dataset import VideoDataset, EstadoVideo
from app.servicios.extractor_secuencias import VERSION_SECUENCIAS
from app.utilidades.base_datos import SessionLocal

DIR = Path("archivos_subidos") / "secuencias_dataset"


def version_de(video_id: int):
    ruta = DIR / f"{video_id}.npz"
    if not ruta.exists():
        return None
    try:
        with np.load(ruta) as z:
            if "version" not in z:
                return "sin_version"
            return int(z["version"])
    except Exception:
        return "error"


def main():
    db = SessionLocal()
    try:
        db.execute(text("SET LOCAL ROLE rol_bd_admin"))
        aprobados = db.query(VideoDataset).filter(VideoDataset.estado == EstadoVideo.APROBADO).all()
    finally:
        db.close()

    print(f"Aprobados en BD: {len(aprobados)}")

    pendientes = []
    for v in aprobados:
        ver = version_de(v.id)
        if ver != VERSION_SECUENCIAS:
            pendientes.append((v.id, v.sena, ver))

    print(f"Pendientes de reprocesar (version != {VERSION_SECUENCIAS}): {len(pendientes)}")

    if pendientes:
        print("\nDetalle:")
        for vid, sena, ver in pendientes[:50]:
            etiqueta = "SIN NPZ" if ver is None else f"v{ver}" if isinstance(ver, int) else ver
            print(f"  id={vid:<6} sena={sena:<20} {etiqueta}")
        if len(pendientes) > 50:
            print(f"  ... y {len(pendientes) - 50} mas")


if __name__ == "__main__":
    main()