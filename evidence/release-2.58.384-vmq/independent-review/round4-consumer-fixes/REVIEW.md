# VMQ-ONTO-01 round 4 — targeted independent recheck: I-01/I-02 round-3 blockers

## Verdict

**FAIL — engineering release readiness for product candidate `f325da69eeae4e1619e764393d1ffd3a656b2237`.**

I-01 B2 and the changed-draw part of I-02 B1 are fixed and independently reproduced. One explicit round-4 acceptance condition for I-02 is still violated: a **no-change** QAN draw (index 0 → deterministic baseline focus) emits `decision_delivered=true` and a `decision_delivered` event even though `selection_changed=false` and the candidate/prompt is unchanged. Prior PASS areas remain preserved.

Reviewed state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/vmq-onto-01-3689dd92710d-e899d6c5`; branch `feature/vmq-onto-01-continuation`;
- HEAD `b86e62eed42c159a2f68035e24384ee06712fc23`, tree `5e061d89ce226b5bba635c6ebcb2d610f755616f`, clean, `HEAD == origin/feature/vmq-onto-01-continuation`;
- Code candidate `f325da69eeae4e1619e764393d1ffd3a656b2237`; previous `fdf931e46` and base production `ef156bd5c` (2.58.381) are ancestors; deployed runtime remains `f04fb2cd`;
- READ-ONLY review: no product edits/deploy/external calls/secrets; new owner full P0 spec was not started or audited here.

## Remaining blocker

### B1 (I-02) — no-change draw falsely claims `decision_delivered=true`

Code: `services/nostalgia_worker.py::_pick_candidate` (around lines 2199–2260).

- `_direction_pick()` records `selection_changed=false` when the drawn index resolves to the deterministic baseline (index 0), and emits selected-stage with `decision_delivered=false`.
- `_pick_candidate()` then treats any non-`None` `chosen_index` (including 0 / baseline / no change) as applied focus, sets `direction["decision_delivered"]=True`, `direction["applied"]=True`, and emits a `decision_delivered` event with `decision_delivered=true` and `selection_changed=false`.
- Independent probe (`independent_probe_r4.log`) on the real `_pick_candidate`, pool size 4 (and 3), `u=0.0` selecting baseline `episode:ep-3`:
  - `selection_changed=false`, `chosen_focus_ref == baseline_focus_ref == episode:ep-3`;
  - candidate `shown_refs/text/prompt_sha256` identical to baseline;
  - `info["direction"]["decision_delivered"] == true`, `applied == true`;
  - events include `stage=decision_delivered`, `decision_delivered=true`, `selection_changed=false`.
- This directly violates the round-4 requirement: **"single/no-change/deferred must emit truthful selection_changed=false/decision_delivered=false and no fake delivered."**
- Candidate tests (`test_i02_pick_candidate_applies_qan_focus_for_all_pool_sizes`) use `u=0.0` for the baseline run but never assert `decision_delivered=false`; the candidate probe also lacks a no-change assertion. Hence this case is untested and not caught.

Required correction: only apply/deliver focus and emit `decision_delivered=true` when the chosen focus actually changes the applied output (i.e. `applied_focus_ref != baseline_focus_ref` / `selection_changed=true`); for index-0/no-change keep `decision_delivered=false` (no `decision_delivered` event, or emit a truthful negative event if required), and add a no-change regression assertion.

## Verified fixes and preserved contracts

### I-02 — changed draws (B1 main path) PASS locally
- Independent probe pool sizes 2, 4, 5 with changed draw `u=0.6` vs baseline `u=0.1`/`0.0`:
  - chosen episode becomes first; `shown_refs`, `year_lines`, `text` and `build_nostalgia_user` prompt SHA-256 differ;
  - selected event has `selection_changed=true`, `decision_delivered=false`; separate decision event has `decision_delivered=true`;
  - PRNG source variant truthfully reports `actual_source=pseudorandom`;
  - deferred draw emits only selected/silent `random_fallback` with `selection_changed=false`, `decision_delivered=false`, `published_or_persisted=false`, no decision/publish event;
  - single-eligible pool emits no influence event and no direction metadata;
  - changed-focus selected event does not claim delivery before candidate build.
- Dates/lines come from ranked episodes; no invented anniversary path added; publication event remains gated by confirmed send/memory-use.

### I-01 — archive persistence truth PASS locally
- Independent probe on fresh temporary SQLite:
  - success job wrote 2 real `mca_episodes` IDs; lifecycle event `influence_stage=persisted`, `decision_delivered=true`, `published_or_persisted=true`, `evidence_count=2`, `persisted_refs` contains both `episode:<id>` matching DB plus coverage ref, `final=stored_only`, `outcome=success`, coverage `episodes` delta 0→2; retry returns `already_running`, adds 0 lifecycle events and 0 episodes;
  - duplicate/zero-written job: `episodes=0`, `evidence_count=0`, `persisted_refs=[]`, `decision_delivered=false`, `published_or_persisted=false`, `final=not_used`, `influence_stage=not_persisted`, event `outcome=skipped`, `reason=exploration_not_used`, with separate `coverage_updated=true` and coverage before/after counters; retry idempotent.
- Additive `EpisodeService.process_batch` `counters["episode_ids"]` is the real created list; no unrelated consumer changed.

### Other checks
- `tests/test_vmq_q1_consumer_influence.py` + status/QND/MCA10b block a–d: **129 passed** (`targeted_tests.log`); includes 13 candidate consumer tests; prior I-03..I-06/Q-09 tests preserved and passed.
- Evidence hashes in `summary.json` match disk: README `3fcfd397…`, probe JSON `1c179330…`, probe script `1252ac4b…`, tests `1038a5f9…`.
- Map: `I-01..I-06/Q-09` remain `REVIEW`; status counts `14 REVIEW / 28 VERIFIED / 7 READY_FOR_LIVE / 24 PENDING`; `Q-02/Q-03` unchanged; `slice-graph.json` absent (no fabrication).
- Diff fdf931e46..HEAD touches only `mca_episodes.py`, `mca_exploration.py`, `nostalgia_worker.py`, tests, evidence/map; no changes to I-03..I-06/Q-09 consumer code, prompts, PERMsoc, settings, or UI/web/JS.
- Branch clean/pushed, base ancestor, `node --check web/app.js` OK, `py_compile` changed files OK, `git diff --check` clean.
- Prior round-2 PASS for Q-02/Q-03 remains preserved; live/preprod evidence residual from round 3 remains unchanged and not accepted by this local recheck.

## Raw logs

- `independent_probe_r4.log` / `independent_probe_r4.py` — reviewer independent production-handler probe (I-02 changed/no-change/single/deferred/PRNG across pools, I-01 success/zero/retry).
- `targeted_tests.log` — new consumer test file + status/QND/MCA10b regression subset.
