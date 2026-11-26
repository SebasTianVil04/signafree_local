import time
from app.servicios.buffer_letras import BufferLetras
from unittest.mock import patch

@patch('app.servicios.buffer_letras.redis_client')
def test_confirmacion(mock_redis):
    mock_redis.get.return_value = '{"letras": ["A"], "conteo": {"A": 2}, "ultimo_timestamp": 100}'
    b = BufferLetras("test")
    assert b.confirmar_letra("A") is True

@patch('app.servicios.buffer_letras.redis_client')
def test_reset(mock_redis):
    b = BufferLetras("test")
    b.reset()
    mock_redis.delete.assert_called_once()