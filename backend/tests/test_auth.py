import time

import pytest

from backend.database import get_connection
from backend.telegram_auth import validate_init_data
from backend.tests.helpers import TEST_TOKEN, create_init_data


def test_valid_auth():
    data = create_init_data(int(time.time()))
    user = validate_init_data(data, TEST_TOKEN)

    assert user["id"] == 1001


def test_invalid_signature():
    data = create_init_data(int(time.time()))

    with pytest.raises(ValueError):
        validate_init_data(data, "wrong_token")


def test_expired_auth():
    data = create_init_data(int(time.time()) - 3601)

    with pytest.raises(ValueError):
        validate_init_data(data, TEST_TOKEN)


def test_auth_without_header(client):
    response = client.post("/api/v1/auth")
    assert response.status_code == 401


def test_auth_endpoint(client, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)

    monkeypatch.setattr(
        "backend.routers.auth.get_or_create_user", lambda user_id, username: (1, 0)
    )

    data = create_init_data(int(time.time()))

    response = client.post("/api/v1/auth", headers={"Authorization": f"tma {data}"})
    assert response.status_code == 200
    assert response.json() == {"id": 1, "status": 0}


def test_auth_database(client, new_user_headers):
    telegram_id = 900000001
    headers = new_user_headers(telegram_id)
    first = client.post("/api/v1/auth", headers=headers)
    assert first.status_code == 200
    assert first.json()["status"] == 0

    second = client.post("/api/v1/auth", headers=headers)
    assert second.status_code == 200
    assert first.json() == second.json()

    with get_connection() as conn:
        result = conn.execute(
            "SELECT COUNT(*) FROM users WHERE telegram_id = %s", (telegram_id,)
        ).fetchone()

        assert result[0] == 1
