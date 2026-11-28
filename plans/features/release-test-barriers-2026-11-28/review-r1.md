# Independent review r1 — release/test barriers corrective + admission fix

- Reviewer: independent (Reviewer role), 2026-11-28
- (A) Barriers candidate: branch `fix/release-test-barriers-2026-11-28`, tip `e535ae4d9f4d76b09100b47d40895cfb4686da90`, code commit `7e8eb8a05`, base `release/2.58.272` tip `fa4ba62920a04ab5a4c994ad05c7dfb33d101f0e` (deploy `a2195fe3f`)
- (B) Admission candidate: branch `fix/fct-insufficient-evidence-title-2026-11-28`, tip `eab570fe0a5b6d361dc477a270d4249689b8776e`, parent/base `c3c0e1cb3` (ancestor of `fa4ba6292`, verified `git merge-base --is-ancestor` = true)
- Evidence inspected: `plans/features/release-test-barriers-2026-11-28/implementation.md` (sha256 `deaedf98…`) + `raw/` (14 files), `plans/features/fc-trust-01/evidence/fct-s8-insufficient-evidence-2026-11-28/diagnosis.md`
- Worktrees: barriers `WorkspaceData/worktrees/…/release-test-barriers-2026-11--19f1987d0616-5da2a6da`, admission `…/fix-fct-insufficient-evidence--ac9c27a94013-ee9439d4`, base `…/release-2-58-272-d6f1af7a4750-a1d1466d`. All three left clean (`git status --short` empty).

## 0. VERDICTS

| Item | Verdict |
|---|---|
| (A) release/test barriers corrective (`7e8eb8a05` / `e535ae4d9`) | **NEEDS_FIXES** — 2 IN_SCOPE findings (F-BAR-01, F-BAR-02), both cheap; everything else verified without weakening |
| (B) admission fix (`eab570fe0`) | **APPROVED_FOR_RELEASE_PREPARATION** — no assert weakening, product untouched, branch mergeable into the next release |

Blocking findings are limited to the declared property of the new routes contract ("снятие RBAC/проверки прав → контракт обязан упасть"). Everything else in the candidate reproduced as claimed.

## 1. Объём и метод

Read: `tests/routes_contract.py`, `tests/fixtures/routes_contract.json`, `tests/version_contract.py`, `tests/test_round1025_f8_registry.py`, `tests/test_tool_coordinator_round1026.py`, `tests/test_unified_image_request_round1026.py`, `tests/test_mca17c_invariants_round1047.py`, `tests/test_webapp_f9_round1025.py`, `tests/test_mca23_planned_vs_actual.py`, `tests/test_asap7_cover_preview.py`, `tests/test_fc_trust_s6_aggregate_api.py`, `tests/test_hotfix_round1025_cachebust.py`, `tests/test_webapp_round108_ui.py`, `plans/project.md`, `web/api/routes.py`, `services/param_catalog.py`, `tools/gen_param_registry_round1025.py`, `tools/acl_legacy_inventory.py`, `plans/docs/param-registry-round1025.meta.md`.

Ran (venv `C:\Code\Python\adminbot\.venv`, `PYTHONPATH` = each worktree):

| Run | Result |
|---|---|
| candidate `pytest --collect-only -q` | 23 684 tests collected, no import/collection errors |
| candidate: 31 changed test files (no deselect) | **974 passed, 3 failed** (only `test_webapp_round108_ui`: `test_old_labels_gone`, `test_three_windows`, `test_no_accordion`) |
| base `fa4ba6292`: the 6 claimed node ids | **6 failed** (reproduced) |
| base: `tests/test_webapp_round108_ui.py` | 4 failed (3 above + `test_app_version_matches_readme`, fixed in candidate) |
| base: `tests/test_status_section_ui_merge_round1019.py` | 1 failed (7 passed) — pre-existing, see F-BAR-06 |
| candidate: `gen_param_registry_round1025.py --check` | `CHECK OK: реестр 668 == REGISTRY`, EXIT 0 |
| candidate: `collect_routes()` vs manifest | 78 == 78, lists equal; public (no initData) = `['/health']` only |

## 2. Pillar 1 — фактическая реализация и интеграционные вызовы

