-- R3. Текущее состояние DAM. Представления обновляются при чтении.
BEGIN;
CREATE SCHEMA IF NOT EXISTS analytics;

-- Города без пользователей сохраняются с нулевыми показателями.
CREATE OR REPLACE VIEW analytics.city_statistics AS
SELECT c.id AS city_id, c.name AS city_name,
       count(u.id) AS users_total,
       count(u.id) FILTER (WHERE u.status = 1) AS active_profiles
FROM public.cities c
LEFT JOIN public.users u ON u.city_id = c.id
WHERE c.id <> 2000000099  -- DAM Load Test
GROUP BY c.id, c.name;

-- Реакции направленные, а взаимная пара хранится одной строкой.
CREATE OR REPLACE VIEW analytics.dating_statistics AS
SELECT count(*) FILTER (WHERE reaction_type = 1) AS likes,
       count(*) FILTER (WHERE reaction_type = 2) AS dislikes,
       count(*) FILTER (WHERE reaction_type = 3) AS deferred,
       (SELECT count(*) FROM public.matches) AS matches
FROM public.reactions;

-- У пользователя может быть только одна запись для каждого трека.
CREATE OR REPLACE VIEW analytics.music_statistics AS
SELECT t.id AS track_id, t.title, t.artist_name,
       count(*) AS users_count
FROM public.user_favorite_tracks f
JOIN public.tracks t ON t.id = f.track_id
GROUP BY t.id, t.title, t.artist_name;
COMMIT;
