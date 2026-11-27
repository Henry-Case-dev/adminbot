# LVS live evidence на deployed 2.58.257 (`9516c9125`) — 2026-11-27

Живой доказательный проход по остатку строк `LLM-VISION-SCHEDULER-P0` (12 `NEEDS_EVIDENCE` + `LVS-OUT-05` PENDING) после привязки 22 строк к `c8cf54c1a`.
Продукт, тесты, карты и настройки не изменялись. Выполнены только read-only чтения прод-БД/журнала и контролируемые in-process вызовы на развёрнутом коде.

## 0. Что именно проверялось и на каком коде

| Параметр | Значение |
|---|---|
| Host | `vps159032-gqg` (`192.255.209.205`), unit `admin_bot`, `WorkingDirectory=/var/www/admin_bot` |
| Deployed SHA | `9516c912554bb1062f62a63b6689f418c1cb5425` (`git rev-parse HEAD`, рабочее дерево чистое) |
| Version | `APP_VERSION = "2.58.257"` |
| Процесс | `ExecMainStartTimestamp = 2026-11-27 07:30:32 UTC`, `NRestarts=0`, `active` |
| Python / venv | `/var/www/admin_bot/venv/bin/python` → `Python 3.12.3` |
| PG | `POSTGRES_DSN` задан; `bot_settings` = 549 ключей (read-only `SELECT`) |
| SQLite | `local_database.db` (~6.8 GB), `PRAGMA user_version=49`, открытие `mode=ro` |

Эффективная конфигурация (из PG, не из env-дефолтов):

| Ключ | Значение |
|---|---|
| `models.llm_model_name` | `deepseek/deepseek-v4.1-flash-1017-uncensored:thinking` |
| `models.llm_base_url` | `https://nano-gpt.com/api/v1` |
| `keys.llm_api_key` | присутствует (`present_len=44`) |
| `models.direct_l1_*`, `keys.direct_l1_api_key` | отсутствуют → L1 идёт main-слотом (`key_slot=main`) |
| `limits.direct_l1_timeout_seconds` / `_max_output_tokens` | отсутствуют (owner-override не задан) |
| Vision-маршрут | dedicated `nvidia/nemotron-3.5-super-vl:free` @ `https://openrouter.ai/api/v1`, свой ключ (fingerprint ≠ main), `probe_connection → capability=ok` |
| Решающие флаги | `flags.chat_decision_ignore_trivial_enabled=True`, `flags.chat_decision_reactions_enabled=True`, `flags.chat_decision_image_reactions_enabled=True`; `DIRECT_L1_ENABLED=True`, `DIRECT_DECISION_MAKING_ENABLED=True`, `PERSONA_ENABLED=True` |

## 1. Соблюдённые ограничения

- Сервис **не** перезапускался, модель/провайдер/ключ **не** менялись, деплой не выполнялся.
- В рабочие чаты **ничего не отправлялось**: в in-process прогонах `bot` — двойник, `svc._send_direct_answer`, `remember_bot_reply`, `react_moai` подменены на `AsyncMock`; Vision-проба Bot API вызывала только `getFile`/чтение файла.
- Прод-БД: только `SELECT`/`mode=ro`. `ConfigCache.init()` (DDL+сиды) **не** вызывался — в `services.hot_config` внедрён read-only словарь (`RoCache` без атрибута `pg`, поэтому `usage_events`/`chat_usage` пишут no-op). Записи медиа-стора в Vision-пробе шли в одноразовую `DatabaseService` БД, которая удалялась в `finally`.
- Модель/провайдер в пробах — те же, что у боевого процесса (модель и base_url взяты из PG, ключ — из `.env`/PG, секреты не печатались: только `present_len`/fingerprint).
- SSH: 7 успешных key-логинов (recon ×2 + сбор A/B + пробы C/D/E/F) и 1 вызов, отклонённый bash-парсером до исполнения (auth-попытки не было ни разу; fail2ban-триггеров нет). Временные файлы на проде удалены в каждом прогоне (`trap`/явный `rm`).

## 2. L1: реальные ходы на deployed-коде (LVS-L1-36, LVS-L1-39, LVS-OUT-01, LVS-OUT-03)

