# Release 2.58.297 — сборка shop-кандидатов

Дата: 2026-12-02. Статус: **собрано, проверено; не запушено и не задеплоено**.

- База: `3d0c0fce0bd2ccd2ea75c552893cfbe74577769f` (прод 2.58.296, schema v54).
- Ветка: `release-2-58-297`.
- Продуктовый коммит: `ce28a2943058b982208b01a119ac5d89459bd7bb`
  (tree `46edcbd2fed24ba6ab6f15dbfb170455db3448c2`), родитель `4f9e00e3f`.
- Документационный коммит с этим отчётом идёт отдельно поверх продуктового.
- Диф продуктового дерева к базе: 128 файлов, +24 661 / −1 054; отчётов и
  evidence в продуктовом коммите нет.

## Кандидаты

| Направление | Кандидат | Что вошло |
|---|---|---|
| commercial / price / credits | `b8aeda00e` | v56 image credits, NULL/0 = бесплатно, `terms["payload"]`, реестр 700 |
| moderation / votes | `0dcc9e5bd` | v55 votes, delivery lifecycle, recovery, confirm claim |
| avatar | `f9d7a40e1` | v56 avatar → renumbered v57, target passthrough |
| native panel | `afe187887` | panel surfaces; vote modules заменены head-ом `0dcc9e5bd` |
| web UI | `d15a1818a` | compact storefront/admin + тот же moderation web API |
| personality / task | `1f5e45b60` | version 2.58.297, v54 directives, `shop.task_plan`, activation anchor |

Пять shop-кандидатов ответвлялись от `47d399e2` (2.58.295), personality/task —
от базы 2.58.296. Поэтому каждый кандидат вносился трёхсторонним merge от его
собственного merge-base; изменения 2.58.296 (`managed_directives`, v54) не
откатывались. Panel внесён контентом утверждённого head-а (`handlers/`,
`services/`, тесты), а его устаревшие копии vote-модулей заменены head-ом
`0dcc9e5bd` (файлы совпадают байт-в-байт с moderation head).

## Разрешённые конфликты

### `services/shop_catalog.py`
- Авторитет commercial: NULL/unset price = free (0), без factory tiers, image —
  пакет генераций без обязательного prompt.
- Модерационный hunk про «price semantics» отброшен (commercial уже содержит
  более новую семантику).
- Два нормализатора объединены в `normalize_product_payload`: текст
  (`text/source_text/core_text/description/prompt`), `file_id/asset_id/mime_type`,
  `media_ref` (строка, mapping или `as_dict()`), `origin/message_id`,
  типизированный plan (`plan/steps/trigger/limits/targets/...`), `reply_to_message_id`
  и проверка `chat_id`. Это сохраняет commercial payload и plan-поля personality.
- В quote для personality/task пишутся `terms["payload"]` (commercial) и тот же
  объект в `terms["target"]` (контракт утверждённых personality/task executor-ов).
  Avatar получает `terms["payload"]`; его executor уже читает aliases
  `target/avatar/payload/params`.

### `services/database.py`
- Порядок: v54 directives → v55 votes → v56 image credits → v57 avatar.
- Avatar step переименован `shop_avatar_v56` → `shop_avatar_v57`,
  `_migrate_shop_avatar_v56` → `_migrate_shop_avatar_v57`,
  `AVATAR_SCHEMA_VERSION` 56 → 57. Шаги уникальны, v52/v53/v54 не тронуты.
- Guard v55 читает реальную константу v54-модуля `ACTION_DIRECTIVES_TABLE`
  (старый stub-алиас `DIRECTIVES_TABLE` оставлен только как совместимость).
  Это интеграционный дефект: без исправления guard молчал на реальном v54.
- v55 rollback — 54, v56 — 55, v57 — 56. Откат собранной v57: DROP двух таблиц +
  `PRAGMA user_version = 56`.

### `services/shop_execution.py`, `bot.py`, `handlers/`
- Один `ShopExecuteWorker`, одна очередь `task_jobs`, один реестр эффектов.
  Совмещены credits reconciliation, `pending_guard` голосований и
  `extra_maintainers` personality.
- Зарегистрированы ровно 6 эффектов: image, personality, task, avatar,
  moderation, personality_vote; один vote-worker для durable v55.
- Роутеры: panel → shop → votes → avatar → menu; panel открывает `/shop`, legacy
  `/shop buy` сохранён; moderation semantic intake обрабатывается до парсинга
  товара; avatar-ветки работают и с caption (фото + `/shop buy avatar`).

### `services/shop_service.py`, `shop_context.py`, `shop_grants.py`
- Совмещены `image_credits_db` (баланс панели) и `checkout_preflight` (avatar).
- Срок personality/term считается от подтверждённой активации (`order.updated_at`),
  а не от frozen quote; тот же anchor используется в slot-проверке.
- Payload commercial проходит в grant-scope fallback-ом `quote.terms["payload"]`.

### `web/`
- База — web-кандидат `d15a1818a`; поверх добавлены moderation vote API,
  vote-статусы, refund-state и semantic-intake ветка checkout.
- Исправлена GLOBAL-связка avatar: payload получает `chat_id` только когда у
  провайдера реально есть chat scope; иначе claim не замораживается.
