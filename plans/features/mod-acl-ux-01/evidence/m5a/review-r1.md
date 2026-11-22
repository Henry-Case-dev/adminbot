# M5A (mod-acl-ux-01) - независимый review r1 кандидата d1315bf

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет SSH, production, deploy, LLM и заявления VERIFIED. Временные RED/mutation worktrees удалены, продуктовые файлы не изменены.

```json
{
  "review": "M5A EXP-FIX corrective on 2.58.236",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "reviewed_tip": "d1315bf8698afc526eab7699998894021fd2211b",
  "reviewed_code": "de6472e1fb442cc407674e18016d6a6a958433a2",
  "base": "e0cc932469e92fb0c79aa3ef4f7045e85257e695",
  "branch": "feat/m5a-exp-fix",
  "trees": {
    "tip": "e4c89fddeae77626f9a55a1f85d46c4abce1301d",
    "code": "47d69c230a2c01d8e6a4e89366440fb1b05f5e22",
    "base": "8f71bb96c313639e7fd914f7459670af2f9b6e8b"
  },
  "scope": {
    "files": 4,
    "service_added": 61,
    "test_added": 96,
    "evidence_added": 140,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "serialized": 0
  },
  "tests": {
    "m5a": "22 passed",
    "blocks_abc": "49 passed",
    "related": "297 passed, 1 deselected",
    "red_base": "2 failed: KeyError semantic_stage_status; AttributeError semantic_stage_report",
    "mutations": "2 killed: removed stage report -> test_h KeyError; removed NULL watermark advance -> assert 0 == 5"
  },
  "rows": {
    "VERIFIED": [
      "MAC-S0-12",
      "MAC-S7-390",
      "MAC-S7-391",
      "MAC-S7-393",
      "MAC-S7-394",
      "MAC-S15-1-03",
      "MAC-S15-1-04",
      "MAC-S15-1-05",
      "MAC-S7-BOUND-01",
      "MAC-S7-EDGE-01",
      "MAC-S7-PROOF-01"
    ],
    "REVIEW": [
      "MAC-S7-392",
      "MAC-S15-06",
      "MAC-S7-LIMIT-01"
    ],
    "PENDING": [
      "MAC-M5-01"
    ]
  },
  "blocking": [],
  "nonblocking": [
    "M5A-R1-01",
    "M5A-R1-02",
    "M5A-R1-03",
    "M5A-R1-04",
    "M5A-R1-05",
    "M5A-R1-06",
    "M5A-R1-07"
  ],
  "release": {
    "needed": true,
    "version": "2.58.237",
    "kind": "code-only",
    "deployed": false,
    "remaining_review_rows": [
      "MAC-S7-392",
      "MAC-S15-06",
      "MAC-S7-LIMIT-01"
    ]
  },
  "next_action": "PM/Orchestrator rebind map to 2.58.236/e0cc93246 and bind 11 VERIFIED rows to d1315bf/de6472e1f; keep 3 REVIEW rows and MAC-M5-01 PENDING. DevOps may assemble code-only 2.58.237; Reviewer does not deploy."
}
```

## 1. Точное дерево и scope

| Проверка | Команда | Результат |
|---|---|---|
| Кандидат | `git show -s --format='%H %P %T' d1315bf` | tip `d1315bf...`, parent `de6472e1f`, tree `e4c89fd...` |
| Код | `git show -s --format='%H %P %T' de6472e1f` | code `de6472e1f`, parent/base `e0cc93246`, tree `47d69c2...` |
| База | `git show -s --format='%H %P %T' e0cc93246` | 2.58.236, tree `8f71bb9...`, parent `ab66b66e7` |
| Дельта | `git diff --name-status e0cc93246..d1315bf` | 4 файла: service, tests, 2 evidence; все additions |
| Строки | `git diff --numstat` | service +61, tests +96, evidence +140; 0 deletions |
| DDL/ACL/UI/embedding | `git diff` grep + name-only | нет; только `services/mca_experience_jobs.py` |
| Serialized/map | `git diff --name-only` | `progress_scope.json`, `workflow_state.md`, `requirements-map.json`, DB отсутствуют |
| Гигиена | `git diff --check e0cc93246..d1315bf` | exit 0 |