Метод: in-process `DirectChatService.handle()` на развёрнутом коде с **реальным** `LLMClient` (эффективный маршрут из PG), фейковым Telegram и двойниками `FakeDB`/`FakeMemory`, скопированными из принятого тест-харнесса (`tests/test_direct_chat.py`). Двойник БД — не предмет проверки; вызывавшиеся у него методы, которых нет в харнессе (`get_graph_fact_records`, `get_running_summary`, `get_voice_window`, `list_recent_bot_outputs`, `record_bot_output`, `write_transaction`), записаны в `raw/09-l1-live-probe.json → stubbed_db_attrs` и возвращали пустой результат — LLM-путь они не подменяют. Источник — `raw/09-l1-live-probe.json`, `raw/12-probe-e-vision-hot.json`, `raw/13-probe-f-action-space.json`, harness — `raw/probes/probe_l1.py`.

### 2.1. Route (эффективный, `resolve_l1_route`)

```
model=deepseek/deepseek-v4.1-flash-1017-uncensored:thinking | provider=nanogpt
endpoint=nano-gpt.com | key_slot=main | dedicated=False | key_present=True
timeout_seconds=180.0 (transport_policy) | deadline_seconds=360.0
output_field=max_tokens | max_output_tokens=4608 | output_reserve=2048 | output_source=model_capability
context_window=1000000 | capacity_source=estimated_unknown | window_estimated=True | window_confidence=estimated
l1_timeout_override=None | l1_max_output_override=None | fallback_enabled=True | supports_reasoning=None (tri-state, не выдумано)
```

`timeout_source` в отдельном probe-процессе печатается как `transport_policy`, а в живом журнале — `pg`; численные значения совпадают (`180`/`360`), различие только в метке источника, потому что probe подаёт hot-значения через read-only снимок, а не через живой `ConfigCache`. Прочие оси (`model/provider/endpoint/key_slot/output_limit/window_source`) совпадают с боевым `L1_PLAN` 09:18:39Z дословно.

### 2.2. Восемь контролируемых реальных ходов

| # | Вход (суть) | `action` | `failure_mode` | `finish_reason` | `attempts` | `latency_ms` | `fallback` | Ответ отправлен |
|---|---|---|---|---|---|---|---|---|
| T1 | адресованный вопрос (TCP/UDP) | `reply` | `success` | `stop` | 1 | 6355 | пусто | да (`_send_direct_answer`) |
| T2 | reply на сообщение бота, «ахаха, ну ты выдал» | `reply` | `success` | `stop` | 1 | 8240 | пусто | да |
| T3 | reply на бота, «ок» | `reply` | `success` | `stop` | 1 | 9488 | пусто | да |
| T4 | не адресовано, «завтра созвон в 11» | `reply` | `success` | `stop` | 1 | 23790 | пусто | да |
| R1 | «😂😂😂 ну ты даёшь» | `reply` | `success` | `stop` | 1 | 20702 | пусто | да |
| R2 | «Бот, ну такое» | `reply` | `success` | `stop` | 1 | 31405 | пусто | да |
| R3 | «устал сегодня, весь день созвоны» | `reply` | `success` | `stop` | 1 | 37210 | пусто | да |
| F1 | «ну такое, бот» | `reply` | `success` | `stop` | 1 | 15219 | пусто | да |

Во всех восьми ходах: `output_limit=4608`, `output_field=max_tokens`, `timeout_seconds=180.0`, `deadline_seconds=360.0`, `window_source=estimated_unknown`, `window_estimated=True`, `key_slot=main`, `provider=nanogpt`, `endpoint_host=nano-gpt.com`, `source=main`, `inherited=True`. Ни одного `react`/`silent`, ни одного provider-fallback.

**Действия на самом деле предлагались модели**: системный промпт L1 в развёрнутом коде содержит `{"action": "reply|react|silent", "reaction": "<…|null>"}` и текстовые описания всех трёх ветвей, а решающие тумблеры в PG включены (`ignore_trivial=True`, `reactions=True`) — `raw/13-probe-f-action-space.json`. То есть отсутствие `react`/`silent` в живых ходах — это выбор модели на этих входах, а не отключённая ветка или отсутствие инструментов.

### 2.3. Негативный кейс (реальные байты провайдера)

Контролируемый вызов с `step=l1_planner`, `max_output_tokens=8` (намеренно урезанный бюджет) на том же маршруте:

