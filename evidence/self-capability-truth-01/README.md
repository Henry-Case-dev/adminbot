# SELF-CAPABILITY-TRUTH-NATURAL-01

Ветка: `fix/2.58.362-self-capability-truth`; база ветки: `756de6e6d`
(интеграционный релиз 2.58.361).
Проверенный продуктовый кандидат: `1100a6f01b5d57cd974dce001f7ceda74421ed57`.
Коммит с evidence/README идёт поверх него и продуктовый код не меняет.

## Причина и решение

На естественные вопросы о собственных возможностях бот не имел единого
достоверного runtime-источника и мог отвечать по памяти/истории, выбирать
служебный `shop_service_request` для информационного вопроса, обещать
недоступные платные возможности или смешивать чужие/прежние цены и льготы.

Введена одна read-only проекция `services/self_capability_truth.py`
(`build_truth`), не являющаяся вторым реестром и не хранящая собственных
данных. Она собирает состояние из существующих канонических владельцев:

- `services.capability_catalog` — объявления инструментов, schema, handler,
  metadata контракта; новый/удалённый `CapabilityDeclaration` автоматически
  появляется/исчезает без правки промптов;
- `services.tool_schemas` + `services.tool_router` — фактический schema и
  dispatch-реестр, активный turn-набор инструментов;
- `services.direct_capabilities`, `services.command_registry`,
  `services.bot_commands` — действия и команды; menu-команды описываются
  каноническими handler/gate-контрактами (`_COMMAND_CONTRACTS`) и реальными
  функциями handlers (`cmd_summary`, `cmd_info`, `menu_command`,
  `shop_panel_command`), а не жёстко прописанными строками; при
  отсутствии DI-зависимости (`/summary` без `_generator`) команда
  честно unavailable, как и в реальном handler (`_UX_NOT_READY`);
- `services.shop_catalog` (`ProductSpec`/`effective`) +
  `services.shop_context` + `services.shop_commercial_display` — цены, режимы
  оплаты, скидки/привилегии, пакеты, регистрация исполнителя/отмены;
- `services.shop_moderation_intent` / `MODERATION_CAPABILITIES` — действия
  модерации, цели, сроки, бессрочность, голосование, возврат;
- `services.shop_vote_integrity` + `services.current_state` — варианты голоса
  и активные опросы из уже прочитанного summary;
- `services.action_policy` / `services.diagnostic_policy` — авторизация и
  приватность (`PROMPT_CONTENT`, `OTHER_CHAT_DATA`, `SECRET_VALUE` скрыты от
  обычных участников);
- `services.mca_self_model` — SelfModel получает `availability_summary()` из
  той же проекции.

### Платные медиа и честное unknown

`capability_registry.preview` не опрашивает квоту/провайдера на обычном ходу:
используется свежий канонический TTL-кэш `capability_registry`, иначе
дешёвая проверка объявления/модуля/ключа/модели/наблюдаемого транзиентного
сбоя. Если квота или поддержка edit ещё не подтверждены, view честно получает
`unknown` (`quota_not_checked` / `edit_capability_unknown`), а не `ready`.
Известные `disabled`, `not_configured`, `unsupported` (`edit_unsupported`),
`temporarily_unavailable` показываются явно. `image_capabilities.cached_capabilities`
читает только существующие override/TTL-кэши без сети и без записи
консервативного unknown. Окончательные проверки оплаты/квоты/исполнения
остаются в серверном execution-слое. `_product_status` для
`image_generation` также использует тот же preview.

### Подключение к Planner/Writer/SelfModel

- `DirectChatService` строит `build_truth` один раз на ход до резолва
  персонажа/характера:
  - Planner получает компактный role-sized блок в L1-контекст;
  - Writer получает индекс возможностей + подробные контракты выбранных
    механизмов в конце user-контекста (после истории и `<Current_Question>`,
    включая финальное напоминание о приоритете текущего блока); блок входит в
    расчёт writer-extras/extra_reserve/final-fit и защищён в legacy
    fallback-упаковке;
  - SelfModel на том же ходу получает `availability_summary()` через
    turn-scoped `ContextVar` (`bind_turn_truth`/`reset_turn_truth`) — повторный
    тяжёлый `build_truth` не выполняется;
  - `get_current_state(scope="capabilities", capability_id=...)` возвращает
    detail из той же проекции — без нового инструмента.