E-TRUNC/E-LAG не переписаны: в service-diff нет изменений heartbeat/fencing, per-attempt counters, bounded retry, fresh lane или tail merge; добавлены только `semantic_stage_report` и три поля в `semantic_progress_snapshot` плюс один вызов в `_semantic_extract`. EXP-FIX-02/03 сохранены: существующие поля снимка не изменены, только добавлены новые; 49 block A/B/C и 297 related tests зелёные.

## 2. Код: `semantic_stage_report` и cursor

Проверено в `services/mca_experience_jobs.py` на кандидате:

- `semantic_stage_report(payload, counters)` (строка ~1205) читает только counters/payload, ничего не инкрементирует; возвращает `semantic_stage_status`, `semantic_partial`, `semantic_partial_reasons`.
- `completed` только при пустом `reasons`; `unavailable` при `reasons == ["llm_unavailable"]` и `semantic_selected == 0`; иначе `partial`.
- Причины: `llm_unavailable`, `discover_error`, `read_error`, `parse_invalid`, `write_failed`, `budget_exhausted`, `truncated` (только `semantic_truncated > semantic_truncated_recovered`), `deferred` (непустой `semantic_retry`).
- `semantic_progress_snapshot` (строка ~1331) отдаёт `stage_status`, `partial`, `partial_reasons`; старые поля не изменены.
- `_semantic_extract` в `finally` вызывает `payload.update(semantic_stage_report(...))`, затем `semantic_progress_snapshot`; вызывающий `_checkpoint` сохраняет payload durable (строка ~2111). При `llm=None` `_semantic_pass` возвращается до discovery, cursor не двигается; после появления LLM следующий job наследует durable cursor и догоняет.
- `_semantic_discover` для `chat_id is None` двигает `semantic_watermark` и делает `continue`; строка не застревает в голове окна.

**Неблокирующее замечание M5A-R1-01:** при комбинации `llm_unavailable` + `deferred` (или другой причины) и `semantic_selected == 0` код вернёт `partial`, а не `unavailable`, хотя docstring/evidence говорит "unavailable - LLM недоступен и ни одна строка не выбрана". Это не false `completed` (partial содержит `llm_unavailable`), но статус менее точный. Repro: `semantic_stage_report({SEMANTIC_RETRY_KEY: {"1": {"retry_at": 0}}}, {"semantic_llm_unavailable": 1, "semantic_selected": 0})` -> partial. Disposition: nonblocking; уточнить условие или docstring.

**Неблокирующее замечание M5A-R1-02:** `semantic_progress` (payload) содержит новые поля, но `services/experience_diagnostics.py::_learning_analytics` читает `semantic_progress` и отдаёт только `fresh_lag` (lag/pending/actionable/lag_seconds); `stage_status`/`partial`/`partial_reasons` в API не попадают. `semantic_batches_run` есть в `counters`, но не в снимке. Durable payload - источник телеметрии; API-витрина не показывает partial-отчёт без чтения сырого payload. Это причина оставить `MAC-S7-392` в REVIEW, не блокируя code-only release.

## 3. Тесты, RED, мутации

| Проверка | Команда | Результат |
|---|---|---|
| M5A | `pytest tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q` | **22 passed** (17.73s) |
| Block A/B/C | `pytest tests/test_mca16_experience_block_a/b/c_round1039.py -q` | **49 passed** (14.70s) |
| Related 18 files | `pytest <18 experience/semantic files> -q -k "not deep_sleep_not_mixed_with_lessons"` | **297 passed, 1 deselected** (49.19s) |
| RED на базе | candidate test file против `e0cc93246` (detached worktree) | **2 failed**: `KeyError: semantic_stage_status`; `AttributeError: module ... has no attribute semantic_stage_report` |
| Mutation 1 | удалить `payload.update(semantic_stage_report(...))` | **KILLED**: `test_h...` KeyError `semantic_stage_status` |
| Mutation 2 | удалить `payload[SEMANTIC_WATERMARK_KEY] = int(row["id"])` для `chat_id is None` | **KILLED**: `test_null_chat...` `assert 0 == 5` |

RED/mutation выполнялись в отдельных временных worktree; после проверки продуктовые файлы восстановлены, worktree удалены, housekeeping unit закрыт. Кандидатный worktree не изменялся.

