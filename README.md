# DAM — Dating App by Music

Telegram Mini App для знакомств по музыкальным вкусам. Пользователь выбирает исполнителей или загружает TXT, заполняет анкету и задаёт фильтры. Лента ранжирует подходящие анкеты по музыкальной совместимости. Контакт в Telegram доступен после взаимного лайка.

## Локальный запуск API

Нужны Python 3.12, PostgreSQL с подготовленной схемой R1 и заполненным справочником городов, а также музыкальный каталог. Приложение не создаёт таблицы при старте.

В PowerShell из корня проекта выполните

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
```

Создайте локальный файл `.env` в корне. Заполните значения для своей базы и тестового бота. Секреты храните только на сервере и в локальном окружении.

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=dam
DB_USER=
DB_PASSWORD=
BOT_TOKEN=
WEBHOOK_SECRET=
```

По умолчанию фото сохраняются в `storage/photos`. Для приватного Vercel Blob нужны `MEDIA_STORAGE=blob`, `BLOB_READ_WRITE_TOKEN` и пакет `vercel-blob` из `pyproject.toml`. Для удалённой базы настройте TLS согласно требованиям провайдера.

```powershell
python -m uvicorn backend.main:app --reload
```

- [Swagger UI](http://127.0.0.1:8000/docs) показывает методы и модели запросов.
- [Проверка сервера](http://127.0.0.1:8000/health) и [проверка PostgreSQL](http://127.0.0.1:8000/health/db) при успехе возвращают `{"status":"ok"}`.
- Клиент вызывает `/api/v1/auth` методом POST, затем `/api/v1/registration` методом GET. На каждый пользовательский запрос передаёт заголовок `Authorization: tma <Telegram.WebApp.initData>`. Сервер проверяет подпись и срок действия в один час.
- Вебхук `POST /api/v1/telegram/webhook` проверяет заголовок `X-Telegram-Bot-Api-Secret-Token` по `WEBHOOK_SECRET`.

## Лента R1

Для публикации нужны возраст от 18 лет, username в Telegram, заполненная анкета, фото, музыкальный профиль и фильтры. Лента учитывает возраст и пол в обе стороны. Входящий лайк имеет приоритет и позволяет показать анкету из другого города. Затем идут обычные анкеты по совместимости, в конце — отложенные.

`GET /api/v1/feed/next` возвращает одну анкету или `null`. Чтобы перейти дальше, клиент отправляет `POST /api/v1/reactions` с внутренним `receiver_id` и `reaction_type`. Значение 1 означает лайк, 2 — дизлайк, 3 — отложить. После реакции клиент снова запрашивает ленту.

## Данные

В `backend/routers` находятся обработчики API, в `music_engine` — импорт и расчёт совместимости. В `databases` нужны четыре файла SQLite и соответствующий им `catalog_manifest.json`.

| Файл | Содержимое |
| --- | --- |
| `dam_music.sqlite` | Исполнители и связи между ними |
| `dam_artist_distances.sqlite` | Расстояния между исполнителями и привязка жанров |
| `dam_genres.sqlite` | Справочник жанров и связи между ними |
| `dam_genre_distances.sqlite` | Матрица расстояний между жанрами |

После обновления каталога выполните `python build_catalog_manifest.py` и публикуйте проверенные базы вместе с обновлённым манифестом.

### Связи таблиц PostgreSQL

```mermaid
erDiagram
    cities |o--o{ users : "город анкеты"
    cities |o--o{ users : "город поиска"
    users ||--o{ user_media : "фотографии"
    users ||--o| music_profiles : "музыка"
    users ||--o{ reactions : "отправитель"
    users ||--o{ reactions : "получатель"
    users ||--o{ matches : "участник A"
    users ||--o{ matches : "участник B"
    cities {
        int id PK
        text name
    }
    users {
        bigint id PK
        bigint telegram_id UK
        int city_id FK
        int preferred_city_id FK
        smallint status
    }
    user_media {
        bigint id PK
        bigint user_id FK
        text storage_key UK
        smallint position
    }
    music_profiles {
        bigint user_id PK, FK
        jsonb artist_counts
        int revision
    }
    reactions {
        bigint sender_id PK, FK
        bigint receiver_id PK, FK
        smallint reaction_type
    }
    matches {
        bigint user_a_id PK, FK
        bigint user_b_id PK, FK
    }
```

Диаграмма показывает ключи и основные поля. Реакция направленная. Во взаимной симпатии меньший ID всегда идёт первым, поэтому пара хранится один раз. Удаление пользователя каскадно удаляет его связанные записи. Файлы фотографий удаляются отдельно.

## Тесты

Выполните `python -m pytest -q`. Для тестов с PostgreSQL подготовьте отдельную локальную базу `dam_test` со схемой R1. Проверьте, что `DB_HOST` и учётная запись указывают на тестовый сервер. Тесты создают и удаляют данные.

```powershell
$env:RUN_DB_TESTS = "1"
python -m pytest -q
Remove-Item Env:RUN_DB_TESTS
```
