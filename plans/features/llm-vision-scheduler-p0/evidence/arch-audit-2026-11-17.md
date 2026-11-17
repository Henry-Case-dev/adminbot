# Архитектурный аудит P0: LLM/L1, Vision download, APScheduler

- Дата: 2026-11-17
- База аудита: deployed worktree `release/mod-acl-w2b3-2.58.214`, commit `ea9f760f` (2.58.214).
- Режим: read-only. Код не менялся; это evidence + минимальный план.
- Owner source: `plans/owner_inputs/2026-11-17-llm-vision-scheduler-p0.md`.
- Очередь: `llm-vision-scheduler-p0`, position 1, P0.

## 1. Вердикт

Подтверждены три независимых класса дефектов; **общая причина по времени не доказана**.

- **L1/large-model:** 15 s и 512 tokens — не «аварийные значения на всякий случай», а фактический внешний дедлайн и completion-budget, которые перекрывают уже действующую transport-политику 180/360. При reasoning-модели 512 completion-токенов может уйти в reasoning, дать `finish_reason=length` и пустой `content`; `generate_with_metadata()` превращает это в `LLMBadResponseError`, а `direct_chat_service` — в deterministic fallback. Это воспроизводимый дефект конфигурации L1 независимо от того, был ли конкретный HTTP-ответ GLM вызван именно этим.
- **Vision:** `mca_vision.download_telegram_file()` обходит существующий транспорт `media_download` (`read_local_file_bytes`/`local_file_path`/cloud fallback), поэтому локальный Bot API с относительным/контейнерным путём и задержкой появления файла не обрабатывается. Общий `except Exception` сворачивает классы ошибок в `vision_unavailable`; `_note_breaker(True)` на transient-ошибках **считает отказ успехом** и сбрасывает breaker.
- **APScheduler:** точная причина трёх WARN по коду не устанавливается. Все затронутые interval-джобы, кроме vision (30 s) и anticliche (3600 s), не задают `misfire_grace_time` и получают заводское значение APScheduler 3.x — 1 s. Один stall event loop на 4–5 s даёт ровно такой WARN у нескольких тикеров. Это гипотеза класса, а не доказанная причина; нужны job id/имя, `scheduled_run_time` и фактические длительности из логов DevOps.

Сильная рабочая гипотеза L1: не «GLM плохая», а **L1 не наследует выбранный транспорт и его capability**. 15/512 — скрытые микролимиты, а 1M для unknown — планировочная оценка, которая в L1-метаданных местами выглядит как `model_window` без confidence.

## 2. L1 / model switch — gap list

| ID | file:line (2.58.214) | Sev | Класс | Факт |
|---|---|---|---|---|
| L1-01 | `services/direct_l1.py:1104-1113` | Critical | L1 | `l1_timeout_seconds()` default 15, `l1_max_output_tokens()` default 512; `_hot_int` не отличает «ключ не задан» от «явно задано 15/512». |
| L1-02 | `config/settings.py:673-676` | Critical | L1 | Env-дефолты `DIRECT_L1_TIMEOUT_SECONDS=15`, `DIRECT_L1_MAX_OUTPUT_TOKENS=512` — не inherit-sentinel. |
| L1-03 | `services/direct_chat_service.py:7750-7757` | Critical | L1 | Main L1: `asyncio.wait_for(llm.generate(...), timeout=l1_timeout_seconds())`; внешние 15 s обрывают transport с 180 s per-request / 360 s total. |
| L1-04 | `services/direct_chat_service.py:7745-7749` | Critical | L1 | Dedicated L1: `max_output_tokens=512`, `timeout_seconds=15`; тот же скрытый микролимит. |
| L1-05 | `services/direct_l1.py:1731-1823` | High | L1/shared | `resolve_l1_context_budget()` использует `l1_max_output_tokens()` как output reserve, т.е. 512 влияет и на input-бюджет; `meta["source"]="model_window"` даже при `capacity_source=estimated_unknown`; нет `confidence`/`proven_limit`/`max_output`. |
| L1-06 | `services/direct_l1.py:1183-1211` | Critical | L1 | `dedicated_generate()` — третий парсер: только `choices[0].message.content`, только `max_tokens`, без `reasoning_content`/`thinking`, `tool_calls`, `finish_reason`, content-parts, provider error внутри 200. |
| L1-07 | `services/llm_client.py:2147-2162` | Critical | L1/shared | `generate_with_metadata()` читает только строковый `content`; null/empty/content-parts/reasoning-only/tool_calls/finish_reason не классифицируются; пустое → `LLMBadResponseError` без машинной причины. |
| L1-08 | `services/llm_client.py:2472-2538` | High | shared | `generate_chat()` — второй независимый парсер: reasoning и tool_calls уже обрабатываются, но иначе; `content=null` + reasoning-only не ошибка; контракты двух входов расходятся. |
| L1-09 | `services/llm_client.py:2025-2042` | High | shared | Payload всегда `max_tokens`; нет выбора `max_tokens` vs `max_completion_tokens`, нет memo отклонённого поля, нет проверки capability для output field. |
| L1-10 | `services/llm_client.py:2085` | High | L1/shared | `LLMBadResponseError` исключён из provider-fallback; для L1 это означает deterministic fallback без отдельной классификации empty/truncated/reasoning-only. |
| L1-11 | `services/direct_chat_service.py:7777-7856` | Critical | L1 | Ladder ловит `Exception`, пишет только `last_error=ClassName`; empty content, reasoning-only, `finish_reason=length`, 4xx incompatible и timeout не различаются. |
| L1-12 | `services/direct_chat_service.py:7799-7819` | High | L1 | Bounded repair вызывается только при невалидном JSON; повтор идёт с тем же 512 и тем же payload — при truncation/reasoning-only это повтор идентичного запроса. |
| L1-13 | `services/direct_chat_service.py:7839-7850` | Medium | L1 | Retry без temperature есть только для dedicated; main и output-field incompatibility не обрабатываются. |
| L1-14 | `services/direct_l1.py:1129-1162` | High | L1/security | `resolve_l1_model()` независимо подставляет `base or main_base`, `model or main_model`, `key or main_key`: dedicated base URL с пустым key получит **main key другого endpoint**. |
| L1-15 | `services/direct_chat_service.py:7527-7547` | Medium | L1 | Slot, fallback model и budget резолвятся раздельно; нет единого immutable snapshot маршрута; fallback main всегда передаётся в budget clamp даже при `flags.direct_l1_fallback_enabled=false`. |
| L1-16 | `services/direct_l1.py:1786-1802` | Medium | L1 | Budget clamp по main-модели выполняется без проверки, включён ли fallback; dedicated с fallback OFF зря занижается чужим окном. |
| L1-17 | `services/model_capacity.py:176-180, 265-276` | High | shared | `UNKNOWN_WINDOW_DEFAULT=1_000_000` — честная оценка по комментарию, но `CapacityResult.effective_context_window` называется «effective»; потребители обязаны смотреть `source/confidence`. |
| L1-18 | `services/model_capacity.py:1597-1619` | Medium | shared | NanoGPT catalog: при наличии `max_output_tokens`, но отсутствии `context_length`, адаптер возвращает `None` и теряет output capability (partial metadata не переживается). |
| L1-19 | `services/model_capacity.py:1691-1704` | High | shared | Unknown model получает 1M `estimated_unknown`; `auto_budget.BudgetResult` не несёт confidence/proven_limit, поэтому L1-метаданные не показывают, что это оценка. |
| L1-20 | `services/auto_budget.py:159-177, 180-205, 235-288` | High | shared | `BudgetResult` не содержит `max_output_tokens`, `confidence`, `proven_limit`, `supports_reasoning`, `output_token_field`; output reserve = переданный `max_tokens`; capability уже резолвится внутри, но выбрасывается. |
| L1-21 | `services/response_extent.py:228-287` | Medium | shared | Уже есть model-aware `writer_max_output_tokens()` для Writer/tool-loop; L1 его не использует. Это не готовый L1-бюджет (возвращает физический max/None), но существующая точка capability, которую нельзя дублировать. |
| L1-22 | `services/mca_vision.py:2144-2221` | Medium | shared precedent | Уже есть reasoning-aware output budget (4096/16384, floor/ceiling) для vision. Это прецедент политики, а не второй L1-резолвер; L1 должен получить аналогичную явную политику, не копию имён. |
| L1-23 | `services/llm_client.py:571-577` | Medium | shared | `_sent_max_output_tokens()` читает только `max_tokens`; при переходе на `max_completion_tokens` телеметрия отправленного лимита будет врать. |
| L1-24 | `services/llm_client.py:541-554, 1945-1967` | High | L1/shared | `finish_reason` уже нормализуется, но `generate()` возвращает только `str`; L1 не видит truncation, хотя `generate_with_metadata()` её отдаёт. |
| L1-25 | `services/agentic_events.py:207-210` | Medium | L1/observability | `L1_PLAN` whitelist не содержит `failure_mode`, `finish_reason`, `output_limit`, `attempt`, `reasoning_tokens`; сейчас видно только `fallback` и class name в логе. |
| L1-26 | `web/app.js:27527-27531` | Medium | UI truth | Карточка L1 жёстко пишет «15 с (по умолчанию)», «512 (по умолчанию)», «1600 (по умолчанию)». После inherit-изменения это станет ложью. |
| L1-27 | `services/param_catalog.py:1673-1680` | Low | UI/docs | Описание «Небольшое значение держит шаг дешёвым и быстрым» оправдывает 512 и не описывает inherit/override. |
| L1-28 | `tests/test_asap7_direct_settings.py:62-63`; `tests/js/asap7_f2_direct_ui_test.js:114-115` | Low | tests | Тесты пинят старые дефолты; без обновления будут ложно-зелёными/красными. |

