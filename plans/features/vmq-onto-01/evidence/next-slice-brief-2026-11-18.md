# VMQ-ONTO-01 — brief следующего среза после QRNG-поезда (2026-11-18)

Статус: **read-only архитектурная подготовка**. Ни одна строка карты не менялась; кода, тестов, планов, `plans/progress_scope.json` и `plans/workflow_state.md` этот документ не трогает. Деплой и SSH не выполнялись.

## 0. База и метод

| Параметр | Факт |
|---|---|
| Production | `2.58.216` @ `5046090c7c3a9cdc59a37a0082a5effbdda9f1c7`, content `faa2125c7`, schema 47, DDL 0 |
| QRNG-поезд | `2.58.217` (текущий кандидат `f68e7631d`, content `b6c9bb0b`) — под независимым ревью; QAN-REC evidence в карте пока привязан к `7f0e50ac`, актуальная привязка — после деплоя |
| VMQ-карта | `plans/features/vmq-onto-01/requirements-map.json`: 12 VERIFIED / 7 REVIEW / 6 READY_FOR_LIVE / 44 PENDING из 69 обязательных; верхняя привязка карты — `2.58.208 @ a3262403` |
| Код | читался только через `git show 5046090c7:<path>` / `git grep 5046090c7`; рабочее дерево не использовалось как «деплой» |
| Ограничение | production-БД в этой задаче не читалась; выводы о live-строках опираются на существующие evidence-артефакты и код, а не на новый прогон |

**Главный bookkeeping-факт:** карта всё ещё привязана к `2.58.208`, а production уже `2.58.216`. Это не продуктовый дефект, но до любого binding/release нужно перепривязать evidence к `5046090c7` (или к SHA после 2.58.217) и проверить, что память/время не менялись. Между `a3262403` и `5046090c7` файлы `services/mca_retrieval_context.py`, `services/summary_memory.py`, `services/memory_diagnostics.py` не менялись; `services/direct_chat_service.py` менялся L1/voice-дельтой, но функции памяти/блоков (`_build_rag_block`, `_build_old_episodes`, `_rag_unified_rows`, `_period_trace`) остаются вне этой дельты — это нужно подтвердить точным `git diff`/blob-сравнением перед привязкой, а не заявлять «файл не менялся». L1-часть (2.58.215) как раз влияет на `memory_scope`, поэтому live-only строки всё равно требуют реального L1-наблюдения.

---

## 1. Классификация открытых не-QRNG строк

Обозначения: **(a)** доказуемо сейчас существующим evidence + Reviewer/PM close-out; **(b)** нужен малый измерительный/документальный инкремент, продуктовый код не обязателен; **(b-code)** нужен ограниченный код; **(c)** genuinely live-only с конкретным agent-owned триггером; **(d)** внешнее/owner-only (в этом наборе нет).

### 1.1. Voice и O-04

| ID | Сейчас | Класс | Что именно доказано / чего не хватает | Рекомендация |
|---|---|---|---|---|
| `V-01` | REVIEW | **c** | Replay 2.58.216 §3: три сохранённых объекта, `ready`, revision 1, один source-ref, идемпотентность. Но acceptance говорит «реальное голосовое в Telegram создаёт ровно один source-ref»; replay не является входящим Update. Voice-карта сама держит `VT-AMEND-INCOMING-UPDATE` в READY_FOR_LIVE. | Статус не поднимать. Реальный incoming voice/video_note — agent-owned фоновое наблюдение; при первом событии снять `transcript_status='ready'`, `revision>=1`, текст и Writer-блок. |
| `V-02` | REVIEW | **b** | Replay §3 делает reply на каждый объект по отдельности; bundle из 2–3 соседних медиа не снимался. Механизм есть: `tests/test_vmq_v_voice_writer.py::test_two_adjacent_voices_delivered_with_authors` (строка 172), `test_three_adjacent_voices_ordered` (191) на 5046090c7. | Один read-only прогон на сохранённых 2–3 соседних объектах через `resolve_voice_bundle`/`render_voice_block`; зафиксировать порядок, авторов, отсутствие подмены. Код не нужен. |
| `V-03` | REVIEW | **c** | Replay §3 доказывает, что `<voice_transcripts>` содержит текст всех трёх (717/730/377 символов), но это блок, а не финальный Writer payload реального хода. Acceptance требует «зафиксированный финальный payload». | Статус не поднимать. При первом реальном voice-ходе снять финальный payload/`<Voice N>`-блок из трассы. |
| `V-04` | REVIEW | **c** | Replay §3: repeat → `memorize skipped`, revision 1, нет новых строк; stale pending → `unavailable/stale_pending` (deploy §7). Это restart/idempotency на сохранённых объектах, но не live analogue race для входящего пути. | Статус не поднимать. Живой аналог — первый incoming voice с pending/ready переходом; race-fixture уже есть в тестах. |
| `O-04` | READY_FOR_LIVE | **b** | `release-2.58.204/postdeploy-e2e.json`: route trace PASS (один retrieve/один bundle), 20/20 fingerprint match; `correction_effect.observable=false` — ни одно из 1 438 сообщений с `revision>1` не входило в source-refs сэмплированных эпизодов. Acceptance требует, чтобы исправления/версии применялись к последующим запросам. | На read-only копии прод-БД найти эпизод, в source-refs которого есть сообщение с `current_revision>1`; если такого нет — создать контролируемую правку на копии через продуктовый путь и повторить запрос. Код не нужен; status — только после наблюдаемого effect. |

