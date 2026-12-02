# EPIC-LIVING-PERSONALITY §7/§8.1 — независимое ревью r2 (исправления r1)

Кандидат: ветка `shop-exec-moderation-vote`, база `47d399e2` (2.58.295, v53),
product base `6959796ad`, **head `36b0b19817dde1f8700f0d28ad8d5d65919c4727`,
tree `a9a096fee40d5a175f8b1554f5ba8cf0192031ef`** (совпал).
Коммиты исправлений: `1a0f8cd9e` (delivery after action, recovery, confirm claim),
`3a9e4aa90` (claim progression), `d014033e4` (expired role settlement), docs `5c2950b7e`,
`36b0b1981`. Worktree чист. Ревью read-only; product/tests не менялись.

Проверено на exact head: diff `6959796ad..36b0b198` — 12 файлов product (без docs),
+1281/−70; новых посторонних правок нет. `services/shop_catalog.py` в этом diff не
меняется (hunk r1 остаётся в базе кандидата и снимается при сборке, см. §5).

## 1. Закрытие находок r1

### B1 — delivery = фактическое действие, не публикация — ЗАКРЫТО

- Effect-обработчики возвращают `pending:<vote_id>`; worker сохраняет durable
  `effect_pending:<vote>`, `execution_ref=pending:...`, завершает job как
  `effect_pending` и **не** вызывает `mark_delivered`.
- `pending_guard` (`has_pending_vote`) не даёт orphan-sweep'у закрыть заказ, пока
  существует строка голосования.
- `_complete_delivery` вызывается после `restrict/ban/delete/rule` и после
  применения персоны; `OrderService.mark_delivered` переводит `executing → delivered`.
- Зонд (реальный worker + реальные orders/grants/vote store):
  публикация → `status=executing`, `execution_ref=pending:<vote>`, vote=open;
  после положительного голосования → `status=delivered`, `execution_ref=mute:...`,
  `bot.restricted` заполнен. Отклонение → `refund_pending` + outbox `[75, requires_refund]`.
- Тесты: `test_positive_vote_marks_delivered_only_after_action`,
  `test_paid_moderation_order_publishes_poll_via_existing_worker`,
  `test_pending_poll_order_is_not_orphan_swept_before_vote` — проходят.
- Emergency stop на опубликованном заказе теперь работает: заказ `executing`
  (не `delivered`), `cancel_stopped` отменяет голос и ставит attention/refund.

### B2 — recovery `finalizing`/`approved`/`executing` — ЗАКРЫТО (для vote-lifecycle)

- `ShopVoteLifecycle.recover_stale()` в каждом tick: `finalizing` → повтор
  stop/tally; `approved` → повтор исполнения в окне 900 с, после окна — `failed`
  + возврат; `executing` → без слепого повтора (личность — доказанное применение,
  иначе `failed` + `refund_attention`); `reconcile_orders()` доводит терминальные
  голоса (executed → delivery, rejected/failed/cancelled → возврат/закрытие).
- CAS `approved → executing` до внешнего эффекта; baseline личности пишется до apply;
  `applied_token` восстанавливается из текущей ревизии.
- Зонды/тесты: `test_recovery_finishes_finalizing_after_restart`,
  `test_recovery_retries_approved_execution_after_restart`,
  `test_recovery_expires_approved_window_and_refunds`,
  `test_recovery_unknown_executing_is_attention_not_blind_retry`,
  `test_recovery_personality_executing_proved_applied`,
  `test_recovery_reconciles_terminal_vote_left_executing`,
  `test_reconcile_settles_expired_role_left_undelivered` — проходят.
- Оплаченное голосование больше не зависает в `finalizing`/`approved`: зонд
  `recover_stale()` доводит оба состояния до `executed`/`failed`+settlement.

### B3 — атомарный claim подтверждения — ЗАКРЫТО

- `confirm` делает CAS `preview → purchasing` **до** `start_purchase`; проигравший
  получает «Подтверждение уже обрабатывается»/существующий заказ. Зависший
  pre-claim >120 с безопасно возвращается в preview; `describe`/`cancel` не
  сбрасывают активный claim; ошибка покупки возвращает сеанс в preview.