### Что уже сделано и не нужно повторять

- P0 SMART transport 2.58.206 уже в 2.58.214: `LLM_TIMEOUT=180`, `LLM_TOTAL_BUDGET=360`, hot-apply модели/адреса/политики, per-request timeout, fallback-окно. evidence: `plans/features/smart-corrective-01/evidence/p0-2026-11-16/llm-transport-slice-2.58.206.md`.
- `model_capacity.resolve_capacity()` уже имеет precedence `proven_limit → override → runtime → catalog → registry → estimated_unknown`, кэш по provider/host/model/override/route и `record_proven_limit()`. Новый реестр моделей не нужен.
- `auto_budget.resolve_stage_budget()` уже единственный бюджетный движок стадии; расширять его, не создавать второй.

## 3. Vision — gap list

| ID | file:line | Sev | Класс | Факт |
|---|---|---|---|---|
| V-01 | `services/mca_vision.py:1817-1833` | Critical | Vision | `download_telegram_file()` напрямую `bot.get_file()` + `bot.download()`; нет `read_local_file_bytes`, `local_file_path`, container→host нормализации, retry появления файла и cloud fallback из `media_download`. |
| V-02 | `services/mca_vision.py:3973-3996` | Critical | Vision | Download: `except VisionError` сохраняет detail, но общий `except Exception` → `vision_unavailable` без класса; причина отказа не доходит до события/очереди. |
| V-03 | `services/mca_vision.py:4235-4244` | Critical | Vision | `_note_breaker(success)`; вызывающий на transient-ошибках передаёт `True` (`3987-3988`, `4081-4082`), поэтому `vision_unavailable`/`vision_rate_limited` **сбрасывают** breaker, а не увеличивают streak. |
| V-04 | `services/mca_vision.py:3990-3996` | High | Vision | Generic exception path тоже `_note_breaker(True)` и теряет detail; неизвестный класс ошибки выглядит как успех для breaker. |
| V-05 | `services/mca_vision.py:4154-4167` | Medium | Vision | Retry budget 4 попытки; `vision_rate_limited` имеет окно 1 ч; transient download повторяется, но без класса причины. |
| V-06 | `services/mca_vision.py:4193-4217` | Medium | Vision | `_finish_analysis_or_job` считает retryable только `vision_unavailable`/`vision_rate_limited`; постоянные `getFile`/format/oversize должны быть отделены, иначе временное и постоянное смешиваются. |
| V-07 | `services/mca_vision.py:4676-4803` | Medium | Vision | Backfill re-arm уже включает `vision_unavailable`; не теряет transient навсегда. Проверить, что новый classifier не меняет этот контракт. |
| V-08 | `services/media_download.py:127-197` | — | shared transport | Уже есть `read_local_file_bytes` (3 попытки, traversal-guard) и `local_file_path`; это готовый локальный транспорт для Vision, не нужно писать третий. |
| V-09 | `services/media_download.py:200-236` | — | shared transport | `fetch_media_to_tmp` — общий путь voice/video/native/avatars; менять его поведение нельзя. Для Vision нужен bytes-вариант, а не tmp-файл. |
| V-10 | `handlers/voice_transcription.py:312`; `handlers/youtube.py:1391`; `handlers/video_download.py:839`; `services/native_media.py:177`; `web/api/avatars.py:159` | — | consumers | Все потребители общего транспорта; менять только additive, иначе регрессия голосовых/видео/аватаров. |
| V-11 | `services/mca_vision.py:2577-2597` | — | precedent | Vision HTTP parser уже обрабатывает content-parts и `finish_reason`; L1-нормализатор может повторить семантику, но не должен импортировать vision-модуль. |

## 4. APScheduler — gap list и измерение

