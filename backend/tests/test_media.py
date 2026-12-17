import os
import time
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.database import get_connection
from backend.main import app
from backend.tests.test_auth import TEST_TOKEN, create_init_data

client = TestClient(app)

requires_db = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)


# Подготовка тестовых данных и очистка после каждого теста

@pytest.fixture
def create_user(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")
    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path))

    created_ids = []

    with get_connection() as conn:
        assert conn.execute("SELECT current_database()").fetchone()[0] == "dam_test"

    def create(telegram_id):
        # Не перезаписываем существующих пользователей даже в тестовой БД.
        with get_connection() as conn:
            assert conn.execute(
                "SELECT id FROM users WHERE telegram_id = %s",
                (telegram_id,)
            ).fetchone() is None

        created_ids.append(telegram_id)
        data = create_init_data(int(time.time()), telegram_id)
        headers = {"Authorization": f"tma {data}"}

        response = client.post("/api/v1/auth", headers=headers)
        assert response.status_code == 200
        return response.json()["id"], headers

    try:
        yield create
    finally:
        # CASCADE удаляет записи фотографий; файлы изолированы в tmp_path.
        with get_connection() as conn:
            for telegram_id in created_ids:
                conn.execute(
                    "DELETE FROM users WHERE telegram_id = %s",
                    (telegram_id,)
                )


@pytest.fixture
def photo():
    """Создаёт JPEG в памяти, без реальных пользовательских фотографий."""
    buffer = BytesIO()
    Image.new("RGB", (200, 200), "blue").save(buffer, format="JPEG")
    return buffer.getvalue()


def upload_photo(headers, photo):
    response = client.post(
        "/api/v1/media",
        headers=headers,
        files={"file": ("photo.jpg", photo, "image/jpeg")}
    )
    assert response.status_code == 201
    return response.json()


# Проверки авторизации: не должны обращаться к PostgreSQL.


def test_media_without_header():
    response = client.post(
        "/api/v1/media",
        files={"file": ("photo.jpg", b"test", "image/jpeg")}
    )
    assert response.status_code == 401


def test_get_media_without_header():
    response = client.get("/api/v1/media/1")
    assert response.status_code == 401


def test_delete_media_without_header():
    response = client.delete("/api/v1/media/1")
    assert response.status_code == 401


def test_media_order_without_header():
    response = client.put(
        "/api/v1/media/order", json={"media_ids": [1, 2]}
    )
    assert response.status_code == 401


# Интеграционные тесты: API, PostgreSQL и файловое хранилище.


@requires_db
def test_media_upload(create_user, photo, tmp_path):
    user_id, headers = create_user(900000004)

    # Повреждённый файл должен быть отклонён до сохранения.
    response = client.post(
        "/api/v1/media",
        headers=headers,
        files={"file": ("bad.jpg", b"invalid", "image/jpeg")}
    )
    assert response.status_code == 415

    for position in range(1, 7):
        result = upload_photo(headers, photo)
        assert result["position"] == position

    # Седьмая фотография превышает лимит анкеты.
    response = client.post(
        "/api/v1/media",
        headers=headers,
        files={"file": ("photo.jpg", photo, "image/jpeg")}
    )
    assert response.status_code == 409

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT storage_key, position FROM user_media
            WHERE user_id = %s ORDER BY position
            """,
            (user_id,)
        ).fetchall()

    assert len(rows) == 6
    assert [row[1] for row in rows] == list(range(1, 7))

    # Проверяем реальный формат файлов, а не только их расширение.
    for storage_key, _ in rows:
        path = tmp_path / storage_key
        assert path.exists()
        with Image.open(path) as image:
            assert image.format == "WEBP"


@requires_db
def test_media_get_and_delete(create_user, photo, tmp_path):
    user_id, headers = create_user(900000005)
    _, other_headers = create_user(900000006)
    media_ids = [upload_photo(headers, photo)["id"] for _ in range(3)]
    media_id = media_ids[1]

    with get_connection() as conn:
        storage_key = conn.execute(
            "SELECT storage_key FROM user_media WHERE id = %s",
            (media_id,)
        ).fetchone()[0]

    path = tmp_path / storage_key
    assert path.exists()
    url = f"/api/v1/media/{media_id}"

    # Владелец получает именно сохранённый файл.
    response = client.get(url, headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert response.content == path.read_bytes()

    # Посторонний пользователь не может просмотреть или удалить фото.
    assert client.get(url, headers=other_headers).status_code == 404
    assert client.delete(url, headers=other_headers).status_code == 404

    response = client.delete(url, headers=headers)
    assert response.status_code == 204
    assert not path.exists()

    # После удаления второй фотографии третья занимает её позицию.
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, position FROM user_media
            WHERE user_id = %s ORDER BY position
            """,
            (user_id,)
        ).fetchall()

    assert rows == [(media_ids[0], 1), (media_ids[2], 2)]
    assert client.get(url, headers=headers).status_code == 404


@requires_db
def test_media_order(create_user, photo, tmp_path):
    user_id, headers = create_user(900000007)
    media_ids = [upload_photo(headers, photo)["id"] for _ in range(3)]

    # В запросе должны присутствовать все ID, каждый ровно один раз.
    response = client.put(
        "/api/v1/media/order",
        headers=headers,
        json={"media_ids": [media_ids[0]] * 3}
    )
    assert response.status_code == 422

    new_order = media_ids[::-1]
    response = client.put(
        "/api/v1/media/order",
        headers=headers,
        json={"media_ids": new_order}
    )
    assert response.status_code == 204

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, position, storage_key FROM user_media
            WHERE user_id = %s ORDER BY position
            """,
            (user_id,)
        ).fetchall()

    # Перестановка меняет позиции, не удаляя ID и файлы фотографий.
    assert [row[0] for row in rows] == new_order
    assert [row[1] for row in rows] == [1, 2, 3]
    for _, _, storage_key in rows:
        assert (tmp_path / storage_key).exists()
