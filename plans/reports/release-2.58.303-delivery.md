# Release 2.58.303 — delivery + production verification

**Дата:** 2026-12-03 (UTC)
**Роль:** DevOps; деплой в production `192.255.209.205:/var/www/admin_bot`.
**Кандидат:** одобренный интегрированный product freeze `f25732a2fad8064b33f474da711a0c2e758154d7`
(assembly `plans/reports/release-2.58.303-assembly.md`, статус FROZEN); отдельного
review-файла для 2.58.303 в репозитории нет — независимое ревью выполнено в оркестрации
до выдачи deploy-задания.

## 1. Идентичность

| Роль | Значение |
|---|---|
| Задеплоен product freeze | `f25732a2fad8064b33f474da711a0c2e758154d7`, tree `441adae747341d221a911b4b26ce2ff278be5222` |
| База линии (2.58.302) | `a1d2f2bf7301c8559dcedac258c36feab75204ce` (rollback target) |
| Ветка | `release-2-58-303`, опубликована non-force; docs tip `f79297a21` **не деплоился** |
| Прод-ветка после деплоя | `release/2.58.303` |

Локально до деплоя: `git diff --shortstat f25732a2f f79297a21` = 1 файл / +47 −18
(только assembly-отчёт) → продуктовый код на docs-типе не менялся.

## 2. Pre-state (до деплоя, 11:37–11:38 UTC)

- HEAD `a1d2f2bf7`, ветка `release/2.58.302`, `APP_VERSION 2.58.302`, unit active/running,
  MainPID 3272536, `NRestarts=0`, старт 03:54:12 UTC.
- SQLite: `user_version=59`, таблиц 161, `schema_migrations` 48 / max 59;
  `action_directives` 6 (`at`=5, `interval`=1); `shop_orders=7`, `shop_order_events=52`,
  `shop_ledger=0`, `shop_votes=0`, `shop_refund_tx_bindings=0`.
- PG `bot_settings`: 566 строк, `max(updated_at)=2026-12-02 03:24:31 UTC`; `chat_profiles=4`,
  `bot_admins=3`.
- `.env`: size 8248, mtime 1796190109, sha256-префикс `35d55427e1fc6651`.
- Реестр: `CHECK OK: реестр 703 == REGISTRY`.
- Диск: 58G/99G used, **36G свободно (62%)**.
- Старый `.deploy/release.json` был устаревшим (`deployed_sha 9923cc41`, 2.58.275) —
  перезаписан на деплое штатным `tools/release_manifest.py`.
- Journal baseline 6 ч: 29 038 строк, 107 `Traceback` (в основном loop_lag faulthandler dump),
  0 строк с токеном ` ERROR ` (формат логов отличается).

## 3. Деплой

1. `git push origin release-2-58-303` (non-force, `[new branch]`, remote tip `f79297a21`).
2. На хосте: `git fetch origin --prune` → `git checkout -B release/2.58.303 f25732a2f` →
   `git rev-parse HEAD` = `f25732a2fad…` (EXACT), tree `441adae7…`.
3. `venv/bin/python tools/release_manifest.py` →
   `.deploy/release.json`: `deployed_sha=f25732a2fad8064b33f474da711a0c2e758154d7`,
   `version=2.58.303`, `effect=deploy`, `previous_sha=9923cc41…`, `dirty_tracked=false`
   (проверено **до** рестарта).
4. Один `systemctl restart admin_bot` — 11:39:57 UTC. Других рестартов не было.

## 4. Post-state и runtime identity

- HEAD `f25732a2fad8064b33f474da711a0c2e758154d7`, tree `441adae7…`, ветка `release/2.58.303`.
- `APP_VERSION = "2.58.303"`; `.deploy/release.json` — как в §3.
- Unit `admin_bot`: active/running, MainPID **3400524**, `NRestarts=0`,
  `ExecMainStatus=0`, `ActiveEnterTimestamp=2026-12-03 11:39:57 UTC`.
- Listen `127.0.0.1:8000` (bot process 3400524); отдельный uvicorn 8100 — посторонний
  процесс вне unit, не трогался.
- `/healthz` local **200** `{"status":"ok","version":"2.58.303"}`;
  public `https://admin-bot.duckdns.org/healthz` **200**, тот же JSON.
- `/api/status` (подписанный initData): HTTP **200**, `bot.version=2.58.303`, `state=polling`.
- `/api/info` **200**; `/openapi.json` 256 путей, 21 shop-маршрут.

## 5. Миграции не выполнялись — доказательство

- Журнал старта: `migrations: start | current user_version=59 | pending=[]` →
  `migrations: complete | user_version=59 | total 0.0s`; `[shop] durable service ready | migration=53`.
- `PRAGMA user_version = 59` (было 59), таблиц 161 (было 161), `schema_migrations` 48 / max 59.
- Новая `pre_migration_*.db` не создана: `find … -newermt '2026-12-03 11:39:00'` = **0**.
- На задеплоенном коде: `DIRECTIVES_SCHEMA_VERSION = 54`, `ACTION_GRANTS_SCHEMA_VERSION = 52`
  (без изменений; schema остаётся v59).

## 6. Настройки, .env, реестр, pins

- PG `bot_settings`: **566** строк (было 566), `max(updated_at)=2026-12-02 03:24:31 UTC`
  (не изменился) → сохранённые override не тронуты.
- `.env`: size 8248, mtime 1796190109, sha-префикс `35d55427e1fc6651` — без изменений.
- `chat_profiles=4`, `bot_admins=3` — без изменений.
- Реестр: `CHECK OK: реестр 703 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны`.
- Pins на проде: `FACTORY_SET_SHA256_12 = e55b2833e4bf`, `factory_set_fingerprint() = e55b2833e4bf`,
  `shop.task_plan` → `shop-task-plan-04` / seal `fdb020f0d8d8` — совпадает с assembly §3.
