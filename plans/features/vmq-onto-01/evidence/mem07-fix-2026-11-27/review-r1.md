# VMQ-MEM-07 — independent review r1 (2026-11-27)

Роль: Reviewer, адверсариальная ограниченная проверка исправления измеренной регрессии.
Read-only по продукту/тестам/планированию: единственный записанный артефакт — этот файл.
Prod не трогался: 0 SSH, 0 записей, 0 deploy/restart, 0 провайдерских вызовов.

## 0. Идентичность

| Что | Значение |
|---|---|
| Production | `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c` = 2.58.256 (не менялся) |
| Candidate | `6dfc1d3661535a972880262621758ed5f0a74bf0`, parent `c974d3b81` (один коммит) |
| Ветка / worktree | `fix/vmq-mem07-oldrow` / `WorkspaceData/worktrees/c742e4de9e92c489/vmq-onto-01-3689dd92710d-cdd30d72` |
| Diff scope | `services/mca_retrieval_context.py` (+43: `reserve_period_append` + `__all__`), `services/direct_chat_service.py` (+13/−4: `_rag_unified_rows`), новый `tests/test_vmq_mem07_oldrow_reservation.py` (321) |
| `_rag_append_period_rows` | не изменён (diff этот блок не содержит); бюджет `limit//5` не повышен |
| Регрессия-источник | `evidence/mem07-2.58.256/index.md`, sha256 `80e3957108e0f0cadb3d5619f9d5afede89a3589404554b8ad9cc54d1015440f` (сверен) |
| Builder evidence | `evidence/mem07-fix-2026-11-27/index.md`, sha256 `90c27ed20bf0f2fca635da07421a171c40ed18742ee583618a9f1ca2894a11b5` (сверен) |
| Reviewer session | `ses_de44f588effekCDaqjXbAE91lF` |

## 1. Machine-readable verdict

