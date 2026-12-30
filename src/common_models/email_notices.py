"""Настройка писем организации — общая для всех приложений.

Приложение само решает, какие у него бывают письма: придумывает им коды и
значения по умолчанию. Здесь — хранение выбора организации и накопление
строк для общего письма раз в день::

    from common_models.email_notices import get_mode, add_digest_item

    mode = get_mode(org_id, 'plan_incoming', default='daily')
    if mode == 'daily':
        add_digest_item(org_id, 'plan_incoming', 'План на 2027 год', url)

Настройки у каждого приложения свои (``application_id``). Функции ничего не
коммитят, кроме :func:`claim_digest`.
"""
from .applications import get_current_application_id
from .models import EmailDigestItem, EmailNoticeSetting, User, db

__all__ = [
    'MODES', 'get_modes', 'get_mode', 'set_mode', 'organization_email',
    'add_digest_item', 'drop_digest_items', 'claim_digest',
]

MODES = ('on', 'daily', 'off')


def get_modes(organization_id):
    """{код: режим} — только то, что организация меняла."""
    rows = EmailNoticeSetting.query.filter_by(
        organization_id=organization_id, application_id=get_current_application_id()).all()
    return {row.code: row.mode for row in rows}


def get_mode(organization_id, code, default='on'):
    if not organization_id:
        return default
    row = EmailNoticeSetting.query.filter_by(
        organization_id=organization_id, application_id=get_current_application_id(), code=code).first()
    return row.mode if row else default


def set_mode(organization_id, code, mode, user_id=None):
    if mode not in MODES:
        raise ValueError(f'Неизвестный режим: {mode}')
    app_id = get_current_application_id()
    row = EmailNoticeSetting.query.filter_by(
        organization_id=organization_id, application_id=app_id, code=code).first()
    if row is None:
        row = EmailNoticeSetting(organization_id=organization_id, application_id=app_id, code=code)
        db.session.add(row)
    row.mode = mode
    row.updated_by_id = user_id


def organization_email(organization_id):
    """Почта организации в текущем приложении: сначала ответственного за
    кабинет, затем любого действующего сотрудника, у которого она есть."""
    user = User.query.filter(
        User.organization_id == organization_id,
        User.application_id == get_current_application_id(),
        User.is_active.is_(True),
        User.email.isnot(None), User.email != '',
    ).order_by(User.is_cabinet_owner.desc(), User.id).first()
    return user.email if user else None


def add_digest_item(organization_id, code, text, url=None, ref=None):
    db.session.add(EmailDigestItem(
        organization_id=organization_id, application_id=get_current_application_id(),
        code=code, text=text[:500], url=url, ref=ref))


def drop_digest_items(code, ref=None, organization_id=None):
    """Убирает ещё не отправленные строки: событие отменили или письма выключили."""
    query = EmailDigestItem.query.filter_by(application_id=get_current_application_id(), code=code)
    if ref is not None:
        query = query.filter_by(ref=ref)
    if organization_id is not None:
        query = query.filter_by(organization_id=organization_id)
    query.delete(synchronize_session=False)


def claim_digest(before):
    """Забирает накопленное до ``before``: {(организация, код): [(текст, url)]}.
    Строки удаляются тем же запросом, поэтому при нескольких процессах
    сайта письмо отправит только один."""
    table = EmailDigestItem.__table__
    rows = db.session.execute(
        table.delete()
        .where(table.c.application_id == get_current_application_id(), table.c.created_at < before)
        .returning(table.c.id, table.c.organization_id, table.c.code, table.c.text, table.c.url)
    ).fetchall()
    db.session.commit()
    result = {}
    for row in sorted(rows, key=lambda r: r.id):
        result.setdefault((row.organization_id, row.code), []).append((row.text, row.url))
    return result
