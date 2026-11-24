# Аудит 2026-11-25 — пути эмбеддингов на 2.58.243 и пустой `smart_archive`

- **Режим:** READ-ONLY. Код/настройки не менялись; рестартов, rebuild, записей в прод не было; SSH не использовался.
- **Source of truth:** deployed tree `10f7c0f5e` (release `2.58.243`, `/healthz` 2.58.243 по deploy-evidence). Все `file:line` ниже — из `git show 10f7c0f5e:<path>`.
- **Замечание о рабочем дереве:** локальный `master` (`1cd625682`) и release-ветка `10f7c0f5e` разошлись (ни одна не является предком другой); аудит намеренно выполнен по release-tree, который и обслуживает прод.
- **Сопутствующие доказательства (не перечитывались заново):**
  - `plans/features/vmq-onto-01/evidence/vmq-env/verify-2026-11-24.md` (effective config и реальные вызовы, 2.58.240);
  - `plans/features/vmq-onto-01/evidence/release-2.58.243/deploy-2.58.243.md` / `.json` (§5.3, `semantic_knn`);
  - `plans/docs/prod-params-audit-2026-09.md:11,103`; `plans/features/asap8-v6-3-live-correction/incident-summary-01-prod-forensics.md:45` (прод-значение `memory.infinite_retention=true`).

## Вердикты кратко

| Аномалия | Вердикт | Почему |
|---|---|---|
| **A. `apinet 503` в deploy-логе** | **Не дефект продукта.** Это артефакт проверочного sidecar: процесс без загруженного PG-кэша `hot_config` (и/или с явным `settings.EMBEDDING_BASE_URL`) ушёл в legacy `LLMClient.embed()`, где primary зафиксирован из env-слоя = apinet. Рабочий бот резолвит primary per-call из PG = NanoGPT. | `hot_config.py:71-75`, `settings.py:408`, `llm_client.py:1058-1062,1125-1145,3039`, `ecp:1507-1508,340,2709-2726`, `bot.py:1377-1379,478-492,1494`, VMQ-ENV §1–2 |
| **A3. Может ли apinet заблокировать память при живой другой ноге** | **Нет** для runtime-пути памяти: отказ одной ноги исключает её из текущей операции и переводит запрос на следующую независимую ногу (общий бюджет ≤4 не тратится на повтор того же endpoint); 503 primary → fallback. Остаточный риск — только «пассивный env-слой» и CLI/пробники без `ConfigCache`. | `ecp:1520-1710`; тесты failover 3 passed |
| **B. `smart_archive` 0 строк / нет ACTIVE** | **Не сбой генерации и не регресс.** Источник `smart_archive_facts` пуст по дизайну: при `memory.infinite_retention=true` L3-компрессия идёт extract-only и вообще не пишет архив. Пустой источник → планировщик честно не строит (`SOURCE_EMPTY`), старые `building`-поколения закрываются в `superseded`. | `sm:7483-7484,7519-7521,7549,8017`; `gr:1715-1778,2040,2142`; `sm:3120-3188`; тесты 6 passed |
| **B3. Нужен ли rebuild** | **Нет и он невозможен по существу** (нечего векторизовать: `knn_source_empty`). Активация существующего поколения тоже не помогает — она меняет только статус реестра, векторов не создаёт. Предусловие — появление источника, а это продуктовое решение о retention. | `gr:1773-1778,1289-1293`; `database.py:6617-6680,6967-7030` |

---

## A. Кто какой провайдер реально использует

### A.1 Таблица потребителей