**Routes contract** (`tests/routes_contract.py`, manifest `tests/fixtures/routes_contract.json`):
- Манифест — статический объявленный файл: `git grep` показывает только одного читателя (`MANIFEST_PATH` в `routes_contract.py`), ни тесты, ни `tools/` не переписывают его в рантайме → тавтологии нет, ожидаемое не вычисляется из проверяемого файла.
- `collect_routes()` сравнивает *объявленный* манифест с фактическим: AST-декораторы `api_router` (`path`+method), `route.dependant` (`init_data` = наличие `get_tma_user`) и нормализованные guard-вызовы (`GUARD_CALLS`, для `requires_permission` — вместе с правом).
- Фактические route-level зависимости `routes.py`: только `get_tma_user` (53), `requires_permission` (12), `requires_global_admin` (12) — все три в `GUARD_CALLS`, то есть проверки уровня маршрута покрыты полностью.
- Инвариант «без initData — только объявленные публичные маршруты» — дополнительный слой, которого у старого sha-пина не было (он ловит, например, добавленный публичный маршрут).
- Contract-scope = ровно тот файл, что раньше пинился (`web/api/routes.py`); маршруты в других модулях (`stories.py`, `speech.py`, …) и раньше не покрывались, т.е. охват не сужен.

**Version contract** (`tests/version_contract.py`): runtime `config.settings.APP_VERSION` ↔ литерал `config/settings.py` ↔ `**APP_VERSION:**` в `plans/docs/param-registry-round1025.meta.md` ↔ наличие runtime-подстановки `__APP_VERSION__` в `web/index.html`. Сравнение runtime с литералом того же файла само по себе слабое, но дискриминирующим его делает сверка с release-метаданными (см. §3, негативный контроль).

**Param catalog**: `registry_keys` — статический снапшот (`tests/fixtures/round1025/catalog_baseline.json`, 668 ключей, файл этим кандидатом не менялся), плюс валидность `type`/`sensitivity` и согласованность `secret ⇒ SECRET_VALUE`. Идентичность типов/описаний защищена не baseline-ом, а генератором: `test_round1025_f8_registry.TestGeneratorIdempotency` запускает `gen.run_check()` и subprocess `--check` против коммитнутого `plans/docs/param-registry-round1025.tsv`, где есть колонка `data_type`; негативные контроли самого `--check` в тестах присутствуют.

**DDL contract** (`test_ddl_source_contract`): вместо sha256 `services/pg_db.py` — запрет `DROP TABLE`/`TRUNCATE`, `CREATE … IF NOT EXISTS`, наличие обязательных таблиц, `migration_steps()` строго возрастает без дублей. Смысл сохранён и даже усилен по безопасности (деструктивный DDL ловится явно, а не «файл изменился»).

**Остальные 6 «починили-падений»**: каждое заменено производным инвариантом, а не отключено — `row[0] == max(migration_steps())`, `TOOL_CANON` (exact list + уникальность + импорт вместо второй копии в `test_unified_image_request`), точное множество 34 secret-имён, AST-границы A3 (`_baseline_file`, `test_no_ddl_in_touched_sources`, `test_kill_switch_env_only_not_in_catalog`) сохранены. Исторические diff-guard'ы заменены на рабочую дельту `git status --porcelain` для `plans/current_task.md` и `db/` (обоснованно: `db/` не в git — `git ls-files db` = 0 файлов; исторический baseline-дифф не мог отличить правку владельцем своего плана от правки агентом).

**`plans/project.md`**: «перед каждым коммитом — соразмерные проверки изменённых компонентов (затронутые тесты + смежные контракты); полный прогон — при техническом основании … или обязательном релизном требовании. **Обязательные гейты релиза не ослабляются.**» Формулировки, разрешающей «не проверять изменение», нет; обязательные гейты отдельно не тронуты. Продуктовые файлы кандидатом не изменены вообще (`git diff --name-only fa4ba629..7e8eb8a0` вне `tests/` и `plans/` пуст).

## 3. Pillar 2/3 — независимые мутации и негативные контроли (мои, не заявленные)

Все мутации — в продуктовых файлах `routes.py`/`param_catalog.py`/`settings.py`, затем `git checkout --`; деревья после проверки чистые.

**Routes contract** (`test_round1025_f8_registry::TestFrozenInvariants::test_routes_contract_intact`):

