# VMQ-ONTO-01 round 5 — targeted recheck: I-02 no-change QAN draw

## Verdict

**PASS — engineering release readiness confirmed for VMQ candidate code `deb5874d36b3c465b017a990ad307ec53d3d7798` (reviewed branch HEAD `797786ef802b6d500e7be3f1091fdfd5ea95f9dd`, docs/evidence follow-up only).**

The round-4 I-02 blocker is fixed on the real consumer path: a no-change
baseline-index-0 QAN draw now keeps selection/order/content/year_lines/text/
prompt identical to the deterministic baseline, reports
`selection_changed=false` and `decision_delivered=false`, emits no
`decision_delivered` or `published` event, and `_emit_qan_persisted` skips it.
Changed valid draws still change actual output and emit truthful
selected→decision_delivered events. Prior I-01/I-03..I-06/Q-09 PASS and all
preserved contracts were rechecked.

Reviewed state (read-only):
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/vmq-onto-01-3689dd92710d-e899d6c5`;
- Branch `feature/vmq-onto-01-continuation`; HEAD `797786ef802b6d500e7be3f1091fdfd5ea95f9dd`, tree `109462a527ca80a1d9b0a740b09570e73d2de283`;
- `HEAD == origin/feature/vmq-onto-01-continuation`, worktree clean;
- product code candidate `deb5874d36b3c465b017a990ad307ec53d3d7798` (root fix) and prior `f325da69e` are ancestors; base production 2.58.381 `ef156bd5c` is ancestor;
- no product edits/deploy/real Telegram/paid calls/external provider calls/secrets by reviewer.

## 1. I-02 no-change / changed / single / deferred verification

Own independent probe (`independent_probe_r5.py` / `.log`) ran the real
`NostalgiaWorker._pick_candidate` on temporary SQLite with only the external
random-source boundary scripted, checking actual candidate episodes/order/
lines/text and `build_nostalgia_user` prompt (not a helper).

For pool sizes **2, 3, 4, 5**:
- **No-change baseline index 0** (`u=0.0` and `u=0.001`): actual output equals
  the no-draw control for `shown_refs`, episode order/content, `year_lines`,
  `text`, and prompt SHA-256; direction has `selection_changed=false`,
  `decision_delivered=false`, `applied=false`, `applied_focus_ref=None`;
  candidate `_qan_influence` says false; persisted event list contains only
  `selected` (`decision_delivered=false`, `selection_changed=false`,
  `published_or_persisted=false`); no `decision_delivered`/`published` stage
  and no `published_or_persisted=true`. Calling `_emit_qan_persisted` appends
  zero pending/DB events and adds no published event.
- **Changed valid draw** (`u=0.99`): `shown_refs`, order, `year_lines`, `text`
  and prompt SHA-256 all differ from baseline; direction has
  `selection_changed=true`, `decision_delivered=true`; events are exactly
  ordered `selected` (decision false) → `decision_delivered` (decision true,
  chosen equals first shown ref); no published event before confirmed emit;
  after explicit emit the published event reports
  `decision_delivered=true`, `published_or_persisted=true`, evidence refs equal
  shown episodes.
- **PRNG source** changed draw reports `actual_source=pseudorandom`,
  `actual_provider=local_prng`, changed output/truthful events; PRNG no-change
  draw reports selection/decision false and only selected event.
- **Single eligible episode** (pool 1): one baseline episode, no direction key,
  no influence events, empty `_qan_influence`, no event after emit.
- **Deferred draw** (provider unavailable): only `selected` silent
  `random_fallback` event with `selection_changed=false`,
  `decision_delivered=false`, `published_or_persisted=false`; deferred
  direction metadata; no decision/published event and no event after emit.
- **Exploration disabled/denied** pool 4: no direction key, no events, no
  influence, no event after emit.

Additional probes preserved:
- Original round-3 `independent_probe1.py` re-run (`original_independent_probe1.log`):
  no-change draw `0.1` selection/decision false + only selected; changed draw
  `0.6` changed refs/year_lines/text + selected→decision; deferred decision
  false; I-05 primary/silent and I-06 manual scope preserved.
- Candidate evidence probe re-run with external output path
  (`candidate_probe_rerun.log`): `different_output=true`,
  `no_change_truthful=true`, `changed_truthful=true`, single no influence.
- Round-4 independent probe re-run (`round4_independent_probe.log`): I-02
  draws/deferred and I-01 archive success/zero-duplicate behavior preserved.

## 2. Preserved prior PASS and evidence honesty

- `tests/test_vmq_q1_consumer_influence.py`: **14 passed** (`tests14.log`) —
  includes I-01 archive success/zero/retry, I-02 pools 2/3/4/5 + deferred +
  single, I-03 ordinary sleep, I-04 deep sleep, I-05 initiative/silence,
  I-06 meme, Q-09 same-pool.
- Targeted regression (new test + `test_mca10b_random_applications_block_a/
  b/c/d_round1041` + `test_status_service` + `test_qnd_event_path` +
  `test_qnd_publication` + `test_nostalgia_proactive_recall.py::test_direction_draw_picks_boundary_slot_only`):
  **131 passed** (`regression131.log`).
- Artifact hashes in `summary.json` match disk: README
  `d7286260…`, probe JSON `8ed01abb…`, probe script `6c894fa6…`, tests
  `2cfa5ee7…` (`map_evidence_check.log`).
- Map truth (`map_evidence_check.log`): I-01..I-06/Q-09 remain `REVIEW`;
  total required counts **14 REVIEW / 28 VERIFIED / 7 READY_FOR_LIVE / 24
  PENDING** (72 additional requirements + required VMQ-A-01); Q-02/Q-03 remain
  `PENDING`; no inflated `VERIFIED`; `plans/features/vmq-onto-01/slice-graph.json`
  absent and no slice-graph file added in base..HEAD.
- Diff base..HEAD touches only VMQ consumer/evidence/map/test files; no
  prompts, personality/Style, settings, PERMsoc, web/UI/JS or DB migration
  changes. `APP_VERSION` remains `2.58.381`; release evidence/probes note no
  deploy/version bump.
- `node --check web/app.js` OK; `py_compile` changed modules/test/probe OK;
  `git diff --check` clean (`branch_identity_checks.log`, earlier checks).
- Live residual is honest and not accepted here: real preprod
  `consumer-*.json` / `same-pool-influence.json` artifacts and real
  Telegram/broadcast publication remain pending; IBM/QPU Q-04/QM-08 remains
  `blocked_external`; no production/network/IBM/paid calls performed.

## 3. Updated AGENTS architecture re-evaluation

- The fix is a general truthful-effect condition based on actual chosen focus
  vs deterministic baseline/order/output; no example-specific names, numbers,
  topics, action order, hidden prompt hint or private branch for a test case.
- Only existing `NostalgiaWorker`/`mca_exploration` event path is used; no
  second router/catalog/planner/provider, no new provider IDs/tables/scheduler,
  no prompt/personality/settings/PERMsoc changes, no fake success or forced
  publication. Real consumer output and event ordering are verified; tests use
  real production handlers with only external provider/SQLite boundaries.
- No concrete gap found in the affected area; no new workflow/procedure/quota
  introduced.

## Raw files

- `REVIEW.md` — this review.
- `independent_probe_r5.py` + `independent_probe_r5.log` — own no-change/changed/
  single/deferred/denied/PRNG pool 2/3/4/5 consumer probe.
- `original_independent_probe1.log`, `candidate_probe_rerun.log`,
  `round4_independent_probe.log` — prior/candidate probes re-run.
- `tests14.log`, `regression131.log`.
- `map_evidence_check.log`, `branch_identity_checks.log`.
