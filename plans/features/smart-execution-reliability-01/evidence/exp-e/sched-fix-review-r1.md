# EXP-E-LAG-SCHED — независимое ревью r1 (P0, 25.11.2026)

- **Роль:** Reviewer (read-only). Продукт, тесты, evidence Builder'а не менялись; временные мутации восстановлены.
- **Кандидат (код):** `fbba6a60c4190b8c835036aedcdcaefd43722a94`; ветка `fix/exp-e-lag-sched-2026-11-25`;
  reviewed tip `70044b58e12f455cc0f94422b78d8f7b518841df` (между `fbba6a60c` и tip — только evidence/handoff-документы).
  Remote tip совпадает: `git ls-remote origin refs/heads/fix/exp-e-lag-sched-2026-11-25` → `70044b58e`.
- **База / rollback:** `5621bda8dd302c19fa7cda29d84c8541c5d2304a` (production 2.58.244).
- **Вход:** `requirements-map-exp-amendment.json` → `EXP-E-LAG-01` (L00037) и `EXP-E-TRUNC-01` (L00036);
  owner input `plans/owner_inputs/2026-11-22-p0-embed-503-failover.md` §B; замер
  `evidence/exp-e/lag-live-check-2026-11-25.md` (sha256 `0eaa7703…8d2`, сверен).
- **Кандидатское evidence:** `evidence/exp-e/sched-fix-2026-11-25.md`
  (sha256 `f37442c4…e30`, сверен).
