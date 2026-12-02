# Release 2.58.297 — независимое ревью сборки (shop executors + panel + web)

Дата: 2026-12-02. Роль: независимый Reviewer. Продукт не редактировался; этот файл — единственная запись.

## Кандидат

- Продуктовый кандидат: `ce28a2943058b982208b01a119ac5d89459bd7bb`, tree
  `46edcbd2fed24ba6ab6f15dbfb170455db3448c2`.
- База: `3d0c0fce0` (2.58.296, schema v54) — является предком кандидата
  (`merge-base == 3d0c0fce0`, `merge-base --is-ancestor` = 0).
- Ветка `release-2-58-297`; evidence-коммит `92983c61b` (docs-only, один файл
  `plans/reports/release-2.58.297-assembly.md`), текущий tree checkout
  `dba57eb1079b6a9acce90350d6ad5cc467936877`.
- Диф продукта `3d0c0fce0..ce28a2943`: **128 файлов, +24 661 / −1 054**;
  28 added / 100 modified / **0 deleted**. В кандидате нет `plans/**` и
  `docs/**` отчётов/evidence; все 28 added — продуктовый код и тесты.
  Изменённые `plans/docs/*` — только данные реестра параметров (695→700),
  не отчёты.

## Проверенные разрешения конфликтов

- `services/database.py`: v54 directives → v55 `shop_votes_v55` → v56
  `image_credits_v56` → v57 `shop_avatar_v57` (переименование standalone v56).
  v52/v53 шаги не менялись; guard v55 читает реальную константу владельца
  `managed_directives.ACTION_DIRECTIVES_TABLE` (`action_directives`) с legacy
  alias; guard вызывается до runner. Лишних/дублирующих шагов нет.
- `services/shop_catalog.py`: коммерческая семантика авторитетна
  (NULL/unset = free, без factory-лестницы, `pack_size`/`pricing_key`,
  `normalize_product_payload`), moderation-хаnk «price semantics» отсутствует;
  два нормализатора (`normalize_image_target` + `normalize_product_payload`)
  сосуществуют; personality/task дополнительно пишут `terms["target"]`.
- `bot.py`: один `ShopPaymentService`, один `ShopOrderExecuteWorker` над
  существующей `task_jobs`, один процессный registry
  (`default_effect_registry`), 6 зарегистрированных эффектов: image,
  personality, task, avatar, moderation, personality_vote; order: panel →
  shop → votes → avatar (panel первым, legacy `/shop buy` жив).
- `web/`: `app.py` подключает shop + shop_votes; `web/api/shop.py` получил
  vote-статусы, refund-state, legacy avatar→file_id и admin cancel; UI-файлы
  (`app.js`, `index.html`) байт-в-байт равны `d15a1818a`, в CSS ровно одна
  строка (`.shop-details` margin `-4px 0 4px` → `0 0 4px`).
- Промпты: `shop.task_plan` (`shop-task-plan-01` / `ca56a17c496f`) и
  `shop.moderation.intent` (`shop-moderation-intent-01` / `2867769c038b`);
  `FACTORY_SET_SHA256_12 = 627eb2221061`; EVOL-018 на собранном дереве
  **364 файла / 83 кандидата / 81 закрыт / 2 allowlist / 0 вне реестра**
  (проверено `tests/test_evol018_prompt_audit.py`, включая positive control).
- Версия: `config/settings.py::APP_VERSION = "2.58.297"`; пин версии также в
  `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`.
  (В 5 non-test файлах строка `2.58.297` встречается 12 раз, из них 7 — в
  комментариях; формулировка сборки «9 вхождений» неточна, поведение версии
  корректно.)
- Реестр параметров: `tools/gen_param_registry_round1025.py --check` →
  `CHECK OK: реестр 700 == REGISTRY, карта полна, R17-чисто, TSV/map
  идемпотентны`.

## Миграции (независимая проверка)

Собственный прогон (временная БД, вне продуктовых файлов), помимо
`tests/test_shop_release_258297.py` (8 passed):

1. Fresh → `user_version = 57`; `schema_migrations` 52/53/54/55/56/57,
   дублей 0; v55 = 5 таблиц / 10 индексов, v56 = 3 / 2, v57 = 2 / 3.
2. Имитация продакшн-v54: удалены только v55–v57 объекты, вставлена реальная
   строка v54 `action_directives` (`source_text='remind me'`) и marker-таблица;
   после reopen: version 57, строка v54 и marker сохранены, шаги 55/56/57
   применены ровно по одному разу; повторный `initialize()` — no-op (4 шага).
3. v52 copy → 53 → 54 → 55 → 56 → 57 по одному разу (структура shop/directives/
   votes/credits/avatar на месте) — тест сборки.
