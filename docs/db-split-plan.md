# План: общая схема `core` и схемы приложений в одной базе

Ветка во всех репозиториях: `feature/core-db`.

Сейчас enPlans и erespondentN работают с одной базой PostgreSQL `energomain`
(57 МБ). Все таблицы лежат в схеме `public`, все модели — в common-models, там же
одна история миграций (43 ревизии) на таблицы обоих приложений.

Цель:
- одна база, внутри неё схемы: `core` — общие данные (пользователи, организации,
  справочники), `eresp` — erespondentN, `enplans` — enPlans; новое приложение
  получает свою схему;
- у каждого приложения свои модели и своя история миграций для своей схемы;
  common-models хранит общие модели и миграции схемы `core`;
- у каждого приложения свой пользователь базы с правом записи только в свою
  схему и в `core`.

Отдельные базы не делаем: организации и пользователи нужны всем приложениям,
с отдельными базами пришлось бы держать и синхронизировать копии справочника.

## 1. Какие таблицы куда

| Схема | Таблицы | Модели и миграции |
|---|---|---|
| `core` | `applications`, `user`, `user_roles`, `roles`, `departments`, `organization`, `regions`, `ministry`, `news`, `DirUnit`, `chats`, `chat_messages`, `notifications`, `user_app_activity`, `user_app_daily_activity` | common-models |
| `eresp` | `report`, `version_report`, `sections`, `ticket`, `message`, `DirProduct` | erespondentN |
| `enplans` | `plans`, `Plan_tickets`, `plan_approval_paths`, `plan_column_configs`, `plan_executors`, `directions`, `events`, `indicators`, `indicators_usage`, `stat_plans`, `stat_plan_values` | enPlans |
| `public` | `eres_admin_log` (создаёт движок админки, не миграции) | eres-admin |

Данные общих таблиц по-прежнему разведены по приложениям так же, как сейчас:
`user.application_id`, `news.application_id`, `user_app_*.app`,
`eres_admin_log.site_code`; чаты и уведомления — через владельца.

Код приложений не использует модели друг друга (enPlans импортирует `Report`
и `Version_report`, erespondentN — `Plan`, но нигде их не вызывает).

## 2. Как будет устроено

### Модели

- common-models: `Application`, `User`, `Role`, `user_roles`, `Department`,
  `Organization`, `Region`, `Ministry`, `News`, `DirUnit`, `Chat`,
  `ChatMessage`, `Notification`, `UserAppActivity`, `UserAppDailyActivity`.
- erespondentN (`website/models.py`): `Report`, `Version_report`, `Sections`,
  `Ticket`, `Message`, `DirProduct`.
- enPlans (`website/models.py`): `Plan`, `PlanTicket`, `PlanApprovalPath`,
  `PlanColumnConfig`, `PlanExecutor`, `Direction`, `Event`, `Indicator`,
  `IndicatorUsage`, `StatPlan`, `StatPlanValue`.

Связи общих моделей с таблицами приложений (`User.reports`, `User.plans`,
`User.tickets`, `Organization.reports`, `Organization.plans`,
`Organization.approval_paths`) объявляются со стороны моделей приложения через
`backref`. Код по-прежнему пишет `user.reports`, `user.plans`, каскадное удаление
при удалении пользователя работает как раньше. В каждом приложении у `User`
есть только связи с его собственными таблицами.

Каждой модели указывается схема: `__table_args__ = {'schema': 'eresp'}`,
внешние ключи — с именем схемы: `db.ForeignKey('core.user.id')`.

### Миграции: две истории в каждом приложении

| История | Где лежит | Схема | Таблица версии |
|---|---|---|---|
| общая | `common_models/migrations/` | `core` | `core.alembic_version` |
| приложения | `<приложение>/migrations/` | своя | `<схема>.alembic_version` |

- `include_object` в `env.py` каждой истории пропускает только таблицы своей
  схемы, поэтому автогенерация не трогает чужие таблицы.
- Изменили общую модель → миграция один раз в common-models, применяется из
  каждого приложения.
- Изменили модель приложения → миграция только в нём.
- Команды:
  - `flask db upgrade` / `flask db migrate` — миграции приложения;
  - `flask core-db upgrade` / `flask core-db migrate -m "..."` — схема `core`
    (команды регистрирует common-models);
  - `flask upgrade-all` — сначала `core`, затем приложение; её запускать при выкладке.
- Базовые ревизии (`core_0001`, `eresp_0001`, `enplans_0001`) не откатываются:
  их `downgrade` удалил бы все таблицы схемы.

### Доступ

| Пользователь базы | `core` | своя схема | чужие схемы |
|---|---|---|---|
| `app_eresp`, `app_enplans`, … | чтение и запись данных | чтение и запись данных | нет доступа |
| `energo_owner` (миграции) | владелец | владелец | владелец |

