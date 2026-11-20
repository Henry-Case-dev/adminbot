# Архитектурный контракт — P0-CORRECTIVE history coverage / temporal evidence / Telegram egress

- Дата: 2026-11-21 (local +12:00). Роль: Architect, read-only.
- Задача: `p0-history-coverage-temporal-egress-01` (owner input `plans/owner_inputs/2026-11-21-p0-history-coverage-temporal-egress.md`, `current_task.md` 14705–14800).
- База сверки кода: `master` `14d36f399` (2.58.224 + подготовка 2.58.225). Перед первым build обязательна повторная сверка с фактическим production/release SHA после безопасного завершения `mod-acl-m4b2-2.58.225`.
- Прочитаны: owner input, `requirements-map.json` (37 required rows), `slice-graph.json`, `plan.md`, `plans/features/p0-history-analysis/{architecture-contract.md,evidence/incident-audit.md}`, VMQ TIME-03/MEM-TIME/NEXT-02, ASAP 4.1/4.4 `summary_source_window`, UNIFIED-REPLY, владельцы `chat_clock`/SourceRef/Context Composer.
- Продукт, тесты, карта, `progress_scope.json`, `workflow_state.md` не изменялись. Этот файл — только решение.

## Вердикт

**`ARCHITECT_ADJUSTMENT_REQUIRED`.**

Сама архитектура A/B/C подтверждена: второй history/summary engine не нужен, P0-HISTORY-ANALYSIS (cursor/segments/range-isolation/anchor/has_next/incomplete) переиспользуется, новый Telegram-модуль допустим и изолируем. Но текущий `slice-graph.json` **неисполним как есть**: в write scope B отсутствуют реальные владельцы метаданных (`services/summary_memory.py`, `services/database.py`, `services/tool_router.py`), в scope A — динамический блок инструкции Writer (`services/prompt_style_blocks.py`), а `services/chat_prompts.py` в scope A не нужен по доказанной причине. Кроме того, три предпосылки owner input не соответствуют этой release-линии (ниже §1). Это не новый дизайн, а обязательные минимальные поправки границ и формулировок приёмки.

## 1. Сверка предпосылок с фактическим кодом (material corrections)

1. **`ContextFragment`/`time_known` в этой линии отсутствуют.** `services/turn_types.py` и `tests/test_ur_context_selection.py` есть только в `evol/impl`, не в `master`/2.58.224 (проверено `git merge-base --is-ancestor`). Фактические типы payload: `EvidenceSource`/`EvidencePack` (`services/direct_execution.py:165-190`), `RetrievalCandidate`/`RetrievalResult` (`services/mca_retrieval_context.py:338-413`), `ContextPiece` (`services/direct_context_composer.py:191-205`), `CanonicalMessage` (`services/canonical_messages.py:43-89`). HC-TIME-EVIDENCE-WRITER/CANDIDATE-FIELDS должны проверять **эти** типы; новый `ContextFragment` не вводить.
2. **`time_snapshot` как объекта нет.** Фактические точки времени: `_chat_time_line` (`direct_chat_service.py:6155-6169`), `time.time()` в `capture_history_sample` (`tool_router.py:506-580`), `_history_partial` (`direct_chat_service.py:6508-6527`), `get_running_summary(..., time.time())` (`direct_chat_service.py:6555`), `retrieve` (`mca_retrieval_context.py:541+`). B вводит один `turn_as_of` (обычный int, не подсистема) и передаёт его существующим точкам.
3. **`_fmt_ts` не печатает `UTC`.** Owner input §3 называет формат `ДД.ММ.ГГГГ ЧЧ:ММ UTC`; фактически `canonical_context._fmt_ts` (`:218-236`) возвращает `strftime("%d.%m.%Y %H:%M")` без зоны. Массовая правка формата сломает десятки существующих тестов вне scope. Решение B: байты канонической строки сохранить, добавить **одну легенду зоны** в `time_line` (см. §3.4) и исправить два действительно локально-зависимых helper'а (`_ha_fmt_ts`, `_format_timestamp`).
4. **`get_recent_history` сегодня не имеет `time_window`** (`services/tool_schemas.py:332-375`: только `depth`, `query`, `cursor`). Это не «существующий структурированный контракт», а параметр, который нужно добавить в **существующий** инструмент; новый инструмент не создаётся.
5. **`mca_retrieval_context.retrieve` не содержит memory communities/associations.** В `services/` нет соответствующего канала; FTS/exact/vector/graph/episodes/reply_graph — реальные ветки. Матрица B обязана честно писать «не канал Writer в этой линии», а не выдумывать поле.
6. **`chat_prompts.py:515` не требует правки по доказанной причине.** L1 boundary-строка (`direct_l1.py:652-657`) попадает в контекст **L1 planner**, а не Writer; Writer видит `<Global_Context>`/evidence/plan. Причина оговорки в инциденте устраняется точным coverage-ledger'ом и снятием оперативной пометки в sampled-ходе, а не переписыванием канона. Правка factory-канона допускается только если payload-proof покажет, что сама строка канона вызывает ложную оговорку; тогда — отдельная ступень `PROMPT_MIGRATIONS`, без перезаписи пользовательских overrides.
7. **`database.py` нужен B, но только read-only SELECT.** `get_smart_window` (`:7541-7552`), `get_recent_messages` (`:7577-7671`), `get_messages_around` (`:7674-7740`) не выбирают `sent_at/ingested_at/edited_at/reply_to_author_id`. Без этого «metadata есть в storage, но теряется при сборке» не исправить. Разрешено только расширить существующие списки колонок; DDL, индексы, ORDER BY и семантика не меняются.
8. **`services/summary_memory.py` — фактический владелец RAG-факта.** `_search_graph_facts` (`:4370-4544`) и `_format_origin_labeled_line`/`_fact_prefix` (`:1291-1404`) теряют различие `message_timestamp` vs `created_at` на non-meta tuple. Без этого HC-TIME-RETRIEVAL/EVENT-VS-RECORDED не закрыть.
9. **`services/prompt_style_blocks.py` — владелец инструкции Writer** `HISTORY_COVERAGE_ASSEMBLY_BLOCK` (`:753-771`). Одна аддитивная фраза о semantics `@@HISTORY_COVERAGE` — не factory-канон и не PG-лестница.
10. **Голосовые/кружочки уже поддержаны в `smart_messages`.** `handlers/voice_transcription.py:193-194` пишет транскрипт в `text` существующей строки (`update_smart_message_text`), сохраняя исходные `timestamp`/`user_id`; отдельная связка не нужна.

