from fastapi import APIRouter, Depends, HTTPException

from backend.database import get_connection
from backend.routers.auth import require_telegram_user

from datetime import date

from backend.routers.music import open_catalog
from backend.routers.media import get_storage_root

router = APIRouter()


@router.get("/registration")
def get_registration(user: dict = Depends(require_telegram_user)):
    with get_connection() as conn:
        result = conn.execute(
            """
            SELECT
                status,
                telegram_username,
                name,
                birth_date,
                gender,
                city_id,
                preferred_gender,
                min_age,
                max_age,
                preferred_city_id,

                EXISTS (
                    SELECT 1 FROM music_profiles
                    WHERE user_id = users.id
                ),

                EXISTS (
                    SELECT 1 FROM user_media
                    WHERE user_id = users.id
                )

            FROM users
            WHERE telegram_id = %s
            """,
            (user["id"],)
        ).fetchone()

    if result is None:
        raise HTTPException(status_code=404, detail="User not found")

    (
        status, username, name, birth_date, gender, city_id,
        preferred_gender, min_age, max_age, preferred_city_id,
        has_music, has_photo
    ) = result

    if status == 3:
        step = "blocked"

    elif not username or not user.get("username"):
        if status in (1, 2):
            raise HTTPException(
                status_code=403,
                detail="Telegram username required"
            )
        step = "username"

    elif status == 1:
        step = "feed"

    elif status == 2:
        step = "paused"

    elif not has_music:
        step = "music"

    elif None in (name, birth_date, gender, city_id):
        step = "personal"

    elif not has_photo:
        step = "photos"

    elif None in (
        preferred_gender, min_age, max_age, preferred_city_id
    ):
        step = "filters"

    else:
        step = "preview"

    return {"status": status, "next_step": step}

def publish_profile(user, allowed_status):
    username = user.get("username")

    if not username or not username.strip():
        raise HTTPException(403, "Telegram username required")

    with get_connection() as conn:

        # Получаем и блокируем анкету пользователя
        result = conn.execute(
            """
            SELECT id, status, telegram_username,
                   name, birth_date, gender, city_id,
                   preferred_gender, min_age, max_age,
                   preferred_city_id
            FROM users
            WHERE telegram_id = %s
            FOR UPDATE
            """,
            (user["id"],)
        ).fetchone()

        if result is None:
            raise HTTPException(403, "User unavailable")

        (
            user_id, status, saved_username,
            name, birth_date, gender, city_id,
            preferred_gender, min_age, max_age,
            preferred_city_id
        ) = result

        # Повторный запрос не публикует анкету заново
        if status == 1:
            return {"status": 1, "next_step": "feed"}

        if status != allowed_status:
            raise HTTPException(403, "Publication unavailable")

        # Проверяем личные данные
        if (
            not saved_username or not saved_username.strip()
            or not name or not name.strip()
            or birth_date is None
            or gender not in (1, 2)
            or city_id is None
        ):
            raise HTTPException(409, "Incomplete personal data")

        today = date.today()

        age = today.year - birth_date.year - (
            (today.month, today.day)
            < (birth_date.month, birth_date.day)
        )

        if age < 18:
            raise HTTPException(409, "Minimum age is 18")

        # Проверяем фильтры
        if (
            preferred_gender not in (0, 1, 2)
            or min_age is None
            or max_age is None
            or min_age < 18
            or max_age < min_age
            or preferred_city_id is None
        ):
            raise HTTPException(409, "Invalid dating filters")

        # Проверяем музыкальный профиль
        music = conn.execute(
            """
            SELECT artist_counts, total_tracks
            FROM music_profiles
            WHERE user_id = %s
            """,
            (user_id,)
        ).fetchone()

        if music is None:
            raise HTTPException(409, "Music profile required")

        counts, total_tracks = music

        if not isinstance(counts, dict) or not counts:
            raise HTTPException(409, "Invalid music profile")

        with open_catalog() as catalog:
            for artist_id, count in counts.items():

                if (
                    not artist_id.isascii()
                    or not artist_id.isdecimal()
                    or len(artist_id) > 19
                    or not 0 < int(artist_id) <= 2**63 - 1
                    or str(int(artist_id)) != artist_id
                    or type(count) is not int
                    or count <= 0
                ):
                    raise HTTPException(409, "Invalid music profile")

                artist = catalog.execute(
                    "SELECT id FROM artists WHERE id = ?",
                    (int(artist_id),)
                ).fetchone()

                if artist is None:
                    raise HTTPException(409, "Unknown artist")

        # Проверяем веса музыкального профиля
        if total_tracks is None:
            if len(counts) > 50 or any(
                count != 1 for count in counts.values()
            ):
                raise HTTPException(409, "Invalid manual profile")

        elif total_tracks < sum(counts.values()):
            raise HTTPException(409, "Invalid track count")

        # Проверяем фотографии
        photos = conn.execute(
            """
            SELECT storage_key, position
            FROM user_media
            WHERE user_id = %s
            ORDER BY position
            """,
            (user_id,)
        ).fetchall()

        if not 1 <= len(photos) <= 6:
            raise HTTPException(409, "Photos required")

        for position, photo in enumerate(photos, start=1):
            storage_key, saved_position = photo

            if (
                saved_position != position
                or not (get_storage_root() / storage_key).is_file()
            ):
                raise HTTPException(409, "Invalid photos")

        # Публикуем анкету
        conn.execute(
            """
            UPDATE users
            SET status = 1,
                telegram_username = %s,
                updated_at = NOW()
            WHERE id = %s
            """,
            (username, user_id)
        )

    return {"status": 1, "next_step": "feed"}
@router.post("/registration/complete")
def complete_registration(
    user: dict = Depends(require_telegram_user)
):
    return publish_profile(user, 0)