| ID | file:line | Sev | Класс | Факт |
|---|---|---|---|---|
| S-01 | `services/summary_scheduler.py:157-170` | High | Scheduler | Тик 60 s, `max_instances=1`, `coalesce=True`, **без `misfire_grace_time`** → default 1 s. При 4–5 s lag WARN «missed». |
| S-02 | `services/summary_scheduler.py:244-260` | High | Scheduler/blocking | Тик последовательно `await generate_and_send(chat_id)` внутри job; долгий LLM/DB/send держит инстанс, возможны `maximum instances`/пропуски следующего тика. |
| S-03 | `services/memory_maintenance.py:347-456` | High | Scheduler | 8 interval-джоб (merge/review/wal/experience/intent heartbeat/legacy traits/embed recovery/initiative observer/communities), все без `misfire_grace_time` → 1 s. |
| S-04 | `services/memory_maintenance.py:703-710, 800-803` | High | Scheduler/blocking | `_tick_intent_heartbeat` синхронно (в рамках job) запускает полный initiative L1+L2 через `handle_initiative`; медленный LLM держит job и может давать overlap/misfire. |
| S-05 | `services/goodmorning_scheduler.py:86-115` | Medium | Scheduler | Тик 60 s без `misfire_grace_time` → 1 s. |
| S-06 | `services/lore_worker.py:426-439`; `services/dream_worker.py:548-660`; `services/nostalgia_worker.py:872-932` | Medium | Scheduler | Interval-джобы без grace. |
| S-07 | `services/memory_backup.py:56-77` | Medium | Scheduler/lifecycle | Cron backup без grace; MemoryJobStore не переживает рестарт, возможен пропуск окна. |
| S-08 | `services/uptime_heartbeat.py:43-61` | Low | Scheduler | Два interval-джоба без grace. |
| S-09 | `services/mca_vision.py:4314-4319` | — | Scheduler | Vision tick 5 s имеет `misfire_grace_time=30`; 4–5 s lag его **не** объясняет. Не трогать без данных. |
| S-10 | `services/anticliche_worker.py:443-452` | — | Scheduler | Grace 3600; не кандидат. |
| S-11 | `services/meme_initiative.py:1488-1495, 1708-1716` | Medium (suspect) | Blocking | Sync `sqlite3` + `time.sleep` в fallback-пути записи попытки; production 13.11.2026 уже давал 15.1 s заморозки на этом классе пути. Это **подозреваемый**, не доказанная причина 09:11–09:22. |
| S-12 | `services/image_normalize.py:212-216` | — | not a blocker | `normalize_jpeg_bytes_async` уже уходит в `asyncio.to_thread`; vision-нормализация сама event loop не блокирует. |

**Классификация WARN.** Без точного текста различать два класса:

1. `Run time of job ... was missed by 0:00:04.x` — планировщик не проснулся вовремя: event loop был занят CPU/синхронным I/O (или сам процесс был приостановлен). Это и есть вероятный класс трёх WARN.
2. `maximum number of running instances reached` — job живёт дольше интервала; это не «пропуск», а overlap. Для summary/intent это отдельный lifecycle-дефект.

**Что обязан собрать DevOps до фикса:** job id/имя, `scheduled_run_time`, фактическое время старта, длительность, `misfire_grace_time`, `coalesce`, `max_instances`, ближайший рестарт/деплой, статус работы (выполнена/пропущена/дубль). Плюс event-loop lag в окне 09:11–09:27 (замер существующим диагностическим прогоном, не новый production-сервис).

**Правило фикса:** explicit `misfire_grace_time`, согласованный с интервалом (например, 30–60 s для минутных тикеров), и/или устранение реального блокирующего участка. Увеличение grace без измерения и без проверки «не потеряно/не выполнено дважды» запрещено.

## 5. Минимальная целевая конструкция

### 5.1 Один capability/transport snapshot для L1

Не новый реестр и не второй resolver. Канонические источники остаются:

- capability: `services/model_capacity.CapacityResult` (`effective_context_window`, `max_output_tokens`, `source`, `confidence`, `proven_limit`);
- бюджет стадии: `services/auto_budget.BudgetResult`;
- transport: существующие `LLMClient._timeout`, `_budget`, `_max_retries`, backoff, fallback;
- слот: `direct_l1.resolve_l1_model()`.

Добавить immutable `L1RouteSnapshot` (в `direct_l1`/`turn_types`) и собирать его **один раз за ход** в `_resolve_turn_slot_meta()` после `resolve_l1_context_budget()`. Поля:

```text
base_url, model, api_key (не логируется), provider_class, dedicated
context_window, window_source, window_confidence, proven_limit
max_output_tokens, max_output_source, output_token_field
supports_reasoning, supports_tools, capability_source
timeout_seconds, total_budget_seconds, max_retries, backoff_base/cap/jitter
```

Правила:

- `BudgetResult` расширить аддитивно полями из `CapacityResult` (max_output/confidence/proven_limit/capability/source), чтобы не делать второй async-резолв.
- `resolve_l1_context_budget(..., output_tokens=snapshot.max_output_tokens)` — input и output разделены; 512 больше не участвует в reserve.
- В `_execute_turn` main и dedicated получают **один и тот же** snapshot; при ladder на main строится **новый** snapshot main-модели (не переиспользуется dedicated endpoint/key).
- `LLMClient.generate_with_metadata(..., route=snapshot, allow_provider_fallback=False)` — аддитивные kwargs; при route клиент использует зафиксированные model/base/key/output field/timeout/budget и не подменяет маршрут глобальным fallback. Остальные потребители без route сохраняют текущее поведение байт-в-байт.
- `dedicated_generate` использует тот же snapshot; возвращает `LLMCompletion` (один caller — `_execute_turn`; тесты monkeypatch-ят функцию, не распаковывают tuple).

### 5.2 Один нормализатор ответа

В `services/llm_client.py` — чистая функция `normalize_chat_completion(data, *, model="") -> NormalizedCompletion`:

```text
text, content_kind (text|parts|null|empty), reasoning, tool_calls,
finish_reason (norm/raw), usage, failure (enum|null)
```

`failure`: `empty_content`, `reasoning_only`, `truncated_reasoning`, `truncated_output`, `tool_calls_only`, `no_choices`, `provider_error`, `invalid_json`.

Использование:

- `generate_with_metadata()` — нормализатор, при failure `LLMBadResponseError(message, reason=failure, finish_reason=...)`; текст сообщений существующих тестов сохранить.
- `generate_chat()` — тот же нормализатор; content-parts и reasoning-only сохраняют текущую семантику; tool_calls не теряются.
- `dedicated_generate()` — тот же нормализатор, без третьей копии.
- `generate()` остаётся текстовым фасадом; пустой ответ по-прежнему ошибка, но с машинной причиной.
- HTTP 200 с `error` внутри/без `choices` — `provider_error`, не «пустой content».
- `finish_reason=length` + пустой content + reasoning → `truncated_reasoning`; `length` + непустой content → `truncated_output`; reasoning-only + `stop` → `reasoning_only`.

### 5.3 L1 наследование и owner override

- `DIRECT_L1_TIMEOUT_SECONDS`/`DIRECT_L1_MAX_OUTPUT_TOKENS` меняют смысл: `0` = inherit (sentinel), а не 15/512.
- `l1_timeout_seconds()`/`l1_max_output_tokens()`:
  - если hot-ключ **явно задан** и >0 — owner override, сохраняется, `source=owner_override`; если он ниже transport — WARN/диагностика, не сброс;
  - если не задан — наследование transport: per-attempt timeout = действующий `models.llm_timeout` (180), total deadline = `models.llm_total_budget` (360), retries/backoff — действующая политика; L1 не заводит свой вечный дедлайн.