- **Окружение:** `C:\Users\main\AppData\Local\Python\bin\python.exe`, `PYTHONPATH=<worktree>`, `-p no:cacheprovider`,
  временные БД только в `WorkspaceData/runs/`, production не затрагивался.

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "fbba6a60c4190b8c835036aedcdcaefd43722a94",
  "reviewed_tip": "70044b58e12f455cc0f94422b78d8f7b518841df",
  "base": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
  "rows": ["EXP-E-LAG-01", "EXP-E-TRUNC-01"],
  "blocking_findings": [],
  "nonblocking_findings": ["EXP-E-LAG-01-N1", "EXP-E-LAG-01-N2"],
  "backlog_findings": ["EXP-E-LAG-01-N3", "EXP-E-LAG-01-N4", "PRE-EXISTING-BLOCK-D-TEST"],
  "tests": {
    "new_suite_candidate": {"command": "pytest tests/test_exp_e_lag_scheduling.py -q", "passed": 5, "failed": 0},
    "focused_regression_candidate": {"files": 21, "passed": 302, "failed": 1, "failed_ids": ["tests/test_mca16_experience_block_d_round1039.py::test_deep_sleep_not_mixed_with_lessons"], "pre_existing": true},
    "rebuild_embed_subset_candidate": {"files": 5, "passed": 150, "failed": 0},
    "py_compile": "exit 0", "git_diff_check": "exit 0",
    "new_suite_after_restore": {"passed": 5, "failed": 0}
  },
  "base_red": {"new_suite_on_base_source": {"failed": 5, "passed": 0}, "failures": {
    "a": "AssertionError: assert 0 > 0 (backlog rows)",
    "b": "KeyError: 'retry_due_chats'",
    "c": "KeyError: 'reason'",
    "d": "AssertionError: assert 'status=not_due' in ''",
    "e": "KeyError: 'reason'"},
    "pre_existing_fail_identical_on_base": true},
  "mutations": {"killed": ["M1 lag_ready gate disabled -> a,d fail", "M2 retry_due forced 0 -> b,d,e fail", "M3 status log dropped -> d fail"], "survived": []},
  "independent_probes": {
    "p1_production_legacy_shape_schedules_pass": {"backlog_reason": "retry_due", "backlog_rows": 2030824, "tick": "completed", "cursor": "0->120", "llm_calls": 2},
    "p1_same_payload_on_base": {"backlog_rows": 0, "tick": "not_due", "log": "none"},
    "p2_legacy_future_retry_deferred": {"rows": 0, "reason": "deferred", "tick": "not_due", "llm_calls": 0},
    "p3_stale_expired_retry_pruned": {"tick1": "completed", "retry_after": {}, "tick2": "not_due", "tick2_reason": "no_lag"},
    "p4_rows_by_chat_persistent_lag_keeps_scheduling": {"pass1_cursor": 50, "backlog2_ready": 250, "pass2_cursor": 100},
    "p5_rows_by_chat_future_retry_deferred": {"rows": 0, "reason": "deferred", "tick": "not_due", "llm_calls": 0}
  },
  "ddl_new_objects": [],
  "new_flags": [],
  "new_schedulers": [],
  "write_scope_violations": [],
  "visual_gate": "not_applicable: no UI/interaction change; web/api/memory_overview.py keeps its whitelist and does not surface the new snapshot keys",
  "reviewer_session": "ses_deecdac5dffedi6ntn1bq0PE1I"
}
```

## 1. Что проверено по контракту (три опоры)

1. **Фактическая реализация и вызывающие стороны.** Прочитан diff `5621bda8d..fbba6a60c`
   (`services/mca_experience_jobs.py` +281/−21, `services/memory_maintenance.py` +3 docstring,
   `tests/test_exp_e_lag_scheduling.py` +326) и код вокруг него:
   `semantic_backlog()` (1475–1543), `semantic_progress_snapshot()` (1276–1472), `_semantic_chat_deferred()` (1252–1272),
   `_log_tick_decision()`/`tick_experience_review()` (1608–1700), `_measure_semantic_lag()` (3752–3877),
   `_prune_stale_semantic_retries()` (3941–3983), `_semantic_pass()` (2710–2779), `_semantic_extract()` (2632–2682),
   `ExperienceReviewRunner.run()` (2237–2366), `MemoryMaintenanceService._tick_experience_review` (574–596),
   `_normalize_semantic_state`/`_inherit_cursor` (1824–2187).
   Единственный вызывающий `semantic_backlog()` в продукте — тик; `semantic_progress_snapshot()` — тик + запись
   `semantic_progress` в payload. Внешний UI читает `web/api/memory_overview.py` по белому списку полей (135–163, 435–461)
   — новые ключи не выводятся, контракт API не менялся.
2. **Дискриминирующие тесты.** 5 тестов используют реальную `DatabaseService`, реальный payload/job и фейковый LLM только
   как DI; гейт не подменяется monkeypatch. Проверены базовый RED и мутации (ниже).
3. **Независимые контрпримеры** на временных БД (никогда не production): production-shape без `rows_by_chat`,
   истёкший/будущий retry, уборка устаревшего retry, непрерывный дренаж при остаточном лаге.

## 2. Соответствие требованиям

| Требование (Builder claim / контракт) | Проверка | Итог |
|---|---|---|
| Решение тика зависит от измеренного лага | `semantic_backlog()` → `lag_ready_rows` из `rows_by_chat` + текущий backoff; проба p4: два подряд прохода, курсор 50→100 | OK |
| Истёкший `retry_at` реально даёт проход | проба p1/p3: `reason=retry_due`, тик `completed`, курсор двигается; база на том же payload: `not_due` | OK |
| Пустой/нулевой лаг → `not_due`, без busy-loop | проба p3 (тик2 `no_lag`), p2/p5 (`deferred`, 0 LLM-вызовов); `_prune_stale_semantic_retries` убирает запись без работы | OK |
| Наблюдаемость статуса и причины | одна INFO-строка на тик: `status=not_due|disabled|running|due|error` + `reason` + числа; проверено пробами и тестом d | OK |
| Нет новых таблиц/флагов/планировщиков/DDL | `git diff --name-only` = 3 файла; grep по diff: нет `CREATE/ALTER/ADD COLUMN`, нет новых `hot.get/_hot_int` | OK |
| Пределы прохода не изменены | в diff не тронуты `semantic_drain_limits`/`semantic_batch_rows_max`/`semantic_batches_per_run`/`semantic_run_budget_seconds`, fresh/tail полосы, типизированная обрезка, durable retry | OK |
| Legacy-payload (production 2.58.244) | проба p1: `reason=retry_due`, `rows=2 030 824`, тик `completed`, payload пересчитан (`rows_by_chat`), лог `status=due reason=retry_due … retry_due=1` | OK |
| EXP-E-TRUNC-01 не затронут | `tests/test_exp_e_trunc_lag_amendment.py` в фокусной регрессии проходит; константы обрезки/бюджета не менялись | OK |

## 3. Точные команды и результаты

```powershell
# кандидат, новые тесты
python -m pytest tests/test_exp_e_lag_scheduling.py -p no:cacheprovider -q
# -> 5 passed  (4.14 s; после восстановления мутаций повторно 5 passed, 3.52 s)

