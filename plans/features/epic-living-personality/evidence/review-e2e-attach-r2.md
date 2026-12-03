# Independent review — attach corrective (r2)

Status: APPROVED. Both blocking r1 findings (B1 CDP port/malformed-URL
validation, B2 `auth-status` launch field) are fixed and independently
RED/GREEN proven; no new blocking finding. Read-only review: no product, test
or shared-plan edit; no `browser_gateway serve`, no CDP connection, no Chrome
restart/close, no durable-profile access, no login/VPN/deploy. All execution
happened in an isolated `git archive` checkout of `96ee84c42` under
`%LOCALAPPDATA%\Temp\opencode\review-attach-r2` (removed after use).

## Identity and scope

- Repository: `C:\Code\Python\adminbot` (master)
- Candidate HEAD: `96ee84c4287a5d672bde49666d3be26aaf072ccc`
- Parent: `a65edaf0a` (the r1 review evidence commit); previous code candidate
  `b10da22d7`, base `07dd8a562`.
- Candidate commit: 5 files: `tools/telegram_e2e/attach.py`,
  `browser_gateway.py`, two test files and the attach evidence. No product code,
  no runbook/skill/AGENTS change is needed for this corrective; the existing
  docs already described the intended behaviour.
- The main worktree was not used for tests; only untracked media/shop files were
  present and untouched. The durable
  `%LOCALAPPDATA%\AdminbotE2E\profile`, Chrome and CDP 9222 were not touched;
  the live A–H run was not disturbed. The sign-in evidence `113a963b6` was not
  used as code proof.

## Counts / checks (isolated archive)

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q -rs
# 241 passed, 4 skipped
# SKIPPED two worktree-only tests (archive is not a linked worktree)
# SKIPPED real Telethon vote test (telethon not installed)
# SKIPPED live browser smoke (TELEGRAM_E2E_BROWSER_SMOKE opt-in)

py -3 -m compileall -q tools/telegram_e2e   # exit 0
git diff --check a65edaf0a 96ee84c42        # exit 0
git show --check --oneline 96ee84c42         # clean
```

No live browser or CDP endpoint was launched or contacted; attach tests use
fakes/in-process objects and the live smoke remained skipped.

## B1 — CDP port/malformed URL validation — GREEN

`attach.validate_attach_cdp` now:

- wraps `urlsplit` in `try/except ValueError` and raises
  `BrowserAttachConfigError(reason=invalid_cdp_endpoint)` for malformed URLs
  (including `http://[::1:9222`);
- reads `parts.port` in a guarded block, requires an explicit numeric port and
  enforces `1..65535`;
- keeps the existing non-loopback host, scheme, credentials, query/fragment and
  non-root path rejections.

Independent archive probes through the pure validator, a direct
`BrowserSession(BrowserTarget(mode=attach, cdp_url=...))` and
`resolve_config` in attach mode:

```
notaport, 99999, 0, "http://127.0.0.1:", "http://127.0.0.1", "http://[::1:9222"
  -> BrowserAttachConfigError(invalid_cdp_endpoint) in all three paths
http://127.0.0.1:9222, http://localhost:9333, http://[::1]:9222 -> accepted
```

The new parameterized test `test_attach_bad_cdp_port_or_url_is_typed` covers
all six bad values through both the validator and the direct session
constructor; `test_attach_config_is_typed_and_fails_before_connect` covers the
bad port through `resolve_config`/`main(check)`. Non-loopback/scheme/
credentials/query/fragment/path tests remain green. No connection or launch is
reached.

## B2 — `auth-status` launch field — GREEN

`BrowserRuntime.auth_status` now emits the same conditional field as
`status`/`diagnose`/startup:

```python
"launch": self.config.launch.as_dict() if self.config.mode == MODE_LAUNCH else None
```

Tests assert:
- attach mode: `auth["launch"] is None` (and mode/cdp/page_url present);
- launch mode: `auth["launch"] == {"channel": "msedge", "executable": None}`
  with no profile path in the auth report.

`gateway_cli auth-status` and `browser_gateway check` (both AUTH_STATUS users,
including the check busy path) inherit the field; no other auth semantics
changed.

## No collateral change

The commit diff is limited to attach config validation, the auth-status launch
field, tests and the attach evidence. Attach page selection, no-launch
behaviour, page-closed recovery, guards, identity, locks, profile rules,
status/diagnose/startup fields and the transport error taxonomy are untouched.
The full suite passes 241/4, including all previous launch/attach/endpoint/
guard tests. No second launch or browser path was introduced.

## RED/GREEN proof

- **B1:** temporarily returning early before the port block in
  `validate_attach_cdp` made `test_attach_bad_cdp_port_or_url_is_typed` fail
  5/6 (the malformed IPv6 case still failed through the `urlsplit` guard);
  restoring the file made all 6 pass. This proves the new port validation is a
  real oracle.
- **B2:** temporarily deleting the `auth_status` launch block made
  `test_attach_runtime_never_launches_and_reports_mode_cdp_page` and
  `test_status_and_diagnose_report_launch_without_profile_paths` fail; restoring
  the block made both pass.
- After restoration the full suite returned 241 passed / 4 skipped, and
  `compileall`/`git diff --check` were clean.

## Docs/evidence

The attach evidence's r2 section accurately describes the two fixes and their
coverage. The runbook, skill and `AGENTS.md` item 10 already claimed the port/
`auth-status` contract; the code now matches those claims. No documentation
change was required for this corrective.

## Verdict

**APPROVED.** B1 and B2 are fixed, independently exercised, and proven by
tests that fail without the corrections. The attach runtime's no-launch,
selection/recovery, guard/lock/profile invariants and reporting are unchanged
apart from the intended `launch` field. No blocking finding.