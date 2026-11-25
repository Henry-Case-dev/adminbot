# EXP-E-LAG-01 — live lag check (production 2.58.244, 25.11.2026)

- **Роль:** DevOps, **read-only измерение**. Никаких записей в БД/настройки/код, рестартов, миграций, деплоя,
  копий прод-БД, LLM-вызовов из замера. Тексты сообщений и персональные данные не читались (только id/чаты/
  timestamps/счётчики/коды).
- **Хост:** `192.255.209.205` (`vps159032-gqg`), `/var/www/admin_bot`, unit `admin_bot`.
- **Релиз:** **2.58.244** `5621bda8dd302c19fa7cda29d84c8541c5d2304a` (совпадает с `.deploy/release.json`,
  `deployed_at=2026-11-24T19:54:20Z`, предыдущий `10f7c0f5e`/2.58.243), checkout чистый.
- **Сессия измерений:** `2026-11-25T04:45:03Z → 05:04:50Z`; два снимка в одном SSH-сеансе с интервалом
  **330 с** (`04:54:16Z` → `04:59:46Z`), плюс durable-история 24 ч и журнал 24 ч.
- **Соединения (честно):** 1 recon + 2 прогона измерений (первый прогон прерван моей ошибкой схемы — см. §7) +
  2 короткие диагностические дочитки. Ни одной неуспешной аутентификации, ни одного параллельного коннекта,
  ни одного фонового поллера/процесса на хосте.

