# AdminBot — актуальная архитектурная карта

> Составлено 2026-12-06 по фактическому коду ветки `docs/project-reorg-01` (база `master` 2a19ed497).
> Единственный источник истины — код (`bot.py`, `handlers/`, `services/`, `web/`, `config/`).
> Подробные карты подсистем — `plans/docs/architecture/`. Исторический дневник раундов
> (03.09–07.10.2026, ~4.6k строк) сохранён как `plans/archive/ARCHITECTURE-journal-to-2026-10-07.md`.
> Продуктовые требования — `plans/current_task.md` (gitignored), `plans/owner_inputs/`,
> `plans/features/**/source-*.md`; постоянные правила — `AGENTS.md`.

## 1. Назначение и границы

AdminBot — личный Telegram-бот для чатов владельца: реакции/релеи на участников, SmartModule
(саммари, фактчек, поиск, пересказ ссылок/видео, расшифровка голоса), память (GraphRAG),
прямой диалог с ботом и Telegram Mini App (TMA) для управления. Это не multi-tenant SaaS:
один процесс, чаты владельца, отдельный тестовый чат «Тестовая».

Архитектурное правило проекта (полный текст — `AGENTS.md` §0, §3):
**семантику решают штатные LLM, исполнение и целостность — код.** Код владеет состоянием,
авторизацией, оплатой, идемпотентностью, миграциями и доставкой; LLM не является источником
полномочий. Искусственные лимиты допустимы только с объективным основанием.

## 2. Runtime: один asyncio-процесс

```
Telegram ──polling──> aiogram Dispatcher ──> handlers/ ──> services/
                                   │
        FastAPI/uvicorn (web/app.py) ── /api/*, /web/*, /healthz
                                   │
   APScheduler/фоновые задачи ──────┤
                                   ├── SQLite (aiosqlite + FTS5 + sqlite-vec): память, события, jobs
                                   ├── PostgreSQL 16 (asyncpg): настройки, RBAC, бюджеты, лора, персона
                                   └── внешние API: LLM, embeddings, STT, поиск, yt-dlp/Cobalt, image gen
```

`bot.py` создаёт зависимости (DI через kwargs), регистрирует роутеры в фиксированном порядке,
запускает фоновые сервисы **до** `dp.start_polling`, поднимает uvicorn в том же событийном цикле
и корректно останавливает всё по SIGTERM (`_safe`-shutdown). Один процесс — один владелец SQLite.

Точки входа:

| Точка | Назначение |
|---|---|
| `bot.py` | основной запуск: aiogram polling + uvicorn + планировщики |
| `web/app.py` | FastAPI: TMA-статика, `/api/*`, `/healthz`, `/media/{file_id}` |
| `manage.py` | CLI: `import_history`, `retention`, `memory`, `rebuild-dossiers`, `disk`, `diag`, `aliases`, … |
| `tools/telegram_e2e/` | отдельный E2E-раннер Telegram Web (Gateway + CLI), не часть runtime бота |
| `docker-compose.yml` | локальные сервисы: `telegram-bot-api`, `cobalt`, `bgutil-ytdlp-pot-provider`, `postgres` |

## 3. Каталоги и ответственность

| Каталог | Содержимое |
|---|---|
| `handlers/` | Telegram-роутеры: команды, триггеры, релеи; тонкий слой, делегирует в `services/` |
| `services/` | Вся бизнес-логика: LLM, память, summary, factcheck, поиск, медиа, RBAC, бюджеты, события |
| `web/` | FastAPI (`web/app.py`, `web/api/*`), TMA: `index.html`, `app.js`, `static/` (zero-build Vue 3) |
| `SmartModule/` | Пакет голосовой транскрибации (контроллер-Стратегия: Groq/OpenRouter) |
| `filters/` | Формальные фильтры aiogram (словари триггеров, автор, тип медиа) |
| `config/` | `settings.py` (env + код-дефолты + `APP_VERSION`), `test_environment.py` (ID «Тестовой»), сид настроек |
| `tests/` | pytest-сьют (contract/integration/regression), `tests/js` — JS-юниты |
| `tools/` | E2E-раннер, `video_downloader`, `disk_retention`, служебные скрипты |
| `scripts/` | Разовые/эксплуатационные скрипты (импорт, миграции, шрифты) |
| `docs/` | Runbook'и эксплуатации, справочник env, контент/медиа |
| `plans/` | Требования, планы фич, evidence, отчёты, архив; `plans/docs/architecture/` — карты подсистем |

## 4. Telegram-слой и маршрутизация

Порядок регистрации — `bot.py` (`dp.include_router(...)`, ~стр. 899–1017); узкие роутеры раньше
широких, неподходящее возвращает `UNHANDLED` и уходит дальше:

