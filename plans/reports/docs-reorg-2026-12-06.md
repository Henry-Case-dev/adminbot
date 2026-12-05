# Реорганизация документации и `plans/` — 2026-12-06

Задача: `PROJECT-DOCS-REORG-01` (P0, maintenance-child `EPIC-LIVING-PERSONALITY`).
Ветка: `docs/project-reorg-01`, база `master` `2a19ed497`. Работа выполнена в изолированном
worktree; продуктовый код, тесты, миграции, config, web, handlers/services **не изменялись**,
`plans/workflow.db` не трогался. Push/deploy/merge не выполнялись.

## 1. Измерения до/после (фактические, без оценок)

| Объект | До | После | Δ |
|---|---:|---:|---:|
| `plans/` | 9501 файл / 586.4 MB | 9461 / 580.4 MB | −40 файлов / −6.0 MB |
| `plans/features/` | 7962 / 534.5 MB | 7913 / 530.5 MB | −49 / −4.0 MB |
| `plans/archive/` | 1270 / 42.2 MB | 1262 / 42.1 MB | −8 / −0.1 MB |
| `plans/reports/` | 112 / 2.0 MB | 116 / 2.0 MB | +4 pinned отчёта возвращены |
| `plans/docs/` | 22 / 1.3 MB | 35 / 1.4 MB | +13 (карты подсистем) |
| `plans/ARCHITECTURE.md` | 4637 строк / 1913.2 KB | 188 строк / 16.1 KB | −4449 строк (−99.2%) |
| `README.md` | 1088 строк / 300.6 KB | 124 строки / 8.2 KB | −964 строки |
| `plans/project.md` | 9.0 KB (OpenSpec-эпоха) | 6.1 KB, актуальный паспорт | переписан |
| `plans/MEMORY.md` | 23.7 KB | 24.3 KB (исправлены устаревшие указатели) | точечно |
| `plans/owner_questions.md` | 17.0 KB | 16.0 KB | снят устаревший блокер |
| `docs/` | 5 файлов / 0.1 MB | 7 / 0.1 MB | +`environment.md`, `content-and-media.md` |

Удалено **56 файлов / 6.35 MB** (см. §4). Перемещено без потери: 2 крупных исторических
документа (журнал архитектуры и полный прежний README), UI-аудит, 4 pinned-отчёта.
Остальной объём `plans/features` — уникальное evidence и карты требований; они сохранены.

## 2. Что сделано с актуальной архитектурой

* `plans/ARCHITECTURE.md` — новая компактная карта по **фактическому коду** базы:
  runtime-топология, точки входа, слои, порядок роутеров, direct-пайплайн, память/SQLite
  (в этом дереве `user_version=37`), PostgreSQL (25 таблиц), Summary, фактчек/поиск/медиа,
  изображения/зрение, персона/промпты, MCA/наблюдаемость, TMA, воркеры, контракты, ограничения.
* `plans/docs/architecture/` — 12 логически организованных документов + индекс:
  `telegram-and-routing`, `direct-response-pipeline`, `memory-graphrag`,
  `postgres-config-rbac-budgets`, `summary-pipeline`, `factcheck-search-media`,
  `images-and-vision`, `persona-prompts-style`, `agentic-mca-observability`, `web-tma`,
  `workers-and-schedulers`, `release-and-testing`.
* Многомесячный дневник раундов, релизные отчёты, результаты ревью и списки тестов
  **убраны из актуальной карты**; они не удалены как уникальная история, а сохранены в
  `plans/archive/ARCHITECTURE-journal-to-2026-10-07.md` (4637 строк, git mv).
* Уникальные технические контракты (R17-секреты, DDL-политика, provenance, границы §0,
  release/evidence, WONTFIX по brotli) перенесены в актуальные документы, а не потеряны.
  Строки `WONTFIX`/`zstd`/`brotli`, которые проверяет `tests/test_avatars_round1017.py`,
  сохранены в новой карте — тест не менялся (проверка: 2 passed).

## 3. README, project, память и инструкции

* Полный прежний `README.md` (накопительный changelog 300 КБ) — `plans/archive/README-full-2026-12-06.md`.
  Новый README: назначение, быстрый старт, карта документации, возможности, настройки/секреты,
  деплой на актуальный VPS, тесты, мониторинг, известные нюансы. Уникальные разделы вынесены
  без пересказа: `docs/environment.md` (справочник `.env`, 39 КБ) и `docs/content-and-media.md`.
* `plans/project.md` переписан: актуальный стек, git-политика (`plans/` tracked кроме
  `current_task.md`/`workflow.db`), DDL-правила, R17, промпты, §0. Удалены инструкции
  OpenSpec-эпохи (spec/tasks/backlog как обязательный процесс).
* `plans/MEMORY.md`: устаревшие указатели `plans/workflow_state.md`/`runtime_task.md` заменены
  на `plans/workflow.db`; исправлен старый VPS; снято противоречие «live-проверки только
  владелец» (владелец не QA — проверяют агенты, платёжные границы по `AGENTS.md` §5/§5.1).
* `plans/owner_questions.md`: «леджер» заменён на штатное закрытие через `workflow.db`/evidence;
  `OQ-16` (миграция VPS) закрыт фактом завершённой миграции 29.10.2026.
* `plans/archive/INDEX.md` дополнен журналом перемещений/удалений 2026-12-06.

Найдены и устранены именно наследуемые требования: читать/обновлять `workflow_state.md`
и `runtime_task.md`, считать старый ARCHITECTURE актуальной картой, вести накопительный
changelog в README, держать OpenSpec-процесс, считать владельца обязательным live-QA.
Сохранены: §0 ARCHITECTURAL LAW, оригинальные требования/`owner_inputs`, независимое ревью,
фактическая доставка, R17, DDL/безопасность/секреты.

