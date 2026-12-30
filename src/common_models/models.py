import secrets
import string
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from .timeutils import current_utc_time
from sqlalchemy.orm import relationship, backref
from sqlalchemy import MetaData, Numeric, UniqueConstraint, select
from sqlalchemy.ext.hybrid import hybrid_property

# Имя индекса по index=True — ix_<таблица>_<колонка>, без схемы: так они
# назывались, когда все таблицы лежали в public (по умолчанию SQLAlchemy
# добавил бы схему: ix_core_news_application_id).
db = SQLAlchemy(metadata=MetaData(naming_convention={"ix": "ix_%(table_name)s_%(column_0_name)s"}))

class Application(db.Model):
    __tablename__ = 'applications'
    __table_args__ = {'schema': 'core'}
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)

    users = db.relationship('User', back_populates='application', lazy=True)

    def __repr__(self):
        return f'<Application {self.code}>'

class User(db.Model, UserMixin):
    __tablename__ = 'user'
    __table_args__ = (
        db.UniqueConstraint('email', 'application_id', name='uq_user_email_application'),
        db.UniqueConstraint('login', 'application_id', name='uq_user_login_application'),
        {'schema': 'core'},
    )
    id = db.Column(db.Integer, primary_key=True)

    is_verified = db.Column(db.Boolean, default=False, nullable=False, server_default='false')

    email = db.Column(db.String())
    login = db.Column(db.String(64), nullable=True)
    is_cabinet_owner = db.Column(db.Boolean, nullable=False, default=False, server_default='false')
    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default='true')
    deactivated_at = db.Column(db.DateTime, nullable=True)
    department_id = db.Column(db.Integer, db.ForeignKey('core.departments.id', ondelete='SET NULL'), nullable=True)
    department = db.relationship('Department', back_populates='users')
    last_name = db.Column(db.String())
    first_name = db.Column(db.String())
    patronymic_name = db.Column(db.String())

    telephone = db.Column(db.String())
    post = db.Column(db.String())

    roles = db.relationship('Role', secondary='core.user_roles', back_populates='users')

    @hybrid_property
    def org_role(self):
        role = next((r for r in self.roles if r.is_org_role), None)
        return role.code if role else None

    @org_role.expression
    def org_role(cls):
        return (
            select(Role.code)
            .select_from(user_roles)
            .join(Role, Role.id == user_roles.c.role_id)
            .where(user_roles.c.user_id == cls.id, Role.is_org_role == True)
            .correlate(cls)
            .scalar_subquery()
        )

    @org_role.setter
    def org_role(self, value):
        self.roles = [r for r in self.roles if not r.is_org_role]
        if value:
            role = Role.query.filter_by(code=value, is_org_role=True).first()
            if role:
                self.roles.append(role)

    @property
    def is_org_manager(self):
        return self.org_role in ('org_head', 'org_head_deputy')

    @property
    def is_admin(self):
        return any(r.code == 'admin' for r in self.roles)

    @is_admin.setter
    def is_admin(self, value):
        role = Role.query.filter_by(code='admin').first()
        if not role:
            return
        if value:
            if role not in self.roles:
                self.roles.append(role)
        else:
            self.roles = [r for r in self.roles if r.code != 'admin']

    @property
    def is_reader(self):
        return any(r.code == 'reader' for r in self.roles)

    @is_reader.setter
    def is_reader(self, value):
        role = Role.query.filter_by(code='reader').first()
        if not role:
            return
        if value:
            if role not in self.roles:
                self.roles.append(role)
        else:
            self.roles = [r for r in self.roles if r.code != 'reader']

    @property
    def is_support(self):
        """Техподдержка: видит и ведёт все обращения в виртуальном
        помощнике своего приложения (common_models.assistant)."""
        return any(r.code == 'support' for r in self.roles)

    @is_support.setter
    def is_support(self, value):
        role = Role.query.filter_by(code='support').first()
        if not role:
            return
        if value:
            if role not in self.roles:
                self.roles.append(role)
        else:
            self.roles = [r for r in self.roles if r.code != 'support']

    @property
    def has_auditor_access(self):
        return bool(self.organization and (
            self.organization.is_coordinator or self.organization.is_region_management
        ))

    @property
    def has_approver_access(self):
        return bool(self.organization and self.organization.is_approver)

    @property
    def is_region_auditor(self):
        return bool(self.organization and self.organization.is_region_management)

    password = db.Column(db.String())
    begin_time = db.Column(db.DateTime, default=current_utc_time)
    reset_password_token = db.Column(db.String(255), nullable=True)
    reset_password_expires = db.Column(db.DateTime, nullable=True)

    organization_id = db.Column(db.Integer, db.ForeignKey('core.organization.id'))

    application_id = db.Column(db.Integer, db.ForeignKey('core.applications.id'))
    application = db.relationship('Application', back_populates='users')

    organization = db.relationship('Organization', back_populates='users')
    # Связи с таблицами приложений (user.reports, user.plans, user.tickets)
    # объявляют модели самих приложений через backref — см. website/models.py.
    notifications = db.relationship('Notification', back_populates='user', lazy=True, cascade="all, delete-orphan")
    created_chats = db.relationship('Chat', back_populates='created_by', cascade='all, delete-orphan')

    activity = db.relationship('UserAppActivity', back_populates='user',
                               lazy=True, cascade='all, delete-orphan')

    @property
    def full_name(self):
        return ' '.join(p for p in (self.last_name, self.first_name, self.patronymic_name) if p)

    @property
    def contact_email(self):
        """Почта организации: в enPlans у организации одна почта — она
        стоит на учётной записи, зарегистрированной с ЭЦП; у сотрудников,
        созданных ответственным за кабинет, своей почты нет."""
        if self.email:
            return self.email
        if not self.organization_id:
            return None
        holder = User.query.filter(
            User.organization_id == self.organization_id,
            User.application_id == self.application_id,
            User.email.isnot(None),
        ).order_by(User.id).first()
        return holder.email if holder else None

    def __repr__(self):
        return f'<User {self.email or self.login}>'


