# common-models

Shared code for the kvant-as Flask apps (`enPlans`, `erespondentN`):

| Module | What it provides |
| --- | --- |
| `common_models` | Flask-SQLAlchemy `db` + all ORM models, re-exported at package root |
| `common_models.timeutils` | quarter / report-year helpers, `current_utc_time` |
| `common_models.logs` | `setup_logging(app)`, `get_logger()`, `log_with_extra()` |
| `common_models.mailer` | rate-limited SMTP send queue (`get_email_queue()`) |
| `common_models.activity` | `touch_user_activity(user_id, app)` — per-app first-seen / last-active |
| `common_models.sessions` | idle-session JWT cookie + `session_required` guard, config-driven |
| `common_models/migrations/` | the single Alembic history for the shared database |
| — | admin engine moved to the separate `eres-admin` package |
| `common_models/templates/` | shared Jinja templates (`macros/svg_icons.html`) |

## Install (editable, for local development)

Check the repo out next to the apps and install it into each app's venv:

```
d:/work/eres/
├─ common-models/
├─ enPlans/
└─ erespondentN/
```

```
pip install -e ../common-models
```

Consumers resolve the bundled templates with
`importlib.resources.files("common_models") / "templates"`.

## Environment variables

### Logging (`common_models.logs`)

| Key | Default | Meaning |
| --- | --- | --- |
| `LOG_LEVEL` | `INFO` | Root level: DEBUG/INFO/WARNING/ERROR/CRITICAL |
| `LOG_JSON` | `false` | Emit console logs as JSON instead of coloured text |
| `LOG_STATIC_REQUESTS` | `false` | Keep `GET /static/` lines from werkzeug |
| `LOG_TO_FILE` | `false` | Also write JSON logs to a rotating file |
| `LOG_DIR` | `logs` | Folder for the log file, relative to the project root |
| `LOG_FILE` | `<app>.json` | File name inside `LOG_DIR` |

When `LOG_TO_FILE` is on, a `logs/` folder is created in that app's project
root and logs are written to `logs/<LOG_FILE>` as JSON
(`RotatingFileHandler`, 5 MB × 5 backups).

### Mail (`common_models.mailer`)

| Key | Default | Meaning |
| --- | --- | --- |
| `SMTP_HOST` | — | SMTP server host (required) |
| `EMAILS_PER_MINUTE` | `6` | Per-account send rate |
| `EMAILS_DAILY_LIMIT` | `10000` | Per-account daily cap |
| `ACC_<n>_EMAIL` / `ACC_<n>_PASS` | — | Sender accounts, numbered from 1 |

Each app keeps its own `website/email.py` (subject map) and
`website/email_html.py` (branded HTML) and pushes ready messages in via
`get_email_queue().add(to, subject, html, email_type)`.

## User activity per app

`user.begin_time` is the global account-creation date (auto-stamped by the
column default). Per-app presence lives in the `user_app_activity` table
(`UserAppActivity` model): one row per `(user_id, app)` with `first_seen` and
`last_active`.

Each app sets `APP_NAME` in its config (`enplans` / `erespondentn`) and calls
`touch_user_activity(user.id, current_app.config["APP_NAME"])` from the
`session_required` guard. Writes are throttled (default 60 s) and errors are
swallowed, so it is safe on every request.

```python
# "last active anywhere" for a user
db.session.query(db.func.max(UserAppActivity.last_active)).filter_by(user_id=uid).scalar()

# per-app breakdown
UserAppActivity.query.filter_by(user_id=uid).all()
```

The table is created by `db.create_all()` on startup; no Alembic migration is
needed.

## Sessions (`common_models.sessions`)

Idle-session tracking (short-lived JWT cookie + `session_required` decorator +
`build_session_info` / `get_session_time_left` / `create_login_response` …) is
shared. `session_required` refreshes the cookie, enforces the idle timeout, and
calls `touch_user_activity` on each pass. Each app keeps a thin
`website/sessions.py` that re-exports this module.

Per-app behaviour comes from `app.config`:

| Key | Default | |
| --- | --- | --- |
| `SESSION_TOKEN_COOKIE` | `session_token` | idle-token cookie name |
| `SESSION_TIMEOUT_PRIVILEGED` | `timedelta(hours=9)` | timeout for privileged users |
| `SESSION_TIMEOUT_DEFAULT` | `timedelta(minutes=60)` | timeout for everyone else |
| `SESSION_PRIVILEGED_ATTRS` | `('is_admin','is_auditor','is_approver','is_reader')` | flags granting the long timeout |
| `SESSION_LOGIN_ENDPOINT` | `views.login` | logout redirect target |
| `SESSION_DEFAULT_REDIRECT` | `views.profile` | default target of `create_login_response` |
| `SESSION_ENFORCE_IN_DEBUG` | `False` | keep enforcing the timeout when `app.debug` |

`setup_logging` also prints an init banner with `APP_NAME` and the
password-masked `SQLALCHEMY_DATABASE_URI`.

## Database migrations

One PostgreSQL database, one schema per part, one Alembic history per schema:

| Schema | Tables | History | Version table |
|---|---|---|---|
| `core` | users, roles, organizations, regions, ministries, news, `DirUnit`, chat, notifications, activity | `common_models/migrations_core/` | `core.alembic_version` |
| `eresp` | erespondentN models (`website/models.py`) | `erespondentN/migrations/` | `eresp.alembic_version` |
| `enplans` | enPlans models (`website/models.py`) | `enPlans/migrations/` | `enplans.alembic_version` |

Models declare their schema (`__table_args__ = {'schema': 'core'}`) and use
schema-qualified foreign keys (`db.ForeignKey('core.user.id')`). Relations from
shared models to app tables (`user.reports`, `user.plans`, …) are declared in the
app models via `backref`. Each history only sees the tables of its own schema.

The app wires it up with `common_models.migrating`:

```python
from common_models.migrating import init_migrations
init_migrations(app, db, migrate, schema="eresp",
                directory=os.path.join(app.root_path, "..", "migrations"))
```

```
flask upgrade-all                      # deploy: core first, then the app schema
flask core-db migrate -m "..."         # after changing a shared model (from ONE app)
flask core-db upgrade | current | check | history | downgrade | stamp
flask db migrate -m "..."              # after changing an app model
flask db upgrade | current | check | ...
```

`flask core-db migrate` writes the revision into this package — keep
`common-models` installed with `pip install -e` while developing. Migrations
must run as the owner of the tables; if the app itself connects as `app_eresp`
/ `app_enplans`, override the user for the command (`postrgeuser=… flask upgrade-all`).

A new app gets its own schema: models with `{'schema': '<app>'}`, a
`migrations/` folder whose `env.py` calls `run_env('<app>')`, and
`init_migrations(..., schema='<app>')`.

The old single history (43 revisions, last `d1e2f3a4b5c6`) is kept for
reference in `common_models/migrations_legacy/`. A database still on it is moved
to schemas with `python -m common_models.tools.move_to_schemas` — see
`docs/db-split-plan.md`.

## Admin

The admin panel engine moved to its own package, **eres-admin**
(`D:\work\eres\eres-admin`). Each app keeps its registry in `website/admin.py`
and imports `from eres_admin import AdminSite, Field`.