Приложения работают под своими пользователями; миграции запускаются под
владельцем: `postrgeuser=<владелец> postrgepass=… flask upgrade-all`.
Таблицы, которые потом создадут миграции владельца, получают права
автоматически (`ALTER DEFAULT PRIVILEGES`).

## 3. Этапы

### Этап А. Разнести модели по приложениям — сделано

Модели приложений перенесены в `website/models.py`, связи
`user.reports/plans/tickets`, `organization.reports/plans/approval_paths`
объявлены через `backref`, импорты поправлены. Проверено на текущей базе.

### Этап Б. Схемы и истории миграций — сделано (код)

- Модели со схемами и внешними ключами со схемой. Имена индексов прежние
  (`ix_<таблица>_<колонка>`, naming convention в `db`). Индекс
  `ix_chat_messages_unread` описан в модели. Ключ
  `plan_approval_paths.ticket_id` создаётся отдельно (`use_alter`): таблицы
  ссылаются друг на друга.
- `common_models/migrating.py`: `init_migrations`, общий `run_env(schema)` для
  `env.py`, команды `flask core-db …` и `flask upgrade-all`.
- Истории: `common_models/migrations_core/` (`core_0001`),
  `erespondentN/migrations/` (`eresp_0001`), `enPlans/migrations/`
  (`enplans_0001`). Старая история — `common_models/migrations_legacy/`.
- eres-admin: выгрузка базы (`/admin/_export/database.zip`) берёт все схемы,
  к которым есть доступ, файлы называются `схема.таблица.csv`.
- Скрипт перехода `python -m common_models.tools.move_to_schemas`:
  - без флагов — просмотр SQL и проверки (база на ревизии `d1e2f3a4b5c6`, все
    таблицы на месте, схемы пусты);
  - `--apply` — схемы, `ALTER TABLE … SET SCHEMA`, `user.is_verified NOT NULL`,
    таблицы версий с базовыми ревизиями; одной транзакцией;
  - `--roles --apply` — пользователи `app_eresp`, `app_enplans` (без пароля) и права;
  - `--reverse --apply` — вернуть всё в `public` и старую ревизию.

### Этап В. Переезд (окно технических работ)

1. На сервере: код этапа А, `flask db upgrade` по старой истории (база должна
   быть на `d1e2f3a4b5c6`).
2. Остановить оба приложения, резервная копия: `pg_dump -Fc -f before_schemas.dump energomain`.
3. Из каталога `common-models/src`:
   `python -m common_models.tools.move_to_schemas --env ../../erespondentN/website/.env`
   — просмотр, затем то же с `--apply`.
4. Выложить код этапа Б во все три репозитория (+ eres-admin), `pip install -e`
   для common-models и eres-admin.
5. В каждом приложении `flask upgrade-all` — должно ничего не применить;
   `flask core-db check` и `flask db check` — «No new upgrade operations».
6. Запустить приложения, проверить.
7. Позже, отдельно: `--roles --apply`, пароли через `\password`, перевести
   `.env` приложений на `app_eresp` / `app_enplans`.

Простой — минуты: `SET SCHEMA` меняет только метаданные.

## 4. Репетиция — проведена локально

- `energo_baseline` (пустая): `flask upgrade-all` из обоих приложений создаёт все
  таблицы; `core-db check` / `db check` — без изменений.
- `energo_test` (копия `energomain`): `move_to_schemas --apply` прошёл;
  33 таблицы, 276 275 строк — совпадает до и после; обе истории на базовых
  ревизиях; `check` в обоих приложениях — без изменений; `upgrade-all` — нечего
  применять.
- Страницы (главная, профиль, отчёты, планы, раздел проверки, читатель,
  админка, журнал, выгрузка базы) — 200.
- Запись: новые строки в `core` и схемах приложений (счётчики id работают),
  удаление пользователя каскадом удаляет его отчёты/разделы и планы/мероприятия.
- Права: `app_eresp` читает `core` и `eresp`, к `enplans` доступа нет;
  `app_enplans` — наоборот; создавать таблицы в `core` не могут.
- `--reverse --apply` вернул таблицы в `public`, повторный просмотр переноса
  снова проходит проверки.

## 5. Откат

- До начала работы пользователей: `move_to_schemas --reverse --apply` и код
  этапа А, либо восстановить резервную копию. Потерь нет.
- После начала работы: чинить вперёд.

## 6. Новое приложение

1. `CREATE SCHEMA <app>`, пользователь `app_<app>` с правами на `core` и `<app>`.
2. Модели приложения со схемой `<app>`, своя история миграций.
3. Общие модели и организации — из common-models, сразу доступны.

## 7. Оценка

| Работа | Время |
|---|---|
| Этап А | сделано |
| Этап Б | сделано |
| Репетиция | сделано |
| Переезд | ~15 минут простоя |
