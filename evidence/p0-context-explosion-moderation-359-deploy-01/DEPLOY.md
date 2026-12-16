# Controlled code-only production deployment — 2.58.359 (P0 context/SQLite/natural moderation)

**Статус:** **DEPLOYED and VERIFIED** на production
`192.255.209.205:/var/www/admin_bot` (unit `admin_bot`, service user
`adminbot`). Выложен точный одобренный ref
`f3e2fc6d58eb4196cd4d00b29619bc3d44ff1bf1` (`fix/2.58.359-context-overflow-moderation`),
версия `2.58.359`, health `200`, схема/prompt/состояние/ban сохранены; новая
13GB backup не создавалась — переиспользована единственная verified copy;
DB restore не выполнялся.

- **Задача:** `P0-CONTEXT-EXPLOSION-MODERATION-01`.
- **Целевой production:** `192.255.209.205:/var/www/admin_bot`, unit
  `admin_bot`, service user `adminbot`, один worker.
- **Одобренный candidate:** `f3e2fc6d58eb4196cd4d00b29619bc3d44ff1bf1`
  (branch `fix/2.58.359-context-overflow-moderation`, tree
  `cf050206c2ccd38856115f24c1db5074febbb430`); независимый Reviewer verdict
  `READY_TO_SHIP`; code fix `580729cb1`, evidence-only commit `f3e2fc6d5`.
  Product changes backend-only: `services/media_references.py`,
  `services/direct_chat_service.py`, `services/database.py`,
  `services/shop_moderation_intake.py`, `config/settings.py` (`APP_VERSION`);
  tests/evidence в том же ref. Prompt/Core/CHAT_ERROR_PHRASES/схема не менялись.
- **База production до деплоя:** `fba06461e00110b9a4b4969ac9ebfc4eb214c8fa`
  (`fix/2.58.358-p0-moderation-reentry`, tree
  `8f23681b91374614373daf6398c200a5546fbb58`), версия `2.58.358`.
  `fba06461e…` подтверждён предком `f3e2fc6d5…` (`ANCESTOR_OK`).

## 1. Идентичность до/после

| | До | После |
|---|---|---|
| HEAD | `fba06461e00110b9a4b4969ac9ebfc4eb214c8fa` | **`f3e2fc6d58eb4196cd4d00b29619bc3d44ff1bf1`** |
| Branch | `fix/2.58.358-p0-moderation-reentry` | **`fix/2.58.359-context-overflow-moderation`** |
| Tree | `8f23681b91374614373daf6398c200a5546fbb58` | **`cf050206c2ccd38856115f24c1db5074febbb430`** |
| Tracked status | clean; untracked `.cache/`, `Advanced`, `App`, `Apps` | clean; те же untracked сохранены |
| Manifest `.deploy/release.json` | `2.58.358` @ `fba06461e`, previous `2.58.356` | **`2.58.359` @ `f3e2fc6d5`**, previous `2.58.358`/`fba06461e`, `deployed_at=2026-12-16T19:52:51.122345Z`, `dirty_tracked=false` |
| Health | `2.58.358`, HTTP 200, PID `693016` | **`{"status":"ok","version":"2.58.359"}`, HTTP 200, PID `721867`** |
| systemd | active/running, PID `693016`, NRestarts `0` | active/running, PID **`721867`**, NRestarts **`0`**, ExecMainStatus `0`, ActiveEnter `2026-12-16 19:53:02 UTC` |
| Worker | один `bot.py` PID `693016` | один `bot.py` PID **`721867`**; дубликата нет |
| Schema | global `user_version=65`, shop `56`, votes `55` | **без изменений:** `65` / `56` / `55`; migrations count 54 max 65, pending `[]` |
| Prompt identity | intent-10 / edit-06, factory `1ade908a92cc`, seal `{}` | **без изменений:** intent-10 / edit-06, factory `1ade908a92cc`, `seal_integrity()=={}`, prompt audit `[]` |

## 2. Хронология UTC (2026-12-16)

