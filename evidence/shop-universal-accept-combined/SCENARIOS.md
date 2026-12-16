# Сценарии и фактические результаты — SHOP-UNIVERSAL-ACCEPT-COMBINED

Кандидат: `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab` (tree
`9d50edf66abdd96ae37e10f91f348de6c2400a32`), версия `2.58.352`. Все проверки
выполнены на точном дереве этого worktree; production, Stars, workflow и
AGENTS не изменялись.

Обозначение уровня: **DET** — реальный продуктовый код/БД/Dispatcher/ToolRouter/
directive runtime с изолированными временными хранилищами и симулированными
внешними границами Telegram/Stars/HTTP/PG; **PYTEST** — существующий
расширенный набор на точном кандидате; **LLM-догма** — граница модели
заменена детерминированным ответом, поэтому свободное понимание языка этим
прогоном не доказано (см. `GAPS.md`).

## A. Алиасы/идентичность и потребители

- DET `alias_consumers` (28/28 PASS, `checks/combined-seams.json`):
  - реальная конфигурация `limits.summary_aliases` через `ConfigCache` и
    канонический `chat_params`: global + chat overrides, несколько алиасов,
    перекрытие чатом, изоляция чатов, пустой chat override не подавляет
    global, динамическое добавление алиаса в конфиг применяется без правок
    кода;
  - синтетический каталог участников: одинаковые display name (`Алексей
    Петров` → два uid, ambiguous), неоднозначный алиас `Лёха` в чате 2,
    переименованный username (`@slav_old` → `@slav_renamed`), старый username
    больше не резолвится, числовой ID;
  - потребители: `ToolRouter.resolve_participants` (алиас, дубликат,
    числовой ID); `shop_task_plan.validate_plan` (event-author по алиасу →
    uid; дубликат/неизвестный автор → repairable `trigger_invalid` без
    плана); `ShopModerationIntake` (алиас → preview цели 6003, без алиаса
    цель не выдумывается; неоднозначный алиас → clarification без заказа;
    последовательное уточнение сохраняет ban/uid/срок; правка цели сохраняет
    действие/срок/сеанс без заказа; неизвестный `@nobody_here` → уточнение
    без повторного вопроса о действии/сроке; числовой ID 5005 → preview).
  - естественные входы: «Заткнуть Лёху на день», «Забань его навсегда?» →
    «на час», «нет, Алину», «замьютить @nobody_here на час»,
    «замьютить 5005 на час»; граница LLM/парсера детерминированная
    (LLM-догма), серверная резолюция/контракты реальные.
- PYTEST `pytest-alias-moderation-source.log`: **367 passed** (включая
  `test_summary_aliases`, `test_asap3_identity_aliases`,
  `test_addressee_resolution`, `test_aliases_render_round1022/1024`,
  `test_shop_moderation_intake` (все алиасы/ответы/уточнения/правки/refuse),
  `test_shop_natural_personality_group_2026_12_15`, source-reader наборы,
  `test_tool_schemas`).

## B. Универсальные поручения — combined seams и пример с фотографией

- DET reused независимый harness `checks/deterministic-acceptance.json`
  (150/150 PASS):
  - 60 проверок параметров/модулей: временные/условные overrides, overlap +
    admin supersession, combined condition+media/event, restart, scope
    revocation, критические/global запреты, реальные эффекты summary/
    initiative/module;
  - 39 проверок directive/media/events: одна цепочка
    `fetch_media → deliver($ref)` с реальными байтами, отложенный `at`,
    конечный interval ровно N, бессрочный 12 запусков и active, cancel,
    событие/dedupe/anti-self-trigger/restart, текст+медиа события, durable
    media после prune/restart, honest partial failure, 12 полезных шагов без
    обрезания;
  - 29 проверок scope/pricing: динамический каталог, chat override,
    cross-chat isolation, task scope, критические/global запреты, emergency
    stop, owner-free/цены/zero/missing/disabled, action price.
- DET `photo_repeat` (25/25 PASS, `checks/combined-seams.json`):
  - естественный вход (сохранён как `source_text`):
    «Бот, теперь ты 7 дней отправляешь эту фотографию в ответ на каждое
    сообщение указанного участника»;
  - реальное сообщение с photo (file_id зарегистрирован в виртуальном
    Telegram) → `media_references.persist_message_media_async`: durable
    `med_…`, байты равны PNG, публичный ref без raw `file_id`;
  - план (детерминированная фикстура на границе LLM, LLM-догма):
    `trigger event message author="Слава"`, `deliver` с `media.asset_id` и
    `reply_to $ref event.message_id`, `expires_at now+7d`; реальный
    `shop_task_plan.validate_plan` разрешает алиас в uid 55001, отклоняет
    выдуманный `asset_id` и неизвестного автора;
  - реальные `create_directive` + `notify_event` + `DirectiveRunner` +
    virtual Telegram: доставлено ровно на сообщения целевого участника
    (2001, 2003), не на чужое (2002), повтор update не дублирует; после
    process-like restart (новый DB/executor/runner) доставка продолжается на
    2004; после 7-дневного срока директива `expired`, новых доставок нет;
    байты вложений в доставках равны исходному PNG;
  - статическая проверка `no_hardcoded_photo_repeat_phrase_handler`: в
    `services/handlers/web/config/filters/tools` нет обработчика/строки с
    этой фразой (универсальный контур planner/directive).
