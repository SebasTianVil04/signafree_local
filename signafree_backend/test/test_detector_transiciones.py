import numpy as np

from app.servicios.detector_transiciones import detectar_fin_de_letra, detectar_fin_de_palabra

BASE = np.linspace(0.0, 1.0, 126)


def test_letra_estable():
    landmarks = [BASE + i * 0.01 for i in range(5)]
    assert detectar_fin_de_letra([0.9] * 5, landmarks) is False


def test_mano_quieta_es_pausa():
    assert detectar_fin_de_letra([0.9] * 5, [np.zeros(126) + 1.0] * 5) is True


def test_cambio_brusco():
    assert detectar_fin_de_letra([0.9] * 5, [np.zeros(126) + 1.0, np.zeros(126) + 1.0, np.zeros(126) + 5.0]) is True


def test_pausa():
    assert detectar_fin_de_letra([0.9] * 5, [np.zeros(126) + 1.0 + i * 0.001 for i in range(5)]) is True


def test_transicion_baja_confianza():
    assert detectar_fin_de_letra([0.9, 0.4, 0.3, 0.2], [np.zeros(126)] * 4) is True


def test_secuencia_continua():
    landmarks = [BASE + i * 0.01 for i in range(4)]
    assert detectar_fin_de_letra([0.8] * 4, landmarks) is False


def test_ruido():
    landmarks = [BASE + i * 0.01 for i in range(5)]
    assert detectar_fin_de_letra([0.9, 0.4, 0.9, 0.4, 0.9], landmarks) is False


def test_fin_palabra():
    assert detectar_fin_de_palabra(1600) is True
    assert detectar_fin_de_palabra(1400) is False