## 2. A — контракт покрытия запрошенного периода

### 2.1. Точный end-to-end путь обычного Direct

1. `DirectChatService` в начале хода фиксирует **один** `turn_as_of = int(time.time())` (int; не новый объект/класс).
2. Чистая функция `tool_router.extract_history_window(query)` возвращает `HistoryWindowSpec | None` (сильную временную границу, §2.2). Слабые/неоднозначные фразы → `None` (паритет).
3. `ToolRouter.resolve_history_window(spec, as_of=turn_as_of, chat_id=...)` резолвит local calendar через IANA-зону чата в `(from_ts, to_ts, clamped, reason)`; никакой серверной локальной зоны.
4. Если окно резолвнуто: `capture_history_range(db, chat_id, from_ts, to_ts, as_of)` строит **bound** той же формы, что P0-HA (§2.3), и этот bound кладётся в `tool_ctx.history_sample` (setattr, как сейчас `direct_chat_service.py:3561-3565`). Захват — до `_build_user_content` (текущая точка `:2763-2771`).
5. После L1-плана, в `_l1_tool_phase` (`:4835-4877`): если активен range-bound, действие плана `reply`/пустое и нет `needs_clarification`, а `chat_history` входит в `announced`, но отсутствует в `plan.capabilities_needed` — детерминированно добавить `chat_history` и пересчитать `derive_execution_mode`. Это не второй планировщик: capability уже существует, решение фиксируется логом `history_range_forced=1`. Для `react/silent/clarify` принуждение запрещено.
6. `_get_recent_history` (`tool_router.py:3202-3325`) маршрутизирует **до** FTS: `cursor` → `ctx.history_sample` (range) → явный `time_window` → явный `depth` → `extract_history_depth` → `extract_history_window(query)` → `query` (FTS, только без границы) → дефолт 50. Range-bound всегда побеждает `query`; FTS при активном range запрещён.
7. Страницы читаются существующим `_history_read_page`/`get_recent_messages(anchor=..., after=...)`, целыми сообщениями, `_HISTORY_PAGE_ROWS=40`. Обход всех страниц/сегментов — существующий `collect_history_segments`/`_iter_history_sample_entries` (`direct_chat_service.py:4906-4950, 4952-5223`), не tool-loop.
8. Evidence: coverage-голова первой строкой в `EvidenceSource` истории; при range, влезшем в слот, coverage всё равно добавляется (см. §2.5). `build_evidence_pack` (`direct_execution.py:925+`) не меняется.
9. L2 Writer получает существующий `HISTORY_COVERAGE_ASSEMBLY_BLOCK` при наличии range-bound **или** диагностики «не проверено»; `<Global_Context>` больше не вставляет оперативную пометку `HISTORY_PARTIAL_INLINE` на sampled-ходе (§2.6).
10. После ответа — только логи счётчиков: `range_from/to`, `as_of`, `available`, `processed`, `remaining`, `has_next`, `incomplete`, `reason`, `skipped`, `pages`, `segments`; без текста сообщений/имён (R17).

### 2.2. `extract_history_window` — конечная грамматика, не «понимание тем»

Чистая функция без I/O и без времени. Возвращает `HistoryWindowSpec`:

```text
kind: duration | local_day | local_day_range | explicit_range
amount/unit: минуты|часы|дни|недели (duration)
day_offset: 0=сегодня, -1=вчера, -2=позавчера
from_hm/to_hm: локальное время суток (optional)
date_from/date_to: (day, month, year?) (optional)
raw: исходный фрагмент (для лога/evidence, без текста сообщений)
```

Правила извлечения (закрытый список маркеров, без тем/имён):

- `duration`: `последн… N часов/минут/дней`, `за последние N …`, `N … назад`, `полчаса назад`, `сутки назад`. Обязателен маркер давности/периода (`последн`, `назад`, `за`); голое «10 часов» без него — `None` (не таймер/не длительность).
- `local_day`: `сегодня|вчера|позавчера`, опционально `с HH[:MM] до HH[:MM]`.
- `local_day_range`: `с <день> по <день>` / `с <день> до <день>` (день = `DD.MM[.YYYY]`, `DD <месяц>`).
- `explicit_range`: `since_ts/until_ts` приходят только из схемы инструмента, не из текста.
- Если фраза похожа на период, но не разобрана → `HistoryWindowSpec(kind="unresolved")`; это **не** повод уходить в FTS молча.

Резолв (`resolve_history_window`):

- duration: `to = as_of`, `from = max(0, to - seconds)`; DST не влияет (абсолютные секунды).
- local day: локальная полночь `ZoneInfo(chat_tz)` → UTC epoch; `to = min(next_local_midnight - 1, as_of)`; для `вчера` — конец прошлых локальных суток.
- explicit range: локальные границы включительно; `to = min(to, as_of)`; будущее обрезается с `clamped=1`.
- Несуществующее локальное время (spring-forward) сдвигается вперёд до первого валидного instant; неоднозначное (fall-back) — `fold=0`; тесты обязательны.
- `from >= to` → пустой диапазон (`range_empty`), не `None`.
- Никаких квот по годам/сообщениям; длинный диапазон листается страницами до исчерпания/дедлайна цепочки.