- DET `media_kind_first_*` (7 проверок) + `media_descriptor_*` (6 проверок):
  photo/document/animation/voice/video_note/audio/video — явный kind
  побеждает MIME, reply сохраняется; публичные дескрипторы всех 6 видов не
  раскрывают raw `file_id`.
- PYTEST `pytest-universal.log`: **322 passed** (agency + followup,
  scope, media/events + review-fixes, params/integration, self-code, base
  integration, virtual E2E/agentic execution, managed directives full
  sequence). `media-selfcode-named.log`: **73 passed** (media events/review
  fixes + self-code, включая reply/current/event media, recognition→factcheck
  handoff, fetch/search/download/send, kind-first, durable refs).
- Ограничение: реальная LLM-семантика свободного входа и распознавание
  изображений настоящей моделью в этом контейнере не проверялись
  (`GAPS.md`); детерминированные фикстуры доказывают контракт/эффекты, но не
  понимание языка.

## C. Модерация: голосование/оплата/опрос/бессрочный бан/reconcile

- PYTEST `checks/p0ab-named.log`: **37 passed** — реальный durable
  vote/order/grant/effect stack с StatefulBot: A01 бессрочный бан и рестарт,
  A02 голоса/смена/рестарт, A03 дубликаты/параллель, A04 граница срока и
  финализация, A05 downtime при всех LLM down, A06 crash до Telegram, A07
  Telegram применил/ответ потерян, A08 429/permanent/ambiguous, A09 unpin/UI
  после эффекта, A10 microchat строгое большинство без кворума, A11 разбан
  против старого ban, A12 mute/повторный ban, A13 owner-free/платный/повтор
  оплаты, A14 активные обязательства при рестарте, F01 redeploy/active vote,
  SQLite lock spool, B1–B3 reconcile/классификация/queue.
- `checks/pytest-shop-p0.log`: **352 passed** (включая
  `test_shop_vote_lifecycle`, `test_p0ab_*`, `test_p0c_*`, `test_p0d_*`,
  `test_p0e_*`).

## D. Checkout lifecycle / UX / активные услуги

- DET `checkout_lifecycle` (12/12 PASS, `checks/combined-seams.json`):
  TTL 180с/default setting; создание ожидания 180с; обычный чат/другой
  участник не продлевают; ответ покупателя продлевает; sweep 181с →
  `expired`, карточка без кнопок, заказ/счёт не созданы; stale callback не
  возрождает; новый старт — свежий токен; поздний результат после отмены
  молча игнорируется; unusable: повтор с guard=1 без заказа, полезный ответ
  сбрасывает guard и переводит в confirm, 3 unusable закрывают checkout без
  списания; `requires_prompt=False` для пакета генераций.
- PYTEST `checks/checkout-lifecycle-named.log`: **23 passed** — все
  продуктовые checkout (term expiry, intake expiry, restart, in-flight model
  protection, cancel during model, participant/topic isolation, unusable,
  active view canonical end/buttons/category detail, web payload active
  detail, duplicate chat scope, replaced obligation exclusion, timezone chain,
  vote active_until uses real closes_at, metadata/catalog explanations).
- `pytest-shop-p0.log`: 352 passed (включая `test_shop_web`,
  `test_shop_panel`, `test_shop_window_cleanup_03`,
  `test_shop_panel_lifecycle_58`, `test_shop_checkout_lifecycle_ux_2026_12_15`).

## E. Библиотека промптов: наследование/история/конфликты + чекап

- DET `prompt_checkup_http` (17/17 PASS, `checks/combined-seams.json`):
  реальный FastAPI `create_app` + TestClient + fake PG/journal boundary:
  глобальный save → локальный override → GET versions origin=`chat_override`;
  DELETE inherit → 200, journal=`chat_inherit_reset`, override снят, global
  не скопирован, локальная ревизия осталась в истории и есть activation
  «переход к наследованию»; изменение global сразу видно наследующему чату;
  POST activate исторической ревизии возвращает локальный override, global
  не меняется; конкурентный stale token → 409 без частичной записи; второй
  чат независим; повторное открытие/рестарт (новый ConfigCache/app поверх
  тех же хранилищ) сохраняет состояние.
  - Чекап: глобальный/чатовый `prompts.checkup_system_prompt` через HTTP;
    реальный `CheckupService` с фиксацией system-сообщения: чатовый промпт
    применяется дословно, source=`chat`; после inherit применяется global без
    устаревшего кэша; изменение global достигает чата; восстановление
    локальной версии возвращает source=`chat`; tool-loop сохраняет
    сохранённый промпт, диагностический addendum без «Форма отчёта:»,
    реальный tool call и окончательный ответ модели без дампа tool JSON и без
    программной подмены текста (`result == final_text`).
