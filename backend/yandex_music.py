"""Импорт публичных плейлистов Яндекс Музыки без доступа к аккаунту."""
import json
import re
import unicodedata
from collections import Counter
from urllib.parse import quote, urlsplit

import httpx


class PlaylistError(ValueError):
    """Ссылка или плейлист не подходят для импорта."""


class ServiceError(Exception):
    """Сервис не ответил или вернул некорректный ответ."""


API = "https://api.music.yandex.net"
HOSTS = {"music.yandex.ru", "music.yandex.com", "music.yandex.kz", "music.yandex.by"}
MAX_BYTES = 16 * 1024 * 1024
MAX_TRACKS = 20000


def endpoint_for(link):
    """Формируем адрес на фиксированном хосте, параметры ссылки не пересылаем."""
    try:
        url = urlsplit(link.strip())
        if (url.scheme != "https" or url.netloc.lower() not in HOSTS or url.port is not None
                or url.username is not None or url.password is not None):
            raise PlaylistError("Use a direct HTTPS Yandex Music playlist URL")
    except ValueError as exc:
        raise PlaylistError("Invalid Yandex Music playlist URL") from exc
    path = url.path.rstrip("/")
    old = re.fullmatch(r"/users/([A-Za-z0-9_.@-]{1,128})/playlists/([0-9]{1,20})", path)
    if old and old[1] not in {".", ".."}:
        return f"{API}/users/{quote(old[1], safe='')}/playlists/{old[2]}"
    new = re.fullmatch(r"/playlists/([A-Za-z0-9_.-]{1,128})", path)
    if new and new[1] not in {".", ".."}:
        return f"{API}/playlist/{quote(new[1], safe='')}"
    raise PlaylistError("Unsupported playlist link; open it in a browser and copy the direct URL")


def request_json(endpoint):
    try:
        with httpx.stream(
            "GET", endpoint, follow_redirects=False, timeout=12,
            headers={"Accept": "application/json", "Accept-Encoding": "identity"}
        ) as response:
            if response.status_code in (401, 403, 404):
                raise PlaylistError("Playlist unavailable or private")
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity") != "identity":
                raise ServiceError("Unexpected response encoding")
            raw = bytearray()
            for chunk in response.iter_bytes():
                if len(raw) + len(chunk) > MAX_BYTES:
                    raise PlaylistError("Playlist exceeds the size limit")
                raw.extend(chunk)
    except httpx.TimeoutException:
        raise ServiceError("Yandex Music timeout") from None
    except httpx.HTTPError:
        raise ServiceError("Yandex Music unavailable") from None

    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        raise ServiceError("Invalid Yandex Music response") from None


def decode_playlist(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("result"), dict):
        raise ServiceError("Unexpected playlist response")
    playlist = payload["result"]
    if playlist.get("visibility") != "public":
        raise PlaylistError("Only explicitly public playlists are supported")
    entries = playlist.get("tracks")
    total = playlist.get("trackCount")
    if (not isinstance(entries, list) or type(total) is not int
            or total != len(entries) or not 0 < total <= MAX_TRACKS):
        raise PlaylistError("Playlist is empty, incomplete or exceeds the track limit")
    counts = Counter()
    seen = set()
    collaborations = 0
    for entry in entries:
        t = entry.get("track") if isinstance(entry, dict) else None
        if not isinstance(t, dict):
            raise PlaylistError("Playlist has missing track metadata; partial import refused")
        title, artists, track_id = t.get("title"), t.get("artists"), t.get("id")
        if not isinstance(title, str) or not title.strip() or not isinstance(artists, list) or not artists:
            raise PlaylistError("Incomplete track metadata")
        names = set()
        for artist in artists:
            name = artist.get("name") if isinstance(artist, dict) else None
            if not isinstance(name, str) or not name.strip():
                raise PlaylistError("Incomplete artist metadata")
            names.add(unicodedata.normalize("NFC", name).strip().lower())
        if not isinstance(track_id, (str, int)) or isinstance(track_id, bool) or not str(track_id).strip():
            raise PlaylistError("Missing track identity")
        # Каждый уникальный трек даёт +1 каждому его исполнителю.
        key = str(track_id).strip()
        if key not in seen:
            seen.add(key)
            counts.update(names)
            collaborations += len(names) > 1

    return dict(counts), {
        "unique_tracks": len(seen),
        "duplicate_tracks": total - len(seen),
        "collaborations": collaborations,
    }


def fetch_playlist(link):
    return decode_playlist(request_json(endpoint_for(link)))
