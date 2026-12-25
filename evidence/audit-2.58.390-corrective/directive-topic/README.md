# AUDIT-390-DIRECTIVE-TOPIC — topic scope at the owning planning boundary

Дата: 2026-12-25
Основание: `plans/owner_inputs/2026-12-25-audit-release-2.58.386-390.md`, п. 1
(«Поручение из конкретной темы может сработать в другой»).

## Причина

`services/shop_task_plan.py` не получал доверенную исходную тему в вызов
валидатора: модель сама возвращала `trigger.thread_id` или пропускала его.
Пропуск означал «весь чат», поэтому поручение из темы 10 без темы в ответе
модели срабатывало в теме 77; выдуманный моделью номер 77 принимался как есть.
Дополнительно клиентский `thread_id` мог попасть в доверенный контекст через
веб-payload и legacy-команду `/shop buy`, а неразрешённый семантический
`topic_scope` мог молча отбрасываться в `managed_directives`.

## Что изменено (product/test commit `fccd3a4e39559042ab98cb1c72e6a3c42f6105e9`)

- `services/shop_task_plan.py`
  - В планировочной инструкции `PLAN_SCOPE_GUIDANCE` (не трогая
    `SHOP_TASK_PLAN_SYSTEM_PROMPT`) модель выбирает смысл:
    `trigger.topic_scope = current | other | chat`.
  - `current` разрешается только из доверенного `source_thread_id`
    (исходное сообщение/тред); без него — уточнение `topic`.
  - `other` принимает положительный `thread_id` только если он совпадает с
    доверенной темой или явно назван целым числовым токеном в обращении
    пользователя; иначе — уточнение `topic` без вызова модели.
  - `chat` снимает фильтр темы (явное «во всём чате» не сужается).
  - Пропущенный `topic_scope` при наличии исходной темы не расширяется до
    всего чата, а запрашивает `topic`; вне темы сохраняется прежнее поведение
    (при явном/grounded номере) либо весь чат.
  - Новый вопрос уточнения `TOPIC_QUESTION`/`_topic_question`, параметр
    `topic` добавлен в `CLARIFICATION_PARAMETERS` (существующий механизм
    уточнений панели, без нового LLM-вызова).
  - AT-condition (`trigger.condition`) проходит то же разрешение темы.
  - `source_thread_id` проброшен через `validate_plan`, `parse_plan`,
    `compile_plan_outcome`; числовые id нормализуются до положительных.
- `services/managed_directives.py`: неразрешённый `topic_scope` отклоняется в
  `_validate_event_fields` (включая вложенное условие) и в `_validate_trigger`
  для не-event триггеров, а не отбрасывается молча. Сопоставление
  `event_matches` и счётчик `every_n` используют сохранённый числовой
  `thread_id`/`user_id`.
- `services/shop_panel.py`: `session_target` сохраняет доверенную тему сессии в
  target для TASK (fallback/повторная компиляция видит тот же контекст).
- `services/shop_service.py`, `services/shop_catalog.py`: положительный
  `thread_id` валидируется и передаётся в `TaskPlanRequest`/payload.
- `web/api/shop.py`: `_map_web_payload` удаляет клиентский `thread_id` — тема
  не может быть назначена клиентом.
- `handlers/shop.py`: legacy `/shop buy` игнорирует пользовательский
  `thread_id=...` в аргументах и берёт тему из сообщения через
  `thread_scope_of` для `task`.
- `tests/test_audit_385_p0_attribution_2026_12_23.py`: существующие тесты
  приведены к доверенному `source_thread_id`/форумной теме сообщения.
- `tests/test_audit_390_directive_topic_2026_12_25.py`: 11 тестов на варианты
  аудита (2 набора участников), явный весь чат, другую тему, уточнение,
  персистентный триггер и реальный счётчик с дублями/вне-области/чужим
  автором/перезапуском, панельный сценарий до оплаты, legacy-команду и
  веб-payload.

## Корректировка по замечанию ревью — вход Action Router (product/test commit `325ad1d1f0834e1069b1f863e293c82850e29973`)

