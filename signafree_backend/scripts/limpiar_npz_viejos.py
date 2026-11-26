from pathlib import Path

import numpy as np

DIR = Path("archivos_subidos") / "secuencias_dataset"
VERSION_ACTUAL = 5


def es_borrable(ruta: Path) -> bool:
    if "_kp_cliente" in ruta.name:
        return False
    try:
        with np.load(ruta) as z:
            if "version" not in z:
                return True
            return int(z["version"]) != VERSION_ACTUAL
    except Exception:
        return True


def main():
    borrados = 0
    liberado = 0
    conservados = 0

    for f in DIR.glob("*.npz"):
        if es_borrable(f):
            try:
                tam = f.stat().st_size
                f.unlink()
                borrados += 1
                liberado += tam
            except Exception as e:
                print(f"  FALLO {f.name}: {e}")
        else:
            conservados += 1

    print(f"Borrados: {borrados} archivos ({liberado / 1024 / 1024:.1f} MB liberados)")
    print(f"Conservados (v5 + kp_cliente): {conservados}")


if __name__ == "__main__":
    main()