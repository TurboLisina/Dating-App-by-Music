import psycopg

from backend.config import get_db_config


def get_connection() -> psycopg.Connection:
    # В блоке with транзакция фиксируется при успехе и откатывается при ошибке.
    return psycopg.connect(**get_db_config())
