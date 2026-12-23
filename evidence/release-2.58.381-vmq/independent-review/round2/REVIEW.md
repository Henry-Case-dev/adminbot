# Independent review round 2 — VMQ-ONTO-01 Q-02/Q-03 targeted recheck

**Verdict: PASS — engineering release readiness for candidate `1b4f1590d2f321b32e7155da41237b011ca05814`.** All three round-1 blockers (B1/B2/B3) are resolved in the owning mechanism and independently reproduced as fixed with own probes/variants. Safe to include this candidate in the next version/release/deploy; Q-02/Q-03 remain honestly `PENDING` until live/preprod evidence.

- Branch: `feature/vmq-onto-01-continuation`
- Candidate HEAD: `cd4116b3801921c663e0541dadd54dcff3c58463` (tree `40150444c89938e1cdb8db2503f0365e2a2cc933`)
- Code fix commit: `1b4f1590d2f321b32e7155da41237b011ca05814` (prior `cd57fbc1b` preserved)
- Base production 2.58.380: `535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c` (deployed `ea59aa85e`)
- All ancestors verified; worktree clean; `HEAD == origin/feature/vmq-onto-01-continuation` (`candidate_state.log`).
- Read-only targeted recheck only; no product edits, deploy, real IBM/paid calls, secrets, or production writes.

## 1. B1 — Q-02 concurrent reserve exhaustion — FIXED / PASS

Own probes (`probe_race_concurrency.log`, `probe_targeted_round2.log`, `probe_q03_q02_round1script.log`):
- Original round-1 probe scenarios now pass:
  - ANU stock 1 + LfDR stock 1, two concurrent `draw_index`: results one ANU + one LfDR; draw journal providers `anu`/`lfdr` with LfDR `fallback_reason=reserve_empty`; exactly **one** `random_fallback` event with `reason_code=fallback_engaged`, `transition=provider`, `effective_source=quantum`, `effective_provider=lfdr`, `effective_local_prng=false`, `effective_order=['anu','lfdr']`, `skip_reasons=[{anu: reserve_empty}]`, `blocker/fallback_reason=reserve_empty`.
  - ANU stock 1, no fallback stock, PRNG fallback: one ANU + one PRNG (`provider=python-random`, `fallback_reason=provider_unavailable`); exactly **one** event with `transition=prng`, `effective_source=pseudorandom`, `effective_provider=null`, `effective_local_prng=true`, `blocker=provider_unavailable`, real `skip_reasons=[{anu: reserve_empty},{lfdr: reserve_empty}]` — no stale `effective_source=quantum`, no stale `effective_provider=anu`, no empty skip list.
- Extended stress/variants:
  - 10 repeated async provider-race rounds and 10 repeated PRNG-race rounds: every round exactly one truthful event, consistent draw journal, reserve total 0 after exhaustion, no deadlock/timeout.
  - 3 concurrent draws with one quantum value: 1 quantum + 2 PRNG rows, exactly one PRNG event (no duplicate/phantom).
  - 4 concurrent draws across ANU1 + LfDR2 + PRNG: draw rows `anu`, `lfdr`, `lfdr`, `python-random`; exactly two events in order (`fallback_engaged` provider lfdr with skip ANU reserve_empty, then `random_fallback` PRNG with both reserve_empty).
  - 8 real worker threads dispatching draws onto the service loop: 8 completed results, 8 journal rows (`1 anu`, `1 lfdr`, `6 python-random`), exactly two transitions (`fallback_engaged`, `random_fallback`), no timeouts/errors.
  - `draw_probability` provider race and PRNG race: same truthful event fields and journal consistency.
  - Stale-config race (new ANU stock 1 + old-config ANU stock 3 + LfDR stock 1): fallback event reports `reason=stale_config`, `skip_reasons=[{anu: stale_config}]`, `fallback_reason=stale_config`; `provider_reserve` excludes old stock, `provider_stock` sees 3, `status_snapshot.provider_quarantined.anu=3` and status `skip_reasons` truthful (`stale_config`, `reserve_empty`). No deadlock/stale-config corruption.
