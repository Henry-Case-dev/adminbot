# M5A - независимое re-review 3 REVIEW строк (review-r2)

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only re-review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет SSH, production, deploy, LLM и заявления VERIFIED вне этого артефакта. Временные base/mutation worktrees удалены.

```json
{
  "review": "M5A 3 REVIEW rows re-review",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "tip": "19a4fabbcd4fa4a8c7b25fa746f220ab51a42811",
  "code": "0907dbae615ecb4796ed716c1b07f9dbc00eb33f",
  "base": "f4040266013bb19374c24c39ed001ba1ccb815f4",
  "branch": "fix/m5a-review-rows-2.58.237",
  "trees": {
    "tip": "c78d5b479c6f19b8ef57cda7aa5ae192d4a385ce",
    "code": "958ffc18b8571113f02a158f88e283df42912379",
    "base": "52fa9f0b755a0391d107a3d7737a4c26e92b6a9c"
  },
  "scope": {
    "files": 6,
    "api_added": 14,
    "tests_added": 125,
    "evidence_added": 181,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "mca_experience_jobs_changed": false,
    "m5b_or_e_trunc_e_lag_changed": false
  },
  "rows": {
    "VERIFIED": [
      "MAC-S7-392",
      "MAC-S15-06",
      "MAC-S7-LIMIT-01"
    ],
    "PENDING": [
      "MAC-M5-01"
    ]
  },
  "tests": {
    "m5a": "24 passed",
    "focused": "318 passed, 1 deselected on my 20-file set; 377 passed, 1 deselected on 23-file set (Builder 356 - different selection)",
    "red_api": "KeyError stage_status on base f40402660",
    "red_rows_2_3": "S15-06 and LIMIT tests pass on base (evidence gaps, product behavior already correct)",
    "mutations": "M1-M4 killed independently",
    "py_compile": 0,
    "diff_check": 0,
    "plan_gate": "inventory=279 manual=102 scoped=0 errors=0",
    "pre_existing": "deep_sleep_not_mixed_with_lessons unchanged/fails; deselected in focused suite"
  },
  "mutations": {
    "M1": "hardcoded completed -> API test fails assert 'completed' == 'unavailable'",
    "M2": "cursor set to 3 on llm=None -> test_h/S15-06 fail assert 3 == 0",
    "M3": "observation source_kind participant_correction -> proposed == 1 fails",
    "M4": "observation signal kind strategy_success -> durable kinds assert fails"
  },
  "blocking": [],
  "nonblocking": [
    "M5A-R2-01",
    "M5A-R2-02",
    "M5A-R2-03",
    "M5A-R2-04"
  ],
  "release": {
    "version": "2.58.238",
    "combined_with_m5b": "include when M5B is ready; do not wait for M5B to verify these 3 rows and do not duplicate the release train; if M5B slips, this API-only change can be the 2.58.238 content",
    "deployed": false
  },
  "rfl": [
    "MAC-M5-01 PENDING (M5B/M5C), not touched",
    "2.58.238 assembly/deploy/delta review not performed",
    "pre-existing deep_sleep failure unchanged",
    "production lag/model 8192, exact worker_lost trigger, archive re-anchor (from 2.58.237 release)",
    "no owner QA"
  ],
  "next_action": "PM/Orchestrator bind 3 rows VERIFIED to 19a4fabbc/0907dbae6; include in the 2.58.238 train with M5B when ready, without waiting/duplicating; Reviewer does not deploy."
}
```

## 1. Scope и diff

| Проверка | Команда | Результат |
|---|---|---|
| Кандидат | `git show -s --format='%H %P %T' 19a4fabbc` | tip `19a4fabbc`, parent `0907dbae6`, tree `c78d5b47...` |
| Код | `git show -s --format='%H %P %T' 0907dbae6` | code `0907dbae6`, parent/base `f40402660`, tree `958ffc18...` |
| База | `git show -s --format='%H %P %T' f40402660` | 2.58.237, tree `52fa9f0b...` |
| Diff | `git diff --name-status f40402660..19a4fabbc` | 6 файлов: API +14, tests +125, 4 evidence; все additions |
| Запрещённые файлы | name-only/grep | `mca_experience_jobs.py`, M5B/E-TRUNC/E-LAG, ACL/UI/embedding/DDL отсутствуют |
| Гигиена | `git diff --check` | exit 0 |
| Компиляция | `python -m py_compile` | 0 |

`services/experience_diagnostics.py` - read-only API-витрина (`_learning_analytics`); поведение обучения/гейтов/порогов не менялось. `services/mca_experience_jobs.py` не тронут; E-TRUNC/E-LAG и M5B-файлы не тронуты. M5A tests/evidence - только этот срез.

