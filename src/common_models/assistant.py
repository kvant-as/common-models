"""Виртуальный помощник — общий виджет чата поддержки для всех приложений.

Подключение в ``create_app``::

    from common_models.assistant import Topic, init_assistant
    init_assistant(app, topics=[
        Topic("dif", "Другое", "все остальные вопросы"),
    ])

и ``{{ cm_assistant() }}`` перед ``</body>`` в базовом шаблоне. Открыть
помощника из любой кнопки или ссылки: ``ChatModule.open()``.

Каждая тема — живая переписка с администратором: обращения видны в
админке (раздел «Обращения в поддержку», нужен eres-admin), ответ
администратора приходит пользователю в виджет и уведомлением. У темы
может быть короткая инструкция (``help``) и ссылка на справку
(``help_url``) — их показывают сразу при выборе темы, до вопроса.

У пользователя до ``max_chats`` чатов одновременно. Сотрудник с ролью
«Техподдержка» (``User.is_support``) видит в том же виджете обращения
всех пользователей своего приложения и отвечает в них; доступа к
админ-панели роль не даёт.

Чаты хранятся в общих таблицах ``chats``/``chat_messages``; приложения
разделяются через пользователя (``User.application_id``), поэтому
администратор видит только обращения своего приложения.
"""

from dataclasses import asdict, dataclass

from flask import (
    Blueprint, abort, current_app, flash, jsonify, redirect, render_template,
    request, url_for,
)
from flask_login import current_user, login_required
from markupsafe import Markup

from .applications import get_current_application_id
from .models import Chat, ChatMessage, Notification, User, UserAppActivity, db
from .timeutils import current_utc_time

__all__ = [
    "Topic", "init_assistant", "support_dashboard_rows", "unread_support_counts",
]

EXT_KEY = "cm_assistant"


@dataclass(frozen=True)
class Topic:
    key: str                 # хранится в Chat.chat_type (до 20 символов)
    title: str               # кнопка в виджете
    hint: str = ""           # пояснение в приветствии
    help: str = ""           # короткая инструкция, показывается при выборе темы
    help_url: str = ""       # ссылка «Подробнее» (например, раздел FAQ)
    admin_only: bool = False
    enabled: bool = True     # False — кнопка видна, но неактивна


DEFAULT_TOPICS = (Topic("dif", "Другое", "все остальные вопросы"),)


def _cfg():
    return current_app.extensions[EXT_KEY]


def _topic(key):
    return _cfg()["topics"].get(key)


def _is_admin():
    return bool(getattr(current_user, "is_admin", False))


def _app_chats():
    """Чаты пользователей текущего приложения."""
    query = Chat.query.join(User, User.id == Chat.created_by_id)
    app_id = get_current_application_id()
    if app_id is not None:
        query = query.filter(User.application_id == app_id)
    return query


def _support_keys():
    return list(_cfg()["topics"])


def _same_app(user):
    app_id = get_current_application_id()
    return app_id is None or getattr(user, "application_id", None) == app_id


def _is_agent():
    """Техподдержка (роль «support»): в виджете видит обращения всех
    пользователей своего приложения и отвечает на них."""
    return bool(getattr(current_user, "is_support", False))


def _can_read(chat):
    if chat.created_by_id == current_user.id:
        return True
    return ((_is_admin() or _is_agent())
            and chat.created_by is not None and _same_app(chat.created_by))


def _is_foreign(chat):
    """Чужое обращение, открытое сотрудником техподдержки."""
    return chat.created_by_id != current_user.id


