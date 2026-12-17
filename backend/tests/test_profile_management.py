from datetime import date

import pytest

from backend.database import get_connection
from backend.tests.helpers import create_match, write_profile_photo


def set_status(user_id, status):
    with get_connection() as conn:
        conn.execute("UPDATE users SET status = %s WHERE id = %s", (status, user_id))


@pytest.fixture
def profile_users(reaction_users, tmp_path):
    users = []
    with get_connection() as conn:
        for user_id, headers in reaction_users:
            media_id, path = write_profile_photo(conn, user_id, tmp_path)
            users.append((user_id, headers, media_id, path))
    return users


@pytest.mark.parametrize(
    "method, path, data",
    [("PUT", "/profile/status", {"status": 2}), ("DELETE", "/profile", None)],
)
def test_management_without_header(client, method, path, data):
    response = client.request(method, f"/api/v1{path}", json=data)
    assert response.status_code == 401


@pytest.mark.parametrize("status", [1, 2])
def test_edit_published_profile(client, profile_users, status):
    user_id, headers, _, _ = profile_users[0]

    set_status(user_id, status)

    response = client.patch(
        "/api/v1/profile", headers=headers, json={"description": "Новое описание"}
    )
    assert response.status_code == 200

    response = client.get("/api/v1/profile", headers=headers)
    assert response.status_code == 200
    assert response.json()["name"] == "Тест"
    assert response.json()["description"] == "Новое описание"
    assert response.json()["status"] == status

    response = client.patch(
        "/api/v1/profile",
        headers=headers,
        json={"birth_date": date.today().isoformat()},
    )
    assert response.status_code == 422

    response = client.patch("/api/v1/profile", headers=headers, json={"status": 3})
    assert response.status_code == 422


@pytest.mark.parametrize("status", [1, 2])
def test_edit_published_media(client, profile_users, status, upload_photo):
    user_id, headers, media_id, path = profile_users[0]

    set_status(user_id, status)

    response = client.delete(f"/api/v1/media/{media_id}", headers=headers)
    assert response.status_code == 409
    assert path.exists()

    new_id = upload_photo(headers)["id"]

    response = client.put(
        "/api/v1/media/order", headers=headers, json={"media_ids": [new_id, media_id]}
    )
    assert response.status_code == 204

    response = client.delete(f"/api/v1/media/{media_id}", headers=headers)
    assert response.status_code == 204
    assert not path.exists()

    response = client.get("/api/v1/profile", headers=headers)

    assert response.json()["photos"] == [{"id": new_id, "position": 1}]


def test_pause_and_resume(client, profile_users, react):
    a, headers_a, _, path = profile_users[0]
    b, headers_b, _, _ = profile_users[1]

    response = client.put(
        "/api/v1/profile/status", headers=headers_a, json={"status": 2}
    )
    assert response.status_code == 200
    assert response.json() == {"status": 2, "next_step": "paused"}
    assert client.get("/api/v1/feed/next", headers=headers_a).status_code == 403

    assert react(headers_a, b, 1).status_code == 403
    assert react(headers_b, a, 1).status_code == 409

    # Запись о фото остаётся в БД, но сам файл временно недоступен.
    image_data = path.read_bytes()
    path.unlink()

    response = client.put(
        "/api/v1/profile/status", headers=headers_a, json={"status": 1}
    )
    assert response.status_code == 409

    path.write_bytes(image_data)

    response = client.put(
        "/api/v1/profile/status", headers=headers_a, json={"status": 1}
    )
    assert response.status_code == 200
    assert response.json() == {"status": 1, "next_step": "feed"}

    create_match(react, [(a, headers_a), (b, headers_b)])

    assert (
        client.put(
            "/api/v1/profile/status", headers=headers_a, json={"status": 2}
        ).status_code
        == 200
    )

    response = client.get(f"/api/v1/matches/{b}/contact", headers=headers_a)
    assert response.status_code == 200


def test_delete_account(client, profile_users, react):
    a, headers_a, _, path_a = profile_users[0]
    b, headers_b, _, path_b = profile_users[1]

    create_match(react, [(a, headers_a), (b, headers_b)])

    response = client.delete("/api/v1/profile", headers=headers_a)
    assert response.status_code == 204

    with get_connection() as conn:
        queries = [
            ("SELECT id FROM users WHERE id = %s", (a,)),
            ("SELECT user_id FROM music_profiles WHERE user_id = %s", (a,)),
            ("SELECT id FROM user_media WHERE user_id = %s", (a,)),
            (
                """
                SELECT sender_id FROM reactions
                WHERE sender_id = %s OR receiver_id = %s
                """,
                (a, a),
            ),
            (
                """
                SELECT user_a_id FROM matches
                WHERE user_a_id = %s OR user_b_id = %s
                """,
                (a, a),
            ),
        ]

        for query, params in queries:
            assert conn.execute(query, params).fetchone() is None
    assert not path_a.exists()

    assert path_b.exists()
    assert client.get("/api/v1/profile", headers=headers_b).status_code == 200

    response = client.post("/api/v1/auth", headers=headers_a)
    assert response.status_code == 200
    assert response.json()["status"] == 0
    assert response.json()["id"] != a