```json
{
  "row": "EXP-E-LAG-01",
  "epic": "SMART-EXECUTION-RELIABILITY-01 (amendment §B, source L00037)",
  "kind": "live_measurement_readonly",
  "host": "192.255.209.205",
  "observed": {
    "version": "2.58.244",
    "sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
    "release_json": {"deployed_at": "2026-11-24T19:54:20Z", "deployer": "devops-2.58.244",
                     "previous_sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6", "previous_version": "2.58.243"},
    "git_head": "5621bda8dd302c19fa7cda29d84c8541c5d2304a", "git_dirty_lines": 0,
    "unit": {"ActiveState": "active", "SubState": "running", "NRestarts": 0,
             "ExecMainStartTimestamp": "2026-11-24T19:54:22Z", "MainPID": 3966603,
             "MemoryCurrent_bytes": 2580439040, "bot_procs": 1},
    "health": {"https_127_0_0_1_443": "no TLS answer (curl 000)",
               "https_public_443_from_internet": "no answer (curl 000)",
               "http_127_0_0_1_80_healthz": "308 redirect",
               "note": "/healthz с HTTP 200 в этом сеансе не наблюдался; identity доказана release.json + git HEAD + systemd, а не health-эндпоинтом"},
    "host_disk": {"df": "/dev/vda1 99G 45G 49G 48% /",
                  "db": 6117117952, "db_wal": 13900912, "db_shm": 65536},
    "schema": {"user_version": 48, "tables": 130}
  },
  "window": {"snapA": "2026-11-25T04:54:16Z", "snapB": "2026-11-25T04:59:46Z", "seconds": 330,
             "same_connection": true},
  "snapshots": {
    "A": {"lag_rows_recomputed": 2033541, "main_chat_rows_after_cursor": 2033459,
          "second_chat_rows_after_cursor": 82, "pending_rows_stored": 0,
          "cursor_main": 61836, "cursor_second": 2432481,
          "smart_messages": {"n": 2112992, "max_id": 2435220, "max_ts": 1795582412},
          "latest_job": "38d5568189ce4bdaa7098cd3b9b50792", "latest_job_status": "completed"},
    "B": {"lag_rows_recomputed": 2033541, "main_chat_rows_after_cursor": 2033459,
          "second_chat_rows_after_cursor": 82, "pending_rows_stored": 0,
          "cursor_main": 61836, "cursor_second": 2432481,
          "smart_messages": {"n": 2112992, "max_id": 2435220, "max_ts": 1795582412},
          "latest_job": "38d5568189ce4bdaa7098cd3b9b50792", "latest_job_status": "completed"},
    "delta_in_window": {"lag_rows": 0, "cursor_main": 0, "cursor_fresh": 0, "pending": 0,
                        "jobs_created": 0, "messages_arrived": 0}
  },
  "lag": {
    "instrument": "honest COUNT(id > cursor) per chat; для main chat — tail до fresh-boundary + fresh после fresh-курсора (та же формула, что в _measure_semantic_lag 2.58.244)",
    "total_rows": 2033541,
    "main_chat": {"chat_id": -1002661910336, "cursor": 61836, "tail_rows_before_boundary": 2028595,
                  "fresh_boundary": 2426279, "fresh_cursor": 2429589, "fresh_rows_after_cursor": 4864,
                  "rows": 2033459, "chat_rows": 2098299, "max_id": 2435220,
                  "oldest_ts": 1670419898, "oldest_utc": "2022-12-07T13:31:38Z",
                  "oldest_age_s": 125162558, "in_backoff": false,
                  "retry_at": 1795521088, "retry_at_utc": "2026-11-24T11:51:28Z"},
    "second_chat": {"chat_id": -1004482340693, "cursor": 2432481, "rows": 82,
                    "oldest_ts": 1795522211, "oldest_utc": "2026-11-24T12:10:11Z"},
    "other_chats": {"1313107079": 0, "5885953495": 0},
    "pending":{"rows": 0, "chats": 0, "note": "durable semantic_pending пуст"},
    "actionable_rows": 0,
    "rows_after_watermark": 2721,
    "watermark": 2432499,
    "job_time_snapshot_11_36Z": {"rows": 2030824, "worst_cursor": 61836, "worst_max_id": 2432503,
                                  "age_seconds": 125100290, "partial": false, "failed_chats": 0}
  },
  "throughput": {
    "last_24h": {"jobs": 7, "rows_processed": 7876, "batches": 77, "catch_up_runs": 7,
                 "cursor_main_delta": 6583, "cursor_main_first": 55253, "cursor_main_last": 61836,
                 "watermark_delta": 718, "watermark_first": 2431781, "watermark_last": 2432499,
                 "inflow_rows_timestamp": 3876, "net_lag_change_within_24h": -7247,
                 "stage_status": {"partial": 7, "completed": 0, "unavailable": 0},
                 "job_status": {"completed": 7, "failed": 0}},
    "last_1h": {"throughput_rows": 0, "jobs": 0, "inflow_rows": 93},
    "last_10m": {"throughput_rows": 0, "jobs": 0, "inflow_rows": 46},
    "stall": {"last_job_created": "2026-11-24T11:36:19Z", "last_job_finished": "2026-11-24T11:40:40Z",
              "stall_seconds_at_05:04:50Z": 62911, "stall_hours": 17.48,
              "throughput_during_stall": 0, "watermark_during_stall": 0},
    "long_run_trend": {"from": "2026-11-22T13:27:39Z", "lag_then": 2048070,
                       "to": "2026-11-24T11:36:19Z", "lag_now_instrument": 2030824,
                       "delta": -17246, "hours": 46.14, "net_per_day": -8970,
                       "cursor_main_then": 43976, "cursor_main_now": 61836,
                       "cursor_delta": 17860}
  },
  "truncation_24h": {
    "counters_sum": {"semantic_truncated": 12, "semantic_truncated_recovered": 10,
                     "semantic_truncated_retries": 11, "semantic_llm_unavailable": 0,
                     "semantic_parse_invalid": 6, "semantic_write_failures": 0,
                     "semantic_budget_exhausted": 1},
    "durable_last_job": {"-1002661910336": {"count": 67, "rows": 102, "budget_rows": 120,
                                            "reason": "truncated_reasoning", "last_at": 1795520188},
                         "-1004482340693": {"count": 59, "rows": 8,
                                            "reason": "truncated_reasoning", "last_at": 1795516588}},
    "journal_24h": {"semantic batch truncated": 12, "truncated_reasoning": 35,
                    "finish_reason=length": 80, "semantic batch failed": 0,
                    "semantic parse invalid": 6, "worker_lost": 0, "attempts_exhausted": 0,
                    "ERROR": 14, "Traceback": 33, "status=402": 0, "status=429": 0,
                    "status=503": 0, "LLM request OK": 519, "[mca16]": 25,
                    "journal_lines": 87093},
    "shape": "внутри батча две попытки (4608 → 8192), затем durable row_limit/attempts + backoff; вечного повтора одного окна нет"
  },
  "stuck_job_check": {
    "nonterminal_jobs": [],
    "experience_review_by_status": {"completed": 941, "failed": 2, "interrupted": 1},
    "retry_state": {"-1002661910336": {"attempts": 1, "retry_at": 1795521088,
                                       "reason": "parse:json_error",
                                       "note": "retry_at в прошлом с 2026-11-24T11:51:28Z"}},
    "scheduler_alive": {"intent_heartbeat_liveness_hb_age_s": 24,
                        "initiative.observe_jobs_24h": 2876,
                        "last_job_any_kind": "initiative.observe @ 2026-11-25T05:04:26Z",
                        "conclusion": "MemoryMaintenance/APScheduler живы; встал именно experience.review"},
    "effective_gate": {"memory.experience_learning_enabled": "true",
                       "memory.experience_review_cadence": "daily"},
    "starvation": "НЕ «застрял в backoff»: backoff истёк 17.5 ч назад; проход не был поставлен вовсе"
  },
  "verdict": "NOT_CONVERGING",
  "blockers": [
    "Планировщик не ставит проход: semantic_backlog() на живом payload даёт rows=0/chats=0 и due_at=0 (pending пуст; semantic_lag.actionable_rows=0 из-за backoff на момент замера; next_retry_at пересчитывается только для будущих retry_at) → tick возвращает not_due, лаг 2 033 541 не планируется",
    "Единственный оставшийся путь — суточная каденция: следующий проход не раньше 2026-11-25T11:40:40Z (86400 с от последнего finished), один bounded-проход ~1.4–2.7 тыс. строк при притоке ~3.9 тыс./сут",
    "2 033 541 строк при 2 700 строк/сут ≈ 753 сут до нуля даже без притока"
  ],
  "verdict_caveat": "LLM-провайдер не был причиной остановки: semantic_llm_unavailable=0 за 24 ч, 519 «LLM request OK», 0×402/429/503 — поэтому вердикт NOT_CONVERGING, а не INCONCLUSIVE",
  "row_state_recommendation": "остаётся REVIEW; REVIEW → VERIFIED невозможен на этом замере",
  "safety": {"writes": 0, "restarts": 0, "deploy": false, "db_copied": false,
             "prod_temp_files": 0, "background_processes_left": 0,
             "message_texts_read": false, "secrets_printed": false}
}
```