**Прямой ответ по V:** replay 2.58.216 **не заменяет** входящий Telegram voice для V-01/V-03/V-04 по тексту строк. Для V-02 он не покрывает 2–3-медийный bundle. Сильный частичный evidence есть; VERIFIED без live-события будет инфляцией. Это совпадает с `VT-AMEND-INCOMING-UPDATE` (READY_FOR_LIVE) в voice-карте.

### 1.2. MEM

| ID | Сейчас | Класс | Что именно доказано / чего не хватает | Рекомендация |
|---|---|---|---|---|
| `VMQ-MEM-01` | REVIEW | **a** | `formulation-class-matrix.json` + `measurement-2026-11-15.md` §4: девять формулировок на одном корпусе 2 075 621 сообщения, включая точный owner-запрос; baseline/candidate идентичны. | Оставить REVIEW; при перепривязке к 2.58.216 добавить «memory route unchanged» note. |
| `VMQ-MEM-02` | PENDING | **a** (с оговоркой) | `run-retrieval-trace.json`: per-run след `retrieve()` (request/status/channels/pool/facts/period_fill/overview) + блоки Writer; `measurement-2026-11-15.md` §3/§7. Оговорка: `relations` пуст (0 рёбер, `empty_reason=empty`), `EvidenceBundle` как объект не сериализован. | PM/Reviewer: принять явный ноль связей с причиной или признать, что для MEM-02 нужен отдельный relation-trace. Код не нужен, если Reviewer принимает explicit zero. |
| `VMQ-MEM-03` | PENDING | **a** (с оговоркой) | `metrics-comparison.json`: coverage, chronological accuracy, deterministic relevance, fabricated relations; знаменатели и метод зафиксированы. Оговорка: `fabricated_relations = 0/0` — вакуумно; relevance — детерминированный предикат, не LLM-судья. | Reviewer должен принять метод и `not_applicable` для 0/0. Если требует непустой знаменатель — это отдельный measurement, не код. |
| `VMQ-MEM-04` | READY_FOR_LIVE | **c** | Slice D: под `historical` A1/A1P дают одинаковый состав годов; под `auto` — 2026:10, паритет не заявляется решением Architect. Творческий путь «Летописец» даёт 148 строк 2022–2023, обычный — 0 до 2026. | Не закрывать без реального L1 `memory_scope` на историческом вопросе. Если L1=`auto` — это L1/prompt finding, а не повод возвращать словарь в retrieval. |
| `VMQ-MEM-05` | PENDING | **b** (evidence) | `creative-not-proof-guard.md` отсутствует; метод уже есть в `measurement-2026-11-15.md` §3/§7 (текст ответа не генерировался). | Написать короткий протокол приёмки; продуктовый код не нужен. |
| `VMQ-MEM-06` | PENDING | **b** (evidence) | `architect-e2e-path.md` существует, но написан на `32e018b9` (2.58.179) и не отражает Slice B/C/D. Acceptance требует Architect-трассу по пяти классам на реальном коде. | Architect-аддендум на 2.58.216: путь `question → retrieve → coverage/expansion → validation → Writer` + точки потери по классам. Код не нужен. |
| `VMQ-MEM-07` | PENDING | **b** (Reviewer) | `reviewer-independent-comparison.md` отсутствует; Reviewer должен сам выбрать вопросы/трейсы, не опираясь на артефакты Builder. | Независимый прогон Reviewer на копии прод-БД; это работа Reviewer, не Builder. |
| `VMQ-MEM-08` | PENDING | **b** (evidence) | `reuse-inventory.md` отсутствует. `run-retrieval-trace.json` + `vector-leg-inventory-2026-11-15.json` уже подтверждают один retrieve, отсутствие DDL/второго store и неизменность embeddings. ONTO-01 теперь выложен (2.58.204+), поэтому старый gap «ONTO только в кандидате» снят. | Собрать короткий reuse-inventory из существующих артефактов; код не нужен. |

