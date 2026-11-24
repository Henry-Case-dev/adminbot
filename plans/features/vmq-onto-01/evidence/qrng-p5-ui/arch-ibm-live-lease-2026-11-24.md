# QRNG P5A r8 — live lease / settlement amendment (Architect)

- Роль: Architect (narrow amendment), read-only product/tests; artifact — только этот файл в canonical planning master.
- Дата: 2026-11-24 13:00 +12:00.
- Reviewed: worktree `vmq-onto-01-3689dd92710d-b2ad4f66`, branch `fix/qrng-p5a-2026-11-24`, tip `100d997ad`, product `cc085f885`, test `c2b54a92d`, base `db8aacfaa`; clean.
- Sources: `arch-ibm-state-machine-2026-11-24.md` (`988e6af34`), `review-p5a-r7.md` (`ad6d37c45`), Arbiter `44579f5d3`. Rows `QAN-REC-IBM-01/02/03` = PENDING.
- No product edits, no tests edits, no deploy/SSH/LLM. Line numbers below are the actual tip `100d997ad`, not earlier review references.

## 0. JSON decision

```json
{
  "role": "Architect",
  "decision": "QRNG P5A r8 - live S2/S3 cursor policy and lease-before-config-quarantine",
  "verdict": "ARCHITECT_ADJUSTMENT_REQUIRED",
  "scope": "seam-only",
  "base": "db8aacfaa",
  "reviewed_tip": "100d997ad",
  "candidate_product": "cc085f885",
  "candidate_test": "c2b54a92d",
  "rows": {"QAN-REC-IBM-01": "PENDING", "QAN-REC-IBM-02": "PENDING", "QAN-REC-IBM-03": "PENDING"},
  "decisions": [
    {
      "id": "P5A-R1-F02#live-s3-transient",
      "status": "DECIDED",
      "rule": "After S2 evidence exists (cursor.job or cursor.submit_started_at), a live non-definitive failure of result/request/checkpoint/attach/cancel/generic kind is NOT a terminal settlement. The owner atomically parks its own running claim (interrupted + fencing_token+1), leaves payload.cursor untouched, and re-raises. Recovery alone resolves the row by job/tag within submit_bound/job_horizon.",
      "why": "Park keeps job/tag evidence and the slot fenced. It cannot lose a paid DONE result and cannot create a second paid submit for the same claim.",
      "supersedes": "The literal cursor_policy parameter in 988e6af34 section 6.1. Intent (S2/S3 keep) is preserved; the mechanism is existing _ibm_park_row, not a non-terminal mode of the terminal settlement function."
    },
    {
      "id": "P5A-R3-F01#live-config-quarantine",
      "status": "DECIDED",
      "rule": "A row is quarantined only after an atomic takeover succeeded. For a config_fp mismatch the recovery performs _takeover_ibm_row first; if it returns None (fresh-heartbeat running owner or lost CAS), recovery skips the row entirely - no quarantine, no token bump. Only a taken non-live row is passed to _quarantine_ibm_row.",
      "why": "_takeover_ibm_row is the existing atomic live/lease authority (running + heartbeat_at >= now - job_stale_seconds, token CAS). Reusing it before quarantine removes the quarantine-before-lease race without a new live predicate or a second owner registry.",
      "deposit_vs_isolation": "A live old-config owner may deposit with the fingerprint captured at its refill/claim (never current-at-deposit); the batch is old-fp and is not drawn under the new fp. If it fails transiently instead, it parks; recovery sees a non-live old-fp row and quarantines it (old credentials are gone, attach is not attempted). Accepted rotation loss of an old paid result, no config mix, no duplicate paid submit for that old config."
    }
  ],
  "live_cursor_policy": {
    "keep_predicate": "cursor.job non-empty OR cursor.submit_started_at present OR (IbmError.sent AND stage in {submit, checkpoint, result})",
    "keep_action": "park own running claim: status=interrupted, reason_code=code, fencing_token+1, payload.cursor unchanged (job/tag/state preserved); no finish, no cursor rewrite",
    "terminal_actions": ["IBM job_state failed|cancelled", "S2 positive-absent at/after submit_bound -> submit_uncertain (once)", "S3 known job at/after job_horizon -> failed/job_horizon_exceeded (once)", "pre-submit failure with no S2 evidence and sent=false", "non-live old-config row after takeover -> quarantine/config_changed", "completed with deposited batch, or recovery batch already exists (smoke: completed cursor, no deposit)"],
    "never_terminal": ["result read error after IBM DONE", "request timeout after S2 evidence", "local age >= job_max_age while IBM job still exists", "checkpoint failure after paid submit", "CancelledError after S2 evidence", "generic exception after deposit/submit evidence", "no_result after S2 evidence", "recovery tag/attach/result/DB-unknown transient"],
    "bounds": {
      "stale": "mca_gates.job_stale_seconds() default 60; only decides whether recovery may touch a row that did NOT park itself",
      "max_age": "service._ibm_job_max_age(), setting random.ibm.job_max_age_seconds default 3600",
      "submit_bound": "max(deadline_at, created_at + max_age, submit_started_at + max_age); S2/legacy without job only",
      "job_horizon": "max(deadline_at, created_at + 2*max_age, submitted_at|submit_started_at + 2*max_age); S3 known job only",
      "note": "Actual _ibm_job_horizon (6078-6089) is 2*max_age plus deadline; the 86400 wording in 988e6af34 is not implemented and is not introduced here"
    },
    "live_owner_duration": "The owner does not hold a running row for a fixed grace period on failure; it parks immediately. A crashed owner (no park) is protected by stale=60s before takeover."
  },
  "transitions": [
    {"from": "running + cursor S2 (submit_started_at/tag), token T", "event": "submit/checkpoint/request/cancel/generic non-definitive", "to": "interrupted, token T+1, cursor unchanged", "terminal": false},
    {"from": "interrupted + cursor S2 no job", "event": "recovery tag transient or positive-absent before bound", "to": "unchanged, token+1 only if takeover ran; slot held", "terminal": false},
    {"from": "interrupted + cursor S2 no job", "event": "positive-absent at/after submit_bound", "to": "failed/submit_uncertain, cursor failed + submit_uncertain=true, tag kept", "terminal": true},
    {"from": "running + cursor S3 (job, state submitted|queued|running|completed|expired), token T", "event": "result/request/checkpoint/cancel/generic non-definitive; IBM not failed|cancelled", "to": "interrupted, token T+1, cursor unchanged (job kept)", "terminal": false},
    {"from": "interrupted + cursor S3 with job", "event": "recovery batch unknown or attach/result transient", "to": "unchanged (token+1 at takeover), slot held", "terminal": false},
    {"from": "interrupted + cursor S3 with job", "event": "batch exists", "to": "completed/recovered_pool, no duplicate deposit", "terminal": true},
    {"from": "interrupted + cursor S3 with job", "event": "IBM DONE + result", "to": "deposit exactly-once by batch_id = sha256(job), completed/recovered", "terminal": true},
    {"from": "interrupted + cursor S3 with job", "event": "IBM failed|cancelled", "to": "failed|cancelled", "terminal": true},
    {"from": "interrupted + cursor S3 with job", "event": "at/after job_horizon", "to": "failed/timeout + error job_horizon_exceeded, cursor terminal", "terminal": true},
    {"from": "running old fp, fresh heartbeat", "event": "recovery with new fp", "to": "running, token unchanged, no quarantine, no attach, no batch", "terminal": false},
    {"from": "running old fp, heartbeat stale/absent", "event": "recovery with new fp", "to": "takeover interrupted token+1; then failed/config_changed token+2, cursor failed + quarantined=true", "terminal": true},
    {"from": "interrupted|failed|expired|cancelled|queued old fp (non-live)", "event": "recovery with new fp", "to": "takeover token+1; quarantine token+2, failed/config_changed", "terminal": true},
    {"from": "completed old fp", "event": "recovery with new fp", "to": "takeover None; completed row untouched; old-fp batch retained, not drawn under new fp", "terminal": false}
  ],
  "implementation": {
    "files": ["services/mca_random_source.py", "tests/test_qrng_p5_ibm_adapter.py"],
    "product_points": [
      "_run_durable (2345-2537): add _post_submit(cursor) and _keep_claim(cursor) helpers; replace terminal settle in CancelledError (2482-2485), non-definitive IbmError else (2505-2513), generic Exception (2515-2519), no_result (2523-2529) with park-on-keep",
      "_recover_ibm_jobs (6091-6253): inside the existing config_fp mismatch block (6117-6120) call _takeover_ibm_row first; if None continue; else _quarantine_ibm_row(taken, cursor, current_fp) and continue. Keep the block before the general takeover/singleflight, so rotation-during-recovery still quarantines immediately and _ibm_recovery_guard rejects the old deposit",
      "no changes to _ibm_settle_job, _ibm_park_row, _ibm_row_unresolved, _takeover_ibm_row, schema, task_supervisor, web/UI"
    ],
    "forbidden": ["DDL/migrations", "new flags", "new service/scheduler/table/owner registry", "task_supervisor.py changes", "second settlement writer", "cursor_policy parameter in the terminal settlement function", "web/UI/errors-DTO changes"]
  },
  "tests": {
    "update": ["test_live_timeout_then_done_recovers_once (810): live timeout -> interrupted + cursor expired + inflight 1; late DONE -> 1 batch, 1 sampler, completed"],
    "add": [
      "test_live_result_error_keeps_claim_and_recovers_once: live DONE + result RuntimeError -> interrupted, cursor state completed + job, 0 batches, inflight 1, sampler 1; recovery -> 1 batch, completed, sampler still 1",
      "test_live_deposit_error_keeps_claim: live DONE + deposit RuntimeError -> interrupted, cursor completed + job; recovery deposits -> 1 batch, 1 sampler",
      "test_live_cancel_after_s2_keeps_claim: CancelledError after S2 -> interrupted, cursor submitting + tag, slot held; positive-absent before submit_bound -> still unresolved; at bound -> one submit_uncertain",
      "test_live_config_rotation_skips_live_then_quarantines: running old fp + fresh heartbeat -> recovery 0, running, token unchanged, no quarantine; heartbeat stale -> takeover token+1 then quarantine token+2, failed/config_changed, 0 attach, 0 batch; old token cannot settle",
      "test_live_result_deposits_old_fp_after_rotation: gated live result, key rotated while gated, recovery skips live; release -> live fetch deposits with captured old fp, completed, batch fp old, no quarantine, no second submit"
    ],
    "matrix": "T1-T6 unchanged plus live S3 keep, live S2 cancel, live config skip/quarantine, live old-fp deposit across rotation. Positive-absent bound, tri-state batch, stale fence, horizon liveness remain mandatory.",
    "regression": "full test_qrng_p5_ibm_adapter.py; tests/test_round1025_f8_registry.py tests/test_param_catalog.py tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py; py_compile; git diff --check; gen_param_registry_round1025.py --check"
  },
  "exit": {
    "r8": "one committed candidate on top of 100d997ad (history preserved), T1-T6 + new live cases green, regression green, py_compile/diff rc 0",
    "review": "independent Reviewer re-reviews only the F02 seam and T1-T6 matrix; no new branch of the same seam",
    "rows_after_review": "QAN-REC-IBM-01/02/03 may move to REVIEW, not VERIFIED",
    "verified_live_only": ["qiskit-ibm-runtime==0.52.1 install/import", "key/CRN read-only 0 job", "bounded hardware smoke", "refill -> pool -> draw", "restart attach/no resubmit", "live result/attach/tag transient no second paid job", "live config rotation matrix", "fallback IBM->ANU", "max_inflight=1"]
  },
  "hard_stop": {
    "condition": "If r8 implementation or review finds yet another branch of the same lease/settlement seam, or requires changing task_supervisor/schema/settlement API/owner registry, QRNG IBM P5 is parked as unresolved architecture; do not open a seventh local patch.",
    "examples": ["another terminal write for a non-definitive post-submit outcome", "any path where a fresh-heartbeat live row can be quarantined", "any second paid submit for the same unresolved claim", "need for a cursor_policy mode in _ibm_settle_job", "need for a new live predicate/registry outside _takeover_ibm_row"],
    "preserve": ["same worktree/branch", "commits and evidence", "rows stay PENDING", "exact blocker and failing probe in the parking record"]
  },
  "residuals_nonblocking": [
    "P5A-R7-N01 young queued claim takeover (unchanged, backlog)",
    "P5A-R4-N01 smoke path does not kick recovery before skip (unchanged, backlog)",
    "S7 late tag re-probe after a submit_uncertain terminal is not implemented (row skipped by _ibm_row_settled); cannot duplicate a paid submit, bounded, live residual",
    "deposit label uses the service fingerprint captured at refill start, not the claim snapshot; only a concurrent settings change inside one refill call can diverge; no lease/settlement duplicate, backlog if live evidence shows it",
    "F8 provenance/evidence count doc drift, PRNG trap strength (backlog)"
  ]
}
```

