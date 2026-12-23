# Independent review — SELF-DIAG-01 continuation candidate

**Verdict: FAIL for candidate release/acceptance readiness (one concrete map/evidence blocker: `SD1-D6-12` is marked VERIFIED on a rendered UI that shows a false/missing log-backend identity). The code fix in `2dd98332b` itself is independently verified and safe for the next release/deploy.**

- Branch: `feature/self-diag-01-continuation`
- Candidate HEAD: `c1643c0acbced6cb88e92d06fbffe93b31b119ef` (tree `58e8e5aad115fdc278986dd0fbf32565e7f617aa`)
- Code commit: `2dd98332b10bef7e50909c2c1ca3b5eab0f164ac`
- Base production evidence HEAD: `0c62a5d3b8d39b68768364281715a0a4fcea0f0e` (deployed runtime `d6704b5c13c7ab857fb5b0df0bedce9c60a68162`); code commit and base are ancestors. Worktree clean; `HEAD == origin/feature/self-diag-01-continuation`.
- Changed files vs base: 14 (2 product code, 5 tests, `requirements-map.json`, 6 new evidence files). No prompts, PERMsoc/plugin, settings/version, or unrelated runtime files changed.
- Read-only review only; no product edits, deploy, real Telegram/Stars, secrets, or production writes.

## 1. Code fix `2dd98332b` — PASS

- **`services/diagnostic_collector.py`**: `collect_for_checkup()` now passes `include_commits=True` in the existing `ProbeContext.arguments`; only existing `deploy.identity` consumption is affected. No new agent/orchestrator/tool-loop/store/DDL/flag.
- **`services/runtime_probes.py`**: `_probe_deploy_identity` performs one bounded `recent_commits(..., limit=5)` attempt through the existing `deploy_identity.recent_commits` (internal fixed git argv/shell=False/3s timeout), retains sanitized structured commits plus scalar `commits_attempted/code/reason/basis_kind/basis_sha/count/latest_sha/summary`, applies the existing redactor to commit subjects, reports `not_checked=["commits"]` on failure/timeout/invalid result, and leaves ordinary `deploy.identity` (without `include_commits`) unchanged. No tree/diff walk was added.
- **Own probe** (`probe_runtime_probes.log`, **12/12 PASS**):
  - success invokes collector exactly once with `limit=5`, truncates >5 items to 5, strips newlines/caps subject at 200, summary ≤400, exposes all required scalars and removes `commits_since_deploy` from `not_checked`;
  - secret `sk-live-review-SECRET-987654321` in a commit subject is redacted with `redaction.redacted_fields>=1`; absent from facts, bundle JSON, facts text, and captured logs;
  - real temp git repo: exactly one `git log --no-show-signature --format=%H%x1f%ct%x1f%s -n 5 <sha>` command, no diff/ls-tree/rev-list/show/tree commands, 5 commits, deployed commit marked `deployed=true`, facts/facts_text contain `commits_attempted=True`, `commits_count=5`, `commits_latest_sha`;
  - ordinary `deploy.identity` without `include_commits` does not call `recent_commits` and keeps old `not_checked=("commits_since_deploy",)`;
  - collector exception, actual `asyncio.wait_for` timeout (returned ~2.0s), `None`, string, and `code=unknown` results all stay honest with `commits_attempted=True`, count 0, `commits` in `not_checked`; exception text/secret never leaked.
- **Tests/verification**:
  - new tests are meaningful and additive (`tests/test_diagnostic_probes.py` +149 lines; real-git assertions in `test_deploy_identity_d4c.py`; stale doubles fixed in `test_deploy_identity_d4b.py`/`test_selfdiag_ac11_config_uptime.py`/`test_checkup_contract.py` without weakening assertions; observed base `source_reader.py` already returns canonical `provider_unavailable/self_source_unavailable`);
  - focused 20-file pytest command (`pytest_focused_20.log`): **612 passed, 0 failed**;
  - `scripts.record_self_diag_golden --dry-run` (`golden_dry_run.log`): **37/37 passed, false_diagnosis=0**, rc 0, no DB write (reports HEAD `c1643c0ac…` because the run is at the later evidence-only commit; same code);
  - P0/R05/R06/shop smoke (`pytest_p0_r05_r06_shop_smoke.log`): **91 passed**;
  - compileall changed files, `node --check web/app.js`, `git diff --check` all clean; map artifact/checks SHA256 values match files; requirements map 183 items/136 required: **125 VERIFIED / 11 READY_FOR_LIVE**; exactly 11 rows (10 unique req_id, GRAL-04 duplicate) moved, zero historical evidence entries removed.