def _message_json(msg):
    return {
        "id": msg.id,
        "content": msg.content,
        "is_user": msg.is_user,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


def _truncate(text, limit=140):
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _author_name(user):
    if not user:
        return "Пользователь удалён"
    full = " ".join(filter(None, [getattr(user, "last_name", None),
                                  getattr(user, "first_name", None)])).strip()
    return full or getattr(user, "email", None) or f"Пользователь №{user.id}"


def _notify_reply(chat, content):
    """Уведомление пользователю об ответе поддержки (колокольчик). Текст
    ответа в уведомление не попадает — только тема обращения; сам ответ
    читается в чате."""
    topic = _topic(chat.chat_type)
    title = topic.title if topic else "Обращение"
    db.session.add(Notification(
        user_id=chat.created_by_id,
        message=f"Новый ответ в чате поддержки по обращению «{title}»",
        created_at=current_utc_time(),
    ))


# --------------------------------------------------------------------------- #
#  API виджета
# --------------------------------------------------------------------------- #

api = Blueprint(
    "cm_assistant", __name__,
    template_folder="assistant_assets/templates",
    static_folder="assistant_assets/static",
    static_url_path="/cm-assistant-static",
)


def _error(message, status=400):
    return jsonify({"success": False, "error": message}), status


def _own_chats():
    return Chat.query.filter_by(created_by_id=current_user.id)


def _chat_summary(chat, agent=False):
    """Строка списка чатов в виджете. Для пользователя — его обращение
    (заголовок — тема), для техподдержки — обращение пользователя
    (заголовок — автор, тема отдельно). ``mine`` — последнее сообщение
    написал тот, кто смотрит; ``unread`` — сообщения другой стороны,
    которые смотрящий ещё не открывал."""
    last = chat.messages.order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).first()
    topic = _topic(chat.chat_type)
    topic_title = topic.title if topic else "Обращение"
    return {
        "id": chat.id,
        "topic": chat.chat_type,
        "title": _author_name(chat.created_by) if agent else topic_title,
        "subtitle": topic_title if agent else "",
        "preview": _truncate(last.content if last else "", 80),
        "mine": bool(last) and (last.is_user != agent),
        "updated_at": chat.updated_at.isoformat() if chat.updated_at else None,
        "unread": chat.messages.filter_by(is_user=agent, is_read=False).count(),
    }


@api.route("/chats", methods=["GET"])
@login_required
def chats():
    agent = _is_agent()
    if agent:
        rows = _support_chats().limit(_cfg()["agent_list_limit"]).all()
    else:
        rows = _own_chats().order_by(Chat.updated_at.desc()).all()
    return jsonify({
        "chats": [_chat_summary(c, agent) for c in rows],
        "max_chats": _cfg()["max_chats"],
        "agent": agent,
    })


@api.route("/<int:chat_id>/messages", methods=["GET"])
@login_required
def messages(chat_id):
    chat = db.session.get(Chat, chat_id) or abort(404)
    if not _can_read(chat):
        return _error("Нет доступа", 403)
    rows = chat.messages.order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc()).all()
    # Открывший чат прочитал сообщения другой стороны: владелец — ответы
    # поддержки, техподдержка — сообщения пользователя (как в админке).
    # Администратор, заглянувший в виджет без роли техподдержки, ничего
    # не помечает.
    if not _is_foreign(chat):
        other_side_is_user = False
    elif _is_agent():
        other_side_is_user = True
    else:
        other_side_is_user = None
    if other_side_is_user is not None:
        unread = [m for m in rows if m.is_user == other_side_is_user and not m.is_read]
        if unread:
            for m in unread:
                m.is_read = True
            db.session.commit()
    return jsonify([_message_json(m) for m in rows])


