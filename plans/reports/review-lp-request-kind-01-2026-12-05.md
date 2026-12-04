# Independent review — LP-REQUEST-KIND-01 (r2)

- Candidate: `ce0a264caceeb21efb84128cc2fad5eb3dcab546`
- Base: `fe32ecdaf27f440ae54f3fd435fdadb13ff8026e` (r1 candidate; review `518ec14e`)
- Review branch: `review-request-kind-01-r2`
- Date: 2026-12-05
- Verdict: **NEEDS_FIXES**

## 1. Источники приёмки

- `plans/owner_inputs/2026-12-05-epic-audit-findings.md` §3/§4 (позднейшее поручение владельца).
- `plans/reports/lp-arch-contracts-2026-12-04.md` B.1/B.2/B.5/D (контракт `request_kind`, P1/P2/P6a-P6d).
- Предыдущее независимое ревью `518ec14e` (два блокера: категория не в плане; нет честного уточнения).

## 2. Независимо проверено (положительное)

### 2.1 Категория действительно в плане и доходит до исполнения

- `services/direct_l1.py`: `L1Plan` содержит `request_kind`, `request_kind_source`, `service_id`, `service_params`; `normalize_l1_plan` вызывает `normalize_request_kind`/`normalize_service_request`. Закрытый enum `ordinary|deferred_self|managed_service|admin_action|disallowed`; отсутствие → `ordinary`, явно невалидное/неизвестный `service_id` → `ordinary+degraded`.
- `services/direct_chat_service.py`: pre-L1 вызывается только `pending_session` (состояние уже открытой сессии, не классификация). После L1 при `request_kind=managed_service` и `source in (llm, repair)` и `action=reply` вызывается `service_request`; `handled=True` помечает ход отвеченным и возвращает управление (Writer не вызывается). Degraded-категория даёт одно детерминированное уточнение и не запускает Writer/оплату. Initiative-планы с `managed_service` гасятся `_ignore_autonomous_service_plan` (F10).
- `handlers/shop_panel.py`: `try_natural_purchase` разделён на `try_pending_session` и `execute_service_request(plan, message)`; исполнение принимает структурные `service_id`/`service_params`, а не второй семантический результат. `bot.py` передаёт оба хука.
- `services/shop_natural_purchase.py` удалён; висячих импортов, `detect_purchase`/`parse_detection`/`DetectedPurchase` и prompt-блока `shop.natural_purchase.intent` в продукте/тестах нет (только исторические комментарии/отчёты). Цена и права остаются серверными: `shop_catalog` + `ShopPaymentService`, модель не передаёт цену/order/grant.

### 2.2 Границы §3

`services/chat_prompts.py` добавляет в тот же L1-канон схему `request_kind/service_id/service_params` и абзац, где прямо сказано: отложенность/периодичность/длительность сами по себе не делают поручение платным; ordinary — поиск, анализ истории, сбор ссылок, разовая просьба, одноразовое напоминание/адресное поздравление (в т.ч. отложенное), разовая генерация при штатных гейтах; managed — продолжительное управление поведением, регулярная публикация, систематическое вмешательство, временная личность, админ-действие, пакет генераций. Списков фраз/синонимов/регулярок смысла в новом коде нет. Отсутствие бесплатного таймера не выдаётся за реализованное: канон требует честно сказать об отсутствии механизма, evidence фиксирует это как отдельный продуктовый пробел.

### 2.3 NULL-цена

`shop_catalog.effective` уже нормализует `PriceState.MISSING` (NULL/unset) в `configured 0`; `build_quote` выбирает `ZERO_PRICE`; заказ идёт через тот же durable executor/queue. Новый тест `test_free_task_runs_without_invoice` параметризован `None`, пустой конфиг и `0`, проверяет «Бесплатно» и `authorization_source == zero_price`. Отсутствие invoice на этом пути дополнительно покрыто существующими тестами `test_shop_panel` (`test_zero_price...`, `test_missing_price_free_checkout...`); сам новый тест invoice явно не проверяет (non-blocking замечание ниже).

### 2.4 §4 — второго классификатора нет

Отдельный LLM-классификатор покупки и его prompt/seal удалены; `request_kind` формирует единственный L1 Planner. `deadline=8.0/max_attempts=1` исчез вместе с модулем. Второго семантического контура в обычном Direct-ходе не найдено.

### 2.5 Печати и тесты

- `factory_set_fingerprint() == FACTORY_SET_SHA256_12 == "12e68f3cd6d4"`.
- `FACTORY_REVISION_SEALS["direct.base.l1_planner"] == ("l1-planner-request-kind", "d91e0d8acb37")`.
- `seal_integrity() == {}`; блока `shop.natural_purchase.intent` нет в `_CODE_BLOCKS`; аудит-пин файлов 369 (кандидаты 86/84 — без ослабления, reassignment L1 компенсировал удалённую константу).
- Воспроизведено: `test_shop_natural_purchase.py` — **23 passed**; вместе с `test_shop_release_258298.py` — **30 passed**; заявленный prompt/canon-набор — **351 passed, 1 deselected**; shop/Direct-набор — **309 passed** (в конце один teardown-warning про aiosqlite, 0 failed).
- RED на базе `fe32ecda` воспроизведён: копия базы + новый тест-файл → `ImportError: cannot import name 'REQUEST_KIND_DEFERRED_SELF'`; прямой зонд на базе: `has_attr(plan,'request_kind') == False`, `execute_service_request`/`try_pending_session` отсутствуют.
- Pre-existing на базе и кандидате одинаково: `test_asap2_clar_contract::test_24...`, `test_direct_l1_corrective_r1::test_build_l1_context...`, `test_shop_personality_task_effects` (23 failed/28 passed), `test_soul1_registry_completeness::test_registry_consumer_pointers...`. К изменению не относятся.

