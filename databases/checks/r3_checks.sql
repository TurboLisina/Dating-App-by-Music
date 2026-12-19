-- После 004 на демонстрационных данных R1. Запускать целиком.
BEGIN;
DO $$
BEGIN
    IF current_database() <> 'dam_test' THEN
        RAISE EXCEPTION 'Используйте dam_test';
    END IF;
    IF NOT EXISTS (SELECT FROM analytics.city_statistics
                   WHERE city_id = 1 AND users_total = 3 AND active_profiles = 3)
       OR NOT EXISTS (SELECT FROM analytics.city_statistics WHERE city_id = 11 AND users_total = 0)
       OR (SELECT sum(users_total) FROM analytics.city_statistics) IS DISTINCT FROM 6 THEN
        RAISE EXCEPTION 'Проверьте исходные данные городов';
    END IF;
    IF NOT EXISTS (SELECT FROM analytics.dating_statistics
                   WHERE (likes, dislikes, deferred, matches) = (5, 1, 1, 2)) THEN
        RAISE EXCEPTION 'Проверьте реакции и пары';
    END IF;
    INSERT INTO tracks(id,title,artist_name) VALUES
        ('00000000-0000-4000-8000-000000000001','Север','Демо'),
        ('00000000-0000-4000-8000-000000000002','Юг','Демо');
    INSERT INTO user_favorite_tracks(user_id,track_id,position) VALUES
        (1,'00000000-0000-4000-8000-000000000001',1),
        (2,'00000000-0000-4000-8000-000000000001',1),
        (1,'00000000-0000-4000-8000-000000000002',2);
    IF NOT EXISTS (SELECT FROM analytics.music_statistics
                   WHERE track_id='00000000-0000-4000-8000-000000000001' AND users_count=2)
       OR NOT EXISTS (SELECT FROM analytics.music_statistics
                      WHERE track_id='00000000-0000-4000-8000-000000000002' AND users_count=1) THEN
        RAISE EXCEPTION 'Ошибка подсчёта любимых треков';
    END IF;
END $$;
SELECT * FROM analytics.city_statistics WHERE city_id IN (1,2,3,11) ORDER BY city_id;
SELECT * FROM analytics.dating_statistics;
SELECT * FROM analytics.music_statistics ORDER BY users_count DESC, track_id LIMIT 10;
ROLLBACK;
