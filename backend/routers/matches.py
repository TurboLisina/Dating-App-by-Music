import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Path
from psycopg.rows import dict_row

from backend.database import get_connection
from backend.routers.auth import require_telegram_user
from backend.routers.feed import select_feed_candidate
from backend.routers.music import get_music_engine

router = APIRouter()


def get_matches_owner(conn, user):
    username = user.get("username")

    if not isinstance(username, str) or not username.strip():
        raise HTTPException(403, "Telegram username required")

    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT users.id,
                   music_profiles.artist_counts,
                   music_profiles.total_tracks
            FROM users
            LEFT JOIN music_profiles
                ON music_profiles.user_id = users.id
            WHERE users.telegram_id = %s
                AND users.status IN (1, 2)
                AND EXTRACT(YEAR FROM AGE(
                    CURRENT_DATE, birth_date
                )) >= 18
            """,
            (user["id"],)
        )

        owner = cursor.fetchone()

    if owner is None:
        raise HTTPException(403, "Matches unavailable")

    return owner


def get_match_candidates(conn, user_id, candidate_id=None):
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT
                candidate.id,
                candidate.name,
                EXTRACT(YEAR FROM AGE(
                    CURRENT_DATE, candidate.birth_date
                ))::int AS age,
                candidate.city_id,
                cities.name AS city_name,
                CASE WHEN candidate.city_id <> viewer.city_id THEN dam_distance_km(
                    origin.latitude, origin.longitude, cities.latitude, cities.longitude
                ) END AS distance_km,
                candidate.description,
                dam_favorites(candidate.id, candidate.favorite_tracks) AS favorite_tracks,
                music_profiles.artist_counts,
                music_profiles.total_tracks,
                matches.created_at,
                1 AS priority

            FROM matches
            JOIN users AS viewer ON viewer.id = %s
            JOIN cities AS origin ON origin.id = viewer.city_id

            JOIN users AS candidate
                ON candidate.id = CASE
                    WHEN matches.user_a_id = %s
                        THEN matches.user_b_id
                    ELSE matches.user_a_id
                END

            JOIN cities
                ON cities.id = candidate.city_id

            LEFT JOIN music_profiles
                ON music_profiles.user_id = candidate.id

            WHERE (
                matches.user_a_id = %s
                OR matches.user_b_id = %s
            )
                AND candidate.status IN (1, 2)
                AND EXTRACT(YEAR FROM AGE(
                    CURRENT_DATE, candidate.birth_date
                )) >= 18
                AND (%s::bigint IS NULL OR candidate.id = %s)

            ORDER BY matches.created_at DESC, candidate.id
            """,
            (
                user_id, user_id, user_id, user_id,
                candidate_id, candidate_id
            )
        )

        return cursor.fetchall()


@router.get("/matches")
def get_matches(
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:
        owner = get_matches_owner(conn, user)

        candidates = get_match_candidates(
            conn, owner["id"]
        )

        if not candidates:
            return []

        result = []

        try:
            with get_music_engine() as engine:
                with conn.cursor(row_factory=dict_row) as cursor:

                    for candidate in candidates:
                        _, score = select_feed_candidate(
                            engine, owner, [candidate]
                        )

                        cursor.execute(
                            """
                            SELECT id, position
                            FROM user_media
                            WHERE user_id = %s
                            ORDER BY position
                            LIMIT 1
                            """,
                            (candidate["id"],)
                        )

                        photo = cursor.fetchone()

                        result.append({
                            "id": candidate["id"],
                            "name": candidate["name"],
                            "age": candidate["age"],
                            "city_id": candidate["city_id"],
                            "city_name": candidate["city_name"],
                            "photo": photo,
                            "compatibility": score
                        })

        except (
            OSError, ValueError, sqlite3.Error,
            TypeError, ImportError, AttributeError,
            RuntimeError
        ) as exc:
            raise HTTPException(
                503, "Music compatibility unavailable"
            ) from exc

    return result


@router.get("/matches/{candidate_id}")
def get_match_profile(
    candidate_id: int = Path(gt=0, le=2**63 - 1),
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:
        owner = get_matches_owner(conn, user)

        candidates = get_match_candidates(
            conn, owner["id"], candidate_id
        )

        if not candidates:
            raise HTTPException(404, "Match not found")

        candidate = candidates[0]

        # Рассчитываем музыкальную совместимость
        try:
            with get_music_engine() as engine:
                _, score = select_feed_candidate(
                    engine, owner, [candidate]
                )

        except (
            OSError, ValueError, sqlite3.Error,
            TypeError, ImportError, AttributeError,
            RuntimeError
        ) as exc:
            raise HTTPException(
                503, "Music compatibility unavailable"
            ) from exc

        # Получаем все фотографии анкеты
        with conn.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT id, position
                FROM user_media
                WHERE user_id = %s
                ORDER BY position
                """,
                (candidate_id,)
            )

            photos = cursor.fetchall()

    return {
        "id": candidate["id"],
        "name": candidate["name"],
        "age": candidate["age"],
        "city_id": candidate["city_id"],
        "city_name": candidate["city_name"],
        **({"distance_km": round(candidate["distance_km"])}
           if candidate["distance_km"] is not None else {}),
        "description": candidate["description"] or "",
        "favorite_tracks": candidate["favorite_tracks"] or [],
        "photos": photos,
        "compatibility": score
    }


@router.get("/matches/{candidate_id}/contact")
def get_match_contact(
    candidate_id: int = Path(gt=0, le=2**63 - 1),
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:
        owner = get_matches_owner(conn, user)

        candidates = get_match_candidates(
            conn, owner["id"], candidate_id
        )

        if not candidates:
            raise HTTPException(404, "Match not found")

        # Получаем Telegram username собеседника
        result = conn.execute(
            """
            SELECT telegram_username
            FROM users
            WHERE id = %s
            """,
            (candidate_id,)
        ).fetchone()

        if result is None or not result[0] or not result[0].strip():
            raise HTTPException(409, "Contact unavailable")

    return {"telegram_username": result[0]}


@router.delete("/matches/{candidate_id}", status_code=204)
def delete_match(
    candidate_id: int = Path(gt=0, le=2**63 - 1),
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:
        owner = get_matches_owner(conn, user)
        owner_id = owner["id"]

        if owner_id == candidate_id:
            raise HTTPException(422, "Invalid candidate")

        # Блокируем обе анкеты в порядке ID
        conn.execute(
            """
            SELECT id FROM users
            WHERE id IN (%s, %s)
            ORDER BY id
            FOR UPDATE
            """,
            (owner_id, candidate_id)
        ).fetchall()

        # Повторно проверяем состояние инициатора
        get_matches_owner(conn, user)

        pair = (
            min(owner_id, candidate_id),
            max(owner_id, candidate_id)
        )

        # Удаляем взаимную симпатию
        result = conn.execute(
            """
            DELETE FROM matches
            WHERE user_a_id = %s AND user_b_id = %s
            RETURNING user_a_id
            """,
            pair
        ).fetchone()

        if result is None:
            raise HTTPException(404, "Match not found")

        # Удаляем оба встречных лайка
        conn.execute(
            """
            DELETE FROM reactions
            WHERE reaction_type = 1
                AND (
                    (sender_id = %s AND receiver_id = %s)
                    OR
                    (sender_id = %s AND receiver_id = %s)
                )
            """,
            (
                owner_id, candidate_id,
                candidate_id, owner_id
            )
        )
