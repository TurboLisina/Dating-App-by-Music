import psycopg

from backend.config import get_db_config


# Открываем отдельное соединение с PostgreSQL фиксирует изменения при успехе и откатывает их при исключении
def get_connection() -> psycopg.Connection:
    return psycopg.connect(**get_db_config())
