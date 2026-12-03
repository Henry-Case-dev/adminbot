# PROD-AGENTIC-DELIVERY-01 — fix P1/P2/P3 from the 2.58.302 live acceptance

**Дата:** 2026-12-03
**База:** production line `release-2-58-302`, commit `a1d2f2bf7`
(`a1d2f2bf7` не является предком `master`; работа велась только в отдельном
worktree от этой точки, master не трогался).
**Ветка кандидата:** `fix/prod-agentic-delivery-2026-12-03`
**Источник дефектов:**
`plans/features/epic-living-personality/evidence/telegram-e2e-action-runtime.md`
(commit `59585081d`, P1–P3).
**Live-переприёмка:** НЕ выполнялась в этой задаче (отдельный шаг). В «Тестовую»
ничего не отправлялось.

## 1. Корневая причина, тест-до-фикса, исправление

### P1 — «каждый факт отдельным сообщением» уходил одним сообщением

**Причина.** Шаг плана `deliver` принимал только одну строку; шаг `loop` всегда
доставлял финальный текст одним сообщением. В плане не было структурного
способа выразить «N отдельных сообщений», поэтому модель склеивала факты.

**Тест до фикса (RED).**
`tests/test_prod_agentic_delivery_258302.py::test_deliver_text_list_sends_each_item_as_separate_message`
и `::test_compiler_accepts_deliver_text_list` падали: `directive_step_invalid`
(список в `text` отвергался валидатором).

**Исправление (`services/managed_directives.py`, `services/shop_task_plan.py`).**
* `deliver.text` теперь может быть массивом строк/`$ref` (≤ `MAX_DELIVER_MESSAGES`
  = 20): каждая запись доставляется отдельным сообщением, в результат шага
  пишутся реальные `message_ids`. Частичная отправка → `delivery_unknown`
  (settlement не делает автоматический refund уже произведённого эффекта).
* `loop` получил явный флаг `separate: true`: финальный текст делится по пустым
  строкам и доставляется отдельными сообщениями; перед каждой отправкой
  повторно проверяется live-гейт (cancel/stop).
* Промпт планировщика требует выражать «каждый пункт отдельным сообщением»
  структурно (массив `text` или `loop.separate`), а не склеивать.

### P2 — принятый бесплатный заказ «через 1–2 минуты» тихо уходил в «Отменено»

**Причина (двойное совпадение границ).**
1. `compile_plan`/`parse_plan` ставили `expires_at = activation + duration`
   (`duration_seconds` = «2 минуты»), а `trigger.at` тоже был `+120 c` от того
   же момента. Директива истекала ровно в момент, когда должна была сработать:
   `_run_claim_inner` проверяет `ts >= expires_at` до выполнения шагов.
2. Grant, выпущенный на оплаченный срок (`expires_at = activation + duration`),
   истекал в тот же момент; `check_generation` возвращал `grant_expired`, шаг не
   выполнялся, `settle_directive` отменял бесплатный заказ **без уведомления**.

**Тест до фикса (RED).**
`::test_at_plan_default_expiry_does_not_precede_due_time` (expiry == due) и
`::test_accepted_free_at_order_with_duration_delivers_not_cancelled`
(end-to-end: `executor.calls == []`, заказ `CANCELLED`) падали.

**Исправление.**
* `shop_task_plan.parse_plan`: для `at`-плана коллизия границы больше не
  отменяет заказ — `expires_at = at + AT_TRIGGER_GRACE_SECONDS` (300 c).
* `shop_task_effect.TaskEffect.handler`: тот же «пол» применяется и к
  замороженным/старым планам; затем grant продлевается до границы директивы
  через новый `action_grants.extend_grant_expiry` (только `expires_at`,
  fail-closed: revoked/expired/consumed не воскрешаются, scope/capabilities/
  state/generation не меняются).