| # | Мутация | Результат | Диагностика |
|---|---|---|---|
| M1 | `requires_permission("access")` → `requires_permission("admin")` у `GET /admins` (эскалация права) | **RED** | `изменены проверки прав /admins ('GET',): ['get_tma_user','requires_permission:access'] -> [... 'requires_permission:admin']` |
| M2 | добавить `Depends(get_tma_user)` публичному `GET /health` (смена auth-модели) | **RED** | `изменена auth-модель /health ('GET',): init_data False -> True` |
| M3 | `/persona/rules/{rule_id}/sources` → `{rule}` (переименование пути) | **RED** | `маршруты контракта отсутствуют в routes.py: [('/persona/rules/{rule_id}/sources', ('GET',))]` |
| M4 | убрать body-guard `ctx = await _ctx_global_admin(cache, user)` в `POST /vision/test` | **RED** | `изменены проверки прав /vision/test ('POST',): ['_ctx_global_admin','get_tma_user'] -> ['get_tma_user']` |
| M5 | **дубль маршрута**: тот же `@api_router.get("/admins")` с `Depends(get_tma_user)` (без RBAC), объявленный ПЕРЕД оригиналом | **GREEN (дыра)** | тест `1 passed`; рантайм-порядок `[(17,'/admins','get_admins_shadow'), (18,'/admins','get_admins')]` — FastAPI отдаёт запрос более слабому первому обработчику |
| M6 | **не-whitelisted guard**: `if not _prompt_hidden_admin(request, user):` → `if False:` в `GET /prompts/catalog` | **GREEN (дыра)** | тест `1 passed`, хотя скрытые промпт-блоки становятся доступны любому аутентифицированному пользователю |

**Param catalog / version:**

| Проверка | Результат |
|---|---|
| `IMAGE_FREQ_LIMIT_BURST` type `int` → `str` | RED: `TestGeneratorIdempotency::test_check_passes_on_committed` + `test_check_subprocess_exit_zero` (`CHECK FAILED: TSV расходится с каталогом`) |
| удаление целого ParamSpec из REGISTRY | RED: `test_counts_frozen`, `test_registry_keys_match_catalog_baseline`, `test_rows_complete_no_empty`, `test_delta_explicit`, `test_all_params_have_a_place`, `--check` (8 failed) |
| снять `secret=True` у `VISION_API_KEY` | RED: `test_secret_inventory_exact` — `Extra items in the right set: 'VISION_API_KEY'` |
| baseline bump `settings.py` + `meta.md` → `2.58.299`, тесты не менялись (`pytest <33 файла> -k version` и весь `tests -k version`) | **42 passed** (файловый набор) и **207 passed, 1 failed** — единственный failed `test_status_section_ui_merge_round1019::test_mode_version_line_removed`, который падает и **без** bump (см. F-BAR-06) |
| негативный контроль: bump только `settings.py` | **24 failed** на файловом наборе — контракт дискриминирует, не «всегда зелёный» |
| `gen --check` под bump обоих | EXIT 0 (метаданные согласованы) |

Итог по заявленным свойствам: удаление маршрута, смена метода, снятие RBAC-зависимости, удаление auth-параметра, добавление необъявленного маршрута, смена права, переименование пути, удаление whitelisted body-guard — **ловятся**. Два способа снять проверку прав — **не ловятся** (F-BAR-01, F-BAR-02).

## 4. FINDINGS

### F-BAR-01 — IN_SCOPE, severity: medium-low. Дубль маршрута (shadowing) обходит RBAC, контракт молчит

- Source/contract: `tests/routes_contract.py` docstring строка 4 («снятие RBAC/проверки прав … контракт обязан упасть»); `implementation.md` §1 («Падает при … снятии RBAC»).
- Candidate: `7e8eb8a05` (file unchanged since).
- Expected: добавление второго обработчика того же `path`+method с более слабой проверкой обязано валить контракт, как и старый file-wide sha256-пин.
- Actual: `collect_routes()` ключует `act_map`/`by_path` по `(path, methods)` и молча схлопывает дубликаты (`act_map[key] = row`, `by_path[(method, path)] = node`), поэтому тест видит «правильный» обработчик, а FastAPI диспатчит в первый зарегистрированный (мой M5: `get_admins_shadow` без `requires_permission` идёт под индексом 17, оригинал — 18).
- Reproduction: вставить перед `@api_router.get("/admins")` второй `@api_router.get("/admins")` c `Depends(get_tma_user)`; `pytest tests/test_round1025_f8_registry.py::TestFrozenInvariants::test_routes_contract_intact` → `1 passed`.
- Disposition: correct in this candidate (cheap): в `collect_routes()`/`assert_routes_contract_intact()` добавить отказ при неуникальном `(path, methods)` (и, желательно, при двух AST-декораторах на один ключ) + позитивный тест «дубль → assertion».

