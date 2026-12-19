import csv
import hashlib
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StrictInt

from backend import yandex_music
from backend.exportify import parse_exportify
from backend.database import get_connection
from backend.routers.auth import require_telegram_user
from music_engine import MusicEngine

router = APIRouter()

CATALOG_PATH = (
    Path(__file__).resolve().parents[2] / "music_engine" / "databases" / "dam_music.sqlite"
)
SEARCH_LIMIT = 20
MAX_TXT_SIZE = 5 * 1024 * 1024

_engine = None
_engine_lock = Lock()


@contextmanager
def get_music_engine():
    global _engine

    with _engine_lock:
        if _engine is None:
            _engine = MusicEngine(
                CATALOG_PATH.parent,
                check_same_thread=False,
                manifest_path=CATALOG_PATH.parent / "catalog_manifest.json"
            )

        yield _engine


class ArtistSelection(BaseModel):
    artist_ids: list[StrictInt] = Field(min_length=1, max_length=50)


# Общие функции работы с каталогом и пользовательскими профилями

@contextmanager
def open_catalog():
    """Открывает SQLite только для чтения и закрывает соединение после запроса."""
    try:
        with closing(sqlite3.connect(
            CATALOG_PATH.as_uri() + "?mode=ro", uri=True
        )) as conn:
            yield conn
    except sqlite3.Error as exc:
        raise HTTPException(503, "Music catalog unavailable") from exc


def get_music_user_id(conn, telegram_id, error_detail, *, lock=False):
    """Проверяет доступ пользователя; при записи блокирует его строку."""
    query = """
        SELECT id FROM users
        WHERE telegram_id = %s AND status IN (0, 1, 2)
    """
    if lock:
        query += " FOR UPDATE"

    owner = conn.execute(query, (telegram_id,)).fetchone()
    if owner is None:
        raise HTTPException(403, error_detail)

    return owner[0]


def save_music_profile(telegram_id, counts, total_tracks):
    # Блокировка пользователя, обновление профиля и сброс дизлайков
    # выполняются в одной транзакции PostgreSQL.
    with get_connection() as conn:
        user_id = get_music_user_id(
            conn, telegram_id, "Update unavailable", lock=True
        )

        previous = conn.execute(
            """
            SELECT artist_counts, revision
            FROM music_profiles
            WHERE user_id = %s
            """,
            (user_id,)
        ).fetchone()

        revision = 1 if previous is None else previous[1]

        # Ревизия меняется только при изменении агрегатов, а не порядка ID.
        if previous is not None and previous[0] != counts:
            revision += 1
            conn.execute(
                """
                DELETE FROM reactions
                WHERE reaction_type = 2
                    AND (sender_id = %s OR receiver_id = %s)
                """,
                (user_id, user_id)
            )

        # Новый источник полностью заменяет предыдущую статистику.
        conn.execute(
            """
            INSERT INTO music_profiles
                (user_id, artist_counts, total_tracks, revision)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id)
            DO UPDATE SET
                artist_counts = EXCLUDED.artist_counts,
                total_tracks = EXCLUDED.total_tracks,
                revision = EXCLUDED.revision,
                updated_at = NOW()
            """,
            (user_id, Jsonb(counts), total_tracks, revision)
        )

    return {
        "artist_counts": counts,
        "total_tracks": total_tracks,
        "revision": revision
    }


# Поиск и ручной выбор исполнителей

@router.get("/music/artists")
def search_artists(
    q: str = Query(min_length=1, max_length=100),
    user: dict = Depends(require_telegram_user)
):
    query = q.strip().lower()
    if not query:
        raise HTTPException(422, "Empty search query")

    with get_connection() as conn:
        get_music_user_id(conn, user["id"], "Search unavailable")

    # Символы %, _ и обратная косая черта должны искаться буквально.
    query = (
        query.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )

    with open_catalog() as conn:
        rows = conn.execute(
            """
            SELECT id, name FROM artists
            WHERE normalized_name LIKE ? ESCAPE '\\'
            ORDER BY normalized_name
            LIMIT ?
            """,
            (query + "%", SEARCH_LIMIT)
        ).fetchall()

    return [{"id": row[0], "name": row[1]} for row in rows]


@router.put("/music/artists")
def save_artists(
    selection: ArtistSelection,
    user: dict = Depends(require_telegram_user)
):
    artist_ids = selection.artist_ids

    if len(artist_ids) != len(set(artist_ids)):
        raise HTTPException(422, "Duplicate artist IDs")

    if any(not 0 < aid <= 2**63 - 1 for aid in artist_ids):
        raise HTTPException(422, "Invalid artist ID")

    # В SQL подставляются только placeholders, сами ID передаются параметрами.
    placeholders = ", ".join("?" for _ in artist_ids)
    with open_catalog() as conn:
        rows = conn.execute(
            f"SELECT id FROM artists WHERE id IN ({placeholders})",
            artist_ids
        ).fetchall()

    if len(rows) != len(artist_ids):
        raise HTTPException(422, "Unknown artist ID")

    # Ручной выбор: одинаковые веса, реальное количество треков неизвестно.
    counts = {str(aid): 1 for aid in artist_ids}
    return save_music_profile(user["id"], counts, None)


# Получение сохранённого музыкального профиля