**Общая причина, которая реально открыта:** не форма трейса, а **доставка отношений** (`E_relations_years`/MEM-02) и **паритет обычного/творческого пути** (MEM-04). Обе видны в `measurement-2026-11-15.md` §8: связи 0 рёбер, обычный путь 0 строк до 2026. Это не быстрый фикс; если Reviewer не принимает explicit zero/`not_applicable`, нужен отдельный corrective, а не правка внутри evidence-среза.

### 1.3. TIME

| ID | Сейчас | Класс | Что именно доказано / чего не хватает | Рекомендация |
|---|---|---|---|---|
| `VMQ-TIME-01` | READY_FOR_LIVE | **c** | Под `historical` Slice D даёт старые годы; под `auto` — 2026:10; реальный L1 `memory_scope` не наблюдался. Матрица на копии есть, но pass/fail зависит от L1. | Ждать первый реальный исторический вопрос без года; снять `memory_scope`/`response_act` из durable `turn_trace`/`llm_usage_events`. Если `auto` — строка не проходит, это L1/prompt finding. |
| `VMQ-TIME-02` | READY_FOR_LIVE | **c** | Slice D: reply-путь под `historical` — P1 2023/2024, P2 2024/2025, P3 2023/2024; tool-биография — 5 лет. Под `auto` reply — 2026:10. У P1 нет подтверждённых субъектных фактов 2023/2024 (данные). | Нужны реальный L1 + `not_applicable` с доказательством пустого покрытия. Код не нужен. |
| `VMQ-TIME-03` | READY_FOR_LIVE | **c** | Slice B: event без года с `historical_recall` даёт 2023+2024; без сигнала — 2026:10; Old_Episode для 2023 — 18 сообщений. Реальный L1 не наблюдался. | Тот же live-триггер; проверить, что год события не подменён поздним аналогом. |
| `VMQ-TIME-04` | REVIEW | **b** (measurement; code — опционально) | В коде есть `_period_trace` (`services/direct_chat_service.py:2765`: pool/kept/dropped_status/dropped_budget/pool_expired/age_policy), `turn_trace._sel_block` (per-block `years`/`rendered`/`skip_reason`/`source_ids`) и `mca07_retrieval` (`years`/`excluded`). Но: `note_tools` (`services/turn_trace.py:725`) пишет только tool/status/out_chars/refs — без годов и источников `dig`/`Летописца`; единой четырёхступенчатой таблицы `candidate → accepted → rendered → Writer` для всех блоков нет. `dig_into_lore` (`services/tool_router.py:2608`) и `compile_lore_story` (`:6790`) существуют, но их годовой состав не попадает в durable trace. | **Предпочтительно:** расширить существующий harness `evidence/vmq-mem/harness-2026-11-15/` — добавить в `run-retrieval-trace` поля `_period_trace`, годы `dig`/`lore`, per-block stage table и финальный Writer-блок; прогнать на read-only копии. Это закрывает TIME-04 как evidence без продукт-кода. **Если Reviewer требует product telemetry:** минимальный код — `services/turn_trace.py` (`_tool_entry`/`note_tools` + allowlist), `services/tool_router.py` (bounded `years`/`sources`/`empty_reason` в envelope dig/lore), `web/api/routes.py` (expose in turn diagnostics) + тесты; без новой таблицы/store, без изменения retrieval-поведения. |
| `VMQ-TIME-05` | PENDING | **b** (evidence) | `year-bias-root-cause.md` существует и содержит числа по ветвям (квота 50, decay half-life 60/floor 0.1, профиль 10 свежих, FTS/эпизоды). Но нет таблицы `confirmed/rejected` по **каждой** требуемой ветви и контроля «фикс начат после первопричины»; ветвь «окна Летописца по плотности, а не годам» не измерена отдельно. | Добавить branch-table с воспроизводимыми измерениями и контроль порядка работ. Продуктовый код не нужен. |
| `VMQ-TIME-07` | READY_FOR_LIVE | **b** (measurement) | `time-scope-remeasurement.md` отсутствует; `measurement-2026-11-15.md` §4 — это baseline/candidate до Slice D, не «после». Нужна матрица до/после на 2.58.216. | Read-only прогон на копии прод-ДБ 2.58.216: классы A–E, годы по блокам, coverage, relevance, непроверяемые refs, контрпример. Telegram-сообщение не требуется. |
| `VMQ-TIME-08` | PENDING | **b** (Reviewer) | `reviewer-real-archive-verification.md` отсутствует. Нужен независимый набор вопросов Reviewer, source refs нескольких лет, current-state негатив и собственный контрпример. | Независимый прогон Reviewer; без кода. |
| `VMQ-TIME-09` | PENDING | **b-code** (UI) | Backend уже есть: `services/memory_diagnostics.py:820 retrieval_year_coverage` (durable `mca07_retrieval`, `years`/`excluded`), `web/api/memory_overview.py:250 GET /memory/retrieval-coverage`, плюс per-turn diagnostics в `web/api/routes.py` (`direct_turn_selection`/`blocks.years`). В `web/app.js` нет ни одного потребителя `retrieval-coverage`; виджетов «Статуса»/«Аналитики» с покрытием годов и причинами исключения нет. | UI-срез после 2.58.217 (см. §3). Обязателен Visual Preservation Map и Playwright/Browser Use; нельзя рисовать проценты без знаменателя или выдавать aggregate за per-run. |

