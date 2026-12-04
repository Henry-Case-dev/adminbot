# LP-SHOP-REACTION-01 — отдельный промпт-контур реакции на исход магазина

**Ветка:** `feat/lp-shop-reaction-01`
**База:** `9c4caa67e` (2.58.308, production)
**Статус:** кандидат, не деплоился.

## 1. Что найдено (фактический путь отчёта)

| Слой | Точка | Роль |
|---|---|---|
| Факт исхода заказа | `services/shop_orders.order_outcome_text` / `services/shop_panel.status_text` | детерминированный текст из состояния заказа |
| Подтверждение покупки | `handlers/shop.shop_successful_payment` → `_payment_user_text` | Telegram `successful_payment` (единственный факт оплаты) |
| Бесплатный запуск / checkout | `handlers/shop_panel._handle_confirm` → `purchase_view`, `handlers/shop._purchase_text` | факт заказа/авторизации |
| Запуск/завершение услуги | `services/shop_execution.ShopOrderExecuteWorker` (`EXECUTING` / `DELIVERED`) | durable переходы заказа |
| Возврат/внимание | `services/shop_execution._fail_order(refund_attention=True)` / `shop_panel.status_text` | `FinancialState.REFUND_ATTENTION` |

До кандидата отдельной реакции на исход не существовало: единственным
«промптом личности» был общий Direct-контур, а факты исхода формировались
только детерминированными текстами панели/support. Этот кандидат не пропускает
событие через общий Direct-промпт и не заменяет детерминированные тексты.

## 2. Контракт блока

`services/prompt_registry.declare_prompt`:

```python
block_id="shop.outcome.reaction"
owner_lane="W-SHOP-01"
family="shop", scope="code", speech=True
code_source="services.shop_outcome_reaction.SYSTEM_PROMPT"
consumers=("shop_outcome_reaction.py:compose_outcome",)
composition_point="shop/outcome_reaction"
```

- Метка: `shop-outcome-reaction-01`
- Печать: `459b78e595cd` (`sha12(SYSTEM_PROMPT)`, 636 символов)
- Промпт — только задание канала. Характер/Core/Expression/Style приходят
  существующим `prompt_composer.compose_speech_system(writer="shop_outcome",
  profile="speech_plain", include_speech_base=True)`, не из Direct L1/L2.
- Вход модели — ровно один JSON: `kind` (`purchased|started|completed|
  refund_attention`), `product {id,title}`, `status`, опционально
  `amount_label`/`duration_label`. Текст пользователя, order id, chat/user id,
  ссылки не передаются.
- Выход — `{"reply": "<одна реплика>"}`.
- Детерминированная проверка фактов: любое число/`★`/URL в ответе, которого нет
  в доверенных серверных метках, отклоняет всю реплику (`untrusted_number` /
  `untrusted_amount` / `untrusted_link`); ничего не отправляется, остаётся
  детерминированный отчёт.
- `refund_attention`: `amount_label` не передаётся вовсе; промпт запрещает
  утверждать/обещать возврат.

## 3. Точки подключения

- `handlers/shop.shop_successful_payment` — `purchased` после подтверждённого
  `successful_payment` (не на invoice).
- `handlers/shop_panel._handle_confirm` / `_handle_intake_confirm` — `purchased`
  для бесплатной авторизации; invoice ждёт `successful_payment`.
- `handlers/shop` free-result — `purchased` для legacy-пути.
- `services/shop_execution.ShopOrderExecuteWorker`:
  - `started` при реальном переходе в `EXECUTING`;
  - `completed` при выдаче одноразовых продуктов (`task`, `image_generation`,
    `moderation`, `personality_vote`);
  - `refund_attention` при записи attention-исхода.
- Реакция отправляется фоновой задачей вне транзакции/lease; сбой LLM/отправки
  не меняет заказ и не задерживает settlement.

## 4. RED / GREEN

**RED (база `9c4caa67e` + новый тест):**

```
pytest tests/test_shop_outcome_reaction.py
ERROR collecting ... ImportError: cannot import name 'shop_outcome_reaction'
```

**GREEN (кандидат):**

```
pytest tests/test_shop_outcome_reaction.py
21 passed
```

Покрыто: все 4 kind проходят через `compose_outcome` с `writer="shop_outcome"` и
`base_prompt=SYSTEM_PROMPT`; структурный payload доходит до модели; выдуманное
число/сумма/ссылка отклоняются; LLM-сбой/пустой ответ не отправляют текст;
`purchase_confirmed` не срабатывает на invoice; panel-хук вызывает контур только
после подтверждения.

## 5. Регрессии / прогоны

| Набор | Результат |
|---|---|
| `tests/test_shop_outcome_reaction.py` | **21 passed** |
| `tests/test_evol018_prompt_audit.py` | **4 passed** (пины/аудит обновлены) |
| `tests/test_prompt_field_audit.py` | 5 passed / 1 pre-existing failure (`direct.base.synthesizer` surface, был до кандидата) |
| `tests/test_expression_isolation_followup.py`, `test_p0_prompts_core.py` | passed |
| `test_direct_chat_prompts` + `test_shop_panel` + `test_shop_panel_lifecycle_58` | **98 passed** |
| `test_shop_image_effect` + `test_shop_agentic_execution` | **73 passed** |
| `test_shop_panel`, `test_shop_panel_lifecycle_58`, `test_shop_core`, `test_shop_task_delivery_state` | 140 passed / 8 failed |
| `test_shop_personality_task_effects` | 28 passed / 23 failed |

Failures в двух последних наборах — pre-existing time-dependent
`grant_unavailable` (тесты используют `NOW=2026-12-02`, срок 3600 s уже истёк
относительно реальной даты 2026-12-05); падение происходит в `_task_order` до
вызова нового кода. Это не дельта кандидата. `test_every_editable_prompt_has_
reachable_surface` и `test_registry_consumer_pointers_point_at_real_lines` —
pre-existing, зафиксированы в отчёте релиза 2.58.308.

## 6. Новые значения печатей/счётчиков

| Параметр | Было | Стало |
|---|---|---|
| `FACTORY_SET_SHA256_12` | `2ab692443855` | **`cd3e8a680f01`** |
| `shop.outcome.reaction` label/seal | — | **`shop-outcome-reaction-01` / `459b78e595cd`** |
| Блоки реестра | 118 | **119** |
| С текстом / печати / метки | 117 / 117 / 108 | **118 / 118 / 109** |
| code-only | 78 | **79** |
| Аудит файлов / кандидатов / закрыто / allowlist | 370 / 86 / 84 / 2 | **371 / 87 / 85 / 2** |

Обновлены: `services/prompt_registry.py` (метка, печать, декларация,
`FACTORY_SET_SHA256_12`), `docs/prompt-versioning-contract.md` §2/§5,
`tests/test_evol018_prompt_audit.py`, `tests/test_prompt_field_audit.py`,
`tests/test_expression_isolation_followup.py`, `tests/test_p0_prompts_core.py`.

## 7. Честные пробелы

- Нет live Telegram E2E: сообщение не отправлялось, реальный LLM/Telegram не
  вызывались; проверены реальные обработчики/структуры с fake LLM/composer/bot.
- Завершение длительной сессии личности/аватара по истечении срока не имеет
  отдельного события в worker; `completed` для них сознательно не заявляется
  (delivery = начало окна). Это существующая архитектура expiry, не регрессия.
- Экономика, цены, порядок оплаты, fail-closed и тексты ошибок не менялись.
- `services/direct_chat_service.py` не менялся: общий диалог не затронут;
  отдельный контур использует существующий composer напрямую.
