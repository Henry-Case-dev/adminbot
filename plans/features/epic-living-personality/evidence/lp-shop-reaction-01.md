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
- Детерминированная проверка фактов (F1 fix): словесные числительные
  нормализуются формальной грамматикой; число рядом с денежным маркером
  (`★`/Stars/XTR/рубль) обязано совпадать с `amount_label`, а числа срока/статуса
  не могут занять денежную роль. Прочие числа проверяются по контекстным
  меткам (`действует 24 часа` допустимо). Ссылки отклоняются. При любом отказе
  (`untrusted_amount` / `untrusted_number` / `untrusted_link`) реплика не
  отправляется, остаётся детерминированный отчёт.
- `refund_attention`: `amount_label` не передаётся вовсе; промпт запрещает
  утверждать/обещать возврат. Это гарантия промпта, а не детерминированного
  кода: формальный гард проверяет числа/ссылку, но не смысл фразы об обещании
  (лексический детектор обещаний был бы запрещённым смысловым контуром).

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
51 passed
```

Покрыто: все 4 kind проходят через `compose_outcome` с `writer="shop_outcome"` и
`base_prompt=SYSTEM_PROMPT`; структурный payload доходит до модели; выдуманное
число/сумма/ссылка отклоняются; **F1 regression:** `Списано 24 ★.` при
200 ★ / 24 ч отклоняется как `untrusted_amount`, `Списано 200 ★.` принимается,
`Действует 24 часа.` остаётся допустимым; словесные суммы нормализуются
(`двести звёзд` → 200, `двадцать четыре звезды` → отказ), LLM-сбой/пустой ответ
не отправляют текст; `purchase_confirmed` не срабатывает на invoice; panel-хук
вызывает контур только после подтверждения.

## 5. Регрессии / прогоны

| Набор | Результат |
|---|---|
| `tests/test_shop_outcome_reaction.py` | **51 passed** |
| `tests/test_evol018_prompt_audit.py` | **11 passed** (пины/аудит обновлены) |
| `tests/test_prompt_field_audit.py` | 5 passed / 1 pre-existing failure (`direct.base.synthesizer` surface, был до кандидата) |
| `tests/test_expression_isolation_followup.py`, `test_p0_prompts_core.py` | passed |
| `test_direct_chat_prompts` + `test_shop_panel` + `test_shop_panel_lifecycle_58` | **98 passed** |
| `test_shop_image_effect` + `test_shop_agentic_execution` | **73 passed** |
| `test_shop_panel`, `test_shop_panel_lifecycle_58`, `test_shop_core`, `test_shop_task_delivery_state` | 122 passed / 8 failed |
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

## 7. R2: закрытие F1 и non-blocking N2/N4/N5

- **F1 закрыт.** Доверенные числа разделены по роли:
  `amount_numbers()` — только цифры `amount_label`; `context_numbers()` —
  product/status/duration. Число рядом с денежным маркером проверяется только
  против суммы; числа срока/статуса в денежную роль не попадают. Словесные
  числительные нормализуются формальной грамматикой (единицы/десятки/сотни/
  тысячи/миллионы) до той же проверки, без смысловых словарей.
  Прямой RED/GREEN probe на facts 200 ★ / «24 часа»:

  | Реплика | b24d6390 (RED) | r2 (GREEN) |
  |---|---|---|
  | `Списано 24 ★.` | `''` (принято и отправлено) | `untrusted_amount` |
  | `Списано 200 ★.` | `''` | `''` |
  | `Списано двести звёзд.` | `''` (не проверялось как число) | `''` (нормализовано 200) |
  | `Списано двадцать четыре звезды.` | `''` | `untrusted_amount` |
  | `Списано 24.` (без маркера) | `''` | `untrusted_number` |
  | `Действует 24 часа.` | `''` | `''` |
  | `Звёзды не списаны, действует 24 часа.` | `''` | `''` |
- **N2 подтверждён и уточнён.** `TASK` помечается `completed` только после
  settlement директивы (не live, все плановые запуски завершены); для этого
  случая статус реакции — «Выполнено», а не «Действует до …» от quote-окна.
- **N4.** Неиспользуемый импорт `FinancialState` удалён.
- **N5.** `close()`/`stop()` отменяют pending `_outcome_tasks`; реакции
  необязательны и не переживают event loop worker'а.

## 8. R3: закрытие F1-r2a (знак/дробь) и F2 (URL/host)

**F1-r2a.** Денежное выражение теперь включает формальный знак и дробь:
`-200`, `−200`, `–200`, `+200`, `минус 200`, `плюс 200`, `200,5`, `200.5`,
`200 с половиной`, `200 с четвертью`, `200 целых 5 десятых`, а также
`200 ★ (минус)`. Значение парсится в `Decimal` и сравнивается с
`amount_values()` доверенного `amount_label`; любое расхождение — отказ.

| Реплика (facts 200 ★ / 24 ч) | r2 (RED) | r3 (GREEN) |
|---|---|---|
| `Списано -200 ★.` / `−200` / `–200` | `''` (отправлено) | `untrusted_amount` |
| `Списано минус 200 ★.` / `минус двести ★.` | `''` | `untrusted_amount` |
| `Списано 200 с половиной ★.` / `двести с половиной ★.` | `''` | `untrusted_amount` |
| `Списано 200,5 ★.` / `200.5 ★.` | `''` | `untrusted_amount` |
| `Списано 200 с четвертью ★.` / `200 целых 5 десятых ★.` | `''` | `untrusted_amount` |
| `Списано 200 ★ (минус).` | `''` | `untrusted_amount` |
| `Списано +200 ★.` / `200,0 ★.` / `200.00 ★.` | `''` | `''` (эквивалент 200) |
| `Списано 200 ★.` / `Действует 24 часа.` | `''` | `''` |

End-to-end fake LLM/composer/bot: `-200 ★`, `двести с половиной ★`,
`example.com` → `sent=False`, `bot.sent=[]`.

**F2.** Формальная проверка URL/хоста без списка доменов:
`scheme://` (любая схема, включая `tg://`), scheme-relative `//`, `www.`,
bare domain с TLD (`example.com`, `evil.ru`), IPv4. Смысловые слова не
используются.

