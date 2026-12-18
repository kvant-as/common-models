"""notifications.message up to 500 characters

Revision ID: core_0002
Revises: core_0001
Create Date: 2026-12-18 12:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'core_0002'
down_revision = 'core_0001'
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column('notifications', 'message',
                    existing_type=sa.String(length=140),
                    type_=sa.String(length=500),
                    existing_nullable=False,
                    schema='core')


def downgrade():
    op.execute("UPDATE core.notifications SET message = left(message, 140) "
               "WHERE length(message) > 140")
    op.alter_column('notifications', 'message',
                    existing_type=sa.String(length=500),
                    type_=sa.String(length=140),
                    existing_nullable=False,
                    schema='core')