**Замечание M5A-R1-06:** Builder заявляет 299 related tests; мой независимый 18-файловый набор дал 297 passed, 1 deselected. Наборы файлов различаются; падений нет, поэтому это не дефект, а расхождение выбора тестов.

## 4. По-строчный леджер (15 строк)

| Строка | Рекомендация | Доказательство | Почему |
|---|---|---|---|
| `MAC-S0-12` | **VERIFIED** | diff scope, §1; 4 файла, только targeted | Нет multi-day research/переписывания; process-строка подтверждена |
| `MAC-S7-390` | **VERIFIED** | diff only additions; EXP-FIX-01..07/09/10 tests | Баг не переписан; deployed-base сверен, правки адресные |
| `MAC-S7-391` | **VERIFIED** | 22 M5A tests: a-j + c2 + exp01/02/07/09/10/10b | 10 сценариев a-j на реальных SQL/прогрессе |
| `MAC-S7-392` | **REVIEW** | `semantic_stage_report` + snapshot fields; API gap | Payload/durable telemetry есть; API `learning_analytics` не отдаёт новые поля; `semantic_batches_run` не в снимке |
| `MAC-S7-393` | **VERIFIED** | diff no threshold/backfill; block A assert `lesson_min_independent_episodes() == 3` | Порог не менялся, proposed/activated не поднимались, backfill нет |
| `MAC-S7-394` | **VERIFIED** | `test_i`, `test_exp10`, `test_exp10b` | Bounded backpressure/fairness, no loss, no tight loop |
| `MAC-S15-06` | **REVIEW** | `test_h`: cursor 0, resume; 1 detector-detected | Core cursor stall/resume доказан; точные "3 verified candidates" не воспроизведены |
| `MAC-S15-1-03` | **VERIFIED** | `test_h` + `test_semantic_stage_report...` | completed job != full training; unavailable/partial; cursor не двигается |
| `MAC-S15-1-04` | **VERIFIED** | block C `test_generalization_requires_local_threshold_episodes` | e1 -> fail; e1/e1/e1 -> fail; e1/e2 -> pass |
| `MAC-S15-1-05` | **VERIFIED** | `test_exp10` (cap 2, restart), `test_exp10b` (80 chats) | Eventual processing, no loss, no duplicates |
| `MAC-S7-BOUND-01` | **VERIFIED** | diff scope, §1 | Проверка не превратилась в переисследование архитектуры |
| `MAC-S7-LIMIT-01` | **REVIEW** | `test_strategy_success...`: proposed=0, lessons=0 | Нет прямого assert durable feedback/hypotheses; `semantic_candidates` косвенный |
| `MAC-S7-EDGE-01` | **VERIFIED** | NULL test; exp10/10b; exp09; test_h | NULL watermark, cap, distinct signals, LLM partial покрыты; NULL-ветка через focused fake DB |
| `MAC-S7-PROOF-01` | **VERIFIED** | `test_i` (two passes), `test_a` (two jobs) | Два batch/job, checkpoint/cursor корректны |
| `MAC-M5-01` | **PENDING** | blocked by M5B (`MAC-EXP-08`) + M5C/native question | M5A-часть не выдаётся за полный M5 |

## 5. Findings

- **M5A-R1-01 (nonblocking, low):** edge case `llm_unavailable + deferred` + `selected=0` -> `partial` instead of `unavailable`; not a false completed. Repro above. Disposition: clarify condition/docstring; no release block.
- **M5A-R1-02 (nonblocking, medium):** `MAC-S7-392` API telemetry gap. `semantic_progress` payload has `stage_status`/`partial`/`partial_reasons`, but `experience_diagnostics._learning_analytics.fresh_lag` does not expose them; `semantic_batches_run` is only in counters. Disposition: keep row REVIEW; add fields to the API or explicitly accept the durable payload as the telemetry source.
- **M5A-R1-03 (nonblocking, low):** `MAC-S15-06` test uses 1 detector-detected, not the acceptance's 3 verified candidates. Core cursor stall/resume is proven. Disposition: REVIEW; add the exact 3-candidate scenario if the PM requires it.
- **M5A-R1-04 (nonblocking, low):** `MAC-S7-LIMIT-01` test asserts `proposed=0`/`lessons=0`, but not durable `mca_experience_feedback`/hypotheses rows; `semantic_candidates >= 2` is indirect. Disposition: REVIEW; assert the durable rows.
- **M5A-R1-05 (nonblocking, info):** `test_null_chat...` uses a focused fake DB; the NULL branch is proven, but the real SQL path is not exercised by that test. Other edges use real DB. Disposition: note only.
- **M5A-R1-06 (nonblocking, process):** Builder's 299 related tests vs my 297 on an 18-file set; different selection, no failures. Not a defect.
- **M5A-R1-07 (handoff, PM/Orchestrator):** map top-level `candidate_commit`/`deployed_commit` still `56e2450d2` (2.58.234), not `e0cc93246` (2.58.236); expected per-row artifacts (`mac-s7-392.md` etc.) are not present, the combined `m5a-2.58.236.md`/rows JSON is the evidence. Reviewer does not edit the map.

