from fastapi.testclient import TestClient

from backend.main import app
import os
import time

import pytest

from backend.database import get_connection
from backend.tests.test_auth import TEST_TOKEN, create_init_data

client = TestClient(app)


def test_city_search_without_header():
    response = client.get(
        "/api/v1/cities",
        params={"q": "Перм"}
    )

    assert response.status_code == 401
@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)
def test_city_search(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")

    telegram_id = 900000013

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
        response = client.post("/api/v1/auth", headers=headers)
        assert response.status_code == 200

        # Поиск города без учёта регистра и лишних пробелов
        for query in ("Перм", "ПЕРМЬ", "  пермь  "):
            response = client.get(
                "/api/v1/cities",
                headers=headers,
                params={"q": query}
            )

            assert response.status_code == 200
            assert {"id": 1, "name": "Пермь"} in response.json()
            assert len(response.json()) <= 20

        # Поиск несуществующего города и буквального символа %
        for query in ("zzzz_nonexistent_city", "%"):
            response = client.get(
                "/api/v1/cities",
                headers=headers,
                params={"q": query}
            )

            assert response.status_code == 200
            assert response.json() == []

        # Отклоняем пустой запрос
        response = client.get(
            "/api/v1/cities",
            headers=headers,
            params={"q": "   "}
        )

        assert response.status_code == 422

    finally:
        # Удаляем тестового пользователя
        with get_connection() as conn:
            conn.execute(
                "DELETE FROM users WHERE telegram_id = %s",
                (telegram_id,)
            )