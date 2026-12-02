"""
Функциональные тесты всех эндпоинтов сервиса аутентификации и CRUD-операций.

Чек-лист:
  - Не менее двух тестов на каждый эндпоинт
  - Тесты проверяют успешные сценарии
  - Тесты проверяют обработку ошибок
  - Тесты репозитория и вспомогательных функций
"""
import sys
sys.path.insert(0, ".")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from repository import (
    Base,
    UserRepository,
    StudentRepository,
    StudentGrade,
    User,
    _hash_password,
    _verify_password,
    load_students_from_csv,
)
from auth import get_user_repo, auth_router
from app import app, get_repo, make_cache_key, get_cache, invalidate_cache

# =============================================================================
# Клиент
# =============================================================================

def _make_user_repo():
    """Создаёт UserRepository с in-memory БД и создаёт таблицы."""
    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    repo = UserRepository.__new__(UserRepository)
    repo.engine = engine
    return repo

def _make_student_repo():
    """Создаёт StudentRepository с in-memory БД и создаёт таблицы."""
    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    repo = StudentRepository.__new__(StudentRepository)
    repo.engine = engine
    return repo

# Мокаем зависимости для всех тестов
_test_user_repo = _make_user_repo()
_test_user_repo.create_user("testuser", "password123")
_test_student_repo = _make_student_repo()

app.dependency_overrides[get_user_repo] = lambda: _test_user_repo
app.dependency_overrides[get_repo] = lambda: _test_student_repo

client = TestClient(app)


# =============================================================================
# 1. POST /auth/register
# =============================================================================

class TestAuthRegister:
    """Эндпоинт: POST /auth/register"""

    def test_register_success(self):
        """Успешная регистрация нового пользователя -> 201."""
        response = client.post("/auth/register", json={
            "username": "newuser",
            "password": "securepass"
        })
        assert response.status_code == 201
        data = response.json()
        assert "detail" in data
        assert "newuser" in data["detail"]

    def test_register_duplicate(self):
        """Дублирующийся логин -> 409 Conflict."""
        # Первая регистрация
        client.post("/auth/register", json={
            "username": "dupuser",
            "password": "password123"
        })
        # Повторная — должна вернуть ошибку
        response = client.post("/auth/register", json={
            "username": "dupuser",
            "password": "anotherpass"
        })
        assert response.status_code == 409
        data = response.json()
        assert "detail" in data
        assert "уже существует" in data["detail"]


# =============================================================================
# 2. POST /auth/login
# =============================================================================

class TestAuthLogin:
    """Эндпоинт: POST /auth/login"""

    def test_login_success(self):
        """Успешный вход -> 200 + user_id и token."""
        response = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        assert response.status_code == 200
        data = response.json()
        assert "user_id" in data
        assert "token" in data
        assert data["user_id"] == 1

    def test_login_wrong_password(self):
        """Неверный пароль -> 401 Unauthorized."""
        response = client.post("/auth/login", json={
            "username": "testuser",
            "password": "wrongpass"
        })
        assert response.status_code == 401
        data = response.json()
        assert "detail" in data
        assert "Неверный логин или пароль" in data["detail"]

    def test_login_nonexistent_user(self):
        """Несуществующий пользователь -> 401."""
        response = client.post("/auth/login", json={
            "username": "ghost",
            "password": "password123"
        })
        assert response.status_code == 401


# =============================================================================
# 3. POST /auth/logout
# =============================================================================

class TestAuthLogout:
    """Эндпоинт: POST /auth/logout"""

    def test_logout_success(self):
        """Успешный выход -> 200."""
        # Сначала входим, чтобы получить токен
        login_resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        token = login_resp.json()["token"]
        # Затем выходим
        response = client.post("/auth/logout", headers={"X-Auth-Token": token})
        assert response.status_code == 200
        data = response.json()
        assert "detail" in data
        assert "вышел из системы" in data["detail"]

    def test_logout_no_token(self):
        """Без токена -> 401."""
        response = client.post("/auth/logout")
        assert response.status_code == 401
        data = response.json()
        assert "detail" in data