- `19:48:31Z` — read-only prestate snapshot; `19:50:21Z` — preflight
  (`2.58.358`, schema `65/56/55`, state сохранён; `backup status --verify`:
  `current_verified=true`, sha
  `6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`,
  `legacy_count=0`, 1 full copy; `df` 46% used / `53,459,092` KiB avail).
- `19:52:11Z` — deploy start; remote ref `git ls-remote` =
  `f3e2fc6d5…`; clean stop: `inactive/dead`, `MainPID=0`, процессов `bot.py`
  нет (stop `19:52:12Z`).
- `19:52:14Z` — fetch/checkout exact ref `f3e2fc6d5`; branch
  `fix/2.58.359-context-overflow-moderation`; tracked clean, untracked
  `.cache/Advanced/App/Apps` сохранены; `ANCESTOR_OK`; `APP_VERSION=2.58.359`.
- `19:52:51Z` — manifest `2.58.359` @ `f3e2fc6d5` записан штатным
  `tools/release_manifest.py --effect deploy`; previous `2.58.358`.
- `19:53:02Z` — **code-only backup reuse без новой копии:**
  `manage.py backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes --json` → `created=false`,
  `reused=true`, `reason=code_only_release_reused_verified_snapshot`,
  `decision=code_only_with_proven_schema_compatibility_reuse_existing_no_new_backup`.
  Snapshot `backups/local_database_current.db`
  (`13,093,765,120` B, mtime `2026-12-16T14:20:32.800538Z`, `640
  adminbot:adminbot`) не изменялся; SHA после деплоя совпал с preflight
  (`6a1d77de…`). Обновлена только reuse-отметка manifest
  (`last_reused_at=2026-12-16T19:53:02.801692Z`, owner нормализован
  `root:root` → `adminbot:adminbot` без изменения содержимого/mtime; так же
  нормализован `.deploy/release.json`). DB restore не выполнялся.
- `19:53:02Z` — `systemctl start admin_bot`; `19:53:21Z` — health 200
  `2.58.359` (PID `721867`). Простой stop `19:52:12Z` → start `19:53:02Z`.
- `19:54:34Z` — poststate snapshot: целевое состояние идентично prestate
  (`all_checks_unchanged=true`, `all_criteria_passed=true`); `19:55Z` —
  deployed smoke **42/42 PASS**; `19:56:53Z` — one-time raw Telegram
  `getChatMember/getChat` (read-only) target `479167456`: `kicked`,
  `until_date=0`, chat `supergroup`; мутирующих Telegram-вызовов не было.
- `19:57:17Z–19:57:52Z` — disk audit + dry-run/`--apply`: `deleted=0
  bytes_freed=0 skipped=0 errors=0`; одна full DB copy; SHA backup совпал
  с preflight.
- `19:58:36Z` — logs window `19:53:00Z–19:58:36Z` (524 строки: INFO 513 /
  WARNING 8 / ERROR 2); **19:59:05Z–19:59:07Z** — final check после
  300s-границы: health 3/3 опроса 200 `2.58.359`, PID `721867`,
  `NRestarts=0`, tracked clean, untracked сохранены.

## 3. Backup reuse (owner policy) и диск

- **Новая полная копия НЕ создавалась.** Preflight `backup status --verify`:
  `current_verified=true`, `legacy_count=0`, `verify_error=""`,
  `status=verified`, `integrity_check=ok`, `user_version=65`,
  `size_bytes=13,093,765,120`, sha
  `6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`.
- `backup ensure --release-class code-only`: `created=false reused=true`;
  полный SHA файла после deploy совпал с preflight/manifest;
  `find backups -maxdepth 1 -name '*.db' -size +1000000c` — ровно один
  `local_database_current.db`; stat до/после (preflight/postflight/disk)
  идентичен (`13,093,765,120` B, mtime `14:20:32.800538263Z`, owner
  `adminbot:adminbot`).
