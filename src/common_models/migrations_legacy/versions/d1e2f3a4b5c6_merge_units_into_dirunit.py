"""Единицы измерения: units → DirUnit

Был два справочника единиц: units (enPlans — направления и показатели) и
DirUnit (erespondentN — продукция). Оставляем один — DirUnit:

1. Для каждой записи units находим пару в DirUnit по названию (с учётом
   разного написания одной и той же единицы, см. ALIASES); если пары нет —
   добавляем единицу в DirUnit.
2. directions.id_unit и indicators.id_unit перевешиваем на DirUnit.IdUnit.
3. Таблицу units удаляем.

Сопоставление идёт по названию, а не по id: на разных базах id в units
могут не совпадать.

Revision ID: d1e2f3a4b5c6
Revises: c8f2a4d6e1b3
"""
from alembic import op
import sqlalchemy as sa

revision = 'd1e2f3a4b5c6'
down_revision = 'c8f2a4d6e1b3'
branch_labels = None
depends_on = None

# Написание в units → написание той же единицы в DirUnit.
ALIASES = {
    'т у.т.': 'т. у. т.',
    'тонн': 'т',
    'тыс. куб. м': 'тыс. м3',
    'тыс. кВт · ч': 'тыс. кВт. ч',
    'шт.': 'шт',
    'Гкал/ч': 'Гкал/час',
    'пог.м': 'п.м',
    'кв. м': 'м2',
}

REFERENCING = ('directions', 'indicators')


def _drop_unit_fks(target_table):
    insp = sa.inspect(op.get_bind())
    for table in REFERENCING:
        for fk in insp.get_foreign_keys(table):
            if fk['referred_table'] == target_table and fk['constrained_columns'] == ['id_unit']:
                op.drop_constraint(fk['name'], table, type_='foreignkey')


def _remap(mapping):
    """old_id → new_id одним UPDATE на таблицу: строки не перевешиваются
    дважды, даже если новый id совпадает с каким-то старым."""
    if not mapping:
        return
    values = ', '.join(f'({int(o)}, {int(n)})' for o, n in mapping.items())
    for table in REFERENCING:
        op.execute(sa.text(
            f'UPDATE {table} t SET id_unit = m.new_id '
            f'FROM (VALUES {values}) AS m(old_id, new_id) WHERE t.id_unit = m.old_id'
        ))


def upgrade():
    conn = op.get_bind()
    # Последовательность могла отстать, если DirUnit заполняли с явными id.
    conn.execute(sa.text(
        'SELECT setval(pg_get_serial_sequence(\'"DirUnit"\', \'IdUnit\'), '
        'COALESCE((SELECT MAX("IdUnit") FROM "DirUnit"), 0) + 1, false)'
    ))

    mapping = {}
    for unit_id, name in conn.execute(sa.text('SELECT id, name FROM units ORDER BY id')).fetchall():
        target = ALIASES.get(name.strip(), name.strip())
        dir_id = conn.execute(sa.text(
            'SELECT "IdUnit" FROM "DirUnit" WHERE "NameUnit" = :n ORDER BY "IdUnit" LIMIT 1'
        ), {'n': target}).scalar()
        if dir_id is None:
            dir_id = conn.execute(sa.text(
                'INSERT INTO "DirUnit" ("CodeUnit", "NameUnit") VALUES (:n, :n) RETURNING "IdUnit"'
            ), {'n': target}).scalar()
        mapping[unit_id] = dir_id

    _drop_unit_fks('units')
    _remap(mapping)
    for table in REFERENCING:
        op.create_foreign_key(f'{table}_id_unit_fkey', table, 'DirUnit', ['id_unit'], ['IdUnit'])
    op.drop_table('units')


def downgrade():
    # units восстанавливается из тех записей DirUnit, на которые ссылаются
    # направления и показатели (id те же, что в DirUnit). Добавленные в
    # upgrade записи DirUnit остаются — на них может ссылаться продукция.
    op.create_table(
        'units',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(400), nullable=False, unique=True),
    )
    op.execute(sa.text(
        'INSERT INTO units (id, name) '
        'SELECT DISTINCT ON (d."NameUnit") d."IdUnit", d."NameUnit" FROM "DirUnit" d '
        'WHERE d."IdUnit" IN (SELECT id_unit FROM directions UNION SELECT id_unit FROM indicators) '
        'ORDER BY d."NameUnit", d."IdUnit"'
    ))
    conn = op.get_bind()
    # Единицы с одинаковым названием схлопываются в одну запись units.
    mapping = dict(conn.execute(sa.text(
        'SELECT d."IdUnit", u.id FROM "DirUnit" d JOIN units u ON u.name = d."NameUnit" '
        'WHERE d."IdUnit" <> u.id'
    )).fetchall())
    _drop_unit_fks('DirUnit')
    _remap(mapping)
    op.execute(sa.text(
        "SELECT setval(pg_get_serial_sequence('units', 'id'), COALESCE((SELECT MAX(id) FROM units), 0) + 1, false)"
    ))
    for table in REFERENCING:
        op.create_foreign_key(f'{table}_id_unit_fkey', table, 'units', ['id_unit'], ['id'])
