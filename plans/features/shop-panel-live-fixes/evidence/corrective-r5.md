# PANEL-ACTIVE-CANCEL-01 — corrective r5 (BLK-R4-01)

- Дата: 2026-12-03.
- Рабочее дерево: `...\worktrees\c742e4de9e92c489\PANEL-ACTIVE-CANCEL-01-c0ce603e72c2-f2e340d4`.
- HEAD до правки: `b47fc40e0` (docs-only review r4).
- База: `33c3bff53` (production 2.58.298).
- Предыдущий кандидат r4: `ca2089176`, tree `9e18ee9d`.
- Кандидат r5 (продуктовый коммит): `7569c092f1047ceea0da4e0a83b672d191078bf7`,
  tree `e9f864e86a8515d3ca806fc1130d915d9ebe6a2c`; evidence-коммит
  добавляется поверх.
- **No push, no deploy, no production/SSH, no real Stars.**
- Миграций, флагов, промптов, media, ключей и новых зависимостей нет.

## Блокирующая находка r4 (BLK-R4-01)

`_directive_for_order` в `shop_personality_effect.py` и `shop_task_effect.py`
при непустом `execution_ref` падал в `list_for_chat(..., limit=200)`, а это
`ORDER BY created_at ASC` — 200 **самых старых** directive в chat scope. В
гонке отмены worker ещё держит заказ с непустым/непривязанным
`execution_ref`, поэтому только что созданная directive не находилась:

- `effect.cancel(...)` → `False`;
- `PersonalityEffect.cancel` при `directive is None` не снимал overlay;
- `TaskEffect.cancel` не отменял directive → поздний `run_due` исполнял
  `deliver` уже после отмены заказа;
- `_cancel_orphan_effect` только писал warning.

## RED (текущий кандидат, до фикса)

Детерминированный RED на реальном durable stack (SQLite + реальные
`TaskEffect`/`PersonalityEffect` + реальный `ShopOrderExecuteWorker.tick`,
отмена в `_save_checkpoint`; в chat scope заранее 205 старых directive):

```
FAILED tests/test_shop_personality_task_effects.py::test_worker_cancels_personality_with_205_historical_directives
FAILED tests/test_shop_personality_task_effects.py::test_worker_cancels_task_with_205_historical_directives
FAILED tests/test_shop_personality_task_effects.py::test_personality_cancel_clears_overlay_without_directive_row
FAILED tests/test_shop_personality_task_effects.py::test_personality_cancel_without_directive_never_claims_failed_clear
FAILED tests/test_managed_directives.py::test_list_by_order_is_newest_first_beyond_chat_window
```

(эффект-файл: `4 failed, 44 deselected`; store-тест падает отдельно —
`list_by_order` ещё не существует).

Ключевые наблюдения RED:

```
E AssertionError: assert {'status': 'active', 'enabled': True,
  'order_id': '...', 'directive_id': 'md1_...', ...} is None
    (overlay личности остался живым после отмены)

E AssertionError: assert [({'action': ..., 'text': 'поздно'})] == []
    (run_due исполнил deliver отменённой task directive)

E assert False is True
    (cancel без найденной directive не снимал overlay)
```

## Исправление

- `services/managed_directives.py`: новая read-only выборка
  `list_by_order(db, order_id, *, limit=None)` — `WHERE order_id=?`,
  `ORDER BY created_at DESC, revision DESC, directive_id DESC`, без
  chat-window и без схемных изменений. Это durable-связь заказ→directive,
  не зависящая от `execution_ref` и от количества старых строк.
- `shop_personality_effect._directive_for_order` и
  `shop_task_effect._directive_for_order`: сначала `execution_ref`
  (быстрый путь), затем `list_by_order` по `order_id`; предпочитается живая
  directive, иначе самая новая. Окно `list_for_chat(limit=200)` из этого
  lookup удалено.
- `PersonalityEffect.cancel`: `cancel_directive` выполняется только при
  найденной directive; overlay снимается по `order_id` **всегда**, в том
  числе когда directive не найдена. При `directive is None` успех = результат
  `overrides.clear()`; неудачная запись по-прежнему даёт `False` (без ложного
  успеха). Идемпотентность сохранена.
- `ShopOrderExecuteWorker._cancel_orphan_effect`: отсутствие cancel-seam —
  не ошибка (нечего останавливать); исключение или `False` от seam — это
  `logger.error("ACTION REQUIRED ...")` с order/product. Для продукта с
  зарегистрированным seam, который не остановил эффект, результат job
  получает reason-маркер `...:effect_live`; для продуктов без seam reason
  не меняется. Единый cancel seam, ownership и идемпотентность не менялись.

## GREEN

```
5 passed (4 новых effect/worker теста + store-контракт list_by_order)
```

Новые регрессии:

- `test_worker_cancels_personality_with_205_historical_directives` — отмена
  на `effect_done`: order CANCELLED, directive `cancelled`, overlay `None`,
  `session_live == False`, reason без `effect_live`.
- `test_worker_cancels_task_with_205_historical_directives` — отмена на
  `effect_pending`: directive `cancelled`, последующий `run_due` не исполняет
  шагов, reason без `effect_live`.
- `test_personality_cancel_clears_overlay_without_directive_row` — overlay
  снимается по `order_id` даже без directive; повторная отмена идемпотентна.
- `test_personality_cancel_without_directive_never_claims_failed_clear` —
  неудачный `clear()` не выдаётся за успех; после восстановления записи
  отмена успешна.
- `test_list_by_order_is_newest_first_beyond_chat_window` — store-контракт:
  205 старых строк + 2 целевых; `list_for_chat` их не видит, `list_by_order`
  возвращает newest-first, `limit` работает, пустой order_id → `[]`.

## Прогоны

| Набор | Результат |
|---|---|
| `tests/test_shop_panel.py` + `tests/test_shop_personality_task_effects.py` | **90 passed** (panel 42, effects 48) |
| Focused 5 файлов (panel, effects, adaptive_votes, task_delivery_state, managed_directives) | **169 passed** |
| `pytest tests -k shop` | **568 passed, 4 failed** |

4 падения — те же предсуществующие на базе `33c3bff53`
(`grant_unavailable`): `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`,
`test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`,
`::test_union_emergency_stop_blocks_effect_and_refunds`,
`::test_union_revoked_grant_blocks_effect_and_refunds`. Новых падений нет.

Дополнительно:

- `python -m compileall -q` по 4 изменённым модулям и 2 тестовым файлам — rc=0;
- импорт изменённых модулей — ok;
- `git diff --check` — rc=0;
- r4 worker/handler checkpoint-тесты и панельные тесты остаются зелёными
  (входят в 90/169/568).

## Ограничения

- Живой Telegram E2E не выполнялся (нет авторизованной тестовой сессии в этом
  worktree); сценарий проверен на реальном durable SQLite stack worker→seam.
- Web UI/Playwright/Browser Use не требуются: `web/app.js` и routes не менялись.
- Production/SSH не использовались; реальные Stars не использовались.
