# Independent review round 2 — SELF-DIAG-01 continuation `SD1-D6-12`

**Verdict: PASS — engineering release readiness for code commit `0799a74e22d88f4ebcb8cc1c3215f5088280a6b7`.** The round-1 `SD1-D6-12` blocker is resolved: the real local log-backend identity is exposed separately from the GitHub code-check state, the UI renders both labels truthfully, fresh 1440/390 evidence shows both fields, and the map keeps `SD1-D6-12` at `READY_FOR_LIVE` until deployment/live proof. No product or acceptance blocker was found.

- Branch: `feature/self-diag-01-continuation`
- Candidate HEAD: `429e8bdc47a270e83d37600522cf3e8c806b9ce` (tree `febd836f93f40575bc0523552f8223878ba5fb78`)
- D6-12 code commit: `0799a74e22d88f4ebcb8cc1c3215f5088280a6b7`
- Prior code commit (PASS preserved): `2dd98332b10bef7e50909c2c1ca3b5eab0f164ac`
- Base production evidence HEAD: `0c62a5d3b8d39b68768364281715a0a4fcea0f0e` (deployed runtime `d6704b5c13c7ab857fb5b0df0bedce9c60a68162`)
- `0c62a5d3`, `2dd98332`, `0799a74e2` are ancestors of HEAD; worktree clean; `HEAD == origin/feature/self-diag-01-continuation` (`candidate_state.log`).
- Read-only review only; no product edits, deploy, Telegram messages, secrets, production writes, or candidate changes.

## 1. D6-12 code correction `0799a74e2` — PASS

### 1.1 `services/system_logs_fetcher.py` (`backend_identity`, line 261)

- Returns structured fields `available`, `kind`, `backend`, `unit`, `source`, `reason_code`, `last_state`, `last_journal_state`, `used_fallback`.
- Own probe (`probe_log_backend.log`, direct `CheckupLogsFetcher.backend_identity()`):
  - **systemd** (`unit=admin_bot.service`, invocation id present): `kind=systemd`, `backend=systemd_journal`, exact unit/source; no paths/env/secret markers (`PASS systemd_structured`, `PASS systemd_no_leak`).
  - **container** with `env:SECRET-CONTAINER-MARKER-42`: `kind=container`, `backend=container_stream_or_ledger`, `unit=""`; marker appears nowhere in fields (`PASS container_structured_no_marker`).
  - **standalone**: `kind=standalone`, `backend=standalone_stream_or_ledger` (`PASS standalone_structured`).
  - **unrecognized custom kind with path-like unit**: normalized to `kind/backend=unknown`, `unit=""`, source «неизвестно», no path/`github` (`PASS unknown_kind_not_github_no_path`).
  - **identity probe raises** with secret/path text: honest `available=false`, `kind/backend=unknown`, `reason_code=identity_unavailable`, message safe (`PASS probe_exception_unavailable_no_secret`).
  - **last read state**: before first fetch all `None`; after journal `INFO` read `last_state=last_journal_state=info_only`, `used_fallback=false`; after journal failure with ledger fallback `last_state=ok`, `last_journal_state=unreadable`, `used_fallback=true` (`PASS last_state_after_fetch_info_only`, `PASS last_state_fallback_truthful`). Never fabricates a read or backend.
- Does not contain env marker values, host paths, `INVOCATION_ID`, or `describe_source`'s `container_marker` in the production fetcher path.

### 1.2 `web/api/routes.py` (`_self_diag_log_backend` line 5378; payload field line 5647)

- `/api/status/self-diagnosis` adds one field `log_backend`; exact key set is the previous 13 keys plus `log_backend` (`PASS payload_preserves_existing_keys`).
- With `CheckupLogsFetcher` via `checkup_probe_deps().logs_fetcher`: `log_backend` is `systemd_journal`/`admin_bot.service`; `code_check` remains separate `{"source_read_enabled": true, "provider": "github", "repo_origin": "Henry-Case-dev/adminbot"}`; `github` never appears inside `log_backend` (`PASS payload_log_backend_separate`).
- No fetcher anywhere (`ProbeDeps.logs_fetcher=None`, `handlers.checkup._fetcher=None`): honest `available=false`, `kind/backend=unknown`, `reason_code=no_log_backend`, not GitHub (`PASS payload_unavailable_not_github`).
- Raised/absent `backend_identity` with a `describe_source` fallback: still produces structured kind/backend and does not leak exception text (`PASS payload_raising_fetcher_fallback_structured_no_secret`).

