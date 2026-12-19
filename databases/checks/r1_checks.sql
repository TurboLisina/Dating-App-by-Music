-- DAM R1: финальные проверки. Только dam_test с исходными тестовыми данными.
-- Запустить целиком в одной сессии после завершения предыдущих транзакций.
BEGIN;

-- Проверяем исходное состояние.
DO $$
BEGIN
    IF (SELECT COUNT(*) FROM cities) <> 5
        OR (SELECT COUNT(*) FROM users) <> 6
        OR (SELECT COUNT(*) FROM user_media) <> 7
        OR (SELECT COUNT(*) FROM music_profiles) <> 6
        OR (SELECT COUNT(*) FROM reactions) <> 7
        OR (SELECT COUNT(*) FROM matches) <> 2 THEN
        RAISE EXCEPTION 'Исходные количества строк отличаются от ожидаемых';
    END IF;
    IF (SELECT COUNT(*) FROM information_schema.referential_constraints
        WHERE constraint_schema = 'public' AND update_rule = 'RESTRICT'
          AND delete_rule = 'CASCADE') <> 6
        OR (SELECT COUNT(*) FROM information_schema.referential_constraints
        WHERE constraint_schema = 'public' AND update_rule = 'RESTRICT'
          AND delete_rule = 'RESTRICT') <> 2
        OR (SELECT COUNT(*) FROM information_schema.referential_constraints
        WHERE constraint_schema = 'public') <> 8 THEN
        RAISE EXCEPTION 'Правила FK не соответствуют R1';
    END IF;
    IF (SELECT COUNT(*) FROM pg_indexes WHERE schemaname = 'public') <> 12 THEN
        RAISE EXCEPTION 'Ожидается 12 индексов';
    END IF;
    RAISE NOTICE 'OK: исходные количества строк, FK и индексы';
END $$;

-- Каждый внутренний BEGIN/EXCEPTION перехватывает ожидаемую ошибку.
-- Если запрещённая операция неожиданно выполнится, тест завершится ошибкой.
DO $$
BEGIN
    BEGIN
        UPDATE users SET name = NULL WHERE id = 1;
        RAISE EXCEPTION 'FAIL: активная анкета без имени разрешена';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: обязательные поля активной анкеты';
    END;

    BEGIN
        UPDATE users SET favorite_tracks = '{}'::jsonb WHERE id = 1;
        RAISE EXCEPTION 'FAIL: неправильный JSON любимых треков разрешён';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: любимые треки только JSON-массив';
    END;

    BEGIN
        UPDATE user_media SET position = 7 WHERE user_id = 1 AND position = 1;
        RAISE EXCEPTION 'FAIL: недопустимая позиция фотографии разрешена';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: позиция фотографии от 1 до 6';
    END;

    BEGIN
        UPDATE music_profiles SET artist_counts = '{}'::jsonb WHERE user_id = 1;
        RAISE EXCEPTION 'FAIL: пустой музыкальный профиль разрешён';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: музыкальный профиль не пустой';
    END;

    BEGIN
        INSERT INTO reactions (sender_id, receiver_id, reaction_type) VALUES (1, 1, 1);
        RAISE EXCEPTION 'FAIL: реакция на себя разрешена';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: реакция на себя запрещена';
    END;

    BEGIN
        INSERT INTO reactions (sender_id, receiver_id, reaction_type) VALUES (1, 2, 1);
        RAISE EXCEPTION 'FAIL: дубликат реакции разрешён';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'OK: составной PK исключает дубликаты';
    END;

    BEGIN
        INSERT INTO matches (user_a_id, user_b_id) VALUES (2, 1);
        RAISE EXCEPTION 'FAIL: обратный порядок мэтча разрешён';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: канонический порядок мэтча';
    END;

    BEGIN
        DELETE FROM cities WHERE id = 1;
        RAISE EXCEPTION 'FAIL: используемый город удалён';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'OK: используемый город защищён FK';
    END;
END $$;

-- Проверяем CASCADE: удаляем Павла только внутри транзакции.
DELETE FROM users WHERE id = 1;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM users WHERE id = 1)
        OR EXISTS (SELECT 1 FROM user_media WHERE user_id = 1)
        OR EXISTS (SELECT 1 FROM music_profiles WHERE user_id = 1)
        OR EXISTS (SELECT 1 FROM reactions WHERE sender_id = 1 OR receiver_id = 1)
        OR EXISTS (SELECT 1 FROM matches WHERE user_a_id = 1 OR user_b_id = 1)
        OR (SELECT COUNT(*) FROM users) <> 5
        OR (SELECT COUNT(*) FROM cities) <> 5
        OR (SELECT COUNT(*) FROM user_media) <> 5
        OR (SELECT COUNT(*) FROM music_profiles) <> 5
        OR (SELECT COUNT(*) FROM reactions) <> 3
        OR (SELECT COUNT(*) FROM matches) <> 1 THEN
        RAISE EXCEPTION 'FAIL: каскадное удаление не соответствует ожиданиям';
    END IF;
    RAISE NOTICE 'OK: каскадное удаление пользователя и связанных записей';
END $$;

-- Восстанавливаем все тестовые данные.
ROLLBACK;

-- Итоговая проверка после отката.
SELECT 'cities' AS table_name, COUNT(*) AS row_count FROM cities
UNION ALL SELECT 'users', COUNT(*) FROM users
UNION ALL SELECT 'user_media', COUNT(*) FROM user_media
UNION ALL SELECT 'music_profiles', COUNT(*) FROM music_profiles
UNION ALL SELECT 'reactions', COUNT(*) FROM reactions
UNION ALL SELECT 'matches', COUNT(*) FROM matches;