| Реплика | r2 (RED) | r3 (GREEN) |
|---|---|---|
| `См. example.com` / `evil.ru` / `www.evil.com` | `''` (отправлено) | `untrusted_link` |
| `См. //evil.com` | `''` | `untrusted_link` |
| `См. tg://resolve?domain=x` | `''` | `untrusted_link` |
| `См. 127.0.0.1` | `''` | `untrusted_link` |

Fail-open сохранён: при отказе `react_to_outcome` возвращает `sent=False`,
заказ/платёж/панель не меняются. Промпт-блок, печати и счётчики не менялись
(`459b78e595cd`, `cd3e8a680f01`).

## 9. Честные пробелы

- Нет live Telegram E2E: сообщение не отправлялось, реальный LLM/Telegram не
  вызывались; проверены реальные обработчики/структуры с fake LLM/composer/bot.
- Завершение длительной сессии личности/аватара по истечении срока не имеет
  отдельного события в worker; `completed` для них сознательно не заявляется
  (delivery = начало окна). Это существующая архитектура expiry, не регрессия.
- Экономика, цены, порядок оплаты, fail-closed и тексты ошибок не менялись.
- `services/direct_chat_service.py` не менялся: общий диалог не затронут;
  отдельный контур использует существующий composer напрямую.

## 10. R4: закрытие F1-r3a (знак/дробь без маркера) и F2-r3a (IDN)

**Кандидат r4:** базовый `e8b5879a7`, ветка `feat/lp-shop-reaction-01`.
Изменены только `services/shop_outcome_reaction.py`,
`tests/test_shop_outcome_reaction.py` и этот evidence. Промпт-блок, печати,
реестр и остальные тесты не тронуты.

**F1-r3a.** Числовое выражение теперь извлекается независимо от денежного
маркера: необязательный знак (`-`, `−`, `–`, `+`, `минус`, `плюс`), целая
часть, дробь (`200,5`, `200.5`, `200 с половиной`, `200 с четвертью`,
`200 целых 5 десятых`) и хвостовой `(минус)` парсятся в один `Decimal`.
Любое значение, которого нет среди доверенных `amount_values()` (и, для
контекстных чисел, `context_values()` в собственной роли с единицей времени),
отклоняется; реплика не отправляется. Маркер `★` теперь может стоять между
целым и дробью (`200 ★ с половиной`), но запятая после маркера не съедает
следующий clause (`Списано 200 ★, 24 часа.` остаётся допустимым).

