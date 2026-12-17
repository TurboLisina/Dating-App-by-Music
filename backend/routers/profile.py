from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.database import get_connection
from backend.routers.auth import require_telegram_user
from psycopg.rows import dict_row

router = APIRouter()


class ProfileData(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    birth_date: date
    gender: int = Field(ge=1, le=2)
    city_id: int = Field(gt=0)
    description: str = Field(default="", max_length=2000)


@router.patch("/profile")
def update_profile(
    profile: ProfileData,
    user: dict = Depends(require_telegram_user)
):
    # Проверяем имя
    name = profile.name.strip()

    if not name:
        raise HTTPException(422, "Name cannot be empty")

    # Рассчитываем возраст
    today = date.today()
    birth = profile.birth_date

    age = today.year - birth.year - (
        (today.month, today.day) < (birth.month, birth.day)
    )

    if age < 18:
        raise HTTPException(422, "Minimum age is 18")

    with get_connection() as conn:

        # Проверяем существование города
        city = conn.execute(
            "SELECT id FROM cities WHERE id = %s",
            (profile.city_id,)
        ).fetchone()

        if city is None:
            raise HTTPException(422, "City not found")

        # Сохраняем личные данные
        result = conn.execute(
            """
            UPDATE users
            SET name = %s,
                birth_date = %s,
                gender = %s,
                city_id = %s,
                description = %s,
                updated_at = NOW()
            WHERE telegram_id = %s
                AND status = 0
            RETURNING id
            """,
            (
                name,
                profile.birth_date,
                profile.gender,
                profile.city_id,
                profile.description,
                user["id"]
            )
        ).fetchone()

        if result is None:
            raise HTTPException(403, "Profile update unavailable")

    return {"id": result[0]}

@router.get("/profile")
def get_profile(
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Получаем личные данные и название города
            cursor.execute(
                """
                SELECT users.id,
                       users.status,
                       users.telegram_username,
                       users.name,
                       users.birth_date,
                       users.gender,
                       users.city_id,
                       cities.name AS city_name,
                       users.description,
                       users.favorite_tracks
                FROM users
                LEFT JOIN cities ON cities.id = users.city_id
                WHERE users.telegram_id = %s
                    AND users.status IN (0, 1, 2)
                """,
                (user["id"],)
            )

            profile = cursor.fetchone()

            if profile is None:
                raise HTTPException(403, "Profile unavailable")

            # Получаем фотографии в установленном порядке
            cursor.execute(
                """
                SELECT id, position
                FROM user_media
                WHERE user_id = %s
                ORDER BY position
                """,
                (profile["id"],)
            )

            profile["photos"] = cursor.fetchall()

    # Рассчитываем возраст, если дата рождения заполнена
    birth = profile["birth_date"]
    today = date.today()

    profile["age"] = None

    if birth is not None:
        profile["age"] = today.year - birth.year - (
            (today.month, today.day) < (birth.month, birth.day)
        )

    profile["description"] = profile["description"] or ""
    profile["favorite_tracks"] = profile["favorite_tracks"] or []

    return profile