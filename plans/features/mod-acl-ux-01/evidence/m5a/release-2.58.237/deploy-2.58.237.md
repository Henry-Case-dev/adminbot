# Deploy 2.58.237 — M5A semantic stage (code-only)

- **Роль:** DevOps. Хост `192.255.209.205` (`vps159032-gqg`), checkout `/var/www/admin_bot`, unit `admin_bot`.
- **Авторизация:** delta review `0902e824c` = **APPROVED_FOR_DEPLOY** (tip `f4040266`, content `2c39abed2`), blockers нет.
- **Время (UTC):** 18:05:42 recon, 18:06:26 preflight/backup, 18:08:24 restart, 18:09–18:26 bounded semantic check.
- **Итог: DEPLOY OK.** Deployed `f4040266013bb19374c24c39ed001ba1ccb815f4` / **2.58.237**, identity
  `verified_deployed`, health 200 local+public, SQLite 48 / DDL 0, `NRestarts=0`, 1 процесс, journal окна
  рестарта чистый, served bytes = git. Первый **новый** post-deploy job `a16f6c5d` завершился
  **`semantic_stage_status=partial`** (`truncated`,`deferred`) с непустыми counters, cursor двигался,
  `semantic_llm_unavailable=0`. Rollback не выполнялся.
- **Не VERIFIED:** deploy-stage binding; acceptability — за Reviewer/PM. `partial` не выдаётся за полный успех.
- Машинный дубль: `deploy-2.58.237.json`. Секретов, ключей, текстов промптов/сообщений нет.
  `progress_scope.json` и `workflow_state.md` не изменялись.

## 1. Идентичность выката

| Поле | Факт |
|---|---|
| Deployed SHA | **`f4040266013bb19374c24c39ed001ba1ccb815f4`** |
| Branch / upstream | `release/mod-acl-m5a-2.58.237`; `origin/...` = тот же SHA |
| Product-diff к content `2c39abed2` | 0 (`services/mca_experience_jobs.py`, `tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py`) — DR-02 учтён, сверка по release content, не по candidate |
| `APP_VERSION` | 2.58.236 → **2.58.237**; schema-файлов в диффе 0 |
| tracked dirty | 0 (pre и post) |
| Manifest | `deployed_sha=f4040266…`, `version=2.58.237`, `effect=deploy`, `dirty_tracked=false`, `previous_sha=e0cc93246…`, `previous_version=2.58.236`, `release_branch=release/mod-acl-m5a-2.58.237`, `deployed_at=2026-11-22T18:08:24.178901Z`, `deployer=devops-258237` |
| Identity probe | **`verified_deployed`**, `reason=""`, `deployed_sha==checkout_sha==HEAD`, `conflict=[]`, `version_provenance {runtime=manifest=2.58.237, consistent=true}`, `process_started_at=18:08:26Z` > `deployed_at`, upstream = `f4040266` |
| Process | `MainPID=3337676`, active/running, `NRestarts=0`, ровно **1** `bot.py`, без `--workers` |

## 2. Preflight

| Гейт | Ожидание | Факт |
|---|---|---|
| Single-process | 1 | **1**, MainPID 3268472, `--workers` нет |
| Pre-state | 2.58.236 | HEAD `e0cc93246`, `APP_VERSION=2.58.236`, `/healthz` 2.58.236 |
| Dirty | 0 | **0** |
| ACL: builtin / custom | 4 / 0 | **4 / 0** |
| ACL: admins / chat-admin | 3 / 1 | **3 / 1** |
| `bot_settings` / роли / админы md5 | без изменений | pre==post (§6) |
| Active `experience.review` | нет stuck | **0**; последний `ec5c35d6` completed 17:57:09Z |
| Disk | достаточно | avail `56 842 149 888 B` |
| Предыдущий manifest | 2.58.236 | совпал |

## 3. Pre-deploy backup

| Параметр | Значение |
|---|---|
| Файл | `/var/www/admin_bot/backups/predeploy-258237-20261122T180626Z.db` |
| Размер | **5 245 775 872 B** |
| sha256 | `e0d4ee4184206b4596bfbca3000825fcfb868449ef9773c4a581a10a4a9a919a` |
| Integrity | `quick_check=ok`; `user_version=48`; 14.8 s; owner `adminbot:adminbot` |
| PG | **не выполнялся** (DDL/schema не меняются) |

