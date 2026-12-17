import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


def validate_init_data(init_data: str, bot_token: str) -> dict:
    """Проверяет авторизационные данные Telegram."""

    # Разбираем полученные параметры
    pairs = parse_qsl(init_data, strict_parsing=True)
    data = dict(pairs)

    # В словаре одинаковые ключи объединяются. Так обнаруживаем дубли в initData
    if len(pairs) != len(data):
        raise ValueError("Повторяющиеся параметры")

    received_hash = data.pop("hash", "")

    if not received_hash or not bot_token:
        raise ValueError("Отсутствует подпись или токен")

    check_string = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))

    # Формируем секретный ключ
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()

    # Вычисляем ожидаемую подпись
    expected_hash = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_hash.encode(), received_hash.encode()):
        raise ValueError("Неверная подпись")

    # Проверяем срок действия авторизации
    auth_date = int(data.get("auth_date", "0"))
    age = time.time() - auth_date

    if age < 0 or age > 3600:
        raise ValueError("Недействительная дата авторизации")

    user = json.loads(data.get("user", "{}"))

    if not isinstance(user, dict):
        raise ValueError("Некорректные данные пользователя")

    if type(user.get("id")) is not int or user["id"] <= 0:
        raise ValueError("Некорректный Telegram ID")

    return user