- Убрать `asyncio.wait_for(..., 15)` из main L1; outer deadline = snapshot.total_budget_seconds, per-attempt — snapshot.timeout_seconds. Отмена/зависание остаются ограничены transport-политикой.
- Явный owner override 15/512 **не перезаписывать**; показывать `source=owner_override` и предупреждение «ниже transport-политики». Если recon покажет, что в prod hot-ключей нет (наиболее вероятно), новые значения действуют автоматически.
- Output budget L1:
  - explicit override > 0 и ≤ proven max → он;
  - иначе provider catalog/runtime `max_output_tokens` (если известно) → `min(physical_max, schema_target + reasoning_headroom)`;
  - `supports_reasoning` — только из provider metadata (NanoGPT `capabilities`/аналог); при отсутствии metadata headroom = 0, а фактический `finish_reason=length` даёт один bounded retry с увеличенным budget;
  - `schema_target` выводится из закрытых кап полей L1-схемы (`RESPONSE_ACT_MAX`, `TONE_MAX`, `CAPABILITIES_MAX`, `EXTERNAL_CLAIMS_MAX` и т.п.) и наблюдаем; **не** 512 и не «ещё одна произвольная константа»;
  - итог всегда `min(output_budget, physical_max, context_window - input_tokens)`; `output_source`/`confidence` в meta.
- 1M остаётся только `estimated_unknown`; в L1 meta добавляются `window_confidence`, `proven_limit`, `window_source`; `source=model_window_estimated` вместо «model_window» для оценки.

### 5.4 Retry/repair matrix L1 (не слепой повтор)

| Причина | Действие | Предел |
|---|---|---|
| `truncated_output`/`truncated_reasoning` | один retry с увеличенным output budget (до physical max) + repair-аннотация | +1 попытка |
| `reasoning_only` (stop) | один repair с требованием только JSON, тот же budget | +1 попытка |
| `empty_content` (stop) | один repair; если снова пусто — deterministic fallback | +1 попытка |
| `tool_calls_only` | repair; инструменты L1 не исполняет; повторный tool_calls — fallback | +1 попытка |
| `provider_error`/`no_choices` | один retry по transport-политике; затем fallback | +1 попытка |
| 4xx incompatible (`max_tokens`/temperature/response_format) | один retry без/с заменой параметра, memo на route; не повторять тот же payload | +1 попытка |
| 429/5xx/timeout | retry/backoff по transport; после исчерпания — fallback | по политике |
| invalid JSON | один bounded repair (существующий D14) | 1 |

Все исходы: `success`, `compatibility_repaired`, `retry_success`, `provider_fallback`, `deterministic_fallback`, `failed`; в `L1_PLAN`/diagnostics — `failure_mode`, `finish_reason`, `output_limit`, `attempt`, `usage`, `reasoning_tokens` (R17-safe).

### 5.5 Dedicated slot: ключи по endpoint

- `resolve_l1_model()` возвращает coherent triple:
  - dedicated base/model/key все пусты → inherit main целиком;
  - dedicated base отличается от main и key пуст → **не** подставлять main key; `config_error=dedicated_key_required`, слот не используется, honest ladder/диагностика;
  - dedicated base совпадает с main (или не задан) → main key допустим;
  - dedicated key задан, base/model пусты → main endpoint/model с dedicated key (явный выбор владельца).
- `resolve_l1_context_budget` clamp по main-fallback только при `l1_fallback_enabled()`.
- UI: «Пусто — наследует ключ основной» заменить на «пусто — наследует, только если endpoint совпадает; иначе требуется свой ключ».

### 5.6 Vision: один bytes-транспорт

В `services/media_download.py` добавить **bytes**-хелпер (не третий сервис, не менять `fetch_media_to_tmp`):

```text
fetch_telegram_file_bytes(bot, file_id, *, attempts=3, sleep=1.0) -> bytes
  1) local: read_local_file_bytes (3 попытки, traversal-guard, container→host)
  2) cloud: bot.get_file → bot.download(BytesIO)
  3) typed MediaDownloadError(stage=get_file|local_read|cloud_download, class)
```

`mca_vision.download_telegram_file()` делегирует в него, сохраняя сигнатуру/`DownloadedImage`; `MCA_VISION_DOWNLOAD_CONCURRENCY` остаётся внешним семафором. Классификация:

- `get_file` failure → `vision_unavailable`, detail `get_file:<Class>`;
- local file missing/lag → transient `vision_unavailable`, detail `local_read:missing`;
- permission/invalid file_id → постоянный класс (`vision_missing_source`/`vision_unavailable` по существующему словарю), без бесконечного retry;
- cloud transport/timeout → transient `vision_unavailable`, detail `cloud_download:<Class>`;
- validate/normalize → `vision_unreadable`/`vision_unsupported` с прежним detail.

`_note_breaker`: transient/unknown failure → `False`; success → `True`. Исправить оба call site; добавить тест «3 transient → breaker open; success → reset».

Retry/requeue/CAS/backfill/wakeup: не менять существующие `_finish_analysis_or_job`, `set_next_retry`, `finish_media_analysis(expected_revision)`, `backfill_sweep`, `notify_analysis_ready`; только корректно классифицировать причины.

### 5.7 Scheduler: по факту

1. До фикса — собрать точные job id/времена (DevOps), замерить lag.
2. Если подтверждён late tick без потери работы: явный `misfire_grace_time` (30–60 s для минутных/5-минутных тикеров), `coalesce=True`, `max_instances=1`; доказать claim/CAS-идемпотентность и отсутствие дублей.
3. Если подтверждён блокирующий участок: убрать sync CPU/IO из event loop (`asyncio.to_thread`/bounded batch) или вынести в существующий фоновый worker. Не «лечить» только grace.
4. Если подтверждён долгий job (summary/intent): не увеличивать grace, а развести claim и обработку (по образцу vision `_tick` → background task) либо ограничить время чата; проверить durable run/claim.
5. Lifecycle: MemoryJobStore не переживает рестарт; для interval-тикеров это допустимо, для cron backup — проверить, что пропуск восстанавливается следующим запуском или существующим durable job; не создавать новый job store.

## 6. Write scopes и порядок

Серийно:

1. **L1-A (foundation):** `services/model_capacity.py`, `services/auto_budget.py`, `services/llm_client.py`, `services/agentic_events.py`, `config/settings.py`, новые/обновлённые unit-тесты. Владелец: capability/transport/normalizer.
2. **L1-B (integration):** `services/direct_l1.py`, `services/direct_chat_service.py`, `services/turn_types.py`, `services/param_catalog.py`, `web/app.js`, `tests/test_asap7_direct_settings.py`, `tests/js/asap7_f2_direct_ui_test.js`. Зависит от L1-A; меняет L1 ladder/override/UI.
3. **Integration/evidence:** после L1-B, Vision и Scheduler-A; кросс-тесты и evidence.

Параллельно (disjoint files):

