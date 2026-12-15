# SYS-MODEL-LATENCY-OBSERVABILITY-01 — задержки моделей: подтверждение, причины, исправление

- **База:** `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`
- **Ветка:** `fix/sys-model-latency-2026-12-15`
- **Код/тесты:** коммит `2600b0421b54466993fa6206ca9466dcc931b6bf`
- **Дополнительно:** этот README добавлен отдельным evidence-коммитом поверх кодового коммита.
- **Evidence-файлы:** `production-breakdown.json` (санитизированные read-only срезы production), `tests.txt` (compileall + pytest логи).

## 1. Подтверждение по production (read-only, без секретов)

Источники: production `journalctl -u admin_bot` за 2026-12-11 06:09 … 2026-12-15 18:28 и read-only запросы к `/var/www/admin_bot/local_database.db` (SQLite `mode=ro`). Полные числа — в `production-breakdown.json`.

### 1.1. Откуда взялись «средняя 66 с / максимум ~18,5 мин»

Чекап получает `mca_events.metrics().metrics.providers` — старый SQL агрегировал **все** строки `mca_events WHERE provider IS NOT NULL AND provider != ''` без фильтра терминальности и без разделения типов:

- `requests=10520`, `errors=254`, `AVG(duration_ms)=66284.9 мс` (**66.28 с**), `MAX(duration_ms)=1113229 мс` (**1113.229 с = 18 мин 33 с**).

Состав этой «задержки модели» (all-time, на 2026-12-15):

| event_name / component | count | avg, ms | max, ms | что это |
|---|---:|---:|---:|---|
| `SUMMARY_L1_ACTIVITY` / summary | 1310 | 74 349 | 1 113 229 | логический L1-вызов вместе с ретраями/fallback |
| `SUMMARY_WRITER_ACTIVITY` / summary | 2579 | 42 518 | 1 064 390 | логический L2/review/revision вызов |
| `SUMMARY_LLM_SUPERVISOR` / summary | 912 | 29 979 | 953 437 | legacy/supervised вызовы |
| `COVER_STYLE_FAILED` / cover | 104 | 132 536 | 194 037 | image-генерация обложки (не текстовая модель) |
| `COVER_STYLE_SUCCEEDED` / cover | 175 | 132 656 | 187 025 | image-генерация обложки |
| `COVER_STYLE_RUNNING` / cover | 1103 | 88 076 | 184 568 | **прогресс-снэпшоты** 30/60/90/… с, не терминальные запросы |
| `random_batch`, `mca07_reranker`, … | — | — | — | provider-тегированные события без duration_ms |

То есть 66 с — смесь image-генерации обложек (~132 с), прогресс-снапшотов и полных логических summary-вызовов; это не задержка одного HTTP-запроса модели.

### 1.2. Максимум 18,5 минут — это не один запрос модели

Строка `id=214723` (`ts=1794057839`, 2026-11-07T13:23:59Z, `SUMMARY_L1_ACTIVITY`, `outcome=success`, `duration_ms=1113229`, `attempt=2`, `fallback=true`, `usage_json={"http_attempts":1,"ttfa_ms":1113230,"fallback":true,"deadline_source":"cold_default"}`):

- перед ней в том же run есть **failed primary**: `id=214699`, `duration_ms=900042`, `reason_code=timeout`, `usage_json={"http_attempts":0,"phase":"primary"}`;
- fallback-нога успела примерно за 213 с, но `duration_ms/ttfa_ms` успешного события посчитаны от старта всего логического вызова → **900 с timeout primary + ~213 с fallback = 1113 с**;
- `SUMMARY_L1_STAGE` этого run — `1202736 мс`, `retry_used=true` (ещё один логический L1-проход).

Дополнительно в supervisor-событиях:

- `state.provider/state.model` не обновлялись при успешной fallback-ноге → событие успеха приписывало fallback-время **primary** provider/model;
- `state.http_attempts` увеличивался константой `PRIMARY_MAX_HTTP=2` только на успехе, а у failed primary оставался `0`;
- `_post_fallback` не логировал сырой latency/status fallback-запроса;
- `record_outcome` (adaptive-оценщик дедлайнов) получал `duration_s` всего логического вызова, включая failed primary timeout: один fallback после 900 с timeout добавлял «успешный» sample 1113 с, раздувая будущие attempt-дедлайны (до hard fuse 3600 с).

### 1.3. Реальная задержка HTTP-попыток по логам `LLM request OK` (2026-12-11…15)

