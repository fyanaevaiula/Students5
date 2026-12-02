"""
Глобальная конфигурация pytest в корне проекта.
Мокаем Redis ДО импорта любых модулей.
"""
import sys
from unittest.mock import MagicMock


# =============================================================================
# Мокаем Redis ДО импорта любых модулей
# =============================================================================

# Реальный словарь для хранения данных Redis
_redis_store = {}


class FakeRedis:
    """Фейковый Redis, который хранит данные в словаре."""

    def get(self, key):
        return _redis_store.get(key)

    def setex(self, key, ttl, value):
        _redis_store[key] = str(value)
        return True

    def delete(self, key):
        _redis_store.pop(key, None)
        return 1

    def keys(self, pattern):
        import fnmatch
        return [k for k in _redis_store if fnmatch.fnmatch(k, pattern)]


fake_redis_instance = FakeRedis()
fake_redis_class = MagicMock(return_value=fake_redis_instance)
fake_redis = MagicMock()
fake_redis.Redis = fake_redis_class
sys.modules["redis"] = fake_redis


# =============================================================================
# pytest hooks
# =============================================================================

def pytest_configure(config):
    """Дополнительная настройка перед сбором тестов."""
    # Очистка хранилища Redis перед каждым прогоном тестов
    _redis_store.clear()
    import auth
    import app as app_module
    auth.redis.Redis = fake_redis_class
    app_module.redis.Redis = fake_redis_class
