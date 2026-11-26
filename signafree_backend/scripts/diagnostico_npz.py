from collections import Counter
from pathlib import Path

import numpy as np

DIR = Path("archivos_subidos") / "secuencias_dataset"


def clasificar(ruta: Path) -> str:
    if "_kp_cliente" in ruta.name:
        return "kp_cliente"
    try:
        with np.load(ruta) as z:
            if "version" not in z:
                return "sin_version"
            v = int(z["version"])
            tipo = "aug" if "_aug" in ruta.name else "main"
            return f"{tipo}_v{v}"
    except Exception:
        return "error"


def main():
    if not DIR.exists():
        print(f"No existe: {DIR}")
        return

    conteo = Counter()
    tamano = Counter()
    for f in DIR.glob("*.npz"):
        cat = clasificar(f)
        conteo[cat] += 1
        tamano[cat] += f.stat().st_size

    total = sum(conteo.values())
    total_mb = sum(tamano.values()) / 1024 / 1024

    print(f"Carpeta: {DIR}")
    print(f"Total archivos: {total} ({total_mb:.1f} MB)\n")
    print(f"{'CATEGORIA':<20}{'ARCHIVOS':>10}{'TAMANO (MB)':>15}")
    for cat, n in sorted(conteo.items(), key=lambda x: -tamano[x[0]]):
        print(f"{cat:<20}{n:>10}{tamano[cat] / 1024 / 1024:>15.1f}")


if __name__ == "__main__":
    main()