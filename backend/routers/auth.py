from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import APIKeyHeader

from backend.telegram_auth import validate_init_data
from backend.config import get_bot_token
from backend.database import get_connection

router = APIRouter()

authorization_header = APIKeyHeader(
    name="Authorization",
    auto_error=False
)

def get_or_create_user(telegram_id, username):
    with get_connection() as conn:
        with conn.cursor() as cursor:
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
                (telegram_id, username)
            )

            result = cursor.fetchone()

            if result is None:
                raise HTTPException(
                    status_code=403,
                    detail="Telegram username required"
                )

            return result


def require_telegram_user(
    authorization: str | None = Depends(authorization_header)
):
    if not authorization or not authorization.startswith("tma "):
        raise HTTPException(status_code=401, detail="Unauthorized")

    token = get_bot_token()

    if not token:
        raise HTTPException(
            status_code=503,
            detail="Authorization unavailable"
        )

    try:
        return validate_init_data(authorization[4:], token)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid initData")


@router.post("/auth")
def authorize(user: dict = Depends(require_telegram_user)):
    user_id, status = get_or_create_user(
        user["id"],
        user.get("username") or None
    )

    return {"id": user_id, "status": status}