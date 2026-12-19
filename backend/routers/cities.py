from fastapi import APIRouter, Depends, HTTPException, Query

from backend.database import get_connection
from backend.routers.auth import require_telegram_user

router = APIRouter()

SEARCH_LIMIT = 20


@router.get("/cities")
def search_cities(
    q: str = Query(min_length=1, max_length=100),
    user: dict = Depends(require_telegram_user)
):
    query = q.strip()

    if not query:
        raise HTTPException(422, "Empty search query")

    with get_connection() as conn:

        # Проверяем права пользователя
        owner = conn.execute(
            """
            SELECT id FROM users
            WHERE telegram_id = %s
                AND status IN (0, 1, 2)
            """,
            (user["id"],)
        ).fetchone()

        if owner is None:
            raise HTTPException(403, "Search unavailable")

        # Ищем города по началу названия без учёта регистра
        rows = conn.execute(
            """
            SELECT id, name FROM cities
            WHERE id <> 2000000099 AND starts_with(LOWER(name), LOWER(%s))
            ORDER BY name, id
            LIMIT %s
            """,
            (query, SEARCH_LIMIT)
        ).fetchall()

    return [
        {"id": row[0], "name": row[1]}
        for row in rows
    ]