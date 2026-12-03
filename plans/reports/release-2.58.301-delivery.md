# Release 2.58.301 — delivery + production verification

- Кандидат (product): `40abe81a02bec0125499ca83a01c7360be715500`, tree `2f2070f4f339d8d01fdb29a04063ffa119f61000`.
- Merge: `731f690cf0c7363cc1ec99b11dd05b0ba8a31094`, tree `423f674674c0010ac0ad91ac4db0eb7ad33e814a`, parents `717ca6e02` (production 2.58.300) + `55e67d122` (agentic slice); оба родителя — предки, base ancestor проверен.
- Ревью: `plans/reports/release-2.58.301-review.md` @ `cc4ede79` — APPROVED_FOR_RELEASE_PREPARATION, blocking: none.
- Ветка `release-2-58-301` опубликована non-force (`origin/release-2-58-301` = `cc4ede79bda601082e98e80ff687645bd0ba18b6`).
- Задеплоен точный ref ветки `cc4ede79`, tree `2deb6db3776cc6e4724254af94112b89123c76e4`; дельта к product `40abe81a` — **только** `plans/reports/release-2.58.301-assembly.md` и `release-2.58.301-review.md` (docs). Продуктовые файлы идентичны одобренному дереву `2f2070f4`.
- Ветка `SHOP-SCHEDULE-CALENDAR-01` (`e8506ebb7`) в задеплоенный ref **не входит** (объект отсутствует на проде/не предок).

## Идентичность и runtime

- До деплоя: HEAD `717ca6e02`, ветка `release/2.58.300`, `APP_VERSION 2.58.300`, unit active, `NRestarts=0`, MainPID 3229347, `PRAGMA user_version=59`.
- После: HEAD `cc4ede79` (identity EXACT), tree `2deb6db3`, `APP_VERSION 2.58.301`, ветка `release/2.58.301`.
- `/healthz` local `127.0.0.1:8000` → HTTP 200 `{"status":"ok","version":"2.58.301"}`; public `https://admin-bot.duckdns.org/healthz` (Caddy → 127.0.0.1:8000) → HTTP 200, тот же body.
- Unit `admin_bot`: active/running, `NRestarts=0`, `ExecMainStatus=0`, MainPID 3242485, старт 2026-12-03 02:18:35 UTC; один рестарт.
- Оговорка: первый health-запрос был на :8080 (000, порт не тот), затем обнаружен фактический listener `127.0.0.1:8000`; на результат не повлияло.

## Схема: миграции не требовались

- `[database] migrations: start | current user_version=59 | pending=[]` → `complete | user_version=59 | total 0.0s`.
- `PRAGMA user_version = 59`, 48 строк `schema_migrations` (v12..v59), `max=59`; v52–v59 на месте: `action_grants_v52, shop_durable_v53, managed_directives_v54, shop_votes_v55, image_credits_v56, shop_avatar_v57, shop_panel_drafts_v58, shop_claims_v59`.
- Таблиц 161 (как до деплоя).
- `services/database.py` blob `afd16c5d…` и `services/shop_execution.py` blob `1f2ad478…` **байт-идентичны** base `717ca6e02`; `git diff --stat base..HEAD` по `database.py/shop_execution/shop_claims/shop_store/shop_orders/shop_catalog/param_catalog` пуст.
- Новых backup нет: в каталоге ровно один `pre_migration_20261203_001206.db`, 7 931 334 656 B, mtime 1796257051 — не изменён; в журнале `pre-migration copy` = 0, `migration v…` = 0.

## Журнал нового boot

- 342 строки от 02:18:30 UTC: ERROR **0**, CRITICAL **0**, Traceback **0**, ImportError **0**, `client has been closed` **0**, HTTP 500 **0**; `durable service ready` = 1.
- Позже (02:23:39) появились 2 строки ERROR известного pre-existing класса `services.anticliche_worker … step=fetch/fetch_error reason=wikipedia` (тот же класс, что в baseline 2.58.297: anticliche/wikipedia fetch_error). Новых классов нет.
- WARNING нового boot: 1 — `SmartModule: embedding generation not serviceable | index=smart_archive` (известный класс).

## Сохранность настроек, .env, реестра

- PG `bot_settings`: **566** строк, digest `66d1afc7811c0b4e` (key=value, порядок key), `max(updated_at)=2026-12-02 03:24:31 UTC`, строк с `updated_at` после старта деплоя — **0**.
- `.env`: размер 8248, mtime 1796190109, sha256-префикс `35d55427e1fc6651` — без изменений.
- Реестр: `tools/gen_param_registry_round1025.py --check` → `CHECK OK: реестр 703 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны`.
- Media/keys не трогались.

## Диск и retention