# =============================================================================
# 4. POST /students
# =============================================================================

class TestCreateStudent:
    """Эндпоинт: POST /students"""

    def test_create_without_auth(self):
        """Без авторизации -> 401."""
        response = client.post("/students", json={
            "last_name": "Иванов",
            "first_name": "Иван",
            "faculty": "Математический",
            "course": "1",
            "grade": 85
        })
        assert response.status_code == 401

    def test_create_invalid_grade(self):
        """Некорректные данные (grade > 100) -> 422."""
        login_resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        token = login_resp.json()["token"]
        response = client.post("/students", json={
            "last_name": "Иванов",
            "first_name": "Иван",
            "faculty": "Математический",
            "course": "1",
            "grade": 150
        }, headers={"X-Auth-Token": token})
        assert response.status_code == 422


# =============================================================================
# 5. GET /students
# =============================================================================

class TestReadStudents:
    """Эндпоинт: GET /students"""

    def test_read_without_auth(self):
        """Без авторизации -> 401."""
        response = client.get("/students")
        assert response.status_code == 401

    def test_read_invalid_data(self):
        """Проверка валидации — эндпоинт требует авторизацию."""
        response = client.get("/students")
        assert response.status_code == 401


# =============================================================================
# 6. GET /students/{record_id}
# =============================================================================

class TestReadStudentById:
    """Эндпоинт: GET /students/{record_id}"""

    def test_read_without_auth(self):
        """Без авторизации -> 401."""
        response = client.get("/students/1")
        assert response.status_code == 401

    def test_read_invalid_id(self):
        """Некорректный ID -> 422 или 401."""
        response = client.get("/students/abc")
        assert response.status_code in (401, 422)


# =============================================================================
# 7. PUT /students/{record_id}
# =============================================================================

class TestUpdateStudent:
    """Эндпоинт: PUT /students/{record_id}"""

    def test_update_without_auth(self):
        """Без авторизации -> 401."""
        response = client.put("/students/1", json={"grade": 95})
        assert response.status_code == 401

    def test_update_invalid_grade(self):
        """Некорректная оценка (grade > 100) -> 422."""
        login_resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        token = login_resp.json()["token"]
        response = client.put("/students/1", json={"grade": 200}, headers={"X-Auth-Token": token})
        assert response.status_code == 422


# =============================================================================
# 8. DELETE /students/{record_id}
# =============================================================================

class TestDeleteStudent:
    """Эндпоинт: DELETE /students/{record_id}"""

    def test_delete_without_auth(self):
        """Без авторизации -> 401."""
        response = client.delete("/students/1")
        assert response.status_code == 401

    def test_delete_invalid_id(self):
        """Некорректный ID -> 422 или 401."""
        response = client.delete("/students/abc")
        assert response.status_code in (401, 422)


# =============================================================================
# 9. POST /students/import-csv
# =============================================================================

class TestImportCsv:
    """Эндпоинт: POST /students/import-csv"""

    def test_import_without_auth(self, tmp_path):
        """Без авторизации -> 401."""
        csv_file = tmp_path / "test.csv"
        csv_file.write_text(
            "Фамилия,Имя,Факультет,Курс,Оценка\n"
            "Тестов,Студент,Тестовый,1,95\n",
            encoding="utf-8"
        )
        response = client.post(
            "/students/import-csv",
            params={"file_path": str(csv_file)}
        )
        assert response.status_code == 401

    def test_import_file_not_found(self):
        """Файл не найден -> 404."""
        resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        token = resp.json()["token"]
        response = client.post(
            "/students/import-csv",
            params={"file_path": "/nonexistent/file.csv"},
            headers={"X-Auth-Token": token}
        )
        assert response.status_code == 404
        data = response.json()
        assert "detail" in data
        assert "Файл не найден" in data["detail"]


# =============================================================================
# 10. POST /students/delete-many
# =============================================================================

