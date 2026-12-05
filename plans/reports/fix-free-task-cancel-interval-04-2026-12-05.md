# fix/free-task-cancel-interval-04 — D1 free-task cancel, D2 free interval

**Дата:** 2026-12-05
**Ветка:** `fix/free-task-cancel-interval-04`
**База:** `ed9075a83` (сборка 2.58.312; развёрнутая база — 2.58.311)
**Источник:** живая приёмка `plans/reports/acceptance-action-runtime-2.58.311-2026-12-05.md` (commit `90e90cd76`), D1/D2/D3.
**Деплой:** не выполнялся.

## 1. Фактическая причина

### D1 — отмена free-поручения

В L1-плане уже есть структурированное намерение отмены (`service_action=cancel`), но
`normalize_service_request` для любого не-`managed_service` принудительно сбрасывал его в
`start`, а пост-L1 ветка вызывала free-task hook только при наличии `free_task`.
`handlers/shop_service_cancel.py` умеет отменять только заказы `shop_orders`
(`PERSONALITY`/`TASK`), поэтому free-директива `action_directives` не отменялась.
Подтверждение «снято» приходило от Writer, а не из durable-состояния.

### D2 — free-интервал

Причина составная, все три звена подтверждены кодом:

1. В структуре `FreeTask` не было полей интервала (`every_seconds`/`repeat`), а
   `normalize_free_task` разбирал только one-off `due`. Модель физически не могла
   выразить «каждые 2 минуты, всего 2 раза» — отсюда one-off `{"kind":"at"}`.
2. `create_free_directive` явно отклонял любой триггер кроме `at`
   (`if kind != TRIGGER_AT: invalid`), даже если бы интервал пришёл.
3. Секция `БЕСПЛАТНОЕ ПОРУЧЕНИЕ` не входила в protected-set `_cap_context`
   (в отличие от `SERVICE_ACTIONS_SECTION`): при заполненном окне её тело сжималось
   или вытеснялось, и модель не видела доступность интервала/отмены.

Планировщик (`managed_directives._next_due_after_run`, `complete_step`, `max_runs`,
interval-триггер) уже умел повторять и завершать серию. Новый планировщик не создавался.

### D3 — латентность/переупорядочивание

Отдельной блокировки/гонки отмены в коде нет: `cancel_directive` — короткий CAS в
единственном writer'е `managed_directives._write`, а `_deliver_parts`/`_step_live_gate`
перепроверяют durable-состояние перед каждой физической отправкой. Наблюдавшиеся
8 минут вокруг 526/533/532 соответствуют последовательной обработке ходов чата
(LLM/очередь), а не удержанию транзакции отменой. Таймауты не добавлялись.
Добавлен race-тест: отмена во время уже начавшейся multi-part доставки подтверждается
только после фактического CAS, а оставшиеся части не отправляются.

## 2. RED (база `ed9075a83`, новый тест-файл)

`python -m pytest tests/test_free_task_cancel_interval.py -q` на базе:

**9 failed / 0 passed** — падения ровно по D1/D2:

- `test_cancel_deferred_free_task_blocks_scheduled_delivery` — cancel не применяется
  (`not_free_task`), директива остаётся `active`;
- `test_cancel_without_active_task_is_honest_not_false_success`;
- `test_cancel_is_idempotent_and_scoped_to_user_and_chat`;
- `test_cancel_after_delivery_does_not_claim_a_stop`;
- `test_interval_free_task_delivers_exactly_requested_runs` — создан one-off
  (`KeyError: 'deferred'`), интервал не сохранён;
- `test_cancel_interval_mid_series_stops_further_deliveries` — `not_free_task`;
- `test_cancel_during_in_flight_series_blocks_remaining_sends` — отмена не применяется;
- `test_interval_without_user_count_is_not_silently_one_off` — базовый нормализатор
  молча делает one-off;
- `test_free_task_instruction_section_survives_context_budget_cap` — секция
  `БЕСПЛАТНОЕ ПОРУЧЕНИЕ` сжимается бюджетом.

Дополнительно на базе обновлённый `test_ordinary_cancel_is_kept...` падал
(`service_action == "start"`), что подтверждает причину D1.

## 3. GREEN (кандидат)

- Новый файл: **9 passed**.
- `tests/test_free_task_execution.py tests/test_shop_cancel_intent.py
  tests/test_free_task_cancel_interval.py`: **59 passed**.
