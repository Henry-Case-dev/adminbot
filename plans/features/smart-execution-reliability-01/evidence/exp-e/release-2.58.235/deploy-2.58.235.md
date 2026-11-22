# Deploy 2.58.235 — E-TRUNC / E-LAG (code-only)

- **Роль:** DevOps. Хост `192.255.209.205` (`vps159032-gqg`), checkout `/var/www/admin_bot`, unit `admin_bot`.
- **Авторизация:** delta review `EXP-E-REL-258235-R1` = **APPROVED_FOR_DEPLOY** (tip `f4ad6902f`, content `b1036c53d`).
- **Время (UTC):** 10:51 recon, 10:54 preflight/backup, 10:56:22 restart, 11:27 bounded lag read, 11:38 requeue read.
- **Итог: DEPLOY OK (технически), функционально — частичный прогресс + material finding.** Deployed
  `f4ad6902f` / 2.58.235, identity `verified_deployed`, health 200 local+public, SQLite 48 / DDL 0,
  NRestarts 0, 1 процесс, журнал без error storm, served bytes = git. Lag −429 строк, курсоры
  +412/+867. **Полного дренажа нет**, truncation на 8192 сохраняется, первый catch-up attempt
  завершён watchdog'ом как `worker_lost` и перевзят (attempt 2). Rollback не выполнялся.
- **VERIFIED не заявляется:** это deploy-stage binding. Функциональная приёмка E-LAG/E-TRUNC — за Reviewer.
- Машинный дубль: `deploy-2.58.235.json`. Секретов, ключей, текстов промптов и пользовательских данных нет.
  `progress_scope.json` и `workflow_state.md` не изменялись.

## 1. Идентичность выката

| Поле | Факт |
|---|---|
| Deployed SHA | **`f4ad6902f92a025f62f0054efb0e85c8c64b3844`** (`git rev-parse HEAD`) |
| Branch / upstream | `release/exp-e-trunc-lag-2.58.235`; `origin/...` = тот же SHA |
| Product-diff к reviewed content tip `b1036c53d` | 0 (`services/mca_experience_jobs.py`, 2 test-файла) |
| `APP_VERSION` | 2.58.234 → **2.58.235**; изменённые schema-файлы = 0 |
| tracked dirty | 0 (pre и post) |
| Manifest `.deploy/release.json` | `deployed_sha=f4ad6902f…`, `version=2.58.235`, `effect=deploy`, `dirty_tracked=false`, `previous_sha=56e2450d2…`, `previous_version=2.58.234`, `release_branch=release/exp-e-trunc-lag-2.58.235`, `deployed_at=2026-11-22T10:56:22.217687Z`, `deployer=devops-258235` |
| Identity probe | **`code=verified_deployed`**, `reason=""`, `deployed_sha==checkout_sha==HEAD`, `conflict=[]`, `version_provenance {runtime=manifest=2.58.235, consistent=true}`, `process_started_at=2026-11-22T10:56:23Z` > `deployed_at`, `sources=[release_manifest, git_head, git_cli, runtime_app_version, process_start]` |
| Process | `MainPID=3246212`, active/running, `NRestarts=0`, ровно **1** `bot.py`, `--workers` нет |

## 2. Preflight (до любых изменений)

| Гейт | Ожидание | Факт |
|---|---|---|
| Single-process | 1 `bot.py` | **1**, MainPID 3208535, `--workers` нет → pass |
| Live version | 2.58.234 | `/healthz` = `{"status":"ok","version":"2.58.234"}` |
| Repo | `56e2450d2`, clean | HEAD `56e2450d2`, dirty 0, `APP_VERSION=2.58.234` |
| ACL: built-in / custom | 4 / 0 | **4** (`admin`, `local_admin`, `moderator`, `user`), **0** |
| ACL: admins / chat-admin | 3 / 1 | **3** / **1** |
| Custom access-wildcard | 0 | **0** (`permissions::text like '%"*"%'` = 0) |
| `bot_settings` | без изменений | 548 строк, md5 `9a9538b00fede9fbc033742fdbea4ae9` (pre==post) |
| Disk | достаточно | avail `62 314 479 616 B` (38%) |
| Предыдущий manifest | 2.58.234 | совпал (`previous_sha` доказуем) |