**Про источник L1 для TIME-01/02/03 и MEM-04:** засчитывается реальный L1-план с `memory_scope`/`response_act` — production-ход либо agent-run deployed L1 с реальным production-ключом, если он разрешён; синтетическая разметка без L1 не засчитывается. Это измерение, а не owner QA; при отсутствии события — честный `not_applicable`/open, без polling.

### 1.4. NEXT

| ID | Сейчас | Класс | Что именно доказано / чего не хватает | Рекомендация |
|---|---|---|---|---|
| `VMQ-NEXT-01` | PENDING | **c** (+ опционально b) | На проде 11.11.2026 два хода: `period_vector_leg=ok`, `vector_rows=0`, `vector_pool_miss=1`, `period_kept=0`; один периодный вызов на ход. Не наблюдано: векторная строка ≥1 с `subject_proxy=knn`, доставка старой строки, operative-паритет. `k=32` есть в коде (`summary_memory.py` `stats["vector_pool"]=k`, `period_pool=32`), но не в `usage_json.period_fill`. | Не покрывается NEXT-02/05. Ждать реальный исторический ход с непустой векторной ногой; `k=32` доказывать кодом/тестом, не телеметрией. Если Reviewer требует `vector_pool` в событии — добавить поле `vector_pool` в `period_usage` (без изменения поведения) отдельным малым код-инкрементом. |
| `VMQ-NEXT-03` | REVIEW | **b** (measurement) | Controlled positive `fact:2242` (2023, `stems_shared=2`) переживает валидный `{"selected":[]}` под historical/auto: `period_kept=1`, `period_kept_despite_empty=1`, exit 0. Но исходные 17 вопросов не дают защищённой периодной строки в пуле; полная клауза «0 пустых блоков при уже стоявшей строке» не доказана. | Не покрывается NEXT-02/05. Нужен более широкий real-archive population/контрольный вопрос, где защищённая строка реально в пуле; без кода. |
| `VMQ-NEXT-04` | PENDING | **b** (measurement/Reviewer) | C1 auto — 0 периодных строк; C2 auto — 0 строк лексического добора, 10 кандидатов все `shared=1`, top-64 старых FTS все `shared=1`; правило C2 не применено ни к одной строке. Синтетическая фикстура не считается архивным доказательством. | Не покрывается NEXT-02/05. Нужен положительный архивный случай (строка лексического добора в C2 с product `stems_shared`) или решение Reviewer о допустимости archive-wide absence; без кода. |

### 1.5. QRNG-смежные открытые строки (не входят в рекомендуемый срез)

Эти строки не дублируются здесь: действующая спецификация — `requirements-map-qrng-recovery-2026-11-17.json` (34 QAN-REC-строки), их привязка — после деплоя 2.58.217.