```json
{
  "verdict": "APPROVED_FOR_RELEASE",
  "candidate": "6dfc1d366",
  "base": "c974d3b81",
  "blocking": [],
  "backlog_only": [
    {
      "id": "MEM07-R1-B1",
      "kind": "documentation_inaccuracy",
      "source": "plans/features/vmq-onto-01/evidence/mem07-fix-2026-11-27/index.md",
      "evidence": "base_red_reason_split.new_symbol says '8 nodes fail on base with AttributeError' while the listed split is 2 behavioural + 6 AttributeError (verified by run: 8 failed = 2 behavioural + 6 AttributeError). list itself correct.",
      "disposition": "docs-only; does not weaken the behavioural RED; fix wording on next edit"
    },
    {
      "id": "MEM07-R1-B2",
      "kind": "declared_boundary",
      "source": "services/mca_retrieval_context.py:1121 reserve_period_append",
      "evidence": "budget<2 (limit<10, limit//5==1) cannot both keep the top period and add an older period; probe budget=1 -> [1]. Measured chat uses limit=12 (budget 2). Not a regression vs base; documented in docstring and test.",
      "disposition": "no action for this slice; record if a low-limits chat is ever measured"
    },
    {
      "id": "MEM07-R1-B3",
      "kind": "pre_existing_reds_outside_focused_set",
      "source": "tests (12 nodes)",
      "evidence": "Broader tests/test_mem*.py + tests/test_vmq*.py set on the exact base c974d3b81: 21 failed = 12 pre-existing + 8 new-file + 1 quota node. Candidate: 13 failed = the same 12 + the same quota node. Pre-existing nodes: test_memory_communities_migration.py::test_v44_registered_as_next_step_after_v43, test_v44_fresh_db_creates_contract_tables_and_columns, test_v44_repeat_run_is_noop_and_keeps_rows, test_v44_upgrades_v43_db_without_touching_v43_data; test_memory_identity.py::test_migration_v43_is_additive_and_idempotent, test_migration_v43_upgrades_v42_database_on_disk; test_memory_quality_contract_07.py::test_cron_path_creates_fact_and_links_edge, test_subject_ref_resolves_for_world_knowledge, test_build_stores_proven_ids_without_ddl; test_mem_time_l1_scope.py::TestPlanScopeReachesRagBlock::test_historical_plan_rebuilds_block_with_plan_scope, test_operative_plan_narrows_block, test_t16_research_plan_rebuilds_rag_block.",
      "disposition": "BACKLOG_ONLY, identical on deployed base, not caused by the candidate; triage separately"
    }
  ],
  "checks": {
    "diff_scope_confined": true,
    "append_period_rows_untouched": true,
    "budget_increased": false,
    "new_file_candidate": {"passed": 11, "failed": 0},
    "new_file_base": {"passed": 3, "failed": 8, "behavioural_red": ["A1 appended [2026,2026]", "A1P appended [2026,2026]"], "attribute_error_nodes": 6},
    "focused_candidate": {"passed": 333, "failed": 1, "failed_node": "tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year"},
    "focused_base": {"passed": 322, "failed": 1, "failed_node": "same"},
    "broad_mem_vmq_candidate": {"passed": 1140, "failed": 13},
    "broad_mem_vmq_base": {"passed": 1132, "failed": 21},
    "independent_probe_candidate": {
      "A1_historical": {"appended_ids": [30524, 3775], "appended_years": [2026, 2024], "delivered_years": {"2026": 11, "2024": 1}, "coverage": 0.4},
      "A1_auto": {"appended_ids": [], "delivered_years": {"2026": 12}, "coverage": 0.2, "period_calls": 0},
      "A1P_historical": {"appended_ids": [35502, 5908], "appended_years": [2026, 2025], "delivered_years": {"2026": 11, "2025": 1}, "coverage": 0.4},
      "B_retell": {"appended_ids": [4249, 3893], "appended_years": [2024, 2024], "delivered_years": {"2026": 10, "2024": 2}, "coverage": 0.4}
    },
    "independent_probe_base": {
      "A1_historical": {"appended_ids": [30524, 9552], "appended_years": [2026, 2026], "coverage": 0.2},
      "A1_auto": {"appended_ids": [], "coverage": 0.2, "period_calls": 0},
      "A1P_historical": {"appended_ids": [35502, 30524], "appended_years": [2026, 2026], "coverage": 0.2},
      "B_retell": {"appended_ids": [4249, 3893], "delivered_years": {"2026": 10, "2024": 2}, "coverage": 0.4}
    },
    "d_prefix_invariance": {"budget_2": [7491, 6095], "budget_5": [7491, 6095, 6869, 7869, 8576], "budget_12": "all 8 accepted ids in order", "all_2025": true},
    "edge_probes": {
      "budget_1_older_exists": [1],
      "single_period_byte_identical": true,
      "unknown_after_budget_then_old": [1, 4],
      "unknown_inside_budget_no_fire": [1, 3],
      "older_worst_rank_displaces_last": [1, 3],
      "two_old_periods_picks_rank_first_a": [2026, 2022],
      "two_old_periods_picks_rank_first_b": [2026, 2021],
      "no_starvation": "exactly one top-period slot displaced at budgets 2..5",
      "deterministic_50_runs": true,
      "idempotent": true,
      "no_mutation": true
    },
    "evidence_hashes_verified": true,
    "production_touched": false,
    "deploy_or_restart": false
  },
  "reviewer_session": "ses_de44f588effekCDaqjXbAE91lF"
}
```

## 2. Independent GREEN / RED

Проверял сам, не по отчёту Builder. Тесты и мой отдельный probe гонялись на одном и том же worktree;
код переключался `git checkout c974d3b81 -- services/...` и возвращался `git checkout 6dfc1d366 -- services/...`
(после каждого возврата `git status --porcelain` пуст, HEAD `6dfc1d366`). Продукт/тесты не редактировались.

