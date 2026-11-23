# UNIFIED-REPLY UR-C-2 — material seam decision: direct L2 `ContextSelection` — 2026-11-24

- Роль: **Architect**, режим **read-only** по продукту. Локальное время **2026-11-24 00:38 +12:00**
  (2026-11-23 12:38Z). Продукт, тесты, конфиг, `requirements-map.json`, `progress_scope.json`,
  `workflow_state.md` не изменялись; deploy/SSH/LLM/прод не вызывались.
- Вход: trace **`368f35055`** (base **`50981ca88`**, UR-C-1 HEAD; code **`b381a13de`**), ветка
  **`fix/ur-c-2-context-selection`**, product/test diff 0, evidence +101.
- Строки: `UR-09.1`, `UR-09.2`, `UR-09.6`, `UR-09.7`, `UR-11.6`, `UR-BAN-04` (все PENDING).
- **Base note.** Номера строк ниже — указатели дерева `fix/ur-c-2-context-selection` @ `368f35055`
  (UR-линия, включает production 2.58.238 `b81ec52aa`). Planning `master` содержит более старое
  продуктовое дерево; его номера строк для этого решения не использовать.
- Контракт-владелец: `plans/features/unified-reply/arch/unified-reply-contract.md` §2.2/§5/§6/§7
  (коммит `4359b966`, `ARCHITECT_VALIDATED`). Новый архитектурный контур не создаётся.

## 0. Вердикт

**Решение: A2 — единый `ContextSelection` для direct L2 с материализатором из существующих
источников; A1 отклонён, A3 запрещён.** **Вердикт: `ARCHITECT_ADJUSTMENT_REQUIRED`** — целевой
дизайн владельца (§2.2) принимается как A2, но фактическая реализация/тип расходятся с ним в
четырёх местах, которые нельзя «доимплементировать» догадкой (C1–C4 ниже).

A2 выполняется **двумя последовательными инкрементами одного кандидата** (2a — ядро и
материализатор офлайн, 2b — живое подключение); отдельного merge/release 2a не имеет. Все шесть
строк закрываются только интегрированным кандидатом 2b и только после независимого ревью.

| Вариант | Что даёт | Вердикт |
|---|---|---|
| **A1. Window-only parity** | selection только для окна direct L2; старый блочный allocator для остального | **REJECT.** Не закрывает ни одну из шести строк: memory/summary/self-output/retrieval остаются вне selection; появляется второй производитель окна; seam откладывается, работа переделывается в A2 |
| **A2. Full fragment materializer** | один selection из текущих кандидатов + материализатор в канонические блоки + один allocator на payload direct L2 | **ACCEPT**, двумя инкрементами |
| **A3. Hybrid second allocator** | selection для части блоков, старый allocator для остальных | **FORBIDDEN.** Два владельца отсечки на одном payload (UR-11/UR-11.7); прямо запрещено задачей |

## 1. Фактическая база (проверено по коду `368f35055`)

### 1.1 Direct L2 сегодня

`DirectChatService._build_user_content` (`services/direct_chat_service.py:11104`) собирает
`(kind, text)` блоки и вызывает `_compose_user_content` (`:12126`). Внутри:

- кандидаты — пары `(kind, text)` (`:12173`);
- аллокация — старый `_composer.allocate_budget` (`:12336` primary, `:12461` fallback);
- материализация — `_finalize_allocation` (`:12367`): `<Global_Context>` + готовый текст блоков;
- `build_context_selection`/`allocate_selection` в direct-пути **не вызываются**.

### 1.2 Initiative L2 — единственный живой selection

`generate_initiative_reply` (`:17712`): `collect_window_fragments` (`:17779`) →
`build_context_selection` (`:17787`) → фильтр строк окна по `source_id` → `render_window_lines`.
Selection покрывает **только свежее окно**; memory/self-outputs/summary там не собираются.

### 1.3 Composer API (существует, но не live для direct L2)

