# GAPS / отложенные пункты — LP-SERVICES-FINAL-ACCEPT-01 (2.58.353)

Пакет — evidence-only, без product/deploy/workflow изменений. Ниже всё, что не
подтверждено на `7eecf718` этим пакетом, честно разделено на платформенные,
postdeploy и методические пункты. Подтверждённых материальных дефектов услуги
нет; перечисленные падения тестов — pre-existing test-harness/oracle drift.

## 1. Production deploy 2.58.353 не выполнялся

- Кандидат проверен локально: product runtime `7eecf71820609f7858388f5bc44c37f8c6405b0c`
  / tree `76e70e9901625b02a0bcf4b5dc9935a7403e8926`; release evidence
  `c711544cb` / product `7eecf718` получил независимый APPROVED.
- Остаётся штатная доставка по условиям review: только в безопасном окне
  после завершения активного production-голосования (см.
  `evidence/shop-universal-accept-final-review-01/REVIEW.md`), со свежим
  проверенным backup по действующей политике хранения, `git pull --ff-only`
  точного reviewed ref + restart, проверкой deployed identity/version 2.58.353,
  health, schema 65/shop 56, prompt seals/factory `1ade908a92cc`, update gate,
  disk audit/cleanup; code-only rollback к last-good, без отката БД поверх
  принятых голосов/заказов.
- Production VPS, Stars, реальные чаты не изменялись этим пакетом.

## 2. Live Telegram недоступен (платформенный blocker)

Проверено повторно 2026-12-16 05:19:57Z:
`python -m tools.telegram_e2e.gateway_cli --mode local status` →
exit 5, `ok=false`, `error.code=network_unavailable`,
`details.reason=runner_unreachable` (`live/telegram-gateway-status.txt`).
Официальный Telegram Web/клиент, реальная доставка, реальные Stars/refunds и
реальный `setMyProfilePhoto` не проверялись. После восстановления транспорта
и deploy выполнить целевые живые проверки в «Тестовой» (owner directive §9,
без ручного QA владельца):

- изменение личности обычным сообщением и через reply; фактическое применение
  в Writer-ответе; отмена/восстановление; отсутствие перехвата чужой
  переписки; истечение сессии оформления;
- поручения (включая вложения/фото, ответы участникам, отсутствие перехвата);
- активные услуги/история/понятность магазина;
- целевые платформенные проверки аватара (установка/восстановление профиля),
  выдачи/доставки медиа и возврата Stars — только в разрешённом объёме и без
  unauthorized spend.

## 3. Реальный image provider не вызывался (по AGENTS §5.1)

- В `scripts/run_image_delivery_probe.py` и точных тестах симулирована
  **только внешняя граница** image provider (`services/image_provider_sim`:
  ответ, PNG-пиксели с `TEST/SIMULATED`, trusted context, fail-closed без
  paid fallback). Реальный `ShopPaymentService`/ledger/worker/эффект/
  `image_generation.produce_artifact`/`deliver_artifact`/artifact/квитанция
  и списание кредита — настоящие.
- Совместимость и качество реального платного генератора не проверялись;
  это отдельное свойство уровня C (§5.1), не требуется для подтверждения
  продуктового механизма услуги и не выполнялось без разрешённого платного
  вызова.

## 4. Production PostgreSQL пути overlay/persona

- Точные тесты 2.58.353 используют изолированные SQLite-хранилища и
  контрактные doubles для PG single-writer (`ChatParamsPersonalityStore`,
  `BotPersonaPort`/`bot_persona` fake pool). Реальный production PG-контур
  `chat_params`/`personas` на точном 7eec локально не поднимался.
- Ранее существовавшее evidence (`shop-independent-journeys-executor-r2`
  diagnostics) проверяло fresh-cache восстановление PG overlay на более
  раннем кандидате; оно не выдаётся за проверку 7eec. После deploy проверить
  фактическую запись/чтение/истечение/отмену overlay и `persona` на
  production-БД (или изолированном PG-стенде точного кандидата), не
  изменяя рабочие данные вне тестового чата.

## 5. Real configured model на exact `7eecf718`

