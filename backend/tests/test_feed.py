import os

import pytest

from backend.database import get_connection
from backend.routers.feed import get_feed_candidates

from unittest.mock import Mock

from backend.routers.feed import select_feed_candidate

from fastapi.testclient import TestClient

from backend.main import app

import time
from datetime import date
from io import BytesIO

from PIL import Image

from backend.tests.test_auth import TEST_TOKEN, create_init_data

@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)
def test_feed_candidates(monkeypatch):
    monkeypatch.setenv("DB_NAME", "dam_test")

    with get_connection() as conn:
        assert conn.execute(
            "SELECT current_database()"
        ).fetchone()[0] == "dam_test"

        try:
            # Создаём изолированные тестовые города
            conn.execute(
                """
                INSERT INTO cities (id, name)
                VALUES (2000000011, 'Тестовый город 1'),
                       (2000000012, 'Тестовый город 2')
                """
            )

            city = 2000000011
            other_city = 2000000012
            telegram_id = 900000017

            # Функция создания тестовых анкет
            def create_user(
                gender=2,
                preferred_gender=1,
                city_id=city,
                preferred_city_id=city,
                min_age=18,
                max_age=35,
                status=1
            ):
                nonlocal telegram_id
                telegram_id += 1

                user_id = conn.execute(
                    """
                    INSERT INTO users (
                        telegram_id, telegram_username,
                        name, birth_date, gender, city_id,
                        preferred_gender, min_age, max_age,
                        preferred_city_id, status
                    )
                    VALUES (
                        %s, 'test_feed', 'Тест',
                        '2000-05-15', %s, %s,
                        %s, %s, %s, %s, %s
                    )
                    RETURNING id
                    """,
                    (
                        telegram_id, gender, city_id,
                        preferred_gender, min_age, max_age,
                        preferred_city_id, status
                    )
                ).fetchone()[0]

                conn.execute(
                    """
                    INSERT INTO music_profiles
                        (user_id, artist_counts)
                    VALUES (%s, '{"113": 1}'::jsonb)
                    """,
                    (user_id,)
                )

                conn.execute(
                    """
                    INSERT INTO user_media
                        (user_id, storage_key, position)
                    VALUES (%s, %s, 1)
                    """,
                    (user_id, f"test/{user_id}.webp")
                )

                return user_id

            # Создаём основного пользователя
            me = create_user(
                gender=1,
                preferred_gender=2
            )

            # Допустимые кандидаты
            normal = create_user()
            postponed = create_user()
            incoming = create_user(city_id=other_city)

            # Недопустимые кандидаты
            create_user(gender=1)
            create_user(preferred_gender=2)
            create_user(min_age=60, max_age=80)
            create_user(city_id=other_city)
            create_user(preferred_city_id=other_city)
            create_user(status=2)
            create_user(status=3)

            disliked = create_user()
            liked = create_user()
            rejected = create_user()
            matched = create_user()

            # Добавляем реакции
            with conn.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO reactions
                        (sender_id, receiver_id, reaction_type)
                    VALUES (%s, %s, %s)
                    """,
                    [
                        (me, postponed, 3),
                        (incoming, me, 1),
                        (me, disliked, 2),
                        (me, liked, 1),
                        (rejected, me, 2)
                    ]
                )

            # Добавляем существующий мэтч
            conn.execute(
                """
                INSERT INTO matches (user_a_id, user_b_id)
                VALUES (%s, %s)
                """,
                (min(me, matched), max(me, matched))
            )

            # Проверяем кандидатов и порядок выдачи
            candidates = get_feed_candidates(conn, me)

            assert [row["id"] for row in candidates] == [
                incoming,
                normal,
                postponed
            ]

            assert [row["priority"] for row in candidates] == [
                1, 2, 3
            ]

        finally:
            # Откатываем все тестовые изменения
            conn.rollback()

def make_candidate(user_id, priority=2):
    return {
        "id": user_id,
        "priority": priority,
        "artist_counts": {str(user_id): 1},
        "total_tracks": None
    }


def make_engine(scores):
    engine = Mock()
    engine.catalog_id = "test"

    engine.profile_from_ids.side_effect = (
        lambda counts, **kwargs: counts
    )

    engine.score.side_effect = (
        lambda own, candidate: scores[next(iter(candidate))]
    )

    return engine


def test_feed_music_ranking():
    engine = make_engine({
        2: 80.1,
        3: 95.2,
        4: 95.2,
        5: 95.1
    })

    candidates = [
        make_candidate(2),
        make_candidate(3),
        make_candidate(4),
        make_candidate(5)
    ]

    candidate, score = select_feed_candidate(
        engine, make_candidate(1), candidates
    )

    assert candidate["id"] == 3
    assert score == 95.2


def test_feed_priority():
    engine = make_engine({
        2: 30,
        3: 95,
        4: 98
    })

    candidates = [
        make_candidate(2, 1),
        make_candidate(3, 2),
        make_candidate(4, 3)
    ]

    own_music = make_candidate(1)

    # Входящий лайк важнее совместимости
    candidate, score = select_feed_candidate(
        engine, own_music, candidates
    )

    assert candidate["id"] == 2
    assert score == 30

    # Обычная анкета важнее отложенной
    candidate, score = select_feed_candidate(
        engine, own_music, candidates[1:]
    )

    assert candidate["id"] == 3

    # Обычные анкеты закончились
    candidate, score = select_feed_candidate(
        engine, own_music, candidates[2:]
    )

    assert candidate["id"] == 4


def test_empty_feed():
    engine = make_engine({})

    assert select_feed_candidate(
        engine, make_candidate(1), []
    ) is None

    engine.score.assert_not_called()


def test_invalid_compatibility():
    engine = make_engine({2: None})

    with pytest.raises(ValueError):
        select_feed_candidate(
            engine,
            make_candidate(1),
            [make_candidate(2)]
        )
def test_feed_without_header():
    client = TestClient(app)

    response = client.get("/api/v1/feed/next")

    assert response.status_code == 401

@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)
def test_feed_endpoint(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")
    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path))

    client = TestClient(app)

    city_id = 2000000013
    telegram_ids = (900000040, 900000041)

    with get_connection() as conn:
        assert conn.execute(
            "SELECT current_database()"
        ).fetchone()[0] == "dam_test"

        assert conn.execute(
            "SELECT id FROM users WHERE telegram_id IN (%s, %s)",
            telegram_ids
        ).fetchone() is None

        conn.execute(
            "INSERT INTO cities (id, name) VALUES (%s, %s)",
            (city_id, "Тестовый город")
        )

    try:
        # Создаём пользователя через API
        def create_user(telegram_id, name, gender, preferred_gender):
            data = create_init_data(int(time.time()), telegram_id)
            headers = {"Authorization": f"tma {data}"}

            response = client.post(
                "/api/v1/auth", headers=headers
            )
            assert response.status_code == 200
            user_id = response.json()["id"]

            response = client.put(
                "/api/v1/music/artists",
                headers=headers,
                json={"artist_ids": [113]}
            )
            assert response.status_code == 200

            response = client.patch(
                "/api/v1/profile",
                headers=headers,
                json={
                    "name": name,
                    "birth_date": "2000-05-15",
                    "gender": gender,
                    "city_id": city_id
                }
            )
            assert response.status_code == 200

            response = client.put(
                "/api/v1/filters",
                headers=headers,
                json={
                    "preferred_gender": preferred_gender,
                    "min_age": 18,
                    "max_age": 80,
                    "preferred_city_id": city_id
                }
            )
            assert response.status_code == 200

            buffer = BytesIO()
            Image.new("RGB", (200, 200), "blue").save(
                buffer, format="JPEG"
            )

            response = client.post(
                "/api/v1/media",
                headers=headers,
                files={
                    "file": (
                        "photo.jpg",
                        buffer.getvalue(),
                        "image/jpeg"
                    )
                }
            )
            assert response.status_code == 201
            media_id = response.json()["id"]

            return user_id, headers, media_id

        me, headers, _ = create_user(
            telegram_ids[0], "Александр", 1, 2
        )

        candidate, candidate_headers, media_id = create_user(
            telegram_ids[1], "Анна", 2, 1
        )

        photo_url = f"/api/v1/media/{media_id}"

        # Черновик не имеет доступа к ленте
        assert client.get(
            "/api/v1/feed/next", headers=headers
        ).status_code == 403

        # Публикуем первую анкету
        assert client.post(
            "/api/v1/registration/complete",
            headers=headers
        ).status_code == 200

        # Вторая анкета ещё не опубликована
        response = client.get(
            "/api/v1/feed/next", headers=headers
        )
        assert response.status_code == 200
        assert response.json() is None

        assert client.get(
            photo_url, headers=headers
        ).status_code == 404

        # Публикуем вторую анкету
        assert client.post(
            "/api/v1/registration/complete",
            headers=candidate_headers
        ).status_code == 200

        # Получаем карточку из ленты
        response = client.get(
            "/api/v1/feed/next", headers=headers
        )

        assert response.status_code == 200

        today = date.today()
        age = today.year - 2000 - (
            (today.month, today.day) < (5, 15)
        )

        assert response.json() == {
            "id": candidate,
            "name": "Анна",
            "age": age,
            "city_id": city_id,
            "city_name": "Тестовый город",
            "description": "",
            "favorite_tracks": [],
            "photos": [
                {"id": media_id, "position": 1}
            ],
            "compatibility": pytest.approx(100.0)
        }

        # Получаем фотографию кандидата
        response = client.get(photo_url, headers=headers)

        assert response.status_code == 200
        assert response.headers["content-type"] == "image/webp"

        # Имитируем дизлайк через PostgreSQL
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO reactions
                    (sender_id, receiver_id, reaction_type)
                VALUES (%s, %s, 2)
                """,
                (me, candidate)
            )

        # Анкета исчезает из ленты
        response = client.get(
            "/api/v1/feed/next", headers=headers
        )

        assert response.status_code == 200
        assert response.json() is None

        # Доступ к чужой фотографии прекращается
        assert client.get(
            photo_url, headers=headers
        ).status_code == 404

        # Владелец по-прежнему видит свою фотографию
        assert client.get(
            photo_url, headers=candidate_headers
        ).status_code == 200

    finally:
        with get_connection() as conn:
            conn.execute(
                "DELETE FROM users WHERE telegram_id IN (%s, %s)",
                telegram_ids
            )

            conn.execute(
                "DELETE FROM cities WHERE id = %s",
                (city_id,)
            )