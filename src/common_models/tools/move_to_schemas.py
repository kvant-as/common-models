"""Перенос таблиц из public в схемы core / eresp / enplans (этап В плана
docs/db-split-plan.md).

Без --apply только показывает, что будет сделано. С --apply выполняет всё
одной транзакцией: при любой ошибке база остаётся как была.

    python -m common_models.tools.move_to_schemas --env ../erespondentN/website/.env
    python -m common_models.tools.move_to_schemas --env ... --apply
    python -m common_models.tools.move_to_schemas --env ... --roles --apply
    python -m common_models.tools.move_to_schemas --env ... --reverse --apply

Что делает перенос:
  1. проверяет, что база на последней ревизии старой общей истории миграций;
  2. создаёт схемы и переносит таблицы (ALTER TABLE … SET SCHEMA): данные не
     копируются, индексы, ключи и счётчики id переезжают вместе с таблицей;
  3. приводит мелкие расхождения к виду моделей (user.is_verified NOT NULL);
  4. удаляет public.alembic_version и отмечает в каждой схеме базовую ревизию
     новой истории (core_0001, eresp_0001, enplans_0001).

--roles — пользователи базы app_eresp и app_enplans (без пароля: задайте его
сами в psql командой \\password app_eresp) с доступом к core и своей схеме.
--reverse — вернуть таблицы в public (если что-то пошло не так до начала работы).

Строка подключения: --url, либо переменные postrgeuser / postrgepass /
postrgedbname из файла --env (как в website/.env приложений). Запускать от
владельца таблиц.
"""
import argparse
import os
import sys

import sqlalchemy as sa

LEGACY_HEAD = 'd1e2f3a4b5c6'

SCHEMAS = {
    'core': [
        'applications', 'user', 'user_roles', 'roles', 'departments',
        'organization', 'regions', 'ministry', 'news', 'DirUnit',
        'chats', 'chat_messages', 'notifications',
        'user_app_activity', 'user_app_daily_activity',
    ],
    'eresp': ['report', 'version_report', 'sections', 'ticket', 'message', 'DirProduct'],
    'enplans': [
        'plans', 'Plan_tickets', 'plan_approval_paths', 'plan_column_configs',
        'plan_executors', 'directions', 'events', 'indicators',
        'indicators_usage', 'stat_plans', 'stat_plan_values',
    ],
}
BASELINES = {'core': 'core_0001', 'eresp': 'eresp_0001', 'enplans': 'enplans_0001'}
APP_ROLES = {'app_eresp': 'eresp', 'app_enplans': 'enplans'}
# Остаются в public: журнал админки (создаёт eres-admin).
STAYS_IN_PUBLIC = {'eres_admin_log'}


def q(name):
    return '"' + name.replace('"', '""') + '"'


def engine_from_args(args):
    if args.url:
        return sa.create_engine(args.url)
    if args.env:
        from dotenv import dotenv_values
        env = {k.lower(): v for k, v in dotenv_values(args.env).items()}
    else:
        env = {k.lower(): v for k, v in os.environ.items()}
    try:
        url = sa.engine.URL.create(
            'postgresql', username=env['postrgeuser'], password=env['postrgepass'],
            host=env.get('postrgehost', 'localhost'), port=int(env.get('postrgeport', 5432)),
            database=env['postrgedbname'])
    except KeyError as e:
        sys.exit(f'Нет переменной {e} — укажите --env или --url')
    return sa.create_engine(url)


def tables_in(conn, schema):
    return set(conn.execute(sa.text(
        'SELECT tablename FROM pg_tables WHERE schemaname = :s'), {'s': schema}).scalars())


def forward_plan(conn):
    public = tables_in(conn, 'public')
    expected = {t for ts in SCHEMAS.values() for t in ts}
    problems = []

    if 'alembic_version' not in public:
        problems.append('нет public.alembic_version — таблицы уже перенесены?')
    else:
        ver = conn.execute(sa.text('SELECT version_num FROM public.alembic_version')).scalars().all()
        if ver != [LEGACY_HEAD]:
            problems.append(f'public.alembic_version = {ver}, нужно [{LEGACY_HEAD!r}]: '
                            'сначала `flask db upgrade` на коде этапа А')
    missing = sorted(expected - public)
    if missing:
        problems.append(f'в public нет таблиц: {", ".join(missing)}')
    for schema in SCHEMAS:
        busy = tables_in(conn, schema)
        if busy:
            problems.append(f'в схеме {schema} уже есть таблицы: {", ".join(sorted(busy))}')
    unknown = sorted(public - expected - STAYS_IN_PUBLIC - {'alembic_version'})

    sql = []
    for schema, tables in SCHEMAS.items():
        sql.append(f'CREATE SCHEMA IF NOT EXISTS {q(schema)}')
        for t in tables:
            sql.append(f'ALTER TABLE public.{q(t)} SET SCHEMA {q(schema)}')
    # Расхождения с моделями, накопившиеся в старой истории.
    sql.append('UPDATE core."user" SET is_verified = false WHERE is_verified IS NULL')
    sql.append('ALTER TABLE core."user" ALTER COLUMN is_verified SET NOT NULL')
    sql.append('DROP TABLE public.alembic_version')
    for schema, rev in BASELINES.items():
        sql += version_table_sql(schema, rev)
    return sql, problems, unknown


