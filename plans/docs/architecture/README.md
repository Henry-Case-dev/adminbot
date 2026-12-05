# Карты подсистем (`plans/docs/architecture/`)

Актуальные документы по фактическому коду (сверка 2026-12-06, база `master` 2a19ed497).
Общая карта и инварианты — `plans/ARCHITECTURE.md`. Исторический дневник раундов —
`plans/archive/ARCHITECTURE-journal-to-2026-10-07.md`.

| Документ | О чём |
|---|---|
| `telegram-and-routing.md` | порядок роутеров, фильтры, команды, тестовый чат |
| `direct-response-pipeline.md` | контекст → L1 → инструменты → синтез → доставка |
| `memory-graphrag.md` | SQLite-схема, L1/L2/L3, GraphRAG, provenance, retention |
| `postgres-config-rbac-budgets.md` | PG-таблицы, hot-config, RBAC, бюджеты, ключи |
| `summary-pipeline.md` | Hybrid Summary: окно → L1 → FactPackage → L2 → публикация |
| `factcheck-search-media.md` | фактчек, поиск, веб/YouTube, видео, голос |
| `images-and-vision.md` | генерация/обложки/зрение и их квоты |
| `persona-prompts-style.md` | реестр промптов, персона, стиль, авторские настройки |
| `agentic-mca-observability.md` | события, задачи, provenance, интенты, наблюдаемость |
| `web-tma.md` | FastAPI, TMA, RBAC-аутентификация, статика |
| `workers-and-schedulers.md` | фоновые процессы, durable-задачи, диск |
| `release-and-testing.md` | уровни тестов, Telegram E2E, релиз/откат, evidence |

## Как поддерживать

* Меняется контракт/поток — обновляется соответствующий документ **в том же изменении**,
  без накопительного дневника и без дублирования кода.
* Не создавать обязательный реестр/граф/карту ради отчётности; документ описывает
  существующую архитектуру, а не управляет разработкой.
* Исторические решения остаются в ADR/архиве и не переписываются под текущее состояние.

## Другие документы `plans/docs/`

* `canon/` — эталоны промптов/каноны (источник для байт-тестов).
* `*-research.md`, `mca-round1027-plan.md`, `*-round1025.*` — исследования и планы прошлых
  раундов; это исторические материалы, не текущая карта.
