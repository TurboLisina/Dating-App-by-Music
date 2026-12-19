import os
import logging
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()
from pydantic import BaseModel, Field, StrictInt

from backend.database import get_connection
from backend.routers.auth import require_telegram_user
from backend.routers.feed import get_feed_candidates
from backend.routers.matches import get_match_candidates

router = APIRouter()

MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_PIXELS = 20_000_000
MAX_PHOTOS = 6


def get_storage_root():
    default = Path(__file__).resolve().parents[2] / "storage" / "photos"
    return Path(os.getenv("MEDIA_ROOT", str(default)))


def save_photo(storage_key, image):
    if os.getenv("MEDIA_STORAGE") == "blob":
        from vercel.blob import sync as blob

        buffer = BytesIO()
        image.save(buffer, format="WEBP", quality=85)

        blob.put_blob(
            storage_key,
            buffer.getvalue(),
            access="private",
            content_type="image/webp"
        )
    else:
        path = get_storage_root() / storage_key
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path, format="WEBP", quality=85)


def read_photo(storage_key):
    if os.getenv("MEDIA_STORAGE") == "blob":
        from vercel.blob import sync as blob
        from vercel.blob.errors import BlobNotFoundError

        try:
            return blob.get_blob(
                storage_key, access="private"
            ).body
        except BlobNotFoundError as exc:
            raise FileNotFoundError(storage_key) from exc

    return (get_storage_root() / storage_key).read_bytes()


def remove_photo(storage_key):
    if os.getenv("MEDIA_STORAGE") == "blob":
        from vercel.blob import sync as blob

        blob.delete_blob(storage_key)
    else:
        path = get_storage_root() / storage_key
        path.unlink(missing_ok=True)


def get_media_owner(conn, user):
    owner = conn.execute(
        """
        SELECT id, status,
            EXTRACT(YEAR FROM AGE(
                CURRENT_DATE, birth_date
            ))::int
        FROM users
        WHERE telegram_id = %s
            AND status IN (0, 1, 2)
        FOR UPDATE
        """,
        (user["id"],)
    ).fetchone()

    if owner is None:
        raise HTTPException(403, "Media update unavailable")

    user_id, status, age = owner

    if status in (1, 2):
        username = user.get("username")

        if (
            age is None
            or age < 18
            or not isinstance(username, str)
            or not username.strip()
        ):
            raise HTTPException(403, "Media update unavailable")

    return user_id, status


