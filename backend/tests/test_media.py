from PIL import Image

from backend.database import get_connection


def test_media_without_header(client):
    response = client.post(
        "/api/v1/media", files={"file": ("photo.jpg", b"test", "image/jpeg")}
    )
    assert response.status_code == 401


def test_get_media_without_header(client):
    response = client.get("/api/v1/media/1")
    assert response.status_code == 401


def test_delete_media_without_header(client):
    response = client.delete("/api/v1/media/1")
    assert response.status_code == 401


def test_media_order_without_header(client):
    response = client.put("/api/v1/media/order", json={"media_ids": [1, 2]})
    assert response.status_code == 401


def test_media_upload(client, create_user, photo, tmp_path, upload_photo):
    user_id, headers = create_user(900000004)

    response = client.post(
        "/api/v1/media",
        headers=headers,
        files={"file": ("bad.jpg", b"invalid", "image/jpeg")},
    )
    assert response.status_code == 415

    for position in range(1, 7):
        result = upload_photo(headers)
        assert result["position"] == position

    response = client.post(
        "/api/v1/media",
        headers=headers,
        files={"file": ("photo.jpg", photo, "image/jpeg")},
    )
    assert response.status_code == 409

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT storage_key, position FROM user_media
            WHERE user_id = %s ORDER BY position
            """,
            (user_id,),
        ).fetchall()

    assert len(rows) == 6
    assert [row[1] for row in rows] == list(range(1, 7))

    for storage_key, _ in rows:
        path = tmp_path / storage_key
        assert path.exists()
        with Image.open(path) as image:
            assert image.format == "WEBP"


def test_media_get_and_delete(client, create_user, tmp_path, upload_photo):
    user_id, headers = create_user(900000005)
    _, other_headers = create_user(900000006)
    media_ids = [upload_photo(headers)["id"] for _ in range(3)]
    media_id = media_ids[1]

    with get_connection() as conn:
        storage_key = conn.execute(
            "SELECT storage_key FROM user_media WHERE id = %s", (media_id,)
        ).fetchone()[0]

    path = tmp_path / storage_key
    assert path.exists()
    url = f"/api/v1/media/{media_id}"

    response = client.get(url, headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert response.content == path.read_bytes()
    assert client.get(url, headers=other_headers).status_code == 404
    assert client.delete(url, headers=other_headers).status_code == 404

    response = client.delete(url, headers=headers)
    assert response.status_code == 204
    assert not path.exists()

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, position FROM user_media
            WHERE user_id = %s ORDER BY position
            """,
            (user_id,),
        ).fetchall()

    assert rows == [(media_ids[0], 1), (media_ids[2], 2)]
    assert client.get(url, headers=headers).status_code == 404


def test_media_order(client, create_user, tmp_path, upload_photo):
    user_id, headers = create_user(900000007)
    media_ids = [upload_photo(headers)["id"] for _ in range(3)]

    response = client.put(
        "/api/v1/media/order", headers=headers, json={"media_ids": [media_ids[0]] * 3}
    )
    assert response.status_code == 422

    new_order = media_ids[::-1]
    response = client.put(
        "/api/v1/media/order", headers=headers, json={"media_ids": new_order}
    )
    assert response.status_code == 204

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, position, storage_key FROM user_media
            WHERE user_id = %s ORDER BY position
            """,
            (user_id,),
        ).fetchall()

    assert [row[0] for row in rows] == new_order
    assert [row[1] for row in rows] == [1, 2, 3]
    for _, _, storage_key in rows:
        assert (tmp_path / storage_key).exists()
