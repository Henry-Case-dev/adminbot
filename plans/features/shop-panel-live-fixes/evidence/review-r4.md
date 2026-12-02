# PANEL-ACTIVE-CANCEL-01 — review r4

- Дата: 2026-12-03. Независимое ревью (Reviewer), продукт не изменялся.
- Worktree: `...\worktrees\c742e4de9e92c489\PANEL-ACTIVE-CANCEL-01-c0ce603e72c2-f2e340d4`.
- HEAD: `fc3c05b5c5a1caef6ecf7c0ee9b445948dea8633` — docs-only:
  `git diff --stat ca2089176 fc3c05b5c` = только
  `plans/features/shop-panel-live-fixes/evidence/corrective-r4.md` (+147).
- Кандидат (продукт): `ca208917625ca6f1e41f70c22937c23dd5a0beda`,
  tree `9e18ee9d8d7b77dd2a445d3abdc50efc937ff267`.
- База: `33c3bff536fa560e5c22d3148d83e8ee4bdc23a9` (production 2.58.298),
  tree `22b72a574722b18e9601bd8f7193307ccd04e651`.
- Диапазон `33c3bff53..ca2089176`: 9 файлов, только shop-код и тесты;
  миграций/настроек/промптов/media/ключей/зависимостей нет.
- **No push, no deploy, no production/SSH, no real Stars.**

## Перенос (deviation) — проверен

`b2c7ae93e`/`68e544bf4` и предшественники `c4c64b6db`/`a03733b51` есть
только в ветке `shop-panel-live-fixes` и НЕ являются предками базы 2.58.298
(`git merge-base --is-ancestor` = нет). Полный перенос семантики обоснован.

Присутствует и проверено по коду:

- `services/shop_orders.py`: маркер `buyer_cancelled_active_session`,
  `active_session_cancelled()`, «Отменено» в `order_outcome_text`,
  `cancel_active_session()` — статус остаётся `delivered`, финансовое
  состояние/возврат не меняются, идемпотентно, `expected_version` проверяется.
- `services/shop_panel.py`: `EFFECT_SESSION_PRODUCTS`, `stoppable_session`,
  `active_view(..., stoppable_order_ids=...)` (live → «Активно»/«Остановить»),
  `is_cancelled_session`; delivered+маркер не «активен».
- `handlers/shop_panel.py`: единый seam `default_effect().cancel(...)` с
  `actor_source="shop_panel"`, владение через `_owned_order`, приватная
  поверхность обновляется на месте без дубля, EXECUTING-окно до directive не
  блокирует generic-cancel.
- `bot.py`: `order_reader` для обоих эффектов; `cancel=` зарегистрирован для
  PERSONALITY и TASK; второго пути отмены нет.
- Fences: re-read в начале handler, перед `create_directive` после compile,
  после create (task) и после checkpoint (task/personality);
  `order_not_executing` при не-EXECUTING; worker перечитывает заказ после
  `effects.execute`, в pending-ветке и при failed confirm, снимая эффект через
  тот же seam (`actor_source="shop_worker"`).
- Personality post-fence: `cancel_directive` и `overrides.clear()` —
  независимые best-effort блоки; `cancel()` считает успех только при
  подтверждённой очистке overlay.
- Осознанно НЕ перенесены copy/name P2/P3 (`_character_name`, заголовок
  «Базовичок»); это подтверждено сравнением диффов `c4c64b6db`. Других
  изменений поведения 2.58.298 (drafts, natural purchase, votes, admin,
  task settlement) в диффе нет.

## Воспроизведённые прогоны (кандидат)

- `tests/test_shop_panel.py` + `tests/test_shop_personality_task_effects.py`:
  **86 passed** (42 + 44).
- Focused-набор (panel + effects + adaptive_votes + task_delivery_state):
  **124 passed**.
- `pytest tests -k shop`: **564 passed, 4 failed**, ровно те же 4, что на
  нетронутой базе `33c3bff53` (временный worktree): **548 passed, 4 failed**:
  `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`,
  `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`,
  `::test_union_emergency_stop_blocks_effect_and_refunds`,
  `::test_union_revoked_grant_blocks_effect_and_refunds`
  (`grant_unavailable`, предсуществующее окружение). Новых падений нет.
- `compileall` rc=0; импорт изменённых модулей ok; `git diff --check` rc=0.

## Независимый RED/GREEN (реальный order/effect/worker stack)

RED (мутация, эквивалент отсутствия r4-фикса): `_terminal_after_effect`
нейтрализован → **2 failed, 1 passed**:

- `test_worker_cancels_personality_when_cancel_lands_in_checkpoint` —
  `assert 'active' == 'cancelled'` (directive осталась живой);