@api.route("/send-message", methods=["POST"])
@login_required
def send_message():
    data = request.get_json(silent=True) or {}
    content = (data.get("content") or "").strip()
    if not content:
        return _error("Введите сообщение")
    if len(content) > _cfg()["max_length"]:
        return _error(f"Сообщение длиннее {_cfg()['max_length']} символов")

    chat_id = data.get("chat_id")
    if chat_id:
        chat = db.session.get(Chat, chat_id)
        if chat is not None and _is_foreign(chat):
            # ответ техподдержки в обращении пользователя
            if not (_is_agent() and _can_read(chat)):
                chat = None
            else:
                return _agent_reply(chat, content)
        if chat is None:
            return _error("Чат не найден — возможно, он удалён", 404)
        topic = _topic(chat.chat_type)
        if topic is None or not topic.enabled:
            return _error("Эта тема больше недоступна. Удалите чат и создайте новый.")
    else:
        # первое сообщение нового чата
        topic = _topic(data.get("chat_type"))
        if topic is None or not topic.enabled:
            return _error("Выберите тему обращения")
        max_chats = _cfg()["max_chats"]
        if _own_chats().count() >= max_chats:
            return _error(f"Можно вести не больше {max_chats} чатов. Удалите ненужный, чтобы создать новый.")
        chat = None

    if topic.admin_only and not _is_admin():
        return _error("Эта тема вам пока недоступна", 403)

    if chat is None:
        chat = Chat(title=topic.title, created_by_id=current_user.id, chat_type=topic.key)
        db.session.add(chat)
        db.session.flush()

    limit = _cfg()["max_user_messages"]
    if chat.messages.filter_by(is_user=True).count() >= limit:
        return _error(f"В одном чате можно отправить не больше {limit} сообщений. "
                      "Создайте новый чат, если вопрос остался.")
    limit = _cfg()["max_messages"]
    if chat.messages.count() >= limit:
        return _error(f"В чате уже {limit} сообщений. Создайте новый чат.")

    message = ChatMessage(chat_id=chat.id, content=content, is_user=True)
    db.session.add(message)
    chat.updated_at = current_utc_time()
    db.session.commit()
    return jsonify({"success": True, "chat_id": chat.id, "message_id": message.id})


def _agent_reply(chat, content):
    limit = _cfg()["max_messages"]
    if chat.messages.count() >= limit:
        return _error(f"В чате уже {limit} сообщений — пользователю нужно начать новый.")
    message = ChatMessage(chat_id=chat.id, content=content, is_user=False)
    db.session.add(message)
    chat.updated_at = current_utc_time()
    if chat.created_by_id and _cfg()["notify"]:
        _cfg()["notify"](chat, content)
    db.session.commit()
    return jsonify({"success": True, "chat_id": chat.id, "message_id": message.id})


# --------------------------------------------------------------------------- #
#  Сведения об авторе обращения (для техподдержки)
# --------------------------------------------------------------------------- #

ORG_PROFILES = (
    ("is_regular", "Организация-разработчик"),
    ("is_coordinator", "Согласующая организация"),
    ("is_region_management", "Региональное управление по надзору"),
    ("is_approver", "Утверждающая организация"),
    ("is_energy_department", "Департамент по энергоэффективности"),
)
MAX_COLLEAGUES = 100


def _iso(value):
    return value.isoformat() if value else None


def _org_role_label(user):
    role = next((r for r in user.roles if r.is_org_role), None)
    return role.label if role else None


def _person(user):
    """Короткие сведения о сотруднике (для списка организации)."""
    return {
        "id": user.id,
        "name": user.full_name or _author_name(user),
        "login": user.login,
        "email": user.email,
        "telephone": user.telephone,
        "post": user.post,
        "role": _org_role_label(user),
        "is_cabinet_owner": bool(user.is_cabinet_owner),
        "is_active": user.is_active is not False,
    }


