from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.database import get_connection


def saved_reaction(sender_id, receiver_id):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT reaction_type FROM reactions
            WHERE sender_id = %s AND receiver_id = %s
            """,
            (sender_id, receiver_id),
        ).fetchone()


def test_reaction_without_header(client):
    response = client.post(
        "/api/v1/reactions", json={"receiver_id": 1, "reaction_type": 1}
    )
    assert response.status_code == 401


def test_mutual_like(reaction_users, react):
    (a, headers_a), (b, headers_b) = reaction_users

    # Повтор каждого лайка не должен создавать вторую пару.
    for headers, receiver_id, matched in (
        (headers_a, b, False),
        (headers_a, b, False),
        (headers_b, a, True),
        (headers_b, a, True),
    ):
        response = react(headers, receiver_id, 1)
        assert response.status_code == 200
        assert response.json() == {"matched": matched}

    with get_connection() as conn:
        matches = conn.execute(
            """
            SELECT user_a_id, user_b_id
            FROM matches
            WHERE user_a_id = %s AND user_b_id = %s
            """,
            (min(a, b), max(a, b)),
        ).fetchall()

        reactions = conn.execute(
            """
            SELECT COUNT(*) FROM reactions
            WHERE sender_id IN (%s, %s)
                AND receiver_id IN (%s, %s)
                AND reaction_type = 1
            """,
            (a, b, a, b),
        ).fetchone()[0]

    assert matches == [(min(a, b), max(a, b))]
    assert reactions == 2


def test_dislike(reaction_users, react):
    (a, headers_a), (b, headers_b) = reaction_users

    response = react(headers_a, b, 2)
    assert response.status_code == 200
    assert response.json() == {"matched": False}
    assert react(headers_a, b, 2).status_code == 200

    assert react(headers_a, b, 1).status_code == 409
    assert react(headers_b, a, 1).status_code == 409

    assert saved_reaction(a, b) == (2,)


def test_postponed_reaction(reaction_users, react):
    (a, headers_a), (b, _) = reaction_users

    response = react(headers_a, b, 3)
    assert response.status_code == 200
    assert response.json() == {"matched": False}
    assert react(headers_a, b, 3).status_code == 200

    response = react(headers_a, b, 1)
    assert response.status_code == 200
    assert response.json() == {"matched": False}
    assert saved_reaction(a, b) == (1,)


def test_invalid_reactions(reaction_users, react):
    (a, headers_a), (b, _) = reaction_users

    assert react(headers_a, a, 1).status_code == 422
    assert react(headers_a, b, 4).status_code == 422

    assert react(headers_a, -1, 1).status_code == 422

    with get_connection() as conn:
        conn.execute("UPDATE users SET status = 2 WHERE id = %s", (b,))

    assert react(headers_a, b, 1).status_code == 409

    with get_connection() as conn:
        conn.execute("UPDATE users SET status = 2 WHERE id = %s", (a,))

    assert react(headers_a, b, 1).status_code == 403


@pytest.mark.parametrize("path", ["dislikes", "postponed"])
def test_reset_without_header(client, path):
    response = client.delete(f"/api/v1/reactions/{path}")
    assert response.status_code == 401


@pytest.mark.parametrize(
    "reaction_type, path, other_path",
    [(2, "dislikes", "postponed"), (3, "postponed", "dislikes")],
)
def test_reset_reactions(
    client, reaction_users, reaction_type, path, other_path, react
):
    (a, headers_a), (b, headers_b) = reaction_users

    assert react(headers_a, b, reaction_type).status_code == 200
    url = f"/api/v1/reactions/{path}"
    other_url = f"/api/v1/reactions/{other_path}"

    # Сброс от другого пользователя или для другого типа не удаляет реакцию.
    assert client.delete(url, headers=headers_b).status_code == 204
    assert client.delete(other_url, headers=headers_a).status_code == 204
    assert saved_reaction(a, b) == (reaction_type,)

    assert client.delete(url, headers=headers_a).status_code == 204
    assert saved_reaction(a, b) is None
    assert client.delete(url, headers=headers_a).status_code == 204


def test_concurrent_likes(reaction_users, react):
    (a, headers_a), (b, headers_b) = reaction_users

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(react, headers_a, b, 1)
        second = executor.submit(react, headers_b, a, 1)

        responses = [first.result(), second.result()]

    assert all(response.status_code == 200 for response in responses)
    assert sorted(response.json()["matched"] for response in responses) == [False, True]

    with get_connection() as conn:
        count = conn.execute(
            """
            SELECT COUNT(*) FROM matches
            WHERE user_a_id = %s AND user_b_id = %s
            """,
            (min(a, b), max(a, b)),
        ).fetchone()[0]

    assert count == 1
