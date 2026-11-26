from typing import List, NamedTuple, Tuple


class ComposicionPalabra(NamedTuple):
    letras_originales: List[str]
    palabra_sugerida: str
    distancia: int
    confianza: float
    alternativas: List[Tuple[str, int, float]]


def levenshtein(s1: str, s2: str) -> int:
    if len(s1) < len(s2):
        return levenshtein(s2, s1)
    if len(s2) == 0:
        return len(s1)
    previous_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row
    return previous_row[-1]


def componer_palabra(letras: List[str], diccionario: List[str]) -> ComposicionPalabra:
    secuencia = "".join(letras).upper()
    if not secuencia:
        return ComposicionPalabra([], "", 0, 0.0, [])

    mejor_match = None
    mejor_distancia = float("inf")
    alternativas = []

    for palabra in diccionario:
        dist = levenshtein(secuencia, palabra.upper())
        confianza = max(0.0, 1.0 - (dist / max(len(secuencia), len(palabra))))
        if dist < mejor_distancia:
            if mejor_match:
                alternativas.append(
                    (mejor_match, mejor_distancia, max(0.0, 1.0 - (mejor_distancia / len(mejor_match))))
                )
            mejor_match = palabra
            mejor_distancia = dist
        elif dist <= 2:
            alternativas.append((palabra, dist, confianza))

    if len(letras) >= 3 and mejor_distancia <= 2 and mejor_match:
        sugerida = mejor_match
        conf_final = max(0.0, 1.0 - (mejor_distancia / len(sugerida)))
    else:
        sugerida = secuencia
        mejor_distancia = 0
        conf_final = 1.0

    alternativas = sorted(alternativas, key=lambda x: x[1])[:3]
    return ComposicionPalabra(letras, sugerida, mejor_distancia, round(conf_final, 2), alternativas)