## 2. MAC-S7-392 - API-телеметрия

Код (`_learning_analytics`, +14 строк):

- `run_counters = payload.get("counters")` - counters того же последнего `experience.review` job'а;
- `fresh_lag.stage_status` <- `semantic_progress.stage_status`; отсутствие снимка -> `"unknown"` (не `completed`);
- `fresh_lag.partial` <- `semantic_progress.partial`;
- `fresh_lag.partial_reasons` <- список кодов причин;
- `fresh_lag.semantic_batches_run` <- `counters.semantic_batches_run`.

Проверено тестом `test_api_learning_analytics_exposes_semantic_stage`: `llm=None` -> `stage_status="unavailable"`, `partial=True`, `llm_unavailable` в причинах, `semantic_batches_run=0`; после LLM -> `completed`, `partial=False`, причины пусты, `semantic_batches_run>=1`. Значения читаются из durable payload того же job'а; API не подставляет `completed` и не отдаёт содержимое сообщений. RED на base `f40402660`: `KeyError: 'stage_status'`. Мутация M1 (жёсткий `completed`) убита: `assert 'completed' == 'unavailable'`.

**M5A-R2-01 (nonblocking, low):** для legacy payload без `semantic_progress` API отдаёт `stage_status="unknown"` (честно), но `partial=False`/`semantic_batches_run=0` - это default отсутствующих данных, а не факт. Для текущего durable payload поля читаются реально; тест покрывает unavailable/completed. Не блокирует.

## 3. MAC-S15-06 - 3 verified кандидата + LLM unavailable

Новый тест `test_s15_06_three_verified_candidates_stall_then_resume` (реальные SQL-строки, реальный `tick_experience_review`):

1. 3 реплики, 3 РАЗНЫХ preference-ключа (`reply_length.short`, `tone.casual`, `format.no_tables`); detector=0.
2. `llm=None`: job `completed`, `semantic_llm_unavailable=1`, `semantic_selected=0`, cursor `.get(...,0)==0`, `semantic_progress.backlog_rows=0`, `semantic_stage_status="unavailable"`, `semantic_partial=True`, причина `llm_unavailable`, `mca_experience_feedback` пуст.
3. LLM появился: `semantic_selected=3`, `semantic_candidates=3`, cursor = id последней реплики, `stage_status="completed"`, 3 durable feedback с ожидаемыми токенами, 3 активных `social_preference` урока.
4. Повторный проход: cursor не откатывается, `semantic_selected=0`, `semantic_duplicates=0`, по-прежнему 3 feedback/3 урока.

Мутация M2 (при `llm is None` cursor ставится на 3) убита: `test_h`/S15-06 падают `assert 3 == 0`. Тест не тавтологичен: проходит через реальный job/feedback/lesson путь, а не проверяет `_FakeLLM` напрямую.

## 4. MAC-S7-LIMIT-01 - durable hypotheses

Тест `test_strategy_success_topic_pattern_not_promoted_to_lessons` дополнен прямыми durable-проверками:

- ровно 2 строки `mca_experience_feedback`, `source_kind='llm_hypothesis'`;
- `signal.kind` = `strategy_success` и `topic_pattern`;
- `signal.semantic is True`, `signal.class='observation'`;
- темы `weather`/`weekend`;
- `counters.proposed=0`, `mca_lessons` пуст.

Мутации M3 (observation пишется как `participant_correction`) и M4 (подмена `signal.kind` на `strategy_success`) убиты: M3 -> `proposed == 1`; M4 -> durable kinds assert. Проверка durable, не косвенная.

## 5. Тесты, RED, мутации

| Проверка | Команда | Результат |
|---|---|---|
| M5A | `pytest tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q` | **24 passed** (7.34s) |
| Focused 20 files | `pytest <20 experience/lesson/diagnostics files> -q -k "not deep_sleep_not_mixed_with_lessons"` | **318 passed, 1 deselected** |
| Focused 23 files | тот же набор + 3 pipeline/semantic files | **377 passed, 1 deselected** |
| Builder focused | `<20 related files>` | 356 passed, 1 deselected - другой выбор файлов, падений нет |
| RED API | candidate test file против base `f40402660` | **1 failed**: `KeyError: 'stage_status'`; S15-06/LIMIT на base passed |
| M1 | `fresh_lag.stage_status="completed"` | KILLED: API test `assert 'completed' == 'unavailable'` |
| M2 | cursor=3 при `llm=None` | KILLED: `test_h`/S15-06 `assert 3 == 0` |
| M3 | observation -> `participant_correction` | KILLED: `proposed == 1` |
| M4 | observation signal kind -> `strategy_success` | KILLED: durable kinds assert |
| py_compile | product+test | 0 |
| diff check | `git diff --check` | 0 |
| plan gate | `requirements_gate.py check --stage plan` | `inventory=279 manual=102 scoped=0 errors=0` |
| pre-existing | `test_deep_sleep_not_mixed_with_lessons` | fails; файл/код не менялись; deselected в focused suite; Builder воспроизвёл на base |