Схема инструмента (`tool_schemas.py`, аддитивно к `depth/query/cursor`):

```json
"time_window": {
  "type": "object",
  "properties": {
    "since_ts": {"type": "integer", "minimum": 1},
    "until_ts": {"type": "integer", "minimum": 1},
    "since_local": {"type": "string"},
    "until_local": {"type": "string"},
    "last_minutes": {"type": "integer", "minimum": 1},
    "last_hours": {"type": "integer", "minimum": 1},
    "last_days": {"type": "integer", "minimum": 1}
  },
  "additionalProperties": false
}
```

Валидация в коде: ровно один из вариантов `(since_ts|since_local)` (+optional `until_*`), либо один `last_*`; `until` без `since` запрещён; `since < until`; `until` не в будущем (`as_of`). `last_*` резолвится от `ctx.turn_as_of`, не от `time.time()`. Ошибка/несовместимость → `ОШИБКА get_recent_history: window_invalid` (fail closed, без FTS/дефолта).

### 2.3. Bound object (переиспользование §0 P0-HA, без второго движка)

Bound — тот же dict; добавляются поля:

| Поле | Смысл |
|---|---|
| `window_kind` | `"count"` (старый путь) \| `"time_range"` |
| `window_from`, `window_to` | резолвнутые границы (секунды, включительно) |
| `as_of` | `turn_as_of` хода |
| `clamped` | 1, если `until` обрезан `as_of`/нулём |
| `skipped` | строки в окне, не давшие презентабельной строки (пустой текст без медиа) |

Инварианты:

- `anchor_ts/anchor_id` — **реальная** самая новая строка `<= window_to` (не `window_to` как пустое значение); `oldest_ts/oldest_id` — реальная самая старая строка `>= window_from` в этом окне. Предикат `_HISTORY_WINDOW_SQL` (`tool_router.py:469-472`) тогда точен и не требует нового SQL.
- `available = COUNT` строк в `[oldest..anchor]` (точный, метаданные, без тел). Для range `requested = available` — это **не** пользовательское число сообщений; клиенты обязаны ветвиться по `window_kind`.
- Пустой range: `available=0`, `anchor_ts=0/anchor_id=0`, `oldest_ts=window_from/oldest_id=0`, cursor не выпускается.
- `sample_id` для range: `hs_` + 12 hex от `sha256(chat_id|time_range|from|to|as_of)`; формат/длина прежние, hash-вход для count не меняется (старые `sample_id` байт-стабильны).
- Cursor **не меняется** (v2, 13 полей). При продолжении `window_kind/window_from/window_to/as_of` берутся из `ctx.history_sample`, если `sample_id` совпал; при рестарте процесса cursor и так инвалидируется подписью. Это избегает v3 и обратной несовместимости.
- Для `count`-выборки все поля/заголовок остаются байт-в-байт прежними; новые строки заголовка печатаются только при `window_kind=time_range`.

### 2.4. Заголовок `@@HISTORY_SAMPLE v1` (аддитивно, только range)

Порядок: `sample_id`, затем range-поля, затем существующие. Парсер `parse_history_sample` уже принимает произвольные `key=value`; числовые поля остаются int.

```text
@@HISTORY_SAMPLE v1
sample_id=hs_...
window_kind=time_range
window_from=1730000000
window_to=1730036000
as_of=1730035990
clamped=0
requested=137
available=137
processed=40
remaining=97
has_next=1
boundary_to=1730035900:18421
boundary_from=1730000010:18001
page_from=1730000010:18001
page_to=1730010000:18040
lines=39
skipped=1
incomplete=0
reason=
cursor=v2....
@@END_HEADER
```

- `lines` — реально отданные строки страницы; `skipped` — `fetched - lines` (пустой текст без медиа). `fetched` остаётся в логах; в голове достаточно `lines`/`skipped`.
- `range_empty`: `available=0, processed=0, remaining=0, has_next=0, incomplete=0, reason=range_empty, cursor=`. Это «проверено, сохранённых строк нет», не ошибка и не «не проверено».
- Ошибки: существующий префикс `ОШИБКА get_recent_history: <code>`; новые коды `window_invalid`, `window_unresolved`; `db_error`/`timeout`/`anchor_missing` сохраняются. При ошибке range **не** деградирует в FTS/дефолт.

### 2.5. Coverage ledger `@@HISTORY_COVERAGE` (три независимые оси)

Расширить `_render_history_coverage` (`direct_chat_service.py:5353+`) аддитивными полями; `complete` сохранить как совместимый alias `range_complete` для существующих тестов.

```text
@@HISTORY_COVERAGE v1
sample_id=hs_...
window_kind=time_range
window_from=1730000000
window_to=1730036000
as_of=1730035990
requested=137
available=137
processed=137
remaining=0
complete=1
range_read=1
range_complete=1
lines=136
skipped=1
segments=4
failed=0
reason=
seg 1 tg:18001..tg:18040 status=ok refs=2
...
@@END_COVERAGE
```

Семантика:

- `range_read=1` — диапазон был реально прочитан инструментом; `range_complete=1` — все доступные строки обработаны, все сегменты `ok`, `processed==available`, `failed==0`. `complete` = alias.
- `skipped` — сохранённые строки без презентабельного содержимого; они **не** становятся событиями, но и не исчезают из счётчика.
- `lines`/`available` — сохранённые строки `smart_messages`; это **не** доказательство непрерывности всей переписки. Формулировка «N сохранённых строк», не «N сообщений всей переписки».
- Если range не проверялся (нет инструмента/неразобранный интервал/сбой захвата), coverage-блок без выдуманных чисел:

