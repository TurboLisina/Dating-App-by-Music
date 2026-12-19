from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.routers import tracks


def test_musicbrainz(monkeypatch):
    recording, release = str(uuid4()), str(uuid4())
    data = {"recordings": [
        {"id": recording, "title": "Song", "artist-credit": [
            {"name": "А", "joinphrase": " & "}, {"artist": {"name": "Б"}}
        ], "releases": [{"id": release}]},
        {"id": "invalid"}, {"id": recording, "title": "Song", "artist-credit": []}
    ]}
    def fake_get(url, **kwargs):
        assert kwargs["params"]["limit"] == 10
        return httpx.Response(200, json=data, request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx, "get", fake_get)
    assert tracks.lookup(["song"]) == [
        dict(id=recording, title="Song", artist_name="А & Б", release_id=release)
    ]


def test_track_limit():
    with pytest.raises(ValidationError):
        tracks.Favorites(track_ids=[uuid4() for _ in range(9)])


def test_favorites_round_trip(monkeypatch):
    import os
    from contextlib import contextmanager

    if os.getenv("RUN_DB_TESTS") != "1":
        pytest.skip("Требуется dam_test")
    monkeypatch.setenv("DB_NAME", "dam_test")
    with tracks.get_connection() as conn, conn.transaction(force_rollback=True):
        assert conn.execute("SELECT current_database()").fetchone()[0] == "dam_test"
        telegram_id = 990009818
        conn.execute("INSERT INTO users (telegram_id) VALUES (%s)", (telegram_id,))
        conn.execute("UPDATE musicbrainz_limit SET next_request=now()")
        ids = [str(uuid4()) for _ in range(8)]
        label = uuid4().hex

        @contextmanager
        def db():
            yield conn

        monkeypatch.setattr(tracks, "get_connection", db)
        monkeypatch.setattr(tracks, "lookup", lambda words: [
            dict(id=i, title=label, artist_name="Test", release_id=None) for i in ids
        ])
        app = FastAPI()
        app.include_router(tracks.router)
        app.dependency_overrides[tracks.require_telegram_user] = lambda: {"id": telegram_id}
        with TestClient(app) as client:
            def save(values):
                return client.put("/music/favorite-tracks", json={"track_ids": values})

            result = client.get("/music/tracks/search", params={"q": label})
            assert result.status_code == 200 and len(result.json()) == 8
            assert [r["id"] for r in save(ids).json()] == ids
            assert save([ids[0]] * 2).status_code == 422
            assert save([str(uuid4())]).status_code == 422
            assert save(ids + [str(uuid4())]).status_code == 422
            assert [r["id"] for r in save(ids[::-1]).json()] == ids[::-1]
            assert save([]).json() == []