- **Disk audit/cleanup:** `db_backup count=1` (12.2 GiB), `facts_export 1`,
  `jsonl_retention 5`, `other 22` (263 KiB), `legacy_count=0`;
  `disk cleanup` dry-run candidates=0; `--apply deleted=0 bytes_freed=0
  skipped=0 errors=0`; final `backup status` `current_verified=true`,
  `last_reused_at=2026-12-16T19:53:02.801692Z`.
- **Disk final:** `df -P /` — `103,083,636` total, used `44,378,720` KiB,
  avail **`53,445,964` KiB**, **46%** used (19:59:10Z). Live DB/WAL/SHM,
  история и evidence не тронуты; temp staging и фоновых процессов агента нет.

## 4. Версия, схема, prompts, health, smoke и логи

- **Deployed smoke** ([`checks/smoke-359.json`](checks/smoke-359.json),
  `19:55Z`, production venv, read-only): **42/42 checks PASS**
  (`all_checks_passed=true`):
  - **Version/schema:** `APP_VERSION=2.58.359`, `SHOP_SCHEMA_VERSION=56`,
    `SHOP_VOTES_SCHEMA_VERSION=55`; DB read-only `user_version=65`,
    `schema_migrations` 54/max 65, `mca_incidents` 23 columns incl.
    `job_evidence_json`, `shop_runtime_cursors` present,
    `tg_chat_membership` 86 rows; objects table 170 / index 194 / trigger 6
    (та же формула подсчёта, что pre/poststate — без изменений).
  - **Prompts:** `FACTORY_SET_SHA256_12=1ade908a92cc` ==
    `factory_set_fingerprint()`, `seal_integrity()=={}`, prompt audit `[]`,
    intent `shop-moderation-intent-10` + seal, edit
    `shop-moderation-edit-intent-06` + seal, audit expected unchanged.
  - **Imports/symbols:** успешно импортированы все 5 изменённых модулей из
    deployed tree (`config.settings`, `services.media_references`,
    `services.direct_chat_service`, `services.database`,
    `services.shop_moderation_intake`); проверены `context_message_ids` в
    `collect_turn_media_candidates_async`, `message_ids` в
    `_db_media_candidates_async`, `_db_media_candidates_for_reference_async`,
    `_context_window_message_ids`, `render_media_references_block`,
    `ensure_artifact_for_reference`, `resolve_deliver_media`,
    `hydrate_candidate`; статические проверки интеграции Direct media-scope,
    L1 overflow recovery, DB no-op rollback (`_best_effort_rollback` и
    `_safe_rollback_locked(..., "commit-skipped")`), natural moderation
    intake (`canonical_checkout_action`, `l1_reply_evidence`) — PASS.
  - **Changed-file SHA:** deployed SHA-256 совпал с exact candidate для всех
    10 проверенных файлов (`config/settings.py`,
    `services/media_references.py`, `services/direct_chat_service.py`,
    `services/database.py`, `services/shop_moderation_intake.py` и 5
    изменённых test-файлов).
- **Startup logs:** `[database] migrations: start | current user_version=65 |
  pending=[]`, `migrations: complete | user_version=65 | total 0.0s` —
  DDL/миграции не выполнялись; `[shop] durable service ready | migration=53`,
  `Bot started`, `Start polling`.
- **Logs window `19:53:00Z–19:58:36Z`** (524 строки: INFO 513 / WARNING 8 /
  ERROR 2): оба ERROR — существующий внешний `anticliche_worker` fetch error
  (`sources_unavailable`/wikipedia), как на базовой версии; `database is
  locked=0`, `OperationalError=0`, `SyncGateEventLoopBlockedError=0`,
  `Traceback=0`, `window cleanup failed=0`, `moderation-join=0`,
  `moderation-deferred=0`; `recover_stale`/slow-vote/vision warnings —
  существующий фон. После 300s-границы final check `19:59:05Z`:
  `active/running`, PID `721867`, `NRestarts=0`, health 200 `2.58.359`
  (3/3 опроса), tracked clean, untracked сохранены.

## 5. Сохранность состояния и Telegram

