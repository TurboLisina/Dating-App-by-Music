from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.database import get_connection
from backend.routers.auth import require_telegram_user

router = APIRouter()


class FiltersData(BaseModel):
    preferred_gender: int = Field(strict=True, ge=0, le=2)
    min_age: int = Field(strict=True, ge=18, le=32767)
    max_age: int = Field(strict=True, ge=18, le=32767)
    preferred_city_id: int = Field(strict=True, gt=0, le=2147483647)


@router.put("/filters")
def update_filters(
    filters: FiltersData,
    user: dict = Depends(require_telegram_user)
):
    # Проверяем возрастной диапазон
    if filters.min_age > filters.max_age:
        raise HTTPException(422, "Invalid age range")

    with get_connection() as conn:

        # Проверяем существование города
        city = conn.execute(
            "SELECT id FROM cities WHERE id = %s",
            (filters.preferred_city_id,)
        ).fetchone()

        if city is None:
            raise HTTPException(422, "City not found")

        # Сохраняем настройки поиска пользователя
        result = conn.execute(
            """
            UPDATE users
            SET preferred_gender = %s,
                min_age = %s,
                max_age = %s,
                preferred_city_id = COALESCE(city_id, %s),
                updated_at = NOW()
            WHERE telegram_id = %s
                AND status IN (0, 1, 2)
            RETURNING preferred_city_id
            """,
            (
                filters.preferred_gender,
                filters.min_age,
                filters.max_age,
                filters.preferred_city_id,
                user["id"]
            )
        ).fetchone()

        if result is None:
            raise HTTPException(403, "Update unavailable")

    return {**filters.model_dump(), "preferred_city_id": result[0]}


@router.get("/filters")
def get_filters(
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:

        # Получаем сохранённые настройки поиска
        result = conn.execute(
            """
            SELECT preferred_gender,
                   min_age,
                   max_age,
                   COALESCE(city_id, preferred_city_id)
            FROM users
            WHERE telegram_id = %s
                AND status IN (0, 1, 2)
            """,
            (user["id"],)
        ).fetchone()

    if result is None:
        raise HTTPException(403, "Filters unavailable")

    return {
        "preferred_gender": result[0],
        "min_age": result[1],
        "max_age": result[2],
        "preferred_city_id": result[3]
    }
