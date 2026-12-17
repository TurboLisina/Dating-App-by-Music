from backend.database import get_connection


def test_registration_without_header(client):
    response = client.get("/api/v1/registration")
    assert response.status_code == 401


def test_registration_progress(client, create_user):
    user_id, headers = create_user(900000002)

    response = client.get("/api/v1/registration", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"status": 0, "next_step": "music"}

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO music_profiles
                (user_id, artist_counts)
            VALUES (%s, '{"113": 1}'::jsonb)
            """,
            (user_id,),
        )

    response = client.get("/api/v1/registration", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"status": 0, "next_step": "personal"}


def test_complete_registration_without_header(client):
    response = client.post("/api/v1/registration/complete")
    assert response.status_code == 401


def test_complete_registration(client, create_user, upload_photo):
    user_id, headers = create_user(900000016)

    response = client.post("/api/v1/registration/complete", headers=headers)
    assert response.status_code == 409

    response = client.put(
        "/api/v1/music/artists", headers=headers, json={"artist_ids": [113, 111]}
    )
    assert response.status_code == 200

    response = client.patch(
        "/api/v1/profile",
        headers=headers,
        json={
            "name": "Александр",
            "birth_date": "2000-05-15",
            "gender": 1,
            "city_id": 1,
        },
    )
    assert response.status_code == 200

    upload_photo(headers)

    # Для публикации пока не хватает фильтров.
    response = client.post("/api/v1/registration/complete", headers=headers)
    assert response.status_code == 409

    response = client.put(
        "/api/v1/filters",
        headers=headers,
        json={
            "preferred_gender": 2,
            "min_age": 18,
            "max_age": 30,
            "preferred_city_id": 1,
        },
    )
    assert response.status_code == 200

    response = client.get("/api/v1/registration", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"status": 0, "next_step": "preview"}

    response = client.post("/api/v1/registration/complete", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"status": 1, "next_step": "feed"}

    with get_connection() as conn:
        result = conn.execute(
            "SELECT status FROM users WHERE id = %s", (user_id,)
        ).fetchone()

    assert result[0] == 1

    response = client.get("/api/v1/registration", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"status": 1, "next_step": "feed"}

    response = client.post("/api/v1/registration/complete", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"status": 1, "next_step": "feed"}