def default_user_info(user):
    """Сведения об авторе обращения: сам пользователь, его организация и
    сотрудники организации в этом же приложении. Приложение может
    передать свою функцию в ``init_assistant(user_info=...)``."""
    last_active = (db.session.query(db.func.max(UserAppActivity.last_active))
                   .filter(UserAppActivity.user_id == user.id).scalar())
    info = dict(_person(user))
    info.update({
        "patronymic_name": user.patronymic_name,
        "department": user.department.name if user.department else None,
        "system_roles": [r.label for r in user.roles if not r.is_org_role],
        "is_verified": bool(user.is_verified),
        "registered_at": _iso(user.begin_time),
        "last_active_at": _iso(last_active),
    })

    org = user.organization
    organization = colleagues = None
    if org is not None:
        organization = {
            "id": org.id,
            "name": org.full_name,
            "short_name": org.short_name,
            "ynp": org.ynp,
            "okpo": org.okpo,
            "region": org.region.name if org.region else None,
            "ministry": org.ministry.name if org.ministry else None,
            "address": org.legal_address,
            "egr_status": org.egr_status,
            "egr_checked_at": _iso(org.egr_checked_at),
            "profiles": [label for attr, label in ORG_PROFILES if getattr(org, attr, False)],
            "is_active": org.is_active is not False,
        }
        query = User.query.filter(User.organization_id == org.id)
        if user.application_id is not None:
            query = query.filter(User.application_id == user.application_id)
        people = query.order_by(User.is_cabinet_owner.desc(), User.last_name, User.first_name,
                                User.id).limit(MAX_COLLEAGUES + 1).all()
        colleagues = {
            "items": [dict(_person(p), is_author=p.id == user.id) for p in people[:MAX_COLLEAGUES]],
            "truncated": len(people) > MAX_COLLEAGUES,
        }
    return {"user": info, "organization": organization, "colleagues": colleagues}


@api.route("/<int:chat_id>/user-info", methods=["GET"])
@login_required
def user_info(chat_id):
    """Карточка автора обращения — только техподдержке и администраторам
    того же приложения, и только для чужих обращений."""
    if not (_is_agent() or _is_admin()):
        return _error("Нет доступа", 403)
    chat = db.session.get(Chat, chat_id) or abort(404)
    if not _is_foreign(chat) or not _can_read(chat):
        return _error("Нет доступа", 403)
    return jsonify(_cfg()["user_info"](chat.created_by))


@api.route("/<int:chat_id>/end", methods=["POST"])
@login_required
def end_chat(chat_id):
    chat = db.session.get(Chat, chat_id) or abort(404)
    if chat.created_by_id != current_user.id:
        return _error("Нет доступа", 403)
    db.session.delete(chat)
    db.session.commit()
    return jsonify({"success": True})


# --------------------------------------------------------------------------- #
#  Админка: обращения в поддержку (страницы в стиле eres-admin)
# --------------------------------------------------------------------------- #

admin = Blueprint("cm_assistant_admin", __name__)


@admin.before_request
def _admin_guard():
    if not current_user.is_authenticated or not _is_admin():
        abort(403)


def _admin_nav():
    site = current_app.extensions.get("eres_admin")
    return site.nav_context() if site else {}


def _support_chats():
    return (_app_chats().filter(Chat.chat_type.in_(_support_keys()))
            .order_by(Chat.updated_at.desc()))


def _row(chat):
    last = chat.messages.order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).first()
    unread = chat.messages.filter_by(is_user=True, is_read=False).count()
    topic = _topic(chat.chat_type)
    when = chat.updated_at.strftime("%d.%m %H:%M") if chat.updated_at else ""
    topic_title = topic.title if topic else chat.chat_type
    preview = _truncate(last.content if last else "", 90)
    return {
        "title": _author_name(chat.created_by),
        # у пользователя может быть несколько обращений — различаем по теме
        "subtitle": f"{topic_title} · {preview}" if preview else topic_title,
        "meta": f"{unread} новых" if unread else when,
        "unread": unread,
        "topic": topic_title,
        "url": url_for("cm_assistant_admin.thread", chat_id=chat.id),
    }


def support_dashboard_rows(limit=12):
    """Строки для панели на главной странице eres-admin."""
    return [_row(c) for c in _support_chats().limit(limit).all()]


def unread_support_counts():
    """``(непрочитанных сообщений, обращений с ними)`` — для счётчиков."""
    rows = (db.session.query(ChatMessage.chat_id)
            .join(Chat, Chat.id == ChatMessage.chat_id)
            .join(User, User.id == Chat.created_by_id)
            .filter(Chat.chat_type.in_(_support_keys()),
                    ChatMessage.is_user.is_(True), ChatMessage.is_read.is_(False)))
    app_id = get_current_application_id()
    if app_id is not None:
        rows = rows.filter(User.application_id == app_id)
    chat_ids = [r.chat_id for r in rows.all()]
    return len(chat_ids), len(set(chat_ids))


