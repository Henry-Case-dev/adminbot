# EPIC-LIVING-PERSONALITY §7/§8.1 — независимое ревью r1: moderation + personality_vote executor

Кандидат: ветка `shop-exec-moderation-vote`, база `47d399e2257c8e152bd80a901960d116de2223a0`
(2.58.295, schema v53). Product commit `6959796ad75ff0194ac72d51bc065d8b1499dce5`,
tree `fda2877739bb80df9f7587870c39f079a4037eb3` (совпал при `git rev-parse`).
Evidence-коммит кандидата `dd7bbfb8da826165f733f15b09248cd1eb5d5d31` (docs-only поверх product).
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\epic-living-personality-87cdd6f210cf-e9097db2`.

Ревью независимое: код, контракты и тесты прочитаны в worktree; проверочные прогоны и
ad-hoc зонды выполнены на этом же коммите. Product/tests не изменялись; единственная запись —
этот файл.

## 1. Объём кандидата

`git diff --stat 47d399e2..6959796a` — 22 файла, 6546 insertions, 73 deletions:
`bot.py`, `handlers/shop.py`, `handlers/shop_votes.py` (new), `services/database.py`,
`services/shop_catalog.py`, `services/shop_moderation_intake.py` (new),
`services/shop_moderation_intent.py` (new), `services/shop_vote_effects.py` (new),
`services/shop_vote_lifecycle.py` (new), `services/shop_votes.py` (new),
5 новых test-файлов, 4 изменённых test-файла, `web/api/shop.py`, `web/api/shop_votes.py` (new),
`web/app.py`. Посторонних правок нет: всё перечисленное относится к §7/§8.1 и к
price-semantics (см. §7 ниже).

`bot.py`: регистрация эффектов `MODERATION`/`PERSONALITY_VOTE` в существующем
`ShopEffectRegistry`, единственный дополнительный bounded-цикл `ShopVoteLifecycleWorker`,
`dp.include_router(shop_votes_router)` после `shop_router`, graceful stop в
`_stop_shop_worker` (вызывается из `on_shutdown` через `_safe`). Второго исполнителя
заказов/очереди нет.

## 2. Что проверено и с каким результатом

### 2.1 Семантическая модерация (LLM intent)

- `services/shop_moderation_intent.py`: набор возможностей — `MODERATION_CAPABILITIES`
  (mute/kick/ban/delete_message/delete_new_messages). Классификатора на фразах/regex/
  allowlist нет; `re` используется только для снятия markdown-забора в JSON-ответе.
  `_DEICTIC_TARGETS` и 3-символьное сравнение основ — это только подтверждение того, что
  названный словами адресат совпадает с reply, а не классификация намерения.
- Идентичность цели берётся только из `ReplyTarget` (реальный `reply_to_message.from_user`);
  `target_user_id`/`message_id` из ответа модели не принимаются. `resolve_target` +
  `verify_target` проверяют членство, защиту (creator/administrator, бот, сам покупатель)
  и реальные права бота (`can_restrict_members`, `can_delete_messages`).
- Уточнения запрашиваются только для отсутствующих параметров: target/reply, duration,
  capability, cadence; при неоднозначном имени — «ответьте на сообщение другого участника».
- Предпросмотр содержит действие, @username/имя, срок, фактическую цену, условия,
  правила кворума/большинства/длительности и кнопки «Подтвердить и оплатить» /
  «Изменить действие» / «Отмена»; до confirm заказ/счёт не создаются (тесты и зонд).
- Цена показывается как «Бесплатно» при 0/NULL, иначе N ★.

### 2.2 Нативный опрос

- `send_poll(chat_id, question, ["За","Против"], is_anonymous=False, type="regular",
  allows_multiple_answers=False, open_period=poll_seconds)`.
- Вопрос строится backend'ом из замороженного intent (действие + цель + срок), кворум/
  большинство/длительность и условия вынесены в связанное immutable-сообщение с кнопкой
  отмены.
- Голоса принимаются только для `state=open` по `poll_id`; результат/исполнение — только
  после `stopPoll` или достоверного `closed` update; closed-snapshot fallback реализован.
  Подсчёта реакций нет. Санкция/бан/unban/удаление вызываются только из
  `_execute_approved` после CAS `finalizing→approved`.
- Отмена: `cancel` проверяет `buyer_user_id`; чужие callback получают `not_owner`.
  `cancel_stopped` отменяет предложения в остановленной области.
- Кворум/большинство: уникальные действительные голоса, `valid >= quorum` и `yes > no`,
  дефолты 10 мин / 3 голоса / строгое большинство (совпадают с §7.6/15909).

### 2.3 Personality vote

- Отдельный продукт `personality_vote`, отдельный native poll; персона применяется через
  `services.bot_persona.save_persona(..., expected_updated_at=...)` с baseline для
  восстановления; при конфликте чужой правки роль не перезаписывается
  (`role_restore_conflict`), роль помечается `expired`.
- Проигрыш корректно опубликованного голосования по личности не возвращает оплату
  (`COLLECTIVE_VOTE_LOST` → no refund), что соответствует current_task §8.1/15938;
  техническая недоставка/активация возвращает (`ACTIVATION_FAILED`).
- Финансовое состояние отдельное от модерации (модерация: полный возврат при
  `MODERATION_VOTE_NOT_PASSED`).

### 2.4 Изоляция пользователя и цена

- `shop_checkout_sessions` принадлежит паре `(user_id, chat_id)`; `_load_session`
  проверяет оба; confirm/cancel/edit чужого сеанса → not_owner/None. Веб-эндпоинты
  берут пользователя из подписанного `initData` (`get_tma_user`) и `X-Chat-Id`;
  `context_for_offer` проверяет реальное членство покупателя в чате (access snapshot).
- Цена: `services/shop_catalog.py` переводит отсутствующую цену в `CONFIGURED/0`;
  явный 0 остаётся 0; сохранённые ненулевые цены не меняются; `INVALID_PRICE` остаётся
  ошибкой конфигурации. Бесплатный путь идёт через `authorize_free` → реальные
  grants/queue/worker без invoice, Stars и `SHOP_PAYLOAD_SECRET`; проверено тестами
  `test_free_moderation_checkout_needs_no_invoice_or_secret`,
  `test_free_moderation_order_needs_no_invoice_or_secret` и зондом исполнения.
  Платный путь ≥1 ★ создаёт существующий Stars invoice.

### 2.5 Миграция v55

- 5 таблиц (`shop_votes`, `shop_vote_ballots`, `shop_vote_events`,
  `shop_moderation_rules`, `shop_checkout_sessions`) + 10 индексов; DDL additive
  `CREATE ... IF NOT EXISTS`; v52/v53 не изменены.
- `MigrationStep(55, "shop_votes_v55")` после v53; guard
  `_guard_shop_votes_requires_directives` fail-closed, если в сборке есть v54-модуль, а
  его таблицы нет. Повторный `initialize()` — no-op, данные сохраняются
  (`test_v53_database_applies_v55_once_and_restart_is_noop`).
- Порядок сборки v54 → v55 → v56 → v57: кандидат вставляет только v55; v54 должен быть
  вставлен релизным сборщиком до него (см. §5).

## 3. Прогоны (воспроизведено независимо)

Интерпретатор: `C:\Code\Python\adminbot\.venv\Scripts\python.exe`.

- Новые тесты: `test_shop_vote_store.py`, `test_shop_moderation_intent.py`,
  `test_shop_vote_lifecycle.py`, `test_shop_moderation_intake.py`,
  `test_shop_vote_effects.py` — **58 passed**.
- Веточный набор: `test_shop_core`, `test_shop_enablement`, `test_shop_web`,
  `test_shop_durable`, `test_shop_image_effect`, `test_shop_ui_backend`,
  `test_shop_union_grants`, `test_database` — **306 passed**;
  `test_action_runtime_*` (6 файлов) — **174 passed**. Итого **480 passed**.
- `test_action_grants.py` + `test_action_control_api.py` — **40 passed, 1 failed**:
  `test_migration_adds_grants_schema_at_next_free_version` (`assert 55 == 52`). Это
  pre-existing base-red: на базе `47d399e2` тот же тест падает `assert 53 == 52`
  (проверено запуском в отдельном worktree на базе). К кандидату отношения не имеет.
- `compileall` изменённых модулей — OK; импорт `web.app.create_app`,
  `services.database.DatabaseService`, `handlers.shop_votes` — OK.
- Статически проверена пропагация aiogram: обработчик, вернувший `UNHANDLED`, не
  останавливает следующие роутеры (installed `aiogram/dispatcher/router.py:196-202`).

## 4. Находки

### Блокирующие

**B1. Модерационный заказ помечается `DELIVERED` при публикации опроса, а не после
исполнения санкции.**
Ожидаемо (current_task.md:15730): «Для модерации доставка = одобренное и реально
выполненное действие либо корректно отработавшее временное правило, а не сам факт
публикации опроса». Фактически: `services/shop_vote_effects.py` возвращает `vote:{id}`
сразу после `send_poll`, а `services/shop_execution.py` (`_confirm_delivery`) переводит
заказ в `DELIVERED`; `_apply_moderation`/`_apply_personality` меняют только строку
`shop_votes` и никогда не вызывают `OrderService.mark_delivered`/иной переход заказа.
Следствия: после публикации заказ уже `delivered` (в веб-витрине `_order_display_status`
показывает «Оплачено», а не «Ожидается голосование»); после успешной санкции заказ
никогда не показывает «Выполнено»; на `DELIVERED`-заказе не срабатывает
`mark_refund_attention` (см. N1).
Зонд: публикация через реальный worker → `status=delivered`, затем успешное голосование —
заказ остаётся `delivered`, финансовое состояние `stars_paid` (счётчик исполнения не
меняется).
Требуется: публикация = `poll_open`/ожидание голосования; `DELIVERED` только после
успешного исполнения (для `delete_new_messages` — после активации правила), через
существующий `OrderService.mark_delivered`; для `personality_vote` доставка при
публикации соответствует контракту и остаётся как есть. Добавить тест на
`published → executed` и на статус в `/api/shop/orders`.

**B2. Нет восстановления голосования, застрявшего в `finalizing`/`approved` после
рестарта.**
Ожидаемо (current_task.md:15911): «Для решения, достоверно принятого вовремя, но
потерянного перед выполнением, применять recovery только в заранее объявленном
актуальном окне; затем отмена/возврат, без неожиданной санкции спустя сутки».
Фактически: `_finalize` делает CAS `open→finalizing` до сетевого `stopPoll`, затем
`finalizing→approved` до исполнения; `ShopVoteLifecycleWorker.tick` обрабатывает только
`due()` (state=`open`), `publishing_stale` и сроки ролей/правил. Состояния `finalizing`
и `approved` не имеют ни одного recovery-прохода.
Зонд: после публикации вручную перевести голосование в `finalizing` → `tick()` ничего не
делает; в `approved` → `tick()` ничего не делает. Заказ остаётся `delivered`,
`financial_state=stars_paid`, outbox пуст, refund нет. Покупатель навсегда видит
«Идёт голосование»/«Голосование прошло, выполняю действие», санкция не применена,
деньги не возвращены, ручной attention-маркер не выставлен.
Требуется: bounded-loop должен возобновлять `finalizing` (идемпотентный stopPoll/tally)
и `approved` (идемпотентное исполнение либо, если доставку доказать нельзя, честный
`failed` + refund/attention в объявленном окне). CAS и защита от повторной санкции
обязательны. Добавить тест restart-replay для обоих состояний.

**B3. Повторное/параллельное подтверждение создаёт второй заказ и второй счёт.**
Ожидаемо (owner UI contract §23: «Предотвращать повторное оформление и списание при
многократном нажатии»; current_task.md:15715/15734): повторный клик идемпотентен.
Фактически: `ShopModerationIntake.confirm` читает сеанс, проверяет `state=preview`,
затем `await start_purchase(...)` и только после этого делает
`update_session(state=purchased, expected_state=preview)`; результат CAS игнорируется,
предварительного claim нет, idempotency key сеанса в `start_purchase` не передаётся.
Тест проверяет только последовательный повтор (после обновления состояния).
Зонд: два `confirm` в `asyncio.gather` с реалистичным yield внутри `start_purchase`
(50 мс, как aiosqlite/отправка invoice) → **2 заказа `awaiting_payment` и 2 invoice** для
одного preview-сеанса. В Telegram двойной тап по inline-кнопке и повторный POST
`/api/shop/confirm` дают тот же эффект. Возможны двойное списание (если оплатят оба
счёта) и два опроса.
Требуется: CAS-claim сеанса до создания покупки (например `preview→confirming` с
`expected_state=preview`), либо идемпотентный ключ сеанса в `start_purchase`/`create_draft`;
проигравший вызов обязан вернуть существующий заказ, не создавать новый. Тест на
параллельный confirm/cancel.

### Неблокирующие (в бэклог/к исправлению вместе с B1)

**N1. `mark_refund_attention` не принимает `DELIVERED`.**
`services/shop_orders.py:1085-1087` разрешает attention только для PAID/EXECUTING/FAILED.
После публикации заказ `delivered`, поэтому `cancel_stopped` (admin emergency stop)
пишет ledger-запись `REFUND_ATTENTION`, но `mark_refund_attention` падает
`RefundNotAllowed(status_delivered)`; исключение проглатывается на WARNING.
Зонд: emergency stop опубликованного голосования → голос `cancelled`, grant revoked,
заказ `delivered`/`stars_paid`, `refund=None`, outbox пуст. Ожидаемый пользовательский
статус «Проверяю состояние платежа» не выставляется. Исправление B1 (заказ не
`delivered` до исполнения) устраняет причину; иначе нужен явный attention-переход для
DELIVERED.

**N2. Mini App не может выбрать цель модерации.**
`/api/shop/describe` не принимает серверно проверяемую цель, а intake требует reply;
в Mini App reply-контекста нет, поэтому карточка «Управление чатом» в Mini App
(owner UI contract §7.1/§12) не может дойти до preview: пользователь получает
«ответьте на сообщение участника» без возможности это сделать. UI-срез не сможет
закрыть это без нового серверного endpoint (список кандидатов/выбор цели с проверкой
членства через `verify_target`). Не считать Mini App-модерацию готовой.

**N3. `shop_checkout_sessions` не чистится.** `expired_sessions()` есть, но не
используется ни воркером, ни миграцией; каждая попытка `/shop` оставляет строку с
текстом предложения навсегда. Рост БД без retention.

**N4. `quote.terms["vote_policy"]` для модерации противоречит фактическому возврату.**
`services/shop_catalog.py:981` пишет
`vote_loss_or_no_quorum_no_refund_after_publication` и для `moderation`, тогда как
предпросмотр и `_reject` обещают полный возврат при непрошедшем голосовании. Поле нигде
не читается кодом, но замороженные «существенные условия» не должны противоречить
поведению.

**N5. Цена может измениться между preview и confirm без повторного подтверждения.**
`confirm` пересчитывает offer и создаёт покупку по новой цене, не сравнивая с
`session.preview.price_xtr`; owner contract 15725 требует нового подтверждения при
изменении цены/условий. Окно — TTL сеанса (15 мин).

**N6. Нет тестов Telegram-поверхности.** `handlers/shop_votes.py` (callback ownership,
`poll_answer`/`poll` routing, `/shop` alias, catch-all → UNHANDLED) не покрыт ни одним
тестом. Пропагация проверена статически по исходникам aiogram, но регрессия здесь
затронет все сообщения бота.

## 5. Пересечения и точное разрешение сборки

- `services/shop_catalog.py` также изменён commercial-кандидатом `582e958f5a`
  (authoritative price semantics; ветка `shop-exec-image-credits`, входит в
  `shop-native-panel` merge `90a30079a`). Там `effective()` уже реализует NULL→free
  (строки 852-856) и **убирает** неявную `FACTORY_STARTER_TIERS`-лестницу, тогда как
  этот кандидат оставляет лестницу и добавляет только `else` (missing→0). Это не
  идентичные изменения. Разрешение: взять `effective()`/price-семантику из `582e958f5a`
  целиком, hunk этого кандидата в `shop_catalog.py` отбросить; тесты
  `test_missing_price_*`/`test_factory_starter_tiers_*` — версия commercial-кандидата
  (`test_no_implicit_factory_tiers_null_price_is_free`), дубль этого кандидата удалить.
  Функциональной зависимости модерации от стартовой лестницы нет.
- `web/app.py` и `web/api/shop.py`: `shop-native-panel` их не меняет (diff пуст), поэтому
  конфликта нет; блок `semantic_intake_required` и `include_router(shop_votes_router)`
  сохранить.
- Точные проверки головы схемы (`test_shop_durable` ожидает `user_version == 55`,
  `test_shop_vote_store` — `SHOP_VOTES_SCHEMA_VERSION`) придётся перебазировать на
  финальную голову сборки (v56/v57); это не поведенческий дефект.
- v55-guard `_guard_shop_votes_requires_directives` не покрыт тестом; при сборке с v54
  проверить, что шаг v54 идёт до v55 и что guard срабатывает на БД с v55 без таблиц v54.

## 6. Ограничения проверки (честно)

- Live Telegram не выполнялся: `send_poll`/`stopPoll`/`restrict_chat_member`/
  `ban_chat_member`/`delete_message` проверены только fake-ботом и реальными
  SQLite/grants/queue/worker; реальная санкция и реальный Stars-платёж не проверены.
- Mini App UI не проверялся (в кандидате нет UI-разметки; только API). Render/Playwright/
  Browser Use относятся к UI-срезу. Модерация в Mini App без reply — см. N2.
- JS-ветка «Цена не задана» (`tests/js/shop_ui_test.js`) не менялась и не запускалась;
  после price-semantics она становится недостижимой для отсутствующей цены (бэкенд
  отдаёт `configured/0`). Это работа UI-среза.
- `FACTORY_STARTER_TIERS` не трогался (это commercial-кандидат); фактические цены
  personality/avatar в union определяются им.

## 7. Вердикт

**NEEDS_FIXES.** Блокируют: B1 (доставка модерации привязана к публикации, а не к
исполнению), B2 (нет recovery `finalizing`/`approved` после рестарта — оплаченное
голосование навсегда зависает без санкции и возврата), B3 (параллельный/повторный
confirm создаёт второй заказ и второй счёт). Остальное — неблокирующие замечания и
точные разрешения сборки из §5.

Оракул тестов на заявленные инварианты в целом независим (реальные SQLite/order/ledger/
grants/worker, fake только Telegram/LLM), но не покрывает три блокирующих сценария,
поэтому зелёные 480/58 не являются основанием для APPROVED.