## 3. Блокер

### R2-B1 — `admin_action` принимается каноном, но не исполняется; административное действие может уйти в бесплатный Writer

- Ожидаемо: `plans/reports/lp-arch-contracts-2026-12-04.md` B.2 определяет для `admin_action` серверный путь — модерация через существующий жизненный цикл `shop_votes`/`action_grants`; owner audit §3 прямо относит административные действия к соответствующим магазинным возможностям.
- Фактически: `services/chat_prompts.py` объявляет `admin_action` отдельной категорией и одновременно повторяет «административное действие против участника» в описании `managed_service`. Оба описания практически совпадают, поэтому модель может выбрать `admin_action`. В `services/direct_chat_service.py` обрабатываются только `managed_service` и degraded-категория; для `admin_action` нет ни ветки исполнения, ни деградации. Независимый зонд с планом `request_kind=admin_action`, `action=reply`, `source=llm` и подключённым executor: `executor_calls == []`, `llm.call_count == 1` — Writer отвечает, магазин/голосование/grant не запускаются, оплаты нет.
- Влияние: заявленное владельцем «административные действия относятся к магазинным возможностям» и инвариант «purchase intent не должен молча становиться бесплатным ordinary-ответом» не гарантируются для административного запроса: выбор моделью enum-значения `admin_action` обходит checkout. Детерминированного теста на `admin_action` нет, поэтому набор зелёных тестов этого не ловит.
- Требуемое исправление: либо провести `admin_action` в существующий путь модерации (`shop_votes`/`action_grants`, без нового механизма) и покрыть тестом, что такой план не доходит до Writer и не создаёт бесплатный заказ; либо убрать конкурирующее описание/член `admin_action` из канона и схемы до появления исполнителя и зафиксировать это как явное решение владельца, а не оставлять модель с неисполняемым enum. Дублирующее описание админ-действия в `managed_service` и `admin_action` нужно устранить в любом варианте.

## 4. Non-blocking замечания

- `disallowed` также принимается enum/каноном, но серверного пути «ничего не исполняется» нет: план с `disallowed` пройдёт в обычный Writer (и потенциально в tool-фазу по `capabilities_needed`). Риск ниже, чем у `admin_action` (нет платного обхода), но B.2 для этого члена тоже не выполнен; стоит закрыть тем же исправлением или явно отложить.
- `handlers/shop_panel._natural_llm` и параметр `llm` у `setup_shop_panel` после удаления классификатора больше не читаются (`bot.py` всё ещё передаёт `_llm_client`); мёртвый DI и устаревший docstring. Не влияет на поведение.
- `execute_service_request._natural_product` дублирует набор продуктов жёстким кортежем, хотя F9 объявляет `shop_catalog.NATURAL_PRODUCTS` единственным источником. Сейчас наборы совпадают, но это потенциальный дрейф.
- Новый `test_free_task_runs_without_invoice` не проверяет `stack.bot.invoices == []`; инвариант покрыт соседними тестами `test_shop_panel`, но имя теста обещает больше, чем проверяет.
- `test_replan_is_stable_for_a_free_reminder` вызывает `normalize_l1_plan` дважды на одном и том же dict — это не replan через сервис; restart-тест проверяет только durable draft. Для acceptance «replan/retry» доказательство слабое, хотя детерминированная нормализация и так стабильна.
- Живой Telegram E2E и семантический зонд реальным L1 не выполнялись; граница «разовая генерация vs пакет генераций» и выбор ordinary/deferred/managed остаются проверенными только каноном и контролируемыми планами. Это честно указано в evidence и не является само по себе блокером данного инженерного объёма.
- `docs/prompt-versioning-contract.md` всё ещё упоминает удалённый `services/shop_natural_purchase.py`/блок; документация отстаёт от кода (не влияет на исполнение).

## 5. Итог

r2 действительно закрывает оба блокера ревью `518ec14e`: категория теперь в `L1Plan`, доходит до post-L1 исполнения, legacy-классификатор и его prompt/seal удалены, NULL-цена остаётся бесплатным запуском через тот же executor, печати пересчитаны честно, заявленные наборы воспроизводятся. Однако новая схема объявляет `admin_action` исполняемой категорией с тем же смыслом, что и админ-действие в `managed_service`, а серверной ветки для неё нет; независимый зонд показывает уход в Writer. Это материальный дефект границы §3 и B.2, поэтому вердикт — **NEEDS_FIXES**.