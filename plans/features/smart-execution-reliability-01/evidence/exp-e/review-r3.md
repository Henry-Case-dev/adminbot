# EXP-E-TRUNC / EXP-E-LAG: точечное ре-ревью R3 (B02, кандидат `066909923`)

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "review_id": "EXP-E-R3",
  "reviewed_tip": "066909923b1366e84e544b3aa5dfb3c7eb8fa18a",
  "fix_commit": "161a1705973bf6b5f31001b57a9a2728300f5945",
  "previous_reviewed": "1df6fff1668882af187e0564c64d159498b56235",
  "base": "56e2450d2c02e3d8ac595b9a412a121127f57b57",
  "base_version": "2.58.234",
  "branch": "fix/exp-e-trunc-lag",
  "remote_matches_local": true,
  "merge_base_equals_base": true,
  "diff_files": 7,
  "diff_code": "+48/-1",
  "requirements": {
    "EXP-E-TRUNC-01": "CLOSED_REVIEW",
    "EXP-E-LAG-01": "CLOSED_REVIEW_RFL",
    "EXP-E-DOD-B-01": "REVIEW_RFL_PRODUCTION_LAG_NOT_MEASURED",
    "EXP-E-AMEND-STAMP-01": "PASS"
  },
  "closed_findings": ["EXP-E-R1-B01", "EXP-E-R1-N01", "EXP-E-R2-B02"],
  "blockers": [],
  "non_blocking": ["EXP-E-R3-N01", "EXP-E-R3-N02"],
  "carried_r1_nonblocking": ["EXP-E-R1-N02", "EXP-E-R1-N03", "EXP-E-R1-N04", "EXP-E-R1-N05", "EXP-E-R1-N06", "EXP-E-R1-N07"],
  "tests": {
    "new_13": "13 passed",
    "related_18_files": "322 passed, 1 deselected, 1 warning",
    "red_on_1df6fff16": "2 failed, 11 passed (both new B02 tests fail)",
    "py_compile": "exit 0",
    "git_diff_check": "exit 0",
    "plan_gate": "stage=plan inventory=15 manual=2 scoped=0 errors=0",
    "pre_existing_failure": "test_deep_sleep_not_mixed_with_lessons untouched, fails identically at base"
  },
  "independent_challenge": {
    "inherit_fresh_fields": "PASS (row_limit=5, attempts=4, retry_at, reason preserved; tail byte-identical)",
    "normalize_keeps_attempts_reason": "PASS",
    "jobs_50_25_13_7": "PASS (windows 50->25->13->7; attempts 1->2->3 then cleared; cursor 6000->6007 only on valid content)",
    "restart_between_jobs": "PASS (DB reopened before each of 5 jobs)",
    "no_resend_after_success": "PASS (next window starts at 6008; 6001..6007 not re-sent)",
    "tail_untouched": "PASS (seeded tail retry byte-identical after every job)",
    "merge": "PASS (main=boundary-1 merges lane, tail retry untouched)"
  },
  "release_2_58_235_approved_for_preparation": true,
  "production_lag_verified": false,
  "deploy_ssh_llm_prod": "not performed",
  "progress_scope_or_workflow_state_changed": false
}
```

## 1. Кандидат и scope

- Ветка `fix/exp-e-trunc-lag`, tip `066909923` (evidence), fix `161a17059`, родитель ревью `1df6fff16`, база `56e2450d2`. Merge-base = база; worktree чист; `origin/fix/exp-e-trunc-lag` = tip.
- Diff `1df6fff16..066909923`: 7 файлов, +315/-16; код `services/mca_experience_jobs.py` **+48/-1**, тесты +137, evidence. Нет DDL/ACL/UI/embedding, нет `progress_scope.json`/`workflow_state.md`, нет нового job/очереди. `git diff --check` чист.
- Кодовый diff - только два места: (1) `_normalize_semantic_state` теперь сохраняет `attempts`/`reason` fresh-полосы; (2) `_inherit_cursor` для fresh-полосы мержит `attempts`/`retry_at`/`row_limit`/`reason`. B01/N01-код (`respect_retry=False`, tail-only `_clear_semantic_retry`) и остальной E-TRUNC/E-LAG не менялись.

## 2. B02: ЗАКРЫТ

Механика: `_defer_semantic_fresh_lane` (3019) пишет backoff в `semantic_fresh[chat]`; `_inherit_cursor` (fresh-блок с 1764, B02-мерж с 1788) переносит `attempts=max`, `retry_at=max`, `row_limit=min(положительных)`, `reason`; `_normalize_semantic_state` (1633+) больше не теряет `attempts`/`reason`. Успех по-прежнему снимает только fresh-ключи (`_book_semantic_fresh_window`), tail `semantic_retry` отдельно.

Инструментальный прогон (fake LLM + SQLite, 6000 старых строк, 50 новых 6001..6050, fresh-полоса, LLM обрезает fresh-окна >= 10 строк, БД переоткрывается перед каждым job, tail retry засеян и должен остаться байт-в-байт):

| Job | Fresh-окно (ids) | Строк/вызов | attempts | row_limit после | fresh cursor | main cursor | tail |
|---|---|---|---|---|---|---|---|
| 1 | 6001..6050 | 50,50,50 | 1 | 25 | 6000 | 1050 | без изменений |
| 2 | 6001..6025 | 25,25,25 | 2 | 13 | 6000 | 1050 | без изменений |
| 3 | 6001..6013 | 13,13,13 | 3 | 7 | 6000 | 1050 | без изменений |
| 4 | 6001..6007 | 7 (успех) | - (снято) | - | 6007 | 1050 | без изменений |
| 5 | 6008..6050 | 43,43,43 | 1 | 22 | 6007 | 1050 | без изменений |

То есть окно уменьшается и применяется между job'ами именно в таком размере, `attempts` растет, fresh-курсор стоит на отказах и двигается только валидным контентом, после успеха следующее окно начинается с 6008 (6001..6007 не переотправлены), restart между job'ами состояние сохраняет, tail retry не затронут.

Юнит-проверки на том же tip: `_normalize_semantic_state` сохраняет `{boundary=6000, cursor=6010, row_limit=5, retry_at=12345, attempts=4, reason=truncated_reasoning}`; `_merge_semantic_fresh_lane` при `main=5999` (boundary-1) дает `merged_to=6010`, полоса удалена, tail `{row_limit=25,attempts=2,retry_at=999,reason}` не изменен.

RED на `1df6fff16` воспроизведен: оба новых теста падают (`KeyError: 'row_limit'` и `[50,50,50]` вместо 25), 11 старых проходят.

## 3. Изоляция полос и совместимость

- Tail `semantic_retry[chat]` и fresh `semantic_fresh[chat]` - разные словари; повторяющиеся имена полей (`attempts/retry_at/row_limit/reason`) в них не являются общим состоянием. Во всех 5 job'ах засеянный tail retry остался байт-в-байт, fresh-мерж его не касается.
- Успешный fresh-батч снимает только fresh-ключи (job 4: остались `boundary`/`cursor`), tail не тронут.
- Tail-успех по-прежнему очищает только `semantic_retry` (B01-фикс не менялся); merge полосы в main-курсор не задевает tail.
- B01/N01-поведение не регрессировало: `respect_retry=False` для fresh и tail-only clear на месте (diff их не трогает), тесты B01/N01 в наборе проходят.
## 4. Проверки (мой прогон, tip `066909923`)

| Проверка | Команда | Результат |
|---|---|---|
| Новый набор | `pytest tests/test_exp_e_trunc_lag_amendment.py -q` | 13 passed in 13.26s |
| Релевантный superset (18 файлов) | `pytest <SXR-I2, semantic checkpoint, B02, D05, blocks A-F, stale recheck, M2 consumers, humor, lesson strategy, evol020, mca05, amendment> -q -k "not deep_sleep_not_mixed_with_lessons"` | 322 passed, 1 deselected, 1 warning in 81.12s |
| RED на `1df6fff16` | новые тесты против старого модуля (temp conftest, репозиторий не менялся) | 2 failed, 11 passed |
| Синтаксис | `python -m py_compile services/mca_experience_jobs.py tests/...` | exit 0 |
| Diff | `git diff --check 1df6fff16..066909923` | exit 0 |
| Plan gate | `requirements_gate.py check --map <amendment map> --stage plan` | `stage=plan inventory=15 manual=2 scoped=0 errors=0` |
| Pre-existing | `test_deep_sleep_not_mixed_with_lessons` | файл не менялся, падает идентично базе (deselected в наборе) |

Ассерты новых тестов реальные: точные размеры окон (50/25/13/7), `attempts`, `row_limit`, неизменность cursor на отказах, отсутствие повторной отправки 6001..6007, продолжение с 6008, сохранение tail-состояния; не тавтологии и не моки заместо поведения.

## 5. Non-blocking

- **EXP-E-R3-N01**: `tests.json` в секции `review_fixes.diff` все еще содержит старые B01-числа (`services/mca_experience_jobs.py: +21/-6`, тесты `+173`), а `review-fixes-b02.md` указывает `+39/-1`; фактический numstat B02 - **+48/-1** (общий diff +315/-16 верен). Документация, не код.
- **EXP-E-R3-N02**: в `tests.md` сохраняется дублирующая нумерация пунктов ("3." встречается дважды после вставок). Косметика.
- Carried from r1 без изменений: `EXP-E-R1-N02` (мертвый `SEMANTIC_FRESH_LANE_EVERY_BATCHES`), `N03` (счетчик merge), `N04` (разрыв id), `N05` (archive retry pre-existing), `N06` (попытки 2/3 с одним потолком), `N07` (capability primary модели при fallback). В этом раунде не перепроверялись.

## 6. RFL и ограничения

- Реальный production-спад lag/throughput не измерен: деплой в рамках ревью не выполнялся. После выката нужен честный замер (`REVIEW`/RFL, не `VERIFIED`).
- Реакция реальной модели на 4608/8192 и на уменьшенные окна не проверялась (LLM/прод запрещены).
- Archive re-anchor для чата без `archive_start` намеренно не выполнен (owner допускает).
- B02 подтвержден детерминированным harness; реальная частота fresh-окон >= 50 строк в проде не измерялась.
- Deploy/SSH/LLM/prod не выполнялись, production-записей нет.

## 7. Итог

B02 закрыт: fresh-полоса наследует `row_limit/attempts/retry_at/reason` между job'ами, окно уменьшается и применяется (50->25->13->7), `attempts` растет, курсор двигается только валидным контентом, повторной отправки нет, restart сохраняет состояние, tail не затронут. B01/N01 остаются закрытыми, регрессий нет, scope чист, RED->GREEN честный. Кандидат `066909923` **одобрен для подготовки релиза 2.58.235**; финальный `VERIFIED` по E-LAG/DOD-B требует post-deploy замера production-lag и остается RFL.