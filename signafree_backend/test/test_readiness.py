from types import SimpleNamespace

import app.main as main_module


class RedisDisponible:
    def ping(self):
        return True


class RedisNoDisponible:
    def ping(self):
        raise ConnectionError("redis no disponible")


class SesionDisponible:
    def execute(self, consulta):
        return SimpleNamespace()

    def close(self):
        return None


class SesionNoDisponible:
    def execute(self, consulta):
        raise ConnectionError("postgres no disponible")

    def close(self):
        return None


def test_ready_devuelve_200_con_dependencias_disponibles(client, monkeypatch):
    monkeypatch.setattr(main_module, "SessionLocal", lambda: SesionDisponible())
    monkeypatch.setattr(main_module, "obtener_redis", lambda: RedisDisponible())

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["estado"] == "listo"
    assert response.json()["dependencias"]["postgresql"]["estado"] == "disponible"
    assert response.json()["dependencias"]["redis"]["estado"] == "disponible"


def test_ready_devuelve_503_sin_exponer_detalle(client, monkeypatch):
    monkeypatch.setattr(main_module, "SessionLocal", lambda: SesionNoDisponible())
    monkeypatch.setattr(main_module, "obtener_redis", lambda: RedisNoDisponible())

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["estado"] == "no_listo"
    assert set(response.json()["dependencias"]) == {"postgresql", "redis"}
    assert "cadena" not in response.text.lower()