**Nonblocking hardening observation (not a production/D6-12 blocker).** The fallback at `routes.py:5424-5450` calls `fetcher.describe_source()` when a fetcher has no `backend_identity` or raises. For a synthetic legacy/old-interface fetcher whose `describe_source()` returns `container (env:LEAK-MARKER-999) ...`, the API `source` echoed that marker (one extra probe assertion failed: `FAIL legacy_describe_container_no_env_marker` in `probe_log_backend.log`). The production object is always the updated `CheckupLogsFetcher` (bot.py:770), which has `backend_identity()` and catches probe exceptions internally, so the real path is safe; recommend removing the marker from the fallback `source` as small follow-up hardening.

### 1.3 UI `web/index.html` / `web/app.js`

- `web/index.html:22351-22363` has separate `data-self-diagnosis-log-backend` (helper `selfDiagLogBackendLabel()`, optional `last_state`) and `data-self-diagnosis-code-check` (helper `selfDiagCodeCheckLabel()`, source-read state, repo). Old `лог-бэкенд: {{ ... code_check.provider }}` is gone.
- `web/app.js` helpers map only real `log_backend.backend` values (`systemd_journal`, container/standalone stream-or-ledger, `unknown`) and `code_check.provider` (`github`, `local_snapshot`); missing/`available:false`/unknown return «неизвестно» and never «github».
- Own JS probe (`probe_js_label.log`, 13/13 PASS): systemd/container/standalone labels, unavailable, unknown kind, legacy payload without `log_backend` (shows «неизвестно», code-check still GitHub), empty payload, unknown provider; template blocks inspected separately — log block contains no `code_check`, no `github`, and no old conflated label.
- Candidate JS/static checks (`js_tests.log`): `SELF-DIAG-LOG-BACKEND-UI-OK`, `SELF-DIAG-HARD-RULES-TEXT-OK`, `METHODS-DUP-KEYS-OK blocks=11 keys=2527 duplicate-problems=0 behavioral=ok`, `node --check web/app.js` OK.

### 1.4 Own rendered UI probe (`probe_ui_render.log`, 18/18 PASS)

Rendered actual candidate `web/index.html` + `web/app.js` via Playwright/Chromium with production-shaped payload (production runtime/code_check + `log_backend` systemd identity `admin_bot.service`) at **1440×900** and **390×844**, clicking the real `[data-self-diagnosis-refresh]` button:

- Both viewports render exact separate lines:
  - `Лог-бэкенд: системный журнал systemd (admin_bot.service)`
  - `Проверка кода: GitHub · чтение кода: включено · repo: Henry-Case-dev/adminbot`
- Both elements are visible inside the viewport and inside the self-diagnosis block (`log_backend_visible/code_check_visible = true`); no horizontal overflow (`document/body/block/fields = 0 px`); no page errors; no JS console errors (only existing Telegram/WebGL stub warnings); zero non-GET requests/POST/PUT; zero secret markers in DOM; no false `лог-бэкенд: github`.
- Evidence screenshots (`status-1440.png`, `status-390.png`, `access-1440.png`, `access-390.png`) SHA256-match `checks.json`; visually `status-1440` now shows the self-diagnosis block with both lines, `status-390` likewise. `checks.json` `render_basis` truthfully labels this as local candidate render with production payload + service identity, not a deployed production render. One benign 404 console entry at 1440 is recorded truthfully in checks/README.

## 2. Tests, compile, diff, golden

- Focused 20-file pytest (`pytest_focused_20.log`): **617 passed, 0 failed** (2 dependency warnings) on HEAD `429e8bd` (same code as `0799a74e2`; subsequent commit only docs/evidence). Matches README/checks.
- Golden dry-run (`golden_dry_run.log`): **cases=37 passed=37 failed=0 skipped=0 error=0 false_diagnosis=0**, rc 0, `code=429e8bd... dirty=False`; no DB write. (Checks note records the run at code commit `0799a74e2`; rerun at evidence HEAD yields same 37/37.)
- `py_compile` changed Python files and `git diff --check` clean; worktree clean after runs (`compileall_changed.log`, `diff_check.log`, `candidate_state.log`).
- Changed files vs base are only the intended 20: code (`services/system_logs_fetcher.py`, `web/api/routes.py`, `web/index.html`, `web/app.js`), 6 test files, map + 6 continuation evidence files. No changes to prompts/personality/style/settings/PERMsoc/owner_inputs (explicit protected diff empty). `2dd98332b` code (`runtime_probes.py`, `diagnostic_collector.py`) is unchanged since that commit.