## 1. Что именно измерено и чем

| Показатель | Значение | Источник |
|---|---|---|
| Версия/SHA | 2.58.244 / `5621bda8d` | `.deploy/release.json`, `git rev-parse HEAD` |
| Unit | active/running, `NRestarts=0`, старт `2026-11-24T19:54:22Z` | `systemctl show` |
| Измеренное отставание (честный COUNT) | **2 033 541** строк | мой пересчёт по данным, формула `_measure_semantic_lag` |
| Из них main-чат | 2 033 459 = tail 2 028 595 (до fresh-boundary) + fresh 4 864 | `smart_messages` + payload `semantic_fresh` |
| Курсор main-чата | **61 836** (было 43 064 на 22.11) | payload `semantic_cursor:-1002661910336` |
| Fresh-полоса | boundary 2 426 279, cursor 2 429 589 | payload `semantic_fresh` |
| `semantic_pending` (durable) | **0 строк / 0 чатов** | payload последнего job |
| Вторая полоса измерения | `pending=0` vs `lag=2 033 541` | оба поля в одном payload |
| Возраст самой старой необработанной | `2022-12-07T13:31:38Z`, 125 162 558 с ≈ **1 448.6 сут** | `COUNT/MIN(timestamp)` |
| Приток 24 ч / 1 ч / 10 мин | 3 876 / 93 / 46 строк | `smart_messages.timestamp` |
| Обработано за 24 ч | **7 876** строк, 77 батчей, 7 проходов (все `partial`) | payload `counters` 7 job'ов |
| Обработано за последние 17.5 ч | **0** | 0 новых job'ов после `11:36:19Z` |