4. Негативное состояние: `user_version = 55` без таблиц v54 → guard бросает
   `RuntimeError ... v54 managed-directives schema ...`; после восстановления
   таблицы `action_directives` инициализация проходит. Fail-closed подтверждён.
5. Откат: v57 строго аддитивен (2 таблицы + 3 индекса), старый код эти таблицы
   не читает. Code-only revert безопасен до применения v57; после — forward-fix
   или DB-restore + code revert; down-миграции нет и не требуется.

## Поведенческие проверки

- Avatar payload passthrough: `ShopCatalog.build_quote` сохраняет
  `file_id`/`asset_id`/`media_ref` (mapping или `as_dict`) в
  `terms["payload"]`; `shop_avatar_effect._target_map` читает
  `target/avatar/payload/params` и `_source_from_target` резолвит
  MediaRef → asset → file_id; panel передаёт `chat_id + file_id`
  (`services/shop_panel.session_target`), GLOBAL-lane web снимает `chat_id`
  перед quote; чужой `chat_id` в payload отклоняется. Тест сборки:
  `test_real_catalog_avatar_payload_reaches_executor` (3 варианта target).
- Personality/task: `terms["payload"]` + `terms["target"]` один объект; текст
  обязателен; grant получает capability `managed_directive`; срок начинается
  от подтверждённой активации (`order.updated_at`), не от frozen quote;
  slot-окно personality выровнено с тем же anchor.
- Moderation/votes: durable `PUBLISHING` запись **до** `sendPoll`, слепой
  повтор запрещён (`delivery_unknown`), дубликат опроса удаляется; restart
  recovery `finalizing/approved/executing`; `has_pending_vote` защищает
  опубликованный заказ от orphan-sweep; tally — кворум + строгое `yes > no`,
  членство голосующего проверяется, бот исключён; confirm/claim идемпотентны
  через CAS-переходы; unknown исход → attention + возврат, без второго эффекта.
- Credits: `grant_pack` идемпотентен по `order_id`; `reserve_credit`
  атомарен (free-day + FIFO lots + denied-строка при исчерпании);
  `commit_credit`/`release_credit` идемпотентны; stale-резервы освобождает
  штатный `maintain`; refund-worker замораживает остаток lot'а
  (`revoke_order_credits_sync`), доставленные единицы не отзываются.
- Panel: `sp:bal` читает реальный ledger (`ShopPaymentService.image_credits_summary`
  → `image_credits.balance`), «куплено N, бесплатных сегодня M»; при
  недоступном ledger — честный alert, не нули.
- Web: NULL/unset = free (zero-price view, счёт не создаётся), 0 = free,
  tiers — единственный источник при заданной лестнице; free/admin путь
  проверяет `AuthorizationSource` и global-admin ACL; payload secret не нужен
  только для free/admin; платный путь без секрета закрыт (`secret_missing`).
  Для image-пакета tiers не применяются, цена — `billing.image_pack_price_xtr`
  с legacy fallback.

## Тесты и статическая проверка

- Shop-набор `tests/test_shop_*.py`: **466 passed** (отдельно
  `test_shop_release_258297.py`: 8 passed).
- Промпты/EVOL: `test_evol018_prompt_audit.py`, `test_p0_prompts_core.py`,
  `test_expression_isolation_followup.py` — **24 passed**.
- Routes/registry: `tests/test_round1025_f8_registry.py` — **29 passed**.
- Node: `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- Сравнение изменённых тестов (76 изменённых Python-файлов; 11 из них новые):
  release **48 failed / 2147 passed**, base `3d0c0fce0` **49 failed / 1888
  passed**. Множества падений идентичны, кроме одного исправленного:
  `test_evol018_prompt_audit.py::test_grep_audit_counts_are_stable`;
  **новых падений 0**. Остальные 48 — base-red (web UI/budget/soul1),
  воспроизводятся на базе с теми же именами.
- `compileall` bot/handlers/services/web/tools/tests — OK; `git diff --check` —
  чисто; conflict-маркеров нет.
- Известный внешний дефект среды: `tests/test_evol_video_intent.py` зависает
  и на базе, и на кандидате (pytest-timeout `thread` жёстко завершает прогон).
  Поэтому полный suite запускался с `--ignore=tests/test_evol_video_intent.py`;
  это не связано с релизом. Отдельно: `WARNING: closed N leaked aiosqlite
  connection(s)` печатается и на базе (не регрессия).

## UI (rendered)

Собранная ветка поднималась локально (uvicorn, `create_app` + fake config-cache,
реальный `ShopCatalog`/web API, in-memory order store; это **не** прод-прогон).

- Playwright (Chromium), 390×844 / 768×1024 / 1280×900, `#/shop`:
  `scrollWidth == innerWidth` (нет горизонтального overflow), 6 карточек
  товаров, заголовок «Возможности бота за Telegram Stars», 0 `pageerror`;
  блок «БАЛАНС ГЕНЕРАЦИЙ» отрисован.