## 4. Порядок выката

1. Гейты §2 → backup §3 → `git fetch --prune origin`; `origin/release/mod-acl-m5a-2.58.237` = `f4040266…`.
2. `git checkout -B release/mod-acl-m5a-2.58.237 f4040266` (под `adminbot`); HEAD/version/dirty проверены,
   product bytes == `2c39abed2`, schema-файлов 0.
3. `tools/release_manifest.py --deployer devops-258237` → manifest §1, **до** restart.
4. `systemctl restart admin_bot` 18:08:24Z, rc=0; health 2.58.237 через 6 s.
5. Startup: `migrations: start | current user_version=48 | pending=[]`.

## 5. Health / schema / journal / bytes

| Проверка | Результат |
|---|---|
| Local `/healthz` | **200** `{"status":"ok","version":"2.58.237"}` (6 s) |
| Public `/healthz` | **200**, 2.58.237 |
| SQLite | `user_version=48`; 130 таблиц; `schema_migrations` 37/max 48; `pending=[]`; **DDL 0** |
| `NRestarts` / процессы | **0**; 1 `bot.py` |
| Journal окна рестарта | 203 строки: **0 Traceback, 0 ERROR, 0 CRITICAL**, 0 `worker_lost` |
| `/web/app.js` | 2 599 726 B, sha256 == git, local==public |
| `/web/static/app.css` | 525 822 B, sha256 == git |
| `/web/index.html` | 18× `v=2.58.237`, 0× `v=2.58.236` |

## 6. Auth boundary

| Endpoint | local | public |
|---|---|---|
| `GET /api/roles` | **401** | **401** |
| `GET /api/roles/tree` | **401** | **401** |
| `GET /api/admins` | **401** | **401** |
| `GET /api/access/audit` | **401** | **401** |
| `POST /api/admins` (body `{}`) | **401** | — |

ACL pre==post: counts `4|0|3|1`; md5 `bot_settings 9a9538b0…`, `bot_roles ec7cdbbb…`,
`bot_admins ee13edfe…`, `chat_admins 31d503dd…`. Positive ACL writes — **0**.

## 7. Semantic stage (M5A) — новый job

**Post-deploy job `a16f6c5d`:** created **18:23:29Z**, attempt **1/3**, finished **18:26:05Z**, duration
**156 s**, `status=completed`, `reason_code=null`; heartbeat 18:26:04Z, progress 18:26:05Z.

| Поле | Значение |
|---|---|
| `semantic_stage_status` | **`partial`** |
| `semantic_partial` | **true** |
| `semantic_partial_reasons` | **`["truncated","deferred"]`** |
| `semantic_progress.stage_status` / `partial` / `partial_reasons` | `partial` / true / `["truncated","deferred"]` — совпадает с payload |

`partial` отражает реальную обрезку/отложенные чаты и **не выдаётся** за полное обучение; `completed`
статус в этом окне не наблюдался (единственный новый job — partial).

**Counters (durable):** `semantic_batches_run=4`, `semantic_throughput_rows=198`,
`semantic_selected=405`, `semantic_extracted=18`, `semantic_candidates=9`, `semantic_truncated=3`,
`semantic_truncated_retries=2`, **`semantic_llm_unavailable=0`**, `semantic_fresh_rows=120`,
`semantic_write_failures=0`, `semantic_budget_exhausted=0`, `semantic_chats_deferred=2`,
`semantic_catch_up_runs=1`. `COUNTERS={}` не наблюдался.

## 8. Lag / курсоры before → after

Baseline — последний **pre-deploy** job `ec5c35d6` (2.58.236, 17:55:54Z, stage-полей ещё нет);
after — payload `a16f6c5d` (lag-снимок 18:23:30Z, строка обновлена 18:26:05Z).

