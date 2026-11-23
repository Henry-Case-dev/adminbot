# Deploy 2.58.238 — M5A 3 REVIEW + M5B (code-only)

- **Роль:** DevOps. Хост `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- **Авторизация:** delta identity re-review `3ab200d1c` = **APPROVED_FOR_DEPLOY**; блокер `M5A-DR-238-01` CLOSED.
- **Время (UTC):** 04:31:38 recon, 04:32:30 preflight/backup, 04:34:52 restart, 04:35–04:55 bounded checks.
- **Итог: DEPLOY OK.** Deployed **exact `b81ec52aa4834896c8e901269e69058612ae81bf`** / **2.58.238**
  (detached; release tip `e64e837f0` docs-only **не деплоился**), identity `verified_deployed`, health 200
  local+public, SQLite 48 / DDL 0, `NRestarts=0`, 1 процесс, journal окна рестарта чистый, served bytes = git.
  Новый post-deploy job `088d53d0`: `semantic_stage_status=partial` (`parse_invalid`,`deferred`), counters
  непустые, cursor двигался, `llm_unavailable=0`. M5B per-chat: overrides отсутствуют → пара
  GLOBAL OFF+CHAT ON / GLOBAL ON+CHAT OFF **RFL** (без записи настроек). Rollback не выполнялся.
- **Не VERIFIED:** deploy-stage binding; acceptability — за Reviewer/PM.
- Машинный дубль: `deploy-2.58.238.json`. Секретов, ключей, текстов сообщений нет.
  `progress_scope.json` и `workflow_state.md` не изменялись.

## 1. Идентичность выката

| Поле | Факт |
|---|---|
| Deployed SHA | **`b81ec52aa4834896c8e901269e69058612ae81bf`** (`git rev-parse HEAD`) |
| Checkout mode | **detached HEAD** (по runbook §3.2); `rev-parse --abbrev-ref HEAD` = `HEAD` |
| Release tip (не деплоился) | `e64e837f07d6d8d2a81ceb9203192e808e9cd212` — только evidence-файлы после deploy SHA |
| Product-diff к content `f5567fccd` | 0 (`services/experience_diagnostics.py`, `services/mca_experience_jobs.py`, 2 теста) |
| `APP_VERSION` | 2.58.237 → **2.58.238**; schema-файлов 0 |
| tracked dirty | 0 (pre и post) |
| Manifest | `deployed_sha=b81ec52aa…`, `version=2.58.238`, `effect=deploy`, `dirty_tracked=false`, `previous_sha=f40402660…`, `previous_version=2.58.237`, `release_branch=release/mod-acl-m5a3-m5b-2.58.238`, `deployed_at=2026-11-23T04:34:52.477767Z`, `deployer=devops-258238` |
| Identity probe | **`verified_deployed`**, `reason=""`, `deployed_sha==checkout_sha==HEAD`, `conflict=[]`, `version_provenance {runtime=manifest=2.58.238, consistent=true}`, `process_started_at=04:34:53Z` > `deployed_at` |
| Detached-нюанс | `release_branch=null`, `upstream_sha=null` — ожидаемо для detached checkout; identity остаётся verified по manifest+HEAD+runtime+process start |
| Process | `MainPID=3464535`, active/running, `NRestarts=0`, ровно **1** `bot.py`, без `--workers` |

## 2. Preflight

| Гейт | Факт |
|---|---|
| Single-process | **1**, MainPID 3337676, `--workers` нет |
| Pre-state | HEAD `f40402660`, `APP_VERSION=2.58.237`, `/healthz` 2.58.237, dirty 0 |
| ACL | **4 builtin / 0 custom / 3 admins / 1 chat-admin**; global `memory.experience_learning_enabled=true` |
| Per-chat overrides | у 3 `chat_profiles` ключа `memory.experience_learning_enabled` **нет** (`none`) |
| Active `experience.review` | **0**; последний `6a6cdfd0` completed 04:24:27Z |
| Disk | avail `56 339 521 536 B` |
| Предыдущий manifest | 2.58.237 (`f40402660`) — совпал |

## 3. Pre-deploy backup

| Параметр | Значение |
|---|---|
| Файл | `/var/www/admin_bot/backups/predeploy-258238-20261123T043230Z.db` |
| Размер | **5 369 356 288 B** |
| sha256 | `dd07acb8acd3de1d48f7e882f9c1eb97204c8cd9781e79d363e933959045d0db` |
| Integrity | `quick_check=ok`; `user_version=48`; 18.3 s; owner `adminbot` |
| PG | **не выполнялся** (DDL/schema не меняются) |

## 4. Выкат

1. Гейты §2 → backup §3 → `git fetch --prune origin`; `origin/…2.58.238` = `e64e837f0` (tip), но деплой —
   **exact `b81ec52aa`**.
2. `git checkout --detach b81ec52aa` (под `adminbot`); HEAD = `b81ec52aa`, `APP_VERSION=2.58.238`, dirty 0,
   product bytes == `f5567fccd`, schema-файлов 0.
3. `tools/release_manifest.py --deployer devops-258238` → manifest §1, **до** restart.
4. `systemctl restart admin_bot` 04:34:52Z, rc=0; health 2.58.238 через 6 s.
5. Startup: `migrations: start | current user_version=48 | pending=[]`.

## 5. Health / schema / journal / bytes

| Проверка | Результат |
|---|---|
| Local `/healthz` | **200** `{"status":"ok","version":"2.58.238"}` (6 s) |
| Public `/healthz` | **200**, 2.58.238 |
| SQLite | `user_version=48`; 130 таблиц; `schema_migrations` 37/max 48; `pending=[]`; **DDL 0** |
| `NRestarts` / процессы | **0**; 1 `bot.py` |
| Journal окна рестарта | 200 строк: **0 Traceback, 0 ERROR, 0 CRITICAL**, 0 `worker_lost` |
| `/web/app.js` | 2 599 726 B, sha256 == git, local==public |
| `/web/static/app.css` | 525 822 B, sha256 == git |
| `/web/index.html` | 18× `v=2.58.238`, 0× `v=2.58.237` |

## 6. Auth boundary

| Endpoint | local | public |
|---|---|---|
| `GET /api/roles` / `roles/tree` / `admins` / `access/audit` | **401** | **401** |
| `POST /api/admins` (body `{}`) | **401** | — |

ACL pre==post: counts `4|0|3|1`; md5 `bot_settings 9a9538b0…`, `bot_roles ec7cdbbb…`,
`bot_admins ee13edfe…`, `chat_admins 31d503dd…`; global_exp `true` pre==post. Positive ACL writes — **0**.

## 7. M5A — semantic stage (новый job)

**Post-deploy job `088d53d0`:** created **04:49:57Z**, attempt **1/3**, finished **04:55:04Z**,
duration **307 s**, `status=completed`, `reason_code=null`.

| Поле | Значение |
|---|---|
| `semantic_stage_status` | **`partial`** |
| `semantic_partial` | **true** |
| `semantic_partial_reasons` | **`["parse_invalid","deferred"]`** |
| `semantic_progress.stage_status/partial/partial_reasons` | `partial` / true / те же причины |

`partial` отражает реальные причины (parse-invalid окно + отложенные чаты) и **не выдаётся** за полный
успех; `completed` в окне не наблюдался.

**Counters:** `semantic_batches_run=16`, `semantic_throughput_rows=1864`, `semantic_selected=1790`,
`semantic_extracted=175`, `semantic_candidates=95`, `semantic_truncated=2`, `truncated_retries=2`,
**`semantic_llm_unavailable=0`**, `semantic_fresh_rows=2`, `semantic_write_failures=0`,
`semantic_chats_deferred=2`, `semantic_catch_up_runs=1`. `COUNTERS={}` не наблюдался.

## 8. M5B — per-chat shared review (read-only)

| Проверка | Факт |
|---|---|
| Global `memory.experience_learning_enabled` | `true` (pre==post) |
| Per-chat overrides | у всех 3 `chat_profiles` — **отсутствует** (`none`); чата с явным OFF нет |
| GLOBAL OFF + CHAT ON / GLOBAL ON + CHAT OFF | **не выполнимо без записи настроек → RFL** (по runbook §4.5) |
| `mca_experience_feedback` по чатам | `-1004482340693`: 672→**700**; `-1002661910336`: 2344→**2411**; `1313107079`: 1→1; `5885953495`: 20→20 |
| `mca_lessons` по `scope_chat_id` | 458 / 1676 / 24 / 3; всего 2100→**2161** |
| Прочие таблицы | episodes 3829→3924, templates 144→152, applications 0 |
| Payload shared-счётчики | полей `shared`/`per_chat` в payload нет; группировка наблюдаема только по таблицам |

Поскольку чата с явным OFF нет, утверждение «OFF-чат не получает preference lesson» **не проверялось** —
это RFL, а не «подтверждено». Глобально включённые чаты получают feedback/lessons как обычно.

## 9. Lag / курсоры before → after

Baseline — pre-deploy job `6a6cdfd0` (2.58.237, 04:23:29Z); after — `088d53d0` (снимок 04:49:58Z,
строка обновлена 04:55:04Z).

| Метрика | Before | After | Δ |
|---|---:|---:|---:|
| `semantic_lag.rows` | 2 043 637 | **2 041 784** | **−1 853** |
| `pending_rows` | 6 181 | **4 317** | **−1 864** |
| `semantic_cursor:-1002661910336` | 47 806 | **49 387** | **+1 581** |
| `semantic_cursor:-1004482340693` | 2 419 848 | **2 423 434** | **+3 586** |
| `semantic_watermark` | 2 428 457 | 2 428 459 | +2 |
| `worst_rows` | 2 042 624 | 2 041 054 | −1 570 |
| `oldest_ts` / age | 1 670 419 898 | 1 670 419 898 / 124 989 500 s | без изменений |

Спад lag −1 853 при `throughput_rows=1864` — согласованный шаг bounded catch-up; 2M-хвост **не дренирован**,
ноль не подставлялся.

## 10. Данные / ACL

| Проверка | Факт |
|---|---|
| `smart_messages` | 2 106 229 (pre) → **2 106 244** (+15 — только приток) |
| `task_jobs` / `mca_events` | 62 042 → 62 072 / 510 925 |
| `experience.review` статусы | completed **930**, failed 2, interrupted 1 |
| Schema | `user_version=48`, 130 таблиц, migrations 37/48 |
| ACL | 401 на всех endpoint'ах; counts/md5 без изменений; positive writes **0** |

## 11. Disk

| Проверка | Факт |
|---|---|
| `disk cleanup --apply` | `deleted=1 bytes_freed=5 177 159 680` (`predeploy-258236`), `skipped=0 errors=0` |
| Deploy-пул | **keep=2**: `predeploy-258238-…db` + `predeploy-258237-…db` |
| Свободно | 50 949 550 080 B → **56 126 709 760 B** |
| Прочее | VMQ-snapshot `/tmp/vmq236/…` (5.23 GB) — артефакт предыдущей задачи, свой lifecycle; stray 0 |

## 12. Rollback / инциденты

- Rollback **не выполнялся и не требовался**: health/identity/schema/journal/data зелёные, semantic stage и
  counters персистятся, `worker_lost` нет. Code-only откат `f40402660` (2.58.237) доступен; новые payload-поля
  старым кодом не читаются, cursor/retry/truncation state не удаляются; ручной DDL не выполнялся.
- Инциденты за окно 04:34:52→04:55:42: **2 ERROR** — оба `services.anticliche_worker` (wikipedia
  `fetch_error`/`sources_unavailable`, внешние); **1 Traceback** — `services/initiative_observer.py`
  (файл вне diff релиза, pre-existing); CRITICAL 0, `semantic batch failed` 0.

## 13. RFL

1. **M5B live pair** GLOBAL OFF+CHAT ON / GLOBAL ON+CHAT OFF не выполнялась: требует записи настроек, а
   per-chat override в production отсутствует → отдельная контролируемая live-preprod проверка.
2. Наблюдён **один** новый post-deploy job (307 s); 2–3 прохода не набирались.
3. `semantic_stage_status=partial` (`parse_invalid`,`deferred`); `completed` в окне не было.
4. `worker_lost`/`attempts_exhausted` не воспроизведены; персист counters на failed/worker_lost не проверен.
5. Traceback `initiative_observer` — pre-existing, вне релиза; ERROR — внешние anticliche.
6. Archive re-anchor не выполнялся; `MAC-M5-01` PENDING (M5C), `MAC-EXP-08` REVIEW/RFL; M5C/M6 не начаты.
7. VMQ snapshot в `/tmp` — не артефакт этого деплоя, удаляется по своему событию.

## 14. Ограничения evidence

Числа сняты read-only (`mode=ro` + `query_only=ON`); PG — только `SELECT` по ACL/`bot_settings`/`chat_profiles`.
Тексты сообщений, персональные данные, ключи и DSN не читались; реакции модели фиксировались только кодами.