- **Vision:** `services/media_download.py` + `services/mca_vision.py` (download/breaker/classification; строку scheduler `4314-4319` не менять) + tests. Независим от L1.
- **Scheduler-A (config only):** `services/summary_scheduler.py`, `services/goodmorning_scheduler.py`, `services/memory_maintenance.py`, `services/lore_worker.py`, `services/dream_worker.py`, `services/nostalgia_worker.py`, `services/memory_backup.py`, `services/uptime_heartbeat.py` — explicit grace/coalesce/lifecycle. Независим от L1/Vision.
- **Scheduler-B (blocker):** только после измерения; файл-виновник (`summary_generator`/`memory_backup`/`meme_initiative`/иной). Не начинать спекулятивно.

Не параллелить: `services/llm_client.py` (L1-A) и `direct_l1`/`direct_chat_service` (L1-B); `config/settings.py` (L1-A) и любые scheduler-правки, если они меняют те же настройки; `param_catalog` и UI-тесты с L1-B.

## 7. Контракты, которые нельзя ломать

- `LLMClient.generate()` → `str`; пустой ответ → `LLMBadResponseError` (существующие Chat/Direct/Initiative/Factcheck/Summary).
- `LLMClient.generate_with_metadata()` → `LLMCompletion`; аддитивные поля, существующие потребители не меняют поведение.
- `generate_chat()` → `LLMChatResult`; `content=None` + `tool_calls` остаётся валидным tool-ответом; reasoning не публикуется как ответ.
- `dedicated_generate` — один caller; при смене return type обновить только `_execute_turn` и тесты, не создавать второй парсер.
- `fetch_media_to_tmp`/`read_local_file_bytes`/`local_file_path` — поведение voice/video/native/avatars байт-в-байт.
- `download_telegram_file` — сигнатура и `DownloadedImage`; Vision consumers (`process_asset_job`, `tool_router`) не меняют контракт.
- BYOK: `_resolve_api_key_and_source` не меняется; dedicated key не уходит на другой endpoint; ключи/пути/URL не логируются (R17).
- `finish_media_analysis(expected_revision)`, `set_next_retry`, `backfill_sweep`, `notify_analysis_ready` — не менять семантику.
- `model_capacity`/`auto_budget` публичные поля — только аддитивно; `source/confidence` не подменять на «verified».
- Owner model/endpoint/keys/prompts/flags не менять; никаких `if model contains glm` и списков коммерческих имён.
- Никаких новых реестров, download-сервисов, observability-систем, флагов «на всякий случай».

## 8. RED→GREEN (дискриминативные сценарии)

### L1

1. **Реальный/контрактный main GLM route:** snapshot содержит точный model/base/provider; payload `max_tokens` (или подтверждённый `max_completion_tokens`), effective output ≥ schema_target и ≠ 512; timeout = transport, ≠ 15; ответ — валидный L1 JSON; `fallback=""`.
2. **Смена модели без рестарта:** hot model A → B → A между ходами; каждый ход использует свой snapshot; кэш capability не залипает; in-flight snapshot не меняется.
3. **Unknown model с metadata:** catalog window+max_output; budget использует их; `source=provider_catalog`, `confidence=verified`.
4. **Unknown model без metadata:** 1M только planning; `confidence=estimated`; output budget — schema_target, не 512; в meta нет «гарантированного 1M».
5. **Proven limit < 1M:** `record_proven_limit(32768)`; effective window/budget ≤ 32768; override > proven клампится; `clamped_by_proven_limit=true`.
6. **Сохранённый owner override:** hot `limits.direct_l1_max_output_tokens=700`, `timeout=20`; значения побеждают inherit, `source=owner_override`, не сбрасываются; WARN при ниже transport.
7. **Reasoning-only:** content=null, `reasoning_content` непустой, `finish_reason=stop`; L1 не принимает reasoning как план; один repair; при повторе — deterministic fallback; reasoning не публикуется.
8. **finish_reason=length + пустой content:** один retry с увеличенным output budget (≤ physical max), не идентичный payload; при повторном truncation — fallback с `failure_mode=truncated`.
9. **finish_reason=length + непустой обрезанный JSON:** retry с увеличенным budget; не blind repair с 512.
10. **content-parts:** content list `[{type:text,text:...}]`; нормализуется в строку; план парсится.
11. **tool_calls-only:** L1 не исполняет инструменты и не считает это планом; один repair; повтор — fallback.
12. **HTTP 200 + `error` внутри / нет choices:** `provider_error`/`no_choices`; один retry; затем fallback; тело/ключи не логируются.
13. **4xx incompatible:** `max_tokens` отклонён → один retry с `max_completion_tokens`, memo; повторно то же поле не отправляется.
14. **Timeout/429/5xx:** per-attempt timeout transport; total deadline; retry/backoff по политике; deterministic fallback после исчерпания; нет скрытых 15 s.
15. **Dedicated L1:** свой endpoint/key/model; main key не уходит на чужой endpoint; budget clamp по main только при fallback ON; dedicated failure → main snapshot.
16. **Repair:** invalid JSON → ровно 1 repair с аннотацией; usage записан для обеих попыток; нет двойного provider-fallback.
17. **Existing consumers:** `generate` empty → `LLMBadResponseError`; `generate_chat` null content + tool_calls → tool_calls сохранены; Factcheck/Summary/Direct тесты зелёные.
18. **Телеметрия:** `L1_PLAN` содержит `failure_mode`, `finish_reason`, `output_limit`, `attempt`; нет raw prompt/content/key.

### Vision

1. Локальный Bot API, относительный путь, файл есть → bytes прочитаны локально, cloud download не вызван.
2. Локальный Bot API, контейнерный `/var/lib/telegram-bot-api/...` → нормализация к host-корню, traversal-guard.
3. Файл появляется через 1–2 s → 3 попытки local read, успех.
4. Облако/локального файла нет → `bot.download` fallback, bytes валидны.
5. `get_file` failure → detail `get_file:<Class>`, transient retry/requeue.
6. Permission denied/invalid file_id → постоянный класс, detail без пути/токена, без бесконечного retry.
7. Timeout/network → `vision_unavailable`, retry, breaker streak +1 (не reset).
8. Oversized/unreadable → `vision_unreadable`, без бесконечного retry; normalization rescue не маскирует постоянный формат.
9. Альбом из двух изображений → оба актива, без потери/дубля.
10. Конкурентные джобы одного актива → CAS/идемпотентность, одна analysis-строка.
11. `_note_breaker`: 3 transient → breaker open; success → reset; generic exception считается failure.
12. Готовый анализ доступен потребителю без нового пользовательского запроса (существующий renderer/context path).
13. Регрессия voice/video/native/avatars: `fetch_media_to_tmp` тесты без изменений.

### Scheduler

1. Управляемый 5 s event-loop block → воспроизвести WARN; после fix — либо late tick выполнен по grace, либо доказанно безопасно пропущен; дублей нет.
2. Summary tick с долгим run → нет `maximum instances`/потери run; следующий тик coalesce; run-запись durable.
3. Vision tick при 5 s block → не затронут (grace 30 s), WARN нет.
4. Рестарт около cron backup → работа выполнена или следующий запуск восстанавливает; durable состояние сохранено.
5. Замер lag: обычная vision/summary нагрузка не даёт >1 s lag; если даёт — найден и исправлен конкретный блокирующий участок.
6. Controlled misfire + coalesce → job выполнен ровно один раз.
7. `meme` fallback path: sync sqlite/`time.sleep` не блокирует loop дольше допустимого (или переведён в thread); тест с недоступным writer.