- Legacy `avatar_name` маппится в `file_id`, чтобы старый web-клиент не терял
  медиа-ссылку.
- В `tests/fixtures/shop_routes_contract.json` добавлены 4 новых маршрута
  (`/balance`, `/admin/overview`, `/admin/catalog/{product_key}`,
  `/admin/actions/{action_id}/cancel`) с фактическими auth-проверками.

### Prompt registry / pins
- Зарегистрирован `shop.moderation.intent`
  (`services.shop_moderation_intent._SYSTEM_PROMPT`) — иначе EVOL-018 оставлял
  инструкцию вне реестра.
- `FACTORY_SET_SHA256_12 = 627eb2221061` (было `96668e984f63`); метки/печати:
  `shop.task_plan = shop-task-plan-01 / ca56a17c496f`,
  `shop.moderation.intent = shop-moderation-intent-01 / 2867769c038b`.
  `owner_lane` обоих блоков — `W-SHOP-01` (soul1 требует префикс `W`).
- EVOL-018 pins: 364 файла / 83 кандидата / 81 закрыто / 2 allowlist / 0 вне
  реестра; §5 `docs/prompt-versioning-contract.md` обновлён.
- Реестр параметров: **700**, `gen_param_registry_round1025.py --check` OK.
- Версия 2.58.297: 9 вхождений в 5 файлах. Обратная замена 297→296 восстанавливает
  базовые blobs для `tests/test_q07_field_stats.py`,
  `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`;
  `plans/docs/param-registry-round1025.meta.md` отличается также счётчиками
  реестра (695→700), `config/settings.py` — содержанием релиза.

## Миграции (SQLite)

Новый `tests/test_shop_release_258297.py` (8 passed) проверяет на копиях:

1. Fresh → `user_version = 57`; шаги 54/55/56/57 ровно по одному, порядок
   возрастающий; v55 = 5 таблиц/10 индексов, v56 = 3/2, v57 = 2/3;
   повторный `initialize()` — no-op.
2. Production-like v54: удалены только v55–v57 объекты, marker-таблица и
   `action_directives` сохранены; initialize применяет 55/56/57 по одному разу,
   данные и v54-таблица на месте; второй initialize не меняет книгу.
3. v52 copy: цепочка 53→54→55→56→57 применяется по одному разу, таблицы shop/
   directives/votes/credits/avatar присутствуют.

Отдельно модульные тесты кандидатов подтверждают идемпотентность v55/v56/v57,
guard «v55 без v54» (теперь на реальном имени таблицы) и v53→v57 апгрейд.

## Тесты

Выполнено на итоговом дереве (Windows, SQLite, без реальных Stars/Telegram):

- `compileall` bot.py/handlers/services/web/tools/tests — OK.
- Shop-набор (18 файлов: core/durable/enablement/image credits/image effect/
  votes/moderation/avatar/personality-task/panel/web/ui/union/release):
  **466 passed**.
- Database + action grants + directives + prompt core + EVOL-018 + expression +
  soul1: **199 passed, 1 failed** —
  `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`;
  падает и на базе 2.58.296 (известный base-red, не регрессия сборки).
- `tests/test_round1025_f8_registry.py` (routes/registry/fixtures): **29 passed**.
- Node `tests/js/shop_ui_test.js`: `SHOP-UI-OK`.
- Регрессия по всем изменённым Python-тестам (66 файлов, доступных и на базе):
  сборка — 48 failed / ~2 200 passed, база — 49 failed. Новых падений нет;
  одно базовое падение исправлено (EVOL-018 counts). Остальные 48 — известные
  base-red пины старого web UI/budget/soul1, не связанные с shop-сборкой.
- Исправленные в сборке тестовые пины: 695→700 (mca10b/mca19), v56→v57 head,
  v54 head, routes manifest, EVOL-018 counts, soul1 owner_lane.

## Откат

- Код 2.58.297 без применённой v57: допустим code-only revert на 2.58.296.
- После применения v57: forward-fix либо восстановление БД + code revert;
  одного code-only revert недостаточно (схема новее кода, но аддитивна).
- v57 DDL аддитивен; старый код таблицы не читает.

## Ограничения и интеграционные риски

- Не выполнялись push, deploy, production smoke: по заданию запрещены.
- Реальные Stars/Telegram-платежи не использовались.
- Остаточные base-red падения перечислены выше и требуют отдельного решения,
  не входят в shop-сборку.
- Web `/api/shop/balance` остался в утверждённом виде web-кандидата: он честно
  сообщает `credits_available=false`, но ещё не читает новый
  `image_credits` ledger. Покупка пакета через web работает; реальный баланс
  пакета показывает Telegram-панель (`ShopPaymentService.image_credits_summary`).
  Это осознанный follow-up, не блокирующий сборку контракт.
- Старые web-UI тесты, пинящие прежнюю разметку, падают и на базе; web-кандидат
  заменяет поверхность и проверен своим `tests/test_shop_web.py` + node
  `shop_ui_test.js`.

## Cleanup

Временные скрипты сборки в `%TEMP%/opencode` удалены. Worktree
`release-2-58-297` сохранён для независимого review и последующей доставки;
ветка не пушилась.
