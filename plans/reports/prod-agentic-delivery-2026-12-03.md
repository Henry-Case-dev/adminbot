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
* Stop/cancel: `loop.separate` и multi-deliver повторяют `assert_live`/
  `managed_action_gate` перед каждой отправкой; emergency stop/revoke работают.
* DDL/схема не менялись; Stars-пути не затронуты.

## 3. Проверки

* Новый файл: `tests/test_prod_agentic_delivery_258302.py` — 9 тестов, все
  зелёные; RED до фикса зафиксирован (6/6 нужных тестов падали).
* `tests/test_prod_agentic_delivery_258302.py`,
  `test_action_grants`, `test_shop_agentic_execution`, `test_shop_task_delivery_state`,
  `test_shop_personality_task_effects`, `test_managed_directives`,
  `test_schedule_calendar`, `test_shop_panel`, `test_shop_panel_lifecycle_58`,
  `test_shop_ui_backend`, `test_shop_dynamic_panel`, `test_p0_prompts_core`,
  `test_expression_isolation_followup`, `test_soul1_registry_completeness`
  (кроме одного pre-existing pointer-теста): **330 passed, 1 deselected**.
* Широкий прогон `-k "shop or directive or schedule_calendar or action_grant"`
  (без `test_shop_union_grants`): **784 passed**, 1 pre-existing failure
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
* `tests/test_prod_agentic_delivery_258302.py` — 9 characterization/regression.
* `tests/test_p0_prompts_core.py`, `tests/test_expression_isolation_followup.py` —
  пересчёт pin.
