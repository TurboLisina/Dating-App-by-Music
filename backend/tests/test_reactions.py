import os
import time

import pytest

from backend.database import get_connection
from backend.tests.test_auth import TEST_TOKEN, create_init_data

from fastapi.testclient import TestClient

from backend.main import app

from concurrent.futures import ThreadPoolExecutor

client = TestClient(app)


def test_reaction_without_header():
    response = client.post(
        "/api/v1/reactions",
        json={
            "receiver_id": 1,
            "reaction_type": 1
        }
    )

    assert response.status_code == 401
@pytest.fixture
def reaction_users(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("DB_NAME", "dam_test")

    telegram_ids = (900000050, 900000051)
    city_id = 2000000014
    users = []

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
        with get_connection() as conn:
            for telegram_id, gender in zip(telegram_ids, (1, 2)):
                user_id = conn.execute(
                    """
                    INSERT INTO users (
                        telegram_id, telegram_username,
                        name, birth_date, gender, city_id,
                        preferred_gender, min_age, max_age,
                        preferred_city_id, status
                    )
                    VALUES (
                        %s, 'test_user', 'Тест',
                        '2000-05-15', %s, %s,
                        %s, 18, 80, %s, 1
                    )
                    RETURNING id
                    """,
                    (
                        telegram_id, gender, city_id,
                        3 - gender, city_id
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

                data = create_init_data(
                    int(time.time()), telegram_id
                )

                headers = {"Authorization": f"tma {data}"}

                users.append((user_id, headers))

        yield users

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
requires_db = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Требуется тестовая PostgreSQL"
)


def react(headers, receiver_id, reaction_type):
    return client.post(
        "/api/v1/reactions",
        headers=headers,
        json={
            "receiver_id": receiver_id,
            "reaction_type": reaction_type
        }
    )


@requires_db
def test_mutual_like(reaction_users):
    (a, headers_a), (b, headers_b) = reaction_users

    # Первый лайк
    response = react(headers_a, b, 1)

    assert response.status_code == 200
    assert response.json() == {"matched": False}

    # Повторный лайк
    response = react(headers_a, b, 1)

    assert response.status_code == 200
    assert response.json() == {"matched": False}

    # Встречный лайк
    response = react(headers_b, a, 1)

    assert response.status_code == 200
    assert response.json() == {"matched": True}

    # Повторный запрос после образования мэтча
    response = react(headers_b, a, 1)

    assert response.status_code == 200
    assert response.json() == {"matched": True}

    # Проверяем записи PostgreSQL
    with get_connection() as conn:
        matches = conn.execute(
            """
            SELECT user_a_id, user_b_id
            FROM matches
            WHERE user_a_id = %s AND user_b_id = %s
            """,
            (min(a, b), max(a, b))
        ).fetchall()

        reactions = conn.execute(
            """
            SELECT COUNT(*) FROM reactions
            WHERE sender_id IN (%s, %s)
                AND receiver_id IN (%s, %s)
                AND reaction_type = 1
            """,
            (a, b, a, b)
        ).fetchone()[0]

    assert matches == [(min(a, b), max(a, b))]
    assert reactions == 2


@requires_db
def test_dislike(reaction_users):
    (a, headers_a), (b, headers_b) = reaction_users

    response = react(headers_a, b, 2)

    assert response.status_code == 200
    assert response.json() == {"matched": False}

    # Повторный дизлайк разрешён
    assert react(headers_a, b, 2).status_code == 200

    # Нельзя заменить действующий дизлайк лайком
    assert react(headers_a, b, 1).status_code == 409

    # Встречная реакция также недоступна
    assert react(headers_b, a, 1).status_code == 409

    with get_connection() as conn:
        result = conn.execute(
            """
            SELECT reaction_type FROM reactions
            WHERE sender_id = %s AND receiver_id = %s
            """,
            (a, b)
        ).fetchone()

    assert result == (2,)


@requires_db
def test_postponed_reaction(reaction_users):
    (a, headers_a), (b, _) = reaction_users

    response = react(headers_a, b, 3)

    assert response.status_code == 200
    assert response.json() == {"matched": False}

    # Повторное откладывание
    assert react(headers_a, b, 3).status_code == 200

    # Отложенную анкету можно лайкнуть
    response = react(headers_a, b, 1)

    assert response.status_code == 200
    assert response.json() == {"matched": False}

    with get_connection() as conn:
        result = conn.execute(
            """
            SELECT reaction_type FROM reactions
            WHERE sender_id = %s AND receiver_id = %s
            """,
            (a, b)
        ).fetchone()

    assert result == (1,)

@requires_db
def test_invalid_reactions(reaction_users):
    (a, headers_a), (b, _) = reaction_users

    # Реакция на самого себя
    assert react(headers_a, a, 1).status_code == 422

    # Несуществующий тип реакции
    assert react(headers_a, b, 4).status_code == 422

    # Некорректный ID
    assert react(headers_a, -1, 1).status_code == 422

    # Приостанавливаем анкету кандидата
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET status = 2 WHERE id = %s",
            (b,)
        )

    assert react(headers_a, b, 1).status_code == 409

    # Приостанавливаем собственную анкету
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET status = 2 WHERE id = %s",
            (a,)
        )

    assert react(headers_a, b, 1).status_code == 403