| # | Потребитель | Точка входа (`10f7c0f5e`) | Резолвер адреса/ключа | Фактический провайдер |
|---|---|---|---|---|
| 1 | Основной embed памяти (query/write, L2/L3, `_embed_api`) | `sm:3425` → `sm:3439-3443` `ecp.execute_embed` → `ecp:2107-2114` → `ecp:1520` `EmbeddingExecutor.embed` | `ecp:1507-1508` пересобирает пул на **каждый** вызов → `build_credential_pool` `ecp:340` → `resolve_embedding_profiles` `ecp:2709-2726` (`hot` → env) | **NanoGPT** (PG `models.embedding_base_url`), fallback_1/2 Google |
| 2 | Передача адреса в HTTP | `ecp:1322-1326` `embed_once(base_url=credential.base_url, model=credential.model)` | Credential из пула (см. п.1), не `settings` | тот же, что у конкретной ноги |
| 3 | KNN по фактам (`graph_facts_vec`) | `sm:6355-6385` → `sm:6569 _knn_graph_facts` | query-вектор из `_embed` → п.1; индексный gate `sm:6377` | **NanoGPT** (факты 39 952, ACTIVE gen compatible) |
| 4 | KNN по архиву (`smart_archive`) | `sm:4345 vector_search` → gate `sm:4363` → `sm:4467 _search_archive_knn` | query-вектор из `_embed` → п.1; индекс пуст | вызов KNN не доходит: gate закрыт (нет ACTIVE) |
| 5 | Backfill архива/фактов | `sm:3805`, `sm:3889` → `self._embed(...)` | п.1 | **NanoGPT**; архивный backfill дополнительно закрыт `_vec_write_allowed` (`sm:3813`) |
| 6 | Rebuild поколений | `gr:1133 run_job` → `gr:1326 memory._embed` | п.1 (P3-приоритет) | **NanoGPT** |
| 7 | Canary drift | `sm:3383-3384` `embedding_canary_check(..., embed_fn=self._embed)` | п.1 | **NanoGPT** |
| 8 | Compat/admission-проба | `sm:3349-3351` `ensure_index_compat(..., embed_fn=self._compat_probe_embed)` → `self._embed` | п.1 | **NanoGPT** |
| 9 | Legacy `LLMClient.embed()` (control plane OFF или пул пуст) | `llm_client.py:2982-3060`; primary — `llm_client.py:1058-1062` (снимок в `__init__`) | `hot.get("models.embedding_base_url", embed_base_url or self._base_url)`; fallback-профили `llm_client.py:1106-1145` | В боте — **NanoGPT** (клиент создан после `ConfigCache`); в процессе без кэша — env = **apinet** |
| 10 | Создание клиента в боте | `bot.py:478-492` (внутри `on_startup`, вызов `bot.py:1494`) | `hot.get("models.embedding_base_url", settings.EMBEDDING_BASE_URL)`; `ConfigCache.init` уже выполнен `bot.py:1377-1379` | **NanoGPT** |
| 11 | CLI «rebuild досье» | `manage.py:1530-1540` | **только `settings.*`**, без `hot`/`ConfigCache` | env-слой = **apinet**; фактически спасает env-fallback Google |
| 12 | CLI history-import (graphs/vec-backfill) | `tools/history_import/llm_worker.py:535-537` (`EmbedClient`) | `settings.LLM_BASE_URL` + `settings.LLM_API_KEY` (не EMBEDDING_*), без `hot` | chat-база из env, не embedding-профиль (латентный дефект CLI, backlog; конкретный провайдер зависит от env) |
| 13 | Deploy/verify sidecar 2.58.243 | не закоммичен; форма лога — legacy `LLMClient.embed()` | `hot.get` без `ConfigCache` → env | **apinet** (primary) → Google (fallback) |
| 14 | Диагностика сети/статус | `runtime_probes.py:2216-2222`; `status_service.py:192`; `sm:836,846` | env для DNS/отображения | HTTP embed не делает |

Примечание: в `10f7c0f5e` существует ровно два vec-индекса — `graph_facts_vec` и `smart_archive` (`gr:143-157`). Отдельного индекса «сырых сообщений» нет.

### A.2 Почему deploy-проба показала `apinet 503`

Факты из deploy-evidence:

```text
deploy-2.58.243.md:154-160
  "smart_archive_rows": 0,
  "embed": {"ok": true, "dim": 3072,
            "primary": "apinet.cloud 503 (No available channel for gemini-embedding-001)",
            "fallback": "OK (profile fallback_1)", "ms": 11070.7}
```

Пошаговая реконструкция (по коду, не по догадке):

