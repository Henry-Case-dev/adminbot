# PANEL-ACTIVE-CANCEL-01 — review r5 (BLK-R4-01)

- Дата: 2026-12-03. Независимое ревью (Reviewer), продукт не изменялся.
- Worktree: `...\worktrees\c742e4de9e92c489\PANEL-ACTIVE-CANCEL-01-c0ce603e72c2-f2e340d4`.
- HEAD: `f25f63093b8016b7e5340335e55c23a66656375f` — docs-only:
  `git diff --stat 7569c092f..f25f63093` = только
  `plans/features/shop-panel-live-fixes/evidence/corrective-r5.md` (+133);
  рабочее дерево чистое.
- Кандидат (продукт): `7569c092f1047ceea0da4e0a83b672d191078bf7`,
  tree `e9f864e86a8515d3ca806fc1130d915d9ebe6a2c`.
- База: `33c3bff536fa560e5c22d3148d83e8ee4bdc23a9` (production 2.58.298);
  `git merge-base --is-ancestor 33c3bff53 7569c092f` = да.
- Дельта кандидата к r4 (`b47fc40e0..7569c092f`): 6 файлов, +315/−38 —
  4 product-файла (`managed_directives`, `shop_execution`,
  `shop_personality_effect`, `shop_task_effect`) и 2 теста. Миграций,
  схемы, настроек, промптов, media, ключей, зависимостей нет.
- **No push, no deploy, no production/SSH, no real Stars.**

## BLK-R4-01 — подтверждено исправление

`list_by_order(db, order_id, *, limit=None)` (`services/managed_directives.py`):
read-only `SELECT * FROM action_directives WHERE order_id=?`,
`ORDER BY created_at DESC, revision DESC, directive_id DESC`; без chat-window,
без DDL/миграции; `order_id` проходит через `_clean` и передаётся
параметром, поэтому выборка не может вернуть directive другого заказа.

Оба `_directive_for_order` (`shop_personality_effect`, `shop_task_effect`)
сначала используют `execution_ref` (быстрый путь), затем `list_by_order` по
`order_id`, предпочитая live-состояние, иначе самую новую строку. Окно
`list_for_chat(limit=200)` из этого lookup удалено.

`PersonalityEffect.cancel`: overlay снимается по `order_id` **и всегда**, в том
числе при `directive is None`; при отсутствии directive успех равен результату
`overrides.clear()` (неудачная запись → `False`, ложного успеха нет).
`ShopOrderExecuteWorker._cancel_orphan_effect`: при отсутствии cancel-seam
возвращает `False` без вызова seam; `False`/исключение от зарегистрированного
seam — `logger.error("ACTION REQUIRED ...")`; `_fenced_result` добавляет
`:effect_live` к reason только если cancel-seam зарегистрирован. Для продукта
без seam reason не меняется.

## Независимые прогоны (кандидат)

- 5 новых тестов (4 effect/worker + store-контракт): **5 passed**.
- `tests/test_shop_panel.py` + `tests/test_shop_personality_task_effects.py`:
  **90 passed** (42 + 48).
- Focused 5 файлов (panel, effects, adaptive_votes, task_delivery_state,
  managed_directives): **169 passed**.
- `pytest tests -k shop`: **568 passed, 4 failed** (24 540 deselected).

4 падения — те же предсуществующие на нетронутой базе `33c3bff53`
(временный worktree, затем удалён): **4 failed**, одинаковые имена и
`grant_unavailable`:
`test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`,
`test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`,
`::test_union_emergency_stop_blocks_effect_and_refunds`,
`::test_union_revoked_grant_blocks_effect_and_refunds`.
Новых падений нет.

## RED-проверка тестов (не тавтологичны)

Те же 5 новых тестов на коде r4 `ca2089176` (временный worktree, затем
удалён): **5 failed** —
`list_by_order` отсутствует, а personality-cancel без directive возвращает
`False`; 205-исторических сценариев не находят новую directive старым
200-oldest окном. На кандидате — 5 passed. Тесты действительно ловят
отсутствие исправления.

## Дополнительные независимые probes

- **Ровно 200 historical directives** (граница старого окна), реальный SQLite
  stack + `ShopOrderExecuteWorker.tick`, отмена в `effect_done`:
  `order_terminal_after_effect:cancelled` без `:effect_live`, overlay `None`,
  единственная directive `cancelled`; 1 passed. Временный probe-файл удалён.
- **Store-контракт**: `list_by_order("ord-A")` → `['d-a-new','d-a-old']`
  (newest-first); `ord-%` → только `d-wild`; `ord-A%` → `[]`; `""`/`None` →
  `[]`; `limit=1` → `['d-a-new']`; число строк до/после = 5/5 (read-only,
  без утечки чужого order_id).
- **Honest failure/маркер**: seam True → reason без маркера; seam False →
  `...:effect_live`; seam raise → `...:effect_live` + ACTION REQUIRED;
  seam отсутствует → reason без маркера, `cancel` не вызывается.
- `compileall -q` по изменённым модулям/тестам — rc=0; `git diff --check`
  — rc=0; импорт изменённых модулей — ok.

## Регрессии r4

`handlers/shop_panel.py`, `bot.py`, `services/shop_orders.py`,
`services/shop_panel.py` в дельте не менялись; единственный cancel seam,
ownership, идемпотентность, «delivered остаётся delivered», panel stop,
task-delivery oracle, drafts/votes/admin/natural purchase не затронуты.
Все r4 checkpoint/panel тесты входят в 90/169/568 и зелёные.

## Non-blocking наблюдения

- NB-R5-1: нет unit-теста, который утверждает положительный маркер
  `:effect_live` и его отсутствие для продукта без seam; поведение проверено
  независимым probe, но будущая регрессия маркера тестами не ловится.
  Рекомендуется добавить такой тест при следующем касании.
- NB-R5-2: у `action_directives.order_id` нет индекса; `list_by_order` —
  полный scan на отмену/идемпотентную проверку, а таблица растёт с покупками
  (retention нет). На корректность не влияет; indexed migration — отдельным
  решением, не в этом кандидате.
- NB-R5-3: `_directive_from_row` вызывается дважды на строку в
  `list_by_order` (микро-накладные расходы, не дефект).
- NB-R5-4: ошибка чтения `list_by_order` пробрасывается из `cancel` до
  очистки overlay; вызывающие стороны честно сообщают неуспех (panel alert /
  worker ACTION REQUIRED), эффект остаётся живым. Это honest failure, не
  регрессия и не ложный успех.

## Ограничения

- Живой Telegram E2E не выполнялся (нет авторизованной тестовой сессии в
  worktree). Для этой правки он не требуется: изменение — внутренний
  cancel/lookup, UI/Telegram-разметка не менялись; сценарий проверен на
  реальном durable SQLite stack worker→seam.
- Web UI/Playwright/Browser Use не применимы: `web/app.js` и routes не
  менялись, вёрстки нет.
- Production/SSH не использовались; реальные Stars не трогались.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION** — BLK-R4-01 исправлен и воспроизведён
независимо: при 205 (и ровно 200) historical directive отмена в
checkpoint-гонке находит только что созданную directive по durable
`order_id`, отменяет её, снимает overlay и не допускает `run_due`; честный
отказ не выдаётся за успех. Новых падений и регрессий r4 не найдено.