## 3. Pre-deploy backup (SQLite; PG backup/DDL не требовались)

| Параметр | Значение |
|---|---|
| Файл | `/var/www/admin_bot/backups/predeploy-258235-20261122T105410Z.db` |
| Размер | **5 154 025 472 B** |
| sha256 | `73b679e7b95ead70bdb86092615b4a104bca842e5313f41a53f7c42fe7875c5b` |
| Integrity | `quick_check=ok`; `user_version=48`; pages 1 258 307 × 4096 |
| Метод | SQLite backup API из `file:local_database.db?mode=ro` + `query_only=ON`, 14.6 s, owner `adminbot:adminbot` |
| PG | **не выполнялся** (schema/DDL не меняются) |

## 4. Порядок выката

1. Гейты §2 → backup §3 → `git fetch --prune origin`; `origin/release/exp-e-trunc-lag-2.58.235` = `f4ad6902f…`.
2. `git checkout -B release/exp-e-trunc-lag-2.58.235 f4ad6902f` (под `adminbot`); HEAD, `APP_VERSION=2.58.235`,
   dirty 0, product-diff к content tip = 0.
3. `tools/release_manifest.py --deployer devops-258235` → manifest §1, **до** restart.
4. `systemctl restart admin_bot` 10:56:22Z, rc=0; health 2.58.235 через 4 s.
5. Startup: `migrations: start | current user_version=48 | pending=[]`; DDL нет.

## 5. Postdeploy: health / schema / journal / bytes

| Проверка | Результат |
|---|---|
| Local `127.0.0.1:8000/healthz` | **200** `{"status":"ok","version":"2.58.235"}` |
| Public `https://admin-bot.duckdns.org/healthz` | **200**, 2.58.235 |
| SQLite | `user_version=48`; 130 таблиц; `schema_migrations` 37 / max 48; `pending=[]`; DDL 0 |
| `NRestarts` / процессы | **0**; 1 `bot.py`; stray/orphan процессов 0 |
| Journal (окно рестарта) | 199 строк: **0 Traceback, 0 ERROR, 0 CRITICAL**, 0 `truncated_reasoning`, 0 `semantic batch failed` |
| `/web/app.js` | 2 599 726 B, sha256 `55acf5b6…` = git-блоб, local==public |
| `/web/static/app.css` | 525 822 B, sha256 `ba6e02a8…` = git-блоб, local==public |
| `/web/index.html` | 1 495 499 B local==public, git-блоб 1 495 625 B, 18× `v=2.58.235`, 0× `2.58.234` |

## 6. Auth boundary (read-only; positive writes не выполнялись)

| Endpoint | local | public |
|---|---|---|
| `GET /api/roles` | **401** | **401** |
| `GET /api/roles/tree` | **401** | **401** |
| `GET /api/admins` | **401** | **401** |
| `GET /api/access/audit` | **401** | **401** |
| `POST /api/admins` (body `{}`) | **401** | **401** |

ACL-данные pre==post: `bot_roles` md5 `ec7cdbbb…`, `bot_admins` `ee13edfe…`, `chat_admins` `31d503dd…`,
`bot_settings` `9a9538b0…`. Положительных ACL-записей не создавалось.

## 7. Experience counters и bounded lag (baseline → after)

Baseline — последний **pre-deploy** job `03e5e5d3` (10:54:47Z). After — первый **post-deploy**
attempt `4f63b7b8` (создан 11:11:26Z; lag измерен 11:26:27Z, строка обновлена 11:29:00Z).

| Метрика | Baseline | After | Δ |
|---|---:|---:|---:|
| `semantic_lag.rows` | 2 049 066 | **2 048 637** | **−429** |
| `pending_rows` | 11 120 | 11 060 | −60 |
| `semantic_cursor:-1002661910336` | 43 064 | **43 476** | **+412** |
| `semantic_cursor:-1004482340693` | 2 415 118 | **2 415 985** | **+867** |
| `semantic_watermark` | 2 426 259 | 2 426 302 | +43 |
| `semantic_fresh_lanes` | 0 | **2** | fresh-полоса активна |
| `deferred_chats` / `truncated_chats` | 0 / 0 | 2 / 2 | обрезка сохраняется |
| `next_retry_at` | — | 11:41:27Z | отложенный повтор |

