# AR-C2 (PLAN-BINDING) — независимое ревью r1

**Кандидат:** `5c472715b94330fa5038cda9cbc12583e56879a4` (tree `ee47941a7d33dc0bf8a1ac7f163fdd23cef92e34`)
**База:** `728bba786c06cd22ba1d2f53e1be87f769e9b688` (AR-C1, review `3c4cd9644`)
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/ar-c2-plan-binding-161f2a326a9d-fcdc85bd`, ветка `feat/ar-c2-plan-binding`, дерево чистое.
**Входные документы:** `plans/features/epic-living-personality/action-runtime-composition-plan.md` §2.1/§2.3, §3 AR-C2, §5 COMP-09/10/11, §6; `plans/owner_inputs/2026-11-30-action-runtime-composition.md`; AR-C1 review.
**Роль:** независимый read-only Reviewer. Деплой/push/SSH/product-правки не выполнялись.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION**

Блокирующих дефектов не найдено. `bind` нормализуется и применяется только в плановом исполнителе, рёбра данных участвуют в топологии, `required`-провал снимает только транзитивных зависимых, ошибочные зависимости не диспетчатся и получают явную причину, пустая строка не подставляется. `tool_plan=None` и ordering-only планы сохраняют прежнее поведение. Замечания ниже — неблокирующие, с адресатом в AR-C3/C6.

## 1. Композиция (независимо)

`git diff --name-only 728bba786..5c472715b` — ровно 3 пути:

- `services/action_runtime.py` (+29/-3) — только `resolve_output` (`:284-322`): параметр `allow_text=False` по умолчанию сохраняет контракт AR-C1 (`text` без разрешения → `type_mismatch`), добавлено различение `missing_output` (выходов нет) vs `type_mismatch` (выходы есть, запрошенного вида нет).
- `services/tool_loop.py` (+259/-2) — только плановый регион: `_normalize_plan_bind` (`:1440-1460`), `normalize_tool_plan` (`:1502-1506`), константы `:1517-1520`, `_step_input_deps` (`:1523-1545`), `_topo_order` (`:1548-1566`), `_set_arg`/`_split_arg_path` (`:1571-1590`), `_resolve_step_bind` (`:1650-1690`), плановый цикл `:2170-2431`.
- `tests/test_action_runtime_plan.py` (+432, новый).

Не изменены: `tool_router.py`, `tool_result.py`, `tool_schemas.py`, `image_generation.py`, `direct_chat_service.py`, `direct_execution.py`, `response_extent.py`, prompts, `web/`, `capability_registry.py`. `git diff --check` — exit 0. `python -m compileall` по 3 файлам — exit 0.

`bind` читается только в `tool_loop.py` (`:1506`, `:1524`); в `direct_execution.py`/`response_extent.py` упоминаний нет → второй исполнитель не появился, direct_execution поведение не меняет (свой путь `direct_execution.py:948` — прежняя limitation-only семантика).

## 2. Контракт

| Требование | Результат | Evidence |
|---|---|---|
| `bind {arg_path:{from_step,output,type}}` нормализуется, невалидная запись сохраняется с пустыми полями | OK | `tool_loop.py:1440-1460`; тест `test_normalize_keeps_bind_specs_and_never_drops_step` |
| bind-рёбра входят в топологию | OK | `_step_input_deps` `:1523-1545`, `_topo_order` `:1548-1566`; probe P9/тест `test_topo_order_uses_bind_edges` |
| неизвестный dep / self / неизвестный output / несовпадение `type` / deny-list → `invalid_dependency`/`type_mismatch`/`cycle`, шаг не диспетчится | OK | `_resolve_step_bind:1650-1690`; probe P2/P6; тесты `test_unknown_dependency_is_not_dispatched`, `test_wrong_type_is_not_dispatched`, `test_bind_cycle_is_not_dispatched` |
| `required`-провал блокирует только транзитивных зависимых | OK | `_block_downstream:2193-2204`, вызовы `:2248, :2294, :2366, :2398`; probe P1 |
| независимые ветки исполняются | OK | probe P1 (`solo` исполнен), тест `test_required_failure_stops_only_its_subgraph` |
| пустая строка никогда не подставляется в аргумент | OK | `action_runtime.py:299-307` + `_resolve_step_bind:1676-1680`; тест `test_missing_and_empty_output_never_become_empty_argument` |
| план не мутируется | OK | `_resolve_step_bind` копирует `arguments` (`:1654`); probe P5 (`plan5 == snapshot`), тест `:333-334` |
| цикл больше не «тихо дропается» | OK | `:2176-2184` (limitation `cycle`), probe P2 (0 dispatch) |
| unknown tool по-прежнему отбрасывается | OK | `normalize_tool_plan` не менялся в этой части; тест `test_unknown_tool_still_discarded` |
| 25-шаговый план исполняется целиком | OK | тест `test_twenty_five_step_plan_executes_fully` (25 calls, 1 LLM-вызов) |
| ordering-only планы неизменны | OK | `test_ordering_only_plan_keeps_today_behavior`; probe P9 (`["a","b"]`) |

## 3. Типизированный поток выходов

- `ctx.current_plan_step` ставится непосредственно перед `dispatch` (`:2304-2308`) и снимается после планового блока (`:2427-2431`). Probe P4: после плана `None`; при `tool_plan=None` атрибут вообще не создаётся.
- `take_outputs` — одноразовый, per-ctx (`action_runtime.py:354-361`), `publish_outputs` не перемаркирует чужой `step_id` (`:329-351`).
- Дубликат шага наследует выходы первого исполнения (`:2382-2383`); fingerprint включает имя инструмента (`_args_fingerprint`), поэтому кросс-инструментального переноса нет. Probe P7: зависимый получил `"from-p1"`.
- Медиа связывается непрозрачным токеном (`encode_ref_token`), текст — строкой; scope проверяется (`resolve_output` → `validate_ref`). Probe P3: `MediaRef` с чужим `chat_scope` → `ref_out_of_scope`, зависимый не диспетчится.
- Изоляция чатов/ходов: слот живёт на `ctx` (per-turn); probe P10 — два одновременных хода не перепутали выходы (`A-p`/`B-p`), оба `ctx` сброшены.

## 4. Паритет

- `tool_plan=None`: плановый блок не входит (`:2164`), `test_none_plan_fast_path_byte_parity` + direct-chat smoke `test_direct_chat_plain_turn_passes_tool_plan_none`; payload обычного хода = `"вопрос"`, один `generate_chat`.
- Новый LLM-вызов не появился: во всех плановых тестах `len(llm.chat_kwargs) == 1`.
- Новых квот/cap нет: в diff нет счётчиков/лимитов (совпадения `LIMIT` — только слово «limitation»).
- `REASON_REQUIRED_DEPENDENCY` (`:1518-1520`) намеренно вне `action_runtime.REASON_CODES`; это текст limitation/`tool_trace.reason`, не envelope `reason_code`; потребителей, валидирующих его по закрытому набору, нет.

## 5. Независимые проверки (probe, реальный `chat_with_tools` + стаб-router)

| # | Проверка | Результат |
|---|---|---|
| P1 | required-провал + bind-цепочка 3 уровня + независимая ветка | calls `[root, solo]`; limitations `required_dependency: root` → `: mid` (транзитивно) |
| P2 | цикл из двух bind-рёбер + шаг, зависящий от участника цикла | 0 dispatch, причина `cycle` |
| P3 | `MediaRef` чужого `chat_scope` | `ref_out_of_scope`, зависимый не вызван |
| P4 | `current_plan_step` после плана / при `None` | `None` / атрибут отсутствует |
| P5 | мутация плана | план байт-идентичен, аргумент подставлен в копию |
| P6 | bind на `target.chat_id` | шаг не диспетчится (deny-list реально применяется в продукте) |
| P7 | дубликат шага как производитель | выходы унаследованы, лишнего dispatch нет |
| P8 | `_set_arg({}, "reference_images[0]", tok)` | `{"reference_images": {"0": tok}}` — см. F-1 |
| P9 | ordering-only план | порядок `[a,b]`, у каждого шага `bind: {}` |
| P10 | два параллельных хода | выходы не перепутаны, оба ctx сброшены |

## 6. Тесты (venv проекта, `PYTHONPATH=.`)

- `tests/test_action_runtime_plan.py` → **13 passed**
- `tests/test_mca23_phase2.py` → **44 passed** (`git diff` по файлу = 0 строк: изменения не понадобились, старые limitation-строки не тронуты)
- набор `plan + action_runtime_contract + mca23_phase2 + mca11_tool_result + tool_schemas + smart_exec_evidence + smart_exec_ab_round1114` → **223 passed**
- `tests/test_direct_chat.py` → **161 passed**
- набор `tool_loop + smoke_round1016_tool_loop + mca23_planned_vs_actual + mca23_response_plan + mca23_guides_content + smart_exec_learning_incidents + smart_exec_memory_scope + smart_exec_selfdiag` → **133 passed**
- Итого независимо прогнано **574 passed, 0 failed**. В новом файле нет `skip`/`xfail`; удалённых строк в `tests/` — 0.
- **RED воспроизведён:** во временном detached-worktree кандидата возвращены базовые версии только `services/action_runtime.py` и `services/tool_loop.py` → `11 failed, 2 passed` (совпадает с заявленным 11F/2P); временный worktree удалён, кандидат не изменялся.

## 7. Неблокирующие находки

**F-1. Списковые bind-пути дают dict, а не list.**
Expected: `arg_path` с индексом заполняет список (owner-пример `current_task.md:16578` — `input.reference_images = [output(load_photo).media]`). Actual: `_set_arg` (`tool_loop.py:1577-1590`) создаёт вложенный dict: probe P8 → `{"reference_images": {"0": tok}}`. Impact: сегодня потребителя нет (единичное значение — задокументированный контракт), но AR-C3 (`edit_image.references: [MessageRef]`) не должен опираться на синтаксис `path[0]` без list-aware сеттера или явного отказа с причиной.

**F-2. Сброс `ctx.current_plan_step` не в `finally`** (`tool_loop.py:2427-2431`). Исключение вне блока `dispatch` (например, в рендере плана) оставит атрибут на переиспользуемом `ctx`. Продуктовых читателей атрибута нет (grep: только тест-стабы), поэтому риск нулевой; отметить для C6.

**F-3. Изменение формы вывода при полном провале плана.** `if plan_parts or plan_limitations:` (`:2416`) теперь добавляет блок ограничений и тогда, когда ни один шаг не дал результата (раньше блок не добавлялся вовсе). Это осознанная честность («нет тихого drop»), существующие наборы зелёные; зафиксировать в release notes как намеренную дельту.

**F-4. `required`-блокировка — реальная семантика-дельта.** Действующие планировщики её не задевают: `response_extent.py:804,816` эмитит только `optional`, `direct_execution.py:948` сохраняет прежнюю limitation-only ветку, `test_mca23_phase2.py` не изменён. Риск регрессии оценён как отсутствующий, но это контрактное изменение, а не «тихая» правка.

**F-5. `required_dependency` вне `REASON_CODES`** (`:1518-1520`) — допустимо (текст limitation + `tool_trace.reason`), но C6 не должен трактовать его как канонический envelope-код.

## 8. Честные пробелы

- Полный прогон всего репозитория не выполнялся; прогнано 574 профильных теста, падений нет.
- Live Telegram E2E не выполнялся: слайс не добавляет пользовательского пути, реальные производители `TypedOutputs` появляются в C3/C6; проверка шла на стаб-router'е и реальном `chat_with_tools`.
- UI не менялся → Playwright/Browser Use неприменимы.
- Списковые/unicode bind-пути не фаззились (см. F-1); inspector-события bind-skip — вне AR-C2 (C6).
- Релиз 2.58.286 собирается отдельно; ревью покрывает только кандидат `5c472715b`.

## 9. Заключение

Кандидат `5c472715b94330fa5038cda9cbc12583e56879a4` готов к сборке релиза: PLAN-BINDING реализован в существующем исполнителе без второго executor'а, без новых LLM-вызовов, квот и изменений чужих файлов; ошибочные зависимости и циклы дают явные причины и не диспетчатся, `required` снимает только свой подграф, `tool_plan=None` и ordering-only планы сохраняют прежнее поведение. F-1..F-5 передаются как неблокирующие замечания (адресаты — AR-C3, AR-C6).
