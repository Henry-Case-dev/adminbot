# Доставка 2.58.304 — production

**Дата:** 2026-12-04 (UTC), окно деплоя 15:39:07 UTC.
**Кандидат:** `85e0a1d68141222435e2d6c4ac29ee1496c82ee9` (tree `4100833b5fde69785b660849727aa6f900fa46e3`), ветка `release-2-58-304`.
**Ревью:** `668e97986` / `plans/reports/release-2.58.304-review.md` — APPROVED_FOR_DEPLOY.
**Предыдущая версия:** 2.58.303 / `f25732a2f`.

## Состав

Три одобренных исправления голосований (`5fe13292e`, ревью `2c2c49515`):

- VOTE-REC-01 — идемпотентное восстановление уже учтённого managed-действия (CAS ровно один раз, без возврата).
- GRANT-WINDOW-01 — грант голосования покрывает окно опроса (poll + 1800 с).
- VOTE-SELFCLOSE-01 — самозакрытый опрос считает сохранённые бюллетени и сообщает достоверный `closed_source`.

Плюс bump версии 2.58.303 → 2.58.304 (5 файлов / 9 вхождений). Схема не меняется.

## Идентичность и runtime

- До: HEAD `f25732a2f` / 2.58.303, MainPID 3400524, `NRestarts=0`, tracked-дерево чисто.
- После: HEAD `85e0a1d68` точно, ветка `release/2.58.304`, `APP_VERSION=2.58.304`, `DIRTY_TRACKED=0`.
- `.deploy/release.json` записан **до** рестарта: `deployed_sha=85e0a1d68…`, `version=2.58.304`, `effect=deploy`, `previous_sha=f25732a2f…`, `previous_version=2.58.303`, `dirty_tracked=false`.
- `deploy_identity.collect_identity(process_started_at=2026-12-03T15:39:09Z)` → `verified_deployed`, `version_provenance={runtime 2.58.304, manifest 2.58.304, consistent=true}`.
- Unit active/running, MainPID 3472271, `NRestarts=0`, `ExecMainStatus=0`; один рестарт; health готов через ~6 с.
- Загруженный код содержит новые символы: `services.action_grants._managed_action_identity`, `services.shop_grants._requires_vote`, `services.shop_votes.vote_grant_term_seconds`.

## Health

- `http://127.0.0.1:8000/healthz` → 200 `{"status":"ok","version":"2.58.304"}` (3 проверки, последняя 15:43 UTC).
- `https://admin-bot.duckdns.org/healthz` → 200, тот же body.
- `/api/status` (подписанный initData) → 200, `bot.version=2.58.304`, `bot.state=polling`.
- `/api/info` → 200; `/openapi.json` → 200, 256 путей / 21 shop (включая `/api/shop/admin/votes/{vote_id}/cancel`).

## Схема

- `user_version=59` (было 59), таблиц 161, индексов 277, `schema_migrations` 48 / max 59.
- Журнал миграций: `pending=[]`, `total 0.0s`; `[shop] durable service ready | migration=53`.
- Новых `pre_migration_*.db` за окно деплоя: 0. Backup/restore не требовался.

## Настройки, реестр, pins, данные

- PG `bot_settings`: 566 строк, md5 `c02dece7e58c4178b7c5004d157bdd3f`, `max(updated_at)=2026-12-02 03:24:31 UTC` — идентично pre-deploy.
- `chat_profiles=4`, `bot_admins=3` — без изменений.
- `.env`: size 8248, mtime `1796190109`, sha256-префикс `35d55427e1fc6651` — без изменений (содержимое не печаталось).
- Реестр: `CHECK OK: реестр 703 == REGISTRY, карта полна, R17-чисто`.
- Pins: `factory_set_fingerprint()=e55b2833e4bf` == `FACTORY_SET_SHA256_12`; `shop.task_plan` → `shop-task-plan-04` / seal `fdb020f0d8d8`.
- Write-window после 15:39:07: `shop_orders` 14 (max 13:45:24), `shop_votes` 2 (max 13:45:25), `action_directives` 11 (max 12:31:48), `shop_ledger=0` — 0 строк, созданных после деплоя. `task_jobs` после рестарта: 72 штатные (`initiative.*`), все completed, failed=0, queued=0, stale running=0.

## Журнал

С 15:39:07 UTC: 560 строк, ERROR 0, CRITICAL 0, Traceback 0, HTTP 500 0, INCIDENT 0; 4 scheduler-started; startup-строки чистые (в отличие от 2.58.303, где был restart-`worker_lost`).

## Диск

- `/` 99G, used 58G, free 36G (62%) до и после; роста нет.
- `disk audit`: deploy_backup keep=2 (два `pre_deploy_*` 7.71 GB / 6.82 GB), db_backup `local_database_20261203.db` 7.92 GB, immutable 0, forecast 35.9 GiB/30d.
- `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- Временные файлы деплоя (`/tmp/ab304_*`) удалены, остаток 0.

## Команды

1. `git fetch origin --prune 'refs/heads/release-2-58-304:refs/remotes/origin/release-2-58-304'` → tip `023a3ed75`, freeze присутствует, ancestor-проверка yes.
2. `git checkout -B release/2.58.304 85e0a1d68141222435e2d6c4ac29ee1496c82ee9`; `git rev-parse HEAD` = `85e0a1d68…`.
3. `venv/bin/python tools/release_manifest.py` (до рестарта) → сверка sha/version/effect.
4. `systemctl restart admin_bot` (один раз, 15:39:07 UTC); далее `systemctl show`, `curl` local/public healthz, read-only проверки identity/schema/PG/pins/registry, `journalctl --since`, `manage.py disk audit`, `manage.py disk cleanup --apply`.

## Откат

Не требовался. Готовый план: checkout `f25732a2f` → `venv/bin/python tools/release_manifest.py --effect rollback` → сверка `deployed_sha=f25732a2f` / `2.58.303` / `rollback` → один `systemctl restart admin_bot`. Схема та же (v59), restore БД не нужен.

## Отклонения и границы

- Ветка `release-2-58-304` опубликована перед деплоем (non-force), tip `023a3ed75` — docs-only, продукт `85e0a1d68`.
- `ADMINBOT_DEPLOYED_SHA` в unit-env не задан; identity подтверждена манифестом и `verified_deployed` с process_start после манифеста.
- `GET /api/shop/admin` с подписанным initData вернул авторизационную ошибку (тестовый admin не в global-admin scope); read-only smoke магазина не выполнялся, write-действий нет.
- Live Telegram-сценарии (self-close/tally, восстановление оплаченного голоса, изменение/отзыв голоса) не выполнялись — отдельная приёмочная полоса.
