import re
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from backend.database import get_connection
from backend.routers.auth import require_telegram_user

router = APIRouter(prefix="/music")
SEARCH_URL = "https://musicbrainz.org/ws/2/recording/"
HEADERS = {"User-Agent": "DAM/2.0 (https://github.com/TurboLisina/Dating-App-by-Music)"}


class Favorites(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[UUID] = Field(max_length=8)


def parse_recordings(data):
    tracks = {}
    for item in data["recordings"]:
        try:
            key = str(UUID(item["id"]))
            title = item["title"].strip()
            artist = "".join(
                (part.get("name") or part["artist"]["name"]) + part.get("joinphrase", "")
                for part in item["artist-credit"]
            ).strip()
            releases = [r for r in item.get("releases", []) if r.get("id")]
            release = next((r for r in releases if r.get("status") == "Official"),
                           releases[0] if releases else None)
            release_id = str(UUID(release["id"])) if release else None
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if key not in tracks and title and artist:
            tracks[key] = dict(id=key, title=title, artist_name=artist, release_id=release_id)
    return list(tracks.values())[:10]


def lookup(words):
    # В запрос попадают только слова, без операторов Lucene.
    query = " AND ".join(f'(recording:"{w}" OR artist:"{w}")' for w in words)
    try:
        response = httpx.get(SEARCH_URL, headers=HEADERS, timeout=6,
                             params={"query": query, "fmt": "json", "limit": 10})
        response.raise_for_status()
        return parse_recordings(response.json())
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        raise HTTPException(503, "MusicBrainz unavailable") from exc


@router.get("/tracks/search")
def search_tracks(q: str = Query(min_length=2, max_length=100),
                  user: dict = Depends(require_telegram_user)):
    words = re.findall(r"\w+", q.casefold())
    if not words or len("".join(words)) < 2:
        raise HTTPException(422, "Invalid query")
    with get_connection() as conn:
        if not conn.execute(
            "SELECT 1 FROM users WHERE telegram_id=%s AND status IN (0,1,2)",
            (user["id"],)
        ).fetchone():
            raise HTTPException(403, "Profile unavailable")
        cached = conn.execute(
            """SELECT id, title, artist_name, release_id FROM tracks
               WHERE lower(title || ' ' || artist_name) LIKE ALL (%s::text[])
               ORDER BY title, id LIMIT 10""",
            (["%" + w.replace("_", "\\_") + "%" for w in words],)
        ).fetchall()
        local = [dict(zip(("id", "title", "artist_name", "release_id"), row)) for row in cached]
        if len(local) == 10:
            return local
        if not conn.execute(
            """UPDATE musicbrainz_limit SET next_request=clock_timestamp()+interval '1100 ms'
               WHERE singleton AND next_request <= clock_timestamp() RETURNING singleton"""
        ).fetchone():
            if local:
                return local
            raise HTTPException(429, "Retry search", headers={"Retry-After": "2"})

    # Не держим транзакцию во время сетевого запроса.
    try:
        found = lookup(words)
    except HTTPException:
        if local:
            return local
        raise
    if found:
        with get_connection() as conn, conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO tracks (id,title,artist_name,release_id)
                   VALUES (%(id)s,%(title)s,%(artist_name)s,%(release_id)s)
                   ON CONFLICT (id) DO UPDATE SET title=excluded.title,
                   artist_name=excluded.artist_name,
                   release_id=coalesce(tracks.release_id,excluded.release_id)
                   """,
                sorted(found, key=lambda t: t["id"])
            )
    ids = {t["id"] for t in found}
    return (found + [t for t in local if str(t["id"]) not in ids])[:10]


@router.put("/favorite-tracks")
def save_tracks(body: Favorites, user: dict = Depends(require_telegram_user)):
    ids = body.track_ids
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Duplicate track")
    with get_connection() as conn:
        owner = conn.execute(
            """SELECT id FROM users WHERE telegram_id=%s
               AND status IN (0,1,2) FOR UPDATE""", (user["id"],)
        ).fetchone()
        if not owner:
            raise HTTPException(403, "Profile unavailable")
        if conn.execute("SELECT count(*) FROM tracks WHERE id=ANY(%s::uuid[])",
                        (ids,)).fetchone()[0] != len(ids):
            raise HTTPException(422, "Unknown track")
        conn.execute("DELETE FROM user_favorite_tracks WHERE user_id=%s", owner)
        conn.execute(
            """INSERT INTO user_favorite_tracks (user_id,track_id,position)
               SELECT %s,id,pos FROM unnest(%s::uuid[]) WITH ORDINALITY AS t(id,pos)""",
            (owner[0], ids)
        )
        conn.execute("UPDATE users SET favorite_tracks='[]', updated_at=now() WHERE id=%s", owner)
        return conn.execute("SELECT dam_favorites(%s, NULL)", owner).fetchone()[0]
