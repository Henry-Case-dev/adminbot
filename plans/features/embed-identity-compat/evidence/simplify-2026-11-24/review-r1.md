# SIMPLIFY 2026-11-24 — независимое ревью r1 (Reviewer)

- Candidate: branch `fix/embed-simplify-2026-11-24`, tip
  `e673783355223c49e28764e4a3ee66968709360f`, base `a200b8c9a` (2.58.240).
  Worktree: `WorkspaceData/worktrees/.../embed-identity-compat-d6cc6810a47c-1d939d6c`.
- Contract sources: owner `plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md`
  §1/§2 (sha256 `6631186c…`), PM rows `SIMPL-01..07`
  (`plans/features/embed-identity-compat/requirements-map.json:1205-1403`),
  slice `SIMPLIFY` (`slice-graph.json:102-131`), amendment/supersession
  (`requirements-map.json:16-190`), audit `evidence/audit-2026-11-24.md`,
  builder evidence `evidence/simplify-2026-11-24/implementation.md`.
- Mode: read-only по продукту/тестам; выполнены прогоны тестов,
  base-RED проверка, 8 мутаций (все откатаны `git checkout HEAD --`,
  финальный `git status --porcelain` пуст), временный probe удалён.

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": "e673783355223c49e28764e4a3ee66968709360f",
  "base": "a200b8c9a",
  "slice": "SIMPLIFY",
  "rows": ["SIMPL-01","SIMPL-02","SIMPL-03","SIMPL-04","SIMPL-05","SIMPL-06","SIMPL-07"],
  "blocking_findings": ["SIMPL-R1-F1"],
  "backlog_findings": ["SIMPL-R1-F2"],
  "pre_existing": ["preexisting-graphrag-warning-coalescing"],
  "tests_run": 487,
  "tests_passed": 485,
  "tests_failed": 2,
  "base_red": {"failed": 5, "passed": 4},
  "mutations": 8,
  "mutations_killed": 7,
  "mutations_survived": 1,
  "write_scope_violations": 0,
  "ddl_new_objects": 0,
  "ui_surface_changed": false,
  "live_required_pending": ["SIMPL-01 (preprod)", "SIMPL-02 (preprod)"]
}
```

## 1. Вердикт по строкам

| Row | Вердикт | Доказательство (тест / строка) | Что проверено лично |
|---|---|---|---|
| SIMPL-01 | **PASS с дефектом (F1)** — основной путь верен, legacy-ветка нет | `test_simpl01_provider_endpoint_change_keeps_index_serviceable`, `test_simpl01_msi_ignores_provider_namespace`, `test_simpl01_auth_failed_is_per_key_and_expires`; `embedding_control_plane.py:3046-3061` (MSI canonical), `:3559-3575`, `:265-274`, `:731-798`, `:1943-1954` | Смена endpoint при выводимом MSI: `compatible/INSTANT`, пробы нет, нового поколения нет, `reindex_required=False`, write/read гейты открыты. PCI/alias/quota меняются — вердикт не меняется. `auth_failed` привязан к значению ключа (TTL 900 s): ротация ключа обслуживается сразу. **F1:** legacy-ветка (MSI невыводим) сравнивает модель сырой строкой → `incompatible` (см. §5). |
| SIMPL-02 | PASS | `tests/test_p0_embed_admission_msi.py:258-293` (реальная запись + реальный semantic KNN через fallback при 503 primary), `test_simpl02_cache_gate_uses_model_space_not_provider`, `test_simpl02_insufficient_active_equal_dims_serves_reads`; `summary_memory.py:3211-3243`, `:3403-3413`, `:3184-3209` | Резервная совместимая нога пишет вектор и находится KNN; write-gate остаётся `_vec_write_allowed` + `_serving_route_write_allowed` (не тронуты); кэш гейтится MSI, а не провайдером; ключ кэша по-прежнему содержит `identity_fingerprint` (`:3481-3529`), поэтому смена модели/размерности/endpoint не переиспользует чужие векторы. |
| SIMPL-03 | PASS | `test_simpl03_missing_provenance_is_not_incompatible`, `test_simpl06_real_incompatibility_still_blocks_write`; `embedding_control_plane.py:3853-4060` (резолвер не изменён: `incompatible` только на `dimension_changed`/`identity_changed`/`model_mismatch`) | Отсутствие MSI/допуска → `insufficient` (`msi_unavailable`, `legacy_metadata_missing`), не `incompatible`; доказанная другая размерность → `incompatible → controlled_migration`. Исключение — F1 для ns-формы модели на legacy-строке. |
| SIMPL-04 | PASS | `test_insufficient_does_not_pause_rebuild_until_verdict`, `test_b1_restart_then_insufficient_keeps_job_running_without_rebuild`, `test_simpl02_insufficient_active_equal_dims_serves_reads`; `embedding_control_plane.py:4305-4351` (паузы нет), `:4199-4229` (resume/cancel legacy сохранены) | Проба осталась одна на init/tick с cooldown 900 s; `insufficient` не ставит паузу и не запускает новый rebuild; чтение открыто при ACTIVE+равной размерности, запись — text-only. Дополнительно проверил, что снятие паузы не создаёт mixed-space swap: `graphrag_rebuild.py:2019-2041` не планирует rebuild при `insufficient`, а `_activate` (`graphrag_rebuild.py:1083-1088`) отказывает при `_identity_fingerprint() != fp`. |
| SIMPL-05 | PASS | аудит `evidence/audit-2026-11-24.md` (вход, sha256 совпадает); дифф: мёртвые `_PAUSED_BY_COMPAT` + `_pause_rebuild_under` удалены (нет остаточных ссылок в коде), дублирующая проверка count в `embed_once` слита в `_validate_embed_vectors`, cache-гейт слит в MSI | Новых сервисов/таблиц/реестров/флагов нет; `grep` по продукту не находит вызовов удалённых сущностей. |
| SIMPL-06 | PASS | `test_simpl06_control_plane_rejects_malformed_vectors` (count/empty/ragged/NaN/inf/str; и `embed_once`, и legacy `embed`), `test_simpl06_real_incompatibility_still_blocks_write`, `test_canary_drift_still_blocks_same_msi`; `llm_client.py:413-445` | Валидация расширена, а не ослаблена: floors пробы (`:2987-2999`), hit5 (`:3724-3740`), dims/model/declared-dims (`:3667-3688`, `:3695`), canary drift блокирует запись (`:4497-4499` + `summary_memory.py:3204-3206`). |
| SIMPL-07 | PASS | `test_simpl07_msi_and_admission_formats_unchanged`; `git diff` — 0 DDL, 0 новых таблиц/колонок/флагов | MSI по-прежнему 16 hex и включает revision/task_mode/normalization/preprocessing/params (`:3045-3058`); admission `admit1:` формат и `adopt_embedding_generation` не тронуты. |

## 2. Write-scope audit

`git diff a200b8c9a..e67378335 --name-only` — ровно 8 файлов, все в
`SIMPLIFY.write_scope`:

`services/embedding_control_plane.py`, `services/summary_memory.py`,
`services/llm_client.py`, `tests/test_embed_simplify_2026_11_24.py`,
`tests/test_embed_identity_compat.py`, `tests/test_embed_identity_compat_restart_legacy.py`,
`tests/test_p0_embed_admission_msi.py`,
`plans/features/embed-identity-compat/evidence/simplify-2026-11-24/implementation.md`.

Вне слайса не изменено ничего: `services/database.py`,
`services/graphrag_rebuild.py`, `services/mca_retrieval_context.py`,
`services/llm_probe.py`, `web/*`, settings/config, миграции — блоб-идентичны
`a200b8c9a`. DDL = 0. Флагов/настроек не добавлено.

## 3. Независимое исполнение

Все прогоны — этот worktree, `.venv` канонического checkout, `-p no:cacheprovider`.

| Набор | Результат |
|---|---|
| `tests/test_embed_simplify_2026_11_24.py` | **9 passed** |
| `test_embed_identity_compat` + `..._restart_legacy` + `test_p0_embed_admission_msi` + `test_p0_embed_503_failover` + `test_embed_simplify…` | **74 passed** |
| `test_embedding_control_plane_asap4` + `test_embed_fallback_slots_routing` + `test_llm_client` + `test_embed_meta_wire` + `test_evol010_embedding_defects` | **209 passed** |
| `tests/test_summary_memory.py` | **79 passed** |
| `test_graphrag_identity_reindex` + `test_graphrag_rebuild_asap32` + `test_asap5_graphrag_recovery` + `test_asap6_embedding_generations` + `test_mca07_retrieval_context_round1027` | **83 passed, 2 failed** (pre-existing) |
| `tests/test_memory_period_vector_leg.py` (выбран мной: периодная нога) | **31 passed** |

Итого **485 passed / 2 failed**. Оба падения
(`test_graphrag_rebuild_asap32.py::test_not_serviceable_warning_coalesced`,
`test_asap5_graphrag_recovery.py::test_warning_coalesced_not_repeated`)
воспроизведены мной на базе `a200b8c9a` в отдельном worktree без правок:
идентичное `assert 2 == 1` (второй WARNING при `building→superseded`).
К кандидату не относятся → `BACKLOG_ONLY`.

**RED на базе**: `git checkout a200b8c9a --` трёх сервисных файлов, новый
тест без изменений → **5 failed / 4 passed**, ровно те имена, что заявил
Builder (`msi_ignores_provider_namespace`, `auth_failed_is_per_key_and_expires`,
`insufficient_active_equal_dims_serves_reads`,
`cache_gate_uses_model_space_not_provider`,
`control_plane_rejects_malformed_vectors`). После проверки — восстановление,
дерево чистое. Заявление Builder подтверждено независимо.

## 4. Мутации (каждая откатана; финальное дерево чистое)

| # | Мутация | Ожидание | Результат |
|---|---|---|---|
| M1 | `insufficient` снова закрывает чтение (`return False, False`) | kill | **KILLED** — `test_simpl02_insufficient_active_equal_dims_serves_reads` (1 failed / 8 passed) |
| M2 | кэш по провайдерной identity (PCI) вместо MSI | kill | **KILLED** — `test_simpl02_cache_gate_uses_model_space_not_provider` |
| M3 | `auth_failed` снова без срока | kill | **KILLED** — `test_simpl01_auth_failed_is_per_key_and_expires` |
| M4 | убрать `math.isfinite` | kill | **KILLED** — `test_simpl06_control_plane_rejects_malformed_vectors` |
| M5 | `_vec_write_allowed` использует read-гейт (запись при `insufficient`) | kill | **KILLED** — `test_simpl02…` («в ACTIVE без вердикта новые векторы не кладутся»), 45 passed / 1 failed |
| M6 | `_active_dims_match` → всегда `True` | kill | **SURVIVED** — объяснимо: резолвер раньше возвращает `incompatible` через `_row_space_differs_provably` (`embedding_control_plane.py:3146-3148`), поэтому ветка `insufficient` недостижима → это defense-in-depth, не дыра (см. M8) |
| M7 | `canary_blocks_writes` → всегда `False` | kill | **KILLED** — `test_canary_drift_still_blocks_same_msi` (9 passed / 1 failed) |
| M8 | убрать dims-проверку резолвера **и** `_active_dims_match` | kill | **KILLED** — 3 failed (`simpl02`, `simpl03`, `simpl06_real_incompatibility`) |

Проверка ослабленного ассерта: замена `c <= 1` → `c == 1` в
`test_different_msi_is_text_only` проходит (1 passed) → новое поведение
кэша детерминировано, `<= 1` лишь не различает 0 и 1 (см. F2).

## 5. Найденный дефект

### SIMPL-R1-F1 — IN_SCOPE, блокирующий, High

- **Источник**: owner §1 стр. 17, 20, 31; `SIMPL-01` acceptance
  («смена только API-провайдера… без rebuild»), `SIMPL-03` acceptance
  («несовместимость только по наблюдаемым свойствам модели/векторов»);
  аудит §2 п.1 («One function, both sides of the comparison»).
- **Где**: `services/embedding_control_plane.py:3138-3152`
  (`_row_space_differs_provably`), сравнение `:3150`:
  `model != str(model_now)` — **сырые** строки, без `_canonical_model_name`.
- **Repro** (мой временный probe, затем удалён):
  `_legacy_active`-строка (ACTIVE без выводимого MSI, `preprocessing_version`
  NULL, fingerprint не воспроизводится) + `model="models/gemini-embedding-001"`,
  конфиг `gemini-embedding-001`, dims равны →
  `resolve_index_compat` → `state=incompatible, reason_code=identity_changed,
  action=controlled_migration`.
- **Ожидаемо**: `models/gemini-embedding-001` == `gemini-embedding-001` —
  это одна модель (так прямо написано в собственном докстринге
  `_canonical_model_name`, `:3559-3570`). Вердикт должен быть `insufficient`
  (проба) или `compatible`, но не `incompatible`/rebuild.
- **Фактически**: полная контролируемая миграция (перестройка десятков тысяч
  фактов, запись text-only на это время) из-за формы записи имени модели —
  ровно тот owner-visible сценарий (Google→NanoGPT), который corrective
  должен был убрать.
- **Почему тесты не поймали**: `test_embed_simplify…::_legacy_active` задаёт
  `model=None` (`tests/test_embed_simplify_2026_11_24.py:56`), поэтому
  сырое сравнение не срабатывает; `test_simpl01_provider_…` использует
  строку с выводимым MSI (canonical-путь). Промежуточный случай не покрыт.
- **Disposition**: исправить в этом же слайсе. Минимально:
  `_normalized_model_name(model) != _normalized_model_name(model_now)`
  в `:3150` + регрессионный тест «legacy ACTIVE с namespaced-моделью и тем же
  dims не даёт `incompatible`» (ожидание `insufficient` + `needs_probe`,
  либо `compatible` при наличии допуска). Новых сущностей/флагов не требуется.
  После правки перепроверить: `incompatible` остаётся для реально другой
  модели (`text-embedding-004`) и другой размерности.

## 6. Критический вопрос: сохранена ли реальная защита

| Механизм | Статус | Доказательство |
|---|---|---|
| Пороги пробы (mean/min/hit5, min sample, повтор в полосе) | сохранены | `:2987-2999`, `:3724-3740`; хунков диффа в этих областях нет; `test_uneven_chats_still_reach_min_sample` |
| Размерность / модель / declared-dims в пробе | сохранены | `:3667-3688`, `:3695-3699`; canonical-сравнение модели стало терпимее к namespace — это и есть решение owner, числовой guard остался (RFL-1) |
| Canary drift блокирует запись | сохранён и покрыт | `:4497-4499`, `summary_memory.py:3204-3206`; M7 убит |
| `incompatible → controlled_migration` | сохранён | `:3956-3964`, `:3986-3992`; `test_simpl03`, `test_simpl06_real_…`, `test_dimension_mismatch_is_text_only` |
| adopt/admission record | сохранён | `:4357-4386` (`format_admission` + `adopt_embedding_generation`), `test_no_msi_probe_success_persists_msi_admission` |
| Generation registry + shadow/atomic swap + recovery/backfill | не тронуты | файл `graphrag_rebuild.py` идентичен базе; `test_rebuild_validated_atomic_activate`, `test_10_11_full_cycle_backfill_delta_promote`, `test_restart_mid_build_resumes_from_checkpoint`, `test_10b_resume_same_target_after_restart` |
| Chunking миграции | не тронут | код `MIGRATION_JOB_KIND` (`:4436+`) вне хунков; набор 83 passed |
| Quota parking | сохранён | `:1890-1900` (parking c key_fp), group-level не тронут; `test_parking_spend_until_utc_day_end`, `test_parking_respects_provider_ra`, `test_restart_parked_not_woken` |
| JSON-валидация ответа | усилена | `llm_client.py:413-445`; M4 убит |
| Mixed-space swap при снятой паузе | **не возник**: планировщик не создаёт rebuild при `insufficient` (`graphrag_rebuild.py:2019-2041`), `_activate` отказывает при смене fp (`:1083-1088`) | проверено чтением + тестами restart/rebuild |

Смежное, но **не** дефект слайса: периодная VMQ-нога
(`mca_retrieval_context._period_vector_admission:3351-3404`) по-прежнему
считает `insufficient` отказом ноги. Это замороженный контракт другого
слайса (`tests/test_memory_period_vector_leg.py`, §5, 31 passed) и файл вне
write-scope. Влияние ограничено: аддитивная временная нога деградирует в
лексику на время ожидания вердикта, основная память читает. Отражено как
наблюдение для приёмки VMQ, не как блокер SIMPLIFY.

## 7. Классификация остаточных рисков Builder

| # | Риск | Класс | Условие приемлемости |
|---|---|---|---|
| 1 | Слияние вендорских моделей с одинаковым basename | **accepted-RFL** | owner явно объявил namespace не свойством пространства; числовая проба/canary остаются; разные basenames и dims по-прежнему `incompatible`. Требует preprod-пробы на реальной паре NanoGPT/Google |
| 2 | Чтение на `insufficient` может ранжировать по другому same-dim пространству до вердикта | **accepted-RFL** | неразрушающе (FTS/граф/эпизоды целы), запись закрыта, окно ограничено тиком пробы |
| 3 | Нет живого NanoGPT+Google write/search прогона | **accepted-RFL с обязательной preprod-проверкой** | `SIMPL-01/02` = `live_required: preprod`; mock-наборы это не заменяют. Не owner-QA — проверка DevOps/Builder на preprod |
| 4 | `auth_failed` TTL → до 1 повтора/15 мин на тот же плохой ключ | accepted (cost-only) | нет влияния на данные; ротация ключа обслуживается сразу |
| 5 | Legacy compat-паузы 2.58.240 | accepted | читаются/снимаются на вердикте (`compatible→cancel`, `incompatible→resume`); новых не создаётся; операторская `paused` не задевается |

**Можно ли релизить с ними** — да, при условии §8. Риск 3 остаётся
обязательством preprod/постдеплой проверки, а не блокером кода.

## 8. Условие релиза

1. Исправить **F1** (одна строка `:3150` + регрессионный тест).
2. Повторное ревью узкой дельты: изменённая функция, новый тест, и
   перепрогон 5 затронутых наборов (9 / 74 / 209 / 79 / 83+2) — без
   повторного полного аудита.
3. После APPROVED — preprod-проверка `SIMPL-01/02` (реальная запись +
   реальный search на NanoGPT primary и Google fallback), затем штатный
   деплой и постдеплой effective-state/SHA проверка DevOps.
4. F2 можно закрыть в том же патче (замена `<= 1` → `== 1` либо удаление
   бессмысленного ассерта с сохранением write-gate проверки) — не обязательное
   условие.

UI/визуальный гейт не сработал: `web/*` и шаблоны не изменены, новых
состояний/подписей не вводится (`build_in_progress` существует на базе,
`git grep a200b8c9a`), поэтому Playwright + Browser Use не запускались.

## 9. Ограничения доказательств (честно)

- Нет доступа к production/preprod, LLM и сети: `SIMPL-01/02` (`live_required`)
  не подтверждены живым прогоном; какие именно строки реестра в проде имеют
  невыводимый MSI — не проверено (это шаг 3 аудита §7).
- F1 воспроизведён на тестовом state-двойнике реестра, а не на проде;
  сам дефект — в коде и воспроизводим детерминированно.
- Широкий `pytest -k "embed or compat_msi or generation_index or retrieval_context"`
  из evidence Builder (246 passed) я не перепрогонял; вместо этого взял
  адресные наборы + `test_memory_period_vector_leg.py`.
- M6 survived осознанно: это избыточная (defense-in-depth) проверка, а не
  непокрытая защита — инвариант подтверждён M8.
- Мутации и base-RED выполнялись в рабочем worktree с откатом
  `git checkout HEAD --`; финальный `git status --porcelain` пуст,
  HEAD `e67378335`.

---

# r2 — F1 re-review (Reviewer, 2026-11-24)

- Candidate: `87b4c96c698d97cd60477e79d93f50e6126d5b30` (amend on top of r1
  candidate `e67378335`), base `a200b8c9a`. Worktree тот же
  (`embed-identity-compat-d6cc6810a47c-1d939d6c`).
- Scope: только заявленный фикс F1 + его регрессия + evidence; полный
  re-audit не выполнялся (сохранён r1-покрытие). r1-раздел выше не изменён.

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "87b4c96c698d97cd60477e79d93f50e6126d5b30",
  "previous_candidate": "e673783355223c49e28764e4a3ee66968709360f",
  "base": "a200b8c9a",
  "slice": "SIMPLIFY",
  "f1_status": "RESOLVED",
  "f1_fix": "embedding_control_plane.py:3150-3156 reuses _canonical_model_name on both sides (single implementation, same as MSI :3048 and probe :3580); one hunk, dims/generation parameters untouched",
  "new_tests": 1,
  "counts": {"new_file": 10, "targeted_plus_new": 75, "control_plane_deps": 209, "summary_memory": 79, "graphrag": "83 passed + 2 pre-existing failed", "period_vector_leg": 31, "total_passed": 487, "total_failed": 2},
  "mutation": {"name": "f1-raw-comparison", "result": "KILLED", "killed_by": ["test_simpl01_legacy_namespaced_model_is_not_a_new_space", "independent google/ spelling", "independent case/space spelling", "independent numeric-divergence boundary"], "survived_expected": ["independent genuine-model-change test (boundary stays incompatible)"]},
  "write_scope_violations": 0,
  "ddl_new_objects": 0,
  "ui_surface_changed": false,
  "backlog_open": ["SIMPL-R1-F2"],
  "pre_existing": ["preexisting-graphrag-warning-coalescing"],
  "live_required_pending": ["SIMPL-01 (preprod live NanoGPT+Google)", "SIMPL-02 (preprod live NanoGPT+Google)"]
}
```

## r2.1 Что проверено по F1

| Проверка | Результат |
|---|---|
| Один канонизатор, без второй реализации | `_canonical_model_name` определён ровно один раз (`:3564`); `_normalized_model_name` делегирует ему (`:3578-3580`); MSI (`:3048`), проба (`:3580`) и legacy-сравнение (`:3151`) используют одну функцию. `git grep` по репозиторию — других определений нет. |
| Дифф ограничен хунком + тестом | Коммит `e67378335..87b4c96c6` = 3 файла: `services/embedding_control_plane.py` (1 удалённая + 6 добавленных строк, из них 3 комментария), `tests/test_embed_simplify_2026_11_24.py` (+34), `evidence/…/implementation.md`. `_dims_differ` и параметры генерации не тронуты. |
| Реальная смена модели по-прежнему `incompatible` | Мой независимый тест: legacy ACTIVE `text-embedding-004` → `incompatible/identity_changed/controlled_migration`, `_index_generation_ok=False`. Плюс новый тест проверяет ту же границу. |
| Равная размерность, но другое пространство | Мой независимый тест: legacy-строка + проба с `_Embedder(space="space-b")` при тех же 8 dims → `incompatible/low_hit5/controlled_migration` — числовой guard не обойдён канонизацией. |
| Наблюдаемое поведение памяти на F1-сценарии | `insufficient/msi_unavailable`, `action=retry_canary`, чтение открыто, запись text-only (`_index_generation_ok=True`, `_index_generation_writable=False`). |
| F2 не тронут | `tests/test_p0_embed_admission_msi.py:362` по-прежнему `<= 1`; остаётся `BACKLOG_ONLY` (не регрессия; write-gate инвариант в том же тесте проверяется отдельно). |

## r2.2 Независимое воспроизведение F1 (другая зона/написание)

Временный пробник (удалён; файлов в дереве не осталось), строка ACTIVE без
выводимого MSI:

| `row.model` | Ожидание | Факт |
|---|---|---|
| `models/gemini-embedding-001` (кейс Builder) | `insufficient/msi_unavailable` | совпало; reads open, writes closed |
| `google/gemini-embedding-001` (мой, другая форма namespace) | не `incompatible` | `insufficient/msi_unavailable/retry_canary` |
| `  GEMINI-Embedding-001 ` (регистр+пробелы) | не `incompatible` | `insufficient/msi_unavailable` |
| `text-embedding-004` | `incompatible/identity_changed` | совпало, `controlled_migration`, reads closed |
| та же модель + проба `space-b` при равных dims | `incompatible` (числа) | `incompatible/low_hit5/controlled_migration` |

## r2.3 Мутация (новая проверка канонизации)

Вернул сырое сравнение `model != str(model_now)` (ровно строка r1-дефекта) и
прогнал новый файл + мой независимый пробник:

- **KILLED**: 4 failed / 10 passed —
  `test_simpl01_legacy_namespaced_model_is_not_a_new_space` (`'incompatible' == 'insufficient'`),
  мои `google/`, `case/space`, `numeric-divergence` кейсы.
- Выжил только мой boundary-тест «настоящая другая модель» — ожидаемо
  (мутация меняет только namespace-ветку).
- Откат `git checkout HEAD --`, финальный `git status --porcelain` пуст,
  HEAD `87b4c96c6`, временный пробник и его `__pycache__` удалены.

## r2.4 Counts (повтор, этот worktree)

| Набор | r1 | r2 |
|---|---|---|
| `test_embed_simplify_2026_11_24.py` | 9 | **10 passed** |
| targeted + new (identity_compat, restart_legacy, admission_msi, 503_failover, simplify) | 74 | **75 passed** |
| control-plane/fallback/llm/meta/evol | 209 | **209 passed** |
| `test_summary_memory.py` | 79 | **79 passed** |
| graphrag identity/recovery/generations/mca07 | 83 + 2 pre-existing | **83 passed + те же 2 pre-existing** (`test_not_serviceable_warning_coalesced`, `test_warning_coalesced_not_repeated`) |
| `test_memory_period_vector_leg.py` | 31 | **31 passed** |

Итого **487 passed / 2 failed**. Оба падения — те же, что в r1, и они
воспроизведены на базе без правок; к кандидату не относятся (`BACKLOG_ONLY`).

Write-scope: коммит фикса — 3 файла, все в `SIMPLIFY.write_scope`
(`services/embedding_control_plane.py`, `tests/test_embed_simplify_2026_11_24.py`,
`plans/features/embed-identity-compat/evidence/simplify-2026-11-24/`).
Ветка против базы — те же 8 файлов, что в r1; DDL 0, флагов/настроек/`web/*`
нет → визуальный гейт не срабатывает. `git status` чистый, артефакт r1/r2 не
закоммичен.

## r2.5 Остаточные риски (без изменений от r1)

- **accepted-RFL**: слияние вендорских моделей с одинаковым basename (owner
  §1 объявил namespace не свойством пространства; числовая проба/canary
  остаются; разные basenames и dims по-прежнему `incompatible`).
- **accepted-RFL**: чтение на `insufficient` может ранжировать по другому
  same-dim пространству до вердикта (неразрушающе, запись закрыта, окно — тик
  пробы).
- **accepted-RFL с обязательной preprod-проверкой**: живого прогона
  NanoGPT-primary + Google-fallback (write + search) не было.
- accepted: TTL `auth_failed` (cost-only), legacy compat-паузы 2.58.240.
- `BACKLOG_ONLY`: `SIMPL-R1-F2` (`<= 1` в `test_different_msi_is_text_only`);
  pre-existing warning-coalescing (2 теста).

## r2.6 Условия релиза (обновлённые)

1. F1 закрыт — блокирующих findings нет; **APPROVED_FOR_RELEASE_PREPARATION**.
2. **Обязательно до прода**: preprod live-проверка `SIMPL-01/02` — реальный
   `embed` через NanoGPT primary и через Google fallback (`ok=true`),
   одна реальная запись в индекс и один реальный semantic retrieval; это
   проверка DevOps/Builder, не owner-QA.
3. Штатный деплой; постдеплой — effective config/SHA, health, schema,
   свободное место, логи `not serviceable|COMPAT_|auth_failed` (по аудиту §7).
4. F2 и pre-existing warning coalescing — backlog, релиз не блокируют.
