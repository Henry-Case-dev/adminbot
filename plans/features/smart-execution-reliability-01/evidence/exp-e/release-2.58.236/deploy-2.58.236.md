# Deploy 2.58.236 — B03 postdeploy fix (code-only)

- **Роль:** DevOps. Хост `192.255.209.205` (`vps159032-gqg`), checkout `/var/www/admin_bot`, unit `admin_bot`.
- **Авторизация:** delta review `EXP-E-REL-258236-R1` = **APPROVED_FOR_DEPLOY** (tip `e0cc93246`, content `145f9a67a`).
- **Время (UTC):** 12:37 recon, 12:38:32 preflight/backup, 12:40:48 restart, 12:41–12:57 bounded follow-up, 12:58 добор counters.
- **Итог: DEPLOY OK.** Deployed `e0cc932469e92fb0c79aa3ef4f7045e85257e695` / **2.58.236**, identity
  `verified_deployed`, health 200 local+public, SQLite 48 / DDL 0, `NRestarts=0`, 1 процесс, journal без
  Traceback/ERROR/CRITICAL в окне рестарта exactly; served bytes = git. Первый post-deploy attempt
  **completed** за 83 s с **непустыми counters** (`batches_run=3`, `throughput_rows=60`), без
  `worker_lost`/`attempts_exhausted`. Lag −59, throughput 60 строк = дельта курсоров. Rollback не выполнялся.
- **VERIFIED не заявляется:** deploy-stage binding; функциональная приёмка E-LAG/E-TRUNC — за Reviewer.
- Машинный дубль: `deploy-2.58.236.json`. Секретов, ключей, текстов промптов и пользовательских данных нет.
  `progress_scope.json` и `workflow_state.md` не изменялись.

## 1. Идентичность выката

| Поле | Факт |
|---|---|
| Deployed SHA | **`e0cc932469e92fb0c79aa3ef4f7045e85257e695`** |
| Branch / upstream | `release/exp-e-trunc-lag-2.58.236`; `origin/...` = тот же SHA |
| Product-diff к reviewed B03 `66ed5cd28` | 0 (`services/mca_experience_jobs.py`, 2 test-файла) |
| `APP_VERSION` | 2.58.235 → **2.58.236**; schema-файлов в диффе 0 |
| tracked dirty | 0 (pre и post) |
| Manifest | `deployed_sha=e0cc93246…`, `version=2.58.236`, `effect=deploy`, `dirty_tracked=false`, `previous_sha=f4ad6902f…`, `previous_version=2.58.235`, `release_branch=release/exp-e-trunc-lag-2.58.236`, `deployed_at=2026-11-22T12:40:48.924198Z`, `deployer=devops-258236` |
| Identity probe | **`verified_deployed`**, `reason=""`, `deployed_sha==checkout_sha==HEAD`, `conflict=[]`, `version_provenance {runtime=manifest=2.58.236, consistent=true}`, `process_started_at=12:40:50Z` > `deployed_at`, `sources=5` |
| Process | `MainPID=3268472`, active/running, `NRestarts=0`, ровно **1** `bot.py`, без `--workers` |

## 2. Preflight (до изменений)

| Гейт | Ожидание | Факт |
|---|---|---|
| Single-process | 1 | **1**, MainPID 3246212, `--workers` нет |
| Pre-state | 2.58.235 | HEAD `f4ad6902f`, `APP_VERSION=2.58.235`, `/healthz` = 2.58.235 |
| Dirty | 0 | **0** |
| ACL: builtin / custom | 4 / 0 | **4** (`admin, local_admin, moderator, user`), **0** |
| ACL: admins / chat-admin / wildcard | 3 / 1 / 0 | **3 / 1 / 0** |
| `bot_settings` | без изменений | 548 строк, md5 `9a9538b0…` (pre==post) |
| Active `experience.review` | нет stuck running/queued | **0** |
| Последний job до деплоя | не застрял | `6e234516` **completed**, attempt 2, finished 12:28:11Z |
| Disk | достаточно | avail `62 232 506 368 B` |
| Предыдущий manifest | 2.58.235 | совпал (`previous_sha` доказуем) |

Baseline (payload последнего pre-deploy job, ts 12:26:27Z): lag **2 048 460**, pending **11 001**,
watermark 2 426 427, курсоры **43 627** / **2 417 009**, `fresh_lanes=2`, `truncated_chats=2`.

## 3. Pre-deploy backup (SQLite; PG не требовался)