```text
@@HISTORY_COVERAGE v1
sample_id=
window_kind=time_range
window_from=...
window_to=...
as_of=...
range_read=0
range_complete=0
reason=tool_unavailable|window_unresolved|capture_failed|not_checked
@@END_COVERAGE
```

- Вставка: при `raw` — первым `EvidenceSource` истории (существующий `hist[0]` для сегментного пути; для range-выборки, влезшей в слот, coverage **prepend** к первой странице, страница остаётся). Если history-источника нет — отдельный `EvidenceSource(tool="history_coverage", status="ok", content=block)`, чтобы пакер доставил диагностику; это не «второй инструмент» и не вызов LLM.
- Если `raw` не `ToolLoopResult` (нет tool-фазы/L1 OFF), диагностика передаётся как `_evidence` (в `<Tool_Evidence>`), чтобы Writer не заявлял охват; обычный текстовый ответ не меняется.
- `HISTORY_COVERAGE_ASSEMBLY_BLOCK` (`prompt_style_blocks.py:753-771`) дополняется **одной** фразой (без чисел/тем/имён): «Если в материалах есть @@HISTORY_COVERAGE: при `range_read=1` и `range_complete=1` не заявляй, что видна только часть истории, из-за сообщений вне запрошенного периода; при `range_read=0` не утверждай полный охват; называй только реальные причины из блока. `available` — сохранённые строки, не доказательство непрерывности всей переписки.» Это динамическая инструкция Writer, не PG-канон.

### 2.6. Разделение причин и областей

| Ось | Источник | Где видно | Что запрещено |
|---|---|---|---|
| Operational context boundary | окно `get_window_messages`/L1 20 сообщений, `_history_partial` | L1 planner (`HISTORY_PARTIAL_LINE`), runtime-лог | трактовать как «исследование не выполнено»; вставлять `HISTORY_PARTIAL_INLINE` в `<Global_Context>` sampled-хода |
| Requested-range coverage | bound + `@@HISTORY_SAMPLE` + `@@HISTORY_COVERAGE` | L2 evidence и инструкция сборки | заявлять полный охват при `range_read=0/range_complete=0`; заявлять неполноту при `range_complete=1` |
| Stored-source availability | `available`/`skipped` + отсутствие строк | coverage ledger, evidence | выдавать `available` за всю фактическую переписку; скрывать `skipped` |

Конкретные правки:

- `_history_partial` (`:6508-6527`) остаётся фактом «в БД есть строки старше видимого окна»; сигнатура и вызов L1 (`:4554`) не меняются.
- `_build_global_context_parts` (`:6529-6627`) получает необязательный `history_sample=None`. При `history_sample is not None` строка `({HISTORY_PARTIAL_INLINE})` (`:6622-6626`) **не** добавляется: coverage/sample — источник истины. Без выборки — байт-паритет.
- `build_l1_context` получает необязательный `history_range_note: str = ""`; при range-ходе добавляется секция «ОХВАТ ПЕРИОДА»: «вопрос о периоде: хронология проверяется инструментом истории; не отвечай по памяти и не утверждай охват до результата». Без range — байт-паритет. `HISTORY_PARTIAL_LINE` не переписывается (существующие тесты `test_asap2_boundary_marker.py` остаются валидными).
- `chat_prompts.py` в этом срезе **не меняется** (см. §1.6).

### 2.7. Запрещённые подмены и честные состояния

- На вопрос о периоде: никакого FTS-пути B, старой L2-сводки, RAG-фактов, памяти бота или собственной реплики вместо хронологии. RAG/эпизоды/конспект остаются фоном (P2) и не подтверждают события периода.
- `N часов` не превращается в `depth=N`; `depth=N` не превращается в диапазон.
- Нет второго индекса, re-embed, нового store, LLM-супервизора, годовых квот/recency boost.
- Если инструмент недоступен/сегмент failed/запись отсутствует/время unknown — называются конкретные `reason` из ledger, без ритуальной оговорки в каждом ответе.
- Если range не проверялся — полный охват не заявляется; это отдельный `range_read=0`, не «часть истории».

### 2.8. Приёмка A

Rows: `HC-COV-SCOPE-OPERATIONAL`, `HC-COV-SCOPE-RANGE`, `HC-COV-SCOPE-STORED`, `HC-COV-TRACE`, `HC-COV-SOURCE-LAYERS`, `HC-COV-NO-LIVE-QA`, `HC-COV-CHAIN`, `HC-COV-PARTIAL-CAUSE`, `HC-COV-TIME-WINDOW`, `HC-COV-REUSE-ENGINE`, `HC-COV-DIAG-HONEST`; поддерживающе `HC-ACC-HISTORY`.

Артефакты: `evidence/cov/root-cause-trace.md` (release/config/prompt, chat_id/message_id/trace_id, фактические tools/args/as-of, FTS vs chronology, anchor, counts, segments, evidence pack, откуда оговорка, parse_mode), `evidence/cov/paired-<scenario>.md/json`; при недоступности production trace — явная пометка и воспроизведение на read-only копии архива.

## 3. B — контракт временных метаданных

### 3.1. Машинная таксономия (без новых DDL)

| Понятие | Реальное поле | Где | Честность |
|---|---|---|---|
| `source_time` (время исходного сообщения/цитаты) | `smart_messages.sent_at`; `graph_facts.message_timestamp` | `canonical_messages.py:60`, `database.py` | NULL/`sent_at_source='legacy_unverified'` → unknown, не подставлять свежесть |
| `event_time` (время события/эпизода) | `mca_episodes.event_start_ts/event_end_ts`, `mca_stories.*`; для сообщения — его `timestamp` | `database.py:730-777` | не выдавать `discovered_at`/`created_at` за событие |
| `recorded_at` (время записи) | `smart_messages.ingested_at`, `graph_facts.created_at` | `:60-62`, `:1992-1999` | рендерить как «дата записи», если нет source_time |
| `valid_at/as_of` | `graph_facts.valid_from/valid_to`; `as_of` хода | `database.py:1527-1528` | срок действия ≠ время события; существующие stale/expired суффиксы переиспользовать |
| `edited_at` | `smart_messages.edited_at` | v16 | редакция ≠ исходное событие |
| `discovered_at` | episodes/stories | v21 | не событие |

