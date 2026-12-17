import hashlib
import hmac
import json
import time
from contextlib import contextmanager
from urllib.parse import urlencode

from PIL import Image

from backend.database import get_connection

TEST_TOKEN = "test_token"


def create_init_data(auth_date, telegram_id=1001):
    # Подписываем данные независимо от кода, который проверяет подпись.
    data = {
        "auth_date": str(auth_date),
        "user": json.dumps({"id": telegram_id, "username": "test_pavel"}),
    }
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    secret = hmac.new(b"WebAppData", TEST_TOKEN.encode(), hashlib.sha256).digest()
    data["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(data)


def auth_headers(telegram_id):
    data = create_init_data(int(time.time()), telegram_id)
    return {"Authorization": f"tma {data}"}


def login(client, headers):
    response = client.post("/api/v1/auth", headers=headers)
    assert response.status_code == 200
    return response.json()["id"]


@contextmanager
def isolated_pair(city_id, telegram_ids):
    # Проверяем оба ID до записи, чтобы при очистке не удалить чужие данные.
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE telegram_id IN (%s, %s)", telegram_ids
        ).fetchone()
        assert existing is None
        conn.execute(
            "INSERT INTO cities (id, name) VALUES (%s, %s)", (city_id, "Тестовый город")
        )

    try:
        yield
    finally:
        with get_connection() as conn:
            conn.execute(
                "DELETE FROM users WHERE telegram_id IN (%s, %s)", telegram_ids
            )
            conn.execute("DELETE FROM cities WHERE id = %s", (city_id,))


def insert_profile(
    conn,
    telegram_id,
    city_id,
    *,
    username="test_feed",
    gender=2,
    preferred_gender=1,
    preferred_city_id=None,
    min_age=18,
    max_age=35,
    status=1,
):
    if preferred_city_id is None:
        preferred_city_id = city_id
    user_id = conn.execute(
        """
        INSERT INTO users (
            telegram_id, telegram_username, name, birth_date, gender, city_id,
            preferred_gender, min_age, max_age, preferred_city_id, status
        )
        VALUES (%s, %s, 'Тест', '2000-05-15', %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            telegram_id,
            username,
            gender,
            city_id,
            preferred_gender,
            min_age,
            max_age,
            preferred_city_id,
            status,
        ),
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO music_profiles (user_id, artist_counts)
           VALUES (%s, '{"113": 1}'::jsonb)""",
        (user_id,),
    )
    conn.execute(
        """INSERT INTO user_media (user_id, storage_key, position)
           VALUES (%s, %s, 1)""",
        (user_id, f"test/{user_id}.webp"),
    )
    return user_id


def write_profile_photo(conn, user_id, tmp_path):
    media_id, storage_key = conn.execute(
        "SELECT id, storage_key FROM user_media WHERE user_id = %s", (user_id,)
    ).fetchone()
    path = tmp_path / storage_key
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (200, 200), "blue").save(path, format="WEBP")
    return media_id, path


def create_match(react, users):
    (a, headers_a), (b, headers_b) = users
    first = react(headers_a, b, 1)
    assert first.status_code == 200
    assert first.json() == {"matched": False}
    second = react(headers_b, a, 1)
    assert second.status_code == 200
    assert second.json() == {"matched": True}