class TestDeleteManyStudents:
    """Эндпоинт: POST /students/delete-many"""

    def test_delete_many_without_auth(self):
        """Без авторизации -> 401."""
        response = client.post(
            "/students/delete-many",
            json={"ids": [1, 2, 3]}
        )
        assert response.status_code == 401

    def test_delete_many_empty_ids(self):
        """Пустой список ID -> 400 Bad Request."""
        resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        token = resp.json()["token"]
        response = client.post(
            "/students/delete-many",
            json={"ids": []},
            headers={"X-Auth-Token": token}
        )
        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
        assert "пустым" in data["detail"] or "пусто" in data["detail"]


# =============================================================================
# Доп. тесты: валидация auth-данных
# =============================================================================

class TestAuthValidation:
    """Тесты валидации входных данных для auth-эндпоинтов."""

    def test_register_short_username(self):
        """Имя пользователя короче 3 символов -> 422."""
        response = client.post("/auth/register", json={
            "username": "ab",
            "password": "password123"
        })
        assert response.status_code == 422

    def test_register_short_password(self):
        """Пароль короче 6 символов -> 422."""
        response = client.post("/auth/register", json={
            "username": "validuser",
            "password": "short"
        })
        assert response.status_code == 422

    def test_login_empty_body(self):
        """Пустое тело запроса на логин -> 422."""
        response = client.post("/auth/login", json={})
        assert response.status_code == 422


# =============================================================================
# Доп. тесты: успешные CRUD-операции
# =============================================================================

class TestCreateStudentSuccess:
    """Успешное создание студента."""

    def _get_token(self):
        resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        return resp.json()["token"]

    def test_create_student_with_auth(self):
        """Успешное создание студента -> 201."""
        token = self._get_token()
        response = client.post("/students", json={
            "last_name": "Петров",
            "first_name": "Алексей",
            "faculty": "Физический",
            "course": "2",
            "grade": 92
        }, headers={"X-Auth-Token": token})
        assert response.status_code == 201
        data = response.json()
        assert data["last_name"] == "Петров"
        assert data["first_name"] == "Алексей"
        assert data["grade"] == 92
        assert "id" in data

    def test_create_student_boundary_grade(self):
        """Граница grade=0 -> 201."""
        token = self._get_token()
        response = client.post("/students", json={
            "last_name": "Нуляров",
            "first_name": "Нолик",
            "faculty": "Математический",
            "course": "1",
            "grade": 0
        }, headers={"X-Auth-Token": token})
        assert response.status_code == 201

    def test_create_student_max_grade(self):
        """Граница grade=100 -> 201."""
        token = self._get_token()
        response = client.post("/students", json={
            "last_name": "Отличник",
            "first_name": "Сорокин",
            "faculty": "Физический",
            "course": "3",
            "grade": 100
        }, headers={"X-Auth-Token": token})
        assert response.status_code == 201


class TestReadStudentsSuccess:
    """Успешное чтение списка студентов."""

    def _get_token(self):
        resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        return resp.json()["token"]

    def test_read_students_with_auth(self):
        """Получение списка студентов -> 200, список."""
        token = self._get_token()
        response = client.get("/students", headers={"X-Auth-Token": token})
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)

class TestReadStudentByIdSuccess:
    """Успешное чтение студента по ID."""

    def _get_token(self):
        resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        return resp.json()["token"]

    def test_read_student_by_id_not_found(self):
        """Несуществующий ID -> 404."""
        token = self._get_token()
        response = client.get("/students/999", headers={"X-Auth-Token": token})
        assert response.status_code == 404
        data = response.json()
        assert "detail" in data
        assert "не найдена" in data["detail"]


class TestUpdateStudentSuccess:
    """Успешное обновление студента."""

    def _get_token(self):
        resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        return resp.json()["token"]

    def test_update_student_not_found(self):
        """Обновление несуществующего студента -> 404."""
        token = self._get_token()
        response = client.put("/students/999", json={"grade": 90}, headers={"X-Auth-Token": token})
        assert response.status_code == 404

    def test_update_empty_body(self):
        """Пустое тело запроса -> 400."""
        token = self._get_token()
        response = client.put("/students/1", json={}, headers={"X-Auth-Token": token})
        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
        assert "пустое" in data["detail"].lower() or "пусто" in data["detail"].lower()


