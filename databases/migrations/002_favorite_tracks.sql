BEGIN;
-- id = MusicBrainz recording MBID. Один трек может выходить на разных релизах.
CREATE TABLE IF NOT EXISTS tracks (
    id UUID PRIMARY KEY,
    title TEXT NOT NULL CHECK (btrim(title) <> ''),
    artist_name TEXT NOT NULL CHECK (btrim(artist_name) <> ''),
    release_id UUID
);

CREATE TABLE IF NOT EXISTS user_favorite_tracks (
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    track_id UUID REFERENCES tracks(id),
    position SMALLINT NOT NULL CHECK (position BETWEEN 1 AND 8),
    PRIMARY KEY (user_id, track_id),
    UNIQUE (user_id, position)
);

-- Один общий лимит на все экземпляры FastAPI в Vercel.
CREATE TABLE IF NOT EXISTS musicbrainz_limit (
    singleton BOOLEAN PRIMARY KEY CHECK (singleton),
    next_request TIMESTAMPTZ NOT NULL
);
INSERT INTO musicbrainz_limit VALUES (true, now()) ON CONFLICT DO NOTHING;

-- Сохраняем старые списки R1 до первого явного сохранения владельцем.
CREATE OR REPLACE FUNCTION dam_favorites(owner_id bigint, legacy jsonb)
RETURNS jsonb LANGUAGE sql STABLE AS $$
    SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY f.position), legacy, '[]'::jsonb)
    FROM user_favorite_tracks f JOIN tracks t ON t.id = f.track_id
    WHERE f.user_id = owner_id
$$;
COMMIT;
