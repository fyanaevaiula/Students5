"""
Моки для внешних зависимостей (Redis и т.д.).
Этот файл должен быть импортирован ДО любых других импортов.
"""
import sys
from unittest.mock import MagicMock, patch

# Создаём моки до импорта любых модулей
mock_redis_class = MagicMock()
mock_redis_instance = MagicMock()
mock_redis_instance.get.return_value = None
mock_redis_instance.setex.return_value = True
mock_redis_instance.delete.return_value = 1
mock_redis_instance.keys.return_value = []
mock_redis_class.return_value = mock_redis_instance

# Мокаем redis в sys.modules
fake_redis = MagicMock()
fake_redis.Redis = mock_redis_class
sys.modules["redis"] = fake_redis

# Мокаем redis в auth и app модулях
with patch.dict(sys.modules, {"redis": fake_redis}):
    import auth
    import app as app_module

# Теперь моки должны быть в place
auth.redis.Redis = mock_redis_class
app_module.redis.Redis = mock_redis_class
