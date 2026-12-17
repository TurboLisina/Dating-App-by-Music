import os
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.database import get_connection
from backend.tests.test_auth import TEST_TOKEN, create_init_data

client = TestClient(app)


def test_profile_without_header():
    response = client.patch("/api/v1/profile", json={})
    assert response.status_code == 401


@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)
def test_profile_update(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")

    telegram_id = 900000003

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
        # Создаём тестового пользователя
        response = client.post("/api/v1/auth", headers=headers)
        assert response.status_code == 200

        user_id = response.json()["id"]

        profile = {
            "name": "Александр",
            "birth_date": "2000-05-15",
            "gender": 1,
            "city_id": 1,
            "description": "Люблю музыку"
        }

        # Проверяем возраст младше 18 лет
        response = client.patch(
            "/api/v1/profile",
            headers=headers,
            json={**profile, "birth_date": date.today().isoformat()}
        )

        assert response.status_code == 422

        # Проверяем несуществующий город
        response = client.patch(
            "/api/v1/profile",
            headers=headers,
            json={**profile, "city_id": 999999}
        )

        assert response.status_code == 422

        # Проверяем пустое имя
        response = client.patch(
            "/api/v1/profile",
            headers=headers,
            json={**profile, "name": "   "}
        )

        assert response.status_code == 422

        # Проверяем, что ошибочные запросы не изменили анкету
        with get_connection() as conn:
            result = conn.execute(
                "SELECT name FROM users WHERE id = %s",
                (user_id,)
            ).fetchone()

            assert result[0] is None

        # Сохраняем корректную анкету
        response = client.patch(
            "/api/v1/profile",
            headers=headers,
            json=profile
        )

        assert response.status_code == 200

        # Проверяем сохранённые данные в PostgreSQL
        with get_connection() as conn:
            result = conn.execute(
                """
                SELECT name, birth_date, gender,
                       city_id, description, status
                FROM users
                WHERE id = %s
                """,
                (user_id,)
            ).fetchone()

        assert result == (
            "Александр",
            date(2000, 5, 15),
            1,
            1,
            "Люблю музыку",
            0
        )

    finally:
        # Удаляем тестового пользователя
        with get_connection() as conn:
            conn.execute(
                "DELETE FROM users WHERE telegram_id = %s",
                (telegram_id,)
            )