| Элемент | Строка |
|---|---|
| `ContextFragment` / `SummaryMapRef` / `SelectionProvenance` | `services/direct_context_composer.py:919/958/975` |
| `ContextSelection` | `:1017` |
| `allocate_selection` | `:1585` |
| `build_context_selection` (вызывает `allocate_selection` на `:1924`) | `:1829` |
| `collect_window_fragments` | `:1933` |
| `collect_memory_fragments` (live-вызовов нет) | `:1964` |
| `collect_self_output_fragments` (live-вызовов нет) | `:2059` |
| роли/приоритеты `ROLE_PRIORITY` | `:867` |
| `CANONICAL_ORDER` блоков payload | `:109` |

### 1.4 Что именно отсутствует

1. **Материализатора нет.** `ContextSelection` — данные; в `_compose_user_content` нет функции,
   которая рендерит `<Current_Question>/<Conversation_Thread>/<Conversation_Branch>/<Global_Context>/
   <RAG_Memory>/<Old_Episode>` из фрагментов. `_finalize_allocation` умеет только склеивать старые
   `ContextPiece.text` и `<Global_Context>`.
2. **Производителей для direct L2 нет.** Окно/ветка/ledger/retrieval/конспект существуют как
   старые блочные билдеры (`_build_rag_block:16214`, `_build_old_episodes:11643`,
   `_build_global_context_parts:11494`), но не как типизированные фрагменты одного selection.
3. **P0 неполон.** `allocate_selection` защищает P0 только `ROLE_CURRENT_QUESTION`/
   `ROLE_REPLY_PARENT`. Актуальная пользовательская правка (UR-11.6) остаётся P1/P2 и под
   давлением снимается. Это **дефект контракта**, а не деталь реализации.
4. **Порядок блоков и порядок приоритетов смешаны.** `CANONICAL_ORDER` — порядок payload
   («важное к концу»), `ROLE_ORDER` — порядок приоритетов UR-09. Материализатор обязан сохранить
   порядок блоков payload; иначе меняется промпт.

## 2. Почему A2, а не A1

Шесть строк имеют один общий блокер — direct L2 не использует selection. A1 оставляет:

- memory/self-outputs/summary вне единого отбора (UR-09.6/09.7/BAN-04 не закрываются);
- P0-набор по-прежнему блочный (UR-11.6 не закрывается);
- второй производитель окна: selection и старые thread/global builders одновременно;
- отложенный материализатор, который всё равно придётся писать.

A1 не даёт ни одной закрытой строки и создаёт промежуточный контур, который будет удалён в A2.
Это не «маленький безопасный шаг», а отсрочка единственного полезного изменения.

A2 не изобретает архитектуру: контракт §2.2 уже фиксирует `ContextSelection`, роли, P0 и
«единственный владелец усечения — allocator»; §5 фиксирует ledger read-path; §6 — порядок пакетов.
A2 реализует это на direct L2, переиспользуя существующие retrieval/renderers.

## 3. Замороженный контракт

### 3.1. Что входит в selection, что остаётся фиксированным

**В selection (контекстные источники, переменный объём):**

| Источник (существующий) | Фрагменты | Роль | Prio | Authority | Материализация |
|---|---|---|---|---|---|
| текущее сообщение (`_render_current_question`-источник: полный текст + media) | 1 + части overflow | `current_question` | P0 | primary | `<Current_Question>` |
| reply-parent (из chain/окна) | 1 | `reply_parent` | P0 | primary / bot→supporting | внутри branch/thread, дедуп по tg |
| последние `chat_branch_context_hops` ходов ветки | N | **`reply_branch`** (новая аддитивная роль) | P0 | как у автора | `<Conversation_Branch>` (проекция тех же фрагментов) |
| полная цепочка (`_collect_thread_chain`) | N | `thread` | P1 | как у автора | `<Conversation_Thread>` |
| свежие соседи окна (`collect_window_fragments`) | N | `fresh_neighbour` | P1 | user primary / bot supporting | `<Global_Context>` tail |
| старое окно (кандидатный хвост) | N | `background` | P3 | user primary / bot supporting | `<Global_Context>` middle |
| running summary + watermark (`summary_map_ref`) | N строк | `summary` | P2 | background | `<Global_Context>` head |
| middle-подбор (`global_parts["middle_rows"]`) | N строк | `background` | P3 | background | `<Global_Context>` middle |
| canonical memory leg (`build_memory_request` + `retrieve` + `collect_memory_fragments`) | N | `memory` | P2: verbatim→tier 2, graph/episode→tier 3 | verbatim→primary; graph/episode→background | `<Old_Episode>` (verbatim) / `<RAG_Memory>` (inference, с явной пометкой) |
| RAG facts (`_build_rag_block` kept rows) | N | `memory` | P2, tier 3 | user fact primary / inference background | `<RAG_Memory>` |
| old episode spans (`_build_old_episodes`) | N строк | `memory` | P2, tier 4 | verbatim primary | `<Old_Episode>` |
| `history_supplement` (P0-HA) | N строк | `memory` | P2, tier 4 | background | старый слот с баннером |
| durable self-outputs (`collect_self_output_fragments`) | N | `self_output` | P2 | supporting | `<Global_Context>` (хронологический merge) |