Первый кандидат сохранял тему только на пути компилятора/панели, но
одночатовый `shop_service_request` из Action Router терял её: `_ToolMessageAdapter`
не передавал нормализованную тему, а сырой `message_thread_id` нельзя
использовать напрямую — в нефорумной группе Telegram кладёт туда корень
reply-цепочки. Поэтому `topic_scope=current` снова разрешался без темы и мог
расширить поручение на весь чат.

- `services/tool_router.py`: в `ToolContext` добавлено нормализованное поле
  `forum_topic_id: int | None` (только положительный int; `None` для
  нефорумных reply-цепочек); сырой `message_thread_id` сохранён для
  транспорта/reply.
- `services/direct_chat_service.py`: основной и image pre-gate `ToolContext`
  заполняют `forum_topic_id` через существующий
  `_checkout_thread_scope(message)` → `handlers.shop_panel.thread_scope_of`
  (учитывает `_shop_source_thread_id`, `_thread_scope_normalized`, реальные
  `is_topic_message`/`is_forum`, а не только число).
- `services/universal_capabilities.py`: `_ToolMessageAdapter` всегда задаёт
  явный `_shop_source_thread_id` из сохранённой link-темы (межчатово) или
  `ToolContext.forum_topic_id` (в этом чате), включая явный `None`; для
  `shop_service_request` в `ToolContext`/адаптере используется
  нормализованная тема, а не сырой `message_thread_id`.
- `services/action_continuations.py`: продолжение сохраняет вместе с сырым
  `thread_id` отдельный `forum_topic_id` (DDL/миграция/строка/INSERT) и
  восстанавливает его в `ToolContext` при resume.
- `tests/test_audit_390_directive_topic_2026_12_25.py`: добавлены тесты
  реального `ToolRouter.dispatch("shop_service_request", ...)` с задачей из
  форумной темы: `current` сохраняет `thread_id=10` и срабатывает только в
  теме 10; пропуск темы и незаземлённая `other/77` дают уточнение `topic` до
  оплаты/заказа; нефорумная reply-цепочка с сырым `message_thread_id=10` не
  становится темой (`current` уточняет, `chat` не сохраняет 10); проверены
  персистентный триггер и реальный счётчик `every_n` (дубли/вне-области/чужой
  автор не приближают срабатывание); отдельно проверен trusted helper
  `_checkout_thread_scope` и resume продолжения.

### Проверка до/после (реальные компилятор, Action Router, панель и матчер)

`repro_topic_scope.py` вызывает настоящие `compile_plan_outcome`,
`ToolRouter.dispatch("shop_service_request")` с панелью и `compile_plan_outcome`,
`managed_directives.event_matches`; управляемые fixtures — только ответ
планировщика (JSON), Telegram-транспорт и исходный контекст темы 10. Логи:
`pre-fix.json` (база `ef0a55d86`), `post-fix.json` (кандидат `325ad1d1f`).
На базе поля `forum_topic_id` ещё не было, поэтому скрипт моделирует прежнюю
проводку DirectChatService: только сырой `message_thread_id=10`; на кандидате
передаётся и нормализованная тема.

| Ответ планировщика | До (база) | После (кандидат) |
|---|---|---|
| `thread_id=10` (legacy number) | план, тема 10 | план, тема 10 |
| `topic_scope=current` | план без темы → срабатывает в 10, 77, без темы | план с темой 10 → только тема 10 |
| тема пропущена | план без темы → срабатывает везде | уточнение `topic` (№10) |
| выдуманная тема 77 | план с темой 77 → срабатывает в 77 | уточнение `topic` (№10) |
| «в теме 77» + `other/77` | план с темой 77 | план с темой 77, только тема 77 |
| «во всём чате» + `chat` | план без темы | план без темы (весь чат) |
| только `user_id=102` вместо @member_1 | уточнение `event_author` | уточнение `event_author` (прежнее поведение сохранено) |
| Action Router `shop_service_request`, тема 10, `current` | сессия без темы, план без фильтра → 10, 77, без темы | сессия и trigger `thread_id=10` → только тема 10 |
| Action Router, тема 10, тема пропущена | сессия без темы, план без фильтра → весь чат | уточнение `topic` (№10), без заказа/счёта |
| Action Router, тема 10, незаземлённая `other/77` | trigger `thread_id=77`, срабатывает в 77 | уточнение `topic` (№10), без заказа/счёта |
| Action Router, нефорумный reply `thread_id=10`, `current` | план без фильтра → весь чат | сессия/trigger без темы, уточнение `topic` без №10 |
| Action Router, нефорумный reply `thread_id=10`, `chat` | план без фильтра | план без фильтра, сырой 10 не сохранён как тема |

