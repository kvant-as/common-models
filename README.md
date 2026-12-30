# common-models

Shared code for the Flask apps [erespondentN](../erespondentN) and
[enPlans](../enPlans): shared database models, migrations of the `core` schema
and helper modules.

## Install

Keep the folder next to the apps and install it into each app's `.venv`:

```
pip install -e ../common-models
```

## Modules

| Module | Provides |
|---|---|
| `common_models` | `db` and shared models: users, roles, organizations, reference data, chat, notifications |
| `migrating` | per-schema migrations: `init_migrations`, `run_env`, `core-db` and `upgrade-all` commands |
| `sessions`, `session_ui` | idle-timeout sessions, `session_required`, countdown and auto-logout |
| `activity` | `touch_user_activity` — when a user was last active in each app |
| `assistant` | support chat widget (virtual assistant) |
| `mailer` | email send queue (`get_email_queue`) |
| `email_notices` | which emails an organization receives, daily digest items |
| `logs` | `setup_logging(app)` |
| `egr` | organization data from the EGR register by UNP |

Other modules are small shared helpers; each one describes itself in its docstring.

Report and plan models are not here: they live in each app's `website/models.py`.

## Database and migrations

One PostgreSQL database; each part has its own schema and migration history:

| Schema | Contents | Migration history |
|---|---|---|
| `core` | users, roles, organizations, reference data, chat, notifications | `common_models/migrations_core/` |
| `eresp` | erespondentN reports | `erespondentN/migrations/` |
| `enplans` | enPlans plans | `enPlans/migrations/` |

Commands (run from an app folder):

```
flask --app main upgrade-all                # apply everything: core, then the app schema
flask --app main core-db migrate -m "..."   # after changing a shared model (from ONE app)
flask --app main db migrate -m "..."        # after changing an app model
flask --app main core-db current | check    # revision / pending changes of core
flask --app main db current | check         # same for the app schema
```

A new model declares its schema (`__table_args__ = {'schema': 'core'}`) and uses
schema-qualified foreign keys (`db.ForeignKey('core.user.id')`). Migrations run
as the owner of the tables.

Moving a database from the old single migration history to schemas: see
[docs/db-split-plan.md](docs/db-split-plan.md).

## Settings

Logging, email and other shared modules read their settings from the app's
`.env` / `app.config`; the keys are listed in each module's docstring.

## License

Proprietary software, see [LICENSE](LICENSE).
