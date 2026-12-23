# VMQ integration review 2 — Q-05/Q-06 merge onto production 2.58.384

## Verdict

**PASS — engineering release readiness confirmed for integrated candidate branch HEAD `262da40c2ae547c0aaee7becae3e50cd27db7ee8` (merge `d7dc027f5759df7bcbc46a3835981a2ef4ad3ce0`, merge tree `13cb7f7d4ff098e11f3feb8fc58744bb5645a371`).**

The merge comes from the reviewed candidate `61376bbcc482e274ecf86bbd5037af282d45440b`
(product `704e394164fc824799d48f92dd6f2f5db5cee46c`) onto production
2.58.384 `02f97bee4434edf73187a90f573c927cec162b73`. Its merge tree equals
the reviewed candidate tree; the only post-merge delta is the integration
README. No integration blocker was found.

Reviewed state (read-only):
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/VMQ-INTEGRATE-2-58-385-0844bb044bc1-343fb0b4`;
- Branch `release/2.58.385-vmq`; HEAD `262da40c2ae547c0aaee7becae3e50cd27db7ee8`
  (tree `5d76db74ce6095eb0e4625845dfb588a14bf86a3` after integration README);
- `HEAD == origin/release/2.58.385-vmq`; worktree clean;
- Merge `d7dc027f5759df7bcbc46a3835981a2ef4ad3ce0` has exactly parents
  `02f97bee4434edf73187a90f573c927cec162b73` and
  `61376bbcc482e274ecf86bbd5037af282d45440b`; its tree
  `13cb7f7d4ff098e11f3feb8fc58744bb5645a371` equals the candidate tree
  (`TREE_EQUAL`, empty `git diff candidate..merge`);
- production base, reviewed candidate and product candidate are ancestors of
  HEAD; no product edits, deploy, version bump, network/IBM/QPU/paid calls or
  secrets used by reviewer.

## 1. Merge integrity and preserved scope

- `git diff 61376bbc..HEAD` contains only
  `plans/features/vmq-integrate-2.58.385/evidence/README.md`; all product code
  and tests are exactly the reviewed candidate.
- Product delta relative to production base is limited to:
  `services/mca_random_source.py`, `services/database.py`,
  `services/status_service.py`, `tests/test_vmq_q05_q06_ibm_pool.py`,
  `tests/test_lp_combined_integration_01.py` (plus VMQ evidence/map under
  `plans/features/vmq-onto-01/`).
- No prompt/personality/Style/settings/PERMsoc/web/UI/JS files are modified;
  no duplicate runtime/planner/catalog/payment/example-specific fitting is
  added. `APP_VERSION` remains `2.58.384` pending release; schema constants
  remain `65/66/67` (additive v67 only).
- Combined audit 23.12, R06 2.58.382, VMQ Q-02/Q-03/QAN influence and existing
  provider/status surfaces are preserved; all independent combined/R06 checks
  below pass.

## 2. Independent Q-05/Q-06 probes on the integrated branch

Own probe `independent_probe_integration.py` (`.json`/`.log`) runs real
production `RandomSourceService`/`RandomStore`/`IbmQuantumRuntimeClient`/
`TaskJobStore` on temporary SQLite with only the external IBM runtime boundary
scripted:

- **Q-05 pool/deposit/provenance:** real client fetch deposited one
  `mca_ibm_bit_pool` row (`job_id=OWN-CLIENT-JOB-1`, `backend=ibm_own_hw`,
  `bits_total=48`, `source_kind=quantum_direct`, `late_to_pool=0`) with
  `bits_json` matching the exact measured/debiased bits. Draws produced values
  `0x1234`, `0xABCD`, `0x00FF` with contiguous claims `0..16`, `16..32`,
  `32..48`; exhaustion returned `deferred=true`. Simulator and `quasi_dists`
  results were rejected (`no_backend` / `validation_failed`) with 0 pool/batch
  rows.
- **Q-05 concurrency/restart:** 20 concurrent claimers produced 20 unique draw
  IDs and values, 20 contiguous non-overlapping claims `0..16 … 304..320`,
  `bits_claimed=320/480`, `bits_ready=160`; restart claimed `320..336` next
  (claim 21, no reissue).
- **Q-05 rollback/idempotence/recovery:** trigger-aborted journal insert rolled
  back claims, draw row, pool `bits_claimed` and batch watermarks to zero;
  restored draw claimed `0..16` once. Duplicate deposit kept one deterministic
  batch/pool row and original bits. Cancelled job recovery produced one pool
  row with `late_to_pool=1`, 0 sampler calls, repeated recovery no duplicate,
  pooled draw `0..16`, and after restart next claim `16..32`.
- **Q-05 migration v66→v67:** rewinding to `user_version=66` without pool
  tables preserved legacy batch/draw rows; re-init created
  `mca_ibm_bit_pool`/`mca_ibm_bit_claims`, recorded migration 67 once, old
  readers (`provider_reserve`, `last_batch_info`, `journal_stats`) worked, and
  second init remained idempotent.
- **Q-06 purity/replay/source_kind:** static audit found no `numpy`/`secrets`
  imports and `random.Random` only in explicit PRNG/fallback/Q-07 calibration
  locations; monkeypatching `random.Random` and random module functions to
  raise during direct draw (including rejection 65535→65534),
  `draw_probability` and IBM dream produced `prng_calls_during_direct=0`.
  Replay from stored pool bits + claim ranges reproduced exact values/indices;
  journal sources were only `quantum`/`ibm_quantum`. PRNG fallback returned
  `source_kind=prng_fallback`, `provider=python-random`, `provider_id=null`,
  `entropy_class=null`; status reported `prng_fallback`; deferred reported
  `no_draw`. Status snapshot contained no raw key/CRN/bits_json.
- Candidate probe rerun (`candidate_probe_rerun.json`) reproduced all 8
  scenarios with `external_hardware_live=false`, `network_used=false`,
  `qpu_jobs_submitted=false`, `real_credentials_used=false`.

## 3. Combined checks and baseline attribution

- New Q-05/Q-06 suite: **8 passed** (`new8.log`).
- `tests/test_lp_combined_integration_01.py` + `tests/test_ur_c_sched.py`:
  **17 passed** (`lp17.log`), including v65/v66/v67 additive migration path.
- Own focused affected set (25 VMQ/QRNG/R04/R05B/Q07/QND/status/MCA10a files):
  **482 passed, 7 failed** (`focused_25.log`). The same 7 nodes fail identically
  on production parent `02f97bee` (`baseline_7_on_base.log`): 2× P1 migration
  hardcoded step 48, 4× stale status/`_no_health`/catalog fixtures, 1× pinned
  reason-code count. Candidate-induced failures: **0**. (Candidate README's
  27-file count claim is consistent with the same failure classes and zero
  candidate-induced failures.)
- Combined audit 23.12 (10 files incl. rendered `test_chat_links_ui_e2e.py`):
  **358 passed** (`combined_10.log`).
- R06 simulator matrix: **73 IDs / 231 runs — 231 passed, 0 failed**
  (`r06_matrix.log`, `r06-scenarios/`).
- R06 closure/personality tests: **31 passed** (`r06_tests.log`); R06 baseline
  probes: **7 fixed, 0 candidate failures** (`r06_baseline.log`).
- Additional smoke on 8 related status/shop/selfdiag/prompt files: **292
  passed, 3 failed**; the 3 are pre-existing base
  `test_selfdiag_corrective_research.py` fixture failures in unchanged
  `direct_chat_service.py` (same class recorded on production base in prior
  integration evidence), not candidate-induced (`additional_smoke.log`).
- JS: `node --check web/app.js` OK; 7 focused QRNG/R04-04 JS tests OK
  (`js_checks.log`).
- Compile of changed Python modules/test/probe OK; `git diff --check` clean
  (`identity_map_compile.log`).
- Map/evidence honesty: Q-05/Q-06 remain **REVIEW**; Q-02/Q-03/Q-04/QM-07/QM-08
  remain PENDING; counts **27 VERIFIED / 16 REVIEW / 7 READY_FOR_LIVE / 22
  PENDING** (72 additional rows); `slice-graph.json` absent; all summary
  artifact SHA-256 values match disk.

## 4. Residual / handoff

- No deploy, version bump (`2.58.384` stays), production writes, real
  Telegram/Stars/paid calls, real IBM/QPU/network calls or product LLM tests
  were performed by reviewer.
- Q-05/Q-06 live/preprod evidence, real IBM QPU hardware/Q-04/QM-08
  (`shots`/`is_simulator` live provenance), and R06 behavioral evaluation
  (`blocked_no_product_llm`) remain external residuals; map REVIEW/PENDING
  status is honest. Legacy pre-v67 IBM batch rows without stored bits still
  consume through the old watermark path without new claim rows (observed in
  probe); new deposits/recovery all create pool/claims. This is carried as a
  compatibility residual, not a blocker for the reviewed Q-05/Q-06 candidate.
- Branch `release/2.58.385-vmq` is clean and pushed at `262da40c2`; integration
  evidence is ready for release orchestration/finish.

## Raw files

- `REVIEW.md` — this review.
- `independent_probe_integration.py`, `.log`, `.json` — own integrated-branch
  Q-05/Q-06 probe.
- `candidate_probe_rerun.json`, `.log` — candidate probe rerun.
- `new8.log`, `lp17.log`, `focused_25.log`, `baseline_7_on_base.log`,
  `combined_10.log`, `r06_matrix.log`, `r06-scenarios/`, `r06_tests.log`,
  `r06_baseline.log`, `additional_smoke.log`, `js_checks.log`,
  `identity_map_compile.log`.
