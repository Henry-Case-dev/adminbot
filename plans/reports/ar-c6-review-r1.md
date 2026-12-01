# AR-C6 (OBSERVABILITY + E2E CLOSURE) — независимое ревью R1

Кандидат: `5164159fd7e150b77b03a4bc079181d80e7ee33e` (tree `d2146d3ac646329ddcdc44eb7a1495f894cbd9a6`)
Evidence head: `f54c2a341` (только `plans/features/epic-living-personality/evidence/action-runtime-composition-c6.md`)
База: `24d7c2439` (2.58.290). Ветка `feat/ar-c6-observability`.
Изменено 11 файлов, +2390/−30: `services/action_runtime.py`, `services/agentic_events.py`,
`services/execution_graph_source.py`, `services/image_generation.py`, `services/tool_loop.py`,
`services/tool_router.py`, `web/api/analytics.py`, `web/app.js`, `tests/test_action_runtime_e2e.py` (new),
`tests/test_agentic_events_round1026.py`, evidence.

Вердикт: **NEEDS_FIXES** — 1 блокирующая находка (AR-C6 acceptance #1, «chosen models/providers»
не отображаются в inspector'е). Остальное (аддитивность, R17, bounded-наблюдаемость, E2E,
pre-existing failures, scope) — подтверждено независимо.

---

## 1. Что проверено независимо (не по словам Builder)