`RetrievalCandidate` аддитивно получает `time_kind: str = ""` (`source|event|recorded|unknown`), `recorded_at: int = 0`, `valid_from: int = 0`, `valid_to: int = 0`, `event_start: int = 0`, `event_end: int = 0`, `discovered_at: int = 0`. Дефолты → все существующие конструкторы/тесты совместимы. `sent_at` не переопределяется; ranking/`_apply_filters` не меняются.

### 3.2. Матрица каналов (evidence/time/metadata-matrix.md)

| Канал | Producer → consumer | Время/точность | Идентичность/связи | Доставлено сегодня | Потеря/усечение | Действие B |
|---|---|---|---|---|---|---|
| smart_messages → Global/Thread/Reply/current | `get_smart_window`/`get_messages_around` → `_context_row_line`/`thread_chain.format_chain_line` → `format_context_item(msg)` | `timestamp` сек→мин (UTC); `sent_at` Telegram date; `ingested_at`; `edited_at` | `user_id`+`author_name`, `tg_message_id`/`msg:id`, `reply_to_id`, `forward_source`, `media_type` | ts/автор/uid/item_id/forward | нет reply-связи, нет `edited`, `get_smart_window` не выбирает `sent_at/edited_at/reply_to_author_id` | расширить SELECT; аддитивные сегменты `ответ на …`, `ред. …` |
| smart_messages → history pages | `get_recent_messages` → `_history_lines` → canonical | то же; страницы целых сообщений | + `with_user_id` | ts/автор/uid/tg/forward | нет reply/edit; пустой текст без медиа молча пропускается | SELECT + `skipped`/`lines`; reply/edit |
| get_recent_history header | `tool_router._format_history_page` | range/count, `as_of`, UTF | sample_id/anchor/has_next | count header | нет range/as_of/skipped | §2.4 |
| dig_into_lore messages/facts | FTS/graph → `format_context_item` | msg сек→мин; fact `rag_ts`→месяц | автор/tg/fact id/forward | ts/author/id | fact `rag_ts=COALESCE(message_timestamp,created_at)` не различает источник/запись | 8-й элемент tuple `time_origin`; `_fact_prefix` `\| дата записи \|` |
| mca_retrieval_context: message (FTS/exact/reply) | `_message_candidate` (`:716-734`) | `timestamp`/`sent_at` сек | author/source_ref_id(нет)/item_id | preview + sent_at потребителю | `sent_at=0` = unknown; source_ref_id отсутствует | `time_kind`, `recorded_at`; не менять фильтр |
| mca_retrieval_context: graph fact (FTS/vector/meta) | `_fact_candidate` (`:737-770`), `_fact_meta_candidate` (`:773-798`) | `rag_ts`/`message_timestamp`/`created_at` смешаны | subject/speaker/source_ref_id (subject-ref!) | preview + sent_at | `source_ref_id` ≠ identity сообщения; event/record не различены | `time_kind/recorded_at/valid_*`; не рендерить source_ref_id как identity |
| mca_retrieval_context: episode/story | `_episode_candidates` (`:814-870`) | `last_ts`; `event_start/end`, `discovered_at` не выбраны | episode id | preview | event/discovered не различены | добавить поля из row, `time_kind=event_window/recorded` |
| Direct `<RAG_Memory>` | `_search_graph_facts` → `build_rag_context(origin_labels=True)` → `_format_origin_labeled_line`/`_fact_prefix` (`summary_memory.py:1291-1404`) | `rag_ts` → `ММ.ГГГГ`; `created_at` fallback | origin label, author, `fact:`/`tg:`, forward | label + month + author + id | created_at выдаётся за месяц события; точное время цитируемого факта не показывается | 8-й tuple `time_origin`; «, дата записи»; месяц — осознанная гранулярность факта |
| EvidenceSource/EvidencePack → L2 | `direct_execution.py:165-190, 925+` | текст как есть | tool/status/delivered/truncated | блоки + limitations | `piece[:floor]` режет хвост (P0-HA обходит головой) | не менять пакер; проверять payload |
| ContextPiece/allocation | `direct_context_composer.py:191-361` | только текст | kind/priority | порядок/бюджет | не владелец метаданных | аудит, изменений нет |
| running/L2 summary | `get_running_summary`/`get_summary_level` | `window_end_ts`/created | — | head «широкий фон» | время сводки ≠ время события | не рендерить как событие; §2.7 |
| past bot replies | `bot_replies`/ledger `sent_at` | время ответа бота | output id | текст | не событие источника | не использовать как событие периода |
| Time injection | `_chat_time_line` → `format_chat_time` (`canonical_context.py:331-355`) | IANA chat tz, DST | — | «[Текущее время…]» | нет пометки, что метки сообщений — UTC; отдельный `time.time()` | §3.4 |
| voice/video note | handler пишет transcript в `smart_messages.text` (`voice_transcription.py:193-194`) | исходный `timestamp`/`user_id` | tg id | текст транскрипта | graph-дубль как фон | проверить, не менять |
| memory communities/associations | — | — | — | — | канала Writer в этой линии нет | зафиксировать «не канал» |

### 3.3. Точность `_fmt_ts` и честное unknown

