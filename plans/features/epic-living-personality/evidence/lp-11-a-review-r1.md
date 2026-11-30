# LP-11-A — TOPIC-REGISTRY: независимое ревью r1

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION**

- Кандидат: `36adc70b6c36a09ddecac2e87c33418ab46c4f3c` (tree `4a6cbd8a`, parent `0824c9dd`, production 2.58.279, schema 50).
- Дельта: 7 файлов, **+2219/−3** (`git diff --numstat`): `services/database.py` 49/0, `services/memory_topics.py` 1369/0, `tests/test_fc_trust_s6_run_link.py` 18/3, `tests/test_lp11a_memory_topics.py` 651/0, `web/api/__init__.py` 1/0, `web/api/memory_topics.py` 125/0, `web/app.py` 6/0. Заявленные «+2222» учитывают 21 изменённую строку теста как добавления; фактических добавлений 2219.
- Ревью независимое, read-only: deploy/SSH/push не выполнялись; продуктовые, тестовые и общие plan-файлы не редактировались; временный base-worktree `lp11a-base-0824c9dd-review` удалён штатным `git worktree remove` (без `--force`), временные probe-файлы/каталоги удалены; worktree кандидата чист.
- Worktree кандидата: `...\worktrees\c742e4de9e92c489\lp-11-a-topic-registry-209ea7362110-f6f51e9a`.

## 1. Миграция v51

- **Один механизм.** Шаг добавлен только в существующий реестр `DatabaseService.migration_steps` (`services/database.py:3256-3262`); DDL — в модуле-владельце `services/memory_topics.py:88-134`, шаг лишь применяет его (`services/database.py:3955-3981`) — прецедент v49 `self_diag_samples`. Второго DDL-пути/`ALTER` нет (grep `MCA_TOPICS_DDL_SQLITE|_migrate_memory_topics_v51` — только эти места).
- **Схема.** `mca_topics`: `topic_id` PK AUTOINCREMENT, `chat_id`, `topic_key`, `name`, `description`, `first_ts`, `last_ts`, `state CHECK(active|merged)`, `merged_into`, `revision`, `created_at`, `updated_at`, `UNIQUE(chat_id, topic_key)`. `mca_topic_links`: `link_id` PK, `topic_id`, `chat_id`, `link_key`, `episode_id`, `story_id`, `source_ref_from/to`, `weight`, timestamps, `UNIQUE(topic_id, link_key)`, `CHECK(episode_id IS NOT NULL OR story_id IS NOT NULL)`. 4 индекса: chat/state/last_ts, chat/topic, episode, story. Соответствует §3 LP-11-A.
- **Fresh 0→51** и **50→51** проверены: `test_migration_v51_additive_and_idempotent`, `test_v50_db_upgrades_to_v51_without_touching_existing_data` — passed; `PRAGMA user_version` 51, обе таблицы и 4 индекса на месте.
- **Идемпотентность.** Повтор шага и повторный `_run_migrations()` — no-op (`CREATE ... IF NOT EXISTS`), `schema_migrations` содержит ровно одну строку v51; повторное открытие БД — 0 миграций.
- **Backup-guard.** Общий runner вызывает `migration_backup(target_version=current)` до любых pending-шагов (`services/database.py:3301-3307`); независимая проба на непустой БД v50 зафиксировала `guard_calls=[50]` перед v51, затем `user_version=51`, `book51=1`, строка `smart_messages` сохранена; повторное открытие — `guard_calls=[]` (нечего применять).
- **Данные не затронуты.** Тест 50→51 проверяет сохранность `smart_messages`/`mca_episodes`; DDL не содержит UPDATE/DELETE/backfill; `nodes`/`edges`/`smart_messages`/`mca_episodes` не меняются, переиндексации/эмбеддингов нет.
- **Откат задокументирован** (`services/database.py:1896-1901,3964-3966`): `DROP TABLE mca_topic_links; DROP TABLE mca_topics; PRAGMA user_version = 50;`. Старый код таблицы не читает — в base `0824c9dd` grep `mca_topics|mca_topic_links` по `*.py/*.js/*.md` дал **0** совпадений, т.е. cold revert кода безопасен; данные истории не затрагиваются.
- **`tests/test_fc_trust_s6_run_link.py`** — легитимный head-fixture, не ослабление: `head_v50` (`:43-54`) ограничивает реестр шагами `<=50`, тест по-прежнему проверяет именно границу v49→v50 (колонки, индекс, сохранность строк, повтор, rollback); без фикса после v51 он проверял бы уже 51. Новый тест 50→51 отдельно покрывает этот переход.

## 2. Агрегация `services/memory_topics.py`

