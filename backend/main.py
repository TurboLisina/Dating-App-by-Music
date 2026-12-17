from fastapi import FastAPI

from backend.database import get_connection

from backend.routers.auth import router as auth_router

from backend.routers.registration import router as registration_router

from backend.routers.profile import router as profile_router

from backend.routers.media import router as media_router

from backend.routers.music import router as music_router

from backend.routers.cities import router as cities_router

from backend.routers.filters import router as filters_router

from backend.routers.feed import router as feed_router

from backend.routers.reactions import router as reactions_router

from backend.routers.matches import router as matches_router

app = FastAPI(title="DAM API")

app.include_router(auth_router, prefix="/api/v1")

app.include_router(registration_router, prefix="/api/v1")

app.include_router(profile_router, prefix="/api/v1")

app.include_router(media_router, prefix="/api/v1")

app.include_router(music_router, prefix="/api/v1")

app.include_router(cities_router, prefix="/api/v1")

app.include_router(filters_router, prefix="/api/v1")

app.include_router(feed_router, prefix="/api/v1")

app.include_router(reactions_router, prefix="/api/v1")

app.include_router(matches_router, prefix="/api/v1")

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/db")
def health_db():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT current_database();")
            result = cursor.fetchone()

    return {"database": result[0]}