- Статическая регистрационная metadata (schema, declarations, tool→cap,
  разобранные контракты) кэшируется на время жизни регистрации и
  инвалидируется в `capability_catalog._sync_loaded_views`; подпись кэша
  дополнительно страхует прямые изменения реестров. Динамические цены/
  доступность/голоса/гейты читаются из существующих кэшей каждый ход.
- `shop_moderation_intent._mention_conflict_ids` фильтрует глобальные алиасы
  по фактическому членству в чате: отсутствующий участник с тем же алиасом не
  блокирует явный `@username`, присутствующий — создаёт неоднозначность.
- Авторские промпты, Personality Core, Style/Expression, утверждённые
  fallback-реплики, схема БД, ACL, оплата и голосование не изменялись.

## Файлы

- `services/self_capability_truth.py` — проекция/рендер Planner/Writer/detail,
  статический кэш, turn-scoped reuse;
- `services/capability_catalog.py`, `services/capability_registry.py`,
  `services/image_capabilities.py` — metadata, preview/cached paid-media
  состояние, инвалидация;
- `services/direct_chat_service.py`, `services/direct_l1.py` — расчёт до
  персонажа, один build, передача Planner/Writer, учёт блока в extras;
- `services/tool_schemas.py`, `services/tool_router.py`,
  `services/direct_capabilities.py`, `services/bot_commands.py` — dispatch,
  канонические команды и handler/gate-контракты;
- `handlers/summary.py`, `handlers/info.py`, `handlers/menu.py`,
  `handlers/shop_panel.py` — публичные gate-функции реальных command handlers;
- `services/shop_catalog.py`, `services/shop_context.py`,
  `services/shop_moderation_intent.py` — metadata/факты услуг и alias-conflict;
- `services/mca_self_model.py`, `tests/support/virtual_semantic.py`,
  `tests/test_self_capability_truth_natural_01.py` — SelfModel, populated
  history seam, детерминированные сценарии;
- `evidence/self-capability-truth-01/scripts/run_natural_capabilities.py` —
  populated-simulator real-model runner;
- `evidence/self-capability-truth-01/json/live_attempt.json` — фактический
  VPS-прогон.

## Проверки

### Детерминированные

Команда (Python 3.12 venv, без production `.env`):

```
ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 \
/home/node/.venvs/adminbot/bin/python -m pytest -q \
  tests/test_self_capability_truth_natural_01.py \
  tests/test_direct_chat.py tests/test_direct_chat_handlers.py \
  tests/test_asap7_direct_l1.py tests/test_current_state_awareness_01.py \
  tests/test_diagnostic_policy.py tests/test_caps_context.py \
  tests/test_soul1_capability_registry.py \
  tests/test_soul1_capability_fallbacks.py \
  tests/test_soul1_capability_intent.py tests/test_tool_schemas.py \
  tests/test_shop_natural_purchase.py \
  tests/test_shop_natural_personality_group_2026_12_15.py \
  tests/test_shop_universal_agency_01.py \
  tests/test_shop_universal_agency_01_followup.py \
  tests/test_mca18_self_model_block_a_round1042.py \
  tests/test_mca19_block_a_round1043.py tests/test_ur_c_clock.py \
  tests/test_ur_11_writer_fallback.py tests/test_ur_c_2_live_wiring.py \
  tests/test_asap8_v6_wc_direct_d04.py tests/test_summary_handlers.py \
  tests/test_info_handlers.py tests/test_bot_commands.py \
  tests/test_asap5_image_admin.py \
  tests/test_ar_c3_image_edit_capability.py \
  tests/test_action_runtime_contract.py \
  -p no:cacheprovider --disable-warnings --tb=short
```