## 9. Приёмка и observation boundary

**До релиза (обязательно):** unit/contract RED→GREEN по списку; интеграционный harness с fake transport для всех трёх подсистем; Reviewer независимо проверяет negative scenarios, не только happy path.

**Реальный provider route:** если у агентов есть доступ — один контролируемый вызов выбранной GLM-модели с проверкой фактического model ID, endpoint, payload fields, finish_reason, usage и structured JSON-плана. Заглушка не заменяет этот прогон. Если доступа нет — честно `unverified`, не `VERIFIED`; остальные локальные/интеграционные проверки выполнить.

**После деплоя (mandatory event evidence):**

- L1: событие `L1_PLAN` с `source=main`, `fallback=""`, `failure_mode` отсутствует/`success`, реальный model/provider и effective output/timeout; нет deterministic fallback на обычном валидном ответе.
- Vision: `pipeline_stage_event` download success с классом; при отказе — detail-класс; breaker streak не сбрасывается на transient; нет девяти безымянных `vision_unavailable` подряд.
- Scheduler: WARN либо отсутствуют, либо классифицированы с job id и доказанным отсутствием потерянной/дважды выполненной работы; lag измерен.
- Effective config: `models.llm_model_name`, endpoint class, `models.llm_timeout`/`llm_total_budget`, `models.llm_max_retries`, L1 hot keys (present/absent), flags; сохранённые owner overrides не перезаписаны.
- Health/disk/version/schema/identity — по действующим правилам проекта.

**Nonblocking:** длительное наблюдение за редкими 429/5xx и естественными misfire — отдельно, не держит P0 открытым.

## 10. Риски и что нельзя менять

- Наследование 180/360 вместо 15 s увеличивает максимальное время ожидания L1; это должно быть видно в latency/метриках. Не вводить новый скрытый 15 s «для отзывчивости» — отзывчивость регулируется общей transport-политикой и явным owner override.
- Больший output budget увеличивает стоимость; ограничивать physical max/context, не «щедрым 1M». Не отправлять гигантский `max_completion_tokens` без подтверждённой необходимости.
- Provider metadata может отсутствовать; 1M остаётся оценкой. Не выдавать `estimated` за verified.
- Vision breaker после исправления начнёт реально открываться на серии transient-ошибок; cooldown/успех должны быть проверены, чтобы не остановить очередь навсегда.
- Scheduler grace может привести к позднему запуску; идемпотентность claim/CAS обязательна.
- UI/каталог: изменения описаний/дефолтов ломают pinned hashes/TSV; обновлять существующие baselines, не создавать новый каталог.
- Не менять: owner model/endpoint/keys, промпты, речевые настройки, флаги, `fetch_media_to_tmp` поведение, R17-политику, схему БД.
- Не добавлять: второй model resolver/detector, второй download-сервис, вторую observability, новые флаги «на всякий случай», per-model hardcode.

## 11. Что должен подтвердить recon (до реализации/для приёмки)

1. Точный deployed SHA/ветка и effective hot-config: main model ID (полный namespace/suffix), provider class, endpoint type, `models.llm_timeout`, `llm_total_budget`, `llm_max_retries`, `models.llm_model_name` source (PG/env).
2. Есть ли явные `limits.direct_l1_timeout_seconds`/`direct_l1_max_output_tokens` в `bot_settings`/PG; их происхождение и значения. Если нет — inherit-путь; если есть 15/512 — owner override сохраняется и диагностируется.
3. Точные три APScheduler WARN: job id/имя, `scheduled_run_time`, фактическое время, длительность, `misfire_grace_time`, `coalesce`, `max_instances`, рестарт/деплой, исход работы.
4. Девять Vision-событий: asset_id/job_id, stage, `reason_code`, detail, попытки, финальный статус; фактический класс исключения (getFile/local/cloud/validate).
5. Реальный provider route доступен для контролируемого вызова; иначе — честно unverified.
6. Есть ли в коде/конфиге prior `fix/p0-llm-transport` изменения, не вошедшие в 2.58.214 (по факту 2.58.214 содержит transport hot-apply; не переписывать заново).

## 12. Итоговая рекомендация

Не делать «косметический except» и не поднимать grace вслепую. Порядок:

1. L1-A: capability/transport snapshot из существующих `model_capacity`/`auto_budget` + единый нормализатор в `llm_client`.
2. L1-B: inherit 15/512 → transport, output budget по схеме/метаданным, retry matrix, dedicated key/endpoint safety, L1-метаданные.
3. Vision: bytes-хелпер в `media_download`, `mca_vision` делегирует; классификация; `_note_breaker` fix.
4. Scheduler: сначала измерение, затем explicit grace и/или устранение конкретного блокирующего участка; проверить отсутствие дублей/потерь.
5. Интеграционный прогон, Reviewer, controlled deploy; обязательные postdeploy events; residual risks/backlog отдельно.

**Не VERIFIED** до фактического deployed SHA, реального provider-прогона (или честной фиксации недоступности) и postdeploy-событий.

---

## 13. Scheduler deep-dive (post-recon `d6888161`, 2026-11-17)

Read-only доработка по scheduler-слайсу. Recon `d6888161` дал последовательность
логов, но не назвал синхронную операцию. Ниже — статическая трасса. Runtime
stack sample не снимался (recon был read-only), поэтому формулировка точная:
найден **единственный** sync-вызов с 5-секундным пределом на пути тика; его
5.05 s совпадает с наблюдаемым блоком.

### 13.1 Точное место блока

Путь `summary_job` до первого `await`-а, который может ждать 5 s:

```text
services/summary_scheduler.py:232-236
  await claim_slot_if_due(kind="summary", db=..., chat_id=..., ...)

services/slot_claims.py:410-449  (async def, но внутри sync store)
  :427  store = slot_claim_store_of(db)          # sync, только путь
  :443  granted = store.try_claim(...)           # ← БЕЗ await, sync
  :469  marked  = store.try_claim(...)           # ← тот же sync-вызов

services/slot_claims.py:269-303  (def try_claim, обычная sync-функция)
  :282  conn = _connect(self.path)
  :284  cursor = conn.execute(_INSERT_CLAIM_SQL, ...)   # write
  :293  cursor = conn.execute("UPDATE slot_claims ...") # write (CAS)

services/slot_claims.py:210-215
  sqlite3.connect(path, timeout=5, isolation_level=None,
                  check_same_thread=False)
  PRAGMA busy_timeout = 5000
```

Почему это и есть блок:

- `INSERT OR IGNORE`/`UPDATE` — **write** к общей SQLite-БД (`local_database.db`,
  3.88 GB по recon). Если в этот момент другой писатель держит write-lock,
  `sqlite3` ждёт до `busy_timeout=5000` мс **в вызывающем потоке**.
