import os
import time

import pytest

from backend.database import get_connection
from backend.tests.test_auth import TEST_TOKEN, create_init_data

from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_update_filters_without_header():
    response = client.put(
        "/api/v1/filters",
        json={
            "preferred_gender": 2,
            "min_age": 18,
            "max_age": 30,
            "preferred_city_id": 1
        }
    )

    assert response.status_code == 401
def test_get_filters_without_header():
    response = client.get("/api/v1/filters")

    assert response.status_code == 401

@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)
def test_filters(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")

    telegram_id = 900000014

    data = create_init_data(int(time.time()), telegram_id)
    headers = {"Authorization": f"tma {data}"}

    # Проверяем изоляцию тестового окружения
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

        # Проверяем первоначальное состояние фильтров
        response = client.get("/api/v1/filters", headers=headers)

        assert response.status_code == 200
        assert response.json() == {
            "preferred_gender": None,
            "min_age": None,
            "max_age": None,
            "preferred_city_id": None
        }

        filters = {
            "preferred_gender": 2,
            "min_age": 18,
            "max_age": 30,
            "preferred_city_id": 1
        }

        # Сохраняем корректные фильтры
        response = client.put(
            "/api/v1/filters",
            headers=headers,
            json=filters
        )

        assert response.status_code == 200
        assert response.json() == filters

        # Проверяем валидацию некорректных значений
        invalid_values = [
            {"preferred_gender": 3},
            {"min_age": 17},
            {"max_age": 16},
            {"min_age": 35, "max_age": 25},
            {"preferred_city_id": 999999999},
            {"min_age": "18"},
            {"preferred_gender": True}
        ]

        for invalid in invalid_values:
            response = client.put(
                "/api/v1/filters",
                headers=headers,
                json={**filters, **invalid}
            )

            assert response.status_code == 422

        # Ошибочные запросы не должны изменять фильтры
        response = client.get("/api/v1/filters", headers=headers)

        assert response.status_code == 200
        assert response.json() == filters

        # Обновляем настройки поиска
        new_filters = {
            "preferred_gender": 0,
            "min_age": 20,
            "max_age": 35,
            "preferred_city_id": 2
        }

        response = client.put(
            "/api/v1/filters",
            headers=headers,
            json=new_filters
        )

        assert response.status_code == 200
        assert response.json() == new_filters

        # Проверяем сохранённые данные в PostgreSQL
        with get_connection() as conn:
            result = conn.execute(
                """
                SELECT preferred_gender,
                       min_age,
                       max_age,
                       preferred_city_id,
                       status
                FROM users
                WHERE telegram_id = %s
                """,
                (telegram_id,)
            ).fetchone()

        assert result == (0, 20, 35, 2, 0)

    finally:
        # Удаляем тестовые данные
        with get_connection() as conn:
            conn.execute(
                "DELETE FROM users WHERE telegram_id = %s",
                (telegram_id,)
            )