| Проверка | Результат |
|---|---|
| `pytest tests/test_action_runtime_e2e.py` | **13 passed** (совпадает с evidence) |
| action-runtime + graph batch (6 `test_action_runtime_*` + agentic_events + summary_execution_graph) | **258 passed** |
| media/image batch (21 файл, включая `test_action_runtime_media`, image_*/media_*/cfg02*/byok) | **570 passed** |
| tool/web/ledger batch (tool_loop, tool_router, tool_schemas, tool_calling, tool_chains, tool_coordinator, mca11, ur234, ur/**output_history, analytics api, pipeline_analytics, js_unit, m4b_b2) | **424 passed, 13 failed** — все 13 `test_webapp_js_unit.py` |
| 13 `test_webapp_js_unit` failures на **истинной базе `24d7c2439`** | те же 13 (37 passed) — pre-existing, набор имён идентичен |
| 5 `test_direct_fallback_recompose_asap32` failures | воспроизведены на кандидате, на `24d7c2439` и на `97fbd9c76` — pre-existing (локальный test-double `fb_retry(..., sent=...)`) |
| `compileall services web tests` / `tests.routes_contract --check` / `node --check web/app.js` / `git diff --check` | OK / CHECK OK / OK / OK |
| Канон инструментов | 19 и на базе, и на кандидате (`tool_schemas.py` не менялся) |
| Enum событий | 40 (35+5), единственный пин `test_agentic_events_round1026` обновлён |

Собственные пробы (вне репозитория):

1. **R17/секреты.** Реальный `chat_with_tools`, 12-шаговый план, в `arguments.url` положен
   `https://example.org/x?token=SUPERSECRETVALUE`, в user-сообщении `TOPSECRET-PROMPT-42`,
   затем `build_graph` + `json.dumps`. Секреты в графе **отсутствуют** (0 вхождений);
   в события попадают только `tool/step/refs/out_chars/arg/from_step/output/type/ref_kind/ref_id`.
2. **Аддитивность (эмуляторы полностью выключены).** Прогон `chat_with_tools` (план 3 шага с
   bind + required) с реальными emissions и с `agentic_events.emit_agentic_event = no-op` +
   `tool_loop.emit_agentic_event = no-op`: идентичны `final text`, `router.calls`,
   `tool_results`, `plan_limitations`. Отдельно image-путь (`edit_image` → real router/SQLite):
   идентичны payload, число provider-вызовов (1) и сообщений (1); durable receipt отличается
   только `created_at`/`sent_at` (wall-clock) — намеренное изменение только
   `parent_message_ref="tg:<source>"`.
3. **Bounded-списки не режут исполнение.** План 40 шагов: исполнены **40/40** вызовов;
   журнал событий 64 (последние 32 пары `TOOL_CALL_*`), `bound_inputs` 32, action-слой 16.
   Ни один лимит не влияет на dispatch/handler.
4. **RED-проверка оракулов (mutation, отдельный scratch-чекаут того же коммита).**
   Отключение `ACTION_PRODUCED` → падает `test_comp08`; `ACTION_POLICY` → падает policy-deny тест;
   `ACTION_BOUND` → падают COMP-06/COMP-07; `ACTION_BIND_SKIPPED` → падают required/missing тесты;
   **отключение `ACTION_DELIVERED` не роняет ни один тест** (см. O1).

## 2. Acceptance #1 — построчно

| Требование | Факт |
|---|---|
| goal | `graph.goal` из реального `L1_PLAN` (+ planned-триггер); UI-узел «Цель» рендерится |
| plan/revisions | существующий planned-слой (MCA-23) не изменён, рендерится как раньше |
| actions | `graph.actions` из `TOOL_CALL_*`/`ACTION_*`/`turn_trace`/durable artifacts; UI-узлы «Действие» рендерятся |
| resolved inputs/provenance | `bound_inputs` (`arg:from_step.output:type[:ref_kind:ref_id]`) из реального bind в `tool_loop`; UI: «Входы: …» |
| outcome | `status` (ok/empty/failed/denied/skipped/unknown) + `delivery_status` |
| delivery receipt | `receipt_message_id` (tg id) из durable `mca_bot_outputs`, `content_ref="artifact:<id>"`, `parent_message_ref="tg:<source>"` |
| policy decisions + reasons | `ACTION_POLICY` на каждый dispatch (allow/deny, auth_class, policy, origin, reason); UI: «Отказано policy: …» |
| **chosen models/providers** | **НЕ отображается** — см. F1 |
| никаких raw secrets / private bytes / full prompt history | подтверждено пробой; `content_text` ledger'а не выбирается; байтов в read-model нет |
| нет нового публичного технического сообщения | новых send нет; parity-проба: 1 сообщение |

UI проверен детерминированно: реальные computed-функции `web/app.js` (`responsePlan*`) исполнены
в node на реальном `build_graph`-ответе; узлы/тексты причин/axes корректны. `web/index.html` не менялся,
используется существующий `pipe-timeline/pipe-node` (нового CSS/layout нет).

## 3. Блокирующая находка

**F1 (blocking, acceptance #1).** Выбранные модели/провайдеры не видны в inspector'е.
- Ожидалось (план §AR-C6): inspector показывает «chosen models/providers».
- Фактически: read-model отдаёт `models` и `goal.model/goal.provider` (`goal` — из `L1_PLAN`),
  но в UI:
  * `responseGoalNode` строит `axes` из списка без `model`/`provider`, поэтому `goal.model="l1-mini"`,
    `goal.provider="prov-a"` **отбрасываются** (проверено исполнением реального computed);
  * `models` используется только как `modelFor(a.tool)` — точное совпадение `tool` с `tool_name`
    строки usage; у round-0 строк (`tool_loop.py:2530`: `tool_name=""`) совпадения нет, поэтому
    для обычного прогона блок `models` не рендерится нигде (в шаблоне обращения к нему нет);
  * `provider` в `models` всегда `null`: `web/api/analytics.py::_step_row` не проецирует provider
    (в `llm_usage_events` его нет), а `ACTION_PRODUCED` provider не заполняет.
- Влияние: acceptance #1 выполнена частично; «chosen models/providers» нельзя увидеть в
  inspector'е даже когда данные реально есть (L1 provider). Демонстрация: реальный `L1_PLAN`
  (`model=l1-mini, provider=prov-a`) + реальная PG-строка (`model=gpt-4o-mini`) → в
  отрендеренных узлах нет ни `l1-mini`, ни `prov-a`, ни `gpt-4o-mini`.
- Минимальное исправление: добавить `model`/`provider` в `axes` goal-узла (данные уже в графе)
  и вывести `models` (строкой/узлом), честно показывая `—` там, где provider неизвестен.
  Требовать нового источника/DDL для provider PG-строк не нужно.

## 4. Неблокирующие наблюдения (в бэклог, не вето)

- **O1.** `ACTION_DELIVERED` (эмиттер `image_generation.deliver_artifact`) не имеет теста,
  который падает при его отключении: доставку в COMP-08 подтверждает durable receipt, а не событие.
  Консьюмер покрыт ручной эмиссией. Оракул для самого шва отсутствует.
- **O2.** Границы наблюдаемости (исполнение не затронуто): action-слой ≤16 шагов
  (`ACTION_MAX_STEPS`), bind/policy ≤32, журнал 64 события. Проба: план 40 шагов — 40/40
  исполнены, но в inspector'е только последние 16 действий; при ~33 шагах `L1_PLAN` вытесняется
  из журнала и `goal` пропадает (`goal_present=False`). В evidence описан только 32-лимит,
  лимит 16 и потеря goal не задокументированы.
- **O3.** Evidence указывает baseline `97fbd9c76`, который **не является предком** базы
  `24d7c2439` (разные линии, `git merge-base --is-ancestor` = false). Вывод «pre-existing» верен,
  но проверять надо на `24d7c2439`: там те же 5 fallback- и те же 13 js_unit-падений.
- **O4.** Census: `tool_router.py:8079 _generate_image` фактически `:8099` (дрейф строк);
  `record_action_step`/`get_action_steps`/`get_bound_inputs`/`get_policy_decisions` в
  production-коде никем не вызываются (тестовый API поверх in-memory снапшота).
- **O5.** Точные числа 393/154/387 из evidence не воспроизводимы буквально: состав батчей
  не зафиксирован. Мои прогоны дают 258/570/424+13(pre-existing) на сопоставимых наборах,
  все падения — pre-existing.
- **O6.** `responsePlan` теперь может вернуть синтетический объект при наличии только `goal`
  или `delivery`; при `delivery` без actions/goal карточка рендерит пустой timeline
  (нет узлов). Редкий legacy-случай, не дефект исполнения.

## 5. Scope / инварианты

- Изменены только перечисленные 8 модулей + тесты + evidence; `index.html`, `tool_schemas.py`,
  `config/*`, `prompts/*`, зависимости, миграции — не тронуты.
- ΔDDL = 0: `parent_message_ref` — существующая колонка `mca_bot_outputs` (с round1029);
  новых таблиц/колонок/индексов нет (`CREATE TABLE` в diff только в assert теста).
- Один executor (`ToolRouter.dispatch`), один tool-loop, второй реестр/очередь не созданы.
- Новых искусственных лимитов инструкций/промптов нет; лимиты 16/32/64 — только наблюдаемость.
- Ошибка внутри эмиттера не рвёт ход: `agentic_events.emit_agentic_event` — fail-open
  (try/except внутри), `publish_outputs`/`deliver_artifact` оборачивают эмиссию отдельно;
  решение policy/deny в `dispatch` не изменено (проверено чтением и parity-пробой).

## 6. Что остаётся на deploy-stage (не выполнено локально)

1. **Inspector на реальных данных**: после выката открыть «Ответ (Pipeline)» на реальном
   direct-прогоне и убедиться, что видны goal → actions → «Входы: …» → policy/deny →
   tg-receipt, а (после F1) — модели/провайдеры; проверить, что durable receipt-слой
   (`mca_bot_outputs`/`mca_media_assets` через `lore_runtime.get_lore_db()`) реально заполняется
   в проде (в тестах БД отдельная; связка bot.py -> `set_lore_components(db=db)` прочитана,
   но на живом прогоне не проверялась).
2. **Браузерная/визуальная инспекция** (Playwright/Browser Use на реальном стенде) не выполнялась:
   локально нет поднятого web-стенда с реальными прогонами. Детерминированно исполнены реальные
   computed-функции из `app.js` на реальном ответе графа; layout не менялся (`index.html` не тронут).
   Это честный пробел, а не заявленный успех.
3. **Live Telegram E2E в «Тестовой»** остаётся заблокированным (MTProto/Web-сессия недоступны);
   fixture-level E2E не выдаётся за live. Остаток: один reply-photo `edit_image` в «Тестовой»
   с проверкой одного сообщения, reply-target и receipt.

---

# R2 — фокусная перепроверка корректива (F1 + O1/O2/O4/O6)

Кандидат: `3d02018a0bfda05f130c25c9ae9aa8cac74bfb56` (tree `3465a39a5d11f36df595a159a745e90975cf1b5f`),
fix-коммит `3d02018a0` (5 файлов, +329/−20; всего `24d7c2439..3d02018a0`: 12 файлов, +2841/−31),
evidence head `e2cb574d`. База `24d7c2439`, ветка `feat/ar-c6-observability`.

Вердикт: **APPROVED_FOR_RELEASE_PREPARATION** — F1 закрыта, O1/O2/O4/O6 закрыты,
регрессий нет. Ниже — что именно проверено и чем.

## R2.1 Независимое исполнение реального UI (F1)

Харнесс: собственный (не тестовый) извлекатель `name: function (...) {…}` по балансу скобок
из **фактического** `web/app.js` кандидата + `Object.defineProperty`-getter'ы в node.
Вход — **реальный** `build_graph` от реального прогона (`chat_with_tools` + L1_PLAN + строка
`web/api/analytics._step_row` ровно в том виде, в каком её отдаёт SQL, т.е. `tool_name=""`,
`provider=None`). Никаких моков computed-слоя.

Фактически отрендерено:

- goal: `expected = "факт: инструменты · объём: compact · акт: answer · модель: l1-mini · провайдер: prov-a"`;
  `axes` содержат `model: "l1-mini"`, `provider: "prov-a"` — **F1 по goal закрыт**.
- «Модели»: отдельный узел `expected = "l2: gpt-4o-mini / —"`, `axes = {model:l2, provider:l2}`;
  рендерится для round-0 строки с `tool_name=""` (не зависит от совпадения tool), отсутствующий
  provider — честное `—` — **F1 по моделям закрыт**.
- действия по-прежнему рендерятся (`выполнено · 6 симв.`, `Входы: claim:stt.text:text`), сравнение
  `match:2`.

`web/index.html` не менялся (`git diff 24d7c2439..3d02018a0 -- web/index.html` пуст), нового CSS/разметки
нет; новых таблиц/DDL/зависимостей нет. Единственное новое чтение — аддитивная проекция
существующей колонки `llm_usage_events.plan_meta->>'provider'` (read-only).

Честная граница: `provider` в `PLAN_META_FIELDS` (`services/usage_events.py`) не входит, поэтому
durable-строки реально всегда дают `NULL` → в узле «Модели» честное `—`; провайдер хода виден из
`L1_PLAN` (goal). Это ровно тот контракт, который требовался («—», если не записан), а не
выдуманное значение.

## R2.2 O1 — оракул ACTION_DELIVERED

Mutation в отдельном scratch-чекауте того же коммита: эмиссия `_ae.emit_agentic_event(_ae.ACTION_DELIVERED, ...)`
в `image_generation.deliver_artifact` заменена на no-op. Результат: **`test_action_delivered_emission_is_a_real_oracle`
падает**, остальные 15 E2E проходят — оракул реален, а не тавтология. В том же мутированном дереве
`test_comp08_archive_select_edit_deliver_and_receipt` (реальный router → deliver → durable receipt)
проходит: доставка и квитанция от эмиссии не зависят.

## R2.3 O2 — границы только display

Документировано в evidence §6.3 и комментарием рядом с `ACTION_MAX_STEPS` (16 действий / 32 bind /
32 policy / 64 события; `L1_PLAN` может быть вытеснен на ~33+ шагах, `goal` пропадёт).
Мой повторный прогон: план 40 шагов → **исполнено 40/40**, журнал 64, bind 32, actions 16 — исполнение
не затронуто; план 33 шага с реальным `L1_PLAN` → `goal=False` (то самое display-only поведение).

## R2.4 O4 — census/baseline

`tool_router.py:8099 _generate_image` (проверено: строка 8099 — реальное определение);
baseline в evidence исправлен на истинную базу `24d7c2439`, pre-existing наборы подтверждены там же.
`record_action_step`/`get_*` честно описаны как пока не вызываемый runtime-API.

## R2.5 O6 — delivery-only ход

Реальный `build_graph` с trace-only delivery (`tg_message_ids:[777]`) и без goal/действий рендерит
одну строку `Действие · reply · «выполнено · доставлено · tg:777»` (из `_actions_from_trace`), без
пустого timeline; синтетический delivery-only payload рендерит узел «Доставка» (`test_inspector_delivery_only_shows_delivery_row`).
Пустого timeline нет ни в одном из вариантов.

## R2.6 Регрессии и проверки (фактические прогоны)

| Проверка | Результат |
|---|---|
| `pytest tests/test_action_runtime_e2e.py` | **16 passed** |
| action-runtime + graph (6 файлов + agentic_events + summary_execution_graph) | **261 passed** (было 258; +3 = новые тесты) |
| тот же батч + mca11 + tool_chains + tool_coordinator | **396 passed** — число из evidence воспроизведено |
| media/image (21 файл) | **570 passed** |
| tool/web/ledger (17 файлов, включая `test_webapp_js_unit`) | **424 passed, 13 failed** — тот же набор 13 js_unit, что на `24d7c2439` (сравнение имён: отличий нет) |
| `test_direct_fallback_recompose_asap32` | **5 failed / 3 passed** — те же 5 имён, что на базе |
| `compileall` / `routes_contract --check` / `node --check web/app.js` / `git diff --check` | OK / CHECK OK / OK / OK |
| Канон инструментов | 19 (не менялся) |

## R2.7 Scope / R17

- Изменения читающие/аддитивные: SELECT-проекция + один ключ `_step_row`, комментарии в
  `execution_graph_source`, UI-узлы, тесты, evidence. Ни одного изменения в executor/router/handler.
- `index.html`, prompts/persona, settings/keys, зависимости, миграции — не тронуты; ΔDDL = 0.
- R17: `_models_block` пропускает `model/provider` через `_action_code` (ident-форма, ≤96/64).
  Проба с секретом в usage-строке: кириллический текст («СЕКРЕТНЫЙ ПРОМПТ пользователя») в
  `models` и `actions` **не попадает** (пусто). Побайтовый payload (`\x89PNG…`) также не проходит.

## R2.8 Неблокирующие наблюдения R2

- **N1.** `plan_meta->>'provider'` сейчас всегда `NULL` (поле не входит в `PLAN_META_FIELDS`);
  проекция «на будущее». Поведение соответствует требованию («—»), но включение provider в
  durable-оси — отдельное решение источника, не часть AR-C6.
- **N2.** `_opt_str` (в отличие от `_action_code`) не проверяет ident-форму, только длину; на
  выходе в граф значение всё равно фильтруется `_action_code`, поэтому R17 держится.
- **N3.** `nodes[].model` (существующее поле графа, не AR-C6) отдаёт значение из PG как есть —
  предсуществующее поведение, этим кандидатом не изменено.
- **N4.** Состав батча «13 файлов → 396» по-прежнему не перечислен; само число 396 воспроизводится
  (11-файловый набор), регрессии нет.
- **N5.** `responseDeliveryNode` используется только когда нет ни goal/плана/действий; при наличии
  trace-доставки строка доставки и так приходит из action-слоя — потери квитанции нет.

## R2.9 Остаток на deploy-stage (как в R1)

1. Inspector на реальных данных: goal → «Модели» → actions → «Входы» → policy/deny → tg-receipt
   на реальном direct-прогоне; проверить, что durable receipt/artifact-слой (`mca_bot_outputs`/
   `mca_media_assets` через `lore_runtime.get_lore_db()`) заполняется в проде.
2. Браузерная/визуальная проверка (Playwright + Browser Use) на стенде с реальными прогонами —
   локально не выполнялась; детерминированно исполнены реальные computed на реальном графе.
3. Live Telegram E2E в «Тестовой» остаётся заблокированным (MTProto/Web-сессия).