- 4339 записей: **avg 13.94 с**, p50 5.08 с, p90 46.45 с, p95 73.09 с, p99 88.91 с, **max 339.05 с**; >60 с — 338, >120 с — 19, >180 с — 11, >600 с — 0.
- Основная доля медленных вызовов — owner-настроенная служебная модель `openrouter.ai / nvidia/nemotron-3-ultra-550b-a55b:free`: `experience/semantic_extract` n=458, avg 61.5 с, p95 87.8 с, max 90.0 с; общий nemotron n=752 avg 17.4 с, max 339.1 с.
- Основная модель `nano-gpt.com / deepseek/deepseek-v4.1-flash-1017-uncensored`: `experience/semantic_extract` n=1142 avg 5.5 с; `direct_chat/l2_writer` avg 4.8 с; `summary/l1_clusterizer` avg 15.9 с; `summary/l2_writer` avg 10.3 с.
- 2026-12-15 с 10:38 до 18:20 — **2316 ретраев `status=429`** по `openrouter.ai` (≈30–374/час): каждый service-role вызов делает 3 HTTP-попытки к rate-limited free-модели с паузами, затем переходит к следующему профилю цепочки.
- 6 `LLM timeout | reason=total_budget_exceeded | elapsed_ms≈360000` по nemotron free (background/worker).
- 11 успешных HTTP-попыток с `latency_ms > 180000` при `effective_timeout=180.0` (например 228.8 с, 309.3 с, 339.1 с): httpx read-timeout действовал как пауза между чтениями, а не как предел всего HTTP-ответа.
- Fallback-ноги не были видны в логах (`_post_fallback` не имел OK/failed latency-логов): записей `LLM fallback` в журнале нет.
- За 5 последних дней в durable `mca_events`: `SUMMARY_L1_ACTIVITY` 40 строк avg 31.9 с max 432.7 с (fallback); `SUMMARY_WRITER_ACTIVITY` 84 строки avg 18.6 с max 297.9 с; `SUMMARY_LLM_SUPERVISOR` 22 строки avg 19.2 с max 48.3 с; cover image (`COVER_STYLE_*`) avg 145 с max 190 с.

## 2. Причины (подтверждённые)

1. **Метрика чекапа смешивала разные сущности**: нетерминальные progress-события, image-генерацию обложек и полные логические summary-вызовы; не было breakdown фаз.
2. **Логический вызов смешивался с failed primary timeout**: `duration_ms/ttfa_ms` fallback-успеха включали 900 с неудачного primary; adaptive-оценщик обучался на этой сумме.
3. **Fallback-атрибуция была неверной**: успешный fallback записывался как primary provider/model; failed primary показывал `http_attempts=0`; fallback HTTP-попытки не логировались.
4. **Окно `LLM_TIMEOUT` не ограничивало весь HTTP-ответ**: медленный chunked/trickle-ответ мог длиться 228–339 с при настроенных 180 с (и до `call_budget`/supervised deadline).
5. **Локальный `wait_for(timeout=90)` в `mca_experience_jobs._semantic_llm_call`** обрывал длинную ногу/fallback внутри генерации (при slow nemotron 60–90 с) и запускал повторный проход, хотя транспортная политика уже владеет timeout/retry/fallback.
6. **Owner-конфигурация (не менялась)**: `models.service_primary_*` = OpenRouter nemotron free (медленная, 429-шторм), `models.text_task_routes.summary.l1` = `answers.primary` без отдельного reserve; при сбое primary fallback наследует общую служебную цепочку. Это поведение provider/model routing, а не новый таймаут.

## 3. Исправления

### `services/llm_client.py`
- Добавлен канонический process-local breakdown `llm_stats()["latency"]`: counters (`logical_calls`, `transport_calls`, `attempts`, `retries`, `fallback_calls`, `fallback_legs`, `fallback_attempts`, `fallback_successes`, `fallback_failures`, `streaming_calls`) и samples `count/avg_ms/max_ms/total_ms` для `logical_total_ms`, `transport_total_ms`, `queue_ms`, `request_ms`, `retry_sleep_ms`, `fallback_ms`, `ttfa_ms`, `generation_ms`, `network_ms`.
- Точки замера: `_post` (queue до первой попытки, каждая HTTP-попытка, retry-sleep, attempts/retries, total), `_post_fallback` (latency/status каждой fallback-попытки + R17-safe логи `LLM fallback request OK/failed`), `_fallback_with_retries`, `stream_chat_completion` (network/ttfa/generation), публичные `generate_with_metadata`/`generate_chat`/`generate_worker`/`generate_background` (logical total).
- В `LLM request OK`/`LLM timeout` добавлены аддитивные поля `retry_sleep_ms`, `request_ms`, `total_ms`, `retries` (R17-safe, без текстов/ключей).
- Существующее окно `LLM_TIMEOUT`/per-call timeout теперь реально ограничивает **весь** HTTP-ответ через `asyncio.timeout(effective_timeout)` вокруг `client.post`; таймаут классифицируется как `ReadTimeout` с существующей retry/timeout-семантикой. Новых бюджетов/настроек не вводилось (используются существующие owner-значения 180/360/retries/fallback timeout).
- `transport_stats` прокинут через role-chain/fallback/supervisor для точных фактических attempts/request_ms.

