# Release 2.58.302 — delivery + production verification

**Дата:** 2026-12-03 (UTC)
**Роль:** DevOps; деплой в production `192.255.209.205:/var/www/admin_bot`.

## 1. Идентичность релиза

| Роль | Значение |
|---|---|
| Продуктовый кандидат (задеплоен) | `a1d2f2bf7301c8559dcedac258c36feab75204ce`, tree `ccb9b236903ad8117e9deecc98db237fb39a39b7` |
| База / 2.58.301, schema v59 | `cc4ede79bda601082e98e80ff687645bd0ba18b6`, tree `2deb6db3776cc6e4724254af94112b89123c76e4` |
| Ревью | `plans/reports/release-2.58.302-review.md` @ `2a34536e` — **APPROVED**, blocking findings: none |
| Ветка | `release-2-58-302` опубликована non-force, tip `2a34536e` (docs HEAD `eb9355c5d` не деплоился) |

Проверено локально до деплоя: ветка `release-2-58-302`, продуктовый freeze `a1d2f2bf7`
(tree `ccb9b236`), `cc4ede79` — предок; рабочее дерево чистое. `git diff --name-only
cc4ede79 a1d2f2bf7` = 17 файлов (10 calendar-slice + 5 version + 2 pin), `media/` — пусто.
`services/database.py` blob `afd16c5d…` и `services/param_catalog.py` blob `fa276fe9…`
байт-идентичны базе.

## 2. Pre-state (до деплоя, 03:53 UTC)

- HEAD `cc4ede79`, ветка `release/2.58.301`, `APP_VERSION 2.58.301`, unit active/running,
  `NRestarts=0`, `ExecMainStatus=0`, MainPID 3242485, старт 02:18:35 UTC.
- SQLite: `user_version=59`, таблиц 161, `schema_migrations` 48 строк, `max=59`;
  `action_directives` — 3 строки, kind `at`=3, **calendar=0**; shop: `shop_orders=4`,
  `shop_order_events=28`, `shop_ledger=0`, `shop_votes=0`; `shop_refund_tx_bindings=0`.
- PG `bot_settings`: 566 строк, md5 `742d0464d39f23982afa401281ffefcc`,
  `max(updated_at)=2026-12-02 03:24:31 UTC`.
- `.env`: size 8248, mtime 1796190109, sha256-префикс `35d55427e1fc6651`.
- Backups: ровно один `pre_migration_20261203_001206.db` (7 931 334 656 B, 00:17 UTC);
  `backups/`: 1 daily + 2 deploy_backup (keep=2).
- Реестр: `CHECK OK: реестр 703 == REGISTRY`.
- Диск: 58G/99G used, **37G свободно (62%)**.
- Journal baseline 6 ч: 25 987 строк, 14 ERROR/CRITICAL, 71 traceback — известные классы
  (anticliche pipeline fetch/ref, database unrecoverable при прошлых shutdown, watchdog
  takeover/INCIDENT, aiogram update exceptions).

## 3. Деплой

- Публикация ветки: `git push origin release-2-58-302` (non-force, `[new branch]`).
- На хосте: `git fetch origin --prune`, `git checkout -B release/2.58.302 a1d2f2bf7`,
  затем **один** `systemctl restart admin_bot` (03:54:09 → 03:54:12 UTC).
- Миграции выполняются на старте: `migrations: start | current user_version=59 | pending=[]`
  → `complete | user_version=59 | total 0.0s`. Backup-guard не срабатывал: pending пустой.

## 4. Post-state и runtime identity

- HEAD `a1d2f2bf7301c8559dcedac258c36feab75204ce` (EXACT), tree
  `ccb9b236903ad8117e9deecc98db237fb39a39b7` (EXACT), ветка `release/2.58.302`.
- `APP_VERSION = "2.58.302"`; `/healthz` local **200** `{"status":"ok","version":"2.58.302"}`;
  public `https://admin-bot.duckdns.org/healthz` **200** с той же версией.
