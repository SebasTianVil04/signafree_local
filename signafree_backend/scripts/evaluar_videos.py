import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch

from app.modelos.modelo_adaptativo import ModeloAdaptativoSenas
from app.servicios.extractor_secuencias import detector_para_lote, extraer_secuencia_landmarks
from app.utilidades.normalizar_manos import normalizar_para_sena

EXTENSIONES = {".mp4", ".webm", ".avi", ".mov", ".mkv"}
FEATURES_POR_MANO = 63


def cargar_modelo(ruta):
    ckpt = torch.load(ruta, map_location="cpu")
    clases = list(ckpt["clases"])
    tipos = dict(ckpt["tipos_senas"])
    num_frames = int(ckpt.get("num_frames", 20))
    frames_estaticos = int(ckpt.get("frames_estaticos", 12))
    modelo = ModeloAdaptativoSenas(len(clases), tipos, frames_estaticos)
    modelo.load_state_dict(ckpt["model_state_dict"])
    modelo.eval()
    return modelo, clases, tipos, num_frames


def predecir(modelo, secuencia, tipo_real, modo):
    x = torch.from_numpy(np.ascontiguousarray(secuencia)).float().unsqueeze(0)
    with torch.no_grad():
        if modo == "mejor":
            candidatos = [
                torch.softmax(modelo.forward_batch_mixto(x, [t]), dim=1)[0]
                for t in ("ESTATICA", "DINAMICA")
            ]
            probs = max(candidatos, key=lambda p: float(p.max()))
        else:
            probs = torch.softmax(modelo.forward_batch_mixto(x, [tipo_real]), dim=1)[0]
    valores, indices = torch.topk(probs, k=min(3, probs.numel()))
    return [(int(i), float(v)) for v, i in zip(valores, indices)]


def fraccion_dos_manos(secuencia):
    derecha = np.any(secuencia[:, :FEATURES_POR_MANO] != 0, axis=1)
    izquierda = np.any(secuencia[:, FEATURES_POR_MANO:] != 0, axis=1)
    con_mano = derecha | izquierda
    if not con_mano.any():
        return 0.0
    return float((derecha & izquierda).sum() / con_mano.sum())


def listar_videos(raiz, clases_validas):
    pares = []
    for carpeta in sorted(p for p in raiz.iterdir() if p.is_dir()):
        clase = carpeta.name.strip().upper()
        if clase not in clases_validas:
            print(f"Carpeta ignorada (no es una clase del modelo): {carpeta.name}", file=sys.stderr)
            continue
        for ruta in sorted(carpeta.rglob("*")):
            if ruta.is_file() and ruta.suffix.lower() in EXTENSIONES:
                pares.append((clase, ruta))
    return pares


def main():
    parser = argparse.ArgumentParser(description="Evalúa un modelo .pth con videos organizados en carpetas por clase")
    parser.add_argument("--modelo", required=True)
    parser.add_argument("--carpeta", required=True)
    parser.add_argument("--umbral", type=float, default=0.5)
    parser.add_argument("--tipo", choices=["real", "mejor"], default="real")
    parser.add_argument("--csv", default=None)
    args = parser.parse_args()

    modelo, clases, tipos, num_frames = cargar_modelo(args.modelo)
    clases_validas = {c.upper(): i for i, c in enumerate(clases)}
    tipos_mayus = {str(k).upper(): v for k, v in tipos.items()}
    videos = listar_videos(Path(args.carpeta), clases_validas)
    if not videos:
        print("No se encontraron videos. Estructura esperada: carpeta/BEBER/video1.mp4, carpeta/AYUDAR/video2.mp4 ...")
        sys.exit(1)

    presentes = sorted({clase for clase, _ in videos})
    print("Rama con la que el modelo trata cada clase evaluada:")
    for clase in presentes:
        print(f"  {clase}: {tipos_mayus.get(clase, 'ESTATICA')}")

    filas = []
    with detector_para_lote() as hands:
        for clase_real, ruta in videos:
            resultado = extraer_secuencia_landmarks(str(ruta), num_frames, hands=hands)
            if resultado is None or not (resultado.estado > 0).any():
                filas.append({"archivo": str(ruta), "real": clase_real, "pred": "", "confianza": 0.0,
                              "estado": "sin_mano", "dos_manos": 0.0, "top3": ""})
                continue

            secuencia = normalizar_para_sena(resultado.secuencia, clase_real)
            dos_manos = fraccion_dos_manos(secuencia)
            tipo_real = tipos_mayus.get(clase_real, "ESTATICA")
            top = predecir(modelo, secuencia, tipo_real, args.tipo)
            idx, confianza = top[0]
            pred = clases[idx]

            if confianza < args.umbral:
                estado = "rechazada"
            elif pred.upper() == clase_real:
                estado = "ok"
            else:
                estado = "error"
            filas.append({
                "archivo": str(ruta), "real": clase_real, "pred": pred,
                "confianza": round(confianza, 4), "estado": estado,
                "dos_manos": round(dos_manos, 3),
                "top3": " | ".join(f"{clases[i]}:{p:.2f}" for i, p in top),
            })

    total = len(filas)
    conteo = Counter(f["estado"] for f in filas)
    aceptadas = conteo["ok"] + conteo["error"]

    print(f"\nVideos evaluados: {total}")
    print(f"  Correctos:                 {conteo['ok']}  ({conteo['ok'] / total:.1%})")
    print(f"  Errores con confianza alta: {conteo['error']}  ({conteo['error'] / total:.1%})")
    print(f"  Rechazados por baja confianza (< {args.umbral}): {conteo['rechazada']}  ({conteo['rechazada'] / total:.1%})")
    print(f"  Sin mano detectada:        {conteo['sin_mano']}  ({conteo['sin_mano'] / total:.1%})")
    if aceptadas:
        print(f"  Precisión sobre las aceptadas: {conteo['ok'] / aceptadas:.1%}")

    por_clase = defaultdict(Counter)
    manos_por_clase = defaultdict(list)
    for f in filas:
        por_clase[f["real"]][f["estado"]] += 1
        if f["estado"] != "sin_mano":
            manos_por_clase[f["real"]].append(f["dos_manos"])

    print("\nPor clase (ok / error / rechazada / sin_mano) y frames con dos manos que ve el modelo:")
    for clase in sorted(por_clase):
        c = por_clase[clase]
        n = sum(c.values())
        manos = manos_por_clase[clase]
        promedio_manos = f"{np.mean(manos):.0%}" if manos else "n/d"
        print(f"  {clase:>10}: {c['ok']:>3} / {c['error']:>3} / {c['rechazada']:>3} / {c['sin_mano']:>3}   "
              f"({c['ok'] / n:.0%} correctos de {n})   dos manos: {promedio_manos}")

    confusiones = Counter((f["real"], f["pred"].upper()) for f in filas
                          if f["estado"] in ("error", "rechazada") and f["pred"] and f["pred"].upper() != f["real"])
    if confusiones:
        print("\nConfusiones más frecuentes (real -> predicha):")
        for (real, pred), n in confusiones.most_common(10):
            print(f"  {real} -> {pred}: {n}")

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            escritor = csv.DictWriter(
                fh, fieldnames=["archivo", "real", "pred", "confianza", "estado", "dos_manos", "top3"]
            )
            escritor.writeheader()
            escritor.writerows(filas)
        print(f"\nDetalle por video guardado en {args.csv}")


if __name__ == "__main__":
    main()