class Department(db.Model):
    """Справочник структурных подразделений — свой у каждой организации."""
    __tablename__ = 'departments'
    __table_args__ = (
        db.UniqueConstraint('organization_id', 'name', name='uq_department_org_name'),
        {'schema': 'core'},
    )
    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey('core.organization.id', ondelete='CASCADE'), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=current_utc_time)

    organization = db.relationship('Organization')
    users = db.relationship('User', back_populates='department')


user_roles = db.Table(
    'user_roles',
    db.Column('user_id', db.Integer, db.ForeignKey('core.user.id'), primary_key=True),
    db.Column('role_id', db.Integer, db.ForeignKey('core.roles.id'), primary_key=True),
    schema='core',
)


class Role(db.Model):
    __tablename__ = 'roles'
    __table_args__ = {'schema': 'core'}
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    label = db.Column(db.String(255), nullable=False)
    is_org_role = db.Column(db.Boolean, nullable=False, default=False, server_default='false')

    users = db.relationship('User', secondary=user_roles, back_populates='roles')

    def __repr__(self):
        return f'<Role {self.code}>'


class UserAppActivity(db.Model):
    __tablename__ = 'user_app_activity'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'app', name='uq_user_app_activity'),
        {'schema': 'core'},
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('core.user.id', ondelete='CASCADE'), nullable=False)
    app = db.Column(db.String(32), nullable=False)
    first_seen = db.Column(db.DateTime, nullable=False, default=current_utc_time)
    last_active = db.Column(db.DateTime, nullable=False, default=current_utc_time)

    user = db.relationship('User', back_populates='activity')

    def __repr__(self):
        return f'<UserAppActivity user={self.user_id} app={self.app} last_active={self.last_active}>'