| Параметр | Значение |
|---|---|
| Файл | `/var/www/admin_bot/backups/predeploy-258236-20261122T123832Z.db` |
| Размер | **5 177 159 680 B** |
| sha256 | `2668f4a29b9747de6f82a5e2cd9cd8e0a61d3098b1f2220bbd55e26a900f4477` |
| Integrity | `quick_check=ok`; `user_version=48`; 14.5 s; owner `adminbot:adminbot` |
| PG | **не выполнялся** (DDL/schema не меняются) |

## 4. Порядок выката

1. Гейты §2 → backup §3 → `git fetch --prune origin`; `origin/release/exp-e-trunc-lag-2.58.236` = `e0cc93246…`.
2. `git checkout -B release/exp-e-trunc-lag-2.58.236 e0cc93246` (под `adminbot`); HEAD/version/dirty проверены,
   product-diff к `66ed5cd28` = 0, schema-файлов 0.
3. `tools/release_manifest.py --deployer devops-258236` → manifest §1, **до** restart.
4. `systemctl restart admin_bot` 12:40:48Z, rc=0; health 2.58.236 через 6 s.
5. Startup: `migrations: start | current user_version=48 | pending=[]`.

## 5. Health / schema / journal / bytes

| Проверка | Результат |
|---|---|
| Local `/healthz` | **200** `{"status":"ok","version":"2.58.236"}` (6 s) |
| Public `/healthz` | **200**, 2.58.236 |
| SQLite | `user_version=48`; 130 таблиц; `schema_migrations` 37/max 48; `pending=[]`; **DDL 0** |
| `NRestarts` / процессы | **0**; 1 `bot.py`; stray 0 |
| Journal окна рестарта | 200 строк: **0 Traceback, 0 ERROR, 0 CRITICAL**, 0 `worker_lost` |
| `/web/app.js` | 2 599 726 B, sha256 == git-блоб, local==public |
| `/web/static/app.css` | 525 822 B, sha256 == git-блоб, local==public |
| `/web/index.html` | public 1 495 499 B; git 1 495 625 B; **18× `v=2.58.236`**, **0× `v=2.58.235`** (18×(15−8)=−126 → сходится) |

## 6. Auth boundary

| Endpoint | local | public |
|---|---|---|
| `GET /api/roles` | **401** | **401** |
| `GET /api/roles/tree` | **401** | **401** |
| `GET /api/admins` | **401** | **401** |
| `POST /api/admins` (body `{}`) | **401** | — |

ACL-данные pre==post (роли/админы/chat_admins/bot_settings md5 идентичны). Positive-записей 0.

## 7. Experience job: lifecycle и counters

**Post-deploy job `3088fc64`:** created **12:55:54Z**, attempt **1/3**, `status=completed`,
finished **12:57:17Z**, duration **83 s**, `reason_code=null`; `heartbeat_at=12:57:16Z`,
`progress_at=12:57:17Z`. `worker_lost`/`attempts_exhausted` в журнале **0**.

**Counters (`payload["counters"]`, непустые):**

| Ключ | Значение |
|---|---:|
| `semantic_batches_run` | **3** |
| `semantic_throughput_rows` | **60** |
| `semantic_selected` | 177 |
| `semantic_extracted` / `semantic_candidates` / `semantic_rejected` | 11 / 3 / 8 |
| `semantic_rows_read` / `eligible` / `ineligible` | 216 / 170 / 22 |
| `semantic_truncated` / `truncated_retries` / `truncated_chats` | **2 / 1 / 2** |
| `semantic_llm_unavailable` | **0** |
| `semantic_fresh_rows` / `fresh_batches` / `fresh_lanes` (на конец) | 24 / 1 / 0 (lane смержен) |
| `semantic_catch_up_runs` / `chats_deferred` | 1 / 2 |
| `semantic_write_failures` / `budget_exhausted` / `read_errors` | 0 / 0 / 0 |
| Прочее | `lessons_activated=9`, `lesson_candidates=9`, `detector_scanned=100`, `recheck_resolved=92` |

**Truncation state (durable):**
`semantic_truncation = {‑1002661910336: {budget_rows:120, count:6, reason:truncated_reasoning},
‑1004482340693: {budget_rows:12, count:6, reason:truncated_reasoning}}`;
`semantic_retry = {‑1002661910336: {attempts:1, row_limit:54, retry_at:13:10:55Z},
‑1004482340693: {attempts:1, row_limit:6, retry_at:13:10:55Z}}` — bounded retry с уменьшенным
`row_limit` и backoff, без немедленного повтора того же окна.

Формы журнала: `rows=120 | budget=4608 | attempt=1`, `rows=120 | budget=8192 | attempt=2`
(`kind=truncated_reasoning`, `finish_reason=length`) — обрезка на 8192 сохраняется, но проход
**завершается completed** (в отличие от 2.58.235, где attempt уходил в `worker_lost`).

