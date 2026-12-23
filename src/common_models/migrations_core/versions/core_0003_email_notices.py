"""email_notice_settings, email_digest_items: какие письма получает организация

Revision ID: core_0003
Revises: core_0002
Create Date: 2026-12-23 15:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'core_0003'
down_revision = 'core_0002'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('email_notice_settings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organization_id', sa.Integer(), nullable=False),
    sa.Column('application_id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=50), nullable=False),
    sa.Column('mode', sa.String(length=10), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.CheckConstraint("mode IN ('on', 'daily', 'off')", name='ck_email_notice_settings_mode'),
    sa.ForeignKeyConstraint(['application_id'], ['core.applications.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['core.organization.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['updated_by_id'], ['core.user.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'application_id', 'code', name='uq_email_notice_org_app_code'),
    schema='core'
    )
    op.create_table('email_digest_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organization_id', sa.Integer(), nullable=False),
    sa.Column('application_id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=50), nullable=False),
    sa.Column('text', sa.String(length=500), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=True),
    sa.Column('ref', sa.String(length=100), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['application_id'], ['core.applications.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['core.organization.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    schema='core'
    )
    op.create_index('ix_email_digest_items_app_created', 'email_digest_items', ['application_id', 'created_at'], unique=False, schema='core')


def downgrade():
    op.drop_index('ix_email_digest_items_app_created', table_name='email_digest_items', schema='core')
    op.drop_table('email_digest_items', schema='core')
    op.drop_table('email_notice_settings', schema='core')