## 4. Удалено (56 файлов, 6.35 MB) — с проверкой ссылок и дублей

1. **Устаревшие копии workflow-реестров (7 файлов, 2.36 MB):**
   `plans/archive/registries-2026-12-03/{progress_scope.json,workflow_state.md}`,
   `plans/archive/legacy-exec-state-2026-12-03/{backlog.md,metrics.md,owner_live_checks.md,runtime_task.md}`,
   `plans/archive/verification_cache-2026-10-23.json`.
   Проверка: 0 ссылок из кода/тестов/активных задач; каноническое состояние — `plans/workflow.db`.
2. **Точные дубликаты evidence (49 файлов, 3.99 MB):** `_rev2_*`/`_strong_*`/`tma-android-*`
   копии в `plans/features/soul-1/evidence/glass-tiera/` и `.../review-r2/app-base2.js`.
   Проверка: MD5-идентичность подтверждена, у каждого удалённого файла остался байт-идентичный
   экземпляр; текстовых ссылок на удалённые имена — 0. Кросс-фичевые дубликаты (cfg↔p0-vision,
   add-tr↔p0-vision, soul↔asap8) **не удалялись**, т.к. принадлежат разным evidence-цепочкам.

Не удалялись: `plans/workflow.db` (+WAL/SHM), `plans/current_task.md`, `owner_inputs/` (131 файл,
4.4 MB), активные feature-каталоги, 83 `requirements-map*.json` (42.4 MB — на них ссылаются
payload'ы `workflow.db`, включая незавершённые задачи), уникальное evidence, `media/`, чужие
worktree. Весь мусор в archive не сваливался: удалялись только подтверждённые копии/устаревшее.

## 5. Проверки

* `git diff --check` — чисто; изменены только docs/plans (см. `git status`), кода/тестов нет.
* Возвращены 4 pinned-отчёта из archive в `plans/reports/` (их отсутствие ломало существующие
  тесты, а `archive/INDEX.md` прямо предписывал их держать в `plans/reports/`):
  `tests/test_round1025_f8_registry.py`, `test_webapp_hotfix{6,7,8}_round1025.py`.
  Прогон: `test_round1025_f8_registry` (pinned) — passed; 3 hotfix-файла + avatars — 85 passed.
* `tests/test_avatars_round1017.py` (проверяет `WONTFIX`/`zstd`/`brotli` в ARCHITECTURE и
  `zstd` в README) — 2 passed.
* Ссылки: проверены все новые/изменённые документы и `plans/docs/architecture/` на локальные
  пути; отсутствуют только ожидаемые gitignored/локальные (`plans/current_task.md`,
  `deploy_commands.txt`). Ссылки на перемещённые документы обновлены (README, INDEX, MEMORY).
* `plans/workflow.db` читался только read-only (`mode=ro`); записей не было.

## 6. Что сохранено как история/требования

* Оригинальные ТЗ и owner inputs — без изменений.
* `plans/archive/ARCHITECTURE-journal-to-2026-10-07.md` — полный журнал решений/раундов.
* `plans/archive/README-full-2026-12-06.md` — полный прежний README (включая исторические
  детали функций/мониторинга).
* `plans/archive/reports/UI_AUDIT_REPORT-round1021.md` — исторический UI-аудит; в корне —
  короткий указатель для совместимости со скриптом.
* ADR/спеки/evidence в `plans/features/**` и `plans/archive/**` — не переписывались.
* `plans/docs/canon/` (эталоны промптов) — не тронут.

## 7. Состояние разработки и очередь (read-only снимок `workflow.db`)

* Фокус: `EPIC-LIVING-PERSONALITY` (IN_PROGRESS); production — **2.58.313** @
  `fb901819e31e309dbcc91f9f11c9af5a5b330a63`; база этой ветки — `master` `2a19ed497`
  (origin/master в локальном репо: `24ca634be`, 2.58.128 — линии не сливались).
* В очереди 219 задач: DONE 125, VERIFIED 29, PENDING 34, IN_PROGRESS 9, READY 7,
  NEEDS_FIXES 3, REVIEW 3, READY_TO_SHIP 2, BLOCKED 2, WAITING_EXTERNAL 2, CANCELLED 3.
  Открытых (не DONE/VERIFIED/CANCELLED) — 62.
* Активные P0 эпика: Adaptive Voting Engine/приёмка, Durable Actions/обязательства,
  модерация (бессрочность/приёмка/релиз 2.58.314), shop-интерфейс/каталог, AGENTIC-PROMISE,
  LIMITS-AUDIT/LIMITS-FREEDOM, PROJECT-DOCS-REORG-01.
* Checkpoint: `Next execution: awaiting_children`; 10 активных назначений; human gate — нет.

## 8. Ограничения и следующий шаг

* Карта описывает **фактический код этой базы** (2.58.111-эпоха); production/release-line
  (2.58.313) и незавершённые ветки эпика (moderation/obligations/action-runtime) в базе
  отсутствуют. Это отражено в документах: контракты описаны version-agnostic, а in-progress
  эпик — ссылками на требования/планы, без выдуманного «уже реализованного».
* Крупный объём `plans/features` (530 MB) — в основном уникальное evidence и карты требований;
  дальнейшая очистка возможна только точечно, после закрытия соответствующих задач и
  перепроверки ссылок (не массовым переносом в archive).
* Следующий шаг: ревью этого diff независимым Reviewer; merge/push — за координатором.
