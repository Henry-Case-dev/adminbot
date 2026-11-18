# VMQ-MEM-08 — инвентаризация переиспользованных компонентов и отрицательная проверка дублирования

Статус: **read-only evidence**, 2026-11-19. Код/карты/статусы не менялись; деплой и SSH не
выполнялись. Канонический путь строки — `plans/features/vmq-onto-01/evidence/vmq-mem/reuse-inventory.md`;
этот файл — close-out копия.

## 0. База

| Что | Значение |
|---|---|
| Production | `2.58.218` @ `e6239230` (content `50b1dd6b`), schema 48, DDL 0 |
| Якорь `file:line` | `f68e7631d` (2.58.217); diff до production затрагивает только `config/settings.py` (версия) и `services/mca_random_source.py` (QRNG F-01) |
| A2 инвентарь | `harness-deployed-2.58.217/vector-inventory.json`, `summary.md` §4.6 |

## 1. Компоненты маршрута: владелец, роль, писатель/читатель

| Компонент | Владелец (файл) | Точки входа | Роль в маршруте | Класс |
|---|---|---|---|---|
| **Unified retrieval** | `services/mca_retrieval_context.py` | `retrieve` `:2510`; `RetrievalRequest` `:1008`; `PeriodIntent` `:542`; `resolve_period_intent` `:592`; `period_replace_allowed` `:643`; `select_period_rows` `:763`; `resolve_channels` `:1355`; `period_row_year` `:682` | Единственный контракт отбора: каналы, фильтры, ранг, периодный добор, overview | **Producer контракта**, но **не писатель хранилища**: возвращает кандидатов/строки |
| **GraphRAG (хранение + чтение фактов)** | `services/summary_memory.py` | `retrieve_fact_candidates` `:5846`; `_search_graph_facts` `:6115`; `_knn_graph_facts` `:6326`; `_effective_weight` `:1161`; `_enforce_user_quota` `:5105` | Чтение `graph_facts`/FTS/KNN, decay-ранг, квота | **Писатель (ограниченно)**: чтение помечает использование — `touch_graph_facts` `:6264`, `:6587`, `_mark_rag_usage` `:5743`, `:6283`, `:6603`; квота архивирует `:5121` |
| **Схема и долговременные чтения** | `services/database.py` | `search_messages_fts` `:9463`; `search_graph_facts_fts` `:11217`; `list_lore_stories` `:9670`; `lore_graph_slice` `:9725`; `lore_dense_dialogs` `:9865`; `get_persona_card` `:12593`; `get_user_context_facts` `:12686`; `get_subject_profile_facts` `:12733`; `get_quota_victim` `:12400`; `archive_graph_fact_for_quota` `:12443` | SQL-владелец таблиц и оконных чтений | **Producer хранилища**: DDL/архивация/запись; чтения — read-mostly |
| **Потребитель / блоки / payload** | `services/direct_chat_service.py` | `_build_rag_block` `:15187`; `_rag_unified_rows` `:14688`; `_rag_retrieve` `:14914`; `_rag_append_period_rows` `:14998`; `_rag_append_profile_rows` `:15030`; `_build_old_episodes` `:11037`; `_compose_user_content` `:11296`; `_apply_plan_memory_scope` `:15519`; `_build_evidence_bundle` `:12239`; `_bundle_scoped_slice` `:1043` | Сборка блоков, политика по плану, refs, порядок | **Producer контекста хода** (не хранилища памяти) |
| **Алиасы** | `services/summary_aliases.py` | `bind_turn_aliases` `:262` | Резолв имён участников на ход | Producer (per-turn привязки), не новый store |
| **Эпизоды** | `services/mca_episodes.py` | фасад `list_stories_for_retrieval` (через `mca_rc:3686–3688`); legacy-фолбэк — вызов `mca_rc:3695` → `database.py:9670 list_lore_stories` | Пул эпизодов для канала `episode` | Reader фасада; сам store — существующий (M1/M2), не создан VMQ |
| **Летописец** | `services/lore_compiler_service.py` + `services/tool_router.py` + `services/tool_schemas.py` | `compile` `:92`; `_compile_lore_story` `tool_router:6790`; EN-схема `tool_schemas:469–488`; `lore_graph_slice`/`lore_dense_dialogs` через `database.py:9725/9865` | Творческий материал + дословная выдача | **Отдельный читатель того же архива** (см. §3 R1); store (`lore_stories`) существующий |
| **ONTO-01 (типизированная семантика)** | `services/semantic_contracts.py` (+ `services/grounding_validator.py` для фактчека) | `project_identity` `:665`; `project_fact_meaning` `:1178`; потребитель `mca_rc:2292 _semantic_hints` → `:2133 RetrievalOverview` → `:2486 apply_overview_to_bundle`; в фактчеке `factcheck_service.py:43` | Проекция типа/роли/времени/провенанса как bounded-подсказка | **Чистый projection/reader**, ни одной записи; отбор кандидатов не меняет (`tests/test_memory_unified_retrieval.py:518`) |
| **Бюджеты и приоритеты** | `services/direct_context_composer.py` | `P0`/`P2` `:52/:54`; `CANONICAL_ORDER` `:109`; `composer_on` `:138`; `episode_gap_seconds` `:201`; `episode_max_messages` `:206`; `episode_max_count` `:216` | Как блоки режутся и в каком порядке идут | **Pure policy/reader** (никаких записей в память) |
| **Наблюдение** | `services/turn_trace.py` | `note_tools` `:725`; `_sel_block` `:804`, вызов `:1117` | Годы/рендер/причины по блокам | Reader памяти; **писатель trace** (не памяти) |
| **Гейты** | `services/mca_gates.py` | `evidence_bundle_enabled` `:1034`; `MCA_EVIDENCE_BUNDLE_ENABLED` default ON (`config/settings.py:2472`) | Kill-switch bundle/overview | Pure reader конфигурации |
| **Payload** | `services/payload_builder.py` | `build_messages` `:17` (вызов `direct_chat_service.py:6280`) | Канон порядка сообщений Writer | Pure function |