Сходимость внутри 24 ч: курсор main-чата `55 253 → 61 836` (**+6 583**), измеренный лаг `2 038 071 → 2 030 824`
(**−7 247**), приток 3 876. Первые два числа не сводятся тождеством (разница ≈3.2 тыс.) — это ограничение
приборов (лаг включает необработанные undiscovered-строки, курсор двигается только валидным контентом),
поэтому оба числа приведены как есть, без подгонки.

## 2. Динамика внутри окна наблюдения (главный ответ на «сходится ли»)

Два снимка в одном сеансе, интервал 330 с:

| Метрика | 04:54:16Z | 04:59:46Z | Δ |
|---|---:|---:|---:|
| lag_rows (пересчёт) | 2 033 541 | 2 033 541 | **0** |
| cursor main | 61 836 | 61 836 | 0 |
| cursor fresh-полосы | 2 429 589 | 2 429 589 | 0 |
| pending | 0 | 0 | 0 |
| новых job'ов | — | — | **0** |
| новых сообщений (`n`, `max_id`) | 2 112 992 / 2 435 220 | 2 112 992 / 2 435 220 | 0 |

За окно не выполнилось ни одного прохода: лаг не уменьшился ни на строку.

## 3. Почему проходов нет (проверенная причина, не догадка)

1. Факт: `experience.review` не создавался **62 911 с** (17.5 ч), последний — `2026-11-24T11:36:19Z`,
   завершён `11:40:40Z`. За те же сутки других job'ов создано 5 800+ (`initiative.observe` — 2 876, последний
   24 с назад), `intent_heartbeat_liveness` обновлён 24 с назад ⇒ **планировщик жив**, встал именно semantic-проход.
2. Факт: незавершённых job'ов нет (`nonterminal_jobs = []`), т.е. singleflight `running` не держит.
3. Факт: эффективные настройки — `memory.experience_learning_enabled=true`, `cadence="daily"`.
4. Код 2.58.244 (`5621bda8dd…:services/mca_experience_jobs.py`, `semantic_backlog()`/`tick_experience_review()`):
   при непустом `semantic_pending` проход ставится сразу, иначе `rows = max(actionable_rows, lag_actionable_rows)`.
   На живом payload: `pending = {}` → `actionable_rows = 0`; `semantic_lag.actionable_rows = 0` (на момент замера
   единственный отстающий чат был в backoff и исключён `_deferred()`); `next_retry_at` пересчитывается **только
   для `retry_at > now`**, а `retry_at = 2026-11-24T11:51:28Z` уже в прошлом ⇒ `due_at = 0`.
   Итог: `semantic_backlog()` = `{rows: 0, chats: 0}` → tick молча возвращает `not_due` (этот статус не логируется).
5. Следствие: единственный оставшийся триггер — суточная каденция; следующий проход не раньше
   `2026-11-25T11:40:40Z`. Один bounded-проход за сутки (наблюдалось 1 378–2 700 строк) не перекрывает приток
   ~3 876 строк/сут, и уж точно не дренирует 2 033 541 строку (≈753 сут при 2 700 строк/сут и нулевом притоке).

То есть исправленный в 2.58.235/236 механизм (fresh-полоса, типизированная обрезка, durable retry, bounded
catch-up 36 батчей/600 с/120 строк) **работает на шлюзе, но не получает запусков**: head-of-line больше не
блокирует свежие события внутри прохода, однако сам проход не ставится, когда `pending` обнулился.
Свежая полоса это подтверждает: её курсор `2 429 589` отстаёт от `max_id 2 435 220` на 4 864 строки и не двигался
17.5 ч — «свежие события при отстающем хвосте» сейчас не обрабатываются вообще.

## 4. Обрезка/ошибки (для полноты картины E-TRUNC)