## 1. Evidence: actual behavior at tip `100d997ad`

Read-only probe (temp outside repo, then removed), current candidate, pinned fake client, no product edits:

- **Live S3 result error.** FakeJob `DONE`, `result()` raises `RuntimeError("temporary result read failure")`. Result:
  - raised `IbmError` code `provider_unavailable`, stage `result`, `job_state=completed`, `sent=true`;
  - row `failed` / reason `provider_unavailable`; cursor `state=failed`, `job=LIVEERR` (completed state was overwritten by the terminal settle);
  - batches 0, `_ibm_inflight_count()==0`, sampler calls 1;
  - next `_recover_ibm_jobs()` starts 0, batches remain 0: `_ibm_row_settled` sees `failed + cursor failed` and skips. The paid DONE result is unreachable and the unique slot is free.
- **Live config quarantine.** Row `running`, `heartbeat_at=now`, cursor `submitted`, `job=LIVECFG`, `config_fp=old`; current key `new-key`. `_recover_ibm_jobs()` at 6117-6120 quarantines before 6131:
  - `started=0`; row `failed` / `config_changed`; cursor `state=failed`, `quarantined=true`; token 0→1; no attach, no batch. The live lease was fresh and should have been skipped.

These confirm both r7 branches on the actual code, not only the review prose.