## Тесты

Команда: `ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q ...`

- `tests/test_audit_390_directive_topic_2026_12_25.py`: **17 passed**.
- Фокусный набор (`test_audit_390...`, `test_audit_385...`,
  `test_managed_directives`, `test_shop_universal_media_events_01`,
  `test_shop_prepay_clarify_2026_12_04`,
  `test_shop_task_plan_contract_2026_12_12`): **127 passed**.
- `tests/test_shop_panel.py`, `tests/test_shop_web.py`,
  `tests/test_shop_web_prepay_clarify_2026_12_04.py`: **160 passed**.
- Продолжения и универсальные услуги:
  `test_audit_385_continuations_2026_12_23.py`,
  `test_shop_universal_agency_01_followup.py`: **85 passed**.
- Контрольные смежные файлы:
  `test_shop_checkout_lifecycle_ux_2026_12_15.py`,
  `test_p0_hotfix_integration_2026_12_24.py`,
  `test_commercial_path_law13_e2e.py`: **28 passed, 11 failed**; те же 11
  падений воспроизводятся на базе `ef0a55d86` без изменений
  (`KeyError: 'fingerprint'` в commercial path и один UX-тест активных
  услуг) — предсуществующий долг, не связан с темой поручений.

## Реализм и ограничения

- **Реальные компоненты:** `validate_plan`/`compile_plan_outcome`,
  `ToolRouter.dispatch("shop_service_request")` → `_ToolMessageAdapter` →
  `handlers.shop_panel.execute_service_request` → панель/компилятор,
  `managed_directives._validate_trigger`/`create_directive`/`event_matches`/
  `notify_event` с настоящей SQLite-БД и перезапуском, `shop_service`/
  `shop_panel`/`handlers.shop_panel`/`handlers.shop`/`web.api.shop`,
  `normalize_product_payload`, `action_continuations` register/resume.
- **Симулировано:** ответ модели планировщика (JSON fixture), Telegram-
  транспорт (FakeMessage/FakeBot/FakeCallback), фиксированные часы.
  Живой LLM/Telegram-прогон не выполнялся: по поручению проверка не требует
  отдельной модели, а свойство доказуемо на реальном компиляторе/матчере.
- **Остаточная граница:** `_topic_grounded_in_text` — формальная проверка
  целого числового токена (тот же приём, что у `_resolve_trigger_author`).
  Совпадающее число в другом смысле (время, id сообщения) может быть принято
  за номер темы, если модель ошибётся в семантическом выборе `other`;
  семантический выбор по-прежнему принадлежит модели, а не текстовым шаблонам.
  Событийный payload `managed_directives` по-прежнему содержит только сырой
  `thread_id`; он не используется как нормализованная форумная тема, поэтому
  при вызове Action Router из такого контекста относительная тема не
  угадывается по сырому номеру (уточняется), а не расширяется на весь чат.
- **visual_scope:** изменение не затрагивает вёрстку, кнопки или экраны;
  добавлен только текст серверного уточнения темы в существующей панели
  (проверен отрисованный текст в панельном тесте). Корректирующий коммит
  добавляет лишь проводку доверенной темы и новых UI-элементов не вводит.
  Если workflow требует отдельный визуальный gate для нового текста
  уточнения — это единственная затронутая поверхность.