# базовый RED: исходник сервиса из 5621bda8d, тест-файл кандидата на месте
git checkout 5621bda8d -- services/mca_experience_jobs.py
python -m pytest tests/test_exp_e_lag_scheduling.py -p no:cacheprovider -q
# -> 5 failed:
#    test_a: AssertionError: assert 0 > 0 (rows)
#    test_b: KeyError: 'retry_due_chats'
#    test_c: KeyError: 'reason'
#    test_d: AssertionError: assert 'status=not_due' in ''
#    test_e: KeyError: 'reason'
git checkout HEAD -- services/mca_experience_jobs.py   # чисто, HEAD 70044b58e

# фокусная регрессия (21 файл, состав как в evidence Builder'а)
python -m pytest tests/test_exp_e_lag_scheduling.py tests/test_exp_e_trunc_lag_amendment.py \
  tests/test_sxr_i2_fresh_stream_drain.py tests/test_sxr_i3_lesson_effects.py \
  tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py tests/test_asap8_v63_b02_semantic_experience.py \
  tests/test_asap8_v6_d05_experience.py tests/test_mca16_experience_block_{a,b,c,d,e,f}_round1039.py \
  tests/test_mca16_experience_stale_recheck_hotfix.py tests/test_evol020_experience_pipeline.py \
  tests/test_lesson_strategy_contract.py tests/test_memory_maintenance.py tests/test_p0_scheduler_loop.py \
  tests/test_scheduler.py tests/test_summary_scheduler.py tests/test_webapp_memory_overview_api.py -q
# -> 302 passed, 1 failed, 3 warnings in 60.64s

# тот же единственный fail на БАЗЕ (проверено отдельно)
git checkout 5621bda8d -- services/mca_experience_jobs.py
python -m pytest "tests/test_mca16_experience_block_d_round1039.py::test_deep_sleep_not_mixed_with_lessons" -q
# -> 1 failed: assert 'graph_facts' not in '"""MCA-16 ...' (идентичный assert)
git checkout HEAD -- services/mca_experience_jobs.py

# rebuild/embed подмножество
python -m pytest tests/test_memory_rebuild_round1021.py tests/test_mca04b_dossier_rebuild_round1027.py \
  tests/test_dossier_rebuild_round1022.py tests/test_asap8_f8_embeddings.py tests/test_p0_embed_503_failover.py -q
# -> 150 passed in 19.27s

