from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from backend.database import get_connection
from backend.routers.auth import router as auth_router
from backend.routers.cities import router as cities_router
from backend.routers.feed import router as feed_router
from backend.routers.filters import router as filters_router
from backend.routers.matches import router as matches_router
from backend.routers.media import router as media_router
from backend.routers.music import router as music_router
from backend.routers.tracks import router as tracks_router
from backend.routers.profile import router as profile_router
from backend.routers.reactions import router as reactions_router
from backend.routers.registration import router as registration_router
from backend.routers.telegram import router as telegram_router

app = FastAPI(title="DAM API")

# Каждый роутер объединяет запросы одного раздела приложения
routers = (
    auth_router,
    registration_router,
    profile_router,
    media_router,
    music_router,
    tracks_router,
    cities_router,
    filters_router,
    feed_router,
    reactions_router,
    matches_router,
    telegram_router,
)

# Общий префикс даёт всем разделам адреса вида /api/v1/profile
for router in routers:
    app.include_router(router, prefix="/api/v1")


# Проверка доступности приложения
@app.get("/health")
def health():
    return {"status": "ok"}


# Отдельно проверяем соединение с PostgreSQL
@app.get("/health/db")
def health_db():
    try:
        with get_connection() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except psycopg.Error as exc:
        raise HTTPException(503, "Database unavailable") from exc

    return {"status": "ok"}


# Подключаем интерфейс после API, только если Vite уже собрал его.
web_dir = Path(__file__).resolve().parent / "web"
if (web_dir / "index.html").is_file():
    app.mount("/", StaticFiles(directory=web_dir, html=True), name="frontend")
