# Доставка 2.58.305 — production

**Дата:** 2026-12-04 (UTC), окно деплоя 16:20–16:24 UTC.
**Кандидат:** `f892c035801f75370f6ce40cc44b4ec5812420e3` (product freeze), ветка `release-2-58-305`; docs-tip `bb7522a38` не выкатывался.
**Ревью:** `ffd835d42` / `plans/reports/release-2.58.305-review.md` — APPROVED_FOR_DEPLOY.
**Предыдущая версия:** 2.58.304 / `85e0a1d68`.

## Состав

Одобренный exec follow-up (`500df8ef2`, ревью `4fba382bf`):

- DEF-1 — интервальные запуски: grace-окно `min(period, 300 s)` и `ctx.now` больше не теряют последний из N запусков и не запускают пропущенный слот.
- OBS-1 — жизненный цикл заказа: заказ остаётся `EXECUTING`, пока многоразовое поручение не завершится.
- OBS-2 — прямой многосообщенческий ответ: явная просьба «каждым отдельно» делит ответ через тот же путь отправки; отмена прерывает пакет; negation/contrast разбираются до контраста, неоднозначность закрывается в одно сообщение.

Плюс bump 2.58.304 → 2.58.305 (5 файлов / 9 вхождений). Схема не меняется.

## Идентичность и runtime

- Манифест записан **до** рестарта (16:20:16Z): `deployed_sha=f892c0358`, `version=2.58.305`, `effect=deploy`, `previous_sha=85e0a1d68`, `previous_version=2.58.304`, `dirty_tracked=false` (требование F-2 выполнено).
- `deploy_identity.collect_identity(process_started_at=2026-12-03T16:23:14Z)` → `verified_deployed`, `checkout_sha=deployed_sha`, `dirty=false`, `version_provenance={runtime 2.58.305, manifest 2.58.305, consistent=true}`, `manifest_stale=false`.
- Один рестарт (16:23:12Z): active/running, MainPID 3486855, `NRestarts=0`, `ExecMainStatus=0`, tracked-дерево чисто.
- Загруженный код содержит новые символы: `response_extent.explicit_separate_messages`, `managed_directives._interval_expiry_grace`/`_run_expired`, `direct_chat_service._separate_answer_parts`, удержание `EXECUTING` в `shop_execution`.

## Health

- Локально `127.0.0.1:8000/healthz` → 200 ×3, `{"status":"ok","version":"2.58.305"}`.
- Публично `https://admin-bot.duckdns.org/healthz` → 200, тот же body.

## Схема, настройки, реестр, pins

- `user_version=59`, таблиц 161 / индексов 277, `schema_migrations` 48 / max 59, `pending=[]`, `total 0.0s`; новых `pre_migration_*.db` — 0.
- `bot_settings`: 566 строк, `max(updated_at)=2026-12-02 03:24:31Z`, md5(sort key=value) `86548ee78fc7729b556b0555f3ff2864` — идентично pre-deploy.
- `.env`: size 8248, mtime 1796190109, sha256[:16] `35d55427e1fc6651` — без изменений (содержимое не печаталось).
- Реестр: `CHECK OK: реестр 703 == REGISTRY, карта полна, R17-чисто`.
- Pins: `factory_set_fingerprint()=e55b2833e4bf`; `shop.task_plan` → `shop-task-plan-04` / seal `fdb020f0d8d8`.

## Журнал (с 16:23:12Z)

474 строки: ERROR 0, CRITICAL 0, INCIDENT 0, HTTP 500 0. 3 WARNING:

1. `[shop-vote] lifecycle tick failed` — `sqlite3.OperationalError: database is locked` в `expire_sessions` при стартовой конкуренции с миграциями; тот же паттерн до деплоя (111 таких строк за день) — не регрессия.
2. `loop_lag 5696 ms` в момент старта.
3. `SmartModule: embedding generation not serviceable | status=supersede`.

Scheduler started; `[shop-vote]` и managed-directives циклы живы.

## Диск и данные

- `/` 99G, used 58G, free 36G (62%) до и после.
- `disk audit`: deploy_backup keep=2 (13.5 GiB), db_backup 1 (7.4 GiB), total 20.9 GiB, immutable 0, forecast 35.8 GiB/30d; `disk cleanup --apply` → `deleted=0 bytes_freed=0`.
- Строки за окно (≥16:20:16Z): `shop_orders` 0, `shop_votes` 0, `action_directives` 0, `shop_ledger` 0.
- `task_jobs` после рестарта: 10 штатных (`initiative.event` 4, `initiative.observe` 4, `vision.media` 2), все completed; queued/running/stale = 0.

## Команды

1. `git push origin refs/heads/release-2-58-305:refs/heads/release-2-58-305` (non-force, tip `bb7522a38`).
2. На проде: `git fetch`, `git checkout -B release/2.58.305 f892c0358`; `git rev-parse HEAD` = freeze.
3. `venv/bin/python tools/release_manifest.py` (до рестарта) и сверка JSON.
4. Один `systemctl restart admin_bot`; затем `systemctl show`, curl local/public healthz, read-only identity/schema/PG/pins/registry, `journalctl --since`, `manage.py disk audit`, `manage.py disk cleanup --apply`.

## Откат

Не требовался. План: checkout `85e0a1d68` → `release_manifest.py --effect rollback` → сверка `deployed_sha=85e0a1d68` / `2.58.304` / `rollback` → один рестарт; схема та же (v59), restore БД не нужен.

## Границы

- Живой Telegram E2E (сплит ответа, grace интервалов, `EXECUTING`) по указанию не выполнялся — отдельная post-deploy приёмка (review R-3), не гейт деплоя.
- `upstream_head.reason=no_remote_ref` — у локальной ветки нет upstream; на вердикт не влияет.
- Временные артефакты удалены: `/tmp/ab305_*` → 0, локальные скрипты/выгрузки → 0.