- `kind=msg`: `ДД.ММ.ГГГГ ЧЧ:ММ` (UTC by construction). Секунды теряются намеренно (транспорт/читаемость), часы не выдумываются.
- `kind=fact`: `ММ.ГГГГ` — осознанная гранулярность производного факта. Если точное время источника известно, но показывается месяц, это **политика факта**, а не скрытая потеря; evidence фиксирует это. Факты с `tg_message_id` и точным `message_timestamp` не получают выдуманные часы. Точное время цитируемого факта — возможный backlog, не блокер.
- `kind=archive`: `ММ.ГГГГ` — время архивной справки, не события; существующий маркер сохраняется.
- `created_at` без `message_timestamp` → префикс `[ММ.ГГГГ | дата записи | Автор …]` (цифры месяца остаются первыми, `canonical_line_pattern(KIND_FACT)` и `CONTEXT_POINTS`-паттерны `direct_rag`/`legacy_rag` не ломаются: после `\d{2}\.\d{4}` идёт ` \| …`). `updated_at` не рендерится как событие.
- `sent_at=0`/`None`/`legacy_unverified` → `time_kind=unknown`, без подстановки свежести/даты индексации/сводки.
- Эпизоды: если рендерится эпизодный диапазон — `event_start..event_end`; `discovered_at` — отдельная пометка, не событие.

### 3.4. Часы, зона, DST, относительные фразы

- Один `turn_as_of` на ход; `_chat_time_line(chat_id, now=turn_as_of)` (аддитивный параметр), `format_chat_time` уже принимает `now`.
- `time_line` дополняется одной фразой: «Метки времени сообщений в контексте — UTC.» (и, если нужно, «даты фактов — месяц»). Это не меняет канон и не добавляет токенных квот.
- IANA-зона: `limits.chat_timezone` → global → `limits.summary_timezone` → UTC; никакой `datetime.fromtimestamp(ts)` без tz. Исправить `_ha_fmt_ts` (`direct_chat_service.py:383-389`) и `_format_timestamp` (`tool_router.py:881-888`) на UTC.
- DST/полночь: локальные границы только через `ZoneInfo`; тесты spring-forward/fall-back, local midnight «сегодня/вчера», UTC vs chat tz.
- Relative phrases: разрешаются в `resolve_history_window` от `turn_as_of`, не от повторного `time.time()`.

### 3.5. Payload proof (обязательно, не DTO)

- Захват финального payload на границе L2 (`_l2_write_answer`/`_synthesize_direct_answer`): `messages` (system+user), `time_line`, `user_blocks`, `plan_block`, `_evidence`, `history_assembly_block`.
- Обезличенные примеры в `evidence/time/payloads/` + sha256; никаких имён/текстов/URL.
- Обязательный regression case: строка есть в storage с `reply_to_id`/`edited_at`/`sent_at`, но `get_smart_window` их не выбирает → Writer не видит связь/редакцию; после фикса — видит. Это HC-TIME-PAYLOAD-PROOF / HC-ACC-CHANNELS.
- `EvidenceBundle`/`EvidenceSource` не доказывают payload сами по себе; проверяется именно собранный `messages`.

### 3.6. Приёмка B

Rows: `HC-TIME-SMART-CONTEXT`, `HC-TIME-HISTORY-TOOL`, `HC-TIME-RETRIEVAL`, `HC-TIME-EVIDENCE-WRITER`, `HC-TIME-FMT-PRECISION`, `HC-TIME-CANDIDATE-FIELDS`, `HC-TIME-CLOCK-TZ`, `HC-TIME-EVENT-VS-RECORDED`, `HC-TIME-MATRIX`, `HC-TIME-PAYLOAD-PROOF`, `HC-TIME-TAXONOMY`, `HC-TIME-RANGE-SEMANTICS`; поддерживающе `HC-ACC-TIME`, `HC-ACC-CHANNELS`.

Ограничения: без DDL, без `re-embed`, без изменения `rag_ts`/ранжирования/`w_eff`/touch-TTL, без recency-квот. Правка `summary_memory.py` — только tuple origin + `_fact_prefix`/`_format_origin_labeled_line`; `build_rag_context` структура/порядок не меняются.

## 4. C — контракт безопасного Telegram egress

### 4.1. Новый модуль `services/telegram_markup.py`

Публичный контракт (чистые функции + один sender):

```text
decide_markup(text) -> ("plain"|"telegram_html", reason)
render_telegram_html(text) -> str          # escape + закрытые теги
render_plain(text) -> str                  # тот же смысл без маркеров
split_telegram_html(html, limit) -> list[str]  # тег-безопасные чанки
send_structured(bot, chat_id, text, reply_to, *, document=None) -> int|None
```

- Вход — `doc.plain_text()` (ResponseDocument не меняется; `document_from_answer` уже даёт текст байт-в-байт).
- `decide_markup`:
  - Tier 0 — нет разметки → `plain` (болтовня, байт-паритет).
  - Tier 1 — парные `**`/`__`, inline code, ссылка → `telegram_html` (конвертируются только bold/code/link; одиночные `*`/`_` остаются литералами).
  - Tier 2 — заголовок `#`, список `-/*/1.`, цитата `>`, fence, pseudo-heading `**...**` отдельной строкой → `telegram_html` (все поддерживаемые спаны).
  - Экранированные `\*` и содержимое code/fence — всегда литерал.