- Новых флагов/дефолтов релиз не вводит (code-only corrective); включать по умолчанию нечего,
  существующие настройки/override сохранены.

## 7. Journal нового boot (с 11:39:57 UTC)

- 599 строк; `ERROR/CRITICAL` **1**, `Traceback` **1**, HTTP 500 **0**.
- Единственный ERROR — известный pre-existing restart-класс 2.58.302:
  `mca_event=INCIDENT … stage=takeover reason_code=incident_opened`, fingerprint
  `watchdog.jobs|mca16|takeover|worker_lost|||experience.review|2229b52a…`; watchdog
  зафиксировал `worker_lost` для job `experience.review`, выполнявшегося в момент рестарта
  (тик 11:39:17 стартовал, shutdown 11:39:56), и сразу выполнил takeover
  `takeover_recovered` (0 потерянных пользовательских данных).
- Единственный `Traceback` — дамп потоков `services.loop_lag_watchdog` при
  `lag_ms=5894` (WARNING, не исключение); класс pre-existing: в 6 ч до рестарта
  16 таких `loop_lag`-дампов.
- Startup-строки чистые: migrations pending=[], smart/experience/directives/goodmorning
  schedulers started, shop durable ready, star reconciliation без расхождений.
- Новых классов ошибок, импорт-ошибок и 500 нет.

## 8. Pending / orphans

- `action_directives`: 6 (`at`=5, `interval`=1) — идентично pre-state, новых нет.
- `task_jobs`: `queued=1` — job `2229b52a…` `experience.review` (пере-поставлен watchdog'ом
  после рестарта, тик каждые 15 мин, следующий 11:54 UTC); `running` со stale heartbeat >600 с — **0**.
  Остальные статусы исторические (`completed` 102 175, `failed` 1212 и т.д.).
- Shop-таблицы после smoke: `shop_orders=7`, `shop_order_events=52`, `shop_ledger=0`,
  `shop_votes=0` — без изменений (write-действий не выполнялось).

## 9. Read-only smoke (без записи, Stars, генераций, опросов)

- `/healthz` (local + public) 200, version 2.58.303.
- `/api/status` 200: version 2.58.303, state polling.
- `/api/info` 200 (canon-версия читается).
- `/api/shop/catalog` + `X-Chat-Id: -1005778012842` → 200, 6 товаров:
  `personality, task, moderation, personality_vote, avatar, image_generation`;
  `checkout={state:open, paid:true, free:true, admin_bypass:true}`.
- `/api/shop/admin` 200 — 6 товаров (панель магазина, тот же service).
- `/api/shop/admin/overview` 200: `gross_xtr=0`, `refunds_xtr=0`, `net_xtr=0`,
  `pending_refunds=0`, `paid_orders=0`, `free_orders=7` (историческое значение), `kpi.active_actions=14`.
- `import handlers.shop_panel` OK (router/command/callback/pending_input присутствуют).
- Действий в Telegram не выполнялось (live-acceptance — отдельный шаг, не deploy-gate).

## 10. Диск

- `manage.py disk audit`: total 22 454 854 368 B (20.9 GiB), immutable 0;
  крупнейшие: `local_database_20261203.db` 7.92 GB (db_backup),
  `pre_deploy_258296_…db` 7.71 GB и `predeploy-258258-…db` 6.82 GB (deploy_backup keep=2).
- `manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- До/после: 58G used, **36G свободно (62%)** — без роста.
- Своих временных файлов на проде не оставлял (скрипты передавались через stdin).

## 11. Откат

- **Rollback target:** `a1d2f2bf7301c8559dcedac258c36feab75204ce` (2.58.302).
- Порядок: `git checkout -B release/2.58.302 a1d2f2bf7` →
  `venv/bin/python tools/release_manifest.py --effect rollback` →
  сверить `.deploy/release.json` (`deployed_sha == a1d2f2bf7`, `version == 2.58.302`,
  `effect == rollback`) → **один** `systemctl restart admin_bot`.
- Схема та же (v59), миграций нет, backup/restore не требуется.
- Caveat (assembly §9): директивы 2.58.303-синтаксиса (`deliver.text`-список, `clock.*`,
  `loop.separate`) старым кодом не исполнятся; на момент деплоя таких директив не создавалось
  (набор `at`=5/`interval`=1 идентичен pre-state), продлённые `expires_at` грантов остались бы в БД.

## 12. Отклонения и границы

- Единственный INCIDENT и единственный `loop_lag`-дамп — известные pre-existing классы,
  связанные с рестартом/шумом планировщика; не дефекты релиза. Takeover восстановил job.
- `queued=1` (`experience.review`) — штатная пере-постановка, не orphan; обработка следующим тиком.
- Postуровень: uvicorn на `127.0.0.1:8100` (pid 3008387) не относится к `admin_bot.service` —
  посторонний процесс, не трогался.
- Live функциональная приёмка (Telegram, канонический чат «Тестовая») — **не выполнялась**:
  отдельный шаг оркестрации, не часть deploy-gate.

## 13. Итог

Задеплоен точный одобренный product freeze `f25732a2fad8064b33f474da711a0c2e758154d7`
(2.58.303, tree `441adae7…`) одним рестартом; манифест `.deploy/release.json` записан до
рестарта и подтверждает identity. Health local+public 200 = 2.58.303, `/api/status`
version/state в норме, schema v59 без миграции, настройки/.env/реестр/pins `e55b2833e4bf`
без изменений, journal без новых классов ошибок и 500, диск и retention в норме, read-only
smoke без регрессий. Откат — code-only на `a1d2f2bf7` через `release_manifest.py --effect rollback`.
