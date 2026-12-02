# PANEL-ACTIVE-CANCEL-01 — corrective r4 (2.58.298 base)

- Дата: 2026-12-03.
- База: `33c3bff53` (production 2.58.298, schema v58).
- Ветка: `panel-active-cancel-2.58.299`.
- Кандидат (продуктовый коммит): `ca208917625ca6f1e41f70c22937c23dd5a0beda`,
  tree `9e18ee9d8d7b77dd2a445d3abdc50efc937ff267`; evidence-коммит
  добавляется поверх.
- Перенос: `c4c64b6db` + `a03733b51` (prerequisite panel live-stop, которых нет
  на 2.58.298) + `b2c7ae93e` + `68e544bf4`, адаптированные к семантике
  2.58.298 (task delivery через directive settlement, panel drafts).
- Миграций, флагов, промптов, media, ключей и новых зависимостей нет.
- **No push, no deploy, no production/SSH, no real Stars.**

## Почему понадобился полный перенос

`b2c7ae93e` и `68e544bf4` написаны для ветки `shop-panel-live-fixes`
(`0c71bf462` = 2.58.297), но в 2.58.298 нет их предшественников
`c4c64b6db`/`a03733b51`: на базе отсутствовали `EFFECT_SESSION_PRODUCTS`,
`OrderService.cancel_active_session`, `_handle_stop_active_session`,
`_effect_cancel`, `session_live`, `_send_private` с message-id и т.д.
Поэтому перенесён весь семантический набор фичи с разрешением конфликтов
под 2.58.298:

- `services/shop_orders.py` — маркер `buyer_cancelled_active_session`,
  `active_session_cancelled()`, `order_outcome_text` → «Отменено»,
  `OrderService.cancel_active_session()` (`delivered → delivered`,
  идемпотентно, оплата/возврат не меняются).
- `services/shop_panel.py` — `EFFECT_SESSION_PRODUCTS`,
  `is_cancelled_session`, `stoppable_session`, `active_view(...,`
  `stoppable_order_ids=...)`: доставленная сессия с живой directive/overlay
  показывается как «Активно» с кнопкой «Остановить», даже при
  `quote.duration_seconds == 0`.
- `handlers/shop_panel.py` — единый cancel seam
  `default_effect().cancel(...)` с `actor_source="shop_panel"`; владение
  через существующий `_owned_order`; обновление приватной поверхности
  «Активные действия» на месте без дубликатов; для delivered-сессии
  используется `cancel_active_session`, а не generic `orders.cancel`.
- `bot.py` — `order_reader=_shop_orders.store.get` для обоих эффектов и
  регистрация `cancel=` seam в registry.

Сохранено поведение 2.58.298: task не считается delivered до фактического
выполнения occurrence (settlement), panel drafts/сессии не тронуты.

## Остаточная гонка (четвёртый раунд)

Воспроизведение (на 2.58.298): панель отменяет заказ, пока worker пишет
durable checkpoint **после последнего handler-fence**.

- handler возвращает `pending:directive:<id>` / `directive:<id>`;
- worker не может записать `delivered` (заказ уже `CANCELLED`);
- `_fail_order` для `CANCELLED` выходит без очистки;
- directive/overlay остаются живыми и срабатывают позже, а заказ исчезает
  из «Активных действий».

Детерминированный RED на текущем дереве (worker post-effect fence отключён):

```
FAILED ...::test_worker_cancels_personality_when_cancel_lands_in_checkpoint
FAILED ...::test_worker_cancels_task_when_cancel_lands_in_checkpoint
E  assert 'completed' == 'failed'   (reason='effect_pending')
2 failed
```

## Исправление

- `ShopEffectRegistry` хранит необязательный `cancel` seam рядом с
  `handler` (`register(..., cancel=...)`, `cancel_handler_for`,
  `registry.cancel(product, order, ...)`); `register_effect` пробрасывает.
- `bot.py` регистрирует `cancel=_personality_effect.cancel` и
  `cancel=_task_effect.cancel` — второго пути отмены нет.
