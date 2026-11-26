import csv
import os
import random

NOMBRES_BASE = [
    "JOSE", "MARIA", "JUAN", "ANA", "LUIS", "ROSA", "CARLOS", "CARMEN", "JORGE", "LUZ",
    "PEDRO", "MIGUEL", "ELENA", "FRANCISCO", "MARTHA", "JESUS", "SILVIA", "ANTONIO", "PATRICIA",
    "LEO", "SOFIA", "MATEO", "VALENTINA", "DIEGO", "CAMILA", "SANTIAGO", "ISABELLA", "SEBASTIAN",
    "VALERIA", "ALEJANDRO", "DANIELA", "DANIEL", "GABRIELA", "NICOLAS", "MARIANA", "SAMUEL",
    "ANDREA", "MARTIN", "CAROLINA", "LUCAS", "ADRIANA", "FELIPE", "CLAUDIA", "ANDRES", "PAULA",
    "JOAQUIN", "VERONICA", "CRISTIAN", "TATIANA", "GABRIEL", "MONICA", "EMILIO", "SANDRA",
    "RAFAEL", "LILIANA", "ALBERTO", "GLORIA", "FERNANDO", "CECILIA", "RICARDO", "BEATRIZ",
    "OSCAR", "ROCIO", "ARTURO", "HOLA", "GRACIAS", "PORFAVOR", "ADIOS", "SI", "NO", "CASA",
    "AGUA", "COMIDA", "FAMILIA", "AMIGO", "TRABAJO", "ESCUELA", "DINERO", "AYUDA", "DOCTOR",
    "HOSPITAL", "BANO", "BEBER", "EMERGENCIA", "PERU", "LIMA", "COLOMBIA", "BOGOTA",
]


def generar_archivos():
    nombres = list(set(NOMBRES_BASE))
    letras = "ABCDEFGHIJKLMNÑOPQRSTUVWXYZ"
    while len(nombres) < 500:
        candidato = "".join(random.choice(letras) for _ in range(random.randint(3, 8)))
        if candidato not in nombres:
            nombres.append(candidato)
    nombres.sort()

    os.makedirs("catalogos", exist_ok=True)

    with open("catalogos/diccionario_deletreo.txt", "w", encoding="utf-8") as f:
        for nombre in nombres:
            f.write(f"{nombre}\n")

    with open("catalogos/diccionario_deletreo.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["palabra", "tipo"])
        for nombre in nombres:
            tipo = "NOMBRE" if len(nombre) > 4 else "COMUN"
            writer.writerow([nombre, tipo])


if __name__ == "__main__":
    generar_archivos()