```
outcome=exception | exc=LLMBadResponseError | response_kind=truncated_reasoning
finish_reason=length | plan_present=False | resolve_failure_mode(...)=deterministic_fallback
failure_mode_is_success=False | elapsed=4.09 s
classify_chat_response({"content":"" ,"finish_reason":"length"}).kind = empty
classify_chat_response({"content":null,"reasoning_content":"x"}).kind = reasoning_only
```

То есть обрезанный/пустой реальный ответ классифицируется как деградация, **не** считается успехом планировщика и не подвешивает ход (4.09 s, без повторов).

### 2.4. Латентность L1 (LVS-OUT-03)

- Боевой журнал (`step=l1_planner`, строки 2026-11-25…2026-11-27 в 8-дневном окне журнала, `raw/04-l1-latency-prod-7d.json`), **n=37**: min 3528 ms, **p50 9489 ms**, **p95 24407 ms**, p99 29610 ms, max 29610 ms.
- Контролируемые ходы этой пробы, **n=8**: 6181 / 8223 / 9411 / 15219 / 20702 / 23777 / 31405 / 37210 ms (медиана ≈ 17.96 s). При `n=8` это выборка, а не p95 — за p95 не выдаётся.
- Сравнение с бюджетами: p95 24.4 s = 13.6 % от per-attempt `180 s` и 6.8 % от `deadline 360 s`; максимальное наблюдение 37.2 s (probe с полным контекстом) — по-прежнему 20.7 % от per-attempt. Таймаутного давления нет; при этом «медленный хвост» реальный (p95≈24 s) и должен учитываться как норма, а не как сбой.

### 2.5. Итог L1 (для `LVS-OUT-01`)

- Выбранный маршрут: main-слот, `deepseek/deepseek-v4.1-flash-1017-uncensored:thinking` через `nano-gpt.com`, `key_slot=main`, dedicated-нога не активна.
- Effective capabilities: окно `1 000 000` (`estimated_unknown`, confidence `estimated`, не выдано за подтверждённое), output-поле `max_tokens`, лимит `4608` (+reasoning-reserve 2048), transport `180/360`, reasoning/tool-calling/json — `None` (не подтверждено).
- Что было до фикса (по инциденту и прежним evidence): код-дефолты `15 s` / `512` как универсальный аварийный лимит, перенос main-ключа на чужой endpoint dedicated-слота, `1M`-оценка, выданная за `model_window`, и слепой идентичный повтор на пустом `finish_reason=length`.
- Устранённые несовместимости (проверено на живом payload): поле output-лимита выбирается по capability маршрута с повторной попыткой на `max_completion_tokens` при 4xx; бюджет выводится из контракта плана (+reasoning-reserve) с потолком `8192`/`max_output`; таймаут берётся из политики транспорта, а не из микролимита; 402-заглушек нет.
- Корректный результат реального вызова: HTTP 200, `finish_reason=stop`, `attempts=1`, `out=4491` chars (боевой ход 09:18:39Z) и `8/8` успешных контролируемых ходов, `failure_mode=success`, `fallback` пуст → детерминированной подмены не было.
- Честные метрики: латентность по §2.4, `window_source=estimated_unknown` (оценка не заявлена как факт), `supports_reasoning=None`.

## 3. Планировщик: durable-факты на 2.58.257 (LVS-SCH-01/02/04/05, LVS-OUT-03)

Источники: `raw/02-scheduler-warnings.txt`, `raw/05-stall-window-bracket.txt`, `raw/07-sqlite-readonly.json`, `raw/06-loop-lag-probe.json`, `raw/08-pg-readonly.json`.

### 3.1. Боевой замер отзывчивости event loop (LVS-SCH-02)

Метод: 60-секундное окно, последовательные HTTP-запросы к собственному тривиальному хендлеру процесса (`http://127.0.0.1:8000/healthz`, порт принадлежит `MainPID=861259`), интервал 0.2 s. `raw/06-loop-lag-probe.json`:

```
n=294, ok=294, failed=0, window=60 s, sleep=0.2 s
min 1.17 ms | p50 4.36 ms | p95 6.40 ms | p99 7.82 ms | max 8.24 ms
spikes >100 ms: 0
```

То есть **сейчас** loop отзывчив: типичная задержка обслуживания ~4 ms, хвост <10 ms.

