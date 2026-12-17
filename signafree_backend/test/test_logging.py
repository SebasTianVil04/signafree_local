import asyncio
import json
import logging
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response
from starlette.requests import Request

import app.main as main_module
import app.rutas.autenticacion as autenticacion
from app.esquemas.usuario_schemas import UsuarioLogin


@pytest.fixture(scope="session", autouse=True)
def limpiar_usuarios_de_prueba():
    yield


def crear_request(path="/fallo", request_id="request-test-123"):
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"x-request-id", request_id.encode())],
        "server": ("testserver", 80),
        "client": ("testclient", 50000),
    }
    return Request(scope)


def test_log_requests_registra_excepcion_con_error_traceback_y_request_id(caplog):
    async def call_next(request):
        raise RuntimeError("fallo de prueba")

    async def procesar_request():
        response = await main_module.log_requests(crear_request(), call_next)
        record = next(record for record in caplog.records if record.name == "signafree.operacion")
        formatted = json.loads(main_module.handler.format(record))
        return response, record, formatted

    with caplog.at_level(logging.ERROR, logger="signafree.operacion"):
        response, record, formatted = asyncio.run(procesar_request())
    assert response.status_code == 500
    assert record.levelno == logging.ERROR
    assert record.exc_info[0] is RuntimeError
    assert "fallo de prueba" in record.exc_text
    assert formatted["request_id"] == "request-test-123"


@pytest.mark.parametrize("usuario_encontrado", [False, True])
def test_login_fallido_registra_warning_sin_credenciales(
    caplog, monkeypatch, usuario_encontrado
):
    class Query:
        def options(self, *args):
            return self

        def filter(self, *args):
            return self

        def first(self):
            return SimpleNamespace(password_hash="hash") if usuario_encontrado else None

    class Database:
        def query(self, model):
            return Query()

    async def password_falsa(password):
        return None

    async def password_incorrecta(password, password_hash):
        return False

    monkeypatch.setattr(autenticacion, "verificar_password_falso", password_falsa)
    monkeypatch.setattr(autenticacion, "verificar_password", password_incorrecta)
    credenciales = UsuarioLogin(email="persona.privada@example.com", password="Secreto-123")

    with caplog.at_level(logging.WARNING, logger="signafree.auth"):
        with pytest.raises(HTTPException) as error:
            asyncio.run(
                autenticacion.login_usuario(
                    credenciales,
                    crear_request("/api/v1/auth/login"),
                    Response(),
                    Database(),
                )
            )

    record = next(record for record in caplog.records if record.name == "signafree.auth")
    assert error.value.status_code == 401
    assert record.levelno == logging.WARNING
    assert record.getMessage() == "login fallido | status=401"
    assert "Secreto-123" not in caplog.text
    assert "persona.privada@example.com" not in caplog.text