- Prestate `19:48:31Z` vs poststate `19:54:34Z`
  ([`checks/state-preservation.json`](checks/state-preservation.json)):
  **all_checks_unchanged=true, all_criteria_passed=true**:
  - vote `235506abaff844579b648dc51417decb` — `executed`,
    `execution_ref=reconciled:ban:479167456`, intent/policy/result hashes
    неизменны; order `ad403a76eb6b7b47a2e2425df4504098` — `delivered`,
    `version=9`, `failure_reason=null`, `payment_charge_id=null`,
    `financial_state=admin_bypass`;
  - directive `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` — `active`,
    `indefinite=1`, `capability=ban`, chat `-1002661910336`, target
    `479167456`, `generation=3`, `event_counter=2`, `run_count=2`;
    audit/events/steps/effect rows/claims/ballots/order_events/vote_events/
    outputs/ledger/grants/effects — все идентичны;
  - counts: votes `47`, orders `87` (38 cancelled / 49 delivered:
    43 admin_bypass / 44 zero_price), ballots `98` (vote 23: 12/10/1),
    notifications `6`, moderation rules `0`, paused jobs `9` (exact list
    unchanged), pricing reservations/contributions `0`, slot claims `212`,
    publish claims `3`, membership target `kicked`/`is_member=0`
    (`generation=68`) — идентичны;
  - естественно продвинулись только глобальные `task_jobs`
    (total `154803→154813`, completed `151991→152001`), прочие статусы
    неизменны; новых charge/order/vote/effect/clarification/ban нет;
    DB restore не выполнялся; real moderation/Stars mutations не выполнялись.
- **Raw Telegram (one-time, read-only):** `19:56:53Z`
  `getChatMember/getChat` target `479167456` в чате `-1002661910336` —
  `status=kicked`, `until_date=0` (`1970-01-01T00:00:00Z`), chat
  `supergroup`; `banChatMember`/`unbanChatMember` и иные мутации не
  отправлялись.

## 6. Rollback и ограничения

- **Rollback не потребовался.** При критическом сбое допустим только
  **code-only rollback** на `2.58.358` ref
  `fba06461e00110b9a4b4969ac9ebfc4eb214c8fa` после clean stop/quiesce.
  Схема не менялась (`user_version=65`, shop `56`, votes `55`), поэтому
  **DB restore поверх принятых голосов/заказов/ban/restoration state
  запрещён** — только forward-fix состояния. Единственный verified backup
  сохраняется без создания новой копии (`6a1d77de…`).
- **Честные ограничения:** проверка focused на изменённых контрактах
  (static/import/read-only schema/DB snapshot + one-time raw Telegram), без
  повторного полного pytest suite (независимая приёмка и тесты — в
  candidate evidence), без live test-chat acceptance и без реального
  Telegram/Stars mutation-прогона; live test-chat acceptance остаётся
  отдельным этапом. Внешние `anticliche` ошибки и slow
  `recover_stale`/vision warnings — существующий несвязанный фон.
  Во время stage2 локальная команда печати `stat` для backup содержала
  ошибку quoting и не вывела строку; на состояние не повлияло, фактические
  stat/sha подтверждены preflight/postflight/disk. Workflow DB и product
  code не редактировались.

## Артефакты

- [`checks/preflight.json`](checks/preflight.json),
  [`checks/postflight.json`](checks/postflight.json),
  [`checks/prestate.json`](checks/prestate.json),
  [`checks/poststate.json`](checks/poststate.json),
  [`checks/state-preservation.json`](checks/state-preservation.json)
- [`checks/deploy-transcript.txt`](checks/deploy-transcript.txt),
  [`checks/backup-reuse.json`](checks/backup-reuse.json)
- [`checks/smoke-359.json`](checks/smoke-359.json)
- [`checks/telegram-readonly.json`](checks/telegram-readonly.json)
- [`checks/logs-summary.json`](checks/logs-summary.json),
  [`checks/logs-summary.txt`](checks/logs-summary.txt)
- [`checks/disk-and-cleanup.txt`](checks/disk-and-cleanup.txt),
  [`checks/final-check.txt`](checks/final-check.txt)