1. `summary_observer` → `summary` (`/summary`, `/sum`)
2. `factcheck` → `search` → `youtube` → `web` → `checkup`
3. `direct_chat` (обращение к боту) → `voice_transcription`
4. `admin_commands` → `menu` (`/menu`) → `debug_config` → `info`
5. `slava_presence` → `alan_greeting` → `chat_lifecycle` (вход/выход/миграция чата)
6. `kostik` → `alan` → `dead_page` → `dead_page_delete` → `war_alert` → `common`
7. `olya` → `video_download` → `slavik` → `vasya`

Формальные команды/префиксы и callback-data — код; смысловые триггеры и выбор инструментов —
LLM (см. §0/§3 `AGENTS.md`). Новые формулировки не должны требовать нового обработчика.
Детали: `plans/docs/architecture/telegram-and-routing.md`.

## 5. Прямой ответ (direct chat)

`handlers/direct_chat.py` → `services/direct_chat_service.py`:

1. **Контекст** — `direct_context_composer` + `model_capacity` + `auto_budget`: окно модели,
   RAG-факты, thread, global summary, target/protected, время чата; физическое переполнение
   обрабатывается сжатием/разбиением, а не молчаливым `text[:N]`.
2. **L1-план** — `services/direct_l1.py` и `response_extent`: REPLY / REACT / SILENT,
   структура и полнота ответа; решение принимает LLM.
3. **Инструменты** — `tool_schemas` (JSON Schema), `tool_loop`, `tool_router`, `tool_result`;
   многошаговые цепочки и честные `limitations`; ошибки инструментов не маскируются.
4. **Синтез/вербализация** — `system2_handoff`, `negative_constraints`, `style_policy`,
   `prompt_composer`; смысл отделён от доставки (`response_document`).
5. **Доставка** — `outgoing_guard`, `public_speech_guard`, `telegram_send`; rich→plain без
   регенерации, идемпотентность и защита от повторной отправки.

Детали и текущие константы: `plans/docs/architecture/direct-response-pipeline.md`.

## 6. Память и GraphRAG (SQLite)

Хранилище — `services/database.py` (единый владелец схемы) + `summary_memory.py`.
В этом дереве `PRAGMA user_version = 37`; миграции аддитивные, идемпотентные, с книгой
`schema_migrations` (реестр mca-14) и авто-бэкапом перед DDL. FTS5 и `sqlite-vec` — индексы
поверх сообщений/фактов; `float[3072]` (gemini-embedding-001).

* **L1** — окно сообщений (`smart_messages`), **L2** — сырьё 30 дней + FTS, **L3** — факты графа
  (`graph_facts`, `nodes`/`edges`, TTL, importance, time-decay, дедуп/реранк).
* **GraphRAG** — извлечение фактов LLM (`FACT_EXTRACT_PROMPT`), `graphrag_rebuild` (resume,
  честные fail/checkpoint), `embedding_control_plane` (квоты/поколения/namespace).
* **Производные контуры** — Сон/убеждения (`dream_worker`), Ностальгия (`nostalgia_worker`),
  Лор/досье (`lore_worker`, `lore_compiler_service`), эпизоды/истории (`mca_episodes`).
* **Канонический контекст** — `canonical_context`/`canonical_messages`: единый формат строк
  `[дата | автор | id]: текст`, неприкосновенность заголовков при усечении, provenance/цитаты.
* Сам-ответы бота — отдельный origin `bot_self_reply`, исключены из Сна/убеждений/дедупа,
  видны direct-пути с анти-эхо инструкцией.

Детали: `plans/docs/architecture/memory-graphrag.md`.

## 7. PostgreSQL: настройки, права, бюджеты, персона

`services/pg_db.py` (asyncpg, без ORM) создаёт аддитивно ~25 таблиц: `bot_settings`, `bot_admins`,
`bot_roles`, `chat_admins`, `param_permissions`, `chat_keys`, `chat_profiles`, `chat_usage`,
`worker_budget`, `llm_usage_events`, `llm_model_prices`, `chat_lore_history`, `cover_style_*`,
`image_reservation`, `personas`/`persona_traits`/`persona_state`, `uptime_events`, `anticliche_cache`.

Путь чтения настроек: `hot.get(key, default)` → `ConfigCache` (in-memory, LISTEN/NOTIFY,
fail-open) → per-chat `chat_params` (`chat_id`) → код-дефолт `config/settings.py`.
RBAC v2 — `permissions.py`/`roles.py`/`access.py` (`section./param./key./action.`),
TMA-аутентификация — HMAC-валидация Telegram `initData` (`web/api/deps.py`).
Бюджеты — `worker_budget`, `budget_limits`, `budget_gate`, `chat_usage`; ключи BYOK — `chat_keys`
с маской `{configured,last4}`. Без доступного PG бот деградирует до env-дефолтов, а TMA-запись
честно отвечает ошибкой; секреты не попадают в логи (R17).

Детали: `plans/docs/architecture/postgres-config-rbac-budgets.md`.

