# Controlled code-only production deployment — 2.58.356 (LP final UI copy)

**Статус:** **DEPLOYED and VERIFIED** на production
`192.255.209.205:/var/www/admin_bot` (unit `admin_bot`). Точный одобренный ref
`864e7a2b…`, версия `2.58.356`, health `200`, схема/prompt/состояние/ban
сохранены; по owner policy новый 13GB backup не создавался — переиспользована
единственная verified copy.

- **Задача:** `LP-FINAL-UI-COPY-356-01` (READY_TO_SHIP, независимый focused
  code+visual APPROVED).
- **Target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`,
  service user `adminbot`.
- **Одобренный product candidate:** `135279bcc7ec22b7a686698c04dbd5b85b19e530`
  (tree `881975ee5eac5dae9508632a0b6d91a1194f3712`, version `2.58.356`),
  review `evidence/lp-final-ui-visual-2.58.356/REVIEW.md`.
- **Выложенный exact ref:** `864e7a2bda60e493f7b03e5531f6545375727e6b`
  (`evidence/lp-final-ui-visual-2.58.356`, tree
  `bc2b26bcf67a69a5ee35faa6aab59163f9d70d02`); remote tip после fetch
  совпал. `git diff --name-only 135279b..HEAD -- . ':(exclude)evidence'` пуст;
  различия — только evidence-файлы `evidence/lp-final-ui-*`.
- **База production до деплоя:** `d41a2922981147a808890fb1bec5e9128fe4cc87`
  (`hotfix/2.58.355-shop-writegate-offload`, product `04a1bab1a`, tree
  `7972f2d4295a0cf2f50b2ca35feaa1155051e1d0`), версия `2.58.355`.

## 1. Идентичность до/после

| | До | После |
|---|---|---|
| HEAD | `d41a2922981147a808890fb1bec5e9128fe4cc87` | **`864e7a2bda60e493f7b03e5531f6545375727e6b`** |
| Branch | `hotfix/2.58.355-shop-writegate-offload` | **`evidence/lp-final-ui-visual-2.58.356`** |
| Tree | `7972f2d4295a0cf2f50b2ca35feaa1155051e1d0` | `bc2b26bcf67a69a5ee35faa6aab59163f9d70d02` |
| Tracked status | clean; untracked `.cache/`, `Advanced`, `App`, `Apps` | clean; те же untracked сохранены |
| Manifest `.deploy/release.json` | `2.58.355` @ `d41a29229` | **`2.58.356` @ `864e7a2bd`**, previous `2.58.355` / `d41a29229`, `deployed_at=2026-12-16T16:27:19.833523Z`, `dirty_tracked=false` |
| Health | `2.58.355` 200 (PID `615488`) | **`{"status":"ok","version":"2.58.356"}` 200** |
| systemd | active/running, PID `615488`, NRestarts `0` | active/running, PID **`652470`**, NRestarts **`0`**, ExecMainStatus `0`, ActiveEnter `2026-12-16 16:27:31 UTC` |
| Worker | один `bot.py` PID `615488` | один `bot.py` PID **`652470`**; двойного worker нет |
| Schema | `user_version=65`, shop `56`, votes `55` | **без изменений:** `65` / `56` / `55`; migrations pending `[]` |
| Prompt identity | intent-10 / edit-06, factory `1ade908a92cc` | **без изменений**, seal `{}`, audit `405/96/94/2/0` |

## 2. Хронология UTC (2026-12-16)

- `16:26:17Z` — read-only preflight snapshot (`2.58.355`, schema `65/56/55`,
  state сохранён); `16:26:22Z` — pre health 200 `2.58.355`, PID `615488`,
  `backup status --verify` (`current_verified=true`, sha
  `6a1d77de…`), `df` 45% used / `54,008,320` KiB avail.
- `16:27:13Z` — начало deploy. `16:27:16Z` — clean stop `admin_bot`:
  `inactive/dead`, `MainPID=0`, процессов `bot.py` нет.
- `16:27:19Z` — fetch/checkout exact ref `864e7a2bd` (ветка
  `evidence/lp-final-ui-visual-2.58.356`); tracked clean, untracked
  `.cache/Advanced/App/Apps` сохранены; product code diff vs `135279b` без
  `evidence/` пуст; manifest `2.58.356` записан.
- `16:27:31Z` — **code-only backup reuse без новой копии:**
  `manage.py backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes --json` → `created=false`, `reused=true`,
  `reason=code_only_release_reused_verified_snapshot`, decision
  `classification=code-only`, `requires_fresh_snapshot=false`,
  `may_create_new_snapshot=false`, `reuse_existing_only=true`,
  `reason=code_only_with_proven_schema_compatibility_reuse_existing_no_new_backup`.
  Единственный snapshot `local_database_current.db`
  (`13,093,765,120` B, sha
  `6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`,
  `640 adminbot:adminbot`, mtime `14:20:32Z`) не изменялся; manifest получил
  `last_reused_at=2026-12-16T16:27:31.681775Z`; новых full copies не создано.
- `16:27:31Z` — `systemctl start admin_bot`; **`16:27:51Z`** — health 200
  `2.58.356` (PID `652470`). Простой: stop `16:27:16Z` → start `16:27:31Z`,
  health готов `16:27:51Z`.
- `16:28:49Z` — postflight DB snapshot: все критичные данные и состояние
  идентичны preflight; `16:28:55Z` — one-time raw Telegram `getChatMember`
  target `479167456`: `kicked`/`ChatMemberBanned`, `until_date=0`.
- `16:30:58–16:31:04Z` — deployed static/import checks и targeted changed-
  contract smoke: **25/25 checks PASS**, включая pure import probe
  `legacy_gate_skip`/`skip_origin`, HTTP fetch `/web/` и `/web/app.js`.
- `16:31:25–16:32:01Z` — `disk audit` + dry-run/`disk cleanup --apply`:
  `deleted=0 bytes_freed=0 skipped=0 errors=0`; одна full DB copy.
- `16:32:49–16:33:00Z` — final logs summary и final health/systemd check:
  пересечена 300s-граница (`~16:32:31Z`), health 200 `2.58.356` (3/3 опроса
  200), PID `652470`, NRestarts `0`, tracked clean, temp/фоновых процессов
  нет.

## 3. Backup reuse (owner policy) и диск

- **Новая полная копия НЕ создавалась.** Preflight
  `manage.py backup status --verify --json`: `current_verified=true`,
  `legacy_count=0`, manifest `verified`, `integrity_check=ok`,
  `user_version=65`, `size_bytes=13,093,765,120`, sha
  `6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`.
- `backup ensure --release-class code-only --old-code-schema-compatible yes`:
  `created=false reused=true`, main snapshot stat до/после идентичен
  (`13,093,765,120` B, `640 adminbot:adminbot`, mtime
  `2026-12-16 14:20:32.800538263Z`), SHA после ensure и после deploy совпал с
  preflight sha; обновлена только reuse-отметка manifest
  (`last_reused_at`). `find backups -name '*.db'` — ровно один
  `local_database_current.db` (`13,093,765,120` B).
- **Disk audit/cleanup:** `db_backup count=1` (12.2 GiB), `facts_export 1`,
  `jsonl_retention 5`, `other 22` (263 KiB), `legacy_count=0`;
  `disk cleanup` dry-run candidates=0; `--apply deleted=0 bytes_freed=0
  skipped=0 errors=0`; final `backup status` `current_verified=true`, manifest
  `last_reused_at=2026-12-16T16:27:31.681775Z`.
- **Disk final:** `df -P /` — `103,083,636` total, used `43,871,612` KiB,
  avail **`53,953,072` KiB**, **45%** used (16:32:56Z); свободное место
  снизилось лишь на обычный рост live DB/WAL/логов, дубликат 13GB backup не
  создавался. Live DB/WAL/SHM, история и evidence не тронуты; temp staging и
  фоновых процессов нет.

## 4. Версия, схема, prompts, health и логи

- **Static/import checks** (`16:30:58Z`, exact ref):
  `APP_VERSION=2.58.356`, `SHOP_SCHEMA_VERSION=56`,
  `SHOP_VOTES_SCHEMA_VERSION=55`, `FACTORY_SET_SHA256_12=1ade908a92cc`,
  seals intent-10/edit-06; DB `user_version=65`, `schema_migrations`
  54/max 65, objects 171/308/6, `mca_incidents.job_evidence_json` присутствует;
  `DurableUpdateDispatcher`, `moderation_join` router/setup/handlers,
  `SyncGateEventLoopBlockedError`, `WriteGate`, `sweep_shop_windows`
  импортируются (`import rc=0`). SHA-256 deployed-файлов — в
  [`checks/deployed-static-checks.json`](checks/deployed-static-checks.json).
- **Startup logs:** `[database] migrations: start | current user_version=65 |
  pending=[]`, `migrations: complete | user_version=65 | total 0.0s` — DDL и
  миграции не выполнялись; `[shop] durable service ready | migration=53`,
  `Bot started`, `Start polling`.
- **Logs window `16:27:31Z–16:32:49Z`** (675 строк: INFO 662 / WARNING 10 /
  ERROR 2): оба ERROR — несвязанный внешний `anticliche_worker`
  fetch error (`sources_unavailable`/wikipedia) в `16:32:48Z`;
  `database is locked=0`, `OperationalError=0`,
  `SyncGateEventLoopBlockedError=0`, `window cleanup failed=0`, `APINet=0`,
  `chat/completions=0`, реальных HTTP 429/402/403 ошибок нет (3 raw substring
  `429` — цифры timestamp/метрик); `loop_lag` только INFO о запуске
  watchdog; 1 slow `shop-vote recover_stale` warning (существующая фоновая
  особенность). После 300s-границы `~16:32:31Z` final check `16:32:56Z`:
  `active/running`, PID `652470`, `NRestarts=0`, health 200 `2.58.356`
  (3/3 последовательных опроса 200), tracked clean, untracked сохранены,
  `TMP_STAGING`/`OTHER_OPS` пусты.

## 5. Сохранность состояния и Telegram

- Preflight `16:26:17Z` vs postflight `16:28:49Z`
  ([`checks/state-preservation.json`](checks/state-preservation.json)):
  **все критичные проверки и критерии true** — vote `235506ab…` `executed`,
  `reconciled:ban:479167456`; order `ad403a76…` `delivered`, `version=9`,
  `failure_reason=null`, `payment_charge_id=null`; ban effect `applied`,
  receipt `reconciled:ban:479167456`; guard `md1_aa77ae9b…` active
  (`moderation_target_join`, chat `-1002661910336`, target `479167456`);
  clarification `1284945` ровно один раз; ballots **23 (12/10/1)** и hash
  `518c3b84…` без изменений; grants/usages, claims, active directives,
  paused jobs (9), `shop_ledger total=0`/нет строк заказа, orders 87
  (38 cancelled / 49 delivered), votes 47, ballots 98 — идентичны;
  `vote_events` 14 без новых/дублирующих M-01 edit. Новых charge/order/vote/
  effect/clarification не появилось; DB restore не выполнялся.
- **Raw Telegram (one-time, без recurring monitoring):** `16:28:55Z`
  read-only `getChatMember/getChat` target `479167456` в chat
  `-1002661910336` — `kicked`/`ChatMemberBanned`, `until_date=0`
  (`1970-01-01T00:00:00Z`), chat type `supergroup`. Тестовые баны/голоса/
  платежи не выполнялись.

## 6. Targeted production smoke (changed contracts only)

- [`checks/smoke-356.json`](checks/smoke-356.json): **25/25 checks PASS**
  (`all_checks_passed=true`), выполнен read-only против deployed tree:
  - **Avatar copy:** `web/api/shop.py` содержит
    `«Изображение сохранено. Его можно использовать при запуске смены
    аватара.»`, внутренний `asset_id` в API сохранён; `web/index.html` —
    `Изображение аватара` и `Изображение загружено: {{
    shopAdminAvatarUpload.filename }}`; старая строка
    `Изображение для проверки` отсутствует в page/JS; raw `avat_` в UI нет;
    `web/app.js` содержит footer «После запуска результат и статус появятся в
    разделе «Покупки».».
  - **Canonical star:** `★` присутствует в `web/index.html`/`web/app.js`;
    `⭐` в UI-файлах отсутствует.
  - **Member boot loader gating:** подтверждены guard
    `loadScopeSettings` для `member`/`user`, `isGlobalAdmin`-гейты
    `loadAdjacentVitrines`, `loadDossierFeed`, `startDossierFeedPolling`,
    `vizLoadActivity` и admin-only карточка активности
    (`v-if="isGlobalAdmin"` + `data-status-activity`).
  - **Legacy skip_origin:** API `_dream_skip_origin`/`skip_origin` и UI
    `legacy_gate_skip`/`dreamRowSkipOrigin` присутствуют; read-only import
    probe вернул `legacy_gate_skip` для старой записи, `budget` для реального
    budget skip, `gate_disabled` отдельно, `row.skip_origin=legacy_gate_skip`.
  - **HTTP public/static fetch (local, no auth):** `/web/` и
    `/web/index.html` 200 (`1,798,173` B) содержат метку аватара и `★`, без
    старой инструкции/`⭐`; `/web/app.js` 200 (`3,187,986` B) содержит footer,
    `★`, `legacy_gate_skip`, без `⭐`; `/static/app.css` 200 (`578,694` B).
- Полный LP audit/retest не перезапускался; exact candidate targeted
  тесты/рендеры уже приняты независимым review (273/273 rendered + 598
  targeted Python, 1 known base-identical failure).

## 7. Rollback и ограничения

- **Rollback не потребовался.** При критическом сбое допустим только
  **code-only rollback** на `2.58.355` ref
  `d41a2922981147a808890fb1bec5e9128fe4cc87` (product `04a1bab1a`) после
  clean stop/quiesce. Схема не менялась (`user_version=65`, shop `56`,
  votes `55`), поэтому **DB restore поверх принятых голосов/заказов/ban/
  restoration state запрещён**; только forward-fix состояния. Единственный
  verified backup сохраняется без создания новой копии.
- **Честные ограничения:** проверка focused на изменённых контрактах
  (static/import/HTTP/DB read-only + one-time raw Telegram), без повторного
  полного LP audit или официального Telegram/Stars live-прогона; внешние
  `anticliche` ошибки и slow `recover_stale` warning — существующий
  несвязанный фон; workflow task не менялся — фиксирует Orchestrator.

## Артефакты

- [`checks/preflight.json`](checks/preflight.json),
  [`checks/postflight.json`](checks/postflight.json),
  [`checks/state-preservation.json`](checks/state-preservation.json)
- [`checks/backup-preflight.txt`](checks/backup-preflight.txt),
  [`checks/backup-reuse.json`](checks/backup-reuse.json),
  [`checks/deploy-core.txt`](checks/deploy-core.txt),
  [`checks/deploy-transcript.txt`](checks/deploy-transcript.txt)
- [`checks/deployed-static-checks.json`](checks/deployed-static-checks.json),
  [`checks/smoke-356.json`](checks/smoke-356.json)
- [`checks/telegram-readonly.json`](checks/telegram-readonly.json),
  [`checks/telegram_post.json`](checks/telegram_post.json)
- [`checks/logs-summary.txt`](checks/logs-summary.txt),
  [`checks/logs-summary.json`](checks/logs-summary.json),
  [`checks/disk-and-cleanup.txt`](checks/disk-and-cleanup.txt),
  [`checks/final-check.txt`](checks/final-check.txt)
