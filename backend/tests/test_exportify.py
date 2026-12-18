from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.exportify import parse_exportify
from backend.routers import music

DATA = ('\ufeffTrack URI,Track Name,Artist Name(s)\r\n'
        'spotify:track:1,"A, B","Миша;Tyler, The Creator"\r\n'
        'spotify:track:1,A,Миша\r\n'
        'spotify:track:2,B,Миша\r\n').encode()


def test_exportify_counts():
    counts, stats = parse_exportify(DATA)
    assert counts == {"Миша": 2, "Tyler, The Creator": 1}
    assert stats == {"skipped_tracks": 0, "unique_tracks": 2, "duplicate_tracks": 1, "collaborations": 1}


@pytest.mark.parametrize("data", [
    b"", b"\xff", b"Track URI,Artist Name(s)\n", b"a,b\n1,2",
    b"Track URI,Artist Name(s)\nspotify:local:1,A",
    b"Track URI,Artist Name(s)\nspotify:track:1,",
])
def test_exportify_invalid(data):
    with pytest.raises(ValueError):
        parse_exportify(data)


def test_exportify_confirmation(monkeypatch):
    app = FastAPI()
    app.include_router(music.router)
    app.dependency_overrides[music.require_telegram_user] = lambda: {"id": 42}
    monkeypatch.setattr(music, "get_connection", nullcontext)
    monkeypatch.setattr(music, "get_music_user_id", lambda *args: 1)
    engine = Mock()
    engine.import_counts.return_value = SimpleNamespace(
        artist_counts=((9, 2),), counts={9: 2}, total_tracks=3, known_tracks=2,
        duplicate_tracks=0, invalid_lines=0, ambiguous_lines=0,
    )
    monkeypatch.setattr(music, "get_music_engine", lambda: nullcontext(engine))
    save = Mock(return_value={"revision": 1})
    monkeypatch.setattr(music, "save_music_profile", save)
    with TestClient(app) as client:
        def post(data=DATA, **fields):
            return client.post("/music/import/exportify", data=fields,
                               files={"file": ("tracks.csv", data, "text/csv")})

        preview = post().json()
        assert preview["saved"] is False
        assert preview["unknown_tracks"] == 1
        assert post(confirm=True).status_code == 422
        fields = {"confirm": True, "preview_id": preview["preview_id"]}
        assert post(DATA.splitlines(keepends=True)[0] + DATA.splitlines()[1], **fields).status_code == 409
        assert post(b"x" * (4 * 1024 * 1024 + 1)).status_code == 413
        save.assert_not_called()
        assert post(**fields).json()["saved"] is True
        save.assert_called_once_with(42, {"9": 2}, 3)


def test_broken_label_and_invalid_rows():
    counts, stats = parse_exportify(
        b'Track URI,Artist Name(s),Record Label\n'
        b'spotify:track:1,"A;B",""Label" , Records"\n'
        b'spotify:local:2,B,Records\n'
        b'spotify:track:3,,Records\n'
        b'spotify:track:4,C,Records\n'
    )
    assert counts == {"A": 1, "B": 1, "C": 1}
    assert stats["skipped_tracks"] == 2


def test_over_20000_rows():
    data = "Track URI,Artist Name(s)\n" + "".join(
        f"spotify:track:{i},A\n" for i in range(20001)
    )
    assert parse_exportify(data.encode())[0] == {"A": 20001}