## 2. Отрицательная проверка: второго пайплайна/хранилища нет

| Проверка | Команда/факт | Результат |
|---|---|---|
| Один retrieval-контракт | `git grep "async def retrieve(" services` @ `f68e7631d` | **1** — `mca_retrieval_context.py:2510` |
| Один отбор фактов | `git grep "def retrieve_fact_candidates" services` | **1** — `summary_memory.py:5846` |
| Нет словарных триггеров у потребителя | `git grep "_HISTORY_MARKERS\|_PERIOD_HISTORY_MARKERS" services/direct_chat_service.py` | **0** (маркеры только в `mca_rc:488/535`, используются для `mode`, а не для замены среза) |
| Нет второго bundle | `apply_overview_to_bundle` (`mca_rc:2486`) вызывается только на существующем bundle (`direct_chat_service.py:6197`, `:12502`) | Один in-memory bundle |
| Нет второго trace-store | `note_tools`/`_sel_block` — существующий `turn_trace`; новых таблиц трассы A2 не показывает | Один trace |
| Хранилища — существующие | A2 `vector-inventory.json`: `graph_facts`, `graph_facts_vec`, `graph_facts_vec_g1`, `smart_archive`, `embedding_cache`, `embedding_quota_state`, `mca_embedding_index_generations` | Набор существующий; schema 48 = QRNG-миграция (карта: v47→48, PG DDL 0; на 2.58.218 DDL 0) |
| Эмбеддинги не перестроены | A2: активная генерация `graph_facts_vec` gen 1, `dims=3072`, `gemini-embedding-001`, `config_revision=adopt1:e540d4ad…`; векторов 31 085 из 31 676 фактов; `smart_archive` gen 2/gen 1 `superseded` | Модель/размерность/набор не менялись |
| Одна векторная нога на ход | `_rag_period_reuse` + окно пересборки `direct_chat_service.py:15535–15544`, пул `:15539` | Один `embed+KNN` на ход, второй вызов переиспользует пул |
| Периодный добор — тот же `retrieve` | `_rag_retrieve` `:14914–14944` вызывается из `_rag_unified_rows` дважды (базовый и добор), обе — один контракт | Второго движка нет |

