from app.servicios.compositor_palabras import componer_palabra

DICCIONARIO = ["JUAN", "JUANA", "JOSE", "MARIA", "LEO", "LEON"]

def test_match_exacto():
    res = componer_palabra(["J", "U", "A", "N"], DICCIONARIO)
    assert res.palabra_sugerida == "JUAN"
    assert res.distancia == 0

def test_match_con_typo():
    res = componer_palabra(["J", "U", "A", "M"], DICCIONARIO)
    assert res.palabra_sugerida == "JUAN"

def test_sin_match():
    res = componer_palabra(["X", "Y", "Z"], DICCIONARIO)
    assert res.palabra_sugerida == "XYZ"

def test_palabra_muy_corta():
    res = componer_palabra(["J", "U"], DICCIONARIO)
    assert res.palabra_sugerida == "JU"