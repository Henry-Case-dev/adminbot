# Postdeploy passes 2.58.236 — read-only (B03 validation)

- **Роль:** DevOps, **read-only**. Без изменений, деплоя, LLM-вызовов и записей в БД/настройки/ACL.
- **Хост:** `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`, **2.58.236** (`e0cc93246`).
- **Сеанс:** один SSH-коннект, 2026-11-22T13:02:06Z → 13:42:08Z; SQLite `mode=ro` + `query_only=ON`;
  PG — один `SELECT` ACL/`bot_settings`. Тексты сообщений и персональные данные не читались.
- **Итог:** два пост-деплойных прохода **completed** attempt 1/3 (83 s и 105 s) с **непустыми counters**,
  без `worker_lost`/`attempts_exhausted`; heartbeat обновляется **в середине** прогона; throughput
  растёт (60 → 327 строк), lag −331; truncation контролируется уменьшением `row_limit` (57/4).

## 1. Состояние сервиса

| Параметр | Значение |
|---|---|
| Unit | active/running, `MainPID=3268472`, `NRestarts=0` |
| `/healthz` | `{"status":"ok","version":"2.58.236"}` |
| Процессы `bot.py` | 1 |

## 2. Job lifecycle после деплоя

| Job | created | finished | dur | status | attempt | reason | hb | progress |
|---|---|---|---|---:|---|---|---|---|
| `3088fc64` | 12:55:54Z | 12:57:17Z | **83 s** | **completed** | 1/3 | — | 12:57:16Z | 12:57:17Z |
| `a448bdea` | 13:25:54Z | 13:27:39Z | **105 s** | **completed** | 1/3 | — | 13:27:39Z | 13:27:39Z |

`worker_lost` и `attempts_exhausted` в журнале за 12:57:17→13:42:08 — **0 / 0**.

**Heartbeat (B03):** для `a448bdea` при `status=running` зафиксировано продвижение
**13:26:04Z → 13:27:06Z** (`HB_ADVANCE delta_s=62`) до финиша 13:27:39Z, т.е. heartbeat пишется
**в процессе** прогона, а не только в terminal-точке (в 2.58.235 `hb_gap == duration` у всех завершённых).
Оба прогона короткие (<2 мин), поэтому поведение на прогоне длиннее lease напрямую не проверено — RFL.

## 3. Counters по проходам (`payload.counters`, вложенный объект)

| Ключ | `3088fc64` | `a448bdea` | Σ |
|---|---:|---:|---:|
| `semantic_batches_run` | 3 | **5** | **8** |
| `semantic_throughput_rows` | 60 | **327** | **387** |
| `semantic_selected` | 177 | 494 | 671 |
| `semantic_extracted` | 11 | 28 | 39 |
| `semantic_candidates` | 3 | 16 | 19 |
| `semantic_truncated` | 2 | 2 | 4 |
| `semantic_truncated_retries` | 1 | 1 | 2 |
| `semantic_llm_unavailable` | 0 | 0 | **0** |
| `semantic_fresh_rows` | 24 | 83 | 107 |
| `semantic_fresh_batches` | 1 | 1 | 2 |
| `semantic_write_failures` | 0 | 0 | **0** |
| `semantic_chats_deferred` / `catch_up_runs` | 2 / 1 | 2 / 1 | — |

`COUNTERS={}` **не наблюдался**: оба прохода имеют полный набор durable-счётчиков.

## 4. Truncation / окно

| Параметр | Факт |
|---|---|
| Формы журнала (на проход) | `rows=120 | budget=4608 | attempt=1`, `rows=120 | budget=8192 | attempt=2` |
| `finish_reason` / `kind` | `length` / `truncated_reasoning` |
| `semantic_truncation` | `‑1002661910336: {budget_rows:120, count:7, rows:113}`, `‑1004482340693: {budget_rows:7, count:7, rows:7}` |
| `semantic_retry` | `‑1002661910336: {attempts:1, row_limit:57, retry_at:13:40:55Z}`, `‑1004482340693: {attempts:1, row_limit:4, retry_at:13:40:55Z}` |
| Вывод | «вечного 120@8192» нет: внутри прохода ровно 2 попытки (4608→8192), затем чат откладывается с **уменьшенным** `row_limit` (было 54/6 → стало 57/4) и backoff |