* `ShopOrderExecuteWorker` получил опциональный `notifier`; терминальный
  `expired`/`failed` без доставки теперь отправляет покупателю видимое
  сообщение («Поручение не выполнено…»), а не закрывает заказ молча.
  Пользовательская отмена (`cancelled`/`stopped`) не дублирует панель.

### P3 — «текущее время» бралось из веб-поиска, пояс `Asia/Yekaterinburg` выведен сам

**Причина.** У плана не было детерминированного источника серверного времени,
поэтому `loop` искал «текущее время» веб-поиском и сам выбирал часовой пояс; при
этом для простого `interval` модель могла протащить `tz` в триггер.

**Тест до фикса (RED).**
`::test_clock_local_ref_delivers_server_time_in_chat_zone` (`directive_ref_invalid`)
и `::test_interval_plan_never_keeps_a_model_chosen_timezone`
(`tz == Asia/Yekaterinburg`) падали.

**Исправление (`services/managed_directives.py`, `services/shop_task_plan.py`).**
* Новые `$ref` источники `clock.local` / `clock.utc`: значение считается только
  из серверного мгновения запуска и пояса чата (`chat_clock.resolve_chat_timezone_sync`),
  никогда из модели/поиска. `DirectiveStepContext.now` несёт это мгновение.
* `parse_plan` для простого `interval` удаляет модельный `tz` (сетка интервала
  и так привязана к серверным часам); для `calendar`/weekday-interval пояс
  по-прежнему принудительно равен поясу чата.
* Промпт планировщика: текущее время/дату не искать веб-поиском, использовать
  `clock.local`/`clock.utc`, пояс — только пояс чата.

## 2. Что осталось в силе

* v59/typed `$ref` грамматика: новые `clock.*` — аддитивные разрешённые
  источники; неизвестное поле отвергается.
* Exactly-once: каждый шаг потребляет grant один раз; при частичной
  multi-message отправке повторный claim помечает шаг `unknown`, повторной
  отправки нет; settlement не делает автоматический refund после внешнего
  эффекта.
* Stop/cancel: **r2 correction** — multi-deliver теперь повторяет durable-gate
  (`assert_live`: state/expiry/emergency-stop/managed-action/grant) перед
  КАЖДОЙ отправкой и останавливает остаток батча при stop/cancel между
  сообщениями; r1-утверждение, что это уже было, было неверным (см. §6).
  `loop.separate` такие проверки делал и сохраняет. Emergency stop/revoke
  работают.
* DDL/схема не менялись; Stars-пути не затронуты.

## 3. Проверки

* Новый файл: `tests/test_prod_agentic_delivery_258302.py` — **18 тестов**
  (r2), все зелёные. RED на родине: 9/9 исходных тестов падали на `a1d2f2bf7`
  (см. independent review §4); для трёх r2-находок RED подтверждён на
  r1-кандидате `58ba2700f` — 8 падений (2 assertion + 5 parametrized split +
  50→50), затем GREEN на r2.
* `tests/test_prod_agentic_delivery_258302.py`,
  `test_action_grants`, `test_shop_agentic_execution`, `test_shop_task_delivery_state`,
  `test_shop_personality_task_effects`, `test_managed_directives`,
  `test_schedule_calendar`, `test_shop_panel`, `test_shop_panel_lifecycle_58`,
  `test_shop_ui_backend`, `test_shop_dynamic_panel`, `test_p0_prompts_core`,
  `test_expression_isolation_followup`, `test_soul1_registry_completeness`
  (кроме одного pre-existing pointer-теста): **339 passed, 1 deselected**.
* Широкий прогон `-k "shop or directive or schedule_calendar or action_grant"`
  (без `test_shop_union_grants`): **785 passed**, 1 pre-existing failure
  (`test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`).
* `python -m compileall` (изменённые файлы) — OK. `git diff --check` — OK.