### 3.2. Историческая 16-минутная блокировка (причина 7 `was missed`)

| Факт | Значение |
|---|---|
| Набор WARN | `2026-11-27T02:32:16.831–.835Z`, 1 `skipped` + **7 `was missed by`** (все — в одном тике) |
| Задачи и задержки | Goodmorning `0:00:57.395`, UptimeHeartbeat `0:00:57.275`, intent_heartbeat `0:01:11.000`, initiative_observer `0:01:11.000`, self_diag_samples `0:01:11.000`, embed_recovery `0:06:11.000`, LoreWorker `0:08:10.999` |
| `skipped: maximum number of running instances` | `MemoryMaintenanceService._tick_experience_review` (interval 15 min, `max_instances=1`) |
| `misfire_grace_time` (код 9516c9125) | goodmorning tick **30 s**; uptime heartbeat **30 s**; maintenance ticks **60 s** (`min(grace, interval)`); lore tick — `min(grace, interval·60)`; всё `coalesce=True`, `max_instances=1` |
| Рестарты | `2026-11-26T21:21:28`, `2026-11-27T01:09:05`, `04:46:53`, `07:30:03`, `07:30:32` — **между** стартом процесса 01:16:19 и 04:46:53 рестарта не было ⇒ класс «restart» для 02:32 исключён |
| Пропуск heartbeat в PG | `uptime_events`: `02:16:19.561 → 02:32:19.561` = **960 s** без записи (номинал 60 s) |
| Durable-задача, перекрывшая окно | `task_jobs` `8c414411a6f84ca8af96969fed0ed03b`, `owner=mca16`, `kind=experience.review`, `created_at=02:16:06Z`, `heartbeat_at=02:16:06Z`, `finished_at=02:32:17Z` (971 s), `generation=0`, `attempt=1/completed` |
| Последняя строка журнала перед провалом | `02:16:25.150Z services.summary_memory WARNING graphrag RAG int8: chat-scope KNN partial | chat_id=-1002661910336 | own=11/800 | attempts=1 | k_last=512 | overfetch_used=0 | filtered_other_chat=501` |
| Первая строка после | `02:32:16.825Z services.mca_vision WARNING [vision] maintenance stage timeout | stage=expire_intents` (+ `aiogram ... TelegramNetworkError: Request timeout error`) |

Вывод (не предположение, а сверка времени): 02:16:05–02:16:25 стартовал часовой набор `MemoryMaintenanceService`, внутри него выполнялся `experience.review`; с 02:16:25 до 02:32:16 процесс не записал ни одной строки и не обслуживал loop — это **синхронная блокировка event loop на ~16 минут**, а не рестарт и не «coalesce сам по себе». Все 7 `was missed` — следствие этого одного окна: их scheduled-времена (02:24:05 … 02:31:19) попали внутрь блокировки, фактические — 02:32:16 после разблокировки.

Класс **не** «restart/coalesce», как предполагалось в `delivery-review-2026-11-27.md` §5.2/F02 — это уточнение, и оно существенно (см. F-STALL-01).

### 3.3. Судьба каждой работы (LVS-SCH-04)

| Работа | Исход |
|---|---|
| `GoodmorningSchedulerService._tick` | слот 07:00 (local) `fired=1`, `claimed_at=02:00:19Z`; в окне 02:16–02:32 due-слота не было (`skip_quiet` в 02:16:21). Потери работы нет; один тик-поллер пропущен, следующий прошёл сразу после разблокировки |
| `UptimeHeartbeatService._heartbeat` | 15 наблюдений heartbeat не записаны (960 s) — **потеря наблюдаемости**, не пользовательской работы; следующий heartbeat записан 02:32:19Z |
| `MemoryMaintenanceService._tick_intent_heartbeat / _initiative_observer / _self_diag_samples / _embed_recovery` | их тики (02:31:05 / 02:26:05) **пропущены** (`was missed by` больше grace) и перенесены на следующий интервал (02:36:05 и далее) — это поллеры, durably-очереди они не держат. Параллельный тик `experience_review` корректно **пропущен** по `max_instances=1` (анти-перекрытие), а сам 16-минутный `experience.review` (job `8c414411`) завершён 02:32:17Z; `Goodmorning`/`UptimeHeartbeat` прошли в 02:32:19Z |
| `LoreWorker.tick` | один тик пропущен (задержка 8 m 11 s > grace), следующий — по интервалу 34 min; durable-состояния у тика нет, он перечитывает историю, поэтому потеря данных не следует |
| `SummarySchedulerService._tick` | в это окно `cron skip (disabled, source=chat)` — summary выключен настройкой чата; у 40 последних слотов расхождений «слот есть, прогона нет» не найдено (строки без прогонов относятся к 15–20.11 чата с выключенным summary — конфигурация, а не потеря) |
| Дубли | `task_jobs`: активных (`queued`/`running`) **0**; `generation>0` — **0** строк за 96 ч (takeover не срабатывал, `WATCHDOG_SWEEP takeover.recovered=0`); в окне 02:10–02:40 каждая durable-работа ровно одна строка |
| «Одинаковый coalesce_key» | `initiative.event:-1004482340693` 1222 и `experience.review:global` 199 терминальных строк за 96 ч — это **последовательные** события под одним ключом за разные моменты (unique partial index допускает только одну активную), а не двойное исполнение одной работы |