- Вызывающий поток — event loop: `try_claim` вызывается из `async def
  claim_slot_if_due` без `asyncio.to_thread`. Поэтому ждёт не только claim, а
  весь процесс: не выполняются другие APScheduler-тики.
- 5.05 s = 5 s busy timeout + ~50 ms на открытие/закрытие/планировщик. Это
  точное совпадение с 09:21:53.785 → 09:21:58.833.
- Блок находится **до** `generate_and_send` (`summary_scheduler.py:244-249`),
  поэтому 5 s — не LLM/L1/сеть. Summary-генерация в этом тике могла вообще не
  начаться (вердикт claim мог быть `skip_busy`/`skip_expired`).
- Второй такой же sync-вызов — `slot_claims.py:469` (ветка «окно прошло»,
  `fired=0`); он также может ждать 5 s.
- `goodmorning_scheduler.py:161` вызывает тот же `claim_slot_if_due`; поэтому
  goodmorning может быть как жертвой, так и первым заблокировавшим тиком, если
  его claim стартует раньше. В наблюдаемом окне первым был summary.

**Чем доказано статически:** на пути `_tick` до генерации нет другого
sync-вызова с 5-секундным пределом: `hot.get` — in-memory; `summary_effective_enabled`
— async PG/chat_params; `claim_slot_if_due` — async-обёртка, но её store-sync
операция не обёрнута; `asyncio.timeout` относится только к последующей
генерации. `slot_claims._connect` — единственное место с явным `timeout=5` и
`busy_timeout=5000`, а `try_claim` — единственная запись в этом пути. Runtime
stack sample (py-spy/faulthandler) подтвердил бы конкретного держателя lock, но
для фикса он не обязателен: синхронное ожидание в loop доказано по управляющему потоку.

**Тот же класс, не доказанный в 09:21:** `services/publication_coordination.py:280-285`
использует такой же `sqlite3.connect(timeout=5)` + `busy_timeout=5000`;
`PublicationCoordinator.precheck/acquire/begin_sending/release/claim_manual_priority`
вызывают sync `SqliteClaimStore` из async-методов (`:782`, `:874`, `:906`,
`:917`, `:930`). Это может дать такие же 5-секундные блоки в
инициативе/nostalgia/meme, но в summary-тике эта ветка не является первым
шагом. Включить в тот же аудит/фикс, если тест воспроизводит блок.

### 13.2 LLM внутри тика?

Да, `summary_scheduler._tick` после claim вызывает
`await self._generator.generate_and_send(chat_id)` (`:244-249`) — полный
summary-пайплайн (L1/L2, память, публикация). Recon показывает, что такой
прогон может длиться 12–13 минут и даёт серию `maximum number of running
instances reached` (01:01–01:13, 07:01–07:13). Это **отдельный lifecycle-дефект**
(долгий job), не объяснение 5-секундного блока: блок заканчивается до
LLM-вызова и не содержит LLM-латентности. Ждать L1-фикс для scheduler-слайса
не нужно; L1 и scheduler — разные причины (recon §6).

### 13.3 Джобы с заводским `misfire_grace_time=1 s`

APScheduler 3.10/3.11: если `misfire_grace_time` не задан, действует 1 s.
`coalesce=True`/`max_instances=1` уже стоят у перечисленных джоб, но grace
остаётся 1 s.

| job / файл | интервал | grace сейчас | безопасный явный grace | почему |
|---|---|---|---|---|
| `summary_job` — `summary_scheduler.py:163-170` | 60 s | 1 s default | 30 s | claim/due window 120 s; late tick либо claim текущего слота, либо честный `skip_expired`; дубля нет. Не заменяет B1. |
| `goodmorning_job` — `goodmorning_scheduler.py:106-113` | 60 s | 1 s | 30 s | тот же `claim_slot_if_due`, due 120 s; late tick не дублирует утро. |
| `nostalgia_tick` — `nostalgia_worker.py:926-932` | `qnd_heartbeat_seconds` (default ~60 s) | 1 s | 30 s | semantic lease/stale + `nostalgia_log`; late tick исполняет наступившее событие или честно `missed`; дубля нет. |
| `uptime_heartbeat` — `uptime_heartbeat.py:56-58` | 60 s | 1 s | 30 s | один INSERT на прогон (`:26,67-80`); late sample не восстанавливает пропущенную минуту, но не создаёт дубль того же запуска. Это не замена B1. |
| `uptime_cleanup` — `uptime_heartbeat.py:59-61` | 1 h | 1 s | 300 s | идемпотентный DELETE по retention. |
| `lore_tick` — `lore_worker.py:432-439` | `lore_tick_minutes` (30) | 1 s | 60 s | PG advisory lock + period/cooldown; late tick безопасен. |
| `dream_tick` / `deep_sleep_tick` — `dream_worker.py:648-660` | ~60 min | 1 s | 300 s | `_run_lock`/`_deep_lock`, durable watermark/log; late tick безопасен. |
| memory maintenance: experience/initiative/embed/communities/traits — `memory_maintenance.py:385-456` | 5–15 min | 1 s | 60 s | durable/claim-состояние; late tick безопасен. Intent/initiative внутри job запускают полный L1+L2 — grace не лечит долгий runtime; нужен B2. |
| memory merge/review/WAL — `memory_maintenance.py:351-375` | 1 h–дни | 1 s | 300–3600 s | редкие обслуживающие проходы; late run безопасен; WAL checkpoint короткий. |
| `memory_backup_job` — `memory_backup.py:70-78` | daily cron | 1 s | 3600 s | late backup лучше пропуска; проверить отсутствие дубля файла и disk retention. Не маскировать сбой backup. |
| `vision_media_tick` — `mca_vision.py:4314-4319` | 5 s | **30 s** | не менять | 4–5 s lag покрыт; менять только по отдельному измерению. |
| `anticliche` — `anticliche_worker.py:443-452` | weekly | **3600 s** | не менять | не кандидат. |

**Где grace — маскировка:**

1. Если ставить grace на `summary_job`/`goodmorning_job`, не устранив
   sync-wait в `slot_claims`, WARN исчезнет, но 5-секундные задержки останутся
   и будут бить по другим джобам/HTTP/Telegram. Это запрещено.
2. `summary_job` с 12–13-минутным прогоном: grace не спасает от
   `max_instances=1` и от пропуска due-окон других чатов; нужен claim-first/
   spawn/backpressure (B2), а не grace.
3. `uptime_heartbeat`: grace сохраняет поздний sample, но **не заполняет**
   пропущенную минуту; нельзя отчитываться «разрывов нет» после grace.
4. `memory_backup`: большой grace может увести backup в активные часы; нужен
   bounded grace и проверка disk/retention, а не «лишь бы не пропустило».
5. `vision`/`anticliche`: grace уже адекватен; менять нельзя без данных.

### 13.4 Scheduler-A (config/lifecycle) и Scheduler-B (blocker)

**Scheduler-A — явный grace/lifecycle, без изменения логики работ:**