@router.get("/music/profile")
def get_music_profile(user: dict = Depends(require_telegram_user)):
    with get_connection() as conn:
        user_id = get_music_user_id(conn, user["id"], "Profile unavailable")
        profile = conn.execute(
            """
            SELECT artist_counts, total_tracks, revision
            FROM music_profiles
            WHERE user_id = %s
            """,
            (user_id,)
        ).fetchone()

    if profile is None:
        return None

    counts, total_tracks, revision = profile
    artists = []

    # Имена берём из каталога, не дублируя их в PostgreSQL.
    with open_catalog() as conn:
        for artist_id, count in counts.items():
            result = conn.execute(
                "SELECT name FROM artists WHERE id = ?",
                (int(artist_id),)
            ).fetchone()

            if result is None:
                raise HTTPException(503, "Music catalog mismatch")

            artists.append({
                "id": int(artist_id),
                "name": result[0],
                "count": count
            })

    return {
        "artists": artists,
        "artist_counts": counts,
        "total_tracks": total_tracks,
        "revision": revision
    }


# Импорт музыкальной библиотеки из TXT

@router.post("/music/import")
def import_music(
    file: UploadFile,
    confirm: bool = Form(default=False),
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:
        get_music_user_id(conn, user["id"], "Import unavailable")

    if not (file.filename or "").lower().endswith(".txt"):
        raise HTTPException(415, "TXT file required")

    data = file.file.read(MAX_TXT_SIZE + 1)
    if len(data) > MAX_TXT_SIZE:
        raise HTTPException(413, "File is too large")

    # UTF-8-sig поддерживает обычный UTF-8 и файлы с BOM
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(422, "Invalid file encoding") from exc

    if not text.strip():
        raise HTTPException(422, "Empty file")

    # Используем общий экземпляр музыкального движка
    try:
        with get_music_engine() as engine:
            try:
                profile = engine.import_text(text)
            except ValueError as exc:
                raise HTTPException(
                    422, "No valid music profile"
                ) from exc
    except (OSError, ValueError, sqlite3.Error) as exc:
        raise HTTPException(
            503, "Music Engine unavailable"
        ) from exc

    return import_result(profile, user["id"], confirm)


class YandexImport(BaseModel):
    model_config = {"extra": "forbid"}

    url: str = Field(min_length=1, max_length=2048)
    confirm: bool = Field(default=False, strict=True)
    preview_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


@router.post("/music/import/yandex")
def import_yandex(
    data: YandexImport,
    user: dict = Depends(require_telegram_user)
):
    if os.getenv("YANDEX_MUSIC_IMPORT_ENABLED") != "1":
        raise HTTPException(503, "Yandex Music import disabled")
    if data.confirm and not data.preview_id:
        raise HTTPException(422, "Preview required")

    with get_connection() as conn:
        get_music_user_id(conn, user["id"], "Import unavailable")

    # Не удерживаем подключение PostgreSQL и блокировку движка во время загрузки.
    try:
        counts, stats = yandex_music.fetch_playlist(data.url)
    except yandex_music.PlaylistError as exc:
        raise HTTPException(422, str(exc)) from exc
    except yandex_music.ServiceError as exc:
        raise HTTPException(502, str(exc)) from exc

    return playlist_result(counts, stats, user, data.confirm, data.preview_id)


@router.post("/music/import/exportify")
def import_exportify(
    file: UploadFile,
    confirm: bool = Form(default=False),
    preview_id: str | None = Form(default=None),
    user: dict = Depends(require_telegram_user),
):
    if confirm and not preview_id:
        raise HTTPException(422, "Preview required")
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(415, "CSV file required")
    with get_connection() as conn:
        get_music_user_id(conn, user["id"], "Import unavailable")

    limit = 4 * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "File is too large")
    try:
        counts, stats = parse_exportify(data)
    except UnicodeDecodeError as exc:
        raise HTTPException(422, "Invalid file encoding") from exc
    except csv.Error as exc:
        raise HTTPException(422, "Invalid Exportify CSV") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return playlist_result(counts, stats, user, confirm, preview_id)


def playlist_result(counts, stats, user, confirm, expected_id):
    try:
        with get_music_engine() as engine:
            try:
                profile = engine.import_counts(counts)
            except ValueError as exc:
                raise HTTPException(422, "No known artists") from exc
    except (OSError, ValueError, sqlite3.Error) as exc:
        raise HTTPException(503, "Music Engine unavailable") from exc

    # Повторная загрузка при подтверждении не должна менять просмотренный результат.
    snapshot = [user["id"], profile.artist_counts, profile.total_tracks, stats]
    preview_id = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    if confirm and expected_id != preview_id:
        raise HTTPException(409, "Playlist changed, preview again")

    result = import_result(profile, user["id"], confirm)
    return {**result, **stats, "preview_id": preview_id}


def import_result(profile, telegram_id, confirm):
    counts = {str(aid): count for aid, count in profile.counts.items()}

    result = {
        "artist_counts": counts,
        "total_tracks": profile.total_tracks,
        "known_tracks": profile.known_tracks,
        "unknown_tracks": profile.total_tracks - profile.known_tracks,
        "duplicate_tracks": profile.duplicate_tracks,
        "invalid_lines": profile.invalid_lines,
        "ambiguous_lines": profile.ambiguous_lines,
        "saved": False
    }

    # Предпросмотр ничего не записывает. Сохраняем только после подтверждения.
    if confirm:
        saved = save_music_profile(telegram_id, counts, profile.total_tracks)
        result["revision"] = saved["revision"]
        result["saved"] = True

    return result