## 2. Live S2/S3 cursor policy

### 2.1 One rule

After S2 is durable, the live owner's knowledge is always partial. Therefore:

> A live non-definitive failure after S2 evidence never writes a terminal outcome. It parks its own claim and leaves the cursor intact; only recovery decides terminal, by IBM outcome or by an explicit bound.

The owner's S2 evidence is `cursor.job` (known job) or `cursor.submit_started_at` (paid submit may have happened). A wrapped result error has `stage=result`, `sent=true`, `job_state=completed`; a request timeout after submit has `cursor.submit_started_at`; a cancel after submit has the same cursor. All are keep.

### 2.2 Keep action (no new settlement mode)

`_keep_claim` re-reads the claim, requires `status=running` and the owner's `fencing_token`, then calls the existing `_ibm_park_row` (`mca_random_source.py:1775-1808`): `running → interrupted`, `fencing_token+1`, reason/error code, payload untouched. No `finish`, no cursor rewrite, no second writer. If the row was already revoked, park is a CAS no-op and recovery owns it.

This supersedes the literal `cursor_policy` parameter from `988e6af34` §6.1. The terminal function `_ibm_settle_job` remains terminal-only; adding a non-terminal mode would blur the single-terminal-writer invariant and add a branch. The intent of §6.1 ("S2/S3 keep") is implemented by the existing park primitive.