| Реплика (facts 200 ★ / 24 ч) | r3 (RED, отправлено) | r4 (GREEN) |
|---|---|---|
| `Списано -200.` / `−200.` / `–200.` | `''` | `untrusted_amount` |
| `Списано минус 200.` / `−200` / `–200` / `минус 200` | `''` | `untrusted_amount` |
| `Списано 200 с половиной.` / `двести с половиной.` | `''` | `untrusted_amount` |
| `Списано 200 с четвертью.` / `200 с четвертью` | `''` | `untrusted_amount` |
| `Списано 200 ★ с половиной.` | `''` | `untrusted_amount` |
| `Списано 200 ★,5.` / `Списано 200 ★ ,5.` | `untrusted_number` (не отправлено) | `untrusted_amount` |
| `Списано +200.` / `200,0.` / `200.00.` | `untrusted_number` | `''` (эквивалент 200) |
| `Списано 200 ★, 24 часа.` | `''` | `''` (без ложного дробления) |
| `Списано 200.` / `Списано 200 ★.` / `Действует 24 часа.` | `''` | `''` |
| `Списано 24.` / `Списано 24 ★.` | `untrusted_number` / `untrusted_amount` | без изменений |

End-to-end fake LLM/composer/bot: 9 форм без `★` (включая `-200`,
`минус 200`, `200 с половиной`, `двести с половиной`, `200 с четвертью`,
`200 ★ с половиной`, голые `−200`, `минус 200`, `200 с половиной`) дают
`sent=False`, `bot.sent=[]`.

**F2-r3a.** Кандидат домена проверяется по Unicode-категориям: метка — это
`\w` без `_` (буквы/цифры, включая кириллицу) с внутренними дефисами, TLD
обязан содержать букву и быть не короче двух символов. Punycode `xn--…`
попадает под то же правило. Это ловит естественный Unicode-хост без списка
«плохих доменов» и не считает ссылками `т.е.`, `и т.д.`, `Цена 200.50.`,
`Версия 2.58.308.`.

| Реплика | r3 (RED) | r4 (GREEN) |
|---|---|---|
| `См. яндекс.рф` / `президент.рф` / `Яндекс.РФ` / `яндекс.рф` | `''` (отправлено) | `untrusted_link` |
| `xn--e1afmkfd.xn--p1ai` | `untrusted_link` | `untrusted_link` |
| `т.е. всё готово.` / `и т.д.` | не ссылка | не ссылка |
| `Цена 200.50.` / `Версия 2.58.308.` | не ссылка | не ссылка |

End-to-end fake LLM/composer/bot: `См. яндекс.рф` → `sent=False`,
`bot=[{}]`, `reason="untrusted_link"`.

**Fail-open.** Сохранён: при любом отказе `react_to_outcome` возвращает
`sent=False`, заказ/платёж/панель не меняются; исключение `send_message` →
`send_failed`, сбой composer → `composer_unavailable`, сбой LLM →
`llm_unavailable`; подменного текста нет.

**Печати/промпт.** `sha12(SYSTEM_PROMPT)=459b78e595cd`,
`FACTORY_REVISION_SEALS["shop.outcome.reaction"]=("shop-outcome-reaction-01",
"459b78e595cd")`, `seal_integrity()={}`, `FACTORY_SET_SHA256_12=cd3e8a680f01` —
байт-идентичны r3.

**Прогоны r4 (фактически).**

| Набор | Результат |
|---|---|
| `tests/test_shop_outcome_reaction.py` на кандидате `e8b5879a` с новыми тестами (RED) | **30 failed / 64 passed** |
| `tests/test_shop_outcome_reaction.py` после исправления (GREEN) | **94 passed** (51 прежний без ослабления + 43 новых случая) |
| `test_evol018_prompt_audit` + `test_prompt_baseline` + `test_prompt_field_audit` + `test_p0_prompts_core` | **61 passed / 1 failed** — тот же pre-existing `test_every_editable_prompt_has_reachable_surface` |
| `test_shop_panel` + `test_shop_panel_lifecycle_58` | **58 passed** (вывод pytest; процесс завершился с кодом 1 из-за существующего предупреждения conftest о leaked aiosqlite) |
| `test_shop_image_effect` + `test_shop_agentic_execution` | **73 passed** |
| `test_shop_ui_backend` + `test_shop_durable` | **81 passed** |
| `python -m py_compile services/shop_outcome_reaction.py tests/test_shop_outcome_reaction.py` | OK |

**Честные пробелы r4.** Live Telegram/LLM не вызывались; end-to-end —
fake LLM/composer/bot. «Кликабельность» IDN подтверждена синтаксисом
Unicode-хоста и прежним DNS-резолвом из r3, не живым рендером Telegram.
Кириллический bare-домен с валидной Unicode-меткой и TLD ≥ 2 букв
рассматривается как ссылка; экзотические IDNA-формы (ideographic full stop,
combining marks) не проверялись отдельно. Причина для `Цена 200.50.`
сменилась с `untrusted_number` на `untrusted_amount` — это по-прежнему
отказ, не ссылка и не отправка; контракт задания допускает оба кода.
