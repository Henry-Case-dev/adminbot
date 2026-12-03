# Independent review — browser runner launch channel / explicit binary (r1)

Status: APPROVED. No blocking finding. Read-only review: no product, test or
shared-plan edit; no live browser launch, no sign-in, no VPN change, no
personal profile. The main checkout was not used for tests and its product files were not
modified; all execution happened in an isolated `git archive` checkout of
`07dd8a562` under `%LOCALAPPDATA%\Temp\opencode\review-channel` (removed after
use).

## Identity and scope

- Repository: `C:\Code\Python\adminbot` (master)
- Candidate HEAD: `07dd8a562d64dea1d81808c612de95d6a54765e4`
- Base requested: `330f17e1b`; commit parent is `85ee07c11` (a docs-only
  network-diagnosis commit between the base and the candidate).
- Commit `07dd8a562`: 9 files, in scope: `tools/telegram_e2e/browser.py`,
  `browser_gateway.py`, `errors.py`, `__init__.py`, tests, runbook, skill and
  the channel evidence. No product code outside `tools/telegram_e2e`, tests and
  docs.
- At review time the main checkout also had uncommitted builder edits in
  `tools/telegram_e2e/browser.py`, `browser_gateway.py` and `errors.py`; they were not read as part of
  this candidate, not tested, and not included in the evidence commit.

## Counts and checks

In the isolated archive:

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q -rs
# 206 passed, 4 skipped
# SKIPPED two worktree-only tests (archive is not a linked worktree)
# SKIPPED real Telethon vote test (telethon not installed)
# SKIPPED live browser smoke (TELEGRAM_E2E_BROWSER_SMOKE opt-in)