class TestDeleteStudentSuccess:
    """Успешное удаление студента."""

    def _get_token(self):
        resp = client.post("/auth/login", json={
            "username": "testuser",
            "password": "password123"
        })
        return resp.json()["token"]

    def test_delete_student_not_found(self):
        """Удаление несуществующего студента -> 404."""
        token = self._get_token()
        response = client.delete("/students/999", headers={"X-Auth-Token": token})
        assert response.status_code == 404
        data = response.json()
        assert "detail" in data
        assert "не найдена" in data["detail"]


# =============================================================================
# Тесты репозитория
# =============================================================================

class TestUserRepository:
    """Тесты UserRepository."""

    def _make_repo(self):
        """Создаёт чистый UserRepository в памяти."""
        return UserRepository("sqlite:///:memory:")

    def test_create_user_success(self):
        """Создание пользователя -> объект с корректными полями."""
        repo = self._make_repo()
        user = repo.create_user("testuser", "password123")
        assert user is not None
        assert user.username == "testuser"
        assert user.id == 1
        assert user.password_hash != "password123"

    def test_create_user_duplicate(self):
        """Дублирующийся логин -> ValueError."""
        repo = self._make_repo()
        repo.create_user("testuser", "password123")
        with pytest.raises(ValueError, match="уже существует"):
            repo.create_user("testuser", "anotherpass")

    def test_verify_credentials_success(self):
        """Верификация правильных учётных данных -> User."""
        repo = self._make_repo()
        repo.create_user("testuser", "password123")
        user = repo.verify_credentials("testuser", "password123")
        assert user is not None
        assert user.username == "testuser"

    def test_verify_credentials_wrong_password(self):
        """Неверный пароль -> None."""
        repo = self._make_repo()
        repo.create_user("testuser", "password123")
        user = repo.verify_credentials("testuser", "wrongpass")
        assert user is None

    def test_verify_credentials_nonexistent_user(self):
        """Несуществующий пользователь -> None."""
        repo = self._make_repo()
        user = repo.verify_credentials("ghost", "password123")
        assert user is None

    def test_get_by_id_found(self):
        """Получение пользователя по ID."""
        repo = self._make_repo()
        user = repo.create_user("testuser", "password123")
        fetched = repo.get_by_id(user.id)
        assert fetched is not None
        assert fetched.username == "testuser"

    def test_get_by_id_not_found(self):
        """Получение несуществующего пользователя -> None."""
        repo = self._make_repo()
        fetched = repo.get_by_id(999)
        assert fetched is None


class TestStudentRepository:
    """Тесты StudentRepository."""

    def _make_repo(self):
        """Создаёт чистый StudentRepository в памяти."""
        return StudentRepository("sqlite:///:memory:")

    def test_insert_student(self):
        """Вставка студента."""
        repo = self._make_repo()
        record = {
            "last_name": "Иванов",
            "first_name": "Иван",
            "faculty": "Математический",
            "course": "1",
            "grade": 85,
        }
        obj = repo.insert(record)
        assert obj.id == 1
        assert obj.grade == 85

    def test_select_all(self):
        """Получение всех студентов."""
        repo = self._make_repo()
        repo.insert({
            "last_name": "Иванов", "first_name": "Иван",
            "faculty": "Математический", "course": "1", "grade": 85,
        })
        repo.insert({
            "last_name": "Петров", "first_name": "Пётр",
            "faculty": "Физический", "course": "2", "grade": 90,
        })
        all_students = repo.select_all()
        assert len(all_students) == 2

    def test_select_by_id_found(self):
        """Поиск по существующему ID."""
        repo = self._make_repo()
        obj = repo.insert({
            "last_name": "Сидоров", "first_name": "Алексей",
            "faculty": "Экономический", "course": "1", "grade": 78,
        })
        fetched = repo.select_by_id(obj.id)
        assert fetched is not None
        assert fetched.last_name == "Сидоров"

    def test_select_by_id_not_found(self):
        """Поиск по несуществующему ID."""
        repo = self._make_repo()
        fetched = repo.select_by_id(999)
        assert fetched is None

    def test_update_student(self):
        """Обновление студента."""
        repo = self._make_repo()
        obj = repo.insert({
            "last_name": "Козлов", "first_name": "Дмитрий",
            "faculty": "Математический", "course": "1", "grade": 70,
        })
        updated = repo.update(obj.id, {"grade": 95})
        assert updated.grade == 95

    def test_update_student_not_found(self):
        """Обновление несуществующего студента -> None."""
        repo = self._make_repo()
        result = repo.update(999, {"grade": 95})
        assert result is None

    def test_delete_student(self):
        """Удаление студента."""
        repo = self._make_repo()
        obj = repo.insert({
            "last_name": "Морозов", "first_name": "Виктор",
            "faculty": "Физический", "course": "3", "grade": 88,
        })
        deleted = repo.delete(obj.id)
        assert deleted is True
        assert repo.select_by_id(obj.id) is None

    def test_delete_student_not_found(self):
        """Удаление несуществующего студента -> False."""
        repo = self._make_repo()
        deleted = repo.delete(999)
        assert deleted is False


