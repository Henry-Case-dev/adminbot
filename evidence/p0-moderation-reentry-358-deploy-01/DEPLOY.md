# Controlled code-only production deployment — 2.58.358 (P0 durable moderation re-entry)

**Статус:** **DEPLOYED and VERIFIED** на production
`192.255.209.205:/var/www/admin_bot` (unit `admin_bot`). Точный одобренный ref
`fba06461e…`, версия `2.58.358`, health `200`, схема/prompt/состояние/ban
сохранены; по owner policy новый 13GB backup не создавался — переиспользована
единственная verified copy; DB restore не выполнялся.

- **Задача:** `P0-DURABLE-MODERATION-REENTRY-FIX-01`.
- **Target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`,
  service user `adminbot`.
- **Одобренный product candidate:** `3d39282a49af1b8c3a131b42f48e21c79857c8d4`
  (независимый review `APPROVED / READY_TO_SHIP`,
  `evidence/p0-moderation-reentry-fix-2.58.358/REVIEW.md`);
  точный approved candidate ref `fba06461e00110b9a4b4969ac9ebfc4eb214c8fa`
  (`fix/2.58.358-p0-moderation-reentry`), tree
  `8f23681b91374614373daf6398c200a5546fbb58`. Различие `3d39282a..fba06461e`
  только evidence-файлы `evidence/p0-moderation-reentry-fix-2.58.358/REVIEW.md`
  и `SHA256SUMS`; product-code diff (`:(exclude)evidence`) пуст.
- **Выложенный exact ref:** `fba06461e00110b9a4b4969ac9ebfc4eb214c8fa`
  (ветка `fix/2.58.358-p0-moderation-reentry`); remote tip `git ls-remote`
  до checkout совпал. `864e7a2bda60e493f7b03e5531f6545375727e6b` является
  точным предком `fba06461e…` (ANCESTOR_OK).
- **База production до деплоя:** `864e7a2bda60e493f7b03e5531f6545375727e6b`
  (`evidence/lp-final-ui-visual-2.58.356`, tree
  `bc2b26bcf67a69a5ee35faa6aab59163f9d70d02`), версия `2.58.356`.

## 1. Идентичность до/после

| | До | После |
|---|---|---|
| HEAD | `864e7a2bda60e493f7b03e5531f6545375727e6b` | **`fba06461e00110b9a4b4969ac9ebfc4eb214c8fa`** |
| Branch | `evidence/lp-final-ui-visual-2.58.356` | **`fix/2.58.358-p0-moderation-reentry`** |
| Tree | `bc2b26bcf67a69a5ee35faa6aab59163f9d70d02` | `8f23681b91374614373daf6398c200a5546fbb58` |
| Tracked status | clean; untracked `.cache/`, `Advanced`, `App`, `Apps` | clean; те же untracked сохранены |
| Manifest `.deploy/release.json` | `2.58.356` @ `864e7a2bd` | **`2.58.358` @ `fba06461e`**, previous `2.58.356` / `864e7a2bd`, `deployed_at=2026-12-16T18:40:37.971451Z`, `dirty_tracked=false` |
| Health | `2.58.356` 200 (PID `652470`) | **`{"status":"ok","version":"2.58.358"}` 200** |
| systemd | active/running, PID `652470`, NRestarts `0` | active/running, PID **`693016`**, NRestarts **`0`**, ExecMainStatus `0`, ActiveEnter `2026-12-16 18:40:50 UTC` |
| Worker | один `bot.py` PID `652470` | один `bot.py` PID **`693016`**; двойного worker нет |
| Schema | `user_version=65`, shop `56`, votes `55` | **без изменений:** `65` / `56` / `55`; migrations pending `[]` |
| Prompt identity | intent-10 / edit-06, factory `1ade908a92cc` | **без изменений**, seal_integrity `{}`, prompt audit problems `[]`, factory fingerprint `1ade908a92cc` |

## 2. Хронология UTC (2026-12-16)

- `18:36:12Z` — read-only prestate snapshot; `18:37:34Z` — preflight
  (`2.58.356`, schema `65/56/55`, state сохранён; `backup status --verify`:
  `current_verified=true`, sha `6a1d77de…`, `legacy_count=0`; `df` 46% used /
  `53,707,904` KiB avail).
- `18:39:49Z` — начало deploy, remote ref = `fba06461e`; clean stop
  `admin_bot`: `inactive/dead`, `MainPID=0`, процессов `bot.py` нет.
- `18:39:54Z` — fetch/checkout exact ref `fba06461e` (branch
  `fix/2.58.358-p0-moderation-reentry`); tracked clean, untracked
  `.cache/Advanced/App/Apps` сохранены; product code diff vs `3d39282a` без
  `evidence/` пуст. Во время локальной orchestration-обвязки возникли две
  остановки скрипта до записи manifest/старта сервиса (pipefail на `grep -v`
  при нуле tracked changes; затем UTF-8 BOM при локальном AST-чтении
  `APP_VERSION`). Сервис оставался чисто остановлен, состояние checkout
  корректно; без rollback продолжено тем же approved candidate; полный
  протокол — [`checks/deploy-transcript.txt`](checks/deploy-transcript.txt).
- `18:40:37Z` — manifest `2.58.358` @ `fba06461e` записан штатным
  `tools/release_manifest.py --effect deploy`; `APP_VERSION` AST = `2.58.358`.
- `18:40:50Z` — **code-only backup reuse без новой копии:**
  `manage.py backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes --json` → `created=false`, `reused=true`,
  `reason=code_only_release_reused_verified_snapshot`,
  `classification=code-only`, `requires_fresh_snapshot=false`,
  `may_create_new_snapshot=false`, `reuse_existing_only=true`,
  `reason=code_only_with_proven_schema_compatibility_reuse_existing_no_new_backup`.
  Единственный snapshot `local_database_current.db`
  (`13,093,765,120` B, sha
  `6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`,
  `640 adminbot:adminbot`, mtime `14:20:32Z`) не изменялся; manifest получил
  `last_reused_at=2026-12-16T18:40:50.384311Z`. Владелец manifest после
  root-запуска нормализован `root:root` → `adminbot:adminbot` (содержимое и
  mtime не менялись), чтобы service user мог обновлять manifest.
- `18:40:50Z` — `systemctl start admin_bot`; **`18:41:18Z`** — health 200
  `2.58.358` (PID `693016`). Простой: stop `18:39:49Z` → start `18:40:50Z`,
  health готов `18:41:18Z`.
- `18:42:00Z` — poststate DB snapshot: критичное состояние идентично
  prestate; `18:43:17Z` — deployed smoke **27/27 PASS**; `18:43:53Z` —
  one-time raw Telegram `getChatMember` target `479167456`: `kicked`,
  `until_date=0` (`1970-01-01T00:00:00Z`), chat `supergroup`; мутирующих
  Telegram-вызовов не было.
- `18:44:18Z–18:45:32Z` — `disk audit` + dry-run/`disk cleanup --apply`:
  `deleted=0 bytes_freed=0 skipped=0 errors=0`; одна full DB copy; sha backup
  совпал с preflight/manifest.
- `18:46:30Z` — logs window `18:40:50Z–18:46:30Z` (560 строк: INFO 543 /
  WARNING 14 / ERROR 2); **18:47:09Z** — final health 3/3 опроса 200
  `2.58.358`, PID `693016`, NRestarts `0`, tracked clean, untracked
  сохранены; пересечена 300s-граница.

## 3. Backup reuse (owner policy) и диск

- **Новая полная копия НЕ создавалась.** Preflight
  `manage.py backup status --verify --json`: `current_verified=true`,
  `legacy_count=0`, manifest `verified`, `integrity_check=ok`,
  `user_version=65`, `size_bytes=13,093,765,120`, sha
  `6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`.
- `backup ensure --release-class code-only --old-code-schema-compatible yes`:
  `created=false reused=true`; main snapshot stat до/после идентичен
  (`13,093,765,120` B, `640 adminbot:adminbot`, mtime
  `2026-12-16 14:20:32.800538263Z`); SHA после deploy и в финальном
  `backup status` совпал с preflight/manifest sha; обновлена только
  reuse-отметка manifest (`last_reused_at`). `find backups -maxdepth 1 -name
  '*.db' -size +1000000c` — ровно один `local_database_current.db`.
- **Disk audit/cleanup:** `db_backup count=1` (12.2 GiB), `facts_export 1`,
  `jsonl_retention 5`, `other 22` (263 KiB), `legacy_count=0`;
  `disk cleanup` dry-run candidates=0; `--apply deleted=0 bytes_freed=0
  skipped=0 errors=0`; final `backup status` `current_verified=true`,
  manifest `last_reused_at=2026-12-16T18:40:50.384311Z`.
- **Disk final:** `df -P /` — `103,083,636` total, used `44,187,820` KiB,
  avail **`53,636,864` KiB**, **46%** used (18:47:09Z); свободное место
  снизилось лишь на обычный рост live DB/WAL/логов, дубликат 13GB backup не
  создавался. Live DB/WAL/SHM, история и evidence не тронуты; temp staging и
  фоновых процессов нет.

## 4. Версия, схема, prompts, health и логи

- **Deployed smoke** (`18:43:17Z`, exact ref, production venv; только
  изменённые контракты, без полного LP suite):
  [`checks/smoke-358.json`](checks/smoke-358.json) — **27/27 checks PASS**
  (`all_checks_passed=true`):
  - **Version/schema:** `APP_VERSION=2.58.358`, `SHOP_SCHEMA_VERSION=56`,
    `SHOP_VOTES_SCHEMA_VERSION=55`, DB read-only `user_version=65`,
    `schema_migrations` 54/max 65, objects 171/308/6,
    `mca_incidents.job_evidence_json` присутствует.
  - **Prompts:** `FACTORY_SET_SHA256_12=1ade908a92cc` ==
    `factory_set_fingerprint()`, `seal_integrity()=={}`,
    `audit_unregistered_prompt_constants==[]`, intent
    `shop-moderation-intent-10` + seal, edit `shop-moderation-edit-intent-06`
    + seal.
  - **Changed-contract symbols/routes:** импорт
    `handlers.moderation_join` и `services.moderation_deferred`;
    router/handlers `on_chat_member`, `on_new_chat_members`,
    `on_chat_join_request` и decorators присутствуют;
    `_observe_external_admin_change` вызывается в `on_chat_member`;
    `observe_external_admin_change` и
    `external_admin_lifted_capabilities` присутствуют; `external_admin_lift`
    reason есть; `APPLIED_GUARD_REASONS`/`_membership_was_absent` удалены;
    единый `join:<chat>:<user>:<timestamp>` event key и
    `_active_moderation_obligation` guard в `on_new_chat_members`.
  - **Pure lift probe (read-only, in-memory):** ban lift `['ban']`, mute lift
    `['mute']`, media lift `['media_restrict']`, no-change `[]` — all PASS.
  - SHA-256 deployed files совпали с exact candidate tree: `settings.py`,
    `moderation_join.py`, `moderation_deferred.py` и оба regression test-файла.
- **Startup logs:** `[database] migrations: start | current user_version=65 |
  pending=[]`, `migrations: complete | user_version=65 | total 0.0s` — DDL и
  миграции не выполнялись; `[shop] durable service ready | migration=53`,
  `Bot started`, `Start polling`.
- **Logs window `18:40:50Z–18:46:30Z`** (560 строк: INFO 543 / WARNING 14 /
  ERROR 2): оба ERROR — несвязанный внешний `anticliche_worker` fetch error
  (`sources_unavailable`/wikipedia) в `18:46:11Z`, как и на базовой версии;
  `moderation-join=0`, `moderation-deferred=0`, `external_admin_lift=0` (во
  время деплоя событий модерации не было), `database is locked=0`,
  `OperationalError=0`, `SyncGateEventLoopBlockedError=0`, `Traceback=0`,
  `window cleanup failed=0`; 2 успешных HTTP 200 LLM-запроса фоновой
  initiative (INFO), реальных HTTP 429/402/403 ошибок нет; slow-vote/vision
  warnings — существующая фоновая особенность. После 300s-границы final
  check `18:47:09Z`: `active/running`, PID `693016`, `NRestarts=0`, health
  200 `2.58.358` (3/3 опроса 200), tracked clean, untracked сохранены.

## 5. Сохранность состояния и Telegram

- Prestate `18:36:12Z` vs poststate `18:42:00Z`
  ([`checks/state-preservation.json`](checks/state-preservation.json)):
  **all_checks_unchanged=true, all_criteria_passed=true**:
  - vote `235506abaff844579b648dc51417decb` — `executed`,
    `execution_ref=reconciled:ban:479167456`, result/intent/policy hashes
    неизменны; order `ad403a76eb6b7b47a2e2425df4504098` — `delivered`,
    `version=9`, `failure_reason=null`, `payment_charge_id=null`,
    `financial_state=admin_bypass`;
  - directive `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` — `active`,
    `indefinite=1`, `capability=ban`, trigger `moderation_target_join`, chat
    `-1002661910336`, target `479167456`, `generation=3`, `event_counter=2`,
    `run_count=2`; applied ban effects (2 строки) и superseded restoration
    сохранены без изменений;
  - ballots для vote **23 (12/10/1)**, global ballots 98, hash
    `518c3b84…`, max_updated_at, vote_events/order_events, directive
    audit/events/steps, claims matching (`count=1`, hash
    `448eb754…`), effects (`count=7`, hash `a29c244c…`), grants/usages,
    outputs (clarification `1284945` ровно один раз; restoration correlation
    1), membership target (`kicked`, `generation=68`, `updated_at=1797444117`),
    `shop_ledger total=0`/нет строк заказа, orders 87 (38 cancelled / 49
    delivered), votes 47, notifications 6, moderation rules 0, paused jobs 9,
    reservation/claim counters — все идентичны pre/post;
  - глобальные `task_jobs` естественно продвинулись в фоне
    (154725→154729, completed 151913→151916), `paused_jobs` список/9
    неизменны; новых charge/order/vote/effect/clarification/ban не появилось;
    DB restore не выполнялся.
- **Raw Telegram (one-time, без recurring monitoring):** `18:43:53Z`
  read-only `getChatMember/getChat` target `479167456` в chat
  `-1002661910336` — `status=kicked`, `until_date=0`
  (`1970-01-01T00:00:00Z`), chat type `supergroup`. `banChatMember`/
  `unbanChatMember` и иные мутации не отправлялись; повторного бана нет.

## 6. Rollback и ограничения

- **Rollback не потребовался.** При критическом сбое допустим только
  **code-only rollback** на `2.58.356` ref
  `864e7a2bda60e493f7b03e5531f6545375727e6b` (product `135279bcc…`) после
  clean stop/quiesce. Схема не менялась (`user_version=65`, shop `56`,
  votes `55`), поэтому **DB restore поверх принятых голосов/заказов/ban/
  restoration state запрещён**; только forward-fix состояния. Единственный
  verified backup сохраняется без создания новой копии.
- **Честные ограничения:** проверка focused на изменённых контрактах
  (static/import/pure-probe/DB read-only + one-time raw Telegram), без
  повторного полного LP suite, без live test-chat acceptance и без
  официального Telegram/Stars mutation-прогона; live test-chat acceptance
  остаётся отдельным pending этапом по review/TESTS. Внешние `anticliche`
  ошибки и slow `recover_stale`/vision warnings — существующий несвязанный
  фон; workflow task не менялся — фиксирует Orchestrator. Во время деплоя
  две локальные script-остановки до записи manifest/старта сервиса
  описаны выше и в transcript; они не изменили выложенный артефакт и
  устранены продолжением той же транзакции.

## Артефакты

- [`checks/preflight.json`](checks/preflight.json),
  [`checks/postflight.json`](checks/postflight.json),
  [`checks/prestate.json`](checks/prestate.json),
  [`checks/poststate.json`](checks/poststate.json),
  [`checks/state-preservation.json`](checks/state-preservation.json)
- [`checks/deploy-transcript.txt`](checks/deploy-transcript.txt),
  [`checks/backup-reuse.json`](checks/backup-reuse.json)
- [`checks/smoke-358.json`](checks/smoke-358.json)
- [`checks/telegram-readonly.json`](checks/telegram-readonly.json)
- [`checks/logs-summary.json`](checks/logs-summary.json),
  [`checks/logs-summary.txt`](checks/logs-summary.txt)
- [`checks/disk-and-cleanup.txt`](checks/disk-and-cleanup.txt),
  [`checks/final-check.txt`](checks/final-check.txt)
