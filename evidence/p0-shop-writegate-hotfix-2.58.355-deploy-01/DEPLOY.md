# Controlled production deployment — hotfix 2.58.355 (shop write-gate deadlock)

**Статус:** **DEPLOYED and VERIFIED** на production
`192.255.209.205:/var/www/admin_bot` (unit `admin_bot`). Точный одобренный ref
`d41a292…`, версия `2.58.355`, health непрерывен `200` через 300-секундную
границу shop-sweep, схема/данные/ban не изменились.

- **Задача:** `P0-INCIDENT-SHOP-WORKER-WRITE-GATE-DEADLOCK-01`
  (READY_TO_SHIP, независимый Reviewer APPROVED).
- **Target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`,
  service user `adminbot`.
- **Одобренный product candidate:** `04a1bab1a3189611273501ade366fe0a0cafef1f`
  (tree `950ab9f791ce91a0b3d92ba6cebc0c73d014b251`), review
  `evidence/p0-shop-writegate-hotfix-2.58.355/REVIEW.md`.
- **Выложенный exact ref:** `d41a2922981147a808890fb1bec5e9128fe4cc87`
  (`hotfix/2.58.355-shop-writegate-offload`, tree
  `7972f2d4295a0cf2f50b2ca35feaa1155051e1d0`); remote tip после fetch
  совпал. `git diff --name-only 04a1bab..HEAD -- . ':(exclude)evidence'` пуст;
  различия — только 18 evidence-файлов
  `evidence/p0-shop-writegate-hotfix-2.58.355/**`.
- **База до деплоя:** `eb41c177e16c5b638bfdd4fa3f2642e5244d4659`
  (`release/2.58.354-lp`, product `c14067c2d`, tree
  `46f795381cd55fcb8a96eb4158342357d1053845`), версия `2.58.354`.

## 1. Идентичность до/после

| | До | После |
|---|---|---|
| HEAD | `eb41c177e16c5b638bfdd4fa3f2642e5244d4659` | **`d41a2922981147a808890fb1bec5e9128fe4cc87`** |
| Branch | `release/2.58.354-lp` | **`hotfix/2.58.355-shop-writegate-offload`** |
| Tree | `46f795381cd55fcb8a96eb4158342357d1053845` | `7972f2d4295a0cf2f50b2ca35feaa1155051e1d0` |
| Tracked status | clean; untracked `.cache/`, `Advanced`, `App`, `Apps` | clean; те же untracked сохранены |
| Manifest `.deploy/release.json` | `2.58.354` @ `eb41c177e` | **`2.58.355` @ `d41a29229`**, previous `2.58.354` / `eb41c177e`, `deployed_at=2026-12-16T14:21:50.732747Z`, `dirty_tracked=false` |
| Health | `2.58.354` 200 (PID `605432` до stop) | **`{"status":"ok","version":"2.58.355"}` 200** |
| systemd | active/running, PID `605432` | active/running, PID **`615488`**, NRestarts **`0`**, ExecMainStatus `0`, ActiveEnter `2026-12-16 14:22:31 UTC` |
| Worker | один `bot.py` PID `605432` | один `bot.py` PID **`615488`**; двойного worker нет |
| Schema | `user_version=65`, shop `56`, votes `55` | **без изменений:** `65` / `56` / `55`; migration pending `[]` |
| Prompt identity | intent-10 / edit-06, factory `1ade908a92cc` | **без изменений** |

## 2. Хронология UTC (2026-12-16)

- `14:14:20Z` — pre-stop: health 200 `2.58.354`, PID `605432`.
  `14:14:22Z` — **`admin_bot` clean stop первым действием** (inactive/dead,
  `MainPID=0`, процессов `bot.py` нет) для предотвращения следующего
  300-секундного deadlock-sweep.
- `14:14:52Z` — raw Telegram preflight target `479167456`: `kicked`/
  `ChatMemberBanned`, `until_date=0`; `14:15:53Z` — read-only DB preflight
  snapshot (schema `65/56/55`, state сохранён).
- `14:20:49Z` — fresh consistent copy stopped DB+WAL создан через SQLite
  Online Backup API (~52.9s copy; `WAL` включён): temp snapshot
  `13,093,765,120` B, SHA-256
  `6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`,
  `user_version=65`, `page_count=3196720`, `schema_objects=485`, `640
  adminbot:adminbot`. Full `PRAGMA integrity_check` на этом же temp-файле
  выполнялся параллельно с уже поднятым сервисом, чтобы минимизировать
  простой; результат — **`ok`** (562.605s, exit 0).
- `14:21:49–14:21:50Z` — fetch/checkout exact ref
  `d41a2922981147a808890fb1bec5e9128fe4cc87`; product code diff vs `04a1bab`
  пуст; manifest `2.58.355` записан; untracked `.cache/Advanced/App/Apps`
  сохранены.
- `14:22:31Z` — `systemctl start admin_bot`; **`14:22:38Z`** — health 200
  `2.58.355` (PID `615488`). Фактический простой: `14:14:22–14:22:38Z`
  (~8m16s).
- `~14:23:11–14:32:53Z` — controlled full `PRAGMA integrity_check` temp
  snapshot (562.605s, `result=ok`); live bot всё это время обслуживал
  production-трафик. (Первый вспомогательный запуск проверки был прерван
  локальным таймаутом управления; процесс/временные файлы убраны, проверка
  перезапущена контролируемо; на продукт не влияло.)
- `14:24:59–14:28:11Z` — непрерывный мониторинг `/healthz` через
  300-секундную границу (`+300s = 14:27:31Z`, мониторинг до `+340s`):
  **95 проверок, 0 ошибок, max latency 22 ms**, PID постоянный `615488`,
  NRestarts `0`. `14:27:27–14:27:28Z` — живой inbound-трафик
  (`ingestion_live` message `1285171`, `initiative_event_signal dispatcher`)
  обработан вокруг границы; `14:28:11Z` health 200. Второй 300s-цикл
  (~`14:32:31Z`) также прошёл (final check `14:36:11Z` health 200, PID тот
  же, NRestarts `0`).
- `14:34:13Z` — fresh verified snapshot + manifest атомарно опубликованы как
  `backups/local_database_current.db` / `.manifest.json` (temp удалён, owner
  `adminbot:adminbot 640`, SHA-256 тот же). Предыдущий verified snapshot
  оставался на месте до атомарной замены; DB restore не выполнялся.
- `14:34:32–14:35:54Z` — `backup status --verify` (`verified=true`),
  `backup verify --checksum-only` (`ok=true`, SHA совпал), `disk audit`,
  `disk cleanup` dry-run и `--apply`: `deleted=0 bytes_freed=0 skipped=0
  errors=0` (лишних копий нет), final audit — ровно одна full DB copy.
- `14:36:11Z` — final state check: active PID `615488`, NRestarts `0`,
  health 200 `2.58.355`, tracked clean, temp staging/фоновых процессов нет.
  `14:36:17Z` — raw Telegram final: target по-прежнему
  `kicked`/`ChatMemberBanned`, `until_date=0`.
- `14:39:33Z` — post-evidence final check после ещё одной 300s-границы
  (~`14:37:31Z`): PID `615488`, NRestarts `0`, health 200 `2.58.355`
  (3/3 последовательных опроса 200), с `14:36:12Z` 420 строк логов,
  ERROR/lock/SyncGate/cleanup-failed/loop_lag/APINet = 0; temp/фоновых
  процессов нет.

## 3. Preflight, fresh backup и диск

- Preflight (`14:15:53Z`): production `2.58.354` ref `eb41c177e`, tracked
  clean; DB `PRAGMA user_version=65`, `schema_migrations` 54/max 65, 171
  таблица / 308 индексов / 6 триггеров, `mca_incidents.job_evidence_json`
  присутствует; static shop `56`, votes `55`, factory `1ade908a92cc`.
  Доступно `54,028,968` KiB (45% used); backup-каталог имел один старый
  verified snapshot (sha `61a05fa…`, 12:49Z) и owner `adminbot` lock.
- **Fresh verified pre-deploy SQLite backup (создан при остановленном
  боте):**
  - source `local_database.db` `13,093,736,448` B + `-wal` `15,927,952` B
    (WAL включён в Online Backup API, `mode=ro`, `query_only`);
  - canonical `backups/local_database_current.db`:
    **`13,093,765,120` B**, SHA-256
    **`6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`**,
    mode `640`, owner `adminbot:adminbot`;
  - manifest: `status=verified`, `integrity_check=ok`, `user_version=65`,
    `page_count=3196720`, `schema_objects=485`, `purposes=[deploy]`,
    `created_at=2026-12-16T14:20:32.800538Z`,
    `verified_at=2026-12-16T14:34:13.964681Z`, `compression=none`;
  - полный `PRAGMA integrity_check` = **`ok`** на exact temp-файле
    (562.605s); `backup status --verify` и `backup verify --checksum-only`
    подтвердили manifest/размер/SHA-256; temp удалён;
  - ownership/lock: всё создано/опубликовано от `adminbot`; `.backup.lock`
    `600 adminbot:adminbot`, root-owned файлов нет; root-owned lock из
    прошлого деплоя не повторялся.
- **Диск/cleanup (runbook):** `disk audit` до/после показывает одну
  `db_backup` (`local_database_current.db`, `13,093,765,120` B), одну
  `facts_export`, 5 small JSONL и прочие мелкие файлы; `disk cleanup --apply`
  — `deleted=0 bytes_freed=0 skipped=0 errors=0`; **final free:**
  `backup status free_bytes=55,312,543,744` B; `df -P /` на 14:35:54Z avail
  `54,016,068` KiB, used `43,808,616` KiB, на final-check 14:36:11Z avail
  **`54,016,024` KiB**, used `43,808,660` KiB (**45%**). Старый snapshot
  атомарно заменён fresh-снимком (не добавлен второй); live DB/WAL/SHM,
  история и уникальные evidence не тронуты; временные staging/процессы
  отсутствуют.

## 4. Проверка развёрнутого hotfix

- **Static/import checks** (`14:24:37Z`, exact ref/tree): `APP_VERSION
  2.58.355`, `SHOP_SCHEMA_VERSION 56`, `SHOP_VOTES_SCHEMA_VERSION 55`,
  `FACTORY_SET_SHA256_12 1ade908a92cc`, seals intent-10/edit-06;
  `services/sqlite_write_gate.py` содержит
  `class SyncGateEventLoopBlockedError` и `asyncio.get_running_loop()`
  проверку; `handlers/shop_panel.py` `sweep_shop_windows` использует
  `asyncio.to_thread` и `_sessions_call`; `DurableUpdateDispatcher` и
  `moderation_join` router/setup/обработчики `chat_member`,
  `chat_join_request`, `new_chat_members` активны; import-check из deployed
  venv `rc=0` (`SyncGateEventLoopBlockedError`, `WriteGate`,
  `sweep_shop_windows`, `restore_approved_moderation_order`). SHA-256
  deployed-файлов — [`checks/deployed-static-checks.json`](checks/deployed-static-checks.json).
- **Schema:** `PRAGMA user_version=65` без изменений, `schema_migrations`
  54/max 65, objects 171/308/6, `mca_incidents.job_evidence_json` присутствует;
  startup log: `[database] migrations: start | current user_version=65 |
  pending=[]`, `migrations: complete | user_version=65 | total 0.0s` — миграции
  не выполнялись, DDL нет.
- **300s sweep proof:** см. [`checks/sweep-300s-proof.json`](checks/sweep-300s-proof.json).
  `/healthz` непрерывно 200 `2.58.355` (95/95 проверок, 0 fail, max 22ms)
  через границу `14:27:31Z` до `14:28:11Z` при живом inbound-трафике
  (`ingestion_live`/`initiative_event_signal`, messages `1285162–1285171`);
  `SyncGateEventLoopBlockedError=0`, `window cleanup failed=0`,
  `database is locked=0`, `OperationalError=0`, loop_lag-предупреждений 0;
  процессы/health стабильны; второй 300s-цикл также прошёл.
- **Логи production:** полное окно `14:22:31Z–14:36:12Z` — 1217 строк
  (INFO 1176 / WARNING 38 / ERROR 2); оба ERROR — несвязанный внешний
  `anticliche_worker` fetch error (`sources_unavailable`/wikipedia);
  `database is locked=0`, `SyncGateEventLoopBlockedError=0`,
  `window cleanup failed=0`, `APINet=0`, `chat/completions=0`, реальных
  HTTP 429/402/403 ошибок нет (5 raw substring `429` — цифры timestamp/метрик).
  38 WARNING: startup model_slots/embedding/SmartModule, внешние
  random/anticliche/incident, slow `shop-vote recover_stale` ticks
  (существующее performance-предупреждение, не deadlock) и slow vision
  sweep. После `14:32:54Z`: 241 строка, INFO 235 / WARNING 6 / **ERROR 0**,
  locks/SyncGate/cleanup failed/loop_lag = 0.

## 5. Сохранность состояния и Telegram

- Preflight `14:15:53Z` vs postflight после sweep `14:29:02Z`
  ([`checks/state-preservation.json`](checks/state-preservation.json)):
  **все критичные данные идентичны** — vote `235506ab…` `executed`,
  `reconciled:ban:479167456`; order `ad403a76…` `delivered`, `version=9`;
  effect ban `applied`, receipt `reconciled:ban:479167456`; guard
  `md1_aa77ae9b…` active (`moderation_target_join`, target `479167456`);
  clarification message `1284945` присутствует ровно один раз; ballots
  **23 (12/10/1)**, hash `518c3b84…` без изменений; активные directives 2,
  grant/usages без изменений, paused jobs 9; orders 87 (38 cancelled / 49
  delivered), votes 47, ballots 98, moderation rules 0, `shop_ledger`
  total=0/нет строк заказа, `payment_charge_id=null`; vote events 14 без
  нового дублирующего M-01 edit (новых событий/дублей нет).
- **Raw Telegram** (`getChatMember`/`getChat` only, pre `14:14:52Z`, post
  `14:29:13Z`, final `14:36:17Z`): target `479167456` в chat
  `-1002661910336` — `kicked`/`ChatMemberBanned`, `until_date=0`
  (`1970-01-01T00:00:00Z`); chat type `supergroup`. Тестовые баны/голоса/
  платежи не выполнялись.

## 6. Rollback и ограничения

- **Rollback не потребовался.** При критическом сбое hotfix допустим только
  **code-only rollback** на `2.58.354` ref
  `eb41c177e16c5b638bfdd4fa3f2642e5244d4659` (product `c14067c2d`) после
  clean stop/quiesce. Схема не менялась (`user_version=65`, shop `56`,
  votes `55`), поэтому **DB restore поверх принятых голосов/заказов/ban/
  restoration state запрещён**; только forward-fix состояния. Возврат на
  2.58.354 вернёт известный риск 300s shop-sweep deadlock, поэтому применять
  лишь при отказе самого hotfix; текущих признаков отказа нет.
- **Честные ограничения:** full integrity-check свежего снимка выполнялся
  параллельно с уже запущенным сервисом (чтобы сократить простой); до его
  завершения оставался предыдущий verified snapshot, затем новый снимок
  атомарно опубликован после `ok`. Sweep не пишет явную строку успеха при
  нулевых счётчиках очистки; доказательство — непрерывный health/event-loop
  через границу, активный inbound-трафик, отсутствие error/lock/SyncGate/
  cleanup-failed/loop_lag и стабильный PID. Slow `recover_stale` warnings
  сохраняются как существующая фоновая особенность и не приводили к
  зависанию. Workflow task не менялся — фиксирует Orchestrator.

## Артефакты

- [`checks/preflight.json`](checks/preflight.json),
  [`checks/postflight.json`](checks/postflight.json),
  [`checks/state-preservation.json`](checks/state-preservation.json)
- [`checks/fresh-copy-meta.json`](checks/fresh-copy-meta.json),
  [`checks/integrity-check.json`](checks/integrity-check.json),
  [`checks/adopt-result.json`](checks/adopt-result.json),
  [`checks/backup-verification.json`](checks/backup-verification.json)
- [`checks/health-monitor.txt`](checks/health-monitor.txt),
  [`checks/sweep-300s-proof.json`](checks/sweep-300s-proof.json),
  [`checks/logs-summary.txt`](checks/logs-summary.txt),
  [`checks/logs-summary.json`](checks/logs-summary.json),
  [`checks/logs-summary-postintegrity.json`](checks/logs-summary-postintegrity.json)
- [`checks/deployed-static-checks.json`](checks/deployed-static-checks.json),
  [`checks/telegram-readonly.json`](checks/telegram-readonly.json),
  [`checks/disk-and-cleanup.txt`](checks/disk-and-cleanup.txt),
  [`checks/deploy-transcript.txt`](checks/deploy-transcript.txt),
  [`checks/final-check.txt`](checks/final-check.txt)
