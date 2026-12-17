import pytest
from PIL import Image
from fastapi.testclient import TestClient

from backend.main import app
from backend.database import get_connection
from backend.tests.test_reactions import (
    reaction_users,
    requires_db,
    react
)

client = TestClient(app)


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/matches"),
        ("GET", "/matches/1"),
        ("GET", "/matches/1/contact"),
        ("DELETE", "/matches/1")
    ]
)
def test_matches_without_header(method, path):
    response = client.request(
        method, f"/api/v1{path}"
    )

    assert response.status_code == 401


def create_match(reaction_users):
    (a, headers_a), (b, headers_b) = reaction_users

    assert react(headers_a, b, 1).json() == {
        "matched": False
    }

    assert react(headers_b, a, 1).json() == {
        "matched": True
    }


@requires_db
def test_matches_list_and_profile(reaction_users):
    (a, headers_a), (b, headers_b) = reaction_users

    # До взаимного лайка список пуст
    response = client.get(
        "/api/v1/matches", headers=headers_a
    )

    assert response.status_code == 200
    assert response.json() == []

    create_match(reaction_users)

    # Получаем список взаимных симпатий
    response = client.get(
        "/api/v1/matches", headers=headers_a
    )

    assert response.status_code == 200

    matches = response.json()

    assert len(matches) == 1
    assert matches[0]["id"] == b
    assert matches[0]["compatibility"] == pytest.approx(100)
    assert matches[0]["photo"] is not None

    # Получаем полную анкету
    response = client.get(
        f"/api/v1/matches/{b}",
        headers=headers_a
    )

    assert response.status_code == 200

    profile = response.json()

    assert profile["id"] == b
    assert profile["compatibility"] == pytest.approx(100)
    assert len(profile["photos"]) == 1

    # Проверяем отсутствие приватных данных
    assert set(profile) == {
        "id", "name", "age", "city_id", "city_name",
        "description", "favorite_tracks", "photos",
        "compatibility"
    }


@requires_db
def test_match_contact_and_photo(
    reaction_users, monkeypatch, tmp_path
):
    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path))

    (a, headers_a), (b, headers_b) = reaction_users

    contact_url = f"/api/v1/matches/{b}/contact"

    # Без мэтча контакт недоступен
    assert client.get(
        contact_url, headers=headers_a
    ).status_code == 404

    create_match(reaction_users)

    # Создаём настоящий тестовый файл фотографии
    with get_connection() as conn:
        media_id, storage_key = conn.execute(
            """
            SELECT id, storage_key FROM user_media
            WHERE user_id = %s
            """,
            (b,)
        ).fetchone()

        # Ставим обе анкеты на паузу
        conn.execute(
            "UPDATE users SET status = 2 WHERE id IN (%s, %s)",
            (a, b)
        )

    path = tmp_path / storage_key
    path.parent.mkdir(parents=True, exist_ok=True)

    Image.new("RGB", (200, 200), "blue").save(
        path, format="WEBP"
    )

    # Контакт доступен даже на паузе
    response = client.get(
        contact_url, headers=headers_a
    )

    assert response.status_code == 200
    assert response.json() == {
        "telegram_username": "test_user"
    }

    photo_url = f"/api/v1/media/{media_id}"

    assert client.get(
        photo_url, headers=headers_a
    ).status_code == 200

    # Блокируем второго пользователя
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET status = 3 WHERE id = %s",
            (b,)
        )

    assert client.get(
        contact_url, headers=headers_a
    ).status_code == 404

    assert client.get(
        photo_url, headers=headers_a
    ).status_code == 404

    assert client.get(
        f"/api/v1/matches/{b}",
        headers=headers_a
    ).status_code == 404


@requires_db
def test_delete_match(reaction_users):
    (a, headers_a), (b, headers_b) = reaction_users

    create_match(reaction_users)

    # Удаляем взаимную симпатию
    response = client.delete(
        f"/api/v1/matches/{b}",
        headers=headers_a
    )

    assert response.status_code == 204

    # Проверяем удаление мэтча и обоих лайков
    with get_connection() as conn:
        matches = conn.execute(
            """
            SELECT COUNT(*) FROM matches
            WHERE user_a_id = %s AND user_b_id = %s
            """,
            (min(a, b), max(a, b))
        ).fetchone()[0]

        reactions = conn.execute(
            """
            SELECT COUNT(*) FROM reactions
            WHERE sender_id IN (%s, %s)
                AND receiver_id IN (%s, %s)
            """,
            (a, b, a, b)
        ).fetchone()[0]

    assert matches == 0
    assert reactions == 0

    # Контакт больше недоступен
    assert client.get(
        f"/api/v1/matches/{b}/contact",
        headers=headers_a
    ).status_code == 404

    # Мэтч исчез у обоих пользователей
    for headers in (headers_a, headers_b):
        response = client.get(
            "/api/v1/matches", headers=headers
        )

        assert response.status_code == 200
        assert response.json() == []

    # Пользователи могут снова поставить лайки
    create_match(reaction_users)