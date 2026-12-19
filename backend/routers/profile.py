import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from backend.database import get_connection
from backend.routers.auth import require_telegram_user
from backend.routers.media import get_storage_root, remove_photo
from backend.routers.registration import publish_profile

router = APIRouter()
logger = logging.getLogger(__name__)


class ProfileData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(
        default=None, min_length=1, max_length=50
    )
    birth_date: date | None = None

    gender: StrictInt | None = Field(
        default=None, ge=1, le=2
    )
    city_id: StrictInt | None = Field(
        default=None, gt=0, le=2147483647
    )
    description: str | None = Field(
        default=None, max_length=2000
    )


@router.patch("/profile")
def update_profile(
    profile: ProfileData,
    user: dict = Depends(require_telegram_user)
):
    # Получаем только переданные поля
    changes = profile.model_dump(exclude_unset=True)

    if not changes or any(
        value is None for value in changes.values()
    ):
        raise HTTPException(422, "Invalid profile data")

    # Проверяем имя
    if "name" in changes:
        changes["name"] = changes["name"].strip()

        if not changes["name"]:
            raise HTTPException(422, "Name cannot be empty")

    # Проверяем возраст
    if "birth_date" in changes:
        birth = changes["birth_date"]
        today = date.today()

        age = today.year - birth.year - (
            (today.month, today.day) < (birth.month, birth.day)
        )

        if age < 18:
            raise HTTPException(422, "Minimum age is 18")

    with get_connection() as conn:

        # Проверяем владельца анкеты
        owner = conn.execute(
            """
            SELECT id, status
            FROM users
            WHERE telegram_id = %s
                AND status IN (0, 1, 2)
            FOR UPDATE
            """,
            (user["id"],)
        ).fetchone()

        if owner is None:
            raise HTTPException(403, "Profile update unavailable")

        user_id, status = owner

        username = user.get("username")

        if status in (1, 2):
            if not isinstance(username, str) or not username.strip():
                raise HTTPException(403, "Telegram username required")

        # Проверяем город
        if "city_id" in changes:
            city = conn.execute(
                "SELECT id FROM cities WHERE id = %s",
                (changes["city_id"],)
            ).fetchone()

            if city is None:
                raise HTTPException(422, "City not found")

        # Обновляем только переданные поля
        conn.execute(
            """
            UPDATE users
            SET name = COALESCE(%s, name),
                birth_date = COALESCE(%s, birth_date),
                gender = COALESCE(%s, gender),
                city_id = COALESCE(%s, city_id),
                preferred_city_id = COALESCE(%s, city_id, preferred_city_id),
                description = COALESCE(%s, description),
                telegram_username = COALESCE(%s, telegram_username),
                updated_at = NOW()
            WHERE id = %s
            """,
            (
                changes.get("name"),
                changes.get("birth_date"),
                changes.get("gender"),
                changes.get("city_id"),
                changes.get("city_id"),
                changes.get("description"),
                username if status in (1, 2) else None,
                user_id
            )
        )

    return {"id": user_id}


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
                       dam_favorites(users.id, users.favorite_tracks) AS favorite_tracks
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


class ProfileStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: StrictInt


@router.put("/profile/status")
def update_profile_status(
    data: ProfileStatus,
    user: dict = Depends(require_telegram_user)
):
    if data.status not in (1, 2):
        raise HTTPException(422, "Invalid status")

    # Возобновляем знакомства
    if data.status == 1:
        return publish_profile(user, 2)

    # Приостанавливаем знакомства
    with get_connection() as conn:
        result = conn.execute(
            """
            UPDATE users
            SET status = 2,
                updated_at = NOW()
            WHERE telegram_id = %s
                AND status IN (1, 2)
            RETURNING id
            """,
            (user["id"],)
        ).fetchone()

        if result is None:
            raise HTTPException(403, "Pause unavailable")

    return {"status": 2, "next_step": "paused"}


@router.delete("/profile", status_code=204)
def delete_profile(
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:

        # Получаем и блокируем пользователя
        owner = conn.execute(
            """
            SELECT id FROM users
            WHERE telegram_id = %s
                AND status IN (0, 1, 2)
            FOR UPDATE
            """,
            (user["id"],)
        ).fetchone()

        if owner is None:
            raise HTTPException(403, "Deletion unavailable")

        user_id = owner[0]

        # Получаем пути фотографий
        photos = conn.execute(
            """
            SELECT storage_key FROM user_media
            WHERE user_id = %s
            """,
            (user_id,)
        ).fetchall()

        # Удаляем пользователя и связанные записи
        conn.execute(
            "DELETE FROM users WHERE id = %s",
            (user_id,)
        )

    # Удаляем файлы после фиксации транзакции
    root = get_storage_root().resolve()

    for (storage_key,) in photos:
        try:
            path = root / storage_key

            if not path.resolve().is_relative_to(root):
                logger.error("Invalid photo storage path")
                continue

            remove_photo(storage_key)

        except Exception:
            logger.exception(
                "Photo cleanup failed for user %s",
                user_id
            )