1. `hot_config.get(key, default)` возвращает `default`, если `_cache is None` — `services/hot_config.py:71-75`. Любой процесс, который не вызвал `ConfigCache.init()` + `set_config_cache()`, видит **env-слой**, а не PG.
2. `EMBEDDING_BASE_URL` в env = `https://apinet.cloud/v1` — `config/settings.py:408` (это и есть «остаточный» env-слой, зафиксированный VMQ-ENV §1).
3. Для legacy `LLMClient.embed()` primary-адрес берётся **один раз** в `__init__`: `llm_client.py:1058-1062` — `hot.get("models.embedding_base_url", embed_base_url or self._base_url)`. Без кэша это env → apinet.
4. Форма отчёта «fallback OK (profile fallback_1)» совпадает именно с legacy-каскадом: `llm_client.py:1125-1145` строит `_embed_fallback_profiles[0] = {"alias": "fallback_1", ...}`, а `llm_client.py:3039` пишет `LLM embed fallback OK | model=... | profile_idx=...`. Control-plane executor такой строки не пишет — у него `embed fallback served` с alias/provider (`ecp:2068-2075`). Значит, sidecar шёл через `LLMClient.embed()`, а не через `execute_embed`.
5. Fallback-нога в этом же процессе брала `EMBEDDING_FALLBACK_*` из env (`llm_client.py:1106-1124`) — Google-ключи в проде заданы (VMQ-ENV §1), поэтому fallback ответил 200/dim 3072.

Итог: это **(a) + (b) в терминах задания** — проверочный процесс обошёл effective-резолвер, потому что в нём не был инициализирован PG-кэш; env-слой честно вернул apinet. Это **не** (c): ни один runtime-путь бота не читает env напрямую. Отказ PG-строки тоже не наблюдался — кэш просто не загружался. Проверка на опровержение: если бы sidecar вызвал `ecp.execute_embed` после `ConfigCache.init()`, primary был бы `api.nano-gpt.com` (доказано VMQ-ENV §2: `creds_used=['primary']`, HTTP 200, 1039 ms), и строки `apinet 503` не было бы.

Дополнительно: в боте `ConfigCache` инициализируется **до** `on_startup()` (`bot.py:1377-1379` → `bot.py:1494`), а `LLMClient` создаётся уже с hot-значениями (`bot.py:478-492`). Поэтому «unused leftover» верно для бота, но неверно для любого нового процесса без кэша.

### A.3 Может ли apinet заблокировать память?

**Нет** для текущего runtime:

- при `EMBED_CONTROL_PLANE_ENABLED=True` (прод-дефолт, VMQ-ENV §1) `_embed_api` всегда идёт в executor (`sm:3439-3443`);
- executor пересобирает пул из резолвера на каждый вызов (`ecp:1507-1508`), а отказ одной ноги (5xx/timeout) исключает её из **текущей** операции и передаёт запрос следующей независимой ноге (`ecp:1570-1710`); общий бюджет ≤4 логических попыток не тратится на повтор неизменённого primary;
- при отсутствии ключей вообще — делегирование в legacy `llm.embed` (`ecp:1552-1556`), но в проде пул не пуст (3 ключа, VMQ-ENV);
- VMQ-ENV §2 подтверждает живой Google-fallback (294.6 ms и 279.4 ms), а тесты `test_p0_embed_503_failover.py` — что primary 5xx не съедает попытки и что при всех мёртвых ногах факт сохраняется текстом и восстанавливается backfill'ом (3 passed, см. §Тесты).

Остаточные (не блокирующие) риски:

1. **Пассивный env-слой:** если PG недоступен на старте, резолвер вернёт apinet; память не встанет (fallback Google из env), но мёртвая нога станет primary до восстановления PG/рестарта.
2. **CLI/пробники без `ConfigCache`:** `manage.py:1530-1540` и deploy-sidecar видят env-слой. Это не влияет на бота, но даёт ложную диагностику и может упасть, если Google-ключи не заданы в окружении конкретного инструмента.
3. **Снимок `_embed_base_url`:** legacy `embed()` не перечитывает `models.embedding_base_url` после старта (в отличие от chat-модели, `llm_client.py:1234`); per-call резолвер есть только у executor. Сейчас путь не используется (control plane ON + непустой пул), но при OFF/пустом пуле смена hot-адреса не подхватится без рестарта.

