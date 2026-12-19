-- Для dam_test после 002_favorite_tracks.sql. Изменения откатываются.
BEGIN;
DO $$
DECLARE
    owner_id bigint;
    track_ids uuid[];
BEGIN
    IF current_database() <> 'dam_test' THEN
        RAISE EXCEPTION 'Use dam_test';
    END IF;
    INSERT INTO users (telegram_id) VALUES (990009819) RETURNING id INTO owner_id;
    SELECT array_agg(gen_random_uuid()) INTO track_ids FROM generate_series(1,9);
    INSERT INTO tracks (id, title, artist_name)
        SELECT track_ids[i], 'Song ' || i, 'DAM' FROM generate_series(1,9) i;
    INSERT INTO user_favorite_tracks (user_id, track_id, position)
        SELECT owner_id, track_ids[i], i FROM generate_series(1,8) i;
    IF jsonb_array_length(dam_favorites(owner_id, NULL)) <> 8 OR
       dam_favorites(owner_id, NULL)->7->>'title' IS DISTINCT FROM 'Song 8' THEN
        RAISE EXCEPTION 'Invalid track order';
    END IF;
    BEGIN
        INSERT INTO user_favorite_tracks VALUES (owner_id, track_ids[9], 9);
        RAISE EXCEPTION 'Accepted position 9';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO user_favorite_tracks VALUES (owner_id, track_ids[9], 1);
        RAISE EXCEPTION 'Duplicate position';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    DELETE FROM users WHERE id=owner_id;
    IF EXISTS (SELECT FROM user_favorite_tracks WHERE user_id=owner_id)
       OR (SELECT count(*) FROM tracks WHERE id=ANY(track_ids)) <> 9 THEN
        RAISE EXCEPTION 'Incorrect cascade';
    END IF;
END $$;
ROLLBACK;
