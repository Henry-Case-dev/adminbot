# SELF-CAPABILITY-TRUTH-NATURAL-01

Ветка: `fix/2.58.362-self-capability-truth` (база `756de6e6d`, 2.58.361; bump версии не выполнялся, чтобы не конфликтовать с интеграционным релизом 2.58.362).

## Причина и исправление

Дефект: на естественный вопрос «Бот, как проголосовать за кик Лехи?» Writer не имел единого достоверного источника о собственных возможностях и предлагал выдуманные пункты меню/обращение к администратору.

Введена одна read-only проекция `services/self_capability_truth.py`, которая не хранит собственных данных и не является вторым реестром. Она собирает компактный Writer-контекст из уже существующих канонических источников:

- `services.shop_catalog.PRODUCT_SPECS` + `ShopCatalog.effective` — естественный способ вызова, реальные цены/тарифы и доступность услуг этого чата;
- `services.shop_moderation_intent.MODERATION_CAPABILITIES` + `services.shop_commercial_display.moderation_action_views` — действия модерации, срок/бессрочность, ответ на сообщение, разовый кик без срока и фактические цены действий;
- `services.shop_vote_integrity.VOTE_OPTIONS` — варианты голосования в опросе;
- `services.addressee_resolution.NATURAL_TARGET_HELP` — поддержка @username (предпочтительно), ответа на сообщение, имени/ника/алиаса;
- `services.direct_capabilities` (синхронизируется из Action Router `capability_catalog`) — доступные в чате возможности;
- единый `current_state.read_summary` — активные голосования (тот же чтение, без второго запроса состояния; `render_context_block` выделен для переиспользования).

Правила блока: обычное сообщение в чат — основной способ для всех возможностей; `/shop` — только необязательная витрина; выдуманные меню/команды/права/цены запрещены; при активном голосовании — участие в его опросе, при отсутствии — запуск нового обычным сообщением. Полный блок подаётся в Writer (system-контекст, как `Current_State`), не раздувает L1-контекст; legacy L1-OFF путь остаётся байт-в-байт прежним.

Канонические метаданные продукта модерации (`explainer`/`how_to`/`examples`) и `how_to` генерации изображений уточнены в `services/shop_catalog.py` (естественный пример «бот, кикни @username» и явный естественный запрос генерации). Авторские промпты, Personality Core, тон, Law 14, схема БД и ACL/оплата/голосования не изменялись.

## Файлы

- `services/self_capability_truth.py` — новая компактная проекция;
- `services/current_state.py` — `render_context_block` для одного чтения summary;
- `services/direct_chat_service.py` — подача блока Writer'у на L1-пути;
- `services/addressee_resolution.py` — каноническая строка о способах указания участника;
- `services/shop_catalog.py` — естественные примеры модерации/генерации в канонических метаданных;
- `tests/test_self_capability_truth_natural_01.py` — focused-тесты;
- `evidence/self-capability-truth-01/scripts/run_natural_capabilities.py` — populated-simulator real-model сценарий;
- `evidence/self-capability-truth-01/json/live_attempt.json` — честная фиксация попытки запуска.

## Проверки

- `pytest tests/test_self_capability_truth_natural_01.py`: 11 passed (универсальное правило, модерация/цены/недоступные действия, активное голосование vs новое, все продукты/тарифы/доступность, единый источник через мутацию реестров, реальный DirectChatService-путь L1→Writer и активное голосование в БД).
- Focused прогон: `tests/test_self_capability_truth_natural_01.py`, `test_direct_chat.py`, `test_current_state_awareness_01.py`, `test_asap7_direct_l1.py`, `test_caps_context.py`, `test_shop_ux_copy_correction_01.py`, `test_shop_ux_corrective_01.py`, `test_shop_config_simplification_359.py`, `test_shop_natural_purchase.py`, `test_shop_natural_personality_group_2026_12_15.py`, `test_shop_checkout_lifecycle_ux_2026_12_15.py`: 419 passed; после уточнения метаданных генерации — 61 passed на связанном подмножестве.
- `compileall` затронутых сервисов, handlers и тестов — ок.
- **Живой real-model populated simulator в этом контейнере не выполнен**: `live_attempt.json` — `SKIPPED` (`no_product_llm_configuration_in_this_environment`; PostgreSQL DSN отсутствует, ключей/модели продукта в окружении нет). Скрипт готов к запуску на хосте с конфигурацией: `ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env PYTHONPATH=<candidate> python evidence/self-capability-truth-01/scripts/run_natural_capabilities.py --output ...`. Секреты не печатаются.
- Полный общий набор не запускался; известные базовые расхождения `test_soul1_composer_parity_off.py` (3 теста: UTC-легенда/служебная граница) не связаны с этим изменением.
