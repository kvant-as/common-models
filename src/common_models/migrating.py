"""Миграции по схемам PostgreSQL.

В одной базе у каждой части своя схема и своя история миграций:

* ``core`` — общие таблицы (пользователи, организации, справочники, чат),
  история лежит здесь, в ``common_models/migrations_core``;
* ``eresp``, ``enplans``, … — таблицы приложения, история в ``migrations/``
  самого приложения.

Таблица версий каждой истории лежит в её схеме (``core.alembic_version``,
``eresp.alembic_version``), автогенерация видит только таблицы своей схемы.

Подключение в приложении::

    from common_models.migrating import init_migrations
    init_migrations(app, db, migrate, schema='eresp',
                    directory=os.path.join(app.root_path, '..', 'migrations'))

Команды::

    flask db upgrade | migrate -m "..." | downgrade | current   — схема приложения
    flask core-db upgrade | migrate -m "..." | downgrade | current — схема core
    flask upgrade-all                                            — core, затем приложение

``env.py`` каждой истории — две строки::

    from common_models.migrating import run_env
    run_env('eresp')
"""
import logging
import os
from importlib.resources import files
from logging.config import fileConfig

import click
from flask import current_app
from flask.cli import AppGroup, with_appcontext

CORE_SCHEMA = 'core'


def core_migrations_dir():
    return str(files('common_models') / 'migrations_core')


def init_migrations(app, db, migrate, schema, directory):
    """Flask-Migrate на историю приложения + команды ``core-db`` и ``upgrade-all``."""
    migrate.init_app(app, db, directory=os.path.abspath(directory))
    app.config['MIGRATIONS_SCHEMA'] = schema
    app.cli.add_command(core_db)
    app.cli.add_command(upgrade_all)


# --------------------------------------------------------------- env.py

def run_env(schema):
    """Тело ``env.py``: миграции только таблиц схемы ``schema``."""
    from alembic import context
    from sqlalchemy import text

    config = context.config
    if config.config_file_name is not None:
        fileConfig(config.config_file_name)
    logger = logging.getLogger('alembic.env')

    ext = current_app.extensions['migrate']
    engine = ext.db.engine
    metadata = ext.db.metadata

    def include_name(name, type_, parent_names):
        # Отражаем из базы только свою схему; None — схема по умолчанию (public).
        if type_ == 'schema':
            return name == schema
        return True

    def include_object(obj, name, type_, reflected, compare_to):
        if type_ == 'table':
            return obj.schema == schema
        return True

    def process_revision_directives(ctx, revision, directives):
        if getattr(config.cmd_opts, 'autogenerate', False):
            script = directives[0]
            if script.upgrade_ops.is_empty():
                directives[:] = []
                logger.info('No changes in schema %s detected.', schema)

    opts = dict(
        target_metadata=metadata,
        include_schemas=True,
        include_name=include_name,
        include_object=include_object,
        version_table_schema=schema,
        compare_server_default=False,
    )

    if context.is_offline_mode():
        context.configure(url=engine.url.render_as_string(hide_password=False),
                          literal_binds=True, **opts)
        with context.begin_transaction():
            context.run_migrations()
        return

    with engine.connect() as connection:
        context.configure(connection=connection,
                          process_revision_directives=process_revision_directives,
                          **opts)
        with context.begin_transaction():
            # Схема нужна до таблицы версий (её alembic создаёт первой).
            connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
            context.run_migrations()


# --------------------------------------------------------------- команды

core_db = AppGroup('core-db', help='Миграции общей схемы core (common_models).')


@core_db.command('upgrade')
@click.argument('revision', default='head')
@click.option('--sql', is_flag=True, help='Только показать SQL.')
@with_appcontext
def core_upgrade(revision, sql):
    """Применить миграции схемы core."""
    import flask_migrate
    flask_migrate.upgrade(directory=core_migrations_dir(), revision=revision, sql=sql)


@core_db.command('downgrade')
@click.argument('revision', default='-1')
@click.option('--sql', is_flag=True, help='Только показать SQL.')
@with_appcontext
def core_downgrade(revision, sql):
    """Откатить миграции схемы core."""
    import flask_migrate
    flask_migrate.downgrade(directory=core_migrations_dir(), revision=revision, sql=sql)


@core_db.command('migrate')
@click.option('-m', '--message', default=None, help='Описание ревизии.')
@click.option('--rev-id', default=None, help='Свой id ревизии.')
@with_appcontext
def core_migrate(message, rev_id):
    """Создать ревизию по изменениям общих моделей."""
    import flask_migrate
    flask_migrate.migrate(directory=core_migrations_dir(), message=message, rev_id=rev_id)


@core_db.command('current')
@with_appcontext
def core_current():
    """Текущая ревизия схемы core в базе."""
    import flask_migrate
    flask_migrate.current(directory=core_migrations_dir())


@core_db.command('history')
@with_appcontext
def core_history():
    """История ревизий схемы core."""
    import flask_migrate
    flask_migrate.history(directory=core_migrations_dir())


@core_db.command('check')
@with_appcontext
def core_check():
    """Есть ли изменения общих моделей без ревизии."""
    import flask_migrate
    flask_migrate.check(directory=core_migrations_dir())


@core_db.command('stamp')
@click.argument('revision', default='head')
@with_appcontext
def core_stamp(revision):
    """Отметить ревизию без выполнения миграций."""
    import flask_migrate
    flask_migrate.stamp(directory=core_migrations_dir(), revision=revision)


@click.command('upgrade-all')
@with_appcontext
def upgrade_all():
    """Применить миграции: сначала схема core, затем схема приложения."""
    import flask_migrate
    click.echo('== core')
    flask_migrate.upgrade(directory=core_migrations_dir())
    click.echo(f"== {current_app.config.get('MIGRATIONS_SCHEMA', 'app')}")
    flask_migrate.upgrade()
