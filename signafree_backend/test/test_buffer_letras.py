from unittest.mock import patch

from app.servicios.buffer_letras import BufferLetras


@patch("app.servicios.buffer_letras._redis")
def test_confirmacion(mock_redis):
    mock_redis.get.return_value = '{"letras": ["A", "A"], "ultimo_timestamp": 100}'
    b = BufferLetras("test")
    assert b.confirmar_letra("A") is True


@patch("app.servicios.buffer_letras._redis")
def test_reset(mock_redis):
    b = BufferLetras("test")
    b.reset()
    mock_redis.delete.assert_called_once()