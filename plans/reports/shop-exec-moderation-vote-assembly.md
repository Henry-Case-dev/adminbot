# EPIC-LIVING-PERSONALITY §7/§8.1 — исполнители модерации и решения конфы

Ветка: `shop-exec-moderation-vote`, база `47d399e2257c8e152bd80a901960d116de2223a0`
(production 2.58.295, schema v53). Работа не пушится и не деплоится.

- Product commit: `6959796ad75ff0194ac72d51bc065d8b1499dce5`
  (tree `fda2877739bb80df9f7587870c39f079a4037eb3`).
- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\epic-living-personality-87cdd6f210cf-e9097db2`.
- Evidence commit: этот документ (отдельный docs-коммит поверх product).

## 1. Что реализовано

### 1.1 Семантический ввод (§7.1, owner correction 2026-12-04)

- `services/shop_moderation_intent.py` — LLM выбирает одну зарегистрированную
  moderation capability и аргументы из свободного текста. Таблицы фраз,
  regex-классификатора и списка ключевых слов нет; набор возможностей —
  `MODERATION_CAPABILITIES` (mute/kick/ban/delete_message/delete_new_messages).
- Личность цели никогда не выводится из текста: источник — reply на сообщение
  участника (`ReplyTarget`), проверенный сервером. Модель может назвать цель
  словами, но не является источником `user_id`/`message_id`.
- `services/shop_moderation_intake.py` — durable сеанс
  (`shop_checkout_sessions`): свободный текст → уточнения только по реально
  недостающим параметрам → предпросмотр → подтверждение/изменение/отмена.
  Сеанс привязан к паре `(user_id, chat_id)`; чужой пользователь не может
  прочитать, подтвердить, изменить или отменить сеанс.
- Ручная форма `/shop checkout` с `mute/kick/delete_message`, `user_id` и
  `message_id` заменена: `web/api/shop.py` для moderation/personality_vote
  отвечает `semantic_intake_required` и не создаёт заказ.

### 1.2 Предпросмотр и нативное голосование (§7.2–§7.3)

- Предпросмотр: действие, участник (@username), срок/частота, фактическая
  цена, условия («только при положительном результате», возврат при
  отклонении модерации), правила кворума/большинства/длительности, кнопки
  «Подтвердить и оплатить» / «Изменить действие» / «Отмена».
- Заголовок опроса строится backend'ом из проверенного контракта:
  действие + цель + срок; варианты «За»/«Против»; `is_anonymous=False`;
  `type=regular`; `allows_multiple_answers=False`; `open_period` из политики.
- Связанное immutable сообщение содержит полные условия, кворум, открытость
  голосования и кнопку «Отменить предложение». Кнопки «За/Против» вместо
  нативного опроса не используются; подсчёт реакций не применяется.
- Результат и факт исполнения показываются только после достоверного
  `stopPoll`/closed update и подтверждённого Telegram-эффекта.

### 1.3 Жизненный цикл, деньги и безопасность (§7.4–§7.6)

- `services/shop_vote_lifecycle.py`: durable `shop_votes` + `shop_vote_ballots`
  + `shop_vote_events`; CAS-переходы `publishing→open→finalizing→approved→
  executed|failed|rejected|cancelled|expired`.
- Перед исполнением: `managed_action_gate` (включая emergency stop),
  `consume_for_action` для отдельного action-key, повторная проверка
  членства/защиты цели/прав бота. Отказ → честный `failed` + возврат.
- Отклонение/нет кворума/неизвестный результат/недоступный опрос — действие
  не исполняется; модерация возвращает оплату, проигрыш голосования по
  личности не возвращается (§8.1).
- Отмена покупателем до финализации: CAS `cancelled`, отзыв grant,
  stop/delete poll, полный возврат. Другой участник отменить не может.
- Emergency stop: `cancel_stopped` деактивирует открытые предложения,
  финансовый исход — `refund_attention` (ручная сверка), а не автоматический
  возврат за возможно оказанную услугу.
- Очистка: итог/состояние фиксируются до удаления; `message not found`
  считается завершённой очисткой только при достоверной identity; причина
  сбоя пишется в `shop_vote_events`.
- Публичный короткий итог публикуется после финализации: «Голосование прошло.
  Действие выполнено», «Голосование не прошло: N за, M против. Действие не
  выполнено. Оплата возвращается» (для личности — «оплата не возвращается»),
  либо честное «действие не выполнено» при техническом сбое.
- Восстановление состояния сеанса учитывает сам опрос: «Идёт голосование»,
  «Голосование отклонено», «Выполнено», «Отменено», финансовый суффикс
  («Возвращаю звёзды», «Звёзды возвращены», «Проверяю состояние платежа»).
- Длительное правило «удалять каждое N-е новое сообщение» — durable
  `shop_moderation_rules` + событийный хук; альбом/дубликат update не
  считается дважды, прошлая история не затрагивается.

### 1.4 Коллективная личность (§8.1)

- `personality_vote` — отдельный нативный опрос; не смешивается с персональной
  покупкой личности.
- Применение — существующий путь `services.bot_persona.save_persona`
  (per-chat `system_prompt_overrides`), не второй store. Baseline и
  optimistic-токен сохраняются; по истечении срока восстанавливается ровно
  своё изменение, чужая более новая правка не перезаписывается
  (`role_restore_conflict`).

### 1.5 Schema v55

- `services/shop_votes.py`: `shop_votes`, `shop_vote_ballots`,
  `shop_vote_events`, `shop_moderation_rules`, `shop_checkout_sessions` +
  индексы. Аддитивно, `CREATE ... IF NOT EXISTS`, v52/v53 не меняются.
- `services/database.py`: `MigrationStep(55, "shop_votes_v55")` после v53.
  v54 (директивы) вставляет сборщик релиза ДО v55; добавлен fail-closed guard
  `_guard_shop_votes_requires_directives` (инертен, пока модуля v54 нет).

### 1.6 Ценовая семантика (owner 2026-12-04 §1)

- `services/shop_catalog.py`: отсутствующая цена = бесплатно (`CONFIGURED`, 0),
  а не `PRICE_MISSING`. Явный 0 остаётся 0; сохранённые ненулевые цены не
  меняются; `INVALID_PRICE` остаётся ошибкой конфигурации.
- Бесплатная модерация/личность проходит тот же grant/очередь/исполнитель без
  invoice, Stars и `SHOP_PAYLOAD_SECRET`. Текст предпросмотра — «Бесплатно».

## 2. Точки интеграции

- `bot.py`: регистрация двух эффектов в существующем реестре, один
  bounded-цикл `ShopVoteLifecycleWorker`, роутер `handlers/shop_votes.py`,
  graceful stop в `_stop_shop_worker`. Изменения помечены блоком
  `§7/§8.1`.
- `handlers/shop.py`: `/shop buy moderation|решение <текст>` уходит в
  семантический intake; остальные товары — прежний путь.
- `web/app.py` + `web/api/shop_votes.py`: `POST /api/shop/describe`,
  `/confirm`, `/cancel`, `GET /api/shop/session/{id}` для Mini App.
- Возвраты — существующий `OrderService` + ledger/refund-outbox
  (`decide_refund`), без второго платёжного контура.

## 3. Ограничения и честные замечания

- **Живой Telegram E2E не выполнялся** (задача без live-send): опросы,
  голоса, stopPoll и модерационные вызовы проверены fake-ботом на реальном
  SQLite/grant/worker-контуре. Реальные `send_poll`, `stop_poll`,
  `restrict_chat_member`, `ban_chat_member`, `delete_message` не вызывались.
- **Mini App модерация**: веб-эндпоинт `describe` для moderation без reply
  вернёт уточнение «ответьте на сообщение участника» — WebApp не передаёт
  reply-контекст. Полный семантический путь модерации — в чате; для Mini App
  нужен серверно проверенный список кандидатов (UI-срез) либо переход в чат.
  Личность (`personality_vote`) полностью работает и через веб-эндпоинт.
- **Заводская лестница цен** personality/avatar (`FACTORY_STARTER_TIERS`)
  остаётся: их владельцы должны согласовать её с §1 (отсутствие цены =
  бесплатно). В этом срезе изменены только товары без лестницы.
- `PRICE_MISSING` оставлен в enum для обратной совместимости, но больше не
  производится каталогом.
- Платёжный слой для бесплатной покупки не требовал правок: `start_purchase`
  → `authorize_free` → grant/queue без invoice и секрета. Проверено тестом.

## 4. Применение UI-контракта владельца (2026-12-04)

- **§7.1** «Управление чатом»: единственный ввод — свободный текст; LLM
  определяет намерение/цель/срок/параметры; ручных полей
  mute/kick/delete_message и числовых id нет (старая форма `/checkout`
  отвечает `semantic_intake_required`). Если цель не подтверждена reply,
  бот просит ответить на сообщение участника — без угадывания по имени.
- **§7.2** предпросмотр: действие, участник (@username), срок, фактическая
  цена, условия (исполнение только после положительного голосования; возврат
  при отклонении модерации) и кнопки «Подтвердить и оплатить» / «Изменить
  действие» / «Отмена». Платёж не создаётся до разрешения обязательных
  параметров и проверки исполнителя.
- **§7.3** нативный опрос: заголовок = действие + цель + срок, варианты
  «За»/«Против», утверждённые кворум/большинство/длительность, отмена только
  инициатором, итог и исполнение показываются после подтверждения Telegram;
  подсчёт реакций не используется.
- **§8** «Решение конфы»: отдельный опрос, отдельный предпросмотр (личность,
  область, срок, цена, правила), отдельный финансовый исход (проигрыш не
  возвращается); не смешивается с персональной покупкой личности.
- **§11** финансовые состояния: «Ожидаю оплату», «Оплачено», «Идёт
  голосование», «Выполнено», «Отменено», «Звёзды возвращены», «Проверяю
  состояние платежа»; технические reason codes остаются в админской
  диагностике (`shop_vote_events`), не в пользовательском тексте.
- **§22** микрокопирайтинг: пользовательские ответы на русском, без
  «executor unavailable»/«price missing» и без внутренних scope/ACL-терминов.
- **§23** состояния: восстановление сеанса (`GET /api/shop/session/{id}`)
  возвращает фактическое состояние заказа/сеанса, повторное подтверждение не
  создаёт вторую покупку (сеанс переходит в `purchased`), ошибка не стирает
  уже введённое описание.

## 5. Ценовая семантика (owner 2026-12-04 §1-§2)

- Каталог: отсутствующая цена = бесплатно (`configured`, 0); явный 0 = 0;
  сохранённые ненулевые цены не изменяются; `invalid` остаётся ошибкой.
- Бесплатная модерация/личность проходит тот же grant → `task_jobs` →
  worker → опрос без invoice, Stars и `SHOP_PAYLOAD_SECRET` (проверено
  `test_free_moderation_order_needs_no_invoice_or_secret` и
  `test_free_moderation_checkout_needs_no_invoice_or_secret`).
- Платёжный слой не потребовал правок: `start_purchase` → `authorize_free`
  → `_enqueue_after_paid` → grant/queue. Для платных заказов действует
  прежний `create_invoice`/pre-checkout/successful_payment.
- Обновлены устаревшие проверки прежней семантики: `test_shop_core`,
  `test_shop_web`, `test_shop_enablement`, `test_shop_durable`
  (MISSING → CONFIGURED 0).
- Заводская лестница `FACTORY_STARTER_TIERS` для personality/avatar не
  тронута (зона их владельцев); UI-тест `tests/js/shop_ui_test.js` всё ещё
  содержит ветку «Цена не задана» — сервер её больше не присылает, ветку
  должен убрать UI-срез.

## 6. Тесты

Новые (58): `test_shop_vote_store.py` (4), `test_shop_moderation_intent.py`
(16), `test_shop_vote_lifecycle.py` (20), `test_shop_moderation_intake.py`
(12), `test_shop_vote_effects.py` (6). Покрыто: публикация/идемпотентность/
дубликаты, положительный результат → mute, отказ/нет кворума/неизвестный
итог/недоступный опрос → без исполнения, возврат модерации и отсутствие
возврата личности, отмена покупателем и запрет чужой отмены, emergency stop,
restart-replay, closed update без stopPoll, срок роли и конфликт восстановления,
публичный итог голосования и исполнения, восстановление фактического состояния
сеанса, семантический ввод/уточнения/предпросмотр/подтверждение/изменение/отмена,
привязка сеанса к пользователю и чату, бесплатная покупка без invoice/секрета,
реальный worker + реальные grants v52, v53→v55 миграция и no-op рестарта.

Регрессия (ветка): 480 passed — shop_core/enablement/web/durable/
image_effect/ui_backend/union_grants + action_runtime_* + test_database.
Отдельно action_grants/action_control: 121 passed, 1 pre-existing base-red
(`test_migration_adds_grants_schema_at_next_free_version` — на базе
`47d399e2` падает `53 == 52`; не связан с этим срезом).
База `47d399e2` (тот же набор shop+grants): 248 passed, 1 failed — тот же
base-red. Новых падений нет.

## 7. Исправления по ревью r1 (NEEDS_FIXES)

### B1 — delivery = фактическое действие, не публикация опроса

- `services.shop_execution`: контракт «принято, доставка позже» — handler
  возвращает `pending:<ref>`, worker сохраняет durable cursor
  `effect_pending:<ref>` и `execution_ref`, завершает job как
  `effect_pending`, но НЕ вызывает `mark_delivered` и не пишет delivery hold;
  `effect_pending` распознаётся при рестарте (повторный send запрещён).
- `sweep_executing` получил `pending_guard`: заказ с незавершённым опросом не
  считается orphan'ом (в bot.py guard = `has_pending_vote`).
- `_complete_delivery` подтверждает delivery только после подтверждённого
  Telegram-действия (mute/kick/ban/delete/rule/persona). Публикация оставляет
  заказ `executing`; витрина показывает «Идёт голосование»
  (`vote_status_for_order`), после действия — «Выполнено».
- Отклонение/неизвестный итог/недоступный опрос → `rejected` + возврат
  (модерация) или без возврата (личность); заказ не остаётся «Оплачено».

### B2 — recovery после рестарта

- `recover_stale()` в каждом tick: `finalizing` → повтор stop/tally;
  `approved` → повтор исполнения в окне `EXECUTION_WINDOW_SECONDS=900`, после
  окна — `failed` + возврат; `executing` → без слепого повтора: доказанное
  применение личности завершается, иначе `failed` + `refund_attention`
  (`outcome_unknown`). Один сбойный голос не обрывает recovery остальных.
- `reconcile_orders()` доводит терминальные голосования: executed → delivery,
  rejected/failed/cancelled → возврат/закрытие, чтобы оплаченный заказ не
  завис в `executing`. Источник — реально `executing` заказы, а не общий список
  терминальных голосов: старые закрытые заказы не вытесняют новый зависший.
- `pending_guard` (`has_pending_vote`) удерживает orphan-sweep не только для
  активного опроса, но и для терминального голоса, чей delivery/возврат ещё не
  подтверждён; после расчёта заказ уже не `executing` и sweep его не трогает.
- Перед внешним эффектом durable marker `executing` (CAS approved→executing),
  поэтому рестарт между вызовом и записью не повторяет санкцию вслепую. Baseline
  личности сохраняется до apply; при восстановлении доказанного применения
  `applied_token` берётся из текущей ревизии, чтобы `expire_roles` мог безопасно
  вернуть прежнюю личность.

### B3 — идемпотентность подтверждения

- `confirm` делает атомарный CAS `preview → purchasing` до
  `start_purchase`; конкурентные подтверждения создают ровно один заказ/счёт.
  Проигравшие получают «Подтверждение уже обрабатывается» или существующий
  заказ. Зависший pre-claim (>120 с без заказа) и ошибка покупки возвращают
  сеанс в preview.
- Пока claim активен, параллельные `describe`/`cancel` не сбрасывают его в
  preview и не создают второй заказ.
- Тест: 5 параллельных `confirm` с реальным yield внутри `start_purchase` →
  один заказ и один invoice; параллельные cancel/describe не ломают claim.

### Прочее (non-blocking)

- `expire_sessions`/`purge_sessions`: просроченные сеансы закрываются,
  терминальные старше 30 дней удаляются (worker tick), с bounded LIMIT.
- Guard изменения цены между preview и confirm: покупка не создаётся,
  пользователь видит «Цена изменилась…».
- Тесты транспорта `handlers/shop_votes.py` (команда, кнопки, poll_answer,
  closed update, reply-продолжение, правило удаления) и приоритет
  `vote_status_for_order` в `/api/shop/orders`.
- Тест fail-closed guard «v55 без v54»; version-пины выводятся из
  `max(migration_steps())`, чтобы пережить вставку v54 при сборке.
- Mini App moderation без reply: `describe` возвращает уточнение «ответьте на
  сообщение участника» — нужен серверный candidate/target endpoint UI-слоя;
  зафиксировано как gap.

### Тесты после исправлений

- Новые/обновлённые (store+v55 guard, intent, lifecycle с
  recovery/delivery/guard, intake с concurrency/price/cleanup, effects с
  pending, handlers): **83 passed**.
- Регрессия (shop core/enablement/web/durable/image/ui/union, database,
  action_runtime ×6, action_grants, action_control): **520 passed, 1 failed** —
  тот же pre-existing base-red `assert 55 == 52` в
  `test_migration_adds_grants_schema_at_next_free_version`; новых падений нет.
- `compileall` изменённых модулей и импорт `web.app`, `handlers.shop_votes`,
  `services.shop_vote_lifecycle` — OK.

### Финальный кандидат исправлений

- Product commits: `1a0f8cd9ee79a1073ede72851f37df96d795c6ae`
  (`fix(shop): vote delivery after action, restart recovery, confirm claim`)
  + `3a9e4aa90bb50d8228e495b309e1bf99d4de69ac`
  (`fix(shop): handle claim progression during stale-confirm reset`)
  + `d014033e42b8c1e294afed548bc6ad3acf8a3adf`
  (`fix(shop): settle expired role with undelivered order`);
  final product head `d014033e42b8c1e294afed548bc6ad3acf8a3adf`.
- Evidence (этот файл) — отдельный docs-коммит поверх product.
- Live Telegram (реальный send_poll/stopPoll/restrict/ban/delete, реальные
  Stars) не выполнялся: проверено fake-ботом + реальными SQLite/orders/grants/
  queue/worker. Mini App UI и Live-модерация остаются для UI/приёмочного среза.
