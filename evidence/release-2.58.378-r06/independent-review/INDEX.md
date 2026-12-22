# R06 release 2.58.378 — independent review evidence copies

Reviewed candidate: branch `feature/r06-personality-all-replies`,
HEAD `566b41423ed027fc07d9b4f9f3617045c308d815`
(tree `566b41423`, code commit `8bd5c8da73d7a66bf1eb27870f9cc730c577e080`),
base/2.58.377 comparison `08a7af46d6b45f15c4cd11cda49784a2917b62df`
(deployed 2.58.377 product `60589314862a6b55cf62f9d89d8f7e37e69168e0`).

Independent PASS: `round4-recheck5/REVIEW.md` — targeted recheck of the
factcheck HTML→plain fallback provenance fix on the final candidate. Round 4
`round4/REVIEW.md` records the earlier consolidated review (FAIL at that
point) plus independently confirmed working mechanisms, 73-ID / 231-run
matrix, baseline probes and the focused-regression status that the
round-4-recheck5 PASS builds upon.

## Full original evidence location (outside repository)

The Reviewer's full working artifacts remain at
`/workspace/adminbot/evidence/review-source-inputs-r06/` (not copied wholesale
to Git because raw stderr/stream logs are large; no secrets/private data are
present in the copied subset):

- `round4-recheck5/` — `REVIEW.md`, `probe_recheck5_fallback.py`,
  `probe_recheck5_fallback_exact.py`, `probe_recheck5_extra.py`,
  `raw_factcheck_fallback.json`, `raw_fallback5.json`, `raw_extra5.json`,
  `raw_probe4.json`, `raw_pytest_r06.txt`, `behavioral_check/`, `sim_check/`.
- `round4/` — `REVIEW.md`, `probe_round4_b1.py`, `probe_round4_b1_routes.py`,
  `probe_round4_b2.py`, `probe_round4_behavioral.py`,
  `probe_round4_mechanisms.py`, `probe_round4_pinned.py`,
  `probe_round4_scenarios.py`, `probe_round4_unavailable.py`,
  `probe_v04_calls.py`, `run_release_checks.sh`, and raw probe/check outputs
  `raw_*.json`, `raw_b1_routes.json`, `raw_pytest_r06.txt`,
  `raw_pytest_focused.txt`, `raw_pytest_summary_recheck.txt`,
  `raw_release_checks.txt`, `sim_check/`, `behavioral_check/`.

## Copied key artifacts

- `round4-recheck5/`: `REVIEW.md`, `raw_pytest_r06.txt` (26 passed),
  `raw_factcheck_fallback.json`, `raw_fallback5.json`, `raw_extra5.json`,
  `raw_probe4.json`, `behavioral_check/behavioral-eval-report.{json,md}`
  (honest `blocked_no_product_llm`, 72 samples), `sim_check/scenario-results.
  {json,md}` (73 IDs / 231 runs / 231 PASS).
- `round4/`: `REVIEW.md`, key compact raw probes
  (`raw_b1_routes.json`, `raw_mechanisms.json`, `raw_pinned.json`,
  `raw_unavailable.json`, `raw_behavioral_probe.json`,
  `raw_scenarios_probe.json`, `raw_baseline_before.json`,
  `raw_baseline_after.json`), `raw_pytest_r06.txt`,
  `raw_pytest_focused.txt`, `raw_pytest_summary_recheck.txt`,
  `raw_release_checks.txt`, and probe/reproduce scripts
  (`probe_round4_b1_routes.py`, `probe_round4_behavioral.py`,
  `probe_round4_pinned.py`, `run_release_checks.sh`).

## Boundary

Independent engineering review PASS covers the R06 target candidate and the
release metadata delta checked in this release. It does not claim:

- live real product-LLM semantic behavioural acceptance (72 samples remain
  `blocked_no_product_llm` / NOT_VERIFIED without a configured product model);
- real Telegram client observations;
- the shop private-window/addressee work, which continues on its separate
  branch and is not included in 2.58.378.