- `services/summary_scheduler.py:163-170` — `misfire_grace_time=30`.
- `services/goodmorning_scheduler.py:106-113` — `misfire_grace_time=30`.
- `services/nostalgia_worker.py:926-932` — `misfire_grace_time=30`.
- `services/uptime_heartbeat.py:56-61` — heartbeat 30 s, cleanup 300 s.
- `services/lore_worker.py:432-439` — 60 s.
- `services/dream_worker.py:648-660` — 300 s.
- `services/memory_maintenance.py:385-456` — 60 s для 5–15-минутных;
  `:351-375` — 300–3600 s для часовых/суточных.
- `services/memory_backup.py:70-78` — 3600 s.
- Не менять `mca_vision.py:4314-4319` (30 s уже есть) и
  `anticliche_worker.py:443-452` (3600 s уже есть).

Значения не универсальные: каждое ≤ интервала и ≤ собственного due/lease
окна джобы. Для `summary`/`goodmorning` 30 s < due 120 s; late tick либо
возьмёт текущий слот, либо честно зафиксирует `missed_slot_expired`.

**Scheduler-B1 — убрать sync SQLite из event loop (primary):**

- `services/slot_claims.py:443` и `:469`: заменить
  `store.try_claim(...)` на
  `await asyncio.to_thread(store.try_claim, ...)`.
- `SqliteSlotClaimStore` остаётся sync и атомарным (отдельное соединение,
  `INSERT OR IGNORE`/CAS), меняется только поток ожидания. `timeout=5` можно
  сохранить: ожидание теперь в worker-thread, не в loop.
- `claim_slot_if_due` уже async; добавить `import asyncio`.
- Это минимальный фикс: не менять схему `slot_claims`, не переводить весь
  DatabaseService, не создавать второй claim-store.

**Scheduler-B2 — backpressure summary (после B1):**

Сейчас `_tick` переплетает claim и генерацию по чатам: если первый чат
генерируется 12–13 мин, claim следующего чата откладывается и его due-окно
120 s может истечь (`skip_expired`) — работа теряется. Минимальный фикс:
разделить фазы в `summary_scheduler.py:203-249`:

1. первый проход: для всех target-чатов сделать `summary_effective_enabled` +
   `claim_slot_if_due`, собрать `due_chats` (порядок сохранить);
2. второй проход: `generate_and_send` только для `due_chats` (последовательно,
   с существующим `chat_timeout`).

Это не добавляет конкурентности и не меняет per-chat permit pool; все слоты
бронируются до долгого прогона, поэтому late-claim не теряет due-окно.
`max_instances=1` и `coalesce` остаются; `maximum instances` при 12-мин
прогоне — ожидаемая семантика, не потеря работы (recon). Если после замера
нужна параллельность, только тогда — bounded semaphore/spawn, не «на всякий
случай».

**Scheduler-B3 — same-class sync claim stores (audit):**

`services/publication_coordination.py` (`_connect:280-285`; вызовы store в
`precheck:782`, `acquire:874`, `begin_sending:906`, `release:917`,
`claim_manual_priority:930`) имеет тот же 5-секундный sync-wait. Если
контролируемый тест воспроизводит блок в initiative/nostalgia/meme, обернуть
эти store-вызовы в `asyncio.to_thread` (или дать им async-адаптер) в том же
слайсе. Не менять publish-контракт/таблицу; отправители и release-event
сохраняются.

**Scheduler-B4 — остальные sync SQLite вне тика:**

`services/meme_initiative.py:1488-1495,1708-1716` (sync `sqlite3`/`time.sleep`
в fallback-пути), `services/memory_backup.py:260-284` (`sqlite3` read-back
только в migration-backup, не daily). Это не доказано в 09:21; аудит/backlog
или тот же `to_thread`, если появляется в loop-профиле. Не трогать
`memory_backup._tick`/`VACUUM INTO` без отдельного замера.

### 13.5 Тесты/приёмка

1. **Deterministic loop-block test (B1):** temp SQLite DB; соединение A
   держит `BEGIN IMMEDIATE` 0.5–1 s; задача `claim_slot_if_due` ждёт; параллельный
   probe `await asyncio.sleep(0.01)` считает итерации. RED: max gap ≈ lock
   time; GREEN: max gap < 100 ms, claim завершается после release/таймаута,
   ровно один claim. Тест не должен занимать 5 s: timeout можно уменьшить
   monkeypatch-ем `_connect`/`busy_timeout` или держать lock 0.5 s.
2. **APScheduler misfire:** AsyncIOScheduler с blocker-джобой, синхронно
   блокирующей loop 0.5 s; victim с grace 0.1 s → skip; victim с grace 5 s →
   один запуск; `coalesce=True`; после fix blocker не блокирует loop.
3. **Claim-first summary:** два чата due; первый `generate_and_send` блокирует;
   проверить, что `slot_claims` для второго чата создана до завершения первого,
   второй не получил `missed_slot_expired`, ровно один `fire` на слот.
4. **Uptime no duplicate:** fake PG pool считает INSERT; один запуск
   `_heartbeat` → ровно один INSERT; controlled late/misfire → ровно один
   INSERT на запланированный запуск; два разных запуска — две строки (это не
   дубль).
5. **Static job contract:** старт каждого сервиса с fake deps; инспекция
   `scheduler.get_jobs()`: у interval/cron-джоб `misfire_grace_time` задан
   явно и ≥ ожидаемого; whitelist только vision/anticliche. Это ловит
   регрессию «снова default 1 s».
6. **Same-class publication:** если B3 включён — writer-lock + probe для
   `PublicationCoordinator.acquire/release`; RED/GREEN как B1; отправители/
   release-event не меняются.
7. **Postdeploy:** `summary_job` больше не даёт 5-секундных пауз; три WARN
   09:21-типа отсутствуют; `uptime_events` не имеет разрывов 120 s, вызванных
   этим блоком; `slot_claims`/`nostalgia_log`/`summary_runs` — без дублей;
   event-loop lag измерен до/после.

### 13.6 Риски

- `asyncio.to_thread` переносит ожидание в default executor: при массовых
  claim-ах возможна очередь потоков; claim-и короткие, но нужен bounded
  параллелизм (существующий tick/лимит чатов) и тест.
- Grace может сдвинуть запуск к следующему интервалу; `coalesce=True` и
  due/lease-окна обязательны; для `uptime` late sample не восстанавливает
  пропущенную минуту — не выдавать это за отсутствие разрыва.
- Claim-first summary меняет порядок «claim→generate» на «claim all→generate»;
  порядок чатов и per-chat timeout сохранить; при ошибке claim одного чата
  остальные не теряются.
- `publication_coordination` — критичный publish-контракт; менять только
  перенос ожидания, не CAS/таблицу/release-event; тесты всех sender'ов.
- Не менять `vision`/`anticliche` grace, не увеличивать grace вместо B1, не
  вводить новый scheduler/очередь/схему БД.
- Runtime stack sample всё ещё полезен для имени держателя lock, но фикс
  (перенос sync-wait из loop) не зависит от того, кто именно держал lock.