class UserAppDailyActivity(db.Model):
    """Активность по дням: строка на пользователя, приложение и день.
    ``ticks`` — сколько раз за день записана активность (не чаще раза в
    минуту, см. touch_user_activity), то есть примерно минуты в приложении."""
    __tablename__ = 'user_app_daily_activity'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'app', 'day', name='uq_user_app_daily_activity'),
        db.Index('ix_user_app_daily_activity_app_day', 'app', 'day'),
        {'schema': 'core'},
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('core.user.id', ondelete='CASCADE'), nullable=False)
    app = db.Column(db.String(32), nullable=False)
    day = db.Column(db.Date, nullable=False)
    ticks = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    first_at = db.Column(db.DateTime, nullable=False, default=current_utc_time)
    last_at = db.Column(db.DateTime, nullable=False, default=current_utc_time)

    user = db.relationship('User', passive_deletes=True)

    def __repr__(self):
        return f'<UserAppDailyActivity user={self.user_id} app={self.app} day={self.day} ticks={self.ticks}>'


class Organization(db.Model):
    __tablename__ = 'organization'
    __table_args__ = {'schema': 'core'}
    id = db.Column(db.Integer, primary_key=True)

    is_active = db.Column(db.Boolean, default=True)
    full_name = db.Column(db.String())
    okpo = db.Column(db.String, unique=True)
    ynp = db.Column(db.String(), nullable=True)
    created_at = db.Column(db.DateTime, nullable=True, default=current_utc_time)

    region_id = db.Column(db.Integer, db.ForeignKey('core.regions.id'))
    ministry_id = db.Column(db.Integer, db.ForeignKey('core.ministry.id'), nullable=True)
    
    is_regular = db.Column(db.Boolean, default=False, server_default='false')
    is_coordinator = db.Column(db.Boolean, default=False, server_default='false')
    is_approver = db.Column(db.Boolean, default=False, server_default='false')
    is_region_management = db.Column(db.Boolean, default=False, server_default='false')
    is_energy_department = db.Column(db.Boolean, default=False, server_default='false')

    short_name = db.Column(db.String(255), nullable=True)
    legal_address = db.Column(db.String(500), nullable=True)
    egr_status = db.Column(db.String(100), nullable=True)
    egr_status_kind = db.Column(db.String(20), nullable=True)
    egr_checked_at = db.Column(db.DateTime, nullable=True)

    region = db.relationship("Region", back_populates="organizations")
    ministry = db.relationship("Ministry", back_populates="organizations")
    users = db.relationship("User", back_populates="organization")
    # organization.reports, .plans, .approval_paths — backref из моделей приложений.


class Region(db.Model):
    __tablename__ = 'regions'
    __table_args__ = {'schema': 'core'}
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.Integer, unique=True, nullable=False)
    name = db.Column(db.String(), nullable=False)
    organizations = db.relationship("Organization", back_populates="region")
    

class Ministry(db.Model):
    __tablename__ = 'ministry'
    __table_args__ = {'schema': 'core'}
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False, unique=True)
    organizations = db.relationship('Organization', back_populates="ministry")


class News(db.Model):
    __tablename__ = 'news'
    __table_args__ = {'schema': 'core'}
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100))
    text = db.Column(db.String(4000))
    img_name = db.Column(db.String(255))

    application_id = db.Column(db.Integer, db.ForeignKey('core.applications.id'), nullable=False, index=True)
    application = db.relationship('Application')

    is_published = db.Column(db.Boolean, default=False)
    published_at = db.Column(db.DateTime, nullable=True)
    views_count = db.Column(db.Integer, default=0)
    
    created_time = db.Column(db.DateTime, nullable=False, default=current_utc_time)


class DirUnit(db.Model):
    """Единицы измерения — общий справочник: продукция (erespondentN),
    направления и показатели (enPlans). Прежняя таблица units слита сюда
    (миграция d1e2f3a4b5c6)."""
    __tablename__ = 'DirUnit'
    __table_args__ = {'schema': 'core'}
    IdUnit = db.Column(db.Integer, primary_key=True)
    CodeUnit = db.Column(db.String(400))
    NameUnit = db.Column(db.String(400))

    @property
    def name(self):
        """Совместимость с прежним Unit.name (шаблоны и экспорт enPlans)."""
        return self.NameUnit

    def __repr__(self):
        return str(self.CodeUnit)