- PYTEST `checks/prompt-inheritance-named.log`: **8 passed** (включая все
  поддерживаемые чатовые prompt keys, reopen/restart, checkup tool path).
- `pytest-prompt-checkup.log`: **251 passed, 4 failed**. Все 4 падения
  воспроизведены на неизменённой базе `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`
  (`checks/prompt-failures-base.log`): 3× `_FakeLLM.generate(role=...)` в
  устаревшем тесте и 1× prompt canons migration contract; кандидат-специфичных
  падений нет.
- `checks/prompt-audit-migrations.log`: **52 passed**; smoke
  `checks/version-smoke.json`: APP_VERSION 2.58.352, factory set
  `1ade908a92cc`, 122 prompt blocks.

## F. P0: capability routing/zero APINet chat/semantic retry

- DET `provider_selfcode_backup_residual` (P0 часть): embedding-only
  endpoint классифицируется как `embedding_only_endpoint` для chat, явный
  chat endpoint разрешён; классификация 402 `insufficient_balance`
  (non-retry), 403 `insufficient_user_quota` (non-retry), 403 auth, 429
  `rate_limit` (retry); `Retry-After: 30` распарсен и ограничен.
- PYTEST `checks/p0c-named.log`: **26 passed** — реальный `LLMClient` с
  MockTransport: embedding-only fallback отклоняется до HTTP (zero APINet
  chat), 402/403/429/5xx классификация, route/model circuits, C01 storm без
  loop и без APINet chat, C02 автовосстановление, C03 embeddings quota
  fallback независим от chat, durable semantic batch retry с сохранением
  cursor/одним вызовом на pass, 4608 contract, probes/status/recovery.

## G. Self-code, residual limits, backup logic

- DET self-code (3 PASS): реальный `SourceReader`/`ToolRouter` по
  собственному репозиторию кандидата: естественный русский вопрос о памяти
  + search_terms читает реальный файл (`status=ok`, `provider=local_snapshot`,
  `verified=true`, `network_calls=0`); точный символ `save_smart_message`
  находит реальный snippet; `.env` не читается, SECRET не утекает.
- PYTEST `checks/media-selfcode-named.log`: **73 passed**, включая 25
  self-code тестов (natural query без литералов, внешний target не подменяет
  self, reuse/query scoping, denylist). Реальный LLM-ответ на естественный
  вопрос не проверялся (LLM-догма/блокер провайдера).
- DET residual: длинная цель (>300 симв., tail marker) сохраняется в
  `final_goal`/`free_task.goal`, 25 capability не обрезаются; 30 различных
  полезных deliver-шагов одной директивы все доставлены (30/30).
- PYTEST `checks/residual-backup-named.log`: **44 passed** (residual limits
  cycle/progress policy + backup single copy).
- DET backup: code-only release переиспользует единственную проверенную
  копию, не создаёт новую, живая БД не меняется; при отсутствии копии
  code-only отказ. Production backup/restore не выполнялись.

## H. Live Telegram

`python3 -m tools.telegram_e2e.gateway_cli --mode local status` →
`ok=false`, `error.code=network_unavailable`, `details.reason=runner_unreachable`
(exit 5). В изолированном Linux-контейнере нет подключённого
авторизованного Telegram Web/CDP runner; live-действия не выполнялись,
сообщения в «Тестовую» не отправлялись, реальные Stars не тратились.
Статус/чек-лист: `live/telegram-gateway-status.json`.

## I. Попытки и честные падения

- Основной combined harness (93/93) и reused harness (150/150) — PASS.
- `pytest-prompt-checkup.log`: 4 падения, все 4 подтверждены идентичными на
  базе (`checks/prompt-failures-base.log`), не являются регрессиями
  кандидата; лог сохранён без подчистки.
- В ходе разработки независимого harness были ошибочные ожидания самого
  harness (неверный uid из-за общего конфиг-кэша в первой итерации,
  `asyncio.run` внутри event loop, ожидание `requires_prompt=True` у
  personality, отсутствие каталога временной БД). Все исправлены в harness;
  продуктовые дефекты при этом не обнаружены. Финальный прогон сохранён.
- Реальный провайдер/LLM и live Telegram недоступны (см. `GAPS.md`).
