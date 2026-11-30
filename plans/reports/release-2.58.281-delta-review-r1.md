# Release 2.58.281 — независимое combined-ревью delta (r1)

Дата: 2026-12-01. Роль: независимый Reviewer (read-only). Деплой, SSH, push и запись в production
не выполнялись. Production остаётся на 2.58.280.

## 0. Вердикт

**APPROVED_FOR_RELEASE_PREPARATION** — код и миграция v51 соответствуют заявленному контракту LP-11-A,
состав delta точный, регрессий не найдено. Блокирующих дефектов нет. Есть одно обязательное
преддеплой-условие (F1: длительность backup-guard на 6.6 GiB БД и проверка unit Type/TimeoutStartSec)
и три наблюдения (F2–F4). Они не требуют правок кода.

## 1. Кандидат и происхождение

| Роль | Значение | Проверено |
| --- | --- | --- |
| Candidate | `b08b84d966817eba00a5a8d7780e7f72c52a67c5`, tree `a1af6239b2403cbfdd5af1e9fb0d1cd068bf0eba`, parent `4855d9daa` | да |
| Evidence tip | `27d57042712098d5696b8ba99eefad016533a29c`, tree `635ca545af799fb95296c9822319cba69df811a4` | да |
| Base / production | `d774d75223fdf6488fa8fae72d6f252c37cf9707` (2.58.280) | да, `merge-base --is-ancestor` = 0, до candidate 2 коммита |
| LP-11-A input | `36adc70b6c36a09ddecac2e87c33418ab46c4f3c` | да |
| LP-11-A review | `1c5c8320570f241c2a48772a75512ad009949247` | да, blob 16 672 B, SHA-256 `0D4A11865B60851196881313C677573E1FE5333100BA5CB90B76F7E7CD27393B` — совпал |
| Worktree | `…/release-2-58-281-cb1233779777-27ed92d8`, HEAD `27d570427`, clean | да |

`b08b84d96..27d570427` — ровно один docs-файл (`plans/reports/release-2.58.281-combined-predeploy-evidence.md`),
продуктовых изменений сверх кандидата нет.

## 2. Состав delta (п.1)

`git diff --name-status d774d752..b08b84d96` = **12 путей**: 7 LP-11-A (`services/database.py`,
`services/memory_topics.py`, `tests/test_fc_trust_s6_run_link.py`, `tests/test_lp11a_memory_topics.py`,
`web/api/__init__.py`, `web/api/memory_topics.py`, `web/app.py`) + 5 version-файлов.
`--numstat`: +2228/−12 (LP-11-A часть +2219/−3). Ни один другой файл 2.58.280 не изменён.

Идентичность LP-11-A:

- патч `git diff d774d752..4855d9da` ≡ `git diff 36adc70b^..36adc70b`: оба 216 972 B,
  SHA-256 `38609E5CD527DA22B929BDC80534384A3351F74E1FACB5F43D015C051E37E9DD` (байт-идентичны);
- все 7 blob'ов совпадают с input-коммитом (`aa42ae19…` database.py, `aa7f4198…` memory_topics.py,
  `89ab9588…` s6-тест, `e0164074…` lp11a-тест, `74550ba7…` api/__init__.py, `2c205acb…` api/memory_topics.py,
  `f3456a49…` app.py);
- родитель `4855d9daa` = production-база, cherry-pick чистый, дерево не содержит конфликтных маркеров.

**Версия:** 5 файлов / 9 замен (`config/settings.py` 1/1, `plans/docs/param-registry-round1025.meta.md` 1/1,
`tests/test_q07_field_stats.py` 3/3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3/3,
`tools/ui_mod_acl_m4b3_status_e2e.py` 1/1). `git diff --word-diff=porcelain … -- config/settings.py`
даёт только `-"2.58.280"` / `+"2.58.281"`; runtime `config.settings.APP_VERSION == "2.58.281"`.
Остальные вхождения `2.58.280` — только исторические отчёты `plans/reports/release-2.58.280-*.md`.

