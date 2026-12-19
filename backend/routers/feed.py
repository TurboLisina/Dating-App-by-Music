import sqlite3
from math import isfinite

from fastapi import APIRouter, Depends, HTTPException
from psycopg.rows import dict_row

from backend.database import get_connection
from backend.routers.auth import require_telegram_user
from backend.routers.music import get_music_engine

router = APIRouter()


def get_feed_candidates(conn, user_id, candidate_id=None, *, nearby=False):
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            WITH active_users AS (
                SELECT *,
                    EXTRACT(YEAR FROM AGE(
                        CURRENT_DATE, birth_date
                    ))::int AS age
                FROM users
                WHERE status = 1
            )

            SELECT
                candidate.id,
                candidate.name,
                candidate.age,
                candidate.city_id,
                cities.name AS city_name,
                CASE WHEN %s THEN dam_distance_km(
                    origin.latitude, origin.longitude, cities.latitude, cities.longitude
                ) END AS distance_km,
                candidate.description,
                dam_favorites(candidate.id, candidate.favorite_tracks) AS favorite_tracks,
                music_profiles.artist_counts,
                music_profiles.total_tracks,

                CASE
                    WHEN incoming.reaction_type = 1 THEN 1
                    WHEN outgoing.reaction_type = 3 THEN 3
                    ELSE 2
                END AS priority,

                CASE
                    WHEN incoming.reaction_type = 1
                        THEN incoming.created_at
                    WHEN outgoing.reaction_type = 3
                        THEN outgoing.created_at
                END AS priority_time

            FROM active_users AS me

            JOIN active_users AS candidate
                ON candidate.id <> me.id

            JOIN cities
                ON cities.id = candidate.city_id

            JOIN cities AS origin ON origin.id = me.preferred_city_id

            JOIN music_profiles
                ON music_profiles.user_id = candidate.id

            LEFT JOIN reactions AS outgoing
                ON outgoing.sender_id = me.id
                AND outgoing.receiver_id = candidate.id

            LEFT JOIN reactions AS incoming
                ON incoming.sender_id = candidate.id
                AND incoming.receiver_id = me.id

            WHERE me.id = %s AND (%s::bigint IS NULL OR candidate.id = %s)

                -- Возрастной допуск
                AND me.age >= 18
                AND candidate.age >= 18

                -- Взаимная фильтрация по полу
                AND me.preferred_gender IN (0, candidate.gender)
                AND candidate.preferred_gender IN (0, me.gender)

                -- Взаимная фильтрация по возрасту
                AND candidate.age BETWEEN me.min_age AND me.max_age
                AND me.age BETWEEN candidate.min_age
                               AND candidate.max_age

                -- В расширенной ленте точка отсчёта — город поиска.
                AND CASE WHEN %s THEN
                    candidate.city_id <> me.preferred_city_id
                    AND origin.latitude IS NOT NULL AND origin.longitude IS NOT NULL
                    AND cities.latitude IS NOT NULL AND cities.longitude IS NOT NULL
                ELSE
                    (candidate.city_id = me.preferred_city_id
                     AND me.city_id = candidate.preferred_city_id)
                    OR incoming.reaction_type = 1
                END

                -- Исключаем обработанные анкеты
                AND COALESCE(outgoing.reaction_type, 0) NOT IN (1, 2)
                AND COALESCE(incoming.reaction_type, 0) <> 2

                -- Проверяем наличие фотографий
                AND EXISTS (
                    SELECT 1 FROM user_media
                    WHERE user_id = candidate.id
                )

                -- Исключаем существующие мэтчи
                AND NOT EXISTS (
                    SELECT 1 FROM matches
                    WHERE user_a_id = LEAST(me.id, candidate.id)
                        AND user_b_id = GREATEST(me.id, candidate.id)
                )

            ORDER BY (outgoing.reaction_type IS NOT DISTINCT FROM 3
                      AND incoming.reaction_type IS DISTINCT FROM 1),
                     distance_km, priority, priority_time, candidate.id
            """,
            (nearby, user_id, candidate_id, candidate_id, nearby)
        )

        return cursor.fetchall()


def restore_music_profile(engine, music):
    return engine.profile_from_ids(
        {
            int(artist_id): count
            for artist_id, count
            in music["artist_counts"].items()
        },
        total_tracks=music["total_tracks"],
        catalog_id=engine.catalog_id
    )


def select_feed_candidate(engine, own_music, candidates):
    if not candidates:
        return None

    own_profile = restore_music_profile(engine, own_music)

    def calculate_score(candidate):
        profile = restore_music_profile(engine, candidate)
        score = engine.score(own_profile, profile)

        if score is None or not isfinite(score) or not 0 <= score <= 100:
            raise ValueError("Invalid compatibility score")

        return score

    # SQL уже отсортировал анкеты по группам приоритета
    priority = candidates[0]["priority"]

    # Входящие лайки и отложенные: по времени
    if priority in (1, 3):
        candidate = candidates[0]
        return candidate, calculate_score(candidate)

    # Обычные анкеты: по музыкальной совместимости
    scored = [
        (candidate, calculate_score(candidate))
        for candidate in candidates
        if candidate["priority"] == 2
    ]

    # При равной совместимости выбираем меньший ID
    return max(
        scored,
        key=lambda item: (item[1], -item[0]["id"])
    )


@router.get("/feed/next")
def get_next_profile(
    user: dict = Depends(require_telegram_user),
    nearby: bool = False,
):
    username = user.get("username")

    if not isinstance(username, str) or not username.strip():
        raise HTTPException(403, "Telegram username required")

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Проверяем пользователя и получаем его музыкальный профиль
            cursor.execute(
                """
                SELECT users.id,
                       music_profiles.artist_counts,
                       music_profiles.total_tracks
                FROM users
                LEFT JOIN music_profiles
                    ON music_profiles.user_id = users.id
                WHERE users.telegram_id = %s
                    AND users.status = 1
                    AND EXTRACT(YEAR FROM AGE(
                        CURRENT_DATE, users.birth_date
                    )) >= 18
                """,
                (user["id"],)
            )

            own_music = cursor.fetchone()

            if own_music is None:
                raise HTTPException(403, "Feed unavailable")

            if not own_music["artist_counts"]:
                raise HTTPException(503, "Music profile unavailable")

            # Получаем подходящие анкеты
            candidates = get_feed_candidates(
                conn, own_music["id"], nearby=nearby
            )

            if not candidates:
                return None

            if nearby:
                # Сравниваем музыку только у ближайших кандидатов.
                nearest = candidates[0]["distance_km"]
                candidates = [c for c in candidates if c["distance_km"] == nearest]

            # Рассчитываем совместимость
            try:
                with get_music_engine() as engine:
                    candidate, score = select_feed_candidate(
                        engine, own_music, candidates
                    )
            except (
                OSError, ValueError, sqlite3.Error,
                TypeError, ImportError, RuntimeError
            ) as exc:
                raise HTTPException(
                    503, "Music compatibility unavailable"
                ) from exc

            # Получаем фотографии выбранного кандидата
            cursor.execute(
                """
                SELECT id, position
                FROM user_media
                WHERE user_id = %s
                ORDER BY position
                """,
                (candidate["id"],)
            )

            photos = cursor.fetchall()

    # Формируем публичную карточку
    return {
        "id": candidate["id"],
        "name": candidate["name"],
        "age": candidate["age"],
        "city_id": candidate["city_id"],
        "city_name": candidate["city_name"],
        **({"distance_km": round(candidate["distance_km"])} if nearby else {}),
        "description": candidate["description"] or "",
        "favorite_tracks": candidate["favorite_tracks"] or [],
        "photos": photos,
        "compatibility": score
    }