### 2.3 Terminal is allowed only for

1. IBM explicitly reports `job_state in {failed, cancelled}`.
2. S2 without a job: tag positively absent and `now >= submit_bound` → exactly one `submit_uncertain`; job_tag/config_fp/submit_started_at preserved.
3. S3 with a job: `now >= job_horizon` → exactly one `failed/timeout + job_horizon_exceeded`.
4. Pre-submit failure with no S2 evidence and `sent=false` (prepared barrier, transpile, validation, no backend) → terminal failed/abandoned; no paid job can exist.
5. Non-live old-config row after a successful takeover → `quarantine/config_changed`.
6. Completed with a real deposited batch (or recovery sees the deterministic batch already exists); smoke completed cursor is completed without deposit.

Everything else is keep. In particular, live timeout/expired is keep: `_wait_job` has already persisted `state=expired` with the job; the row must stay unresolved until the horizon so a late DONE can still be deposited. The current `failed + cursor expired` write is removed from the live path (it happened to keep the fence via `_ibm_row_unresolved`, but it is a terminal write for a non-definitive outcome and makes the recovery path reopen a failed row).

### 2.4 Bounds (actual)

- `stale = mca_gates.job_stale_seconds()` — default 60s; only for a crashed owner that did not park. A parked row is interrupted and takeover-able immediately; recovery's interrupted branch does not require `stale`.
- `max_age = service._ibm_job_max_age()` — setting `random.ibm.job_max_age_seconds`, default 3600.
- `submit_bound = max(deadline_at, created_at + max_age, submit_started_at + max_age)`.
- `job_horizon = max(deadline_at, created_at + 2*max_age, submitted_at|submit_started_at + 2*max_age)` (actual 6078-6089; no 86400 term).
- The live owner does not wait any of these bounds after a failure: it parks immediately. Bounds belong to recovery and are per-row, computed once per pass.