- Только детерминированные SQL-чтения `smart_messages`/`mca_episodes`/`mca_story_episode_links`/`mca_archive_coverage` + фиксированная математика (`statistics`) — без LLM, сети, эмбеддингов и записи в историю.
- **Счётчики distinct:** сообщения — множество `message_keys`, эпизоды — множество `episode_id`, участники — множество `participants_json`; активные дни/недели (ISO)/месяцы — множества; first/last — min/max подтверждённых timestamp; месячная серия — `{period,episodes,messages}`.
- **Burst:** фиксированное правило `zscore_month_messages_v1`, порог `z>=2.0`, минимум 3 активных месяца, `pstdev` (`services/memory_topics.py:62-66,877-899`); при недостатке месяцев — `measured=false`, не выдуманный всплеск.
- **Gap/return:** соседние активные месяцы с расстоянием `>=3` (т.е. ≥2 полных пропущенных месяца) → `{from_period,to_period,missing_months,gap_days}` и маркер возврата (`:902-926`); фиксированные константы задокументированы.
- **Покрытие:** из `mca_archive_coverage`; отсутствующая строка месяца → `gap`/`partial` с явным списком, `verified<total` → `partial`; `unknown` только когда нет ни сообщений, ни строк покрытия. Запрошенный период без корпуса → `counts=None`, `MetricResult.status=unsupported`, `value=None` — не 0. Проверено тестами и независимой пробой (`period=2019-01` → unknown/None).
- **Без двойного счёта:** эпизод, общий для тем, входит в счёт каждой темы, но `totals` страницы — объединение множеств: в фикстуре 4+2 эпизода по темам дают 5 в итогах, 7+4 сообщения → 9. Независимая проба: story-ссылка + прямая ссылка на тот же эпизод дают 2 сообщения однократно, merge в тему с уже существующей ссылкой не создаёт дублей.
- **Merge/split:** исходная строка не удаляется (`state=merged`, `merged_into`, стабильные `topic_id/topic_key`), ссылки переносятся идемпотентно (`UNIQUE(topic_id,link_key)`), повтор merge/split не плодит строк и не растит revision; split без оставшихся ссылок — no-op. Проверено тестом и пробой.
- **MetricResult:** единицы `topics|episodes|messages`, `metric_id=tp:<sha1-12>`, scope с chat/topic/period, coverage/time_bounds/watermark; `chat_statistics.claim_for_result` даёт `NumericClaim` (тест: episodes=4 → claim.value=4, unit=episodes); `flatten_metric_results` отдаёт все метрики ответа.
- Трассируемость: `_episode_anchor_ts` использует min известного timestamp сообщений, иначе `event_start_ts`; `time_source` честно `messages|mixed|episode_events|unknown`.

## 3. API `web/api/memory_topics.py`

- Ровно два read-only GET: `/api/memory/topics` и `/api/memory/topics/{topic_id}`; регистрация только `web/app.py:307-312` и re-export в `web/api/__init__.py:24`; `routes.py` не менялся, UI/`web/app.js` не менялись.
- RBAC: `_require_global_admin` (канон `memory_agi`) + chat scope через существующие `roles.access_for`/`access.can_access_chat`; без initData — 401, не-админ — 403; тема чужого чата — 404 (резолв scoped по `chat_id`, существование не раскрывается); невалидный месяц `2024-13` — 422; regex периода `^\d{4}(-\d{2})?$`.
- Обработчики не пишут в БД, не запускают миграции/фоновые задачи; `period=2019-01` в JSON даёт `null`/`unsupported`, не 0.
- R17: наружу только ID/ключи/числа/периоды/покрытие; сырой текст сообщений не читается для ответа и не логируется (лог ошибки — только `chat_id`/`topic_id`). Тест проверяет отсутствие текста в response и caplog.
- Конфликтов маршрутов нет: в `memory_router` нет `/memory/{...}` catch-all; пути статические.

## 4. Тесты и проверки

- `pytest tests/test_lp11a_memory_topics.py -q` → **9 passed**.
- `pytest tests/test_lp11a_memory_topics.py tests/test_fc_trust_s6_run_link.py tests/test_self_diag_samples.py tests/test_t5150_startup_migrations_round1046.py tests/test_database.py -q` → **127 passed**.
- Migration-suite (9 файлов `*migration*`), база `0824c9dd` vs кандидат: **одинаково 7 failed / 163 passed**. Это предсуществующие падения, не вызванные v51:
  - `test_memory_communities_migration.py` 4 теста — устаревший hard-pin `max(steps)==48`, фактически 50 на базе и 51 на кандидате;
  - `test_memory_identity_migration.py` 3 теста — `TypeError: ...generate() got an unexpected keyword argument 'role'` (LLM-дрейф тестовых двойников), воспроизведено на базе.