- Конвертация: `**`/`__`→`<b>`, `*`/`_`→`<i>` (только Tier 2), `~~`→`<s>`, `` ` ``→`<code>`, fence→`<pre><code class="language-…">`, `[text](url)`→`<a href="…">`, `#`/pseudo-heading→`<b>`, `> `→`<blockquote>`, списки→`• ` (Telegram HTML не имеет ul/ol; вложенность не изобретать), нумерация сохраняется текстом. Неразмеченный `<...>` экранируется; разрешённый whitelist (`b/i/u/s/code/pre/blockquote/a`) можно распознать как спаны, остальное — текст.
- Ссылки: только `http://`, `https://`, `tg://`; иначе текст. HTML-escape `& < > "` до сборки; `sanitize_outgoing` уже применяется в `send_text` и не трогает эти теги (проверено `outgoing_guard.py`).
- Чанкинг: лимит — существующий `_CHUNK_LIMIT` (4096) из `smartmodule_utils`, но проверка по UTF-16 units (`len(chunk.encode('utf-16-le'))//2`) с запасом; резать по границам строк/пробелов вне тегов; открытые теги закрываются в конце чанка и переоткрываются в начале следующего; `<a>` переоткрывается с тем же href; одиночный спам-текст без пробелов режется принудительно, но не внутри тега.
- Отправка: `telegram_send.send_text` (guard) с `parse_mode="HTML"`; reply только у первого чанка; пауза — существующий `limits.summary_chunk_delay`/`SUMMARY_CHUNK_DELAY`; `TelegramRetryAfter` — sleep+один повтор того же чанка.
- Сбой `TelegramBadRequest` на чанке k: отправить **только этот чанк** plain (`render_plain` соответствующего фрагмента), не переотправлять 1..k-1 и не отправлять весь ответ заново; при повторном сбое — лог и остановка (возврат первого доставленного id). Никакой новой LLM-генерации.
- Возврат — id первого доставленного сообщения (для `remember_bot_reply`), как у `send_chunked_reply`.

### 4.2. Ветвление в `_send_direct_answer`

Порядок (существующий `:6069-6153`):

1. `rich` — без изменений; Rich fail → следующие ветки на том же `answer`.
2. `lore`/`deep_research` — без изменений (в т.ч. текущий safe-HTML ≤4096 и plain-fallback). Доказанный отдельный риск «частичный HTML → повтор всего plain» в этом пути **не** чинится здесь; backlog с evidence.
3. Обычный Direct: `_verify_style_payload(text, ...)` один раз; `decide_markup(text)`:
   - `plain` → существующий `send_chunked_reply` байт-в-байт;
   - `telegram_html` → `telegram_markup.send_structured` (в т.ч. после Rich fail для обычного плана).
4. Глобальный `parse_mode`, `/summary`, factcheck, checkup и прочие send-paths не меняются; `send_chunked_reply` defaults не меняются.

### 4.3. Приёмка C

Rows: `HC-EGRESS-STRUCTURED`, `HC-EGRESS-CHANNEL-CHOICE`, `HC-EGRESS-SAFE-CHUNKING`; поддерживающе `HC-ACC-TELEGRAM`.

Доказательство — фактические Bot API payload'ы (`parse_mode`, `entities`, тексты чанков, возвращённые message_id), без живых сообщений в рабочей конфe: fake bot/`send_text` capture + симуляция ошибок. Без изменения генерации, personality, Expression, системных промптов.

## 5. Порядок слайсов и write scope

### 5.1. Порядок

- **Start gate:** после безопасного завершения `mod-acl-m4b2-2.58.225`, фиксации production/release SHA и повторного read-only conflict audit.
- **A (`HC-COV`) → B (`HC-TIME`) → C2 (`HC-EGRESS` call-site).** Причина сериализации — один файл `services/direct_chat_service.py` и `tool_router.py`; это один писатель на файл, не функциональная переработка.
- **C1 (`telegram_markup.py` + tests) — параллельная полоса с A** сразу после start gate: ноль общих product-файлов, ноль call-site. C2 (интеграция в `_send_direct_answer`) — после B. Это рекомендуется внести в граф как отдельный узел/ребро (Orchestrator), не меняя карту в этом документе.
- HC-ACCEPT — после A+B+C2.

### 5.2. Владение файлами

| Слайс | Файлы (точные области) | Класс |
|---|---|---|
| A | `services/tool_router.py` (window parser/resolver, capture range, route/header, `_history_lines` — без time-format helper B), `services/tool_schemas.py` (`time_window`), `services/direct_chat_service.py` (capture, tool_ctx, `_l1_tool_phase` capability, `collect_history_segments`, `_render_history_coverage`, `_build_global_context_parts`, `_build_old_episodes` bounds), `services/direct_l1.py` (`history_range_note`), `services/direct_execution.py` (только если нужен seam; пакер не менять), `services/prompt_style_blocks.py` (одна фраза), `tests/test_history_pages.py`, `tests/test_history_segments.py`, `tests/test_p0_history_depth_round1029.py`, `tests/test_p0_hc_coverage.py`, `plans/features/p0-history-coverage-temporal-egress/evidence/cov/**` | SERIALIZE (A→B) |
| B | `services/canonical_context.py`, `services/mca_retrieval_context.py`, `services/direct_context_composer.py` (аудит; правка только при доказанной потере), `services/direct_chat_service.py` (time_line/context row/global parts; **не** `_send_direct_answer`), `services/summary_memory.py` (narrow), `services/database.py` (только SELECT-списки), `services/tool_router.py` (только `_format_timestamp` и `_history_lines` для reply/edit), `tests/test_history_isolation.py`, `tests/test_p0_hc_temporal.py`, `plans/features/p0-history-coverage-temporal-egress/evidence/time/**` | SERIALIZE после A |
| C1 | `services/telegram_markup.py` (новый), `tests/test_p0_hc_telegram_egress.py`, `plans/features/p0-history-coverage-temporal-egress/evidence/egress/**` | PARALLEL_SAFE |
| C2 | `services/direct_chat_service.py` — **только** `_send_direct_answer`; `services/response_document.py` — только если доказан additive hint (по умолчанию не менять); `plans/.../evidence/egress/**` | SERIALIZE после B |
| ACCEPT | `tests/test_p0_hc_acceptance.py`, `evidence/accept/**` | после A+B+C2 |

