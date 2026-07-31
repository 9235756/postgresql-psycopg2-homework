# PostgreSQL + psycopg2 — домашнее задание

Python-скрипт подключается к удалённому PostgreSQL (self-hosted Supabase, развёрнутый через
Dokploy), выполняет `SELECT id, name, age FROM users`, печатает строки в консоль и закрывает
соединение. Все параметры подключения берутся из `.env` — в репозитории секретов нет.

## Стек

- Python 3.13
- psycopg2-binary
- python-dotenv

## Быстрый старт

```bash
# 1. Виртуальное окружение
python3 -m venv .venv
source .venv/bin/activate

# 2. Зависимости
pip install -r requirements.txt

# 3. Конфигурация — заполнить своими значениями
cp .env.example .env

# 4. Создать схему, таблицу users и добавить тестовые записи
python main.py --seed

# 5. Обычный запуск: только выборка
python main.py
```

В VS Code после создания `.venv` выбери интерпретатор: `Cmd+Shift+P` → **Python: Select
Interpreter** → `./.venv/bin/python`.

## Переменные окружения

| Переменная | Назначение | По умолчанию |
| --- | --- | --- |
| `DB_HOST` | домен/IP базы, либо `127.0.0.1` при работе через SSH-туннель | — (обязательна) |
| `DB_PORT` | `5432` — прямое подключение, `6543` — connection pooler | `5432` |
| `DB_NAME` | имя базы; в Supabase это `postgres` | `postgres` |
| `DB_USER` | `postgres` / `supabase_admin`, либо `postgres.<tenant-id>` для pooler | `postgres` |
| `DB_PASSWORD` | пароль роли — только в локальном `.env` | — (обязательна) |
| `DB_SSLMODE` | `require` для прямого подключения, `disable` для туннеля или pooler без TLS | `require` |
| `DB_SCHEMA` | схема учебной таблицы | `homework` |
| `DB_CONNECT_TIMEOUT` | таймаут подключения, сек — чтобы скрипт не висел | `10` |

## Почему схема `homework`, а не `public`

В рабочей базе схема `public` может быть уже занята таблицами приложения — в том числе
своей таблицей `users` с другим набором колонок. Тогда `CREATE TABLE IF NOT EXISTS users`
молча ничего не создаёт, а `INSERT` падает с `column "age" of relation "users" does not exist`.

Поэтому учебная таблица живёт в отдельной схеме, а все запросы используют полное имя
`homework.users`. Схема задаётся переменной `DB_SCHEMA`; если база пустая, можно поставить
`DB_SCHEMA=public`. Откат домашнего задания — одна команда:

```sql
DROP SCHEMA homework CASCADE;
```

## Схема таблицы

Тот же SQL лежит в [schema.sql](schema.sql) — его можно вставить в Supabase SQL Editor.
Либо всё сделает `python main.py --seed`.

```sql
CREATE SCHEMA IF NOT EXISTS homework;

CREATE TABLE IF NOT EXISTS homework.users (
    id   SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    age  INT CHECK (age >= 0)
);

INSERT INTO homework.users (name, age)
SELECT v.name, v.age
FROM (VALUES ('Анна', 28), ('Борис', 34), ('Виктория', 22)) AS v(name, age)
WHERE NOT EXISTS (SELECT 1 FROM homework.users u WHERE u.name = v.name);
```

Вставка идемпотентная: повторный `--seed` не создаёт дубликатов (`добавлено новых записей: 0`).

## Ожидаемый вывод

Хост и пользователь в логе маскируются, пароль и полная строка подключения не печатаются
никогда.

```
$ python main.py
Подключаюсь: host=db*********om port=6543 dbname=postgres user=po***************id sslmode=disable schema=homework

Найдено записей: 3

  id  name                  age
--------------------------------
   1  Анна                   28
   2  Борис                  34
   3  Виктория               22

Соединение закрыто.
```

Коды возврата: `0` — успех, `1` — ошибка базы, `2` — не заполнен `.env`.

## Частые ошибки подключения

### `Connection refused` / `Operation timed out` на порту 5432

Порт Postgres не доступен с твоей машины. Проверка:

```bash
nc -zv -w 5 ВАШ_ХОСТ 5432
nc -zv -w 5 ВАШ_ХОСТ 6543
```