### 2.5 Why no second paid job

Parked row is `interrupted`, which is in `_ibm_active_jobs` via status; `_ibm_inflight_count` keeps `max_inflight=1` fenced; `_ibm_skip_reason` returns `job_in_progress` and, for non-running active rows, kicks recovery first. Even though `interrupted` frees the unique coalesce index (only `queued/running` are indexed), the inflight fence blocks a new claim for the same config. For an old config, the row is intentionally excluded from the new config's fence; the unique index still blocks while it is `running`, and after park the new config is a different snapshot, not a duplicate of the old claim.

## 3. Lease authority vs config quarantine

### 3.1 Authority

`_takeover_ibm_row` (`5967-6043`) is the existing atomic authority:

- `running` with `heartbeat_at IS NOT NULL AND heartbeat_at >= now - stale` → returns `None` (live owner);
- `running` stale/absent heartbeat → `interrupted + token+1` CAS;
- `interrupted` → token+1 CAS (cross-process recovery claim);
- `queued/failed/cancelled/expired` → `interrupted + token+1` CAS;
- completed/unknown/lost CAS → `None`.

No new `_ibm_row_live` helper and no read-only pre-check: a read-then-quarantine sequence is racy. The CAS is the live guard.

### 3.2 Exact recovery sequence for a config mismatch

Keep the existing block position (before the general takeover and before the local singleflight), but make quarantine conditional on a successful takeover:

```text
cursor_fp != current_fp and cursor_fp non-empty:
    taken = await _takeover_ibm_row(raw_row, now)
    if taken is None: continue            # live owner or lost CAS: never quarantine
    await _quarantine_ibm_row(taken, cursor, current_fp)
    continue
```

Consequences:

- fresh-heartbeat running old fp → `taken=None` → skip completely: no quarantine, no token bump, no attach; the live owner keeps deposit authority;
- stale/absent-heartbeat running old fp → interrupted (T+1) → quarantine (T+2) → `failed/config_changed`, cursor `failed + quarantined=true`;
- interrupted/failed/expired/cancelled/queued old fp non-live → takeover then quarantine; a locally recovering old row is revoked by the token bump and `_ibm_recovery_guard` rejects its deposit;
- completed old fp → takeover `None` → untouched; its old-fp batch stays in the pool but is not drawn under the new fp.

Why not move the whole block after the general takeover? Because the local singleflight skip sits there: a rotation during an in-flight local recovery would then defer quarantine until the task finishes. Quarantining through a takeover *inside* the config branch preserves the existing immediate quarantine and the `_ibm_recovery_guard` defense, while still refusing live rows.

### 3.3 Old live result vs new config isolation

- While the old owner is live (fresh heartbeat), recovery skips it. The owner may finish and deposit with the fingerprint captured at its refill/claim; `_settle_claim` passes that captured fp, so the settlement is accepted and the row becomes `completed`. The batch is old-fp and `_fingerprint_clause` prevents it from being drawn under the new fp. No mix.
- If the old owner fails transiently instead, it parks. Recovery then sees a non-live old-fp row and quarantines it without attach/deposit: the old credentials/instance are gone, so attach cannot be trusted. The old paid result is lost by rotation; this is the accepted cost of isolation, not a defect to patch. No second paid submit for the old config, and no old result is consumed under the new fp.
- A live old-fp row still blocks a new claim through the unique coalesce index while `running`; after it parks/quarantines, the new config may pay its own job. That is a new config snapshot, not a duplicate of the same claim.