### F-BAR-02 — IN_SCOPE, severity: medium. Guard-whitelist неполон: inline-проверки прав вне `GUARD_CALLS` невидимы

- Source/contract: same docstring/claim; `routes_contract.py` `GUARD_CALLS`.
- Expected: удаление inline-проверки доступа у защищённого маршрута обязано валить контракт.
- Actual: фактически используемые в `web/api/routes.py` guard-подобные вызовы, которых нет в `GUARD_CALLS`: `_prompt_hidden_admin` (1 вызов, `GET /prompts/catalog`), `_random_selector_guard` (1), `_recheck_config_chat_rights` (1), `_recheck_meme_rights` (1), `_meme_template_guard` (3). Мой M6 (`if not _prompt_hidden_admin(...)` → `if False:`) проходит зелёным. Компенсирующего покрытия нет: ни один тест не ссылается на `_prompt_hidden_admin`, а `tools/acl_legacy_inventory.py` распознаёт только `requires_global_admin`/`_require_global_admin`/`is_global_admin`/`can_edit_param`/`can_view_key_value`/`is_dm_owner`/`requires_permission`.
- Reproduction: `if not _prompt_hidden_admin(request, user):` → `if False:` (строка 6939 `routes.py`), запустить `test_routes_contract_intact` → `1 passed`.
- Disposition: correct in this candidate: расширить `GUARD_CALLS` этими именами (лучше — производный набор по префиксам `_require*`/`_assert*`/`*_guard`/`*_admin`, чтобы следующая inline-проверка не выпала снова), переэмитить `tests/fixtures/routes_contract.json`, повторить мои M5/M6 + M1–M4.

### F-BAR-03 — IN_SCOPE (part of F-BAR-02 remediation), severity: low. Нет документированной команды переэмиссии манифеста

- `implementation.md` §9 утверждает «команда генерации описана в `tests/routes_contract.py`», но в модуле нет ни `__main__`, ни CLI, ни упоминания команды (только `collect_routes()`/`load_manifest()`). Пока манифест совпадает с фактом, это незаметно; после правки F-BAR-02 Builder обязан либо добавить `python -m tests.routes_contract --emit`, либо описать точную команду. Disposition: закрыть вместе с F-BAR-02.

### F-BAR-04 — BACKLOG_ONLY, severity: low. Дублирующий assert и неточная формулировка evidence