| Группа | Отношение к QAN-REC | Что делать |
|---|---|---|
| `Q-01..Q-09` | QAN-REC покрывает реестр/селектор/fallback/UI/keys/RBAC/security/deploy; Q-07/Q-09 (eligible map/attractor, влияние на решение) не переопределены | ждать 2.58.217; привязывать QAN-REC, не дублировать базовые Q-строки |
| `QM-01..QM-09` | QAN-REC расширяет большинство; `QM-06` (вопрос владельцу о недоступных реквизитах) остаётся отдельным | после 2.58.217; `QM-06` — только если реально нужны реквизиты IBM |
| `S-01..S-03` | S-01 частично покрыт UI/ACT; S-02 (quota/jobs/queue/pool раздельно) и S-03 (воронка со знаменателями) — нет | отдельный observability-срез после QRNG deploy |
| `U-01/U-02` | U-01 частично покрыт; U-02 (кликабельная трасса, фильтры, accessibility) — нет | объединить с TIME-09 UI после 2.58.217 |
| `R-01..R-04` | R-01 для QRNG покрыт QAN-REC-DEPLOY-01; R-02/R-03/R-04 — нет | release-уровень, только после функциональных строк |
| `I-01..I-06` | QAN-REC добавляет только перечень применений; интеграция потребителей не переопределена | после QAN-пула/2.58.217, отдельный integration-срез |

---

## 2. Что именно отсутствует в TIME-04 и TIME-09 (точные источники/наблюдатели)

### 2.1. TIME-04: доступность источников

| Источник | Где есть | Что даёт | Чего не хватает |
|---|---|---|---|
| `dig_into_lore` | `services/tool_router.py:2608` | `coverage.messages_total/messages_shown/sampling`, `first_seen/last_seen`, snippets/facts | В durable trace попадают только имя/статус/размер/refs (`turn_trace._tool_entry`); годы/состав окон не пишутся. Snippets часто выжимаются бюджетом (`snippets=0`). |
| «Летописец» (`compile_lore_story`/`lore_compiler_service`) | `services/tool_router.py:6790`, `services/lore_compiler_service.py` | `lore_graph_slice` + `lore_dense_dialogs`, годы/окна | Нет per-run следа годов в durable events; harness `lore_probe` снимает это отдельно. |
| Единый retrieval | `services/mca_retrieval_context.py` | `years`, `excluded` (`policy_operative/status/expired/relevance/budget`), `period_fill` | `years` — это выданный retrieval, не обязательно дошедший до Writer блок. |
| Per-block trace | `services/direct_chat_service.py` `_block_years`, `services/turn_trace.py` `_sel_block` | `blocks[].years`, `rendered`, `skip_reason`, `source_ids` | Нет единой таблицы `candidate → accepted → rendered → Writer` и нет tool-источников. |
| Четыре ступени | `direct_chat_service._period_trace` | `pool`, `kept`, `dropped_status`, `dropped_budget`, `pool_expired`, `age_policy`, `vector_leg` | Только периодная нога; не все блоки и не Writer-стадия. |

**Вывод:** источники и наблюдатели **существуют**, но единой машинно-читаемой четырёхступенчатой трассы с `dig`/`Летописцем` в продукте нет. Это подтверждает `workflow_state.md`: «TIME-04 остаётся REVIEW, потому что источники Летописец/dig и четырёхступенчатая трасса всё ещё отсутствуют».

**Минимальный read-only замер (предпочтительно, без продукт-кода):**
1. На копии прод-БД 2.58.216 (после 2.58.217 — на schema 48) прогнать существующий harness `evidence/vmq-mem/harness-2026-11-15/` по 5 классам + A1P/T2/T3.
2. Расширить `run-retrieval-trace`:
   - `_period_trace` целиком (pool/kept/dropped_status/dropped_budget/pool_expired/age_policy/intent/source);
   - `dig_into_lore` — `coverage`, `sampling`, годы из `first_seen/last_seen` или SQL-окон, `snippets`/`facts` counts;
   - `compile_lore_story`/`lore_probe` — годы graph/dialogs и границы окон;
   - per-block `candidate → accepted → rendered → skip_reason` и `blocks[].years`;
   - финальный Writer/context payload: какие блоки и годы реально вошли.
3. Сверить с SQL по годам; сохранить JSON + короткий MD; не писать в живую БД, не отправлять сообщения.

Если Reviewer потребует product telemetry, код-минимум: `services/turn_trace.py` (`_tool_entry`/`note_tools` + allowlist), `services/tool_router.py` (bounded metadata в envelope dig/lore), `web/api/routes.py` (выдача в turn diagnostics) + тесты. Не менять `retrieve()`, промпты, лимиты, бюджеты; не создавать таблицу/второй trace-store.

