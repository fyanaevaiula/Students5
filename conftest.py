"""
Глобальная конфигурация pytest в корне проекта.
Мокаем Redis ДО импорта любых модулей.
"""
import sys
import socket
from unittest.mock import MagicMock


# =============================================================================
# Мокаем Redis и настраиваем socket timeout ДО импорта любых модулей
# =============================================================================

# Устанавливаем короткий таймаут для socket
socket.setdefaulttimeout(0.1)

# Мокаем redis в sys.modules
mock_redis_class = MagicMock()
mock_redis_instance = MagicMock()
mock_redis_instance.get.return_value = None
mock_redis_instance.setex.return_value = True
mock_redis_instance.delete.return_value = 1
mock_redis_instance.keys.return_value = []
mock_redis_class.return_value = mock_redis_instance

fake_redis = MagicMock()
fake_redis.Redis = mock_redis_class
sys.modules["redis"] = fake_redis


# =============================================================================
# pytest hooks
# =============================================================================

def pytest_configure(config):
    """Дополнительная настройка перед сбором тестов."""
    # Убедимся, что моки в place
    import auth
    import app as app_module
    auth.redis.Redis = mock_redis_class
    app_module.redis.Redis = mock_redis_class
