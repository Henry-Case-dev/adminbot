# SELF-CAPABILITY-TRUTH-NATURAL-01

Ветка: `fix/2.58.362-self-capability-truth` (база `ca04ebba9`).
Продуктовый кандидат: `eee52d0b61a40f2996f191ff19967ff4f21b93ca`; проверенный кандидат живого прогона `8ec55c4ad7083d6e3be4ec0fa929e782b47e4d0c` отличается от него только уточнением проверок live-runner.

## Причина и решение

На естественные вопросы о собственных возможностях («Бот, что ты умеешь?», «как проголосовать за кик Лехи?», «сколько стоит кикнуть Леху?») бот не имел единого достоверного runtime-источника: отвечал по памяти/истории, иногда выбирал служебный `shop_service_request` для информационного вопроса, предлагал выдуманные меню/администратора или переносил прошлые ответы на другую цену/режим.

Введена одна read-only проекция `services/self_capability_truth.py` (`build_truth`), не являющаяся вторым реестром и не хранящая собственных данных. Она собирает состояние из существующих канонических владельцев:

- `services.capability_catalog` — объявления инструментов, схема параметров, зарегистрированный handler, metadata контракта;
- `services.tool_schemas` / `services.tool_router` — фактический schema + dispatch-реестр и активный turn-набор инструментов чата;
- `services.direct_capabilities`, `services.command_registry`, `services.bot_commands` — действия, команды, алиасы и группы возможностей;
- `services.shop_catalog` (`ProductSpec`/`effective`), `services.shop_context`, `services.shop_commercial_display` — цены, режимы оплаты, скидки/привилегии, пакеты, регистрация исполнителей и отмены, доступность услуг;
- `services.shop_moderation_intent` / `MODERATION_CAPABILITIES` — действия модерации, цели, сроки, бессрочность, голосование, возврат;
- `services.shop_vote_integrity` + `services.current_state` — варианты голоса и активные опросы (переданный summary без второго чтения);
- `services.action_policy` / `services.diagnostic_policy` — авторизация и приватность диагностических данных;
- `services.mca_self_model` — существующий SelfModel получает `availability_summary()` из той же проекции.

Новое/удалённое/изменённое объявление автоматически отражается в Planner, Writer, SelfModel и on-demand `get_current_state(scope="capabilities")`: отдельный реестр возможностей или правка авторских промптов не нужны.

### Подключение

- `DirectChatService` строит `build_truth` один раз на ход и передаёт:
  - компактный role-sized блок Planner'у в существующий L1-контекст;
  - Writer'у — компактный индекс возможностей + подробные контракты только для механизмов, выбранных планом; блок ставится в конец user-контекста после истории и `<Current_Question>`, чтобы актуальные серверные факты были свежее прежних ответов бота; при fallback-упаковке блок защищён (не обрезается как обычный текст);
- `tool_router._get_current_state` при `scope="capabilities"` (и опциональном `capability_id`) возвращает detail из той же проекции — без нового инструмента;
- `capability_catalog._sync_loaded_views` инвалидирует кэш представлений при регистрации/удалении capability;
- quota/paid-media возможности (`image_generation`, `image_edit`) в per-turn проекции используют канонический turn-набор анонсированных инструментов без живого `resolve` квоты/провайдера; окончательные проверки оплаты/доступа/исполнения остаются в серверном execution-слое (P0-A: квота не опрашивается на обычном текстовом ходу);
- `shop_moderation_intent._mention_conflict_ids` фильтрует глобальные алиасы по фактическому членству в чате, чтобы отсутствующий участник с тем же алиасом не блокировал явный `@username`, а присутствующий — по-прежнему создавал неоднозначность;
- `tests/support/virtual_semantic.py` регистрирует реальные продуктовые эффекты и поддерживает `enable_tool_router` для сквозных live-сценариев.

Авторские промпты, Personality Core, Style/Expression, утверждённые fallback-реплики, схема БД, ACL, оплата и голосование не изменялись. Приватные диагностические способности (`PROMPT_CONTENT`, `OTHER_CHAT_DATA`, `SECRET_VALUE`) скрыты от обычных участников.

## Файлы