- Code contract: `_selection_after_draw`/`_note_provider_result_transition`/`_note_fallback_transition` derive post-reservation actual provider/source/order/skip reasons; `effective_local_prng` false for provider/defer, true only for PRNG; transition dedupe prevents duplicates; selected/effective persisted config, reserve and quarantine truth preserved. No stale cross-provider mismatch.

## 2. B2 — Q-03 `auto_refill=False` decision — FIXED / PASS

Own probes (`probe_targeted_round2.log`, `probe_q03_q02_round1script.log`):
- `draw_index`, `draw_probability`, `build_dream_source` with `RandomSourceService(db, auto_refill=False)`, primary IBM configured, selected quantum: each emits exactly one `random_ibm_demand` `{decision: not_submitted, reason: auto_refill_disabled, origin: operation}` event; zero `task_jobs`, `_refill_task is None`, no silent skip. Draw/result falls back truthfully to pseudorandom.
- Production `ExperienceReviewRunner._pick_archive_direction` (its own `RandomSourceService(self._db, auto_refill=False)`): chooses direction, emits `random_ibm_demand not_submitted(auto_refill_disabled, purpose=archive_sample, chat_id=-1001)`, one `experience.archive_direction_selected`, zero tasks, no `_refill_task`. No silent skip.
- Invalid IBM channel (`keys.random_ibm_channel` wrong) is now specifically `not_submitted(reason=invalid_channel)` for both `auto_refill=False` and `auto_refill=True`.
- `auto_refill=False` with an active durable IBM job emits `joined_inflight` (job id/task id) and creates no new task/fetch.
- Main `auto_refill=True` path unchanged: original `vmq_round1_probe.py` **37/37 PASS** (`probe_q03_q02_round1script.log`): `attempted_fresh` nonblocking + one refill/task row, concurrent join, active durable/recovery join, `job_submitted` callback only after real sampler job id, `random_batch` job_id provenance, all not_submitted reasons, no secrets, durable event flush and registry contract.

## 3. B3 — Q-02 `build_dream_source` failover — FIXED / PASS

Own probes (`probe_dream_failover_autorefill.log`, `probe_targeted_round2.log`):
- Primary IBM unconfigured + LfDR stock, `build_dream_source` returns LfDR dream source; emits one `random_fallback` with `reason_code=fallback_engaged`, `transition=provider`, `effective_source=quantum`, `effective_provider=lfdr`, `effective_local_prng=false`, `effective_order=['ibm_quantum','lfdr']`, `skip_reasons=[{ibm_quantum: provider_unconfigured}]`; repeated dream calls dedupe to the same single provider transition; demand event remains truthful `not_submitted(provider_unconfigured)`.
- Healthy primary ANU: dream returns ANU, zero `random_fallback` events; repeated calls zero fallback events.
- Dream PRNG fallback (no stock, fallback allowed): returns `CoreDreamRandomSource(source=pseudorandom, fallback=true, fallback_reason=provider_unavailable)`; exactly one event with `transition=prng`, `effective_source=pseudorandom`, `effective_provider=null`, `effective_local_prng=true`, real skip reasons (`ibm_quantum` unconfigured, `lfdr` reserve_empty); repeated calls dedupe.
- Dream defer (fallback disabled): returns `None`; exactly one event `transition=defer`, `deferred=true`, `effective_source=deferred`, `effective_provider=null`, `effective_local_prng=false`, real skip reasons.
- Dream concurrent chunk race (ANU stock 10, LfDR stock 20, two concurrent `build_dream_source`): providers `anu` and `lfdr`; exactly one truthful `fallback_engaged` provider event with skip ANU `reserve_empty`; no duplicate event.

## 4. Tests / regressions / map / hygiene

