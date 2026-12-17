import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from sqlalchemy import text

from app.modelos.dataset import VideoDataset, EstadoVideo
from app.servicios.extractor_secuencias import VERSION_SECUENCIAS
from app.utilidades.base_datos import SessionLocal
from app.utilidades.normalizar_manos import (
    FEATURES_POR_MANO,
    PATRON_UNA_MANO,
    RUTA_REGISTRO_UNA_MANO,
    UMBRAL_DOS_MANOS,
)

DIRECTORIO = Path("archivos_subidos") / "secuencias_dataset"
MAX_PCT_UNA_MANO = 0.20
MIN_PCT_DOS_MANOS = 0.60
MIN_VIDEOS_VEREDICTO = 10


def canonica(nombre):
    return " ".join(str(nombre or "").strip().upper().split())


def leer_lista(argumentos, prefijo):
    resultado = set()
    for a in argumentos:
        if a.startswith(prefijo):
            valor = a.split("=", 1)[1].strip().strip('"').strip("'")
            for x in valor.split(","):
                c = canonica(x)
                if c:
                    resultado.add(c)
    return resultado


def obtener_videos(categoria_ids):
    db = SessionLocal()
    try:
        db.execute(text("SET LOCAL ROLE rol_bd_admin"))
        consulta = db.query(VideoDataset.id, VideoDataset.sena).filter(VideoDataset.estado == EstadoVideo.APROBADO)
        if categoria_ids:
            consulta = consulta.filter(VideoDataset.categoria_id.in_(categoria_ids))
        return consulta.all()
    finally:
        db.close()


def fraccion_simultanea(ruta):
    try:
        with np.load(ruta) as datos:
            if "version" not in datos or int(datos["version"]) != VERSION_SECUENCIAS:
                return None
            seq = datos["secuencia"]
    except Exception:
        return None

    if seq.ndim != 2 or seq.shape[1] != 126:
        return None

    p0 = np.any(seq[:, :FEATURES_POR_MANO] != 0, axis=1)
    p1 = np.any(seq[:, FEATURES_POR_MANO:] != 0, axis=1)
    con_mano = int((p0 | p1).sum())
    if con_mano == 0:
        return None
    return int((p0 & p1).sum()) / con_mano


def main():
    argumentos = sys.argv[1:]
    escribir = "--escribir" in argumentos
    manuales_dos = leer_lista(argumentos, "--dos-manos=")
    manuales_una = leer_lista(argumentos, "--una-mano=")
    categoria_ids = [int(a) for a in argumentos if a.isdigit()]

    conflicto = manuales_dos & manuales_una
    if conflicto:
        print(f"Estas señas están en --una-mano y --dos-manos a la vez: {', '.join(sorted(conflicto))}")
        sys.exit(2)

    videos = obtener_videos(categoria_ids)
    if not videos:
        print("No hay videos aprobados.")
        sys.exit(1)

    por_sena = defaultdict(list)
    for v in videos:
        sena = canonica(v.sena)
        if not sena:
            continue
        fraccion = fraccion_simultanea(DIRECTORIO / f"{v.id}.npz")
        if fraccion is not None:
            por_sena[sena].append(fraccion)

    una_mano, dos_manos, mixtas = [], [], []

    print(f"{'SEÑA':<28}{'VIDEOS':>7}{'CON 2 MANOS':>13}{'MEDIA SIMULT.':>15}  VEREDICTO")
    for sena in sorted(por_sena):
        fracciones = np.array(por_sena[sena])
        pct_dos = float((fracciones > UMBRAL_DOS_MANOS).mean())
        media = float(fracciones.mean())

        if len(fracciones) < MIN_VIDEOS_VEREDICTO:
            veredicto = "POCOS DATOS"
        elif pct_dos <= MAX_PCT_UNA_MANO:
            veredicto = "UNA MANO"
            una_mano.append(sena)
        elif pct_dos >= MIN_PCT_DOS_MANOS:
            veredicto = "DOS MANOS"
            dos_manos.append(sena)
        else:
            veredicto = "MIXTA (revisar)"
            mixtas.append(sena)

        if sena in manuales_una:
            veredicto += " -> UNA MANO (manual)"
        elif sena in manuales_dos:
            veredicto += " -> DOS MANOS (manual)"

        etiqueta_letra = " [letra]" if PATRON_UNA_MANO.fullmatch(sena) else ""
        print(f"{sena:<28}{len(fracciones):>7}{pct_dos * 100:>12.0f}%{media:>15.2f}  {veredicto}{etiqueta_letra}")

    sin_datos = sorted((manuales_una | manuales_dos) - set(por_sena))
    if sin_datos:
        print(f"Aviso: sin videos analizables para: {', '.join(sin_datos)}")

    registrables = sorted(s for s in una_mano if not PATRON_UNA_MANO.fullmatch(s))

    print()
    print(f"Una mano: {len(una_mano)} | Dos manos: {len(dos_manos)} | Mixtas: {len(mixtas)}")
    if mixtas:
        print(f"Mixtas (decide tú): {', '.join(mixtas)}")

    if escribir:
        RUTA_REGISTRO_UNA_MANO.parent.mkdir(parents=True, exist_ok=True)
        actual_una, actual_dos = [], []
        if RUTA_REGISTRO_UNA_MANO.exists():
            try:
                with open(RUTA_REGISTRO_UNA_MANO, "r", encoding="utf-8") as f:
                    datos = json.load(f)
                if isinstance(datos, dict):
                    actual_una = datos.get("senas", [])
                    actual_dos = datos.get("dos_manos", [])
                elif isinstance(datos, list):
                    actual_una = datos
            except Exception:
                pass

        actual_una = {canonica(s) for s in actual_una if canonica(s)}
        actual_dos = {canonica(s) for s in actual_dos if canonica(s)}

        una_nuevas = (
            set(registrables) | {s for s in manuales_una if not PATRON_UNA_MANO.fullmatch(s)}
        ) - manuales_dos
        dos_nuevas = (set(dos_manos) | manuales_dos) - manuales_una

        final_dos = sorted((actual_dos | dos_nuevas) - una_nuevas)
        final_una = sorted((actual_una | una_nuevas) - set(final_dos))

        with open(RUTA_REGISTRO_UNA_MANO, "w", encoding="utf-8") as f:
            json.dump({"senas": final_una, "dos_manos": final_dos}, f, ensure_ascii=False, indent=2)
        print(f"Registro escrito en {RUTA_REGISTRO_UNA_MANO}")
        print(f"  una mano ({len(final_una)}): {', '.join(final_una)}")
        print(f"  dos manos ({len(final_dos)}): {', '.join(final_dos)}")
    else:
        print("Para guardar el resultado: agrega --escribir")


if __name__ == "__main__":
    main()