## 8. Lag / throughput before → after

| Метрика | Before (12:26:27Z) | After (12:55:55Z) | Δ |
|---|---:|---:|---:|
| `semantic_lag.rows` | 2 048 460 | **2 048 401** | **−59** |
| `pending_rows` | 11 001 | **10 941** | **−60** |
| `semantic_watermark` | 2 426 427 | 2 426 451 | +24 |
| `semantic_cursor:-1002661910336` | 43 627 | **43 682** | **+55** |
| `semantic_cursor:-1004482340693` | 2 417 009 | **2 417 014** | **+5** |
| `worst_rows` (главный чат) | 2 046 806 | 2 046 752 | −54 |
| `oldest_ts` / `age_seconds` | 1 670 419 898 | 1 670 419 898 / 124 932 257 s | без изменений |

**Сходимость:** `throughput_rows=60` = сумма дельт курсоров 55+5 = **60**; `pending` −60. Это
подтверждает, что счётчики отражают фактически забронированные строки, а не декоративный ноль.
Спад реален, но мал; 2M-хвост **не дренирован**, полный дренаж не заявляется.

## 9. Данные / ACL

| Проверка | Факт |
|---|---|
| `smart_messages` | 2 104 218 (pre) → **2 104 228** (+10 — только приток) |
| `task_jobs` / `mca_events` | 58 148 → 58 160 / 492 425 → 493 623 (монотонно) |
| schema | `user_version=48`, 130 таблиц, migrations 37/48 |
| ACL | `GET /api/roles`, `GET /api/admins` → **401**; 4/0/3/1; `md5_bot_settings` без изменений |
| Positive ACL writes | **0** |

## 10. Disk

| Проверка | Факт |
|---|---|
| `disk cleanup --apply` | `deleted=1 bytes_freed=5 124 460 544` (`predeploy-258234`), `skipped=0 errors=0` |
| Deploy-пул | **keep=2**: `predeploy-258236-…db` + `predeploy-258235-…db` |
| Свободно | 62 181 609 472 B (было 57 057 148 928 B до cleanup) |
| Свои temp/процессы | не осталось; stray 0 |

## 11. Rollback / инциденты

- Rollback **не выполнялся и не требовался**: health/identity/schema/journal/data зелёные, counters
  персистятся, `worker_lost` нет. Primary-откат `f4ad6902f` (2.58.235) остаётся доступен; catastrophic
  `56e2450d2` не задействовался, ручной DDL не выполнялся.
- Инциденты: 2 `ERROR` за окно 12:40:48→12:58 — оба `services.anticliche_worker` wikipedia
  `fetch_error/sources_unavailable` (внешняя зависимость, вне diff релиза). Traceback 0, CRITICAL 0,
  `semantic batch failed` 0.

## 12. RFL

1. Наблюдён **один** завершённый post-deploy проход (83 s); 2–3 прохода в bounded-окно не набирались.
   Следующий тик (`next_retry_at=13:10:55Z`) — за пределами окна.
2. Периодичность heartbeat на **длинном** прогоне не доказана: прогон короткий (одна точка hb через 82 s);
   `worker_lost` не воспроизведён, поэтому «B03 устранил registry/watchdog-потерю» не утверждается.
3. Персист counters на terminal **failed/worker_lost** не проверен фактически (события не случилось).
4. Обрезка на 8192 сохраняется (`rows=120`, `finish_reason=length`); B03 снижает `row_limit` (54/6) и
   откладывает чаты, но исходную обрезку не устраняет — это E-TRUNC RFL, а не deploy-дефект.
5. Archive re-anchor для чата без `archive_start` не выполнялся.
6. Полный `integrity_check` 5.18 GB копии не запускался (`quick_check=ok`).
7. `EXP-E-B03-N01` (`_fence=0` первый takeover) остаётся nonblocking backlog, не выдаётся за исправленный.
8. SSH: 5 последовательных успешных коннектов (recon, основной, bounded follow-up, добор counters,
   классификация 2 ERROR); неуспешных auth, параллельных сессий и ретраев не было, fail2ban не срабатывал.

## 13. Ограничения evidence

Числа сняты read-only (`file:...?mode=ro` + `query_only=ON`); PG — только `SELECT` по ACL/`bot_settings`.
Счётчики читались из `payload["counters"]` (вложенный объект; верхнеуровневый скан даёт ложное «пусто» —
это исправлено в этом проходе). Тексты сообщений, персональные данные, ключи и DSN не читались и не
печатались; реакции модели фиксировались только кодами (`truncated_reasoning`, `finish_reason=length`).
