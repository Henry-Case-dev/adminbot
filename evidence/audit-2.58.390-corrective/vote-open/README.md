# Audit 2.58.390 corrective · public vote opening and source topic

Задача: `AUDIT-390-VOTE-OPEN` (аудит владельца 2026-12-25 §2).
Ветка: `audit-390-vote-open`, база `1ceaeb57a`.
Product/tests candidate: `5c5ef1a2ea735964ffa4274313dd9a561b1122bd`.
Production не менялся, не разворачивался; реальный Telegram и платные
провайдеры не вызывались. `visual_scope`: `["Telegram group public vote opening,
terms, and result messages"]`.

## Что исправлено

- Существующий публичный блок условий при открытии теперь получает конкретного
  инициатора из сохранённых доверенных данных заказа/намерения
  (`buyer_user_id`/`initiator_user_id`), а не из текста. Дополнительное
  уведомление не создаётся: блок остаётся один.
- Исходная тема форума (`message_thread_id`) проходит из заказа/намерения в
  `send_poll`, сообщение условий (`_send_control`), персональные/owner-карточки
  и итоговое сообщение. При потере reply-цели результат остаётся в исходной
  теме явным `message_thread_id`, без молчаливого перехода в другую тему/чат.
- Персональные кнопки и оплата остаются у инициатора в его теме; ЛС сохранён как
  технический резерв оплаты.
- Затронуты: `services/shop_vote_lifecycle.py`,
  `services/shop_moderation_intent.py`, `services/shop_vote_effects.py`,
  `services/shop_moderation_intake.py`. Симулятор дополнен записью темы/reply:
  `tests/support/vote_simulation.py`, `tests/support/virtual_semantic.py`.
  Промпты, личность, тарифы, настройки, PERMsoc и `AGENTS.md` не менялись.

## Воспроизведение до/после

Команда: естественное сообщение обычного участника в теме 7 без reply и без
`/shop` — «Бот, кикни @u101», подтверждение персональной карточки, worker,
2 голоса «За», финализация. Внешний LLM-ответ заморожен, транспорт
симулирован, необязательная реплика модели отключена.

До исправления (`1ceaeb57a`):

- quote заказа уже содержит `params.thread_id = 7`, но poll request:
  `message_thread_id: None`.
- публичные условия: `(None, 'Бесплатно. Одобрено, если «За» больше «Против».')`
  — без имени инициатора и без темы.
- результат: `THREAD None`, хотя в тексте есть `Инициатор: Иван (#500)`.

После исправления (`5c5ef1a2e`):

- poll request: `message_thread_id: 7`, `disable_notification: True`.
- публичные условия в теме 7:
  `Инициатор: Иван (#500)\n\nБесплатно. Одобрено, если «За» больше «Против».`
- результат в теме 7:
  `Голосование прошло: 2 за, 0 против. Действие выполнено.`
  с `Инициатор: Иван (#500)`, `Цель: Test1 (#101)`, `Действие: Кик`,
  `Голосование: 2 за, 0 против`.
- durable result: `approved=True, yes=2, no=0, effect_state=applied`,
  `effect_ref=kick:101`, один бан цели.

## Добавленные проверки

`tests/test_audit_390_vote_open_2026_12_25.py` — 6 тестов:

1. Естественный бесплатный кик: персональная карточка только инициатору (чужой
   confirm отклонён), наблюдатель без личного окна, одно публичное открытие с
   инициатором и темой, одобрение, публичный факт результата, идемпотентный
   replay подтверждения/worker/worker голосования без дублей открытия,
   результата, кика и разбана.
2. Отклонение голосования: `VOTE_REJECTED`, публичный факт
   `Голосование не прошло: 0 за, 2 против. Действие не выполнено.` с
   инициатором/целью/действием в теме 7, бана нет, заказ отменён.
3. Сбой исполнения (`bot_can_restrict=False`): `VOTE_FAILED`,
   `bot_cannot_restrict`, публичный факт
   `Голосование прошло: 2 за, 0 против. Действие не применено.` с
   инициатором/целью/действием в теме 7, бана/разбана нет, заказ отменён,
   повтор worker не дублирует результат.
4. Платный предпросмотр: кнопка `Оплатить 1 ★` только у инициатора в теме 7,
   счёт уходит в ЛС инициатора, публичных сообщений и личного окна наблюдателя
   нет; тема сохраняется в params заказа.
5. Потеря reply-цели результата: первая отправка с reply падает, fallback
   остаётся в теме 7 через явный `message_thread_id`, событие
   `public_result_reply_lost` записано, эффект применён один раз.
6. Голосование за личность: тема 11 проходит в intent/poll/условия/результат,
   инициатор виден; контракт owner-confirmation без инициатора сохранён, при
   передаче инициатора имя добавляется в тот же блок.

## Команды и результаты

```bash
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_audit_390_vote_open_2026_12_25.py \
  tests/test_shop_vote_lifecycle.py \
  tests/test_shop_moderation_intake.py \
  tests/test_shop_moderation_intent.py \
  tests/test_shop_vote_result_delivery.py \
  tests/test_shop_single_rule_votes.py \
  tests/test_p0_hotfix_integration_2026_12_24.py \
  tests/test_shop_ux_copy_correction_01.py \
  tests/test_p0_free_pricing_2026_12_24.py \
  tests/test_p0_group_delivery_2026_12_24.py \
  tests/test_shop_private_windows_2026_12_23.py \
  tests/test_p0_vote_selfclose_outcome_fix_01.py \
  tests/test_p0_vote_integrity_audit_01.py
```

Результат: **359 passed**, 2 warnings, exit 0 (44.71s).
`py_compile` затронутых файлов: exit 0; `git diff --check`: exit 0.

Проверка симулятора и соседнего law13-сценария:

```bash
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_virtual_telegram_sim_vote.py \
  tests/test_virtual_telegram_sim_populated.py \
  tests/test_vote_simulation_acceptance.py \
  tests/test_commercial_path_law13_e2e.py
```

Результат: 3 файла симулятора — 42 passed; `test_commercial_path_law13_e2e.py`
— **10 failed, 4 passed**. Те же 10 падений (`KeyError: 'fingerprint'` в
устаревшем helper теста) воспроизведены на базе `1ceaeb57a` без изменений
кандидата (там 10 failed, 4 passed), то есть это независимый базовый долг, не
регрессия исправления.

Отдельно `tests/test_owner_free_stale_offer_01.py::test_legacy_shop_buy_free_error_texts`
падает с `IndexError: list index out of range` на базе и на кандидате
(независимый базовый дефект теста, в область не входит).

## Реальное и симулированное

- Реальные продуктовые пути: Dispatcher, естественный вход участника,
  Direct Chat L1-контур, intake/checkout, durable заказ, shop worker,
  `shop_vote_lifecycle`, исполнитель эффекта, ACL/идемпотентность/транзакции,
  SQLite-состояние заказа/голосования/результата.
- Симулировано: Telegram-транспорт (`VirtualTelegramSession`, темы/reply/poll/
  ephemeral/invoice), внешний LLM-ответ замороженным `ScriptedModel`,
  необязательная модельная реплика отключена (`outcome_notifier=None`),
  управляемое время.
- Не проверялось живьём: фактическое отображение темы в клиенте Telegram,
  реальный платёж Stars (проверена только выдача счёта в ЛС инициатора),
  реальная модельная формулировка вместо замороженного payload. Сценарий
  `ban_raises` для сбоя кика не использован: reconcile считает отсутствие бана
  доказанным применением; выбран честный сбой `bot_cannot_restrict`.