### 3.4. Ограничения (честно)

- Отдельной метрики event-loop lag в продукте нет; замер §3.1 — отзывчивость тривиального хендлера того же процесса (метод и окно указаны). CPU, database locks и давление на пул **не инструментированы** — их вклад не измерен, только не исключён.
- Контролируемый misfire/recovery на проде **не выполнялся** (требует инъекции паузы/рестарта — запрещено контрактом этой задачи). Использован естественный misfire §3.2 с durable-исходами.

## 4. Vision: реальный ассет, реальный провайдер, доставка в контекст (LVS-OUT-02, LVS-VIS-07)

Источники: `raw/10-vision-live-probe.json` (скачивание/транспорт/ошибки), `raw/12-probe-e-vision-hot.json` (эффективный маршрут, анализ, downstream).

### 4.1. Единый download на реальном Bot API

| Кейс | Результат |
|---|---|
| Реальный ассет (прода, `photo`, 960×1280) | `download_api_file_bytes` → `ok`, **121802 байта**, `outcome=local_read`, `byte_size` совпал с объявленным, sha256 `32f610a9…37ca8` |
| validate | `validate_image_bytes` → `image/jpeg`, 960×1280 (сниффер, не заголовок) |
| Повтор/конкурентность (тот же `file_id`, 2 параллельно) | оба `ok`, одинаковый sha256, одинаковый размер |
| Альбом (`media_group_id=14366189057681138`, 2 снимка) | оба скачаны параллельно: 8976 и 11184 байта, retry не понадобился |
| Недействительный `file_id` (локальный режим) | `get_file` 400 → cloud fallback → **`invalid_file_id`** (нужное различение local read vs invalid id) |
| Недействительный `file_id` в чистом cloud-режиме | реальный ответ `api.telegram.org` → **`get_file:invalid_file_id`**, non-retryable |

`bot_api_mode` процесса: `mode=local`, `session=True`, `infra=True`, `mismatch=False`.

### 4.2. Реальный VLM-вызов и downstream

| Параметр | Значение |
|---|---|
| Маршрут | `dedicated`, `nvidia/nemotron-3.5-super-vl:free` @ `https://openrouter.ai/api/v1`, собственный ключ (fingerprint ≠ main), `route_config_problem=""`, `probe_connection → ok` |
| Анализ | `status=ready`, 1 OCR-блок, описание 319 символов, `structured_output=true`, `attempts=1`, `finish_reason=stop`, `output_tokens=1411` (reasoning 1290), `schema_valid=true`, `analysis_ready=true` |
| Downstream (реальные `DatabaseService.upsert_media_asset` / `record_media_analysis` / `finish_media_analysis` на одноразовой БД + `media_readiness.assess_asset`) | `state=ready`, `reason=""`, `desc_len=319` (тот же текст), `ocr_blocks=1`, `model=…nemotron-3.5-super-vl:free` |

Прод-масштаб (read-only): за 24 ч **248** анализов `ready/no_text` на dedicated-модели, последний — `11:03Z` (после деплоя 07:30 — **36** `ready`).

### 4.3. Классы отказов на 2.58.257 (96 ч / 72 ч)