**Минимальный фикс (не реализован):** продуктовый код чинить не требуется. Если убирать остаточный риск — одна строка в `manage.py::_build_rebuild_pipeline` (`manage.py:1530-1540`): заменить `settings.EMBEDDING_BASE_URL` на `resolve_embedding_profiles()["primary"].base_url` (и инициализировать `ConfigCache` в CLI), плюс одна строка в deploy-пробнике — `await ConfigCache().init(); set_config_cache(cache)` до embed-вызова. Менять `config/settings.py:408` на NanoGPT не рекомендуется: это заводской дефолт, на него опирается `tests/test_webapp_round1012_ui.py:28`, и он не лечит корень (отсутствие кэша в инструменте).

---

## B. Пустой `smart_archive`

### B.1 Жизненный цикл поколения и что именно пусто

Создание/переходы:

- `MemoryManager.initialize`/vec-recovery → `_register_index_generations` (`sm:2796`, `sm:2889`) → `db.ensure_embedding_generation` (`database.py:6811-6860`): get-or-create; при `activate=True` — `active`, иначе `building`. Существующее ACTIVE не перезаписывается.
- Догон identity в рантайме: `ensure_current_generation` (`gr:1715`) → `db.register_embedding_target_generation` (`database.py:6873`) создаёт `building` только если источник **не** пуст (`gr:1773-1778`).
- Активация: `db.activate_embedding_generation` (`database.py:6617-6680`) — target `building|ready|failed` → `active`, прежний active → `superseded`; только реестр, данные не трогает.
- Promotion контролируемой миграции: `db.promote_embedding_generation` (`database.py:6967-7030`) — требует `ready`, опциональный `data_swap`, прежний active → `active_old` (rollback-кандидат), затем target → `active`.
- Терминалы: `set_embedding_generation_status` (`database.py:6559`), `supersede_building_generations` (`database.py:6932`), F6-реконсиляция пустого источника (`sm:3120-3188`).
- Планировщик: `maybe_schedule_rebuilds` (`gr:1976`) пропускает `SOURCE_EMPTY` (`gr:2040`); `run_job` при пустом источнике сразу ставит `validation_failed`/`knn_source_empty` (`gr:1289-1293`).

Почему пусто в проде:

1. Единственный производитель `smart_archive_facts` — `compress_and_purge` (`sm:7519` вызов `db.save_archive_fact`; сразу за ним `_save_archive_embedding`, `sm:7521`).
2. При `memory.infinite_retention=true` (прод: `plans/docs/prod-params-audit-2026-09.md:11,103`; подтверждено инцидент-форензикой 2026-10 `incident-summary-01-prod-forensics.md:45`) выполняется только `_compress_purge_extract_only` (`sm:7483-7484`, `sm:7549`): граф пополняется через `_extract_and_save_graph`, **архив не пишется вообще**.
3. `_purge_archive` при этом флаге — no-op (`sm:8017`), т.е. таблица «заморожена» на состоянии до включения флага. Она равна 0 (deploy §5.3, VMQ-ENV §4) → архив никогда не наполнялся после включения (или был опустошён ещё до него).
4. Пустой источник → новое поколение не регистрируется (`gr:1773-1778`), сборка не планируется (`gr:2040`), а «зомби-`building`» строки честно переводятся в `superseded` (`sm:3120-3188`). Отсюда наблюдаемое «нет ACTIVE, gen 1–3 superseded» (VMQ-ENV §4, п.3).

Что **не** является причиной:

- **failed activate** — активация меняет только статус реестра, не строки таблицы; пустой индекс нельзя «активировать» в непустой.
- **prune** — при `infinite_retention=true` пурж архива отключён; исторический пурж до включения флага возможен, но он лишь объясняет «ноль до включения», а не текущее отсутствие.
- **rotation/supersede** — смена поколения не удаляет vec-строки; `superseded` — следствие пустого источника, а не причина.
- **незавершённый generation switch** — он оставил бы старые векторы читаемыми, а не 0 строк; и `_source_empty` показывает 0 именно в источнике.
- **dimension mismatch / DROP vec-таблиц** (`sm:2770-2777`) — мог бы обнулить vec-таблицу, но не источник; здесь источник тоже 0, поэтому механизм не применим.