- 24 ч: `semantic_truncated=12`, `semantic_truncated_recovered=10` ⇒ 2 невосстановленных; `llm_unavailable=0`,
  `write_failures=0`, `budget_exhausted=1`, `parse_invalid=6`.
- Durable-состояние последнего job: main `{count: 67, rows: 102, budget_rows: 120, reason: truncated_reasoning}`,
  второй чат `{count: 59, rows: 8}`.
- Журнал 24 ч: `semantic batch truncated = 12`, `truncated_reasoning = 35`, `finish_reason=length = 80`,
  `semantic batch failed = 0`, `worker_lost = 0`, `attempts_exhausted = 0`, `ERROR = 14`, `Traceback = 33`
  (кластер `2026-11-24T05:25–07:43Z`, компоненты `anticliche_worker/pipeline`, к `[mca16]` не относятся),
  `status=402/429/503 = 0/0/0`, `LLM request OK = 519`.
- Вывод: обрезка типизирована и восстанавливается внутри прохода, вечного head-of-line блока нет;
  шторма ошибок нет. Это не причина текущей остановки.

## 5. Команды (сокращённо, секреты не печатались)

```bash
# recon (один, ConnectTimeout=15)
ssh -i <key> -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=15 root@192.255.209.205 'hostname; date -u +%FT%TZ'

# основной прогон: один SSH-сеанс, скрипт подан через stdin (base64 -d | python3 -), без файлов на хосте
# внутри: два снимка с time.sleep(330) + durable-история + журнал
systemctl show -p ActiveState -p SubState -p NRestarts -p ExecMainStartTimestamp -p MainPID -p MemoryCurrent admin_bot
git -C /var/www/admin_bot rev-parse HEAD; git status --porcelain | wc -l
curl -sk --max-time 8 https://127.0.0.1/healthz; curl -s --max-time 6 http://127.0.0.1/healthz
sqlite3     # python3 stdlib: sqlite3.connect("file:/var/www/admin_bot/local_database.db?mode=ro", uri=True); PRAGMA query_only=ON
SELECT COUNT(*),MAX(id),MIN(timestamp),MAX(timestamp) FROM smart_messages;
SELECT chat_id,COUNT(*),MIN(id),MAX(id),MIN(timestamp),MAX(timestamp) FROM smart_messages GROUP BY chat_id ORDER BY 2 DESC LIMIT 6;
SELECT job_id,status,attempt,max_attempts,reason_code,created_at,updated_at,heartbeat_at,finished_at,payload
  FROM task_jobs WHERE kind='experience.review' ORDER BY COALESCE(updated_at,created_at) DESC, rowid DESC LIMIT 1;
SELECT job_id,status,attempt,created_at,updated_at,payload FROM task_jobs
  WHERE kind='experience.review' AND created_at>=<now-86400> ORDER BY created_at ASC;          -- 7 job'ов
SELECT COUNT(*),MIN(timestamp) FROM smart_messages WHERE chat_id=? AND id>? AND id<?;            -- tail
SELECT COUNT(*),MIN(timestamp) FROM smart_messages WHERE chat_id=? AND id>?;                     -- fresh lane
SELECT COUNT(*) FROM smart_messages WHERE timestamp>=?;                                          -- приток 24ч/1ч/10м
SELECT status,COUNT(*),MAX(created_at) FROM task_jobs WHERE kind='experience.review' GROUP BY status;
SELECT job_id,status,heartbeat_at FROM task_jobs WHERE job_id='intent_heartbeat_liveness';       -- планировщик жив
SELECT kind,COUNT(*),MAX(created_at) FROM task_jobs WHERE created_at>=? GROUP BY kind;           -- другие job'ы
SELECT job_id,kind,status FROM task_jobs WHERE status IN ('queued','running','pending');         -- пусто
journalctl -u admin_bot --since '-24 hours' --no-pager -o short-iso   # streaming counts по маркерам
journalctl -u admin_bot --since '-24 hours' --no-pager | grep -F '[mca16]' | tail -12
psql "$POSTGRES_DSN" -Atc "SELECT key||'='||value FROM bot_settings WHERE key LIKE 'memory.experience%'"   # только чтение
```

