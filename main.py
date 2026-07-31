#!/usr/bin/env python3
"""Подключение к удалённому PostgreSQL (self-hosted Supabase) через psycopg2.

Читает параметры подключения из .env, выполняет SELECT из таблицы users
и печатает строки в консоль. Соединение всегда закрывается в finally.

Учебная таблица живёт в отдельной схеме (по умолчанию homework), чтобы не
пересекаться с рабочими таблицами в схеме public.

Запуск:
    python main.py           # только SELECT
    python main.py --seed    # создать схему, таблицу users и тестовые записи, затем SELECT
"""

import argparse
import os
import re
import sys

import psycopg2
from psycopg2 import sql
from dotenv import load_dotenv

# Тестовые записи для флага --seed
SEED_USERS = [
    ("Анна", 28),
    ("Борис", 34),
    ("Виктория", 22),
]

SCHEMA_NAME_PATTERN = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def mask(value: str, keep: int = 2) -> str:
    """Скрывает значение, оставляя первые и последние символы — для безопасных логов."""
    if not value:
        return "<не задано>"
    if len(value) <= keep * 2:
        return "*" * len(value)
    return f"{value[:keep]}{'*' * (len(value) - keep * 2)}{value[-keep:]}"


def get_schema() -> str:
    """Имя схемы для учебной таблицы."""
    schema = os.getenv("DB_SCHEMA", "homework")
    if not SCHEMA_NAME_PATTERN.match(schema):
        raise ValueError(
            f"Недопустимое имя схемы DB_SCHEMA={schema!r}: "
            "разрешены латинские буквы, цифры и подчёркивание."
        )
    return schema


def get_conn_params() -> dict:
    """Собирает параметры подключения из переменных окружения.

    Пароль и хост в логи не попадают: наружу отдаём только маскированные значения.
    """
    load_dotenv()

    params = {
        "host": os.getenv("DB_HOST", ""),
        "port": os.getenv("DB_PORT", "5432"),
        "dbname": os.getenv("DB_NAME", "postgres"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", ""),
        "sslmode": os.getenv("DB_SSLMODE", "require"),
        # Чтобы скрипт не висел бесконечно, если порт закрыт файрволом
        "connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "10")),
        "application_name": "hw-pgsql",
    }

    missing = [
        name
        for name, key in (("DB_HOST", "host"), ("DB_PASSWORD", "password"))
        if not params[key]
    ]
    if missing:
        raise ValueError(
            "Не заданы обязательные переменные окружения: "
            + ", ".join(missing)
            + ".\nСкопируйте .env.example в .env и заполните значения."
        )

    return params


def describe_target(params: dict, schema: str) -> str:
    """Безопасное описание цели подключения — без пароля и полного хоста."""
    return (
        f"host={mask(params['host'])} port={params['port']} "
        f"dbname={params['dbname']} user={mask(params['user'])} "
        f"sslmode={params['sslmode']} schema={schema}"
    )


def seed_database(cur, schema: str) -> None:
    """Создаёт схему, таблицу users и добавляет тестовые записи (идемпотентно)."""
    schema_id = sql.Identifier(schema)

    cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(schema_id))
    cur.execute(
        sql.SQL(
            """
            CREATE TABLE IF NOT EXISTS {}.users (
                id   SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                age  INT CHECK (age >= 0)
            )
            """
        ).format(schema_id)
    )

    # Вставляем только те имена, которых ещё нет, — чтобы --seed можно было повторять
    cur.execute(
        sql.SQL(
            """
            INSERT INTO {schema}.users (name, age)
            SELECT v.name, v.age
            FROM (VALUES (%s, %s), (%s, %s), (%s, %s)) AS v(name, age)
            WHERE NOT EXISTS (
                SELECT 1 FROM {schema}.users u WHERE u.name = v.name
            )
            """
        ).format(schema=schema_id),
        [item for user in SEED_USERS for item in user],
    )
    print(f"Таблица {schema}.users готова, добавлено новых записей: {cur.rowcount}")


def fetch_users(cur, schema: str) -> list:
    """Выбирает всех пользователей учебной таблицы."""
    cur.execute(
        sql.SQL("SELECT id, name, age FROM {}.users ORDER BY id").format(
            sql.Identifier(schema)
        )
    )
    return cur.fetchall()


def print_users(rows: list) -> None:
    """Печатает результат SELECT в виде простой таблицы."""
    if not rows:
        print("Таблица users пуста. Запустите: python main.py --seed")
        return

    print(f"\nНайдено записей: {len(rows)}\n")
    print(f"{'id':>4}  {'name':<20} {'age':>4}")
    print("-" * 32)
    for user_id, name, age in rows:
        age_text = "—" if age is None else str(age)
        print(f"{user_id:>4}  {name:<20} {age_text:>4}")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Читает таблицу users из PostgreSQL через psycopg2."
    )
    parser.add_argument(
        "--seed",
        action="store_true",
        help="создать схему, таблицу users и тестовые записи перед выборкой",
    )
    args = parser.parse_args()

    try:
        params = get_conn_params()
        schema = get_schema()
    except ValueError as error:
        print(f"Ошибка конфигурации: {error}", file=sys.stderr)
        return 2

    conn = None
    cur = None
    try:
        print(f"Подключаюсь: {describe_target(params, schema)}", flush=True)
        conn = psycopg2.connect(**params)
        cur = conn.cursor()

        if args.seed:
            seed_database(cur, schema)
            conn.commit()

        print_users(fetch_users(cur, schema))
        return 0

    except psycopg2.OperationalError as error:
        # Сетевые проблемы, отказ аутентификации, недоступный порт, таймаут
        print(f"Не удалось подключиться к базе: {error}".strip(), file=sys.stderr)
        print(
            "\nЧто проверить:\n"
            "  1. Доступен ли порт: nc -zv -w 5 $DB_HOST $DB_PORT\n"
            "  2. Проброшен ли порт Postgres наружу (в self-hosted Supabase наружу\n"
            "     обычно смотрит только pooler) — или поднят ли SSH-туннель.\n"
            "  3. Верны ли DB_USER и DB_PASSWORD. Для pooler имя пользователя\n"
            "     имеет вид postgres.<tenant-id>.\n"
            "  4. Значение DB_SSLMODE: pooler в self-hosted часто идёт без TLS —\n"
            "     тогда нужен disable.\n"
            "Подробнее — в разделе «Частые ошибки подключения» файла README.md.",
            file=sys.stderr,
        )
        return 1

    except psycopg2.Error as error:
        # Ошибки уже на уровне SQL: нет таблицы, нет прав на схему, нарушение CHECK
        print(f"Ошибка при работе с базой: {error}".strip(), file=sys.stderr)
        if conn is not None:
            conn.rollback()
        print(
            "\nЧто проверить:\n"
            f"  - Схемы или таблицы {schema}.users ещё нет? Запустите:\n"
            "    python main.py --seed  (или выполните schema.sql в SQL Editor)\n"
            "  - permission denied for schema? Нужны GRANT — см. README.md.\n"
            "  - Имя схемы задаётся переменной DB_SCHEMA.",
            file=sys.stderr,
        )
        return 1

    finally:
        # Закрываем ресурсы в обратном порядке; закрытие не должно бросать исключение
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()
            print("Соединение закрыто.")


if __name__ == "__main__":
    sys.exit(main())
