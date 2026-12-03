# Доставка 2.58.306 — production

**Дата:** 2026-12-04 (UTC), окно деплоя 18:28–18:30 UTC.
**Кандидат:** `599fe77eb9c143becf054a7c2f96d616fc8a3ae7` (product freeze; docs-tip `0057c9b2b` не выкатывался).
**Ревью:** `7c3c680bc` / `plans/reports/release-2.58.306-review.md` — APPROVED_FOR_DEPLOY.
**Предыдущая версия:** 2.58.305 / `f892c0358`.

## Состав

Одобренное исправление интервального гранта (`172ef4c44`, ревью r6 `18608d547`):

- авторизация ограниченной interval-директивы покрывает последний слот её расписания:
  `floor = min(first_due + (max_runs−1)·period, trigger.until) + min(period, 300)`;
- расширение только для живой неистёкшей награды через `extend_grant_expiry`;
- отозванные, потреблённые и истёкшие награды не воскрешаются; non-interval и interval без `max_runs` не затрагиваются;
- собственный `expires_at` директивы не меняется — runner по-прежнему сам ограничивает исполнение.

Плюс bump 2.58.305 → 2.58.306 (5 файлов / 9 вхождений). Схема не меняется.

## Идентичность и runtime

- Манифест до рестарта (18:28:50Z): `deployed_sha=599fe77eb`, `version=2.58.306`, `effect=deploy`, `previous_sha=f892c0358`, `previous_version=2.58.305`, `dirty_tracked=false`.
- `deploy_identity` → `verified_deployed`: `checkout_sha==deployed_sha`, `dirty=false`, `version_provenance={runtime 2.58.306, manifest 2.58.306, consistent=true}`, `manifest_stale=false`, процесс 18:29:07Z.
- Блоб исправленного файла совпал с ревью: `services/managed_directives.py` = `460780a4ee94ae3b20ac60ada4b78691eb4d2372`; `_scheduled_authorization_floor` присутствует и вызывается, `extend_grant_expiry(..., not_before=...)` на месте.
- Один рестарт (18:29:05Z): active/running, MainPID 3526244, `NRestarts=0`, `ExecMainStatus=0`.

## Health

- Локально `127.0.0.1:8000/healthz` → 200 `{"status":"ok","version":"2.58.306"}`.
- Публично `https://admin-bot.duckdns.org/healthz` → 200, тот же body.
- `/api/status` без Telegram initData → 401 typed-отказ; авторизация не ослаблена.

## Схема, настройки, реестр, pins

- `user_version=59`, 161 таблица, 277 индексов, `schema_migrations` 48 / max 59, DDL не менялся, pending нет.
- `bot_settings`: 566 записей, md5 `86548ee78fc7729b556b0555f3ff2864`, `max(updated_at)=2026-12-02 03:24:31Z` — идентично pre-deploy.
- `.env`: size 8248, mtime 1796190109, sha256[:16] `35d55427e1fc6651` — без изменений.
- Реестр: `CHECK OK: реестр 703 == REGISTRY, карта полна, R17-чисто`.
- Pins: `factory_set_fingerprint()=e55b2833e4bf`; `shop.task_plan` → `shop-task-plan-04` / `fdb020f0d8d8`.

## Интервальные директивы перед деплоем

Всего 16 директив; активных interval-директив с `max_runs` — **0**. Ни одна не отменялась и не менялась; post-deploy инвентарь тот же (16 / 0). Директивы, созданные до релиза, не бэкфиллятся и сохраняют прежнее поведение — это ожидаемо, не регрессия.

## Журнал (с 18:29:05Z)

247 строк: ERROR 0, CRITICAL 0, Traceback 0, INCIDENT 0, HTTP 500 0. Один WARNING: `SmartModule: embedding generation not serviceable | status=superseded` — штатный.

## Данные и диск

- Записи в окне не писались: `action_directives` 16 (last 17:22:46Z), `action_grants` 23, `shop_orders` 23 (last 17:34:12Z), `shop_votes` 5, `shop_ledger` 0.
- `disk audit`: deploy_backup keep=2 (13.5 GiB), db_backup 1 (7.4 GiB), total 20.9 GiB, immutable 0, forecast 35.6 GiB/30d; `disk cleanup --apply` — `deleted=0`.
- `/`: 99G, used 58G, free 36G (62%).

## Команды

1. Recon: HEAD `f892c0358`, `APP_VERSION` 2.58.305, tracked-dirty пусто; read-only инвентарь директив и schema.
2. Freeze-коммит отсутствовал на origin → не-force push `599fe77eb:refs/heads/release-2-58-306`, затем `git fetch`, `git checkout -B release/2.58.306 599fe77eb`, `rev-parse HEAD` = freeze.
3. `venv/bin/python tools/release_manifest.py` (до рестарта).
4. Один `systemctl restart admin_bot`; далее `systemctl show`, curl local/public, `deploy_identity.collect_identity`, schema/PG/pins/registry, `journalctl --since`, `manage.py disk audit`, `disk cleanup --apply`.
5. Временные артефакты (`/tmp/ab306_*`) удалены.

## Откат

Не требовался. План: checkout `f892c0358` → `release_manifest.py --effect rollback` → сверка `deployed_sha=f892c0358` / `2.58.305` / `rollback` → один рестарт; схема та же (v59), restore БД не нужен. Расширенные `grant.expires_at` откату не мешают (та же колонка, без DDL).

## Отклонения

1. Ветка `release-2-58-306` отсутствовала на origin — выполнен не-force push ровно freeze-SHA, деплой этого SHA; docs-tip не выкатывался.
2. Первый recon без явного identity-файла дал `Permission denied (publickey,password)`; сразу выполнен один корректный коннект с ключом, далее без повторов; бана не наблюдалось.
3. Промежуточный вызов `release_manifest.py` до checkout записал манифест для `f892c0358/2.58.305/deploy` (те же значения, изменился только `deployed_at`) — на итоговый `previous_sha` не повлияло, подтверждено финальным манифестом и identity.

## Остаётся проверить живой приёмкой

- Реальная interval-задача N=3: 3 из 3 доставок и `grant.expires_at ≈ created + 240` (отдельная полоса, не гейт деплоя).