| Класс | Число | Комментарий |
|---|---|---|
| `vision_unreadable` / `unreadable_raster` | 29 (96 ч) | растр не читается — содержимое, не транспорт |
| `vision_failed` / `error_code=timeout` | 33 (72 ч) | таймаут реального VLM-вызова |
| `vision_unavailable` | 11 (task_jobs, 96 ч) / 1 (`mca_media_analyses`, 72 ч) | конфигурация/доступность маршрута |
| `output_truncated` | 1 (72 ч) | обрезка вывода, `failed`, не выдан за успех |
| `empty_content` | 1 (72 ч) | пустой content, `failed` |
| Успех | 888 `ready` (72 ч) | включая поток после деплоя |

«Реальные retries» в живом потоке **не наблюдались**: у всех `vision.media` задач `attempt=1` (`max_attempts=1`), у анализов `attempts=1`; retry-бюджет (VIS-05) подтверждён только конфигурацией/тестами, не живым повторным событием.

### 4.4. Матрица VIS-07: что реально прогнано

| Пункт матрицы | Статус |
|---|---|
| локальный Bot API, container-путь | **PASS** (121802 байта, `local_read`) |
| облачный API | **PASS частично**: реальный HTTP-вызов `api.telegram.org` и корректный класс `invalid_file_id`; успешного облачного скачивания не было (файл загружен в локальный Bot API) |
| несуществующий `file_id` | **PASS** (`invalid_file_id` в обеих ветвях) |
| альбом из двух снимков (скачивание) | **PASS** (2 файла параллельно) |
| повтор/конкурентность | **PASS** (одинаковый sha256) |
| задержка появления файла | **UNVERIFIED** — не воспроизводимо read-only (нужна гонка с записью файла) |
| `getFile` transient failure | **UNVERIFIED** — на проде не наблюдалось, инъекция запрещена |
| `permission denied` | **UNVERIFIED** — требует изменения прав каталога Bot API |
| timeout скачивания | **UNVERIFIED** — требует сетевой инъекции |
| oversized / unreadable raster | **UNVERIFIED в моей матрице**; `unreadable_raster` наблюдается в проде (29 за 96 ч) как реальный класс |
| downstream-использование альбома | **PASS частично** — downstream `assess_asset` проверен для одиночного ассета (`ready`, 319 символов), не для пары |

### 4.5. «Устаревший UI-тест порядка групп»

Проверено на `9516c9125`: `tests/js/evol_w12_internals_test.js` ожидает порядок `['section','module','setting','data']`, а продукт фильтрует `SEARCH_GROUP_ORDER = ['section','module','setting','prompt','model','data']` по присутствующим типам (`web/app.js:2720`, `paletteGroups`). Для набора из четырёх типов ожидание теста **совпадает** с продуктом. Заявленный «устаревший UI-тест порядка групп» на этой линии **не воспроизведён**; как продуктовый дефект он не подтверждается. JS-тесты в этом проходе не запускались (Node-раннер вне рамок read-only проверки) — это ограничение, а не доказательство поломки.

## 5. Построчные вердикты (13 строк)

`PASS` — acceptance выполнен тем, что здесь, с числами. `PARTIAL` — выполнена проверяемая часть, остаток назван точно. `UNVERIFIED` — невыполнимо в разрешённых рамках.