py -3 -m compileall -q tools/telegram_e2e   # exit 0
git diff --check 330f17e1b 07dd8a562        # exit 0
git show --check --oneline 07dd8a562         # clean
```

The two worktree-only tests skipped in the archive exactly as expected; the
other two skips are the historical Telethon test and the opt-in live smoke.
No live browser was launched by this review.

## 1. Configuration — GREEN

- `browser.py` defines `ADMINBOT_E2E_BROWSER_CHANNEL` (`none|chrome|msedge`,
  default `none`) and `ADMINBOT_E2E_BROWSER_EXECUTABLE` (absolute existing
  file). `BrowserLaunch.launch_kwargs()` returns `{}` for the default and adds
  `channel` and/or `executable_path` otherwise. `BrowserTarget` carries the
  launch; `BrowserSession.__init__` validates it before Playwright starts.
- Exactly one call exists in the production package:
  `BrowserSession._launch_persistent` → `chromium.launch_persistent_context`
  (`browser.py:482`). It starts from
  `{user_data_dir, headless}` and only then updates the kwargs with the launch
  settings. The default therefore passes exactly `{user_data_dir, headless}`
  with channel/executable None, as before.
- Invalid values fail before any launch and make the gateway exit 2. Probes in
  the archive (`browser_gateway serve` with a bad environment, no browser):
  - `ADMINBOT_E2E_BROWSER_CHANNEL=firefox` → `BrowserLaunchConfigError:
    ADMINBOT_E2E_BROWSER_CHANNEL must be one of none, chrome, msedge`, exit 2.
  - `ADMINBOT_E2E_BROWSER_EXECUTABLE=chrome.exe` → absolute-path error, exit 2.
  - a missing absolute executable → existing-file error, exit 2; the supplied
    path was not echoed.
  `browser_gateway.main` catches `BrowserLaunchConfigError` and returns 2;
  `resolve_config` validates before `ProcessLock`, runtime or browser creation.
  The tests also prove `BrowserRuntime` is never constructed on an invalid
  channel and that the error reason is typed, not printed as a path.
- No secret path is echoed: the invalid-config messages contain only the
  variable name and a fixed reason; the missing executable path was checked and
  is absent. A valid explicit executable path is reported as launch state
  (required for observability; it is a binary path, not a credential).

## 2. No collateral change — GREEN

`profile` resolution/guards, identity comparison, the single-instance
`ProcessLock`, endpoint publication/discovery, operation dispatch and the
transport error mapping are untouched by `07dd8a562`. The only additions are
`BrowserGatewayConfig.launch`, the `BrowserTarget.launch` field/reporting and
the startup/report fields. `resolve_browser_target` still uses the same
`resolve_browser_profile_dir`; `BrowserSession` keeps the CDP attach path
separate and does not pass launch kwargs on attach. There is no second browser
or second Chromium path, and no attach/launch mixing in this commit.

## 3. Reporting — GREEN

- Startup JSON: `_startup_payload` includes
  `"launch": {"channel": ..., "executable": ...}` and no profile path.
- `status`: `browser.launch` (tested); `diagnose`: top-level `launch` (tested).
- `browser_gateway check` (normal stopped-runner path) uses `probe_report`,
  which includes `launch`. A fake-runtime check probe printed
  `"launch": {"channel": "chrome", "executable": null}` without launching.
- Tests assert no profile path in startup/status/diagnose. The launch report
  contains the binary path when explicitly configured; that is the requested
  observable state, not a credential.

## 4. Tests and RED/GREEN — GREEN

Full suite in the archive: **206 passed, 4 skipped** as listed above;
`compileall` and `git diff --check` clean.

RED proof (in the archive, restored afterwards): removing
`kwargs.update(self.launch.launch_kwargs())` from
`BrowserSession._launch_persistent` makes
`test_channel_is_forwarded_to_playwright` **FAIL**; restoring the line makes it
**PASS**. After restoration the full suite again returned 206 passed / 4
skipped. The channel/executable validation tests are therefore genuine oracles,
not tautologies.

## 5. Docs and skill — GREEN with minor wording notes

`docs/runbook-telegram-e2e-browser-runner.md` and the skill document
`ADMINBOT_E2E_BROWSER_CHANNEL=none|chrome|msedge`,
`ADMINBOT_E2E_BROWSER_EXECUTABLE=<absolute existing file>`, fail-fast typed
errors/exit 2, startup/status/diagnose reporting, the scratch-profile rule and
the binary-independent durable profile. The skill and runbook are consistent
with the code.

Minor non-blocking wording: the docs say a scratch profile "must still live
under `ADMINBOT_E2E_HOME\tmp\<name>` (the profile guard rejects anything else)".
The guard actually accepts any path under `ADMINBOT_E2E_HOME` (not only `tmp`)
while still rejecting repo/temp/outside-root paths. Using `tmp` is the correct
policy; the parenthetical is stricter than the code. Also, the claim that
switching channel/executable keeps the signed-in session is a design claim; the
builder's evidence live check used a fresh scratch profile and no sign-in, so
this review did not independently verify sign-in survival across binaries.

Also, `browser_gateway check` while a runner is live uses `auth_status`, which
does not include `launch`; the normal (stopped-runner) `check` does. The
documented owner procedure uses `check` only when stopped, so this is a
consistency follow-up, not a blocker.

## Scope / isolation

- `07dd8a562` changes only `tools/telegram_e2e`, tests, runbook, skill and the
  channel evidence; no product code.
- The review made no login, no VPN change, no personal-profile access and no
  live browser launch. The invalid-config CLI probes exited before browser
  creation; the tests use fakes/in-process sockets.
- The builder evidence contains a live Chrome check with a scratch profile; it
  was not re-run by this review and is not treated as independently verified
  live proof.

## Verdict

**APPROVED.** The channel/executable configuration reaches exactly one
`launch_persistent_context`, the default launch is unchanged, invalid
configurations fail fast with a typed non-echoing error and exit 2, the
profile/identity/lock/endpoint behaviour is unchanged, and launch state is
reported where required. No blocking finding. The scratch-profile wording and
the live-signin-survival claim are non-blocking documentation/evidence notes.