- Зонд r1 (5 конкурентных confirm с yield внутри `start_purchase`) теперь даёт
  ровно 1 заказ и 1 invoice; тесты
  `test_concurrent_confirm_creates_exactly_one_order`,
  `test_concurrent_cancel_and_describe_do_not_break_claim` проходят.
- Дополнительно закрыты N5 (цена изменилась между preview/confirm → отказ без
  списания) и N3 (expire/purge сеансов).

### Прочие r1-замечания

- Транспорт `handlers/shop_votes.py` покрыт `tests/test_shop_votes_handlers.py`
  (команда, кнопки, poll_answer/closed, reply-продолжение, правило, приоритет
  статуса). Пропагация UNHANDLED подтверждена и тестом.
- v55-guard «v55 без v54» покрыт `test_v55_without_v54_directives_fails_closed`.
- Mini App без reply остаётся gap (нужен серверный candidate/target endpoint) —
  зафиксирован, не считается закрытым.

## 2. Остающаяся блокирующая находка R2-1: resume `effect_pending` не различает
опубликованный и неопубликованный poll

**Ожидаемо** (новая семантика самого кандидата и current_task 15761: «для
проверяемых операций сверять реальное состояние… известный message_id/poll_id»):
job, перезапущенный с durable `effect_pending:<vote>`, должен проверить строку
`shop_votes`: `open`/терминальная → вернуть `pending:<vote>` (публикация уже
состоялась, delivery остаётся за lifecycle); `publishing` → честный
`delivery_unknown`.

**Фактически**: в `services/shop_vote_effects.py` проверка `if resume_cursor: raise
ShopEffectFailed(DELIVERY_UNKNOWN)` стоит **до** `store.find_by_order(...)`. Поэтому
любой resume с `effect_pending:` (в т.ч. когда poll уже опубликован и vote=`open`)
падает в `delivery_unknown`; worker делает `_fail_order(..., refund_attention=True)`.

Зонд на head: publish → `status=executing`, vote=open, `execution_ref=pending:<vote>`;
`task_jobs.requeue(job_id)` + `worker.tick()` (эквивалент рестарта до `finish`) →
`effect:delivery_unknown`, `order=failed`, `financial_state=refund_attention`,
vote остаётся `open`. Тогда lifecycle всё равно финализирует голосование и может
выполнить санкцию, а заказ навсегда остаётся `failed`/attention; при положительном
исходе покупатель получает услугу, но заказ выглядит «не выполнено» и попадает в
ручное внимание (возможен лишний ручной возврат за фактически доставленную услугу).
Тест на этот resume отсутствует (`test_handler_replay_resume_and_authorization_guards`
проверяет только `effect_delivering:`); evidence «effect_pending распознаётся при
рестарте» этому поведению не соответствует.

**Минимальное исправление**: перенести `existing = store.find_by_order(...)` выше
проверки `resume_cursor`; при `resume_cursor.startswith("effect_pending:")`:
`publishing` → `delivery_unknown`, иначе → `pending:<existing.vote_id>`; для
`effect_delivering:`/`effect_started:` оставить прежний отказ. Добавить два теста:
resume pending при vote=`open` (заказ остаётся `executing`, второго poll нет) и
resume pending при vote=`publishing` (`delivery_unknown`, order failed/attention).

## 3. Неблокирующие замечания

- **N1. `refund.state` в `/api/shop/orders` теряет финансовое состояние при
  vote-статусе.** `web/api/shop._order_payload` вычисляет `refund.state` из
  `display_status`; `_order_display_status` возвращает vote-статус раньше
  `refund_pending/attention`. Для отклонённого модерационного заказа
  `financial_state=refund_pending`, но `refund.state="none"`, а `status_label` =
  «Голосование отклонено» без «Возвращаю звёзды». `financial_state` в payload
  остаётся корректным, поэтому UI-срез может показать оба состояния; лучше
  выводить `refund.state` из `financial_state`/`order.refund`, а не из
  display-статуса. Тест на комбинацию vote-status + refund отсутствует.
- **N2. Проигрыш голосования по личности закрывает заказ как `failed`.** По
  current_task 15730/15751 оплата за корректную публикацию; проигрыш сам по себе
  не возвращается, а заказ фактически доставлен публикацией. Сейчас
  `reconcile_orders` делает `mark_failed` (financial `stars_paid`, без возврата);
  пользователь видит «Голосование отклонено» (vote-статус перекрывает), но
  order-статус семантически неверен. Не финансовый дефект; согласовать с
  UI/order-слоем (delivered/closed вместо failed) до релиза.