## 3. Map / evidence verification

- `requirements-map.json`: 183 items / **136 required**; **124 VERIFIED / 12 READY_FOR_LIVE** (`evidence_reconciliation.log`).
- `SD1-D6-12` (L00362) is **`READY_FOR_LIVE`** in map, `continuation_2_58_379` and `row_results`, with residual deploy/live check; not prematurely VERIFIED. `remaining_ready_source_ids` (12) and `verified_source_ids` (10) exactly match `row_results` verdicts.
- vs base: only 10 source rows moved `READY_FOR_LIVE→VERIFIED` (L00029, L00093, L00100, L00282, L00344, L00367, L00378, L00505, L00506, L00507; GRAL-04 has two lines L00100/L00507); D6-12 stays READY. All 183 historical evidence entries preserved; `prior_code_fix_commit=2dd98332b…` and its round-1 PASS record preserved; `continuation_commit_deployed=false`.
- Hashes: map `artifact_sha256`/`checks_sha256` match current README/checks; 4 screenshot hashes match files.
- Audit-count discrepancy fixed: README/map/checks all state audit endpoint **10** records (`checks.json production_read_only.audit.count=10`) and `policy.effective_state.audit_records=9` (sequential read-only snapshot); no stale 8-vs-6 claim remains.
- Missing historical artifact list: checks list exactly covers all **31** required-row artifact paths absent from the current tree (`DERIVED_MISSING 31 == CHECKS_MISSING 31`, `evidence_reconciliation.log`).

### 3.1 Nonblocking evidence-accuracy corrections (do not change D6-12/product acceptance)

1. **Missing-history note understates matches.** README/checks say 28 paths match map SHA in Git history and 3 (`d0-discovery.md`, `plan.md`, `slice-graph.json`) were not found/matched. Independent `git log --all`/blob-hash check found `plan.md` at `e0ab96f5…` with map SHA `8cd4a0ff…` and `slice-graph.json` at `e0ab96f5…` with map SHA `2cb5197b…`; `d0-discovery.md` content matches map SHA `4f891cd2…` at `plans/features/self-diag-01/d0-discovery.md` in `33812f43…` (map path has extra `evidence/`). Thus **30/31 match at exact path, and 31/31 content-match in Git history**; checks `sha_match_in_git_history` flags/`actual_sha256` for `plan.md`/`slice-graph.json` reflect only the later `d7e43d0b` blob. This is an evidence-hygiene inaccuracy, not lost evidence; historical artifacts are recoverable.
2. **Stale focused count in one continuation observation.** Map L00093 `SD1-EVD-01` continuation/evidence/row_results still says «612 focused passed» (3 occurrences in map), while actual final run and README/checks say **617 passed**. Actual evidence/status VERIFIED is not weakened; wording should be synchronized in a future evidence edit.

## 4. Acceptance / residuals

- **`0799a74e2`**: safe for next release/deploy from independent code/tests/UI/render evidence; D6-12 blocker closed.
- **Deployment/live residual**: `0799a74e2` (and `2dd98332b`) is **not deployed**; production 2.58.379 (`d6704b5c`) still returns `/api/status/self-diagnosis` without `log_backend` and serves the old `лог-бэкенд: github` UI. After deploying both commits, verify production payload `log_backend` (`systemd_journal`, `admin_bot.service`) and live Overview 1440/390 with separate labels, then D6-12 may move to VERIFIED. `D7-04` still awaits this review/Orchestrator update; live Telegram/LLM/post-deploy rows remain external `READY_FOR_LIVE` residuals (12 rows incl. D6-12).
- No prompt/PERMsoc/settings changes; no production writes/deploy performed in this review.

## Evidence files (round 2)

- `REVIEW.md`
- `candidate_state.log`, `evidence_reconciliation.log`
- `probe_log_backend.log`, `probe_js_label.log`, `probe_ui_render.log`
- `pytest_focused_20.log`, `golden_dry_run.log`, `js_tests.log`, `compileall_changed.log`, `diff_check.log`