python -m py_compile services/mca_experience_jobs.py services/memory_maintenance.py tests/test_exp_e_lag_scheduling.py  # exit 0
git diff --check 5621bda8d..70044b58e   # exit 0
git status --porcelain                 # пусто; HEAD 70044b58e
```

## 4. Мутации (все убиты, восстановление точное)

| # | Мутация | Результат | Вердикт |
|---|---|---|---|
| M1 | `lag_ready_rows/lag_ready_chats := 0` (due-гейт игнорирует измеренный лаг) | 2 failed: `a`, `d` | KILLED |
| M2 | `retry_due := 0` (истёкший `retry_at` снова не готовность) | 3 failed: `b`, `d`, `e` | KILLED |
| M3 | `_log_tick_decision()` — ранний `return` (статус не пишется) | 1 failed: `d` | KILLED |

После каждой мутации: `git checkout HEAD -- services/mca_experience_jobs.py`, `git status --porcelain` пусто,
HEAD `70044b58e`, новые тесты 5 passed.

## 5. Независимые пробы (временные БД, `WorkspaceData/runs/.../probe-…`)

Пробы запускались с исходником кандидата; p1–p3 дополнительно с исходником базы (тот же скрипт, реальный `DatabaseService`).

**p1 — production-shape без `rows_by_chat`** (лаг `rows=2 030 824`, `actionable_rows=0`, `pending={}`,
retry-запись с `retry_at` в прошлом, fresh-полоса как в замере):

- кандидат: `backlog.reason=retry_due`, `backlog.rows=2 030 824`, тик `completed`, main-курсор `0→120`,
  после прохода `semantic_retry={}`, `rows_by_chat` пересчитан; лог:
  `status=due | reason=retry_due | rows=2030824 lag_rows=2030824 lag_ready_rows=2030824 retry_due=1`.
- база на том же payload: `backlog_keys=[chats, rows]`, `rows=0`, тик `not_due`, лог отсутствует, курсор `0`.
  → живой дефект воспроизведён поведенчески, а не только `KeyError` нового ключа.

**p2 — legacy + будущий `retry_at`**: `rows=0`, `reason=deferred`, `next_retry_at` = будущий, тик `not_due`, 0 LLM.
Лог: `status=not_due | reason=deferred | … lag_ready_rows=0 next_retry_at=<future>`.

**p3 — истёкший retry без оставшейся работы**: тик1 `reason=retry_due` → `completed`, `semantic_retry={}`,
тик2 `not_due`, `reason=no_lag`, LLM-вызовов 0 → уборка работает, busy-loop нет.

**p4 — `rows_by_chat` + остаточный лаг**: 300 строк, курсор после прохода 50, следующий backlog
`ready=250`, второй проход `completed`, курсор 100 → планирование продолжается, пока лаг > 0 (bounded-порции).

**p5 — `rows_by_chat` + будущий retry**: `rows=0`, `reason=deferred`, тик `not_due`, 0 LLM.

Ограничение честности: production-БД не копировалась; форма payload (поля/значения `semantic_lag.rows`,
`actionable_rows`, `semantic_pending={}`, retry-запись, `semantic_fresh`) реконструирована из
`lag-live-check-2026-11-25.md` §1/§3; сообщения/курсоры в пробе синтетические.

## 6. Находки

Блокирующих нет: контракт выполнен, регрессий не найдено, production-shape действительно ставит проход,
новых DDL/флагов/планировщиков нет, security/data-риска не обнаружено.

- **EXP-E-LAG-01-N1 (nonblocking, evidence-точность).** `sched-fix-2026-11-25.md` §3 указывает для (a) и (b)
  «FAIL (`not_due`)». Фактически на базе (a) падает на `assert backlog["rows"] > 0` (0 > 0), а (b) — на
  `KeyError: 'retry_due_chats'` (новый ключ читается раньше поведенческой проверки); до проверки статуса тика
  выполнение не доходит. Тесты дискриминирующие (мутации M1/M2 это подтверждают), а поведение базы
  (`semantic_backlog → {rows:0}`, тик `not_due`) подтверждено моей пробой p1. Правка: привести формулировку RED
  к фактическим assert'ам либо читать новые ключи через `.get(..., 0)`, чтобы (a)/(b) падали на поведении.
- **EXP-E-LAG-01-N2 (nonblocking, покрытие).** Нет теста на legacy-ветку (`rows_by_chat` отсутствует) —
  именно первый тик после выката на 2.58.244. Ветка проверена моей пробой p1 и работает; желателен регрессионный
  тест на `legacy_retry_due` / `legacy_actionable` / `deferred`, чтобы фикс не откатился молча.
- **EXP-E-LAG-01-N3 (backlog, наблюдаемость).** `semantic_backlog()` (1506–1507) глотает ошибку чтения очереди
  и возвращает `reason="no_data"`; тик пишет `not_due`, а не `error`. Это pre-existing fail-open, но в новом
  контракте наблюдаемости честнее `reason="read_error"` и статус `error` (правка: различать «нет строки» и
  «ошибка чтения» в `semantic_backlog`, тик уже умеет логировать `error`).
- **EXP-E-LAG-01-N4 (backlog, устойчивость retry-карты).** `retry_due_chats` считает все записи, а
  `_prune_stale_semantic_retries()` пропускает нечисловые ключи (`continue`), поэтому повреждённый ключ
  планировал бы дешёвый проход каждый тик; `semantic_progress_snapshot()` при не-dict значении бросает
  `AttributeError` (это pre-existing). Нормальный код пишет только `str(int(chat_id))`. Правка: валидировать
  ключи/значения retry в `_normalize_semantic_state()` и удалять невалидные при prune.
- **PRE-EXISTING-BLOCK-D-TEST (backlog).** `tests/test_mca16_experience_block_d_round1039.py::test_deep_sleep_not_mixed_with_lessons`
  падает идентично на базе (`assert "graph_facts" not in ...`, строка есть в docstring уже в `5621bda8d`);
  к кандидату не относится, вне scope.

## 7. Границы вердикта

- Вердикт покрывает REVIEW-уровень (реализация + тесты + детерминированные пробы) для `EXP-E-LAG-01`;
  `EXP-E-TRUNC-01` не изменён и покрыт регрессией.
- Живой эффект (падение лага между снимками, throughput > притока, отсутствие `not_due`-сталлов > 1 ч)
  **не доказан** этим ревью и остаётся обязательной post-deploy проверкой DevOps (≥24 ч после выката) —
  это не блокер данного кандидата, а отдельный gate этапа deploy/VERIFIED.
- Production не деплоился, не рестартовался, не копировался; других worktree/фич не затрагивал.
  Временный прогон-юнит `probe-29a3a5bd8f` закрывается через существующий `workflow_housekeeping.py`.
