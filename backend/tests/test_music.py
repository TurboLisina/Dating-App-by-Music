import os
import time

import pytest
from fastapi.testclient import TestClient

from backend.database import get_connection
from backend.main import app
from backend.tests.test_auth import TEST_TOKEN, create_init_data

client = TestClient(app)

requires_db = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)


# Подготовка и очистка тестовых данных
@pytest.fixture
def create_user(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")

    with get_connection() as conn:
        assert conn.execute("SELECT current_database()").fetchone()[0] == "dam_test"

    created_ids = []

    def create(telegram_id):
        # Не перезаписываем пользователей, существовавших до теста.
        with get_connection() as conn:
            assert conn.execute(
                "SELECT id FROM users WHERE telegram_id = %s",
                (telegram_id,)
            ).fetchone() is None

        data = create_init_data(int(time.time()), telegram_id)
        headers = {"Authorization": f"tma {data}"}

        created_ids.append(telegram_id)
        response = client.post("/api/v1/auth", headers=headers)
        assert response.status_code == 200

        return response.json()["id"], headers

    try:
        yield create
    finally:
        # Очистка выполняется и при падении теста; связанные записи удаляются каскадно.
        if created_ids:
            with get_connection() as conn:
                for telegram_id in created_ids:
                    conn.execute(
                        "DELETE FROM users WHERE telegram_id = %s",
                        (telegram_id,)
                    )


def get_saved_profile(user_id):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT artist_counts, total_tracks, revision
            FROM music_profiles
            WHERE user_id = %s
            """,
            (user_id,)
        ).fetchone()


def count_dislikes(user_id):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT COUNT(*) FROM reactions
            WHERE reaction_type = 2
                AND (sender_id = %s OR receiver_id = %s)
            """,
            (user_id, user_id)
        ).fetchone()[0]


# Проверки авторизации (не требуют PostgreSQL)


def test_artist_search_without_header():
    response = client.get(
        "/api/v1/music/artists",
        params={"q": "Radiohead"}
    )

    assert response.status_code == 401


def test_save_artists_without_header():
    response = client.put(
        "/api/v1/music/artists",
        json={"artist_ids": [113, 111]}
    )

    assert response.status_code == 401


def test_music_profile_without_header():
    response = client.get("/api/v1/music/profile")

    assert response.status_code == 401


def test_music_import_without_header():
    response = client.post(
        "/api/v1/music/import",
        files={"file": ("music.txt", b"Radiohead - Nude", "text/plain")}
    )

    assert response.status_code == 401


# Интеграционные тесты (PostgreSQL и реальный SQLite-каталог)


@requires_db
def test_artist_search(create_user):
    _, headers = create_user(900000008)

    # Поиск существующего исполнителя
    response = client.get(
        "/api/v1/music/artists",
        headers=headers,
        params={"q": "Radiohead"}
    )

    assert response.status_code == 200
    assert {"id": 113, "name": "Radiohead"} in response.json()
    assert len(response.json()) <= 20

    # Поиск без учёта регистра и лишних пробелов
    response = client.get(
        "/api/v1/music/artists",
        headers=headers,
        params={"q": "  RADIOHEAD  "}
    )

    assert response.status_code == 200
    assert {"id": 113, "name": "Radiohead"} in response.json()

    # Поиск по несуществующему имени
    response = client.get(
        "/api/v1/music/artists",
        headers=headers,
        params={"q": "zzzz_nonexistent_artist_12345"}
    )

    assert response.status_code == 200
    assert response.json() == []

    # Проверяем отклонение пустого запроса
    response = client.get(
        "/api/v1/music/artists",
        headers=headers,
        params={"q": "   "}
    )

    assert response.status_code == 422


