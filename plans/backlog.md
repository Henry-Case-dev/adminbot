# AdminBot — backlog.md (открытые хвосты и неначатые эпики)

> **Реорганизован 2026-10-15 (plans cleanup CLEAN-1).** Полная история бэклога (все закрытые
> раунды 10…10.48 + ASAP 5 целиком, 866 КБ) — **plans/archive/backlog-history-2026-10-15.md**
> (байт-в-байт слепок прежнего файла, включая правки на момент реорганизации).
> Этот файл содержит **только незакрытые пункты**: owner-гейты, не-блокирующие долги ревью,
> исследования и операционные watch-пункты, сгруппированные по раундам-источникам.
> Хвосты приведены по состоянию на дату своего раунда — при касании сверять детали с архивом
> соответствующего раунда в plans/archive/.
> Активная работа ведётся вне этого файла — см. `plans/workflow_state.md` и
> `plans/progress_scope.json` (единственный актуальный реестр задач и прогресса).
> Этот файл — реестр **незакрытых исторических хвостов**; он не дублирует активную очередь.

## Актуальная очередь 25.10.2026 (указатель, не дублировать)

| Задача | Состояние | Где ведётся |
|---|---|---|
| P0 speech corrective (L1, алиасы, Core, FREQUENT, lore) | в работе, ревью среза алиасов | `features/asap-speech-arch/` |
| P0 fact-check: фото, альбомы, пересылка | в работе; причина доказана production-данными | `features/p0-factcheck-media/` |
| ASAP-3 corrective | ре-верификация 48 id после привязки к 2.58.129 | `features/asap3-corrective/` |
| CFG-01…07 | открытые required-строки | `features/cfg/` |
| SOUL-1 | открытые required-строки | `features/soul-1/` |
| ASAP2 direct chat | открытые required-строки | `features/asap2-direct-chat/` |
| ASAP8 v6.3 live correction | открытые required-строки | `features/asap8-v6-3-live-correction/` |
| P0 follow-up nostalgia | WAITING_EXTERNAL: сценарий B ждёт естественного затишья | `features/p0-save-init-ux/` |

Правило: новые находки добавляются сюда как ссылки на feature-карту, а не как текст в этом файле.

## Статус программ (сводка)

- **MCA программа (раунды 10.27–10.48, MCA-01…22)** — ЗАКРЫТА: RELEASED + VERIFIED **2.58.67** (07.10.2026, mca-release; 2.58.31→2.58.67, SQLite v12→v33, каталог 473→523). Историческая шапка 10.27 «IN PROGRESS» в слепке устарела — программа закрыта раундом 10.48.
- **ASAP 5** (asap5-final-fixes) — ЗАКРЫТ: RELEASED + VERIFIED **2.58.69** (07.10.2026).
- **ASAP 8 v6** (asap8-v6-remediation, D01–D14) — ЗАКРЫТА: deployed **2.58.78** (14.10.2026); осознанные остатки и OWNER_VISUAL_PENDING — в разделе «ASAP 8 v6» ниже; доказательства — plans/features/asap8-v6-remediation/.
- **Активно (25.10):** P0 speech corrective + P0 fact-check медиа — см. таблицу «Актуальная очередь» выше и `plans/progress_scope.json`.

## Раунд 10.27 MCA memory-context-autonomy (историческая шапка, сжато)

Полная шапка (волны 0–2, binding-числа, watch-items) — archive/backlog-history-2026-10-15.md.
Суть: 26 фич в 6 волнах «Память, контекст, автономия» (ТЗ v1.8 от 26.09.2026) — все закрыты
через раунды 10.27→10.48; декомпозиция — plans/docs/mca-round1027-plan.md; инварианты: §3 REUSE
(не дублировать Эпики 1–3), §2.4 единый релиз без per-feature деплоев, SECRETS-дисциплина.
Carry-over watch-items волн 0–1 (L-MCA01-5 fencing-token, L-MCA03-8 namespace-отпечаток,
GEN-R20 заполненность ID) — поглощены mca-04b/mca-release (см. их Follow-up ниже).

## ⚡ Открытые хвосты завершённых раундов (реестр)

### ⚡ Follow-up (reconcile ASAP-2, 28.09.2026) — `param-catalog-pg-only-seed-config-exposure` — системный фикс: seeding PG-only ключей param catalog + экспозиция в `GET /api/config` — 🟦 К ПЛАНИРОВАНИЮ (следующий review-раунд; не блокёр)

**Симптом (прод 2.58.33, `plans/archive/mca-asap2-summary-pipeline-round1027/deployment.md` §5):** PG-only ключи каталога (`_SUMMARY_HYBRID_PG_ONLY`, settings_field/code_source = None) пропускаются сидом `pg_db._seed_settings` (ветка `else: continue`), `iter_pg_only()` не используется → строк в `bot_settings` нет → `GET /api/config` их не отдаёт (итерация по PG-строкам) → workspace-вкладка «HYBRID SUMMARY» miniapp скрыта на каждой чистой установке до ручной записи (пайплайн не затронут — кодовые дефолты резолвятся). **Remediation 2.58.33** — data-операция уровня деплоя (сид 14 не-секретных дефолтов, `ON CONFLICT DO NOTHING`; секреты намеренно не сажаются — пусто = наследование основной модели, R17), не системный фикс. **Суть фикса (выбор решения — @Architect будущего раунда):** (а) сид/code_source для PG-only записей каталога, либо (б) синтез catalog-only записей в `GET /api/config`. **Очередность:** следующий review-раунд — кандидат в ASAP/hotfix-трек раунда 10.27+ (вне MCA-волн) либо в ближайший плановый раунд; брать в scope при следующем касании Summary/каталога. Источник — reconcile `mca-asap2-summary-pipeline` (ADR-1027-10, `plans/ARCHITECTURE.md` §101). **Статус после волны §93–§100 (29.09.2026): остаётся открытым** — волна PG-only ключей не добавляла (Δ каталога = 0 во всех 8 фичах, ADR-1027-11 D5); касается Summary-ключей ASAP-2.

### ⚡ Follow-up (reconcile ASAP-2.1, 29.09.2026) — `mca-asap21-summary-quality-ui-cleanup` — три doc-задолженности (не блокёры)

1. **prompt-map-audit.md — поправить вывод T-3965:** «genuinely-custom» прод-промптов оказался артефактом jsonb-пробника — длины мерились по JSON-сериализованной форме значения (ложные дельты «+33…+76» в аудите / «+53/+38/+56/+2» в деплой-расследовании); после `json.loads` все 6 прод-ключей = точные кодовые каноны (L1=R1027, L2/Narrator/Single=R1028). Миграции R1028 сработали строго по контракту (exact-match канон→канон), перезаписи custom не было; **сброс промптов владельцем не нужен и не выполнялся** — новые L2-гарантии (typography/emphasis/finale) активны на проде сразу. Evidence: `plans/archive/mca-asap21-summary-quality-ui-cleanup-round1028/deployment.md` §5.
2. **review.md — рецепт Working-Tree-Hash невоспроизводим:** binding-рецепт ссылается на «полный машинный перечень» тест-файлов, которого нет ни в review.md, ни в репо; байтовый пересчёт манифеста не сошёлся (20+ интерпретаций, проверено @DevOps при префлайне), компенсирующий контроль дрейфа — зелёный (deployment.md §1). При следующей ревизии — переписать binding-рецепт с явным перечнем файлов (прецедент — ASAP-2, раунд 1027: явный перечень «ровно 44 файла» + независимый пересчёт @DevOps, `plans/ARCHITECTURE.md` §101).
3. **L-R1028-3 (pre-existing, вне диффа фичи):** `GET /api/config` без `Cache-Control: no-store` — при полном reload браузер может показать кэшированный срез конфига; усугубляет hash-навигацию SPA (hash-переход не рефетчит `/api/config` — наблюдено на PL acceptance, deployment.md §7.1). Кандидат на no-store фикс в ближайшей UI-волне.

### ⚡ Follow-up (reconcile ASAP-3, 29.09.2026) — `mca-asap3-direct-context-reply-reliability` — находки деплоя 2.58.35 (не блокёры)

1. **Владелец: env-рекомендация `CHAT_MODEL_CONTEXT_WINDOW=131072`.** Прод-модель `deepseek/deepseek-v4.1-flash` отсутствует в карте `MODEL_CONTEXT_WINDOWS` (`services/model_capacity.py`) → `window_source=unknown_fallback` → консервативное окно 16384 (WARN однократный, честный). Деградация безопасного направления (under-allocation — перелива не будет), но Unlimited-бюджет Direct меньше потенциального. Исправление без релиза: env `CHAT_MODEL_CONTEXT_WINDOW=131072` + рестарт; альтернатива — пополнение карты моделей в ближайшем волновом релизе. Evidence: `plans/archive/mca-asap3-direct-context-reply-reliability-round1028/deployment.md` §7, `plans/ARCHITECTURE.md` §103. **Статус после волны §93–§100 (29.09.2026): остаётся открытым** — решение за владельцем (env + рестарт) либо пополнение карты моделей; волна карту `MODEL_CONTEXT_WINDOWS` не меняла.
2. **mca07-каналы `episode-lore`/`vector` — fail-open до релиза волны MCA.** Каналы retrieval-контракта mca-07 `episode-lore` (`db.list_lore_stories`) и `vector` (`memory.retrieve_fact_candidates`) дают WARNING + fail-open: целевые методы лежат в незакоммиченных WIP-дельтах `database.py`/`summary_memory.py` (M-файлы волны, исключены стейджингом релиза 2.58.35). Старый-эпизод контур ASAP-3 работает на закоммиченных каналах exact/lexical/reply_graph (2 живых хита на реальной истории — deployment.md §7.F). Отдельных действий не требует: каналы доедут с релизом волны (fail-open по контракту REUSE); проверить при merge волны, что WARNING исчез. **✅ ЗАКРЫТО релизом волны 2.58.36 (reconcile @Architect 29.09.2026):** каналы доехали в волновом пакете (`6285dd7`); пост-деплой T-4048 — WARNING fail-open `episode-lore`/`vector` на проде исчез, smoke 07 ✓; 2 retrieval-поколения на v18-реестре живы. Дальнейших действий нет.
3. **F8 frozen-hash пины падают на чистом чекауте release-композиции — задокументировать рецепт.** `test_round1025_f8_registry::TestFrozenInvariants` (frozen-SHA256 пины F11 на `ddl`/`routes`) фиксируются Builder'ом на ПОЛНОМ WIP-дереве, а хирургическая release-композиция (только ASAP-хунки) даёт другие хэши → 2 пин-теста падают на чистом чекауте релиза (на проде не воспроизводится — тесты там не гоняются; F8-функционал проверен живым импортом). Прецеденты: ASAP-2.1 (4 пина той же природы, §102) и ASAP-3 (deployment.md §3: 525 passed / 2 failed). Рецепт на будущее: при релизной композиции трактовать эти пины как известный шум ИЛИ фиксировать их от composition-среза; системное решение — при следующем касании F8/каталога. **Прецедент c5cb5a9 (wave-release §93–§100, 29.09.2026):** дрейф пинов подтверждён снова как **CRLF-факт на LF-checkout** — хэши, снятые с рабочего дерева с CRLF-конверсией (Windows autocrlf), не воспроизводятся на чистом LF-checkout при идентичной семантике; не семантический дрейф. Рецепт дополняется: фиксировать frozen-hash пины от eol-нормализованного вида (или git-blob), а не сырого файла рабочего дерева, и при разборе пин-падений сначала исключать eol-фактор.
4. **`wave-package-release` — скоуп сузился:** волновые модули `services/mca_gates.py` / `services/mca_retrieval_context.py` / `services/mca_events.py` вошли verbatim в релиз 2.58.35 через import-closure feat-коммита `2deb287` (+ аддитивная token_counter-дельта `has_protected_spans`/`append_protected_spans`); на момент агрегатного релиза волны их коммитить уже не нужно — планировать остаточный скоуп `mca-release` поверх фактического HEAD (проверять отсутствие дублей в волновом staging-перечне).

### ⚡ Follow-up (reconcile ASAP-3.1, 30.09.2026) — `mca-asap31-auto-budgets-capacity-react` — Auto Budgets / Model Capacity / Summary Window / LLM REACT (выпущено 2.58.37, инцидент-фикс 2.58.38; **архив — `plans/archive/mca-asap31-auto-budgets-capacity-react-round1028/`**) — хвосты (не блокёры)

Источник: `plans/archive/mca-asap31-auto-budgets-capacity-react-round1028/{review.md (round 3), deployment.md, evidence.md}`, `plans/ARCHITECTURE.md` §104, ADR-1028-3 (addendum D-доп.).

1. **L-ASAP31-4 (Low, точность preview):** `services/summary_test_run.py:590` — dry-run-контур («Тестирование») строит `build_fact_package` БЕЗ resolver-бюджета (static default) → на больших окнах preview может показать усечение/непригодность вместо полного результата. Публикации нет (0 публикаций), пустой результат fail-closed (`TEST_PACKAGE_NOT_DELIVERABLE`); класс инцидента не затрагивает. Fix: прокинуть `budget` и в dry-run.
2. **L-ASAP31-6 (Low, косметика телеметрии):** `SUMMARY_COVERAGE_DEGRADED` переиспользован с `reason="near_empty_package"`, `coverage=0.0` для события уровня пакетного бюджета (не L1-coverage) → в Analytics `coverage=0%` может читаться как «L1 потерял окно»; reason различает, не саммис-лидинг. Fix: отдельный сигнал/поле для near-empty.
3. **M-ASAP31-2 (Medium, carry-over r1/r2):** tool-loop путь Direct без `fallback_payload_adapter` — при tool-конфигурации + сбое primary + fallback с меньшим окном инвариант «fallback не получает oversized primary payload» (§42) не гарантирован; отказ громкий, fail-soft сохранён. Follow-up: прокинуть factory в tool-путь.
4. **carry-over L-ASAP31-1/2/3 (Low):** события `AUTO_CONTEXT_BUDGET`/`MODEL_CAPACITY_RESOLVED` эмитятся и на read-side `collect_slots` (шум observability); `capacity.runtime`=None в §25-shape; Dynamic=full-budget → мониторить p95 Direct после деплоя.
5. **НОВАЯ задача (исследование): семантика `FACT_PACKAGE_TRUNCATED`.** Владелец считает отдельной проблемой. За окно 60 ч — 6 событий: `skipped_fragments/limit` = 223/19135, 93/19135, 311/18661, 354/18661, 267/18661, 136/106550. Наблюдение: событие эмитится при `skipped_fragments>0` (в т.ч. от per-topic cap), поэтому «truncated» при `estimated << limit` — семантика кап, не бюджетный потолок. Развести в отчётности/событии **per-topic cap vs бюджетный потолок**; оценить, требует ли per-topic cap пересмотра. Источник: deployment.md §6.
6. **Владельцу — пустая публикация `msg 1120810`** (крон 19:00 UTC 29.09.2026, `PUBLISH_RICH_COMPLETE`): кандидат на удаление. **НЕ удалять без прямого указания владельца.**
7. **watch-item — крон-прогон 07:00 UTC и далее.** При провайдерском таймауте ожидание: `L1_FALLBACK_PACKAGE` c `fragments>0`/`chronology>0` ЛИБО `LEGACY_FALLBACK`, но **НИКОГДА** пустой пакет в `L2_START` и **НИКОГДА** мета-текст в публикации; при деградации — `SUMMARY_COVERAGE_DEGRADED reason=near_empty_package` / WARN `PACKAGE_NEAR_EMPTY`. Команда/чеклист — deployment.md §6.

### ⚡ Follow-up (reconcile EXTRA `extra-cover-style-pipeline`, 30.09.2026) — опциональный Cover Style post-processor (выпущено 2.58.39; **архив — `plans/archive/extra-cover-style-pipeline-round1029/`**, `plans/ARCHITECTURE.md` §105) — хвосты (не блокёры; corrective scope поглощён ASAP-3.2 §92+)

> **⚠️ Обновление 30.09.2026 (владелец, §92–§135 `current_task.md`):** прод-реализация EXTRA 2.58.39 **не принята владельцем** — seeded стиль отсутствует в UI, seed-ассеты не видны, save → `save failed`; confirmed root cause — PgDatabase-vs-asyncpg.Pool contract break (§93–§96: тесты прошли из-за fake pool/monkeypatch). **Все нижеописанные хвосты включены в corrective scope ASAP-3.2 (`asap-32-runtime-reliability-graphrag-provider-discovery`, T-4218…T-4227)** — не вести как отдельный hotfix-эпик. Erratum для deployment.md EXTRA — задача T-4226/T-4240.

Источник: `plans/archive/extra-cover-style-pipeline-round1029/{review.md (round 2), deployment.md §0.3/§0.8}`, `plans/ARCHITECTURE.md` §105, ADR-1028-4 §7.

1. **D8 (owner-decision): стартовое значение counter сида.** `medved_press` задеплоен с обратимым дефолтом `counter_value=0` → следующий выпуск = 1. Ожидается решение владельца о стартовом номере (`SEEDED_COUNTER_START`). Изменение — data/seed-операция, не код; блокером деплоя не было.
2. **DC-4 (product precondition, owner): edit-capable image-провайдер в Connections.** `models.image_style_base_url`/`_model` и `keys.image_style_api_key` пусты → `connection_status.configured=False`, `edit_supported=None`; **живой style-success и visual §85/§86** (замена чужого логотипа, отсутствие дубля PERMsoc, нормализация номера) недоступны до настройки провайдера — пока база публикуется корректно (§38-сообщение). Сюда же — **живой async restart-resume polling** (store-уровень resume из `task_jobs` подтверждён; живой async-провайдер не настроен).
3. **`update_reference` rowcount → 200 (non-blocking).** `services/cover_style_registry.py` использует `bool(getattr(cursor,"rowcount",1))`, тогда как asyncpg `conn.execute()` возвращает строку статуса (прод-факт: `"UPDATE 0"`), а не курсор с `rowcount` → всегда `ok=True`; PUT на несуществующий `ref_id` отдаёт **200**, а не 404 (ветка `reference not found` недостижима). Валидный путь (существующий ref) работает корректно. Решение 200-vs-404 — при следующем касании Registry. **Статус после хотфикса 2.58.43 (01.10.2026): остаётся открытым, non-blocking** — хотфикс трогал только `cover_style_select` (chat_params-путь), методы Registry не затронуты.
4. **L-EXTRA-6 (Low, §42/§43, hygiene):** `TaskJobStore.save_checkpoint` пишет чекпойнт в ту же колонку `payload`, где `enqueue` хранит бизнес-payload (`chat_id/correlation_id/style_id/mode`) → первый `_persist_state` перезаписывает исходные атрибуты джобы. На resume безопасно (читается «cursor», `enqueue` — `INSERT OR IGNORE`), потребителей исходных полей нет.
5. **L-EXTRA-7 (Low, §43, scope):** детерминированный ключ `cover_job_key` строится из `correlation_id` = UUID4 на каждый запуск → end-to-end resume **через реальный рестарт процесса** требует того же `summary_run_id`; если рестарт порождает новый run-id — старт будет новым `cov_…`. Unit-уровень resume из `task_jobs` (DoD-25) подтверждён; кросс-рестарт на стабильном run-id — re-check при появлении async-провайдера (DC-4).
6. **L-EXTRA-8 (Low, §29/§63, edge):** `duplicate_profile` копирует `preview_revision` исходника, тогда как новая строка получает `revision=1` → копия сразу помечается stale с чужим preview (косметика; ожидалось бы «пример актуален для копии»).
7. **L-EXTRA-9 (Low, §10, hygiene):** `cover_test_style` возвращает `preview_stale=False` константой, не пересчитывая при рассинхроне revision/записи; потребителей кроме UI нет.
8. **Provenance early-branch skip (Low, §30):** ранние ветки `run_style_job` (`cover_styles_disabled`/`no_style`/`base_failed`/`edit_unsupported`) возвращаются до `_record_provenance` → строка provenance для них не пишется. Не регресс (эти стадии не доходят до Style Edit).
9. **PG real-pool coverage (Low, test-fidelity):** DB-тесты Registry/asset/counter используют in-memory `_FakePg`; реальная asyncpg-семантика (`ON CONFLICT`, partial unique, `UPDATE … RETURNING`, `rowcount` на строке статуса) в unit не покрыта. Прод-проверки §0.3 (**DDL ×2, real-pool CRUD, counter concurrency 1..10**) **выполнены 9/9**, но постоянного тестового покрытия на боевом PG нет — кандидат на real-PG-тест при следующем касании Registry.

### ⚡ Follow-up (reconcile ASAP-3.2, 01.10.2026) — `asap-32-runtime-reliability-graphrag-provider-discovery` — полный релиз D1–D14 выпущен 2.58.40 VERIFIED (прод `4cb267a`, feat `0483386`; архитектура — ADR-1028-5 D1–D14 Accepted; `plans/ARCHITECTURE.md` §106) — хвосты (не блокёры)

Источник: `plans/archive/asap-32-runtime-reliability-round1029/deployment-round2.md` (второй цикл, §7–§9) + `plans/archive/asap-32-runtime-reliability-round1029/{review.md (round 2), adr-1028-5-runtime-reliability.md («Прод-валидация — полный релиз D1–D14»)}`.

1. **GraphRAG rebuild — resume после honest-fail на лимитах Gemini:** джоба `graph_facts_vec` gen=1 при исчерпании лимитов эмбеддинг-провайдера честно перешла в терминальный `failed` (LLMRateLimitError, 429 free-tier; ротация ключей/fallback работают, темп ограничен) после checkpoint **2500/15013** — терминальное состояние вместо вечного `building` (старый класс бага устранён). Джоба resumable: продолжится с checkpoint при следующем рестарте (§85 background completion); активация — автоматически после validation по 9 критериям; до активации прод FTS-serviceable. Ручная проверка: `journalctl -u admin_bot | grep EMBEDDING_GENERATION_*`, read-only `task_jobs` (kind=graphrag_rebuild).
2. **smart_archive rebuild — `failed/knn_smoke_failed` (processed=0) fail-soft:** вторичный индекс; предполагаемая причина — недостаточно фактов для KNN-smoke; fail-soft designed (FTS serviceable, на важность не влияет). Разбор root cause и политика повторного запуска — при следующем касании GraphRAG (не блокёр).
3. **Владелец — live paid generation (T-4234) + authenticated browser acceptance (T-4227):** Media-политика/адаптеры и `/api/cover/*` доказаны на проде резолвером, контракт-тестами и unauth-гейтами (401); платные image-вызовы не триггерились из DevOps-сессии; 20-пунктовая authenticated browser acceptance требует реальной Telegram-сессии владельца (miniapp вне Telegram честно гардится; unauth-smoke пройден — 0 консольных ошибок приложения). Запуск — штатно владельцем через бота; до тех пор production acceptance этих пунктов не заявлять (no-false-acceptance §133).
4. **Владельцу — пустая публикация `msg 1120810` (крон 19:00 UTC 29.09.2026): удаление — только по прямому указанию владельца** (перекрёстная ссылка — Follow-up ASAP-3.1 выше, п.6; класс инцидента закрыт 2.58.40, само сообщение не трогаем).
5. **Non-blocking хвосты ревью:** L-ASAP32-1…5 (Round 1, в силе по своим зонам) + N-ASAP32-6 (Round 2 — validate↔activate GraphRAG не выделен в отдельный тест; при касании — вынести). Незакоммиченных артефактов ASAP-3.2 не осталось — зона D (7 asap32-тестов, `services/media_execution.py`, `tools/ui_asap32_cover_styles_e2e.py`) закоммичена в `0483386` и задеплоена. Остаются: estimator-коэффициенты Media — финализация @Architect по реальным прод-данным; kill-switch OFF-паритет Decision. Крон-саммари 01:00 UTC: watch цикла 1 самоудаляющийся, первый прогон на полном D1–D14 коде — штатное наблюдение (deployment.md §7); аномалия → откат по deployment.md §8.

### ⚡ Follow-up (reconcile mca-04b `dossier-rebuild`, 01.10.2026) — полный релиз выпущен 2.58.41 VERIFIED (прод `cf33e6d`, feat `8281434` — 56 файлов; **архив — `plans/archive/mca-04b-dossier-rebuild-round1029/`**; архитектура — ADR-1027-9 D1–D14 Accepted; `plans/ARCHITECTURE.md` §107; миграция SQLite v19→v20 идемпотентно 03:27 UTC, health 200, данные целы, бэкап pre_v20 1153 MB) — хвосты (не блокёры)

1. **Владелец — live-пересборка всей истории (платные LLM).** Механизм `rebuild_dossier_full` (keyset-проход по snapshot boundary, batch-состояния с честной финализацией — бюджет/ошибка/отмена дают `paused`/`failed`, никогда ложный `completed`) задеплоен и жив на проде (стадии v2 + admin-API 401 unauth); фактический запуск полной пересборки создаёт платные LLM-вызовы по всей истории чата — сознательно оставлен владельцу (штатно через admin-API/UI miniapp). До запуска live-приёмку A95 (precision/recall Лехи/Васи/Ярика на полной истории) не заявлять (no-false-acceptance §133). Прогресс/стадии — реестр `dossier.rebuild` + `mca_pipeline_runs` (мca-17a-корреляция); фон: 1 активный LLM batch/чат, приоритет прямых ответов сохранён.
2. **GEN-R20 → `mca-release` (в силе).** Фактическая заполненность ID автора/сообщения/чата, reply-связей и пересечения импорт↔live на прод-БД (после миграции v20 и namespace v2 `import:<export_id>:<v2>`) — сверяется на фиче `mca-release` вместе с migration smoke/manifest kill-switch (перекрёстная запись — Wave 1 §96.4/§98.4). До этого ручных переклассификаций `confirmed`-фактов не запускать — реклассификация идёт только через staging+activation (D7/D8).
3. **Наблюдение за фоном (не действие):** миграция v20 одноразовая, повторный старт — no-op (self-guard проверен); kill-switches 8 ON без env-переопределений; при деградации — soft-откат `MCA_DOSSIER_REBUILD_ENABLED=false` (legacy байт-в-байт) / cold revert `4cb267a` (2.58.40) / restore бэкапа `local_database_20261001-031932_pre_v20.db` (пути — deployment.md §8, ADR «Prod-валидация»).

### ⚡ Follow-up (reconcile mca-05 `episodes-stories`, 01.10.2026) — полный релиз выпущен 2.58.42 VERIFIED (прод feat `9053fd5` — 50 файлов, +5527/−38; **архив — `plans/archive/mca-05-episodes-stories-round1029/`**; архитектура — ADR-1027-12 D1–D13 Accepted; `plans/ARCHITECTURE.md` §108; миграция SQLite v20→v21 идемпотентно 08:11:21 UTC, health 200, данные целы, бэкап pre_v21 1.28 GB; send-path 0, ladder/parity 63 на проде) — хвосты (не блокёры)

Источник: `plans/archive/mca-05-episodes-stories-round1029/deployment.md` (VERIFIED) + ADR-1027-12 («Прод-валидация»).

1. **Владелец — live LLM-извлечение (`episodes.build`).** Пайплайн задеплоен и жив (реестр процессов `episodes.build`/`episodes.backfill`/`episodes.timeline`, события витрины `story_*` пост-коммит, офлайн-валидаторы контракта зелёные), но таблицы v21 пустые — наполнение только через episodes.build/backfill, а фактический запуск создаёт платные LLM-вызовы по истории чата — сознательно оставлен владельцем (аналог GEN-R20 mca-04b). До live-прогона приёмку извлечения на прод-объёмах не заявлять (no-false-acceptance); первый прогон покажет скорость/стоимость на прод-объёмах.
2. **Episode backfill НЕ включён до wired worker-budget (M-MCA05-3 — обязательное условие релиза, в силе).** Прод-вызывателя `enqueue_episodes_backfill` нет; включать только после подключения к worker-бюджету. Инвариант: budget exhaustion → `paused` (`story_backfill_paused_budget`), никогда ложный `completed`; 1 активный LLM batch/чат + direct-priority сохраняются.
3. **`mca-12-miniapp-stories` (Wave 5) — следующая волна UI-витрины.** Контракт готов: модель с версиями/merge/split/redirect/CAS/overrides + события `story_discovered/story_extended/source_linked/contradiction_found/story_rebuilt` (имена §16.1) + redirect-резолв фасадом. Non-blocking долг ревью **M-MCA05-2** (unchanged-детектор без claims/участников/дат) — закрыть до mca-12; N1/N2/N3 + L1–L6 — по своим зонам.
4. **Наблюдение за фоном (не действие):** миграция v21 одноразовая, повторный старт — no-op; kill-switches 4+2 ON без env-переопределений; legacy `lore_stories` не тронут (0 строк); при деградации — soft-откат `MCA_EPISODES_ENABLED=false` (legacy-паритет, v21-объекты старым кодом не читаются) / cold revert `cf33e6d` / restore бэкапа `local_database_20261001-080155_pre_v21.db` (deployment.md §8).

### ⚡ Follow-up (reconcile hotfix `cover-style-save-hotfix`, 01.10.2026) — выбор стиля обложки → «save failed» исправлен, 2.58.43 VERIFIED (прод `9906c9d`, feat `f1057db`; dir (архив) — `plans/archive/hotfix-cover-style-select-save-round1029/`; review `Approved for release`, NO DDL; prod-валидация вписана в ADR-1028-5, история №5) — хвосты (не блокёры)

Источник: `plans/archive/hotfix-cover-style-select-save-round1029/{evidence.md, review.md, deployment.md}`, ADR-1028-5 D14 («Прод-валидация 2.58.43»), `plans/ARCHITECTURE.md` §105 (база Cover Style).

1. **L-HOTFIX-1 (Low, гонка RMW — унаследованный паттерн):** read-modify-write в `cover_style_select` неатомарен (нет optimistic-токена `expected_updated_at`) — конкурентный writer между чтением и записью потеряет свои override-правки. Тот же паттерн у принятого прецедента `web/api/routes.py:967-980` (chat param reset) — хотфикс следует установленной практике. Оптимистичный токен — отдельное улучшение при следующем касании chat_params.
2. **L-HOTFIX-2 (Low, pre-existing, вне скоупа хотфикса):** `/cover/select` авторизует только глобальный `access` и пишет chat_params по client-supplied `chat_id` без per-chat проверки членства — это §135-дизайн («выбор — access»), существовал pre-fix. Наблюдение для будущей permission-волны (рядом с T-4222-матрицей).
3. **`update_reference` rowcount → 200 (non-blocking) — остаётся открытым:** хотфикс Registry не трогал; запись — Follow-up EXTRA выше, п.3.

### ⚡ Follow-up (reconcile mca-22 `attribution-memory-coherence`, 02.10.2026) — полный релиз D1–D10 выпущен 2.58.44 VERIFIED (прод feat `9c78760`, prod-HEAD `aa9031a` + deploy-doc `7e33d9f`; dir фичи — `plans/archive/mca-22-attribution-memory-coherence-round1029/` (архивировано @PM 02.10.2026); архитектура — ADR-1028-6 D1–D10 Accepted; `plans/ARCHITECTURE.md` §109; миграция SQLite v21→v22 идемпотентно 16:19:22 UTC, health 200, данные целы, авто-бэкап pre_v22 1.2 GiB; ladder/parity 82 на проде) — хвосты (не блокёры)

Источник: `plans/archive/mca-22-attribution-memory-coherence-round1029/deployment.md` (VERIFIED) + ADR-1028-6 («Прод-валидация и история статуса»).

1. *(дубль ASAP-3.2 п.1 — первоисточник там; остаётся открытым)* **GraphRAG rebuild — resume.** Джоба `graph_facts_vec` gen=1 стоит терминально `failed` на checkpoint 2500/15013 (429 free-tier Gemini); resume с checkpoint — при рестарте, активация автоматически после 9-критериальной validation; до активации прод FTS-serviceable. Error-фон деплоя mca-22 — тот же класс (6× embed-429 16:22 UTC, вкл. 1 traceback `graphrag_rebuild._embed`); mca-22 embed-путь не трогает. Разбор/политика повторного запуска — при следующем касании GraphRAG (не блокёр).
2. **smart_archive rebuild — `failed/knn_smoke_failed` (processed=0) fail-soft — остаётся открытым** (перенос Follow-up ASAP-3.2 п.2; mca-22 не затрагивал): предполагаемая причина — недостаточно фактов для KNN-smoke; вторичный индекс, FTS serviceable, на важность не влияет. Разбор root cause и политика повторного запуска — при следующем касании GraphRAG (не блокёр).
3. **Владелец — live-смоук §37 (T-4319) + authenticated browser acceptance (T-4317/T-4320).** API-слой mca-22 доказан на проде (ladder/parity 82 вкл. OFF-паритет, attribution trace/metrics 401 unauth), но ledger пуст (0 строк) до первого direct-ответа, и live-приёмка не заявляется (no-false-acceptance §133): direct Q&A → строка `mca_bot_outputs` (kind=direct_reply); повторная доставка того же update спустя >5 мин → `DIRECT_UPDATE_DEDUP_HIT` без второго ответа; новый текст → fresh generation; коррекционная фраза при provenance-факте → `conflicting` + contradicts-link; admin-сессия → 200 от trace/metrics. UI-виджеты Attribution Trace — вне скоупа 2.58.44 (`web/app.js` вне диффа); authenticated browser acceptance требует реальной Telegram-сессии владельца (miniapp вне Telegram честно гардится; unauth-smoke 0 ошибок приложения — прецедент ASAP-3.2 T-4227). Хвост edit→revision ledger-строка (T-4287) — с этим же UI-инкрементом.
4. **Исследование семантики `FACT_PACKAGE_TRUNCATED` — задача Follow-up ASAP-3.1 п.5, остаётся открытой (владелец считает отдельной проблемой).** За окно 60 ч — 6 событий (skipped_fragments/limit: 223/19135, 93/19135, 311/18661, 354/18661, 267/18661, 136/106550); событие эмитится при `skipped_fragments>0` в т.ч. от per-topic cap → «truncated» при `estimated << limit` — семантика кап, не бюджетный потолок. Развести в событии/отчётности per-topic cap vs бюджетный потолок; оценить, требует ли per-topic cap пересмотра.
5. **Диск прод-сервера (операционный долг владельца, из инцидента деплоя mca-22):** после стабилизации свободно 4.6 G (84%), из них 1.2 G — новый авто-бэкап pre_v22; следующая DDL-миграция требует ≥2.7 G запаса (guard mca-14 ×2.0) — места впритык. Рекомендация: ревизия старых `pre_migration_*`/`local_database.db.bak.*` + journal vacuum (deployment.md §4; сохранены pre_v22 `pre_migration_20261001_161922.db` 1.2 GiB и pre_v21 1.19 GiB как якоря restore).

### ⚡ Follow-up (reconcile ASAP-4, 02.10.2026) — эпик выпущен 2.58.45 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/asap-4-embedding-graphrag-cover-runtime-round1030/deployment.md` (VERIFIED) + ADR-1028-7 («Прод-валидация и история»).

1. **Owner live-приёмка (PENDING OWNER, no-false-acceptance):** **T-4447** live embeddings (платные вызовы; оба индекса `graph_facts_vec`/`smart_archive` → ACTIVE + live KNN; сейчас оба `building` с checkpoint), **T-4448** live Medved Press — precondition **DC-4** (edit connection/model не задан — владелец-гейт), **T-4449** live full window (окно 600–700+, coverage 100% на проде). После реальных прогонов: §50.62/§50.64 live-метрики Hybrid Writer и оживление SUMMARY_*/COVER_* эмиссии на прод-данных (Inspector честно покажет; транспорт и read-path доказаны browser-сьютом §61.16).
2. **Async batch enablement:** `EMBED_ASYNC_BATCH_ENABLED` остаётся **OFF** (default); включение — только после live-верификации контракта Batch API на проде (gated-опция ADR-1028-7 D1.6).
3. **Долги (non-blocking, в силе):** **L-ASAP4-E2** — `run_list_entry`: статус `empty` → бейдж «Здоров» в списке runs (расхождение с «Не завершён» view-пути; закрыть той же нормализацией, что M-ASAP4-E1), **L-ASAP4-E3** — структурные invalid_reason'ы вне `REASON_CODES` → ✕-узлы без человекочитаемой причины (счётчики не искажены), **L-ASAP4-7** — прямой тест `REGISTRY.load_group_states` (restart-персистентность quota-групп), **L-ASAP4-8** — вестижный always-true assert в `test_embedding_control_plane_asap4.py:638-639` (косметика), **L-ASAP4-9** — полные pytest-прогоны только detached-джобой (Task Scheduler); PowerShell-пайп не использовать.
4. **Диск 81% watch (операционный долг владельца):** 81% used / 4.4G free; guard mca-14 требует ≈2.65G — запас достаточен, но после инцидента mca-22 (89%/1.5G) держать на радаре; при следующей DDL — ревизия старых `pre_migration_*` (pre_v23 `pre_migration_20261002_101544.db` — якорь restore, не удалять).

### ⚡ Follow-up (reconcile ASAP 4.1, 03.10.2026) — выпущено 2.58.47 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/asap-4-1-durable-whole-window-summary-round1031/deployment.md` (VERIFIED) + ADR-1028-8 («Прод-валидация и история»).

1. **PENDING OWNER — PO-1…PO-5 (no-false-acceptance, платные/owner-ресурсы):**
   - **PO-1** реальные 839-сообщения прогоны саммари — полный durable-контур на живом распределении; мониторинг первых реальных run'ов в `summary_runs`.
   - **PO-2** живой Medved Press — cover-лестница на реальном пайплайне издательства (precondition DC-4 остаётся владельцем-гейтом).
   - **PO-3** Mode A/B live-включение — контрактные слоты (дефолт OFF); запланированы отдельными фичами.
   - **PO-4** прод-замеры latency/токенов supervised-контура (L1≤2/L2≤6 бюджеты на живых данных).
   - **PO-5** аутентифицированный Run Inspector обзор — admin-сессия владельца (unauth-гейты 401 верифицированы, UI-каркас smoke-проверен desktop+mobile).
2. **6 Low долгов (non-blocking, review.md):** **L-ASAP41-1** иерархический Writer (CAPACITY_OVERFLOW) пропускает semantic review (видимо, прецедент paged-L2; evidence-slices reviewer — отложенный апгрейд), **L-ASAP41-2** stage-level resume skip — докат пере-прегоняет LLM-стадии по immutable snapshot (persist map/draft-артефактов — отдельное решение), **L-ASAP41-3** `SupervisedCallState.http_attempts` — счётная косметика потолка ≤4, **L-ASAP41-4** `purge_summary_source_windows_gated` fail-open к ungated purge (потери контента нет), **L-ASAP41-5** (pre-existing) флап `test_betterstack_handler::test_real_302_not_followed_by_opener`, **L-ASAP41-6** (pre-existing; 12.11.2026 сверено и уточнено — это ЕДИНСТВЕННАЯ запись по этой паре, второй не заводить) два guard'а «diff против старого baseline»: `tests/test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff` и `tests/test_unified_image_request_round1026.py::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline`. Факт: 2 failed / 77 passed — одинаково на базе c087253d и на ветке правки оснований c4c01a1f, то есть предсуществующее и правкой не привнесено. Причина не в продукте, а в протухшем allowlist: в diff от baseline `pre-round1026-a1`/`e8646af` попадают законно изменённые позже файлы `web/api/access.py`, `web/api/avatars.py`, `web/request_status.py`, которых в списке этих guard'ов нет. Лечение: добавить их в allowlist с санкционной NOTE-записью (прецедент уже есть в самих тестах) либо перевести guard на актуальный baseline; к коду правок памяти отношение нулевое.
3. **NATURAL RESUME GraphRAG-потока подтверждён ~10:45 UTC** (03.10.2026) — известный asap-4 cooldown-контур (вне скоупа эпика) сам восстановился по расписанию; corrective pass хвост 2.58.46 закрыт.

### ⚡ Follow-up (reconcile ASAP 4.2, 04.10.2026) — выпущено 2.58.48 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/asap-4-2-summary-surgical-reliability-round1032/{deployment.md (VERIFIED), canary-evidence.md, review.md}` + ADR-1028-10 («Прод-валидация и история»).

1. **PENDING OWNER — PO-2…PO-5 (no-false-acceptance, платные/owner-ресурсы):** **PO-2** реальный 1480-Summary run — Hybrid выживает / Legacy NOT used; **PO-3** живой Medved Press styled cover (реальный edit 2xx + реальный image); **PO-4** Test Style не публичный / без расхода счётчика (нет file-picker, preview persist); **PO-5** stale sha `style_example_01/02` проверка + аутентифицированный обзор (provider-смена → re-resolve, `800` не протекает в лимит). **PO-1 (route `qwen-image-3-pro` → `image_api`) закрыт** REAL canary b.
2. **5 Low долгов (non-blocking, review.md):** **L-ASAP42-2** T-4807 audit не завершён (grep «старых FactPackage-only формулировок» + вычистка R1030-канона; live-канон anchor-space активен, старый сохранён как OFF-слепок), **L-ASAP42-3** v2-map budget-compaction > MAX_THREADS не реализована (WHOLE_WINDOW-capacity огибает cap; осознанный bounded follow-up), **L-ASAP42-4** обновлённый `SEEDED_INSTRUCTION` (T-4817) только для свежих инсталляций (прод-seeded сохраняет прежнюю — идемпотентность корректна; решение за владельцем, связано с PO-5), **L-ASAP42-5** `_public_profile(saved)` default `viewer_is_admin=True` (seeded недостижимо не-админу, hygiene), **L-ASAP42-6** canary edit-result (1 471 019 B, sha `da92902d9ecd`) невоспроизводим по байтам (парковка удалена; повтор — только при следующей платной live-сессии).
3. **SSH-22 fleet note (операционный факт, не дефект):** прямой SSH в начинавшийся рейс таймаутил (транзиентный flap сетевого окна), порт 22 восстановился спустя минуты; повторные пробы альтернативных портов (2222/2200/22022/8022/2022) закрыты — маршрута нет; финальное соединение удачно, на результат деплоя не повлияло. Учесть при следующих рейсах: не форсировать смену порта, переждать окно.

### ⚡ Follow-up (reconcile mca-06, 04.10.2026) — выпущено 2.58.49 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/mca-06-sleep-paradigms-round1034/{deployment.md (VERIFIED), review.md}` + ADR-1028-9 («Прод-валидация и история»).

1. **PENDING OWNER — no-false-acceptance (THR-15, платные/окно):** **live deep sleep прогон** — живой `sleep.deep`-run (run-row + `report_json` §7.2 + 8 групп) требует платных LLM-вызовов; на проде `pipeline_type counts = []` (NOT_VERIFIED-with-причиной). **Окно `DEEP_SLEEP_TRIGGER=after_sleep`** (~02:30 UTC) требует **owner-сверки** окна/бюджета перед ручным запуском. **Episodes pool = 0** — `mca-05` live-извлечение эпизодов не запускалось (owner-scope). **mca-17c** — браузерный рендер chain-UI (карточка delta) — зона следующей фичи (doc-only для mca-06).
2. **Low долги (non-blocking, review.md):** **L-1** — dedicated OFF-тест `MCA_DREAM_HISTORICAL_PROFILE_ENABLED` (`test_profile_off_uses_legacy_rag_channel`) — **закрыт** round-2; **L-2** — bump-нотация spec/ADR 2.58.48→2.58.49 — **закрыта** в release-коммите; **L-3** — UI-метка `unchanged` (`_DEEP_REASON_MAP` + `app.js`) — UI-часть перенесена в mca-17c (raw-статусы остаются различимыми), dedicated OFF-паритет покрыт round-2.

### ⚡ Follow-up (reconcile ASAP 4.4, 05.10.2026) — выпущено 2.58.52/53/54 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/asap-4-4-final-live-closure-round1034/{deployment.md (VERIFIED §1–§12), review.md, evidence.md}` + контуры ADR-1028.

1. **Текст Summary — Legacy по контентной причине (writer/reviewer, не Z5-механизм).** Живой текст в прогонах 15/16 ушёл в Legacy после работы targeted revision: run 15 — `l2_review_rejected` (`SUMMARY_REVISION_RESULT ok attempt=1`, findings_total=1, revision_fixed=0, review_calls=2); run 16 — writer `invalid_paragraph` (`L2_COMPLETE status=invalid`, paragraphs=0, `LEGACY_FALLBACK l2_unusable`). Причины известные и документированные; **строгость Reviewer не ослаблялась и не ослабляется** ради «зелёного» текста; Z5-механизм работает (правка применяется, stale findings сняты) — это контентный разбор (промпт/ревьюер) при следующем отдельном касании Summary, не механизм-фикс 4.4.
2. **Retro-ограничение Inspector.** События прогонов под 2.58.53 не несли `usage_json`/`state.prompt_diagnostics` → route/compiled/capability source/limit для старых run не восстанавливаются (selection — частично, через durable cover-job); полный F-N3-набор виден с первого persisted-прогона под 2.58.54 (runs 15/16). Backfill старых событий не делался (вне scope, данных нет). Отдельно: у run `25c6c3df…` события не персистировались вовсе — runner без telemetry-флушера (execution-gap раннера, не дефект продукта).
3. **promote-race (Low, принято review §5 Q3).** Микро-окно между promote-check и promote-UPDATE при параллельном завершении Test Style; защита — fingerprint/asset-match гейты, self-heal на следующем Save/Test Style; отдельный version-guard не требуется.
4. **route-TTL 900 s (Low, принято review §5 Q3).** UI и runtime делят route-кэш (у runtime TTL был и раньше) — смена маршрута у провайдера до ~15 мин видна как старая; единая модель «UI показывает то, что исполняет runtime».
5. **coalesce `LIMIT 1` по `task_jobs` без индекса (Low).** Редкий admin drill-down Inspector по `coalesce_key='cover_style:<run_id>'`, bounded, fail-open None; индекс — при следующем касании Inspector.
6. **pre-existing `[I-1]` (не регрессия 4.4).** Стартовые warning'и `embedding pool rotation=none | keys=3` + `SmartModule graph backfill: deferred` — известный контур (2.58.50+, corrective pass); hint печатает новый ключ labels; деградации нет.
7. **carry-over ASAP 4.3 (остаются открытыми в своих зонах).** **L-ASAP43-1** — GET status-endpoint виден любому пользователю с `access` (provider/model/URLs, без секретов); **L-ASAP43-2** — resume с потерянным base-asset использует default brief (восстановление исходного брифа отсутствует).

### ⚡ Follow-up (reconcile mca-08, 05.10.2026) — выпущено 2.58.55 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/mca-08-character-speech-round1035/{deployment.md (VERIFIED), review.md}` + ADR-1028-11 («Прод-валидация и история»).

1. **PENDING OWNER — T-4914 live-приёмка (no-false-acceptance: реальный чат, имитация запрещена).** Короткая инструкция владельцу: в живом чате написать пару реплик и одну scoped-просьбу (`/style ...`) и зафиксировать до/после. Проверяется: сохранённый стиль владельца (не generic-помощник), верные адресаты reply, отсутствие технических вставок (JSON/маркеров), юмор/несогласие без потери смысла, scoped-просьба работает по scope, шутка/сарказм не становятся биографическим фактом. После — T-4915 архив/передача (mca-09/mca-15/mca-17c/mca-18) — ✅ выполнен 05.10.2026.
2. **Findings (review.md T-4912, все non-blocking):** **F-1 Low** — подстрочный clarify-маркер ловит конец длинных слов («он?» в «закон?») → лишний уточняющий инструмент в группе без reply-родителя (эффект только промпт-подсказка ≤1 вопрос + bounded event; данные не искажаются); **F-2 Low (disclosed)** — оценка бюджета speech-блока в legacy-пути без bundle: фактический блок длиннее оценки на ~1 канон-строку (≤~100 симв.; блок ≤500, reserve поглощает); **F-3 Low** — сбой `get_traits` в `resolve_character_context` без warning (fail-open санкционирован; косметика наблюдаемости); **F-4 Low** — внутренняя ошибка form-guard → fail-open «чистый» + warning (путь практически недостижим; fallback-черновик — страховка); **F-5 Low** — миграционные пины `== 25`→`>= 25` по frontier-конвенции (не ослабление: v25-константа фиксируется смежным сравнением, columns-проверки сохранены); **F-6 Info** — чужой dirty/untracked junk (`workflow_state.md`, `mca-round1027-arch-frames.md`, `node_modules/`, `.playwright-mcp/`, `package*.json`, `tools/_ui_asap43_*`) вне дельты.
3. **Builder-notes (классифицированы @Reviewer, non-blocking):** topic-матч токен-в-токен без стемминга (spec §5.4 прямо запрещает LLM-классификатор темы); `/style тема` label = одно слово (Low, UX-асимметрия к message-детектору); `meaning_changed`→`form_guard_rejected` (эквивалент по санкции, 10-го reason-кода нет); `character_layers` — notable-only без stage-маппинга (урок M-ASAP31-2); гипербола не детектируется закрытым классификатором mca-22 (carry-over related-nonblocking — генерация защищена Character_Rules, запись — write-gates mca-22).
4. **Операционное (не хвосты, к сведению):** аварийная полка `pre_migration_20261004_210851.db` (1.3 GB) — restore-якорь v25, не удалять до снятия риска; серверные даты на ~1 сутки отстают от локального календаря ([I-2] deployment.md); junk `pre_migration_*.db-journal` (1 KB) не тронут.

### ⚡ Follow-up (reconcile mca-15, 05.10.2026) — выпущено 2.58.56 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/mca-15-chat-statistics-round1036/{deployment.md (VERIFIED), review.md}` + ADR-1028-12.

1. **PENDING OWNER — T-4940 live-приёмка (no-false-acceptance: реальный чат, имитация запрещена).** Короткая инструкция владельцу: в живом чате сначала подкол/шутка без просьбы — обязательного отчёта быть не должно; затем явная просьба посчитать («сколько сообщений/раз…») — ответ с проверяемым числом, единицей и областью; диагностика — по trace. Архивация/передача (T-4941) — ✅ выполнен 05.10.2026 (DONE-маркер выше).
2. **Findings (review.md T-4938, все non-blocking):** **F-1 Low** — `services/tool_router.py:2697–2703` ключ `stats_recheck` добавлен без гейта K1: при K1 OFF payload несёт инертный `false`-флаг (рекомендован 1-строчный фикс-гейт; не сделан, non-blocking); **F-2 Low** — кандидаты retrieval-expansion (`retrieve()`) без отдельного журнального следа (§24.5 покрыто косвенно, инвариант L-MCA07-5 соблюдён); **F-3 Info** — `social_banter` — зонтичный default-класс прочих реплик (имя неточно; поведение = 2.58.55); **F-4 Info** — чек-боксы tasks.md T-4920–T-4936 не отмечены (статусы проставляются при архивации PM).
3. **Процесс-урок [I-1] (binding):** фичевые биндинги НЕ должны включать непрерывно-редактируемые процесс-журналы — `plans/workflow_state.md` удалён из WTH-манифеста по санкции @Orchestrator (28/28 продуктовых файлов байт-в-байт; новый агрегат `2B2EE1C9409ED0222DB1D33768613214B864B2F598B565BE0B23D1AE19C78FE1`; вердикт не менялся), иначе — ложные drift-срабатывания и ручные фиксы биндинга.
4. **Builder-notes (приняты @Reviewer):** `stats`-схема аддитивна безусловно (K1 гейтит runtime — принято); маркер «раз» может снять обычную реплику («я 5 раз говорил») — принято THR-2/3 (снимается только нарушающее предложение, остальная реплика сохраняется); `source_text` намеренно не подтверждает числа (A41).
5. **Handoff (T-4941, передача):** mca-11 — совместимость count-status `MetricResult` с будущими ToolResult (CA-15-7); mca-16 — числа из ненадёжных агрегатов не reward (AM-10); mca-17c — widget-ID «Измерения, проверки и отказы» (рендер не делался, CA-15-9); mca-09 — граница intent/action-schema (CA-15-8); mca-release — migration smoke/effective state (Δ DDL=0 — тривиально).

### ⚡ Follow-up (reconcile mca-11, 05.10.2026) — выпущено 2.58.57 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/mca-11-tools-costs-round1037/{deployment.md (VERIFIED), review.md (T-4959)}` + ADR-1028-13.

1. **PENDING OWNER — T-4961 live-приёмка (no-false-acceptance: реальный чат/платные вызовы, имитация запрещена).** Короткая инструкция владельцу: в живом чате вызвать ошибочный инструмент → ошибочный статус; неясная доставка → `delivery_unknown` без слепого дубля; в аналитике убедиться, что расходы разделены по назначениям; новые денежные лимиты должны быть OFF (ничего не блокируется). Архив/передача (T-4962) — ✅ выполнен 05.10.2026 (см. DONE-ARCHIVED выше).
2. **Findings (review.md T-4959, все non-blocking):** **F-1 Low** — `services/tool_result.py:450–460`: стадия `account` эмитит `tool_accounting` для ЛЮБОГО непустого `usage` (включая `price_known=true`); сегодня прод-шума нет (все известные usage-продюсеры ставят `price_known=false`) — заметка для mca-09 (свести к notable-only или обновить докстринг); **F-2 Low** — CA-11 bump не входил в ревью-кандидат (DevOps handoff; исполнен в релизе `b88bfb1`); **F-3 Low** — `services/mca_money_limits.py:248–255,285–296` FIFO-reconcile пересмешивает резервы при mixed known/unknown (модуль инертен, runtime-вызовов нет; контракт для mca-09: check→reconcile парно по операции); **F-4 Info** — `MCA_TOOL_TRANSIENT_RETRIES_MAX` reader не потребляется runtime (санкционированный пин для mca-09/10b); **F-5 Info** — K1 OFF + K4 ON: chain-лимитное событие с каноническим `status="denied"` при legacy-склейке `skipped` (документировано, R17-safe); **F-6 Info** — commit-гигиена (debris не стейджить — соблюдено).
3. **Pre-existing reds (2; оба воспроизведены на чистом HEAD `a34e163`; accepted-with-note → backlog):** `tests/test_tool_loop.py::TestChatWithTools::test_query_chat_memory_count_reaches_model` (stale-фраза против released mca-15; зелёный при `MCA_CHAT_STATISTICS_ENABLED=false`; кандидат — 1-строчный micro-fix) и `tests/test_migrate_env_to_pg.py::TestRunDryRun::test_run_created_and_idempotent_skip` (stale-счётчик fixture 22 vs 21).
4. **Open item для @Architect (из ответов Builder/Reviewer):** `llm_client.embed_once` — санкционированной точки записи нет → цены control-plane embeddings остаются невидимыми в леджере (correct-by-design; отдельная запись была бы несанкционированной). Решение — при следующем касании учёта расходов (mca-09/mca-release) либо явная санкция точки записи.
5. **Incidental (не связано с mca-11; known since round1030/1042):** pre-existing embedding 429-quota parking (`parked=1`, `EMBED_QUOTA_KIND_PARKING` fail-closed; `EMBEDDING_GENERATION_PAUSED` graph_facts_vec checkpoint preserved; SmartModule backfill deferred) + `rotation=none group=unknown` WARN — деплоем 2.58.57 не изменилось; трекинг через backlog/monitoring.
6. **Handoff (T-4962, передача):** mca-09 — ToolResult для Decision/tool + контракт check→reconcile (F-3) и notable-only account (F-1); mca-10b — те же инструменты/лимиты + пин retries (F-4); mca-16 — учёт расходов не reward; mca-17c — widget-ID «Tool chain»/единицы; mca-19 — категории платного медиа/vision; mca-release — effective state §20.2 (деньги OFF).

### ⚡ Follow-up (reconcile mca-10a, 05.10.2026) — выпущено 2.58.58 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/mca-10a-random-source-anu-round1038/{deployment.md (VERIFIED), review.md (T-4984 + addendum)}` + ADR-1028-14.

1. **PENDING OWNER — T-4986 live-приёмка (no-false-acceptance: реальный ключ ANU, имитация запрещена).** Короткая инструкция владельцу: вставить реальный ключ ANU в `keys.random_quantum_api_key` → «Проверить подключение» (`POST /api/random/test`); убедиться, что quantum активировался **реальной** партией (не fallback); переключить quantum↔pseudorandom без рестарта; дождаться расхода значений из запаса; проверить, что fallback различим, ключ нигде не возвращается (API/логи), fallback-off не ломает прямой ответ, блок «Источник случайности» read-only. Архив/передача (T-4987) — ✅ выполнен 05.10.2026 (см. DONE-ARCHIVED выше).
2. **Findings (review.md T-4984, все non-blocking):** **F-1 Medium — FIXED** (period-aware quota: reset счётчиков при смене period + stale-period zeros read-only; pre-fix RED `assert 100 == 0`; recheck Reviewer passed — 39 passed A+B); **F-2 Low** — quantum `CoreDreamRandomSource.pick` при коллизии индексов внутри reserved chunk может вернуть < k без повторного draw (chunk ≥ 2k+4 делает редким; наружу честно) — кандидат на mca-10b/следующее касание; **F-3 Low/errata** — санкционные «secret 32→33» не соответствуют ни одной семантике F8-тула (tool-семантика 32→41, истинных `secret=True` 31→32); код-импакта нет, errata зафиксирована в spec §9/§13 и ADR-1028-14; **F-4 Low (pre-existing)** — `test_telegram_reactions::test_direct_safety_net_calls_legacy` counter-drift 3 vs 2 (воспроизведён на чистом HEAD; вне дельты) — backlog as-is; **F-5 — CLOSED** release-pin bump 2.58.58 (4 JS `APP_VERSION`-пина + 14 py pins зелёные); **F-6 Info** — 1 notable-событие `random_activation/provider_unconfigured` на старте без ключа (одиночное, не цикл; приглушение — вне релиза).
3. **Incidentals (для Orchestrator):** **[I-1][Info]** ручной pre-restart бэкап `pre_migration_devops_20261005_033344.db` (1.38 GB) ротирован disk-retention сразу после деплоя (штатное mca-14-поведение; фактический R18-якорь — guard-копия `pre_migration_20261005_033640.db`); **[I-2][Info]** untracked-мусор на проде `info_text.md.bak.epic{44,55,56,57,58}` (pre-existing, деплою не мешает); **[I-3][Info]** README version-строка отставала с round 10.34 (v2.58.49 при 2.58.58) — **исправлено в этом reconcile** (v2.58.49→v2.58.58, docs-only; feature-блок mca-10a не добавлялся — хвост README не синхронизирован с 10.35–10.37, кандидат на следующий docs-touch).
4. **Handoff (T-4987, передача):** mca-10b — core-источник/политика/журнал для применений §14.5–14.11 (+F-2); mca-09 — политика/источник для Decision; mca-10c — DI RandomSource для stub; mca-16 — независимость случайности от квоты/расходов; mca-17c — widget-ID «Источник случайности»/стадии (рендер не делался); mca-release — effective state §20.2 (quantum/fallback) + ANU-ключ у владельца (live T-4986).

### ⚡ Follow-up (reconcile mca-09, 05.10.2026) — выпущено 2.58.60 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/mca-09-intents-initiative-round1040/{deployment.md (VERIFIED), review.md (T-5043 + addendum), evidence.md}` + ADR-1028-16.

1. **PENDING OWNER — T-5045 live-приёмка (no-false-acceptance: реальный чат, имитация запрещена).** Инструкция владельцу: в живом чате — создание/закрытие намерения видно (снапшот §16.3 на «Статусе»); повторного вопроса после закрытия нет; инициативный silent — без Вербализатора и без отправки; смена темы до отправки → stale-check срабатывает (`stale_context`/`already_answered`/`intent_closed`), повторного сообщения нет. DevOps интенты не создавал (`mca_intents` = 0 — честный unknown).
2. **Findings — dispositions:** builder **F-1 High** (перезапись повторного интереса невидима active-сканам) — FIXED до ревью (`release_dedup_key`, повторный интерес = новая запись; pre-fix RED зафиксирован в evidence.md); reviewer **F-2 Medium** (candidate_ready — unbounded defer) — **FIXED в релизе**: bounded defer/backoff (attempts ≤3 → abandoned) + регресс-тест, addendum «F-2 resolved», verdict Approved неизменен; **F-3/F-4** — закрыты (evidence.md, «F-1…F-4 закрыты»).
3. **Pre-existing reds — dispositions:** `test_tool_loop::…count_reaches_model` — подтверждён pre-existing (устаревший ожидаемый текст статистики mca-15; зелёный при `MCA_CHAT_STATISTICS_ENABLED=false`) → **accepted-with-note**, фикс — backlog (mca-15-side, не блокёр); `test_migrate_env_to_pg` («22 vs 21 keys») — **НЕ воспроизводится** ни на одной базе (21/21 на чистом `92252d1` и на рабочем дереве mca-09) → **снят с red-листа** (считать устаревшей записью; в red-листах больше не упоминать).
4. **[D-1] disclosure — census-sweep mca-01 168→171 — верифицирован @Architect (Reviewer-eyes pass, 05.10.2026):** счётчик `test_write_points_go_through_single_writer` считает `.commit()`-call-sites через AST; дельта ровно **+3** = три commit-сайта внутри `_migrate_intents_v29` (после CREATE TABLE / индекс-цикла / PRAGMA `user_version=29`), все под санкционированным гардом `_migrate_*` (L-MCA14-3, ADR-1028-16 D8/§11.1); прочих изменений `services/database.py` в `1db6931` нет → внесение продуктового кода вне v29-DDL исключено. Sweep выполнен @DevOps вне review-манифеста (механический, прецедент release-bump-conventions; документирован deployment.md §2/§7); на следующий цикл — включать миграционный-frontier-контрфайл (mca-01) в review-манифест.
5. **[I-1] Low (test-hygiene):** `test_mca09_intents_block_e::test_registry_process_intent_initiative` — order-pollution (importlib.reload-даблет `config.settings` в комбинированном slice; изолированно/в батчах ревью — зелёный, 78/78). Фикс — Builder-backlog (гигиена даблетов), вне текущего биндинга (manifest-pinned).
6. **[I-2] Info (pre-existing):** serviceability-exception embedding-квоты (`EmbeddingGroupCoolingDown` как Traceback при live-embed, затем memorize продолжается — fail-open, класс из ревью mca-16) + `tavily` 400-WARN — не связано с дельтой mca-09.
7. **[P-1] (процессное):** рецепт агрегатного sha256 WTH-манифеста не документирован — preflight шёл по per-file identity 28/28 (прецедент mca-15); задублировать рецепт в заголовок манифеста в следующем цикле. Плюс caution из деплоя: ручной DevOps-бэкап в прод-директории не durable (ротирован retention) — длинный якорь только off-site/daily.
8. **Handoff (T-5046, передача):** mca-10b — Decision-этап 14.10 (`candidate_actions`/`selected_candidate`) + 14.5; mca-12 — витрина §16.3 «Намерения и инициатива» (рендер снапшота); mca-17c — widget-ID «Намерения и инициатива»; mca-18 — граница намерений/личности (при касании); mca-release — §20.2 ON + §20.3 «создание/закрытие намерения».

### ⚡ Follow-up (reconcile mca-10b, 06.10.2026) — выпущено 2.58.61 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/mca-10b-random-applications-round1041/{deployment.md (VERIFIED), review.md (T-5063 + addendum), evidence.md}` + ADR-1028-17.

1. **PENDING OWNER — T-5065 live-приёмка (no-false-acceptance: реальный чат, имитация запрещена).** Короткая инструкция владельцу: в живом чате — применения случайности наблюдаются на живых событиях (выбор формы/истории/фонового исследования; результаты исследований не попадают в Telegram, а в память/очередь); витрина «Источник случайности» соответствует журналу (лента = записанные события, отклонённые показаны отклонёнными, повтор помечен). Совместно с открытым гейтом **T-4940 (mca-15, Round 10.36)**: подкол/шутка без просьбы → обязательного отчёта нет; явная просьба посчитать → проверяемое число с единицей и областью; шутка не превращается в отчёт.
2. **Findings — dispositions (review T-5063: Needs Fixes → Approved финал):** **F-1 Medium-High** (нечестный `success/exploration_accepted` + перезапись статуса в `enqueued` + пропущенный `trace_finish` при `not_run/deferred` selection) — **FIXED**: честные `skipped/exploration_*`, статус не перезаписывается, `trace_finish` на каждом пути; **F-2 Medium** (осиротевший `queued` exploration-job навсегда занимал busy-check → archive_sample чата не выполнялся никогда) — **FIXED**: `close_stale_queued_explorations` bounded 3600 с/cap 8 → `cancelled/exploration_deferred`. Recheck: ревьюер повторил свои 4 репро на rework-коде (4 passed; дельта ровно 4 файла, hash-в-хэш).
3. **N-1 (Medium, disclosed предел среза → backlog):** `select_memory_recall_candidates`/`is_repeated_phrase` реализованы и покрыты фикстурами, но в живой разговорный путь не подключены — живой draw `memory_recall` работает по story-кандидатам пула mca-09 (штамп `last_used_in_chat_at` после фактической отправки и `delivery_unknown` подключены). Подключить селектор при следующем касании (mca-09/mca-18) либо явно зафиксировать границу в spec последующих срезов.
4. **Pre-existing reds — dispositions (доказаны на чистом HEAD `897ce4f` через worktree):** status-pin `test_webapp_status_control::test_status_public_for_all_roles` (`set(body)` без `experience`/`intents`; 10b добавляет `random.uses.*` внутри блока `random` — пин не затронут) → backlog; pollution mca-09↔17a → backlog; `test_tool_loop::…count_reaches_model` (mca-15-text stale) → backlog; **4 hotfix-JS пина 2.58.59 — закрыты** release-bump sweep'ом (js-unit 38 passed); `test_migrate_env_to_pg` — снят (21/21, не воспроизводится). N-3 (leaked aiosqlite в тест-окружении) — info, backlog.
5. **Incidentals (для Orchestrator):** **[I-1][Info]** ручной pre-restart бэкап 1.387 GB (read-back @v29) ротирован disk-retention при буте — ожидаемое поведение «keep 2 newest» (прецедент mca-09; фактический R18-якорь — guard-копия `pre_migration_20261005_132427.db` 1.319 GB); **[I-2][Info]** untracked-мусор на проде `info_text.md.bak.epic44…` (pre-existing); ~79 файлов сентябрьской CRLF-нормализации в feat-коммите — byte-equal-HEAD, поведение не затронуто; belief_review `replaced` без LLM-обобщения не синтезируется (честный предел — replaced только через supersede-путь mca-06); потребление accepted-ассоциации — координатор через v30+события (awareness mca-16/mca-09 при следующем касании).
6. **[P-1] (процессное):** префлайт — per-file identity gate (рецепт агрегатного sha256 по-прежнему не документирован; прецедент mca-15: 61/82 byte-identical + 21 = ровно release-bump, верифицирован binary hash-revert — [D-1]); манифест-дисциплина: `plans/workflow_state.md` (процесс-журнал) в WTH-манифесты фич не включать (прецедент mca-15/16; исключение в шапке манифеста соблюдено).
7. **Handoff (T-5066, передача):** mca-10c — DI `RandomSource`/контракт применений для игрового stub (stub §14.12 в 10b не входит); mca-12 — витрина применений (лента уже в карточке 10a) + события выбора смежные; mca-17c — widget-ID «Случайность и её применения» (контракт реестра; рендер строки матрицы — за mca-17c, N-4 закрыт); mca-16/mca-09 — awareness: accepted-ассоциация = кандидат координатору, исходы belief_review идут существующими кодами mca-06; mca-release — §20.2 «случайные применения ON» + §20.3.

### ⚡ Follow-up (reconcile mca-18, 06.10.2026) — выпущено 2.58.62 VERIFIED — хвосты (не блокёры)

1. **PENDING OWNER — T-5095 live-приёмка (no-false-acceptance: реальный чат, имитация запрещена).** Инструкция владельцу: в живом чате черта должна менять манеру уместно (не в каждом ответе); «стал грубее» — это изменение манеры ответов бота, а НЕ рассказ о «неком боте»; просьба о помощи с характером принимается как основание (действие владельца); витрина/«Аналитика» показывают действующую версию и причины применения/подавления черт (клик → основания → примеры → результат).
- **S-2 (Medium, non-blocking → сюда):** кап «≤0.2/24ч» анти-самоусиления не enforcement — `trait_max_step_24h` это `min()` за вызов, скользящего окна нет; дрейф до 0.1×N-циклов/сутки теоретически возможен. Закрыть при следующем касании mca_self_model (окно/накопитель за 24ч) или явно зафиксировать как инженерный предел в spec-errata.
- **S-3 (Low→Medium, non-blocking):** нет UNIQUE(agent_id, dimension) на `mca_behavior_rules` — гонка дубликатов правил при параллельном promote; сегодня single-writer-очередь mca-01 закрывает практический риск. UNIQUE-индекс — кандидат в следующую аддитивную DDL (v32+) при касании.
- **I-flake (Low, вне mca-18):** `test_dream_worker…test_cluster_distilled_to_belief` — единичный aiosqlite-flake (зелёный в 3 повторах); `tools/mca18_paired_replay.py --dry-run` требует PYTHONPATH=. + PYTHONIOENCODING=utf-8 (эргономика CLI).
- **UI-active_rules (Low, из S-1 rework):** витрина `active_rules` показывает snapshot-статус `included=true` для чужого chat-правила (без контекста запуска), при этом `rejected_now` кадра честен (`out_of_scope_chat`); синхронизировать витрину с кадром при следующем касании web/-слоя mca-18.
- **Timing-flake mca-09 (из интеграции mca-19):** `test_handle_initiative_cancelled_by_recheck` — 1 срыв из 3 полных прогонов на идентичном дереве (изолированно зелёный); pollution-семья §121, related-nonblocking; хвост backlog-пункта order-pollution.
- **mca-20 non-blockings (Scanner T-5149, «к деплою ДА»):** L-A — деградированные `insufficient`-вердикты кешируются 6 ч (retry-окно после восстановления движков; поля честные); L-B — cache-hit run-строка теряет `reason`/`as_of` (развитие N-3); Info — `temporal_source_unavailable`/`temporal_media_pending` не эмиссируются (fetch/media-веток нет; N-8/N-9 подтверждены) — оживут вместе с ветками.
- **I-инфо:** K1-формулировка в `mca_gates` (I-1), raw-тексты positions/mood без прод-писателей (writer'ы отсутствуют — безопасно), подтверждённые L-1/L-2 из review итер.1, метаданные rules в API.
- **Security-hygiene (от DevOps, деплой 2.58.62):** `deploy_commands.txt` с прод-креденшелами лежит в корне репо вне git (untracked) — перенести в секрет-хранилище/вне диска репо, файл из корня убрать (решение владельца; в git не попадал — проверено).
- **Live-гейты PENDING OWNER (копятся, не блокируют):** T-4940 (mca-15), T-5015 (mca-16), T-5045 (mca-09), T-5065 (mca-10b), T-5075+ → T-5095 (mca-18, после деплоя).
- **Handoff после mca-18:** mca-19-image-understanding (§29, следующая) — **Step 1 готов (T-5097+), Step 2 идёт параллельно @Architect (его файлы не трогать)**; mca-20-temporal-factcheck, mca-12/mca-17c (витрины/widget-ID), mca-10c (rides Wave-4 train, DEFERRED_TO_RELEASE), mca-release (§20.2/§20.3) — без изменений.

### ⚡ Follow-up (reconcile mca-12, 07.10.2026) — выпущено 2.58.65 VERIFIED — хвосты (не блокёры)

1. **PENDING OWNER — T-5175 live-приёмка (no-false-acceptance: реальный миниапп, имитация запрещена).** Инструкция владельцу: на «Статусе» (desktop/mobile) виден блок «Истории чата» — счётчики/лента/прогресс обработки, существующие виджеты не сдвинуты; новое событие не сбрасывает scroll, карточка открывается на месте; переход в «Память» → таблица историй (фильтры/поиск/пагинация) и полная карточка; правки (исправить/merge/split/исключить/вернуть/пересобрать) с CAS переживают следующий сон/пересборку (A13), stale-правка честно отбивается 409; чужой чат недоступен (A25); блок «Инициатива» показывает последнее действие с причиной; переподключение миниаппа восстанавливает ленту без дублей (A54); при желании — rollback-проба: `MCA_STORIES_VITRINA_ENABLED`/`MCA_STORIES_MANAGE_ENABLED` OFF скрывают/закрывают свою ось честным disabled.
2. **Review findings — dispositions (T-5172, Approved итер.1):** **N-1 (Low, accepted-профиль)** — лента отдаёт `text` = derive-summary события (≤200 симв., LLM-сжатие) — шире буквы TH-4, но read-feed==read-card при тех же правах (TMA-auth + chat-scope), raw-сообщений нет, требование `:798` («разрешённые краткие данные») выполнено; при следующем касании web-слоя — зафиксировать профиль либо ужать `text`. **N-2 (Low, ADR-хвост)** — exclude/restore не пишут версию/событие: write-семантика фасада mca-05 (`set_story_excluded`) вне санкции mca-12 (CA-12-1), состояние отражается в таблице; закрыть при касании фасада (AMEND ADR-1028-21/реестр отклонений), не ретро-фикс. **N-3…N-6 (Info, принято):** RED-происхождение security-тестов невербифицируемо (компенсировано независимыми прогонами ревьюера/сканера), порядок вставки внутри poll-батча (косметика), секция настроек только в ветке `intents.state==='ok'` (приоритет честных состояний корректен), витрина mca-19 global-admin-gated (унаследовано от контракта mca-19).
3. **Scanner Info (T-5173, «к деплою ДА», C0/H0/M0/L0):** **I-1** — fail-closed 403-маскировка транзиента БД (профиль честности кода ошибки — решить при касании); **I-2** — `stories_titles` defense-in-depth (LIKE по заголовкам в пределах chat-scope — держать при эволюции); **I-3** — redirect-косметика (визуализация redirect-цели); **I-4** — TMA-auth профиль унаследован от зон (единый `get_tma_user`) — бездействие.
4. **Флейки/пре-существующие (не mca-12):** `nostalgia_worker::test_year_back_candidate_sent` — order-pollution флейк (изолированно зелёный), новый член pollution-семьи §121 (mca09↔17a↔nostalgia); `test_summary_memory` env-hang при фоновом прогоне (изолированно 79 passed) — класс backlog #121; 4 pre-existing (tool_loop/nav_disclosure/status_control/mca09-registry) — прежние записи backlog.
5. **Handoff (T-5176, передача):** **mca-17c** — матрица/фуннель по widget-ID: mca-12 поставила рендеры витрин (компакт-карточки), widget-ID не регистрировались — реестр/строки матрицы за mca-17c (Builder после Architect Step 2 — идёт параллельно, его файлы не тронуты); **mca-21** — гайд §31 «где увидеть истории и инициативу в миниаппе» (+§21 п.5-материалы); **mca-release** — effective state §20.2 `:1023` «Истории на витрине и таблица в памяти — ON» (KS 85, оба default ON) + скриншоты §21 п.5 (синтетические стаб-данные — для release-материалов перегенерировать на реальных данных либо пометить).

### ⚡ Follow-up (reconcile mca-17c, 07.10.2026) — выпущено 2.58.66 VERIFIED — хвосты (не блокёры)

1. **PENDING OWNER — T-5199 live-приёмка на 2.58.66 (no-false-acceptance: реальный миниапп/реальные запуски, имитация запрещена; сверить применённое = санкционированному: routes +3 / re-pin / reason +1).** Чек-лист Builder'а: TMA-скриншоты в контексте; полноэкранная компоновка — граф-vs-stepper на реальных ветвлениях / mobile-список стадий / reduced-motion (N-2/N-7); «Обзор процессов» отражает живые процессы с честными состояниями (не нули); инцидент виден ≤10s в открытом миниаппе, ack ≠ resolved; reconnect догружает без сброса UI-состояния (A54); запуск с ошибкой — статус/этап/причина/восстановление (A55); действия cancel/resume/retry под правами, экспорт очищен (A56; отмена фиксирует статус — активное выполнение завершается кооперативно, N-4); воронка/фуннель из реальных counters, unknown не выдуман (A57); A73-виджеты self.model/vision.media/temporal.factcheck на реальных запусках; по ответу бота можно пройти назад к решению/контексту/источникам.
2. **Review findings — dispositions (T-5196, Approved итер.2; финальные, T-5200):** **N-1 (Low)** — `idempotency_key` мёртвое поле (UI шлёт только `{action}`, сервер игнорирует): идемпотентность реально обеспечивает state-машина; при следующем касании роутера — убрать поле либо реализовать дедуп (решение за @Architect, отдельной санкции не требует). **N-2 (Low)** — ExecutionGraph-адаптер не задействован (run-деталь — timeline): ограничительная половина D6 соблюдена, позитивная («граф при ветвлениях») — при наличии реальных ветвлений в чек-листе T-5199/при касании. **N-3 (Info, ack read-only) — DISPOSITION @ARCHITECT (T-5200): ПОДТВЕРЖДЕНА, финально** — ADR D7 остаётся как есть: санкция write ровно одна (POST jobs/action), ack-кнопка в 17c не входит, POST-действие не требуется; `acknowledged ≠ resolved` — два независимых бейджа честны; при желании владельца — отдельная санкция (+1 route или расширение action), не ретро-фикс. **N-4 (Low)** — cancel-семантика кооперативная (pre-existing прецедент mca_trace ACTION_CANCEL, не регрессия): чек-лист T-5199 + докстринг `TaskJobStore.cancel` поправить при касании. **N-5 (Info)** — trigger-фильтр не реализован в /runs: зафиксировано как осознанное подмножество (trigger_kind — статическое свойство реестра, trigger_ref разрежено; добавить при касании). **N-6 (Info)** — опечатка spec §7 «269→270 vs HEAD» — doc-fix при касании (дельта 279→280 верна). **N-7 (Info)** — counts/keyset по окну `_RUNS_SCAN_CAP=5000` (ретенция 90д), MAX(chat_id) косметика заголовка, полноэкранные скриншоты без TMA-контекста — в T-5199 (честно не имитировались).
3. **Scanner (T-5197, «к деплою ДА», C0/H0/M0; отчёт `plans/reports/mca17c_scanner_audit.md`):** **L-A** — `_derive_status`: при терминальном last_outcome='cancelled' и success_total>0 статус деривируется в «running» — **сегодня недостижимо** (эмиттеры cancelled не пишут pipeline_run_id); backlog: оживёт при будущем инструментировании — терминальный cancelled → 'cancelled'. **L-B** — fail-open чтения: внутренняя ошибка БД отдаёт disabled-shape, в UI неотличимо от выключенного гейта; backlog: отдельный degraded/error-флаг или distinct reason. **Info:** I-1 (отклонённые действия 409/404/422 без OVERSIGHT_JOB_ACTION-события — граница TH-8, access-log покрывает), I-2 (= N-1, подтверждён с обеих сторон), I-3 (дрейф номеров строк coverage_matrix.md, ~треть строк — doc-quality, файл/символ верны; поправить при касании).
4. **Флейки/пре-существующие (не mca-17c):** 4 pre-existing (tool_loop/nav_disclosure/status_control/mca09-registry) — прежние записи backlog; 502→200 на первой пробе каждого рестарта — systemd-интервал (прецедент mca-12); betterstack real_302 — средофлейк первого полного прогона (изолированно и финально зелёный).
5. **Handoff (T-5200, передача):** **mca-21** — гайды §31 «где увидеть аналитику/самообучение/инциденты в миниаппе» (представления `#/oversight`, deep links `?view=…`) + §21 п.5-материалы; **mca-release** — effective state §20.2 `:1025` «Аналитика процессов MCA-17 — ON» (KS 85, Δ=0) + prod-smoke виджетов «после единого включения» волны `:1482` (двухступенчатый D15(b)) + матрица покрытия — в release-отчёт §21 п.5 + остаток mca-17a (Live TMA / нагрузочный замер R3 / полный e2e takeover); **хвост mca-18 (информационно):** прод-фикс `_tick_legacy_traits_parse` (int(datetime) TypeError, ежечасный fail-soft) вошёл в 2.58.65 (`0db30a2`, 7 строк) — legacy-миграция трейтов идёт.

### ⚡ Follow-up (T-5236 live-sweep — ЕДИНЫЙ чек-лист владельца на 2.58.67; раунд консолидировал, НЕ закрывал; no-false-acceptance — имитация запрещена)

**Как закрывать:** каждый пункт — живая проверка владельцем на реальном миниаппе/реальных чатах; закрытые пункты удаляются из этого чек-листа (resolved-история не копится); остатки — открытые ограничения §21 п.9 (`release_report.md`). Скриншоты §21 п.5 и «Аналитика»-экраны включены явно (п.11 — M-1 scanner).

1. **T-4940 / mca-15 chat statistics** (инструкция Round 10.36 п.1): подкол/шутка без просьбы посчитать → обязательного отчёта нет; явная просьба → проверяемое число с единицей и областью; диагностика по trace; шутка ≠ отчёт.
2. **T-5015 / mca-16 experience lessons** (Round 10.39 п.1): техкоррекция → урок применяется на похожем запросе; предпочтение участника → scope `user_in_chat`, не навязано всем; лента «Опыт» на «Статусе»; таблица/карточка lessons в «Памяти»; suspended не применяется.
3. **T-5045 / mca-09 intents/initiative** (Round 10.40 п.1): создание/закрытие намерения видно (снапшот §16.3); повторного вопроса после закрытия нет; инициативный silent — без Вербализатора и отправки; смена темы → stale-check, повторного сообщения нет.
4. **T-5065 / mca-10b random applications** (Round 10.41 п.1): применения случайности на живых событиях; результаты исследований → память/очередь, не Telegram; витрина «Источник случайности» = журналу `mca_random_draws`; совместный сценарий с T-4940.
5. **T-5095 / mca-18 self-model** (Round 10.42 п.1): черта меняет манеру уместно; «стал грубее» ≠ рассказ о «неком боте»; витрина/«Аналитика» — действующая версия и причины применения/подавления.
6. **T-5127 / mca-19 vision** (`plans/features/mca-19-image-understanding/tasks.md:64` + review M-3): фото без подписи; фото **с подписью** (OCR в окне); «посмотрю» ≠ «посмотрел»; reply «что на картинке?» на старый пост; альбом без размножения подписи; тумблер OFF→ON без рестарта; текстовая модель без vision → видимая auto-деактивация; в проде assets 83→198 / analyses 0 — проверить фактический разбор (RED №20: vision не настроен — включение/настройка = санкция владельца).
7. **T-5151 / mca-20 temporal factcheck** (`plans/features/mca-20-temporal-factcheck/tasks.md:50`): репост поста 2022 в 2026 со «сегодня» → дата оригинала используется/сообщается при существенности, актуальность отдельно; возраст ≠ ложность; «это сейчас правда?» vs «было ли верно тогда?» — разные режимы; детали фактчека с датами и причинами.
8. **T-5175 / mca-12 stories** (Round 10.46 п.1): лента историй в реальном миниаппе; scroll без дёрганий; карточка для правки/удаления; CAS-правки переживают пересборку/чужой чат/инициативу (A13); stale→409; счётчики после очистки (A25); reconnect без дублей (A54); KS-rollback-переход.
9. **T-5199 / mca-17c analytics** (Round 10.47 п.1): TMA-скриншоты в контексте; полноэкранная компоновка граф-vs-stepper / mobile / reduced-motion; инцидент ≤10s, ack ≠ resolved; reconnect без сброса UI (A54); действия/экспорт очищен (A56); воронка/фуннель unknown-честность (A57); A73-виджеты на реальных запусках; от ответа бота — назад к источникам; сверка применённое = санкционированному.
10. **T-5217 / mca-21 guides** (live-TMA-приёмка после доставки 2.58.67): чтение обоих гайдов в интерфейсе, примеры в живом диалоге, «где смотреть», версии справки в UI, A84.
11. **Скриншоты §21 п.5 (M-1 scanner):** витрина desktop/mobile + таблица управления («Память») + «Аналитика»-экраны (карта процессов/детализация запуска/зависания/самообучение) — на реальных или явно тестовых данных, без реальных участников (R17).
12. **3 RED-решения владельца (не проверки, а решения):** №5 deep sleep (PG-global `false` при env true — per-chat решает владелец: включение или санкция текущего состояния); №12 квант ANU (реальный ключ + активация; до тех пор состояние «интеграция не завершена/деградирован», формулировка «работает» запрещена); №20 vision (включение/настройка провайдера — санкция владельца). Строка №2 (archive-проход не выбран за 28 тиков, p=0.05) — наблюдать; критерий «возобновляема» `:1060` держится (N-2 review).

### ⚡ Follow-up (reconcile ASAP 5 — выпущено 2.58.69 VERIFIED — хвосты, не блокёры)

1. **PENDING OWNER — T-5274 live-приёмка ASAP 5 на проде 2.58.69 (no-false-acceptance: реальный чат/миниапп, имитация запрещена).** 1 live `/summary` publication — Hybrid outcome стабилен, при Legacy точная причина видна в Run Inspector; cover live-visual canary — сюжет реального Summary выжил в base/styled (admin-смоук манифеста «Что отправилось модели» — админом владельца); GraphRAG — generation active или точный durable blocker; Random — selected/effective и требуется ли действие (ввод ANU-ключа = T-5263); embeddings effective без secret values + identity/dimension/generation текущего чата; visual surfaces 15E глазами владельца.
2. **Owner-гейты controlled/real-provider (не имитировались, инфраструктура готова):** T-5248 (Summary controlled acceptance — 3+2 прогона на real provider с собранным Decision Trace), T-5254 (cover Base/Styled-чек-листы §12 с артефактами), T-5263 (owner-supplied ANU ключ через protected path — plaintext нигде, ключ повторно не запрашивать, ротацию не рекомендовать), T-5266 (visual QA свод 15E ×13 — Playwright/Browser Use артефакты при касании UI).
3. **Review non-blockings (T-5271 итер.1/2, Approved):** **N-1** — не-await-нутая coroutine тика resume (`start_resume_ticker`) в test_summary_memory — предупреждение, тест зелёный; гигиена при касании (рядом с advisory serialized()). **N-2** — anchor-mode: unknown-код находки = minor-находка (не dropped_invalid) — НИКОГДА не blocking; формулировка спеки шире факта — при следующем amend ADR выровнять. **N-3** — R11 «FINAL PROMPT полностью»: UI рендерит counts/hash, полные тексты (final_prompt/attempts.prompt/original_text/sent_text) приходят админу в ответе, но не отображаются — рендер при следующем касании UI. **N-4** — T-5253 Analytics-поверхность Run Inspector Cover (Base/Style раздельно, visual 15E#4) — не в web-слайсе. **N-5** — T-5252 Settings UI pre-send прогноз «что реально уйдёт» до отправки — не в web-слайсе (доставлен read-surface по факту отправки). **N-6** — «3 UI» из R8: доставлено 2 из 3 (карточка completed + failed-ветка); Constructor placement §10A — при касании. **N-7** — B3 narrowed scope: полный per-chat migration engine (snapshot+delta catch-up, promotion/rollback оркестрация, GC/retention, multi-chat fusion — 13N#7–14/19/20/22/27) и MiniApp embeddings UI (13J/13K, 13N#23/#24) — D12-субстрат (state machine, migration jobs, shadow-чанки) доставлен и протестирован; оркестрация верхнего уровня — отдельный slice.
4. **Scanner хвосты (T-5272, «к деплою ДА» C0/H0 ×2):** **L-A** — таксономия 15 кодов vs 8 примеров в тексте D2 ADR: все 15 классифицированы, направление fail-closed; выровнять примеры при следующем amend. **L-B** — D13 по букве: helper `web/api/config_payload.py` не создан, синтетика — в `config_cache.get_all()` (routes.py байт-цел, результат функционально эквивалентен) — выровнять ADR-букву при касании. **I-хвосты:** advisory — обернуть `database.py:5454`/`embedding_control_plane.py:2022` в `serialized()`/`write_transaction` при активации future-resume воркера (субстрат спит, прод-коллов 0); job-status owner-гейт — GET /api/cover/test-style/{job_id} не проверяет владельца джобы (id = `cov_<uuid4.hex>` не нумеруется; поведение ДО дельты, дельта его не расширяет — манифест admin-only); Cache-Control на JSON-ответ при появлении shared-CDN (сейчас shared-кэша в контуре 0).
5. **Owner-гейты программы MCA — консолидация БЕЗ изменений (чек-лист Round 10.48 п.1–12 в силе):** T-4940 (mca-15) / T-5015 (mca-16) / T-5045 (mca-09) / T-5065 (mca-10b) / T-5095 (mca-18) / T-5127 (mca-19 vision) / T-5151 (mca-20 temporal) / T-5175 (mca-12 stories) / T-5199 (mca-17c analytics) + T-5217 (mca-21 guides live) + T-5236 live-sweep + 3 RED-решения §20.2 (deep sleep PG-flag / квант ANU key / vision провайдер) — остались за владельцем; **ASAP 5 ни один гейт/RED не переключал** (CA-REL-4).
6. **Флейки окна (не asap5):** betterstack real_302 — средофлейк сегментного прогона (изолированно 1 passed; прецедент 2.58.67/10.47); 4 pre-existing identity (tool_loop/nav_disclosure/status_control/mca09-registry) — прежние записи backlog; 502→200 на первых пробах рестартов — systemd-интервал (прецедент mca-12/17c/release).
7. **ФИНАЛ: current_task полностью выполнен** — программа MCA (22 фичи, раунды 10.27–10.48) + ASAP 5 (раунд 10.49) закрыты: прод **2.58.69** (`bea9101`), SQLite **v33**, каталог **529**, KS **85**, reason **280**, тулы **14**. Следующая фаза — **по указанию владельца**; открытых планировочных фич нет.

### ⚡ Follow-up (reconcile mca-16, 05.10.2026) — выпущено 2.58.59 VERIFIED — хвосты (не блокёры)

Источник: `plans/archive/mca-16-experience-lessons-round1039/{deployment.md (VERIFIED), review.md (T-5013)}` + ADR-1028-15.

1. **PENDING OWNER — T-5015 live-приёмка (no-false-acceptance: реальный чат, имитация запрещена).** Короткая инструкция владельцу: дать в живом чате техническую коррекцию → на похожем запросе урок должен примениться; предпочтение участника → scope `user_in_chat` (не навязано всем); проверить ленту «Опыт» на «Статусе», таблицу/карточку lessons в «Памяти», отключение/приостановку урока (suspended не применяется).
2. **Findings (review.md T-5013, все non-blocking):** **F-1 Info** — CRLF-шум в ~30 тест-файлах (ренормализация; `git diff --ignore-cr-at-eol` → 89 реальных строк — счётчики/пины; test-only, поведение не затронуто); **F-2 Info** — `services/mca_experience.py:374–399` docstring `relevance_score` «префикс ≥4 символов» vs код `len>=5`/`stem=token[:5]` (код консистентен и протестирован — неточен только комментарий; fix при следующем касании); **F-3 Info (позитив)** — `REASON_CODES` ровно +10 подтверждён независимо, второго словаря нет.
3. **Handoff (T-5016, передача):** mca-18 — lessons ≠ traits (`quality_regression` `:1558`); mca-12 — лента опыта/истории; mca-17c — widget-ID «Опыт и уроки»/визуализация самообучения §27.8 (рендер не делался); mca-10b — опыт от exploration 14.5; mca-09 — outcome-сигналы для Decision; mca-release — effective state §20.2 (learning ON) + holdout-отчёт.

### ⚡ Follow-up (diag FIND-2, 22.10.2026) — summary coverage=0.0 (anchor-mode) — фикс готов, ждёт поезда

**Симптом (прод 2.58.110/111):** устойчивая сигнатура `coverage=0.0, source_considered=0` в 4/5 SUMMARY-прогонов чата -1002661910336 за 24ч (run 718e9ea6 и соседи; сам текст саммари при этом реальный). **Корень:** `build_fact_view_from_map` читал только v1-поля карты (`message_ids`), а anchor-mode валидатор канонизирует карту в v2 (`source_anchors`/`unassigned_anchors`) → пустой FactView со статусом ok/semantic/deliverable → coverage-блок перезаписывал честные writer_source-100%. **Фикс (diag §6 маршруты 1+2+3):** v2-понимание в FactView (резолв anchors через AnchorSpace прогона) + fail-closed `not_built` при 0 материализованных id (никогда «ok» с пустым пакетом) + coverage-гвард (пустой пакет не перезаписывает writer_source-100%) + честный failed-терминал прерванного отменой прогона (причина штатного shutdown-дренажа сохраняется). **Статус:** реализовано локально (REGRESSION-сьют `tests/test_summary_fact_view_v2_anchors.py`, offline-replay сигнатуры 718e9ea6: RED `0.0` на HEAD → GREEN `100.0`), **на прод НЕ выкачено — ездит следующим поездом 2.58.112 после ревью**; на 2.58.111 дефект присутствует (pre-existing). Evidence: `plans/features/asap-speech-arch/evidence/summary-factview-fix/`; диагноз: `plans/features/asap-speech-arch/evidence/summary-degraded-diag.md`. Наблюдение после выката: первый же map-прогон затронутого чата должен дать coverage≈100 вместо 0.0.

## ASAP 8 v6 (2.58.70–2.58.78, закрыта 14.10.2026) — осознанные остатки

Источник: plans/features/asap8-v6-remediation/f10-report.md §4 (полная reconciliation 26 ID);
не блокируют релиз, каждая строка — отдельный мини-слайс при следующем касании зоны.

| Остаток | Откуда | Обоснование | Что нужно для закрытия |
|---|---|---|---|
| `search_result` producer | C06/C06A | v6 §C06A прямо запрещает включать событие «ради счётчика» без настоящего корректного продюсера; схема готова | решение владельца, нужен ли источник; затем настоящий producer + тесты |
| GraphRAG `_vec_candidates` scope | D06 finding | тот же анти-паттерн «глобальный KNN → фильтр», но отдельная поверхность; helper уже в дереве; фикс симметричен D06 | отдельный мини-слайс по образцу `cadd432` + RED-тесты |
| Partition key DDL | D06 | sqlite-vec 0.1.9 не даёт auxiliary-WHERE в KNN — доказан staged overfetch; честный per-chat partition требует изменения схемы индекса | апгрейд vec-хранилища/индекса + миграция + бенчмарк |
| 7 виджетов D12 (§18I.12: memory-flow, Sankey, latency/cost waterfall, durable heatmap, dependency map, date timeline, overrides-виджет) | d1213-report §4 | рендер-работы; durable-данные уже готовы (Unified Run Card shipped); переименование 5 табов — владельческий naming-pass | по одному рендер-слайсу на виджет + owner naming-pass |
| `demote_reason` детализация | wc-direct (D04) | evidence/бюджетный фолбэк фиксирует l2_capacity_reason/demote_reason, но человекочитаемая дифференциация «что именно порезано» — уточнение диагностики | расширить reason-словарь + Inspector-лейблы |
| Diction `style_job_failed` | C04/C03A хвост | статус-код и причины видны, но словарная подача конкретно `style_job_failed` в одном месте Inspector лаконичнее контракта | 1 строка человекочитаемого текста + пин |
| Stories recall-эмиттер | C07/F7 | «использовалась ли история» показывается через честный прокси (excluded_from_retrieval); настоящий «кто дёрнул историю» требует эмиттера на retrieval-пути | emitters на retrieval-call-sites + флаг включения |

**OWNER_VISUAL_PENDING (v6, только живые оценки владельца, no-false-acceptance):**
вкус размещения Save-чипа (D13); прод-данные run-карточек Summary/Инициатива/Уроки на реальных
чатах (D12/C01/C06A); живое поведение стиля обложек: styled сохраняет сюжет на реальном выпуске +
recovery после реального сбоя (C03/C03A); живое поведение Инициативы на рабочем чате (C06/C06A).

## Правила ведения файла

- Новый раунд добавляет свой `### ⚡ Follow-up (reconcile …)` блок и НЕ удаляет чужие хвосты без ссылки на закрытие.
- Закрытие хвоста — пометить в строке (✅ + где доказательство), не удалять строку до следующей реорганизации.
- Канон-блоки промптов — в plans/docs/canon/; закрытые эпики — plans/archive/ (см. archive/INDEX.md).

## v6.3 W1 non-blocking (REV-W1, 2026-10-15)
- N2: reply_to_id не попадает в eval-промпт B01 (initiative_observer) — обогащение контекста.
- N3: REACT — только уровень решения; recheck-плечо события для ephemeral не пишется.
- N4: 422 inert override покрыт source-тестом; добавить HTTP-поведенческий.
- N5: regex-детектор feedback оставлен hybrid-входом (смягчён валидацией) — наблюдать долю на проде.
- N6 → Wave 4: на canary включить COVER_STYLE_SCENE_VERIFY (preview/all).
- Флейк: test_mca09_intents_block_e — порядок-зависимый (isolate+HEAD зелёные; conftest-фикстура сняла часть); наблюдать.
- Предсуществующие свипта (6): 2× aiogram 3.29.1 InputRichMessageMedia (нужен апгрейд/обход для rich-media edit — влияет на B04.5 prod-доставку), mca02 network, mca16, 2× summary-publish (FAIL изолированно на чистом HEAD).

## v6.3 W2 non-blocking (REV-W2, 2026-10-15) + Wave 4 checklist
- N1: .lg-mini-lens не применён к прод-⛶ (контракт-имя §3.4) — применить в W3/W4 полировке fullscreen-кнопки.
- N2: мёртвый vendor/lg-lens-map.png (feImage использует data-URI) — удалить после подтверждения на проде.
- N3: glass-teststand доступен по /static без auth — закрыть в Wave 4 (security).
- N4: нет 1:1 crop ⛶ в glass-evidence — добить в Wave 4.
- N5: дубликат _prefersReducedMotion (app.js:18314/18333) — схлопнуть в W3.
- Wave 4 live-чеклист: реальные TMA/Windows клиенты (V06), прод-CSP feImage data-URI (V07), физический FPS mid-range, COVER_STYLE_SCENE_VERIFY на canary (REV-W1 N6), B11-прогон на проде, 24-48h initiative canary, prod-сид temporal, supergroup live, stories UI narrative.

## v6.3 Wave 4 — прод-деградация векторного контура (расследовано 2026-10-16, прод-факты)

**Симптомы (owner-выборка журнала):**
1. `SmartModule: embedding generation not serviceable | index=smart_archive|graph_facts_vec | status=building | gen_fp=96f80838f683 new_fp=96f80838f683 — FTS-only (A06)` — каждые 600 с.
2. `graphrag memorize: embedding unavailable for batch — facts saved text-only | state=EmbeddingGroupCoolingDown | next_allowed_at=1792109100` + события `EMBED_API_DEFERRED`/`FACTS_EXTRACT reason_code=embed_deferred`.

**Это ОДИН механизм, не два дефекта.** Корневая причина — квота эмбеддингов у провайдера исчерпана: провайдер отвечает `kind=spend` **без** `Retry-After` (`retry_after=None`, `429_last_10m=1..3`), поэтому контрол-плейн паркует ВСЕ группы до конца суток UTC (`EMBED_QUOTA_*`: `parked kind=spend est=utc_day_end`). Прод-доказательства: `embedding_quota_state` = `primary/fallback_1/fallback_2 → state=exhausted, next_allowed_at=1792109100` (= 2026-10-16 00:05 UTC = UTC-midnight + 300 с), `unknown` — парк предыдущих суток; журнал `embed rate limit | parked=1 | cooldown_s≈86391`.

**Цепочка:** квота припаркована → (A) новые факты пишутся text-only (`embed_deferred`), векторный дедуп пропускается — данные НЕ теряются; (B) shadow-rebuild GraphRAG, который переводит поколение индекса `building → active`, не может идти: `EMBEDDING_GENERATION_PAUSED | index=graph_facts_vec | gen=1 | reason=paused_rate_limit | checkpoint preserved` → активного поколения нет → `_index_generation_ok()` возвращает False → предупреждение каждые 600 с и режим **FTS-only** (A06). B11 это уже показывал: `graph_memory` и `embeddings` = `never_run` (попыток 0).

**Регрессия ли? НЕТ.** v6.3 не трогал этот контур: `git diff f58a644..HEAD --stat` = 0 изменений в `embedding_control_plane.py` и `graphrag_rebuild.py`; в `summary_memory.py` изменены только регионы 1331–1405 и 3900–4400 (rag-формат, retrieval/overfetch/expired), а quarantin-регистрация поколений (1507–1966, 2520–2536) не тронута. Парк от 2026-10-15 00:05 UTC предшествует деплою 2.58.79 (14:55); состояние переживает рестарт по дизайну (T-4402, `embedding_quota_state`).

**Поправка к live-canary:** «no such module: vec0» — НЕ дефект прода. Прод-доказательство: `sqlite_master` содержит `smart_archive` и `graph_facts_vec`, журнал старта: `SmartModule: sqlite-vec available`. Ошибка — артефакт read-only-скрипта B11, который не грузит расширение sqlite-vec в своём соединении (fail-soft секции). Прод-векторный контур физически присутствует.

**Что работает / что деградировано:** текст фактов сохраняется и ищется через FTS5 (A06), потерь данных нет. Деградация: нет семантического (векторного) recall, L3-поиск `smart_archive` — только текстовый, перестроение векторов стоит. Влияет на честный статус V03 (memory live) — проба пройдёт на FTS-уровне, семантика не проверяется.

**Self-heal по дизайну:** в 00:05 UTC парк снимается, resume-тикер (900 с) перезапускает rebuild с сохранённого checkpoint'а; при успешном построении поколение станет `active` и предупреждения прекратятся.

**Human gate (владелец):** парк повторяется ежедневно (парк 13.10 и 15.10) → суточная квота эмбеддингов исчерпывается сразу после сброса. Нужна проверка лимитов/ключа провайдера эмбеддингов; технические levers (НЕ решают без владельца): `EMBED_QUOTA_RESET_HORIZON_SECONDS` (если реальный reset провайдера не в UTC-midnight — код это прямо отмечает), смена/разведение API-ключей по группам, увеличение квоты. До решения — фиксировать V03 как degraded (FTS-only), не как VERIFIED.

## v6.3 Wave 4 — ключи эмбеддингов: проверка по запросу владельца (2026-10-16)

**Ротация работает, слипания в коде нет.** Каждый alias → своя quota-группа (auto = alias
или `EMBEDDING_QUOTA_GROUP_LABELS`); `_pick_credential` берёт следующий не-cooling ключ;
прод-журнал: 00:05:08 primary 429 → 00:05:19 fallback_1 429 → 00:05:28 fallback_2 429 —
три независимых ответа. Все три ключа ведут на ОДИН provider-host `apinet.cloud`
(model `gemini-embedding-001`) → одновременное исчерпание при разных аккаунтах указывает
на лимит/кап прокси-апстрима (owner-решение: лимиты у прокси, разведение провайдеров,
`EMBED_QUOTA_RESET_HORIZON_SECONDS` под реальный reset).

**Находки конфигурации (2):**
1. `EMBEDDING_API_KEY` в `.env` отсутствует — primary-ключ берётся из hot-конфига
   (`keys.embedding_api_key`). Риск: молчаливая потеря primary при сбое hot-конфига.
2. `pool_rotation_diagnosis()` НЕ диагностирует пустой primary-слот: при 2 ключах
   (fallback_1/2) возвращает `degenerate: False` → деградация пула без WARN.
   Предложение (требует решения владельца): WARN «primary embedding slot absent» в панель
   §32 `provider_panel()`; опционально — вернуть primary в `.env`.

**Release-gate (честно):** `--stage review` зелёный по 12 из 14 слайсов; красные только
14 объявленных `BLOCKED_REAL_HUMAN_GATE` (реальные клиенты/натуральный canary/стилизованная
доставка/миграция супергруппы). `--stage release` красный: 14 гейтов + 87 «live requirement
lacks evidence for stage release» — провайдерские/UI-доказательства e2e не выдаются за live.
Финальный DONE не объявляется до закрытия гейтов (B12.3).

## Добавлено 21.10.2026 (recon RFL-хвоста asap8)
- FE-GLASS-MINILENS (реальный дефект): мини-линза ⛶ fullscreen не привязана к кнопке — класс .lg-mini-lens есть в CSS, в JS нигде не применяется (U08.4d/U08.5.1). 1 файл web/ + e2e. Источник: plans/features/asap8-v6-3-live-correction/prep-rfl-binding.md.
- B12-6-RESIDUALS: 3 остатка по ledger 16.10 (3 теста + 1 замер). Источник: prep-rfl-binding.md / prep-legacy-binding.md.
- PROBE-хвост asap8 (18 RFL-строк, 5 групп): PROBE-SUMMARY (read-only речки), PROBE-MEMORY-MIG, PROBE-EXPERIENCE (ждут боевого потока), PROBE-EXTERNALS (квота эмбеддингов/YouTube/Direct), PROBE-UI (409/restart-2чата/видео-изгиб). B10-R15 Dream — producer_off by default, прогон после включения гейта (не Human Gate).

## Добавлено 21.10.2026 вечер; КОРРЕКТИРОВКА владельца 21.10 позднее (см. plans/features/owner-corrective-2026-10-21.md): варианты «лечить симптом» сняты, первопричина обязательна
- DIRECT-L1 (ПЕРВОПРИЧИНА): планер 43/43 action=reply за 48ч. ЗАПРЕЩЕНЫ guard'ы/шорткаты/переключатель молчания/хардкод «лол». Исследовать: system prompt планера (приоритеты/противоречия/подталкивание к reply), JSON-схему/примеры/дефолты/fallback, подмену решения downstream, достаточность контекста (видит ли, что разговор завершён). SILENT обязан реально завершать текстовую генерацию; 🗿 — штатная реакция без сообщения (существующий контракт). Офлайн-проверка на разнообразных контекстах, без подгонки под слова. НАЙДЕНО (direct-l1-rootcause-2026-10-21.md): P1 — правила промпта не дают позитивных критериев SILENT/REACT (rule1 противодействует игнорированию, правила 2–3 подают как исключения, reply первый в enum, few-shot 0); P2 — L1 не видит собственных ответов бота (bot_replies вне окна smart_messages; bot_replied_recently в контекст не передаётся). Downstream чист. УТОЧНЕНИЕ владельца: чинить ОБА корня — (а) правка правил 2–3 канона (смысловые критерии дословно по директиве, без списков слов), (б) передача релевантного контекста предыдущих ответов бота через СУЩЕСТВУЮЩИЙ механизм (bot_replies), без новой подсистемы; + одна строка факта allowed-реакций. Верификация: офлайн-набор ≥10 разнообразных контекстов (план в отчёте). Контракт force-ответов не смешивать.
- EXPRESSION (ПЕРВОПРИЧИНА): не обвинять модель — раньше DeepSeek с короткими инструкциями («используй мат, пиши как двачер») мат давал. Запрещены как первый шаг: смена модели, доп. LLM-этапы, постпроцессор-вставка, счётчики, объявление few-shot первопричиной, новые слои. Исследовать фактический путь: позиция/приоритет/роль Expression в промпте, разбавление короткой директивы огромным system, косвенные запреты в Core/Speech Policy/Response Plan/жанрах/старых канонах, переформулировка задачи L1→Writer, изменения стиля Writer→Recheck→fallback, дифф с прежней работавшей конфигурацией. Контролируемый офлайн A/B: та же модель, минимальная инструкция vs текущий полный effective prompt, поэтапная абляция. Few-shot — улучшение, не условие базового поведения (библиотеку примеров продолжаем по ТЗ).
- NOSTALGIA-SEMANTICS (ПЕРВОПРИЧИНА): не хардкод годовщин и не ручные списки владельца; не только порог 0.45/вес 0.7 — числа не чинят смысловой отбор. Проверить: почему сообщение считается достойным воспоминания, проверка содержательной ценности, автор/участники/связи, что LLM добавляет поверх цитаты, давит ли промпт «обязательно вспомнить», есть ли право отказаться. Сделать сверку финальных текстов с первоисточниками на prod-данных. НАЙДЕНО (nostalgia-audit-2026-10-21.md): 3/6 финалов с добавками LLM (выдуманный факт/эвфемизация/ложная адресация); лог пишет только year_lines[0] при полном пуле ≤3 у LLM; содержательной оценки нет; промпт давит («Вбрось…»), UNCHANGED 2/8; проверок участников нет. МИНФИКС (уточнение владельца): право отказа в обоих канонах (отказ — норма), снятие императивов, полный пул в meta лога, target_user в format_golden_line; ценность — семантически силами модели на контексте/источниках. ФИЛЬТР ПО ДЛИНЕ (<3 слов) ЗАПРЕЩЁН. Верификация: офлайн-реплей 6 кейсов → слабые → UNCHANGED без потери нормальных. Цель: интересные/достоверные/уместные, не случайная архивная запись ради активности.
- INITIATIVE-REPLY (подтверждённый техдефект, без изменений): send_text без reply_to_message_id (direct_chat_service.py:9364); объём: 1 точка вызова + резолвер msg→tg_message_id (kwargs поддержан), без миграций.
- NOSTALGIA-no-candidates-efficiency — ЗАКРЫТ КАК ПРОВЕРЕННАЯ 21.10 (директива п.7): пустые проходы дешёвые и корректные — доказано plans/features/nostalgia-audit-2026-10-21.md: no_candidates возникает ДО любых LLM-вызовов (year_back/golden поиск — только SELECT); «214 budget_skip» = per-chat gate gate_nostalgia, не расход бюджета; возобновление при новых данных штатное (скан окна каждый проход). Возраст/дата создания нигде не используются. История: «young-chat» → коррекция → восстановлен → проверен.

## Добавлено 22.10.2026 (лейн FIX-SMALL-DEFECTS) — три мелких дефекта закрыты
- ✅ **F2-типы CFG-03** (2 type-mismatch, рецепт failures.md F2): 2 type-пина каталога выровнены с дефолтами Settings — `limits.image_freq_limit_cooldown_seconds` int→float (Settings `_env_float_min` 300.0, резолвер `float(...)`), `limits.youtube_transcript_proxy_retries` int→str (Settings `_env_str` '', рантайм не читает — F1). Пины чужих слайсов переутверждены (catalog delta + re-pin §3.4), `TYPE_FAMILY_EXCEPTIONS` обнулён (3→1: group_category only), F8 TSV/meta переэмитированы, `--check` OK 582, хэш каталога L-F11S-1. Evidence: plans/features/cfg/evidence/cfg-03/{audit-summary.json (reemission CFG-03-F2), failures.md F2 FIXED}; тесты: `test_type_family_regressions_fixed` (REGRESSION) + cfg03 17 passed + F8.
- ✅ **narrator-канон identity-фраза** (bindings.cfg-final §6) — оценён как ДЕФЕКТ (класс SF-07 «identity legacy-личности»; Рассказчик = публичная речь, голос задаёт Core по UNIFIED-CORE P0; блок и так `legacy_persona=True` в реестре) и исправлен по прецеденту CFG-07A-2: identity-предложение снято из `SUMMARY_NARRATOR_SYSTEM_PROMPT`, ступень LEGFIX + откат (prompt_migrations), метка `summary-narrator-legfix`, FACTORY_SET `3507bd6f92eb→553a281fe2fd` (changed=1). Evidence: plans/features/soul-1/evidence/narrator-legfix/README.md; REGRESSION `test_narrator_canon_has_no_identity_legacy`.
- ✅ **app.css content-length** (попутная находка release-25898: HEAD 234981 vs GET 234959) — реальный дефект воспроизведён: HEAD /static/app.css без явного HEAD-роута падал в /static-mount и отдавал content-length СЫРОГО файла. Фикс: явный `@app.head("/static/app.css")` (прецедент HEAD-роутов 10.17) в web/app.py + REGRESSION `test_app_css_head_content_length_matches_get` (HEAD cl == GET body; 5 passed в test_webapp_api).
- Общее: ноль Telegram-сообщений, 0 платных вызовов; focused-семья на venv — 823 passed; aiogram-3.29.1-падения outgoing_guard на системном python — pre-existing (backlog W1), на проектном venv зелёные.
- ENV-TEST-tiktoken (29.10.2026, DEPTH-лейн p0-history-analysis): первый импорт services.summary_l1_clusterizer (по цепочке conftest) тянет tiktoken BPE из сети (~89 c) - при pytest.ini timeout=60 свежий одиночный прогон гибнет на setup; прогоны в лайне выполнялись с -o timeout=600. Рекомендация: lazy-init/предпрогрев кэша tiktoken в окружении тестов. Средовая проблема, не код; не блокирует волну.

## Added 2026-10-30 (EVOL intake reconciliation)
- asap2-direct-chat: close 2 migration-snapshot rows (MIGR-PAYLOAD, MIGR-HOTAPPLY) via bounded DevOps evidence - outside EVOL scope.
- asap3-corrective: close MIG-SCOPES + AUD-PROD-VERIFY rows - outside EVOL scope, adjacent to EVOL-040 theme.
- p0-factcheck-media: 151 PENDING rows, implementation not started - schedule as separate lane parallel to EVOL waves (disjoint scope), do not fold into EVOL.
- asap-speech-arch: ~50 uncovered rows (REQ-PREFIX-SEP, REQ-SCOPE, REQ-EMBED, ANTIPATTERN-MATRIX, ADD-EXPR-INTENSITY etc.) remain own debt; EVOL-UI-SPEECH/INSPECTOR/CONTROLS must cross-check its map before implementation to avoid duplicate builds.
- [PRE-EXISTING, prod 2.58.141] Evidence-injection contract test red: factcheck_service.py:1403-1406 drops url-less evidence blocks (conflict mca-20 D10/§18G.3 'injection=escaped data' vs p0b F2 'url-less != evidence'); escaping never reached payload. Entered at c43d0363. Two fix options in plans/features/evol/audit/w2a-evol016.md appendix A; needs factcheck-lane semantic decision.
- [PRE-EXISTING, prod 2.58.141] test_summary_l1_clusterizer byte-identity invariant red on clean base f382bd87: assembled L1 system prompt drifted from pinned constant by whitespace (SOUL-1-era). Exactly the drift class EVOL-016 registry prevents going forward; align pin or fix assembly as separate small task.
- [PRE-EXISTING] tests post_release_w1: 2 red in search_aggregator taxonomy; test_p0_vision_fix_core asap5 family was red pre-W1 (green after EVOL-031 wide-context TTL incidental fix).
- [EVOL-014 note] mca_random_source purposes set needs sanctioned extension for meme trigger purpose.

## Added 2026-11-08 (MEM-AUDIT quota-archive binding)
- [PRE-EXISTING, test-maintenance, IN PROGRESS] tests/test_evol014_meme_initiative.py: 2 red (`test_fresh_db_migrates_to_v41_with_quota_and_claim_tables`, `test_v39_db_upgrades_to_v40_without_data_loss`) — assertions expect `user_version == 42`, latest schema is 43 (`entity_resolver` step). Present at base d022d030, file untouched by candidate 3bfd3b06 (blob 9e562045155e92fce1d7850a2810f2d0ca6d7993 in both). Related, same root cause: 7 tests pin `user_version` 39–42 while the deployed schema is 43 (2.58.163, e4b97ce5, migration 42→43). Builder совместимо переносит ожидания на 43; nonblocking, schema не понижается ради зелёных тестов.
- [DevOps 2.58.163, test/contract maintenance, IN PROGRESS] `test_metafact_penalty_round1018` fixture без поля `status` — фикстура отстала от фактической схемы `graph_facts`. Не продуктовый дефект: правка фикстуры, не поведения; на развёрнутый quota-путь не влияет.
- [DevOps 2.58.163, UI-contract maintenance, IN PROGRESS] неиспользуемая иконка `arrow_back` без subset-глифа в иконочном subset — мёртвый ресурс, визуального дефекта нет; Builder убирает её/дополняет subset без изменения UI-контракта.
- [DevOps 2.58.163, UI-contract maintenance, IN PROGRESS] литерал `border-radius: 12px` вместо токена скругления в одном из стилей — тот же визуальный результат, нарушен только контракт токенов; Builder приводит к токену. Не считать продуктовым дефектом и не блокировать релиз.

## Added 2026-11-08 (MEMORY-06 unified retrieval — предсуществующие падения, non-blocking)

Зафиксировано один раз при связывании доказательств MEMORY-06 на кандидате 90e67277; каждое падение воспроизведено на предке 40ae401a и не относится к этому кандидату (см. `plans/features/memory-cognitive-02/evidence/memory-06-unified-retrieval-90e67277.md`).

- [PRE-EXISTING, test-maintenance] `tests/test_speech_p0_a2_memory.py::TestSelfEchoNotFactual::test_style_anchors_not_broken`: секция style-anchors снята переработкой UR-14, а двойник `AnchorsDB` не содержит `get_protected_facts`; тест кодирует удалённый контракт. Правка теста/двойника, не поведения записи; падает одинаково на 40ae401a и 90e67277.
- [PRE-EXISTING, UI-widget, owner lane EPIC-CM-VISUAL] два падения виджета когнитивной карты (`this._cogBlitLabel`) — наблюдались в UI-проверках лейна; в дереве MEMORY-06 сам символ отсутствует, локализацию и фикс выполняет владелец визуала карты. На память/retrieval не влияет, релиз MEMORY-06 не блокирует.
- [PRE-EXISTING, initiative, требует подтверждения владельцем лейна] четыре падения инициативы, оставшиеся неподтверждёнными (unconfirmed): в выборках MEMORY-06 не воспроизводятся (1581 passed по memory/graphrag/mca07/mca22/dossier/retrieval и 974 passed по history/direct_chat/tool_router/memory_lookup), поэтому точные ID и статус «продуктовый дефект или гигиена тестов» должен подтвердить initiative-лейн прежде чем чинить; не блокирует MEMORY-06.
- [PRE-EXISTING, test-maintenance, history-suite doubles] двойники history-набора без `get_protected_facts`/`projection`: 8 тестов `tests/test_history_w4_fixes.py` (двойник `_render_thread` без `projection`), `tests/test_history_cli.py::TestCliFts::test_scope_is_required`, `tests/test_webapp_asap_cover_ui_v21.py::TestHistoryAndCoverTimer::test_history_shows_activation_date`. Набор идентичен на 40ae401a и 90e67277 (974 passed / 10 failed на обеих выборках history/direct_chat/tool_router/memory_lookup).
- [PRE-EXISTING, test-maintenance, graphrag warning coalescing] `tests/test_asap5_graphrag_recovery.py::test_warning_coalesced_not_repeated` и `tests/test_graphrag_rebuild_asap32.py::test_not_serviceable_warning_coalesced` — детерминированно падают на обоих кандидатах; правка логики схлопывания предупреждений, к MEMORY-06 отношения не имеет.
- [PRE-EXISTING, test-maintenance, youtube double] setup-error `tests/test_youtube_multimodal_download_round1024.py::TestDownloadPublishMultimodal::test_multimodal_success_writes_no_memory`: у `handlers.youtube` нет `get_smart_cache`, двойник отстал от модуля; воспроизводится на 40ae401a.
- [2.58.166 @ b2744b58 — повторное наблюдение, новых записей НЕ создаётся] при деплое 2.58.166 снова наблюдались ровно те же четыре семейства pre-existing падений: coalescing-предупреждения graphrag, `test_style_anchors_not_broken`, youtube-двойник без `get_smart_cache`, history/webapp-двойники без `get_protected_facts`/`projection`. Набор совпадает с пунктами выше (те же ID, те же владельцы), поэтому дубликаты не пишутся; свежий хеш-якорь — `plans/features/memory-cognitive-02/evidence/memory-06-runtime-deploy-2.58.166-b2744b58.md`.
- [PRE-EXISTING, journal noise, 2.58.166] две более поздние строки `ERROR` в журнале после рестарта 2.58.166 — известная pre-existing пара anticliche/wikipedia, к дельте MEMORY-06 не относится (0 traceback и 0 `ERROR` от самой дельты). Отдельного разбора с точными ID/причиной в backlog нет — зафиксировать при следующем касании этих модулей.

## Added 2026-11-08 (MEMORY-07 v44 schema deploy 2.58.167)

- [MEMORY-07, схема без потребителя — наблюдение, не failure] на проде 2.58.167 @ `153063b2` созданы пустые `mca_community_builds` / `mca_community_members` (+3 индекса): таблицы существуют в неестественной форме «схема есть, потребителя и писателя нет» (замечание ревьюера — фиксируется как отдельное наблюдение, а не как падение). Следствия для волны 2: наличие таблиц нельзя считать доказательством работы сообществ; join обязан читать только активную сборку (`status='active'`), чего сейчас нет — `_community_candidates` берёт любое членство по `chat_id`; гейт `MCA_MEMORY_COMMUNITIES_ENABLED` пока существует только в `contracts.md` §5.2 и не зарегистрирован в реестре флагов. Привязка схемы: `plans/features/memory-cognitive-02/evidence/memory-07-v44-schema-deploy-153063b2.md`.
- [MEMORY-07, устойчивость миграции, проверить при волне 2] раннер применяет шаги по условию `version <= user_version`, поэтому неестественная форма схемы (таблицы без строки `schema_migrations`, строка книги без таблиц, `user_version=44` при отсутствии таблиц) сама не вылечится и не будет замечена. При следующем касании схемы нужна явная сверка пары «DDL ↔ книга миграций ↔ `user_version`», иначе ручной откат или перенос БД может дать молчаливо неполную схему.

## Added 2026-11-08 (MEMORY-07 волна 2 — сборщик сообществ, кандидат 4cfe02a4)

Три наблюдения из независимых экспериментов Reviewer на `4cfe02a4` (probe-прогон `WorkspaceData/runs/c742e4de9e92c489/memory-cognitive-02-52a705214107/probe-b86030d021`, сводка — `plans/features/memory-cognitive-02/evidence/memory-07-wave2-communities-4cfe02a4.md`). Ни одно не блокирует волны 3–4: MEM-07.1/07.2/07.4/07.5/07.6 закрыты помимо них.

- [MEMORY-07, non-blocking для волн 3–4, комбинация гейтов] «сообщества ВКЛ + гейт идентичности ВЫКЛ»: схлопнутая сущность остаётся в сообществе **отдельным участником** (сборка честно пишет `unresolved_identity_nodes`, но состав сообщества при этом смешанный). Решение — в волне 4 вместе с read-моделью: либо запретить сборку при выключенном гейте идентичности, либо помечать такие сообщества в выдаче.
- [MEMORY-07, non-blocking для волн 3–4, вес слабых связей] экстремальное накопление одинаковых cooccurrence (**200 повторов одной пары**) перевешивает подтверждённые рёбра — два кластера сливаются; при 380 ассоциациях на реалистичной форме структура ещё держится (4 сообщества по 5, purity 1.00). Нормализацию/потолок повторов вводить только после реальных замеров на производственных данных, а не сейчас.
- [MEMORY-07, non-blocking для волн 3–4, вес слабых связей] плотные цепочки под давлением слабых связей фрагментируются (**5 сообществ по 4** вместо одной связной группы). Подбор веса/порога — после read-only производственной выборки, вместе с настройкой весов предыдущего пункта.

## Added 2026-11-09 (MEMORY-07 волны 3–4 — измерение на копии прод-БД, 2.58.168)

Измерение: `plans/features/memory-cognitive-02/evidence/memory-07-wave34-measurement-ea9a7141.md` (5 чатов, 4 158 сообществ, провенанс 64/22/64 346/0, паритет retrieval 34/34). Ни один пункт не блокирует выкладку 2.58.168: флаг `MCA_MEMORY_COMMUNITIES_ENABLED` — OFF временным инженерным hold'ом, OFF-паритет полный. По правилу проекта (AGENTS.md, 09.11.2026) выключение флага **не** считается исправлением дефекта: пункты ниже — работа по причине, а не причина держать флаг выключенным. Пункты 1 и 2 — продолжение записей волны 2 от 2026-11-08 (тот же корень, здесь закрыт вопрос «после реальных замеров»), чтобы не считать их новыми дефектами.

- [MEMORY-07, нормализация накопленного веса cooccurrence — измерено, сейчас не воспроизводится] на копии прод-БД связей класса `cooccurrence` **0 из 64 432** (ни одной такой связи в сборку не попало), поэтому накопленный повтор веса сегодня не может перевесить подтверждённые рёбра; синтетический случай волны 2 (200 повторов одной пары) остаётся теоретическим. Действие: вводить нормализацию/потолок повторов при первом реальном накоплении cooccurrence, с замером до/после — не превентивно.
- [MEMORY-07, фрагментация цепочек под слабыми связями — измерено на проде] размеры сообществ: min 2, медиана **2**, max 4 172; половина сообществ — пары узлов. Причина фрагментации на проде — не давление слабых связей, а плотность провенанса: 99.87 % рёбер `legacy`. Действие: подбирать вес/порог только после подъёма подтверждённой связности и повторного read-only замера; текущие веса по контракту (1.0/0.5/0.25/0.1) не трогать «на глаз».
- [MEMORY-07, качество подписей зависит от плотности confirmed/tentative — дефект источника данных] у всех проверенных сообществ (все пять чатов) подпись нейтральная «Сообщество N», `dominant_names=[]`: правило доминирования требует `confirmed`/`tentative` связи, а их 86 из 64 432 (0.13 %). Это дефект данных, а не правила и не повод выключать флаг. Действие: поднять плотность подтверждённого провенанса существующим контуром (бэкфилл контракта §5.3 B3 / factcheck-provenance), затем перемерить долю сообществ с осмысленной подписью; триггер пересмотра hold'а — в `engineering_decisions` карты (`ED-MEMORY-07-COMMUNITIES-2026-11-09`).

## Очередь эпика VMQ-ONTO-01 (09.11.2026, PM)

- [VMQ-ONTO-01, место в очереди] Эпик зарегистрирован одним новым блоком в конце исходной очереди (перед SELF-DIAG-01); ledger — `plans/features/vmq-onto-01/requirements-map.json` (47 обязательных строк: 37 из реестра §14 + 9 поправки о провайдерах + VMQ-A-01), граф — `slice-graph.json`, план — `plan.md`. Первый исполняемый элемент — VMQ-V (voice → Writer) как P0 corrective при отсутствии Builder на тех же файлах. Не создавать вторую карту или второй graph store.
- [VMQ-ONTO-01, внешняя зависимость] Q-04 и QM-08 (реальный IBM QPU job/очередь/пул) остаются `blocked_external` до получения токена/instance и квоты Open Plan; симулятор и account-check не засчитываются. Остальные провайдеры, пул, failover, чистота IBM-тракта и replay реализуемы и проверяемы без реквизитов.
- [VMQ-ONTO-01, сериализация] `services/database.py` в рабочем дереве уже изменён незакоммиченно, а ветки MEMORY-07/08 правят те же файлы: VMQ-M1/M2 нельзя стартовать до merge и выяснения происхождения diff. `audit-head.md` (mapping Architect) отсутствует в рабочем дереве и требует восстановления — выводы пока только в `workflow_state.md`.
- [MEMORY-07, не переносить в VMQ] Корректировка default-OFF `MCA_MEMORY_COMMUNITIES_ENABLED` и вырожденных сообществ (99.87 % legacy, нейтральные подписи, пары узлов) остаётся внутри MEMORY-эпика; VMQ её не дублирует и флагом не закрывает.

## Added 2026-11-09 (MEMORY-07/08 — quality contract и read-модель, кандидат e3ae13ae)

- [MEMORY-07/08, низкий риск, один писатель] `services/memory_search.py::_proven_community_ids` (и её близнец `services/mca_retrieval_context.py::_active_community_quality`) считает нормативным ключом `change_summary_json.proven_community_ids`, а `proven_communities` использует как источник метрик; если эти два ключа когда-нибудь разойдутся (список id не обновят вместе со статусами), набор соберётся по объединению с фильтром `status == proven`, и приоритет одного ключа над другим нигде не зафиксирован. Сегодня расхождения нет: оба ключа пишет одна функция сборки в одном `change_summary_json`, писатель единственный. Действие при появлении второго писателя или ручной правки сводки: выбрать один источник истины (id-список) и проверять согласованность тестом; отдельной задачи сейчас не заводить. Привязка: `plans/features/memory-cognitive-02/evidence/memory-07-quality-and-mem08-readmodel-e3ae13ae.md`.

## Added 2026-11-09 (MEMORY-07/08 — выкладка 2.58.169 и реальное измерение на проде, b2fed707)

- [MEMORY-08, пробел классификации, обязательный ремонт карты] В `plans/features/memory-cognitive-02/requirements-map.json` отсутствуют строки `MEM-08.1`…`MEM-08.13`: в источнике (`plans/owner_inputs/2026-11-07-epic-memory-cognitive-02.md`, строки 180–206) это bold-абзацы, которые экстрактор gate не ловит (нет маркера списка/заголовка), а вручную они не добавлены — в отличие от `MEM-08.14`…`MEM-08.28`, которые заведены. Дефект покрытия: 13 обязательств (обзор, исследование, поиск по всему хранилищу, LOD, линии, инспектор, действия, доступность, библиотека, смысловое соответствие и др.) есть в ТЗ, но не имеют владельца, acceptance и статуса — «все строки map зелёные» не означает покрытия §9. Нужен ограниченный ремонт одной сессией PM: добавить 13 manual-строк с точным `source_line`/`source_text_sha256`/`source_excerpt`, назначить срез `MEMORY-08`, проставить PENDING и прогнать `--stage plan`. Остальные строки не перестраивать, VERIFIED не трогать.
- [MEMORY-07, наблюдение, не блокер] Автоматический часовой тик `_tick_communities` на проде пока не наблюдался: в 2.58.168 сборка не выполнялась (флаг OFF), в 2.58.169 сборка запущена вручную тем же производственным кодом (5 active-сборок, 33 499 членств). Требуется естественное наблюдение одного планового запуска (job зарегистрирован: 3600 c, `max_instances=1`, `coalesce=True`); без него MEM-07.3 и контейнер MEMORY-07 остаются PENDING. Отдельного агента или нового gate для этого не нужно. Evidence: `plans/features/memory-cognitive-02/evidence/memory-07-mem08-production-measurement-b2fed707.md` §10.

## Добавлено 2026-11-09 (MOD-ACL-UX-01 — очередь, риски corrective)

- [MOD-ACL-UX-01 / EXP-FIX-09, P0-риск, требует семантической identity] `dedup_key = SHA(source_kind, chat_id, ref_type, ref_id)` в `services/mca_experience.py` склеивает разные по смыслу сигналы одного сообщения (например, correction и preference), и второй сигнал не попадает в опыт. Исправление обязано ввести устойчивую semantic identity (kind/subject/version) без потери идемпотентности и совместимости существующих feedback; проверка — два разных кандидата на одном `msg_id` и повтор без дублей. Строка леджера: `MAC-EXP-09`.
- [MOD-ACL-UX-01 / каталог модулей, дрейф реестра] JS-fallback каталога в `web/app.js` может расходиться с Python `module_registry`: модуль, добавленный только в Python, не появится в UI, а удалённый останется в JS. Источником каталога должен быть ровно один Python-реестр (JS — только аддитивный рендер без собственного списка); проверка — модуль, существующий только в Python, виден в каталоге и открывается. Строки леджера: `MAC-S2-49`, `MAC-S5-CAT-02`.

## Добавлено 2026-11-09 (выкладка 2.58.170 — операционные хвосты)

- [2.58.170, гигиена .env, отдельная адресная задача] На проде остались **четыре мёртвых ключа `CHECKUP_BETTERSTACK_SQL_*`** в `.env` (один из них — секрет). Код `42f068df` их больше не читает: чтение журнала «чекапа» идёт локальным путём (`services/system_logs_fetcher.py`, без сетевого клиента), вхождений `CHECKUP_BETTERSTACK*` в коде нет — только исторические `plans/**`. Действие: отдельным точечным изменением удалить четыре ключа после доказательства отсутствия потребителей (`.env.example`, deploy-скрипты, сторонние тулы); ключ-секрет удалять только вместе с проверкой, что он нигде не используется. В релиз 2.58.170 не входит и поведение не меняет.
- [2.58.170, эксплуатация БД, чтобы не повторять] **На VPS нет CLI `sqlite3`.** Любые будущие снапшоты и read-only проверки БД выполнять venv-интерпретатором проекта (`.venv/bin/python` + модуль `sqlite3`), а не `sqlite3` из оболочки: иначе проверка падает «command not found» и может быть принята за отсутствие данных. Зафиксировано при миграции v45 (`user_version 44→45`, `schema_migrations 33→34`, `quick_check ok`) — артефакт `plans/features/mod-acl-ux-01/evidence/m5a/m5a-deploy-2.58.170.md` §6.

## Добавлено 2026-11-09 (выкладка 2.58.172 — контракт уроков, наблюдения)

- [2.58.172, observability-cosmetic, пробел маппера] `experience.fresh_stream_lag` эмитится с `reason_code="fresh_stream_lag"`, которого нет в словаре известных кодов `services/mca_events.py`, поэтому в событии виден маркер `unmapped:18d14796` (стабильный `sha256`-префикс кода, `18d14796` = первые 8 hex от `fresh_stream_lag`). Само событие полноценное: `usage_json` содержит `chat_id`, `lag_rows`, `cursor_rowid`, `threshold` — потерян только человекочитаемый код причины. Действие при следующем касании маппера: добавить `fresh_stream_lag` в известные коды (и проверить соседние новые коды контракта уроков тем же способом), без нового sink. Блокером не является; артефакт — `plans/features/mod-acl-ux-01/evidence/m5l/lessons-deploy-2.58.172.md` §8.
- [2.58.172, watch, не дефект] Два разных урока типа `failure_pattern` в разных чатах могут иметь один и тот же канонический текст рекомендации: текст следует из `(lesson_type, rule_key)` в `CANONICAL_RECOMMENDATIONS` / `mca_lessons_semantic_templates`, а не из чата. Это не утечка между чатами — scope, независимые источники и `temporal_rank` у уроков свои, совпадает только сервер-каноническая формулировка. Наблюдать: если одинаковый текст начнёт путать разбор инцидентов или владельца в UI, показать рядом scope/источник; отдельной задачи сейчас не заводить.

## Добавлено 2026-11-09 (SELF-DIAG-01 D2 — предсуществующие падения набора, non-blocking)

Зафиксировано один раз при привязке доказательств D2 на кандидате `98bc424e`; независимый Reviewer подтвердил,
что все три падения воспроизводятся на родителе `3b1ba3b2` и к D2 не относятся
(см. `plans/features/self-diag-01/evidence/d2/d2-evidence-98bc424e.md` §7).

- [PRE-EXISTING, test-maintenance, требует решения об обслуживании] `test_every_editable_prompt_has_reachable_surface` — падает одинаково на `3b1ba3b2` и `98bc424e`. Тест сверяет редактируемые промпты с достижимой поверхностью админки, и после появления новых ключей/поверхностей его ожидания устарели. К диагностической политике D2 отношения не имеет: промпты и их реестр кандидат не меняет.
- [PRE-EXISTING, test-maintenance, требует решения об обслуживании] `test_forbidden_paths_out_of_diff` — падает одинаково на `3b1ba3b2` и `98bc424e`. Тест сверяет запрещённые пути с диффом и не учитывает накопленный состав изменений ветки `integ/unify-release`; это гигиена теста, а не нарушение изоляции файлов в D2.
- [PRE-EXISTING, test-maintenance, требует решения об обслуживании] `test_grep_audit_counts_are_stable` — падает одинаково на `3b1ba3b2` и `98bc424e`. Тест фиксирует счётчики grep-аудита по дереву и расходится с фактическим содержимым после добавления новых модулей; числа надо пересчитать один раз на актуальном стволе, а не подгонять под каждого кандидата.
- Решение об обслуживании (одно, без нового эпика): пересчитать ожидания трёх тестов на актуальном стволе и либо перевести их в стабильный инвариант (например, «каждый редактируемый промпт либо имеет поверхность, либо явно помечен как служебный»), либо признать историческими и удалить. До этого решения падения считаются предсуществующими и не блокируют ни D2, ни релиз; выдавать их за регресс конкретного кандидата нельзя.

## Добавлено 2026-11-10 (выкладка 2.58.176 — состояние вне релиза, наблюдение)

- [2.58.176, конфигурация прода, НЕ дефект релиза] Capability изображений в проде **не настроена**: `caps.resolve("image_generation")` → `available=False`, `status=not_configured`, `reason=image_provider_unconfigured` (ключ провайдера изображений в `.env` не задан). Поэтому команда «Бот, нарисуй кота» на 2.58.176 возвращает **управляемый отказ** «не настроено», и сквозной путь генерации (платный вызов провайдера, доставка картинки в чат) проверить на проде нельзя. Состояние предшествует релизу 2.58.176 и им не менялось: `capability_registry` и ключи провайдеров в дельту не входят. Действие: когда у владельца появится решение по провайдеру — задать ключ эксплуатационной настройкой и один раз прогнать сквозную проверку команды; отдельного кода это не требует и блокером P0-среза не является. Факт зафиксирован в `plans/features/smart-module-semantic-routing/evidence/p0-release-2.58.176.md` §8 и в `evidence/p0-binding-2.58.176.md`.


## Добавлено 2026-11-10 (выкладка 2.58.177 — состояние вне релиза, наблюдение)

- [2.58.177, описание параметра расходится с поведением] В `services/param_catalog.py:1768`
  параметр `DIG_PRE_GATE_ENABLED` описан как рабочий пре-гейт («dig_into_lore: пре-гейт
  маркеров ностальгии»), хотя после P1 semantic-routing флаг **инертен**: потребителей в
  `services/` ноль (проверено на выкаченном дереве), поле сохранено только ради
  совместимости конфигурации. Нужна правка одной строки описания (отметить, что флаг
  не читается, а решение о `dig_into_lore` принимает модель) + переиздание F8-пина
  каталога. Решение об обслуживании — одно, отдельного эпика не требуется.
- [PRE-EXISTING на 2b7e9c7f, test-maintenance] В широком прогоне (121 файл direct/vision/
  nostalgia/lore/experience/style/speech/guard/evidence) 11 падений воспроизводятся
  идентично на `2b7e9c7f` и на `1a4a9b1b`, релизом не привнесены: `test_budget_guardrails_round1024::TestMenuFreeze`
  (menu freeze ожидает 15 позиций, в дереве 16), `test_direct_fallback_recompose_asap32`
  (5 тестов: локальный мок `fb_retries()` без kwarg `sent` против `services/llm_client.py`),
  `test_outgoing_guard_round1022::test_every_send_point_is_registered_or_allowlisted`
  (незарегистрированная send-точка `handlers/meme_command.py`),
  `test_p0_followup_nostalgia_ab::test_job_registered_at_off_start_and_hot_enable_works`.
  Ранее уже перечисленные `test_nostalgia_worker::test_year_back_candidate_sent` и
  `test_speech_p0_a2_memory::test_style_anchors_not_broken` повторяются в том же наборе.
  Решение об обслуживании — одно, вне рамок P1.
  **Дополнение 2026-11-11 (лейн порта 2.58.189 — уточнение к пункту `test_direct_fallback_recompose_asap32` выше; отдельной записи не заводится).**
  - **Зона:** `services/llm_client.py` — контракт `_fallback_with_retries(payload, sent=…)` (объявление в текущем дереве на строках 1200–1202) против пяти локальных двойников `async def fb_retries(payload)` в `tests/test_direct_fallback_recompose_asap32.py`. Продуктовый код передаёт `sent` в двух точках — `generate` (`llm_client.py:1434`) и `generate_chat` (`llm_client.py:1725`); двойник такого аргумента не принимает, поэтому вместо ответа fallback-путь получает `TypeError` и тест рушится до сверки утверждений.
  - **Воспроизведение:** `pytest tests/test_direct_fallback_recompose_asap32.py` → **5 failed / 3 passed**: `test_chat_recomposed_under_fallback_budget_tools_kept`, `test_chat_no_adapter_primary_sized_payload_fallback`, `test_chat_adapter_failure_loud_oversized_diagnostic`, `test_generate_adapter_error_loud_and_payload_intact`, `test_generate_adapter_invalid_shape_loud`; текст падения — `TypeError: … fb_retries() got an unexpected keyword argument 'sent'`. Идентичность базе `c087253d` (прод 2.58.188) проверена структурно по содержимому файлов на этом коммите: в `c087253d:tests/test_direct_fallback_recompose_asap32.py` те же пять двойников `async def fb_retries(payload)`, в `c087253d:services/llm_client.py` те же две точки `_fallback_with_retries(payload, sent=sent)` — механизм падения тот же.
  - **Что при этом видит пользователь (уточнение к прежней формулировке «LLMError выходит наружу»):** `LLMError("primary down")` сам наружу **не** протекает — он перехватывается в ветке fallback (`LLM fallback attempt | primary_error=…`, `llm_client.py:1404–1409`), после чего запрос уходит на запасную модель. Если fallback отвечает — ход продолжается на запасной модели, а негодный recompose даёт громкую диагностику `oversized_risk=1` (`llm_client.py:1421–1433`), но не тихую отправку. Если fallback не ответил вовсе — намеренно поднимается исходная ошибка primary (`raise exc from None`, `llm_client.py:1442`): ход падает громко, тихого пустого ответа нет. Поэтому 5 красных тестов **не** означают поломку хода у пользователя; их реальный эффект — контракт recompose (поведение адаптера и громкая диагностика oversized-risk) сейчас не проверяется вообще, и будущая регрессия в этой ветке пройдёт незамеченной.
  - **Связь с активной работой:** предсуществующее, к срезу инспектора хода (порт 2.58.189) отношения не имеет, ни одним текущим P0-тикетом не покрыто; изоляция релиза и поведение прода не затронуты.
  - **Предлагаемое действие:** обновить пять двойников (`async def fb_retries(payload, sent=None)` либо подменить именно `_fallback_with_retries`), прогнать файл целиком (ожидание 8 passed) и одной пробой подтвердить, что утверждения по-прежнему падают на сломанном recompose. Отдельного эпика не требуется, стоимость — минуты.
  - **Рядом, одной строкой (тот же класс — предсуществующее, не дефект среза):** четыре JS-юнит-пина `APP_VERSION` — `tests/js/round1025_hotfix7_shell_glass_heartbeat_test.js`, `round1025_hotfix8_shell_aurora_test.js`, `round1025_hotfix9_shell_flex_glass_aurora_test.js`, `round1025_hotfix10_glass_geometry_bg_test.js` — на `c087253d` ждут `2.58.187` при `config/settings.py: APP_VERSION = "2.58.188"` → 4 красных, одинаково на базе и на порте. Пины отстают от бампа релиза с линии 2.58.168 (2.58.173–2.58.184 — пин 168, 2.58.185–2.58.187 — в синхроне, 2.58.188 — снова отставание); лечится перепиновкой при бампе, к срезу инспектора хода отношения не имеет.
  - **Источник находки:** `c087253d` (прод 2.58.188), обнаружено 2026-11-11 при подготовке порта 2.58.189; отдельная задача и human gate не заводятся.

## Обновление 2026-11-10 (выкат 2.58.179 — квантовый срез QND-NONDET, non-blocking)

- [2.58.179, QND-NONDET, ограничение аренды расписания] Аренда строки `semantic_schedule` снимается только
  `mark_executed`/`mark_missed`: `sched.release()` не вызывается на тиковом (и событийном) пути инициативы.
  Поэтому «холостой» тик держит аренду до `limits.qnd_lease_seconds` (сейчас 300 с при heartbeat 300 с) —
  в проде это безопасно, но при уменьшении периода heartbeat ограничит частоту попыток по чату (вторая
  попытка внутри TTL получит `lease_held`). Корневая причина одна — нет явного release в пути без
  исполнения; чинить там же, операцией release после проверки «нечего исполнять». Строку `QND-07`
  (единственное исполнение при конкуренции) не блокирует; найдено при выкате (release record §8).
- [PRE-EXISTING, test-maintenance, не блокирует выкат] `test_cfg03_param_audit::test_visible_dead_knobs_are_exactly_documented`
  падает на `flags.dig_pre_gate_enabled` — и на базе 2.58.178 тоже: список «мёртвых ручек» в тесте расходится
  с фактическим состоянием каталога. Это тот же дефект учёта, что уже описан в записи 2.58.177 (ручка
  инертна, читателей в `services`/`handlers` нет), но здесь речь о форме падения аудита; правится одним
  обслуживанием теста/каталога, не в квантовом срезе и не в P1.

## Добавлено 2026-11-10 (M1-аудит 2.58.180 — открытая проверка, утечка не подтверждена)

- [MOD-ACL-UX-01 / `avatars`, правило доступа не установлено] `GET /api/avatar/{kind}/{tid}` (`web/api/avatars.py`, 1 эндпоинт) проверяет только TMA-аутентификацию и не имеет ни админского, ни чатового предиката: любой авторизованный пользователь Mini App может запросить аватар по произвольному Telegram id. Это **не подтверждённая утечка**: аватар — данные профиля, которые видны и в обычных чатах, поэтому корректное правило может быть «видимость в общем чате» (`chat_access`/`can_access_chat`), а не админ-проверка; ставить `requires_global_admin` нельзя — это отберёт штатный аватар у обычного пользователя. Перед любым исправлением нужна проверка: (1) какое правило следует из ТЗ и действующей resource-модели (`services/access.py`, `services/chat_access.py`), (2) какие экраны Mini App уже используют эндпоинт и что они ожидают. Отдельной строки леджера нет намеренно: M1-аудит фиксирует это как границу, а не как дефект. Evidence: `plans/features/mod-acl-ux-01/evidence/m1/acl-audit-2.58.180.md` §2.
  **Закрыто по существу 10.11.2026:** проверка проведена — дыра **подтверждена** (чужой аватар выдавался по id, и id уходил в Bot API), правило выбрано «self / доступный чат / участник доступного чата / глобальный админ» и реализовано на ветке `fix/avatar-scope` (`a2721908` + `c2255690`), ревьюер воспроизвёл дыру на базе и подтвердил фикс. Строка леджера теперь есть — `MAC-AVATAR-01` (`plans/features/mod-acl-ux-01/requirements-map.json`), PENDING до выката. Эта запись остаётся только как история проверки, а не как открытый пункт.

## Добавлено 2026-11-10 (avatar scope — не-блокирующие заметки после подтверждённого фикса)

- [MOD-ACL-UX-01 / `MAC-AVATAR-01`, производительность] `_shares_chat_with` (`web/api/avatars.py`) на каждый запрос чужого аватара перебирает **все** профили лора и делает 1–3 запроса к БД на чат (`get_users_meta`, дальше `is_chat_admin`, плюс резолв доступа `can_access_chat` по каждому подходящему чату); кэша у этого обхода нет. Для пет-проекта с 1–2 чатами это нормально и ничего не блокирует. Если число чатов вырастет, обход стоит ограничить (кэш «кто с кем в общем чате» с TTL либо индекс/батч-запрос вместо цикла по профилям). Найдено при ревью фикса, не дефект безопасности.
- [MOD-ACL-UX-01 / `MAC-AVATAR-01`, семантика заголовков] Ответ `403` на `/api/avatar/...` не несёт `Cache-Control: no-store` (сейчас только тело/статус). По RFC это безопасно: 403 не кэшируется shared-кэшем по умолчанию и `private`-ответы сюда не попадают, поэтому не блокер. Если захочется явности — добавить `Cache-Control: no-store` в 403-ветку вместе с существующим `Vary`, не меняя правило доступа.

## Дополнение 2026-11-10 (unified-reply UR-B evidence, тестовый кандидат 6099cc17)

- [unified-reply / `UR-07.3`, продуктовый пробел: дата источника в поиске не существует как данные] Принятая формулировка требует «источник, дата и ограничения», но для результатов поиска даты нет в данных вообще: (1) `_parse_search_sources` создаёт `SourceRecord(published_at='')` — в докстроке прямо «если публикации даты не сообщают — пустая строка, не выдумывать»; (2) у `EvidenceSource` (`services/direct_execution.py:399`) нет поля даты; (3) `build_evidence_pack` рендерит заголовок `[Источник N | tool | status]` без даты; (4) `SearchAggregator._format_hits` (`services/search_aggregator.py:866`) отдаёт только `title`/`snippet`/`url`. Дата доезжает только по пути `fetch_article` (`web_content_extractor` → `tool_router` → meta), это и фиксирует `tests/test_asap8_v6_wc_direct_d04.py::test_per_source_block_carries_source_date_and_limits` (для веб-блока `published_at==''`, даты в паке нет). Тестом не лечится: нужен слайс «дата от провайдера поиска, если он её поставляет, иначе явная пометка „дата не сообщается источником“». До слайса корректное поведение пака — не изобретать дату.
- [unified-reply UR-B evidence, замечания ревьюера к артефактам прогона `WorkspaceData/reports/unified-reply/ur-b-evidence-2.58.181/`, non-blocking] Три дефекта оформления отчёта: (1) нет `sha256`-манифеста файлов — целостность набора приходится перепроверять вручную; (2) в README кандидатом назван родитель `92070d0e`, хотя ревьюированный кандидат — `6099cc17` (92070d0e = прод 2.58.181, продуктовый базис); (3) логи сохранены в UTF-16LE (BOM `FF FE`), из-за чего обычный `grep`/`diff` и часть инструментов CI по ним не работают. Правки — при следующем прогоне UR-B, на вердикт не влияют.
- [unified-reply UR-B, терминология evidence-пака] «per-source» в паке означает **per tool source** (один блок на один tool-вызов: `execute_web_search`, `fetch_article`, …), а не per результат поиска: несколько хитов одного поиска живут внутри одного блока и делят его квоту. Это важно при чтении acceptance UR-07.3/UR-14: «у каждого источника своя дата» в текущем коде невыразимо, пока блок один на tool.

## Добавлено 2026-11-11 (VMQ-TIME: заморозка кандидата, провизорный стемминг, итог перепроверки «невозможности»)

- [vmq-onto-01 / `VMQ-MEM-TIME`, стемминг по таблицам окончаний — провизорная мера] Стемминг `stem_word()` по существующим суффиксным таблицам (`prefix_or_stem` в FTS-вызове периодного добора) зафиксирован как **временная поддержка полноты recall**, а не универсальное решение смыслового поиска. Наращивать его новыми словарями, списками исключений и ручными правилами под неудачные запросы запрещено решением владельца 11.11.2026 (`plans/owner_inputs/2026-11-11-vmq-time-freeze-and-scope.md`, OI-2026-11-11-VMQ-TIME-FREEZE). Кандидат слайса заморожен на `709865f6`; остаток слайса уходит на следующий утверждённый этап памяти, а не чинится здесь.
- [vmq-onto-01 / `VMQ-MEM-TIME`, формулировка «семантический поиск по старым периодам невозможен» — ПЕРЕПРОВЕРЕНО, была неверной] Architect выполнил проверку: `plans/features/vmq-onto-01/evidence/vmq-mem/old-period-semantic-recheck.md` (sha256 `8380b5c2…`), коммит `995aca5b`. Внутри KNN фильтр по aux-колонке запрещён, но **соединение KNN-подзапроса по `rowid`** (`= fact_id` в проде) с `graph_facts` и фильтр по `COALESCE(message_timestamp, created_at)` работает на sqlite-vec 0.1.9 — ограничитель это глубина пула кандидатов, а не отсутствие фильтра. Комбинированное извлечение (вариант 1) признано VIABLE двумя небольшими правками; пост-фильтр метаданных после KNN (вариант 2) жизнеспособен, но вырождается (top-10 вектора 2026-доминирован в 4/5 классов); эпизоды/сообщения семантически не индексируются. Рекомендованный узкий вариант и приёмка (замер на копии прод-БД + измеренная латентность вектора) записаны отложенным блоком `deferred_next_memory_stage_2026_11_11` в `plans/features/vmq-onto-01/requirements-map.json` — как следующая ступень памяти, **не** часть замороженного слайса.
- [unified-reply / `UR-SRC-DATE`, дефект даты веб-источника оформлен отдельной строкой] Прежняя запись от 10.11.2026 выше остаётся историей находки; работа теперь ведётся отдельной строкой `UR-SRC-DATE` (срез `UR-SRC-DATE`, свой критерий DONE в карте `plans/features/unified-reply/requirements-map.json`), независимо от VMQ-TIME и инспектора хода. `UR-07.3` при этом сохраняет только остаточную приёмку (остановка adaptive-добора).
- 2026-11-11 (production audit, unrelated to the current slice): `services/meme_initiative.py::record_attempt` fails with `sqlite3.OperationalError: database is locked` — 78 tracebacks in 24 h, so the meme attempt journal silently loses entries (risk of duplicate initiatives and lost observability). Not related to quantum or RAG; needs a bounded DB-contention fix.

## Добавлено 2026-11-11 (unified-reply UR-F: контрольный проход инспектора — обход словаря и остаточные backend-гэпы)

Пять гэпов из контрольного прохода по кандидату `dbf89a96`/`b457ad0e` (`plans/features/unified-reply/evidence/ur-f-step3-codepass-review-2026-11-11.md`). Каждый заведён один раз; уже закрытые не дублируются.

- [unified-reply / `UR-F`, инспектор хода: два блокирующих гэпа уже ЗАКРЫТЫ — в бэклог не добавлены] (1) **Время reply-parent** закрыто кандидатом `b457ad0e`: `reply_to_message_ts` в событии → `source.reply_to_ts` в allowlist-проекции → дата в строке «в ответ на: … (сообщение N, dd.mm hh:mm)»; строка `UR-20.4` VERIFIED. (2) **Дата/диапазон конспекта** закрыты тем же кандидатом: у блока `global_head` появились `window_start_ts`/`window_end_ts`, единый source id честно назван отсутствующим; строка `UR-20.5` VERIFIED. Записи приведены здесь только чтобы эти два пункта не завели повторно.
- [unified-reply / `UR-F`, инспектор хода: нет тоталов у блоков и своих реплик при усечении] При `truncated` у блоков и своих реплик отсутствуют `blocks_total`/`self_outputs_total`, поэтому честная формула «показаны первые N из M» есть только у потерянных (`dropped_total`), а у блоков и реплик печатается «сколько всего — в событии нет». Данные о полном количестве известны в момент усечения, но в событие не пишутся. Нужно: писать тоталы рядом с усечёнными списками (шаг 1) → объявить в allowlist (шаг 2) → печатать «показаны N из M» (шаг 3). Дефект не блокирует показ самих строк.
- [unified-reply / `UR-F`, инспектор хода: две формы имени блока writer] Имена блоков приходят в двух формах: `snake_case` (`global_tail`, `global_middle`, `global_head`) из выбора контекста и CamelCase (`Global_Context`, `UserResolutionMap`, `Conversation_Thread`, …) из writer-манифеста. Словарь вынужден знать обе формы, поэтому один и тот же блок получает разные подписи, а новое имя без записи в словаре снова показывается кодом. Нужно: нормализовать имя блока на проекции (одна каноническая форма) и держать один словарь подписей; чинится в связке с обходом словаря в UI.
- [unified-reply / `UR-F`, инспектор хода: `style.rules` содержит несработавшие правила] В `style.rules` попадают записи проверки, а не только сработавшие правила, и карточка показывает их наравне со сработавшими: счётчик правил завышен, а «какие правила реально сработали» (требование §5) читается неверно. Статусы `pass`/`repaired` и причины различаются в данных, но список не разделён. Нужно: либо разделить на проекции «сработало / проверено без нарушений», либо явно подписать несработавшие как проверенные; новый контракт не требуется.

## Добавлено 2026-11-11 (выкладка 2.58.188 — SELF-DIAG-01 D2, наблюдения вне дельты)

- [SELF-DIAG-01 / D2, `getChatMember` для аккаунта `479167456` — fail-safe `unverified`, severity **low**] На реальном боте (`PERMsoc_bot`, 2.58.188 @ `c087253d`) Telegram отвечает `TelegramBadRequest` на `getChatMember` для аккаунта `SLAVIK_USER_ID` = `479167456` в **обоих** рабочих чатах (`-1004482340693`, `-1002661910336`), поэтому этот id никогда не подтверждается как администратор чата и всегда резолвится в `unverified` (`denied_auth_unverified`). Это **не** утечка и не дефект политики: отказ fail-safe, ровно требуемое поведение при ошибке API Bot API. Причина на стороне Telegram/конфигурации (id не резолвится этим ботом в этих чатах), а не в срезе D2 — в дельту 2.58.188 (`952b9ebd..c087253d`) оно не входит. При следующей работе с матрицей доступов нужен явный выбор: либо другой способ подтверждения роли этого id, либо снятие его из конфигурации. Evidence: `plans/features/self-diag-01/evidence/d2/sd1_d2_03.json` (`incidental_findings`), `plans/features/self-diag-01/reports/deploy-2.58.188.md` §5/§7.

## Добавлено 2026-11-12 (выкладка 2.58.191 — наблюдения вне дельты среза)

- [`services/chat_params._load`, первый холодный запрос диагностики инициативы ~25 с] На проде 2.58.191 первый (холодный) запрос `GET /api/initiative/mechanism-diagnostics` занял ~25 с с fail-open WARNING в `services/chat_params._load` (PG `fetchrow`), последующие — 0.2–0.4 с; пользовательского эффекта не было (ответ 200 с осями), код `chat_params` в 2.58.191 не входит (байт-в-байт с 2.58.190). Дубликат не создан: это единственная запись по этому наблюдению. Предлагаемое действие при следующем касании `chat_params`: разобрать дешёвый первый путь (таймаут/пул/повтор) и подтвердить холодным запросом после рестарта; отдельная задача не создавалась. Evidence: `plans/features/p0-init-meme-ux-diag/release-258191/deploy.md` §4.

## Добавлено 2026-11-12 (выкладка 2.58.189 — наблюдения вне дельты среза)

- [unified-reply / `UR-F`, инспектор хода: шесть delivery-ops без русских подписей] На проде 2.58.189 шесть реальных операций доставки (`reasoning_marker_strip`, `evidence_egress_guard`, `owner_style_punctuation`, `plain_render`, `egress_sanitize`, `telegram_chunk`) отсутствуют в словаре подписей `web/app.js` и печатаются как `код: <op>` — это контрактный fallback (`TURN_UNKNOWN_CODE = 'код: '`), а не сырое служебное значение и не дефект приёмки: внутренний код без расшифровки запрещён, а префикс «код: …» контрактом разрешён. Страдает читаемость — английское имя хуже русского пояснения. Предлагаемое действие: добавить шесть подписей в словарь (одна правка `web/app.js` плюс JS-тест на эти подписи); отдельная мелкая доработка без нового контракта, без новой задачи и без Human Gate. Evidence: `plans/features/unified-reply/reports/deploy-2.58.189.md` §5/§7.

## Добавлено 2026-11-12 (S5b: привязка e92cdcd5, кандидат одобрен и не выложен)

- [S5b / `BL-S5B-ALREADY-PENDING-PRESERVED`, `already_pending` сообщает `preserved=true` про чужой файл, severity **low**] Зона: `services/meme_initiative.py::defer_generated_meme`, ветка `already_pending` (строка 2375 кандидата `e92cdcd5`, 2266 базы): при гонке свежий файл удаляется через `remove_deferred_bytes`, а вызывающий код в ветке `sender is None` пишет `publication.artifact.preserved = bool(deferred) = true`, и это ссылка на байты ДРУГОЙ, уже стоящей в очереди задачи, а не на удалённые. В нормальном потоке недостижимо (в чате одна отложенная строка на чат, и она же доставляется), потери байтов нет, отправок не добавляет и не отнимает — дефект только в точности диагностики. Предлагаемое действие при следующем касании diagnostics: различать `preserved_already_pending` (durable-строка уже есть, этот файл удалён) вместо `preserved=true`. Отдельная задача не заводится. Evidence: `plans/features/p0-init-meme-ux-diag/evidence/s5b/binding-e92cdcd5.md` §2, `plans/features/p0-init-meme-ux-diag/requirements-map.json` → `backlog_findings`.
- [S5b / `BL-S5B-EVENT-TICK-SENDER`, событийный тик инициативы без привязанного бота продолжает тратить оплаченный слот, severity **medium**] Зона: `services/initiative_observer.py::_meme_sender` (2095–2098: `self._bot is None` → `None`) и вызов `meme.on_initiative_cycle(sender=self._meme_sender())` (2027–2033); файл в дельту `e92cdcd5` не входит. Поэтому `sender=None` в событийном проходе — по-прежнему штатный случай, и каждый такой проход списывает суточную квоту без отправки; S5b меняет только судьбу байтов (откладываются вместо потери), корневая причина остаётся. Теперь это видно как `not_delivered` с `reason_code=publisher_not_bound`, а не как тихая потеря, поэтому починка не срочная, но и живая половина S5b без неё закрывается только естественным случаем. Предлагаемое действие следующего шага: либо привязать бота к событийному тику, либо не расходовать слот до появления отправителя; отдельная задача и Human Gate не создавались. Evidence: те же артефакты, §1.5 и §3.

## Добавлено 2026-11-12 (golden-graphics: прогон tests/test_web*.py перезаписывает 48 файлов)

- [тестовый портфель / `BL-WEB-GOLDEN-DATE-STAMP`, прогон набора `tests/test_web*.py` переписывает 48 файлов golden-графики текущей датой, severity **low**] Зона: набор `tests/test_web*.py` (68 файлов; Playwright-захваты, в т.ч. `tests/test_webapp_evol_w13_touch_portal.py` и `tests/test_webapp_evol_w15_composition.py`, пишут в `plans/features/evol/audit/evidence/`). При прогоне 48 отслеживаемых файлов evidence перезаписываются со штампом текущей даты — воспроизведено на **обоих** чекаутах, базовом `7a7cd0ce` (2.58.193) и релизном `6c11fc08` (2.58.194), поэтому к дельте этой выкладки отношения не имеет. Влияние: шум в рабочем дереве и диффе; продукт, тесты и приёмка не затронуты, ни одна строка карты от этого не зависит. Предлагаемое действие при следующем касании тестового портфеля: изолировать захваты от отслеживаемого каталога evidence либо нормализовать дату в имени/метаданных снимков. Отдельная задача не заводится, Human Gate не требуется. Evidence: `plans/features/p0-init-meme-ux-diag/requirements-map.json` → `backlog_findings` (`BL-WEB-GOLDEN-DATE-STAMP`), `release-258194/deploy.md` §3 (прогон 1539 passed / 11 failed по `tests/test_web*.py`).

## Добавлено 2026-11-12 (S2-ID: привязка 16cdb3b8 — durable-запись строки попытки)

- [S2-ID / `BL-RW-D4-REPEATED-HOLD-LOG`, повторное удержание того же `attempt_id` пишет вторую «held» ERROR-строку, severity **low**] Зона: `services/meme_initiative.py::SqliteQuotaLedger._hold_unpersisted` / `_log_held_row` (ветка отказа обоих носителей, кандидат `16cdb3b8`). В `_unpersisted` дубль не добавляется — дедупликация по `attempt_id` есть, — но полная ERROR-запись «held» пишется при каждом вызове, поэтому в логе на один `attempt_id` может оказаться две и более записей, тогда как в журнале строка одна (`INSERT OR IGNORE`). Влияние: только шум в логе и риск пересчитать факты попытки при разборе по логам; потери данных, дублей в журнале и повторных отправок нет, приёмку `P0IM-ID-FINISH` это не нарушает. Предлагаемое действие при следующем касании `record_attempt`: писать «held (repeat)» без полного payload либо логировать полную строку только при фактическом добавлении в `_unpersisted`. Отдельная задача и Human Gate не создавались. Evidence: `plans/features/p0-init-meme-ux-diag/evidence/s2id/pm-binding-16cdb3b8.md` §5–§6, `requirements-map.json` → `backlog_findings` (`BL-RW-D4-REPEATED-HOLD-LOG`).


## Добавлено 2026-11-12 (final train P0-INIT-MEME: экранные поля и durability)

- [p0-init-meme-ux-diag / P0IM-PB-COUNT, счётчик `llm_calls` считает только успешно записанные этапы, severity **low**] Наблюдение Builder/Reviewer при приёмке `f2d3619d`: `llm_calls` увеличивается по записанным этапам (summary/joke/image), а UI подписывает значение как «LLM-вызовы»; неудавшийся вызов провайдера в счётчик не попадает. Продуктовая приёмка `P0IM-PB-COUNT` не нарушена (счётчики раздельные, окно одно), но подпись может быть прочитана шире факта. Следующее действие: при следующем касании диагностики либо переименовать подпись в «записанные LLM-этапы», либо добавить отдельный счётчик попыток. Evidence: `plans/features/p0-init-meme-ux-diag/evidence/final-train/binding-durability-926b093a.md`, дифф `f2d3619d`. Human Gate не требуется.
- [p0-init-meme-ux-diag / P0IM-PB-VOCAB, окно свежести текста берётся из действующего `effective_limits`, а не из снимка прохода, severity **low**] `services/initiative_diagnostics.py` вычисляет `stale_window_seconds` для текстовой инициативы из текущих эффективных лимитов (интервал оценки/мягкая цель). При смене интервала оценка «устарело» пересчитывается задним числом для прошлых записей; чтобы этого избежать, нужно записывать интервал в момент прохода (изменение схемы), что в текущем срезе запрещено. Следующее действие: при следующем изменении схемы журнала сохранять окно в записи; до этого — осознанное ограничение, не блокер. Evidence: `f2d3619d`, `services/initiative_diagnostics.py` (окно `effective_limits`), binding final train.
- [p0-init-meme-ux-diag / P0IM-PB-STEP, ассоциация шага текста с событием по `ts` хрупка, severity **low**] `web/app.js` сопоставляет шаг текстовой трассы с `mca_events` по точному `ts` (`eventByTs`). Сегодня безопасно (события инициативы не пишут `duration_ms`/`request_id`), но при нескольких событиях в одну секунду или при добавлении этих полей в события ассоциация может стать неоднозначной. Следующее действие: при следующем изменении трассы перейти на явный `span_id`/`trace_id` в шаге. Evidence: `web/app.js` (final train), `tests/ui_initiative_rework_e2e.py`.
- [p0-init-meme-ux-diag / `test_t5_every_text_send_site_passes_publish_guard`, уже существующий неохранённый вызов в `tools/rlr_live_proof.py:580`, severity **low**] Тест падает одинаково на базе `6c11fc08` и на кандидате (4 предсуществующих падения серии 15 файлов), потому что `tools/rlr_live_proof.py:580` вызывает текстовую отправку без publish-guard. Это не регрессия текущего кандидата и не пользовательский дефект, но тест теряет покрытие контракта. Следующее действие: отдельная маленькая правка инструмента/теста при следующем касании; не входит в приёмку эпика. Evidence: прогон базы и кандидата в `evidence/final-train/binding-f984f06a.md`.


## Добавлено 2026-11-12 (выкладка 2.58.197 — итоговая сверка P0-INIT-MEME)

- [p0-init-meme-ux-diag / `BL-OVLIST-LABEL-DUP`, метка способа попытки в строке события обзора печатается дважды, severity **low**] Зона: `web/app.js::initiativeRecentEvents` / `web/index.html` (строка события обзора). На выложенной 2.58.197 оба чата показывают «12.11.2026, 09:46 · Мемы · автоматически · **автоматически** · Пропуск · пропущено · кулдаун» — слово повторяется, потому что заголовок строки уже содержит тип+способ, а метка выводится ещё раз (`live-ov-list-2.58.197.json`, `live-overview-chatB-2.58.197.png`). Приёмку `P0IM-OV-LIST` это не нарушает (метка присутствует и верна), влияние — только читаемость. Следующее действие при следующем касании обзора: оставить метку в одном месте (либо в заголовке, либо в подписи), добавить JS-проверку на отсутствие дубля. Отдельная задача и Human Gate не создавались. Evidence: `plans/features/p0-init-meme-ux-diag/release-258197/live-ov-list-2.58.197.json`, `requirements-map.json` → `backlog_findings` (`BL-OVLIST-LABEL-DUP`).
- [p0-init-meme-ux-diag / `BL-INSPECTOR-RETENTION-WORDING`, формулировка политики хранения Inspector «последние 24 записей процесса» вместо «24 записи», severity **low**] Зона: `web/api/speech.py::INSPECTOR_RETENTION` и `last_run_note` correlation-режима, `web/api/initiative_publications.py::FULL_TEXT_STORAGE`, `web/app.js::iniFullTextNote`. Смысл верный (кольцо — 24 записи процесса, общие для чатов), но падеж/число читаются как ошибка; отмечено Reviewer как BACKLOG_ONLY (`review-3b1c4ba9`, Finding). Влияние — только текст; приёмка `P0IM-PB-ACCESS` не нарушена. Следующее действие при следующем касании этих строк: «последние 24 записи процесса». Отдельная задача не заводится. Evidence: `plans/features/p0-init-meme-ux-diag/evidence/closure-train/review-3b1c4ba9.md`, `requirements-map.json` → `backlog_findings` (`BL-INSPECTOR-RETENTION-WORDING`).

## Добавлено 2026-11-13 (D4-A, кандидат 8c035908 — принят ревью, не выложен)

- [self-diag-01 / `SD1-D4A-B-1`, `.gitignore:7` (`deploy_*.py`) матчит новый модуль `services/deploy_identity.py`, severity **medium (packaging)**] Зона: `.gitignore:7` и `services/deploy_identity.py` (кандидат `8c035908`, база `25876167`; файл tracked, добавлен force-add в `673fa0e6`). Риск: сборка/выкладка, которая фильтрует файлы по `.gitignore` (`git clean -X`, `rsync --exclude-from=.gitignore`, `git archive` с атрибутами), может не включить или удалить модуль; обычный `git checkout` релизной ветки его включает. Не блокер D4-A и не часть контракта v1.1: Amendment 1 §B1 явно оставляет это BACKLOG/D4-B. Действие при следующей правке deploy-контракта: сузить шаблон до `/deploy_*.py` либо добавить `!services/deploy_identity.py` и проверить на release-checkout. Evidence: `plans/features/self-diag-01/evidence/d4/review-d4a-8c035908.md` §7, `evidence/d4/binding-d4a-8c0359085c5e6419dd27ac7e5c3dc3b8cb98cdf7.md` §8.
- [self-diag-01 / `SD1-D4A-B-2`, таймаут `git log` в `recent_commits` маппится в `git_unavailable` вместо `git_timeout`, severity **low**] Зона: `services/deploy_identity.py::recent_commits` (кандидат `8c035908`). Таймаут неотличим от прочих git-отказов, поэтому потребитель D6 увидит `git_unavailable` без отдельного признака таймаута; поведение честное (сбой не выдаётся за успех), страдает только точность причины. `git_timeout` уже входит в закрытый набор REASONS contract v1.1 — новой ревизии контракта не требуется, достаточно выбрать его в ветке `TimeoutError`. Действие при следующем касании модуля. Evidence: `review-d4a-8c035908.md` §7/§11, binding §7.4.

## Добавлено 2026-11-14 (SMART: pre-existing хвосты срезов I3 и E — вне приёмки кандидатов)

- [SMART-EXECUTION-RELIABILITY-01 / `BL-I3-MCA16-DEEPSLEEP`, `test_deep_sleep_not_mixed_with_lessons` красный одинаково на базе и на кандидате, severity **low**] Зона: `tests/test_mca16_experience_block_d_round1039.py::test_deep_sleep_not_mixed_with_lessons` против `services/mca_experience_jobs.py`. Причина — устаревший контракт теста: он ждёт `graph_facts` в цепочке происхождения, тогда как docstring `_link_message_provenance` описывает `graph_facts.origin`; воспроизведено на базе `d20a7f73` до всякого вмешательства, кандидат I3 (`d471309a`, код `89a37168`) его не трогает. Влияние: теряется покрытие контракта провенанса, продукты/данные не затронуты, приёмка SXR-I3-01/02 не зависит от этого теста. Тот же корень уже зафиксирован в `binding-i2-c5e63d9c.md` §7 — дубликат не создаётся. Следующее действие при касании `mca_experience_jobs`: привести тест к фактическому контракту провенанса либо восстановить поле. Evidence: `plans/features/smart-execution-reliability-01/evidence/binding-i3-89a37168.md` §6.1.
- [SMART-EXECUTION-RELIABILITY-01 / `BL-E-DEPLOYIDENTITY-GITFILE`, `deploy_identity._resolve_git_dir` не понимает `.git`-**файл** linked worktree, severity **low**] Зона: `services/deploy_identity.py::_resolve_git_dir` (кандидат E `18fa4d59`, база `36dd6b23`). В связанном worktree `.git` — файл-указатель, поэтому `checkout_sha=None`, и revision честно деградирует до `files-<APP_VERSION>` (`commit_bound=false`); production-каталог `/var/www/admin_bot` содержит обычный `.git`-каталог, так что на проде SHA резолвится. Влияние: только точность checkout-идентичности локального worktree, деплой и чтение источника не ломаются, приёмка SXR-E1-01..E4-01 от этого не зависит. Следующее действие при следующем касании модуля: разобрать `.git`-файл (`gitdir: …`). Evidence: `plans/features/smart-execution-reliability-01/evidence/binding-e-18fa4d593591b8438b2e3832fd7aa8e6af478064.md` §9.

## Добавлено 2026-11-14 (SMART: CRLF/trailing whitespace в новых правках — повторяющийся блокер ревью, не дефект поведения)

- [SMART-EXECUTION-RELIABILITY-01 / `BL-CRLF-LF-INCONSISTENCY`, новые правки на Windows получают CRLF, `git diff --check` падает на trailing whitespace, severity **low (process)**] Затронуты: S3 C2/C3 (`fa37e485`, исправлено `5e87ed48`) и S13 factcheck (`bc2ac583`, исправление выполняется). Оба независимых ревью отклонялись только из-за форматирования, при этом поведение было подтверждено тестами и независимыми проверками. В репозитории нет `.gitattributes`, `core.autocrlf=false`, поэтому CRLF попадает в коммиты. Действие: отдельной малой правкой добавить `.gitattributes` (`* text=auto eol=lf`, при необходимости `*.py text eol=lf`) либо pre-commit-нормализацию; в текущую приёмку SMART не входит. Evidence: `plans/features/smart-execution-reliability-01/evidence/review-c2c3-fa37e485.md` (blocker 1), `review-s13-bc2ac583.md` (blocker), коммит `5e87ed48` и последующий фикс S13.
- [SMART-EXECUTION-RELIABILITY-01 / `BL-REVIEW-ESCAPED-NEWLINES`, review-артефакт записан одной строкой с литеральными "`n", severity **low (process)**] **Переоткрыто 2026-11-14:** первый случай (`review-s13-ffe417d0.md`, коммит `1ba2b3f9`) был исправлен, но класс дефекта повторился в `plans/features/smart-execution-reliability-01/evidence/accept-final/binding-s12-final-b204c66c.md` (1861 байт, 2 реальных перевода строки, 16 вхождений литерального "`n"; содержимое вердикта/ledger читаемо, strict-гейт проходит по пути и sha256). Также отмечено, что этот binding был закоммичен по неверному пути `evidence/accept-final/…` вне дерева фичи и перенесён PM байт-в-байт. Действие: при следующем касании переэмитить артефакт с реальными переводами строк (содержание без изменений) и записать evidence только в каноническое дерево `plans/features/.../evidence/`; в шаблоне записи ревью/биндинга проверять «≥2 непустых строк». Evidence: `binding-s12-final-b204c66c.md`, отчёт PM §18.5 `evidence/pm-wave2-2026-11-14.md`.
- [SMART-EXECUTION-RELIABILITY-01 / `BL-S15-REVIEWER-PROBE-MISSING`, review ссылается на несохранённый independent-probe JSON, severity **low (evidence provenance)**] `review-s15-9a89e3da.md` называет durable-артефактом `plans/features/smart-execution-reliability-01/evidence/fc-evidence/raw/reviewer-independent-probe-9a89e3da.json`, но файла нет ни на ветке `smart/fc-s15-evidence` (25 файлов evidence), ни на master; `git log --all -- <path>` не находит ни одного коммита с ним. Независимая проверка Reviewer'а (primary 3000: 2/60 delivered, remainder 58, durable 2; fallback 1000: 1/8, remainder 7; budget-caveat, search_text не утёк) описана в ревью, но не воспроизводима из committed-артефакта. Влияние: приёмка S15 не зависит от этого файла (12 contract-тестов, RED 11/12, 5 мутаций, binding-пробы `raw/audit-*` на месте), поэтому это не блокер; но traceability independent challenge неполная. Действие: Reviewer/Orchestrator коммитит probe JSON (или снимает ссылку из ревью), формат — существующий `raw/*.json`. Evidence: `review-s15-9a89e3da.md` §Independent challenge, `evidence/fc-evidence/`; отчёт PM §15.4 `evidence/pm-wave2-2026-11-14.md`.
- [SMART-EXECUTION-RELIABILITY-01 / `BL-CAP-AUDIT-ENCODING`, review-артефакт содержит cp1251-байты и не является валидным UTF-8, severity **low (process/encoding)**] `plans/features/smart-execution-reliability-01/evidence/cap-audit-b204c66c.md` (4099 байт, sha256 `c5ce732a…324e`): строка заголовка таблицы содержит байты `D1 E5 EC E5 E9 F1 F2 E2 EE` («Семейство») в cp1251, из-за чего `raw.decode('utf-8')` падает на позиции 1670. Остальной текст ASCII и читается; вердикт, ledger и таблица семейств не искажены, strict-гейт проходит (проверяются путь и sha256), приёмка C2-01/C3-01/C3-02 от файла не зависит (per-family bindings и логи на месте). Действие: при следующем касании переэмитить файл в UTF-8 (содержание без изменений) либо нормализовать только заголовок; артефакт Reviewer'а не перезаписывался. Evidence: `cap-audit-b204c66c.md`, отчёт PM §17.5 `evidence/pm-wave2-2026-11-14.md`.


## Добавлено 2026-11-14 (SMART-CORRECTIVE-01 §9, W-14 — вне обязательного объёма corrective)

- [smart-corrective-01 / `W-14-WATCHDOG-HYGIENE`, гигиена watchdog/очереди, severity **low**] Зона: `services/task_supervisor.py::TaskJobStore.prune` (не вызывается в production), `services/mca_watchdog.py::sweep` (WATCHDOG_SWEEP каждые 60 с раздувает `mca_event_aggregates`), `services/mca_vision.py` (глобальный `recover_stale` каждые 5 с). Влияние: рост `task_jobs`, шум агрегатов и лишние чтения; на корректность recovery/инцидентов в рамках W-01..W-12 не влияет. Следующее действие при следующем касании watchdog: отдельная задача на retention/prune и снижение частоты sweep; в SMART-CORRECTIVE-01 не входит. Evidence: `plans/features/smart-corrective-01/investigation/watchdog-code-analysis.md` §6 (W-14), `watchdog-probe-results.json`.


## Добавлено 2026-11-14 (live-canary rerun 2.58.200 — вне обязательного объёма SMART)

- [VMQ / fresh-stream (`experience.review`) / `BL-VMQ-FRESH-STREAM-BACKLOG`, отставание semantic-очереди одного чата, severity **medium (данные не теряются, но чат не продвигается)**] Зона: durable per-chat курсоры `semantic_cursor:<chat_id>` в payload `task_jobs(kind='experience.review')` и стадия semantic-LLM. Факт (read-only production-наблюдение в live-canary rerun 2.58.200, `smart_live_canary.py`, прогон 2026-11-14T08:37Z): `cursor chat-1 = 16 095`, `max_id = 2 407 219`, `rows_after_cursor = 2 057 802`, `oldest_after_cursor = 2022-12-07`, `age_seconds = 124 225 346`; backlog/pending 12 858 строк на 1 чат; в каждом job `semantic_llm_unavailable = 1`. Тот же паттерн был в прогоне 07:34Z (2 057 759 строк, age 124 220 858 c), поэтому это **pre-existing** состояние, не регрессия 2.58.200: строки не теряются, курсор монотонен, но один чат практически не продвигается по semantic-очереди из-за недоступности LLM-стадии. Влияние: semantic-индекс/опыт по этому чату копится без обработки; остальные чаты дренированы. Следующее действие (отдельно, не в этом релизе): разобрать причину `semantic_llm_unavailable=1` на job-уровне (провайдер/таймаут/лимит), оценить реальную пропускную способность дренажа на backlog 2M строк и при необходимости выделить отдельный проход/приоритет для отстающего чата. Evidence: `plans/features/smart-execution-reliability-01/evidence/postdeploy/live/raw/smart_live_canary-20261114T083723Z.json` (sha256 `05d6fbb9…`, блок `i2_stream`), отчёт `.../live/canary-rerun-20261114T083723Z.md` §7.

## Добавлено 2026-11-15 (REVIEW RECOVERY PASS — неблокирующие находки)

- [VMQ-ONTO-01 / `BL-RECOVERY-PIN-GUARD`, 4 предсуществующих guard-падения, severity **low (устаревший тест)**] `test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools` и `test_unified_image_request_round1026.py::TestToolDescriptionU21::test_canon_unchanged` ждут 17 инструментов, фактически 18 (`prompt_readback` уже есть в `c97c06e4`); `test_forbidden_paths_out_of_diff` сравнивает с baseline `pre-round1026-a1`. Независимо подтверждено: `tool_schemas.py` и `web/` не менялись в поезде `c97c06e4..2b419aa2`; это не регрессия VMQ. Действие: перепинить канон/allowlist при следующем касании, не в текущем Slice D.
- [VMQ-ONTO-01 / `BL-RECOVERY-PROJECTION-STUB`, устаревший тест-стаб после VMQ-дельты, severity **low**] `test_budget_global_toggle_round1024.py::TestMasterPriority` (3 теста) падает с `TypeError: unexpected keyword argument 'projection'`: `_StubDirectChat._Svc._render_thread()` не синхронизирован с новой сигнатурой `_render_thread(projection=)` (VMQ/onto, 2.58.204). Продуктовый budget_gate не затронут. Действие: обновить стаб в отдельной мелкой правке тестов.
- [VMQ-ONTO-01 / `BL-RECOVERY-WRITEPOINT-PIN`, дрейф аудит-пина single-writer, severity **low**] `test_mca01_tx_task_supervisor_round1027.py::test_write_points_go_through_single_writer` ждёт старые числа (`summary_memory.py` 15≠13, `database.py` 230≠207, `memory_maintenance.py` 3≠1), появились новые write-точки (`meme_initiative.py`, `prompt_release_policy.py`); механизм single-writer цел. Действие: перепинить allowlist при следующем касании.
- [VMQ-ONTO-01 / `BL-SLICE-C-EVIDENCE-TREE`, evidence Slice C вне frozen release tree, severity **low (bookkeeping)**] Код Slice C в `2b419aa2` байт-идентичен `16931216`/`8bc2bcf7` (`git diff -- services/ tests/` пуст), но evidence-трио, corpus-run, measurement и root-cause привязаны к `8bc2bcf7` и отсутствуют в дереве `2b419aa2`. Продуктового дефекта нет; evidence хранится на плановой линии. Действие: при следующем релизе включить evidence в release-дерево или явно ссылаться на плановую линию.
- [VMQ-ONTO-01 / `BL-LIVE-VECTOR-LEG`, живая векторная нога не доказана, severity **medium (evidence gap)**] В корпусных прогонах KNN отвечал `EMBED_API_FAILED provider_unavailable`; `compat_not_proven` оказался cfg-разрывом harness, registry совместим. Живая семантика участия не подтверждена; это не доказанный дефект кода. Действие: read-only live-admission проверка после появления ключа/провайдера.


## Дополнено 2026-11-18 (VOICE-TRANSCRIPTION-RECOVERY-01, delta review 2.58.216)

- [VOICE-TRANSCRIPTION-RECOVERY-01 / `BL-VOICE-R1-01-RUNBOOK-DBENV`, evidence-only, severity **low**] `postdeploy-runbook-2.58.216.md` §5 экспортирует `DB_PATH`, а `replay_runner.py:32` читает `REPLAY_DB_PATH`; default совпадает с нужным путём, поэтому результат тот же, но инструкция называет не ту переменную. Действие: поправить runbook/replay_runner при следующем касании voice-evidence. Evidence: `plans/features/voice-transcription-recovery-01/evidence/release-2.58.216/delta-review-r1.md` F-R1-01.
- [VOICE-TRANSCRIPTION-RECOVERY-01 / `BL-VOICE-R1-02-FILEID-LOG`, privacy hardening, severity **low/medium (лог)**] Vision-путь `download_api_file_bytes` (`services/media_download.py:555-557,666-667`, pre-existing) логирует полный `file_id`; новый R17-тест покрывает только `to_path`. Действие: распространить безопасный tail/redaction на bytes-вариант и покрыть тестом. Evidence: `.../delta-review-r1.md` F-R1-02.
- [VOICE-TRANSCRIPTION-RECOVERY-01 / `BL-VOICE-R1-03-BACKLOG-ENTRY`, process, severity **low**] F1–F5 голосового ревью были дословно в `release-2.58.216/limitations.md`, но отсутствовали в каноническом backlog; настоящая секция закрывает этот процедурный пробел. Evidence: `.../limitations.md`, `.../delta-review-r1.md` F-R1-03.
- [VOICE-TRANSCRIPTION-RECOVERY-01 / `BL-VOICE-R1-04-FORCE-REPEAT-SILENT`, edge, severity **low**] force-repeat при отсутствующей строке source-ref остаётся `handled` и молчит (воспроизведено: RESULT=handled, SENT=0, ROW=None); поведение эквивалентно базовому, кандидатом не ухудшено. Действие: при следующем касании replay — явный диагностический статус вместо тихого handled. Evidence: `.../delta-review-r1.md` F-R1-04.
- [VOICE-TRANSCRIPTION-RECOVERY-01 / `BL-VOICE-R1-05-META-HEAD`, bookkeeping, severity **low**] В meta реестра зафиксирован content tip `faa2125c7`, а tip ветки — `5046090c7` (docs/evidence-коммиты). Действие: в release-документации всегда указывать оба SHA (content и checkout). Evidence: `.../delta-review-r1.md` F-R1-05.
- [VOICE-TRANSCRIPTION-RECOVERY-01 / `BL-VOICE-R1-06-CLOUD-GETFILE`, performance, severity **low**] Облачный путь теперь делает `get_file` перед скачиванием — осознанно (+1 вызов API на файл). Действие: при росте объёма медиа рассмотреть повторное использование `file_path` без лишнего getFile. Evidence: `.../delta-review-r1.md` F-R1-06.
- [VOICE-TRANSCRIPTION-RECOVERY-01 / `BL-VOICE-F1..F5`, review findings, severity **low (backlog/evidence)**] F1 локальный 0-byte файл считается успехом (затем `stt_failed`); F2 пустой cloud fallback имеет верный класс в `to_path`, но диагностика без `outcome=failed`, bytes-вариант относит к `get_file/local_read_failed`; F3 command path использует общую фразу «нет голоса» при ошибке скачивания; F4 fact-counts replay не машинно-атрибутированы в JSON; F5 summary должен явно говорить «local file → cloud fallback». Действие: учесть при следующем voice-инкременте, не переоткрывая принятый scope. Evidence: `plans/workflow_state.md` (Voice approved; 2.58.216 assembly started), `.../limitations.md`.


## Дополнено 2026-11-19 (QRNG 2.58.217 delta review)

- [VMQ-ONTO-01 / QRNG / `BL-QRNG-ACTIVATION-RESERVE`, self-check активации резервирует без provider scope, severity **low/medium (provenance)**] `services/mca_random_source.py::_confirm_activation` вызывает `reserve_chunk(1, config_fingerprint=...)` без `provider_ids`/`batch_id`, поэтому при наличии более старой LfDR/NULL-партии self-check может израсходовать её, а `state.activation_batch_id` укажет на только что полученную ANU-партию; ложного quantum/PRNG нет, партия валидна, но атрибуция draw в журнале/резерве может не совпасть. Действие: ограничить резерв `provider_ids=ANU_PROVIDER_IDS` или `batch_id` + смешанный тест. Evidence: `plans/features/vmq-onto-01/evidence/qrng-recovery/release-2.58.217/delta-review-r1.md` F-01. Не блокирует 2.58.217 по вердикту Reviewer; исправить отдельным узким инкрементом, не возвращая принятый scope.
- [QRNG / `BL-QRNG-WEBAPP-PREEXISTING`, 34 webapp + 4 JS pre-existing падения, severity **low (test-debt)**] Наборы node id идентичны базе `5046090c7`; «1455/33» — устаревшая запись старого evidence. Действие: обновить устаревшие литералы отдельным test-only изменением. Evidence: delta-review-r1.md F-02.
- [QRNG / `BL-QRNG-DUP-PREFIX`, дубли префиксов в шапке модуля («Готовность: Готовность не проверяется», «Измерение: Измерение не подтверждено»), severity **low (UI copy)**] Есть и в базе; исправить при следующем касании `web/app.js`/`index.html`. Evidence: delta-review-r1.md F-03.
- [QRNG / `BL-QRNG-LFDR-CONNECT-BUTTON`, кнопка «Проверить подключение» у LfDR disabled с честной причиной, severity **low (product)**] Owner §5.7 просил кнопку; текущее состояние честное, не блокирует. Действие: вернуться в P5/UI-инкременте. Evidence: delta-review-r1.md F-04.

## Дополнения 2026-11-19 (VMQ-ONTO-01 close-out review r1: citation corrections)

- [VMQ-ONTO-01 / `BL-VMQ-CLOSEOUT-R1-CORRECTIONS`, точность acceptance-документов close-out, severity **low (non-blocking)**] Независимое ревью close-out (`review-closeout-r1.md`, sha256 `2575abbd…`, коммит `3c0bc5ce`, Reviewer `ses_e0db86278ffeik6fzJLPKsFJKA`) приняло MEM-05/MEM-08 как acceptance evidence и записало 13 non-blocking коррекций. В backlog вынесены главные: **F1** — формулировка «дословная выдача только при story-интенции» неточна: `lore_story_delivery_allowed` fail-open при неопределённой интенции и kill-switch OFF; **F2** — ярлык `lore_compiler_material` в E1/R4 не существует в коде (`git grep` = 0), это annotation label артефакта ревью, и документ должен это сказать; **F7** — список таблиц («Хранилища») приписан `vector-inventory.json`, где его нет: набор таблиц подтверждается кодом/миграциями, счётчики — A2; **F10** — «один embed+KNN на ход» завышено: базовая (`_RAG_FACT_CHANNELS`) и периодная (`_RAG_PERIOD_CHANNELS`) ноги — разные вызовы, reuse `15539-15545` экономит только пересборку после плана; **F13** — годовая квота `limit//5` относится к historical/subject-profile (`database.py:12951`, `:12770`), не к operative (`:12718-12730`, один `LIMIT ?`). Остальные F3/F4/F5/F6/F8/F9/F11/F12 — citation/полнота, покрыты тем же артефактом. **Disposition:** documentation accuracy; no product/acceptance change — MEM-05/MEM-08 остаются VERIFIED (approval дан для acceptance evidence, не для текстовой непогрешимости документов), MEM-06/TIME-05 не переоткрываются. Evidence: `plans/features/vmq-onto-01/evidence/acceptance-closeout-2026-11-19/review-closeout-r1.md` (sha256 `2575abbd3cf77f7694c04248cb8eea09c774a800d3adc49fd933ca136ce1700b`), binding `requirements-map.json#binding_2026_11_19_closeout_review`.

## Дополнения 2026-11-19 (VMQ-TIME-09 delta review 2.58.219: runbook section 3 SQL/headings)

- [VMQ-ONTO-01 / VMQ-TIME-09 / `BL-TIME09-RUNBOOK-SQL`, дефект runbook §3 для postdeploy live-check, severity **low/medium (procedural; при буквальном следовании live-check падает)**] `postdeploy-runbook-2.58.219.md` @ `0fce97a14` §3: (1) SQL `WHERE event = 'mca07_retrieval'` даёт `SQLite OperationalError: no such column: event`; фактическая колонка — `event_name` (`services/database.py:243-249`, `mca_events.query_events`); (2) §3 ищет заголовки «Покрытие годов»/«Покрытие годов по ходам», фактический — «Покрытие памяти по годам»; (3) §3.4 упоминает «хост» в `retrieval[]`, которого в схеме нет. Repro/verdict — delta review `plans/features/vmq-onto-01/evidence/time09/release-2.58.219/delta-review-r1.md` (sha256 `aba4911b62ca69653d6c58d9c55191341282be609f3475e2b346e8796201c0c4`), finding P1; **deploy не блокирует**: approved wait уже содержит corrected `next_check` с `event_name` и фактическими заголовками. Disposition: docs-only fix runbook перед live-check; no product change, no acceptance change. Binding: `requirements-map.json#binding_2026_11_19_time09_delta_wait`.

## Дополнения 2026-11-19 (VMQ-MEM-06 G2: thematic community=0)

- [VMQ-ONTO-01 / VMQ-MEM-06 / `BL-MEM06-THEMATIC-COMMUNITY`, thematic-канал вернул community=0 при активной community-базе, severity **low/medium (evidence gap)**] Run-2 G2 на deployed 0fce97a14: `{"mode":"thematic","status":"ok","candidates":8,"channels_used":["lexical","vector"],"community":0,"community_channel_used":false,"community_expected":true}`; при этом gate `memory_communities=true`, `community_builds=1130`, `community_active=1`, `mca_community_members=7 885 020`, а fixture harness'а показывает `channels_used=["lexical","vector","community"]`, т.е. канал технически достижим. Thematic-компонент MEM-06 — существующий thematic mode; dedicated multi-year линия — `VMQ-MEM-03` (REAL_GAP), поэтому **MEM-06 не переоткрывается**, а утверждение «community contract exercised» не цитируется как coverage. Follow-up: проверить, матчатся ли активные build-communities для A1-топика (label/keyword/proven_community_ids) и является ли 0 данными или канальным пробелом. Смежная формулировочная граница (F2): chat scope доказан source-ref + sampled 5/5, но 7 imported period rows имеют `chat_id=NULL` — «all rows» не заявлять. Evidence: `plans/features/vmq-onto-01/evidence/acceptance-closeout-2026-11-19/review-mem06-g2.md` (sha256 `9e68429d1f89395b2eb27d1583b9fbcdfdfee9418ed10c5943e06f92936fb434`), run-2 `evidence/vmq-mem/harness-deployed-0fce97a14/run-2/` (JSON `6531b77a…`, summary `dd7d16f5…`, hashes `b7d1d8f9…`); binding `requirements-map.json#binding_2026_11_19_mem06`.

## Дополнения 2026-11-20 (VMQ-TIME-03 RELEASE_WITH_BACKLOG residuals)

- [VMQ-ONTO-01 / VMQ-TIME-03 / `BL-TIME03-S2S3-ANCHORS`, exact imported anchors S2/S3, severity **low/medium (evidence gap)**] S2 anchor `row:1653613` (2022), S3 anchors `row:1653613`/`row:53` (2026): imported/unindexed (`tg_message_id=NULL`, no `mca_source_refs`, not in product episode pool). Probe `1acc82270` correctly records `not_executed/reference_unreachable`; они не считаются pass и не заменяются на 0. Поздняя допустимая работа — harness-only подбор reachable source-backed anchors; не менять product threshold/pool. Decision: `plans/features/vmq-onto-01/evidence/mem07/time03-final-release-decision.md` (sha256 `981bfa38f9e684cedb654ec8f808e1b334dd5085390f4575133b00515f122a0a`).
- [VMQ-ONTO-01 / VMQ-TIME-03 / `BL-TIME03-S1-COVERAGE`, S1 2022/2023/2024 coverage/relevance, severity **low (evidence gap)**] S1 в probe: recall 0/3, episode 0/1, годы 2025/2026; трёхлетнее покрытие 2022/2023/2024 и relevance не доказаны. Nonblocking backlog; не переоткрывает принятый scope.
- [VMQ-ONTO-01 / VMQ-TIME-03 / `BL-TIME03-S4-CURRENT`, S4 deeper current facts/2026 episode, severity **low (evidence gap)**] S4 critical sub-checks pass: fact 1/1 (`fact:18330`), temporal 1/1, stale_unlabeled=0, archived_as_current=false; episode coverage fail (2024/2025 vs expected 2026). Backlog: глубже current facts/2026 episode.
- [VMQ-ONTO-01 / VMQ-TIME-03 / `BL-TIME03-S5-2024-FACTS`, S5 2024 fact anchors/relevance, severity **low (evidence gap)**] S5 episode 2024 complete (1.0); recall 0/2, relevance 0.2; нужны fact anchors/relevance 2024. Nonblocking.
- [VMQ-ONTO-01 / VMQ-TIME-03 / `BL-TIME03-S6-2022-ANCHOR`, S6 second 2022 anchor/fact 1/2/relevance, severity **low (evidence gap)**] S6 episode 2022 complete (1.0), recall 0.5 (1/2), relevance 0.0; нужен второй 2022 message anchor/fact и relevance. Nonblocking.
- [VMQ-ONTO-01 / VMQ-TIME-03 / `BL-TIME03-VECTOR-SEMANTICS`, vector semantic leg unproven, severity **medium (environment/evidence gap)**] Векторная семантическая нога остаётся `compat_not_proven`/unproven в probe и A2; не заявлять semantic-retrieval coverage. Backlog, не менять thresholds ради имитации.
- [VMQ-ONTO-01 / VMQ-TIME-03 / `BL-TIME03-FULLSUITE-SAMPLING`, full-suite 228/32 sampling, severity **low (coverage gap)**] Полный suite и sampling 228/32 не сняты в этом probe; residual coverage/ops, не блокирует release-with-backlog. Будущий прогон — в обычном test workflow.
- [VMQ-ONTO-01 / VMQ-TIME-03 / `BL-TIME03-R2-R7-R10`, R2/R7/R10 residuals, severity **low (review/evidence gap)**] R2/R7/R10 остаются residual из финального решения; не заявлять их pass. Backlog для следующего касания, без product changes в этом релизе.

## Дополнения 2026-11-20 (SELF-DIAG-01 CL-02 close-out review: nonblocking errata)

- [SELF-DIAG-01 / `BL-SD1-CL02-ERRATA`, точность принятого §9-отчёта, severity **low (non-blocking)**] Независимый Reviewer принял CL-02 (`review-closeout-cl02.md`, sha256 `63a89e96…`, коммит `fd1d1b95`) с шестью nonblocking errata: (1) §2 row 4 вторичная ссылка указывает на `binding-core-76fcb829-semantic-utf8.md` §4 вместо §2; (2) §4 «Production-действия (read-only...)» смешивает deploy-mutation и read-only проверки; (3) §5 «31 corner-case §15» повторяет формулировку карты, но в таблице §15 источника 29 строк кейсов — pre-existing расхождение карты/источника, не доказательство CL-02; (4) §7-индекс не содержит `binding-core-*` (или должен называться «основные артефакты»); (5) §4 route C steps опускает завершающий `null`; (6) §4 «Writer/send» исполняются с `FakeBot`/`AsyncMock`/`_FlowLLM` fixture. Отчёт уже Approved; не править без повторного ревью, применить при следующем docs-touch. Статусы/scope не затронуты.

## Дополнения 2026-11-20 (MOD-ACL W2b evidence review: nonblocking precision)

- [MOD-ACL-UX-01 / `BL-MAC-W2BEV-PRECISION`, evidence precision, severity **low (non-blocking)**] Reviewer Approved W2b evidence (TAB-02/03/04/05/07, S15-14) с пятью nonblocking замечаниями: (1) TAB-07 формулировка «все модульные вкладки прогона» шире фактического скана `limits_summary`; (2) статический `INDEX_HTML.indexOf(...)` guard глобален и не привязан к generic-шаблону; (3) TAB-02 assert `len >= 1`, а в отчёте 8 secret-полей; (4) `commands.e2e.evidence_flows: 17` при 18 flow-ключах; (5) команда в MD не указывает `MOD_ACL_M4A_SHOTS`. Исправить при следующем evidence-касании; product-дефектов нет, статусы не затронуты.

## Дополнения 2026-11-20 (MOD-ACL W2c review r2: pre-existing/tooling residuals)

- [MOD-ACL-UX-01 / `BL-MAC-W2C-RESIDUALS`, W2c deployed residuals, severity **low (non-blocking)**] B-1: topbar/breadcrumb «Статус / <страница>» на module-route вместо design §3.3/§10 «Модули / <раздел>»; воспроизведено на 1024/1200 и в base. B-2: каталог 1152–1199 px показывает 3 колонки вместо design §4.1 (2); R2 не менял, parity-диф 0.318 % только чипы. B-3: `ui_mod_acl_m4_catalog_serve.py` отдаёт пустой `/api/oversight/runs` для summary (Browser Use 0 vs Playwright 5) — tooling, не продукт. O-1: обрезка «Проверено: …» на 4-колоночном каталоге 1440/1680, title сохраняет значение. O-2: прозрачный padding чипа на 390 перекрывает ~6 px неинтерактивной строки. N-1: `assembly.md` называет card fix «app.css +6/-1», фактически +5/-1 + `index.html` +1/-1; байты/поведение верны. EVID-1: закоммиченные `card-height-*.png` сняты сверху страницы, не на медиа-ряду; основной замер — `card-height.json`. TEST-1: node-ассерт проверяет CSS-clamp, но не `:title`; харнесс читает `textContent`. EVID-2: точный состав исторического affected-Python 304/6 не опубликован; 15-файловый набор 346/6 base-identical. UX-1: на touch полный длинный заголовок доступен через открытие карточки/workspace; design §4.1 допускает. Процедурное: webapp-suite в candidate-worktree перегенерирует tracked `plans/features/evol/audit/evidence/*`; не включать в сборку 2.58.222. W2c deployed 2.58.222, residuals non-blocking.

## Добавлено 2026-11-20 (VMQ cognitive-memory research: follow-up candidates)

- [VMQ-ONTO-01 / `BL-MEM-RESEARCH-MI1`, episode-aware recall, severity **medium (proposed, not authorized)**] Research `plans/features/vmq-onto-01/evidence/mem07/cognitive-memory-research.md`: прямой путь рендерит ad-hoc message spans; существующий episode-канал — лексический обход topic/story по 200 последним `updated_at`, без participant/period/semantic входа; при >200 историй старая недостижима. MI-1: bounded-проход message anchor → существующие `message_keys_json`/`mca_story_episode_links` → карточка эпизода (участники, event_start..end, claims с refs) в payload; добавить participant/period входы. Без DDL/новых эмбеддингов/LLM. Требует отдельного решения очереди; не автоматическое расширение TIME-03.
- [VMQ-ONTO-01 / `BL-MEM-RESEARCH-MI2`, bounded 1-hop associative expansion, severity **low/medium (proposed)**] Использовать существующие `edges`/`mca_associations`/`reply_graph` с капом, затуханием, `association_basis`; co-occurrence только `weak`; базовый top-k не вытеснять. Без второго хранилища/поиска.
- [VMQ-ONTO-01 / `BL-MEM-RESEARCH-MI3`, change-history rendering, severity **low (conditional)**] `supersedes`-цепочка глубины ≤3 — только после измерения покрытия колонки; при неполном покрытии не внедрять (иначе неполная история будет выдана за полную).

## Добавлено 2026-11-20 (M4C Architect contract: ACL/security/UI findings)

- [MOD-ACL-UX-01 / `BL-M4C-ACL-ESCALATION`, latent privilege escalation + lockout, severity **high/security (not exploitable with current production roles)**] `POST /api/roles` и `POST /api/admins` закрыты `requires_permission("access")`; кастомная роль с `section.access` может создать wildcard-роль и назначить её себе. `guard_last_wildcard` считает роли, а не назначенных админов; `upsert_admin` без guard → возможен lockout. Сейчас в production нет custom-роли с `access` (admin wildcard, local_admin limits/flags/reactions/content/chat_lore, moderator limits, user none), поэтому путь латентный, не активная эксплуатация. Исправление до M4C C3/релиза: мутации только global admin или потолок прав; guard по назначенным админам; negative tests. Evidence: `plans/features/mod-acl-ux-01/evidence/m4c/arch-decision-2026-11-20.md` §0, §1.2. **Закрыт 2.58.233 (ACL-hardening S1/S2/S3):** 5 ACL-write-маршрутов переведены на `requires_global_admin()` (S1), добавлены I1/I2 lockout-guards и per-app `_acl_mutation_lock` (S2), preview/read-only admins (S3); negative-матрица, независимые counterexamples и production preflight 0 custom-ролей с `access`/wildcard. Evidence: `evidence/m4c/hardening/review-r1.md`, `evidence/m4c/hardening/release-2.58.233/binding-2026-11-22.md` §2, deploy 2.58.233 §7. Текст от 2026-11-20 сохранён как история; строка не переоткрывается.
- [MOD-ACL-UX-01 / `BL-M4C-UI-MOBILE`, 390 role action clipping, severity **medium (UI)**] Playwright на deployed 2.58.222: `#/access/roles` — модалка 672×720 на 1440, nested scroll 581/1141; на 390 действия роли/кнопки клиппятся. Входит в C1; не блокирует W3/M4B.
- [MOD-ACL-UX-01 / `BL-M4C-AUDIT-PROMPT`, ACL audit must not expose prompt texts, severity **medium (privacy)**] `chat_lore_history.field='chat_params'` old/new может содержать prompt-тексты; для ACL-audit нельзя отдавать raw values. C3: отдельный compact JSON/allowlist, та же транзакция, без второго store. Evidence: arch-decision §1.2. **Закрыт 2.58.234 (M4C C3):** audit пишет только allowlist `entity/op/role_name/telegram_id/key/before/after` (диффы прав, без значений/prompt/last4/raw keys); `chat_params` root в ACL-audit не отдаётся; no-secret тест и allowlist-parse. Evidence: `evidence/m4c/c3/review-r1.md` §0.1, `evidence/m4c/c3/release-2.58.234/binding-2026-11-22.md` §2. Строка не переоткрывается.
- [MOD-ACL-UX-01 / `BL-M4C-PREVIEW-FAILOPEN`, preview must be fail-closed, severity **medium (security/correctness)**] существующий `access_for`/`db_override_map` fail-open; preview на нём дал бы ложный 403/allow. C2: strict-режим, при PG down — 503, не «нет гранта/дефолт». Evidence: arch-decision §0/§1.2.

## Добавлено 2026-11-21 (M4B B2 review: non-blocking follow-ups)

- [MOD-ACL-UX-01 / `BL-M4B-B2-IMAGE-NOTE`, duplicate image-call note + double separator, severity **low (UI polish, candidate-caused)**] B2 last call image-only: `web/index.html:16360-16368` + `web/app.js:9298-9306` show the same «Это вызов изображения…» phrase twice and `… 1.20 с · · стоимость`. Expected one phrase/one separator. Fix in B3 or a small follow-up; does not block B2 release.
- [MOD-ACL-UX-01 / `BL-M4B-B2-D3-EXPLAIN`, explain always says «0 активных намерений», severity **low (copy)**] `memory_overview.py` explain text is emitted even when active intentions=3; make it conditional («если 0, …») or show only at zero. No false number, semantics only.
- [MOD-ACL-UX-01 / `BL-M4B-B2-LASTCALL-INITIAL`, initial last-call false «пустой ответ», severity **low (UX)**] Before the first response `execPreview` state=empty with reason «сервер вернул пустой ответ»; expected «проверка не выполнялась/идёт».
- [MOD-ACL-UX-01 / `BL-M4B-B2-CORR-ONLY-TOOL`, `ok` with empty rows when only tool steps exist, severity **low/edge**] correlation filter can leave `primary` empty while state=ok; show compact unknown/explanation.
- [MOD-ACL-UX-01 / `BL-M4B-B2-FUNNELS-CACHE`, `_funnels_cached` ignores chat_id, severity **medium (pre-existing, scope leak only for global-admin counters)**] `web/api/memory_overview.py:92-102` TTL 60s cache: `?chat_id=B` within 60s can receive A window counts. Pre-existing; B2 scope labels make it visible. Fix cache key before relying on chat-scoped counters; no raw messages/security breach.
- [MOD-ACL-UX-01 / `BL-M4B-B2-W15-COUNT`, W15 evidence count 72 vs 71, severity **trivial (evidence)**] All 71/72 are pre-existing prompt-editor/adaptive, 0 status/observer; NB-2 fixes the summary count.

## Добавлено 2026-11-21 (P0 C2 review: non-blocking follow-ups)

Evidence: `plans/features/p0-history-coverage-temporal-egress/evidence/egress/review-c2-r1.md` (sha256 `dd6ae03ee42e840c9de7e7849cfe6381f50d955ea9b7e2fc8c352caed14e6ac5`), candidate `927896521`; C2 approved, findings below do not block release.

- [P0-HC / `BL-P0C2-TRACE-MULTI-ID`, HTML multi-chunk trace keeps only first id, severity **low (observability)**] `direct_chat_service._send_direct_answer` trace records `chunks=1`/first `message_id` for a long HTML reply; `sent_ids` for later chunks are not in the trace. Delivery itself is correct; extend trace only if per-chunk audit is needed.
- [P0-HC / `BL-P0C2-HUMOR-CHANNEL`, humor feedback channel stays `plain` for HTML, severity **trivial (cosmetic/analytics)**] HTML delivery still reports channel `plain` to humor feedback; documented by Builder, no user-visible effect.
- [P0-HC / `BL-P0C2-GUARD-OFF-HTML`, kill-switch OFF is heterogeneous for the new HTML channel, severity **low (control semantics)**] C1 `send_structured` sanitizes unconditionally even when the markup guard is OFF, while the plain path is unchanged; align OFF semantics if the switch must fully disable markup processing.
- [P0-HC / `BL-P0C2-STYLE-ORACLE-SPAN`, `test_soul1_style_payload` no longer checks code-span form, severity **low (test-debt)**] The test still checks `report.txt` content but not the code-span rendering shape; restore only with a deliberate oracle update.
- [P0-HC / `BL-P0C2-EVIDENCE-NOOP-MUTANTS`, M4/M6 recorded as no-op in `c2-mutations-verify.txt`, severity **trivial (evidence accuracy)**] Properties were verified independently by the Reviewer; regenerate the mutation log with real old/new text if this evidence is reused. Also `c2-implementation.md` mislabels the old rlr assert as «accept either channel».
- [P0-HC / `BL-P0C2-LEDGER-TAUTOLOGY`, ledger assert in `test_returned_first_id...` is tautological, severity **trivial (test quality)**] First-id behavior is covered by neighboring assertions; tighten or drop the ledger assert on the next touch.
- [P0-HC / `BL-P0C2-INIT-BOLD`, `__init__` renders as `<b>init</b>` in ordinary Direct, severity **low (rendering polish)**] C1 `decide_markup` treats the word `__init__` as bold markup (NB-C1-2). Word-boundary guard is the fix; visible only in ordinary Direct replies.
- [P0-HC / `BL-P0C2-PARTIAL-TRACE-CHANNEL`, partial fallback trace keeps HTML channel/digest, severity **low (observability)**] When an HTML chunk fails and the fallback sends that chunk as plain, the trace still records channel/digest HTML for the reply; record the fallback chunk channel if trace fidelity matters.

## Догоняющий бэклог 2026-11-21 (P0-HC, release 2.58.226: non-blocking)

Привязка: `plans/features/p0-history-coverage-temporal-egress/evidence/release-2.58.226/binding-2026-11-21.md`; deployed `1cc019ad5` (2.58.226). Пункты ниже non-blocking: не создают gate, не требуют повторного ревью и не блокируют следующие задачи. Восемь NB-C2 уже заведены выше в разделе «P0 C2 review» (`BL-P0C2-*`) — дубликатов не добавляю.

- [P0-HC / `BL-REL226-N1`, reply edge duplicated in the speech line, severity **trivial (prompt redundancy)**] В speech-ветке `_context_row_line` reply печатается дважды: `| ответ на M1]` и `↳ Reply M1`. Утечки id и противоречия нет; решение «оставить/убрать дубль» — при следующем касании prompt-рендера. Evidence: `delta-review-r1.md` §7.
- [P0-HC / `BL-REL226-N2`, APP_VERSION line ends LF in settings.py, severity **trivial (formatting)**] Одна строка `APP_VERSION` завершена LF вместо CRLF (3645/3646 CRLF), BOM сохранён, `py_compile` и тесты зелёные; отклонение честно записано в `assembly.md` §3. Косметика, не блокер.
- [P0-HC / `BL-REL226-N4`, manifest previous_* not locally verifiable, severity **low (evidence boundary)**] `previous_sha/previous_version` читаются из production `.deploy/release.json` и не проверяемы без прод-доступа; на хосте шаг 6 пересчитывает их из фактического манифеста. Ограничение доказательства, не дефект; трогать только при изменении manifest tooling.
- [P0-HC / `BL-REL226-N5`, runbook says "identical bytes" for round-5 acceptance, severity **trivial (doc precision)**] Round-5 выполнялся на reviewed candidate `4bb7e593c` (+ `e26ebc163`), а deployed content tip `5dd588201` содержит ещё reviewed REL226-F1 fix. Все acceptance-пути `_history_lines` байт-идентичны, изменённая speech-ветка покрыта regression-тестами и payload-пробой; формулировку «(identical bytes)» заменить на provenance-точную при следующем docs-touch. Evidence: `delta-review-r2.md` §7.
- [P0-HC / `BL-ACC-R2-N1`, fixture flag not propagated to paired summary, severity **low (evidence transparency)**] `TIME-FORWARD-OLD-QUOTE` помечен `fixture=true` в candidate raw JSON, но `compose_pair`/paired markdown не переносят `fixture`/`fixture_reason`, поэтому composed pass выглядит archive-backed. Копировать оба поля в composed row при следующем обновлении harness.
- [P0-HC / `BL-ACC-R2-N2`, TG-LITERAL lacks exact delivered-text assertion, severity **low (test quality)**] `TG-LITERAL` проверяет отсутствие `\*`, `**`, HTML и `parse_mode=None`, но не точный доставленный текст; регрессия «потеря содержания вместе с escape» прошла бы. Добавить `joined == "2 * 2 = 4; *не жирный*; snake_case"` на acceptance-уровне.
- [P0-HC / `BL-ACC-R2-N3`, TIME-*-AGO rows are pure parser only, severity **low (coverage shape)**] `TIME-HOUR-AGO`/`TIME-MINUTE-AGO` проверяют только parser/resolver; Direct/tool-интеграция доказана product-тестами и независимым router-probe. При следующем касании harness вызвать `is_history_period_request`/`_capture_turn_history_sample` внутри acceptance-row.
- [P0-HC / `BL-ACC-R2-N4`, plain-path CRLF/backslash normalization, severity **trivial (documented)**] На plain-пути `render_plain` нормализует CRLF/CR в LF и интерпретирует Markdown-escape для пунктуации (`\\` → `\`, `\(`/`\#`/`\_`); визуально инертно, `\*` удаляется по контракту, одиночные backslash (Windows paths) не тронуты. Документировать, если когда-либо потребуется byte-exactness.
- [P0-HC / `BL-ACC-R1-N1` (carried), CH-STORAGE-WRITER asserts presence only, severity **low (test quality)**] `CH-STORAGE-WRITER` проверяет наличие `UTC`, `ответ на`, `ред.`, `Переслано`, но не точные значения; усилить при следующем касании acceptance-oracle.
- [P0-HC / `BL-ACC-R1-N2` (carried), HIST-10H/24H inject harness-computed window, severity **low (test quality)**] Строки `HIST-10H`/`24H` подставляют вычисленное harness окно вместо проверки, что фраза резолвится в него; добавить phrase-resolution assertion при следующем обновлении.
- [P0-HC / `BL-ACC-402-FREE-SPEECH`, external 402 blocks real Writer text, severity **external (not a product defect)**] `HC-ACC-FREE-SPEECH` и `HC-ACC-NO-OBJECTIVITY` остаются `not_executed`: внешний провайдер возвращает `LLM HTTP 402 insufficient_balance`; статический meta-scan (2 451 добавленная строка, 0 запрещённых попаданий) не является доказательством живого Writer-текста. Не дефект, не повод для rollback и не повод выключать/перенаправлять модель. После восстановления баланса — один ограниченный real-text ACCEPT-прогон силами агента (не owner QA), затем точечная привязка двух строк. Evidence: `accept-round5.md` §7, `deploy-2.58.226.md` §7/§12.


## Добавлено 2026-11-21 (LVS 2.58.227 binding: non-blocking)

Провенанс: `plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/binding-2026-11-21.md`; deployed `c8cf54c1ad92e8039928c531efe70efe141704bd` (2.58.227). Все пункты non-blocking: не являются release-гейтом и не обязывают к немедленному исправлению.

- [LVS / `BL-LVS-L1-R1-N01`, OFF kill-switch parity for partial cards, severity **low (rollback semantics)**] При `SUMMARY_CAPACITY_LIVE_PRECEDENCE_ENABLED=false` + `models.chat_context_window_override=64000` + NanoGPT partial-карточка база `1cc019ad5` давала `developer_override` 64000, кандидат даёт `estimated_unknown` 1M (partial стал catalog-hit уровня 3, legacy override — уровень 6). Default-ON не затронут, документированный OFF-порядок catalog→registry→override соблюдён. Если OFF считается строгим rollback-контрактом, нужен guard/test на этот класс карточек. Repro: delta-review-r1 §3 P11.
- [LVS / `BL-LVS-L1-R1-N02`, OpenRouter partial symmetry, severity **low (provider symmetry)**] `_adapter_openrouter_entry` по-прежнему требует `context_length`; item без окна, но с `top_provider.max_completion_tokens`, отбрасывается, output/caps теряются (delta-review-r1 P12). Реальная OpenRouter-схема без `context_length` не доказана как встречающаяся; распространить partial-обработку при появлении такой карточки.
- [LVS / `BL-LVS-L1-R1-N03`, weak discovery assertions, severity **low (test quality)**] В `test_model_without_machine_card_passes_discovery` asserts `route.usable is True` и `route.max_output_tokens > 1024` слабее заявленного «не отключается»: `usable=(not dedicated or bool(key))`. Содержательные assert-ы (`context_source`, `window_estimated`, `model`) есть; усилить проверкой фактического L1 call-path/discovery-verdict при следующем касании.
- [LVS / `BL-LVS-L1-R1-N04`, plan/evidence drift, severity **trivial (process/evidence)**] `slice-graph.json` L1 `write_scope` не содержит новый `tests/test_lvs_l1_discovery_partial.py`; `implementation.md` формулирует precedence как «не изменён» без OFF+override nuance N01. Дефекта продукта нет; поправить при следующем изменении этих файлов.
- [LVS / `BL-REL227-DR-N01`, assembly numbers disagree with git, severity **trivial (evidence accuracy)**] `assembly.md` и review-r1 указывают `services/model_capacity.py (+91/−19)`, фактический numstat `77d863eb8` — **+72/−19** (плюс новый тест 243 строки). Deploy/identity не затронуты; docs-only поправка.
- [LVS / `BL-REL227-DR-N02`, proven/override drops catalog output, severity **low (pre-existing precedence)**] При recorded proven limit (уровень 0) и developer override (уровень 1) ветки возвращаются до каталога, поэтому `max_output`/caps частичной карточки не переносятся (проба: proven 200k → `max_output=null`). Поведение существовало до 2.58.227; если продукту нужен output при proven — отдельная задача, не регрессия.
- [LVS / `BL-LVS-402-LIVE`, external 402 blocks live L1 acceptance, severity **external (not a product defect)**] `LLM HTTP 402 insufficient_balance` блокирует реальный вызов, поэтому `LVS-L1-31`, `L1-35`–`L1-39`, `OUT-01` остаются READY_FOR_LIVE и не помечены VERIFIED; deployment journal в окне 2.58.227 содержит 0 строк 402 (ограничение внешнее, не вызвано релизом). Re-entry — после owner top-up один bounded agent-owned real call (не owner QA), затем reconciliation только этих строк.


## Добавлено 2026-11-21 (LVS 2.58.227 addendum: non-blocking)

Провенанс: `plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/review-addendum-2026-11-21.md` (Reviewer, sha256 `42a3edd38243bebf4ce916c6eefc3cf5581d1bf8333d9c13c4939a011b0954ff`), deployed `c8cf54c1ad92e8039928c531efe70efe141704bd` (2.58.227); привязка — `binding-addendum-2026-11-21.md`. Пункты non-blocking: не создают gate, не требуют повторного ревью и не блокируют следующие задачи.

- [LVS / `BL-LVS-RV227-N01` (Reviewer `LVS-RV227-N01`), stale L1 reply-cap test, severity **low (test hygiene)**] `tests/test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit` ждёт построчный срез каждой реплики до `L1_REPLY_BLOCK_CHARS` (400), но продуктовое решение SXR-C3-02 (`services/direct_l1.py:2332-2334`) намеренно оставляет полный текст и сжимает его в `_cap_context` по реальному бюджету. Падение идентично на `c8cf54c1a` и базе `1cc019ad5` (1 failed / 11 passed), тест-файл в diff `2b00ad03..c8cf54c1a` отсутствует — устаревший тест, не регрессия кандидата. Действие: владельцу слайса L1 обновить/удалить устаревшее утверждение при следующем касании; reproducibility: `pytest tests/test_direct_l1_corrective_r1.py -q`.
- [LVS / `BL-LVS-RV227-N02` (Reviewer `LVS-RV227-N02`), admin policy group order/visibility, severity **low (possible UI visibility, needs separate check)**] `tests/test_p0_llm_transport_258206.py::TestAdminContract::test_llm_guard_is_visible_policy_group` падает: тест требует `id: 'prov_policy'` раньше `id: 'prov_text'` в `web/app.js`, а на `1cc019ad5`/`c8cf54c1a` порядок обратный (`policy=62938 > text=62417`; на `2b00ad03` было `57383 < 57465`). Причина — QRNG P4 (2.58.216–2.58.226) намеренно перенёс «Время ответа и защита» (`llm_guard`) в конец `PROVIDER_GROUPS` с комментарием «ПОСЛЕДНЯЯ расширенная группа»; сам блок `llm_guard` в кандидате присутствует, не `zone: 'advanced'`, поля/транспорт не менялись. **Зафиксировать как возможный UI-дефект видимости/порядка группы политики и отдельную проверку**: подтвердить в браузере/Playwright, что группа «Время ответа и защита» реально видима и доступна после переупорядочивания; затем либо вернуть порядок, либо обновить контракт теста осознанным решением. Не gate; к acceptance `LVS-L1-15` (timeout) отношения не имеет. Repro: `pytest tests/test_p0_llm_transport_258206.py -q` -> 1 failed, 31 passed на базе; 1 failed в batch B на кандидате. | 2026-11-21 Orchestrator read-only check on 2.58.228 (`374dc6060`): visibility is intact — `id: 'llm_guard'` block exists, all five labels/notes present, `zone: 'advanced'` absent, title present; only the `prov_policy` index is after `prov_text` (63401 vs 62880), matching the intentional QRNG P4 'last extended group' move. So this is a stale order assertion/test update, not a UI visibility defect; no product change needed.
- [LVS / `BL-LVS-RV227-N03` (Reviewer `LVS-RV227-N03`), binding §3.2 counters inaccurate, severity **trivial (evidence accuracy)**] `binding-2026-11-21.md` §3.2 для `LVS-L1-22` указывает «exact-SHA прогон `test_llm_client` в составе 339 passed»: фактически `tests/test_llm_client.py` = **116 passed**, а **168** — матрица трёх файлов (116+37+15). «Mandatory 10 файлов 339 passed» не воспроизводится без зафиксированного состава (сопоставимый superset из 10 имён + `test_direct_l1_corrective_r1.py` даёт 406 тестов -> 405 passed + 1 pre-existing N01). Влияние только на точность evidence; выводы строк L1-22/L1-34 (116/168/49 зелёные) не меняются. Править формулировку при следующем docs-touch вместе с `BL-REL227-DR-N01` (та же категория docs-only numbers, разные места).


## Дополнения 2026-11-21 (MOD-ACL-UX-01, release 2.58.228 B3: non-blocking)

Основание: `plans/features/mod-acl-ux-01/evidence/m4b/b3/release-2.58.228/binding-2026-11-21.md`; deployed `374dc6060` (2.58.228). Все пункты non-blocking: не меняют acceptance, не требуют правки текущего кандидата и не блокируют M4C/VMQ. Дедуп `REL228-DR-03/04/05` сведён с `B3-R1-NB4/NB3/NB1` в одну строку каждый; `BL-LVS-RV227-N02` уже присутствует в общем backlog (раздел LVS 2.58.227 addendum) — дубль не создавался.

- [MOD-ACL / `BL-M4B3-R1-NB2` (Reviewer `B3-R1-NB2`), beliefs scope vs facts chat scope, severity **low (label honesty)**] «Убеждения» показывают глобальный `beliefs_active`, а facts/expired — chat-scope; подписи scope у индикатора нет, из-за чего число может читаться как «в этом чате 4 убеждения». Non-blocking: acceptance не требует разделения убеждений по scope, но подпись/источник стоит уточнить при следующей правке «Памяти».
- [MOD-ACL / `BL-M4B3-R1-NB3` = `BL-REL228-DR-04` (Reviewer `B3-R1-NB3`/`REL228-DR-04`), generic `#record` для строк ленты, severity **low (pre-existing UX)**] Клик по строке опыта/урока открывает существующее окно `#record` и показывает нерелевантные graph_facts-поля как «нет данных» плюс raw `applied`/scope. Полный текст записи доступен («Полный текст»), дефект не вызван 2.58.228; отдельное окно под ленту — самостоятельная задача.
- [MOD-ACL / `BL-M4B3-R1-NB4` = `BL-REL228-DR-03`, жёсткий путь скриншота в B3 e2e-отчёте, severity **trivial (evidence hygiene)**] `tools/ui_mod_acl_m4b3_status_e2e.py` перечисляет `b3-lessons-empty-ok.png` репо-относительным путём вместо фактического `SHOTS`; при `MOD_ACL_M4B3_SHOTS` override путь в отчёте не существует. Косметика, на продукт не влияет.
- [MOD-ACL / `BL-M4B3-R1-NB5` (Reviewer `B3-R1-NB5`), all+loading не даёт last success, severity **low (transient)**] В режиме «Всё» при загрузке уроков заголовок «Состояние ленты неизвестно» честный, но last success не выводится и причина берётся из опыта; состояние переходное, не блокер.
- [MOD-ACL / `BL-M4B3-R1-NB1` = `BL-REL228-DR-05` (Reviewer `B3-R1-NB1`), обрезка «Последнее обновление» на 390/360, severity **trivial (mobile polish)**] Значение обрезается визуально (`14.10.2026, 01:5…`), но полный timestamp доступен в `title`/`aria-label` (EB-1 проверен в реальном Chrome). Остаётся только визуальная раскладка на узких экранах.
- [MOD-ACL / `BL-REL228-DR-01`, assembly evidence claim vs git, severity **trivial (evidence accuracy, docs-only)**] `assembly.md` §1 утверждает, что `git diff 237bf6103..ff8a59636 -- services handlers database.py migrations prompts` пуст; фактически отличается `services/model_capacity.py` (72/19), потому что содержимое 2.58.227 есть на базе и отсутствует в B3-ветке. Независимая проверка base→tip пуста, развёрнутые services байт-идентичны 2.58.227; на деплой не влияет, поправить формулировку при следующем evidence-touch.
- [MOD-ACL / `BL-REL228-DR-02`, воспроизводимость `manifest-dry-run`, severity **trivial (tooling)**] `manifest-dry-run.json` привязан к content tip `ff8a59636`; свежий `--dry-run` на `374dc6060` даёт `deployed_sha=374dc6060`, `previous_*=null` (нет `.deploy/release.json`). Runbook корректно пишет манифест после checkout и сравнивает `HEAD == deployed_sha`; отдельного исправления продукта не требуется.
- [LVS / `BL-LVS-RV227-N02`, admin policy group order/visibility, severity **low (possible UI visibility)**] Уже в общем backlog выше (раздел «LVS 2.58.227 addendum»); при привязке 2.58.228 не переоткрывался и не дублировался. Проверка остаётся счётной/Playwright на стенде с реальными `/api/roles`/`/api/config`, не owner QA.

## Добавлено 2026-11-22 (P0 EMBED-503-FAILOVER intake: non-blocking)

Основание: `plans/owner_inputs/2026-11-22-p0-embed-503-failover.md` (sha256 `d23bf6f9…28f09`), intake-артефакт `plans/features/p0-embed-503-failover/evidence/intake-2026-11-22.md`. Пункты ниже non-blocking: не создают гейт, не входят в scope P0 и не блокируют выпуск исправленного failover.

- [P0-EMBED / `BL-E503-UI-OK-DECEPTION`, зелёный «OK» проверки соединения читается как проверка эмбеддинга, severity **low (UX honesty)**] Экран ключей/провайдеров показывает для fallback-слотов `OK`, но это проверка соединения, а не функциональный тест эмбеддинга; пояснение на экране есть, однако рядом с рабочим статусом primary `OK` читается как «эмбеддинги работают». Замечание к существующему UI-треку (панель «ИИ»/провайдеры, статус-UI `MOD-ACL-UX-01`): при следующем касании разделить подписи «соединение» и «функциональная embed-проверка». В P0 embeddings UI не меняется, новый гейт не вводится.
- [P0-EMBED / `BL-E503-APINET-JOURNAL`, пустой журнал использования apinet при подтверждённых 503, severity **external (evidence gap)**] Баланс $10,49 и 0 записей в выбранном диапазоне журнала не доказывают ни отсутствие запросов, ни проблему баланса: не сверены пояс кабинета, фильтры, ключ/аккаунт и реальные ответы шлюза. Read-only сверка входит в `E503-ROUTE-01`; если причина останется недоказанной — это внешнее ограничение, а не дефект продукта. Массовые проверки и раскрытие ключей запрещены. | 2026-11-22 binding 2.58.230: deployed-проба выполнена (`primary` 503, `fallback_1/2` 200), причина пустого журнала не подтверждена — остаётся внешним ограничением; в P0 дальнейших действий нет. | 2026-11-22 2.58.231: apinet по-прежнему 503 (bounded probe 23:06 — 503), причина пустого журнала не подтверждена; внешний факт, новых действий в P0 нет.
- [DEDUP / `BL-E503-EXP-AMENDMENTS`, E-TRUNC/E-LAG не заводить отдельными пунктами бэклога, severity **info (dedup)**] Оба замечания владельца уже зарегистрированы как обязательные amendments существующего E-трека: `EXP-E-TRUNC-01`, `EXP-E-LAG-01`, `EXP-E-DOD-B-01`, `EXP-E-AMEND-STAMP-01` в `plans/features/smart-execution-reliability-01/requirements-map-exp-amendment.json` (связи `EXP-FIX-02`/`EXP-FIX-03`, `SXR-I2-01`, `EP-E-EXTRACT`/`EP-E-ACCEPT`). Дублировать их как backlog-пункты или создавать новый эпик/очередь запрещено.

## Дополнения 2026-11-22 (MOD-ACL-UX-01, release 2.58.229 C1: non-blocking)

Основание: `plans/features/mod-acl-ux-01/evidence/m4c/c1/release-2.58.229/binding-2026-11-22.md`; deployed `94e227a2c` (2.58.229, content `f8834c446`, base/rollback `374dc6060`/2.58.228, schema 48/DDL 0). 18 C1-строк привязаны VERIFIED; `SCN-01` остаётся RFL (живой TMA/non-global и production-derived snapshot не снимались); C2/C3/D2 — PENDING. Все пункты ниже non-blocking: acceptance не меняют, текущего кандидата не правят, очередь не блокируют.

- [MOD-ACL / `REL-229-DR-01`, **закрыт деплоем**, evidence/deploy bookkeeping] `manifest-dry-run.json` был снят на content tip `f8834c446`, а деплой пишет фактический HEAD. Deploy 2.58.229 записал `deployed_sha=94e227a2c` (фактический HEAD, postcheck против манифеста), продуктовые байты идентичны — расхождение закрыто, отдельной правки не требует. При следующем docs-касании можно перегенерировать committed dry-run на branch tip.
- [MOD-ACL / `REL-229-DR-02`, точность формулировки assembly, severity **trivial (evidence accuracy)**] `assembly.md` §3 «`git diff --check` rc=0» верно только для bump-диапазона `3fdd560e9..95485a609`; на полном `374dc6060..f8834c446` rc=2 из-за CRLF в 12 evidence-файлах и `tools/ui_evol_w10_sections_e2e.py` (репозиторий без `.gitattributes`). Дрейфа BOM/EOL в bump нет, дефекта нет — уточнить диапазон при следующем evidence-touch.
- [MOD-ACL / `BL-REL-229-01`, mobile affordance, severity **low (visual polish)**] На 390 px третья вкладка «Фактические гейты» частично обрезана в горизонтально прокручиваемом tablist без явного affordance (доступна свайпом; page h-scroll = 0, touch 44 px соблюдены); верхний breadcrumb обрезается «Роли и пр…» (shared shell). Контракт не нарушен.
- [MOD-ACL / `BL-REL-229-02`, workspace hygiene, severity **trivial**] В worktree `release/mod-acl-m4b3-2.58.228` остались незакоммиченные модификации evidence PNG (не кандидат, не влияют на rollback); учесть в housekeeping при следующем материальном handoff.

## Дополнения 2026-11-22 (P0 EMBED-503-FAILOVER, release 2.58.230: non-blocking)

Основание: `plans/features/p0-embed-503-failover/evidence/release-2.58.230/binding-2026-11-22.md`;
deployed `d86bf66d408266c928e24714c2f5779a4ddf8ebe` (2.58.230, content `f90c0e593`, base/rollback
`94e227a2c`/2.58.229). Binding: 13/13 обязательных строк VERIFIED, 0 REVIEW; `apinet` 503 остаётся
внешним, восстановление частичное (110 строк, остаток 4 367). Все пункты ниже non-blocking: гейт не
создают, текущий кандидат не правят, следующие задачи/релиз не блокируют.

- [DEPLOY / `BL-DEPLOY-258230-PERM-01` = `P0-DEPLOY-258230-PERM-01`, procedural, severity **medium**, правило уже применено] Первый выкат 2.58.230 (`18:34:06Z`) упал с `PermissionError: config/settings.py`: скрипт выката работал под `umask 077`, `git checkout -B` пересоздал 178 tracked-файлов как `root:root 600`, а unit работает под `User=adminbot`; авто-rollback вернул 2.58.229, но сервис падал по той же причине; HTTP-разрыв ~2.5 мин (`18:34:10–18:36:24Z`), данные/схема не пострадали, backup до инцидента есть. Вторая попытка (`umask 022` + `chown adminbot:adminbot` + read-gate от сервисного пользователя до рестарта) успешна: `d86bf66d4`, schema 48/DDL 0, NRestarts 0. Правило зафиксировано в `deploy-2.58.230.md` §9: любой deploy-runbook обязан ставить `umask 022`, выставлять владельца checkout под сервисного пользователя и проверять чтение до рестарта. Остаточное действие — применять это в шаблонах будущих выкатов; отдельной коррективы нет.

- [P0-EMBED / `BL-REL230-N01`, **закрыт деплоем**, evidence accuracy] `manifest-dry-run.json` в release-ветке был снят на content tip (`50e01523e`/`9d5cf5173`), а деплой обязан записать фактический HEAD. Deploy 2.58.230 записал `deployed_sha=d86bf66d4` при `previous_sha=94e227a2c`, identity `verified_deployed` (manifest = фактический HEAD, product-diff content tip → HEAD = 0). Расхождение закрыто; committed dry-run можно перегенерировать при следующем docs-touch, отдельной правки не требует.

- [P0-EMBED / `BL-REL230-N02` (Reviewer `REL230-N02`), B3 e2e `detail_closed`, severity **trivial (environment/evidence)**] `tools/ui_mod_acl_m4b3_status_e2e.py` у Reviewer даёт 130/131 с падением `detail_closed` на кандидате и на базе, тогда как evidence заявляет 131/131; `web/`-байты кандидата байт-идентичны базе, поэтому это не регрессия 2.58.230, а среда/сценарий. Перепроверить только при следующем касании B3/M4C C2; гейтом не является.

- [P0-EMBED / `BL-REL230-N03` (Reviewer `REL230-N03`), pin-guard base reproduction, severity **trivial (evidence accuracy)**] Утверждение «те же 4 pin-падения на базе» частично невоспроизводимо: архивная копия без `.git` не выполняет diff-тесты, а на master один из двух diff-ID проходит. Нарушения кандидатом нет: множества `web/`-путей в diff от `e8646af` на базе и tip идентичны (37/37), candidate-only пути — только `plans/features/p0-embed-503-failover/**`, owner inputs и новый тест. Поправить формулировку при следующем evidence-touch.

- [P0-EMBED / `BL-REL230-N04` (Reviewer `REL230-N04`), backlog re-scope под MSI-допуск] `E503-R1-N01` (read/query path проверяет configured identity, а не фактически обслужившую ногу) остаётся backlog-only: в текущем конфиге MSI совпадает, runtime-дефекта нет. `E503-R1-N02` («дополнительному alias нужен собственный durable admission») после уточнения владельца переформулировать: допуск — по MSI + canary на старых векторах, а не по PCI. Не удалять и не превращать в блокер.

- [P0-EMBED / `BL-REL230-N05` (Reviewer `REL230-N05`), canary только для configured identity, severity **low (hardening)**] `_schedule_canary_probe` покрывает только configured identity; для fallback-подключения единственное доказательство — равенство MSI (live-проба дала cosine 1.0 и тот же MSI). Владелец прямо запрещает делать PCI гейтом, поэтому это не блокер и не обязательство 2.58.230. Опция на будущее: периодическая ограниченная canary на каждый фактически обслуживающий alias.

- [P0-EMBED / `BL-E503-BACKFILL-BREAK`, backfill останавливается на первом исчерпанном батче, severity **low (throughput)**] Startup-backfill записал 100 строк и задеферрился (`EmbeddingRetriesExhausted`), хотя MSI-допущенный fallback работоспособен; остаток 4 367 строк ждёт tick-каденцию 600 s. Это оптимизация пропускной способности, не корректности: данные не теряются, дублей нет (vec 31 814 стабилен). Обязательного фикса в P0 нет.

- [P0-EMBED / `BL-E503-PARKED-PRIMARY-ATTEMPT`, одна попытка на батч к припаркованному primary, severity **low (overhead/noise)**] Cooldown 60 s меньше каденции 600 s, поэтому каждый repair-батч тратит одну попытку на мёртвую ногу: в 2.3-мин startup-окне 5 реальных apinet-попыток (все 503, последняя `18:41:47Z`), затем тишина; park уважается, обхода нет. Кандидат — исключать припаркованную ногу для repair-приоритета. Не регрессия и не обязательный фикс.

- [DEDUP / `BL-E503-EXP-AMENDMENTS`, подтверждено binding 2.58.230, info] E-TRUNC/E-LAG остаются `PENDING` в `plans/features/smart-execution-reliability-01/requirements-map-exp-amendment.json` (`EXP-E-TRUNC-01`, `EXP-E-LAG-01`, `EXP-E-DOD-B-01`, `EXP-E-AMEND-STAMP-01`; план-гейт: `inventory=15 manual=2 scoped=0 errors=0`). Новых backlog-строк, эпиков и очередей для Experience не создано и не требуется.

## Дополнения 2026-11-22 (P0 EMBED-503-FAILOVER, release 2.58.231 postdeploy corrective: non-blocking)

Основание: `plans/features/p0-embed-503-failover/evidence/release-2.58.231/binding-postdeploy-2026-11-22.md`
(sha256 `6552bc19…`, addendum §12); deployed `7a4d5724d` (2.58.231, content `08d213b5f`, base/rollback
`d86bf66d4`/2.58.230, schema 48/DDL 0). Binding: 12 обязательных строк, 11 VERIFIED, 1
READY_FOR_LIVE (`PD-BACKFILL-01`, passive read-only check после `00:10Z`), 0 product-дефектов.
Все пункты ниже non-blocking: гейт не создают, кандидат не правят, C2 release не блокируют.

- [P0-EMBED / `BL-EMBED-POSTDEPLOY-R1-N01` (Reviewer `EMBED-POSTDEPLOY-R1-N01`), same-process spend-429 probe ждёт credential cooldown, severity **low (limitation)**] После 429 `kind=spend` `_on_error` паркует и группу, и credential на один delay; `_pick_group_probe` отсеивает credential по `credential_health` до проверки 900 s-троттла, поэтому в том же процессе проба не выполняется до истечения cooldown/рестарта. Инцидент 2.58.231 покрыт рестартом (credential_health in-memory очищается); универсальный self-heal spend-429 не заявляется. Live tick #2: 0 HTTP к Google, спина нет. Backlog-only, не блокер; не переоткрывать corrective.
- [P0-EMBED / `BL-EMBED-POSTDEPLOY-R1-N02` (Reviewer `EMBED-POSTDEPLOY-R1-N02`), probe может пропустить второй healthy credential той же группы, severity **low (hardening)**] В `_pick_group_probe` `seen.add(group_id)` стоит до проверки `credential_health`; если первый credential группы в cooldown/auth_failed, второй healthy credential не рассматривается. В проде один ключ на Google-группу (`google_free_1/2`), поэтому на инцидент не влияет; актуально только для multi-key группы.
- [P0-EMBED / `BL-REL231-NB01` (Reviewer `REL231-NB01`), `git diff --check base..HEAD` rc=2 на docs-коммите, severity **trivial (evidence accuracy)**] RC=2 дают два committed `test-output/*.txt` с trailing whitespace; content tip `08d213b5f` даёт rc=0, продуктовые файлы не затронуты. Утверждение «content tip rc=0» корректно; поправить при следующем docs-touch, отдельной правки не требует.
- [P0-EMBED / `BL-REL231-NB02` (Reviewer `REL231-NB02`), probe-троттлинг per-group 900 s, severity **low (observation)**] Следующий P2 в окне может проверить вторую spend-parked группу: не более 1 пробы на группу за 900 s, спама нет. Соответствует runbook §5.2 и предыдущему ревью; поведение наблюдалось косвенно (тик #1 без пробы), специально не форсировалось.
- [P0-EMBED / `BL-REL231-NB03` (Reviewer `REL231-NB03`), слот пробы отмечается до `scheduler.acquire`, severity **low (observation)**] При `EmbeddingConcurrencyBusy` проба пропускается, и группа ждёт следующего 900 s-окна без HTTP. Консервативно, retry-storm нет; в текущем single-process maintenance-профиле маловероятно.
- [P0-EMBED / `BL-E503-GOOGLE-SPEND-429`, внешний 429 `kind=spend` после 100 fallback-элементов, severity **external (provider limit)**] `Retry-After` отсутствовал, `next_allowed_at=00:05Z` — существующая kind-эвристика; одиночный probe в 23:06 дал 200/3072/MSI, значит ключи валидны, ограничение — spend/частота, а не «ключи кончились». Не дефект fallback и не повод выключать функцию; непрерывность backfill после `00:05Z` — пассивное наблюдение `PD-BACKFILL-01`, не VERIFIED до чека после `00:10Z`.

E-TRUNC/E-LAG не заводились: действует существующий dedup-указатель `BL-E503-EXP-AMENDMENTS`;
строки `EXP-E-TRUNC-01`/`EXP-E-LAG-01` (+DOD-B/STAMP) остаются `PENDING` в
`plans/features/smart-execution-reliability-01/requirements-map-exp-amendment.json`
(plan-гейт `inventory=15 manual=2 scoped=0 errors=0`). Новых эпиков/очередей нет.

**Обновление 2026-11-22 (после 2.58.232):** `PD-BACKFILL-01` **закрыт → VERIFIED** на deployed
`462568ed7` (2.58.232): vec 32 364 > 32 014, missing 4 395 < 4 660, спина/новых 503-серий нет,
journal `re-embedded 200 facts`; корректирующие байты `7a4d5724d` не менялись. Google 429
`kind=spend` остаётся внешней границей (`next_allowed_at=2026-11-23T00:05Z`, остаток 4 395 не
дренирован в окне), apinet 503 внешний. Точное условие/гейты — binding addendum §12.
Пункты `BL-EMBED-POSTDEPLOY-R1-N01/N02`, `BL-REL231-NB01/02/03`, `BL-E503-GOOGLE-SPEND-429`
остаются в силе и non-blocking; E-TRUNC/E-LAG не дублируются (`BL-E503-EXP-AMENDMENTS`).

## Дополнения 2026-11-22 (MOD-ACL-UX-01, release 2.58.232 C2: non-blocking)

Основание: `plans/features/mod-acl-ux-01/evidence/m4c/c2/release-2.58.232/binding-2026-11-22.md`;
deployed `462568ed7` (2.58.232, content `0fcba327f`, reviewed candidate `e20f58204`, base/rollback
`7a4d5724d`/2.58.231, schema 48/DDL 0). Binding: 2 строки PENDING→VERIFIED (`MAC-S8-520`,
`MAC-S8-PREV-01`); C1 18 строк остаются на 2.58.229; `MAC-S8-523/505` — C3; `MAC-S8-522`/
`MAC-AC-13` не понижены. Все пункты ниже non-blocking: гейт не создают, кандидат не правят,
ACL-hardening/C3 не блокируют.

- [MOD-ACL / `C2-R1-5` (Reviewer), layer source и chat-грант provenance не рендерятся, severity **low (UI honesty)**] API возвращает `layer.source` и chat-грант `added_by/created_at`, но HTML рендерит только label/decision/reason/required/matched/guard/consumers; `chatAdmins` используется лишь для actor-options. Решение/путь/guard корректны; «Источник и момент» показывает `evaluated_at` и `updated_at` перекрытий. Fix: рендер `layer.source` и grant provenance + node-assertion; focused в C3/next patch. Строка `MAC-S8-PREV-01` принята на deployed bytes с этим известным ограничением.
- [MOD-ACL / `C2-R1-6` (Reviewer), `no_match` reason для chat access rank≥2, severity **low (honesty)**] В `_param_key_layers` chat view access_reason для глобального moderator без chat-гранта = `no_match`, хотя `can_access_chat` true по rank≥2; decision при этом allowed. Fix: позитивная причина `moderator`/rank≥2. Не влияет на решение.
- [MOD-ACL / `REL232-F1`, +3 TypeError матрицы только на stub `{}`, severity **low (harness-only)**] `tools/ui_round1025_matrix.py._stub_for` отдаёт `{}` для незастабленного `/api/roles/tree`; `web/app.js:33749` читает `t.sections.length`. Реальный endpoint всегда возвращает `{sections, actions}` (404/503 — исключения). Независимый probe: `{}` → pageerror; реальная форма → 0 ошибок. Optional guard `String(t && t.sections ? t.sections.length : 0)` + regression; не блокер, байты кандидата не менялись.
- [MOD-ACL / `REL232-F2`, sha256 review/contract в assembly/runbook не совпадают с blob'ами, severity **low (evidence accuracy)**] Фактические: `review-r1.md` sha256 `e3cfdef1…a0544` (34 191 B), `c2-contract-2026-11-22.md` `4db672d7…aa1ea` (73 195 B); commit/path/blob SHA-1 верны, approval не повреждён. Использовать фактические значения; поправить при docs-touch.
- [MOD-ACL / `REL232-F3`, `[object Object]` в raw detail-строке preview-ошибок, severity **low (cosmetic)**] `web/api/access.py` отдаёт `detail={code,message}`, `api()` кладёт объект в `ApiError.message`, `accessErrorPayload` делает `String(...)`; title/hint и retry корректны, data/security impact нет. Fix: нормализовать object-detail или скрыть raw-строку + assert на отсутствие `[object Object]`; focused в C3/next patch.
- [MOD-ACL / `REL232-N3` (Reviewer), trailing whitespace `services/access_preview.py:350`, severity **trivial (cosmetic)**] `git diff --check` rc=1 на принятом кандидате; disclosed в assembly. Менять байты принятого кандидата нельзя; поправить при следующем touch.
- [MOD-ACL / `BL-REL-229-01` (существующий, dedup), tab-strip 390/320 шире контейнера, severity **low (visual polish)**] Третий таб «Фактические гейты» обрезан на ~6 px (390: 378/353; 320: 378/283), page h-scroll 0, touch 44. Не вызвано C2, не дублируется; остаётся в разделе 2.58.229 C1.
- [MOD-ACL / `BL-M4C-PREVIEW-FAILOPEN`, **закрыт в C2**, не backlog] Strict `access_for` + strict chat-профиль + 503 вместо deny/default; повторно не открывается.

`MAC-S8-523`/`MAC-S8-505` и остальные 6 строк C3 (`MAC-S4-176`, `MAC-S8-506`, `MAC-S8-524`,
`MAC-S10-17`, `MAC-S15-08`, `MAC-S8-LEG-01`) не переклассифицируются и не дробятся; состав C3
не менялся. Новых эпиков/очередей нет.

## Дополнения 2026-11-22 (MOD-ACL-UX-01, release 2.58.233 ACL-hardening S1/S2/S3: non-blocking)

Основание: `plans/features/mod-acl-ux-01/evidence/m4c/hardening/release-2.58.233/binding-2026-11-22.md`
(sha256 `9c23b730…`); deployed `f232a3a30a79c074fc3d7fa75d8aa947720d76a4` (2.58.233, content
`aada3af83`, product `3b9909447`, reviewed candidate `c67fd490f`, base/rollback `462568ed7`/2.58.232,
schema 48/DDL 0). Binding: **0 статусов изменено** (144/24/12/108; M4C 20/0/0/8) — S1/S2/S3 закрывают
security prerequisite (5 write-guards, I1/I2 lockout, per-app lock, preview consumers, read-only
admins-modal), а не отдельную acceptance-строку карты; `MAC-S8-501`/`MAC-S8-SEC-01`/`MAC-S15-13`
остаются VERIFIED C1 без переоткрытия, C3 (8 строк) не менялся. Все пункты ниже non-blocking: гейт не
создают, кандидат не правят, C3 не блокируют.

- [MOD-ACL / `DEP233-N01`, root-owned каталог evidence внутри `/var/www/admin_bot` роняет checkout на середине, severity **low (deploy hygiene)**] `plans/features/mod-acl-ux-01/evidence/m4c` был `root:root 755` (наследие прошлой root-операции), из-за чего `git checkout -B` остановился, уже обновив два tracked-файла при неизменных HEAD/branch (`462568ed7`/release/mod-acl-m4c2-2.58.232); работающий сервис не рестартовался и оставался 2.58.232/healthy (INC-233-02). Ownership нормализован (`chown -R adminbot:adminbot`), checkout восстановлен. Fix-направление: deploy/evidence-шаги создают каталоги от `adminbot` либо чинят ownership перед checkout; работающий сервис и данные не пострадали.
- [MOD-ACL / `DEP233-N02`, md5-дайджесты ACL/prompt не сравнимы между релизами, severity **trivial (evidence method)**] В 2.58.233 `string_agg(row::text, '' ORDER BY row::text)` даёт другой порядок, чем метод evidence 2.58.232, поэтому md5 `bot_roles`/`bot_admins`/`chat_admins` сравнивать между релизами нельзя; инвариантом служат счётчики строк (4/3/1) и `pre==post` внутри одного прогона. Зафиксировать метод в следующем evidence-touch.
- [MOD-ACL / `M4C-HARD-R1-N01` (Reviewer), `post_admins` проверяет роль до ACL-lock, severity **low (race/hardening)**] `payload.role_name not in cache.roles()` выполняется до `_acl_mutation_lock`; конкурентный `DELETE /api/roles/{name}` может удалить роль между проверкой и lock. В production PostgreSQL FK `bot_admins.role_name_fkey` даёт uncaught `ForeignKeyViolationError` → 500; в fake-PG без FK — dangling-admin (probe: 200). Единственный актор — effective global admin; S1/S2-граница и lockout-инварианты (I1/I2) не обходятся. Не чинилось, чтобы не менять отревьюенные байты 2.58.233; чинить при следующем касании `post_admins` (проверка внутри lock либо FK → 409/422/404). Durable-копия: review-r1.md `3b7041024`, delta-review §6, deploy evidence §findings.
- [MOD-ACL / `M4C-HARD-DR233-N01` (Reviewer), evidence hygiene, severity **trivial (cosmetic)**] Две уникальные trailing-whitespace строки (`focused.txt:26`, `pin-guard.txt:305`), дублированные в candidate и release evidence (итого 4 при `git diff --check`), mojibake в части captured subprocess-строк `tests-2.58.233.json`, строка `migrations/__init__.py: MISSING` для несуществующего пути. На выводы не влияет: schema/DDL доказаны byte-identity `pg_db.py`/`database.py` и собственным temp-SQLite прогоном. Поправить при следующем evidence-touch.
- [MOD-ACL / `M4C-HARD-DR233-N02` (Reviewer), у `M4C-HARD-R1-N01` не было canonical backlog-строки, severity **trivial (bookkeeping)**] **Закрыт этой записью**: строка `M4C-HARD-R1-N01` заведена выше, отдельной копии нет; новые гейты/очереди не создаются.

`MAC-S4-176`, `MAC-S8-505`, `MAC-S8-506`, `MAC-S8-523`, `MAC-S8-524`, `MAC-S10-17`, `MAC-S15-08`,
`MAC-S8-LEG-01` остаются PENDING C3 без переклассификации; C3 содержит один PG-DDL (CHECK enum),
поэтому выпускается отдельным релизом от `f232a3a3`. `C2-R1-5/6`, `REL232-F1/F2/F3/N3`,
`BL-REL-229-01`, `BL-M4C-*` не переоткрываются и не дублируются; `BL-M4C-PREVIEW-FAILOPEN` закрыт
в C2. Новых эпиков/очередей нет.

## Дополнения 2026-11-22 (MOD-ACL-UX-01, release 2.58.234 C3: non-blocking)

Основание: `plans/features/mod-acl-ux-01/evidence/m4c/c3/release-2.58.234/binding-2026-11-22.md`
(sha256 `4f74a257…1bb886`); deployed `56e2450d2c02e3d8ac595b9a412a121127f57b57` (2.58.234,
content `3b18ca1dd`, reviewed candidate `0f808810d`, base/rollback `f232a3a3`/2.58.233,
SQLite 48/DDL 0, PG DDL 1 CHECK `access`). Binding: **8 строк PENDING→VERIFIED** (`MAC-S4-176`,
`MAC-S8-505`, `MAC-S8-506`, `MAC-S8-523`, `MAC-S8-524`, `MAC-S10-17`, `MAC-S15-08`,
`MAC-S8-LEG-01`); счёт 144/24/12/108 → **152/24/12/100**, M4C 20/0/0/8 → **28/0/0/0**.
0 REVIEW: контракт §12 допускает RFL при обязательных детерминированных тестах; натуральные
409/revoke/live TMA и production-audit-строка — RFL, не заявлялись. Все пункты ниже non-blocking:
гейт не создают, кандидат не правят, M6 не блокируют.

- [MOD-ACL / `C3-R1-N02` (Reviewer), 403 из recheck после сохранения промптов не сообщает `applied`, severity **low (honesty)**] `_write_prompt_items` коммитит раньше; `ChatParamsConflict` → recheck → `HTTPException(403)` не проходит через `partial_save`-ветку, поэтому клиент видит «нет прав» без списка уже сохранённых промптов. Данные не теряются, повтор после перечитывания. Fix: вернуть `applied` в 403-ветке; focused в следующем касании.
- [MOD-ACL / `C3-R1-N03` (Reviewer), нет пробела после «Последнее изменение:», severity **cosmetic**] Рендер 1440/390: `Последнее изменение:Audit · id …`; строка новая в C3 (`index.html:11798-11803`). Dedup с `C3-DR234-N04`; одна правка при следующем UI-touch.
- [MOD-ACL / `C3-R1-N04` (Reviewer), тач-цели `#/access/local` на 390 <44 px, severity **low (UI polish)**] Измерено: summary 315×40, «Сбросить в наследование» 172×33; существующие C1/C2 кнопки модала 74×33/96×38 — тот же pre-existing паттерн. Не блокер C3; shared-fix с C1/C2.
- [MOD-ACL / `C3-R1-N05` (Reviewer), `chat_admin` upsert с той же ролью пишет `access`-строку `before==after`, severity **low (audit noise)**] `web/api/access.py:464-483`: no-op не выделен; в §6.2 перечень no-op не включает `chat_admin`. Fix: пропускать запись/audit при неизменной роли; не блокер.
- [MOD-ACL / `C3-R1-N06` (Reviewer), `inventory.json` привязан к C3a SHA, severity **info (evidence accuracy)**] `generated_from_sha=d4b9b190e` (C3a), при перегенерации на tip содержимое совпадает (140 routes, unmatched 74, `guarded_without_catalog=0`, `catalog_without_guard=2`), отличается только `generated_from_sha`. Перегенерировать при следующем касании inventory.
- [MOD-ACL / `C3-R1-N07` (Reviewer), rollback на 2.58.233 покажет `access`-строки в lore/oversight сырым JSON, severity **low**] **Закрыт runbook-исправлением вместе с `M4C-C3-DR234-B01`**: rollback-план больше не утверждает, что старый код терпит расширенный CHECK; при `access_rows>0` предписан prepared `be23f5eff`, при `0` — raw `f232a3a3`; данные metadata без секретов. Отдельного действия не требуется.
- [MOD-ACL / `C3-R1-N08` (Reviewer), `expect_absent` INSERT без `ON CONFLICT`, severity **low (race)**] `services/access.py INSERT_PERM_RETURNING_SQL`: конкурентный дубль может дать исключение → 503 вместо 409; матрица не под `_acl_mutation_lock`. Single-process административный поток, не блокер; fix при следующем касании (ON CONFLICT → 409).
- [MOD-ACL / `C3-DR234-N01` (Reviewer), matrix per-row reset 37×118@320 / 44×68@390, severity **low (pre-existing)**] Кнопка была в базе в той же ячейке; C3 изменил только draft-семантику. Dedup класса с `C3-R1-N04`; polish.
- [MOD-ACL / `C3-DR234-N02` (Reviewer), forward preflight не фиксирует ожидаемый constraint/DISTINCT, severity **low (evidence accuracy)**] **Адресован runbook §2.3**: добавлены ожидаемое определение constraint и `SELECT DISTINCT field` pre-check. Остаётся accuracy-note до следующего деплоя; отдельного действия нет.
- [MOD-ACL / `C3-DR234-N03` (Reviewer), неточная фраза assembly про BOM/CRLF, severity **trivial**] **Исправлен в assembly**; machine-артефакт `bump-bytes.txt` корректен (0 profile mismatches). Действия нет.
- [MOD-ACL / `C3-DR234-N04` (Reviewer), «1 перекрытий» + отсутствующий пробел после двоеточия, severity **trivial (cosmetic)**] Dedup с `C3-R1-N03`; одна правка при следующем UI-touch.

`C2-R1-5/6`, `REL232-F1/F2/F3/N3`, `BL-REL-229-01`, `M4C-HARD-R1-N01`,
`M4C-HARD-DR233-N01/N02`, `BL-M4C-NONWILDCARD-CEILING`, `BL-M4C-USER-ROLE-WILDCARD` не
переоткрываются и не дублируются. `BL-M4C-ACL-ESCALATION` закрыт 2.58.233,
`BL-M4C-AUDIT-PROMPT` — 2.58.234 C3 (отметки в исходных строках выше). Новых эпиков/очередей нет;
RFL не назначаются owner QA и не занимают слот.

## Дополнения 2026-11-23 (SMART-EXECUTION-RELIABILITY-01, Experience E-TRUNC/E-LAG: 2.58.235/2.58.236 non-blocking)

Основание: `plans/features/smart-execution-reliability-01/evidence/exp-e/release-2.58.236/binding-2026-11-23.md`;
deployed `e0cc932469e92fb0c79aa3ef4f7045e85257e695` (2.58.236, content `145f9a67a`, bump `ab66b66e7`,
base/rollback `f4ad6902f`/2.58.235, catastrophic `56e2450d2`, code-only, SQLite 48/DDL 0). Binding:
**2 VERIFIED** (`EXP-E-TRUNC-01`, `EXP-E-AMEND-STAMP-01`) + **2 REVIEW/RFL** (`EXP-E-LAG-01`,
`EXP-E-DOD-B-01`) из 4 обязательных строк; release-гейт красный ровно на двух REVIEW; 2M-хвост не
дренирован, нулевой lag не заявлен. Все пункты ниже non-blocking: гейт не создают, текущий кандидат не
правят, новых эпиков/очередей не требуют.

- [SMART-EXEC / `EXP-E-B03-N01` (Reviewer `EXP-E-B03-R1`), heartbeat безусловен при `_fence=0`, severity **low (fencing edge)**] `_semantic_heartbeat_loop` передаёт `fencing_token=self._fence or None`, поэтому первая попытка (`_fence=0`) не замечает takeover: `fence_lost=false`, run возвращает `completed`. Терминальная запись защищена store-гардом S5A/W-07 (строка остаётся interrupted, double-finish нет); `_checkpoint` может идемпотентно перезаписать payload после takeover — потери данных нет. Для `_fence=1` takeover детектится корректно. Non-blocking, кандидат не менялся. Fix-направление: передавать токен явно, включая 0 (`fencing_token=self._fence`), тест с реальным store + takeover; опционально status-guard в `_checkpoint`.
- [SMART-EXEC / `EXP-E-B03-N02` (Reviewer), archive-стадия без deadline/on_attempt/heartbeat, severity **low (pre-existing)**] Heartbeat-loop живёт только в `_semantic_extract`; `_archive_pass` вызывает `_semantic_llm_batch` без deadline/on_attempt и без периодического heartbeat (200 строк, чанки 40, до 2 вызовов на chunk). В текущем production-сценарии архив пропускается при наличии semantic-backlog, к B03-находке не относится; pre-existing. Backlog при следующем касании архива.
- [SMART-EXEC / `EXP-E-B03-N03` (Reviewer), config-edge `semantic_heartbeat_interval`, severity **trivial (config)**] Clamp max 60 s совпадает с `mca_gates.job_stale_seconds()` default 60; env-override на 60 ставит heartbeat на границу stale. Default 15 безопасен; не блокер.
- [SMART-EXEC / `EXP-E-R1-N02` (Reviewer r1), мёртвая настройка `SEMANTIC_FRESH_LANE_EVERY_BATCHES`, severity **trivial (dead config)**] Объявлена, но нигде не читается; либо удалить, либо реализовать осознанно при следующем касании fresh-полосы.
- [SMART-EXEC / `EXP-E-R1-N03` (Reviewer r1), завышение `semantic_fresh_lanes_merged`, severity **trivial (diagnostic counter)**] Счётчик инкрементится в ветке "empty" даже при отказе `_merge_semantic_fresh_lane` (main < boundary-1); на решения не влияет, чинить вместе с N02.
- [SMART-EXEC / `EXP-E-R1-N04` (Reviewer r1), разрыв id → пустой хвостовой батч каждый проход, severity **low (budget waste)**] При отсутствии строк в `(main, boundary)` merge не срабатывает, и каждый проход тратит один батч на пустой хвост. Потерь/дублей нет (полосы вместе покрывают пространство); оптимизация расхода бюджета.
- [SMART-EXEC / `EXP-E-R1-N05` (Reviewer r1), архивный retry на тот же 40-строчный блок, severity **low (pre-existing)**] При отложенном semantic-чате `_archive_pass` может заново потратить до 3 попыток на тот же обрезаемый архивный блок; поведение существовало до кандидата, зафиксировано один раз. Чинить при следующем касании архива (N02).
- [SMART-EXEC / `EXP-E-R1-N06` (Reviewer r1), попытки 2/3 с одинаковым потолком 8192, severity **info (bounded)**] `budget * attempt` упирается в ceiling; число попыток ограничено, вечного цикла нет. Информационно; не менять без нового контракта.
- [SMART-EXEC / `EXP-E-R1-N07` (Reviewer r1), capability от primary при fallback внутри `generate()`, severity **info (RFL)**] `_semantic_capability` резолвит `_chat_model` на старте прохода; при fallback-переключении модели внутри вызова бюджет остаётся от primary. Направление ошибки консервативное/неизмеренное; наблюдение, не дефект 2.58.236.
- [SMART-EXEC / `EXP-E-REL-236-N01` (Reviewer `REL-258236-R1`), committed `manifest-dry-run.json` на bump SHA, severity **trivial (evidence accuracy)**] Файл фиксирует `deployed_sha=ab66b66e7` (bump), не tip `e0cc93246`; финальный deploy-манифест сгенерирован на фактическом HEAD и совпал (`3ede2ca6a`). Перегенерировать committed dry-run при следующем docs-touch.
- [SMART-EXEC / `EXP-E-REL-236-N02` (Reviewer), BOM+CRLF в `release-2.58.236/test-output/*.txt`, severity **trivial (evidence hygiene)**] Захват PowerShell; блобы кода/тестов кодировку не меняли. Косметика evidence.
- [SMART-EXEC / `EXP-E-REL-236-N03` (Reviewer; включает pre-existing `test_deep_sleep_not_mixed_with_lessons`), 4 version-pin теста падают идентично на базе, severity **info (pre-existing)**] Те же node ID падают на `f4ad6902f`/2.58.235; не candidate-regression, отдельной правки не требуется.
- [SMART-EXEC / `EXP-E-R3-N01`/`EXP-E-R3-N02` (Reviewer r3), устаревшие числа в `tests.json` и дублирующая нумерация в `tests.md`, severity **trivial (docs accuracy)**] Фактический B02 numstat `+48/-1`; документация, не код. Поправить при следующем evidence-touch.

`BL-E503-EXP-AMENDMENTS` остаётся единственным dedup-указателем: строки E-TRUNC/E-LAG теперь
**2 VERIFIED / 2 REVIEW** в `requirements-map-exp-amendment.json` (было `PENDING` на 2.58.230–2.58.234),
план-гейт `inventory=15 manual=2 scoped=0 errors=0`, review (scoped `S9-EVENT-PIPELINE`) и deploy — 0,
release — 2 REVIEW (не DONE). Закрытые B01/B02/N01/B03 не переоткрываются; новых backlog-строк,
эпиков и очередей для Experience нет; RFL не назначаются owner QA и не занимают слот.

## Дополнения 2026-11-23 (SMART-EXECUTION-RELIABILITY-01, S12-ACCEPT live acceptance 2.58.236: non-blocking)

Основание: `plans/features/smart-execution-reliability-01/evidence/postdeploy/live/wave-s12-2.58.236/binding-2026-11-23.md`;
deployed `e0cc932469e92fb0c79aa3ef4f7045e85257e695` (2.58.236, code-only descendant of `0e4a144d`,
SQLite 48/DDL 0); независимый review `review-s12-r1.md` (`S12-ACCEPT-R1`, APPROVED_FOR_BINDING).
Binding: **4 unique VERIFIED** (`SXR-L2-01`, `SXR-L6-01`, `SXR-L7-01`, `SXR-A1-04`) +
**7 REVIEW/RFL** (`SXR-L1-01`, `SXR-L4-01`, `SXR-L8-01`, `SFC-5-10`, `SFC-12-07`, `SFC-13-03`,
`SFC-14-03`). Все пункты ниже non-blocking: гейт не создают, текущий кандидат не правят,
новых эпиков/очередей не требуют. E-TRUNC/E-LAG и B03 RFL **не дублируются** — действует
раздел выше и `BL-E503-EXP-AMENDMENTS`.

- [SMART-EXEC / `S12-R1-N01` + k3 harness baseline (Reviewer), stale baseline 2.58.200, severity **low (harness)**] `k3_settings` даёт 4 false assertion на устаревшем baseline: `protected_not_rewritten:models.llm_model_name` (18.11), `override_counts_unchanged` (+1 от правки 14.11), `chat_profiles_unchanged_since_baseline` (auto-lore touch 13:14:05Z), `prompts_not_overwritten` (17.11). Продукт/настройки не менялись, связи с 2.58.236 нет. Fix-направление: обновить baseline harness-а на актуальный deployed SHA и устранить evidence-side рассогласование меток `chat-f42f8a1b`/`chat-bb8fd239` (DB truth `chat-bb8fd239`).
- [SMART-EXEC / `S12-R1-N02` (Reviewer), L4 answer usage/mismatch, severity **low (RFL)**] Production read/identity/network подтверждены (`tool_loop.py` 26-2769, 132 124 chars, `source=local`, `verified_running`, commit==deployed, `network_calls=0`), но использование результата в реальном ответе и сценарий mismatched-checkout не покрыты. Нужен отдельный контролируемый прогон, не owner QA.
- [SMART-EXEC / L1 production control loop, severity **medium (missing production observation)**] `effective_config` production observed (master OFF, скрытого enforcement нет, capacity-резолвер доступен), но обязательный сценарий >4 раундов/>6 вызовов/>2 tool calls в одном раунде и ON/override наблюдались только как plumbing (`control_loop_off`, `caps_on_and_override`, 0 failed на scripted doubles). Нужен реальный production tool-loop прогон в рамках существующего harness/наблюдения.
- [SMART-EXEC / L8 I3/I5/I6, severity **low (coverage gap)**] `l8_rollup` покрывает только I1/I2; I3/I5/I6 `not_run`, свод не полный по построению. Acceptance требует каждый I1-I6; строки остаются REVIEW/RFL.
- [SMART-EXEC / FC B–J и production metrics, severity **low (plumbing-only)**] `budget_scenarios` A–J и `metric_distinguishability` подтверждены на реальных effective-настройках, но B–J, provider-failure/ON-budget/hidden-enforcement метрики и saved-budget-under-OFF путь на production не наблюдались (`SFC-5-10`, `SFC-12-07`, `SFC-13-03` остаются REVIEW/RFL).
- [SMART-EXEC / `S12-R1-N03` SFC-14-03 formulations, severity **low (RFL)**] Clean production smoke на 2.58.236 есть (11 calls, verdict `supported`/`current`, 1414 chars, 3 evidence rows, 0 writes), но matrix original-defect/new-independent-formulations покрыта одним synthetic subject; дополнительные формулировки не проверены.
- [SMART-EXEC / `S12-R1-N04` (Reviewer), FC `production_smoke.run_assertions` пуст, severity **trivial (evidence quality)**] Вывод smoke опирается на observed fields (verdict/answer/DB), а не на assertions; identity assertions проверены отдельно. Усилить assertions при следующем касании harness-а.
- [SMART-EXEC / `S12-R1-N05` (Reviewer), нефатальный harness traceback, severity **trivial (harness)**] `services/mca_experience.list_lessons` → `AttributeError: 'NoneType' object has no attribute 'db'` в stderr FC smoke; rc=0, `observed`, на assertions не повлиял; harness-side, не продукт.

Счёт после binding: main 794 VERIFIED / 34 REVIEW / 0 READY_FOR_LIVE из 828 required records
(unique 96/3/0); FC 660 VERIFIED / 45 REVIEW / 0 READY_FOR_LIVE из 705 (unique 83/4/0).
Release-гейт красный ровно на 7 REVIEW-строках (postdeploy-only REVIEW структурно невалиден,
тот же класс, что `VMQ-TIME-03`); эпик не DONE, RFL не назначаются owner QA и не занимают слот.
Следующий dependency-ready P0: `vmq-onto-01` (queue 7) / срез `VMQ-MEM` (MEM-02, MEM-07 PENDING);
`VMQ-TIME-05` заблокирован срезом `VMQ-MEM`; альтернативный dependency-ready engineering-слот —
`mod-acl-ux-01` M5A (queue 8; EXP-FIX-01…07/09/10 уже VERIFIED, EXP-FIX-08 в M5B).
Обновлено 2026-11-23: `VMQ-MEM-07` и `VMQ-TIME-05` привязаны **REVIEW/RFL** (см. раздел ниже);
«MEM-07 PENDING» и «TIME-05 заблокирован» — исторические указатели, не текущий статус.

## Дополнения 2026-11-23 (VMQ-ONTO-01, MEM-07/TIME-05 binding: REVIEW/RFL)

Основание: `plans/features/vmq-onto-01/evidence/vmq-mem/binding-2026-11-23.md`
(sha256 `3197c1ec431b85f3c05bd53bd0cdc1253bcb3faee727d4fba6a06ac5049e881b`);
binding `requirements-map.json#binding_2026_11_23_vmq_mem07`. Snapshot 2.58.225
`b907d4c1…` (schema 48, чат `-1002661910336`, 2 087 571 сообщение), code `1b7d43333`;
Reviewer `reviewer-independent-comparison.md` (`c088c0e6…`, JSON `e5457d72…`) — вердикт
**REVIEW**, не VERIFIED/Approved; TIME-05 SQL `time05-sql-analysis.md` (`1518c626…`,
JSON `c4498ffe…`, branch-table `5ff89f97…`). Binding: `VMQ-MEM-07` PENDING→**REVIEW**,
`VMQ-TIME-05` PENDING→**REVIEW** (частичная branch-table). Счёт manual 69:
**15 VERIFIED / 8 REVIEW / 7 READY_FOR_LIVE / 39 PENDING → 15 / 10 / 7 / 37**;
плюс `VMQ-A-01` (items) — 16/10/7/37 из 70. `VMQ-MEM-01..04` не повышены; VERIFIED не заявлен.
Все пункты ниже — RFL/находки binding, не owner QA и не новый эпик/очередь.

- [VMQ-MEM-07 / `BL-VMQ-MEM07-R01`, High, **product finding**] 2026-доминирование/покрытие 1/5–2/5: A1 auto 2026:12/12 (0.20), A1 hist 2024:1+2026:11 (0.40), A1P auto 2026:12/12 (0.20), C/E 2026:12/12 (0.20); D год 1/1, но 2/12 строк. Corrective candidate **после** root cause на рабочем KNN; сейчас не чинится, чтобы не исправлять симптомы деградированной vector-ноги.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R02`, High, **product finding**] B retell: 8/12 строк с буквальным `начал-`; relevance 2/12=0.17; episode-канал 3/14=0.21 (lore 11/12/13; истории 2022 4–8 и большинство 2023 не возвращены). Corrective candidate после root cause.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R03`, High, **product finding**] D conflict 2025: target 2/12=0.17; сообщение 60823 не доставлено; 1/8 фактов окна; принятые 8 периодных фактов включают нерелевантное (6095, 6869, 7869, 7724, 8099, 8576, 5841). Corrective candidate после root cause.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R04`, Medium, **product finding**] C person: карточка 5 фактов / 0 связей / 0 известных лет; 12/12 2026; relevance 5/12=0.42; `mca_associations=0`, `mca_entity_canonical=0`. Corrective candidate после root cause.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R05`, Medium, **product finding**] E years: 2026-only 12/12; strict 1/12=0.08; периодный `kept=2` (оба 2026), `dropped_subject=14`; 2022–2025 в блоке отсутствуют; связи 0. Corrective candidate после root cause.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R06`, High, **metric gap → BACKLOG**) Метрика «выдуманные связи» = `not_applicable` (0 санкционированных связей); provenance `origin_status='unknown'` 8–12/12; `source_ids`/`tg_message_id` часто NULL; метрика не различает. Backlog, не product defect; переоценить при появлении типизированных связей/провенанса.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R07`, **proof limitation → RFL**) Паритет: асимметрия Builder (creative 0.4 vs plain 0.2) не воспроизведена (0.20/0.20, 0.40/0.40; plain strict выше); разница зависит от `memory_scope`/`period_replace_allowed`, реальный L1 неизвестен. Product-вывод не заявляется.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R08`, Critical, **proof limitation → RFL**) Vector leg не измерен: `compat_not_proven`, `vector_rows=0`, `knn_ms=None`, `MemoryManager.vec_available=false`; базовый vector-канал ушёл в FTS-fallback; снимок 2.58.225 предшествует embeddings failover/MSI фиксу 2.58.230. Блокирует VERIFIED; нужен свежий 2.58.236 + vec0.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R09`, Critical, **proof limitation → RFL**) L1 `memory_scope`/`response_act` недоступны (нет LLM-ключа); Writer payload/ответ и Telegram-ход не наблюдались; `auto`/`historical` — управляемый вход. Блокирует VERIFIED; нужен реальный L1/Writer.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R10`, Low, **snapshot mismatch**] Reviewer: 2.58.225 @ `1b7d43333`, 2 087 571 сообщение; Builder: 2.58.203 @ `c97c06e4`, 2 075 621; числа не like-for-like. Evidence note, не product action.
- [VMQ-MEM-07 / `BL-VMQ-MEM07-R11`, Low, **Builder matrix gap**] Матрица Builder: A1 9 строк, A1P/B/C 10, D 2023; Reviewer: 12 строк, D 2025; разные предикаты; Builder-артефакты не переисполнены на 2.58.225. Evidence note, не регрессия.

Следующий dependency-ready P0: `vmq-onto-01` / `VMQ-MEM` — переизмерить `VMQ-MEM-07`
на свежем снимке 2.58.236 с рабочим KNN (read-only; Reviewer + DevOps snapshot), затем
L1/Writer. Блокеры: свежий снимок (2.58.225 до 2.58.230 embeddings fix), harness с
`sqlite-vec`/`vec0`, LLM-доступ для L1/Writer, `VMQ-M2`/`O-04` не VERIFIED (release запрещён).
Corrective R-01/R-02/R-03 — только после root cause; не отдельный ready-slot.
Второй трек безопасен: `mod-acl-ux-01` M5A (queue 8; depends_on M0; 15 PENDING:
10 slice items + 5 additional; `MAC-EXP-01..07/09/10` VERIFIED; `EXP-FIX-08` в M5B),
файлы не пересекаются с `services/mca_retrieval_context.py` и ACL-сериализованными;
один writer в `services/mca_experience_jobs.py`, M5B одновременно не запускать.

## Дополнения 2026-11-23 (MOD-ACL-UX-01, M5A binding d1315bf86: 11 V / 3 R / 1 P)

Основание: `plans/features/mod-acl-ux-01/evidence/m5a/binding-2026-11-23.md`
(sha256 `e93b32a6529f188d5cbf309a60981150252682c206ed286a0cb95b000fcf6e7d`); карта
`requirements-map.json#binding_2026_11_23_m5a` / `counts_2026_11_23_m5a`; независимый review
`8238a33eb` (`evidence/m5a/review-r1.md`, sha256 `ef272f1e…`) — `APPROVED_FOR_RELEASE_PREPARATION`,
blocking=[]. Кандидат `d1315bf86` (код `de6472e1f`) на базе выкаченной 2.58.236 `e0cc93246`;
2.58.237 (code-only, ветка `release/mod-acl-m5a-2.58.237`) **не выкачен**. Срез M5A:
9 V / 0 R / 15 P → **20 V / 3 R / 1 P** из 24; карта 288 → **163 V / 27 R / 12 L / 86 P**.
Эпик не DONE. Все пункты ниже nonblocking для релиза 2.58.237, но R1-02/R1-03/R1-04 —
условия закрытия трёх REVIEW-строк; owner QA нет, Human Gate нет.

- [M5A-R1-01 / `MAC-S0-12`, Low, **edge/docstring**] `semantic_stage_report` при
  `llm_unavailable + deferred` и `semantic_selected == 0` возвращает `partial`, а не
  `unavailable`, хотя docstring/evidence обещают `unavailable`. Это не ложный `completed`
  (`partial` содержит `llm_unavailable`). Repro: `semantic_stage_report({SEMANTIC_RETRY_KEY:
  {"1": {"retry_at": 0}}}, {"semantic_llm_unavailable": 1, "semantic_selected": 0})`. Уточнить
  условие или docstring; релиз не блокирует.
- [M5A-R1-02 / `MAC-S7-392`, Medium, **telemetry gap → строка REVIEW**] `semantic_progress`
  (durable payload) отдаёт `stage_status`/`partial`/`partial_reasons`, но
  `services/experience_diagnostics.py::_learning_analytics` читает только `fresh_lag`
  (lag/pending/actionable/lag_seconds); `semantic_batches_run` есть в counters, но не в снимке.
  Закрытие строки: вывести поля в API либо явно принять durable payload как источник телеметрии.
  Файл входит в `write_scope` M5A.
- [M5A-R1-03 / `MAC-S15-06`, Low, **test gap → строка REVIEW**] `test_h` использует
  1 detector-detected, а не 3 verified кандидата из acceptance. Core cursor stall/resume доказан
  (cursor 0, partial/unavailable, resume после LLM). Закрытие строки: добавить точный сценарий
  «3 verified кандидата + LLM unavailable».
- [M5A-R1-04 / `MAC-S7-LIMIT-01`, Low, **assert gap → строка REVIEW**] Тест утверждает
  `proposed=0`/`lessons=0`, но не проверяет durable строки `mca_experience_feedback`/hypotheses;
  `semantic_candidates >= 2` — косвенный сигнал. Закрытие строки: assert durable-строк.
- [M5A-R1-05 / `MAC-S7-EDGE-01`, Info, **proof limitation**] NULL-ветка watermark проверена
  focused fake DB; остальные края (cap, distinct signals, LLM partial) — на реальном SQL.
  Evidence note, не дефект.
- [M5A-R1-06 / process, Info] Builder заявляет 299 related tests, независимый набор Reviewer —
  297 passed / 1 deselected (другой выбор 18 файлов). Падений нет, дефекта нет.
- [M5A-R1-07 / handoff, **closed**] Карта обновлена: `candidate_commit=d1315bf86`,
  `deployed_commit=e0cc93246`, 15 строк привязаны. Per-row артефакты (`mac-s7-392.md` и др.)
  отсутствуют; доказательство — совмещённые `m5a-2.58.236.md`/`m5a-2.58.236-rows.json`
  (ветка кандидата) плюс durable `review-r1.md` (master).

Следующий dependency-ready слот: delta review + выкат **2.58.237**, затем **M5B (`MAC-EXP-08`)**
от выкаченного tip (сериализация по `services/mca_experience_jobs.py`); параллельно безопасен
остаток M5A (3 REVIEW: `experience_diagnostics.py` + тест M5A). `vmq-onto-01` MEM-07 re-measure —
read-only, внешне заблокирован провайдером embeddings (`EMBED_API_FAILED`/KNN
`provider_unavailable`). M5C (21 PENDING, `depends_on M5A, M5B`) и M6 (28 PENDING,
`depends_on M4C, M5C`) заблокированы зависимостями. Это не новый эпик/очередь, не owner QA и
не основание останавливать очередь.

## Дополнения 2026-11-23 (MOD-ACL-UX-01, M5A deployed binding 2.58.237 @ f4040266)

Основание: `plans/features/mod-acl-ux-01/evidence/m5a/release-2.58.237/binding-2026-11-23.md`
(sha256 `4d5b005580e62342cd2bc557d4da5242efee9d0b1709d6c92c6a409fb2c1884b`); карта
`requirements-map.json#binding_2026_11_23_m5a_release` / `#counts_2026_11_23_m5a_release` /
`#m5a_2_58_237_release_gates_2026_11_23`. Выкачен **2.58.237 @ `f4040266`** (content `2c39abed2`,
bump `c7db72be0`, база/откат `e0cc93246`/2.58.236, ветка `release/mod-acl-m5a-2.58.237`);
delta review `0902e824c` `APPROVED_FOR_DEPLOY` на exact tip, blocking=[]; deploy evidence
`f25c2ffc3`. Product/test-байты равны row-level кандидату `d1315bf86` (service `3856351d…`,
тест `aacdba7b…`), diff — только `config/settings.py`, пины и release-evidence.

Production: identity `verified_deployed`, health 200 local+public, NRestarts 0, 1 процесс,
SQLite 48 / DDL 0, ACL 4/0/3/1 и `positive_writes=0`, backup keep=2, rollback не использован.
Semantic stage: job `a16f6c5d` completed 156 s, `semantic_stage_status=partial`,
reasons `["truncated","deferred"]`, `semantic_llm_unavailable=0`, batches_run=4,
throughput_rows=198, selected=405, extracted=18, candidates=9, truncated=3, retries=2,
fresh_rows=120, write_failures=0, chats_deferred=2; lag 2 047 082 → 2 046 940 (−142),
pending 9 620 → 9 472 (−148). **Полный `completed`-проход не наблюдался** — полное обучение
не заявляется.

Статусы не менялись: 11 VERIFIED получили deployed-byte и delta-review evidence; 3 REVIEW
(`MAC-S7-392`, `MAC-S15-06`, `MAC-S7-LIMIT-01`) и `MAC-M5-01` PENDING без повышения.
Срез M5A — 20 V / 3 R / 1 P из 24; карта 288 — **163 V / 27 R / 12 L / 86 P**; эпик не DONE.

- [M5A-DR-01 / **evidence, nonblocking**] Committed `manifest-dry-run.json` снят на `c7db72be0`
  (bump), не на финальном `f4040266`. Фактический dry-run на HEAD проходит, deploy записал
  actual manifest (`deployed_sha=f4040266`); docs-only refresh dry-run JSON желателен, rebuild не
  нужен.
- [M5A-DR-02 / **runbook robustness, nonblocking**] Runbook §3.3 использует candidate `d1315bf86`
  для `git diff --quiet`; на production этот коммит доступен только при fetch `feat/m5a-exp-fix`.
  Надёжнее `2c39abed2` (release content) или blob hash. Deployer может использовать `2c39abed2`.
- [M5A-DR-03 / **runbook clarity, nonblocking**] §4.4 должен проверять payload **после** нового
  experience.review job: старый payload 2.58.236 не содержит новых полей. Bounded live check
  2–3 проходов это покрывает; формулировку уточнить.
- [M5A-DR-04 / **test count, info**] Builder 299 related tests vs 297 у Reviewer на другом
  18-file set; падений нет — разный выбор файлов, не дефект.
- [M5A-DR-05 / **pre-existing, info**] 4 version-pin failures (`test_tool_coordinator_round1026`,
  `test_unified_image_request_round1026`) воспроизведены на базе `e0cc93246`; не регрессия
  кандидата.
- [M5A-DR-06 / **honesty**] 3 REVIEW и `MAC-M5-01` не выдаются за VERIFIED; whole-epic DONE нет;
  owner QA нет.
- [M5A-PROD-R01 / **RFL, nonblocking**] Наблюдался один новый post-deploy проход (156 s); 2–3
  прохода и полный `completed`-проход не достигнуты.
- [M5A-PROD-R02 / **RFL, nonblocking**] Stage partial из-за `truncated`+`deferred` (обрезка
  провайдера сохраняется); точная сверка `throughput_rows=198` против дельты курсоров 532 не
  выполнялась (fresh-полоса 120 и второй чат).
- [M5A-PROD-R03 / **RFL, nonblocking**] `worker_lost` не воспроизведён; durable counters при
  failed/worker_lost не проверены. Archive re-anchor не выполнен.
- [M5A-PROD-R04 / **row closing, nonblocking**] `MAC-S7-392` — stage-поля в
  `experience_diagnostics._learning_analytics` (`M5A-R1-02`); `MAC-S15-06` — сценарий «3 verified
  кандидата + LLM unavailable» (`M5A-R1-03`; на проде `llm_unavailable=0`, сценарий не
  наблюдался); `MAC-S7-LIMIT-01` — durable assert feedback/hypotheses (`M5A-R1-04`).

Следующий dependency-ready слот: **M5B (`MAC-EXP-08`)** от выкаченного `f4040266` (ветвиться от
релизного tip, не от `e0cc93246`: общий `services/mca_experience_jobs.py`, второй писатель
недопустим). Параллельно безопасен остаток M5A (3 REVIEW: `experience_diagnostics.py` + тест
M5A — файлы M5B не пересекают). `vmq-onto-01` MEM-07 re-measure — read-only, внешне заблокирован
провайдером embeddings (`EMBED_API_FAILED`/KNN `provider_unavailable`). M5C (21 PENDING,
`depends_on M5A, M5B`, native question) и M6 (28 PENDING, `depends_on M4C, M5C`) заблокированы
зависимостями. Это не новый эпик/очередь, не owner QA и не основание останавливать очередь.

## Дополнения 2026-11-23 (MOD-ACL-UX-01: M5A 3 REVIEW закрыты, M5B MAC-EXP-08 → REVIEW/RFL)

Основание: `plans/features/mod-acl-ux-01/evidence/binding-2026-11-23-m5a3-m5b.md`
(sha256 `d9613597d4cd483775daa0b6dc206cdec9a17a0547a6ce288e3fd562c599c335`); карта
`requirements-map.json#candidates_2026_11_23` / `#binding_2026_11_23_m5a3_m5b` /
`#counts_2026_11_23_m5a3_m5b` / `#gate_status.m5a3_m5b_2_58_237_candidate_gates_2026_11_23`.

M5A: независимый re-review `86dc3f32e` (`m5a/review-r2.md`, sha256 `0b28af49…`) —
`APPROVED_FOR_RELEASE_PREPARATION`, blocking=[]. Кандидат `19a4fabbc` (код `0907dbae6`, база
`f40402660`/2.58.237): `services/experience_diagnostics.py` +14 (API-витрина stage-полей),
тест +125, evidence +181; M5A 24 passed, focused 318/377, RED на базе, мутации M1–M4 убиты.
`MAC-S7-392`, `MAC-S15-06`, `MAC-S7-LIMIT-01` → **VERIFIED** (закрыты `M5A-R1-02/03/04`).

M5B: независимый re-review `e13249472` (`m5b/review-r2.md`, sha256 `2bd3a1cb…`) —
`APPROVED_FOR_RELEASE_PREPARATION`, blocking=[]. Кандидат `697a28f9e` (tip `a8a3d75a2`,
parent_reviewed `4b79360c7`, база `f40402660`): P3 preference gate +
defense-in-depth в validate/activate (+29 строк), новый тест +382. RED на `4b79360c7` —
3 failed/1 passed; мутации gate/defense убиты; 11 M5B / 66 M2+M5A+M5B / 309 related.
`M5B-R1-F01` и N01–N04 **CLOSED**, `N05` **OPEN**. `MAC-EXP-08` → **REVIEW/RFL**, не VERIFIED:
`live_required=true` (preprod), реальная пара GLOBAL OFF + CHAT ON / GLOBAL ON + CHAT OFF
на production не измерялась.

Счётчики: 163/27/12/86 → **166 V / 25 R / 12 L / 85 P**; M5A **23 V / 0 R / 1 P** из 24;
M5B 0 V / 1 R / 0 P. `MAC-M5-01` остаётся PENDING (M5C + native question); эпик не DONE.
Combined code-only **2.58.238** (`release/mod-acl-m5a3-m5b-2.58.238`, tip `f5567fccd`, DDL 0)
собран, но не отревьюен и не выкачен — привязка остаётся candidate-bound.

- [M5A-R2-01 / Low, **legacy payload**] Для payload без `semantic_progress` API отдаёт
  `stage_status="unknown"` (честно), но `partial=False` / `semantic_batches_run=0` — это default
  отсутствующих данных, а не факт. Текущий durable payload покрыт тестом; не блокирует.
- [M5A-R2-02 / Info, **test count**] Builder 356 focused vs Reviewer 318 (20 файлов) / 377
  (23 файла); разный выбор файлов, падений нет.
- [M5A-R2-03 / Info, **pre-existing**] `test_deep_sleep_not_mixed_with_lessons` падает и на базе;
  файл/код кандидатом не менялись.
- [M5A-R2-04 / **release**] Включать M5A 3 REVIEW в 2.58.238 (combined с M5B); не ждать M5B для
  верификации строк и не создавать дублирующий релизный поезд.
- [M5B-R1-N05 / Low, **evidence hygiene**] `evidence/m5b/mac-exp-08.md` хранится с CRLF;
  `git diff --check f40402660..a8a3d75a2` = exit 2 (только этот файл). Продуктового влияния нет;
  нормализовать при сборке релиза или принять как evidence-гигиену. Проверено PM независимо.
- [M5B live / **RFL, blocking VERIFIED**] Реальная пара GLOBAL OFF + CHAT ON / GLOBAL ON + CHAT OFF
  (тик, job, данные, effective-state) на production не измерялась — единственная причина, почему
  `MAC-EXP-08` не VERIFIED. Предложенная Builder'ом `live`-запись не принята: измерения нет.
- [M5B consumer gate / **RFL**] Гейт для уже существующих OFF-уроков в retrieval — `MAC-M2-01`
  PENDING, вне write scope M5B; в M5B не менялся.

Следующий dependency-ready слот: delta review + выкат **2.58.238** (Reviewer/DevOps), затем
**M5C** — bounded read-only production-proof (60–90 мин) + **native question `MAC-AMD-01`**:
единственный оставшийся срез M5, блокер `MAC-M5-01` и M6. M5B live preprod логично снять в том же
ограниченном read-only сеансе (те же курсоры/тик/effective-state) — это закрывает `MAC-EXP-08`
до VERIFIED без отдельного поезда. `vmq-onto-01` MEM-07 re-measure — read-only, внешне заблокирован
провайдером embeddings. M6 (`depends_on M4C, M5C`, 28 PENDING) начинается только после M5C.
Owner QA не назначается; Human Gate — только реальный вопрос `MAC-AMD-01`.

## Дополнения 2026-11-23 (MOD-ACL-UX-01: 2.58.238 deployed + MAC-AMD-01 отвечен)

Основание: `plans/features/mod-acl-ux-01/evidence/binding-2026-11-23-2.58.238.md`
(sha256 `086d0578fe786d4f3813afd866f7caca47e63805afc36586013a61c763118d94`); карта
`requirements-map.json#binding_2026_11_23_2_58_238` / `#counts_2026_11_23_2_58_238` /
`#question_mac_amd_01_2026_11_09` / `#gate_status.release_2_58_238_gates_2026_11_23`.

Выкачен **2.58.238 @ `b81ec52aa`** (content `f5567fccd`, bump `7a36f4fc8`, база/откат
`f40402660`/2.58.237; release tip `e64e837f0` — docs-only, не выкачен). Delta re-review
`3ab200d1c` `APPROVED_FOR_DEPLOY` на exact SHA, identity blocker `M5A-DR-238-01` CLOSED;
deploy evidence `04e5427df`. Product-байты равны кандидатам `19a4fabbc` (M5A) и `697a28f9e` (M5B).

Production: identity `verified_deployed`, health 200, NRestarts 0, 1 процесс, SQLite 48 / DDL 0,
ACL 4/0/3/1 и `positive_writes=0`, `positive_settings_writes=false`, backup keep=2.
Semantic stage: job `088d53d0` 307 s, `partial`, reasons `["parse_invalid","deferred"]`,
batches=16, throughput=1864, selected=1790, extracted=175, candidates=95, truncated=2/retries=2,
llm_unavailable=0, write_failures=0; lag 2 043 637 → 2 041 784 (−1853), pending 6 181 → 4 317.
`completed`-стадии не было — полное обучение не заявляется.

Счётчики: 166/25/12/85 → **171 V / 25 R / 12 L / 80 P**; M5A 23/0/1; M5B 0/1/0; M5C 5/0/16.
Дельта +5 VERIFIED / −5 PENDING — только закрытие gate-строк по owner decision 2026-11-09.
`MAC-M5-01` PENDING, эпик не DONE.

- [MAC-AMD-01 / **ANSWERED_FROZEN_2026_11_09**] Native question §7.4 был вызван и отвечен
  владельцем 2026-11-09 (`plans/owner_inputs/2026-11-09-lesson-strategy-human-gate.md`,
  sha256 `e1101272…`): выбран вариант «Проверяемые смысловые уроки» с уточнениями (порог 2
  независимых наблюдения для повторяющихся локальных паттернов, 1 для явных просьб и достоверных
  технических ошибок; структурированный контракт; detect/store/confirm/apply разделены). Контракт
  `lesson-strategy-contract.md` (sha256 `cae09280…`) — **FROZEN «реализация без нового Human Gate»**.
  Реализовано в M5L (`MAC-LSN-01…06` VERIFIED). Повторный вопрос запрещён постоянным правилом;
  новых owner-гейтов не создаётся.
- [M5A-DR-238-02 / Low, **docs-only**] В `assembly.md` строка 40 всё ещё говорит «`d455d9025` —
  parent `697a28f9e`»; фактическая цепочка `4b79360c7` → `d455d9025` → `697a28f9e` → `a8a3d75a2`.
  Product/identity не затронуты; исправить docs-only.
- [M5A-DR-238-03 / **addressed**] N05: `evidence/m5b/mac-exp-08.md` нормализован CRLF→LF
  docs-only; product equality exit 0.
- [M5A-DR-238-04 / Info, **test count**] Reviewer 310 related vs assembly 312 — разный выбор
  18 файлов; падений нет.
- [M5A-DR-238-05 / Info, **pre-existing**] 4 version-pin failures (те же node IDs на базе
  `f40402660`), не регрессия кандидата.
- [M5A-DR-238-06 / **honesty**] `MAC-EXP-08` REVIEW/RFL, live preprod pair не выполнялась;
  `MAC-M5-01` PENDING (M5C); whole-M5 не DONE; owner QA нет.
- [M5A-DR-238-07 / **addressed**] Runbook §3.3 использует release content `f5567fccd` +
  product-equality diff вместо обязательного candidate-коммита.
- [M5A-PROD-238-R01 / **RFL, nonblocking**] Один новый post-deploy проход (307 s); 2–3 прохода
  не достигнуты, `completed`-стадии в окне не было.
- [M5A-PROD-238-R02 / **RFL, nonblocking**] Stage partial из-за `parse_invalid` (ответ LLM не
  разобрался) и `deferred` (отложенные чаты); разбор конкретных причин — в M5C proof.
- [M5A-PROD-238-R03 / **RFL, nonblocking**] `worker_lost` не воспроизведён; durable counters на
  failed/worker_lost не проверены; archive re-anchor не выполнен.
- [M5B pair / **RFL, blocking VERIFIED**] На проде нет ни одного чата с явным OFF
  (`chat_override_present=false`, GLOBAL ON), поэтому пара GLOBAL OFF+CHAT ON / GLOBAL ON+CHAT OFF
  не упражнялась; `off_chat_suppression_verified=false`. Нужен чат с OFF без settings writes или
  разрешённая запись настроек — иначе `MAC-EXP-08` остаётся REVIEW.
- [M5A-PROD-238-R04 / Info] `traceback=1` в journal — `services/initiative_observer.py`,
  pre-existing и вне diff релиза.

Следующий dependency-ready слот: **M5C bounded read-only production-proof** (60–90 мин) и его
краткий отчёт — единственный оставшийся блокер `MAC-M5-01` и M6. Scope: deployed_sha/effective/
scheduler/last tick (404), 2–3 последних job + курсоры (405, 451), воронка и причины `proposed=0`
(406, 407), один возврат урока в Writer + негативный случай (408), capacity/backlog trend (452),
candidate→validated→active и OFF/GLOBAL-пары (453–455), read-only гигиена и формат отчёта
(15-1-07, PROD-02/03), агрегат AC-17 и S7-456. Native question **не нужен** (отвечен 09.11).
M5B live-пара — только при появлении чата с явным OFF без записи настроек. VMQ MEM-07 re-measure
ждёт провайдера embeddings; M6 (`depends_on M4C, M5C`, 28 PENDING) — после M5C. Owner QA нет.

## Дополнения 2026-11-23 (MOD-ACL-UX-01: M5C bounded read-only proof 2.58.238)

Основание: `plans/features/mod-acl-ux-01/evidence/m5c/binding-2026-11-23.md`
(sha256 `38b84c4ba9f2d4d624acb4d24e90ebc5a501025d4df3d3f4244d97f475aad83a`); карта
`requirements-map.json#binding_2026_11_23_m5c` / `#counts_2026_11_23_m5c` /
`#gate_status.m5c_2_58_238_proof_gates_2026_11_23`.

Proof `9abd8731a` на deployed `b81ec52aa`/2.58.238: окно 05:13:37–05:39:38Z (26 мин), read-only
(`settings/acl/product writes=0`, `llm_calls=0`, `personal_content_dumped=false`), 2 SSH.
Независимое ревью `2ad7812e8` — `APPROVED_FOR_BINDING`, blocking=[].

Наблюдено: scheduler `_tick_experience_review` (interval 15:00, last tick 05:39:31Z), GLOBAL
`true`, cadence daily, override нет; 3 job подряд (`088d53d0` 307 s, `3612cea9` 628 s,
`c990ef73` 274 s) с монотонными курсорами и `CONTINUITY drops={}`; lag 2 041 784→2 038 591
(−3 193), pending 4 317→1 110 (−3 207); 57 job/24 ч, throughput 10 517, proposed/validated/
activated 381, catch-up 39, write_failures 0; воронка episodes 4 078 / feedback 3 286 /
lessons 2 228 (candidate 1) / applications 0; 128 активаций, единственный candidate с 1
источником не активирован; `no_evidence=119`, hearsay 285, low_confidence 139.

Счётчики: 171/25/12/80 → **181 V / 31 R / 12 L / 64 P**; M5A 23/0/1; M5B 0/1/0;
M5C **15/6/0** из 21. `MAC-M5-01` PENDING; **M6 закрыт** (`depends_on [M4C, M5C]`).

- [M5C-R1-01 / `MAC-S7-407`, Low, **evidence → REVIEW**] Причины нуля есть (`no_evidence=119`
  и semantic-reasons), но не выведены точный id единственного `proposed=0` job, all-time counts
  (в JSON только 24 ч) и per-rule independent grounds. Закрытие: вывести id, all-time срез и
  распределение независимых оснований.
- [M5C-R1-02 / `MAC-S7-408`, Medium, **live gap → REVIEW**] Маршрут `evidence_bundle.lessons →
  render_lessons_block → system_prompt → record_applications` доказан кодом и read-only render
  (3 урока/490 символов/`<Verified_Lessons>`), candidate исключён; но `mca_lesson_applications=0`
  — живого Writer-применения нет.
- [M5C-R1-03 / `MAC-S7-451`, Low, **write-dependent → REVIEW**] 3 job без reset и `CONTINUITY
  drops={}` доказаны; рестарт и отказ записи кандидата не проверялись.
- [M5C-R1-04 / `MAC-S7-454`, Medium, **settings-write → REVIEW**] OFF/GLOBAL-пара и env stop не
  наблюдаемы без записи настроек (per-chat override отсутствует, GLOBAL ON).
- [M5C-R1-05 / `MAC-S15-1-07`, Low, **live CRUD → REVIEW**] Read-only гигиена подтверждена
  (mode=ro+query_only, без текстов), live CRUD/delivery в тестовом чате не выполнялись.
- [M5C-R1-06 / `MAC-AC-17`, Medium, **aggregate → REVIEW**] checkpoint/pending/backlog/hot-ON/
  candidate→retrieval/нули подтверждены; write failure, restart, live Writer, OFF-пара — RFL.
- [M5C-PROD / **VERIFIED**] `MAC-S7-PROD-01/02/03`: 26 мин (< 60–90), один краткий отчёт
  (md+json), мини-таблицы и списки «исправлено/блокирует/развилка» со ссылками на код/SQL.
- [M5C-456 / **VERIFIED по owner decision**] `MAC-S7-456`: bounded проверка выполнена, native
  question отвечен 2026-11-09 (`e1101272…`, контракт FROZEN). Reviewer строку в §6 не
  перечислил — PM привязал по proof §11 + owner decision; оговорка: ответ получен раньше
  проверки, секвенция перекрыта решением владельца.
- [M5C-APPROVAL / Low, **known gap**] 4 owner-decision строки (`MAC-AMD-01`, `01B`, `01C`,
  `MAC-S13-Q-01`) не имеют независимого Reviewer approval: deploy-гейт M5C даёт 41 ошибку
  против 37 в release (release approval не требует). Owner decision самодостаточен для
  VERIFIED, но при следующем ревью closure стоит подтвердить отдельной записью.
- [M6 gate / **blocked**] M6 не открывается: M5C имеет 6 REVIEW/RFL, `MAC-M5-01` PENDING,
  accepted-RFL решения нет. `MAC-EXP-08` (M5B) остаётся REVIEW/RFL.
- [RFL / nonblocking] `applications=0` (live Writer не наблюдался); точный id zero-proposed job;
  распределение `independent_sources`; 21 `llm_unavailable`/24 ч (внешний провайдер);
  2–5 тыс. входящих/сутки отдельно не измерены.

Следующий dependency-ready слот: **контролируемый M5C write-dependency тест** — тестовый чат с
явным OFF, рестарт, отказ записи кандидата, один реальный Writer-вызов, live CRUD/delivery и
**rollback**; закрывает 6 REVIEW-строк и открывает M6. Риски: изменение поведения живого чата
(даже тестового) → обязательный rollback и проверка effective-state; окно рестарта; внешний LLM
(21 unavailable/24 ч) может сорвать live Writer; публикация в реальный чат запрещена.
Блокеры: нет готового чата с явным OFF и окно DevOps; нового Human Gate не требуется (owner
decision 2026-11-09 + PET_PROJECT: агенты выполняют проверки сами).

Безопасная параллельная полоса: **VMQ-ONTO-01 MEM-07 re-measure** — read-only, не пересекается
с M5C; провайдер embeddings мог восстановиться после `2026-11-23T00:05Z`; блокер — фактическая
доступность провайдера и KNN-совместимость. M5B live-пара снимается в том же write-тесте.

## Дополнения 2026-11-23 (VMQ-ONTO-01: root cause MEM-02/03/04, corrective mapping)

Основание: `plans/features/vmq-onto-01/evidence/vmq-mem/binding-root-cause-2026-11-23.md`
(sha256 `8b6fa389da6b3acfdf3c50b55d9858dcfa3d61925a43ce0013618ade83cede1c`); root-cause
`root-cause-mem02-03-2026-11-23.md` (sha256 `6ffae4fa…`, коммит `0e84f545a`); карта
`#root_cause_2026_11_23_mem02_03`, `#corrective_slice_2026_11_23`,
`#counts_2026_11_23_vmq_mem_rc`, `#gates_2026_11_23_vmq_rc`.

Read-only root cause на deployed 2.58.238 / snapshot 2.58.225 установил стабильные причины:
RC-B1 (фасад `list_stories_for_retrieval` cap 200 вытесняет legacy → 3/14), RC-B2 (production
`<Old_Episode>` не запрашивает episode-канал и не принимает episode-anchor), RC-D1 (у 60823 нет
`graph_fact`), RC-D2 (append `limit//5=2`, message-кандидаты выбрасываются), RC-D3 (`order="time"`
+ `LIMIT 8` для explicit year), RC-D4 (год/предлоги в content-FTS), RC-A2 (`шизах` не стеммится до
`шиз`: 2 против 103), RC-C1 (598/611 subject_ref помечены `world_knowledge`), RC-C2 (persona-card
без годов/источников, links по точному имени), RC-E1 (порог 2 режет Диану, append 2), RC-E2
(relations не запрашивались). Degraded: RC-B3 и base-2026 (vector-нога недоступна).

Строки: `VMQ-MEM-02` PENDING → **REVIEW** (причина пробела трейса доказана, трейс не создан);
`VMQ-MEM-03` **REVIEW** (метрики объяснены, close-out/пересчёт нет); `VMQ-MEM-04` READY_FOR_LIVE →
**REVIEW** (честная коррекция: паритет не достигается до corrective; acceptance не менялся,
восстановление — после corrective + пересчёта матрицы + Reviewer close-out).
Счёт VMQ: 16 / 10 / 7 / 37 → **16 V / 12 R / 6 L / 36 P** из 70; VMQ-MEM 3/5/0/0.
Гейты: plan `0`; review/deploy/release VMQ-MEM на `f68e7631d` — 6/8/7 (историческая бухгалтерия:
разные поколения строк, `VMQ-M2`/`O-04` не VERIFIED, deployed≠candidate).

- [RC-B1 / P0, **episode selection**] Фасад теряет legacy при cap 200: 8 (2022/нач. 2023) имеет
  198 новых историй новее. Fix — не терять legacy (отдельный проход/приоритет/pagination), scoring
  не менять. Тест `test_vmq_mem_rc1_episode_facade.py` на 213+14.
- [RC-B2 / P0-P1, **production path**] `<Old_Episode>` не запрашивает episode-канал; story→message
  bridge отсутствует. Fix в RC7 (после RC1/RC2): episode refs → source message anchors либо честно
  убрать обещание episode из docstring.
- [RC-D1 / P1, **producer gap**] У 60823 нет `graph_fact` — fact-канал физически не может его
  доставить; это extraction/provenance, не ранжирование. В corrective не входит (вне retrieval
  scope); фиксируется как известное ограничение D-кейса.
- [RC-D2 / P1, **budget**] Append `limit//5=2` + выбрасывание message-кандидатов. Fix в RC3
  (adaptive period slots / message→anchor), один писатель с RC2.
- [RC-D3 / P1, **sampling**] `order="time"`+`LIMIT 8` для explicit year. Fix в RC2: узкий
  content-match (без `2025`/`году`/предлогов) + rank либо time-window sampling.
- [RC-D4 / P1, **FTS noise**] Год и предлоги остаются content-токенами. Fix в RC4 (аддитивный
  режим `build_fts_query`), default `prefix_or` не менять.
- [RC-A1 / P1, **policy/L1**] `auto` + `query_marker` не разрешает period replace. В corrective не
  входит: это L1/политика, RFL-2 (L1 не наблюдался).
- [RC-A2 / P1, **morphology**] `шизах` не стеммится до `шиз` (min stem 4). Fix в RC4: аддитивный
  3-символьный FTS-вариант только в retrieval; subject threshold не менять.
- [RC-C1 / P1, **provenance**] 598/611 персональных subject_ref помечены `world_knowledge` и всегда
  исключаются. Fix в RC5 (`summary_memory`), card/profile читает их с явной меткой.
- [RC-C2/RC-E2 / P2, **metadata/measurement**] Persona-card без годов/источников; links по точному
  имени; relations не запрашивались. Fix в RC6 + отдельный alias-canon замер; 0 links не считать
  product defect без alias-пробы.
- [RC-E1 / P2, **selection**] Пул 2026-тяжёлый, старые строки делят только `диан` (1) и режутся
  порогом 2. Fix в RC6: subject-scoped allowance, общий порог не ослаблять.
- [RC-B3/base-2026 / **degraded, RFL**] OR по `с` (19 823) и сортировка по weight наблюдаются только
  при недоступной vector-ноге; сертифицировать после рабочего KNN.
- [Corrective order / **plan**] `RC1 → RC2+RC3 → RC4 → RC5 → RC6 → RC7`; один писатель на файл;
  `mca_episodes.py` — VMQ-M1, `mca_retrieval_context.py` — VMQ-MEM, `direct_chat_service.py` и
  `database.py` — VMQ-M2; RC4 и RC5 не параллельны; новый узел в `slice-graph.json` не добавлялся.
- [Tests / **plan**] 7 новых `tests/test_vmq_mem_rc1…rc7_*.py`;
  `tests/test_memory_multi_formulation_parity.py` пока не существует — приёмочный harness MEM-04,
  не unit-тест; `test_mca05_episodes_stories_round1027.py`,
  `test_mca07_retrieval_context_round1027.py`, `test_bot_persona.py` — должны остаться зелёными.

Блокеры: vector leg (`compat_not_proven`, `vector_rows=0`), L1/Writer не наблюдались, snapshot
2.58.225 предшествует 2.58.230 embeddings fix, нет Reviewer close-out MEM-03 и `parity-report.md`
MEM-04. Второй трек: VMQ RC1 (`mca_episodes.py`) безопасен параллельно (не пересекается с mod-acl
M5C/M6); M5C write-тест заблокирован отсутствием тестового чата с OFF; M6 закрыт; VMQ re-measure
`61281b076` — провайдер недоступен (26 `EMBED_API_FAILED`). Кода corrective нет; whole-VMQ не DONE;
owner QA нет.

## Дополнения 2026-11-23 (VMQ-MEM-RC1 B1: инкремент привязан, B не закрыт)

Основание: `plans/features/vmq-onto-01/evidence/vmq-mem/rc1/binding-2026-11-23.md`
(sha256 `03752c5bea8c920e9cd51007da4520a7aa87c491819b1faea48c023cd53e19ee`); re-review
`de7dcc838` (`rc1/review-r2.md`, sha256 `2372dffa…`) — `APPROVED_FOR_RELEASE_PREPARATION`,
`RC1-R1-01` CLOSED; контракт `08851280e`. Кандидат **`a5fee8c7d`** (parent `a0858eea4`, база
`b81ec52aa`/2.58.238, ветка `fix/vmq-mem-rc1-facade`). Карта:
`#binding_2026_11_23_vmq_mem_rc1`, `#counts_2026_11_23_vmq_mem_rc1`,
`#gates_2026_11_23_vmq_mem_rc1`, обновлённый `#corrective_slice_2026_11_23`.

Флаги: `rc1_bound=true`, `RC1-R1-01=CLOSED`, `b_closure=false`, `whole_vmq_verified=false`,
`rows_verified_added=0`. Счётчики **не менялись**: 16 V / 12 R / 6 L / 36 P из 70;
`VMQ-MEM-02/03/04` остаются REVIEW.

- [RC1 / **increment bound**] `services/mca_episodes.py` +2 (r1→r2): legacy SQL
  `NOT EXISTS (… mca_story_redirects …)` до `ORDER BY/LIMIT`; post-filter оставлен defensive
  no-op; mapped/excluded/rejected/id-dupes/sort/output/scoring не менялись. Base→candidate:
  +46/−22 service, +304 новый тест, 6 evidence; DDL/ACL/UI/embedding нет.
- [RC1 edge / **verified**] legacy>limit+redirect → 200 legacy 1005..1204, new 0 (старое поведение
  199+1, RED-тест на parent падает); id-dupe → legacy wins, одна строка; output ≤200;
  legacy<limit → new добирает остаток.
- [RC1 tests / **verified**] focused **10 passed**, affected **162 passed**; `py_compile` 0;
  `diff --check a0858eea4..a5fee8c7d` 0.
- [RC1 snapshot / **read-only**] before 200/192/legacy 9..16 → after 200/188/legacy 5..16;
  rejected 3/4 отсутствуют; локальная реплика алгоритма, не live 2.58.238.
- [RC1-B-01 / Low, **evidence hygiene**] `git diff --check b81ec52aa..a5fee8c7d` = exit 2:
  trailing whitespace в `rc1/red.txt`, `rc1/snapshot-before-after.json`, `rc1/tests.txt`.
  Product/тест чистые; нормализовать при следующем evidence-коммите. Не блокирует.
- [B closure / **false**] RC1 — pool-level only: downstream `_episode_candidates` top_k/scoring не
  менялся, 3/14 может сохраняться; `<Old_Episode>` episode-канал и legacy message-refs 5..16 — RC7.
  B не закрыт, `VMQ-MEM-02/03/04` не повышены, VERIFIED не добавлен.
- [RFL / **nonblocking**] vector leg (`compat_not_proven`, `vector_rows=0`); L1/Writer/latency не
  наблюдались; snapshot 2.58.225 vs deployed 2.58.238; snapshot probe — не live-прогон.
- [RC2+RC3 mapping / **corrected**] Контракт §4.1 поправляет прежний PM-маппинг: RC2 требует
  `services/mca_retrieval_context.py` (аддитивное поле `RetrievalRequest`) в дополнение к
  `services/database.py` и `services/direct_chat_service.py`; один писатель владеет обоими файлами,
  второй retrieval-путь запрещён. Карта обновлена.
- [Gates / **unchanged**] plan `0`; review/deploy/release `VMQ-MEM` на `f68e7631d` — 6/8/7, те же,
  что до привязки инкремента: статусы строк не менялись, RC1 — slice-уровневое evidence.
  Краснота — историческая бухгалтерия (разные поколения, `VMQ-M2`/`O-04` не VERIFIED, deployed≠candidate).

Следующий слот: **RC2+RC3** (Builder active) — explicit-year message rank + base/slots; файлы
`mca_retrieval_context.py`, `database.py`, `direct_chat_service.py`; тесты
`tests/test_vmq_mem_rc2_message_rank.py`, `tests/test_vmq_mem_rc3_period_slots.py`. Блокеры:
vector leg, L1/Writer, snapshot age. Параллельно безопасно только при одном писателе на
`mca_retrieval_context.py`+`direct_chat_service.py`; M5C write-тест заблокирован (нет тестового
чата с явным OFF + settings writes/rollback), M6 закрыт (M5C 6 REVIEW/RFL, `MAC-M5-01` PENDING).
Whole-VMQ не DONE; owner QA нет.

## Дополнения 2026-11-23 (VMQ-MEM-RC2+RC3 D3+D2: инкремент привязан, B/D не закрыты)

Основание: `plans/features/vmq-onto-01/evidence/vmq-mem/rc2-rc3/binding-2026-11-23.md`
(sha256 `319d7e5f5b5f75bdcffb873ba358ea9034b836b1c8a5b73c659d6e469ab6e4f6`); независимое ревью
`cf445aef7` (`rc2-rc3/review-r1.md`, sha256 `c6960ffc…`) — `APPROVED_FOR_RELEASE_PREPARATION`,
blocking=[]; контракт `08851280e`. Кандидат **`3d33b15f9`** (база `b81ec52aa`/2.58.238, ветка
`fix/vmq-mem-rc2-rc3`). Карта: `#binding_2026_11_23_vmq_mem_rc2_rc3`,
`#counts_2026_11_23_vmq_mem_rc2_rc3`, `#gates_2026_11_23_vmq_mem_rc2_rc3`, обновлённый
`#corrective_slice_2026_11_23`.

Флаги: `rc2_rc3_bound=true`, `b_closure=false`, `d_closure=false`, `whole_vmq_verified=false`,
`rows_verified_added=0`. Счётчики **не менялись**: 16 V / 12 R / 6 L / 36 P из 70;
`VMQ-MEM-02/03/04` остаются REVIEW.

- [RC2 (D3) / **verified on snapshot**] Старый `order="time"`: 60823 отсутствует в top8, 2556.5 ms,
  декабрь 2025 выбран. Новый rank: **позиция 2**, top8/top16 true, только 2025, 101.9/105.5/102.6 ms
  (committed 99.7/99.8/101.7). Декабрь не вытесняет; 2024/2026 исключены; узкий content-match без
  года/предлогов; `lexical_window_rank` аддитивен (default — старый путь).
- [RC3 (D2) / **verified on snapshot**] Explicit 2025 → **12/12 2025**, `base_out_of_year_dropped`
  10/10, `breadth_cap` 10, `period_message_candidates` 12 (`fact_only_consumer`). Current state →
  12/12 2026, breadth 2, candidates 16, period fill нет. Capacity = `limit − base_target_rows`,
  не годовая квота; `_RAG_PERIOD_SLOT_DIV` не менялся; honest S7 fallback (`base_year_fallback=1`)
  — единственный путь с out-of-year, явно помечен; threshold не ослаблен.
- [RC2+RC3 scope / **verified**] `mca_retrieval_context.py` +168/−8, `direct_chat_service.py`
  +106/−7, `database.py` +47; 2 новых теста +109/+129; 7 evidence. `mca_episodes.py`/RC1 не
  тронуты; DDL/ACL/UI/embedding нет; карта/progress/workflow не менялись.
- [Tests / **verified**] focused 4 passed; suite **408 passed** (11 файлов; warning 7 leaked
  aiosqlite — hygiene, не падение); `py_compile` 0; `diff --check` product/test 0; мутации M1–M5
  убиты в disposable worktree.
- [RC23-NB-01 / Low, **telemetry**] `base_year_fallback=1` остаётся, когда period-строки заменили
  пустой base; доставленные строки и capacity корректны.
- [RC23-NB-02 / Low, **semantics**] `history_sample` override: `lexical_window_rank`/
  `year_window_order` остаются после pop `year_window`; возможная telemetry-несогласованность для
  P0-HA + explicit year; второго поиска нет.
- [RC23-NB-03 / Info, **docs**] `implementation.md` 1434 ms vs `rc3-snapshot.json` 1543.6 ms.
- [RC23-B-01 / Low, **evidence hygiene**] Независимый `git diff --check b81ec52aa..3d33b15f9` =
  exit 2: trailing whitespace в `rc2-snapshot.json`, `rc3-snapshot.json`, `tests.txt`; product/test
  чистые. Review §4 сообщает 0 — вероятно, локальный diff без диапазона. Нормализовать при
  следующем evidence-коммите; не блокирует.
- [B/D closure / **false**] Цель D 60823 доставлена как message-anchor через RC2 `<Old_Episode>`,
  а не как `graph_fact` (RC-D1 producer gap вне retrieval). B closure нет: `<Old_Episode>`
  episode-канал и legacy bridge — RC7. `VMQ-MEM-02/03/04` не повышены.
- [RFL / **nonblocking**] vector leg (`compat_not_proven`); L1/Writer/Telegram не наблюдались;
  snapshot 2.58.225 vs deployed 2.58.238 + 2.58.230 embeddings fix; `candidate_cap=128`/квартал —
  bounded sampling; `operative early return` обходит explicit-year filter;
  `search_messages_fts_ranked_window` → `[]` при ошибке; production Writer latency не измерена.
- [Gates / **unchanged**] plan `0`; review/deploy/release `VMQ-MEM` на `f68e7631d` — 6/8/7, те же,
  что до привязки: статусы строк не менялись.

Следующий слот: **RC4 (A2, D4)** — Builder running; файлы `text_morphology.py`,
`mca_retrieval_context.py`, `summary_memory.py`; тест `tests/test_vmq_mem_rc4_short_stem.py`.
Последовательность после RC4: `RC5a` (producer-only; 598 existing — RC5b вне RC1–RC7) → `RC6a`
(persona-card metadata/alias; E1 исключён) → `RC7` (narrowed story→episode→message bridge без DDL).
Блокеры: vector leg, L1/Writer, snapshot age. Параллельно — только при одном писателе; M5C
write-тест заблокирован (нет тестового чата с явным OFF + settings writes/rollback), M6 закрыт
(M5C 6 REVIEW/RFL, `MAC-M5-01` PENDING). Whole-VMQ не DONE; owner QA нет.

## Дополнения 2026-11-23 (VMQ-MEM-RC4 A2+D4: инкремент привязан, B/D не закрыты)

Основание: `plans/features/vmq-onto-01/evidence/vmq-mem/rc4/binding-2026-11-23.md`
(sha256 `fb7f3787f551dc9f0dbb9dedc09f2c439534a7b601a634f4b38174c917851005`); независимое
re-review `ddbd76f05` (`rc4/review-r2.md`, sha256 `da807fac…`) — `APPROVED_FOR_RELEASE_PREPARATION`,
`RC4-R1-01` CLOSED; контракт `08851280e`. Кандидат **`385e9b0916`** (parent `5015c5555`, база
`3d33b15f9`, ветка `fix/vmq-mem-rc4`). Карта: `#binding_2026_11_23_vmq_mem_rc4`,
`#counts_2026_11_23_vmq_mem_rc4`, `#gates_2026_11_23_vmq_mem_rc4`, обновлённый
`#corrective_slice_2026_11_23`.

Флаги: `rc4_bound=true`, `rc4_r1_01=CLOSED`, `b_closure=false`, `d_closure=false`,
`whole_vmq_verified=false`, `rows_verified_added=0`. Счётчики **не менялись**: 16 V / 12 R / 6 L /
36 P из 70; `VMQ-MEM-02/03/04` остаются REVIEW.

- [RC4-R1-01 / **CLOSED**] В `period_subject_stems` stopwords обрабатываются только нормальным
  стемом (`len>=4`) до short-normalization; short — content-only. Контрпример `что было для меня?`:
  parent принимает оба факта через stems `{был, для, мен, что}`; кандидат — только совпадающий
  (`{был, меня}`, dropped=1); тест падает на parent (`assert 'мен' not in stems`).
- [A2 / **verified on snapshot**] `шизах` **2→103**; `shared>=2` pool32 **1→4**, pool64 **1→5**;
  accepted 2024:1 + 2026:3; E-контроль: `годы/чата` остаются normal stems, `год/чат` short нет,
  `как/для/что` short не становятся.
- [D4 / **verified unchanged**] explicit **32/32 2025**, 2024/2026 отсутствуют; `2025`/`году`
  удалены из content-FTS; content-токены сохранены; current-state/no-year и S7 green.
- [Scope / **verified**] `mca_retrieval_context.py` +72/−27, `summary_memory.py` +9/−2,
  `text_morphology.py` +27; тесты +131 и +10/−8; 6 evidence. R1→R2: service **+8**, тест +19 —
  только stopword fix. Threshold 2 и условие soft-fallback не менялись; DDL/ACL/UI/embedding нет.
- [Tests / **verified**] focused **6 passed**, RC4+slice_d **47 passed**, suite **699 passed**;
  `py_compile` 0; `diff --check` R1-диапазона 0; RED на parent воспроизведён независимо.
- [Contract decision / **accepted**] **4/5 one-normalization** принят; 5/7 не требуется — он считал
  бы normal+short варианты одного слова дважды; threshold не обходится.
- [RC4-NB-01 / Info, **evidence accuracy**] `rc4_probe.py` old baseline использует новую
  fact-normalization со старыми query-stems; `shared_ge_2` остаётся 1, вывод A2 не меняется.
- [RC4-NB-02 / Low, **test hygiene**] 25 leaked aiosqlite connection warning; 699 passed.
- [RC4-B-01 / Low, **evidence hygiene, повтор класса**] Независимый
  `git diff --check 3d33b15f9..385e9b0916` = exit 2: trailing whitespace в `rc4-snapshot.json`,
  `red.txt`, `tests.txt`; product/test = 0. Review r2 §4 сообщает 0 для этого диапазона. Это
  третий инкремент подряд (`RC1-B-01`, `RC23-B-01`, `RC4-B-01`) — нормализовать evidence-файлы
  одним docs-коммитом; продуктового влияния нет.
- [Flags / **honest**] RC4 — инкремент, не закрытие A2/D-строк: `b_closure=false`, `d_closure=false`;
  D4 fact-блок по-прежнему без `graph_fact` 60823 (message anchor — RC2 `<Old_Episode>`).
- [RFL / **nonblocking**] vector leg недоступна (RC2/RC3 FTS fallback); L1/Writer/Telegram не
  наблюдались; snapshot 2.58.225 vs deployed 2.58.238; A2 pool-dependent; production latency не
  измерена; `VMQ-MEM-02/03/04` REVIEW; whole-VMQ не DONE.
- [Gates / **unchanged**] plan `0`; review/deploy/release `VMQ-MEM` на `f68e7631d` — 6/8/7, те же,
  что до привязки.

Следующий слот: **RC5a (C1, producer-only)** — Builder running; файл `services/summary_memory.py`;
тест `tests/test_vmq_mem_rc5_subject_provenance.py`; существующие 598 строк — RC5b вне RC1–RC7.
Последовательность после RC5a: `RC6a` (persona-card metadata/alias; E1 исключён) → `RC7`
(narrowed story→episode→message bridge без DDL). Блокеры: vector leg, L1/Writer, snapshot age.
Параллельно — только при одном писателе; M5C write-тест заблокирован (нет тестового чата с явным
OFF + settings writes/rollback), M6 закрыт (M5C 6 REVIEW/RFL, `MAC-M5-01` PENDING). Owner QA нет.

## Дополнения 2026-11-23 (VMQ-MEM-RC5a producer-only: инкремент привязан, RC5b отдельно)

Основание: `plans/features/vmq-onto-01/evidence/vmq-mem/rc5a/binding-2026-11-23.md`
(sha256 `3f45dd37e0fb759dfc93d95cbf8213f2e2371f694ef1ace6eed5ced125914d7c`); независимое ревью
`1d7710b60` (`rc5a/review-r1.md`, sha256 `fffa8b27…`) — `APPROVED_FOR_RELEASE_PREPARATION`,
blocking=[]; контракт `08851280e` §5.2. Кандидат **`4828f30a9`** (база `385e9b0916`/RC4, ветка
`fix/vmq-mem-rc5a`). Карта: `#binding_2026_11_23_vmq_mem_rc5a`,
`#counts_2026_11_23_vmq_mem_rc5a`, `#gates_2026_11_23_vmq_mem_rc5a`, обновлённый
`#corrective_slice_2026_11_23` (RC5 → RC5a, RC5b вне RC1–RC7).

Флаги: `rc5a_bound=true`, `c_row_review=true`, `rc5b_separate=true`, `b_closure=false`,
`d_closure=false`, `whole_vmq_verified=false`, `rows_verified_added=0`. Счётчики **не менялись**:
16 V / 12 R / 6 L / 36 P из 70; `VMQ-MEM-02/03/04` остаются REVIEW.

- [Producer / **verified**] `fact_durability_decision` аддитивно возвращает `nonpersonal_kind`
  только для явных `world_news`/`quote`; `_attach_fact_provenance` при initial `world_knowledge` +
  resolved `subject_ref` + пустом `nonpersonal_kind` ставит `self_report` (говорящий = subject) или
  `third_party`, и `assertion_kind=biographical`. Явный world_news остаётся world; unresolved
  subject — world; bot origin — `bot_self_reply`; provenance OFF — без hook.
- [Existing rows / **untouched**] confirmed 32 133; subject_ref 6 909 (world **6 810**); Леха ref
  611 (world **598**) — без изменений; `no_rewrite_path=true`; инспекция кода не находит
  UPDATE/backfill; dedup NOOP существующие строки не перезаписывает.
- [Tests / **verified**] focused **3 passed**, affected **635 passed**; `py_compile` 0; RED на базе
  воспроизведён независимо (персональный факт остаётся world); GREEN на кандидате.
- [Scope / **verified**] `summary_memory.py` +31/−4, тест +111, 6 evidence; других product-файлов
  нет; DDL/ACL/UI/embedding нет; UPDATE/backfill/migration нет.
- [RC5a-NB-01 / Info, **naming**] Тест `test_vmq_mem_rc5a_fact_durability.py` вместо контрактного
  `test_vmq_mem_rc5_subject_provenance.py`; покрытие эквивалентно.
- [RC5a-NB-02 / Info, **evidence accuracy**] `rc5a_probe.py` жёстко выставляет
  `no_rewrite_path=true`; отсутствие UPDATE/backfill подтверждено инспекцией кода, probe только
  считает строки.
- [RC5a-NB-03 / Low, **test hygiene**] 25 leaked aiosqlite + `start_resume_ticker` RuntimeWarning.
- [RC5a-B-01 / Low, **evidence hygiene, повтор класса**] Независимый
  `git diff --check 385e9b0916..4828f30a9` = exit 2: trailing whitespace в `rc5a-snapshot.json`,
  `red.txt`, `tests.txt`; product/test = 0. **Четвёртый инкремент подряд** (`RC1-B-01`,
  `RC23-B-01`, `RC4-B-01`, `RC5a-B-01`) — нормализовать evidence-файлы одним docs-коммитом.
- [RC5b / **separate**] Существующие 598/6810 world-фактов не переклассифицируются: read-path
  «weak/world» метка или audited backfill — отдельное решение вне RC1–RC7.
- [C row / **REVIEW**] Card years/links — RC6a; `mca_associations=0`; card-claim не заявляется.
- [RFL / **nonblocking**] vector/L1/Writer/Telegram и live production не наблюдались; snapshot
  2.58.225 < deployed 2.58.238; override требует resolved subject_ref и gated на initial
  `world_knowledge` (non-default attribution-on edge не упражнялся); `nonpersonal_kind` только
  world_news/quote.
- [Gates / **unchanged**] plan `0`; review/deploy/release `VMQ-MEM` на `f68e7631d` — 6/8/7, те же,
  что до привязки.

Следующий слот: **RC6a (C2/E2, read-only)** — Builder running; файлы `services/database.py` и
`services/mca_retrieval_context.py`; тест `tests/test_vmq_mem_rc6_persona_card.py`; E1 исключён.
После RC6a — `RC7` (narrowed story→episode→message bridge без DDL). Блокеры: vector leg,
L1/Writer, snapshot age. Параллельно — только при одном писателе; M5C write-тест заблокирован
(нет тестового чата с явным OFF + settings writes/rollback), M6 закрыт (M5C 6 REVIEW/RFL,
`MAC-M5-01` PENDING). Whole-VMQ не DONE; owner QA нет.

## Дополнения 2026-11-23 (VMQ-MEM-RC6a C2/E2: инкремент привязан, E1/RC5b отдельно)

Основание: `plans/features/vmq-onto-01/evidence/vmq-mem/rc6a/binding-2026-11-23.md`
(sha256 `140fefcb961ae4877b0e815362fa34e6cafe960233a7dcd26481af4475c4ed8a`); независимое ревью
`f7b07f7d4` (`rc6a/review-r1.md`, sha256 `8cd40d38…`) — `APPROVED_FOR_RELEASE_PREPARATION`,
blocking=[]; контракт `08851280e` §5.3. Кандидат **`2982fd7dc`** (база `4828f30a9`/RC5a, ветка
`fix/vmq-mem-rc6a`). Карта: `#binding_2026_11_23_vmq_mem_rc6a`,
`#counts_2026_11_23_vmq_mem_rc6a`, `#gates_2026_11_23_vmq_mem_rc6a`, обновлённый
`#corrective_slice_2026_11_23`.

Флаги: `rc6a_bound=true`, `c2_evidence=true`, `e1_deferred=true`, `rc5b_separate=true`,
`c_row_review=true`, `b_closure=false`, `d_closure=false`, `whole_vmq_verified=false`,
`rows_verified_added=0`. Счётчики **не менялись**: 16 V / 12 R / 6 L / 36 P из 70;
`VMQ-MEM-02/03/04` остаются REVIEW.

- [Card / **verified**] `facts` — тот же список и порядок `weight DESC, created_at DESC`;
  параллельный `facts_meta` (`fact`, `message_timestamp`, `created_at`, `subject_ref_id`,
  `tg_message_id`) в том же порядке; `source_ref_id` — существующий `subject_ref_id`, новых
  источников не выдумано; legacy `NULL` остаётся honest unknown year; exact-name сохранён.
- [Alias links / **verified**] **0 → 20** на `леха вдовин`; `alias_names` — аддитивный bounded
  список (exact первым, до 8), без alias-table/store/DDL; over-broad alias не наблюдался.
  Exact `Леха` даёт 0 links, потому что в snapshot нет exact user node — measurement-consistent,
  exact-путь покрыт fixture.
- [Relations / **verified**] `getter(..., alias_names=...)` + `TypeError` fallback; exact имя
  остаётся в списке; current-state не затронут; **E1 threshold = 2 не менялся**.
- [Scope / **verified**] `database.py` +34/−8, `mca_retrieval_context.py` +22/−4, тест +108,
  5 evidence; нового store/DDL/backfill/ACL/UI/embedding нет.
- [Tests / **verified**] focused **3 passed**, affected **728 passed**; `py_compile` 0; RED на базе
  воспроизведён независимо (facts_meta/alias/relations отсутствуют); 7 leaked aiosqlite — hygiene.
- [RC6a-NB-01 / Info, **naming**] Тест `test_vmq_mem_rc6a_persona_card.py` вместо контрактного
  `test_vmq_mem_rc6_persona_card.py`; покрытие эквивалентно.
- [RC6a-NB-02 / Info, **integration follow-up**] `DirectChatService.get_persona_card` по-прежнему
  передаёт только canon-имя; alias-путь покрыт `_relations_projection` и явным `alias_names`;
  польза для user-visible card зависит от canon-resolver.
- [RC6a-NB-03 / Low, **test hygiene**] 7 leaked aiosqlite connections.
- [RC6a-B-01 / Low, **evidence hygiene, 5-й инкремент**] Независимый
  `git diff --check 4828f30a9..2982fd7dc` = exit 2: trailing whitespace в `rc6a-snapshot.json` и
  `tests.txt`; product/test = 0. Накоплено `RC1-B-01`, `RC23-B-01`, `RC4-B-01`, `RC5a-B-01`,
  `RC6a-B-01` — **один docs-коммит нормализации evidence обязателен до RC7-ревью**.
- [E1 / **deferred**] Subject-scoped порог не вводился: это weakening, годовая квота запрещена;
  E1 остаётся вне RC1–RC7.
- [RC5b / **separate**] Существующие 598/6810 world-фактов не переклассифицируются; read-path
  «weak/world» метка или audited backfill — отдельное решение.
- [C row / **REVIEW**] C2 evidence получен, но card-claim/VERIFIED не заявляются; C-строка остаётся
  REVIEW; `mca_associations=0`.
- [RFL / **nonblocking**] vector/L1/Writer/Telegram и live production не наблюдались; snapshot
  2.58.225 < deployed 2.58.238; alias_names caller-provided и capped at 8; `source_ref_id` =
  `subject_ref_id`; годы из `created_at`/`message_timestamp`, legacy NULL honest.
- [Gates / **unchanged**] plan `0`; review/deploy/release `VMQ-MEM` на `f68e7631d` — 6/8/7, те же.

Следующий слот: **RC7 (B2, narrowed)** — Builder running; файлы `services/direct_chat_service.py`
(M2-срез) и `services/mca_episodes.py` (M1); мост `mca_story_episode_links` →
`mca_episodes.message_keys_json` → `{chat}:tg:{id}`/`{chat}:db:{id}` → anchors, без DDL; тест
`tests/test_vmq_mem_rc7_episode_bridge.py`. После RC7 — release/PM decision: повторный независимый
Reviewer по B2, решение о выкате и повторном замере на свежем snapshot; закрытие B/D-строк только
после RC7 + замера. M6 — только после mod-acl M5C. Блокеры: vector leg, L1/Writer, snapshot age;
M5C write-тест заблокирован (нет тестового чата с OFF), M6 закрыт. Whole-VMQ не DONE; owner QA нет.

## Дополнения 2026-11-23 (VMQ-MEM-RC7: инкремент привязан, train припаркован, next slot unified-reply)

Основание: `plans/features/vmq-onto-01/evidence/vmq-mem/rc7/binding-2026-11-23.md`
(sha256 `14c9162a475048eed2c7ba0dfe5c805790157487f5ce8baf21ff80dc719e3e55`); независимое ревью
`bd85da081` (`rc7/review-r1.md`, sha256 `63bc45df…`) — `APPROVED_FOR_RELEASE_PREPARATION`,
blocking=[]; контракт `08851280e` §5.4. RC7 HEAD **`7ded3e68a`** (product `bc96e934b`, база
`2982fd7dc`/RC6a, ветка `fix/vmq-mem-rc7`). Карта: `#binding_2026_11_23_vmq_mem_rc7`,
`#counts_2026_11_23_vmq_mem_rc7`, `#gates_2026_11_23_vmq_mem_rc7`, `#next_slot_2026_11_23`,
обновлённый `#corrective_slice_2026_11_23` (`release_decision`, `completed_increments`).

Флаги: `rc7_bound=true`, `b_row=REVIEW`, `b_closure=false`, `d_closure=false`,
`whole_vmq_verified=false`, `rows_verified_added=0`. Счётчики **не менялись**: 16 V / 12 R / 6 L /
36 P из 70; `VMQ-MEM-02/03/04` остаются REVIEW.

- [RC7 bridge / **verified**] Существующие `mca_story_episode_links` (212) → `mca_episodes.
  message_keys_json` (212) → валидные `smart_messages` → канонические `tg:<id>`/`msg:<db_id>`.
  Sample 16 → **5 stories с anchors, 8 anchors** (`msg` 8), per-story max 2, total 8, story_ids 16;
  absent/legacy — пусто; выдуманных anchors нет; основной retrieval не менялся; DDL/mapping/
  backfill нет; E1 не тронут.
- [Legacy 5–16 / **RFL-7**] `mca_story_legacy_links` отсутствует, mapping/backfill не делался;
  legacy истории остаются пустыми, фейковых anchors нет.
- [Hygiene / **closed**] HEAD — docs-only: 11 evidence-файлов `rc2-rc3`/`rc4`/`rc5a`/`rc6a` CRLF→LF,
  JSON семантически равен; product/test diff product→HEAD = 0; `git diff --check 2982..HEAD` = 0.
  Накопленный класс `RC1-B-01`/`RC23-B-01`/`RC4-B-01`/`RC5a-B-01`/`RC6a-B-01` закрыт без изменения
  продукта; rc1 evidence в этой линии отсутствует (отдельная ветка `fix/vmq-mem-rc1-facade`).
- [Tests / **verified**] focused **5 passed**, Builder **681**, независимый broad **801/803**;
  2 failures (`slice_b` quota, `mca16` deep-sleep) и 4 `nostalgia_w2` — base-identical на 2982,
  не RC7; `py_compile`/diff 0.
- [RC7-NB-01 / Info, **naming**] Тест `test_vmq_mem_rc7_story_bridge.py` вместо контрактного
  `test_vmq_mem_rc7_episode_bridge.py`; покрытие эквивалентно.
- [RC7-NB-02 / Low, **pre-existing**] 6 base-identical failures вне RC7 — backlog, не регрессия.
- [RC7-NB-03 / Low, **performance/RFL**] `story_message_anchors` читает все link-строки для ≤32
  story ids до cap; snapshot 212 строк, latency не измерена.
- [RC7-NB-04 / Low, **test hygiene**] 7 leaked aiosqlite.
- [Release / **PARKED_CANDIDATE_BOUND**] Train **нельзя** выкатывать: нет combined release
  branch/delta review (инкременты на разных ветках и базах); deploy-гейт блокирован dependency
  closure (`VMQ-M2`, `O-04` не VERIFIED); vector leg недоступна (KNN не сертифицирован);
  L1/Writer/Telegram не наблюдались; snapshot 2.58.225 < deployed 2.58.238, production latency не
  измерена; legacy 5–16 RFL-7. Условия переоткрытия: свежий snapshot 2.58.236+ с рабочим
  `vec0`/KNN + повторный замер; решение по `VMQ-M2`/`O-04`; combined release branch + независимый
  delta review; latency-замер. Никаких VERIFIED/DONE, никакого форсированного deploy.
- [Counts / **unchanged**] 16 V / 12 R / 6 L / 36 P; VMQ-MEM 3 V / 5 R / 0 L / 0 P; гейты
  plan `0`, review/deploy/release `VMQ-MEM` — 6/8/7 (те же).

**Следующий dependency-ready P0 slot: `unified-reply`** (queue 44, `blocked_by=[]`, карта 262 =
165 V / **97 PENDING**) — единственный P0 без внешних блокеров с реальными pending-строками.
Первый срез — **`UR-A` residual** (6 из 21): `UR-RES-01`, `UR-01.7`, `UR-02.7`, `UR-30.1`,
`UR-PKG-PARALLEL`, `UR-INTEG-MERGE`; порядок графа `UR-A → UR-B → UR-C → UR-C-CLOCK → UR-C-SCHED →
UR-D → UR-E → UR-F → UR-G`. Нюанс: `UR-30.1`/`UR-PKG-PARALLEL`/`UR-INTEG-MERGE` — зонтики на/после
UR-C/E; первые actionable — trace/design evidence (`UR-RES-01`, `UR-01.7`, `UR-02.7`). Новый
архитектурный гейт не нужен: slice-graph и контракты есть. Слот **не запущен**.

Почему не другие: `vmq-onto-01` — parked candidate-bound; `mod-acl-ux-01` — M5C write-тест
заблокирован отсутствием OFF-чата, M6 закрыт; `self-diag-01` — 171 V / 41 READY_FOR_LIVE (RFL-only);
`smart-execution-reliability-01` — 794 V / 34 REVIEW (postdeploy RFL); `fc-trust-01` —
`blocked_by [vmq-onto-01, self-diag-01]`; `web-search-quality-01` — `[fc-trust-01]`;
llm-vision/voice/smart-corrective/p0-history — WAITING_EXTERNAL. Owner QA нет.

## Дополнения 2026-11-23 (UNIFIED-REPLY UR-A residual: PARTIAL + fix scope F3/F4)

Основание: `plans/features/unified-reply/evidence/ur-a/binding-2026-11-23.md`
(sha256 `055d0f8b5939b4f705533bfa96fe297bc7c0ea6f3ee846cea7655975bbbd8424`); trace
`c711cbebe` (`residual-trace-2026-11-23.md`, sha256 `11b80759…`), evidence fix `f42cd3e20`
(docs-only, product/test/config diff 0), re-review r2 `21558e70f` (`review-r2.md`,
sha256 `18eb251d…`) — **`APPROVED_FOR_FIX`**, `URA-RV-01` RESOLVED. Карта:
`#ur_a_residual_2026_11_23`, `#counts_2026_11_23_ur_a`, `#gates_2026_11_23_ur_a`.
Плана-файла у unified-reply нет — план это `slice-graph.json`; новый файл не создавался.

Счётчики **не менялись**: 262 = **165 V / 97 P**; UR-A 15 V / 6 P. Строки `UR-RES-01`, `UR-01.7`,
`UR-02.7` помечены **PARTIAL** (`partial: true`, evidence `covers_row_acceptance: false`) при
сохранённом статусе PENDING: PARTIAL — поле, не новый статус (в схеме карты его нет). VERIFIED не
добавлен; whole-task DONE нет; нового архитектурного гейта нет.

- [F1 / **UR-D send + UR-G acceptance**] У initiative нет `turn_trace note_delivery` (доставка
  видна только в `mca_intents`), нет единого теста полной последовательности этапов для обоих
  путей; post-fix preprod trace — UR-G. В UR-A не входит.
- [F2 / **UR-D**] Разные L2 kwargs/checks у direct и initiative, `response_mode` у initiative
  отбрасывается; общие входы/проверки L2 — UR-D. В UR-A не входит.
- [F3 / **UR-A fix**] Direct-only `direct_l1_enabled`: при OFF «один L1 для обоих триггеров»
  неверно. Минимальный fix — документировать OFF как emergency-only исключение + явный
  acceptance-тест/заметка в `tests/test_ur_turn_engine.py`; kill-switch остаётся, product-кода не
  требуется, нового gate нет.
- [F4 / **UR-A fix**] Нет trust-boundary строки в L1-промпте. Минимальный fix — аддитивная
  фиксированная trust-строка в `direct_l1.build_l1_context` + тест (system message точный и без
  `raw_text`; user package содержит текст чата как данные + trust line; `TurnRequest` без
  prompt/messages). Не квота и не ослабление промпта. `chat_prompts.py` — **PVR**, вне UR-A.
- [F5 / **UR-D/contract**] Для простой текстовой реплики L2 всё ещё обязателен; literal meaning
  «L2 не обязателен» — UR-D/contract, без тихого понижения требования. В UR-A не входит.
- [URA-RV-01 / **RESOLVED**] Review r1 (`b540b75fc`, sha256 `85e90459…`) ошибочно приписывал
  F1/F2 к UR-A; r2 подтвердил перенос F1/F2/F5 и ограничил UR-A до F3/F4.
- [RFL / **nonblocking**] Production trace не снималась; **effective `direct_l1` flag не читался**
  (только factory default ON); F1/F2/F5 вне UR-A; F5 — UR-D/contract; F4 prompt migration — PVR;
  owner QA нет.
- [Gates / **unchanged**] plan `0`; review/deploy/release `UR-A` на map-candidate `edd7d4725`
  (2.58.189) — **21/21/21**: 15 no-bound (VERIFIED-строки на своих исторических кандидатах) +
  6 mandatory not VERIFIED (три PARTIAL + UR-30.1/UR-PKG-PARALLEL/UR-INTEG-MERGE). Краснота —
  историческая бухгалтерия и незакрытый UR-A, не новый дефект; не форсировалось.

Следующий шаг: **F3+F4 Builder (running)** — `tests/test_ur_turn_engine.py` и
`direct_l1.build_l1_context` (+тест), затем независимый review r3 по fact-scope; после этого
**UR-B** (`depends_on [UR-A]`, 7 PENDING: один tool-этап и одна структура `ToolEvidence` для REPLY
обоих режимов), затем `UR-C` (44). Блокеры: production trace и effective `direct_l1` flag (RFL);
интеграционные зонтики UR-30.1/UR-PKG-PARALLEL/UR-INTEG-MERGE закрываются на/после UR-C/E.

## Дополнения 2026-11-23 (UNIFIED-REPLY UR-A F3/F4: fix привязан, строки PARTIAL)

Основание: `plans/features/unified-reply/evidence/ur-a/fix-2026-11-23/binding-2026-11-23.md`
(sha256 `04f94516c67a5507d81c5acc38852094a2f1aa6bf4473834648585901801a4ac`); код `b9b9317c7`
(tree `31163373`), evidence `1e9168ea8`, база `b81ec52aa`; независимый review `79bd2f0ef`
(`fix-2026-11-23/review-r1.md`, sha256 `8c3d281d…`) — `APPROVED_FOR_RELEASE_PREPARATION`,
blocking=[]. Карта: `#ur_a_f3f4_fix_2026_11_23`, `#counts_2026_11_23_ur_a_f3f4`,
`#gates_2026_11_23_ur_a_f3f4`. Плана-файла у unified-reply нет — план это `slice-graph.json`.

Счётчики **не менялись**: unified-reply 262 = **165 V / 97 P**; UR-A 15 V / 6 P. Строки
`UR-RES-01`, `UR-01.7`, `UR-02.7` остаются **PARTIAL** (PENDING + `partial:true`); VERIFIED не
добавлен; whole-task DONE нет; новых архитектурных гейтов нет.

- [F3 / **done**] `direct_l1_enabled()` остаётся env AND product flag, default ON; OFF —
  emergency-only исключение; kill-switch сохранён; **product-кода не менялось**, нового gate нет;
  acceptance-тест пинит resolver-семантику (env+product AND). Замечание `URA-F3-NB-01`: тест не
  прогоняет direct bypass путь — acceptance-scope note, не дефект.
- [F4 / **done**] Точная секция **`[ГРАНИЦА ДОВЕРИЯ]`** добавлена в `build_l1_context` после
  current/reply и перед остальными блоками; `_cap_context` её защищает; system prompt остаётся
  каноническим `resolve_prompt(...)`, маркер `raw` в нём отсутствует и присутствует в user package;
  `TurnRequest` без prompt/messages; покрыты direct и initiative; промпт не ослаблен, system prompt
  не менялся.
- [Tests / **verified**] `test_ur_turn_engine.py` **19 passed**, combined UR B/D/E **71 passed**,
  **4** новых F3/F4 теста; `py_compile`/`diff-check` 0; affected **343/3** — все три падения
  base-identical на `e64e837f0`; `asap_speech_i_matrix` 9/16 — те же 9 на базе.
- [Scope / **verified**] product: только `services/direct_l1.py` **+18/−2**; test
  `tests/test_ur_turn_engine.py` **+98**; evidence README **+82**. `chat_prompts.py` не менялся;
  DDL/ACL/UI/embedding нет. Примечание: review §1 указывает «+20/−2», фактический numstat **+18/−2**.
- [URA-F4-NB-01 / Low] Внешний `except` в `build_l1_context` возвращает только query — trust-строка
  может отсутствовать на исключительном fallback; normal/tested путь корректен.
- [URA-F4-NB-02 / Info] Tight-budget тест проверяет presence; protected section может превысить очень
  тесный бюджет (existing behavior).
- [Rows / **PARTIAL**] `UR-RES-01` (F3 сделан; F1/F2 — UR-D/UR-G), `UR-01.7` (F4 сделан; prompt
  migration — PVR), `UR-02.7` (F5 — UR-D/contract). `rows_verified=false`.
- [RFL / **nonblocking**] F1 note_delivery/полная трасса — UR-D send + UR-G acceptance; F2
  `_l2_inputs`/L2 checks — UR-D; F5 optional L2 — UR-D/contract; F4 `chat_prompts.py` — PVR;
  production trace не снималась, effective `DIRECT_L1_ENABLED`/flags не читались; owner QA нет.
- [Gates / **unchanged**] plan `0`; review/deploy/release `UR-A` на map-candidate `edd7d4725` —
  **21/21/21**: 15 no-bound (VERIFIED-строки на своих исторических кандидатах) + 6 mandatory not
  VERIFIED (три PARTIAL + UR-30.1/UR-PKG-PARALLEL/UR-INTEG-MERGE). Не форсировалось.

Следующий слот: **UR-B (Builder running)** — `depends_on [UR-A]`, **7 PENDING**: один tool-этап и
одна структура `ToolEvidence` для REPLY обоих режимов (capture/detector/semantic/retrieval в UR-B
не входят). Блокеры/RFL: production trace и effective L1-флаг не сняты; зонтики
UR-30.1/UR-PKG-PARALLEL/UR-INTEG-MERGE закрываются на/после UR-C/E.

## Дополнения 2026-11-23 (UNIFIED-REPLY UR-B: tool/evidence fix привязан, 7 строк PARTIAL)

Основание: `plans/features/unified-reply/evidence/ur-b/fix-2026-11-23/binding-2026-11-23.md`
(sha256 `efcb68e669a6080ae5b0af7f6b4b76d4a621b5fc1213725c64cb2e1cc35bff76`); код `462cf1b22`
(tree `b1f4127b`), evidence `33d6b0974`, база `1e9168ea8` (UR-A F3/F4), ветка
`fix/ur-b-tool-evidence`; независимый review `8be55c487`
(`fix-2026-11-23/review-r1.md`, sha256 `d4784070…`) — `APPROVED_FOR_RELEASE_PREPARATION`,
blocking=[]. Карта: `#ur_b_fix_2026_11_23`, `#counts_2026_11_23_ur_b`,
`#gates_2026_11_23_ur_b`. Плана-файла у unified-reply нет — план это `slice-graph.json`.

Счётчики **не менялись**: unified-reply 262 = **165 V / 97 P**; UR-B 24 = **17 V / 7 P**
(все 7 — PARTIAL). VERIFIED не добавлен; whole-task и whole-UR-B DONE нет; нового gate/threshold
нет, промпт не ослаблен.

- [Scope / **verified**] product: только `services/direct_execution.py` **+65/−0**; test
  `tests/test_unified_reply_ur_b_search_first.py` **+127/−0**; evidence README **+132**.
  DDL/ACL/UI/embedding 0; `chat_prompts.py` не менялся; `diff --check` = 0. Follow-up
  `85cc4e7c1..462cf1b22` (+144/−2) ужесточил no-growth до «только ok + out_chars>0».
- [ToolEvidence / **verified**] Одна структура `ToolEvidence` для REPLY обоих режимов;
  аддитивное `tool_events` (`round/tool/status/error_code/error_type/duplicate/attempt/
  duration_ms/out_chars/truncated/metered`), raw data/args/URLs/сниппеты не проецируются;
  `sources`/`source_ids`/`tool_trace` сохранены, `trace_fields()` не изменён (R17-safe).
- [No-growth / **verified**] `_has_evidence_growth` = non-duplicate + `status=ok` + `out_chars>0`;
  в `run_adaptive_chain` пустой/error/duplicate результат даёт `step_skipped` вместо нового
  orchestrator-промпта. Cycle/max-steps/metered/limits не менялись; bounded prompt покрыт тестом.
  RED до фикса: пустой adaptive не останавливался >120 с.
- [Tests / **verified**] ur_b search-first **60 passed** (7 новых), asap8 d04 **35**,
  live wiring/evol/no-topic/review **200**, turn+D+E **52**, asap7 L1 **37**, inspector **19**;
  `py_compile`/`diff --check` 0. 15 leaked aiosqlite — test hygiene.
- [Rows / **PARTIAL**] Адресованы 4/7: `UR-03.1` (tool_events + pre-planning capability snapshot),
  `UR-07.3` (no-growth + bounded prompt), `UR-BAN-02` (нет loop/retry/giant prompt),
  `UR-06.5` (Observer source без search-пути). Live RFL 3/7: `UR-17.7`, `UR-17.8`
  (реальные live/preprod реплики + трасса), `UR-08.2` (labeled set + real provider run,
  100%/95%, privacy, без ложных заявлений). `rows_verified=false`.
- [UR-B-NB-01 / Low] no-growth считает `out_chars>0` без проверки `source_ids`; sources
  переносятся отдельно.
- [UR-B-NB-02 / Info] UR-06.5 — static source-token тест; live observer tick остаётся preprod RFL.
- [UR-B-NB-03 / Info] UR-03.1: pre-planning provider health — capability snapshot + rate limit
  на исполнении; live pre-planning probe — architecture/product decision, не добавлен.
- [UR-B-NB-04 / Low] 15 leaked aiosqlite в inspector-run — test hygiene.
- [RFL / **nonblocking**] UR-17.7/17.8 и UR-08.2 требуют live/preprod прогона и данных; UR-06.5 —
  live tick; UR-03.1 — решение по provider-health; production trace/effective flags не снимались;
  owner QA нет; new gate нет.
- [Gates / **unchanged**] plan `0`; review/deploy/release `UR-B` на map-candidate `edd7d4725`
  (2.58.189) — **24/30/30**: 17 no-bound + 7 mandatory + (deploy/release) 6 `required dependency
  UR-A is not evidenced VERIFIED` (три PARTIAL UR-A + три зонтика). Краснота честная: UR-A не
  закрыт, публикация UR-B без UR-A не заявляется; не форсировалось.

Следующий шаг: **UR-C (Builder running, 44 PENDING)**. Первый bounded increment — **`UR-C-1`
«L1 без пред-усечения»**: 4 строки `UR-10`, `UR-10.0`, `UR-10.2`, `UR-10.5`; write scope
`services/direct_l1.py` + два живых call site в `direct_chat_service.py`
(`_plan_direct_l1`, `plan_initiative_decision`) + тесты. Зависимости: allocator core
`UR-11.3`/`UR-11.5` VERIFIED; UR-A остаётся PARTIAL → dependency closure не evidenced VERIFIED.
Не входит: `UR-11/11.1/11.4` (single-owner allocator), live ContextSelection wiring (9 строк),
UI inspector/param labels `UR-21.*` (14), param_catalog legacy (6), memory types/pagination (6).
Prework: `pending_reason` 44 строк частично устарел — `build_context_selection` и
`tests/test_ur_context_selection.py` в HEAD отсутствуют (исторический срез `9ac64a61` переписан
round1028 composer `2deb287c9`), live allocator — `allocate_budget` в `direct_context_composer`
(2 call site); Builder обязан сверить строки с HEAD до кода. Статусы не менялись.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-C-1: selected L1 window привязан, 4 строки PARTIAL)

Основание: `plans/features/unified-reply/evidence/ur-c/binding-2026-11-24.md`
(sha256 `1e0a7fe77278e0ca4d116b8ffe34fcc290e34bf6520f0f736f606f12fb7ca26f`); код `b381a13de`
(tree `3ad98e98`), evidence `50981ca88`, база `33d6b0974` (UR-B), ветка `fix/ur-c-context-selection`;
review r1 `975521a1a` NEEDS_FIXES (`URC-R1-01`), re-review `36b62156d`
(`ur-c/review-r2.md`, sha256 `114dc855…`) — `APPROVED_FOR_RELEASE_PREPARATION`, `URC-R1-01` CLOSED.
Карта: `#ur_c_1_fix_2026_11_24`, `#counts_2026_11_24_ur_c_1`, `#gates_2026_11_24_ur_c_1`.
Плана-файла у unified-reply нет — план это `slice-graph.json`.

Счётчики **не менялись**: unified-reply 262 = **165 V / 97 P**; UR-C 66 = **22 V / 44 P**
(4 PARTIAL). VERIFIED не добавлен; whole-UR-C и whole-task DONE нет.

- [Scope / **verified**] `services/direct_chat_service.py` +47/−11, `services/direct_l1.py`
  +130/−18, `tests/test_ur_context_selection.py` +146/−0 = **+323/−29** в трёх файлах; других
  product-файлов нет; DDL/ACL/UI/embedding 0; `param_catalog.py`/`chat_prompts.py` не менялись;
  `diff --check` = 0.
- [Selected L1 window / **verified**] `select_l1_window` строит `ContextPiece` на строку
  (P0 trigger/reply non-evictable full, P1 свежий хвост, P3 фон) и вызывает existing
  `direct_context_composer.allocate_budget`; `build_l1_context` принимает `window_limit`/
  `line_chars=0`; оба live call site (`_plan_direct_l1`, `plan_initiative_decision`) передают
  selected window. Legacy `L1_WINDOW_MESSAGES`/`L1_WINDOW_LINE_CHARS` остаются defaults.
- [P0 preserve / **verified**] `_cap_context(preserve_sections=("ПОСЛЕДНИЕ СООБЩЕНИЯ",))` не режет
  и не rescale'ит окно; reply не пред-клипается, physical `L1_CLIP_CHARS_MAX=4096`. RED
  `995444671`: reply 640, trigger/last-messages потеряны; GREEN `b381a13de`: reply 2000 + trigger
  2000 full.
- [Physical overflow / **accepted**] 2×2000 при `budget_tokens=1600` → `used_tokens=2558`,
  `overflow=true`, `window_preserved=true`; `out_status`/meta на обоих call site. Решение
  **ACCEPT_WITH_EXPLICIT_OVERFLOW**: P0 сохранён, overflow явный, не silent cut; если реальный
  hard context L1-модели ниже used_tokens — capacity RFL, не VERIFIED.
- [Tests / **verified**] `test_ur_context_selection.py` + `test_ur_bot_output_history.py` **43**;
  affected context **311**; asap7/UR-B/UR-D/UR-E **89**; 5 новых UR-C-1; `py_compile`/`diff` 0.
- [Rows / **PARTIAL**] `UR-10` (активный L1 без двойного cap; L2/UR-11 не закрыты), `UR-10.0`
  (два call site; 800/max_tokens=700/L2 не проверялись), `UR-10.2` (selected fragments/P0/reply;
  hard-context/fallback не измерялись), `UR-10.5` (компактный selected window; fallback/dedicated
  slot не проверялись). `rows_verified=false`; 44 UR-C PENDING.
- [URC-R2-NB-01 / Low] `used_tokens` может превышать budget для preserved window; overflow
  записан явно — принятая политика, capacity caveat.
- [URC-R2-NB-02 / Info] P0 matching: existing tg key с `None` может не найти reply parent для
  импортированной истории; edge без теста.
- [URC-R2-NB-03 / Info] direct `history_partial` считается от raw DB history, не от raw>selected;
  в meta только counts.
- [RFL / **nonblocking**] `UR-11/11.1/11.4` (single-owner allocator) и `UR-11.7/11.8/12.1-12.5`
  (param_catalog/legacy) не тронуты; `UR-21.*` (14) — UI/param_catalog; `UR-09/12.4/23.6/23.8/
  BAN-04` (live ContextSelection) не тронуты, direct L2 на старом `ContextPiece`-пути;
  `UR-13.x/BAN-03` не тронуты; production trace/deploy/SSH/LLM нет; owner QA нет.
- [Correction / **superseded**] Prework UR-B binding (`build_context_selection` отсутствует) был
  снят с master-чекаута, а не с base `33d6b0974`: на base `ContextSelection`/`allocate_selection`/
  `build_context_selection` (`direct_context_composer.py:1017/1585/1829`) и
  `tests/test_ur_context_selection.py` существуют; live L1 sites `:8427`/`:17461`. Старый текст
  сохранён, помечен `prework_superseded_by`; группировка 44 строк по `pending_reason` тоже была
  stale.
- [Gates / **unchanged**] plan `0`; review/deploy/release `UR-C` на map-candidate `edd7d4725`
  (2.58.189) — **66/72/72**: review 22 no-bound + 44 mandatory; deploy/release те же 22 + 44 + 6
  `required dependency UR-A is not evidenced VERIFIED` (стандартный вывод печатает первые 50 FAIL
  и `... and N more`; счёт — из summary `errors=`). Краснота честная: UR-A PARTIAL, UR-C-1 —
  инкремент; не форсировалось.

Следующий bounded cluster — **`UR-C-2` live ContextSelection wiring для direct L2**: 6 строк
`UR-09.1`, `UR-09.2`, `UR-09.6`, `UR-09.7`, `UR-11.6`, `UR-BAN-04`. Files:
`services/direct_chat_service.py` (`_build_user_content`, `allocate_budget`), composer read-only;
tests `test_ur_context_selection.py`, `test_ur_bot_output_history.py`, affected context (311).
Serialization: один writer, без DDL/lockfiles, code → evidence → review → binding; не пересекается с
parked VMQ/M5C. Architecture decision для `UR-C-2` не требуется (selection API уже live в initiative
L2); single-owner `UR-11` остаётся отдельным решением. Исключены `UR-12.4`, `UR-23.6/23.8`,
`UR-09.9`, `UR-11*`, `UR-21.*`, `UR-13.x/BAN-03`. Блокеры: UR-A/UR-C-1 PARTIAL → deploy dependency
closure; production trace/effective flags; NB-02/03 — follow-ups.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-C-2: A2 принят, milestones 2a/2b, 6 строк PARTIAL)

Основание: `plans/features/unified-reply/evidence/ur-c-2/binding-2026-11-24.md`
(sha256 `30f12203fed37fb3d9d887f349f4dfdb1705326911b929e8fbddeb77bcc8324d`); Architect decision
`20e55aa09` (`ur-c-2/arch-decision-2026-11-24.md`, blob `afbf8386…`) —
`ARCHITECT_ADJUSTMENT_REQUIRED`, решение **A2**; trace `368f35055` (base `50981ca88`, product/test
diff 0, +101 evidence), ветка `fix/ur-c-2-context-selection`. Карта:
`#ur_c_2_a2_2026_11_24`, `#counts_2026_11_24_ur_c_2`, `#gates_2026_11_24_ur_c_2`.
Плана-файла у unified-reply нет — план это `slice-graph.json`.

Счётчики **не менялись**: unified-reply 262 = **165 V / 97 P**; UR-C 66 = **22 V / 44 P**
(10 PARTIAL: 4 UR-C-1 + 6 UR-C-2). VERIFIED не добавлен; whole-UR-C и whole-task DONE нет.

- [A2 / **accepted**] Full fragment materializer: один `ContextSelection` из текущих кандидатов +
  материализатор в канонические блоки + один allocator на payload direct L2. A1 (window-only
  parity) **REJECT** — memory/summary/self-output вне selection, второй производитель окна, ни
  одна строка не закрывается. A3 (hybrid second allocator) **FORBIDDEN** — два владельца отсечки
  на одном payload.
- [C1 / **P0 correction**] `detect_corrections`: актуальная правка получает `correction=True` и
  P0; старая версия остаётся `superseded_by` → P3 (факт прошлого утверждения не стирается). Без
  этого `UR-11.6` ложен.
- [C2 / **payload order**] Материализатор в `direct_chat_service.py` рендерит выжившие фрагменты
  существующими рендерерами в порядке **`CANONICAL_ORDER`**, не `ROLE_ORDER`; composer без
  рендера; новых тегов/перестановок промпта нет; `<Conversation_Branch>` — проекция
  `reply_branch`, thread — `reply_branch + thread`.
- [C3/C4 / **one cut owner + budget**] На success-пути direct L2 ровно один владелец отсечки —
  `allocate_selection`; `allocate_budget`/`_apply_context_budget` только L1/fail-open (AST/spy:
  `allocate_budget=0`). `selection_budget = max(0, effective_input_budget − fixed_p0_tokens)`,
  fixed P0 (map/target/relations/protected/lore/correction/nostalgia/sandwich) вычитаются один
  раз; tool evidence/`<Chat_Time_Context>` уже учтены. `build_context_selection(budget_tokens=0)`
  → полный selection → `allocate_selection` primary/fallback на той же selection; fail-open/
  overflow явные; provenance `as_dict` — коды/числа/ссылки, без текста (R17-safe).
- [Fixed P0 outside selection] `<UserResolutionMap>`, `<Target_User>`, `<user_relations>`,
  `<protected_facts>`, `<chat_lore>`, `<Correction_Frame>`, nostalgia hint, sandwich, tool
  evidence, `<Chat_Time_Context>` — не режутся allocator'ом.
- [2a / **Builder running**] Write scope: `services/direct_context_composer.py` (аддитивно
  `ROLE_REPLY_BRANCH`, `correction`/`memory_tier`/`compressible`, producer-адаптеры fact/episode/
  self-output/summary без нового retrieval); `services/direct_chat_service.py`
  (`_build_l2_selection_candidates`/`_materialize_selection` как чистые helper'ы, live
  `_compose_user_content` не меняется); `tests/test_ur_context_selection.py` (роли/tiers/
  correction P0/authority/dedup/provenance + parity «всё влезает»). DoD: pipeline только в
  тестах, live payload не изменён, affected 311 зелёный, `py_compile`/`diff` 0, **нет**
  `direct_l1.py`/`mca_retrieval_context.py`/`bot_output_ledger.py`/`database.py`; 2a отдельно не
  мержится и не ревьюится.
- [2b / **not started**] `_compose_user_content`: один `build_context_selection(budget_tokens=0)`,
  fixed-P0 subtraction один раз, `allocate_selection` на payload-вариант, материализация,
  provenance; fallback recompose — та же полная selection. Единственный новый read — canonical
  memory leg (`build_memory_request` + `retrieve` + `collect_memory_fragments`, bounded, fail-open);
  RAG/episode переиспользуют уже выполненные вызовы. Смысловые caps снимаются с активного пути;
  safety caps остаются; fail-open только при исключении. Новый `tests/test_ur_c_2_live_wiring.py`
  + affected 311/89. После независимого ревью — привязка строк; иначе PARTIAL + RFL.
- [Rows / **PARTIAL**] 6 строк `UR-09.1`, `UR-09.2`, `UR-09.6`, `UR-09.7`, `UR-11.6`,
  `UR-BAN-04` остаются PENDING + PARTIAL (`rows_verified=false`). `UR-09.1` — VERIFIED только при
  memory leg с адресатом/reply-parent, иначе **PARTIAL + URC2-RFL-01**; остальные пять — цель
  VERIFIED после 2b + review.
- [RFL / **nonblocking**] `URC2-RFL-01` — memory leg может регрессировать принятое episode/RAG;
  `URC2-RFL-02` — если `allocate_budget` нельзя оставить только на L1/fail-open, 2b
  останавливается и возвращается к Architect (не гибрид). Вне среза: `UR-11.1/11.4/11.7/11.8`,
  `UR-12.4/12.5`, `UR-13.x/BAN-03`, `UR-23.6-23.8`, `UR-04.3`, initiative producers, UI UR-20/21,
  PVR, VMQ/M5.
- [Contract / **base note**] `arch/unified-reply-contract.md`, коммит `4359b966`,
  `ARCHITECT_VALIDATED`, §2.2/§5/§6/§7; в base `368f35055` blob `bbbda11d…`, в planning master
  файла нет — номера строк/контракт читать с base, не с master.
- [Gates / **unchanged**] plan `0`; review/deploy/release `UR-C` на map-candidate `edd7d4725` —
  **66/72/72**: review 22 no-bound + 44 mandatory; deploy/release + 6 `required dependency UR-A
  is not evidenced VERIFIED`. Числа те же, что в UR-C-1 binding: A2 — решение/milestone-план, не
  смена статусов; не форсировалось.

Следующий шаг: **Builder UR-C-2a (running)** → **UR-C-2b live switch** → независимое ревью →
PM binding шести строк. Serialization: одна ветка `fix/ur-c-2-context-selection`, один writer,
2a → 2b → review → binding, без DDL/migrations/lockfiles, disjoint от parked VMQ/M5. Блокеры:
2b ещё не реализован; production trace/effective flags не снимались; `URC2-RFL-01/02` — условные
развилки, не разрешаются догадкой. Owner QA нет.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-C-2b: r3 APPROVED, 2 строки VERIFIED, 4 PARTIAL)

Основание: `plans/features/unified-reply/evidence/ur-c-2b/binding-2026-11-24.md`
(sha256 `ef430652a9b2c348d4d6c5351e4b4ff34ced5fe2444c36f0a393bd2f18925fc3`); ревью r3 — коммит `9669c32f1`,
`ur-c-2b/review-r3.md`, sha256 `167e933fad90dd4ed677f571cfb91919fa7fd956b27d02afc2acfb6afa88bc8f`,
вердикт **APPROVED_FOR_RELEASE_PREPARATION**, `blocking=[]`, Reviewer
`ses_df70809ecffeLalfFoySOlDYQT`; кандидат `d17bf2e51` (base `e681d2c60`), ветка
`fix/ur-c-2-context-selection`. Карта: `#ur_c_2b_bind_2026_11_24`,
`#counts_2026_11_24_ur_c_2b`, `#gates_2026_11_24_ur_c_2b`. Плана-файла у unified-reply нет —
план это `slice-graph.json`.

Счётчики: unified-reply **262 = 167 V / 95 P** (было 165/97); UR-C **66 = 24 V / 42 P**
(PARTIAL 10 → **8**). VERIFIED добавлены `UR-09.2` (direct-L2 scope) и `UR-09.7`;
`UR-09.3/09.4/09.5/09.8` остались VERIFIED; `UR-09.1/09.6/11.6/UR-BAN-04` остались
PENDING + PARTIAL. Whole-UR-C и whole-task DONE нет; release dependency UR-A не закрыта.

- [Rows / **VERIFIED**] `UR-09.2` — direct-L2 payload: один `build_context_selection`
  (`allocate=False`) + ровно один `allocate_selection`, `allocate_budget=0`, `fixed_p0_tokens`
  один раз, provenance `event_blocks`, fallback recompose на той же selection без второго
  retrieval. `UR-09.7` — summary `AUTHORITY_BACKGROUND`, watermark без выдуманного id,
  composer on/off сходятся по счётчикам. Доказательства: review-r3 (covers=true),
  `tests/test_ur_c_2_live_wiring.py`, `tests/test_ur_f_inspector_step1.py`,
  `tests/test_ur_context_selection.py` (sha сняты с блобов `d17bf2e51`).
- [Rows / **PARTIAL** — обновляет пункт выше] `UR-09.1` — memory leg реализован (один вызов,
  addressee/reply-parent, fail-open), но реальное извлечение старой ветки не доказано:
  в FakeDB нет `search_messages_fts`/`search_graph_facts_fts`. `UR-09.6` — tiers/dedup есть,
  candidate-bound live mixed-tier order-теста нет. `UR-11.6` — raw double-failure и normal
  capacity держат P0, tight budget даёт явный overflow; live tight-budget correction-P0
  сценария нет. `UR-BAN-04` — authority-классы точечно подтверждены, полной live матрицы нет.
- [RFL / **update** `URC2-RFL-01`] Формулировка меняется: это больше не риск регрессии
  реализации, а **proof gap**. Owner: UR-C-2 follow-up (Builder/Reviewer следующего
  инкремента). Trigger: harness/стенд с реальными
  `search_messages_fts`/`search_graph_facts_fts` либо read-only staging. Гейт не создаётся.
- [RFL / **closed** `URC2-RFL-02`] Второй cut owner не потребовался: на success-ветке
  `allocate_budget=0`, owner — `allocate_selection`. Запись выше оставлена как история.
- [RFL / `URC2B-R2-NB-02`, Medium, **integration**] Финальный L2 Writer fallback использует
  `direct_execution.build_l2_fallback_adapter`; generic adapter exception по-прежнему
  primary-as-is. Доказательство r3 покрывает только `_build_user_content` adapter, поэтому
  «универсального no-primary» не заявляем. Owner: интеграция UR-C-2 ↔ UR-11.
  Trigger: решение по единому fallback-контракту Writer'а. Не блокер этого среза и не новый гейт.
- [RFL / `URC2B-R2-NB-03`, Low] persisted `turn_trace` теряет tokens/source_ids и считает
  compression события как dropped. Owner: наблюдаемость (UR-F/инспектор). Trigger: следующая
  правка trace-консьюмера.
- [RFL / `URC2B-R2-NB-01`, Low] stale имя/docstring cut-header quote test в
  `tests/test_ur_f_inspector_step1.py:1138`. Owner: тестовая гигиена. Trigger: ближайшая правка
  этого файла.
- [RFL / `URC2B-R3-NB-01`, Low, **backlog**] Emergency raw thread (двойной внутренний отказ
  allocator+materializer) идёт без chain-header/branch; текст родителя сохранён и отделён от
  `<Current_Question>`, потерь нет. Owner: `UR-09.4`, только если строку читать как «любой
  fallback». Trigger: отдельное решение по формату raw-capacity.
- [Gates / **unchanged total**] plan `0`; review/deploy/release `UR-C` на map-candidate
  `edd7d4725` (2.58.189) — **66/72/72**. Состав review сместился **44/22 → 42/24**
  (mandatory / no-bound): `UR-09.2/09.7` теперь связаны с slice-кандидатом `d17bf2e51`, как
  ранее 21 строка UR-C с `9ac64a61`. Не форсировалось; зелёными гейты не объявлены.
  deploy/release дополнительно 6 `required dependency UR-A is not evidenced VERIFIED`.
  Probe в чекауте кандидата: review — у обеих строк ошибок нет; deploy — только отсутствие
  review-артефакта в ветке кода (он в planning master), т.е. release-чекаут должен содержать
  оба набора.
- [Boundaries] Deploy/SSH/LLM/прод не вызывались; весь runtime-proof — pytest harness
  (FakeDB/FakeMemory/FakeLLM). `UR-09.2` VERIFIED только для direct-L2; L1-пути и финальный
  L2-Writer adapter вне scope. Owner QA не назначался; новых гейтов/порогов нет.

Дальше: **release preparation / очередь — Orchestrator**. PM-часть закрыта: строки, счётчики,
гейты, RFL и binding зафиксированы; `progress_scope.json` и `workflow_state.md` не менялись.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-C-3: выбран proof-кластер, UR-11 — Architect gate)

Основание: `plans/features/unified-reply/evidence/ur-c-3/next-cluster-2026-11-24.md`
(sha256 `638b28f33306137b8957ee37c824b39b107617532746beca295be903df852507`). Карта:
`#ur_c_3_plan_2026_11_24`. Счётчики **не менялись**: 262 = 167 V / 95 P; UR-C 66 = 24 V / 42 P.
Это сменяет прежнюю строку «Следующий шаг: Builder UR-C-2a» — 2a/2b уже закрыты ревью и binding.

- [Cluster / **UR-C-3**] Base `d17bf2e51`, ветка `fix/ur-c-2-context-selection`, один writer.
  Строки: `UR-09.1` (старая ветка через реальный FTS), `UR-09.6` (mixed-tier порядок и dedup),
  `UR-11.6` (correction P0 под tight budget), `UR-13.6` (identity-prior против чужой реплики),
  `UR-BAN-04` (authority-матрица в live payload). Ожидаемо после успеха и ревью: 172/90,
  UR-C 29/37; whole UR-C не закрывается.
- [Scope / **tests**] Новые `tests/test_ur_c_3_real_fts.py` (реальный SQLite Database + FTS/graph/
  thread, bounded reads, identity) и `tests/test_ur_c_3_live_proof.py` (mixed-tier, tight-budget
  correction P0, authority). Продуктовый код — только при доказанном дефекте и только в
  `mca_retrieval_context.py` / `direct_chat_service.py` / `direct_context_composer.py`; без новых
  порогов/квот/промптов и без второго allocator'а. Запрещены `direct_l1.py`, `database.py`/DDL,
  `param_catalog.py`, `web/**`, миграции, ослабление assertions.
- [Why not UR-11 / **architect gate**] `UR-11` (11.1/11.4/11.7/11.8) не отправляется Builder'у:
  нужен Architect по 4 вопросам — владелец capacity на L1/L2/fail-open (сейчас у L1 свой
  `_cap_context` в `direct_l1.py:1679/1698/1750+`); контракт финального L2-Writer fallback
  (`build_l2_fallback_adapter`, NB-02); судьба legacy `*_MAX_CHARS`/`*_MAX_TOKENS`/
  `CHAT_BUDGET_*_RATIO` (`direct_chat_service.py:14638-14672`, `:16046-16051`); детерминированная
  Dynamic-политика ценности без LLM-судьи. Без ответов 11.1/11.4/11.7/11.8 нельзя закрыть честно.
- [Excluded this round] `UR-10.*` — L1 pre-truncation активен и сцеплен с UR-11.1; `UR-12.*` —
  effective-config/UI; `UR-21.*` — UR-F UI; `UR-13/13.1/13.4/13.8` — 13.4 требует proof
  факт-конвейера, 13.8/BAN-03 — масштаб/пагинация; `UR-23.6/23.8` — `pending_reason` устарел
  после 2b, нужен re-triage по коду; `UR-09.9`/`UR-RES-03` — 800-кап и max_tokens=700 уже сняты в кандидате;
  остаток — render-проекции/видимость лимитов и право на усечение (UR-11); pending_reason
  строк устарел, нужен re-triage по коду.
- [RFL / **target**] UR-C-3 может закрыть `URC2-RFL-01` (при успехе `UR-09.1`). Остаются:
  `URC2B-R2-NB-02` (Writer adapter), `URC2B-R2-NB-03` (trace tokens/source_ids),
  `URC2B-R2-NB-01` (cut-header), `URC2B-R3-NB-01` (raw thread без chain header).
- [Blockers] У кластера нет: не нужны Architect, UI, DDL, ACL, prod. Release-гейт остаётся
  красным: 37 PENDING UR-C после успеха + dependency UR-A. Новых гейтов/очередей нет;
  owner QA не назначается.

Дальше: **Builder UR-C-3** (по prompt из §6 решения) → независимое ревью → PM binding.
Параллельно допустим только read-only Architect prep по UR-11; второй writer в
`direct_chat_service.py`/`direct_context_composer.py` запрещён до конца UR-C-3.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-C-3: binding, 5 строк VERIFIED, URC2-RFL-01 CLOSED)

Основание: `plans/features/unified-reply/evidence/ur-c-3/binding-2026-11-24.md`
(sha256 `f47eb37dde0ee8425886c21b28fcdd538be5e14154ee638bf33abf5159720560`); ревью r1 — коммит
`17052073d`, `ur-c-3/review-r1.md`, sha256
`8774d955d8143397c90cf04a453adf0cfb3b9fa84168080d7a853dff0e996dec`, вердикт
**APPROVED_FOR_RELEASE_PREPARATION**, `blocking=[]`, Reviewer `ses_df6ce8d44ffeB1WH3tsrhjnrjc`;
кандидат `3a5c6c219` (implementation `1153035ff`, base `d17bf2e51`), ветка
`fix/ur-c-2-context-selection`. Карта: `#ur_c_3_bind_2026_11_24`,
`#counts_2026_11_24_ur_c_3`, `#gates_2026_11_24_ur_c_3`. Сменяет строку «Дальше: Builder UR-C-3».

Счётчики: unified-reply **262 = 172 V / 90 P** (было 167/95); UR-C **66 = 29 V / 37 P**
(PARTIAL 8 → **4**: `UR-10`, `UR-10.0`, `UR-10.2`, `UR-10.5`). Whole UR-C не закрыт.

- [Rows / **VERIFIED**] `UR-09.1` — real temp-SQLite FTS/graph/thread: сообщение вне окна
  попадает в payload с `source_id=msg:100`, bounded reads, negative controls. `UR-09.6` —
  live pressure tier4→tier3, tier2 остаётся, duplicate `msg:100` один раз. `UR-11.6` — tight
  budget: correction+current выживают, `overflow_parts` = полное непересекающееся покрытие.
  `UR-13.6` — identity-prior на реальных graph facts + helper-фикс `subject_ref_id`.
  `UR-BAN-04` — live authority matrix по row-acceptance.
- [BAN-04 / **scope**] VERIFIED только по acceptance строки (summary/bot/graph authority; слова
  бота доступны). **External evidence leg — contract-only**: live-производителя
  `KIND_EXTERNAL_EVIDENCE` в Direct-L2 нет, end-to-end не доказано (`URC3-R1-RFL-01`); за
  live-proof не выдаётся. Taxonomy/producer — `UR-13.4`/`UR-13`.
- [RFL / **closed** `URC2-RFL-01`] Memory leg живой; real-FTS/graph/thread доказывают старую
  ветку на живом пути — решение Reviewer r1.
- [RFL / **open**] `URC3-R1-RFL-01` — external producer отсутствует (owner: UR-13.4/UR-13;
  trigger: появление live producer'а). `URC3-NB-01` — `overflow_parts` не в
  `PreparedTurnPayload` (owner: trace/inspector UR-F; trigger: следующая правка payload/trace).
  `URC3-R1-NB-01` — числовой `target_user` precedence в helper (owner: UR-13 follow-up;
  live-дефект не показан). `URC3-R1-NB-02` — subject gate на реальных строках может отбрасывать
  чужие факты без lexical overlap (задокументировано; опциональный focused test).
  Без изменений: `URC2B-R2-NB-02` (Writer adapter), `URC2B-R2-NB-03`, `URC2B-R2-NB-01`,
  `URC2B-R3-NB-01`.
- [Arch / **answered**] UR-11 gate закрыт решением `628800dd0`
  (`ARCHITECT_ADJUSTMENT_REQUIRED`, `UR-11-ARCH-2026-11-24`); строки UR-11 в этом binding **не
  менялись** — их привязка отдельный инкремент UR-11a. `ur_c_3_plan_2026_11_24.architect_gate`
  переведён в `ANSWERED`.
- [Gates / **unchanged total**] plan `0`; review/deploy/release `UR-C` на map-candidate
  `edd7d4725` — **66/72/72**. Состав review сместился **42/24 → 37/29**; пять новых VERIFIED
  привязаны к slice-кандидату `3a5c6c219`. Probe в чекауте кандидата: review — 61 (у пяти строк
  ошибок нет); deploy — только `missing candidate-bound independent Reviewer approval`
  (review-артефакт в planning master, тесты/код в ветке). Не форсировалось; 6
  `required dependency UR-A` остаются.
- [Boundaries] Deploy/SSH/LLM/прод не вызывались; proof — pytest + temp SQLite; vector-канал —
  `FakeMemory`, episodes — stub; effective production env (`MCA_*` флаги) — release-гейт, не
  binding. Owner QA не назначался; новых гейтов/очередей нет.

Дальше: **release preparation / очередь — Orchestrator**. Release-гейт остаётся красным:
37 PENDING UR-C + dependency UR-A. Отдельно — UR-11a после решения Architect.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-11a: binding, 3 строки VERIFIED)

Основание: `plans/features/unified-reply/evidence/ur-11a/binding-2026-11-24.md`
(sha256 `6aef2ef5000bc39bc0d6475630bf2779e1e1ccfe965d93a7bf425be53236b252`); ревью r2 — коммит
`4a13b39aa`, `ur-11a/review-r2.md`, sha256
`bc97eca8c8ff27dc43945589a56ff9db41e7f4674d5632d450ff7930d481e67c`, вердикт
**APPROVED_FOR_RELEASE_PREPARATION**, `blocking=[]`, Reviewer `ses_df69dd4b4ffex9rOq03rtxq3Jw`;
кандидат `7b370e7b4` (implementation `51ac8dc6b`, base `0ee0d6b11`), ветка
`fix/ur-c-2-context-selection`; arch decision `628800dd0`. Карта:
`#ur_11a_bind_2026_11_24`, `#counts_2026_11_24_ur_11a`, `#gates_2026_11_24_ur_11a`.

Счётчики: unified-reply **262 = 175 V / 87 P** (было 172/90); UR-C **66 = 32 V / 34 P**
(PARTIAL без изменений — **4**: `UR-10`, `UR-10.0`, `UR-10.2`, `UR-10.5`). Whole UR-C не закрыт.

- [Rows / **VERIFIED**] `UR-11.1` — L1 fixed один раз, `window_budget=max(1,stage−fixed)`,
  trigger/reply исключены, `_cap_context(guard_only=True)` не режет, P0 полный или explicit
  overflow, `allocate_budget`/`select_l1_window` live=0, real `sqlite3.Row` Direct/Initiative.
  `UR-11.7` — legacy caps не читаются live L1, metadata legacy/no-op, значения/override сохранены.
  `UR-11.8` — P3 первым, сжатие со ссылкой, цельные P1, Dynamic default, без LLM-судьи.
  B1 (DB PK ≠ TG id) и B2 (Row) закрыты; `UR11-RFL-04` CLOSED.
- [Rows / **PENDING**] `UR-11` (umbrella) и `UR-11.4` — UR-11b; `UR-11.6` закрыт в UR-C-3 и не
  переоткрывается.
- [RFL / **open**] `UR11-RFL-01` — L1 остаётся отдельной window-проекцией (единый L1/L2-объект —
  UR-04.3); `UR11-RFL-02` — initiative memory/summary вне окна; `UR11-RFL-03` — P0 > stage:
  полный P0 + explicit overflow; `UR11-RFL-05` — reply-edge label: `[msg:]` = DB id, `reply_to` =
  TG id (pre-existing). Backlog-only: `UR11A-R2-NB1` (reply-parent lookup), `UR11A-R1-NB2`
  (метрики окна), `UR11A-R1-NB3` (pre-clip reply >4096), `UR11A-R1-NB4` (clock-тест, not
  attributable). `UR11B-RFL-01` — NOT_TRIGGERED.
- [Next / **UR-11b**] Ревью разрешает dispatch: base `7b370e7b4`, один writer; architect
  stop-condition `UR11B-RFL-01` (final fit/порядок writer-extras) сохраняется. Это решает
  Orchestrator; PM строки `UR-11`/`UR-11.4` не привязывал.
- [Gates / **unchanged total**] plan `0`; review/deploy/release `UR-C` на map-candidate
  `edd7d4725` — **66/72/72**. Состав review сместился **37/29 → 34/32**; три новые VERIFIED
  привязаны к slice-кандидату `7b370e7b4`. Probe в чекауте кандидата: review — 63 (у трёх строк
  ошибок нет); deploy — только `missing candidate-bound independent Reviewer approval`
  (review-артефакт в planning master, тесты/код в ветке). 6 `required dependency UR-A` остаются.
- [Boundaries] Deploy/SSH/LLM/прод не вызывались; proof — pytest + temp SQLite; production
  effective-config (composer/capacity/auto-budget, per-chat overrides) — release-гейт.
  `UR-11.1` VERIFIED в границах UR-11a; `UR-11.8` — в границах политики allocator'а окна.
  Owner QA не назначался; новых гейтов/очередей нет.

Дальше: **Orchestrator** — UR-11b (base `7b370e7b4`) и release preparation. Release-гейт
остаётся красным: 34 PENDING UR-C + dependency UR-A.

## Дополнения 2026-11-24 (UNIFIED-REPLY: следующий кластер — UR-10 proof, строго после UR-11b)

Основание: `plans/features/unified-reply/evidence/ur-10/next-cluster-2026-11-24.md`
(sha256 `9206078bb1d14589325f176688a0444e96d26cadb4b035cc44bafbc62109aa33`). Карта:
`#ur_10_plan_2026_11_24`. Счётчики **не менялись**: 262 = 175 V / 87 P; UR-C 66 = 32 V / 34 P.
Это план, не binding: статусы строк не менялись.

- [Cluster / **UR-10**] Строки `UR-10`, `UR-10.0`, `UR-10.2`, `UR-10.5` (все четыре
  оставшихся PARTIAL). Architect `628800dd0` §5.3 п.4 прямо допускает их после L1-фикса;
  UR-11a связан, условие выполнено. Инспекция `7b370e7b4`: 800-кап на semantic path снят
  (SXR-C2-01), `max_tokens=700` отсутствует, live L1 идёт `preallocated=True` +
  `line_chars=0` + `allocate_window_projection` (20/200 только legacy/floor), initiative L2 —
  общий `build_context_selection` и рендер без 12/200, L1-бюджет — `resolve_l1_context_budget`
  (model_capacity + auto_budget `direct.l1`, минимум slot/fallback, clamp ≤ available).
  Остаток — **candidate-bound доказательство**, не новая реализация.
- [Scope / **tests**] Новый `tests/test_ur_10_no_pre_truncation.py`: live L1 с >20 строками и
  длинными строками, legacy `preallocated=False` (compat 20/200), initiative L2 selection и
  рендер без 12/200, `resolve_l1_context_budget` (slot/fallback, ≤ available), отсутствие 800/700
  на active route. Falsification обязателен, код под тестом не подменять. Продуктовый фикс —
  только при доказанном дефекте и только `direct_l1.py`/L1-сайты `direct_chat_service.py`.
  Запрещены `direct_execution.py`/`llm_client.py` (UR-11b), `param_catalog.py`, `web/**`,
  `config/settings.py`, DDL, промпты, второй allocator.
- [Serialization / **strictly after UR-11b**] Параллельно нельзя: та же ветка
  `fix/ur-c-2-context-selection` (один writer), UR-11b меняет `direct_chat_service.py`
  (fallback/Writer-пути), binding UR-10 должен привязываться к tip, включающему UR-11b.
  Допустима только read-only prep lane (черновик тестов без коммита/продукта) от `7b370e7b4`.
- [Why not others] `UR-12.*`/`UR-21.*` — effective-config/UI (`param_catalog.py`/`web/**`,
  отдельный UR-F writer); `UR-13/13.1/13.4/13.8`/`BAN-03` — факт-конвейер/масштаб/пагинация;
  `UR-23.6/23.8` — устаревший `pending_reason`, нужен re-triage; `UR-RES-03`/`UR-09.9` —
  частично покрыты UR-11a, возможен отдельный малый re-triage.
- [Blockers / RFL] Блокер только serialization с UR-11b (не семантический). RFL без изменений:
  `UR11-RFL-01/02/03/05`, `UR11A-R1-NB2/3/4`, `URC2B-R2-NB-02/03`, `URC3-*`. Новых гейтов и
  очередей нет; owner QA не назначается; whole UR-C не закрывается.
- [Target] После успеха и ревью: 179 V / 83 P, UR-C 36 V / 30 P, **PARTIAL 4 → 0**.
  Release-гейт остаётся красным: 30 PENDING + dependency UR-A.

Дальше: **Orchestrator** — дождаться UR-11b candidate, затем dispatch UR-10 proof (один writer,
base = UR-11b tip). Параллельно сейчас допустим только UR-21/UR-F lane (Architect §5.3 п.3)
и read-only prep.


## Дополнено 2026-11-24 (QRNG IBM P5 + UI corrective intake)

- [VMQ-ONTO-01 / QRNG / `BL-QRNG-UI-RESERVE-STATE-2026-11-24`, UI показывает «не в резерве» для действующего fallback и может потерять LfDR при сохранении, severity **high (product/data-path)**] Источник: owner chat 2026-11-24, `plans/owner_inputs/2026-11-24-qrng-ibm-p5-ui-correction.md`. Код-подтверждённая причина: `web/app.js::randomFallbackRows()` строит список только из сохранённого `random.fallback_order`; PG-only json при отсутствии строки синтезируется как `null`, поэтому все не-primary помечаются «не в резерве», тогда как runtime использует заводской effective order, а DTO `random.fallback_order` — производное `effective[1:]`, не сохранённая настройка. Включение ANU из ложного пустого состояния сохраняет частичный порядок и может молча удалить LfDR. **Disposition:** не отдельная задача/очередь; владелец — новая строка `QAN-REC-UI-06` (P0) в `requirements-map-qrng-recovery-2026-11-17.json`. Evidence: `plans/features/vmq-onto-01/evidence/qrng-p5-ui/intake-2026-11-24.md` §3. Live raw value PM не читал; Builder/Reviewer снимают read-only.
- [VMQ-ONTO-01 / QRNG / `BL-QRNG-IBM-RUNTIME-DEP`, зависимость `qiskit-ibm-runtime`/`qiskit` для P5, severity **medium (packaging/release risk)**] Официальный IBM API требует `qiskit-ibm-runtime`; в текущем `requirements.txt` qiskit/numpy отсутствуют. Риск: размер образа, wheels/rust-расширения, import-time/память, pinned-версия и совместимость с Python на production. **Disposition:** не отдельный продукт-фикс; часть P5A (`QAN-REC-IBM-01`). Обязательны проверенный пин, lazy import на hot path, targeted install/import/timeout checks и release notes; при несовместимости — остановиться и вернуть узкое решение, не подменять Sampler симулятором.
- [QRNG / существующие `BL-QRNG-LFDR-CONNECT-BUTTON`, `BL-QRNG-DUP-PREFIX`] При следующем касании `web/app.js`/`web/index.html` (UI-07/P5B) закрыть известные next-touch пункты: disabled-кнопка LfDR с честной причиной и дубли префиксов в шапке модуля. Отдельную задачу/лейн не создавать; acceptance `QAN-REC-UI-07` они не расширяют.
- [QRNG / evidence semantics / `BL-QRNG-FALLBACK-ORDER-DTO`, `random.fallback_order` в `/api/status` — effective-производное, не сохранённая настройка, severity **low (evidence/reporting trap)**] В `services/mca_random_source.py::resolve_selection` DTO получает `fallback_order=tuple(effective[1:])`; сохранённое raw-значение и его состояние — только `fallback_order_raw`/`fallback_order_state`. Будущие отчёты/ревью не должны цитировать `fallback_order` как «сохранённую настройку»; для UI-06 использовать raw/state. Evidence: `intake-2026-11-24.md` §3.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-11b: binding, UR-11.4 + umbrella UR-11 VERIFIED)

Основание: `plans/features/unified-reply/evidence/ur-11b/binding-2026-11-24.md`
(sha256 `faa7045934e76310c99f105c1375c7da698d4320c299d5ac11a5a3246854c9ee`); ревью r3 — коммит
`0f02d3a00`, `ur-11b/review-r3.md`, sha256
`a471b14708060db167b4909228a90b72b075edccf7cc6e50dc2e92c0ac4a9517`, вердикт
**APPROVED_FOR_RELEASE_PREPARATION**, `blocking=[]`, Reviewer `ses_df64ec9b5ffeHgEh6sBFlL3Wr7`;
кандидат `a5dbc26f6` (base `5261f3db5`), ветка `fix/ur-c-2-context-selection`.
Карта: `#ur_11b_bind_2026_11_24`, `#counts_2026_11_24_ur_11b`, `#gates_2026_11_24_ur_11b`.

Счётчики: unified-reply **262 = 177 V / 85 P** (было 175/87); UR-C **66 = 34 V / 32 P**
(PARTIAL без изменений — **4**: `UR-10`, `UR-10.0`, `UR-10.2`, `UR-10.5`). Whole UR-C не закрыт.

- [Rows / **VERIFIED**] `UR-11.4` — Writer fallback пересобирает payload на той же selection
  с теми же приоритетами; anchored media/voice/dig/ev-note/evidence/closing/history_assembly
  считаются один раз; Initiative default final fit без fallback-модели; при неудаче —
  capacity-only prepared с primary budget, фактическим payload и явным overflow, primary-as-is
  не отправляется; success path без legacy adapter. `UR-11` (umbrella) — закрыт составом
  `11.1/11.7/11.8` (UR-11a) + `11.4` (UR-11b); единственный allocator composer на
  `model_capacity/auto_budget`, учёт один раз.
- [RFL / **closed**] `UR11B-RFL-01` — anchored fixed-block recompose реализован.
- [RFL / **backlog**] `UR11B-RFL-02` — legacy/tool adapter primary-as-is (вне writer-пути
  UR-11.4); `UR11B-RFL-03` — tool/single Writer selection factory, pre-existing.
- [Nonblocking / test-scope] `UR11B-F10` — Initiative fallback-recompose с fallback-моделью
  только в probe, не в suite; `UR11B-F7` (fixture 11000→11400) и `UR11B-F8` (tiny 40→450) —
  fixture headroom, assertions не ослаблены; `UR11B-F4` — legacy/tool primary-as-is.
- [Next / **UR-10 proof**] Dispatch разрешён **только с accepted HEAD `a5dbc26f6`**
  (`ur10_dispatch: ONLY_AFTER_ACCEPTED_HEAD`). План/scope — `#ur_10_plan_2026_11_24`,
  `evidence/ur-10/next-cluster-2026-11-24.md`; один writer, тесты-доказательство
  4 PARTIAL-строк, без новых контрактов.
- [Gates / **unchanged total**] plan `0`; review/deploy/release `UR-C` на map-candidate
  `edd7d4725` — **66/72/72**. Состав review сместился **34/32 → 32/34**; `UR-11`/`UR-11.4`
  привязаны к slice-кандидату `a5dbc26f6`. Probe в чекауте кандидата: review — 64 (у двух строк
  ошибок нет); deploy — только `missing candidate-bound independent Reviewer approval`
  (review-артефакт в planning master, тесты/код в ветке). 6 `required dependency UR-A` остаются.
- [Boundaries] Deploy/SSH/LLM/прод не вызывались; proof — pytest/harness; production
  effective-config и реальные fallback-модели — release-гейт. `UR-11.4` VERIFIED в границах
  Writer fallback/final fit; legacy/tool — RFL-02. Owner QA не назначался; новых гейтов/очередей нет.

Дальше: **Orchestrator** — dispatch UR-10 proof от `a5dbc26f6`; release-гейт красный
(32 PENDING UR-C + dependency UR-A), whole UR-C не закрыт.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-10: binding, 4 PARTIAL -> VERIFIED)

Основание: `plans/features/unified-reply/evidence/ur-10/binding-2026-11-24.md`
(sha256 `614d5c447cff43db8c606ca403ba0a5b035a210deeb03550d8120174dec5d26d`); ревью r1 — коммит
`b7f6b2149`, `ur-10/review-r1.md`, sha256
`83ebbd68dd1d0cee397d10e5a4853277547959b8cc63ca48eb6290a475c857a7`, вердикт **APPROVED**,
`blocking=[]`, Reviewer `ses_df5e9a096ffeueIe16zu3NdVFT`; кандидат `1fa1fbc22`
(base `a5dbc26f6`), **product diff 0** (tests-only). Карта: `#ur_10_bind_2026_11_24`,
`#counts_2026_11_24_ur_10`, `#gates_2026_11_24_ur_10`.

Счётчики: unified-reply **262 = 181 V / 81 P** (было 177/85); UR-C **66 = 38 V / 28 P**,
**PARTIAL 4 -> 0**. Whole UR-C не закрыт.

- [Rows / **VERIFIED**] `UR-10` — active L1 26 строк, L2 direct/initiative из full selection,
  legacy 20/200 отдельно. `UR-10.0` — 800/700/12/200 сняты с active route, legacy сохранён.
  `UR-10.2` — current/reply полные, reply-маркеры, нет второго cut; tight budget P1 честный.
  `UR-10.5` — `resolve_l1_context_budget`: model window + fallback min, slot meta.
  Falsification: 10 мутаций, 8 падают; M1a/M10 обоснованно PASSED.
- [NB / **backlog**] `UR10-R1-NB-01` (meta-assert'ы), `NB-02` (избыточный `line_chars` в
  preallocated), `NB-03` (внутренности резолвера), `NB-04` (усилить tight-budget тест);
  `UR11A-R1-NB3` (reply >4096) — pre-existing.
- [Gates / **unchanged total**] plan `0`; review/deploy/release `UR-C` на map-candidate
  `edd7d4725` — **66/72/72**. Состав review сместился **32/34 -> 28/38**; четыре строки
  привязаны к slice-кандидату `1fa1fbc22`. Probe: review 62 (строки ошибок не дают), deploy —
  только approval (review-артефакт в planning master). 6 `required dependency UR-A` остаются.
- [Boundaries] Deploy/SSH/LLM/прод не вызывались; proof — pytest/harness; production
  effective-config — release-гейт. Оконный proof изолирует бюджет monkeypatch'ем (UR-10.5 —
  реальная функция, внутренности инжектированы). Owner QA не назначался; новых гейтов нет.

Дальше: следующий кластер UR-C (см. отдельный раздел ниже) и release preparation.

## Дополнения 2026-11-24 (UNIFIED-REPLY: следующий кластер — UR-12 summary/watermark)

Основание: `plans/features/unified-reply/evidence/ur-12/next-cluster-2026-11-24.md`
(sha256 `420265fa1aafb18c221c8c2c56f921ead871d782f6b534424e2638ba772df427`). Карта:
`#ur_12_plan_2026_11_24`. Счётчики **не менялись**: 262 = 181 V / 81 P; UR-C 66 = 38 V / 28 P.
Это план, не binding.

- [Cluster / **UR-12**] Строки `UR-12.1`, `UR-12.2`, `UR-12.3`, `UR-12.5`. Поведение уже
  реализовано: `running_summary_decision` (summary_memory.py:670) live по watermark/вытеснению
  (:3968), singleflight ON через TaskSupervisor (:3986, ADR-1027-7 D8), `level2_advance_decision`
  (:738, live :4177), TTL — только хранение. Остаток — **metadata-only в param_catalog**:
  `fill_ratio=no_op`, `running_summary_tail=legacy/internal`, `level2_min_raw_count=legacy`,
  `global_context_limit=active soft bound` + честные тексты, и tests-only proof.
  `UR-12.4` (UI охват/новизна) отложен к UR-21.12/UR-F.
- [Scope / **tests + param_catalog**] Новый `tests/test_ur_12_summary_watermark.py`:
  watermark/вытеснение, live-триггер, singleflight coalesce (fake supervisor, без sleep),
  tail-независимость L1/L2, soft bound + retrieval старше лимита, effective_meta. Продуктовый
  диф — только `services/param_catalog.py` (ключи settings остаются для compat); при
  необходимости менять summary-поведение/UI — stop.
- [Serialization / **QRNG barrier**] QRNG P5A/UI-06 сейчас владеет `services/param_catalog.py`
  и `web/app.js`; UR-12 **не стартует параллельно** на param_catalog — только после коммита
  QRNG-кандидата (или согласованного file-lock), один writer на файл. Read-only prep lane
  (черновик тестов/diff метаданных) допустим.
- [Why not others] `UR-21.*` (14) — web/app.js занят QRNG UI-06 + Playwright/UR-F;
  `UR-13/13.1/13.4/13.8`/`BAN-03` — масштаб/пагинация/факт-конвейер; `UR-23.6/23.8` — нужен
  re-triage; `UR-RES-03`/`UR-09.9` — частично покрыты UR-10/UR-11a, закроют 2 строки.
- [Blockers / RFL] Блокер только serialization с QRNG. RFL без изменений:
  `UR11-RFL-01/02/03/05`, `UR11A-R1-NB2/3/4`, `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`,
  `URC3-*`. Новых гейтов/очередей нет; owner QA не назначается; whole UR-C не закрывается.
- [Target] После успеха и ревью: 185 V / 77 P, UR-C 42 V / 24 P. Release-гейт красный:
  24 PENDING + dependency UR-A.

Дальше: **Orchestrator** — дождаться освобождения `param_catalog.py` от QRNG, затем dispatch
UR-12 (один writer); `UR-12.4` — в UI-кластер UR-21.12.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-12: binding, 3 VERIFIED, 12.1 PARTIAL)

Основание: `plans/features/unified-reply/evidence/ur-12/binding-2026-11-24.md`
(sha256 `560413b1e78e02aebbd37fe966ca30e897ad24ec11148eb3ecea8f93a024d215`); ревью r1 — коммит
`3c2081f17`, `ur-12/review-r1.md`, sha256
`9cf6056d1176bb881a0a785b8d06e134baaa7c9a78e1400b2ab1508b93e55a54`, вердикт **APPROVED**,
`blocking=[]`, Reviewer `ses_df512181dffeZVEeMMRcBJJQ0N`; кандидат `b78c28efe`
(base `1fa1fbc22`), metadata + tests (param_catalog +32/−8, 8 тестов). Карта:
`#ur_12_bind_2026_11_24`, `#counts_2026_11_24_ur_12`, `#gates_2026_11_24_ur_12`.

Счётчики: unified-reply **262 = 184 V / 78 P** (было 181/81); UR-C **66 = 41 V / 25 P**,
PARTIAL **1** (`UR-12.1`). Whole UR-C не закрыт.

- [Rows / **VERIFIED**] `UR-12.2` — tail читается только сборкой конспекта, окно от него не
  зависит. `UR-12.3` — level2 по непокрытому диапазону/watermark, тот же диапазон не
  пересобирает, текст не перезаписывается, DDL нет. `UR-12.5` — soft bound 100 и retrieval
  старше границы (real SQLite FTS), без расширения до 1000.
- [Row / **PARTIAL** `UR-12.1`] Backend доказан (no_op, watermark-триггер, singleflight
  coalesce), но literal acceptance «CHAT_CONTEXT_FILL_RATIO удалён из пользовательской
  настройки» не выполнен: ключ видим/редактируем в UI (`hidden=False`, `per_chat=True`).
  Удаление поля — **UR-21.08/UR-F** (`web/**` вне среза). Строка остаётся PENDING + PARTIAL,
  `covers_row_acceptance=false`; dependency зафиксирована в `ur_12`.
- [NB / **backlog**] `UR12-R1-NB-01` — устаревшие docs/README/settings-комментарии;
  `NB-02` — `active_consumer` level2 неточен; `NB-03` — усилить real-FTS retrieval proof.
- [Gates / **unchanged total**] plan `0`; review/deploy/release `UR-C` на map-candidate
  `edd7d4725` — **66/72/72**. Состав review **28/38 → 25/41**; три строки привязаны к
  slice-кандидату `b78c28efe`. Probe: review 63 (12.1 mandatory, 12.2/3/5 ошибок не дают),
  deploy — 12.1 mandatory, у трёх только approval (review-артефакт в planning master).
  6 `required dependency UR-A` остаются.
- [Boundaries] Deploy/SSH/LLM/прод не вызывались; visual gate не применялся (`web/**` не
  менялся); 12.1 не заявляется VERIFIED; 12.4 — UR-21.12/UR-F. Owner QA не назначался;
  новых гейтов нет.

Дальше: следующий кластер UR-C (отдельный раздел ниже) и release preparation.

## Дополнения 2026-11-24 (UNIFIED-REPLY: следующий кластер — UR-13 memory types/scale)

Основание: `plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md`
(sha256 `f682e8f2ed5d0873fa6e447c730f6c3eb55a6172c8417863d4497959bda65ffc`). Карта:
`#ur_13_plan_2026_11_24`. Счётчики **не менялись**: 262 = 184 V / 78 P; UR-C 66 = 41 V / 25 P.

- [Cluster / **UR-13**] Строки `UR-13`, `UR-13.1`, `UR-13.4`, `UR-13.8`, `UR-BAN-03` — последний
  не-UI продуктовый блок. Уже реализовано: KIND-таксономия и `claim_envelope` факт-гейт
  (joke/roleplay/question/hypothesis/bot_statement), `get_recent_messages` пагинация 500 +
  LIMIT в `get_smart_window`/FTS/`search_long_term`, identity-prior (UR-13.6) и real-FTS
  old-branch (UR-09.1) доказаны в UR-C-3. Остаток — candidate-bound proof типов/гейта,
  bounded reads на большом seed (≥20k) и «хранилища/провайдер прежние».
- [Scope / **tests + read-path**] Новый `tests/test_ur_13_memory_types_scale.py`; продуктовый
  фикс — только при доказанном дефекте и только read-path (`claim_envelope.py`,
  `mca_retrieval_context.py`, `database.py` без DDL, `summary_memory.py`). Запрещены
  схема/DDL/миграции, эмбеддинги/провайдер/переиндексация, `web/**`, `param_catalog.py`,
  `mca_random_source.py`, `requirements.txt`, промпты/пороги, второй allocator.
- [Serialization / **QRNG parallel OK**] QRNG P5A/UI-06 владеет `mca_random_source.py`,
  `web/app.js`, `param_catalog.py`, `requirements.txt`; UR-13 — другие файлы, поэтому
  допустим отдельный worktree параллельно. Planning-файлы (карта/backlog) — один writer.
  UI-трек (`UR-21.*`, `UR-12.1`, `UR-12.4`) остаётся заблокированным QRNG web.
- [Honest limits] «Миллионы» буквально не симулируются: большой seed + инвариант
  bounded/LIMIT + фактическое число строк; PostgreSQL отдельно не прогоняется (SQLite real +
  static/code, production — release-гейт). Если нужен DDL/провайдер/UI — stop.
- [Why not others] `UR-21.*` (14) + 12.1/12.4 — web/app.js занят QRNG UI-06/07, нужен
  Playwright/visual gate; `UR-23.6/23.8` — re-triage self-repeat/ledger; `UR-RES-03/09.9` —
  частично покрыты UR-10/UR-11a, закроют 2 строки.
- [Blockers / RFL] Блокеров нет. RFL без изменений: `UR12-R1-NB-01/02/03`, `UR11*`,
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`. Новых гейтов/очередей нет; owner QA
  не назначается; whole UR-C не закрывается.
- [Target] После успеха и ревью: 189 V / 73 P, UR-C 46 V / 20 P. Release-гейт красный:
  20 PENDING + dependency UR-A.

Дальше: **Orchestrator** — dispatch UR-13 в отдельном worktree (параллельно QRNG допустимо),
один writer; UI-трек — после освобождения `web/app.js`.

## Дополнения 2026-11-24 (QRNG: P5A r8 REVIEW + UI-06 VERIFIED; следующий UI-07/P5B)

Основание: `plans/features/vmq-onto-01/evidence/qrng-p5-ui/binding-2026-11-24.md`
(sha256 `a28fba42de07d9254e69148610ef5a7e3d0b075b56126b62dea7c469e11c9a07`);
P5A r8 — `review-p5a-r8.md` (`92447d535`, sha256
`cf0dbe2b7b45f6f4415ed2d391ea18e415bcfa4340bda610a1bf5cabdccde5fa`),
**APPROVED_FOR_LIVE_PREP** (seam-only), candidate `d47714761`; UI-06 — `review-ui06-r1.md`
(`196447979`, sha256 `8b29ca12ca2c031ed66d4456de452f84b9b5adc5363dcdc8867d83a1675640d3`),
**APPROVED**, candidate `93a06c1f7`.

Счётчики QRNG: **36 = 22 V / 4 REVIEW / 9 READY_FOR_LIVE / 1 PENDING** (было 21/1/9/5).
`QAN-REC-UI-06` → **VERIFIED**; `QAN-REC-IBM-01/02/03` → **REVIEW** (не VERIFIED:
live/postdeploy); `QAN-REC-UI-07` остаётся PENDING. Whole QRNG/P5 не закрыт.

- [Rows / **REVIEW**] IBM-01/02/03 — P5A r8 seam-only: live lease/settlement, restart/recovery
  по job ID, takeover/quarantine без второго paid job. VERIFIED только на deployed SHA +
  live read-only check + bounded hardware smoke; fake/simulation не засчитывается.
- [Rows / **VERIFIED**] UI-06 — selected/effective/saved/factory state, draft/Save/Cancel,
  live []/null, invalid-primary; node QRNG-UI06-OK + pytest 48 + Playwright/BU 1440/1280/390/320,
  pageerror=[]. UI-07 PENDING.
- [Live blockers / **external**] `qiskit-ibm-runtime==0.52.1` (pin/lazy import/размер),
  IBM key/CRN владельца через защищённые поля (внешний доступ, **не product gate**),
  read-only account/instance/QPU check, 1-job hardware smoke, refill→pool→draw,
  restart/no-resubmit, live overlap/rotation, fallback, `max_inflight=1`.
- [Gates / **red honestly**] plan `0`; review VMQ-Q0 `2`; review VMQ-Q0-IBM `3`
  (гейт для postdeploy-only требует READY_FOR_LIVE, а статус REVIEW — по решению dispatch/review);
  deploy `6`; release `15`. Не форсировалось; whole QRNG не закрыт.
- [Next / **UI-07**] `plans/features/vmq-onto-01/evidence/qrng-p5-ui/next-ui07-2026-11-24.md`
  (sha256 `1510933e628cfdd8c2877a53f935b2fbb4d2c3a83457e1ac4fc7b7f5ea19bddd`): компактный блок
  трёх провайдеров (состояние, остаток, last success, switch reason), свёрнутые секреты,
  IBM P5 card; `web/app.js`/`index.html`/`tests/js`; обязательный Playwright+BU visual gate
  1440/1280/390/320; backend/API/DB не менять. P5B — install/pin + read-only + live smoke.
- [Serialization] web/app.js свободен после UI-06; UI-07 — один writer. UR-13 — отдельный
  worktree (файлы не пересекаются). UR-21 ждёт web после UI-07. Planning — один writer.
- [Backlog] `P5A-R8-N01`, `P5A-R7-N01`, `P5A-R4-N01`, `P5A-N01..N04`;
  `RFL-UI06-R1-01..06` и `RFL-UI06-7..10` — backlog/UI-07. Новых гейтов/очередей нет;
  owner QA не назначается.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-13: binding, 13.1/13.4 VERIFIED, 3 PARTIAL)

Основание: `plans/features/unified-reply/evidence/ur-13/binding-2026-11-24.md`
(sha256 `8f8d9b982cc0ccb8f025abb796df56110688bb5e5d0d9b47c05c7dc5bc823a0a`); ревью r5 — коммит
`ef6d8bbb8`, `ur-13/review-r5.md`, sha256
`f4f8d5d27acda2fb6ac387c775dd8fbabd46fac79808df435d9bcd9433d1d787`, вердикт **APPROVED**,
`blocking=[]`, Reviewer `ses_df4f95546ffe9vRO1OxbRWm2Z1`; кандидат `1851389d5`
(base `f03d504ea`, original `b78c28efe`), ветка `fix/ur-13-memory-types`. Карта:
`#ur_13_bind_2026_11_24`, `#counts_2026_11_24_ur_13`, `#gates_2026_11_24_ur_13`.

Счётчики: unified-reply **262 = 186 V / 76 P** (было 184/78); UR-C **66 = 43 V / 23 P**,
PARTIAL **4** (`UR-12.1`, `UR-13`, `UR-13.8`, `UR-BAN-03`). Whole UR-C не закрыт.

- [Rows / **VERIFIED**] `UR-13.1` — новых хранилищ/провайдеров/модели эмбеддингов нет;
  config/requirements/индексация не тронуты. `UR-13.4` — KIND 5 типов; 24 roleplay-варианта
  gated; literal/B1/past accepted; joke/retell precedence; R4-B1 CLOSED.
- [Rows / **PARTIAL**] `UR-13` — SQLite/FTS ok, `retrieve`/graph/vector/lore только
  callable/hasattr, PG не прогнан. `UR-13.8` — 20k/4×≤500/2000/FTS старше окна;
  `get_smart_window`/`search_long_term` не упражнялись. `UR-BAN-03` — нет расширения лимитов +
  bounded одного канала; provenance/relevance не упражнялись. `UR-12.1` — UI-удаление fill ratio
  (UR-21.08/UR-F).
- [NB / **backlog**] `UR13-R5-NB-01` present-tense hypothetical; `NB-02` role-noun closed list;
  `NB-03` evidence reproducibility; `NB-04` retell pre-existing. Закрыты: R4-B1/R3-B1/R2-B1/
  R1-B1/R1-B2/R3-NB-02/03.
- [Gates / **unchanged total**] plan `0`; review/deploy/release `UR-C` на map-candidate
  `edd7d4725` — **66/72/72**; состав review **25/41 → 23/43**. Probe в worktree UR-13: review 64
  (13.1/13.4 ошибок не дают; 13/13.8/BAN-03 mandatory). 6 `required dependency UR-A` остаются.
- [Integration] `fix/ur-13-memory-types` — потомок `b78c28efe`; UR main
  `fix/ur-c-2-context-selection` fast-forward на `1851389d5` (конфликтов нет: `claim_envelope`
  vs `param_catalog`). Следующий UR-кластер — от `1851389d5`.

Дальше: следующий не-UI кластер (см. отдельный раздел) и release preparation.

## Дополнения 2026-11-24 (UNIFIED-REPLY: следующий кластер — UR-23 self-repeat/ledger)

Основание: `plans/features/unified-reply/evidence/ur-23/next-cluster-2026-11-24.md`
(sha256 `6705c71be7a4cd9b4b1536f37dc36424dc9fa919d33a7cc2a4cf01702046cdfc`). Карта:
`#ur_23_plan_2026_11_24`. Счётчики **не менялись**: 262 = 186 V / 76 P; UR-C 66 = 43 V / 23 P.

- [Cluster / **UR-23**] `UR-23.6` (самоповтор по смыслу/контексту, цитата по просьбе, без
  imitate-директивы) + umbrella `UR-23.8` (ledger после TTL, дата/адресат «вчера»,
  Summary/Initiative, старый самообман не факт, без style-anchor циклов). Основа уже VERIFIED:
  `23.1-23.5`, `23.7`, `UR-09.5`; новых контрактов не требуется.
- [Scope / **tests + read-path**] Новый `tests/test_ur_23_self_repeat.py`; при доказанном
  дефекте — `style_policy.py`, `prompt_registry.py` (imitate), `bot_output_ledger.py` read-path.
  Запрещены DDL/схема, `web/**`, `param_catalog.py`, `mca_random_source.py`, `requirements.txt`,
  ослабление промптов/порогов, второй allocator.
- [Serialization] Один writer на UR-ветке от `1851389d5` (UR main уже ff). QRNG UI-07 —
  отдельный web worktree, пересечения нет. UR-21 (14 строк) + `UR-12.1/12.4` ждут `web/app.js`
  после UI-07; их scope — `UR-21.02–21.18` + UI-часть 12.1/12.4, Playwright/BU visual gate.
- [Risks] loop-детект только точного повтора — semantic finite cases; 23.8 собирается из
  VERIFIED 23.1-23.5/23.7, не переоткрывать; TTL/ledger только read-path, иначе stop/PARTIAL.
- [Blockers / RFL] Блокеров нет. RFL без изменений: `UR13-R5-NB-01..04`, `UR12-R1-NB-01..03`,
  `UR11*`, `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`. Новых гейтов/очередей нет;
  owner QA не назначается; whole UR-C не закрывается.
- [Target] После успеха и ревью: 188 V / 74 P, UR-C 45 V / 21 P. Release-гейт красный:
  21 PENDING + dependency UR-A.

Дальше: Builder UR-23 (один writer) → независимое ревью → PM binding; UI-21 — после UI-07.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-23: binding, 23.8 VERIFIED, 23.6 PARTIAL)

Основание: `plans/features/unified-reply/evidence/ur-23/binding-2026-11-24.md`
(sha256 `0291abc27420a724591405502a61c8a1b20c80809454b1a6c53726f91fef2dae`); ревью r1 —
коммит `b8d96eece`, `ur-23/review-r1.md`, sha256
`4f709aab939273940044095d9d148278df395b17e498f513e41ebc0ddbc60edb`, вердикт **APPROVED**,
`blocking=[]`, Reviewer `ses_df4f95546ffe9vRO1OxbRWm2Z1`; кандидат `c58393660`
(base `1851389d5`), **product diff 0** (tests-only). Карта: `#ur_23_bind_2026_11_24`,
`#counts_2026_11_24_ur_23`, `#gates_2026_11_24_ur_23`.

Счётчики: unified-reply **262 = 187 V / 75 P** (было 186/76); UR-C **66 = 44 V / 22 P**,
PARTIAL **5** (`UR-12.1`, `UR-13`, `UR-13.8`, `UR-BAN-03`, `UR-23.6`). Whole UR-C не закрыт.

- [Rows / **VERIFIED**] `UR-23.8` — реальный ledger/DB: ответ после TTL из `mca_bot_outputs`,
  дата/адресат «вчера», Summary/Initiative в истории, authority=SUPPORTING, без style_anchors;
  основа 23.1-23.5/23.7/09.5 переиспользуется.
- [Row / **PARTIAL** `UR-23.6`] exact/n-грамм/local-context, снятие старой шутки, цитата по
  просьбе и отсутствие imitate-директивы доказаны; **semantic paraphrase не доказан**
  (`evaluate_duplicate=False`, локальный ремонт не снимает) — `UR23-R1-NB-01` backlog.
- [NB / **backlog**] `UR23-R1-NB-02` (quote test strength), `NB-03` (self_referential
  константа), `NB-04` (static anchor check). Не блокеры.
- [Gates / **unchanged total**] plan `0`; review/deploy/release `UR-C` на map-candidate
  `edd7d4725` — **66/72/72**; состав review **23/43 → 22/44**. Probe в worktree UR main:
  review 65 (23.8 ошибок не даёт). 6 `required dependency UR-A` остаются.
- [Next / **UI-21 conditional**] UI-21 (14 строк) + UI-часть `12.1/12.4` — только после
  APPROVED/accepted QRNG UI-07 (сейчас review running, `web/app.js` занят); план/условия —
  отдельный артефакт `next-ui21-2026-11-24.md`. Fallback при задержке UI-07 — non-UI
  `UR-RES-03`/`UR-09.9`.

Дальше: Orchestrator — дождаться UI-07, затем dispatch UI-21 (один writer web); либо fallback
UR-RES при задержке. Release-гейт красный: 22 PENDING + UR-A.

## Дополнения 2026-11-24 (UNIFIED-REPLY: условный план UI-21 + UI-часть 12.1/12.4)

Основание: `plans/features/unified-reply/evidence/ur-23/next-ui21-2026-11-24.md`
(sha256 `1fbb2021deb6167ecf97aa7a54201d379826bfd15737238b69063bc14bc8000c`). Карта:
`#ui21_plan_2026_11_24` (PLANNED_CONDITIONAL). Счётчики **не менялись**: 262 = 187 V / 75 P;
UR-C 66 = 44 V / 22 P.

- [Condition / **UI-07**] UI-21 (`UR-21.02–21.18`) + UI-часть `UR-12.1/12.4` стартует только
  после APPROVED/accepted **QRNG UI-07**; сейчас review running, `web/app.js` занят. Один writer
  на `web/**`; смешивать с QRNG нельзя.
- [Scope / **web**] `web/app.js`, `web/index.html`, `web/static/app.css` (при необходимости),
  `tests/js/*`, `tests/test_webapp_js_unit.py`. Backend/API/DB/params не меняются: только
  существующие `effective_meta`/`/api/status`/inspector DTO. Новый DTO — stop.
- [Groups] (A) settings semantics/labels/removals: limits/context/thread/hops, fill-ratio removal,
  summary tail/min-raw/TTL, budget ratios/reserve; (B) inspector/status: used-vs-setting,
  reduction reason, coverage/watermark; (C) mobile/history: компактность, без horizontal scroll.
- [Visual gate] Playwright + Browser Use 1440/1280/390/320, `scrollWidth==viewport`,
  `pageerror=[]`, accessibility/reduced-motion; без gate UI-21 не VERIFIED.
- [Fallback / **non-UI**] Если UI-07 задерживается — dispatch `UR-RES-03` + `UR-09.9` (trace/render
  proof: 800/12×200/max700 уже сняты UR-10, единый allocator — UR-11a). UI-21 не начинать.
- [Blockers / RFL] Семантических блокеров нет: UR-11a/UR-12/UR-23 backend VERIFIED. RFL без
  изменений: `UR23-R1-NB-01..04`, `UR13-R5-NB-01..04`, `UR12-R1-NB-01..03`, `UR11*`,
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`. Новых гейтов/очередей/owner QA нет.
- [Target] После UI-21: +16 строк (21.02–21.18 + 12.1/12.4) при успешном ревью; whole UR-C
  остаётся открытым до закрытия остальных (13/13.8/BAN-03, 23.6, RES/09.9).

Дальше: Orchestrator ждёт UI-07 accept → dispatch UI-21 (один web writer) с visual gate;
при задержке — UR-RES fallback.

## Дополнения 2026-11-24 (QRNG UI-07: binding, 23 V / 0 P; P5B external)

Основание: `plans/features/vmq-onto-01/evidence/qrng-p5-ui/binding-ui07-2026-11-24.md`
(sha256 `30b5877a9d5d311ebf0946c53265c55503c1a7f0739c29e25e76d2a7e5255796`); ревью UI-07 —
коммит `3cd6270f3`, `review-ui07-r1.md`, sha256
`cd4c6513fbf832d69c908515610a4fd068c893e4e7c743a3e2a82dcabe4ae5eb`, **APPROVED**, Reviewer
`ses_df5a3f54cffe2tgbzjBdYBmhPr`; кандидат `26aadf208` (product/test `8097c0b9e`, base
`93a06c1f7`). Карта: `#binding_ui07_2026_11_24`, `#gates_2026_11_24_ui07`.

Счётчики QRNG: **36 = 23 VERIFIED / 4 REVIEW / 9 READY_FOR_LIVE / 0 PENDING** (было 23/4/9/1).
`QAN-REC-UI-07` → **VERIFIED**; UI-06 остаётся VERIFIED; IBM-01..03 REVIEW (live/postdeploy).
Whole QRNG/P5 не закрыт.

- [Row / **VERIFIED**] UI-07 — компактный адаптивный блок IBM/ANU/LfDR: state/reserve/quarantine/
  last receipt/attributable last reason, IBM `adapter_not_implemented` без выдуманных значений,
  секреты в закрытом блоке, 390/320 без overflow; Playwright+Browser Use 1440/1280/390/320,
  pageerror/consoleErrors [].
- [NB / **backlog**] `RFL-UI07-R1-01/02` (глобальная ANU-scoped строка, IBM adapter-as-switch),
  `R1-03` (full history не требуется DTO), `R1-04/07` (LfDR in-memory/ANU wording), `R1-05`
  (IBM P5B placeholder), `R1-06` (stale P4 harness); `RFL-UI07-1..4`.
- [P5B / **external**] IBM VERIFIED только на deployed SHA + live: `qiskit-ibm-runtime==0.52.1`
  (pin/lazy import/размер), key/CRN владельца через защищённые поля (внешний доступ, **не
  product gate**), read-only account/instance/QPU check, 1-job hardware smoke, refill→pool→draw,
  restart/no-resubmit, live overlap/rotation, fallback, `max_inflight=1`. Fake/simulation не
  засчитывается.
- [Gates / **red honestly**] plan `0`; review VMQ-Q0 `2` (UI-06/UI-07 no-bound — evidence
  привязано к 93a06c1f7/26aadf208, map-candidate f68e7631d); review VMQ-Q0-IBM `3`
  (postdeploy-only требует READY_FOR_LIVE); deploy `6`; release `15`. Не форсировалось.
- [UI-21 / **separate writer**] Ветка `fix/ur-21-ui` (merge QRNG UI-07 + UR main `b054b8d35`) —
  единственный UI-writer; UI-21/12.1/12.4 conditional plan (`#ui21_plan_2026_11_24`) теперь
  разблокирован по web; запуск — Orchestrator.

Дальше: Orchestrator — dispatch UI-21 (web) и P5B (install/read-only/hardware smoke после
credentials). Whole QRNG/P5 не закрыт; новых гейтов/очередей/owner QA нет.

## Дополнения 2026-11-24 (UNIFIED-REPLY UI-21: binding, 14 строк; 21.11/21.18 partial)

Основание: `plans/features/unified-reply/evidence/ui21/binding-2026-11-24.md`
(sha256 `314743d8a9d742866e9e0d0925be117f7a03be9c98a178fde456c75f505de1f0`); ревью r1 — коммит
`9076cf085`, `ui21/review-r1.md`, sha256
`e18e3f8d6d6f474b05aca11b25cd4980a566be37175235b5abcd8ed285fafed5`,
**APPROVED_WITH_PARTIAL_ROWS**, Reviewer `ses_df5a3f54cffe2tgbzjBdYBmhPr`; кандидат `8cf500325`
(base `b054b8d35`, product/test `aec594fa7`), ветка `fix/ur-21-ui`. Карта:
`#ui21_bind_2026_11_24`, `#counts_2026_11_24_ui21`, `#gates_2026_11_24_ui21`.

Счётчики: unified-reply **262 = 201 V / 61 P** (было 187/75); UR-C **66 = 58 V / 8 P**,
PARTIAL **6** (`21.11`, `21.18`, `13`, `13.8`, `BAN-03`, `23.6`). Whole UR-C не закрыт.

- [Rows / **VERIFIED** (7)] `21.02/03/04/05/09/10/16` — смысловые подписи, legacy/read-only,
  Advanced, used-vs-setting; backend не менялся.
- [Rows / **VERIFIED-UI** (5)] `21.06/07/12/14` + `12.4` — presentation-only: фактическая
  глубина/hops/TTL/map/coverage видны, backend-параметры остаются (**RFL-UI21-2**).
- [Rows / **UI-hiding** (2)] `21.08` + `12.1` — fill ratio отсутствует в UI groups/search/inputs;
  backend key/permission/API сохранены (**RFL-UI21-4**); literal backend deletion не заявляется.
- [Rows / **PARTIAL**] `21.11` — legacy context-diagnostics без reason_code (**RFL-UI21-6**);
  `21.18` — reserve ratio editable/backend-active, model-aware replacement не доказан
  (**RFL-UI21-1**). Плюс прежние `13`, `13.8`, `BAN-03`, `23.6`.
- [Gates / **unchanged total**] plan `0`; review/deploy/release `UR-C` на map-candidate
  `edd7d4725` — **66/72/72**; состав review **22/44 → 8/58**. Probe в worktree UI-21: review 52
  (из UR-21 mandatory только 21.11/21.18). 6 `required dependency UR-A` остаются.
- [Boundaries] Только UI-presentation; backend/API/DB/params не менялись; production/TMA live
  и device 320/390 не проверялись. Owner QA не назначался; новых гейтов нет.

Дальше: финальный путь к релизу UR-C — отдельный артефакт `next-final-2026-11-24.md`
(классификация partials и release preparation).

## Дополнения 2026-11-24 (UNIFIED-REPLY: финальный путь UR-C — cluster A + решения B)

Основание: `plans/features/unified-reply/evidence/ui21/next-final-2026-11-24.md`
(sha256 `c49f8a977754d144928d6e47cf1d230bd95381c5bec052064a88bd76a280d75a`). Карта:
`#ur_c_final_path_2026_11_24` (PLANNED). Счётчики **не менялись**: 262 = 201 V / 61 P;
UR-C 66 = 58 V / 8 P.

- [Cluster A / **bounded, no Architect**] `UR-09.9`, `UR-RES-03`, `UR-BAN-03`, `UR-21.11` —
  proof блоков/единого allocator, caps+trace, provenance/relevance и аддитивное read-only
  `reason_code` в context-diagnostics. Без DDL/UI/params/промптов/порогов; один writer в UR-линии
  после сведения UI-21 (`8cf500325`).
- [Cluster B / **material decisions**] `UR-21.18` (model-aware reserve vs сузить acceptance до UI),
  `UR-23.6` (семантический слой vs finite n-грамм), `UR-13` (real PG vs SQLite+static PG-контракт),
  `UR-13.8` (literal millions vs bounded/LIMIT инвариант). Это Architect/owner forks; PM acceptance
  не подменяет.
- [Release / **cannot start now**] 8 PENDING UR-C (preprod) + `required dependency UR-A` в
  map-candidate `edd7d4725`; delivery/future evidence не применим (строки не postdeploy).
  Гейты не ослабляются; `gates_waived: 0`.
- [P5B / **separate track**] QRNG IBM-01..03 REVIEW; package/key/CRN/QPU — внешние; не блокирует
  UR-C, но блокирует QRNG release (live-only VERIFIED).
- [Future/backlog, не блокеры строк] `RFL-UI21-1..6`, `RFL-UI07-*`, `UR23-R1-NB-01..04`,
  `UR13-R5-NB-01..04`, `UR12-R1-NB-01..03`, `UR11*`, `UR10-R1-NB-01..04`,
  `URC2B-R2-NB-02/03`, `URC3-*`.
- [Serialization] A — один writer UR; B — read-only Architect/owner lane, затем точечный Builder;
  QRNG/UI — отдельный worktree. Новых задач/очередей/гейтов/owner QA нет.

Дальше: Orchestrator — merge UI-21 в UR-линию → dispatch cluster A → решения B → release
preparation. Release-гейт остаётся красным.

## Дополнения 2026-11-24 (UNIFIED-REPLY UR-C: final A+B1 binding и cluster C plan)

Основание: `plans/features/unified-reply/evidence/ur-c-final-a/binding-2026-11-24.md`
(sha256 `f9c6e8acfd74004058798592189bf1afed5e65b08a69a2659e28626360462cae`);
cluster A review — коммит `98a9a8e8e`, `ur-c-final-a/review-r1.md`, sha256
`a95735361e17951d06a61732c8f976e6fa1fd44a9ce9dd124a2682fe753f1948`,
**APPROVED_WITH_PARTIAL_ROWS**, Reviewer `ses_df459523dffeM70mPUg1Qox0to`, кандидат
`9312e7acc` (base `8cf500325`). B1 — кандидат `8919a7c2e`, review `fe254f1d`,
`ur-13/review-r6.md`, sha256 `fe254f1dec6afef74557315713ec8f58519d443abbf5861500b0213e00d3c1aa`,
**APPROVED**. Architect B — `710f8e223`
(`arch-final-b-2026-11-24.md`, sha256 `4be5f31d…`). Main UR line — `61d54788f`.
Карта: `#ur_c_final_bind_2026_11_24`, `#counts_2026_11_24_ur_c_final`,
`#gates_2026_11_24_ur_c_final`.

Счётчики: unified-reply **262 = 205 V / 57 P** (было 201/61); UR-C
**66 = 62 V / 4 P**, PARTIAL **4** (`21.11`, `21.18`, `RES-03`, `23.6`).
Whole UR-C не закрыт.

- [Rows / **VERIFIED** (4)] `UR-09.9` — один live selection/allocator, блоки и source
  refs, `allocate_budget=0`; `UR-BAN-03` — bounded reads + relevance/provenance
  (probe: старый relevant выжил против bulk); `UR-13` — real SQLite retrieve
  (lexical/graph/episode + vector fallback), PG companion NOT_APPLICABLE;
  `UR-13.8` — 20k seed, bounded 500, поиск старше окна. Literal PG/millions не
  заявляются (`URC-B-13.8-NB-01`).
- [Rows / **PARTIAL**] `UR-21.11` — backend `reason_code` аддитивен, legacy UI-карточка
  его не читает (**URCA-R1-03**); `UR-RES-03` — caps сняты/сохранены, anti-cycle
  cap/TTL только в `repetition_view`, не в production trace/API (**URCA-R1-02**);
  `UR-21.18` — reserve всё ещё ratio-based (**RFL-UI21-1**); `UR-23.6` — **не повышен**:
  Reviewer r1 (`4f709aab…`) оставил PARTIAL (semantic paraphrase не доказан);
  Architect `710f8e223` — не Reviewer verdict.
- [Correction] `UR-23.6` НЕ привязан по Architect decision; только узкий Reviewer
  verdict может повысить строку. Автоповышения нет.
- [Gates / **composition shift**] plan `0`; review `UR-C` **66** = 4 mandatory +
  62 no-bound; deploy/release **72** (+6 `required dependency UR-A`); map-candidate
  `edd7d4725`. Totals не форсировались.
- [Cluster C plan] `plans/features/unified-reply/evidence/ur-c-final-a/next-cluster-c-2026-11-24.md`
  (sha256 `d41bedbd8870d0f09a28b54e3deaa0bc59b3b0057a60699bfe3966002eb55777`),
  карта `#ur_c_cluster_c_2026_11_24`, base `61d54788f`, один writer:
  `UR-21.18` — `reserve=max(1024,min(model_max,target+256))`, target=
  `longform_max_output_tokens()`, ratio только fallback, env-rollback, source в
  DTO/событии/инспекторе; `UR-RES-03` — read-only `repetition` в
  context-diagnostics и одном production-событии; `UR-21.11` — legacy-карточка
  читает `reason_code`, unknown honest, visual gate; `UR-23.6` — только узкий
  Reviewer verdict (не Builder patch). Без DDL/QRNG/requirements/owner QA.
- [Release] пока нельзя: 4 PENDING UR-C + `required dependency UR-A`; после cluster C
  нужен PM binding на фактический candidate SHA и закрытие UR-A; гейты не ослабляются.
- [Future/backlog] `URCA-R1-01`, `URCA-R1-NB-02/03`, `URC-B-21.18-NB-01/02`,
  `URC-B-13.8-NB-01`, прежние `RFL-UI21-*`/`UR23-R1-NB-*`/`UR13-R5-NB-*`/
  `UR12-R1-NB-*`/`UR11*`/`UR10-R1-NB-*`/`URC2B-*`/`URC3-*` — не acceptance.
- [P5B/QRNG] IBM-01..03 REVIEW, external package/key/CRN/QPU; отдельный трек, не
  UR-C blocker, но блокирует QRNG release.

Дальше: Orchestrator — dispatch cluster C (один writer, base `61d54788f`), параллельно
read-only Reviewer decision по `UR-23.6`; затем PM binding и release preparation.

## Дополнения 2026-11-24 (UNIFIED-REPLY: final cluster C binding, UR-C 66/66; release plan + UR-A gap)

Основание: `plans/features/unified-reply/evidence/ur-c-final-c/binding-2026-11-24.md`
(sha256 `5a6cd004f9944b0b6491ce401acbc68d4c48f20af8289f535e9565588b099bbf`);
cluster C review — коммит `b80d7d961`, `ur-c-final-c/review-r1.md`, sha256
`e6e2db829951e49d6a3a2516484f571473a948956135d3fd6203a15fa67e8074`, **APPROVED**,
Reviewer `ses_df42b3ef2ffeG0GqfV02jWiyna`, кандидат `a2624fe4f` (base `61d54788f`,
evidence `9c6bfd0a4`). UR-23.6 — узкий r2 `ac8ceb703`, `ur-23/review-r2.md`, sha256
`26d9b8cb320a909a7d23204b39513d0740c13ec74a5b7d2f0753c3e0c8ad5197`, **APPROVED**.
Карта: `#ur_c_final_c_bind_2026_11_24`, `#counts_2026_11_24_ur_c_final_c`,
`#gates_2026_11_24_ur_c_final_c`, `#ur_a_dependency_gap_2026_11_24`,
`#ur_c_release_plan_2026_11_24`.

Счётчики: unified-reply **262 = 209 V / 53 P** (было 205/57); UR-C
**66 = 66 V / 0 P**, PARTIAL **0**. UR-C закрыт по строкам; release-гейт красный
из-за UR-A dependency.

- [Rows / **VERIFIED** (4)] `UR-21.18` — model-aware reserve
  `max(1024,min(model_max,target+256))`, ratio только fallback, source/model_max/target
  в DTO/событии/инспекторе, env rollback; `UR-RES-03` — read-only `repetition`
  (window/cap/ttl/ngram/source) в context-diagnostics и production-событии;
  `UR-21.11` — legacy-карточка читает `reason_code`, unknown honest, visual gate;
  `UR-23.6` — finite acceptance (generation-time own history + exact/n-грамм +
  deterministic tail removal), r1 PARTIAL superseded Reviewer r2.
- [Gates / **composition**] plan `0`; review `UR-C` **66** = **0 mandatory + 66
  historical no-bound** (map-candidate `edd7d4725` старый; все строки VERIFIED);
  deploy/release **72** = 66 no-bound + **6 `required dependency UR-A`**. Не форсировалось.
  Probe actual `a2624fe4f`: review 62 no-bound (4 новые привязаны); полный rebind 62
  исторических строк — шаг release assembly.
- [UR-A dependency / **blocker, не waived**] UR-A **21 = 15 V / 6 P**:
  `UR-RES-01`, `UR-01.7`, `UR-02.7` (PARTIAL) + `UR-30.1`, `UR-PKG-PARALLEL`,
  `UR-INTEG-MERGE`. Блокеры: полная трасса→UR-D/UR-G; row-level verdict для F4
  (`UR-01.7`; инкремент `79bd2f0ef` approved, но `rows_verified=false`); literal L2→
  UR-D/contract; зонтик UR-C/D/E; вторая L2→UR-D; merge-proof→UR-G. Все 6 preprod
  (`live_required=false`) → **delivery/future evidence не применим**. 15 VERIFIED и
  F3/F4 fix не переоткрываются.
- [Release plan] `plans/features/unified-reply/evidence/ur-c-final-c/release-plan-2026-11-24.md`
  (sha256 `7eaa74b92348684bfe13d1ddb814da1879d11ea4f7a7b774c3180dcecb8c3fe6`):
  base/rollback `b81ec52aa`/2.58.238, candidate `a2624fe4f`, proposed **2.58.239**,
  branch `release/unified-reply-ur-c-2.58.239`, DDL 0 (SQLite 48/PG 0), version pins
  + delta review, gate commands, deploy/health/identity/backup/rollback, postdeploy
  reserve/repetition/reason UI, QRNG separation.
- [QRNG / **separate**] Candidate includes only QRNG UI-06/07 (`b52c4cec9`, `8097c0b9e`,
  web/tests/evidence), both **VERIFIED preprod** (`QAN-REC-UI-06/07`); QRNG backend/IBM
  not included. QRNG map remains **23 V / 4 REVIEW / 9 READY_FOR_LIVE / 0 P**; IBM-01..03
  REVIEW postdeploy; P5B package/key/CRN/QPU — external, **not a UR-C blocker**; QRNG
  release separate, not DONE.
- [Release next action] Сначала dependency: закрыть/довести 6 UR-A строк или явное
  owner/Architect решение по зависимости; затем assembly/бамп, delta review, rebind на
  actual SHA, plan/review/deploy, выкат exact SHA, postdeploy evidence, release gate.
  Delivery не применим; новых гейтов/очередей/owner QA нет.

Дальше: Orchestrator — dependency work по UR-A (не PM waiver), затем release assembly
(DevOps/Builder) с delta review; QRNG IBM/P5B остаётся отдельным внешним треком.

## Дополнения 2026-11-24 (UNIFIED-REPLY: UR-A binding/rehome; dependency UR-C закрыт)

Основание: `plans/features/unified-reply/evidence/ur-a/binding-2026-11-24.md`
(sha256 `cf80f4326b727c416514678cd29b7b8d9f5b23d3839475f0e207cb7460c773a5`);
UR-01.7 narrow Review `0de3036a3`, `review-ur-01.7-2026-11-24.md`, sha256
`fbd48a412c1ee597fcc66cbe282b8c4bb09ea87565de21169b40db57f8ead903`, candidate
`a2624fe4f`, **APPROVED** (`row_recommendation=VERIFIED`). Architect `d39a0ed1c`,
`arch-ur-a-dependency-2026-11-24.md`, amendment `ur_a_dependency_scope_2026_11_24`.
Карта: `#ur_a_final_bind_2026_11_24`, `#ur_a_dependency_scope_2026_11_24`,
`#counts_2026_11_24_ur_a_final`, `#gates_2026_11_24_ur_a_final`.

Счётчики: unified-reply **262 = 210 V / 52 P** (было 209/53); **UR-A 16/16**;
**UR-D 21 = 18 V / 3 P**; **UR-G 50 = 33 V / 17 P**.

- [UR-01.7 / **VERIFIED**] Узкий row-level verdict: `TurnRequest` data-only, system prompt
  канонический, текст чата/сайта только в `role=user`, точный `[ГРАНИЦА ДОВЕРИЯ]` в обоих
  путях, tight-budget; 19 passed, файл теста байт-идентичен `b9b9317c7`. `URA-F4-NB-01`
  fallback adjudicated acceptable (test-only follow-up); `URA-F4-NB-03` spoofing residual.
- [Rehome / **ownership only**] `UR-RES-01`, `UR-30.1`, `UR-INTEG-MERGE` → **UR-G**;
  `UR-02.7`, `UR-PKG-PARALLEL` → **UR-D**. Изменены только `slice` + tracing
  (`rehomed_from`, `rehome_reason`, `rehome_class`, `rehome_authority`) и префикс
  `pending_reason`. Acceptance/live/tier/disposition/status/source не менялись;
  `slice-graph.depends_on` не менялся; `waived=0`. `slice-graph.json` `UR-A.status_note`
  обновлён (16/16, 5 строк перепривязаны).
- [Gates / **dependency closed**] plan `0`; review UR-C `66` = 0 mandatory + 66 historical
  no-bound; deploy/release `66` (было 72) — **0 `required dependency UR-A`**; остаются только
  historical candidate-binding, это работа release assembly. Не форсировалось.
- [Release plan / **updated**] `ur-c-final-c/release-plan-2026-11-24.md` sha256
  `e3eaa0ef925e270ce26e6f9614411e39aeadd728c9ebd3a7a1e342fb67d0b844`:
  `release_allowed_now=false`; блокер — assembly + rebind 66 UR-C + deploy/postdeploy,
  не UR-A. Точные inputs: base `b81ec52aa`/2.58.238, candidate `a2624fe4f`/evidence
  `9c6bfd0a4`, версия **2.58.239**, ветка `release/unified-reply-ur-c-2.58.239`;
  обязательны UR-A/B/C ancestry и QRNG UI-06/07 (`b52c4cec9`, `8097c0b9e`).
- [Merge-proof / **required at assembly**] `UR-INTEG-MERGE` теперь UR-G: нужен артефакт
  ancestry `b81ec52aa → RC`, diff-scope только UR + QRNG UI, отсутствие откатов чужих
  изменений, byte-identity owner-файлов; Reviewer подтверждает в delta review. PM может
  привязать `UR-INTEG-MERGE` (UR-G) этим артефактом досрочно; UR-C не блокируется.
- [Release next action] Assembly/бамп 2.58.239 + delta review; rebind 66 UR-C на actual
  release SHA; plan/review/deploy; выкат exact SHA; postdeploy evidence; release gate.
  Delivery не применим.
- [QRNG / **separate**] QRNG UI-06/07 входит как VERIFIED preprod; QRNG backend/IBM/P5B
  не входит. QRNG-карта **23 V / 4 REVIEW / 9 RFL / 0 P**; IBM-01..03 REVIEW postdeploy;
  IBM P5B external — не UR-C blocker, QRNG release отдельный.
- [Boundaries] Docs-only: продукт/тесты/конфиг/DDL/промпты/флаги не менялись;
  deploy/SSH/LLM не вызывались; owner QA/новых гейтов/задач/очередей нет.

Дальше: Orchestrator — release assembly (Builder/DevOps) от `b81ec52aa`, merge `a2624fe4f`,
bump 2.58.239, merge-proof + delta review, rebind 66 UR-C, затем deploy/postdeploy.

## Дополнения 2026-11-24 (UNIFIED-REPLY: RC 2.58.239 rebind — review/deploy gates 0)

Основание: `plans/features/unified-reply/evidence/release-2.58.239/rebind-2026-11-24.md`
(sha256 `81d7b5686f9db67074c922cac7f58c6835b02b8b5af46b2636ff975aac41294e`);
delta review `b8e510290`, `release-2.58.239/delta-review-r1.md`, sha256
`22ba7b69ceb5a5cb8b6f22aeae0afdbf816f263993d7562911247b4accd9a9ce`, **APPROVED**.
RC **`6123a1469`** (base `b81ec52aa`/2.58.238, functional `a2624fe4f`, evidence tip
`8bccc274`, version 2.58.239). Merge-proof — `ur-c-final-c/merge-proof-2.58.239.md`
(branch `8bccc274`, sha256 `1fa8eb82…`). Карта: `#release_rebind_2026_11_24`,
`#gates_2026_11_24_release_rebind`; `candidate_commit=6123a1469`.

- [Map / **rebind 66**] Все 66 UR-C строк получили candidate-bound evidence на actual RC:
  фактический row/cluster review (cluster C `b80d7d961`, UI-21 `9076cf085`, cluster A
  `98a9a8e8e`, UR-C-2b `9669c32f1`, UR-C-3 `17052073d`, UR-10 `b7f6b2149`, UR-11a
  `4a13b39aa`, UR-11b `0f02d3a00`, UR-12 `3c2081f17`, UR-13 r5/r6, UR-23 r1/r2) +
  `static` applicability от delta review. Статусы/acceptance/live/tier/disposition не
  менялись.
- [Counts / **unchanged**] unified-reply **262 = 210 V / 52 P**; UR-C **66/66**;
  UR-A **16/16**. Partial 0.
- [Gates / **clean**] `plan 0`; `review --slice UR-C --candidate 6123a1469` **0**;
  `deploy --slice UR-C --candidate 6123a1469` **0**; `release` **1** —
  `map deployed_commit does not match actual deployment` (deploy не выполнялся).
  `gates_waived=0`. Deploy target — exact **`6123a1469`**, не evidence tip `8bccc274`.
- [Delta review] `APPROVED`: version-only 32 files/35 pins; merge-proof clean (52 commits,
  0 deletions); `git diff a2624fe4f..6123a1469 -- web/ services/` пуст; tests 856/4
  base-identical; schema 48/DDL 0; QRNG backend/IBM/P5B отсутствует.
- [Stale pending_reason] В canonical master-карте у `UR-RES-03`/`UR-23.6` полей
  `pending_reason` нет; REL239-NB-01 относится к старому release-tree snapshot
  (`5d8c8598`), не к canonical map.
- [Release plan / **updated**] `ur-c-final-c/release-plan-2026-11-24.md` sha256
  `4bb655dc13f0a9adc26e0a919abd43411e9f0fde2249f46fcdfc795073bbf80b`:
  `REBIND_DONE_NO_DEPLOY`, `deploy_ready=true`, `deployed=false`; блокер — только
  deploy/postdeploy evidence. Rollback — code-only `b81ec52aa`, env
  `DIRECT_RESERVE_MODEL_AWARE_ENABLED=0`, DDL 0.
- [Deploy next action] Orchestrator: predeploy approval → deploy exact `6123a1469`
  (backup keep=2) → postdeploy health/identity/version/NRestarts/effective reserve +
  diagnostics/UI smoke → release gate. Delivery не применим.
- [QRNG / **separate**] UI-06 review `196447979`, UI-07 `3cd6270f3`; QRNG backend/IBM/P5B
  не входит; QRNG release отдельный, не UR-C blocker.
- [Boundaries] Docs/planning-only: продукт/тесты/конфиг/DDL не менялись; deploy/SSH/LLM
  не вызывались; owner QA/новых гейтов/задач/очередей нет.

## Дополнения 2026-11-24 (UNIFIED-REPLY: 2.58.239 deployed; release gate 0)

Основание: `plans/features/unified-reply/evidence/release-2.58.239/deploy-2026-11-25.md`
(commit `998e5c6ca`, sha256 `05f548d03afff1a5d14157d754ea5190930c107c3b7d323ca7544c2ec09d2384`,
verdict **DEPLOY_OK**); release plan `ur-c-final-c/release-plan-2026-11-24.md`
(sha256 `c743711d59300fe0028a024e694da81f3100eb32ba16bea5f7578dc9a9533629`).
Карта: `#release_deploy_2026_11_24`, `#gates_2026_11_24_release_deploy`;
`deployed_commit=6123a1469`, `deployed_release=2.58.239`.

- [Deploy / **OK**] Выложен **exact `6123a1469` / 2.58.239** (base/rollback `b81ec52aa`
  / 2.58.238; evidence tip `8bccc274` docs-only не выкладывался). Health 200 local+public,
  APP_VERSION 2.58.239, NRestarts 0, 1 процесс, SQLite 48/DDL 0, journal 0 ERROR/Traceback.
- [Backup/disk] `predeploy-258239-20261124T061843Z.db`, sha256 `f88fc8e0…`,
  quick_check ok, user_version 48; deploy pool keep=2; cleanup freed 5 245 775 872 B;
  free 54 956 621 824 B.
- [Flags] `DIRECT_RESERVE_MODEL_AWARE_ENABLED=ON`, `AUTO_BUDGET_RESOLVER_ENABLED=ON`,
  `MODEL_CAPACITY_RESOLVER_ENABLED=ON`; env overrides 0; настройки/chat-override не сбрасывались.
- [Probe] `output_reserve_source=ratio_fallback`, `model_max_output_tokens=null` —
  провайдер не отдаёт max-output; честная деградация по контракту, не дефект deploy.
- [Release gate / **0**] `plan 0`; `review 0`; `deploy 0`; **`release 0`**
  (`--candidate 6123a1469 --deployed-commit 6123a1469`). `gates_waived=0`.
  Строки/acceptance не менялись: **262 = 210 V / 52 P**, UR-C 66/66, UR-A 16/16.
- [Postdeploy observation / **pending, not blocker**] Живой Direct-turn не выполнялся
  (LLM запрещён в deploy-задаче); `context-diagnostics.available`, live `reason_code` и
  `repetition` остаются непроверенными до первого естественного turn. Это наблюдение,
  не release blocker; verified-live не заявляется. Owner QA не назначается.
- [Rollback] Не выполнялся; готовность code-only `b81ec52aa` (2.58.238), env
  `DIRECT_RESERVE_MODEL_AWARE_ENABLED=0`, DDL 0; backup на месте.
- [QRNG] UI-06 `196447979`, UI-07 `3cd6270f3`; IBM/P5B внешний, QRNG release отдельный,
  не UR-C blocker.
- [Boundaries] Только map/backlog/evidence; product/tests/config не менялись;
  deploy/SSH/LLM из PM-задачи не вызывались; новых гейтов/задач/очередей нет.

Дальше: release 2.58.239 закрыт; Orchestrator — post-closure queue validation и следующая
dependency-ready задача. Пассивное natural-turn наблюдение не занимает execution slot.

## Дополнения 2026-11-24 (UNIFIED-REPLY: next slice UR-C-CLOCK mapping после 2.58.239)

Основание: `plans/features/unified-reply/evidence/ur-c-clock/next-2026-11-25.md`
(sha256 `dc9f23163bef1a01189935f4b3080a6b2f084a723e094b773270d52d8fae66d0`).
Карта: `#ur_c_clock_next_2026_11_25`. Production **2.58.239 @ 6123a1469**, release gate 0;
unified-reply **262 = 210 V / 52 P**, UR-C 66/66, UR-A 16/16.

- [Queue scan / **next ready**] Smart-execution: unique mandatory REVIEW **7**
  (`SXR-L1-01/L4-01/L8-01` + 4 FC), PENDING 0; map rows duplicated by amendments.
  Self-diag: 206 unique = **166 V / 40 READY_FOR_LIVE**, PENDING 0; VMQ — 36 PENDING, но
  линия parked candidate-bound (Q0 `next_role=Builder+Architect`, IBM/provider external,
  активного writer lane нет); mod-acl M5C write blocked, M6 gated; p0-history/llm-vision
  WAITING_EXTERNAL; fc-trust/web-search awaiting dependency; PVR/behavior-gates
  blocked_by unified-reply. Единственный dependency-complete ready срез —
  **UR-C-CLOCK** (`depends_on UR-A/B/C`, все V).
- [Slice state / **27 = 17 V / 10 P**] V: `UR-24.1-24.4`, `UR-25.1/25.2/25.3/25.5/25.6`,
  `UR-26.1-26.5`, `UR-27`, `UR-27.1`, `UR-BAN-05` (24.2 закрыт UR-F). P: `UR-RES-08`,
  `UR-17.5`, `UR-24`, `UR-25`, `UR-25.4`, `UR-26`, `UR-26.6`, `UR-26.7`, `UR-27.2`,
  `UR-SCOPE-TIME-MANDATORY`. VERIFIED-строки не переоткрываются.
- [Production fact] `6123a1469` уже содержит `services/chat_clock.py`, `<Chat_Time_Context>`
  в Direct/Initiative/Factcheck/Summary, UI «Модули → Время» и
  `tests/test_ur_c_clock.py` (28 tests). Остаток — residual, не базовый ChatClock.
- [Remaining code/proof] `UR-25.4` relative-date resolver (`chat_clock.py`); `UR-26.6`
  clock meta в `search_service.py`/`youtube_summarizer_service.py` (user-facing calls);
  `UR-26.7` call-site matrix/финальный payload test (`llm_client`/`turn_trace`/
  `agentic_events`); `UR-27.2` Summary UTC interval + local calendar day/hours
  (`summary_generator`/`summary_memory`). Umbrella/process: `UR-24`, `UR-25`, `UR-26`,
  `UR-RES-08`, `UR-SCOPE-TIME-MANDATORY`, `UR-17.5` — binding/proof после decision.
- [Architect / **narrow required**] Не новый ChatClock, а scope/contract decisions:
  UR-24/UR-F boundary; 26.6 user-facing vs technical call-sites; 25.4 resolver contract;
  27.2 clock vs C-SCHED; 26.7 observability/write-scope; process row. Builder **не стартует**
  до freeze; base `6123a1469`, один writer, DDL 0. Target: UR-C-CLOCK **27/27 V**,
  global **220 V / 42 P**. Новых задач/очередей/гейтов/owner QA нет.

Дальше: Orchestrator — dispatch narrow Architect decision по UR-C-CLOCK; после freeze —
Builder на `6123a1469`; затем delta review/rebind/deploy. Пассивное natural-turn наблюдение
2.58.239 не занимает execution slot.

## UR-C-CLOCK review r1 non-blocking findings (2026-11-24)

Recorded from `plans/features/unified-reply/evidence/ur-c-clock/review-2026-11-25.md` (independent review of `0eba142e2`). The single blocking finding `URC-CLOCK-R1` (second per-chat timezone resolver in `worker_budget._chat_tz_name`) is corrected in the slice; everything below is BACKLOG ONLY, not a release blocker.

- `URC-CLOCK-N1` - `slot_claims` keeps its own calendar algorithm; candidate for the "single calendar math owner" cleanup after UR-C-SCHED.
- `URC-CLOCK-N2` - passing `chat_id` into `llm.generate` interacts with BYOK/budget attribution; behaviour not observed live (no LLM calls in review).
- `URC-CLOCK-N3` - `skip_reason` granularity is coarse (`no_time_block` covers several technical cases); refine only if telemetry needs the split.
- `URC-CLOCK-N4` - the p0im s6 oracle depends on environment settings (`SUMMARY_TIMEZONE` vs `CHAT_TIMEZONE`); make it explicit if the two ever diverge.
- `URC-CLOCK-N5` - scope table/bookkeeping drift between slice-graph and the arch §4 list (now referenced by the 2026-11-24 amendment).
- `URC-CLOCK-N6` - composed tool-turn case (Direct turn whose tool result carries its own clock block) not covered by a test.
- `URC-CLOCK-N7` - fallback-adapter log line could state the reason for a dropped block more explicitly.
- `URC-CLOCK-N8` - `refresh_time_context` style inconsistent with the rest of `chat_clock` (cosmetic).

## M5C MAC-S7-407 review outcomes (2026-11-24)

From `plans/features/mod-acl-ux-01/evidence/m5c/review-r2-407.md` (independent review, NEEDS_FIXES on the artifact only).

- Blocking `M5C-R2-407-B01` (being fixed): the proof's privacy attestation claimed `recommendation` was not read while `method.sql_core[1]` was `SELECT l.*`. No leak in the artifact; the attestation must be made literally true by re-executing with explicit columns.
- Accepted RFL: `R01` exact id of the previous window's zero-proposed job (data were in the same pass; only the printout was truncated) and `R02` per-lesson refusal reason (derivable read-only via `_preference_evidence`/`learning_enabled_for_chat`, so the "SQL cannot show it" wording was wrong).
- Backlog: `N01` 150+16 vs 164 and 294-233 vs 61 counters; `N02` 76 vs 72 parse and 4 555 vs 4 343 extracted (archive band explanation); `N03` 80/150 detail and 5 NULLs; `N04` 24h=3 jobs vs 57; `N05` §4 candidate framing.
- M5C is not closed by this row: 408/451/454/S15-1-07/AC-17 stay REVIEW and MAC-M5-01 PENDING; M6 only after M5C closure.

## Cognitive-memory research review - non-blocking findings (2026-11-25)

From `plans/features/vmq-onto-01/evidence/mem07/cognitive-research-review-r1.md` (independent review of the artifact `.../mem07/cognitive-memory-research.md`, sha256 `a28e9821...`, verdict APPROVED, 7/7 rows). Everything below is BACKLOG ONLY; the research task is closed and nothing here blocks TIME-03 or the queue.

- `RSCH-NB-1` (most useful): the document states that direct memory paths use no stored episodes at all. That is true for the audited snapshot `26b8880c`, but after RC7 (2.58.243/2.58.244) a story -> message-anchor bridge exists in the direct path (`_episode_candidates(top_k=16)` -> `story_message_anchors`, cap 8). The recommendation (MI-1) is unaffected, but its cost estimate is too high and a future slice must start from the bridge, not from "no episodes".
- `RSCH-NB-2` - the channel enumeration omits `subject` and `recent` memory channels.
- `RSCH-NB-3` - `weighted_modularity_local_moving` is an algorithm id, not a callable function name.
- `RSCH-NB-4` - `graph_facts_vec` is a vec0 table with `EMBEDDING_DIM=3072`; apinet is only one provider, not the storage.
- `RSCH-NB-5` - SourceRef / GraphRAG / VMQ are described by mechanism rather than by their canonical contract names.
- `RSCH-NB-6` - the four Graphiti time semantics are not literally named in the v1 HTML source.
- `RSCH-NB-7` - the CCN 2025 abstract could not be fetched from the environment (DNS), so that reference stays unverified; all other cited references were verified (arXiv/ACL/NeurIPS/PMLR).

Next real event: a future cognitive-memory improvement slice (MI-1..MI-5 in the document) - none is admitted to the queue today.

## UR-28.4 re-review backlog (2026-11-25)

From `plans/features/unified-reply/evidence/ur-28-4-review-r2.md` (APPROVED_FOR_RELEASE_PREPARATION, sha256 `8231d641…`). BACKLOG ONLY, not release blockers; UR-C-SCHED is bound 7/7.

- `UR284-BL-1` - the "next scheduled run" label does not age on an open tab (no refresh/timer); acceptable until the module is reloaded.
- `UR284-BL-2` - in a DM the pre-existing control "Формировать сводки в этом чате" remains, although periodic summaries never run in DMs; the honest DM copy now sits next to it.
- `UR284-BL-3` - in the off state the badge still reads "Плановый запуск" (cosmetic; no date is shown).

## Release 2.58.246 delta review - non-blocking findings (2026-11-25)

From `plans/features/smart-execution-reliability-01/evidence/release-2.58.246/delta-review-r1.md` (sha256 `dae9eeb4…`). BACKLOG ONLY; the blocking item (stale `ROUTES_SHA256_F11`) was fixed by the re-pin `da4dde28a` at HEAD `78abc866c`.

- `REL246-DR1-N1` - the E-LAG tests do not cover the legacy production payload shape directly (it was proven by an independent probe only); add one test when the scheduler area is touched next.
- `REL246-DR1-N2` - the assembly evidence over-stated the version-pin result and did not disclose that neither the slice review nor the assembly ran the route-pin suite. **Process lesson:** any slice that changes `web/api/routes.py` must run the route-pin trio in its own review, otherwise the byte-freeze pin drifts silently.
- `REL246-DR1-N3` - `test_mca23…::test_routes_pin_untouched` carries its own stale routes constant (`453e17f8…`), pre-existing on the base; not part of this release.
- `REL246-DR1-N4` - the experience-review tick writes one INFO line per tick; if the cadence is ever tightened, consider log volume.

Next real event: the next change in the experience scheduler or `web/api/routes.py`.

## P0 lane A review - non-blocking findings (2026-11-25)

From `plans/features/unified-reply/evidence/p0-answer-finalization-review-r1.md` (sha256 `4368773b…`). BACKLOG ONLY; the single blocker `P0-AQ-FIN-F6-DELIVERED-ARTIFACT` is being fixed.

- `P0-AQ-R1-N1` - the source-scan test that asserts no hardcoded reply constructions covers only `tool_loop.py`; extend it to the other publication modules when that area is next touched.
- `P0-AQ-R1-N2` - the legacy `clarification_question` path (L1 off / L2 refusal) still produces a fixed question; functional legacy behaviour, not part of this contract.
- `P0-AQ-R1-N3` - top-level operational error notices (`CHAT_ERROR_PHRASES`, cooldown/lock, `DEFAULT_NO_KEY_REPLY`) remain pre-existing and were not converted; they do not substitute for a fulfilled request.
- `P0-AQ-R1-N4` - the factcheck `_temporal_fallback_text` remains the closest residual to the no-hardcode rule inside a specialised evidence contract; revisit only if that contract changes.

## P0 lane B review - non-blocking findings (2026-11-25)

From `plans/features/vmq-onto-01/evidence/p0-memory-relevance-review-r1.md` (sha256 `06118384…`). BACKLOG ONLY; the two High blockers (`P0M-R1-F1`, `P0M-R1-F2`) are being fixed.

- `P0M-R1-N2` - `subject_mismatch` diagnostics still fire when author != subject; diagnostic only, no behaviour change.
- `P0M-R1-N3` - several new tests lack discriminating power for edge cases (documented in the artifact); strengthen only if that area is touched again.
- `P0M-R1-N5` - a new `order="time"` for quantitative ranges has no test; add one when that path is next modified.
- `P0M-R1-N6` - the replay proof runs without the Writer, so it localises retrieval causes only (honest limitation, not a defect).
- `P0M-R1-N8` - the fact legs cannot be checked on the old local archive schema; remains a documented proof limitation.
- `P0M-B1` - messages have no embeddings/index of their own, so originals stay lexical; a message-level index is a larger change outside this P0.
- `P0M-B2` - a structural author/period field in L1 would make the memory leg self-sufficient; deliberately not added in this P0 (owner forbids a second classifier).

## P0 lane C review - non-blocking finding (2026-11-25)

From `plans/features/unified-reply/evidence/p0-goal-media-review-r2.md` (sha256 `c7f259b3…`). BACKLOG ONLY; lane C is approved.

- `P0GM-R2-B1` - the added asserts `constant == factory_set_fingerprint()` duplicate the pre-existing guard lines in the same test functions, so they add no independent discriminating power; the evidence section slightly overstates their novelty. No assertion was weakened.

## UR-G/UR-B review r2 nits (2026-11-26)

- URGB-R2-F2 (pre-existing, proven identical on 2837a719f and base f8de2ac6, also on Direct): 	urn_trace.close() computes _divergence() before setting delivered_digest, so stop paths report digest_match=false and unexplained_text_change even when the digests are equal. Not caused by the UR-G/UR-B candidate. BACKLOG_ONLY.
- URGB-R2-N2: silent and recheck-demote paths record outcome=skipped while the delivery payload says silent; wording inconsistency only.
- URGB-R2-N3: a partial send failing on the second chunk is not reflected in the delivery stage.
- URGB-R2-N4: the UR-30.2 composite test makes no explicit assertions about chunk count or retry.

## M4A catalog e2e triage (2026-11-26) - stale tool expectations, not a regression

- `MAC-AC-07` (evidence 2.58.214) still says Summary/Random render "exactly one row of chips"; since 2.58.244 `mod_random` deliberately returns no header chip rows. The acceptance text is not violated - the evidence sentence is out of date. Annotation only, row not downgraded.
- `MAC-S5-TAB-06` (evidence 2.58.213) still says Experience History performs "one fetch"; since 2.58.228 the live feed issues three requests on entering the tab (a bootstrap request before the chat scope resolves, the same feed after the scope change, and the older loader). No idle growth, no poller. Annotation only.
- `tools/ui_mod_acl_m4_catalog_e2e.py`: hardcoded `experience GET == 1` and `random chips == 1` expectations are stale; the tool also counts one failure twice (`check()` appends to both `failures` and `hfails`, then `main()` extends again). BACKLOG.
- `web/app.js:25878` leaves a dead block after the early `return []` for `mod_random`; one wasted pre-scope feed request on entering `#/modules/experience`. BACKLOG.

## Deploy harness false negatives (2026-11-26, recurring)

- The automatic deploy verdict produced `DEPLOY_FAIL` for the second release in a row while every failing item was a harness classification issue, not a product failure (2.58.250: header case and a legacy predeploy dump in the pool count; 2.58.251: pgrep template, sha256 through a PowerShell text pipe, numstat filename, `l1_match` shape, a PG query against a SQLite-only table, git-sha read from app.js text, cleanup regex). In 2.58.251 this also cost the pre/post settings digest, which had to be replaced by the weaker "zero rows updated in the window" proof. BACKLOG: fix the harness checks so a release is not reported as failed on cosmetics, and keep a machine-readable pre/post settings digest.
- [DEPLOY-253 / pre-snapshot, severity **medium (harness)**] The deploy helper's `_pg_facts()` reads `os.getenv("POSTGRES_DSN")` before anything imports `config.settings`, and the transient `systemd-run` unit (`ops-258253`) inherits no `EnvironmentFile`; `.env` holds `POSTGRES_DSN` and the service unit loads it, but the pre-snapshot died with `RuntimeError: POSTGRES_DSN missing` at 11:40:59 and the whole pre/post comparison was lost (post-snapshot was fine only because `probe()` imports `config.settings` earlier). BACKLOG: the snapshot helper must load `/var/www/admin_bot/.env` itself (or the unit must set `EnvironmentFile=`) and fail loudly on a missing pre-state instead of letting the run continue to a misleading verdict.
- [DEPLOY-253, four further harness defects, severity **low (harness)**] Same run: the bundle probe requested `/app.js` while static is mounted at `/web` (`web/app.py:426`), so a 404 body of 22 bytes was compared against the disk blob; `no_secret_leak` classified any env value ≥8 chars as a secret regardless of key name (15 benign values flagged, 0 credential-named keys hit); `user_nonprompt_parity` baselined on `admin − guarded(prompt_text)` without subtracting the `keys.*` secrets and the four `character./style.` content keys, and truncated the diagnostic list to 8; `selfdiag_uptime_close` compared two values sampled seconds apart across an endpoint whose own aggregation takes 4–15 s. BACKLOG: request `/web/app.js`, classify secrets by key name, subtract secrets and compute the matrix expectation, and sample the uptime pair with recorded timestamps.

## SELF-DIAG pre-read nits (2026-11-26)

- `services/roles.py:265` re-expresses the "global admin" predicate inline instead of calling `is_effective_global_admin_role`. Equivalent today (legacy `admin` via `role_type_of`), but any future touch there must delegate to the canonical predicate rather than drift. BACKLOG.
- The SELF-DIAG requirement map is still anchored to 2.58.199 (`d20a7f73`); its accepted evidence describes carriers that have since grown (source_reader +3068 lines, checkup_service +738, handlers/checkup +207, diagnostic_collector +136). Live acceptance must be taken on the deployed SHA. BACKLOG / planning hygiene.

## SELF-DIAG postdeploy pass findings (2026-11-26)

- `ast-audit.json` in the postdeploy pass records a hash and size for `source_reader.py` that match neither the committed nor the deployed bytes (`index.md` cites the correct one). The audit conclusions were re-verified on the true bytes and hold; the artifact's own hash record is wrong. Evidence bookkeeping, BACKLOG.
- The negative API matrix has no explicit `cfg_user` case for the global `/api/config` path (the leak was proven from code plus a moderator response); add it when AC-11 is re-verified. BACKLOG.
- `body_head` trimming hid the live values of the GRAL-04 flag; the pass cites the code default instead. BACKLOG.
- Differential expectation wording for the "125 deselected" test count is imprecise. BACKLOG.

## AC-11 fix review findings (2026-11-26)

- `GET /api/config/overrides-map` returns a per-chat prompt override on a chat grant without checking `perm_overrides` (pre-existing D07 surface, chat scope, not AC-11; confirmed by reading the code, the runtime condition is not reproducible in the fake store). BACKLOG.
- `speech._resource_allowed` docstring still claims "parity with GET /api/config", which is no longer accurate after the global config branch was gated. BACKLOG.
- The builder's environment reported 17 failures in `test_deploy_identity_d4c` that the reviewer could not reproduce (22 passed on candidate, base and a clean archive) - environment-only, not a product failure. BACKLOG/observation.

## Frozen routes pin friction (2026-11-26)

- Every release that touches `web/api/routes.py` now needs a manual `ROUTES_SHA256_F11` re-pin, and a second stale copy of the pin lives in `tests/test_mca23_planned_vs_actual.py`. Two consecutive releases (2.58.252 and 2.58.253) spent a separate reviewed commit on this. BACKLOG: replace the whole-file hash with a semantic invariant (route set and OpenAPI surface unchanged, no new secret-bearing endpoint) so ordinary reviewed edits stop forcing a re-pin, and make `test_mca23` import the canonical constant instead of duplicating it.

## MAC-S4-172 egress review findings (2026-11-26)

- `agentic_events` has no mask of its own: an identifier-like secret placed in `reason` reaches the in-memory store that Inspector/API read, although console and journald are filtered by `SecretMaskFilter`. All 62 current callers pass codes/enums only, so it is latent. BACKLOG.
- `handlers/meme_command.py` (static phrases) and `handlers/prompt_readback.py` (prompt text under RBAC/audit) are absent from the send registry/allowlist; only the first makes the coverage test fail. No settings/env secrets flow there. BACKLOG.
- `log_ring.sanitize` knows literal catalogue values from settings/env plus the DSN password; a DB-stored secret or an arbitrary non-pattern token is not caught. Same class as the log channel. BACKLOG / honest limit.

## MAC-S4-172 review r2 findings (2026-11-26)

- The send guard is a regex heuristic: `functools.partial(bot.send_message, ...)`, `getattr(bot, "send_message")`, a saved method reference or `_tg_send.<helper>.send_message` are not flagged. Natural regressions (direct call, `self.`, alias, helper) are caught; an AST-based scan is the recommended follow-up. BACKLOG.
- The README claim "zero bare primitives" is pinned only for the `_SEND_RE` set; `send_photo`/`send_document` were verified by a one-off scan rather than by the guard. BACKLOG.

## 2.58.254 delta review findings (2026-11-26)

- Trailing whitespace in `test-output/*.txt` evidence files: `git diff --check` is clean for code but not for the evidence tree. BACKLOG (and to be stripped in this release's evidence).
- A second `persona_short_reply` consumer in `factcheck_orchestrator` delivers through `send_chunked_reply` and `mca_vision` resumes through the registered handler - both verified inside the chokepoint, recorded so a future reviewer does not have to rediscover it.

## 2.58.254 deploy notes (2026-11-26)

- Deploy harness: a merged-JSON fact file was written into the directory the harness deletes, which forced a full read-only repeat and 9 SSH sessions in total. Against the project fail2ban rule the budget is one recon plus one main run; the extra sessions were read-only and successful, but the harness must write facts outside its own cleanup path. BACKLOG.
- Pre-existing, unchanged by the release: a 5-character registered value from `_SECRETS` occurring inside a chat id is masked by `log_ring`'s existing rule. Not a regression, no action needed unless it starts hitting real ids.

## S12 wave review findings (2026-11-27)

- `SFC-13-03` evidence cites `provider_unavailable=28` and `budget_exhausted=0` which are absent from its own `journal-7d.md`; the counts must be confirmed or removed. BACKLOG until reconciled.
- `SXR-L8-01` evidence has an internal rollup contradiction and a 134668 vs 134672 count difference for I1; the I4 wording "zero unmapped in window" must be scoped to the two I4 events because 9 unmapped came from other producers.
- Production holds no real saved numeric `limits.factcheck_*` overrides (all `sources=default`), so any check that depends on "a saved budget exists but is not enforced" cannot be observed in production without writing settings. This is a structural limitation of evidence-only verification for SFC-5-10 and SFC-12-07, to be recorded honestly rather than simulated.

## Self-diag D6 implementation notes (2026-11-27)

- Browser Use MCP was unavailable during the UI check (no automation Chrome on CDP 9222); Playwright with the installed Chrome channel plus a
  manual Brave read were used instead. Not a defect of the candidate; note for the UI-verification tooling.
- Windows env-flake `WinError 6` in subprocess-based tests appears when mixed suites run together; isolated per-file runs of base and candidate
  are identical. Treat as a harness artifact, not a regression.
- The D6-19 hypothesis share has no producer anywhere in the codebase (the collector only emits observed/correlated/not_checked); it is an honest
  park until someone decides to classify Writer output. Do not fabricate it.

## Release 2.58.255 findings (2026-11-27)

- **In-scope defect, routed to Builder:** `python scripts/record_self_diag_golden.py` exits rc=2 `ModuleNotFoundError` because `load_cases`
  does not put the repository root on `sys.path`; the documented invocation fails while `python -m scripts.record_self_diag_golden` works.
  The recorded golden run used the module form without code changes. Fix belongs to the next release; the deployed analytics itself is fine.
- Deploy note: the production checkout was on a detached HEAD, so the release used a verified checkout of the origin ref instead of
  `git pull --ff-only`. Same commit, identity verified, but the checkout state should be normalised to a branch on the next deploy.
- Deploy note: the first gate pass timed out at 240 s on health because the standard migration backup-guard ran `VACUUM INTO` of 6.7 GB
  (415.8 s). The gate continued on the same deploy; no second restart. The health timeout should be sized for the backup window.
- Documentation-only: the deployed script's help/usage should match the working invocation after the fix.

## VMQ map bookkeeping drift (2026-11-27, from a read-only inventory)

Status and evidence disagree in several places. None of these is a product defect; each is a reconciliation item before the epic can be called closed:
- `MEM-02/03/04` are marked VERIFIED while their own evidence lists open gaps `RC5b C-data`, `RC6a E1`, `RC7 RFL-7 legacy anchors` and the remeasure note calls them "actually missing".
- `QAN-REC-IBM-01..03` status notes still claim the adapter, durable lifecycle and RU limit are unimplemented; they ship in 2.58.242 and the only blocker is the owner key/CRN.
- QRNG child map top-level `deployed_commit` is `f68e7631d` (2.58.217) while 2.58.244/2.58.247 bindings and production 2.58.255 exist; its `counts` block is stale (36 recorded vs 39 actual).
- `VMQ-TIME-01/02` are READY_FOR_LIVE on frozen candidate `709865f6` that was never deployed.
- `VMQ-TIME-08` is PENDING although two reviews exist; `VMQ-NEXT-04` is PENDING although its counterexample was lifted on 2026-11-25; `O-04` has been READY_FOR_LIVE since 2.58.204.
- Parent rows `Q-01`/`QM-01` still describe Lizaonair and `ibm_qiskit`, which the owner excluded on 2026-11-17.
- `Q-07` (attractor/void/power/blind with a calibrated null baseline) has no code anywhere in the deployed tree and is the only real implementation gap in the epic.

## MEM-NEXT review findings (2026-11-27)

Non-blocking, recorded after the independent NEXT-03 confirmation:
- `N03-F1`: the evidence calls the empty-verdict path "typed" while the runs used the seam double (`typed_empty_log` empty, `llm.calls=0`). Substance holds (`rerank_rag_facts` returns `[]` only for a valid `kind=="empty"`), but the wording should be exact next time.
- `N03-F2`: `period_kept_despite_empty` also counts `current_fill` (Q_CTRL shows 3 with `period_kept=0`), so the counter alone does not prove a period row survived.
- `N03-F3`: the production window (25-26.11) predates the 2.58.255 restart; the protection block already existed in 2.58.243, but the row's prod evidence is not on the deployed SHA.
- `N03-F4`: `MANIFEST.sha256` in that evidence directory is stale for `index.md` after later appends.
- `N03-F5`: the claim that the controlled artifacts contain no message/fact texts is false — both JSONs include `block` with fact texts (1323/2227 chars). A correction note was appended to the evidence; treat those files as containing conversation fragments.

## Golden CLI defect resolved (2026-11-27, release 2.58.256)

`python scripts/record_self_diag_golden.py` now runs from the repo root, from an unrelated directory and via `-m` (all rc=0, 37/37, no extra production event). The bootstrap and the Windows-stable test are deployed; the finding above stays as history only.

## MEM-07 findings (2026-11-27)

- RC3 increased `kept` but the fixed append budget (`top_k//5 = 2`) is filled by the dominant period on `evidence_rank`, so the single accepted
  old-period row is silently dropped and A1/A1P `historical` coverage fell 0.40 -> 0.20. This is a selection defect, not a quota problem; the
  corrective must reserve a slot for an otherwise-absent period without raising the budget.
- Vector compatibility is now proven on the deployed build (`compatible/ADMITTED_COMPATIBLE` instead of `insufficient/compat_not_proven`) and the
  leg executes with a stored-vector transport at 0 provider calls; the query-embedding half remains unverifiable where the embedding provider is
  unavailable to the measuring machine.
- Observation for the map: even with a working vector leg, the 32-neighbour set for "Diana" is 30/32 from 2026, so class E is not fixed by the
  vector leg alone.

## QRNG RFL pass observations (2026-11-27)

- **Saved `random.fallback_order=[]` keeps ANU (1053) and LfDR (1023) out of the order**, so since 2026-11-24T19:59:29Z every draw has been the local
  PRNG while 2076 quantum values were available (last quantum draw 19:23:52Z). This matches the 2.58.244+ contract ("empty = no reserve", owner §5)
  and 2.58.243 ignored `[]`. Do not silently rewrite the setting; if the empty order was not intentional it must be restored through the UI by the
  owner, and that write is outside an evidence pass.
- The reason text for "key not configured" does not name the provider, so it reads as if it were about ANU. Small UX/logging clarity item.
- The host carries four service copies of the database (~26 GB) that this read-only pass did not audit; the deploy retention covers only the deploy
  pool. Reconcile with `disk audit`/`disk cleanup` at the next deploy, not by hand.
- FC-TRUST S1 review r1 backlog (2026-11-28, review sha 3fd3b9a3): FCT-B1 - the plan-level `assertion_kind` also labels request parts (a caption part "Правда ли это?" becomes `image_content`), so the assertion axis is only approximately precise; the S4 slice owns the semantic sharpening. Evidence: plans/features/fc-trust-01/evidence/fct-s1-gaps-2026-11-28/review-r1/review-r1.md.
- FC-TRUST S4 U2 review r1 backlog (2026-11-28, review sha b8483a26): RV-S4U2-01 - a technical `status_detail` outside the closed set falls back to a fabricated `provider_error`; currently unreachable because every producer emits a code from the set, but it should fall back to an empty detail. RV-S4U2-02 - `search_not_started` and `stop_reason=no_progress` yield `execution_status=complete`, which is a narrow inaccuracy of the D3 interpretation; it does not affect the factual verdict but matters once U3 publishes the status.
- FC-TRUST S4 U1 review r1 backlog (2026-11-28, review sha 0664a5fd): RV-S4U1-B1 - `/article/` and `/articles/` paths are labelled `journal_article` although they are ordinary news articles (AP, BBC); currently only a label, but it can leak into the U3 publication caption, so the classifier needs a real journal/DOI signal before the caption is rendered. Evidence: plans/features/fc-trust-01/evidence/fct-s4-u1-2026-11-28/review-r1/review-r1.md.
- FC-TRUST S4 U3 review r1 backlog (2026-11-28, review sha 50ad6040): RV-S4U3-01 - `publication.notice()` joins unrelated caveats (`ambiguous_no_text_claim`, `album_incomplete`) and the orchestrator moves the whole text into a part-level `media_note`, clearing the shared notice; it does not change the verdict, but the selection should follow `notice_reason()`. Observation: the media_note integration path (orchestrator to part) has no dedicated test; the renderer tests cover only the fallback.
- FC-TRUST S5-U1 review r1 backlog (2026-11-28, review sha fdfd805c): RV-S5U1-B1 - `evidence_rows_from_refs` sets `retrieved_at=now` even for snippet-only rows, so the Writer can say "получено <дата>" for a snippet that was never opened; the published/retrieved separation is intact but the wording misleads and belongs in the S6 evidence step. Observation: `original_publication` takes the first row with a URL, so a repost plus the original can pick the repost date; the subject document should win.
- FC-TRUST S6-U1 review r1 backlog (2026-11-28, review sha e48b2abd): RV-S6U1-B1 - `append_factcheck_run_stage` picks the last run by `correlation_id`, so a reused id would attach `deliver` to the latest row; correlation is unique in normal operation. RV-S6U1-B2 - the v50 DDL is not in one transaction (SQLite implicit commit), but the guards make a repeat safe.
- P0 dream-loop review r1 backlog (2026-11-28, review sha 4abee23f): RV-DREAM-B1 - the off-loop MMR thread is not cancelled and holds the default executor, so a restart may wait for it; RV-DREAM-B2 - bound the work itself (cap fetch_k/limit or early exit) so the 5 s budget is a safety net, not the only limit. Evidence: plans/features/p0-dream-loop-block-01/evidence/fix-2026-11-28/review-r1/review-r1.md.
- FC-TRUST S6-U2 review r1 backlog (2026-11-28, review sha 56573ea6): RV-S6U2-B1 - v33 runs with a NULL `correlation_id` fall into `unknown` in the status distribution when an event exists; the panel can show them as a separate column. RV-S6U2-B2 - evidence volume is not limited explicitly, so large sets should be aggregated in SQL when the API step arrives.
- FC-TRUST S6-U3 review r1 backlog (2026-11-28, review sha b33a13ea): RV-S6U3-B1 - the aggregate panel is verified only structurally (
ode --check + static markers); a live Mini App check needs Telegram initData and a running server, so the rendered summary row is unverified in a real session. RV-S6U3-B2 - FCT-905 stays PENDING because no storage test proves that keys or raw chat text never reach the run/evidence rows; the existing test only proves the HTTP body carries no secrets. Evidence: plans/features/fc-trust-01/evidence/fct-s6-u3-2026-11-28/review-r1.md.
- FC-TRUST S7 harness review r1 backlog (2026-11-28, review sha ff7e7a52): RV-S7-06 - the seven live tests raise instead of executing when the skip is removed, so they document intent but cannot become a real run without a small wrapper; RV-S7-07 - the fc_trust family is 9 files, not 10 (the 165 passed / 7 skipped figure reproduces on 9); RV-S7-08 - the branch does not carry acceptance.md, so a reference to it as a present file would be wrong. Evidence: plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/review-r1.md.
- FC-TRUST S7 harness review r2 backlog (2026-11-28, review sha e5eb18d4): RV2-S7-01 - three previously accepted assertions were removed without a stated reason (all still pass, no hidden regression, but the change needs justification); RV2-S7-02 - FCT-001 does not assert the read-passage clause on the named cases; RV2-S7-03 - for testosterone/Reddit off_topic_sources_dropped == 0 although the observable contract holds; RV2-S7-04 - the postdeploy live test is weaker than FCT-176; RV2-S7-05 - scenarios 6C/9/12 run the legacy branch while production defaults to the envelope path (shared derive_execution_state); RV2-S7-06 - implementation.md section 3 cites old test names. Evidence: plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/review-r2.md.
- Release test barriers backlog (2026-11-28, implementation sha deaedf98): RV-BAR-B1 - three unrelated pre-existing failures remain in 	est_webapp_round108_ui (old UI snapshots of 10.8: 'Как это работает', modal-backdrop 2 != 3, 
ole=tabpanel) and were deliberately not fixed because they are outside the version/route/sha mechanism; they need their own bounded snapshot refresh or contract rewrite.
- Release test barriers review r1 (2026-11-28, review sha 8ae9344e): BLOCKING F-BAR-01 - the new routes contract collapses duplicate routes by schema, so a duplicate handler with a weaker guard placed before the original stays GREEN; F-BAR-02 - the guard whitelist is incomplete (_prompt_hidden_admin, _random_selector_guard, _recheck_*, _meme_template_guard), so disabling such a guard stays GREEN. Backlog: no manifest re-emit command, a duplicated assert, an inaccurate 'baseline types' note, version literals in 	ests/js, and a fourth pre-existing red (round1019). The admission fix eab570fe0 is APPROVED separately.
- FC-TRUST U1 review r2 backlog (2026-11-28, review sha 10652fea): FCT-U1-R2-N1 — префиксные валюты покрыты только `$ € ₽`; `£2024`, `¥2024`, `₸2024` ещё могут считаться годом (консервативное остаточное ослабление, не блокирует). FCT-U1-R2-N2 — evidence «3 failed» является суммой 4 частей; единый прогон 62 файлов даёт 6 order-dependent падений, идентичных базе (хрупкость набора, не регрессия). FCT-U1-R2-N3 — карта хранит старый sha implementation.md (8b2d61ed… vs 29022aed…) и next_execution r1; обновить при следующей привязке PM. Evidence: plans/features/fc-trust-01/evidence/fct-u1-2026-11-28/review-r2-f1.md.
- FC-TRUST S4 reliability review r1 (2026-11-28, кандидат `dc6703a8f`, approve): REV-FCT-S4-01 (LOW, known limitation) — после подтверждённой доставки отмена в окне до `_settle_cooldown` возвращает слот (legacy-проба: delivered=1, remaining=0.0; v2/temporal — тот же разрыв между `deliver_factcheck` и `_settle_cooldown`); влияние — один лишний фактчек в окне кулдауна при редкой отмене, не двойной расход; формулировка implementation.md §3 точна только после settle. REV-FCT-S4-02 (BACKLOG) — `claim` атомарен в пределах процесса; при будущем multi-worker нужен одиночный условный UPSERT/BEGIN IMMEDIATE. REV-FCT-S4-03 (INFO) — `_ACTIVE_SLOT.set(None)` в `_settle_cooldown` без теста. REV-FCT-S4-04 (INFO) — roles-тест проверяет только parts[0]; `test_cancel_before_slot_is_claimed_keeps_no_state` не выполняет отмену. Evidence: plans/features/fc-trust-01/evidence/fct-s4-reliability-2026-11-28/review-r1.md.
- Release/test barriers review r4 (2026-11-28, кандидат `69096c451`, APPROVED): F-BAR-10 (low) — `helper_checks` остаётся union: удаление `can_edit_param` из nested `_recheck_config_chat_rights` (`if not ... -> if False:`) даёт GREEN, т.к. то же имя приходит из `_post_config_global`; r4-гарантия direct-vs-helper выполнена, для helper-level removal нужны per-source helper checks. F-BAR-11 (low) — `_persona_traits_meta` вызывает `bot_persona.get_persona_health()`, а `_called_helpers()` матчит module-level route handler `get_persona_health` и добавляет его `requires_global_admin` в `/persona` GET `helper_checks`; over-approximation (строже), раскрывать module-level helpers только для bare `ast.Name`. Evidence: plans/features/release-test-barriers-2026-11-28/review-r4.md.
- UNIFIED-REPLY UR-B tests review r2 (2026-11-28, кандидат `ffeaab245`, APPROVED): R2-O1 (minor) — r2 убрал явный ассерт `evidence == ""` и точный счётчик вызова Writer; no-search + `stage["calls"] == 0` инвариант покрывают, но при дальнейшей работе над evidence-проводкой Writer'а ассерт стоит вернуть. R2-O2 (minor) — реальные planner/Writer исполняются с `FakeMemory(window=[])`, а не с seeded DB; на no-search не влияет, полный контекст observer-прохода не проверяется. Evidence: plans/features/unified-reply/evidence/ur-b-tests-2026-11-28/review-r2.md.
- VMQ Q-01/Q-08 review r2 (2026-11-28, кандидат `0d4191227`, APPROVED): O1 (LOW) — в inventory §5 тест `test_quota_global_estimate_not_per_chat` описан как покрывающий Paid/Custom; фактически выставляется только Paid, Custom идёт той же веткой `plan == "Trial" else None`, отдельно не параметризован; уточнить формулировку покрытия. Evidence: plans/features/vmq-onto-01/evidence/vmq-q0/review-r2.md.
- VMQ map bookkeeping integrity (2026-11-28, PM binding 13f5273d5): VMQ-TIME-01/02 evidence без `artifact_path` (гейт не достигает canonical); sha256 не совпадает у VMQ-TIME-06 (3 артефакта), VMQ-NEXT-01/NEXT-04 (`mem-next-2.58.255/index.md`); отсутствует файл `evidence/time09/release-2.58.219/assembly.md` у VMQ-TIME-09. Не влияет на Q-01/Q-08 (VERIFIED), но искажает gate-диагностику; исправить при следующей привязке VMQ.
- VMQ product defect found by TIME-04 review r1 (2026-11-29, HIGH, separate corrective): `<Memory_Originals>` assembled in `_build_rag_block` (`services/direct_chat_service.py:18449-18552`, `18577`) never reach the Writer — the composer builds selection from `rag_memory["rows"]` (`:13313`) and rebuilds `<RAG_Memory>` only from facts (`:5212-5225`); `writer.rag_text_identical=false` in 8/8 traces, originals visible in the assembled block but absent from the Writer payload. Needs a separate bounded corrective with tests (originals provenance and delivery), not an extension of TIME-04 evidence. Evidence: plans/features/vmq-onto-01/evidence/vmq-mem/time/review-r1.md.
- MOD-ACL M2 review r2 (2026-11-29, кандидат `4d600f0db`, APPROVED_FOR_RELEASE_PREPARATION): N1 (non-blocking) — `late_overwrites` не является инвариантом корректности: в одном из вариантов мутации поздних перезаписей было лишь 5, хотя прогон FAIL; вердикт держится на `applied`, `configVersion` и `final_state_matches_new`, а `late_overwrites` — вспомогательная метрика. N2 (semantic) — `rejected = switch_answers - applied`, счётчик не различает 403 и устаревший 200, поэтому формулировка «отклонённых запросов» производная и отдельного достоверного счётчика нет. Evidence: plans/features/mod-acl-ux-01/evidence/m2/verdict-2026-11-29/review-r2.md §Findings.
- MOD-ACL map checksum correction (2026-11-29, PM binding MAC-S10-04): у VERIFIED-строки MAC-S7-407 `artifact_sha256` для `plans/features/mod-acl-ux-01/evidence/m5c/review-r2-407.md` был записан как `34ef4425…`, фактический committed blob — `acd5a792…` (файл не менялся с коммита `352e35715`, т.е. транскрипционная ошибка при привязке). Исправлено в двух местах (evidence строки и `m5c_review_2026_11_24`); статус строки, вердикты и текст evidence не менялись. Остальные 187 VERIFIED-строк и 611 evidence-файлов сверены: отсутствующих путей и расхождений sha256 нет.
- UNIFIED-REPLY requirements-map bookkeeping (2026-11-29, PM binding 2.58.275): на canonical planning checkout у `requirements-map.json` 348 artifact-ссылок VERIFIED-строк не резолвятся (270 `tests/*`, 73 `plans/*`, 5 прочих) и 25 sha256 не совпадают — в основном потому, что evidence хешировалось на release-байтах `services/*`/`tests/*`, а canonical-дерево содержит другую (более старую) ревизию продукта; 270 отсутствующих тестов живут только в release-линии. Это предсуществующее состояние (до привязки 348/25, после — те же 348/25), привязка его не создала и исторические ссылки не переписывались. Решение (импорт релизных байтов/evidence в canonical или переход на release-ref артефакты) — отдельная задача инвентаризации карты. Единственный реально отсутствовавший файл этой привязки `plans/features/unified-reply/evidence/ur-b/fix-2026-11-23/README.md` (sha 3fdf1d6c…) импортирован из `8daef97c8` и сверен; пять привязанных строк (P0T-REPLY-01, UR-03.1/04.3/06.5/14.1) проходят проверку artifact_path+sha256.
- FC-TRUST-01 bounded triage against production 2.58.275 (2026-11-29, PM, no new review cycles): all 54 REVIEW required rows checked mechanically (Approved verdict in evidence, `git merge-base --is-ancestor <candidate> 8daef97c8`, acceptance coverage by evidence, `live_required` vs actual evidence); **0 rows promoted to VERIFIED**. Reasons: 12 — no independent Approved verdict (S0 analysis-only, S6 test-only, FCT-194 production-only with `live_required=true` not executed); 14 — the reviewed product candidate is not an ancestor of `8daef97c8` although its bytes are deployed (release_binding 2.58.263/264/265/268/269/271), plus partial acceptance; 27 — the S7 harness cannot be the §5 acceptance (real providers/target input and the direct/vision/summary/search regression are missing; review r2 §7 keeps 27 rows REVIEW); 1 — FCT-222 proves only one of five distinctions. Needed increments: S7 real-provider acceptance, deployed-byte re-binding/row-note for the 14 non-ancestor rows, S0/S6 evidence runs, FCT-222 proof. Per-row table: plans/features/fc-trust-01/evidence/triage-2.58.275-2026-11-29.md.
- FC-TRUST deployed-byte addendum 2026-11-29 (non-blocking, evidence availability): DBA-04 — `plans/features/fc-trust-01/evidence/release-2.58.265/268/269/271/` существуют только в release-ветках, в master-checkout отсутствуют, поэтому artifact_path этих привязок не резолвятся из planning checkout; DBA-05 — deploy-документ 2.58.275 измерял sha256 только изменённых им файлов, байты factcheck-файлов подтверждены цепочкой 273/274 + пустым диффом `5c16e8e73..8daef97c8`; прямого измерения на 275 нет. Не влияет на приёмку; учитывать при аудите ссылок на evidence.
- FCT-906 (P2, confirmed by independent review 2026-11-29, separate corrective): при `flags.budgets_enabled=false` админ-мета бюджетного ключа показывает `status=active` без причины, а рантайм обнуляет 7 полей `search_text_chars/base_seconds/...` (`web/api/routes.py:784` -> `param_catalog.effective_meta` `:4022-4051`, таблица `:3822` без factcheck-бюджетов; UI бейдж только для не-active `web/app.js:20606-20614`; сброс `factcheck_planner.py:2233-2241`). Минимальный фикс: передать effective master в мету, 7 бюджетных ключей -> `inactive` + причина, `page_size/claim_portion/max_symbols/cooldown` оставить `active`, per-scope global/chat, тесты on/off/per-chat, без DDL/флагов. Репро: `plans/features/fc-trust-01/evidence/fct-s0-s6-evidence-2026-11-29/`.