@pytest.mark.parametrize("path", ["dislikes", "postponed"])
def test_reset_without_header(path):
    response = client.delete(
        f"/api/v1/reactions/{path}"
    )

    assert response.status_code == 401


@requires_db
@pytest.mark.parametrize(
    "reaction_type, path, other_path",
    [
        (2, "dislikes", "postponed"),
        (3, "postponed", "dislikes")
    ]
)
def test_reset_reactions(
    reaction_users, reaction_type, path, other_path
):
    (a, headers_a), (b, headers_b) = reaction_users

    # Создаём реакцию
    assert react(
        headers_a, b, reaction_type
    ).status_code == 200

    # Другой пользователь не может её сбросить
    assert client.delete(
        f"/api/v1/reactions/{path}",
        headers=headers_b
    ).status_code == 204

    # Сброс другого типа реакций ничего не меняет
    assert client.delete(
        f"/api/v1/reactions/{other_path}",
        headers=headers_a
    ).status_code == 204

    with get_connection() as conn:
        result = conn.execute(
            """
            SELECT reaction_type FROM reactions
            WHERE sender_id = %s AND receiver_id = %s
            """,
            (a, b)
        ).fetchone()

    assert result == (reaction_type,)

    # Сбрасываем нужную реакцию
    assert client.delete(
        f"/api/v1/reactions/{path}",
        headers=headers_a
    ).status_code == 204

    with get_connection() as conn:
        result = conn.execute(
            """
            SELECT reaction_type FROM reactions
            WHERE sender_id = %s AND receiver_id = %s
            """,
            (a, b)
        ).fetchone()

    assert result is None

    # Повторный сброс не вызывает ошибку
    assert client.delete(
        f"/api/v1/reactions/{path}",
        headers=headers_a
    ).status_code == 204

@requires_db
def test_concurrent_likes(reaction_users):
    (a, headers_a), (b, headers_b) = reaction_users

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(react, headers_a, b, 1)
        second = executor.submit(react, headers_b, a, 1)

        responses = [first.result(), second.result()]

    assert all(
        response.status_code == 200
        for response in responses
    )

    assert sorted(
        response.json()["matched"]
        for response in responses
    ) == [False, True]

    with get_connection() as conn:
        count = conn.execute(
            """
            SELECT COUNT(*) FROM matches
            WHERE user_a_id = %s AND user_b_id = %s
            """,
            (min(a, b), max(a, b))
        ).fetchone()[0]

    assert count == 1