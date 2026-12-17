"""baseline core

Revision ID: core_0001
Revises: 
Create Date: 2026-12-17 15:47:38.426850

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'core_0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('DirUnit',
    sa.Column('IdUnit', sa.Integer(), nullable=False),
    sa.Column('CodeUnit', sa.String(length=400), nullable=True),
    sa.Column('NameUnit', sa.String(length=400), nullable=True),
    sa.PrimaryKeyConstraint('IdUnit'),
    schema='core'
    )
    op.create_table('applications',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code'),
    schema='core'
    )
    op.create_table('ministry',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name'),
    schema='core'
    )
    op.create_table('regions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('number'),
    schema='core'
    )
    op.create_table('roles',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('label', sa.String(length=255), nullable=False),
    sa.Column('is_org_role', sa.Boolean(), server_default='false', nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code'),
    schema='core'
    )
    op.create_table('news',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=100), nullable=True),
    sa.Column('text', sa.String(length=4000), nullable=True),
    sa.Column('img_name', sa.String(length=255), nullable=True),
    sa.Column('application_id', sa.Integer(), nullable=False),
    sa.Column('is_published', sa.Boolean(), nullable=True),
    sa.Column('published_at', sa.DateTime(), nullable=True),
    sa.Column('views_count', sa.Integer(), nullable=True),
    sa.Column('created_time', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['application_id'], ['core.applications.id'], ),
    sa.PrimaryKeyConstraint('id'),
    schema='core'
    )
    op.create_index(op.f('ix_news_application_id'), 'news', ['application_id'], unique=False, schema='core')
    op.create_table('organization',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=True),
    sa.Column('full_name', sa.String(), nullable=True),
    sa.Column('okpo', sa.String(), nullable=True),
    sa.Column('ynp', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('region_id', sa.Integer(), nullable=True),
    sa.Column('ministry_id', sa.Integer(), nullable=True),
    sa.Column('is_regular', sa.Boolean(), server_default='false', nullable=True),
    sa.Column('is_coordinator', sa.Boolean(), server_default='false', nullable=True),
    sa.Column('is_approver', sa.Boolean(), server_default='false', nullable=True),
    sa.Column('is_region_management', sa.Boolean(), server_default='false', nullable=True),
    sa.Column('is_energy_department', sa.Boolean(), server_default='false', nullable=True),
    sa.Column('short_name', sa.String(length=255), nullable=True),
    sa.Column('legal_address', sa.String(length=500), nullable=True),
    sa.Column('egr_status', sa.String(length=100), nullable=True),
    sa.Column('egr_status_kind', sa.String(length=20), nullable=True),
    sa.Column('egr_checked_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['ministry_id'], ['core.ministry.id'], ),
    sa.ForeignKeyConstraint(['region_id'], ['core.regions.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('okpo'),
    schema='core'
    )
    op.create_table('departments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organization_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['core.organization.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'name', name='uq_department_org_name'),
    schema='core'
    )
    op.create_index(op.f('ix_departments_organization_id'), 'departments', ['organization_id'], unique=False, schema='core')
    op.create_table('user',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('is_verified', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('email', sa.String(), nullable=True),
    sa.Column('login', sa.String(length=64), nullable=True),
    sa.Column('is_cabinet_owner', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('deactivated_at', sa.DateTime(), nullable=True),
    sa.Column('department_id', sa.Integer(), nullable=True),
    sa.Column('last_name', sa.String(), nullable=True),
    sa.Column('first_name', sa.String(), nullable=True),
    sa.Column('patronymic_name', sa.String(), nullable=True),
    sa.Column('telephone', sa.String(), nullable=True),
    sa.Column('post', sa.String(), nullable=True),
    sa.Column('password', sa.String(), nullable=True),
    sa.Column('begin_time', sa.DateTime(), nullable=True),
    sa.Column('reset_password_token', sa.String(length=255), nullable=True),
    sa.Column('reset_password_expires', sa.DateTime(), nullable=True),
    sa.Column('organization_id', sa.Integer(), nullable=True),
    sa.Column('application_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['application_id'], ['core.applications.id'], ),
    sa.ForeignKeyConstraint(['department_id'], ['core.departments.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['core.organization.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email', 'application_id', name='uq_user_email_application'),
    sa.UniqueConstraint('login', 'application_id', name='uq_user_login_application'),
    schema='core'
    )
    op.create_table('chats',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=True),
    sa.Column('chat_type', sa.String(length=20), nullable=True),
    sa.Column('flow_state', sa.Text(), nullable=True),
    sa.Column('created_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['core.user.id'], ),
    sa.PrimaryKeyConstraint('id'),
    schema='core'
    )
    op.create_table('notifications',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('message', sa.String(length=140), nullable=False),
    sa.Column('is_read', sa.Boolean(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['core.user.id'], ),
    sa.PrimaryKeyConstraint('id'),
    schema='core'
    )
    op.create_index(op.f('ix_notifications_user_id'), 'notifications', ['user_id'], unique=False, schema='core')
    op.create_table('user_app_activity',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('app', sa.String(length=32), nullable=False),
    sa.Column('first_seen', sa.DateTime(), nullable=False),
    sa.Column('last_active', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['core.user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'app', name='uq_user_app_activity'),
    schema='core'
    )
    op.create_table('user_app_daily_activity',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('app', sa.String(length=32), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('ticks', sa.Integer(), server_default='1', nullable=False),
    sa.Column('first_at', sa.DateTime(), nullable=False),
    sa.Column('last_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['core.user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'app', 'day', name='uq_user_app_daily_activity'),
    schema='core'
    )
    op.create_index('ix_user_app_daily_activity_app_day', 'user_app_daily_activity', ['app', 'day'], unique=False, schema='core')
    op.create_table('user_roles',
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('role_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['role_id'], ['core.roles.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['core.user.id'], ),
    sa.PrimaryKeyConstraint('user_id', 'role_id'),
    schema='core'
    )
    op.create_table('chat_messages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('chat_id', sa.Integer(), nullable=False),
    sa.Column('is_user', sa.Boolean(), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('is_read', sa.Boolean(), server_default='false', nullable=False),
    sa.ForeignKeyConstraint(['chat_id'], ['core.chats.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    schema='core'
    )
    op.create_index('ix_chat_messages_unread', 'chat_messages', ['chat_id'], unique=False, schema='core', postgresql_where=sa.text('is_read = false AND is_user = true'))
    # ### end Alembic commands ###


def downgrade():
    # Базовая ревизия: откат удалил бы все таблицы схемы вместе с данными.
    raise RuntimeError('Базовую ревизию не откатывают.')