`semantic_fresh`: `‑1002661910336 {boundary: 2426279, cursor: 2426534}` (fresh-полоса двигается),
`‑1004482340693 {boundary: 2426258, cursor: 2426258}` (догнан), `fresh_lanes=2` в прогрессе.

## 5. Throughput / lag / курсоры

| Метрика | Baseline (12:55:55Z) | After (13:27:39Z) | Δ |
|---|---:|---:|---:|
| `semantic_lag.rows` | 2 048 401 | **2 048 070** | **−331** |
| `pending_rows` | 10 941 | **10 614** | −327 |
| `worst_rows` (главный чат) | 2 046 806 | 2 046 454 | −352 |
| `semantic_cursor:-1002661910336` | 43 682 | **43 976** | **+294** |
| `semantic_cursor:-1004482340693` | 2 417 014 | **2 417 047** | **+33** |
| `semantic_watermark` | 2 426 451 | 2 426 534 | +83 |
| `oldest_ts` / `age_seconds` | 1 670 419 898 | 1 670 419 898 / 124 934 057 s | без изменений |

**Сходимость (жёсткая):**
- `3088fc64`: `throughput_rows=60` = 55 (main) + 5 (second).
- `a448bdea`: `throughput_rows=327` = **сумма дельт курсоров за интервал 294 + 33 = 327**.
- `pending` −327 совпадает с throughput второго прохода.

Lag-снимки (`semantic_lag.ts`) привязаны к началу прохода, поэтому −331 включает приток за окно;
направление и масштаб совпадают с курсорным прогрессом. 2M-хвост **не дренирован**, нулём не подменяется.

## 6. Данные / ACL

| Проверка | Факт |
|---|---|
| `smart_messages` | 2 104 228 (12:57) → **2 104 312** (+84 — только приток) |
| `task_jobs` / `mca_events` | 58 160 → 58 208 / 493 623 → 494 733 (монотонно) |
| `experience.review` по статусам | completed **900**, failed 2, interrupted 1 (failed — исторические, включая `4f63b7b8`) |
| schema | `user_version=48`, 130 таблиц, migrations 37/48 |
| ACL | `GET /api/roles` / `GET /api/admins` → **401**; 4 built-in / 0 custom / 3 admins / 1 chat-admin; `md5_bot_settings` неизменён |
| Positive ACL writes | **0** |

## 7. Journal (counts, 12:57:17Z→13:42:08Z)

| Паттерн | Count |
|---|---:|
| Строк | 3 006 |
| `worker_lost` | **0** |
| `attempts_exhausted` | **0** |
| `semantic batch truncated` | 2 |
| `semantic batch failed` | **0** |
| `Traceback` | **1** (класс не снят в этом проходе — ограничение одного коннекта) |
| `ERROR` | **0** |

## 8. Вывод

1. **B03 работает на наблюдаемых проходах:** terminal-проходы завершаются `completed`, counters
   сохраняются и непустые, heartbeat обновляется в середине прогона, `worker_lost`/`attempts_exhausted` нет.
2. **Throughput вырос:** 60 → 327 строк за проход (батчи 3 → 5); сумма дельт курсоров совпадает со
   `semantic_throughput_rows` — счётчики не декоративные.
3. **Truncation на 8192 сохраняется** (`rows=120`, `finish_reason=length`), но ограничена двумя попытками
   за проход и уменьшением `row_limit` (57/4) с backoff — вечного повтора одного окна нет.
4. **Потерь данных нет**, ACL/настройки неизменны. Rollback не показан.

## 9. Ограничения / RFL

1. Собрано **2** завершённых прохода (в пределах запрошенных 2–3); третий ожидался после `retry_at=13:40:55Z`,
   но за оставшееся окно (до 13:42:08Z) новый job не создан.
2. Прогоны короткие (83 и 105 s) — поведение heartbeat на прогоне длиннее lease не проверено.
3. Персист counters на terminal `failed`/`worker_lost` по-прежнему не наблюдался (событий не было).
4. `Traceback=1` не классифицирован (один коннект, журнал только counts); `ERROR=0`.
5. Расхождение lag-снимка (−331) и курсорного прогресса (+327) объясняется меткой времени `semantic_lag.ts`
   (начало прохода) и притоком; точная атрибуция не выполнялась.
6. Archive re-anchor не выполнялся; `EXP-E-B03-N01` остаётся nonblocking backlog.
