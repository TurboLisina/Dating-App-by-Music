import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from backend.telegram_auth import validate_init_data
from backend.main import app
import os

from backend.database import get_connection

TEST_TOKEN = "test_token"

client = TestClient(app)


# Создание тестовых авторизационных данных
def create_init_data(auth_date, telegram_id=1001):
    data = {
        "auth_date": str(auth_date),
        "user": json.dumps({
            "id": telegram_id,
            "username": "test_pavel"
        })
    }

    check_string = "\n".join(
        f"{key}={value}"
        for key, value in sorted(data.items())
    )

    secret = hmac.new(
        b"WebAppData",
        TEST_TOKEN.encode(),
        hashlib.sha256
    ).digest()

    data["hash"] = hmac.new(
        secret,
        check_string.encode(),
        hashlib.sha256
    ).hexdigest()

    return urlencode(data)


# Проверка правильной подписи
def test_valid_auth():
    data = create_init_data(int(time.time()))
    user = validate_init_data(data, TEST_TOKEN)

    assert user["id"] == 1001


# Проверка неправильной подписи
def test_invalid_signature():
    data = create_init_data(int(time.time()))

    with pytest.raises(ValueError):
        validate_init_data(data, "wrong_token")


# Проверка просроченной авторизации
def test_expired_auth():
    data = create_init_data(int(time.time()) - 3601)

    with pytest.raises(ValueError):
        validate_init_data(data, TEST_TOKEN)


# Проверка запроса без авторизации
def test_auth_without_header():
    response = client.post("/api/v1/auth")
    assert response.status_code == 401


# Проверка эндпоинта авторизации
def test_auth_endpoint(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)

    monkeypatch.setattr(
        "backend.routers.auth.get_or_create_user",
        lambda user_id, username: (1, 0)
    )

    data = create_init_data(int(time.time()))

    response = client.post(
        "/api/v1/auth",
        headers={"Authorization": f"tma {data}"}
    )

    assert response.status_code == 200
    assert response.json() == {"id": 1, "status": 0}

@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)
def test_auth_database(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")

    telegram_id = 900000001

    # Проверяем базу и отсутствие тестового пользователя
    with get_connection() as conn:
        assert conn.execute(
            "SELECT current_database()"
        ).fetchone()[0] == "dam_test"

        assert conn.execute(
            "SELECT id FROM users WHERE telegram_id = %s",
            (telegram_id,)
        ).fetchone() is None

    try:
        data = create_init_data(int(time.time()), telegram_id)
        headers = {"Authorization": f"tma {data}"}

        # Первый вход
        first = client.post("/api/v1/auth", headers=headers)
        assert first.status_code == 200
        assert first.json()["status"] == 0

        # Повторный вход
        second = client.post("/api/v1/auth", headers=headers)
        assert second.status_code == 200
        assert first.json() == second.json()

        # Проверяем отсутствие дубликатов
        with get_connection() as conn:
            result = conn.execute(
                "SELECT COUNT(*) FROM users WHERE telegram_id = %s",
                (telegram_id,)
            ).fetchone()

            assert result[0] == 1

    finally:
        # Удаляем созданного тестового пользователя
        with get_connection() as conn:
            conn.execute(
                "DELETE FROM users WHERE telegram_id = %s",
                (telegram_id,)
            )