- Focused 14-file suite (`pytest_focused_14.log`, includes both new files + block_b/block_e + QRNG P3/P5/P5B/F01 + r04_04 + r05b + qnd + vmq audit): **263 passed, 1 failed** — only pre-existing `test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only` (pinned `REASON_CODES` 360 vs pre-existing IBM P5 literals; candidate added no new reason_code literal vs round-1/base, missing set identical to base — `base_failure_repro.log`). New `tests/test_vmq_q02_q03_review_fixes.py` 10 tests and `tests/test_vmq_q03_ibm_demand.py` 8 tests passed.
- Status/R04/R05B/QRNG regression selection (`pytest_status_ui_regression.log`): listed 6 files **71 passed, 0 failed**; `pytest_evol_status_widgets.log` **27 passed, 5 failed** (all 5 pre-existing stale `test_evol001_005_status_widgets.py` markup assertions on untouched `web/index.html`/`web/app.js`; combined 98 passed/5 failed matches candidate note, none caused by diff). JS (`js_tests.log`): `node --check web/app.js` OK; 7 tests (`r04_04_random_ui`, `qrng_p4_random_ui`, `qrng_p5b_ibm_fields`, `qrng_ui07_provider_block`, `qrng_ui08_main_screen`, `qrng_ui_state`, `round1037_random_source`) all PASS.
- Registry/event contract: `random.source` remains single registration with `demand` stage / `random_ibm_demand` once, safe entity payload, durable flush; unchanged by round-2 fix (only `services/mca_random_source.py` + new test in code commit `1b4f159`). No duplicate/unknown events observed.
- Map/evidence (`map_evidence_check.log`, `candidate_state.log`): Q-02/Q-03 remain **PENDING** (Q-04/QM-08 PENDING + `blocked_external=true`); counts unchanged **28 VERIFIED / 7 REVIEW / 7 READY_FOR_LIVE / 31 PENDING** (73 required). Candidate map matches workspace map on all statuses; only Q-02/Q-03 gained review-fix evidence (now 4 entries each), continuation block updated to `1b4f159`; summary SHA matches map; all 6 artifacts and all Q-02/Q-03 evidence hashes match files. `slice-graph.json` absent from base/branch/workspace and README/map now explicitly note that honestly; no fabricated file. Q-02/Q-03 fixes remain local/controlled evidence only; no live/provider status inflation.
- Branch/ancestry/hygiene: clean, pushed; base/deployed/prior-code/code ancestors verified; changed vs round-1 HEAD only `services/mca_random_source.py`, `tests/test_vmq_q02_q03_review_fixes.py`, map + continuation evidence; no prompt/personality/PERMsoc/settings paths changed; `py_compile` changed files OK, `git diff --check` clean.

## 5. Release disposition and live residuals

- **Engineering release readiness for `1b4f1590d`:** PASS; no blockers. Safe to include in next version/release/deploy (target slice Q-02/Q-03 fixes; no DDL/UI/prompt/PERMsoc/settings change). Q-02/Q-03 remain `PENDING` in the map until independent acceptance/live evidence; do not mark them VERIFIED from local probes.
- **Live residuals (unchanged, honest):** real IBM QPU job/credentials/Open Plan queue/measurements remain `blocked_external` (Q-04/QM-08); real external provider matrix (IBM/ANU/LfDR) remains preprod/live for Q-02; Q-03 bounded adaptive wait and `fresh_used`/`inflight_shared_used`/`pooled_used`/deadline accounting remain unimplemented backlog; Q-05/Q-06/Q-09, S/U/I/R rows unchanged; known pre-existing test failure remains (block_e reason-code dictionary pin); real post-deploy/provider acceptance still required outside this local review. No deploy/real calls performed.

## Evidence files (round 2)

- `REVIEW.md`
- `candidate_state.log`, `map_evidence_check.log`, `base_failure_repro.log`
- `probe_q03_q02_round1script.log`, `probe_targeted_round2.log`, `probe_race_concurrency.log`, `probe_dream_failover_autorefill.log`
- `pytest_focused_14.log`, `pytest_status_ui_regression.log`, `pytest_evol_status_widgets.log`
- `js_tests.log`, `compileall_changed.log`, `diff_check.log`
