from unittest.mock import patch

import psycopg

from backend.main import app
from backend.routers.auth import require_telegram_user


def test_database_check_hides_database_name(client):
    with patch("backend.main.get_connection") as connect:
        response = client.get("/health/db")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

        connect.side_effect = psycopg.OperationalError("test database offline")
        response = client.get("/health/db")
        assert response.status_code == 503
        assert response.json() == {"detail": "Database unavailable"}


def test_feed_engine_unavailable(client, monkeypatch):
    monkeypatch.setitem(
        app.dependency_overrides, require_telegram_user,
        lambda: {"id": 123, "username": "test_user"},
    )
    with (
        patch("backend.routers.feed.get_connection") as connect,
        patch("backend.routers.feed.get_feed_candidates", return_value=[{}]),
        patch("backend.routers.feed.get_music_engine"),
        patch("backend.routers.feed.select_feed_candidate", side_effect=RuntimeError("test")),
    ):
        conn = connect.return_value.__enter__.return_value
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = {"id": 1, "artist_counts": {"113": 1}}
        response = client.get("/api/v1/feed/next")
        assert response.status_code == 503
        assert response.json() == {"detail": "Music compatibility unavailable"}