- Inflow за окно: `smart_messages` 2 104 031 → 2 104 076 (**+45**, только приток); **потери данных нет**.
- `semantic_batches_run` / `semantic_throughput_rows` в payload **не записаны**: attempt 1 не дошёл до
  терминала и был перевзят (§8). Фактический прогресс доказуем durable-курсорами (+412/+867).
- Lag снизился на 429 строк при продолжающемся притоке. **Дренаж 2M-хвоста не заявляется.**

## 8. Material finding (не rollback-триггер): catch-up attempt → `worker_lost`

- Job `4f63b7b8`: created 11:11:26Z, `max_attempts=3`, attempt 1 шёл ~17.5 мин (heartbeat обновлялся
  до 11:27:13Z), затем строка стала **`status=queued, attempt=2, reason_code=worker_lost`**,
  `error_code=null`, `finished_at=null`. Курсоры, забронированные до этого, **сохранились**.
- Тик 11:24:47Z нового job не создал (coalescing в активный).
- Причина: catch-up бюджет 600 с + truncation-ретраи (до 3 вызовов × 90 с на батч) выводят прогон за
  окно lease/heartbeat watchdog'а. Точный внутренний механизм (lease vs. выход корутины) — **RFL**,
  диагностика за Builder, не DevOps.
- Truncation **не устранена** повышением бюджета: журнал фиксирует
  `semantic batch truncated | rows=119 | budget=4608→8192 | attempt=1..3 | kind=truncated_reasoning | finish_reason=length`
  — **9 раз** за 41 мин. При этом `semantic batch failed` = **0** (в 2.58.234 было 216 за 57 ч):
  новая ветка обрабатывает обрезку контролируемым retry, без шторма падений.
- Прочие ERROR в окне: 2 Traceback `services/initiative_observer._evaluate_window` (timeout, файл **не
  входит** в diff релиза), 2 `anticliche` wikipedia `sources_unavailable`, 3 routine `INCIDENT`
  (`level=ERROR`, mca16). К релизу не относятся.

## 9. Disk / гигиена production

| Проверка | Факт |
|---|---|
| `disk cleanup --apply` | `deleted=1 bytes_freed=5 100 331 008` (`predeploy-258233`), `skipped=0 errors=0` |
| Deploy-пул | **keep=2**: `predeploy-258235-…db` + `predeploy-258234-…db` |
| Свободно | 62 314 479 616 B → **62 264 111 104 B** (38%) |
| Свои временные артефакты | не создавались вне backup; `/tmp`-скрипты/логи удалены; orphan-процессов 0 |

## 10. Rollback

Не выполнялся и не требовался: health/identity/schema/journal-гейты зелёные, потери данных нет,
курсоры монотонны. Code-only откат `56e2450d2` остаётся доступен; `semantic_fresh` старым кодом
игнорируется, история/таблицы не менялись, `dedup_key` защищает повторы.

## 11. RFL

1. `semantic_batches_run` / `semantic_throughput_rows` терминально не зафиксированы: attempt 1 перевзят
   watchdog'ом до завершения. 2–3 завершённых post-deploy прохода в bounded-окно (≤40 мин) не наблюдались.
2. Truncation на 8192 и на уменьшенных окнах сохраняется у реального провайдера (rows=119) — E-TRUNC
   бюджетная часть механику отработала (4608→8192, 3 попытки), но исходную обрезку не снимает.
3. Точная причина `worker_lost` (lease watchdog vs. завершение корутины) не установлена.
4. Archive re-anchor для чата без `archive_start` не выполнялся (как в ревью).
5. Полный `integrity_check` 5.15 GB копии не выполнялся (`quick_check=ok`).
6. SSH: 5 последовательных успешных коннектов (recon, основной, bounded lag, 2 коротких чтения статуса
   job'а); неуспешных auth, параллельных сессий и ретраев не было, fail2ban не срабатывал.

## 12. Ограничения evidence

Числа лага/курсоров сняты из payload `task_jobs` (read-only SQLite, `query_only=ON`); тексты сообщений,
персональные данные, ключи и DSN не читались и не печатались. Значения `bot_settings`/ролей сравнивались
только по md5. Реакция модели на 8192 зафиксирована по журнальным кодам, без вывода содержимого ответов.
