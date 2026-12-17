import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent

for env_file in (BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"):
    if env_file.is_file():
        load_dotenv(env_file)


def get_bot_token() -> str:
    # Если токен отсутствует обработчик авторизации вернёт ошибку 503
    return os.getenv("BOT_TOKEN", "")


def get_db_config() -> dict[str, str | None]:
    # При каждом подключении читаем актуальные значения из окружения.
    return {
        "host": os.getenv("DB_HOST"),
        "port": os.getenv("DB_PORT"),
        "dbname": os.getenv("DB_NAME"),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
    }
