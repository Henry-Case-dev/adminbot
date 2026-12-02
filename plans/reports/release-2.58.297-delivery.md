# Release 2.58.297 — delivery + production verification

- Кандидат: `ce28a2943058b982208b01a119ac5d89459bd7bb`, tree `46edcbd2fed24ba6ab6f15dbfb170455db3448c2`.
- База / откат: `3d0c0fce0bd2ccd2ea75c552893cfbe74577769f` (2.58.296, schema v54), предок кандидата.
- Ревью: `plans/reports/release-2.58.297-review.md` @ `0c71bf462` — APPROVED_FOR_DEPLOY; дельта `ce28a2943..0c71bf462` вне `plans/reports` **пустая** (два docs-файла ревью/сборки).
- Ветка `release-2-58-297` запушена non-force, tip `0c71bf46262d3e2528a7f4eeb1a1cca530e1bb35`.
- Доставлен и запущен **точный ref** `0c71bf462` (tree `373cd1a5fa85b5ad4d107b55e1af425ac25276c9`); продуктовый кандидат `ce28a2943` — его предок.

## Идентичность и runtime

- До деплоя: HEAD `3d0c0fce0`, ветка `release/2.58.296`, `APP_VERSION 2.58.296`, unit active, `NRestarts=0`, MainPID 2912581.
- После: HEAD `0c71bf462` (identity EXACT), `APP_VERSION 2.58.297`, `/healthz` local и public `{"status":"ok","version":"2.58.297"}` HTTP 200; `/api/status` (signed initData) — `bot.version=2.58.297`, `state=polling`.
- Unit `admin_bot`: active/running, `NRestarts=0`, `ExecMainStatus=0`, MainPID 2979269 (11:03:22 UTC), второй рестарт MainPID 2983315 (11:15:31 UTC).
- Время старта с миграцией: health 200 через 535 s (backup-guard 516.7 s).

## Pre-migration backup и retention

- Размер БД до миграции: `local_database.db` 8 254 636 032 B + WAL 24 950 752 B; guard-требование `(db+wal)×2.0` = 16 559 173 568 B; свободно 40 460 001 280 B — запас есть, проверка прошла.
- Штатный fail-closed guard (`services.memory_backup.migration_backup`, `VACUUM INTO` + read-back) создал **одну** копию `pre_migration_20261202_110327.db` — 7 774 748 672 B (7.77 GB), 11:09 UTC; журнал: `pre-migration copy created + read-back ok`, guard done 516.7 s.
- Независимый read-back копии: открывается read-only, `user_version=54`, 148 таблиц, `max(schema_migrations)=54` — консистентный v54-снимок.
- Retention: `keep=1` для `pre_migration_*` — прежняя v54-копия `pre_migration_20261202_064038.db` ротирована; в каталоге ровно одна `pre_migration_*.db`. Дополнительно: 1 daily (7.64 GB), 2 deploy_backup (7.71 + 6.82 GB) по политике keep=2, `pre_migration` вне deploy-пула. Новых неограниченных копий не создавалось.

## Схема 54 → 57

- `PRAGMA user_version = 57`; таблиц 148 → **158**, индексов 240 → 266 (включая autoindexes).
- `schema_migrations` ровно по одной строке: `(52, action_grants_v52)`, `(53, shop_durable_v53)`, `(54, managed_directives_v54)`, `(55, shop_votes_v55)`, `(56, image_credits_v56)`, `(57, shop_avatar_v57)`; дублей версий 0. `applied_at` монотонно: 54 = 1796194171 < 55/56/57 = 1796209923 — **v55 не применялся до v54**; guard `_guard_shop_votes_requires_directives` в коде вызывается до runner.
- v52/v53/v54 целы: `action_grants`, `action_grant_usages`, `action_managed_actions`, `action_control_state`, `action_control_audit`; `shop_orders`, `shop_order_events`, `shop_ledger`, `shop_idempotency`, `shop_refund_tx_bindings`; `action_directives` + 3 таблицы/аудита — все присутствуют.
- v55: 5 таблиц / 10 именованных индексов (`shop_votes`, `shop_vote_ballots`, `shop_vote_events`, `shop_moderation_rules`, `shop_checkout_sessions`; все `idx_*` 10/10).
- v56: 3 таблицы / 2 индекса (`image_credit_lots`, `image_credit_reservations`, `image_free_usage`; 2/2).
- v57: 2 таблицы / 3 индекса (`shop_avatar_sessions`, `shop_avatar_events`; 3/3).
- Все новые таблицы пусты (0 строк), существующие shop/orders/ledger = 0 — данные не затронуты.
- Второй рестарт — **настоящий no-op**: `migrations: start | current user_version=57 | pending=[]` → `complete total 0.0s`; backup-guard 0, `migration v5x applied` 0, файл `pre_migration_20261202_110327.db` тот же (размер/mtime), `book_max=(57, 1796209923)`, таблиц 158, индексов 266.
- `[shop] durable service ready | migration=53` — присутствует в обоих запусках; 53 — это `SHOP_SCHEMA_VERSION` магазина (v53-хранилище), не общая версия схемы.

## Журнал

- Новый boot (581 строка): ERROR **0**, CRITICAL **0**, Traceback **0**, ImportError **0**, `client has been closed` **0**, HTTP 500 **0**; effect/migration-ошибок 0.
- Миграции ровно по одному разу: `migration v55: ...`, `v56`, `v57` (v54 применён в предыдущем релизе 06:49 UTC). `[shop] durable service ready` — 1.
- Baseline 6 ч до деплоя: 24 544 строки, 19 ERROR / 58 traceback — известные классы (anticliche/wikipedia fetch_error, OpenRouter 503/timeout, initiative_observer, mca_experience semantic timeout, humor_feedback). После выката новых классов нет.