**Не расширять:** `services/chat_prompts.py` (канон) без payload-proof; `services/smartmodule_utils.py` (`send_chunked_reply` defaults); `summary_generator.py`/`/summary`; `mca_episodes`/новый store; `prompt_composer.py`/Personality Core; `web/**`; `plans/progress_scope.json`/`workflow_state.md` (владелец — Orchestrator).

**Обязательные поправки к `slice-graph.json` (не внесены этим документом):** добавить `services/summary_memory.py`, `services/database.py` (read-only SELECT), `services/prompt_style_blocks.py` (A) и `services/tool_router.py` (B: `_format_timestamp` + reply/edit в `_history_lines`) в соответствующие `write_scope`; убрать `services/chat_prompts.py` из безусловного scope A (оставить условным только при доказанной необходимости); зафиксировать C1/C2 разделение.

### 5.3. Ветки и база

- Новая ветка/ветки от **фактического** production/release SHA после 2.58.225 (не от подготовительного master HEAD, если SHA иной).
- A+B — одна последовательная линия (`fix/p0-hc-coverage-temporal`), один писатель; C1 — отдельная (`feat/p0-hc-telegram-markup`) от той же базы; C2 — от tip A+B; ACCEPT — от объединённого tip.
- Рабочие деревья — через установленный `tools/workflow_housekeeping.py` (`worktree-path`, `register-worktree`); не создавать sibling checkouts.

### 5.4. Тестовая стратегия (без owner QA, без живой конфы)

- **A:** unit-матрица парсера/резолвера (10h/24h/произвольный интервал/400/2000/через границу страниц/пусто/failed/tool error/ingestion gap/`skipped`); интеграция `capture_history_range` + `_get_recent_history` + `collect_history_segments` на read-only копии архива с фиксированным `turn_as_of`; paired baseline/candidate на одних данных; проверка «FTS не вызывается при range»; проверка `_history_partial` не влияет на range.
- **B:** canonical line reply/edit; fact recorded label; `_ha_fmt_ts`/`_format_timestamp` UTC; DST/midnight; `RetrievalCandidate.time_kind`; episode event/discovered; **обязательный** storage→Writer regression (SELECT omission); payload-capture на границе L2, anonymized.
- **C:** parser/converter matrix; escaping/links; UTF-16 chunking; fake Bot API capture; partial failure without duplicates; plain casual; literal code; no `/summary` regression.
- **ACCEPT:** paired baseline/candidate на read-only изолированной копии (фиксированные settings, provider/model identity, as-of); батареи История/Время/Каналы/Telegram/Свобода речи; mandatory regression case; file-list/scope check.
- Все тяжёлые прогоны — вне production; на production только read-only минимальные проверки, с cleanup (P0-PROD-DISK-01).

### 5.5. Явные исключения / non-blocking backlog

- Второй history/summary engine, новый индекс, re-embed apinet, новый memory-store, DDL без доказательства.
- Глобальное изменение ранжирования, годовые квоты, recency boost, ослабление NEXT-02/TIME-03.
- Переписывание Personality Core/канона, `/summary`, factcheck, special report send-paths.
- Частичный HTML→повтор всего plain в lore/deep_research — отдельный backlog (если Reviewer подтвердит риск; C2 его не трогает).
- Точное время цитируемого факта (вместо месяца) — backlog, если payload-proof не потребует иного.
- Memory communities/associations как канал — отсутствует в линии; не создавать.

## 6. Риски, стоп-условия, повторное ревью

| Риск | Контроль |
|---|---|
| Регрессия NEXT-02/TIME-03/VMQ | range-путь не меняет `w_eff`/ранжирование; существующие retrieval-тесты зелёные; `bind_quantitative_range` без изменений |
| current-state vs historical | парсер требует period+history marker; «сейчас/что делать» не форсирует range; `react/silent/clarify` не форсируются |
| timezone/DST | только `ZoneInfo`, `turn_as_of`, тесты spring/fall, local midnight; никакой серверной зоны |
| summary path | summary не используется как источник событий периода; head остаётся P2-фоном; `/summary` не меняется |
| egress duplicates | per-chunk fallback; нет whole-answer resend; fake Bot API тест на partial success |
| cursor/header совместимость | v2 без изменений; range-поля только в заголовке и из `ctx.history_sample`; count-заголовок байт-паритет |
| «тихое» расширение | file-list/scope check в ACCEPT; любые новые поля DTO — только с дефолтами |

**Стоп-условия (вернуться к Architect, не «дожимать»):**

1. Для range требуется изменить payload/версию cursor или `_HISTORY_WINDOW_SQL` семантику.
2. Пустой range нельзя представить без поломки существующих потребителей заголовка.
3. Принудительный `chat_history` меняет `react/silent/clarify` или ломает NEXT-02/TIME-03 тесты.
4. B требует DDL, изменения `rag_ts`/ранжирования или нового store.
5. C требует изменения `send_chunked_reply` defaults, глобального `parse_mode` или `/summary`/special send-paths.
6. Нужна правка factory-канона `chat_prompts.py` вне отдельной версионированной ступени.
7. Production-данные недоступны read-only; любой шаг требует записи в рабочую конфу/QA владельцем.
8. Тест можно закрыть только ослаблением существующего assertion.

**Повторно к Architect/Reviewer:** новая семантика `time_kind`/`window_kind` в публичном DTO/заголовке; любое изменение cursor; любое DDL; изменение общих send-defaults; factory-промпт; расхождение фактического SHA с базой контракта.

## 7. Owner decision

Не требуется. Владелец уже зафиксировал: A/B/C, read-only архив, отсутствие живых проверок в рабочей конфe, QA силами агентов, standing PET-правила, порядок после 2.58.225. Start gate — зависимость, а не новый вопрос. Единственные «внешние» факты — фактический production/release SHA и доступ к read-only копии архива; это операционные условия уже выданного поручения, не выбор продукта.