| Req | Вердикт | Основание (фактика) |
|---|---|---|
| `LVS-L1-36` | **PARTIAL** | Реальные ходы: 8/8 `action=reply`, `failure_mode=success`, `fallback` пуст, инструменты не терялись, детерминированной подмены нет. `react`/`silent` на реальных ответах не наблюдались (модель выбирала `reply`); при этом промпт предлагает `reply|react|silent`, а решающие тумблеры включены ⇒ это выбор модели, а не отключённая ветка. Forced triggers живым вводом не проверялись (в проде — через `SearchAxis(origin=user_forced)`; тестами покрыто). |
| `LVS-L1-39` | **PARTIAL** | Нормальный план на валидном реальном ответе подтверждён (8/8). Деградация отделена и наблюдаема: реальный обрезанный ответ → `LLMBadResponseError`/`truncated_reasoning`/`finish_reason=length` → `deterministic_fallback`, `≠ success`, без зависания (4.09 s). Остаток: `react`/`silent` на валидном реальном ответе. |
| `LVS-OUT-01` | **PASS** | Итог L1 записан §2.5: маршрут, effective capabilities (с `estimated_unknown`), что было до фикса, устранённые несовместимости, реальный вызов 200 + 8 контролируемых ходов, честные метрики латентности. |
| `LVS-OUT-02` | **PARTIAL** | Причина каждого класса названа реальными кодами (unreadable_raster 29, timeout 33, unavailable 11, output_truncated 1, empty_content 1), единый download работает на реальном ассете (121802 Б, `local_read`), результат доставлен в контекст (анализ `ready` → `assess_asset` `ready`, 319 символов; 248 `ready`/24 ч в проде). Не доказаны «реальные retries»: в живом потоке `attempts=1`, повторного события не было. |
| `LVS-OUT-03` | **PASS** | Итог планировщика §3: источник задержек доказан (синхронная блокировка loop 02:16:25→02:32:16 внутри `experience.review`), судьба каждой задачи, измеренные задержки (57 s…8 m 11 s) и восстановление, дублей нет (0 активных, 0 takeover, по одной строке на работу). |
| `LVS-VIS-07` | **PARTIAL** | Прогнано 5+ пунктов матрицы на реальном Bot API (§4.4), включая альбом и конкурентность; 5 пунктов UNVERIFIED с названной причиной (нужны инъекции, запрещённые контрактом). Mocked-успех за приёмку не выдаётся. |
| `LVS-SCH-01` | **PASS** | По 7 WARN: имена/интервалы, scheduled vs actual (`02:32:16`), задержки (57.275…490.999 s), `misfire_grace_time` из кода (30/30/60 s), `coalesce=True`, `max_instances=1`, отсутствие рестарта в окне (рестарты 01:09/04:46/07:30), исход каждой работы. У APScheduler-джоб id в памяти; durable-идентичность — `coalesce_key` + `job_id 8c414411…`. |
| `LVS-SCH-02` | **PARTIAL** | Измеренный lag с методом/интервалом/окном: n=294/60 s, p50 4.36 ms, p95 6.40 ms, p99 7.82 ms, max 8.24 ms, 0 провалов. Главный вклад определён: 16-минутная синхронная блокировка в `experience.review` (последняя строка — `graphrag RAG int8 KNN partial own=11/800 k_last=512 filtered_other_chat=501`). CPU/DB-locks/pool не инструментированы — их вклад не измерен. |
| `LVS-SCH-04` | **PASS** | Классификация по реальным статусам (§3.3): пропущенные тики — поллеры без durable-работы (перенесены на следующий интервал), `experience_review` корректно skipl’нут по `max_instances=1`, `experience.review` завершён, Goodmorning/UptimeHeartbeat прошли в 02:32:19; потеряны только 15 heartbeat-наблюдений (960 s), goodmorning-слот 07:00 не потерян, summary отключён настройкой чата. Предположением ничего не подменено. |
| `LVS-SCH-05` | **UNVERIFIED** | Контролируемый нагрузочный/misfire-прогон на проде недопустим в этих рамках (нужна инъекция паузы или рестарт). Вместо него — естественный misfire §3.2 с durable-исходами и «не дважды»; фактический lag измерен (§3.1). |
| `LVS-OUT-05` | **PENDING** (корректно) | Агрегатный критерий не выполнен: `react`/`silent` живьём не наблюдались; Vision-доставка доказана (1 ассет + 248 `ready`/24 ч), но retries живьём нет; планировщик реально теряет loop-время (16 мин), хотя пользовательской работы не потерял. |

## 6. Findings

### F-STALL-01 — событие: 16-минутная блокировка event loop (наблюдение deployed-линии, продукт не правился)

`2026-11-27 02:16:25Z → 02:32:16Z` боевой процесс не обслуживал loop: 960 s без `uptime_events`, 7 `was missed`, один `skipped` по `max_instances`. Синхронная работа шла внутри `mca16/experience.review` (job `8c414411…`, 971 s), последний залогированный шаг перед паузой — `graphrag RAG int8: chat-scope KNN partial` (`own=11/800`, `k_last=512`, `filtered_other_chat=501`).

Класс: **IN_SCOPE для цели эпика** («планировщик не теряет работу») — это реальная блокировка loop, а не «restart/coalesce», как предполагалось ранее. Исправление не входит в read-only доказательный проход и не выполнялось; требуется отдельное решение (вынести sync-скан в `asyncio.to_thread`/пул, ограничить конкурентный набор maintenance или ограничить объём KNN).