| Прогон | Результат |
|---|---|
| `tests/test_vmq_mem07_oldrow_reservation.py` на candidate | **11 passed** |
| он же на base `c974d3b81` | **8 failed, 3 passed** |
| A1/A1P на base (поведенческие узлы) | `AssertionError: принятая строка 2024/2025 обязана попасть в добор: [2026, 2026]` |
| фокусный набор (15 файлов) на candidate | **1 failed, 333 passed**, узел — квотный (см. §5) |
| фокусный набор без нового файла на base | **1 failed, 322 passed**, тот же узел |
| мой probe (реальный `_rag_unified_rows`/`select_period_rows`/`_rag_evidence_rank`, подменён только `_rag_retrieve`) на candidate | A1 0.40 `[30524,3775]`; A1P 0.40 `[35502,5908]`; A1 auto 0.20, 0 периодных вызовов; B `[4249,3893]`, 2026:10 + 2024:2, 0.40 |
| он же на base | A1 0.20 `[30524,9552]`; A1P 0.20 `[35502,30524]`; A1 auto 0.20; B 0.40 `[4249,3893]` |

Покрытие считал той же метрикой артефакта: `|hit ∩ ref_years| / |ref_years|`, `ref_years = [2022,2023,2024,2025,2026]`.
Числа воспроизводят измеренную регрессию и заявленный фикс на тех же детерминированных наборах, а не
пересказывают Builder-тесты: состав строк и порядок проверялись по фактически доставленным годам.

## 3. Границы правила (собственные probe-кейсы)

| Кейс | Результат | Оценка |
|---|---|---|
| budget=1, есть строка старшего периода | `[top]` | честная граница: одним слотом нельзя удержать оба периода; не хуже base |
| один период в кандидатах | байт-паритет `rows[:budget]` | подтверждено |
| unknown-year после бюджета, затем старый год | `[1,4]` (старый зарезервирован) | ок |
| unknown-year внутри бюджета | `[1,3]`, резерв не срабатывает | консервативно: сохраняет прежнее поведение, регрессии нет |
| строка старшего периода с худшим рангом | `[1,3]` | ровно один верхний слот вытесняется, порядок ранга монотонен |
| два старших периода `[2022, 2021]` / `[2021, 2022]` | резервируется первый по существующему рангу: 2022 / 2021 | это НЕ скрытое третье правило: «лучший по рангу строго старший кандидат» заявлен в docstring и в тесте; год не выбирается и не сортируется |
| budget 2..5, много верхних строк | ровно один верхний слот заменяется | доминирующий период не «голодает»: теряет максимум 1 из бюджета |
| пусто / budget 0 / отрицательный / не-dict первая строка | `[]` / `[]` / `[]` / прежний срез | без исключений |
| 50 повторов + повторный вызов на результате | идентичный порядок, идемпотентно | недетерминизма нет |
| мутация входных строк | отсутствует | проверил снимок до/после |

D (explicit-year, accepted целиком 2025): `reserve_period_append` при budget 2/5/12 возвращает ровно
`accepted[:budget]` — принятый набор `[7491, 6095]` и порядок байт-идентичны base при любой ёмкости
(в измерении budget=2). Состав/порядок B не изменился: `[4249, 3893]`, 2026:10 + 2024:2.

Замечание по ранжированию: фикс осознанно меняет состав добора на **одну** строку в сработавшем кейсе
(второй по рангу верхнего периода заменяется лучшей старшей); `period_fill`-строка защищена от
релевантностного реранка и раньше, поэтому она доезжает до блока. Это заявленное правило, не скрытый cap;
новых квот/флагов/бюджетов нет. Строка старшего периода ставится в конец добора, но её ранг и так был
после всего бюджета — монотонность порядка доказательств сохранена.

## 4. Сила RED-доказательства

Из 8 красных на base только **2 поведенческих** (A1/A1P): они падают через реальный consumer-путь на
измеренных числах (`[2026,2026]` вместо `[2024,2026]`/`[2025,2026]`, покрытие 0.20). Остальные 6 —
`AttributeError: ... has no attribute 'reserve_period_append'`, т.е. доказывают только отсутствие нового
символа, а не дефект. Поэтому «сырой» RED-набор сам по себе слабее, чем выглядит, и я не считал 6
AttributeError доказательством регрессии. RED держится на двух поведенческих узлах и независимом probe,
который я прогнал отдельно на base — этого достаточно для данного дефекта.
Evidence-текст при этом неточен: `new_symbol` говорит «8 nodes ... AttributeError», хотя их 6 (список
в том же JSON корректный) — **MEM07-R1-B1**, только документация.

