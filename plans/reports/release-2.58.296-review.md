# Release 2.58.296 — независимое ревью кандидата на деплой

**Кандидат (продукт):** `64ff7fc5a6ed8f774c30b0149b4cd59fdcb4a1a2`, tree `4a4cb3007e1a963c75d77806041ebba35f192bab`, parent/base `47d399e2257c8e152bd80a901960d116de2223a0` (production 2.58.295, schema v53).
**Ветка:** `release-2-58-296` (HEAD на момент ревью — `8bad1e27ba5e42c21f1c88d639fc4b53ee5a8693`, docs-only assembly), upstream не настроен, дерево чистое.
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-296-8de487e530f5-f40c4993`; база для сравнения — `release-2-58-296-base-8bf5f40da5c1-66394e40` (detached `47d399e2`, чистая).
**Reviewed source:** `5f432ca94442fd82e790c84f225306530f18e5a6` (7 коммитов `52c416933..5f432ca94`), ревью `plans/reports/directive-01-review-r1.md` @ `9e9bc05a1` (r7 approval).
**Роль:** независимый Reviewer, read-only по продукту. Единственная запись — этот файл.

## Вердикт

**APPROVED_FOR_DEPLOY**

Блокирующих дефектов продукта, регрессий, ослабленных проверок или небезопасной миграции не найдено. Сборка воспроизводит reviewed-кандидат байт-в-байт там, где база файл не меняла, а оба конфликта разрешены без потери семантики 2.58.295. v54 аддитивна, воспроизведена на копиях БД, порядок v53 → v54 соблюдён, откат описан корректно.

## 1. Точный кандидат и происхождение файлов

15 файлов, `+4595/−18`, `git diff --check` — 0. Ни одного файла под `media/`, `prompts/`, `plans/reports/`, `evidence/`; `plans/docs/param-registry-round1025.meta.md` — только зеркало `APP_VERSION`, входящее в объявленный version-bump.

Байт-идентичность reviewed-источнику (`git rev-parse <rev>:<file>`, пары равны):

| Файл | blob |
| --- | --- |
| `services/managed_directives.py` | `0080daf7098c` |
| `tests/test_managed_directives.py` | `08efa4872ab3` |
| `handlers/direct_chat.py` | `dedb70be8326` |
| `services/action_grants.py` | `a9b57cdeb991` |
| `tests/test_action_grants.py` | `7a02a47d38d1` |
| `tests/test_mca01_tx_task_supervisor_round1027.py` | `55eb2c6a2fc7` |

Для остальных пяти продукт-файлов проверен **мультимножественный** состав добавленных/удалённых строк (`git diff -U0` против base, reviewed delta от merge-base `bfea4f16` и delta базы):

- `bot.py` 30/0: все 30 добавленных строк входят в reviewed delta, 0 необъяснённых; 5 reviewed-строк (`from services import action_grants`, `action_grants.set_control_db(db)` + комментарии F8) уже присутствуют в базе строками 44 и 418 — не потеряны.
- `services/database.py` 50/0: 0 необъяснённых добавлений, 0 необъяснённых удалений; 51 «отсутствующая» reviewed-строка — это v52-контент, уже находящийся в базе.
- `services/capability_registry.py` 15/2: единственное расхождение — разрешение конфликта (ниже).
- `config/settings.py` 1/1: только `APP_VERSION`.

### Разрешённые конфликты

1. **`capability_registry.AUTH_CLASSES`.** База уже содержала литерал `"paid_directive"` (shop-эпоха), кандидат вводил константу `AUTH_PAID_DIRECTIVE = "paid_directive"`. Итог: `"moderation", AUTH_PAID_DIRECTIVE, "identity_change", "external_send"`, то есть **эффективное множество frozenset идентично базовому** (8 классов), литерал заменён константой. Ни один shop-класс не потерян; `CAPABILITY_METADATA["managed_directive"]` и `__all__` сохранены. Проверено чтением обеих версий блока, а не только диффа.
2. **`database.py`.** База (v53 shop + `_guard_shop_requires_grants`) сохранена, v54-шаг дописан после неё; оба метода миграции на месте, каждый со своим `commit` + `PRAGMA user_version`. Semantic-регрессии v53 нет: тесты `test_shop_durable.py` и guard-сценарии зелёные на обеих деревьях.

## 2. Миграция v54 — независимое воспроизведение

Реализовано: `_SCHEMA_VERSION_MANAGED_DIRECTIVES = 54`, шаг `managed_directives_v54` зарегистрирован после `shop_durable_v53`; DDL — в модуле-владельце: 4 `CREATE TABLE IF NOT EXISTS` + 7 `CREATE INDEX IF NOT EXISTS`, ни `ALTER`, ни `UPDATE`/`DELETE`/backfill.

Собственный прогон (временные БД вне репозитория, удалены):

| Сценарий | Фактический результат |
| --- | --- |
| Свежая БД | `user_version = 54`, 118 таблиц, 4 директивные таблицы, книга `[51,52,53,54]`, `max = 54` |
| Реальная v53-БД, построенная кодом 2.58.295, с данными (маркерная строка в `self_diag_samples`) | применяется v54 ровно один раз, `user_version = 54`, 114 → 118 таблиц |
| Сохранность данных | счётчики всех 113 пользовательских таблиц без изменений; изменилась только `schema_migrations` (53 → 54, ожидаемо); маркерная строка читается |
| v54-таблицы после миграции | `action_directives` 0, `action_directive_steps` 0, `action_directive_events` 0, `action_directive_audit` 0 |
| Второй `initialize()` на той же БД | `user_version` остаётся 54, строка книги v54 = 1, ни одна таблица не изменилась (полный no-op) |
| Уникальность/порядок шагов | 54 шага, `duplicate_versions = 0`; индексы в списке: v52 = 52, v53 = 53, v54 = 54, то есть **v54 не может примениться раньше v53** |
| Книга миграций | `52 action_grants_v52` = 1, `53 shop_durable_v53` = 1, `54 managed_directives_v54` = 1 |

Семантика раннера не ослаблена: `_run_migrations` в базе не менялся (0 удалённых/изменённых строк в этом регионе), `_guard_shop_requires_grants(current)` продолжает вызываться до применения шагов.

## 3. Контракт движка (F1–F8) — проверка на фактическом кандидате

Читался код кандидата, не только тесты:

- **F1** (нет повтора эффекта после рестарта/истечения lease): `run_claim` при `consume.already_consumed` **не вызывает executor**, а разрешает шаг в `STEP_UNKNOWN` / `REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN` и далее действует по `stop_on_failure` (`services/managed_directives.py:2361-2381`).
- **F2** (атомарный CAS события): при неудачном CAS-инкременте счётчика поднимается `_EventCasConflict` **внутри** транзакции, `_write` делает rollback (`:1974-1979`, `:2010-2033`); строка события не остаётся без счётчика/due.
- **F3** (stop на attempt-marker): после awaited `_mark_step_attempt` идёт повторная проверка `_check_scope_stopped` + `managed_action_gate` + `check_generation` непосредственно перед эффектом (`:2411-2443`).
- **F4/F5** (chat-local stop vs global occurrence): `_drop_global_event_occurrence` / `_drop_event_occurrence` гасят **всю** occurrence (шаги от `step_index` до последнего → `skipped`, `run_count+1`, `generation+1`) в одной транзакции с CAS; директива остаётся `active` (`:1532-1591`, `:2322-2338`, `:2445-2452`).
- **F6** (счётчик запусков): `_runs_completed` инкрементируется один раз на последнем шаге; `_next_due_after_run(completed_runs=...)` сравнивает `>= max_runs` без двойного `+1`; dropped occurrence бюджет не расходует (`:1762-1769`, `:768-793`).
- **F7** (update не стирает бюджет): `new_limits = _raw_limits(row)` + `_limits_with_runs(...)`, при достигнутом новом `max_runs` директива закрывается в той же транзакции (`:1077-1117`).
- **F8** (внутренний ключ не в публичном `limits`): `ManagedDirective.limits` — property через `_public_limits`; `as_dict()` чист; raw `limits_json` хранит `_runs_completed` durable (`:412-420`, `:446`, `:728-765`).

**Мутационная проверка «неверная реализация должна упасть»** (временный pytest-плагин вне репозитория, продукт и тесты не редактировались):

- подмена `_grants.consume_for_action` на «никогда не consumed» → `test_crash_after_consume_does_not_replay_side_effect` **FAILED** ровно на `assert recorder.calls == []`; без подмены тест зелёный → проверка не является тавтологией;
- обнуление `_runs_completed` → падают `test_max_runs_without_drop_executes_exactly_max_runs` и `test_public_limits_never_expose_the_internal_run_counter`.

**Новых искусственных лимитов нет.** В модуле отсутствуют токенные/символьные квоты инструкций; `max_runs`/`max_steps` — собственные объявленные лимиты директивы (контракт §6.2), а не обрезка системных промптов. Интеграция `handlers/direct_chat.py` (`:685-700`) вызывает `_notify_directive_event` только после фильтров «своё сообщение», «сообщение стороннего бота» и «команда», fail-open; `event_key` = `msg:<chat>:<message_id>:<kind>` даёт durable dedup правок; текст сообщения **не персистится** (`INSERT` содержит только `event_key/chat_id/user_id/message_id`). `bot.py` подключает движок к уже созданному `_tool_router` (строка 700 → блок 744-768), поэтому try/except не превращает wiring в тихий no-op.

## 4. Версия и реестр

`2.58.296` — ровно 5 файлов / 9 вхождений: `config/settings.py` 1, `plans/docs/param-registry-round1025.meta.md` 1, `tests/test_q07_field_stats.py` 3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3, `tools/ui_mod_acl_m4b3_status_e2e.py` 1. Строк `2.58.295` в дереве не осталось. Обратная подстановка `2.58.296 → 2.58.295` восстанавливает каждый из 5 blob байт-в-байт (сравнение с `47d399e2:<file>`).

`python tools/gen_param_registry_round1025.py --check` → `CHECK OK: реестр 695 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны`, exit 0. Новых ключей не изобретено: движок не читает settings/param.

## 5. Тесты

| Набор | Кандидат | База `47d399e2` | Вывод |
| --- | --- | --- | --- |
| `tests/test_managed_directives.py` | 39 passed | файла нет | новый набор зелёный |
| action-grants/control/action-runtime/tool_router (9 файлов) | 264 passed | 1 failed / 263 passed | базовый red исправлен кандидатом |
| `test_direct_chat*.py` (6 файлов) | 306 passed | 306 passed | паритет |
| `test_shop_durable` + `test_q07_field_stats` + `test_round1025_f8_registry` | 89 passed | 89 passed | паритет |
| `test_shop_durable` + `test_mca01_tx_task_supervisor` + 3 scheduler + `q07` | 121 passed, 1 failed | 121 passed, 1 failed (то же имя) | паритет, pre-existing |
| `test_webapp_api` + `test_webapp_parity_smoke` + `routes_contract` | 183 passed | — | маршруты целы |

`python -m compileall` по 7 изменённым python-файлам — exit 0. Импорт-проверка маршрутов: `handlers.direct_chat`, `services.managed_directives` (`start_scheduler/stop_scheduler/notify_event/build_tool_executor/create_directive`), `web.app` — OK.

**Единственный «ново-зелёный» тест — реальный фикс, не ослабление.** `test_migration_adds_grants_schema_at_next_free_version` **красный на базе 2.58.295** (assert `max(step.version) == 52` при наличии шага 53). Кандидат заменил только `==` → `>=` (переспецифицированное «grants — голова»), сохранив `PRAGMA user_version >= 52`, наличие всех 5 grants-таблиц и строку `schema_migrations` с версией 52 и точным именем шага. Две правки `test_shop_durable` (`== 53` → `max(step.version)`) — тот же общепринятый в репозитории head-конвеншен; проверки shop-таблиц сохранены, добавлена проверка «шаг 53 записан ровно один раз». Тесты не удалялись.

## 6. Откат

Проверено эмпирически: БД с `user_version = 54` и 4 директивными таблицами **успешно стартует кодом 2.58.295** (`initialize()` OK, `user_version` остаётся 54, `pending = []`, таблицы не тронуты, `_guard_shop_requires_grants(54)` проходит). То есть schema-ahead состояние не блокирует запуск, но и не «откатывает» схему: директивные данные становятся невидимыми, а «чистое» возвращение к v53 требует DROP четырёх таблиц (потеря данных) или восстановления преддеплойного бэкапа.

Заявленная в сборке позиция точна: до применения v54 — обычный code-only revert на `47d399e2`; после — forward-fix, либо восстановление бэкапа БД вместе с откатом кода. Ручное редактирование `PRAGMA user_version` недопустимо. **Специфического schema-ahead-хазарда нет**: единственный реальный порядковый риск (v54 раньше v53) конструктивно исключён — шаг 54 зарегистрирован после 53, а прод-база на 2.58.295 уже v53.

## 7. Наблюдения (non-blocking)

- **N1.** `test_mca01_tx_task_supervisor_round1027.py::test_write_points_go_through_single_writer` красный **идентично** на базе и кандидате (устаревший baseline `found == allow`: `database.py` 245 vs pinned, `action_grants.py` 11→12, плюс `managed_directives.py: 3`). Санкции кандидата (`init_schema`, `_write`) корректны, и все 3 `commit` нового модуля находятся внутри `_write` (2) и `init_schema` (1) — собственный изолированный прогон логики census даёт **0** неохранённых write-точек из `managed_directives.py`. Однако из-за падения первой проверки `found == allow` содержательная проверка `unguarded == []` не исполняется — на обеих деревьях, то есть это pre-existing долг, а не регрессия релиза; подлежит отдельному backlog-пункту.
- **N2.** `source_text` молча обрезается до 4000 символов, результат tool-шага хранится как `[:500]`. Это границы полей данных самой фичи (а не квоты системных промптов — Personality Core/Expression/Style Policy и авторские примеры не затронуты). Для будущего admin API полезно явно сообщать об усечении.
- **N3.** `dataclasses.asdict(directive)` видит приватный `_limits` с `_runs_completed` (r7-N1). Публичные пути (`get_directive`/`create_directive`/`update_directive`/`as_dict`/`.limits`) чисты; для будущего API использовать `as_dict`, а не generic-сериализацию.
- **N4.** Мой отдельный standalone-проба рантайма (вне pytest) не завершилась — зависла на выдаче grant и была снята; на её результат я не опирался. Вместо неё контракт движка подтверждён кодом кандидата, реальными тестами на `DatabaseService` с переоткрытием БД и мутационной проверкой. Это ограничение метода, а не дефект продукта.

## 8. Что не входит в это ревью

Деплой, production identity/effective-state, health, `disk audit`/`cleanup`, Telegram E2E в «Тестовой» и admin API/UI/L1-компиляция директив — вне этого релиза (последнее явно отнесено reviewed-ревью к (b) «позже»). UI не менялся, поэтому Playwright/Browser Use не применялись.