## 8. Крупные подсистемы

| Подсистема | Ключевые файлы | Карта |
|---|---|---|
| Summary | `summary_generator`, `summary_l1_*`, `summary_l2_*`, `summary_execution_input`, `summary_source_window`, `summary_run_store`, `summary_article_formatter`, `summary_test_run` | `summary-pipeline.md` |
| Factcheck | `factcheck_orchestrator`, `_planner`, `_context`, `_attribution`, `_suitability`, `_renderer`, `temporal_factcheck` | `factcheck-search-media.md` |
| Поиск/веб/видео/голос | `search_aggregator`, `search_service`, `web_content_extractor`, `web_summarizer_service`, `youtube_*`, `video_cascade_client`, `media_*`, `SmartModule/*` | `factcheck-search-media.md` |
| Изображения и зрение | `image_generation`, `image_prompt_compiler`, `image_capabilities`, `cover_style_*`, `mca_vision`, `postgen_vision`, `image_context_memory` | `images-and-vision.md` |
| Персона/речь/промпты | `prompt_registry`, `prompt_factory`, `prompt_composer`, `style_policy`, `mca_expression`, `bot_persona`, `mca_humor_*` | `persona-prompts-style.md` |
| MCA/агентность/наблюдаемость | `agentic_events`, `mca_events`, `task_supervisor`, `provenance`, `claim_envelope`, `execution_graph_source`, `mca_intents`, `mca_experience`, `mca_watchdog` | `agentic-mca-observability.md` |
| TMA/Web | `web/app.py`, `web/api/*`, `web/index.html`, `web/app.js`, `web/static/*` | `web-tma.md` |
| Фоновые воркеры | `summary_scheduler`, `goodmorning_scheduler`, `lore_worker`, `dream_worker`, `nostalgia_worker`, `anticliche_worker`, `memory_backup`, `memory_maintenance`, `uptime_heartbeat` | `workers-and-schedulers.md` |

## 9. Контракты и инварианты

* **Права и оплата** — только код: ACL/роли, BYOK-резолв, бюджеты, emergency stop,
  идемпотентность и дедупликация. LLM не выдаёт разрешения и не подтверждает оплату.
* **Секреты (R17)** — только `{configured,last4}` в UI/логах; полные значения не печатаются,
  не коммитятся, не передаются в evidence. Локальное хранение секретов утечкой не считается
  (`AGENTS.md` §7.1).
* **БД** — SQLite-миграции аддитивные/идемпотентные, перед DDL — бэкап, `user_version`
  только растёт; PG — `CREATE TABLE IF NOT EXISTS`/`ADD COLUMN IF NOT EXISTS`, без деструктивных
  перестроек. Прямое редактирование рабочей БД агентом запрещено.
* **Наблюдаемость** — структурированные события `mca_events`/`agentic_events`, `run_id`,
  reason-коды, ring-buffer логов с маскировкой; «нет данных» не подменяется нулём.
* **Релиз** — код-кандидат и задеплоенный ref различаются; доставка подтверждается фактическим
  `/healthz`, версией, схемой и smoke (`AGENTS.md` §7; `plans/docs/architecture/release-and-testing.md`).
* **Приёмка** — уровни evidence (unit/integration/live/Telegram E2E) не смешиваются;
  mock не выдаётся за live. Обязательные контракты и независимое ревью сохраняются.

## 10. Ограничения

Внешние и обоснованные ограничения (окно модели, размер сообщения Telegram, rate limit/
FloodWait, квоты провайдеров, таймауты операций, конкурентность) должны иметь область действия,
поведение на границе и альтернативу по `AGENTS.md` §0/§4. Предел одного вызова не является
пределом задачи: используется разбиение, очередь, сохранение состояния и продолжение.
Новые продуктовые квоты «для экономии» запрещены без решения владельца.

## 11. Сжатие статики (решение WONTFIX)

`brotli` — **WONTFIX** для runtime: сжатие выполняет Caddy через **zstd + gzip**, а `brotli`
остаётся только build-time зависимостью шрифтового субсета (`scripts/requirements-font.txt`).
`requirements.txt` не содержит brotli; это зафиксировано тестом `tests/test_avatars_round1017.py`.

## 12. Куда смотреть дальше

* Подсистемы: `plans/docs/architecture/` (индекс — `plans/docs/architecture/README.md`).
* Активные требования/планы: `plans/current_task.md`, `plans/owner_inputs/`, `plans/features/`.
* Отчёты приёмки/ревью: `plans/reports/` (актуальные), `plans/archive/reports/` (история).
* История решений: `plans/archive/ARCHITECTURE-journal-to-2026-10-07.md`, ADR в профильных
  `plans/features/**` и `plans/archive/**`; durable-память — OpenViking.
* Эксплуатация: `AGENTS.md`, `docs/runbook-*.md`, `docs/environment.md`.