def version_table_sql(schema, rev):
    return [
        f'CREATE TABLE {q(schema)}.alembic_version (version_num VARCHAR(32) NOT NULL, '
        f'CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))',
        f"INSERT INTO {q(schema)}.alembic_version (version_num) VALUES ('{rev}')",
    ]


def reverse_plan(conn):
    problems = []
    if 'alembic_version' in tables_in(conn, 'public'):
        problems.append('public.alembic_version уже есть — таблицы не перенесены?')
    sql = []
    for schema, tables in SCHEMAS.items():
        present = tables_in(conn, schema)
        sql.append(f'DROP TABLE IF EXISTS {q(schema)}.alembic_version')
        for t in tables:
            if t in present:
                sql.append(f'ALTER TABLE {q(schema)}.{q(t)} SET SCHEMA public')
            else:
                problems.append(f'нет таблицы {schema}.{t}')
    sql.append('CREATE TABLE public.alembic_version (version_num VARCHAR(32) NOT NULL, '
               'CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))')
    sql.append(f"INSERT INTO public.alembic_version (version_num) VALUES ('{LEGACY_HEAD}')")
    # Схемы удаляются, только если в них ничего не осталось (без CASCADE).
    for schema in SCHEMAS:
        sql.append(f'DROP SCHEMA IF EXISTS {q(schema)}')
    return sql, problems


def roles_plan(conn):
    owner = conn.execute(sa.text('SELECT current_user')).scalar()
    existing = set(conn.execute(sa.text('SELECT rolname FROM pg_roles')).scalars())
    sql = []
    for role, schema in APP_ROLES.items():
        if role not in existing:
            sql.append(f'CREATE ROLE {q(role)} LOGIN')
        for s in ('core', schema):
            sql += [
                f'GRANT USAGE ON SCHEMA {q(s)} TO {q(role)}',
                f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {q(s)} TO {q(role)}',
                f'GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA {q(s)} TO {q(role)}',
                # Таблицы, которые потом создадут миграции владельца.
                f'ALTER DEFAULT PRIVILEGES FOR ROLE {q(owner)} IN SCHEMA {q(s)} '
                f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {q(role)}',
                f'ALTER DEFAULT PRIVILEGES FOR ROLE {q(owner)} IN SCHEMA {q(s)} '
                f'GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {q(role)}',
            ]
        # Журнал админки: пишут оба приложения.
        sql += [
            f'GRANT USAGE ON SCHEMA public TO {q(role)}',
            f'GRANT SELECT, INSERT ON public.eres_admin_log TO {q(role)}',
            f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {q(role)}',
        ]
    return sql


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--env', help='файл .env с postrgeuser / postrgepass / postrgedbname')
    ap.add_argument('--url', help='строка подключения SQLAlchemy (вместо --env)')
    ap.add_argument('--apply', action='store_true', help='выполнить (без него — только показать)')
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--reverse', action='store_true', help='вернуть таблицы в public')
    mode.add_argument('--roles', action='store_true', help='создать app_eresp / app_enplans и выдать права')
    args = ap.parse_args()

    engine = engine_from_args(args)
    with engine.connect() as conn:
        print(f'База: {engine.url.database} на {engine.url.host}, пользователь {engine.url.username}')
        unknown = []
        if args.roles:
            sql, problems = roles_plan(conn), []
        elif args.reverse:
            sql, problems = reverse_plan(conn)
        else:
            sql, problems, unknown = forward_plan(conn)

    print('\n'.join(f'  {s};' for s in sql))
    if unknown:
        print(f'\nОстанутся в public (не из списка): {", ".join(unknown)}')
    if problems:
        print('\nНельзя выполнить:')
        print('\n'.join(f'  - {p}' for p in problems))
        sys.exit(1)
    if not args.apply:
        print('\nЭто просмотр. Чтобы выполнить, добавьте --apply.')
        return

    with engine.begin() as conn:
        for s in sql:
            conn.execute(sa.text(s))
    print('\nГотово.')
    if args.roles:
        print('Задайте пароли в psql: \\password app_eresp и \\password app_enplans, '
              'затем впишите их в website/.env приложений.')


if __name__ == '__main__':
    main()