- Новых платных LLM-вызовов в этом пакете **0**. Переиспользованы:
  `shop-exec-personality-final-60235` (реальная модель, **84/84 live + 11/11
  restart**, Writer/отмена/истечение/замена) и `shop-natural-purchase-01`
  (реальная модель, **27/27**, естественная покупка личности в группе), оба —
  предки `7eecf718`; `services/prompt_composer.py`,
  `shop_personality_effect.py`, `shop_personality_session.py` совпадают
  байт-в-байт, `_l2_write_answer_impl` идентичен; exact-тесты 2.58.353
  проверяют реальный payload Writer/lineage/истечение/отмену.
- Точный real-model semantic re-run на 7eec не выполнялся (0 новых вызовов).
  Живой Telegram-прогон после deploy (п. 2) закроет естественный ввод и
  реальный Writer-ответ на финальной версии. Субъективное качество характера
  не является критерием приёмки (Law 14 / §5).

## 6. Pre-existing test-harness / oracle drift (не продуктовые дефекты)

Зафиксировано честно, тесты/продукт в evidence-ветке не менялись:

1. `tests/test_commercial_path_law13_e2e.py::test_b_paid_kick_through_shop_panel`
   — ожидает старую копию карточки «Предложи административное действие», а
   продукт по owner directive §5.2 показывает «Предложи действие в отношении
   участника…». Файл теста и продуктовая строка одинаковы на базе `905eb294d`
   и `239d43f84`; это stale assertion, не дефект текущего UX.
   Логи: `logs/pytest-commercial-law13.txt` (13 passed, 1 failed),
   `logs/pytest-image-commercial.txt` (233 passed, 1 failed).
2. `tests/test_owner_free_stale_offer_01.py::test_legacy_shop_buy_free_error_texts`
   — тестовый `_Catalog` возвращает `SimpleNamespace(price_xtr=10)` без
   `price_state`, поэтому `_request_is_free()` (намеренно требует
   `price_state=="configured"`, commit `0843c1a`) помечает ответ как платный;
   реальный каталог даёт configured. Файл теста и `handlers/shop.py` одинаковы
   на `905eb294d`; stale harness stub, не дефект продукта.
   Лог: `logs/pytest-ownerfree-stale.txt` (41 passed, 1 failed); остальные 41
   тест owner-free/stale прошли.
3. `tests/test_shop_ui_backend.py::test_shop_command_routes_to_native_panel` —
   при совместном прогоне после `test_owner_free_stale_offer_01.py` в том же
   процессе панель видит оставшееся shared-state (2 строки «Личность —
   Запущено» из предыдущего теста); отдельно/в чистой группе файл проходит
   **33/33**, clean-группа **116 passed**. Это order-sensitive test isolation
   долг, не дефект `/shop`.
   Честный общий лог: `logs/pytest-price-ownerfree-active.txt`
   (156 passed, 2 failed); чистый: `logs/pytest-price-ownerfree-tariff-clean.txt`
   (116 passed).

## 7. Exact-7eec visual перерисовка сервис-специфичных dormant экранов

- Combined Web/MiniApp и Telegram visual scope уже одобрены финальным
  ревью на предках по эквивалентности; T-01 visual **1974/1974** и
  P0D/Law14 visual **241/241** переиспользованы; checkout UX visual
  **2092/2092** на `03a96c76`.
- На самом `7eecf718` новая перерисовка не запускалась (0 новых рендеров):
  diff против `905eb294d` не меняет `web/`, `handlers/shop_panel.py`,
  `services/shop_panel.py`-копии, а меняет vote logic/gate, memory cap OFF и
  версию/доки; `handlers/shop_votes.py` не меняет тексты/клавиатуры. Для
  аватара/аукциона/владельческих dormant-состояний есть ранее отрисованное
  evidence на 60235/4933/70a34 и точные функциональные проверки на 7eec;
  официальный Telegram-клиент остаётся live gap (п. 2).
- Дополнительно: `tests/test_shop_image_credits_delivery.py` из ветки
  approved slice отсутствует в текущем test tree; его свойства покрыты
  `test_shop_image_credits.py`, `test_shop_image_effect.py`,
  `test_shop_acceptance_virtual_e2e.py` и собственным probe 26/26.
