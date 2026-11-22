# Postdeploy attempts 2.58.235 — lifecycle job `4f63b7b8` (read-only)

- **Роль:** DevOps, **read-only**. Без изменений, деплоя, LLM-вызовов и записей в БД/настройки/ACL.
- **Хост:** `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`, **2.58.235** (`f4ad6902f`).
- **Проход:** один SSH-коннект, 2026-11-22T11:44:10Z; SQLite только `file:...?mode=ro` + `query_only=ON`;
  PG — один `SELECT` по `bot_settings`/ACL-счётчикам. Тексты сообщений/персональные данные не читались.
- **Итог:** job `4f63b7b8` дошёл до **`failed` / `attempts_exhausted`** (attempt 3/3, finished 11:43:29Z);
  terminal counters **не записаны** (`COUNTERS={}`); курсоры монотонно выросли, потерь данных нет.

## 1. Состояние сервиса на момент чтения

| Параметр | Значение |
|---|---|
| Unit | `active/running`, `MainPID=3246212`, **`NRestarts=0`** |
| Процессы `bot.py` | **1** |
| `/healthz` local | `{"status":"ok","version":"2.58.235"}` |

## 2. Lifecycle job `4f63b7b8`

| Поле | Значение |
|---|---|
| `status` | **`failed`** |
| `attempt` / `max_attempts` | **3 / 3** |
| `reason_code` / `error_code` | **`attempts_exhausted`** / `attempts_exhausted` |
| `created_at` | 2026-11-22T11:11:26Z |
| `finished_at` | **2026-11-22T11:43:29Z** |
| `updated_at` / `heartbeat_at` | 11:43:49Z / 11:43:49Z |
| Длительность жизни строки | **1923 s (32 мин)** на 3 attempt |
| Terminal counters | **отсутствуют** (payload без `semantic_*` счётчиков) |

Хронология (наблюдённые точки, не непрерывный трекинг):

| Момент (UTC) | Наблюдение |
|---|---|
| 11:11:26 | attempt 1 начат; heartbeat 11:27:13 (позднее наблюдение) |
| 11:29:00 | attempt 1 → `queued`, `attempt=2`, **`reason_code=worker_lost`**, `finished_at=null` |
| 11:38:36 | строка всё ещё `queued/attempt=2`, `worker_lost` |
| 11:43:29 | attempt 3 → **`failed` / `attempts_exhausted`** |

Строка `WATCHDOG_TAKEOVER` (`event_name`, `outcome=failed`, `ts=1795347809` = 11:43:29Z) — единственная
в окне 11:29:00Z→11:44:10Z.

## 3. Heartbeat gap — уточнение механизма

| Job | status | hb | updated/finished | `hb_gap_s` |
|---|---|---|---:|---:|
| `4f63b7b8` | failed | 11:43:49 | 11:43:49 / 11:43:29 | 0 |
| `03e5e5d3` | completed | 10:54:47 | 10:55:05 (dur 18 s) | 18 |
| `f14acc00` | completed | 10:39:47 | 10:39:58 (dur 11 s) | 11 |
| `014f0a25` | completed | 10:24:47 | 10:24:57 (dur 10 s) | 10 |
| `738ea588` | completed | 10:09:47 | 10:09:56 (dur 9 s) | 9 |
| `741b7852` | completed | 09:54:47 | 09:55:06 (dur 19 s) | 19 |

Вывод по факту: `heartbeat_at` у этого kind **не обновляется периодически** (у всех завершённых
`hb_gap_s == duration`), поэтому `worker_lost` **не является heartbeat-таймаутом**. Это потеря
worker'а на уровне in-process registry/watchdog. Точный триггер (завершение корутины без terminal-write
vs. отмена watchdog'ом) в этом проходе не установлен — **RFL**, диагностика за Builder.

## 4. Counters