## Реестр, настройки, конфиг

- `tools/gen_param_registry_round1025.py --check` на прод-venv: `CHECK OK: реестр 700 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны`.
- PG `bot_settings`: **566** строк, md5 `5a5b2259a8a5d1693e1a031aaccf9735`, `max(updated_at)=2026-12-02 03:24:31 UTC` (до деплоя), строк, обновлённых после 10:50 UTC — **0**. Настройки не сброшены и не перезаписаны.
- `.env`: размер 8248, mtime 1796190109 и sha256-префикс `35d55427e1fc6651` без изменений; `SHOP_PAYLOAD_SECRET` присутствует (1 вхождение, значение не печаталось).
- Served admin config (`GET /api/config`, global admin): 200, 673 item; 22 shop/billing-ключа, включая все `shop.products.{personality,task,moderation,personality_vote,avatar,image_generation}.{enabled,price_xtr,tiers}`, `billing.image_pack_price_xtr`, `billing.image_paid_pack_size`, `billing.image_stars_enabled`, `limits.image_free_per_user_per_chat_daily`.
- Effective state (PG-значения не заданы → заводские дефолты): все 6 товаров `enabled=True` и `executor_available=True`; цены 0, `tiers=[]` → «Бесплатно». Новые функции включены по умолчанию, сохранённых override нет.

## Маршруты (served OpenAPI, 248 путей)

- Магазин: `/api/shop/catalog`, `/api/shop/checkout`, `/api/shop/orders`, `/api/shop/orders/{order_id}`, `/api/shop/admin`, `/api/shop/admin/overview`, `/api/shop/admin/catalog/{product_key}`, `/api/shop/admin/actions/{action_id}/cancel`, `/api/shop/balance`, `/api/shop/cancel`.
- Голосования/семантический checkout: `/api/shop/describe`, `/api/shop/confirm`, `/api/shop/cancel`, `/api/shop/session/{session_id}` (router смонтирован под `/api/shop`).
- Action-control: `/api/action-control/stop`, `/api/action-control/clear`.

## Read-only smoke магазина (без записи, без Stars, без генераций/опросов)

- `GET /api/shop/catalog` 200 (`X-Chat-Id=-1005778012842`): `checkout={state:open, paid:true, free:true, admin_bypass:true, reason:null}`.
- Все 6 товаров: `price_xtr=0`, `tiers=[]`, `price_state=configured`, `price_label=«Бесплатно»`, `availability=available`, `executor_available=true`, `purchasable=true` — платного счёта при нулевой цене не возникает (0 XTR = free), неисполняемый товар получил бы `executor_available=false` → `purchasable=false`.
- `GET /api/shop/admin/overview` 200: finance `gross/net/revenue = 0`, `paid_orders=0`, refunds 0; `active_actions=0`.
- До и после GET-прогона: `shop_orders=0`, `shop_order_events=0`, `shop_ledger=0`, `shop_votes=0` — никаких заказов, счетов, опросов и списаний не создано.
- Ограничение (N-02 ревью): `billing.image_pack_price_xtr` не задан → пакет генераций бесплатен без лимита числа бесплатных пакетов; это продуктовое решение владельца, цена/флаги не менялись.

## Диск

- Свободно: 40.46 GB до деплоя → 40.41 GB после (60% used); новый backup 7.77 GB компенсирован ротацией старой v54-копии.
- `manage.py disk audit`: total 20.7 GiB (db_backup 1 = 7.1 GiB, deploy_backup 2 = 13.5 GiB, facts_export 1, jsonl 5, other 7; immutable 0).
- `manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0` (кандидатов 0).
- Свои временные файлы на проде удалены (`/tmp/h.json`, `st.json`, `oa.json`, `pg_*.py`, `smoke.py`, `cfg.py`, `fin.py`, `eff.py`, `j2.txt`, `post_j.txt`, `base_j.txt`, `h2.json`; локальные скрипты — после отчёта). Чужие pre-existing `/tmp`-файлы прошлых сессий (≈97 MB, включая `vtr2_j.txt` 71 MB) не тронуты.

## Откат

После v57 **code-only revert — не откат схемы**. Разрешённые варианты:

1) **Forward-fix (предпочтительно):** собрать/выкатить сборку с исправлением (схема остаётся v57, миграции аддитивны), `git fetch origin && git checkout -B release/<new> <new-sha> && systemctl restart admin_bot`.
2) **Restore pre-migration БД + code revert** (точные команды):
```
systemctl stop admin_bot
cd /var/www/admin_bot
rm -f local_database.db-wal local_database.db-shm
cp -a pre_migration_20261202_110327.db local_database.db
chown adminbot:adminbot local_database.db && chmod 660 local_database.db
git checkout -B release/2.58.296 3d0c0fce0bd2ccd2ea75c552893cfbe74577769f
systemctl start admin_bot
# проверка: /healthz 2.58.296, PRAGMA user_version=54
```
`PRAGMA user_version` вручную не править. Копия `pre_migration_20261202_110327.db` — единственный v57-якорь отката; хранить до снятия риска.

## Ограничения

- PG-baseline `bot_settings` не снят строго до рестарта (первый скрипт использовал системный python без asyncpg); неизменность доказана count=566 (как в 2.58.296), `max(updated_at)` за 7.6 ч до деплоя и 0 обновлённых строк после 10:50 UTC.
- N-01…N-04 ревью остаются non-blocking; N-02 (бесплатные пакеты без лимита при незаданной цене) — решение владельца, код не менялся.
- Полный pytest на проде не гонялся (не требуется для доставки; наборы прогнаны в ревью).