## 3. Миграция v51 (п.2) — независимая проба

Код: `services/database.py:1903` `_SCHEMA_VERSION_MEMORY_TOPICS = 51`, шаг `MigrationStep(51,
"memory_topics_v51")` (`:3259-3262`), метод `_migrate_memory_topics_v51` (`:3955-3981`) применяет DDL
владельца из `services/memory_topics.py:88-134` (2 таблицы + 4 индекса) и фиксирует `PRAGMA user_version = 51`.
Реестр: 51 шаг, версии уникальны, голова = 51 (`self_diag_samples_v49`, `factcheck_run_link_v50`, `memory_topics_v51`).
Backup-guard — штатный `services/memory_backup.migration_backup` (`services/database.py:3301-3307`).

Проба выполнена заново (свои скрипты, не harness Builder'а), база **создана кодом 2.58.280**, поднята кодом
кандидата — как на production:

| Сценарий | Результат |
| --- | --- |
| Fresh 0 → 51 | `user_version=51`; 2 таблицы (`mca_topics`, `mca_topic_links`); ровно 4 индекса `idx_mca_topic*`; строка v51 ровно 1; книга 51 |
| Production-like 50 → 51 (101 таблица, 2 сообщения, 1 эпизод, 1 coverage) | 0.12 s; `user_version=51`; 103 таблицы; строка v51 = 1; книга 51 |
| Схема существующих объектов | legacy-digest 225 объектов до и после **идентичен**: `17bd3663d16de95a301276cfe6c5b6b581d99d9a49de12294c880ce78ea43c73`; новых объектов ровно 6 |
| Данные | counts всех 101 таблиц unchanged (кроме `schema_migrations` +1); пробные сообщения/эпизод/coverage целы |
| Повтор `initialize()` | 51 / 103 / v51-строка 1 / книга 51 — no-op |
| Backup guard | реальный `pre_migration_20261201_101126.db` 1 265 664 B, `user_version=50`, `integrity_check=ok`, таблиц v51 нет, сообщения целы |
| Rollback SQL | `DROP TABLE mca_topic_links; DROP TABLE mca_topics; PRAGMA user_version = 50;` → 50 / 101 таблица, schema-digest равен pre-upgrade, данные целы |
| Re-upgrade после rollback | 51 / 103 / v51-строка 1 — работает |
| **Старый код (2.58.280) на БД v51** | `initialize()` = ok, **не падает и не понижает версию**: `user_version` остался 51, книга 51, `mca_topics` на месте, история цела |

Последняя строка закрывает главный вопрос брифа «отвергает ли старый код `user_version 51`»: отвержения нет —
runner применяет только шаги `version > current`, guard'а «схема новее кода» в продукте нет, старый код эти
таблицы не читает (grep по `mca_topics|mca_topic_links` вне LP-11-A/тестов/плана — 0). Поэтому code-only
откат безопасен, downgrade схемы не обязателен.

## 4. Тесты и проверки (п.4)

Все прогоны: Python 3.12.0 (`C:\Code\Python\adminbot\.venv`), `ADMINBOT_SKIP_DOTENV=1`, Windows, node v24.16.0.

| Проверка | Результат |
| --- | --- |
| `pytest tests/test_lp11a_memory_topics.py -q` | **9 passed** (17.2 s) |
| DB/migration: `test_database`, `test_graphrag_database`, `test_memory_communities_migration`, `test_memory_identity_migration`, `test_mca14_schema_additive_round1027`, `test_t5150_startup_migrations_round1046`, `test_hot_migration`, `test_history_migration_v7`, `test_asap8_v63_b09_migration`, `test_asap8_v6_wa3_migration` | **271 passed, 7 failed** |
| Те же 7 на базе `d774d752` (temp worktree) | **7 failed, 39 passed**, те же имена |
| `test_tool_chains_round1026.py` + `test_memory_lookup_round1026.py` (pin 668 vs факт 674) | кандидат **2 failed / 92 passed**; база **2 failed / 92 passed** (674); `services/param_catalog.py` в delta = 0 |
| s6/self-diag: `test_fc_trust_s6_run_link`, `test_fc_trust_s6_aggregates`, `test_fc_trust_s6_aggregate_api`, `test_self_diag_samples`, `test_self_diag_golden`, `test_self_diag_analytics_sources` | **80 passed** |
| Routing/model: `test_model_task_routing`, `test_model_routing_call_sites`, `test_model_routing_registry_coverage`, `test_model_connections`, `test_model_role_routing`, `test_factcheck_role_routing`, `test_model_routing_ui` | **72 passed** |
| `test_webapp_api` | **169 passed** |
| `test_model_routing_render` (реальный Chromium) | **1 passed** (22.6 s) |
| `test_webapp_f6_round1025` | **19 passed** |
| `test_routes_contract_barriers` + `test_epic33_router_isolation` | кандидат **2 failed / 58 passed**; база **2 failed / 58 passed** (идентично) |
| `python -m compileall` (все изменённые .py) | rc 0 |
| `node --check web/app.js` | rc 0 |
| `git diff --check d774d752..b08b84d96` и `git diff --check` worktree | rc 0 |
| `python -m tests.routes_contract --check` | `CHECK OK`, routes.py не менялся |

PRED-классификация: 7 падений = устаревший hard-pin `max(steps)==48` (4 теста `test_memory_communities_migration`)
и LLM-дрейф двойника `generate(role=)` (3 теста `test_memory_identity_migration`); 2 падения = stale pin
`len(REGISTRY)==668` при фактических 674. Все воспроизведены на точной базе, файлы релизом не менялись
(`param_catalog.py`, `summary_memory.py` — 0 в delta). Это честный test-debt, не регрессия v51.

Изменённый существующий тест один: `tests/test_fc_trust_s6_run_link.py` получил fixture `head_v50`
(пин реестра шагов ≤ 50), иначе после v51 тест перестал бы проверять границу v49→v50. Assertions не ослаблены,
удалённых тестов нет (в delta нет ни одного `D`).

## 5. Сохранность и границы (п.5)

- `prompts/`, `media/`, `migrations/`, `alembic/` — 0 файлов в delta.
- Model-routing/connections: 0 файлов; `web/app.js`, `web/static/`, `web/index.html`,
  `tests/fixtures/routes_contract.json`, `web/api/routes.py` — байт-идентичны базе.
- `config/settings.py` — только литерал версии; значений настроек/флагов не добавлено, `param_catalog` не менялся.
- Embedding-контур не затронут (`services/memory_topics.py` не содержит вызовов LLM/embedding и строк промптов; совпадения grep `llm|generate|prompt` — только docstring и служебный `generated_at`).
- Новых продуктовых лимитов инструкций LLM нет: `MAX_SERIES_POINTS=600`, `EPISODE_LINKS_MAX=200`,
  `limit ≤ 100` — это ограничения размера ответа/страницы, LLM-инструкции модуль вообще не формирует.
- API read-only: ровно два GET (`web/api/memory_topics.py:74,99`), записи в обработчиках нет; write-функции
  (`upsert_topic`/`link_episode`/`merge/split`) в API не подключены.
- RBAC: `_require_global_admin` (`web/api/memory_topics.py:84,108`) + chat scope через
  `roles.access_for`/`can_access_chat` (`:43-53`); чужой чат → 404 без раскрытия, без initData → 401, не-админ → 403
  (проверено тестом и отдельно — см. §6).
- Интеграция в реальном приложении: `web/app.py:311-312` + `web/api/__init__.py:24`; на живом
  `create_app(...)` маршруты смонтированы под `/api` (без initData 401, тогда как несуществующий
  `/api/memory/definitely-not-a-route` — 404). Production-app wiring подтверждён поведением, а не только текстом.

## 6. Independent exploratory checks (сверх тестов)

1. **Wiring/401-vs-404** в реальном `create_app` (см. §5) — маршрут существует и защищён до БД.
2. **Пустой каталог** (реальное post-deploy состояние): `state=ok`, `total_registered=0`, `topics=[]`,
   `coverage.status=unknown`; для запрошенного периода — `totals.* = null`, `status=unsupported`
   (ноль не выдаётся за измерение истории). Карточка несуществующей темы → `None` → 404.
3. **Схема/данные**: digest 225 legacy-объектов до/после идентичен; изменились только +2 таблицы/+4 индекса
   и +1 строка книги миграций.
4. **Обратная совместимость**: старый код на БД v51 — no-op (см. §3).
5. **Backup-guard**: реальный `VACUUM INTO`-copy на v50 с read-back `integrity_check=ok` (§3).

## 7. Deployment safety (п.6)

Состояние production по подтверждённым данным: `d774d752` (2.58.280), SQLite `user_version=50`,
`quick_check=ok`, 132 таблицы, `/dev/vda1` 99G / 53G занято / **41G свободно**, daily-бэкап 6.6 GiB ×1,
deploy-бэкапы 12.7 GiB ×2 (`keep=2`).

**Порядок (штатный deploy):**

1. Preflight: HEAD/tree = `d774d752`/`b0306a78`, `APP_VERSION=2.58.280`, unit active, `df` ≥ 20G свободно,
   `PRAGMA user_version=50`. **Дополнительно (F1):** `systemctl show admin_bot -p Type -p TimeoutStartSec -p Restart`.
2. `git fetch` → проверить SHA/tree кандидата → `git merge --ff-only` (ff возможен: база — предок).
3. `systemctl restart admin_bot` и **не перезапускать во время миграции**. В journal ждать цепочку:
   `migrations: start | current=50 | pending=[51]` → `migration backup-guard: start | target_version=50` →
   `memory_backup: pre-migration copy created + read-back ok` → `migration v51: mca_topics/mca_topic_links tables ready`
   → `migration v51 applied … | memory_topics_v51` → `migrations: complete | user_version=51`.
4. Ожидаемая длительность: сама DDL < 1 s; **основное время — штатный guard**: `VACUUM INTO` копии ~6.6 GiB
   + `integrity_check` копии. Калибровка: на production `quick_check` 6.6 GiB занял ~28 мин (2.58.280 delivery §8),
   локально `VACUUM INTO` 595 MB = 1.5 s, `integrity_check` ≈ `quick_check`; при prod-I/O ожидаемо
   **~30–120 минут** до готовности сервиса. Это не новый код, но это **первая миграция на БД такого размера**
   (последний известный guard — 1.8G, 10.11).
5. Место: guard требует `2.0 × (db + wal)` (`services/memory_backup.py:225,306`) ≈ 14–17 GiB ≤ 41 GiB — проходит;
   копия ~6.6 GiB пишется рядом с БД. `pre_migration_*` пул `keep=1` (`:227,325`) — старый
   `pre_migration_20261110_001702.db` (1.8G) будет удалён, свежая v50-копия его заменяет (F2). Deploy-пул `keep=2`
   не затрагивается.
6. Postdeploy: `user_version=51`; 2 таблицы + 4 индекса; ровно одна строка v51 (`memory_topics_v51`);
   `pre_migration_*.db` с `user_version=50`; `/healthz` 200 (`2.58.281`) локально и публично; unit active,
   `NRestarts=0`; journal без Traceback/`database is locked`; `APP_VERSION=2.58.281`;
   `GET /api/memory/topics?chat_id=<рабочий чат>` с реальным TMA initData → 200 и пустой каталог
   (`total_registered=0`, `coverage=unknown`), без initData → 401; `manage.py disk audit` + `disk cleanup --apply`.

**Rollback (три уровня, проверены офлайн):**

- Code-only (достаточен и рекомендуется первым): `git reset --hard d774d75223fdf6488fa8fae72d6f252c37cf9707
  && systemctl restart admin_bot` — старый код БД v51 открывает как no-op, версию не понижает, данные целы.
- Schema rollback (только если нужно вернуть голову 50): при остановленном сервисе
  `sqlite3 local_database.db "DROP TABLE IF EXISTS mca_topic_links; DROP TABLE IF EXISTS mca_topics;
  PRAGMA user_version = 50;"` затем старт; строка `schema_migrations` v51 остаётся и не мешает (проверено).
- Полное восстановление: остановить сервис, вернуть `pre_migration_<stamp>.db` на место `local_database.db`,
  удалить `-wal`/`-shm` этой копии, старт. Данные истории не удалять.

**F1 (обязательное преддеплой-условие).** Риск длительного guard'а опасен только при `Type=notify` с малым
`TimeoutStartSec`: systemd может убить старт, а повторные попытки будут писать новые копии. Перед выкатом
проверить `Type`/`TimeoutStartSec`; при `notify`/коротком таймауте — временно поднять `TimeoutStartSec`
(≥ 7200) или прогнать миграцию при остановленном сервисе (foreground `python -c` с `DatabaseService(...).initialize()`)
и затем стартовать штатно. При `Type=simple` (ожидаемо) достаточно не перезапускать сервис до `user_version=51`.

**Явные непроверенные пункты (не выдаются за PASS):** production-БД и production-сервис не открывались
(нет SSH в этой роли): фактическая схема 132 таблиц, длительность guard'а и unit-таймауты проверяются DevOps
на шагах 1/3/6. Продуктовая дельта не меняет 31 «лишнюю» legacy-таблицу production; DDL аддитивен
(`CREATE ... IF NOT EXISTS`), единственный теоретический риск — совпадение имён, чего в коде-владельце нет.

## 8. Findings

| ID | Severity | Expected | Actual | Impact |
| --- | --- | --- | --- | --- |
| R281-F1 | deploy-condition (не дефект кода) | Предсказуемый старт | Первая миграция на 6.6 GiB: guard `VACUUM INTO` + `integrity_check` может занять ~30–120 мин; при `Type=notify`/коротком `TimeoutStartSec` — риск kill/restart-петли (`services/memory_backup.py:306-319`) | Требуется preflight unit-проверка и запрет перезапуска до `user_version=51`; иначе возможна длительная недоступность и лишние копии |
| R281-F2 | informational | Свежая pre-migration копия | `keep=1` удалит `pre_migration_20261110_001702.db` (1.8G, v47) (`:227,325`) | Это штатный lifecycle P0-PROD-DISK-01; свежая копия v50 покрывает откат. Deploy-пул keep=2 не затронут |
| R281-F3 | semantics (non-blocking) | «0» только там, где измерено | Пустой каталог отдаёт `episodes/messages = 0` при `coverage=unknown` (точный производный счёт по пустому реестру), `participants` периода включает участников пересекающего эпизода (`services/memory_topics.py:1007-1008`) | Нули точные для реестра, но UI не должен показывать их как измерение истории; уточнение семантики участников — LP-11-C |
| R281-F4 | test-debt (non-blocking) | Зелёный migration-suite | 7 падений (pin 48 / LLM-дрейф) + 2 падения (pin 668 vs 674), идентичны базе | Не регрессия этого релиза; исправлять отдельной механической правкой пинов |

## 9. Non-claims

- Деплой, SSH, production-БД/сервис, healthz и effective-state production **не проверялись**.
- Долгосрочное качество агрегатов на реальной истории (LP-11-B/C) не оценивается: каталог после выката пуст.
- UI/визуальных изменений релиз не содержит, поэтому Playwright/Browser Use к нему не применимы;
  API проверен тестами и независимым wiring-чеком.