- Свободно 36 GB до → **37 GB** после (62% used).
- `manage.py disk audit`: `total_bytes=22 454 854 368` (20.9 GiB): `db_backup` 1 × 7.4 GiB (`local_database_20261203.db`), `deploy_backup` 2 × 13.5 GiB (keep=2), immutable 0.
- `manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- Свои `/tmp`-файлы (`rel301_*.py|json|html`, `ah_301.json`) удалены, проверено (`ls` пусто). Чужие pre-existing артефакты (`/tmp` прежних сессий, untracked `.cache/`, `pre_migration_20261201_214957.db-journal`) не тронуты.

## Доказательство, что задеплоен именно agentic-код

- `services/managed_directives.py:3073` — `await proxy.assert_live()` непосредственно перед `sender(...)` (строка 3081), комментарий: «final text is a real external effect… a stale generation never publishes». Это live-gate отмены/emergency stop на финальной доставке.
- `services/managed_directives.py:186` — `TRIGGER_KINDS = frozenset({TRIGGER_AT, TRIGGER_INTERVAL, TRIGGER_EVENT})`; `_next_due_after_run` (1096) обслуживает только at/interval/event.
- `grep -c 'calendar|weekday|rrule|cron' services/managed_directives.py` = **0** — календарных расписаний в задеплоенном файле нет.
- Declared-tool gate присутствует: `self._declared_tools` (2689), router отклоняет недекларированные инструменты до проверок/БД.
- Хранилище директив: 3 строки, все созданы до деплоя (1796212046 / 1796212372 / 1796214359), `updated_at = created_at`, изменений нет. Из них 1 `active` (тестовый заказ «говори как пират», `next_due_at=expires_at=1796298446` ≈ 2026-12-03 11:47 UTC, run_count 0, lease пуст) и 2 `completed`. Деплой новых директив не создал; активная — pre-existing состояние, не «неожиданная» работа от релиза.

## Read-only smoke (без Stars, покупок, сообщений)

Авторизация: валидный подписанный `X-Telegram-Init-Data` (глобальный admin) + `X-Chat-Id: -1005778012842`; без initData каталог отвечает 401 (ожидаемо).

- `GET /api/shop/catalog` 200: 6 товаров (`personality, task, moderation, personality_vote, avatar, image_generation`), у всех `price_xtr=0`, `price_label="Бесплатно"`, `availability=available`, `executor_available=true`, `purchasable=true`; `checkout={state:open, paid:true, free:true, admin_bypass:true, reason:null}`; присутствуют `auction`, `currency`, `is_global_admin`.
- `GET /api/shop/admin/overview` 200: finance `gross/net = 0`, `paid_orders=0`, refunds 0.
- `GET /api/shop/admin` 200: `ok`, `products`, `checkout`, `currency`, `note`.
- Mini App `/web/` 200 (HTML 1.5 MB), `/web/app.js` 200; в отданном HTML `shop` ×715, «Магазин» ×3, `panel` ×77 — путь рендера панели магазина отдаётся.
- БД магазина не изменилась: `shop_orders=4`, `shop_order_events=28` (max `at`=112 ≪ epoch деплоя), `shop_ledger=0`, `shop_service_claims=0`, `shop_votes=0`, `shop_checkout_sessions=2` — те же pre-existing значения; claim/refund регрессий не наблюдалось.
- Реальных Stars, заказов, сообщений в чаты владельца не было.

## Откат (code-only, схема v59 остаётся)

```
cd /var/www/admin_bot
git fetch origin
git checkout -B release/2.58.300 717ca6e02f1ab2b856b4143e48b19095c7151e7c
systemctl restart admin_bot
```

Проверить: HEAD `717ca6e02`, `APP_VERSION 2.58.300`, `/healthz` local+public 200 с `2.58.300`, `PRAGMA user_version=59`, `migrations: pending=[]`, новых `pre_migration_*` нет, unit active `NRestarts=0`. Миграций/DDL этот релиз не применял, поэтому откат схемы не требуется.

## Отклонения и честные ограничения

- Задеплоен docs-tip `cc4ede79` (tree `2deb6db3`), продуктовые файлы которого идентичны одобренному дереву `2f2070f4`; это та же схема, что в 2.58.297 (деплой ref ветки, product — предок).
- Public health идёт через Caddy (`admin-bot.duckdns.org`), nginx на хосте не используется; поиск server_name в nginx был пустым — не дефект.
- Live Telegram-рендер in-chat панели и реальные agentic-сценарии в этом релизе не запускались по ограничению задачи (никаких сообщений/покупок); проверены серверный payload, каталог, admin-overview и отдача Mini App.
- Активная pre-existing директива (см. выше) исполнится в ~11:47 UTC 03.12.2026 в тестовом чате, если её не отменить; она создана до релиза и относится к тестовым данным владельца.
- `billing.image_pack_price_xtr` не задан (0) — pre-existing продуктовое состояние, не менялось.
