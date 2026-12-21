"""Перевод старой базы (все таблицы в public) на новую структуру:
схемы core / eresp / enplans и своя история миграций у каждой.

Исходная база не меняется: скрипт снимает с неё копию через pg_dump и
перестраивает копию. Без --apply только показывает, что будет сделано.

    python -m common_models.tools.upgrade_old_db --env ../../enPlans/website/.env \\
        --source energoold --target energoold_new
    ... то же с --apply — выполнить

Шаги:
  1. копия source → target (pg_dump | pg_restore), target не должна существовать;
  2. старая общая история миграций до последней ревизии (роль «Техподдержка»,
     units → DirUnit и всё, чего не хватает более старой базе);
  3. таблицы из public в схемы (common_models.tools.move_to_schemas);
  4. новые миграции core, eresp и enplans
     (в том числе eresp.message → core.notifications);
  5. сверка числа строк source и target.

Логин и пароль берутся из postrgeuser / postrgepass файла --env, имя базы
оттуда не используется. Пользователь должен иметь право создавать базы.
Папки migrations приложений ищутся рядом с common-models; другое место
задаётся через --eresp-migrations и --enplans-migrations.
"""
import argparse
import os
import shutil
import subprocess
import sys
from glob import glob
from importlib.resources import files
from pathlib import Path

import sqlalchemy as sa

from common_models.tools.move_to_schemas import (
    LEGACY_HEAD, SCHEMAS, STAYS_IN_PUBLIC, forward_plan, q, tables_in,
)

# Папка, в которой рядом лежат common-models, erespondentN и enPlans.
PROJECTS = Path(__file__).resolve().parents[4]
LEGACY_DIR = str(files('common_models') / 'migrations_legacy')


def server_url(env_file):
    from dotenv import dotenv_values
    if not os.path.isfile(env_file):
        sys.exit(f'Нет файла {env_file}')
    env = {k.lower(): v for k, v in dotenv_values(env_file).items()}
    try:
        return sa.engine.URL.create(
            'postgresql', username=env['postrgeuser'], password=env['postrgepass'],
            host=env.get('postrgehost') or 'localhost',
            port=int(env.get('postrgeport') or 5432), database='postgres')
    except KeyError as e:
        sys.exit(f'В {env_file} нет переменной {e}')


def pg_tool(name, pg_bin):
    """Путь к pg_dump / pg_restore: --pg-bin, PATH, затем папка установки Windows."""
    if pg_bin:
        return shutil.which(name, path=pg_bin)
    found = shutil.which(name)
    if found:
        return found
    installed = glob(rf'C:\Program Files\PostgreSQL\*\bin\{name}.exe')
    # Самая новая версия: pg_dump не читает сервер новее себя.
    return max(installed, key=lambda p: [int(x) for x in Path(p).parts[-3].split('.') if x.isdigit()],
               default=None)


def count_rows(url):
    """{(схема, таблица): число строк} по всем таблицам, кроме версий alembic."""
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    with engine.connect() as conn:
        return {
            (schema, t): conn.execute(sa.text(f'SELECT count(*) FROM {q(schema)}.{q(t)}')).scalar()
            for schema in ('public', *SCHEMAS)
            for t in tables_in(conn, schema) if t != 'alembic_version'
        }