- **Production status**: production `2.58.379` runtime `d6704b5c` still has the pre-fix `collect_for_checkup` (`arguments={}`), so the fix is not deployed yet (expected). `0c62a5d3` vs `d6704b5c` differs only in `evidence/release-2.58.379-shop/*`; production read-only evidence is internally consistent, `pg_before==pg_after`, settings/prompt fingerprints preserved, no secret markers and no write/POST evidence.

## 2. Concrete blocker — `SD1-D6-12` marked VERIFIED without matching UI/payload proof

**Requirement** (`requirements-map.json` L00362 / `SD1-D6-12`): the Overview module must show real source status, last observed, runtime type, PID, uptime, deployed_sha, **log backend identity**, **GitHub code-check state**, last successful analysis, and missing-evidence summary.

**Observed production evidence / UI**:

- Production `checks.json` `production_read_only.selfdiagnosis` contains `runtime` and `code_check = {"source_read_enabled": true, "provider": "github", "repo_origin": "Henry-Case-dev/adminbot"}`, and **no log-backend field anywhere** (`PAYLOAD_HAS_LOG_BACKEND_FIELD False`).
- `web/index.html:22352` renders:
  `лог-бэкенд: {{ (selfDiag.code_check && selfDiag.code_check.provider) || '—' }}`
  so the production UI literally shows **`лог-бэкенд: github`** (`checks.json` `ui_render.runs[*].status.runtime_text`), presenting the GitHub source-code provider as the log backend. This violates the owner acceptance and Law 11 truthful-state requirement; the actual local log backend identity (systemd/journal/stdout/ledger) is neither exposed by the payload nor shown.
- The desktop screenshot `status-1440.png` is captured at the top of the Status page and does not show the self-diagnosis block at all; the 390 screenshot/checks DOM text shows the block but with the false `лог-бэкенд: github` line. Thus the README/map claim that production rendered 1440/390 UI demonstrates D6-12 acceptance is overstated.
- **Required correction before closing D6-12**: either expose the actual log-backend identity in `/api/status/self-diagnosis` and render it separately from GitHub code-check state (with fresh 1440/390 evidence), or keep `SD1-D6-12` at `READY_FOR_LIVE` with this exact residual. Until then, `115/22→125/11` cannot honestly count L00362 as VERIFIED.

Nonblocking evidence notes (not the primary blocker): `checks.json` records `audit.count=6` while README/map L00367 says “audit 8 records” (the UI audit text captured later shows 8 lines; timestamp/API-vs-UI difference); among the 22 reconciled rows, 31 referenced historical evidence paths are absent (10 review/binding/deploy artifacts are enumerated and all 10 SHA-match map in `origin/e2e-vote-poll-selector-1` / in Git history, while 21 old JSON evidence paths are also absent but not enumerated); README mentions only three verified hashes although all ten match. These are documentation/evidence hygiene items, not product regressions.

## 3. Acceptance / closure status

- **Code change `2dd98332b`**: safe for the next release/deploy; no further code fix required for D4-09/D6-07 based on independent probes and focused tests.
- **D4-09 / D6-07**: correctly left `READY_FOR_LIVE` — production 2.58.379 lacks `2dd98332b`; next condition is deploy next release, run a real VPS checkup/`collect_for_checkup` bundle, verify `logs + process/memory/jobs + identity + bounded commits` and `commits_attempted/code/not_checked/redaction`.
- **Remaining 11 READY_FOR_LIVE** (`SEM-08`, `D4-09`, `D5-05`, `D6-02`, `GRAL-06`, `D6-04`, `D6-06`, `D6-07`, `D6-19`, `D7-03`, `D7-04`): exact residual/next conditions are honest and live-only/conditional; no fake PASS for live Telegram/LLM behavior; D6-19 production golden write was correctly not performed read-only; D7-04 records awaiting independent review (this review found the D6-12 blocker above).
- No prompt/personality/Style/settings/PERMsoc files changed vs base; existing P0/R05/R06/shop smoke passed; production read-only evidence shows no mutations/secrets. Live Telegram/Stars/real-LLM and actual post-deploy checkup remain external residuals.

## Evidence files

- `probe_runtime_probes.log`, `pytest_focused_20.log`, `golden_dry_run.log`, `pytest_p0_r05_r06_shop_smoke.log`
- `evidence_reconciliation.log`, `compileall_changed.log`, `diff_check.log`
