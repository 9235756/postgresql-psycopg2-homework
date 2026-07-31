-- Схема и тестовые данные для домашнего задания «PostgreSQL и psycopg2».
--
-- Учебная таблица создаётся в отдельной схеме homework, а не в public:
-- в рабочей базе схема public уже занята таблицами приложения (включая свою users).
--
-- Выполнить можно двумя способами:
--   1. Supabase SQL Editor — вставить содержимое файла и запустить;
--   2. локально: psql "postgresql://USER@HOST:PORT/postgres" -f schema.sql
-- Тот же результат даёт: python main.py --seed

CREATE SCHEMA IF NOT EXISTS homework;

CREATE TABLE IF NOT EXISTS homework.users (
    id   SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    age  INT CHECK (age >= 0)
);

-- Вставка идемпотентная: повторный запуск не создаёт дубликатов
INSERT INTO homework.users (name, age)
SELECT v.name, v.age
FROM (VALUES
    ('Анна', 28),
    ('Борис', 34),
    ('Виктория', 22)
) AS v(name, age)
WHERE NOT EXISTS (SELECT 1 FROM homework.users u WHERE u.name = v.name);

-- Проверка
SELECT id, name, age FROM homework.users ORDER BY id;

-- Полный откат домашнего задания, если понадобится:
-- DROP SCHEMA homework CASCADE;