`COUNTERS={}` — в payload отсутствуют **все** счётчики (`semantic_batches_run`, `semantic_throughput_rows`,
`semantic_selected`, `semantic_extracted`, `semantic_candidates`, `semantic_truncated`, `semantic_llm_unavailable`
и прочие). Причина наблюдаемая: job ни разу не дошёл до ветки персиста счётчиков (все 3 attempt
завершены watchdog'ом/исчерпанием), поэтому persistent counters не сформированы.

Следовательно, приёмочные счётчики (`batches_run>0`, `throughput_rows>0`) **не доказаны**; единственное
твёрдое доказательство прогресса — durable-курсоры и измеренный lag.

## 5. Truncation / window state (окно 11:29:00Z→11:44:10Z)

| Метрика | Значение |
|---|---|
| `semantic batch truncated` | **4** |
| `semantic batch failed` | **0** |
| Форма событий | `rows=116 | budget=4608 | attempt=1`, `rows=116 | budget=8192 | attempt=2`, `rows=116 | budget=8192 | attempt=3`, `rows=119 | budget=8192 | attempt=3` |
| `kind` / `finish_reason` | `truncated_reasoning` / **`length`** |

Бюджет 4608→8192 отрабатывает (E-TRUNC механика), но обрезка у провайдера **сохраняется**.
`semantic_fresh_lanes=2`, `deferred_chats=2`, `truncated_chats=2`, `next_retry_at=11:41:27Z` (в прогрессе
на 11:41:27Z), т.е. fresh-полоса активна, чаты отложены на повтор.

## 6. Lag / курсоры / pending (before → after)

Baseline — последний **pre-deploy** job `03e5e5d3` (10:54:47Z); after — прогресс-снимок
`ts=11:41:27Z` (1795347687), записанный в строку failed-job.

| Метрика | Before | After | Δ |
|---|---:|---:|---:|
| `semantic_lag.rows` | 2 049 066 | **2 048 577** | **−489** |
| `pending_rows` | 11 120 | 11 060 | −60 |
| `semantic_watermark` | 2 426 259 | 2 426 305 | +46 |
| `semantic_cursor:-1002661910336` | 43 064 | **43 529** | **+465** |
| `semantic_cursor:-1004482340693` | 2 415 118 | **2 415 993** | **+875** |
| `worst_rows` (главный чат) | 2 047 347 | 2 046 903 | −444 |
| `oldest_ts` / `age_seconds` | 1 670 419 898 | 1 670 419 898 / 124 927 789 s | без изменений |

Интерпретация: **−489 строк при продолжающемся притоке** (см. §7) — реальный, но малый спад; 2M-хвост
не дренирован и **нулём не подменяется**. `actionable_rows=0`/`actionable_chats=0` — планировщик видит
только отложенные чаты и `next_retry_at`.

## 7. Данные / потери

| Таблица | Before deploy | Сейчас | Комментарий |
|---|---:|---:|---|
| `smart_messages` | 2 104 031 | **2 104 079** | +48 — только приток, удалений нет |
| `task_jobs` | 57 977 | 58 023 | +46 (включая retry-строки) |
| `mca_events` | 491 638 | 492 425 | монотонный рост телеметрии |
| `smart_archive_facts` | 0 | **0** | было 0 и до деплоя — не потеря |
| `memory_lessons` | — | **n/a** | таблицы с таким именем нет в схеме (не удаление) |
| `user_version` / таблиц | 48 / 130 | **48 / 130** | DDL 0 |
| `schema_migrations` | 37 / max 48 | 37 / max 48 | без изменений |

## 8. Journal (counts only, окно 11:29:00Z→11:44:10Z)

| Паттерн | Count |
|---|---:|
| Строк всего | 768 |
| `worker_lost` | **1** (`WATCHDOG_TAKEOVER`, 11:43:29Z, `outcome=failed`) |
| `heartbeat` (упоминания) | 54 |
| `semantic batch truncated` | 4 |
| `semantic batch failed` | 0 |
| `Traceback` | 1 (`services/initiative_observer.py`, вне diff релиза) |
| `ERROR` | 3 |

## 9. ACL (read-only, без positive writes)

| Проверка | Результат |
|---|---|
| `GET /api/roles`, `GET /api/admins` | **401** / **401** |
| `bot_roles` built-in / custom | **4** / **0** |
| `bot_admins` / `chat_admins` | **3** / **1** |
| `md5_bot_settings` | `9a9538b00fede9fbc033742fdbea4ae9` — совпадает с pre-deploy |

Записей в ACL/настройки не производилось.

## 10. Вывод

1. **Деплой 2.58.235 технически здоров:** 2.58.235 live, `NRestarts=0`, 1 процесс, health 200, schema 48, DDL 0.
2. **Функционально job не завершается:** 3 attempt → `worker_lost` → **`attempts_exhausted`** за 32 мин;
   terminal counters отсутствуют; приёмочные `batches_run`/`throughput_rows` не доказаны.
3. **Прогресс реален, но мал:** курсоры +465/+875, lag **−489** при притоке; fresh-полоса активна;
   truncation на 8192 сохраняется (`finish_reason=length`).
4. **Потерь данных нет;** ACL/настройки неизменны; orphan-процессов нет.
5. Это **не** DevOps-дефект и **не** rollback-триггер (health/identity/schema/data зелёные; откат вернул бы
   замороженные курсоры). Требуется продуктовая диагностика Builder: согласование длительности catch-up
   прогона с lease/watchdog и персист счётчиков до terminal-перехода.

## 11. Ограничения

- Один SSH-коннект (правила fail2ban); `progress_at`/`next_retry_at` присутствуют в схеме `task_jobs`
  (колонки подтверждены), но их значения в этом проходе не снимались.
- Хронология attempt 1→3 восстановлена по двум наблюдённым точкам (11:29:00, 11:38:36, 11:43:29),
  а не непрерывным трекингом.
- Полные тексты журнальных строк не сохранялись: только counts и категории.
- `semantic_*` counters не существуют в payload, поэтому «нулевой throughput» не утверждается —
  утверждается отсутствие счётчиков и наличие курсорного прогресса.