- `test_worker_cancels_task_when_cancel_lands_in_checkpoint` —
  `assert 'completed' == 'failed'` (`effect_pending` при CANCELLED), directive
  жива;
- `test_worker_cancels_task_cancelled_inside_handler_checkpoint` — проходит
  независимо, доказывая handler-fence.

GREEN: те же 3 теста — 3 passed. Значит, worker-fence действительно закрывает
checkpoint-гонку, а тесты не тавтологичны.

Дополнительный интеграционный probe с РЕАЛЬНЫМ `PersonalityEffect` (не fake):
доставленный заказ → «Остановить» → статус остаётся `delivered`, marker
`buyer_cancelled_active_session`, directive `cancelled`, overlay `None`,
`status_text == "Отменено"`, `is_active == False`, чужой пользователь —
«Заказ не найден», повторное нажатие — «Действие уже остановлено.» без
`/paysupport`. PROBE OK.

## BLK-R4-01 (blocking) — при ≥200 исторических directive в чате r4-fence молча не находит directive

Ожидаемо: после отмены в checkpoint-гонке не остаётся живой directive/overlay.
Фактически: при достаточном числе старых directive в том же chat scope
компенсация не находит только что созданную directive, и эффект продолжает
жить.

Причина (точные места):

- `services/shop_personality_effect.py::_directive_for_order` (219) и
  `services/shop_task_effect.py::_directive_for_order` (183): сначала
  `order.execution_ref`; в гонке его нет (attach пропущен для CANCELLED /
  delivery не записан), затем fallback
  `managed_directives.list_for_chat(..., limit=200)`.
- `services/managed_directives.py::list_for_chat` (1372):
  `ORDER BY created_at ASC ... LIMIT 200` — возвращает **200 самых старых**
  directive. Как только в scope есть 200 старых строк, любая новая directive
  в этот список не попадает.
- `PersonalityEffect.cancel` при `directive is None` возвращает False, **не
  очищая overlay** (406), поэтому персонаж остаётся активным.
- `_cancel_orphan_effect` (959) игнорирует `False` (только лог).

Детерминированное воспроизведение на реальном stack (SQLite, реальные
`TaskEffect`/`PersonalityEffect`, реальный `ShopOrderExecuteWorker.tick`):
в тот же chat scope добавлены 205 старых `action_directives`; отмена
инжектится в `_save_checkpoint` (task — `effect_pending:`, personality —
`effect_done`):

- job: `failed, order_terminal_after_effect:cancelled`; заказ `cancelled`;
- `effect.cancel(...)` → `False`;
- task: `DirectiveRunner.run_due` исполняет шаг `deliver` уже после отмены
  (directive `md1_...`);
- personality: directive остаётся `active`, `overrides.get(CHAT)` — overlay
  всё ещё живой.

Impact: купленное поручение срабатывает после отмены покупателем; временная
личность продолжает действовать до expiry. Условие структурное: retention у
`action_directives` нет, счётчик растёт с каждой покупкой personality/task.

Минимальное исправление: искать directive по `order_id` прямым запросом (или
хотя бы newest-first), а в `PersonalityEffect.cancel` очищать overlay по
`order_id` даже при `directive is None`; worker-fence может передавать
`result_ref`/directive_id напрямую. Регрессионный тест — 201+ историческая
directive в scope + существующий checkpoint-race сценарий.

## Non-blocking наблюдения (не veto)

- NB-1: `_terminal_after_effect` (934) при ошибке чтения считает заказ не
  терминальным, `_fresh_order` — stale snapshot; fail-open: при durable-сбое
  чтения окно сироты остаётся, ретрая нет.
- NB-2: timeout/crash внутри handler (`asyncio.wait_for` в `_run_job`) вызывает
  `_fail_order_safe` без снятия эффекта — предсуществующий путь, не r4-гонка.
- NB-3: EXECUTING free effect: если `orders.cancel` проигрывает гонку и заказ
  только что стал `delivered`, эффект уже снят, но marker не ставится — панель
  может показывать «Действует до» без кнопки остановки. Узкое окно.
- NB-4: `_handle_active` по-прежнему шлёт новый приватный список на каждое
  нажатие; in-place обновление — только после stop. Не регрессия.

## Ограничения

- Живой Telegram E2E не выполнялся (нет авторизованной тестовой сессии);
  Telegram-панель проверена handler-тестами и реальным durable stack.
- Web UI/Playwright/Browser Use не применимы: `web/app.js` и routes не
  менялись, изменений вёрстки нет.
- Production/SSH не использовались; реальные Stars не трогались.

## Вердикт

**NEEDS_FIXES** — BLK-R4-01: r4-компенсация не гарантирует отсутствие живой
directive/overlay после отмены при ≥200 исторических directive в chat scope;
воспроизведено детерминированно на реальном stack.