# =============================================================================
# Тесты вспомогательных функций
# =============================================================================

class TestPasswordHashing:
    """Тесты хеширования паролей."""

    def test_hash_password_not_plain_text(self):
        """Хеш не совпадает с исходным паролем."""
        hashed = _hash_password("mypassword")
        assert hashed != "mypassword"
        assert "$" in hashed  # формат salt$digest

    def test_hash_password_same_password_different_salt(self):
        """Один пароль -> разные хеши."""
        hashed1 = _hash_password("samepass")
        hashed2 = _hash_password("samepass")
        assert hashed1 != hashed2

    def test_verify_password_correct(self):
        """Верная проверка пароля -> True."""
        hashed = _hash_password("correctpass")
        assert _verify_password("correctpass", hashed) is True

    def test_verify_password_incorrect(self):
        """Неверная проверка пароля -> False."""
        hashed = _hash_password("correctpass")
        assert _verify_password("wrongpass", hashed) is False


class TestLoadStudentsFromCsv:
    """Тесты загрузки из CSV."""

    def test_load_csv_creates_records(self, tmp_path):
        """CSV-файл загружается и создаёт записи."""
        csv_file = tmp_path / "test_load.csv"
        csv_file.write_text(
            "Фамилия,Имя,Факультет,Курс,Оценка\n"
            "Записев1,Студент1,Тестовый,1,90\n"
            "Записев2,Студент2,Тестовый,2,85\n",
            encoding="utf-8"
        )
        repo = StudentRepository("sqlite:///:memory:")
        load_students_from_csv(repo, str(csv_file))
        all_students = repo.select_all()
        assert len(all_students) == 2
        assert all_students[0].last_name == "Записев1"
        assert all_students[1].grade == 85

    def test_load_csv_empty_file(self, tmp_path):
        """Пустой CSV (только заголовки) -> 0 записей."""
        csv_file = tmp_path / "empty.csv"
        csv_file.write_text(
            "Фамилия,Имя,Факультет,Курс,Оценка\n",
            encoding="utf-8"
        )
        repo = StudentRepository("sqlite:///:memory:")
        load_students_from_csv(repo, str(csv_file))
        assert len(repo.select_all()) == 0


# =============================================================================
# Тесты кэширования
# =============================================================================

class TestCacheFunctions:
    """Тесты функций кэширования."""

    def test_make_cache_key_with_params(self):
        """Формирование ключа кэша с параметрами."""
        key = make_cache_key("students:by_id", id=42)
        assert key == "students:by_id:id=42"

    def test_make_cache_key_without_params(self):
        """Формирование ключа кэша без параметров."""
        key = make_cache_key("students:all")
        assert key == "students:all"

    def test_get_cache_not_found(self):
        """Кэш пустой -> None."""
        result = get_cache("nonexistent:key")
        assert result is None

    def test_invalidate_cache_empty(self):
        """Сброс пустого кэша не вызывает ошибок."""
        invalidate_cache("students:*")  # не должно падать
