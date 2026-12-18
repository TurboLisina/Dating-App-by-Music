import os
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.database import get_connection
from backend.main import app
from backend.tests.helpers import (
    TEST_TOKEN,
    auth_headers,
    insert_profile,
    isolated_pair,
    login,
)


@pytest.fixture
def client():
    with TestClient(app) as api:
        yield api


@pytest.fixture
def db_env(monkeypatch, tmp_path):
    if os.getenv("RUN_DB_TESTS") != "1":
        pytest.skip("Требуется тестовая PostgreSQL")

    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")
    monkeypatch.delenv("MEDIA_STORAGE", raising=False)
    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path))
    with get_connection() as conn:
        assert conn.execute("SELECT current_database()").fetchone()[0] == "dam_test"


@pytest.fixture
def new_user_headers(db_env):
    telegram_ids = []

    def prepare(telegram_id):
        with get_connection() as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE telegram_id = %s", (telegram_id,)
            ).fetchone()
            assert existing is None
        telegram_ids.append(telegram_id)
        return auth_headers(telegram_id)

    yield prepare

    # Очищаем только зарезервированные ID, даже если проверка в тесте упала.
    if telegram_ids:
        with get_connection() as conn:
            for telegram_id in telegram_ids:
                conn.execute("DELETE FROM users WHERE telegram_id = %s", (telegram_id,))


@pytest.fixture
def create_user(client, new_user_headers):
    def create(telegram_id):
        headers = new_user_headers(telegram_id)
        return login(client, headers), headers

    return create


@pytest.fixture
def reaction_users(db_env):
    telegram_ids = (900000050, 900000051)
    city_id = 2000000014
    with isolated_pair(city_id, telegram_ids):
        users = []
        with get_connection() as conn:
            for telegram_id, gender in zip(telegram_ids, (1, 2)):
                user_id = insert_profile(
                    conn,
                    telegram_id,
                    city_id,
                    username="test_user",
                    gender=gender,
                    preferred_gender=3 - gender,
                    max_age=80,
                )
                users.append((user_id, auth_headers(telegram_id)))
        yield users


@pytest.fixture
def photo():
    buffer = BytesIO()
    Image.new("RGB", (200, 200), "blue").save(buffer, format="JPEG")
    return buffer.getvalue()


@pytest.fixture
def upload_photo(client, photo):
    def upload(headers):
        response = client.post(
            "/api/v1/media",
            headers=headers,
            files={"file": ("photo.jpg", photo, "image/jpeg")},
        )
        assert response.status_code == 201
        return response.json()

    return upload


@pytest.fixture
def react(client):
    def send(headers, receiver_id, reaction_type):
        return client.post(
            "/api/v1/reactions",
            headers=headers,
            json={"receiver_id": receiver_id, "reaction_type": reaction_type},
        )

    return send