**Blocking:** none for release preparation. The 3 REVIEW rows are evidence/telemetry gaps, not proven product regressions; `MAC-M5-01` is blocked by M5B/M5C/native question.

## 6. Release implication

- **Code-only 2.58.237 is needed** if the candidate is accepted for release: the new `semantic_stage_report` is a runtime service change (61 lines) on top of deployed 2.58.236 `e0cc93246`; no DDL, ACL, UI, embedding, queue, worker or serialized map change.
- The 11 VERIFIED rows are candidate-bound (`live_required=false`): they can be bound to `d1315bf`/`de6472e1f` without deploy. The 3 REVIEW rows remain REVIEW after the release; `MAC-M5-01` remains PENDING.
- The release does not start M5B (`MAC-EXP-08`) or M5C/native question; no owner QA, no deploy/SSH/LLM/prod in this review.
- If the PM wants all 14 non-M5 rows VERIFIED, the 3 gaps must close first: expose the stage fields in the diagnostics API (or accept the durable payload), add the 3-candidate LLM-unavailable scenario, and assert durable feedback/hypotheses for `strategy_success`/`topic_pattern`. These are evidence/API changes; the service code for the stage report itself is sound.

## 7. Honest boundaries

- M5A is a REVIEW increment, not a deploy and not a VERIFIED release. No production/live observation.
- `MAC-M5-01` is PENDING: M5B (`MAC-EXP-08`) and M5C/native question are not done.
- The 11 VERIFIED rows are candidate-bound test/diff evidence, not deployed-byte or production evidence.
- No M5B/M5C, no owner question, no deploy, no SSH, no LLM, no product/test/map edits.
- The candidate worktree was not modified; RED/mutation worktrees were temporary and removed; `git diff --check` clean.

## 8. Команды и evidence

```powershell
# candidate
cd C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\m5a-exp-fix-43c74e2f5b3a-ff29ddd1
python -m pytest tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q
python -m pytest tests/test_mca16_experience_block_a_round1039.py tests/test_mca16_experience_block_b_round1039.py tests/test_mca16_experience_block_c_round1039.py -q
python -m pytest <18 experience/semantic files> -q -k "not deep_sleep_not_mixed_with_lessons"
```

- Builder evidence: `plans/features/mod-acl-ux-01/evidence/m5a/m5a-2.58.236.md` (6073 B, sha256 `8a1dab88fd07ded7ae577bb3465110fa8b3f277d87034024d5ae910d09784d8b`), `m5a-2.58.236-rows.json` (2914 B, sha256 `67a31ef688d8068d896ab27a074be2499f7758c8da86380a7df1392876e7cca0`).
- Candidate service sha256 `3856351d41ff09b5439a0791fd60244e8c76b4eb4e22070186132d23497f292e`; test file sha256 `aacdba7ba7cdd264266bb624b302f341bbeb2786ed3a867bc24fdb7f8a53838e`; diff hash `d858b73a6353932b74e6d9356f08c927ac6e74a1`.
- Reviewed tip `d1315bf8698afc526eab7699998894021fd2211b` (tree `e4c89fddeae77626f9a55a1f85d46c4abce1301d`), code `de6472e1fb442cc407674e18016d6a6a958433a2` (tree `47d69c230a2c01d8e6a4e89366440fb1b05f5e22`), base `e0cc932469e92fb0c79aa3ef4f7045e85257e695` (2.58.236, tree `8f71bb96c313639e7fd914f7459670af2f9b6e8b`).