import os
import time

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