class Notification(db.Model):
    __tablename__ = 'notifications'
    __table_args__ = {'schema': 'core'}
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('core.user.id'), index=True, nullable=False)
    message = db.Column(db.String(500), nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=current_utc_time)
    user = db.relationship('User', back_populates='notifications')


class EmailNoticeSetting(db.Model):
    """Какие письма приложения получает организация. Строка есть, только если
    настройку меняли: без неё действует значение по умолчанию из приложения
    (см. common_models.email_notices). Коды писем у каждого приложения свои."""
    __tablename__ = 'email_notice_settings'
    __table_args__ = (
        db.UniqueConstraint('organization_id', 'application_id', 'code', name='uq_email_notice_org_app_code'),
        db.CheckConstraint("mode IN ('on', 'daily', 'off')", name='ck_email_notice_settings_mode'),
        {'schema': 'core'},
    )
    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey('core.organization.id', ondelete='CASCADE'), nullable=False)
    application_id = db.Column(db.Integer, db.ForeignKey('core.applications.id', ondelete='CASCADE'), nullable=False)
    code = db.Column(db.String(50), nullable=False)
    # on — сразу, daily — одним письмом раз в день, off — не присылать
    mode = db.Column(db.String(10), nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=current_utc_time, onupdate=current_utc_time)
    updated_by_id = db.Column(db.Integer, db.ForeignKey('core.user.id', ondelete='SET NULL'), nullable=True)


class EmailDigestItem(db.Model):
    """Строка будущего общего письма (режим daily): копится здесь и
    удаляется, когда письмо ушло."""
    __tablename__ = 'email_digest_items'
    __table_args__ = (
        db.Index('ix_email_digest_items_app_created', 'application_id', 'created_at'),
        {'schema': 'core'},
    )
    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey('core.organization.id', ondelete='CASCADE'), nullable=False)
    application_id = db.Column(db.Integer, db.ForeignKey('core.applications.id', ondelete='CASCADE'), nullable=False)
    code = db.Column(db.String(50), nullable=False)
    text = db.Column(db.String(500), nullable=False)
    url = db.Column(db.String(500), nullable=True)
    # К чему относится строка (например, plan:30) — чтобы убрать её при отмене.
    ref = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=current_utc_time)


class ChatMessage(db.Model):
    __tablename__ = 'chat_messages'
    __table_args__ = (
        # Непрочитанные сообщения пользователя — для счётчика в админке.
        db.Index('ix_chat_messages_unread', 'chat_id',
                 postgresql_where=db.text('is_read = false AND is_user = true')),
        {'schema': 'core'},
    )
    id = db.Column(db.Integer, primary_key=True)
    chat_id = db.Column(db.Integer, db.ForeignKey('core.chats.id', ondelete='CASCADE'), nullable=False)
    is_user = db.Column(db.Boolean, nullable=False, default=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=current_utc_time)
    # Прочитано ли сообщение пользователя администратором (обращения
    # «Другое»): отмечается при открытии переписки в админке.
    is_read = db.Column(db.Boolean, nullable=False, default=False, server_default='false')
    chat = db.relationship('Chat', foreign_keys=[chat_id], back_populates='messages')
    
    def __repr__(self):
        return f'<Message {self.id} in chat {self.chat_id}>'


class Chat(db.Model):
    __tablename__ = 'chats'
    __table_args__ = {'schema': 'core'}
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=True)
    chat_type = db.Column(db.String(20), nullable=True)
    flow_state = db.Column(db.Text, nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('core.user.id'), nullable=False)
    created_by = db.relationship('User', foreign_keys=[created_by_id], back_populates='created_chats')
    messages = db.relationship('ChatMessage',
                              back_populates='chat',
                              cascade='all, delete-orphan',
                              passive_deletes=True,
                              lazy='dynamic')
    created_at = db.Column(db.DateTime, nullable=False, default=current_utc_time)
    updated_at = db.Column(db.DateTime, nullable=False, default=current_utc_time, onupdate=current_utc_time)