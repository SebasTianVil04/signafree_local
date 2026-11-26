import numpy as np
from app.servicios.detector_transiciones import detectar_fin_de_letra, detectar_fin_de_palabra

def test_letra_estable():
    assert detectar_fin_de_letra([0.9]*5, [np.zeros(126) + 1.0]*5) is False

def test_cambio_brusco():
    assert detectar_fin_de_letra([0.9]*5, [np.zeros(126) + 1.0, np.zeros(126) + 1.0, np.zeros(126) + 5.0]) is True

def test_pausa():
    assert detectar_fin_de_letra([0.9]*5, [np.zeros(126) + 1.0 + i*0.001 for i in range(5)]) is True

def test_transicion_baja_confianza():
    assert detectar_fin_de_letra([0.9, 0.4, 0.3, 0.2], [np.zeros(126)]*4) is True

def test_secuencia_continua():
    assert detectar_fin_de_letra([0.8]*4, [np.zeros(126) + i*0.02 for i in range(4)]) is False

def test_ruido():
    assert detectar_fin_de_letra([0.9, 0.4, 0.9, 0.4, 0.9], [np.zeros(126) + i*0.1 for i in range(5)]) is False

def test_fin_palabra():
    assert detectar_fin_de_palabra(1600) is True
    assert detectar_fin_de_palabra(1400) is False