RED/mutation выполнялись в отдельных временных worktree; после проверки продуктовые файлы восстановлены, worktree удалены, housekeeping unit закрыт. Кандидатный worktree не изменялся.

## 6. Вердикт и строки

- **`APPROVED_FOR_RELEASE_PREPARATION`.** Блокирующих дефектов нет.
- **`MAC-S7-392` -> VERIFIED:** API `fresh_lag` отдаёт `stage_status/partial/partial_reasons/semantic_batches_run` из durable payload/counters; RED на base, M1 убита, тест дискриминирует unavailable/completed.
- **`MAC-S15-06` -> VERIFIED:** 3 разных preference-кандидата; cursor stall при `llm=None`; resume 3 feedback/3 активных урока; повтор без дублей; M2 убита.
- **`MAC-S7-LIMIT-01` -> VERIFIED:** 2 durable `llm_hypothesis` строки, kinds `strategy_success`/`topic_pattern`, `class=observation`, темы, `proposed=0`, уроков нет; M3/M4 убиты.
- **`MAC-M5-01` -> PENDING:** M5B/M5C/native question не затрагивались.

**M5A-R2-02 (nonblocking):** Builder 356 focused tests; мой 20-file set дал 318, 23-file set - 377; падений нет, это разный выбор файлов.
**M5A-R2-03 (nonblocking):** pre-existing `deep_sleep_not_mixed_with_lessons` не связан с кандидатом; файл и `mca_experience_jobs.py` не менялись.
**M5A-R2-04 (release):** включать в **2.58.238**; если M5B готов - combined train, если нет - API-only content. Не ждать M5B для верификации 3 строк и не создавать дублирующий релизный поезд.

## 7. Release implication / RFL

- 2.58.238 ещё не собран/не выложен; этот артефакт - только review кандидата, не release evidence.
- 3 строки можно биндить как VERIFIED к `19a4fabbc`/`0907dbae6`; `MAC-M5-01` остаётся PENDING (M5B/M5C).
- RFL: 2.58.238 assembly/deploy/delta review; production lag/model 8192, exact `worker_lost` trigger, archive re-anchor (из 2.58.237); pre-existing deep_sleep; owner QA нет.
- Deploy/SSH/LLM/prod не выполнялись; DDL/ACL/UI/embedding нет; `progress_scope.json`/`workflow_state.md` не менялись.

## 8. Команды и evidence

```powershell
git diff --name-status f40402660..19a4fabbc
git diff --check f40402660..19a4fabbc
python -m pytest tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q
python -m pytest <20 focused files> -q -k "not deep_sleep_not_mixed_with_lessons"
python -m py_compile services/experience_diagnostics.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py
python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/mod-acl-ux-01/requirements-map.json --stage plan
```

- API sha256 `dede0969adbd58ce249fb814cc3f02dd039f1988b2efb9e980df674a8bca62bc`; test sha256 `2d6364cba8416697250719e26dd6eefdd0e5e749c3c42bc0be3787f7510358f0`; diff hash `ae14b13712be213b01cec165c54770c07d187bd3`.
- Evidence: `m5a-review-corrective-2.58.237.md` sha256 `4c45de011922fbba328f09a10d770d8b3f3acf5d9379df734fb488cb62cbee2d`; `mac-s7-392.md` `01dcbef588995e9f56b9e0f658a0fb4bc89364bd5c0634b6d2535b00775ed47c`; `mac-s15-06.md` `c64f7ad77a669827f55fc112993f3068668ea94e4ae344b456b5e0bed0f003ff`; `mac-s7-limit-01.md` `c976cb6f0245b5effdc84da7108df7ba5435f4ff3d18d67ee01570b36055ae3b`.
- Tip `19a4fabbcd4fa4a8c7b25fa746f220ab51a42811` (tree `c78d5b479c6f19b8ef57cda7aa5ae192d4a385ce`), code `0907dbae615ecb4796ed716c1b07f9dbc00eb33f` (tree `958ffc18b8571113f02a158f88e283df42912379`), base `f4040266013bb19374c24c39ed001ba1ccb815f4` (2.58.237, tree `52fa9f0b755a0391d107a3d7737a4c26e92b6a9c`).