- `/api/status` (подписанный initData): `bot.version=2.58.302`, `state=polling`.
- Unit `admin_bot`: active/running, `NRestarts=0`, `ExecMainStatus=0`,
  MainPID **3272536**, старт 03:54:12 UTC. Рестарт ровно один.
- Scheduler: `[managed-directives] scheduler started | interval=5.0s`,
  `[managed-directives] runtime initialized`, `[shop] durable service ready | migration=53`
  (53 — версия shop-хранилища, не схемы), Star-reconciliation: 0 транзакций, 0 расхождений.

## 5. Нет миграции — доказательство

- `PRAGMA user_version = 59` (было 59), таблиц **161** (было 161),
  `schema_migrations` 48 строк / `max=59` (до и после).
- Все v52–v59-таблицы присутствуют, `v52_v59_missing = []` (action_grants/action_grant_usages/
  action_managed_actions/action_control_state/action_control_audit/action_directives+3 audit,
  shop_orders/order_events/ledger/idempotency/refund_tx_bindings, shop_votes/vote_ballots/
  vote_events/moderation_rules/checkout_sessions, image_credit_lots/reservations/free_usage,
  shop_avatar_sessions/events).
- Новая `pre_migration_*.db` не создана: `find . -maxdepth 1 -name 'pre_migration_*.db'
  -newermt '2026-12-03 03:54:00'` = **0**; файл `pre_migration_20261203_001206.db` тот же.
- `services/database.py` и `services/param_catalog.py` байт-идентичны базе; DDL/ALTER нет.

## 6. Настройки, конфиг, реестр

- PG `bot_settings`: **566** строк, md5 `742d0464d39f23982afa401281ffefcc` — **совпадает
  с pre-state**; `max(updated_at)` не изменился (2026-12-02 03:24:31 UTC). Сохранённые
  override не тронуты.
- `.env`: size 8248, mtime 1796190109, sha-префикс `35d55427e1fc6651` — без изменений.
- Реестр: `CHECK OK: реестр 703 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны`.
- Новых флагов/дефолтов нет (`calendar` в `param_catalog` отсутствует); функциональность
  включается существующим механизмом директив, без гейта и без теневого режима.

## 7. Journal нового boot (PID 3272536)

- К 03:59 UTC: 484 строки; **Traceback 0, ImportError 0, CRITICAL 0, HTTP 500 0**.
- ERROR **4**, два известных класса, оба есть в 6-часовом baseline до деплоя:
  1. **2 строки** `services.mca_events` `mca_event=INCIDENT | reason_code=incident_opened |
     stage=takeover` (03:55:17): watchdog зафиксировал `worker_lost` для двух
     initiative-задач, выполнявшихся в момент рестарта (`initiative.event`,
     `initiative.observe`) — прямое следствие остановки процесса, не traceback.
     Восстановление: `53ea4354…` завершилась на attempt 2 (`completed`);
     `162a0a3d…` — `interrupted / checkpoint_missing`, `max_attempts=1` (по дизайну не
     перезапускается). Пользовательские данные не затронуты.
  2. **2 строки** `services.anticliche_worker` (03:59:17): `pipeline_step ... step=fetch
     status=error reason=sources_unavailable` и `step=refresh status=fetch_error
     reason=wikipedia` — штатный внешний сбой Wikipedia/источников, тот же класс, что
     8 таких строк в baseline; к релизу не относится.
- Других ERROR/CRITICAL, импорт-ошибок новых модулей (`schedule_calendar`) и 500 нет.
- Startup-строки чистые: migrations pending=[], managed-directives scheduler, shop ready,
  star reconciliation.

## 8. Read-only smoke (без записи, Stars, генераций, опросов)

Подписанный initData владельца (сгенерирован на хосте из `API_TOKEN`, значения не печатались):

- `GET /api/shop/catalog` + `X-Chat-Id: -1005778012842` → **200**, 6 товаров:
  `personality, task, moderation, personality_vote, avatar, image_generation`;
  `checkout={state:open, paid:true, free:true, admin_bypass:true}`; все price_state
  `configured`.