## 4. Minimal implementation plan

Only `services/mca_random_source.py` and `tests/test_qrng_p5_ibm_adapter.py`; no DDL, no task_supervisor, no web/UI.

1. In `_run_durable` (2345-2537), after `_settle_claim` add:
   - `_post_submit(cursor)` → `bool(cursor.get("job") or cursor.get("submit_started_at"))`;
   - `_keep_claim(cursor, *, reason_code, error_code=None)` → re-read claim, require `running` + `fence_token`, call `_ibm_park_row(claim_db, current, ...)`, swallow/log errors, return bool.
2. Replace these terminal paths with `_keep_claim` when `_post_submit(cursor)` or `(exc.sent and exc.stage in {"submit","checkpoint","result"})`:
   - `except asyncio.CancelledError` (2482-2485) — keep if post-submit, else cancelled;
   - `except IbmError` (2486-2514) — after the `claim_revoked` and `failed/cancelled` cases; remove the `expired/timeout` terminal override (subsumed);
   - `except Exception` (2515-2519) and `batch is None` (2523-2529) — keep if post-submit, else failed.
   Keep the success settlement and the `failed/cancelled` IBM terminal path unchanged.
3. In `_recover_ibm_jobs` (6091-6253), inside the existing config mismatch block (6117-6120): `taken = await self._takeover_ibm_row(raw_row, now=now)`; `if taken is None: continue`; else `_quarantine_ibm_row(taken, self._ibm_cursor(taken) or cursor, current_fp)`; `continue`. Do not move the block past the singleflight; do not add a live predicate.
4. Do not touch `_ibm_settle_job`, `_ibm_park_row`, `_ibm_row_unresolved`, `_takeover_ibm_row`, `_ibm_submit_bound`, `_ibm_job_horizon`, or the schema.

Expected net change is small (one helper + four call-site substitutions + one conditional in the config block), and it must not rewrite history: r8 is a new commit on top of `100d997ad`.

## 5. Tests (T1-T6 update)

Update:

- `test_live_timeout_then_done_recovers_once` (810): after `client.fetch` raises `timeout`, expect row `interrupted`, cursor `state=expired` with job, `_ibm_inflight_count()==1`, 0 batches, 1 sampler; late DONE recovery → 1 batch, completed, sampler still 1.

Add:

1. `test_live_result_error_keeps_claim_and_recovers_once` — live `DONE` + `result()` `RuntimeError`; expect `interrupted`, cursor `state=completed` + job, 0 batches, inflight 1, sampler 1; recovery → 1 batch, completed, sampler 1, no `submit_uncertain`.
2. `test_live_deposit_error_keeps_claim` — live `DONE`, deposit raises once; expect `interrupted`, cursor completed + job; recovery deposits → 1 batch, sampler 1.
3. `test_live_cancel_after_s2_keeps_claim` — raise `CancelledError` from `_submit_and_wait` after S2; expect `interrupted`, cursor `submitting` + tag + `submit_started_at`, slot held; positive-absent before bound stays unresolved; after aging `created_at`/`deadline_at` beyond `submit_bound`, exactly one `submit_uncertain`.
4. `test_live_config_rotation_skips_live_then_quarantines` — running old fp, fresh heartbeat; recovery 0, still running, token unchanged, no quarantine, 0 attach/batch; age heartbeat; recovery → takeover T+1 then quarantine T+2, `failed/config_changed`, cursor `failed + quarantined`, old token cannot settle.
5. `test_live_result_deposits_old_fp_after_rotation` — gated live result; rotate key while gated; recovery skips the live row; release → deposit with captured old fp, row completed, batch fp old, no quarantine, no second submit.

T1-T6 mapping:

- T1: live S3 result transient, live S2 cancel, positive-absent bound, tag transient.
- T2: tri-state batch (unknown unresolved; exists no duplicate; absent one deposit).
- T3: existing live overlap A-D; add S3 keep (1 sampler, 1 batch after recovery) and S2 cancel (no sampler, fence until bound).
- T4: existing recovery rotation; add live old-fp skip then quarantine; add old-fp deposit across rotation.
- T5: stale checkpoint/finish rejected; old token rejected after takeover+quarantine.
- T6: ancient horizon/queued/completed batch unchanged; live timeout now interrupted+expired then late DONE.