| Метрика | Before | After | Δ |
|---|---:|---:|---:|
| `semantic_lag.rows` | 2 047 082 | **2 046 940** | **−142** |
| `pending_rows` | 9 620 | **9 472** | −148 |
| `semantic_cursor:-1002661910336` | 45 002 | **45 175** | **+173** |
| `semantic_cursor:-1004482340693` | 2 417 424 | **2 417 783** | **+359** |
| `semantic_watermark` | 2 427 390 | 2 427 560 | +170 |
| `worst_rows` (главный чат) | 2 045 558 | 2 045 441 | −117 |
| `oldest_ts` / `age_seconds` | 1 670 419 898 | 1 670 419 898 / 124 951 912 s | без изменений |

`throughput_rows=198` при дельте курсоров 532: часть прогресса — fresh-полоса (`fresh_rows=120`) и
второй чат; lag-снимок берётся в начале прохода, поэтому точная арифметика не сводится к одной цифре.
2M-хвост **не дренирован**, ноль не подставлялся.

## 9. Данные / ACL

| Проверка | Факт |
|---|---|
| `smart_messages` | 2 105 213 (pre) → **2 105 346** (+133 — только приток) |
| `task_jobs` / `mca_events` | 60 071 → 60 339 / 501 759 |
| `experience.review` по статусам | completed **909**, failed 2, interrupted 1 |
| schema | `user_version=48`, 130 таблиц, migrations 37/48 |
| ACL | 401 на всех проверенных endpoint'ах; counts и md5 без изменений; positive writes **0** |

## 10. Disk

| Проверка | Факт |
|---|---|
| `disk cleanup --apply` | `deleted=1 bytes_freed=5 154 025 472` (`predeploy-258235`), `skipped=0 errors=0` |
| Deploy-пул | **keep=2**: `predeploy-258237-…db` + `predeploy-258236-…db` |
| Свободно | 51 586 469 888 B → **56 740 495 360 B** |
| Прочее | VMQ-snapshot `/tmp/vmq236/snapshot-2.58.236.db` (5.23 GB) — артефакт предыдущей задачи, retained по своему lifecycle; stray-процессов 0 |

## 11. Rollback / инциденты

- Rollback **не выполнялся и не требовался**: health/identity/schema/journal/data зелёные, semantic stage
  персистится, `worker_lost` нет. Code-only откат `e0cc93246` (2.58.236) остаётся доступен; новые
  payload-поля (`semantic_stage_status/partial/partial_reasons`) старым кодом игнорируются, cursor/retry/
  truncation state и история сохраняются; ручной DDL не выполнялся.
- Инциденты: 2 `ERROR` за окно 18:08:24→18:26:08 — оба `services.anticliche_worker` (wikipedia
  `fetch_error`/`sources_unavailable`), внешние, вне diff релиза. Traceback 0, CRITICAL 0,
  `semantic batch failed` 0.

## 12. RFL

1. Наблюдён **один** новый post-deploy job (156 s); 2–3 прохода не набирались — следующий `retry_at`
   за пределами окна.
2. `semantic_stage_status=partial` из-за `truncated`+`deferred`: провайдер по-прежнему обрезает ответы
   (E-TRUNC RFL), полного прохода `completed` в окне не было.
3. Точная сверка `throughput_rows` (198) с дельтой курсоров (532) не выполнялась: fresh-полоса и второй
   чат дают вклад, lag-снимок берётся в начале прохода.
4. `worker_lost`/`attempts_exhausted` не воспроизведены; персист counters на failed/worker_lost не проверен.
5. Archive re-anchor не выполнялся; `MAC-M5-01` PENDING (M5B/M5C), 3 REVIEW-строки не VERIFIED.
6. VMQ snapshot в `/tmp` (5.23 GB) — не артефакт этого деплоя, удаляется по своему событию (Reviewer binding).

## 13. Ограничения evidence

Числа сняты read-only (`file:...?mode=ro` + `query_only=ON`); PG — только `SELECT` по ACL/`bot_settings`.
Счётчики читались из `payload["counters"]`. Тексты сообщений, персональные данные, ключи и DSN не читались
и не печатались; реакции модели фиксировались только кодами (`truncated`, `deferred`, `llm_unavailable`).
