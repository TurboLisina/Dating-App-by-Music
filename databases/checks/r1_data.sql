-- Только для пустой тестовой базы после R1. Запуск один раз.
BEGIN;

-- Добавляем тестовые города.
INSERT INTO cities (id, name)
VALUES
    (1, 'Пермь'),
    (2, 'Екатеринбург'),
    (3, 'Москва'),
    (4, 'Санкт-Петербург'),
    (5, 'Казань');


-- Добавляем тестовых пользователей с различными фильтрами знакомств.
INSERT INTO users (
    telegram_id,
    telegram_username,
    name,
    birth_date,
    gender,
    city_id,
    preferred_gender,
    min_age,
    max_age,
    preferred_city_id
)
VALUES
    (1001, 'test_pavel', 'Павел', '2005-04-15', 1, 1, 2, 18, 25, 1),
    (1002, 'test_anna', 'Анна', '2006-07-20', 2, 1, 1, 18, 25, 1),
    (1003, 'test_maria', 'Мария', '2004-03-10', 2, 1, 1, 18, 30, 1),
    (1004, 'test_ivan', 'Иван', '2003-09-12', 1, 2, 2, 18, 28, 2),
    (1005, 'test_alina', 'Алина', '2005-11-05', 2, 2, 1, 18, 25, 2),
    (1006, 'test_dmitry', 'Дмитрий', '1999-02-18', 1, 3, 0, 18, 35, 3);


-- Добавляем тестовые записи о фотографиях.
-- У первого пользователя две фотографии, у остальных по одной.
INSERT INTO user_media (user_id, storage_key, position)
VALUES
    (1, '1/photo1.webp', 1),
    (1, '1/photo2.webp', 2),
    (2, '2/photo1.webp', 1),
    (3, '3/photo1.webp', 1),
    (4, '4/photo1.webp', 1),
    (5, '5/photo1.webp', 1),
    (6, '6/photo1.webp', 1);


-- Добавляем тестовые музыкальные профили.
-- artist_counts: JSON-объект с ID исполнителей и количеством треков.
-- total_tracks: размер библиотеки при TXT-импорте, NULL при ручном выборе.
INSERT INTO music_profiles (user_id, artist_counts, total_tracks)
VALUES
    (1, '{"113": 70, "1430": 50, "111": 30}', 150),
    (2, '{"113": 65, "1430": 45, "111": 40}', 150),
    (3, '{"113": 20, "250": 80, "350": 50}', 150),
    (4, '{"500": 40, "600": 30, "700": 30}', 100),
    (5, '{"500": 35, "600": 40, "700": 25}', 100),
    (6, '{"800": 1, "900": 1, "950": 1}', NULL);


-- Активируем только шесть тестовых пользователей.
-- UPDATE изменяет записи, SET задаёт значения, WHERE ограничивает выборку.
UPDATE users
SET status = 1,
    updated_at = NOW()
WHERE telegram_id BETWEEN 1001 AND 1006;


-- Добавляем тестовые реакции.
-- 1 = лайк, 2 = дизлайк, 3 = отложить.
INSERT INTO reactions (sender_id, receiver_id, reaction_type)
VALUES
    (1, 2, 1), -- Павел лайкнул Анну
    (2, 1, 1), -- Анна лайкнула Павла
    (1, 3, 3), -- Павел отложил Марию
    (3, 1, 1), -- Мария лайкнула Павла
    (4, 5, 1), -- Иван лайкнул Алину
    (5, 4, 1), -- Алина лайкнула Ивана
    (2, 6, 2); -- Анна поставила дизлайк Дмитрию


-- Создаём мэтчи на основе встречных лайков.
INSERT INTO matches (user_a_id, user_b_id)
SELECT r1.sender_id, r1.receiver_id
FROM reactions r1
JOIN reactions r2
    ON r1.sender_id = r2.receiver_id
    AND r1.receiver_id = r2.sender_id
WHERE r1.reaction_type = 1
    AND r2.reaction_type = 1
    AND r1.sender_id < r1.receiver_id
ON CONFLICT DO NOTHING;

COMMIT;