Regression: full P5 file; F8 registry, param catalog, QRNG p1/p2/p3; `py_compile`; `git diff --check`; `gen_param_registry_round1025.py --check`. No DDL/web/UI/flag; visual gate not applicable.

## 6. Exit condition and rows

- One committed r8 candidate on top of `100d997ad` with T1-T6 plus the five live cases green and the regression set green. No history rewrite, no product changes outside the two files.
- Independent Reviewer re-reviews only the F02 seam and the T1-T6 matrix. If no contract violation, `QAN-REC-IBM-01/02/03` may move to **REVIEW**. Architect does not approve; Orchestrator/Reviewer own that verdict.
- **VERIFIED only live** (unchanged): `qiskit-ibm-runtime==0.52.1` install/import; key/CRN/instance/region read-only with zero paid jobs; bounded hardware smoke with real bits/job ID/backend/time/shots/usage and no deposit; live refill → durable batch → pool/draw; restart attach/no resubmit; live result/attach/tag transient with no second paid job; live rotation matrix including a live row not quarantined during a fresh lease; fallback IBM→ANU; concurrent `max_inflight=1`. Fake/loopback cannot yield VERIFIED.
- No Human Gate: credentials/QPU are external inputs and agent work, not an owner question; no owner QA is assigned.

## 7. Hard stop for r8 (no seventh patch)

This amendment does **not** create a new branch: both r7 findings are resolved by existing primitives (park and takeover), and the expired/cancel handling is the same S3 keep rule, not a third policy.

If r8 implementation or review nevertheless finds another branch of the same lease/settlement seam, **stop and park QRNG IBM P5 as unresolved architecture**. Do not open a seventh local patch. Exact blocker categories:

- any other terminal write for a non-definitive post-submit outcome;
- any path where a fresh-heartbeat live row can be quarantined or token-revoked;
- any path where the same unresolved claim can produce a second paid submit;
- a need for a `cursor_policy` mode in `_ibm_settle_job`, a new live predicate/registry outside `_takeover_ibm_row`, a `task_supervisor.py`/schema change, or a new service/scheduler/flag.

On parking: preserve the worktree/branch, commits, probes and evidence; keep `QAN-REC-IBM-01/02/03` **PENDING**; record the exact failing branch and command in the parking record; let Orchestrator/Arbiter decide the next architecture step. Parking is not a verdict that P5 is wrong; it is the end of local patching.

Nonblocking residuals (not r8 blockers, no implementation here): `P5A-R7-N01` young queued takeover; `P5A-R4-N01` smoke not kicking recovery; S7 post-`submit_uncertain` late-tag re-probe (cannot duplicate a paid submit, bounded); deposit fingerprint snapshot divergence under a concurrent settings change inside one refill call; F8/evidence doc drift and PRNG-trap strength.

## 8. Honest boundaries

- Architect did not run the product test suite and did not modify product/tests; the probes above are read-only, temp, and removed. All acceptance proof must be produced by Builder on one commit and independently checked by Reviewer.
- The probes used a pinned fake client; no IBM credentials, package install, QPU, production, deploy or SSH were used. VERIFIED remains live-only.
- `find_job_by_tag` still depends on IBM storing `job_tags`; if a real backend does not, S2 without a job resolves only at `submit_bound` (`submit_uncertain`). This residual is honest and unchanged.
- The generic watchdog may still interrupt a row before IBM recovery; the state machine accepts this (interrupted is recoverable) and that is why S2 is never closed immediately.
- No new flags or factory defaults are introduced; effective activation remains the existing IBM provider configuration and `random_source_enabled`/`random_quantum_enabled`; stored user choices are untouched. Bounds are the existing `MCA_JOB_STALE_SECONDS` (60), heartbeat 15, and `random.ibm.job_max_age_seconds` (3600); tests must exercise factory defaults and explicit small values, not an imaginary disabled flag.
- Rollback is a plain revert of the r8 commit: no schema change; parked/quarantined rows use existing columns; old code can still scan them, but the r7 live branches return. No user data or batches are migrated.
