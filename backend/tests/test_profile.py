from datetime import date

from backend.database import get_connection

PROFILE = {
    "name": "Александр",
    "birth_date": "2000-05-15",
    "gender": 1,
    "city_id": 1,
    "description": "Люблю музыку",
}


def test_profile_without_header(client):
    response = client.patch("/api/v1/profile", json={})
    assert response.status_code == 401


def test_profile_update(client, create_user):
    user_id, headers = create_user(900000003)

    for invalid in (
        {"birth_date": date.today().isoformat()},
        {"city_id": 999999},
        {"name": "   "},
    ):
        response = client.patch(
            "/api/v1/profile", headers=headers, json={**PROFILE, **invalid}
        )
        assert response.status_code == 422, invalid

    with get_connection() as conn:
        result = conn.execute(
            "SELECT name FROM users WHERE id = %s", (user_id,)
        ).fetchone()

        assert result[0] is None

    response = client.patch("/api/v1/profile", headers=headers, json=PROFILE)
    assert response.status_code == 200

    with get_connection() as conn:
        result = conn.execute(
            """
            SELECT name, birth_date, gender,
                   city_id, description, status
            FROM users
            WHERE id = %s
            """,
            (user_id,),
        ).fetchone()

    assert result == ("Александр", date(2000, 5, 15), 1, 1, "Люблю музыку", 0)


def test_get_profile_without_header(client):
    response = client.get("/api/v1/profile")
    assert response.status_code == 401


def test_get_profile(client, create_user):
    user_id, headers = create_user(900000015)

    response = client.get("/api/v1/profile", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "id": user_id,
        "status": 0,
        "telegram_username": "test_pavel",
        "name": None,
        "birth_date": None,
        "age": None,
        "gender": None,
        "city_id": None,
        "city_name": None,
        "description": "",
        "favorite_tracks": [],
        "photos": [],
    }

    response = client.patch("/api/v1/profile", headers=headers, json=PROFILE)
    assert response.status_code == 200

    with get_connection() as conn:
        photos = []

        # Порядок вставки намеренно отличается от порядка показа.
        for position in (2, 1):
            photo_id = conn.execute(
                """
                INSERT INTO user_media
                    (user_id, storage_key, position)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (user_id, f"test/{user_id}/{position}.webp", position),
            ).fetchone()[0]

            photos.append({"id": photo_id, "position": position})

    response = client.get("/api/v1/profile", headers=headers)
    assert response.status_code == 200

    result = response.json()

    for key, value in PROFILE.items():
        assert result[key] == value

    birth = date.fromisoformat(PROFILE["birth_date"])
    today = date.today()

    age = (
        today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
    )

    assert result["age"] == age
    assert result["city_name"] == "Пермь"
    assert result["status"] == 0
    assert result["photos"] == photos[::-1]

    with get_connection() as conn:
        conn.execute("UPDATE users SET status = 3 WHERE id = %s", (user_id,))

    response = client.get("/api/v1/profile", headers=headers)
    assert response.status_code == 403