## 3. Реальные риски дублирования (не скрывать)

| # | Риск | Факт | Почему это риск и что нельзя делать |
|---|---|---|---|
| R1 | **Летописец — второй читатель того же архива вне `retrieve()`** | `lore_compiler_service.py:92` → `database.py:9725` (скан первых 2000 узлов) + `:9865` (FTS-плотность + страйд). Именно он даёт 2022–2023 в творческом классе (2.58.179 §7: 119 строк), тогда как `retrieve()` даёт 2026×10 | Это не второй store и не добавлен VMQ, но это **второй материал-билдер**; он объясняет асимметрию. Нельзя ни отключать его «для паритета», ни строить третий читатель: исправление охвата — в существующих `retrieve()`/period-fill |
| R2 | **Фолбэк `memory.get_rag_facts` при недоступном `retrieve`** | `direct_chat_service.py:15275–15292` (`rows is None` → прежнее чтение того же слоя) | Один слой, не второй store, но этот путь **не получает** политику/period-fill/overview. Нельзя делать его постоянной альтернативой: он существует для двойников без каналов |
| R3 | **`dig_into_lore` читает `smart_messages_fts` напрямую** | `tool_router.py:2608`; годовые окна — аргументы модели; на 2.58.179 год-окно не завершилось (>300 с / ~1 223 с) и в A2 не перепроверялось | Третий читатель, tool-only. Риск: ещё один набор правил отбора. Нельзя добавлять в него второй словарь/эвристику вместо `retrieve()` |
| R4 | **Два sibling-чтения профиля** | `get_user_context_facts(scope='operative'|'historical')` `database.py:12686–12731` и `get_subject_profile_facts` `:12733+` — оба читают `graph_facts` с годовой квотой `limit//5`, но с разной семантикой (о субъекте vs субъект+speaker) | Реальная почти-дублирующая пара. Исправление обязано расширять один из них (по смыслу запроса), а не добавлять третий reader; расхождение семантики должно быть видно в трассе (`subject_role`, `unattributed`) |
| R5 | **Telemetry-счётчики причин на разных стадиях** | `mca_rc:997–1001` (`dropped_budget` — под-категория `dropped_subject`) | Риск ложной арифметики в отчётах: сумма причин ≠ размер пула. Считать долю по `row_years`, не по счётчикам |

## 4. Кто read-only, кто producer (для write-scope)

- **Read-only (никаких записей в память):** `mca_retrieval_context.py` (возвращает структуры),
  `direct_context_composer.py`, `semantic_contracts.py`, `payload_builder.py`, `mca_gates.py`.
- **Producer хранилища (пишет):** `summary_memory.py` (использование/`touch`, квота-архивация,
  запись фактов), `database.py` (DDL/архивация/удаление `delete_graph_fact:12378`), `mca_episodes.py`
  (эпизоды), `lore_compiler_service.py` (истории), `summary_aliases.py` (привязки хода).
- **Producer контекста, не памяти:** `direct_chat_service.py` (блоки, bundle, payload),
  `turn_trace.py` (трасса).
- Практическое следствие: любой read-only замер обязан идти на **копии** БД — иначе векторный канал
  меняет `touch_graph_facts`/`_mark_rag_usage`/`embedding_cache` (именно поэтому A2 использовал
  снимок `ef572781…`).

## 5. Verdict

Инвентаризация подтверждает: маршрут опирается на существующие GraphRAG (`summary_memory`),
эпизоды (`mca_episodes`/`lore_stories`), тематические линии/community-канал, профильные чтения
(`database`) и ONTO-01 (`semantic_contracts` как подсказки в overview/bundle, без влияния на состав
выдачи); второй store, второй retrieval и словарные триггеры отсутствуют (таблица §2). Строка
**закрывается по содержанию** при одном условии: Reviewer принимает R1 как объяснение асимметрии
(второй читатель, не второй пайплайн) и R4 как существующую пару чтений, а не как новый store.

Остаточные риски R1–R5 названы явно; они не требуют кода в этой строке, но обязательны как
ограничения для будущего исправления охвата (TIME-06): расширять существующие чтения, не добавлять
третий reader/словарь/хранилище.