- Browser Use (независимый браузер, Brave), mobile 390: та же страница,
  overflow нет, 6 карточек, блок баланса с текстом «Бесплатные генерации
  доступны / Купленные пакеты появятся после подключения учёта кредитов.».
  Два error-toast в этом прогоне («сводка HTTP 500», «конфигурация») —
  следствие fake-cache harness (не shop-эндпоинты) и карточки «Недоступно» —
  следствие отсутствия executor-хендлеров в harness; это не продуктовые
  наблюдения.
- CSS-дельта сборки — одна строка margin у `.shop-details` (детали заказа в
  админ-списке): убирает 4px-наложение на строку выше; `app.js`/`index.html`
  не менялись относительно проверенного web-кандидата.

## Наблюдения (non-blocking)

**N-01 (non-blocking, follow-up).** `GET /api/shop/balance`
(`web/api/shop.py`) жёстко возвращает `credits: null`,
`credits_available: false` и заметку «Купленные пакеты появятся после
подключения учёта кредитов», хотя ledger v56 уже подключён, а Telegram-панель
(`sp:bal` → `image_credits_summary`) показывает реальный баланс. Web-витрина
может продавать пакет и не показывать его кредиты; текст заметки фактически
неверен. Ожидаемо: читать `image_credits.balance` тем же способом, что панель
(или как минимум убрать ложную причину). Деньги/данные не затронуты;
первичная поверхность (Telegram-панель) корректна.

**N-02 (non-blocking, требует решения владельца).** При NULL/0 цене пакета
(`billing.image_pack_price_xtr` не задан — заводское состояние) покупка
пакета бесплатна и **не ограничена по числу**: каждый заказ начисляет
`pack_size` (по умолчанию 3) кредитов, ограничения на повторные free-заказы
нет (`ShopPaymentService.start_purchase` → `authorize_free` → `_grant_pack`).
Это обходит дневной лимит бесплатных генераций
(`limits.image_free_per_user_per_chat_daily`) и даёт неограниченные генерации
членам чата при заводской конфигурации. Семантика «NULL = бесплатно» —
явное решение владельца (v56, тест `test_zero_price_package_is_explicit_free`
проверяет ровно это), поэтому это не блокер сборки, но рекомендуется до/после
выката задать положительную цену пакета либо ограничить число бесплатных
пакетов на пользователя. Влияние: расходы на провайдера, не целостность
данных.

**N-03 (non-blocking, follow-up).** Web-админ сохраняет цену image-пакета в
legacy `shop.products.image_generation.price_xtr`, а `effective()` читает
сначала канонический `billing.image_pack_price_xtr`. Если канонический ключ
задан, сохранение из web не меняет цену (ответ показывает фактическую, т.е.
не молчаливое списание), а `tiers` для пакета принимаются и игнорируются.
Ожидаемо: один канонический ключ для image-пакета.

**N-04 (low, robustness).** `bot.py` запускает `ShopOrderExecuteWorker` до
регистрации обработчиков moderation/personality_vote. Сегодня гонки нет:
между стартом и регистрацией нет `await`. Любой будущий `await` в этом блоке
позволит recovery-заказу упасть в `executor_unavailable`. Рекомендация:
регистрировать все эффекты до `worker.start()`.

## Ограничения проверки

- Push, деплой и production smoke не выполнялись (по заданию) — identity/
  effective-state прода не подтверждены.
- Реальные Stars/Telegram-сценарии не прогонялись (Windows, вне production);
  это ограничение сохраняется и для кандидатов.
- UI-прогон — локальный harness с fake cache и in-memory store (реальный
  `ShopCatalog`, реальные `web` эндпоинты, собранные CSS/JS), не прод.
- 48 base-red падений в изменённых тестах остаются как известный фон; к
  shop-конфликтам не относятся и воспроизводятся на базе.

## Вердикт

**APPROVED_FOR_DEPLOY.**

Кандидат `ce28a2943` (tree `46edcbd2f`, база `3d0c0fce0`) соответствует
заявленному объёму, разрешения конфликтов корректны, миграции v54→v57
аддитивны и идемпотентны с fail-closed guard, поведенческие контракты
shop-эпика подтверждены тестами и независимыми пробами, новых падений тестов
нет. Находки N-01…N-04 — non-blocking; N-02 (бесплатные пакеты без лимита при
заводской NULL-цене) требует продуктового решения владельца и может быть
закрыта конфигурацией без изменения кода.