## 5. Предсуществующий красный узел

`tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year`
(`assert len(accepted) <= 2` → 4) красный и на candidate, и на base `c974d3b81`; идентичный узел, файл теста
в diff отсутствует, ассерты не ослаблялись. Причина — тест проверяет удалённую контрактом TIME-03
календарную квоту `historical_quota` (в `select_period_rows` явно: «календарной квоты ... больше нет»,
строки 1112–1115); на base этот участок кода байт-идентичен candidate. Классификация подтверждена:
BACKLOG_ONLY / предсуществующий, не связан с правкой.

## 6. Риски и честные ограничения

1. Полный перепрогон 8 сценариев по архиву 4.72 ГБ не делался: на машине замера нет провайдера
   `gemini-embedding-001` (3072, casefold-strip-v1). Это НЕ делает фикс невыпускаемым: дефект и фикс
   измерены на одном и том же детерминированном FTS/DB-пути (принятые/базовые строки из артефакта
   2.58.256), KNN-нога правкой не затронута (diff не касается retrieval/вектора). Числа relevance новых
   строк на полном архиве не перемерялись — это остаётся ограничением evidence, а не блокером кода.
2. Effective-state на production не проверялся (deploy не делался). Для release-полосы обязательны:
   выкладка точного SHA, bump версии/пинов, post-deploy проверка реального поведения и периода покрытия
   на проде. Это стандартный следующий шаг деплой-линии, не blocking finding этого ревью.
3. 12 предсуществующих красных узлов вне фокусного набора (миграции/identity/quality/L1 scope) —
   идентичны на base, кандидатом не вызваны (MEM07-R1-B3).
4. budget<2 (limit<10) — граница правила, не регрессия (MEM07-R1-B2).

## 7. Гигиена

* Все временные probe-файлы удалены после прогонов; worktree оставлен как был: HEAD `6dfc1d366`,
  `git status --porcelain` пуст, коммитов/правок продукта или тестов не осталось.
* Прод: 0 SSH, 0 записей, 0 deploy/restart, 0 provider-вызовов; production SHA `c974d3b81` не менялся.
* Планировочные файлы не редактировались; единственный новый файл — этот артефакт.
* Хеши source/Builder evidence сверены и совпадают с заявленными.

## 8. Команды (фактические)

```text
git -C C:\Code\Python\adminbot worktree list
git -C C:\Code\Python\adminbot diff --stat c974d3b81..6dfc1d366
git -C C:\Code\Python\adminbot diff c974d3b81..6dfc1d366 -- services/mca_retrieval_context.py services/direct_chat_service.py
Get-FileHash plans/features/vmq-onto-01/evidence/mem07-2.58.256/index.md -Algorithm SHA256
Get-FileHash plans/features/vmq-onto-01/evidence/mem07-fix-2026-11-27/index.md -Algorithm SHA256

# candidate
C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest tests/test_vmq_mem07_oldrow_reservation.py -q
# -> 11 passed
C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest <15 focused files> -q
# -> 1 failed, 333 passed

# base (transient checkout of the two service files, restored afterwards)
git checkout c974d3b81 -- services/mca_retrieval_context.py services/direct_chat_service.py
C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest tests/test_vmq_mem07_oldrow_reservation.py -q
# -> 8 failed, 3 passed
C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest <15 focused files minus new file> -q
# -> 1 failed, 322 passed
C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest <51 tests/test_mem*.py + tests/test_vmq*.py> -q
# -> 21 failed, 1132 passed (12 pre-existing + 8 new-file + 1 quota)
git checkout 6dfc1d366 -- services/mca_retrieval_context.py services/direct_chat_service.py

# broader set on candidate
C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest <51 files> -q
# -> 13 failed, 1140 passed (same 12 pre-existing + quota)
C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest tests/test_vmq_mem07_oldrow_reservation.py -q
# -> 11 passed; git status clean, HEAD 6dfc1d366

# own probe (temp script, deleted): real _rag_unified_rows + fake _rag_retrieve; base and candidate
python $TEMP/mem07_probe.py
```