### 2.2. TIME-09: что именно отсутствует

- Backend покрытия уже есть (см. §1.3), но он **aggregate**: `retrieval_year_coverage` читает последние 200 `mca07_retrieval` и суммирует `years/excluded`. Это не «фактический прогон запроса» в смысле acceptance.
- Per-turn данные есть в `direct_turn_selection` (`blocks[].years`, `rendered`, `skip_reason`, `source_ids`) и в turn diagnostics endpoint; UI их не показывает.
- В `web/app.js` нет вызова `/api/memory/retrieval-coverage`; нет блока «покрытие по годам» и «причины исключения» в «Статусе»/«Аналитике».
- Нет визуального снимка, сверенного с реальными событиями; нет честных `0/нет данных` для пустых окон.

**Вывод:** TIME-09 — реальный UI-срез, не evidence-only. Он должен использовать существующие endpoints, различать «выдано retrieval» и «дошло до Writer», не подменять aggregate за per-run и не рисовать проценты без знаменателя. Перед реализацией обязательны Playwright + Browser Use и Visual Preservation Map для существующих блоков «Статус»/«Аналитика»; в этом brief конкретная вёрстка не предписывается.

---

## 3. Рекомендуемый следующий срез и безопасный порядок

### Срез A (основной, можно начинать сейчас): VMQ-MEM/TIME evidence close-out

**Цель:** закрыть доказательный разрыв, не строить новую функциональность. Продуктовый код не нужен; запись только в `plans/features/vmq-onto-01/evidence/vmq-mem/` и `.../time/` (плюс `.../vmq-v/`, `.../m2/` для V/O-04).

**Состав:**
1. Перепривязать evidence к `5046090c7`/2.58.216; добавить «route unchanged» note для memory/time (2.58.216 менял только voice/media).
2. V-02: read-only bundle 2–3 соседних сохранённых объектов.
3. O-04: найти/создать контролируемую correction/version-пару на копии; снять route trace + effect.
4. MEM-02/03: привязать `run-retrieval-trace.json`/`metrics-comparison.json`/`measurement-2026-11-15.md`; Reviewer close-out с явной фиксацией relations 0/0 и relevance-предиката.
5. MEM-05/06/08: `creative-not-proof-guard.md`, Architect-аддендум, `reuse-inventory.md`.
6. TIME-05: branch-table `confirmed/rejected` + контроль порядка + недостающая ветвь Летописца.
7. TIME-07: read-only матрица до/после на 2.58.216.
8. TIME-08: независимый прогон Reviewer.
9. NEXT-03/04: broader real-archive case / positive lexical case; без кода.
10. TIME-04: harness-трасса по §2.1 (предпочтительно) или product-trace-код, если Reviewer настаивает.

**Целевые статусы (предложение, не изменение):** MEM-02/03/05/06/08 → REVIEW; TIME-05 → REVIEW; TIME-08 → REVIEW, затем VERIFIED только при независимом прохождении; TIME-07 **остаётся READY_FOR_LIVE** до фактической матрицы (при pass → VERIFIED, при fail — finding, не понижение); NEXT-03 остаётся REVIEW с более широким case; V-02 остаётся REVIEW с bundle-evidence; O-04 остаётся READY_FOR_LIVE до correction-effect. MEM-04/TIME-01/02/03 остаются READY_FOR_LIVE до реального L1; V-01/03/04 — до incoming Update; NEXT-01 — до live-vector turn. VERIFIED нигде не заявляется без соответствующего live/Reviewer-доказательства.

**Разбиение при одном writer'е:** A1 (V-02/O-04) и A2 (MEM/TIME) — disjoint по evidence-каталогам. Если доступен только один writer, начинать с **A2**: он разблокирует больше строк и даёт матрицу для MEM-04/TIME-01/02/03; A1 — малая отдельная полоса, её можно сделать сразу после.

### Срез B (после 2.58.217 deploy): VMQ-U/TIME-09 UI

**Почему после:** `web/app.js`, `web/index.html`, `web/api/routes.py`, `services/status_service.py`, `services/module_registry.py`, `services/database.py`, `services/config_cache.py`, `services/param_catalog.py`, `services/mca_random_source.py` — write-scope QRNG-поезда. До деплоя 2.58.217 UI-правка создаст конфликт и риск потерять QRNG/B3.