- `test_param_catalog_identity_contract` и `test_registry_keys_match_catalog_baseline` проверяют одно и то же (`set(pc.REGISTRY) == set(CATALOG_BASELINE["registry_keys"])`).
- `implementation.md` §1 говорит «baseline ключей/**типов**», но `catalog_baseline.json` типов не хранит: типы защищены только `gen --check` по TSV (что проверено и работает). Формулировку стоит привести к факту.
- Не блокирует: дедуп/уточнение текста.

### F-BAR-05 — BACKLOG_ONLY, severity: low. Version-литералы остались в `tests/js/`

- `tests/js/round1025_hotfix{7,8,9,10}_*.js` содержат `/APP_VERSION = "2\.58\.255"/` (уже устаревший литерал при текущем `2.58.272`), плюс `tests/js/mod_acl_ux_m5c_corrective_test.js`. JS-набор не входит в pytest-гейт (нет runner/package.json, ни один pytest-тест его не исполняет), поэтому это не релизный барьер, но «убрать механические барьеры» покрыто только Python-частью. Не блокирует.

### F-BAR-06 — BACKLOG_ONLY, severity: low. Четвёртый предсуществующий красный UI-снимок не попал в инвентарь

- `tests/test_status_section_ui_merge_round1019.py::TestStatusSectionMerge::test_mode_version_line_removed` падает и на базе `fa4ba6292` (`1 failed, 6 passed`), и на кандидате; причина — устаревший UI-снимок (`statusData.bot.version` присутствует в `web/app.js`). Это не регрессия кандидата, но `implementation.md` §4 перечисляет только три падения `test_webapp_round108_ui`; фактических несвязанных красных в дереве минимум четыре. Требуется только честная запись в backlog (не «починить в этой задаче»).

## 5. Ответы по пунктам задания (A)

1. **Не ослаблена ли защита** — в основном нет: 6 из 8 моих мутаций RED, включая все ключевые из задания. **Но 2 способа снять проверку прав не ловятся** → F-BAR-01, F-BAR-02. Это ровно тот риск, который был заявлен главным.
2. **Тавтологии** — нет: `routes_contract.json` и `catalog_baseline.json` статические, в рантайме не перегенерируются; версия сверяется с независимым артефактом (`meta.md`), а не сама с собой.
3. **Version-контракт** — да: bump `settings.py` + `meta.md` не требует правок тестов (42/207 passed), рассинхрон ловится (24 failed при bump только `settings.py`); тест не «всегда зелёный».
4. **Шесть падений** — воспроизведены на базе как `6 failed`, на кандидате зелёные; все шесть — устаревшие снимки/дифф-гарды, не замаскированные дефекты (проверил каждую замену: производные инварианты и AST-гейты сохранены).
5. **`plans/project.md`** — гейты релиза не отменены, формулировки «можно не проверять» нет; продуктовые файлы кандидат не трогает.
6. **Три `test_webapp_round108_ui`** — подтверждено предсуществование на базе; кандидат не меняет `web/`, регрессии нет. Дополнительно найден четвёртый предсуществующий красный (F-BAR-06).

## 6. Пункт (B) — admission fix `eab570fe0`

- Diff: `tests/test_evol_fc_admission.py` (+30) и evidence; продукт не тронут.
- Assertions не ослаблены: сохранены `sent not in FACTCHECK_NO_CLAIM_PHRASES`, `"недостаточно данных" in sent.lower()`, `verdict_stage=insufficient_evidence`, `admission=checkable`, `check_claim_envelope.await_count == 1`; **добавлен** отрицательный assert `"проверка не завершена" not in sent.lower()` — кандидат strict-нее исходного.
- Stub `fsp.run_retrieval` ставит сценарий в задуманное состояние §5.7 (поиск выполнен, релевантных источников нет) и документирован в комментарии; причина падения до правки — заводской flip `FACTCHECK_PIPELINE_V2_ENABLED=True` в `f6cd011e0`, из-за которого offline-двойник давал `provider_error` → честный технический заголовок (FCT-603). Продуктовый дефект не маскируется: отображение `execution_status → headline` покрыто отдельно (`test_factcheck_post_release_w1.py`, `test_fc_trust_render.py` — 73 passed), а классификация (b) обоснована в `diagnosis.md`.
- Ветка: ровно 1 коммит над базой `c3c0e1cb3`, который уже в линии `release/2.58.272`; файлы пересечения с barriers-кандидатом отсутствуют (`test_evol_fc_admission.py` vs `test_mca23…`/`routes_*`) → конфликтов при совместной посадке не ожидается. Готова к включению в следующий релиз.

## 7. Ограничения и непроверенное

- Полный прогон 23 684 тестов на кандидате **не выполнялся**; проверены изменённые 31 файл (974 passed / 3 известных красных) + целевые выборки. Проект-wide зелёный статус не заявляю.
- Production/деплой не затрагивались; claim «задеплоено» не делаю.
- JS-набор `tests/js` не исполнялся (нет раннера в гейте) — F-BAR-05 остаётся наблюдением.
- `checks` нормализуются как множество: порядок/кратность одинаковых guard-вызовов не различаются (приемлемо для этого контракта, но это осознанное ограничение).
- Semantic смена самого guard-хелпера контрактом маршрутов не покрывается — заявлено в limitations кандидата, подтверждаю.

## 8. Файлы доказательств этого ревью

Все прогоны и выводы воспроизводимы командами из §1–§3 в указанных worktree; временные мутационные скрипты: `C:\Users\main\AppData\Local\Temp\opencode\rev-barriers\mutate*.py`, `bump.py`, `peek.py` (вне репозитория, продукт/тесты не изменены, деревья чистые).