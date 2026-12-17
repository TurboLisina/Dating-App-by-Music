from backend.database import get_connection


def get_saved_profile(user_id):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT artist_counts, total_tracks, revision
            FROM music_profiles
            WHERE user_id = %s
            """,
            (user_id,),
        ).fetchone()


def count_dislikes(user_id):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT COUNT(*) FROM reactions
            WHERE reaction_type = 2
                AND (sender_id = %s OR receiver_id = %s)
            """,
            (user_id, user_id),
        ).fetchone()[0]


def test_artist_search_without_header(client):
    response = client.get("/api/v1/music/artists", params={"q": "Radiohead"})
    assert response.status_code == 401


def test_save_artists_without_header(client):
    response = client.put("/api/v1/music/artists", json={"artist_ids": [113, 111]})
    assert response.status_code == 401


def test_music_profile_without_header(client):
    response = client.get("/api/v1/music/profile")
    assert response.status_code == 401


def test_music_import_without_header(client):
    response = client.post(
        "/api/v1/music/import",
        files={"file": ("music.txt", b"Radiohead - Nude", "text/plain")},
    )
    assert response.status_code == 401


def test_artist_search(client, create_user):
    _, headers = create_user(900000008)

    for query in ("Radiohead", "  RADIOHEAD  "):
        response = client.get(
            "/api/v1/music/artists", headers=headers, params={"q": query}
        )
        assert response.status_code == 200
        assert {"id": 113, "name": "Radiohead"} in response.json()
        assert len(response.json()) <= 20

    response = client.get(
        "/api/v1/music/artists",
        headers=headers,
        params={"q": "zzzz_nonexistent_artist_12345"},
    )
    assert response.status_code == 200
    assert response.json() == []

    response = client.get("/api/v1/music/artists", headers=headers, params={"q": "   "})
    assert response.status_code == 422


def test_save_artists(client, create_user):
    user_id, headers = create_user(900000009)
    other_user_id, _ = create_user(900000010)

    for artists in ([], [113, 113], [999999999], [True]):
        response = client.put(
            "/api/v1/music/artists", headers=headers, json={"artist_ids": artists}
        )
        assert response.status_code == 422, artists

    response = client.put(
        "/api/v1/music/artists", headers=headers, json={"artist_ids": [113, 111]}
    )
    assert response.status_code == 200
    assert response.json() == {
        "artist_counts": {"113": 1, "111": 1},
        "total_tracks": None,
        "revision": 1,
    }

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO reactions
                (sender_id, receiver_id, reaction_type)
            VALUES (%s, %s, 2), (%s, %s, 2)
            """,
            (user_id, other_user_id, other_user_id, user_id),
        )

    response = client.put(
        "/api/v1/music/artists", headers=headers, json={"artist_ids": [111, 113]}
    )
    assert response.status_code == 200
    assert response.json()["revision"] == 1
    # Перестановка артистов не сбрасывает дизлайки.
    assert count_dislikes(user_id) == 2

    response = client.put(
        "/api/v1/music/artists", headers=headers, json={"artist_ids": [1430]}
    )
    assert response.status_code == 200
    assert response.json()["revision"] == 2
    assert get_saved_profile(user_id) == ({"1430": 1}, None, 2)
    assert count_dislikes(user_id) == 0


def test_get_music_profile(client, create_user):
    _, headers = create_user(900000011)

    response = client.get("/api/v1/music/profile", headers=headers)
    assert response.status_code == 200
    assert response.json() is None

    response = client.put(
        "/api/v1/music/artists", headers=headers, json={"artist_ids": [113, 111]}
    )
    assert response.status_code == 200

    response = client.get("/api/v1/music/profile", headers=headers)
    assert response.status_code == 200

    profile = response.json()

    assert profile["artist_counts"] == {"113": 1, "111": 1}
    assert profile["total_tracks"] is None
    assert profile["revision"] == 1

    artists = {artist["id"]: artist["name"] for artist in profile["artists"]}

    assert artists == {113: "Radiohead", 111: "Muse"}

    response = client.get("/api/v1/registration", headers=headers)
    assert response.status_code == 200
    assert response.json()["next_step"] == "personal"


def test_music_import(client, create_user):
    user_id, headers = create_user(900000012)

    library = (
        b"Radiohead - Nude\n"
        b"Radiohead - Creep\n"
        b"Muse - Hysteria\n"
        b"Muse - Hysteria\n"
        b"zzzz_nonexistent_artist_12345 - Song\n"
        b"Invalid line\n"
    )

    files = {"file": ("music.txt", library, "text/plain")}

    response = client.post("/api/v1/music/import", headers=headers, files=files)
    assert response.status_code == 200

    result = response.json()

    assert result["artist_counts"] == {"113": 2, "111": 1}
    assert result["total_tracks"] == 4
    assert result["known_tracks"] == 3
    assert result["unknown_tracks"] == 1
    assert result["duplicate_tracks"] == 1
    assert result["invalid_lines"] == 1
    assert result["ambiguous_lines"] == 0
    assert result["saved"] is False
    assert get_saved_profile(user_id) is None

    response = client.post(
        "/api/v1/music/import", headers=headers, files=files, data={"confirm": "true"}
    )
    assert response.status_code == 200
    assert response.json()["saved"] is True
    assert response.json()["revision"] == 1

    response = client.post(
        "/api/v1/music/import",
        headers=headers,
        files={"file": ("bad.txt", b"Invalid line", "text/plain")},
        data={"confirm": "true"},
    )
    assert response.status_code == 422
    assert get_saved_profile(user_id) == ({"113": 2, "111": 1}, 4, 1)

    response = client.post(
        "/api/v1/music/import", headers=headers, files=files, data={"confirm": "true"}
    )
    assert response.status_code == 200
    assert response.json()["revision"] == 1