**Фиксированные P0/служебные блоки (вне selection, не режутся allocator'ом):**
`<UserResolutionMap>`, `<Target_User>`, `<user_relations>`, `<protected_facts>`, `<chat_lore>`,
`<Correction_Frame>`, nostalgia hint, sandwich-напоминание, tool evidence, `<Chat_Time_Context>`.
Их собственные существующие caps остаются физическими/безопасностными, а не смысловыми.
Из них только блоки, реально входящие в user-payload (`map/target/relations/protected/lore/
correction/nostalgia/sandwich`), вычитаются из бюджета selection **ровно один раз**; tool evidence
и `<Chat_Time_Context>` уже учтены stage-assembly/`external_tokens` и повторно не вычитаются.

**`reply_branch` — аддитивное поле `ContextSelection`.** Ветка не дублирует thread: последние
`chat_branch_context_hops` фрагментов цепочки лежат в `reply_branch` (P0), остальные — в `thread`
(P1); `fragments()` и `_rebuild_selection`/`as_dict` знают новую роль. Материализатор рендерит
`<Conversation_Branch>` из `reply_branch`, а `<Conversation_Thread>` — из `reply_branch + thread`.
`reply_parent` не получает отдельного тега: материализатор включает его в branch/thread проекцию
(дедуп по `tg_message_id`), поэтому P0-защита reply-parent не теряет строку из ветки.

**Изменение поведения, которое принимается явно:** `reply_branch` становится P0 (как старый
`branch`), старый `episode` перестаёт быть P0 и становится memory P2 (UR-09: memory ниже свежих
соседей). `<UserResolutionMap>` перестаёт быть вытесняемым P2 и становится фиксированным
(атрибуция R0; размер ограничен существующим `chat_map_participants_cap`). Nostalgia hint остаётся
отдельным служебным блоком и больше не вытесняется (небольшой, ограничен существующим капом);
`history_supplement` остаётся вытесняемым P2/tier 4.

### 3.2. Производители: один retrieval на ногу, без новых движков

- Окно/ветка: существующие `get_window_messages`, `_collect_thread_chain`, `chain_item_to_fragment`,
  `row_to_fragment`.
- Self-outputs: существующий `collect_self_output_fragments` (ledger read-only, fail-open → пусто;
  бот не притворяется помнящим). Это bounded candidate pool (текущий `limit=50`), а не полный
  исторический поиск; полнота/пагинация старых своих сообщений — UR-23.8/UR-13, не этот срез.
- Summary: существующий `_build_global_context_parts` → `summary_map_ref`/`summary_map_fragment`.
- RAG facts: существующий `_build_rag_block` (его retrieval/dedup/rerank/ranks) **расширяется
  внутренним out-параметром** с выбранными kept-рядами (не в трассу, без текста); новый producer
  только типизирует их. Повторного retrieval/rerank нет.
- Old episodes: существующий `_build_old_episodes` **расширяется внутренним out-параметром** со
  span rows (в трассу — только id/даты, как сейчас); producer типизирует строки. Повторного
  span-поиска нет.
- Canonical memory leg: **один** дополнительный read-only вызов `_mca_rc.retrieve` с
  `build_memory_request(topic, addressee_uid, reply_parent_uid/text)` и `collect_memory_fragments`.
  Это единственный способ выполнить UR-09.1 «по source refs **и адресу**»: существующий episode-запрос
  адреса не передаёт, а RAG-запрос не передаёт reply-parent. Без этого UR-09.1 остаётся PARTIAL
  (`URC2-RFL-01`), а не закрывается фиктивно.
- Никаких новых таблиц/индексов/эмбеддингов/LLM-агентов. `services/mca_retrieval_context.py`,
  `bot_output_ledger.py`, `database.py` — read-only, без изменений (используются существующие API).

### 3.3. P0, authority и правки (коррекция C1)

- P0 selection: current, reply-parent, reply-branch, **актуальные пользовательские правки**.
- Правка определяется существующим `detect_corrections` (claim_envelope + факт-правка); newer
  correction-фрагмент получает аддитивный `correction=True` и приоритет P0; старая версия остаётся
  `superseded_by` → P3 (факт прошлого утверждения не стирается). Без этого UR-11.6 ложен.
- Authority: `user_statement` → primary; `bot_statement` → supporting («бот это говорил», не истина
  о мире); `summary_inference` (конспект, graph fact, episode preview) → background;
  `external_evidence` (tool evidence) → primary, но остаётся фиксированным P0 вне selection.
- Старые конспекты, graph-связи и случайные style anchors **не** P0; style anchors в активном
  маршруте отсутствуют (UR-E), новых не добавляется.

### 3.4. Материализатор: существующие владельцы формата, порядок payload не меняется (C2)

- Материализатор живёт в `direct_chat_service.py` (владелец формата блоков) и вызывается из
  `_compose_user_content`; composer остаётся без рендера.
- Каждый фрагмент несёт `source_id`; сервис держит индекс `source_id → row/ChainItem/fact tuple/
  ledger record`. Материализатор рендерит **выжившие** фрагменты существующими рендерерами:
  `_chain_line` (thread/branch), `_context_row_line`/`render_window_lines` (окно/self/memory
  messages), `build_rag_context` (факты), готовые summary/middle строки. Для graph facts/episode
  preview source index хранит исходного кандидата; если его нет, рендерится явная пометка
  «вывод модели», а не дословная реплика (UR-BAN-04).
- Компрессия allocator'а не режет префикс автора/дату: рендерер получает сжатый `text` фрагмента и
  сам добавляет prefix/date/reply-маркер. Для dialog-строк допускается снятие фрагмента целиком,
  для memory-фактов/сообщений — сжатие со ссылкой на оригинал (UR-11.5).
- **Порядок блоков payload — `CANONICAL_ORDER`, не `ROLE_ORDER`.** UR-09-порядок — это приоритет
  отбора/вытеснения, а не перестановка промпта. `<Global_Context>` по-прежнему собирается на слоте
  `global_head` (head/middle/tail внутри), `<Conversation_Thread>` — после global, `<Current_Question>`
  — перед sandwich. Новых тегов нет.
- `<Conversation_Branch>` — проекция последних N фрагментов `reply_branch` (те же фрагменты, без
  второй аллокации). `<Conversation_Thread>` — все выжившие `thread`+`reply_branch` в хронологии.
- Self-outputs сливаются в `<Global_Context>` по времени с окном (дедуп по `tg_message_id`), не
  отдельным тегом и не style anchor.

### 3.5. Один allocator на payload; бюджет (C3/C4)

- На успешном direct L2 payload вызывается **ровно один владелец отсечки** — `allocate_selection`
  (один вызов на материализуемый payload-вариант; fallback recompose — тот же allocator на той же
  selection с fallback-бюджетом). `allocate_budget` и `_apply_context_budget` — только fail-open при
  исключении сборки/рендера (не на успешном пути). Статическая проверка: в success-ветке нет
  `allocate_budget`.
- `selection_budget = max(0, effective_input_budget − fixed_p0_tokens)`. `fixed_p0_tokens` —
  map/target/relations/protected/lore/correction/nostalgia/sandwich; считается один раз. Tool
  evidence и `<Chat_Time_Context>` уже учтены stage-assembly/`external_tokens`; повторно не
  вычитаются. Промпты/схемы/медиа/выходной резерв также уже учтены `auto_budget`.
- Сборка и усечение разделены: `build_context_selection(..., budget_tokens=0)` собирает **полный**
  selection (dedup/правки/provenance, без усечения), затем сервис вызывает
  `allocate_selection(selection, primary_budget)`; fallback recompose вызывает
  `allocate_selection` на **той же полной** selection с fallback-бюджетом, не пересобирая её и не
  теряя уже снятые фрагменты. Initiative-путь продолжает передавать реальный бюджет в
  `build_context_selection` (обратная совместимость).
- Memory tiers и порядок снятия (UR-09.6/09.7/11.5): tier 4 episode/background → tier 3 vector/graph
  facts → tier 2 exact/lexical/reply messages. Внутри tier — старые раньше. `summary_inference`/
  background снимаются раньше primary. P0 не снимается: `current`/`reply_parent` при физическом
  переполнении дробятся на части, `reply_branch`/`correction` остаются целыми; в обоих случаях
  `provenance.overflow=True` (политика `ACCEPT_WITH_EXPLICIT_OVERFLOW`, как UR-C-1).
- Legacy смысловые caps активного direct L2 (`graph_rag_context_max_chars`, thread/global row/char
  caps, episode text caps) **перестают быть владельцами отсечки**; их заменяет бюджет
  allocator'а. Retrieval/grouping лимиты (top_k, episode gap/max messages) остаются лимитами
  кандидатов, а не усечением выбранного текста. Физические caps (Telegram/XML safety) остаются с
  явной пометкой «safety».

### 3.6. Ошибки, overflow, fallback

| Ситуация | Поведение |
|---|---|
| Один producer упал (БД/ledger/retrieval) | этот источник пуст + `reason_code` в provenance; остальные источники живут (fail-open по источнику), WARNING |
| `build_context_selection`/материализатор бросил | один fail-open на старый блочный путь, `degraded=True`, WARNING; payload не теряется |
| selection не влезает | `allocate_selection`: drop по tiers, P0 остаётся; `dropped` с причиной |
| P0 физически больше бюджета | P0 сохранён, `overflow=True` + `overflow_parts`; существующее событие `CONTEXT_PHYSICAL_OVERFLOW`; без новой отсечки |
| fallback-модель с меньшим окном | повторный `allocate_selection` на **тех же** фрагментах с fallback-бюджетом; без повторного retrieval; при неудаче — честный overflow/capacity, не отправка primary as-is |

### 3.7. Provenance/наблюдаемость

- `selection.provenance.as_dict()`: `policy_version`, `budget_tokens`, `raw/selected/included`
  counts+tokens, `dropped[{source_id,kind,role,reason_code,tokens}]`, `overflow`, `memory_found`,
  `corrections`, `conflicts`. Только коды/числа/ссылки — без текста (R17-safe).
- Передача — через существующий `PreparedTurnPayload`/turn-trace путь (аддитивное поле/`event_blocks`),
  без нового события/хранилища/БД. Существующие поля инспектора UR-20 не меняются.
- Сериализация: аддитивный R17-safe dict (`as_dict`: коды/числа/ссылки, без текста) в существующем
  prepared/turn-trace; новых форматов, таблиц и обязательных полей нет; старые потребители
  игнорируют неизвестное поле.
- UI UR-21 в этом инкременте **не трогается**; provenance станет источником для отдельной UI-задачи.

### 3.8. Совместимость и откат

- Нет DDL/миграций/API/ACL/param_catalog/web. `ContextSelection` расширяется аддитивно
  (`correction`, `memory_tier`, `compressible`, `ROLE_REPLY_BRANCH`); существующие вызовы
  (initiative) не ломаются.
- Legacy-путь (composer OFF) и fail-open сохраняются; initiative L2 продолжает использовать тот же
  тип/allocator для своего окна (расширение его источников — вне среза).
- Откат: существующий `DIRECT_CONTEXT_COMPOSER_ENABLED` OFF → старый блочный direct L2; либо revert
  коммита. Новый флаг/гейт не вводится; OFF — аварийный, не постоянное состояние.

## 4. Bounded A2: два инкремента, один кандидат

### 4.1. UR-C-2a — первая задача Builder (ядро офлайн)

**Цель:** типизированные производители + материализатор, проверенные офлайн; живой путь не меняется.

Write scope:
- `services/direct_context_composer.py` — аддитивно: `ROLE_REPLY_BRANCH`, `correction`/`memory_tier`/
  `compressible` в `ContextFragment` и `fragment_priority`; producer-адаптеры для fact rows /
  episode spans / self-outputs / summary/middle (без нового retrieval).
- `services/direct_chat_service.py` — `_build_l2_selection_candidates(...)` и
  `_materialize_selection(...)` как чистые helper'ы с инъекцией существующих renderers; **без**
  изменения `_compose_user_content` live-ветки.
- `tests/test_ur_context_selection.py` — unit: роли/tiers/correction P0/authority/dedup/provenance;
  parity: на фикстуре «всё влезает» материализованные блоки байт-в-байт совпадают со старыми
  рендерами для пересекающихся источников.
- `py_compile` + `git diff --check`; affected suite (311) зелёный.

DoD: новый pipeline вызывается только тестами; live payload не изменился; нет нового gate/порога;
нет изменений `direct_l1.py`, `mca_retrieval_context.py`, `bot_output_ledger.py`, `database.py`.
2a **не мержится и не ревьюится отдельно** — это milestone внутри кандидата.

### 4.2. UR-C-2b — вторая задача (живое подключение)

- `_compose_user_content`: собрать selection один раз (`build_context_selection(budget_tokens=0)`),
  вычесть fixed P0 один раз, вызвать `allocate_selection` для активного payload-варианта,
  материализовать, отдать provenance. Fallback recompose — `allocate_selection` на той же полной
  selection.
- Единственный новый read — canonical memory leg: `build_memory_request` + `retrieve` +
  `collect_memory_fragments` (один bounded вызов, fail-open; RAG/episode legs переиспользуют уже
  выполненные вызовы, второго поиска нет).
- Удалить смысловые caps с активного пути; оставить safety caps.
- Fail-open на старый путь только при исключении.
- Новый `tests/test_ur_c_2_live_wiring.py`: live-сценарии шести строк + parity/fail-open/бюджет/
  «нет второго аллокатора»; затронутые suite (311 + 89) зелёные.
- После независимого ревью — привязка шести строк с `covers_row_acceptance: true`; иначе строка
  остаётся PARTIAL с названным RFL.

## 5. Приёмка и строки

Ниже — **целевые** строки для кандидата 2b; этот артефакт не привязывает VERIFIED и не заменяет
независимое ревью. Привязка — только после candidate-bound тестов и review.

| Строка | Что доказывает тест | Целевой итог (2b) |
|---|---|---|
| `UR-09.1` | окно из 5 свежих офтоп-строк; старая ветка вне окна с адресатом/reply-parent выбрана canonical memory leg; `msg:<old>` в payload; лимит строк окна не стал информационным потолком | VERIFIED (2b) при наличии memory leg; иначе PARTIAL + `URC2-RFL-01` |
| `UR-09.2` | `build_context_selection` вызван ровно один раз на payload-вариант; `allocate_budget` — 0 на success; `allocate_selection` — единственный владелец (fallback recompose на той же selection); `provenance` содержит все kind/role, `policy_version`, причины dropped; `as_dict` без текста | VERIFIED |
| `UR-09.6` | кандидаты [vector fact, exact msg, lexical msg, episode] → memory order tier 2→3→4; дубль по `tg_message_id` один раз, `duplicate_source`; exact/lexical/reply раньше vector | VERIFIED (2b) |
| `UR-09.7` | summary fragment `authority=background`; `summary_map` с watermark/new_since; исходные сообщения остаются в payload; конспект не primary | VERIFIED |
| `UR-11.6` | tight budget: current/reply/branch/correction/target/protected/evidence остаются; старый summary/episode сняты; style anchors отсутствуют; правка P0 | VERIFIED |
| `UR-BAN-04` | bot_statement=supporting, summary/graph=background, user=primary; слова бота присутствуют как факт коммуникации; нет «подражай»/style anchor | VERIFIED |

Дополнительно (не строки, но обязательные инварианты):
- parity «всё влезает»: блоки пересекающихся источников совпадают со старым путём;
- fixed P0 вычтены один раз; total ≤ budget, кроме явного overflow;
- fail-open ровно один, `degraded=True`;
- нет `allocate_budget` на success-пути (AST/spy);
- self-output ledger fail-open → пусто, без выдуманной истории;
- нет новых тегов/промпт-текста/PVR-изменений.

## 6. Исключения / RFL (не закрываются этим решением)

- `UR-11.1/11.4/11.7/11.8` — сведение `allocate_budget` и `allocate_selection`, capacity-error
  политика, legacy-параметры, второй резолвер: отдельный UR-11-инкремент; в 2b `allocate_budget`
  остаётся только для L1/fail-open.
- `UR-12.4/12.5` — UI-покрытие watermark и soft bound `CHAT_GLOBAL_CONTEXT_LIMIT`: UR-F/UR-21.
- `UR-13/13.1/13.2/13.4/13.6/13.8`, `UR-BAN-03` — типы памяти/пагинация/identity-prior под
  нагрузкой: reuse существующего retrieval, без нового доказательства.
- `UR-23.6/23.7/23.8` — семантика самоповтора и полнота ledger на Summary/Initiative send-путях:
  direct read-path покрыт, остальное — отдельно.
- `UR-04.3` — L1/L2 получают разные проекции одного набора: L1 остаётся UR-C-1, L2 — этот срез;
  полное совместное проектирование не заявляется.
- Initiative L2 memory/self/summary producers — не входят; окно инициативы уже на selection.
- UI UR-20/UR-21, PVR/prompt-тексты, VMQ/M5 parked, DDL/ACL — не затрагиваются.
- `URC2-RFL-01`: если memory leg с адресом/reply-parent нельзя добавить без регрессии принятого
  episode/RAG поведения — `UR-09.1` остаётся PARTIAL, остальные пять закрываются.
- `URC2-RFL-02`: если `allocate_budget` нельзя оставить только на L1/fail-open без второго
  владельца на L2 — 2b останавливается и возвращается к Architect (не гибрид).

## 7. Риски и митигация

| Риск | Митигация |
|---|---|
| Изменение состава промпта (memory/episode/self-output) | parity-тест «всё влезает»; pressure-тест tiers; явный overflow; никакого нового текста промпта |
| R0 адресация/атрибуция при merge ledger+window+thread | дедуп по `tg_message_id`; `speaker_uid`/alias из существующих резолверов; тест multi-speaker + bot; branch P0 |
| Двойная отсечка | один `allocate_selection` на payload; AST/spy `allocate_budget`=0; caps сняты с активного пути |
| Дублирование retrieval/латентность | RAG/episode producers используют уже выполненные вызовы; memory leg — один bounded read-only вызов; тест «ровно один вызов»; fail-open |
| Ledger read failure | пустой `self_outputs`, WARNING, без выдуманной истории |
| Бюджет: fixed P0 дважды | один расчёт `fixed_p0_tokens`; тест total; overflow явный |
| Prompt/version integrity | новых машинных блоков нет; PVR не трогается; `<Chat_Time_Context>` остаётся один |
| Ревью-скоуп | 2a — milestone; 2b — единственный кандидат для ревью/привязки строк |

## 8. Проверка этого артефакта

- Инспекция: `368f35055`/`50981ca88` деревья; diff `50981ca88..368f35055` = только
  `evidence/ur-c-2/seam-trace-2026-11-24.md` (+101); product/test diff 0.
- Базовая линия из trace: `tests/test_ur_context_selection.py` + `test_ur_bot_output_history.py` +
  affected suite — **311 passed**; Architect тесты не перезапускал (read-only).
- `requirements_gate` не запускался: это artifact-only решение, не реализация.
- Продукт/тесты/конфиг/map/status/progress не изменялись; deploy/SSH/LLM/прод не вызывались.

## 9. Готовность

- Решение: **A2**, два инкремента, первый Builder task — **UR-C-2a** (офлайн-ядро и материализатор).
- Ветка/база: `fix/ur-c-2-context-selection` @ `368f35055`; продуктовая работа — от неё, не от
  planning `master`.
- Новый gate/порог/промпт-ослабление не вводятся; второй allocator запрещён; owner QA не требуется.
- После 2b — независимое ревью; строки привязываются только по фактам тестов; иначе PARTIAL + RFL.
