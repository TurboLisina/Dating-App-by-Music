import pytest
from PIL import Image
from datetime import date
from fastapi.testclient import TestClient

from backend.main import app
from backend.database import get_connection

from backend.tests.test_reactions import (
    reaction_users,
    requires_db,
    react
)

from backend.tests.test_media import photo, upload_photo

client = TestClient(app)


@pytest.fixture
def profile_users(reaction_users, monkeypatch, tmp_path):
    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path))

    users = []

    with get_connection() as conn:
        for user_id, headers in reaction_users:
            media_id, storage_key = conn.execute(
                """
                SELECT id, storage_key FROM user_media
                WHERE user_id = %s
                """,
                (user_id,)
            ).fetchone()

            path = tmp_path / storage_key
            path.parent.mkdir(parents=True, exist_ok=True)

            Image.new("RGB", (200, 200), "blue").save(
                path, format="WEBP"
            )

            users.append((user_id, headers, media_id, path))

    return users


@pytest.mark.parametrize(
    "method, path, data",
    [
        ("PUT", "/profile/status", {"status": 2}),
        ("DELETE", "/profile", None)
    ]
)
def test_management_without_header(method, path, data):
    response = client.request(
        method, f"/api/v1{path}", json=data
    )

    assert response.status_code == 401


@requires_db
@pytest.mark.parametrize("status", [1, 2])
def test_edit_published_profile(profile_users, status):
    user_id, headers, _, _ = profile_users[0]

    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET status = %s WHERE id = %s",
            (status, user_id)
        )

    # Изменяем только описание
    response = client.patch(
        "/api/v1/profile",
        headers=headers,
        json={"description": "Новое описание"}
    )

    assert response.status_code == 200

    # Проверяем сохранение остальных данных
    response = client.get(
        "/api/v1/profile", headers=headers
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Тест"
    assert response.json()["description"] == "Новое описание"
    assert response.json()["status"] == status

    # Запрещаем изменение возраста на несовершеннолетний
    response = client.patch(
        "/api/v1/profile",
        headers=headers,
        json={"birth_date": date.today().isoformat()}
    )

    assert response.status_code == 422

    # Запрещаем прямое изменение статуса через PATCH
    response = client.patch(
        "/api/v1/profile",
        headers=headers,
        json={"status": 3}
    )

    assert response.status_code == 422


@requires_db
@pytest.mark.parametrize("status", [1, 2])
def test_edit_published_media(profile_users, photo, status):
    user_id, headers, media_id, path = profile_users[0]

    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET status = %s WHERE id = %s",
            (status, user_id)
        )

    # Нельзя удалить последнее фото
    response = client.delete(
        f"/api/v1/media/{media_id}",
        headers=headers
    )

    assert response.status_code == 409
    assert path.exists()

    # Добавляем второе фото
    new_id = upload_photo(headers, photo)["id"]

    # Изменяем порядок фотографий
    response = client.put(
        "/api/v1/media/order",
        headers=headers,
        json={"media_ids": [new_id, media_id]}
    )

    assert response.status_code == 204

    # Теперь старое фото можно удалить
    response = client.delete(
        f"/api/v1/media/{media_id}",
        headers=headers
    )

    assert response.status_code == 204
    assert not path.exists()

    response = client.get(
        "/api/v1/profile", headers=headers
    )

    assert response.json()["photos"] == [
        {"id": new_id, "position": 1}
    ]


@requires_db
def test_pause_and_resume(profile_users):
    a, headers_a, _, path = profile_users[0]
    b, headers_b, _, _ = profile_users[1]

    # Приостанавливаем знакомства
    response = client.put(
        "/api/v1/profile/status",
        headers=headers_a,
        json={"status": 2}
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": 2,
        "next_step": "paused"
    }

    # Лента и новые реакции недоступны
    assert client.get(
        "/api/v1/feed/next",
        headers=headers_a
    ).status_code == 403

    assert react(headers_a, b, 1).status_code == 403
    assert react(headers_b, a, 1).status_code == 409

    # Без фотографии возобновление невозможно
    image_data = path.read_bytes()
    path.unlink()

    response = client.put(
        "/api/v1/profile/status",
        headers=headers_a,
        json={"status": 1}
    )

    assert response.status_code == 409

    path.write_bytes(image_data)

    # Возобновляем знакомства
    response = client.put(
        "/api/v1/profile/status",
        headers=headers_a,
        json={"status": 1}
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": 1,
        "next_step": "feed"
    }

    # Создаём взаимную симпатию
    assert react(headers_a, b, 1).json() == {
        "matched": False
    }

    assert react(headers_b, a, 1).json() == {
        "matched": True
    }

    # Повторно ставим знакомства на паузу
    assert client.put(
        "/api/v1/profile/status",
        headers=headers_a,
        json={"status": 2}
    ).status_code == 200

    # Существующий мэтч сохраняется
    response = client.get(
        f"/api/v1/matches/{b}/contact",
        headers=headers_a
    )

    assert response.status_code == 200


@requires_db
def test_delete_account(profile_users):
    a, headers_a, _, path_a = profile_users[0]
    b, headers_b, _, path_b = profile_users[1]

    # Создаём взаимную симпатию
    assert react(headers_a, b, 1).json() == {
        "matched": False
    }

    assert react(headers_b, a, 1).json() == {
        "matched": True
    }

    # Удаляем аккаунт
    response = client.delete(
        "/api/v1/profile", headers=headers_a
    )

    assert response.status_code == 204

    # Проверяем каскадное удаление
    with get_connection() as conn:
        queries = [
            ("SELECT id FROM users WHERE id = %s", (a,)),
            (
                "SELECT user_id FROM music_profiles WHERE user_id = %s",
                (a,)
            ),
            (
                "SELECT id FROM user_media WHERE user_id = %s",
                (a,)
            ),
            (
                """
                SELECT sender_id FROM reactions
                WHERE sender_id = %s OR receiver_id = %s
                """,
                (a, a)
            ),
            (
                """
                SELECT user_a_id FROM matches
                WHERE user_a_id = %s OR user_b_id = %s
                """,
                (a, a)
            )
        ]

        for query, params in queries:
            assert conn.execute(query, params).fetchone() is None

    # Фотографии удалённого аккаунта уничтожены
    assert not path_a.exists()

    # Второй пользователь не пострадал
    assert path_b.exists()

    assert client.get(
        "/api/v1/profile",
        headers=headers_b
    ).status_code == 200

    # При повторном входе начинается новая регистрация
    response = client.post(
        "/api/v1/auth", headers=headers_a
    )

    assert response.status_code == 200
    assert response.json()["status"] == 0
    assert response.json()["id"] != a