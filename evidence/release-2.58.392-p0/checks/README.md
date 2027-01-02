# 2.58.392 P0 — raw check artifacts

All commands ran in the isolated container on the release worktree (no production, no SSH,
no real secrets/providers/Telegram). `logs/` keeps raw stdout/exit evidence; JSON reports
record per-check results.

- `pytest-focused.txt`: 303 passed, 7 pre-existing baseline failures (same node IDs fail on
  `pytest-baseline-018e960c1.txt` from extracted base `018e960c1`).
- `pytest-boot.txt`: 12 passed.
- `pytest-release-manifest-qrng.txt`: 49 passed; `version_contract.txt`: VERSION_CONTRACT_OK.
- `node-contracts.txt`: 16 JS contract files rc=0 + `node --check web/app.js`.
- `r4-properties-{backend,node}.json` (40/18), `targeted-{backend,ui-node}.json` (72/31):
  P0-1 R3/R4 property checks rerun on merged code.
- `backend-checks.json` (59), `backend-extra.json` (67), `p01-ui-checks.json` (77 checks,
  13 observations): P0-1 backend/API and Playwright harness. P0-1 browser harness copy
  used `el.checkVisibility()` for the visibility predicate because P0-3 renders the revoke
  control inside a closed `<details>` whose child keeps a layout box in Chromium; visible
  screenshot/`elementFromPoint` showed no user-visible overlap (only summary is clickable).
- `p03-ui/checks.json` (8 scenarios x 11 flags true) and `p03-ui/*.png` (16 screenshots):
  P0-3 Playwright UI check on merged code; `logs/p03-ui.txt`.
- `param-registry-check.txt`, `routes-contract-check.txt`, `syntax.txt`,
  `changed-files.txt`.
