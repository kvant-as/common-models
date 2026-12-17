"""Роль «Техподдержка»

Системная роль (не роль в организации): сотрудник техподдержки видит в
виртуальном помощнике обращения всех пользователей своего приложения и
отвечает на них (common_models.assistant). Доступа к админ-панели роль
не даёт.

Revision ID: c8f2a4d6e1b3
Revises: b3e7c1d9f5a2
"""
from alembic import op
import sqlalchemy as sa

revision = 'c8f2a4d6e1b3'
down_revision = 'b3e7c1d9f5a2'
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text(
        "INSERT INTO roles (code, label, is_org_role) "
        "VALUES ('support', 'Техподдержка', false) "
        "ON CONFLICT (code) DO NOTHING"
    ))


def downgrade():
    op.execute(sa.text(
        "DELETE FROM user_roles WHERE role_id IN (SELECT id FROM roles WHERE code = 'support')"
    ))
    op.execute(sa.text("DELETE FROM roles WHERE code = 'support'"))