### `services/summary_llm_supervisor.py`
- `SupervisedCallState` и события `SUMMARY_*_ACTIVITY` получили точные фактические `http_attempts`, `request_ms`, `retry_sleep_ms`, `retries`, `queue_ms`, `primary_ms`, `fallback_ms`, `generation_ms`, `network_ms`, `ttfa_ms`.
- Failed primary больше не обнуляет attempts; `_primary_attempt`/`_fallback_attempt` учитывают фактические stats из транспорта.
- Успешный fallback обновляет `state.provider/model` на фактический fallback provider/model; в событии добавлены `primary_provider/primary_model`, `primary_reason`; `_record_ok`/`_record_fail` и `snapshot()` отражают реальную ногу.
- Adaptive-оценщик (`record_outcome`) обучается по длительности **успешной ноги** (`primary_ms`/`fallback_ms`), а не по сумме failed primary timeout + fallback; `duration_ms` события по-прежнему показывает полное логическое время с разложением.
- Fallback capacity/attempt-потолок/статусная классификация и контракт ≤4 HTTP сохранены.

### `services/mca_events.py`
- `metrics().metrics.providers`: только терминальные события с `duration_ms` (`success/failed`); прогресс/start-события исключены.
- Раздельные срезы `text` / `image` / `media` / `all`, `by_event`, а также `breakdown`: `events_with_usage`, `attempts_total/max`, `retries_total`, `fallback_requests/attempts`, `phases` (`queue_ms`, `request_ms`, `retry_sleep_ms`, `fallback_ms`, `primary_ms`, `leg_ms`, `ttfa_ms`, `generation_ms`, `network_ms`, `logical_total_ms` — count/avg/max/total) из bounded recent `usage_json`; добавлены `request_latency_avg_ms/max_ms`, `logical_latency_*`.
- Старые поля `requests/errors/latency_avg_ms/latency_max_ms` сохранены для совместимости (теперь по text-терминальным событиям).

### `services/runtime_probes.py`
- `llm.telemetry` отдаёт `groups.providers` с вложенным breakdown/by_event (рекурсивно R17-safe) и live `transport` из `llm_client.llm_stats()` (counters + phases avg/max/counts).

### `services/mca_experience_jobs.py`
- Удалён локальный `asyncio.wait_for(..., timeout=90)` вокруг семантического LLM-вызова: timeout/retry/fallback принадлежат транспортной политике LLMClient; сохранён внешний существующий semantic run/truncation контур.

## 4. Проверки

См. `tests.txt`:
- `python -m compileall -q services tests/test_sys_model_latency_observability_01.py` — OK.
- Targeted/broad: **502 passed, 2 deselected** (новые тесты + llm_client/transport/summary supervisor/summary wave8/asap42 streaming/mca13/metrics/diagnostic probes/model routing/status/webapp status/mca17a/populated virtual Telegram sim). Исключены 2 несвязанных предсуществующих падения (`test_readme_and_env_example_show_180_360`, `test_llm_guard_is_visible_policy_group`), файлы которых не менялись.
- mca16 experience A–F: **91 passed, 1 deselected** (исключён предсуществующий `test_deep_sleep_not_mixed_with_lessons` — docstring-пин `graph_facts`, не связан с изменением).
- Отдельно проверено на новых тестах: slow trickle timeout, retry attempts/retry_sleep, fallback attribution/breakdown, streaming network/ttfa/generation, metrics text/image/by_event/phases, runtime probe live transport, конкурентные 18 вызовов и 9 параллельных supervisor-вызовов.

## 5. Ограничения, gaps и merge notes

- **Деплой/live-проверка новой метрики не выполнялись** (задача без deploy/version/workflow/AGENTS). Read-only preview SQL по production показал: старые строки не содержат новых usage_json полей, поэтому исторический max 1113 с остаётся в legacy-агрегате; новые поля появятся в событиях после доставки. Preview подтвердил разделение text (avg 48.7 с, 2434 строки) и image (avg 132.6 с, 279 строк) + breakdown.
- **Sync-транспорт** не отдаёт TTFT без streaming: для sync `request_ms` честно включает ожидание генерации провайдера (помечено `sync_request_includes_server_generation=True`); `network_ms/ttfa_ms/generation_ms` разделяются на streaming-пути (сейчас streaming по production-настройке выключен).
- **Owner-настройки моделей не менялись**: OpenRouter nemotron free остаётся service primary и в период 429-шторма получает 3 HTTP-попытки на вызов; это теперь видно в breakdown/логах, но для ускорения владелец может настроить service primary/reserve в UI моделей. `models.text_task_routes.summary.l1` без reserve наследует service primary на fallback — зафиксировано как routing-факт, не переписано самовольно.
- **Другие lanes**: `dream_worker.py`/`worker_budget.py` и их budget-семантика не изменялись. Изменён `mca_experience_jobs.py` (удалён локальный 90 с wait_for); при пересечении с lane, редактирующей тот же файл, объединять точечно.
- **Stream connection reuse**: `stream_chat_completion` по-прежнему создаёт отдельный httpx-клиент на вызов (streaming default OFF); не менялось как несвязанное с текущей production-задержкой, отмечено для будущего.