### B2. Что именно блокируется

| Нога | Код | Зависит от | Состояние в проде |
|---|---|---|---|
| Поиск по сырым сообщениям (L2) | `sm:4291 search_long_term` → `db.search_messages_fts` | `smart_messages` (2 111 101 live) | **Работает, FTS-only by design** |
| Семантика архива (L3) | `sm:4345 vector_search` → gate `sm:4363` → `sm:4467` / FTS `sm:4399` | `smart_archive` / `smart_archive_facts_fts` | **0**: gate закрыт (нет ACTIVE), FTS-архив пуст |
| Семантика фактов/RAG | `sm:6355-6385` → `sm:6569`; `sm:5938 get_rag_context` | `graph_facts_vec` (39 952, int8) | **Работает** (ACTIVE compatible) |
| MCA period vector leg | `services/mca_retrieval_context.py:2584` → `memory.period_fill_candidates` | фактовые векторы | **Работает** |
| Эпизоды/истории/граф | `mca_episodes` / `mca_stories` / nodes-edges | структурные/лексические | работают; embedding-индекса у них нет |

Потребители архива, которые сейчас получают 0: L3-факты сводки (`summary_generator.py:1870`), «косвенные» факты в `query_chat_memory` (`tool_router.py:2794`), публичный `MemoryManager.vector_search`. `summary_generator` при этом сохраняет L2-FTS-цитаты и graph-факты (`summary_generator.py:1868-1885`), `tool_router` — FTS-сообщения и `get_rag_context` (`tool_router.py:2790-2815`).

Ответ на «secretly FTS-only»: для **сырых сообщений** поиск и так FTS — отдельного message-vector индекса в коде нет; пустой `smart_archive` — это отсутствующая семантическая нога по **сводным фактам**, а не скрытая поломка поиска сообщений. Деградация при этом не молчаливая: gate пишет `SmartModule: embedding generation not serviceable | index=smart_archive | ... — FTS-only (A06)` (`sm:3068-3079`), а `generation_status` отдаёт `source_empty=true` и `reindex_required=false` (`gr:1900-1927`).

### B3. Нужен ли rebuild / достаточно ли активации

- **Rebuild не нужен и не поможет.** Источник пуст: `ensure_current_generation` вернёт `None` (`gr:1773-1778`), `maybe_schedule_rebuilds` пропустит индекс (`gr:2040`), а запущенный вручную `run_job` немедленно завершится `knn_source_empty` (`gr:1289-1293`). Массовая перевекторизация при неизменной модели запрещена владельцем и здесь бессмысленна.
- **Активация существующего поколения недостаточна.** `activate_embedding_generation` (`database.py:6617`) меняет только статус; векторов в `smart_archive` нет. Вдобавок gate чтения проверяет fingerprint/размерность (`sm:2960-3077`), так что «активировать» пустой чужой индекс — это ложное состояние, а не восстановление.
- **Seed** как механизм отсутствует; ручная вставка строк — фабрикация данных, не рассматривается.

Если семантический архив действительно нужен, единственный корректный путь — **сначала вернуть производство источника**, а это продуктовое решение о retention, а не фикс дефекта:

1. либо разрешить существующую OFF-ветку `compress_and_purge` (сжатие → `save_archive_fact` → `_save_archive_embedding`, `sm:7519-7521`), что меняет поведение хранения (удаление сырья старше cutoff);
2. либо добавить отдельный инкрементальный производитель архива при `infinite_retention=true` (дизайн-изменение, вне этого аудита).