**Pre-existing на `a1d2f2bf7` (не вызваны правкой, подтверждено отдельным
worktree от базового commit):**
* `test_shop_union_grants.py` — 3 теста (`grant_unavailable`);
* `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
  (`issue_for_order → None`);
* `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
  (устаревший указатель `lore_worker.py:709`).

## 4. Что не доказано / residual risk

* **Live-переприёмка не выполнялась** (отдельный шаг по заданию). Механизмы
  доказаны unit/integration-тестами на реальных durable-стеках (SQLite,
  `DirectiveRunner`, shop worker, `action_grants`), но поведение развёрнутого
  бота и конкретная формулировка модели на живой модели не проверены.
* P1/P3 зависят от соблюдения промпта планировщиком: если модель проигнорирует
  инструкцию использовать `deliver`-массив / `clock.local` / `loop.separate`,
  она всё ещё может склеить сообщения или искать время поиском. Детерминированная
  часть — движок (массив доставляется по одному; `clock.*` не берётся из
  поиска; `interval` не принимает модельный `tz`) — зафиксирована тестами.
* P2: для `at`-заказа с явно заданным пользователем дедлайном раньше самого
  события план расширяет границу (приоритет — не отменять принятый заказ молча).
  Если бот недоступен дольше `AT_TRIGGER_GRACE_SECONDS` (300 c), заказ честно
  закрывается и теперь уведомляет покупателя.
* Уведомление о неудаче бесплатного заказа проверено тестом с фейковым
  notifier; реальная отправка через `bot.send_message` в живом чате не
  выполнялась (по заданию — без сообщений в «Тестовую»).
* Пин набора заводских промптов пересчитан (`e55b2833e4bf`,
  метка `shop-task-plan-04`); два теста-сторожа обновлены осознанно.

## 5. Артефакты

* `services/managed_directives.py` — multi-deliver, `loop.separate`, `clock.*`,
  `ctx.now`, `AT_TRIGGER_GRACE_SECONDS`.
* `services/shop_task_plan.py` — промпт, `at`-граница, strip model `tz` для
  простого interval.
* `services/shop_task_effect.py` — граница `at`, продление grant.
* `services/action_grants.py` — `extend_grant_expiry` (fail-closed).
* `services/shop_execution.py` — notifier для терминального провала.
* `bot.py` — проводка `_shop_task_failure_notifier`.
* `services/prompt_registry.py` — новые pin/метка.
* `tests/test_prod_agentic_delivery_258302.py` — 18 characterization/regression.
* `tests/test_p0_prompts_core.py`, `tests/test_expression_isolation_followup.py` —
  пересчёт pin.

## 6. r2 corrective — независимое ревью (RV-PAD-01/02/03)

**Review:** `plans/reports/review-prod-agentic-delivery-2026-12-03.md`
(кандидат `58ba2700f`, вердикт NEEDS_FIXES). Все три блокирующие находки
исправлены; freeze-report r1 в части per-send gate был неверен — исправлено в §2.

### RV-PAD-01 — multi-deliver не перепроверял live-gate между сообщениями

**Причина.** `deliver` отправлял батч в цикле без повторной durable-проверки;
runner проверял gate один раз до вызова executor. `loop.separate` проверял
перед каждой отправкой, `deliver` — нет.

**RED (на `58ba2700f`).** `test_multi_deliver_rechecks_gate_before_each_message`:
`assert ['one','two','three'] == ['one']` — emergency stop после первого
сообщения не остановил остаток.

**Fix.** `_step_live_gate(ctx, ...)` переиспользует `_GatedLoopRouter.assert_live`
(directive state/generation/revision, expiry, emergency stop, managed-action
gate, grant generation) и вызывается перед КАЖДЫМ `sender` в `deliver`.
Блокировка до первой отправки → чистый отказ; после ≥1 отправки →
`delivery_unknown` + `outcome_unknown: True` с уже отправленными `message_ids`.
Для консистентности и детерминизма gate использует `ctx.now` (серверное
мгновение claimed run), затем `now_fn`.

