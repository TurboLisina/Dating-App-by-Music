from fastapi import APIRouter, Depends, HTTPException

from backend.database import get_connection
from backend.routers.auth import require_telegram_user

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