- **N3. Recovery личности задаёт `role_until = now + duration`.** Если процесс
  лежал часть срока, срок роли продлевается на downtime вместо `applied_at +
  duration`. Не финансовая опасность; поправить при следующем касании.
- **N4. `shop_checkout_sessions` purchasing-строки** не попадают в
  `expire_sessions` (только collecting/preview) и в `purge_sessions` (только
  purchased/cancelled/expired/collecting); зависший purchasing без повторного
  confirm остаётся навсегда. Мелочь retention.
- **N5. Mini App moderation без reply** (r1 N2) не закрыта: нужен серверный
  candidate/target endpoint; UI-срез не может решить это сам.

## 4. Прогоны

- Новые/обновлённые vote-тесты (store+v55 guard, intent, lifecycle, intake,
  effects, handlers): **83 passed**.
- Регрессия: `test_shop_core/enablement/web/durable/image_effect/ui_backend/
  union_grants/database` — **306 passed**; `test_action_runtime_*` (6) — **174
  passed**; `test_action_grants` + `test_action_control_api` — **40 passed, 1
  failed**. Итог **520 passed, 1 failed**: тот же pre-existing base-red
  `test_migration_adds_grants_schema_at_next_free_version` (`assert 55 == 52`;
  на базе `47d399e2` — `assert 53 == 52`). Новых падений нет.
- `compileall` изменённых модулей — OK; импорт `web.app`, `handlers.shop_votes`,
  `ShopVoteLifecycle(Worker)`, констант `effect_pending:`/`pending:` — OK.
- Тесты `handlers` и `test_shop_votes_handlers.py` — 8 новых, проходят.

## 5. Сборка

- `services/shop_catalog.py`: этот кандидат всё ещё содержит hunk r1
  (missing→0, сохранена `FACTORY_STARTER_TIERS`); commercial-кандидат
  `b8aeda00e`/`shop-native-panel` содержит исправленную семантику (без неявной
  лестницы). При сборке взять версию commercial, hunk этого кандидата отбросить;
  тесты `test_missing_price_*`/`factory` — версия commercial.
- `web/app.py`/`web/api/shop.py`: `shop-native-panel` уже содержит те же hunks
  (semantic_intake_required + include_router); конфликта нет, дублей не добавлять.
- `shop-native-panel` включает **старую** версию `shop_vote_lifecycle.py`/
  `shop_votes.py`/`shop_moderation_intake.py` (без r1-исправлений). При сборке
  взять lifecycle/votes/intake/effects/shop_execution/handlers/тесты из этого
  head, а из panel — catalog/UI/panel-файлы. `tests/test_shop_votes_handlers.py`
  в panel отсутствует — приходит из этого кандидата.
- `user_version == 55` в `tests/test_shop_durable.py` (несколько мест) всё ещё
  хардкод; новый store-тест уже использует `max(migration_steps())`. Перебазировать
  на финальную голову (v54/v56/v57) при сборке.
- v55-guard с v54 проверен тестом; при сборке убедиться, что шаг v54 стоит до v55.

## 6. Ограничения

Live Telegram/Stars не выполнялись: `send_poll`/`stopPoll`/`restrict`/`ban`/
`delete` и платежи проверены fake-ботом и реальными SQLite/orders/grants/queue/
worker. Mini App UI/рендер не проверялся (в кандидате нет UI-разметки). Реальная
модерация в тестовом чате и реальный refund остаются для приёмочного среза.

## 7. Вердикт

**NEEDS_FIXES.** B1, B2 (vote-lifecycle), B3 закрыты и подтверждены тестами и
зондами. Остаётся один блокирующий дефект R2-1: durable `effect_pending` при
рестарте job'а трактуется как `delivery_unknown` даже когда poll уже опубликован
(vote=`open`), из-за чего оплаченный заказ уходит в `failed`/`refund_attention`, а
голосование продолжает исполняться; нужна проверка строки голосования до
`resume_cursor` и два теста. Остальные замечания — неблокирующие (§3) и
assembly-заметки (§5).