- Дополнительно проверенная выборка (5 файлов) база vs кандидат: **одинаково 13 failed / 89 passed**; в неё входят те же пины 48, LLM-дрейф атрибуции `world_knowledge→third_party` (`test_memory_quality_contract_07`), `map_fingerprint` (`test_qrng_p1_isolation`) и др. — все идентичны на базе.
- `tests/test_routes_contract_barriers.py` (4 failed, live 81 vs manifest 78) и `tests/test_epic33_router_isolation.py` (2 failed) — идентичны на базе; `routes.py` в дельте отсутствует, счётчик live routes на базе и кандидате одинаков (81).
- `python -m compileall` по изменённым 7 файлам → **0**; `git diff --check 0824c9ddd..36adc70b6` → **0**; изменены ровно 7 заявленных файлов, посторонних правок/удалений нет.
- Новые/изменённые тесты проверяют наблюдаемый контракт, а не реализацию: точные числа/серии/first-last, burst/gap на фиксированных данных, unknown≠0, coverage partial, отсутствие дублей при merge/split, RBAC/chat scope, 422/404, R17. Удалённых/ослабленных тестов нет; единственное изменение существующего теста — head-fixture выше.

## 5. Деплой с аддитивной миграцией

- На production (2.58.279, schema **50**) шаг v51 добавит только две пустые таблицы и 4 индекса; backfill/переиндексации нет, поэтому сама DDL-часть короткая. Существующий guard перед pending-шагами делает `VACUUM INTO`-бэкап и read-back; при провале миграция не применяется. На больших БД бэкап может занять минуты — стартовый таймаут/health должен учитывать это (штатное поведение миграций, не новое).
- После применения: `user_version=51`, одна строка `schema_migrations` (name `memory_topics_v51`), обе таблицы/4 индекса; API отдаёт пустой каталог/честный unknown. Старый код (2.58.279) новые таблицы не читает (grep 0), поэтому откат кода безопасен; полный откат БД — документированный DROP + `PRAGMA user_version=50`.
- В этом ревью deploy/SSH/health не выполнялись; deployed-verification не заявляется.

## Findings

| ID | Severity | Expected | Actual | Impact |
|---|---|---|---|---|
| R1-LP11A-F1 | test-debt (non-blocking) | Зелёный migration-suite на голове 51 | 7 предсуществующих падений: hard-pin `==48` (факт 50 на базе / 51 на кандидате) и LLM-дрейф `generate(role=)`; набор идентичен базе | Не регрессия v51; при релизном гейте обновить устаревшие пины/двойники отдельной механической правкой, не приписывать слайсу |
| R1-LP11A-F2 | semantics (non-blocking) | «Участники периода» = писавшие в периоде | `participants` включает всех участников эпизода, пересекающего период, даже если их сообщения вне окна (`services/memory_topics.py:1007-1008`) | Только эпизоды на границе месяца; двойного счёта нет; уточнить в LP-11-C, если нужна строгая семантика |
| R1-LP11A-F3 | future-slice (non-blocking) | Merge уже слитой темы в другой target даёт явный статус | `merge_topics` молча возвращает target, не перепривязывая (`services/memory_topics.py:485-487`) | В этом слайсе merge не вызывается из API; LP-11-B должен определить поведение явно |
| R1-LP11A-F4 | operational (non-blocking) | Каталог на больших историях предсказуем по времени | Агрегаты считаются на чтении, серия ограничена 600 точками, ссылки 200 (`:72-75,1110-1124`), страница ≤100/50 | Глобальный admin, отдельный read-only API; при больших историях первый ответ может быть медленным — наблюдать после появления данных |

## Воспроизведение (фактические команды)

```
# worktree кандидата, venv C:\Code\Python\adminbot\.venv
python -m pytest tests/test_lp11a_memory_topics.py -q                      # 9 passed
python -m pytest tests/test_lp11a_memory_topics.py tests/test_fc_trust_s6_run_link.py tests/test_self_diag_samples.py tests/test_t5150_startup_migrations_round1046.py tests/test_database.py -q  # 127 passed
python -m compileall -q services/memory_topics.py web/api/memory_topics.py services/database.py web/app.py web/api/__init__.py tests/test_lp11a_memory_topics.py tests/test_fc_trust_s6_run_link.py  # 0
git diff --check 0824c9ddd..36adc70b6                                      # 0
git diff --numstat 0824c9ddd..36adc70b6                                   # 7 files +2219/−3
# base 0824c9dd, temp worktree: migration-suite 7 failed/163 passed — те же 7, что и в кандидате
# независимые пробы (временные, удалены): backup guard [50] → v51/book51=1; story+direct link dedupe; merge без дублей; unknown period=None; topic_key с кавычками не ломает SQL
```