@requires_db
def test_save_artists(create_user):
    user_id, headers = create_user(900000009)
    other_user_id, _ = create_user(900000010)

    # Проверяем некорректные списки исполнителей
    for artists in ([], [113, 113], [999999999], [True]):
        response = client.put(
            "/api/v1/music/artists",
            headers=headers,
            json={"artist_ids": artists}
        )

        assert response.status_code == 422

    # Сохраняем первый музыкальный профиль
    response = client.put(
        "/api/v1/music/artists",
        headers=headers,
        json={"artist_ids": [113, 111]}
    )

    assert response.status_code == 200
    assert response.json() == {
        "artist_counts": {"113": 1, "111": 1},
        "total_tracks": None,
        "revision": 1
    }

    # Создаём встречные дизлайки
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO reactions
                (sender_id, receiver_id, reaction_type)
            VALUES (%s, %s, 2), (%s, %s, 2)
            """,
            (user_id, other_user_id, other_user_id, user_id)
        )

    # Смена порядка артистов не изменяет профиль
    response = client.put(
        "/api/v1/music/artists",
        headers=headers,
        json={"artist_ids": [111, 113]}
    )

    assert response.status_code == 200
    assert response.json()["revision"] == 1

    assert count_dislikes(user_id) == 2

    # Заменяем музыкальный профиль
    response = client.put(
        "/api/v1/music/artists",
        headers=headers,
        json={"artist_ids": [1430]}
    )

    assert response.status_code == 200
    assert response.json()["revision"] == 2

    # Проверяем итоговый профиль и сброс дизлайков
    assert get_saved_profile(user_id) == ({"1430": 1}, None, 2)
    assert count_dislikes(user_id) == 0


@requires_db
def test_get_music_profile(create_user):
    _, headers = create_user(900000011)

    # Проверяем отсутствие музыкального профиля
    response = client.get(
        "/api/v1/music/profile",
        headers=headers
    )

    assert response.status_code == 200
    assert response.json() is None

    # Сохраняем выбранных исполнителей
    response = client.put(
        "/api/v1/music/artists",
        headers=headers,
        json={"artist_ids": [113, 111]}
    )

    assert response.status_code == 200

    # Получаем сохранённый музыкальный профиль
    response = client.get(
        "/api/v1/music/profile",
        headers=headers
    )

    assert response.status_code == 200

    profile = response.json()

    assert profile["artist_counts"] == {"113": 1, "111": 1}
    assert profile["total_tracks"] is None
    assert profile["revision"] == 1

    # Проверяем имена исполнителей из SQLite
    artists = {
        artist["id"]: artist["name"]
        for artist in profile["artists"]
    }

    assert artists == {
        113: "Radiohead",
        111: "Muse"
    }

    # Проверяем переход к следующему этапу регистрации
    response = client.get(
        "/api/v1/registration",
        headers=headers
    )

    assert response.status_code == 200
    assert response.json()["next_step"] == "personal"


@requires_db
def test_music_import(create_user):
    user_id, headers = create_user(900000012)

    # Формируем тестовую музыкальную библиотеку
    library = (
        "Radiohead - Nude\n"
        "Radiohead - Creep\n"
        "Muse - Hysteria\n"
        "Muse - Hysteria\n"
        "zzzz_nonexistent_artist_12345 - Song\n"
        "Invalid line\n"
    ).encode("utf-8")

    files = {
        "file": ("music.txt", library, "text/plain")
    }

    # Предпросмотр импорта без сохранения
    response = client.post(
        "/api/v1/music/import",
        headers=headers,
        files=files
    )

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

    # Подтверждаем импорт
    response = client.post(
        "/api/v1/music/import",
        headers=headers,
        files=files,
        data={"confirm": "true"}
    )

    assert response.status_code == 200
    assert response.json()["saved"] is True
    assert response.json()["revision"] == 1

    # Проверяем ошибочный импорт
    response = client.post(
        "/api/v1/music/import",
        headers=headers,
        files={"file": ("bad.txt", b"Invalid line", "text/plain")},
        data={"confirm": "true"}
    )

    assert response.status_code == 422

    # Ошибочный импорт не должен уничтожить старый профиль
    assert get_saved_profile(user_id) == ({"113": 2, "111": 1}, 4, 1)

    # Повторный импорт не увеличивает ревизию
    response = client.post(
        "/api/v1/music/import",
        headers=headers,
        files=files,
        data={"confirm": "true"}
    )

    assert response.status_code == 200
    assert response.json()["revision"] == 1