Проверяемо: `raw/05-stall-window-bracket.txt`, `raw/07-sqlite-readonly.json` (`task_jobs_stall_window`), `raw/08-pg-readonly.json` (`uptime_events.gaps`).

Повторяемость: 1 событие за 96 ч; на момент замера §3.1 loop здоров (0 спайков >100 ms), т.е. это не постоянное состояние.

### F-VIS-01 — `attempts=1` у всех живых Vision-задач

Retry-бюджет существует (VIS-05), но живого повторного события в 96 ч не было: все `vision.media` — `attempt=1`. Не дефект; ограничение доказательности для `LVS-OUT-02`/`VIS-05`.

### F-PROBE-01 — артефакт собственной пробы (не дефект продукта)

Первый Vision-прогон (`raw/11-probe-d-vision-route-env.json`) выполнен **без** загрузки hot-конфига из PG: маршрут резолвился по env (`deepseek-v4-flash` на `nano-gpt.com` с vision-ключом) → `http_401`. После загрузки hot (`raw/12`) маршрут — dedicated `nemotron-3.5-super-vl:free` @ `openrouter.ai`, `probe_connection=ok`, анализ `ready`. Вывод пробы без hot-конфига нельзя использовать как effective-конфигурацию; фиксируется, чтобы артефакт не переиспользовали неверно.

## 7. Что осталось открытым

1. `react`/`silent` на реальном валидном ответе (L1-36, L1-39): механизм предлагается модели и разрешён флагами, но на 8 контролируемых реальных ходах модель выбрала `reply`. Чтобы получить живое наблюдение, нужен либо реальный трафик, где модель выберет иное действие, либо отдельное решение о стимуле (это уже продуктовый выбор, не доказательство).
2. `LVS-SCH-05`: контролируемый misfire/recovery прогон.
3. `VIS-07`: 5 пунктов матрицы, требующих инъекций (задержка файла, transient `getFile`, permission denied, timeout, oversize), и downstream-проверка альбома.
4. `LVS-OUT-02`: живой retry (сейчас `attempts=1`).
5. F-STALL-01: продуктовая правка блокировки loop — отдельная задача.

## 8. Файлы и контрольные суммы

См. `sha256.txt` рядом с этим файлом (все файлы каталога, включая этот `index.md` и исходники проб в `raw/probes/`). Хеш этого файла в `sha256.txt` описывает его текущее состояние; при любой последующей правке `index.md` контрольные суммы нужно пересчитать.

| Файл | Содержимое |
|---|---|
| `raw/01-facts.txt` | git SHA, версия, unit, python, хеши исходников проб |
| `raw/02-scheduler-warnings.txt` | APScheduler `was missed`/`skipped` за 96 ч (курировано) |
| `raw/03-l1-plan-events-7d.txt` | 39 `L1_PLAN` из 8-дневного окна журнала (фактически 25–27.11) в компактном виде |
| `raw/04-l1-latency-prod-7d.json` | 37 боевых латентностей `step=l1_planner` + перцентили |
| `raw/05-stall-window-bracket.txt` | журнал 02:14–02:34 (без 5-секундных Vision-тиков) |
| `raw/06-loop-lag-probe.json` | замер отзывчивости loop (n=294, 60 s) |
| `raw/07-sqlite-readonly.json` | `task_jobs`, `slot_claims`, слоты summary, окно стойки |
| `raw/08-pg-readonly.json` | `bot_settings` (R17-safe), `uptime_events`, `chat_usage` |
| `raw/09-l1-live-probe.json` | 4 реальных L1-хода + негативный кейс + route |
| `raw/10-vision-live-probe.json` | download/validate/альбом/конкурентность/классы ошибок |
| `raw/11-probe-d-vision-route-env.json` | негативный контроль: проба без hot-конфига (F-PROBE-01) |
| `raw/12-probe-e-vision-hot.json` | эффективный Vision-маршрут, реальный VLM, downstream |
| `raw/13-probe-f-action-space.json` | действия, предложенные модели (`reply|react|silent`), тумблеры |
| `raw/probes/*.py` | исходники проб (воспроизводимость); `probe_d/e/f` используют `probe_l1.py` как `probe_common` |