- `GET /api/shop/admin/overview` → **200**: `gross_xtr=0`, `refunds_xtr=0`, `net_xtr=0`,
  `paid_orders=0`, `free_orders=4`, `pending_refunds=0`; orders 4, kpi `active_actions=8`.
- `GET /api/shop/admin` → **200**, 6 товаров (панель магазина — тот же service).
- `/shop` panel path: `import handlers.shop_panel` OK, зарегистрированы
  `shop_panel_router / shop_panel_command / shop_panel_callback / shop_panel_pending_input`;
  `/openapi.json` — 256 путей, все shop-маршруты на месте.
- Таблицы после smoke: `shop_orders=4`, `shop_order_events=28`, `shop_ledger=0`,
  `shop_votes=0`, `shop_refund_tx_bindings=0` — без изменений; claim/refund-записей не
  создано, модули claims/orders/store/execution байт-идентичны базе.

## 9. Диск

- До/после: 58G used, **37G свободно (62%)**, без роста.
- `manage.py disk audit`: total 22 454 854 368 B (20.9 GiB): db_backup 1 (7.4 GiB),
  deploy_backup 2 (13.5 GiB), facts_export 1, jsonl 5, other 7; immutable 0.
  `pre_migration_20261203_001206.db` (7.93 GB) лежит в корне и в audit-пул `backups/`
  не входит — сохранён как v59-якорь.
- `manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- Своих временных файлов на проде не создавалось (скрипты передавались через stdin);
  локальные `r302-*.sh` удалены.

## 10. Откат и условие REL-302-01

- Code-only revert `cc4ede79` **схемо-безопасен** (schema 59, миграций нет, backup не нужен),
  но **не behaviour-neutral** для calendar-директив: старый код трактует такую строку как
  generic-директиву и может выполнить один шаг в `next_due_at`.
- На момент деплоя и после него calendar-директив **нет**: read-only запрос к
  `action_directives` с разбором `trigger_json.kind` дал `calendar_count=0`
  (pre: kinds `{at:3}`, post: kinds `{at:3}`) — «докажи, что нечего исполнять» выполнено,
  отменять/паузить нечего. Существующая активная `at`-директива и раньше исполнялась
  старым кодом одинаково.
- Если до возможного отката появятся calendar-директивы: сначала
  `POST /api/shop/admin/directives/{directive_id}/cancel` (admin API, либо
  `cancel_directive`), затем повторить подсчёт `kind=calendar` и убедиться, что он 0;
  только после этого делать checkout/restart на `cc4ede79`. Scheduler-пауза — как
  дополнительная страховка.
- Полный restore БД не требуется и не выполнялся.

## 11. Отклонения и границы

- 2 restart-индуцированных `worker_lost` INCIDENT и 2 антишумовых anticliche fetch-ERROR
  (см. §7) — pre-existing классы, не дефекты релиза; один job не перезапускается по
  `max_attempts=1`.
- В рабочем дереве остались чужие untracked `.cache/` и
  `pre_migration_20261201_214957.db-journal` — не тронуты.
- Живой Telegram E2E для calendar-математики не выполнялся: ревью REL-302 прямо указывает,
  что для этого decision/math-слайса достаточно identity + in-repo тестов; UI не менялся.
  Реальное создание calendar-директивы и её live-срабатывание остаётся наблюдением при
  эксплуатации, не блокером доставки.
- Деплой — точный продуктовый freeze; docs HEAD `eb9355c5d` на прод не выкатывался.

## 12. Итог

Продуктовый кандидат `a1d2f2bf7` (tree `ccb9b236`), 2.58.302, schema v59 без миграции,
настройки/.env/реестр без изменений, health local+public 200, unit active NRestarts 0,
read-only shop-smoke без регрессий, диск и retention в норме. Откат возможен code-only с
выполненным условием REL-302-01 (calendar-директив нет).
