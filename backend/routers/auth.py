from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import APIKeyHeader

from backend.config import get_bot_token
from backend.database import get_connection
from backend.telegram_auth import validate_init_data

router = APIRouter()

# При отсутствии заголовка код ошибки 401 задаёт require_telegram_user()
authorization_header = APIKeyHeader(name="Authorization", auto_error=False)


def get_or_create_user(telegram_id: int, username: str | None):
    with get_connection() as conn, conn.cursor() as cursor:
        # При первом входе создаём пользователя При повторном обновляем username
        # если Telegram не передал новый. В этом случае RETURNING не вернёт строку.
        cursor.execute(
            """
            INSERT INTO users (telegram_id, telegram_username)
            VALUES (%s, %s)
            ON CONFLICT (telegram_id)
            DO UPDATE SET
                telegram_username = EXCLUDED.telegram_username,
                updated_at = NOW()
            WHERE EXCLUDED.telegram_username IS NOT NULL
                OR users.status NOT IN (1, 2)
            RETURNING id, status;
            """,
            (telegram_id, username),
        )

        result = cursor.fetchone()

        if result is None:
            raise HTTPException(status_code=403, detail="Telegram username required")

        return result


def require_telegram_user(authorization: str | None = Depends(authorization_header)):
    if not authorization or not authorization.startswith("tma "):
        raise HTTPException(status_code=401, detail="Unauthorized")

    token = get_bot_token()

    # Без токена бота сервер не сможет проверить подпись Телеграм
    if not token:
        raise HTTPException(status_code=503, detail="Authorization unavailable")

    try:
        # Убираем префикс «tma » и передаём на проверку исходные данные Телеграм
        return validate_init_data(authorization[4:], token)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid initData") from exc


def require_username(user: dict) -> str:
    """Проверяет username для действий, где он обязателен."""
    username = user.get("username")
    if not isinstance(username, str) or not username.strip():
        raise HTTPException(403, "Telegram username required")
    return username


@router.post("/auth")
def authorize(user: dict = Depends(require_telegram_user)):
    # Ищем пользователя по Telegram ID, а клиенту возвращаем внутренний ID из БД
    user_id, status = get_or_create_user(user["id"], user.get("username") or None)

    return {"id": user_id, "status": status}