@admin.route("/", methods=["GET"])
def list_view():
    rows = [_row(c) for c in _support_chats().all()]
    return render_template("cm_assistant/admin_list.html", rows=rows, **_admin_nav())


@admin.route("/<int:chat_id>", methods=["GET", "POST"])
def thread(chat_id):
    chat = db.session.get(Chat, chat_id) or abort(404)
    topic = _topic(chat.chat_type)
    if topic is None or not _same_app(chat.created_by):
        abort(404)
    ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if request.method == "POST":
        content = (request.form.get("content") or "").strip()
        error = None
        if not content:
            error = "Введите текст ответа"
        elif chat.messages.count() >= _cfg()["max_messages"]:
            error = f"Достигнут лимит сообщений в этом чате ({_cfg()['max_messages']})."
        if error:
            if ajax:
                return _error(error)
            flash(error, "error")
            return redirect(url_for(".thread", chat_id=chat.id))

        message = ChatMessage(chat_id=chat.id, content=content, is_user=False)
        db.session.add(message)
        chat.updated_at = current_utc_time()
        if chat.created_by_id and _cfg()["notify"]:
            _cfg()["notify"](chat, content)
        db.session.commit()
        if ajax:
            return jsonify({"success": True, "message": _message_json(message)})
        return redirect(url_for(".thread", chat_id=chat.id))

    rows = chat.messages.order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc()).all()
    unread = [m for m in rows if m.is_user and not m.is_read]
    if unread:
        for m in unread:
            m.is_read = True
        db.session.commit()

    return render_template(
        "cm_assistant/admin_thread.html",
        chat=chat, messages=rows, author_name=_author_name(chat.created_by),
        topic=topic, **_admin_nav(),
    )


# --------------------------------------------------------------------------- #
#  Подключение
# --------------------------------------------------------------------------- #

def init_assistant(app, topics=DEFAULT_TOPICS, url_prefix="/api/chat",
                   admin_prefix="/admin/support-chats", max_messages=50,
                   max_user_messages=15,
                   max_length=400, max_chats=5, agent_list_limit=100,
                   notify=_notify_reply, login_endpoint="auth.login",
                   user_info=default_user_info):
    """``notify(chat, content)`` вызывается при ответе администратора
    (до commit); ``None`` — без уведомлений."""
    app.extensions[EXT_KEY] = {
        "topics": {t.key: t for t in topics},
        "max_messages": max_messages,
        "max_user_messages": max_user_messages,   # от автора чата
        "max_length": max_length,
        "max_chats": max_chats,
        "agent_list_limit": agent_list_limit,
        "user_info": user_info,         # карточка автора обращения для техподдержки
        "notify": notify,
        "login_endpoint": login_endpoint,
    }
    if "cm_assistant" not in app.blueprints:
        app.register_blueprint(api, url_prefix=url_prefix)
        app.register_blueprint(admin, url_prefix=admin_prefix)

    @app.context_processor
    def _inject():
        def cm_assistant():
            cfg = app.extensions[EXT_KEY]
            authed = current_user.is_authenticated
            visible = [asdict(t) for t in cfg["topics"].values()
                       if not t.admin_only or (authed and _is_admin())]
            try:
                login_url = url_for(cfg["login_endpoint"])
            except Exception:
                login_url = "/login"
            return Markup(render_template(
                "cm_assistant/widget.html",
                cma_topics=visible,
                cma_agent=authed and _is_agent(),
                cma_api=url_for("cm_assistant.chats").rsplit("/", 1)[0],
                cma_login_url=login_url,
                cma_max_length=cfg["max_length"],
            ))
        return {"cm_assistant": cm_assistant}
