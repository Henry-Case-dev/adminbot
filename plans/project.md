# AdminBot — краткий паспорт проекта

> Актуализировано 2026-12-06. Это не ТЗ и не очередь задач: требования —
> `plans/current_task.md` (gitignored), `plans/owner_inputs/`, `plans/features/**/source-*.md`;
> состояние исполнения — `plans/workflow.db` (`workflow_tasks`); постоянные правила — `AGENTS.md`;
> архитектура — `plans/ARCHITECTURE.md` и `plans/docs/architecture/`.

## Что это

Личный Telegram-бот для чатов владельца: реакции/релеи на участников, SmartModule
(саммари, фактчек, поиск, пересказ ссылок/видео, расшифровка голоса), память (GraphRAG),
прямой диалог и Telegram Mini App для управления. Пет-проект; стоячее согласие владельца
на включение готовых независимо проверенных функций — `AGENTS.md` §7.

## Стек

| Слой | Технологии |
|---|---|
| Runtime | Python 3.12+, asyncio, aiogram 3.x (polling) |
| Web/TMA | FastAPI + uvicorn; Vue 3 zero-build, vendored Tailwind/DOMPurify/vis-network |
| Локальное состояние | SQLite (aiosqlite) + FTS5 + sqlite-vec |
| Настройки/метаданные | PostgreSQL 16 + asyncpg (локальный Docker) |
| LLM/embeddings/STT | OpenAI-совместимый клиент, провайдеры/фолбэки, Gemini embeddings, Groq/OpenRouter STT |
| Планировщик/тесты | APScheduler; pytest + pytest-asyncio; Playwright/Browser Use для UI |

Внешние зависимости и версии — `requirements.txt`, `pytest.ini`, `docker-compose.yml`;
не дублировать их в документации.

## Репозиторий и данные

* Ветка разработки — `master`; релизная линия может бампать `APP_VERSION` отдельными
  коммитами. Deployed ref ≠ наличие кода в Git; доставка проверяется фактически.
* `plans/` отслеживается git, **кроме** `plans/current_task.md` (личный ввод владельца,
  gitignored) и `plans/workflow.db`/WAL/SHM (каноническое состояние, не коммитится).
* `media/` — production-артефакт: изменённые файлы доставляются и проверяются; cookies/
  секреты не коммитятся.
* `.env` — локальный, не коммитится; в git только `.env.example` с плейсхолдерами.
* Conventional commits; перед коммитом — `git diff --check`, затронутые тесты, независимое
  ревью. Force-push и переписывание общей истории без решения владельца запрещены.

## DDL и данные

* SQLite: аддитивные идемпотентные миграции, `PRAGMA user_version` только растёт, FTS/vec
  не пересоздаются без необходимости; перед DDL — авто-бэкап. Текущая версия — в
  `services/database.py`, не в этом файле.
* PostgreSQL: `CREATE TABLE IF NOT EXISTS` / `ADD COLUMN IF NOT EXISTS`, без деструктивных
  перестроек; `PgDatabase.init()` идемпотентен.
* Прямое редактирование рабочей БД, ручное удаление WAL, `VACUUM FULL` — запрещены.
* Импортированная история иммутабельна; исправления — производными записями/архивом.

## Секреты (R17)

* В UI/логах/API — только `{configured,last4}`; полные значения не печатаются, не коммитятся,
  не передаются в evidence/чат.
* Локальное хранение секретов на машине владельца утечкой не считается; утечка — только
  выход за локальный контур (commit/push/публикация/третьи лица). Решение владельца
  2026-12-06; ротация без внешнего раскрытия не требуется (`AGENTS.md` §7.1).

## Промпты и авторские настройки

* Прод-каноны — модульные константы/`services/prompt_registry.py`; правка — через
  `PREV_*`-снапшот и байт-тесты, `PROMPT_MIGRATIONS` не ломать.
* Personality Core, Style/Expression и авторские тексты не редактируются ради тестов или
  несвязанных фиксов. Локальные квоты не должны вытеснять управляющие инструкции.
* Эталоны — `plans/docs/canon/`; исторические каноны — только аварийный backup.

## Семантика и код

Естественный язык, намерения, уместность и выбор инструментов — LLM; код — состояние,
авторизация, оплата, идемпотентность, миграции, доставка. Смысловые регулярки/списки слов/
«фраза → инструмент» запрещены (`AGENTS.md` §3). Ограничения — только с объективным
основанием и поведением на границе (`AGENTS.md` §0/§4).

## Где что искать

* Архитектура: `plans/ARCHITECTURE.md`, `plans/docs/architecture/`.
* Требования/планы: `plans/current_task.md`, `plans/owner_inputs/`, `plans/features/`.
* Отчёты: `plans/reports/` (актуальные), `plans/archive/reports/` (история).
* Эксплуатация: `AGENTS.md`, `docs/runbook-*.md`, `docs/environment.md`.
* Durable-память решений: OpenViking (`viking://user/default/memories/entities/project/`).