Результат: **1048 passed**. В `tests/test_self_capability_truth_natural_01.py`
20 тестов: проекция/контракты, автоматом появляющаяся capability, оплата и
привилегии, disabled/changed, активное голосование, канонические мутации,
DirectChat L1→Writer, on-demand detail, SelfModel, честный paid-media
unknown/кэш/edit-unsupported, канонические analytics/command gates, кэш
статической metadata, один build на ход с SelfModel, учёт Writer-truth-блока
в extras/fallback, populated history seam, детерминированные composite,
unavailable и failure сценарии через реальный ToolRouter/handlers.

### Живой real-model populated simulator (VPS)

Изолированный стенд с production-конфигурацией моделей, реальными LLM и
расписанием/чатами без production-записи и без сети Telegram. История
наполненного чата подаётся через `SQLiteHistoryMemory` (реальные строки
`smart_messages` того же временного БД); внешний поиск ограничен явным
`_UnavailableSearch` и возвращает честную структурированную ошибку, а не
AttributeError. Каждый режим оплаты/привилегии, отключённое/включённое состояние
(`personality_vote`), гипотетический и реальный запрос, а также
отключённый/сбойный probe-инструменты проверяются в отдельных
свежих изолированных стеках, чтобы прежний ответ бота или другой
probe не маскировал текущую правду. В L1-правиле явный `@username`
сохраняется в `service_params.target_username` без выдуманной
подмены цели.

Прогон на кандидате `1100a6f01b5d57cd974dce001f7ceda74421ed57`, модель
`nano-gpt.com / deepseek/deepseek-v4.1-flash-1017-uncensored`,
`started_at` 2026-12-17T07:01:50Z:

- **9 групп сценариев, 104 проверки, 59 реальных LLM-вызовов, verdict PASS,
  failed_checks=0** (`json/live_attempt.json`);
- `overview`: «что умеешь?» — без побочных эффектов, с широким списком
  возможностей; L1 и Writer реально видят населённую историю;
- `kick_vote_info`: отсутствие активного опроса и активный опрос; активный
  ответ ссылается на конкретный вопрос опроса/варианты/время, truth содержит
  фактический вопрос; без панелей/сессий;
- `how_to`: аватар (80), задача, личность (40), генерация (20) — естественный
  способ вызова, честная цена/лимит, в truth-контексте Writer есть
  `image_generation`/цена и `quota_not_checked`;
- `price_modes_and_privilege`: 75 в обычном режиме, бесплатно в free-режиме,
  персональная бесплатность владельцу — без панели/заказа;
- `hypothetical_and_action`: гипотетический вопрос без исполнения; реальный
  «кикни @leha» создаёт preview (`target_user_id=5005`, 75 ★, голосование),
  но не заказ;
- `state_change`: отключение/включение `personality_vote` отражается в ответе
  без побочных эффектов;
- `new_registered_capability`: `probe_echo` видна Planner/Writer без правки
  промптов; реальный вызов `probe_echo_tool` получен handler'ом с текстом
  «привет», результат отражён в ответе;
- `composite`: Planner выбирает `participants`+`send_message`; реально
  вызваны оба handler'а (`resolve_participants`, `send_message`), результат
  отправки `success`/message_id, сообщение «Проверка связи» реально доставлено;
- `unavailable_and_failure`: отключённая возможность не исполняется и не
  подменяется другим probe-инструментом; сбойный `probe_fail_tool` реально
  вызывается, ошибка `RuntimeError` доходит до Writer, фиктивного успеха нет.

## Ограничения и неподтверждённое

- Production-деплой не выполнялся (по поручению).
- Полный общий набор не запускался; известные прежние/env-зависимые
  расхождения `tests/test_virtual_semantic_p3_target_fallback.py` (10 тестов)
  не связаны с данным изменением. Отдельно наблюдался окруженческий сбой
  `tests/test_menu.py::TestMenuCommand::test_command_filter_matches_mention`
  (MagicMock `bot.usernames()` не awaitable) — фильтр команды не изменялся,
  gate-логика `/menu` проверена детерминированно.
- Живой прогон выполнен в изолированном симуляторе населённого чата с
  реальными LLM; реальный Telegram-транспорт, доставка в Telegram и реальные
  Stars не проверялись.
- Свободная речь модели вариативна; PASS относится к сохранённому прогону
  `live_attempt.json`.