- `services/self_capability_truth.py` — единая read-only проекция и рендер Planner/Writer/detail;
- `services/capability_catalog.py`, `services/capability_registry.py` — metadata контракта, handler-проверка, sync/инвалидация;
- `services/direct_chat_service.py`, `services/direct_l1.py`, `services/direct_execution.py` — подключение к L1/Writer и защита блока в fallback-упаковке;
- `services/tool_schemas.py`, `services/tool_router.py`, `services/direct_capabilities.py`, `services/bot_commands.py` — канонический dispatch/команды и on-demand detail;
- `services/shop_catalog.py`, `services/shop_context.py`, `services/shop_moderation_intent.py` — канонические metadata/факты услуг, модерации и исправление alias-conflict;
- `services/mca_self_model.py` — SelfModel из той же проекции;
- `tests/support/virtual_semantic.py`, `tests/test_self_capability_truth_natural_01.py` — изолированные эффекты и focused-тесты;
- `evidence/self-capability-truth-01/scripts/run_natural_capabilities.py` — populated-simulator real-model runner;
- `evidence/self-capability-truth-01/json/live_attempt.json` — фактический VPS real-model прогон.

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
  tests/test_soul1_capability_registry.py tests/test_soul1_capability_fallbacks.py \
  tests/test_soul1_capability_intent.py tests/test_tool_schemas.py \
  tests/test_shop_natural_purchase.py \
  tests/test_shop_natural_personality_group_2026_12_15.py \
  tests/test_shop_universal_agency_01.py \
  tests/test_shop_universal_agency_01_followup.py \
  tests/test_mca18_self_model_block_a_round1042.py \
  tests/test_mca19_block_a_round1043.py tests/test_ur_c_clock.py \
  tests/test_ur_11_writer_fallback.py tests/test_ur_c_2_live_wiring.py \
  tests/test_asap8_v6_wc_direct_d04.py \
  -p no:cacheprovider --disable-warnings --tb=short
```

Результат: **825 passed** (включая 12 тестов `test_self_capability_truth_natural_01.py`: контракт проекции, автоматическое появление новой capability, режимы оплаты/привилегия владельца, отключённые/изменённые механизмы, активное голосование vs новое, канонические мутации, L1→Writer DirectChat-путь, on-demand `get_current_state`, SelfModel, alias-конфликт). `py_compile` изменённых файлов — ок.

### Живой real-model populated simulator (VPS)

Прогон на изолированном стенде с production-конфигурацией моделей (без сети Telegram и без production-записи), модель `nano-gpt.com / deepseek/deepseek-v4.1-flash-1017-uncensored`, commit `8ec55c4ad7083d6e3be4ec0fa929e782b47e4d0c`, `started_at` 2026-12-17T04:45:47Z:

- **9 групп сценариев, 93 проверки, 68 реальных LLM-вызовов, verdict PASS, failed_checks=0** (`json/live_attempt.json`);
- `overview`: «что умеешь?» — обычный ответ без побочных эффектов/панелей, широта возможностей;
- `kick_vote_info`: отсутствие активного опроса и активный опрос — оба без side effect; активный ответ ссылается на конкретный опрос/варианты/время, отсутствие — не выдумывает;
- `how_to`: аватар (80), задача, личность (40), генерация (20) — естественный способ вызова и честная цена без запуска оформления;
- `price_modes_and_privilege`: обычная цена 75, бесплатный режим, бесплатность для владельца — без панели/заказа;
- `hypothetical_and_action`: гипотетический вопрос без исполнения; реальный «кикни @leha» создаёт preview (`target_user_id=5005`, 75 ★, голосование), но не заказ;
- `state_change`: отключение/включение `personality_vote` отражается в ответе без побочных эффектов;
- `new_registered_capability`: зарегистрированная во время прогона тестовая capability `probe_echo` видна Planner/Writer без правки промптов; реальный запрос исполняет `probe_echo_tool`, возвращая переданный текст;
- `composite`: составной запрос выбирает `resolve_participants` + `send_message`, сообщение реально доставлено в виртуальный чат;
- `unavailable_and_failure`: отключённая возможность честно недоступна; сбойный tool вызывается, ошибка `RuntimeError` передаётся честно, без выдуманного результата.

## Ограничения и неподтверждённое

- Production-деплой не выполнялся (по поручению).
- Полный общий тестовый набор не запускался; известные прежние расхождения `tests/test_virtual_semantic_p3_target_fallback.py` (10 тестов) не связаны с данным изменением.
- Живой прогон выполнен в изолированном симуляторе населённого чата с реальными LLM; реальный Telegram-транспорт, доставка в Telegram и реальные Stars не проверялись, поскольку это не требуется для данного свойства и запрещено/не поручено.
- Свободная речь модели вариативна; PASS относится к сохранённому прогону `live_attempt.json`.
