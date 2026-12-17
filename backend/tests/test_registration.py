import os
import time

from io import BytesIO

from PIL import Image

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.database import get_connection
from backend.tests.test_auth import TEST_TOKEN, create_init_data

client = TestClient(app)


def test_registration_without_header():
    response = client.get("/api/v1/registration")
    assert response.status_code == 401


@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)
def test_registration_progress(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")

    telegram_id = 900000002

    data = create_init_data(int(time.time()), telegram_id)
    headers = {"Authorization": f"tma {data}"}

    with get_connection() as conn:
        assert conn.execute(
            "SELECT current_database()"
        ).fetchone()[0] == "dam_test"

        assert conn.execute(
            "SELECT id FROM users WHERE telegram_id = %s",
            (telegram_id,)
        ).fetchone() is None

    try:
        # Создаём нового пользователя
        response = client.post("/api/v1/auth", headers=headers)
        assert response.status_code == 200
        user_id = response.json()["id"]

        # Музыкальный профиль ещё не заполнен
        response = client.get(
            "/api/v1/registration",
            headers=headers
        )

        assert response.status_code == 200
        assert response.json() == {
            "status": 0,
            "next_step": "music"
        }

        # Добавляем условный музыкальный профиль
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO music_profiles
                    (user_id, artist_counts)
                VALUES (%s, '{"113": 1}'::jsonb)
                """,
                (user_id,)
            )

        # Проверяем переход к личным данным
        response = client.get(
            "/api/v1/registration",
            headers=headers
        )

        assert response.status_code == 200
        assert response.json() == {
            "status": 0,
            "next_step": "personal"
        }

    finally:
        with get_connection() as conn:
            conn.execute(
                "DELETE FROM users WHERE telegram_id = %s",
                (telegram_id,)
            )
def test_complete_registration_without_header():
    response = client.post("/api/v1/registration/complete")

    assert response.status_code == 401
@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)
def test_complete_registration(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")
    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path))

    telegram_id = 900000016

    data = create_init_data(int(time.time()), telegram_id)
    headers = {"Authorization": f"tma {data}"}

    with get_connection() as conn:
        assert conn.execute(
            "SELECT current_database()"
        ).fetchone()[0] == "dam_test"

        assert conn.execute(
            "SELECT id FROM users WHERE telegram_id = %s",
            (telegram_id,)
        ).fetchone() is None

    try:
        # Создаём пользователя
        response = client.post("/api/v1/auth", headers=headers)
        assert response.status_code == 200

        user_id = response.json()["id"]

        # Пустую анкету публиковать нельзя
        response = client.post(
            "/api/v1/registration/complete",
            headers=headers
        )
        assert response.status_code == 409

        # Сохраняем музыкальный профиль
        response = client.put(
            "/api/v1/music/artists",
            headers=headers,
            json={"artist_ids": [113, 111]}
        )
        assert response.status_code == 200

        # Заполняем личные данные
        response = client.patch(
            "/api/v1/profile",
            headers=headers,
            json={
                "name": "Александр",
                "birth_date": "2000-05-15",
                "gender": 1,
                "city_id": 1
            }
        )
        assert response.status_code == 200

        # Создаём и загружаем тестовую фотографию
        buffer = BytesIO()
        Image.new("RGB", (200, 200), "blue").save(
            buffer, format="JPEG"
        )

        response = client.post(
            "/api/v1/media",
            headers=headers,
            files={
                "file": (
                    "photo.jpg",
                    buffer.getvalue(),
                    "image/jpeg"
                )
            }
        )
        assert response.status_code == 201

        # Без фильтров публикация невозможна
        response = client.post(
            "/api/v1/registration/complete",
            headers=headers
        )
        assert response.status_code == 409

        # Сохраняем фильтры
        response = client.put(
            "/api/v1/filters",
            headers=headers,
            json={
                "preferred_gender": 2,
                "min_age": 18,
                "max_age": 30,
                "preferred_city_id": 1
            }
        )
        assert response.status_code == 200

        # Проверяем готовность анкеты
        response = client.get(
            "/api/v1/registration",
            headers=headers
        )

        assert response.json() == {
            "status": 0,
            "next_step": "preview"
        }

        # Публикуем анкету
        response = client.post(
            "/api/v1/registration/complete",
            headers=headers
        )

        assert response.status_code == 200
        assert response.json() == {
            "status": 1,
            "next_step": "feed"
        }

        # Проверяем статус в PostgreSQL
        with get_connection() as conn:
            result = conn.execute(
                "SELECT status FROM users WHERE id = %s",
                (user_id,)
            ).fetchone()

        assert result[0] == 1

        # Проверяем переход в ленту
        response = client.get(
            "/api/v1/registration",
            headers=headers
        )

        assert response.status_code == 200
        assert response.json() == {
            "status": 1,
            "next_step": "feed"
        }

        # Повторная публикация не вызывает ошибку
        response = client.post(
            "/api/v1/registration/complete",
            headers=headers
        )

        assert response.status_code == 200
        assert response.json() == {
            "status": 1,
            "next_step": "feed"
        }

    finally:
        with get_connection() as conn:
            conn.execute(
                "DELETE FROM users WHERE telegram_id = %s",
                (telegram_id,)
            )