Гигиена: на прод ничего не записано и не создано (скрипт шёл через stdin, без `>`-редиректов, без временных
файлов и копий БД), процессов после себя не осталось (`ppid=1` нет), `nohup`/`&` не использовались, всё
ограничено `timeout` на стороне хоста и хостовым таймаутом сессии.

## 6. Чего этот замер НЕ доказывает (честно)

1. **Какой именно silent-статус возвращает tick** (`not_due` vs `disabled` vs `running`) — в журнале эти статусы
   не пишутся, а вызвать функцию read-only без исполнения кода нельзя. Цепочка «`semantic_backlog()=0` →
   `not_due`» выведена из кода 2.58.244 и живого payload (детерминированно), но не наблюдена как строка лога.
   Снимается одним явным полем статуса в UI/healthz-диагностике — это работа Builder, не DevOps.
2. **Будет ли проход после `2026-11-25T11:40:40Z`** и сколько строк он реально заберёт — замер завершён до этого
   момента.
3. **Не восстановлены 2 обрезанных окна** из 12 за сутки: их содержимое/чат в этом замере не атрибутированы.
4. **`/healthz` с HTTP 200 не наблюдался** (443 недоступен и локально, и из интернета; :80 отдаёт 308). Это
   состояние инфраструктуры, не связанное с E-LAG; identity доказана release.json/SHA/systemd.
5. **Archive re-anchor** не выполнялся (вне scope; `EXP-E-B03-N01` остаётся nonblocking backlog).
6. Расхождение «throughput 7 876 vs Δлаг 7 247 vs приток 3 876» внутри суток не разложено по слагаемым
   (лаг считается по `id > cursor`, discovery — по watermark; часть строк учитывается дважды разными приборами).

## 7. Что было не так в первом прогоне (прозрачность)

Первый прогон (`04:45:15Z→04:50:47Z`) собрал identity/журнал, но упал на моей ошибке схемы
(`task_jobs.job_id` — TEXT PK, timestamps — INTEGER epoch; я запросил `id`/ISO). Записи не пострадали
(чтение было read-only), данные замера по БД в нём отсутствуют. Исправленный скрипт прогнан на локальной
mock-БД, затем выполнен вторым прогоном; результат второго прогона — всё в §1–§4.

## 8. Вывод по строке

- **Вердикт: NOT_CONVERGING.** За 330 с наблюдения лаг не изменился (2 033 541 → 2 033 541), проходов не было
  17.5 ч, при этом провайдер LLM здоров (`llm_unavailable=0`, 0×402/429/503), планировщик жив, ошибок-шторма нет.
- **Причина остановки установлена на уровне кода+состояния:** due-гейт `semantic_backlog()` опирается на
  `semantic_pending`/устаревший `semantic_lag.actionable_rows` и на `next_retry_at`, который после истечения
  backoff превращается в 0 ⇒ измеренный лаг 2 033 541 строку не планирует; остаётся суточная каденция,
  которая физически не может дренировать 2M-хвост.
- **REVIEW → VERIFIED невозможен.** Строка остаётся **REVIEW**.
- **Конкретный следующий триггер (для Orchestrator, не для владельца):**
  1. Builder: исправить планирование — проход должен ставиться по **измеренному** лагу (свежий COUNT или
     `semantic_lag.rows`), а истёкший `retry_at` должен давать проход, а не `not_due`; статус tick'а сделать
     наблюдаемым (устраняет и §6.1).
  2. DevOps: повторить ЭТОТ же замер (тот же артефакт-формат) не раньше чем через ≥24 ч непрерывной работы
     после исправления, с критериями: (a) лаг между двумя снимками ≥5 мин уменьшается, (b) суточный throughput
     > притока, (c) fresh-полоса не отстаёт больше чем на несколько часов, (d) 0 новых `not_due`-сталлов > 1 ч.
  3. Ближайшая контрольная точка без исправления: проход около `2026-11-25T11:40:40Z` — если после него лаг
     снова застынет на сутки, это подтверждает причину без дополнительных гипотез.