def check_source(url):
    """Ревизия старой базы и причины, по которым её нельзя перевести."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config()
    cfg.set_main_option('script_location', LEGACY_DIR.replace('%', '%%'))
    script = ScriptDirectory.from_config(cfg)

    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    problems, steps = [], []
    with engine.connect() as conn:
        if 'alembic_version' not in tables_in(conn, 'public'):
            return steps, ['нет public.alembic_version: база уже на новой структуре или не от этих приложений']
        versions = conn.execute(sa.text('SELECT version_num FROM public.alembic_version')).scalars().all()
        known = {r.revision for r in script.walk_revisions()}
        if len(versions) != 1 or versions[0] not in known:
            return steps, [f'ревизия базы {versions} не из старой общей истории миграций']
        steps = [r for r in reversed(list(script.iterate_revisions(LEGACY_HEAD, versions[0])))]
        for schema in SCHEMAS:
            if tables_in(conn, schema):
                problems.append(f'в схеме {schema} уже есть таблицы')
    return steps, problems


def copy_database(server, source, target, pg_dump, pg_restore):
    env = {**os.environ, 'PGPASSWORD': server.password or ''}
    conn_args = ['-h', server.host, '-p', str(server.port), '-U', server.username, '-w']

    admin = sa.create_engine(server, isolation_level='AUTOCOMMIT', poolclass=sa.pool.NullPool)
    with admin.connect() as conn:
        # Кодировка и сортировка — как у исходной базы.
        enc, collate, ctype = conn.execute(sa.text(
            'SELECT pg_encoding_to_char(encoding), datcollate, datctype '
            'FROM pg_database WHERE datname = :d'), {'d': source}).one()
        lit = lambda s: "'" + s.replace("'", "''") + "'"
        conn.exec_driver_sql(
            f'CREATE DATABASE {q(target)} TEMPLATE template0 ENCODING {lit(enc)} '
            f'LC_COLLATE {lit(collate)} LC_CTYPE {lit(ctype)}'.replace('%', '%%'))

    dump = subprocess.Popen([pg_dump, *conn_args, '-Fc', '-d', source],
                            stdout=subprocess.PIPE, env=env)
    restore = subprocess.run([pg_restore, *conn_args, '--exit-on-error', '-d', target],
                             stdin=dump.stdout, env=env)
    dump.stdout.close()
    if dump.wait() or restore.returncode:
        raise RuntimeError('pg_dump / pg_restore завершились с ошибкой (текст выше)')


def migrate(url, eresp_dir, enplans_dir):
    import flask_migrate
    from flask import Flask

    from common_models import db
    from common_models.migrating import core_migrations_dir

    app = Flask('upgrade_old_db')
    app.config['SQLALCHEMY_DATABASE_URI'] = url
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'poolclass': sa.pool.NullPool}
    db.init_app(app)
    flask_migrate.Migrate(app, db)

    with app.app_context():
        print('\n== Старая история миграций')
        flask_migrate.upgrade(directory=LEGACY_DIR, revision=LEGACY_HEAD)

        print('\n== Таблицы по схемам')
        with db.engine.begin() as conn:
            sql, problems, _ = forward_plan(conn)
            if problems:
                raise RuntimeError('; '.join(problems))
            for s in sql:
                conn.execute(sa.text(s))

        for title, directory in (('core', core_migrations_dir()),
                                 ('eresp', eresp_dir), ('enplans', enplans_dir)):
            print(f'\n== Миграции {title}')
            flask_migrate.upgrade(directory=str(directory))


def compare(before, after, lost_messages):
    """Сверка строк. Возвращает True, если всё сошлось."""
    old = {t: n for (_, t), n in before.items()}
    new = {t: n for (_, t), n in after.items()}
    messages = old.pop('message', 0)
    old.pop('units', None)
    # Что миграции добавляют: сообщения → уведомления, новые роли и единицы.
    expected = {**old, 'notifications': old.get('notifications', 0) + messages - lost_messages}
    may_grow = {'roles', 'DirUnit'}

    ok = True
    print('\n== Сверка строк')
    for t in sorted(expected.keys() | new.keys(), key=str.lower):
        want, got = expected.get(t), new.get(t)
        good = want == got or (t in may_grow and None not in (want, got) and got > want)
        ok &= good
        note = '' if want == got else ' (добавлено миграциями)' if good else '  <-- НЕ СОШЛОСЬ'
        print(f'  {t:<26} было {old.get(t, "—"):>7}  стало {got if got is not None else "—":>7}{note}')
    if messages:
        print(f'\n  message ({messages}) перенесена в notifications.')
    if lost_messages:
        print(f'  Не перенесено сообщений без получателя или текста: {lost_messages} '
              '(остались в исходной базе).')
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--env', required=True, help='.env с postrgeuser / postrgepass')
    ap.add_argument('--source', required=True, help='старая база, не меняется')
    ap.add_argument('--target', required=True, help='новая база, будет создана')
    ap.add_argument('--apply', action='store_true', help='выполнить (без него — только показать)')
    ap.add_argument('--pg-bin', help='папка с pg_dump и pg_restore, если они не найдены сами')
    ap.add_argument('--eresp-migrations', type=Path, default=PROJECTS / 'erespondentN' / 'migrations')
    ap.add_argument('--enplans-migrations', type=Path, default=PROJECTS / 'enPlans' / 'migrations')
    args = ap.parse_args()

    server = server_url(args.env)
    source, target = server.set(database=args.source), server.set(database=args.target)

    problems, steps = [], []
    with sa.create_engine(server, poolclass=sa.pool.NullPool).connect() as conn:
        databases = set(conn.execute(sa.text('SELECT datname FROM pg_database')).scalars())
    if args.source not in databases:
        problems.append(f'нет базы {args.source}')
    else:
        steps, found = check_source(source)
        problems += found
    if args.target in databases:
        problems.append(f'база {args.target} уже есть — укажите другое имя')
    tools = {n: pg_tool(n, args.pg_bin) for n in ('pg_dump', 'pg_restore')}
    problems += [f'не найден {n}, укажите --pg-bin' for n, path in tools.items() if not path]
    for d in (args.eresp_migrations, args.enplans_migrations):
        if not (d / 'env.py').is_file():
            problems.append(f'нет миграций в {d}')

    print(f'Сервер: {server.host}:{server.port}')
    print(f'  1. Копия {args.source} → {args.target}')
    print(f'  2. Старые миграции: {len(steps)}')
    for r in steps:
        print(f'       {r.revision}  {r.doc}')
    print(f'  3. Таблицы из public — в схемы {", ".join(SCHEMAS)}')
    print('  4. Новые миграции core, eresp, enplans')
    print('  5. Сверка числа строк')
    if problems:
        print('\nНельзя выполнить:')
        print('\n'.join(f'  - {p}' for p in problems))
        sys.exit(1)

    before = count_rows(source)
    known = {t for ts in SCHEMAS.values() for t in ts} | STAYS_IN_PUBLIC | {'units'}
    unknown = sorted(t for _, t in before if t not in known)
    if unknown:
        print(f'\nОстанутся в public (не из списка): {", ".join(unknown)}')
    if not args.apply:
        print('\nЭто просмотр. Чтобы выполнить, добавьте --apply.')
        return

    try:
        print(f'\n== Копия {args.source} → {args.target}', flush=True)
        copy_database(server, args.source, args.target, tools['pg_dump'], tools['pg_restore'])
        # Считаем по копии: в исходной базе в это время могли работать.
        before = count_rows(target)
        with sa.create_engine(target, poolclass=sa.pool.NullPool).connect() as conn:
            lost = conn.execute(sa.text(
                "SELECT count(*) FROM public.message "
                "WHERE recipient_id IS NULL OR coalesce(text, '') = ''")).scalar()
        migrate(target, args.eresp_migrations, args.enplans_migrations)
        ok = compare(before, count_rows(target), lost)
    except (Exception, SystemExit) as e:
        print(f'\nОшибка: {e}\nИсходная база {args.source} не изменена. '
              f'База {args.target}, если создана, не закончена: удалите её и запустите снова.')
        sys.exit(1)

    if not ok:
        print(f'\nСтроки не сошлись, базу {args.target} использовать нельзя.')
        sys.exit(1)
    print(f'\nГотово. Чтобы приложения работали с ней, укажите postrgedbname={args.target} '
          'в website/.env каждого.')


if __name__ == '__main__':
    main()