### RV-PAD-02 — `loop.separate` не был ограничен по числу сообщений

**Причина.** `re.split` по пустым строкам не ограничивал `parts`; 50 абзацев →
50 сообщений при `MAX_DELIVER_MESSAGES=20`.

**RED (на `58ba2700f`).** `test_separate_messages_are_bounded[0/1/20/21/50]` и
`test_loop_separate_fifty_paragraphs_is_bounded`: helper отсутствовал, 50→50.

**Fix.** `_split_separate_messages(text, limit=MAX_DELIVER_MESSAGES)` — единый
splitter; усечение до лимита с WARNING-логом; пустой текст → 0 частей.
`loop.separate` использует его, поэтому батч не может превысить cap.

### RV-PAD-03 — частичная доставка при `stop_on_failure: false` авто-refund'илась

**Причина.** При `stop_on_failure=False` последний шаг `deliver`, вернувший
`ok=False`, завершал occurrence как `completed`, `last_error=''`,
`outcome_unknown=False` → `settle_directive` делал `_fail_order(refund_attention=False)`
и ставил полный refund платного заказа после уже отправленных сообщений.

**RED (на `58ba2700f`).** `test_partial_multi_deliver_is_durable_unknown_no_auto_refund`:
`outcome_unknown(directive)` = False (и `last_error=''`).

**Fix.** Частичный исход помечается `outcome_unknown: True` (deliver и loop).
Engine (`_run_claim_inner`) маппит `outcome_unknown`/`delivery_unknown` в
`STEP_UNKNOWN`; `complete_step` durable-пишет `_outcome_unknown` НЕЗАВИСИМО от
`stop_on_failure`, поэтому `settle_directive` требует `refund_attention` и
никогда не делает автоматический refund частично доставленного платного заказа.
GREEN: заказ `FAILED` + `REFUND_ATTENTION`, refund `attention`.

### RV-PAD-R1 — прочие silent-cancel пути

* **Закрыто cheaply/safely:** `settle_task_orders` путь `directive_missing`
  теперь после терминального перехода отправляет то же buyer-visible
  уведомление (тест `test_directive_missing_notifies_buyer`).
* **Осознанно НЕ расширялось (известный non-blocking gap, по рекомендации
  ревью):** общие пути `_execute_job` (`services/shop_execution.py`):
  `execution_timeout` (~633), `execution_error` (~643), mismatch (~725),
  checkpoint-unreadable (~757), delivery-record-failed (~774/777), unknown (~784),
  checkpoint-unwritable (~801/839), gate/claim отказа (~809/818/824/831),
  `executor_unavailable` (~867), effect-failed (~872/880), delivery-record-failed
  (~954/957), `execution_orphaned` (~1115). Они вызывают `_fail_order` без
  уведомления; это pre-existing класс вне корневой причины live-P2, и
  универсальное уведомление там рискует неверной формулировкой для не-`task`
  продуктов. Зафиксировано как backlog.

### r2 evidence

* RED на `58ba2700f` (временный detached worktree + копия нового теста):
  8 падений (gate `['one','two','three']==['one']`; partial
  `outcome_unknown False`; split 0/1/20/21/50; 50→50). GREEN на r2 — 18/18.
* Targeted (14 файлов): **339 passed, 1 deselected** (pre-existing pointer).
* Broad `-k "shop or directive or schedule_calendar or action_grant"`
  (без `test_shop_union_grants`): **785 passed**, 1 pre-existing failure
  (`test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`).
* `compileall` изменённых файлов — exit 0; `git diff --check` — exit 0.
* Схема/DDL не менялись; Stars не затронуты; live-send не выполнялся; deploy
  не выполнялся.

**r2 candidate:** см. коммит на `fix/prod-agentic-delivery-2026-12-03`
(ответ содержит точный hash).