В self-hosted Supabase сам Postgres слушает только внутри docker-сети, а наружу смотрит
pooler (Supavisor). Часто наружу открыт именно `6543`, а `5432` фильтруется файрволом —
тогда подключаемся через pooler (см. ниже) или поднимаем SSH-туннель.

### `FATAL: Tenant or user not found`

Подключение идёт через Supavisor, а имя пользователя не содержит tenant. Формат обязателен:

```
DB_USER=postgres.<POOLER_TENANT_ID>
```

Значение `POOLER_TENANT_ID` смотри в Dokploy → сервис Supabase → переменные окружения
(в self-hosted оно часто остаётся дефолтным). Проверить прямо на сервере:

```bash
ssh ПОЛЬЗОВАТЕЛЬ@ВАШ_СЕРВЕР \
  'docker ps --format "{{.Names}}" | grep pooler | \
   xargs -I{} docker inspect {} --format "{{range .Config.Env}}{{println .}}{{end}}" | grep TENANT'
```

### `server does not support SSL, but SSL was required`

Supavisor в self-hosted по умолчанию поднимается без TLS. Поставь `DB_SSLMODE=disable`.
Обратная ошибка (`SSL required`) означает, что нужно вернуть `require`.

### `password authentication failed for user "..."`

Неверный пароль или роль. Пароль в `.env` без кавычек и без переноса строки. Реквизиты —
в Dokploy → переменные окружения сервиса базы, либо в Supabase Studio → Settings → Database.

### `relation "homework.users" does not exist`

Схемы или таблицы ещё нет: `python main.py --seed`, либо `schema.sql` в SQL Editor.

### `permission denied for schema ...`

Роли не хватает прав. Под `postgres` / `supabase_admin`:

```sql
GRANT USAGE, CREATE ON SCHEMA homework TO имя_роли;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA homework TO имя_роли;
ALTER DEFAULT PRIVILEGES IN SCHEMA homework
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO имя_роли;
```

### Подключение через pooler (порт 6543)

Transaction mode не хранит состояние сессии: не работают серверные prepared statements,
`SET` на сессию, курсоры между транзакциями. Скрипт этого не использует — обычный
`cursor.execute()` и `commit()` работают через pooler штатно. `SERIAL`/последовательности
тоже работают.

Из того же следует, почему запросы используют полное имя `homework.users`, а не
`SET search_path`: в transaction mode `SET` может не сохраниться до следующего запроса.

### SSH-туннель — если наружу не открыто ничего или нужен шифрованный канал

```bash
ssh -N -L 5432:localhost:5432 ПОЛЬЗОВАТЕЛЬ@ВАШ_СЕРВЕР
```

Туннель держим в отдельном окне терминала, в `.env` при этом:

```
DB_HOST=127.0.0.1
DB_PORT=5432
DB_SSLMODE=disable
```

### RLS (Row Level Security)

RLS не влияет на само подключение — только на видимость строк в `SELECT`. Роль `postgres` —
суперпользователь, RLS её не ограничивает, поэтому все записи видны. Под ролью
`authenticated`/`anon` при включённом RLS без разрешающей политики `SELECT` вернёт ноль
строк — не ошибку. Тогда либо не включай RLS на учебной таблице, либо добавь политику:

```sql
ALTER TABLE homework.users ENABLE ROW LEVEL SECURITY;
CREATE POLICY users_read ON homework.users FOR SELECT TO authenticated USING (true);
```

## Безопасность

- Реальные реквизиты — только в локальном `.env`, он в [.gitignore](.gitignore).
- `.env.example` содержит исключительно заглушки.
- Скрипт не печатает пароль и полную строку подключения; хост и пользователь маскируются.
- Имя схемы из `DB_SCHEMA` подставляется через `psycopg2.sql.Identifier`, данные — через
  параметры запроса: конкатенации строк в SQL нет.
- `DB_SSLMODE=disable` уместен только внутри SSH-туннеля или доверенной сети. При
  подключении к pooler через интернет без TLS пароль идёт по сети в открытом виде —
  для рабочей базы лучше включить TLS на Supavisor либо ходить через туннель.

Перед первым пушем:

```bash
git status                    # .env не должен быть в списке
git check-ignore -v .env      # должен вывести строку с .gitignore
```