**Состав:** `web/static/status-analytics.js`, `web/index.html`, `web/app.js`, `handlers/web.py`, `tests/ui_vmq_status_analytics_e2e.py` — как уже записано в `plan.md` §14 п.8. Использовать существующие `retrieval_year_coverage` и turn diagnostics; различать retrieved/delivered; честные `0/нет данных`; без фиктивных процентов и без новых probes. Playwright/Browser Use + Visual Preservation Map обязательны.

### Срез C (после A и B): release-уровень VMQ-R

`R-01..R-04` — только после функциональных строк; R-01 для QRNG уже покрыт QAN-REC-DEPLOY-01, R-02/R-03/R-04 остаются. Не открывать новый эпик; это существующие строки.

### Порядок и параллельность

1. **A** — стартует сейчас, read-only; не конфликтует с QRNG (evidence + read-only copy). Один writer на evidence-каталог.
2. **A + TIME-04** — если нужен product-trace-код, `services/turn_trace.py`/`services/tool_router.py` не пересекаются с QRNG; `web/api/routes.py` — **пересекается**, поэтому вынос в UI-срез B безопаснее. Рекомендуется сначала harness-only.
3. **B** — строго после деплоя 2.58.217 и перепривязки к новому SHA/schema 48.
4. **C** — после A/B; R-02/R-03 требуют deployed-кандидата.

---

## 4. Риски

| Риск | Почему | Мера |
|---|---|---|
| Карта привязана к 2.58.208, прод 2.58.216 | release/review-гейты будут красными по привязке, не по существу | перепривязать evidence к `5046090c7` (или SHA после 2.58.217) до binding; не менять статусы только из-за SHA |
| 2.58.217 меняет schema 47→48 | QRNG v48 additive migration; VMQ evidence снят на schema 47 | после деплоя — копия schema 48; проверить schema-pin в затронутых тестах, не ослаблять assertions |
| V-replay принят за incoming Update | replay §4 прямо это запрещает | V-01/03/04 остаются REVIEW до реального voice/video_note; voice-карта уже держит `VT-AMEND-INCOMING-UPDATE` |
| MEM-02 relations 0/0 | `E_relations_years`/MEM-02 не получают связевого материала; метрика fabricated_relations вакуумна | Reviewer должен принять explicit zero/`not_applicable` или открыть отдельный corrective; не выдавать 0/0 за успех |
| MEM-04 parity под `auto` | Architect-решение: под `auto` паритет не заявляется; L1 `memory_scope` неизвестен | не патчить retrieval словарями; сначала реальный L1; если `auto` — L1/prompt finding |
| TIME-04 «второй trace» | Соблазн создать новый store/таблицу | только расширение существующих `turn_trace`/`mca07_retrieval`/harness; без новой таблицы/пайплайна |
| TIME-09 фиктивные проценты | UI-аналитика без знаменателя/событий | использовать реальные `years`/`excluded`; `0/нет данных` с причиной; aggregate ≠ per-run |
| QRNG-пересечение | `web/app.js`, `index.html`, `routes.py`, `module_registry.py`, `status_service.py`, `database.py`, `config_cache.py`, `param_catalog.py`, `mca_random_source.py` | UI/смежные правки — только после 2.58.217; `services/mca_retrieval_context.py` сериализовать с другими VMQ-писателями |
| Новые квоты инструкций LLM | проект запрещает самостоятельные квоты | TIME-04/TIME-09 не трогают промпты/бюджеты инструкций |

---

## 5. План проверки/измерения

### Evidence-only (A)
- Одна read-only копия прод-БД (`.backup`), schema 47 (до 2.58.217) или 48 (после), чат `-1002661910336`, 2 067 222 сообщения / 2 075 621 в копии 15.11 — фиксировать точный `sha256` копии.
- Существующий harness `evidence/vmq-mem/harness-2026-11-15/`; новые JSON рядом с `run-retrieval-trace.json`, `formulation-class-matrix.json`, `metrics-comparison.json`.
- V-02: `resolve_voice_bundle` на 2–3 сохранённых соседних объектах, reply на один из них; проверить порядок/авторов/`texts_in_block`.
- O-04: SQL-поиск эпизода с `current_revision>1` в source-refs; если нет — контролируемая правка на копии через существующий путь; снять `episode_source_fingerprint`, overview/version effect.
- TIME-07: те же 17 вопросов/5 классов, до/после; coverage/relevance/refs/контрпример.
- TIME-08: Reviewer — свои вопросы, свои трейсы, свой подсчёт; не использовать Builder-артефакты как доказательство.
- NEXT-03/04: broader real-archive case / positive lexical case; если положительного случая нет — зафиксировать это как `not_applicable` с SQL-сканом, не как pass.