После появления source > 0 работает штатный безопасный путь: `ensure_current_generation` регистрирует `building` (`gr:1715-1780`), планировщик ставит фоновую resumable-джобу, сборка идёт в shadow-таблицу с checkpoint'ами, `promote_embedding_generation` атомарно меняет live↔shadow и оставляет прежний ACTIVE как `active_old` (`database.py:6967-7030`). Сейчас «старого индекса, который надо сохранить читаемым», нет — в нём 0 строк.

---

## Тесты (deployed tree `10f7c0f5e`, release worktree, read-only)

Команды выполнены `python -m pytest -p no:cacheprovider` с `PYTHONDONTWRITEBYTECODE=1`; рабочее дерево release-worktree осталось чистым (кроме ранее существовавшего untracked `delta-review-r1.md`).

| Прогон | Результат | Что доказывает |
|---|---|---|
| `tests/test_history_retention_toggle.py::TestCompressAndPurgeToggle` | **5 passed** | при ON сырьё сохраняется, `smart_archive` не пополняется (`search_archive_fts == []`), `_purge_archive` — no-op; при OFF — прежнее сжатие/удаление |
| `tests/test_evol010_embedding_defects.py::test_source_empty_zombie_reconciled_and_hint_honest` | **1 passed** | пустой источник → hint «source empty», зомби-`building` → `superseded`, появление фактов снова даёт `building` |
| `tests/test_p0_embed_503_failover.py::test_primary_5xx_does_not_burn_all_attempts` (2 параметра) + `::test_all_legs_down_saves_text_only_then_recovers_backfill` | **3 passed** | primary 5xx исключается и не сжигает все попытки на себе, fallback обслуживает; при всех мёртвых ногах факт сохраняется текстом и восстанавливается backfill'ом |

## Что не удалось проверить (честно)

1. **Точный исходник/команда deploy-sidecar 2.58.243** — не закоммичен. Вывод «legacy `LLMClient.embed` без `ConfigCache`» сделан по форме лога (`profile fallback_1`, 11 s, порядок primary→fallback) и по коду; различить «явно передан `settings.EMBEDDING_BASE_URL`» и «кэш не загружен» по имеющемуся evidence нельзя — обе ветки дают env-слой.
2. **Живое состояние прода сегодня** (PG `bot_settings`, `smart_archive_facts`, реестр поколений) не перечитывалось: SSH в этом проходе не использовался. Цифры взяты из deploy/VMQ-ENV evidence от 24–25.11.2026; `memory.infinite_retention=true` — из прод-аудита 09.2026 и форензики 10.2026.
3. **Историческая судьба архива до включения `infinite_retention`** (был ли он когда-либо непустым и вычищен пуржем) не проверялась по старым бэкапам.
4. **Не проверялось**, запускались ли в проде после смены провайдера CLI-пути `manage.py memory rebuild` / `history_import` (они используют env-слой и могли бы дать такой же `apinet 503` в логе, не влияя на бота).
5. Полный тестовый набор не прогонялся; выполнены 9 targeted-тестов на deployed tree. Ранжирование/релевантность выдачи на реальном корпусе не измерялись.

## Backlog (не блокирует, не входит в текущий фикс)

- **BL-EMB-TOOLING-01:** CLI/пробники без `ConfigCache` (`manage.py:1530-1540`, deploy-sidecar) видят env-слой и могут рапортовать apinet как primary. Гигиена: инициализировать кэш или читать `resolve_embedding_profiles()`.
- **BL-EMB-HIST-02:** `tools/history_import/llm_worker.py:535-537` (`EmbedClient`) по умолчанию берёт `settings.LLM_BASE_URL`/`LLM_API_KEY`, а не embedding-профиль; сверить с фактическим использованием CLI.
- **BL-EMB-SNAPSHOT-03:** legacy `LLMClient.embed()` фиксирует `_embed_base_url`/`_embed_model` в `__init__` и не перечитывает hot при смене `models.embedding_base_url`; per-call резолвер имеет только executor. Сейчас не проявляется (control plane ON, пул непуст).
- **BL-MEM-ARCHIVE-04:** продуктовая развилка «семантический архив при бессрочном хранении»: либо OFF-ветка сжатия, либо новый инкрементальный producer. Требует решения владельца, не является дефектом 2.58.243.
