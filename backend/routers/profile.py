from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.database import get_connection
from backend.routers.auth import require_telegram_user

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