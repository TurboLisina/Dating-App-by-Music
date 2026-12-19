import pytest

from backend.database import get_connection
from backend.tests.helpers import create_match, write_profile_photo


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/matches"),
        ("GET", "/matches/1"),
        ("GET", "/matches/1/contact"),
        ("DELETE", "/matches/1"),
    ],
)
def test_matches_without_header(client, method, path):
    response = client.request(method, f"/api/v1{path}")
    assert response.status_code == 401


def test_matches_list_and_profile(client, reaction_users, react):
    (_, headers_a), (b, _) = reaction_users

    response = client.get("/api/v1/matches", headers=headers_a)
    assert response.status_code == 200
    assert response.json() == []

    create_match(react, reaction_users)

    response = client.get("/api/v1/matches", headers=headers_a)
    assert response.status_code == 200

    matches = response.json()

    assert len(matches) == 1
    assert matches[0]["id"] == b
    assert matches[0]["compatibility"] == pytest.approx(100)
    assert matches[0]["photo"] is not None

    response = client.get(f"/api/v1/matches/{b}", headers=headers_a)
    assert response.status_code == 200

    profile = response.json()

    assert profile["id"] == b
    assert profile["compatibility"] == pytest.approx(100)
    assert len(profile["photos"]) == 1
    # В публичную карточку не должны попадать приватные поля.
    assert set(profile) == {
        "id",
        "name",
        "age",
        "city_id",
        "city_name",
        "description",
        "favorite_tracks",
        "photos",
        "compatibility",
    }


def test_match_contact_and_photo(client, reaction_users, tmp_path, react):
    (a, headers_a), (b, _) = reaction_users

    contact_url = f"/api/v1/matches/{b}/contact"

    assert client.get(contact_url, headers=headers_a).status_code == 404

    create_match(react, reaction_users)

    with get_connection() as conn:
        media_id, _ = write_profile_photo(conn, b, tmp_path)
        conn.execute("UPDATE users SET status = 2 WHERE id IN (%s, %s)", (a, b))

    response = client.get(contact_url, headers=headers_a)
    assert response.status_code == 200
    assert response.json() == {"telegram_username": "test_user"}

    photo_url = f"/api/v1/media/{media_id}"

    assert client.get(photo_url, headers=headers_a).status_code == 200

    with get_connection() as conn:
        conn.execute("UPDATE users SET status = 3 WHERE id = %s", (b,))

    assert client.get(contact_url, headers=headers_a).status_code == 404
    assert client.get(photo_url, headers=headers_a).status_code == 404

    assert client.get(f"/api/v1/matches/{b}", headers=headers_a).status_code == 404


def test_delete_match(client, reaction_users, react):
    (a, headers_a), (b, headers_b) = reaction_users

    create_match(react, reaction_users)

    response = client.delete(f"/api/v1/matches/{b}", headers=headers_a)
    assert response.status_code == 204

    with get_connection() as conn:
        matches = conn.execute(
            """
            SELECT COUNT(*) FROM matches
            WHERE user_a_id = %s AND user_b_id = %s
            """,
            (min(a, b), max(a, b)),
        ).fetchone()[0]

        reactions = conn.execute(
            """
            SELECT COUNT(*) FROM reactions
            WHERE sender_id IN (%s, %s)
                AND receiver_id IN (%s, %s)
            """,
            (a, b, a, b),
        ).fetchone()[0]

    assert matches == 0
    assert reactions == 0
    assert (
        client.get(f"/api/v1/matches/{b}/contact", headers=headers_a).status_code == 404
    )

    for headers in (headers_a, headers_b):
        response = client.get("/api/v1/matches", headers=headers)
        assert response.status_code == 200
        assert response.json() == []

    create_match(react, reaction_users)


def test_match_distance_uses_profile_city(client, reaction_users, react):
    (a, headers), (b, _) = reaction_users
    create_match(react, reaction_users)
    with get_connection() as conn:
        conn.execute("UPDATE users SET city_id=11 WHERE id=%s", (a,))
        conn.execute("UPDATE users SET city_id=1 WHERE id=%s", (b,))
    card = client.get(f"/api/v1/matches/{b}", headers=headers).json()
    assert card["city_name"] == "Пермь"
    assert card["distance_km"] == 30
