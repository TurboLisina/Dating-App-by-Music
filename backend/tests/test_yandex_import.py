from contextlib import nullcontext
from unittest.mock import MagicMock, Mock

import httpx
import pytest

from backend import yandex_music as ym
from backend.main import app
from backend.routers import music
from music_engine import MusicEngine
from music_engine.music_compatibility import MusicModel

PATH = "/api/v1/music/import/yandex"
LINK = "https://music.yandex.ru/playlists/lk.abc-123"


def track(number, *names):
    return {"track": {"id": number, "title": "Song", "artists": [
        {"name": name} for name in names
    ]}}


@pytest.fixture
def playlist():
    song = track(1, "A", "B", " b ")
    return {"result": {
        "visibility": "public", "trackCount": 3,
        "tracks": [song, song, track(2, "A", "Unknown")]
    }}


@pytest.fixture
def setup_import(monkeypatch, playlist):
    monkeypatch.setenv("YANDEX_MUSIC_IMPORT_ENABLED", "1")
    monkeypatch.setitem(app.dependency_overrides, music.require_telegram_user,
                        lambda: {"id": 123})
    monkeypatch.setattr(music, "get_connection", MagicMock())
    monkeypatch.setattr(ym, "request_json", Mock(return_value=playlist))

    # Используем настоящие методы импорта на небольшом каталоге в памяти.
    model = MusicModel.__new__(MusicModel)
    model.ids = {"a": 7, "b": 8}
    model.names = {7: "A", 8: "B"}
    engine = MusicEngine.__new__(MusicEngine)
    engine._closed = False
    engine._model = model
    engine.catalog_id = "test"
    monkeypatch.setattr(music, "get_music_engine", lambda: nullcontext(engine))
    save = Mock(return_value={"revision": 2})
    monkeypatch.setattr(music, "save_music_profile", save)
    return save


def test_links():
    assert ym.endpoint_for(LINK) == ym.API + "/playlist/lk.abc-123"
    link = "https://music.yandex.ru/users/test/playlists/3?utm_source=x"
    assert ym.endpoint_for(link) == ym.API + "/users/test/playlists/3"


@pytest.mark.parametrize("link", [
    "http://music.yandex.ru/playlists/x", "https://music.yandex.ru.evil.org/playlists/x",
    "https://evil.org@music.yandex.ru/playlists/x", LINK + "/..",
    "https://music.yandex.ru:443/playlists/x", "https://music.yandex.ru/playlists/%2e%2e",
])
def test_bad_link(link):
    with pytest.raises(ym.PlaylistError):
        ym.endpoint_for(link)


def test_no_auth(client):
    assert client.post(PATH, json={"url": LINK}).status_code == 401


def test_disabled(client, setup_import, monkeypatch):
    monkeypatch.delenv("YANDEX_MUSIC_IMPORT_ENABLED")
    assert client.post(PATH, json={"url": LINK}).status_code == 503
    ym.request_json.assert_not_called()


def test_preview_and_confirm(client, setup_import):
    result = client.post(PATH, json={"url": LINK}).json()
    assert result["artist_counts"] == {"7": 2, "8": 1}
    assert result["unique_tracks"] == 2 and result["duplicate_tracks"] == 1
    assert result["total_tracks"] == 4 and result["known_tracks"] == 3
    assert result["unknown_tracks"] == 1 and not result["saved"]
    setup_import.assert_not_called()
    data = {"url": LINK, "confirm": True, "preview_id": result["preview_id"]}
    saved = client.post(PATH, json=data).json()
    assert saved["saved"] and saved["revision"] == 2
    setup_import.assert_called_once_with(123, {"7": 2, "8": 1}, 4)


def test_changed_playlist(client, setup_import, playlist):
    preview = client.post(PATH, json={"url": LINK}).json()
    playlist["result"]["tracks"][2] = track(3, "B")
    data = {"url": LINK, "confirm": True, "preview_id": preview["preview_id"]}
    assert client.post(PATH, json=data).status_code == 409
    setup_import.assert_not_called()


@pytest.mark.parametrize("change", [
    {"visibility": "private"}, {"trackCount": 4}, {"trackCount": 0, "tracks": []},
    {"trackCount": 1, "tracks": [{}]}, {"trackCount": 1, "tracks": [track(1, "Z")]},
])
def test_rejected_import(client, setup_import, playlist, change):
    playlist["result"].update(change)
    data = {"url": LINK, "confirm": True, "preview_id": "0" * 64}
    assert client.post(PATH, json=data).status_code == 422
    setup_import.assert_not_called()


def test_no_redirect(monkeypatch):
    response = httpx.Response(302, request=httpx.Request("GET", ym.API),
                              headers={"Location": "https://example.org"})
    send = Mock(return_value=nullcontext(response))
    monkeypatch.setattr(httpx, "stream", send)
    with pytest.raises(ym.ServiceError):
        ym.fetch_playlist(LINK)
    assert send.call_args.kwargs["follow_redirects"] is False


def test_response_limits(monkeypatch, playlist):
    def stream(*args, **kwargs):
        return nullcontext(httpx.Response(
            200, json=playlist, request=httpx.Request("GET", ym.API)
        ))

    monkeypatch.setattr(httpx, "stream", stream)
    assert ym.fetch_playlist(LINK)[1]["unique_tracks"] == 2
    monkeypatch.setattr(ym, "MAX_BYTES", 10)
    with pytest.raises(ym.PlaylistError):
        ym.fetch_playlist(LINK)


def test_service_error(client, setup_import):
    ym.request_json.side_effect = ym.ServiceError("Unavailable")
    assert client.post(PATH, json={"url": LINK}).status_code == 502
    setup_import.assert_not_called()


def test_txt_still_saves(client, setup_import):
    response = client.post(
        "/api/v1/music/import", files={"file": ("tracks.txt", b"A - Song")},
        data={"confirm": "true"}
    )
    assert response.json()["saved"]
    setup_import.assert_called_once_with(123, {"7": 1}, 1)
    ym.request_json.assert_not_called()
