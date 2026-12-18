import sqlite3
from math import isfinite
from time import perf_counter
from fastapi import APIRouter, Depends, HTTPException
from psycopg.rows import dict_row

from backend.database import get_connection
from backend.routers.auth import require_telegram_user
from backend.routers.music import get_music_engine

import cProfile
import pstats
from io import StringIO

router = APIRouter()


def get_feed_candidates(conn, user_id, candidate_id=None):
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
                candidate.description,
                candidate.favorite_tracks,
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

                -- Взаимная фильтрация по городу
                AND (
                    (
                        candidate.city_id = me.preferred_city_id
                        AND me.city_id = candidate.preferred_city_id
                    )
                    OR incoming.reaction_type = 1
                )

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

            ORDER BY priority, priority_time, candidate.id
            """,
            (user_id, candidate_id, candidate_id)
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
    user: dict = Depends(require_telegram_user)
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
                conn, own_music["id"]
            )

            if not candidates:
                return None

            # Рассчитываем совместимость
            try:
                start = perf_counter()

                with get_music_engine() as engine:
                    print(
                        "ENGINE INIT:",
                        round(perf_counter() - start, 3),
                        flush=True
                    )

                    start = perf_counter()

                    profiler = cProfile.Profile()

                    candidate, score = profiler.runcall(
                        select_feed_candidate,
                        engine, own_music, candidates
                    )

                    output = StringIO()

                    pstats.Stats(
                        profiler, stream=output
                    ).sort_stats("cumulative").print_stats(15)

                    print(output.getvalue(), flush=True)

                    print(
                        "COMPATIBILITY:",
                        round(perf_counter() - start, 3),
                        flush=True
                    )

            except (
                OSError, ValueError, sqlite3.Error,
                TypeError, ImportError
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
        "description": candidate["description"] or "",
        "favorite_tracks": candidate["favorite_tracks"] or [],
        "photos": photos,
        "compatibility": score
    }