@router.post("/media", status_code=201)
def upload_photo(
    file: UploadFile,
    user: dict = Depends(require_telegram_user)
):
    # Проверяем размер файла
    data = file.file.read(MAX_FILE_SIZE + 1)
    logger = logging.getLogger("uvicorn.error")
    logger.info("Photo upload: bytes=%s mime=%s", len(data), file.content_type)

    if len(data) > MAX_FILE_SIZE:
        raise HTTPException(413, "File is too large")

    # Проверяем и обрабатываем изображение
    try:
        with Image.open(BytesIO(data)) as source:

            logger.info("Photo decoded: format=%s size=%sx%s", source.format, source.width, source.height)
            if source.format not in ("JPEG", "PNG", "WEBP", "HEIF", "AVIF"):
                raise HTTPException(415, "Unsupported image format")

            if source.width * source.height > MAX_PIXELS:
                raise HTTPException(413, "Image is too large")

            if getattr(source, "n_frames", 1) != 1:
                raise HTTPException(415, "Animation is not supported")

            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1600, 1600))
            image.info.clear()

    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(415, "Invalid image")

    storage_key = None

    try:
        with get_connection() as conn:

            # Проверяем пользователя и блокируем строку
            user_id, _ = get_media_owner(conn, user)
            logger.info("Photo storage: user_id=%s", user_id)

            # Проверяем занятые позиции фотографий
            rows = conn.execute(
                """
                SELECT position FROM user_media
                WHERE user_id = %s
                """,
                (user_id,)
            ).fetchall()

            occupied = {row[0] for row in rows}

            if len(occupied) >= MAX_PHOTOS:
                raise HTTPException(409, "Maximum 6 photos")

            position = next(
                p for p in range(1, MAX_PHOTOS + 1)
                if p not in occupied
            )

            # Формируем уникальный ключ фотографии
            storage_key = f"{user_id}/{uuid4().hex}.webp"

            save_photo(storage_key, image)

            # Записываем информацию в PostgreSQL
            result = conn.execute(
                """
                INSERT INTO user_media
                    (user_id, storage_key, position)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (user_id, storage_key, position)
            ).fetchone()

    except Exception:
        logger.exception("Photo storage failed")
        if storage_key is not None:
            try:
                remove_photo(storage_key)
            except Exception:
                import logging

                logging.exception("Photo cleanup failed")
        raise

    return {
        "id": result[0],
        "position": position
    }


@router.get("/media/{media_id}")
def get_photo(
    media_id: int,
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:

        # Получаем пользователя, запрашивающего фотографию
        viewer = conn.execute(
            """
            SELECT id, status
            FROM users
            WHERE telegram_id = %s
            """,
            (user["id"],)
        ).fetchone()

        if viewer is None or viewer[1] not in (0, 1, 2):
            raise HTTPException(404, "Photo not found")

        viewer_id, viewer_status = viewer

        # Получаем фотографию и её владельца
        result = conn.execute(
            """
            SELECT storage_key, user_id
            FROM user_media
            WHERE id = %s
            """,
            (media_id,)
        ).fetchone()

        if result is None:
            raise HTTPException(404, "Photo not found")

        storage_key, owner_id = result

        # Если фотография чужая, проверяем право доступа
        if viewer_id != owner_id:
            username = user.get("username")

            if (
                viewer_status not in (1, 2)
                or not isinstance(username, str)
                or not username.strip()
            ):
                raise HTTPException(404, "Photo not found")

            # Проверяем наличие взаимной симпатии
            match = get_match_candidates(
                conn, viewer_id, owner_id
            )

            if match:
                adult = conn.execute(
                    """
                    SELECT 1 FROM users
                    WHERE id = %s
                        AND status IN (1, 2)
                        AND EXTRACT(YEAR FROM AGE(
                            CURRENT_DATE, birth_date
                        )) >= 18
                    """,
                    (viewer_id,)
                ).fetchone()

                if adult is None:
                    raise HTTPException(404, "Photo not found")

            else:
                # Если мэтча нет, проверяем правила ленты
                candidates = get_feed_candidates(
                    conn, viewer_id, owner_id
                )

                if not candidates:
                    raise HTTPException(404, "Photo not found")

    try:
        data = read_photo(storage_key)
    except FileNotFoundError:
        raise HTTPException(404, "Photo file not found")

    return Response(
        content=data,
        media_type="image/webp",
        headers={"Cache-Control": "no-store"}
    )


@router.delete("/media/{media_id}", status_code=204)
def delete_photo(
    media_id: int,
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:
        # Проверяем владельца анкеты
        user_id, status = get_media_owner(conn, user)

        # Удаляем запись о фотографии
        result = conn.execute(
            """
            DELETE FROM user_media
            WHERE id = %s AND user_id = %s
            RETURNING storage_key
            """,
            (media_id, user_id)
        ).fetchone()

        if result is None:
            raise HTTPException(404, "Photo not found")

        # Получаем оставшиеся фотографии
        rows = conn.execute(
            """
            SELECT id FROM user_media
            WHERE user_id = %s
            ORDER BY position
            """,
            (user_id,)
        ).fetchall()

        # Запрещаем удалять последнее фото опубликованной анкеты
        if status in (1, 2) and not rows:
            raise HTTPException(
                409, "At least one photo required"
            )

        # Обновляем позиции
        for position, row in enumerate(rows, start=1):
            conn.execute(
                """
                UPDATE user_media
                SET position = %s
                WHERE id = %s
                """,
                (position, row[0])
            )

    # Удаляем файл из хранилища после фиксации транзакции
    remove_photo(result[0])

    return Response(status_code=204)


class MediaOrder(BaseModel):
    media_ids: list[StrictInt] = Field(
        min_length=1, max_length=6
    )


@router.put("/media/order", status_code=204)
def update_media_order(
    order: MediaOrder,
    user: dict = Depends(require_telegram_user)
):
    with get_connection() as conn:

        # Проверяем владельца анкеты
        user_id, _ = get_media_owner(conn, user)

        # Получаем фотографии пользователя
        rows = conn.execute(
            """
            SELECT id, storage_key
            FROM user_media
            WHERE user_id = %s
            """,
            (user_id,)
        ).fetchall()

        photos = dict(rows)

        # Проверяем правильность переданных ID
        if (
            len(order.media_ids) != len(photos)
            or set(order.media_ids) != set(photos)
        ):
            raise HTTPException(422, "Invalid media order")

        # Удаляем старые записи
        conn.execute(
            "DELETE FROM user_media WHERE user_id = %s",
            (user_id,)
        )

        # Восстанавливаем записи в новом порядке
        for position, media_id in enumerate(
            order.media_ids, start=1
        ):
            conn.execute(
                """
                INSERT INTO user_media
                    (id, user_id, storage_key, position)
                OVERRIDING SYSTEM VALUE
                VALUES (%s, %s, %s, %s)
                """,
                (
                    media_id,
                    user_id,
                    photos[media_id],
                    position
                )
            )

    return Response(status_code=204)


def photo_exists(storage_key):
    if os.getenv("MEDIA_STORAGE") == "blob":
        try:
            read_photo(storage_key)
            return True
        except FileNotFoundError:
            return False

    return (get_storage_root() / storage_key).is_file()