- Широкий набор (`test_shop*`, `test_managed_directives*`, `test_free_task*`,
  `test_action_grants`, `test_exec_interval_grant_2026_12_04`, `test_direct_l1*`):
  **1289 passed / 35 failed**; на базе `ed9075a83` тот же набор:
  **1279 passed / 35 failed**. Набор падений идентичен (известные grant-fixture,
  включая `test_shop_personality_task_effects` / `test_shop_task_delivery_state` /
  `test_managed_directives_full_sequence` / `test_exec_interval_grant` /
  `test_direct_l1_corrective_r1`); новых падений нет, +10 прохождений (9 новых тестов
  и исправленный устаревший контракт отмены).
- Prompt/pin-наборы (`test_prompt_baseline`, `test_prompts_round1024`,
  `test_prompt_versioning_enforcement`, `test_evol018_prompt_audit`,
  `test_prompt_migrations`): **125 passed**. Канонические системные промпты не
  менялись — только addendum-константы.
- `py_compile` изменённых файлов — OK; `git diff --check` — чисто.

## 4. Изменения

| Файл | Что изменено |
|---|---|
| `services/direct_l1.py` | `FreeTask.every_seconds/repeat` + `is_recurring`; нормализация интервала; `wants_free_task_cancel()`; `service_action=cancel` сохраняется для `ordinary/deferred_self`; `FREE_TASK_SECTION` в protected-set `_cap_context`. |
| `services/free_tasks.py` | Маппинг free-задачи в существующий `at`/`interval` trigger + `max_runs` из `repeat`; durable CAS-отмена по владельцу/чату с идемпотентными честными ответами; интервальная серия не клеймится in-turn. |
| `services/managed_directives.py` | `create_free_directive` принимает bounded `interval` (без нового планировщика), считает `next_due`/term через существующие `_initial_next_due`, `_scheduled_term_floor`, `_bounded`; idempotency сверяет limits. |
| `services/direct_chat_service.py` | Пост-L1 free-ветка принимает и cancel-план без `free_task`. |
| `services/chat_prompts.py` | Addendum: `every_seconds`+`repeat`, отмена через `service_action=cancel`; канон не тронут. |
| `tests/test_free_task_cancel_interval.py` | Новый контрактный набор (real parser → adapter → real store → real scheduler; только Telegram sender и время — тестовые). |
| `tests/test_shop_cancel_intent.py` | Устаревший тест «ordinary сбрасывает cancel» заменён фактическим контрактом: free-cancel сохраняется, service-поля сбрасываются; `disallowed` по-прежнему сбрасывает. |

## 5. Остаточные риски

- При нескольких активных free-поручениях отменяется самое новое поручение этого
  пользователя в этом чате (детерминированно). Модель не выбирает конкретную
  директиву по id; если пользователь имел в виду более старое — нужен уточняющий
  шаг (вне текущего объёма).
- Если модель ошибочно пометит бесплатное поручение как `managed_service`, его
  отмена пойдёт в магазинный seam и не тронет free-директиву. Штатная семантика
  требует `ordinary` для бесплатных задач; это ограничение классификации, не D1.
- Интервал без явного числа повторов не превращается в one-off и не создаётся
  бесконечным: запись отклоняется, отвечает Writer. Поддержан явный пользовательский
  bound (`repeat`).
- Известные 35 grant-fixture падений остаются base-identical; они не связаны с D1/D2.

## 6. Что проверить живой приёмкой после деплоя

1. Отложенное free-поручение → отмена до due: доставки нет, БД
   `action_directives.state=cancelled`, ответ affirmative; повторная отмена
   идемпотентна.
2. «Каждые 2 минуты, всего 2 раза» → ровно 2 доставки, затем `completed`, не one-off.
3. Отмена посреди серии → дальнейших доставок нет, `cancelled`.
4. Отмена при отсутствии активного поручения → честное «нет активных», без «снято».
5. Чужое поручение в том же чате и своё в другом чате не затрагиваются.
6. Отмена multi-part доставки между частями → вторая часть не уходит после
   подтверждения.
7. Managed-отмена (`PERSONALITY`/`TASK`) не регрессировала (прежний shop-seam).

## 7. Кандидат

Commit SHA кандидата — в ответе сессии (ветка `fix/free-task-cancel-interval-04`).