### TIME-04 (если harness)
- Снять `_period_trace` целиком, `dig`/`lore` годы, per-block stage table, Writer payload; проверить, что каждый класс имеет однозначную ступень потери года.
- Мутация: убрать один источник/ступень → артефакт перестаёт объяснять потерю; это доказывает дискриминативность.

### TIME-09 (B)
- Playwright + Browser Use на 1280/390/320; page errors 0; network calls соответствуют существующим endpoint; никаких provider-probes/платных job.
- Сверить цифры UI с `mca07_retrieval`/`direct_turn_selection` и SQL; `0` показывается с причиной; aggregate и per-run различаются.
- Visual Preservation Map для существующих блоков «Статус»/«Аналитика»; не превращать в generic dashboard; не рисовать donut без реального знаменателя.

---

## 6. Какие строки PM может привязать без кода

### Немедленно (evidence уже существует; нужен Reviewer/PM close-out)
- `V-01`, `V-03`, `V-04` — частично: `replay-2026-11-18.md` §3 + `deploy-2.58.216.md` §6/§9; **статус не поднимать**, зафиксировать остаток incoming Update.
- `O-04` — `release-2.58.204/postdeploy-e2e.json` + `wait_satisfaction_2026_11_15`; **оставить READY_FOR_LIVE**, зафиксировать `correction_effect=NOT OBSERVED`.
- `VMQ-MEM-01` — уже REVIEW; добавить 2.58.216 route-unchanged note.
- `VMQ-MEM-02` — `run-retrieval-trace.json` + `measurement-2026-11-15.md` §3/§7; цель REVIEW, с оговоркой relations 0.
- `VMQ-MEM-03` — `metrics-comparison.json` + определения; цель REVIEW, с оговоркой fabricated 0/0.

### После малого evidence-инкремента (без продукт-кода)
- `VMQ-MEM-05` — после `creative-not-proof-guard.md`.
- `VMQ-MEM-06` — после Architect-аддендума на 2.58.216.
- `VMQ-MEM-08` — после `reuse-inventory.md`.
- `VMQ-TIME-05` — после branch-table/контроля.
- `VMQ-TIME-07` — после `time-scope-remeasurement.md`.
- `VMQ-TIME-08` — после `reviewer-real-archive-verification.md`.
- `VMQ-NEXT-03` — после broader real-archive case.
- `VMQ-NEXT-04` — после positive lexical case/Reviewer decision.
- `V-02` — после 2–3-медийного bundle.

### Только после live-события (не PM-биндинг, agent-owned)
- `VMQ-MEM-04`, `VMQ-TIME-01/02/03` — реальный L1 `memory_scope`/`response_act`.
- `V-01/V-03/V-04` — реальный incoming voice/video_note.
- `VMQ-NEXT-01` — реальный ход с непустой векторной ногой и operative-паритет.

### Только после кода
- `VMQ-TIME-04` — если harness не принят; product-trace.
- `VMQ-TIME-09` — UI.
- `Q-*`, `QM-*`, `S-*`, `U-*`, `R-*`, `I-*` — после 2.58.217/QRNG binding; не дублировать QAN-REC.

---

## 7. Итоговая рекомендация

**Следующий dependency-ready VMQ-срез — evidence close-out `VMQ-MEM/TIME` (A), а не новый feature-код.** Он:
- не требует деплоя и не конфликтует с QRNG 2.58.217;
- использует уже существующие артефакты и read-only harness;
- может закрыть/перевести в REVIEW MEM-02/03/05/06/08, TIME-05/08, NEXT-03/04 и дать материал для MEM-04/TIME-01/02/03; TIME-07 остаётся READY_FOR_LIVE до матрицы (при pass → VERIFIED, при fail — finding);
- честно оставляет live-only строки (V, MEM-04, TIME-01/02/03, NEXT-01) агентскому фоновому наблюдению;
- не создаёт новый эпик, очередь, агент или второй trace/retrieval.

**Единственный реальный код-срез после этого — TIME-09 UI (B), после деплоя 2.58.217**, с обязательным Visual Preservation Map и Playwright/Browser Use. TIME-04 предпочтительно закрыть harness-трассой; product-trace добавлять только по требованию Reviewer и вместе с UI-срезом, чтобы не пересекаться с QRNG `web/api/routes.py`.

Артефакт: `plans/features/vmq-onto-01/evidence/next-slice-brief-2026-11-18.md`.