- `ShopOrderExecuteWorker` после `effects.execute` перечитывает durable-заказ:
  если `CANCELLED`/`REFUNDED`/`FAILED` — снимает только что созданный эффект
  через тот же seam (`actor_source="shop_worker"`) и возвращает failed
  `order_terminal_after_effect:<status>`. Тот же re-read/cancel добавлен:
  - в ветке pending после сохранения `effect_pending` checkpoint и attach;
  - в ветке неудачного `_confirm_delivery`.
- `PersonalityEffect`:
  - `order_reader` + перечитывание в начале, перед `create_directive` и после
    apply/checkpoint (`order_not_executing`);
  - `cancel()` принимает `actor_source`, снимает overlay и при уже
    терминальной directive, успех = (directive отменена/терминальна) **и**
    `overrides.clear()` подтвердил очистку;
  - `session_live()` учитывает directive в `LIVE_STATES` и живой overlay.
- `TaskEffect`:
  - `order_reader` + перечитывание в начале, после компиляции, после create и
    после checkpoint (`order_not_executing`);
  - `cancel()` принимает `actor_source`, терминальная directive считается
    остановленной, grant revocation сохранён;
  - `session_live()` по живой directive/`expires_at`.
- Post-effect fence личности: `cancel_directive` и `overrides.clear()` —
  независимые best-effort блоки; ошибка отмены directive не пропускает
  очистку overlay.

## Тесты

Детерминированные тесты checkpoint-гонки (реальный worker + реальный
`_save_checkpoint` callback):

- `test_worker_cancels_personality_when_cancel_lands_in_checkpoint` — отмена
  на `effect_done`: order CANCELLED, directive `cancelled`, overlay `None`,
  worker failed.
- `test_worker_cancels_task_when_cancel_lands_in_checkpoint` — отмена на
  `effect_pending`: order CANCELLED, directive `cancelled`, последующий
  `run_due` не исполняет шагов.
- `test_worker_cancels_task_cancelled_inside_handler_checkpoint` — отмена на
  `effect_produced`: handler fence снимает directive.

Плюс детерминированные handler-тесты (`GateCompiler`, `SequenceReader`):
отмена во время компиляции → 0 directive; отмена между create и delivery →
directive сразу `cancelled`; для личности — directive `cancelled` + overlay
очищен. Панельные тесты: остановка личности владельцем и отказ чужому,
EXECUTING task сначала снимает effect, delivered zero-duration task виден и
останавливается, обновление приватной поверхности без дубликата, окно до
directive не блокирует отмену, оплаченная сессия останавливается без
возврата, повторный Stop без `/paysupport`.

## Прогоны

| Набор | База `33c3bff53` | Кандидат |
|---|---|---|
| `tests/test_shop_panel.py` + `tests/test_shop_personality_task_effects.py` | 70 passed | 86 passed (panel 42, effects 44) |
| `pytest tests -k shop` | 4 failed, 548 passed | 4 failed, 564 passed (+16, те же 4) |

4 падения и на базе, и на кандидате:
`test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`,
`test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`,
`::test_union_emergency_stop_blocks_effect_and_refunds`,
`::test_union_revoked_grant_blocks_effect_and_refunds`
(`grant_unavailable`, предсуществующее состояние окружения; воспроизведено
на нетронутой базе `33c3bff53`). Новых падений нет.

Дополнительно:

- `python -m compileall -q bot.py config handlers services web tests` — rc=0;
- импорт изменённых модулей — ok;
- `git diff --check` — rc=0 (без вывода);
- `web/app.js` не изменялся (`node --check` не требуется); routes не
  менялись.

## Ограничения

- Живой Telegram E2E не выполнялся (нет авторизованной тестовой сессии);
  панельные тесты подменяют эффект на границе handler→seam, семантика
  directive/overlay проверена на реальном durable SQLite stack.
- Отдельного job-cancel API нет: внешний job завершается штатным
  `_fail_order`, а созданный эффект снимается зарегистрированным seam.
