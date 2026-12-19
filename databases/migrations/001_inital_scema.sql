-- DAM R1. Повторный запуск на совместимой схеме public.
-- Без тестовых данных. Возраст, файлы и музыкальные ID проверяет backend.
BEGIN;

CREATE TABLE IF NOT EXISTS cities (
    id INTEGER PRIMARY KEY, -- ID города, уникальный и обязательный
    name TEXT NOT NULL CHECK (TRIM(name) <> '') -- непустое название
);

CREATE TABLE IF NOT EXISTS users (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, -- внутренний авто-ID
    telegram_id BIGINT UNIQUE NOT NULL, -- уникальный Telegram ID
    telegram_username TEXT, -- username Telegram
    name VARCHAR(50), -- имя, не более 50 символов
    birth_date DATE, -- дата рождения, возраст вычисляется
    gender SMALLINT CHECK (gender IN (1, 2)), -- 1 мужчина, 2 женщина
    city_id INTEGER REFERENCES cities(id) ON DELETE RESTRICT ON UPDATE RESTRICT, -- город проживания
    description TEXT DEFAULT '' CHECK (LENGTH(description) <= 2000), -- описание
    favorite_tracks JSONB DEFAULT '[]', -- массив любимых треков
    preferred_gender SMALLINT CHECK (preferred_gender IN (0, 1, 2)), -- 0 любой, 1 мужчина, 2 женщина
    min_age SMALLINT CHECK (min_age >= 18), -- нижняя граница возраста
    max_age SMALLINT CHECK (max_age >= min_age), -- верхняя граница возраста
    preferred_city_id INTEGER REFERENCES cities(id) ON DELETE RESTRICT ON UPDATE RESTRICT, -- город поиска
    status SMALLINT NOT NULL DEFAULT 0 CHECK (status IN (0, 1, 2, 3)), -- 0 регистрация, 1 активен, 2 пауза, 3 заблокирован
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), -- дата создания записи
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW() -- дата обновления, далее меняется backend
);

CREATE TABLE IF NOT EXISTS user_media (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, -- ID фотографии
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE ON UPDATE RESTRICT, -- владелец, метаданные удаляются вместе с ним
    storage_key TEXT UNIQUE NOT NULL, -- относительный ключ файла на диске
    position SMALLINT NOT NULL CHECK (position BETWEEN 1 AND 6), -- место фотографии в анкете

    UNIQUE (user_id, position) -- не более одной фотографии на каждой позиции
);

CREATE TABLE IF NOT EXISTS music_profiles (
    user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE ON UPDATE RESTRICT, -- один профиль на пользователя
    artist_counts JSONB NOT NULL, -- ID исполнителей и их веса
    total_tracks INTEGER CHECK (total_tracks > 0), -- NULL для ручного выбора, положительное число для TXT
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0), -- версия профиля
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), -- время последнего обновления

    CHECK (jsonb_typeof(artist_counts) = 'object'), -- JSON должен быть объектом
    CHECK (artist_counts <> '{}'::jsonb) -- объект не должен быть пустым
);

CREATE TABLE IF NOT EXISTS reactions (
    sender_id BIGINT REFERENCES users(id) ON DELETE CASCADE ON UPDATE RESTRICT, -- отправитель реакции
    receiver_id BIGINT REFERENCES users(id) ON DELETE CASCADE ON UPDATE RESTRICT, -- получатель реакции
    reaction_type SMALLINT NOT NULL CHECK (reaction_type IN (1, 2, 3)), -- 1 лайк, 2 дизлайк, 3 отложить
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), -- время реакции

    PRIMARY KEY (sender_id, receiver_id), -- уникальная направленная пара
    CHECK (sender_id <> receiver_id) -- нельзя реагировать на себя
);

CREATE TABLE IF NOT EXISTS matches (
    user_a_id BIGINT REFERENCES users(id) ON DELETE CASCADE ON UPDATE RESTRICT, -- меньший ID
    user_b_id BIGINT REFERENCES users(id) ON DELETE CASCADE ON UPDATE RESTRICT, -- больший ID
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), -- дата совпадения

    PRIMARY KEY (user_a_id, user_b_id), -- одна запись на пару
    CHECK (user_a_id < user_b_id) -- запрет самосовпадений и обратного порядка
);

-- Поиск подходящих активных анкет по городу, полу и дате рождения.
CREATE INDEX IF NOT EXISTS idx_users_feed
ON users (status, city_id, gender, birth_date);

-- Поиск входящих реакций, в частности лайков.
CREATE INDEX IF NOT EXISTS idx_reactions_receiver
ON reactions (receiver_id, reaction_type);

-- Поиск мэтчей по второму участнику: составной PK начинается с user_a_id.
CREATE INDEX IF NOT EXISTS idx_matches_user_b
ON matches (user_b_id);

-- Запрет пустого имени; NULL допустим для черновика.
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='users'::regclass AND conname='check_user_name') THEN
        ALTER TABLE users ADD CONSTRAINT check_user_name
CHECK (LENGTH(TRIM(name)) BETWEEN 1 AND 50);
    END IF;
END $$;

-- Разрешён только JSON-массив длиной до 8 элементов.
-- CASE защищает jsonb_array_length от вызова на объекте или другом типе.
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='users'::regclass AND conname='check_favorite_tracks') THEN
        ALTER TABLE users ADD CONSTRAINT check_favorite_tracks
CHECK (
    CASE
        WHEN jsonb_typeof(favorite_tracks) = 'array'
        THEN jsonb_array_length(favorite_tracks) <= 8
        ELSE FALSE
    END
);
    END IF;
END $$;

-- Активная или приостановленная анкета должна иметь обязательные поля.
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='users'::regclass AND conname='check_completed_profile') THEN
        ALTER TABLE users ADD CONSTRAINT check_completed_profile
CHECK (
    status NOT IN (1, 2)
    OR (
        telegram_username IS NOT NULL
        AND TRIM(telegram_username) <> ''
        AND name IS NOT NULL
        AND birth_date IS NOT NULL
        AND gender IS NOT NULL
        AND city_id IS NOT NULL
        AND preferred_gender IS NOT NULL
        AND min_age IS NOT NULL
        AND max_age IS NOT NULL
        AND preferred_city_id IS NOT NULL
    )
);
    END IF;
END $$;

COMMIT;

