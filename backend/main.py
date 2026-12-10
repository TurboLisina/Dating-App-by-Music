from fastapi import FastAPI

from backend.database import get_connection

app = FastAPI(title="DAM API")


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