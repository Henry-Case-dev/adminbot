# Independent review — browser runner attach mode (r1)

Status: NEEDS_FIXES. Two blocking contract gaps: CDP port/malformed-URL
validation does not fail fast with `BrowserAttachConfigError`, and
`auth_status` omits the required `launch` field. Read-only review: no product,
test or shared-plan edit; no `browser_gateway serve`, no CDP connection, no
Chrome restart/close, no durable-profile access, no login, no VPN change, no
deploy. All execution happened in an isolated `git archive` checkout of
`b10da22d7` under `%LOCALAPPDATA%\Temp\opencode\review-attach` (removed after
use).

## Identity and scope

- Repository: `C:\Code\Python\adminbot` (master)
- Reviewed code candidate: `b10da22d7` (parent `9adb10224`; base requested
  `07dd8a562`).
- Main HEAD at review time: `113a963b6` (the sign-in evidence commit). That
  commit is informational and was **not** used as code proof; only `b10da22d7`
  code/tests were inspected and executed.
- `b10da22d7`: 10 files, in scope: `tools/telegram_e2e/attach.py`,
  `browser.py`, `browser_gateway.py`, `errors.py`, tests, runbook, skill,
  `AGENTS.md` and the attach evidence. No product code outside
  `tools/telegram_e2e`, tests and docs.
- The main worktree was not used for tests; only untracked media/shop files were
  present, untouched. The durable `%LOCALAPPDATA%\AdminbotE2E\profile` was not
  opened, read for content, written, cleared or attached to; no Chrome/9222
  connection was made.

## Counts and checks (isolated archive)

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q -rs
# 234 passed, 4 skipped
# SKIPPED two worktree-only tests (archive is not a linked worktree)
# SKIPPED real Telethon vote test (telethon not installed)
# SKIPPED live browser smoke (TELEGRAM_E2E_BROWSER_SMOKE opt-in)

py -3 -m compileall -q tools/telegram_e2e   # exit 0
git diff --check 07dd8a562 b10da22d7        # exit 0
git show --check --oneline b10da22d7         # clean
```

No live browser/CDP was launched or contacted by this review. The tests use
fakes/in-process objects for attach; the live smoke is opt-in and was skipped.

## Blocking findings

### B1 — CDP port / malformed URL is not validated before connecting

Check 1 requires a bad CDP port (and by extension a malformed endpoint) to
produce a typed `BrowserAttachConfigError` before any connection or launch.

Actual: `attach.validate_attach_cdp` never reads `parts.port` and does not wrap
`urlsplit` errors. Probes in the archive:

```
validate_attach_cdp("http://127.0.0.1:notaport") -> accepted
validate_attach_cdp("http://127.0.0.1:99999")   -> accepted
validate_attach_cdp("http://127.0.0.1:0")       -> accepted
validate_attach_cdp("http://127.0.0.1:")        -> accepted
urlsplit("http://[::1:9222")                     -> raw ValueError "Invalid IPv6 URL"
```

The same bad endpoint is accepted by `BrowserSession(BrowserTarget(mode=attach,
cdp_url=bad))` and by `browser_gateway.resolve_config` in attach mode (probe:
`resolve_config accepted cdp=http://127.0.0.1:notaport mode=attach`). The
failure is therefore deferred to `BrowserSession._attach_cdp` /
`connect_over_cdp`, where it is wrapped as a runtime
`BrowserAttachError(browser_not_running)` (or a raw `ValueError` for malformed
IPv6), not the required startup config error. An empty/missing port could also
make Playwright target an unintended local service.

The existing tests cover non-loopback, credentials, query/fragment, non-root
path and `not-a-url`, but not a bad/empty/out-of-range port or malformed IPv6.

Minimal fix: inside `validate_attach_cdp`, wrap `urlsplit` in `try/except
ValueError` and access/validate `parts.port` (non-empty, 1..65535) before
returning, raising `BrowserAttachConfigError(reason=invalid_cdp_endpoint)`; add
parameterized tests for `notaport`, `99999`, `0`, trailing colon, missing port,
and malformed IPv6. This is required before the gateway may connect.

### B2 — `auth_status` omits `launch`

Check 4 (and the runbook, skill, `AGENTS.md` item 10 and the attach evidence)
says `launch=null` plus `mode`, `cdp`, `page_url` are reported in startup JSON,
`status`, `auth-status` and `diagnose`. Startup/status/diagnose and
`probe_report` correctly emit `launch` (`None` in attach), but `auth_status`
does not emit the key at all:

```
auth keys = [authorized, cdp, failure, identity, mode, next_action,
             page_authenticated, page_url, profile_persistence,
             profile_present, reason, state, transport]
launch present = False (MISSING)
```

The same omission affects `browser_gateway check` while a runner is live (the
busy path queries `AUTH_STATUS`) and `gateway_cli auth-status`. The test
`test_attach_runtime_never_launches_and_reports_mode_cdp_page` asserts auth
mode/page_url but not `auth["launch"]`, and the builder's own live sample of
`auth-status` also lacks the field, so the docs/evidence overclaim.

Minimal fix: add
`"launch": self.config.launch.as_dict() if self.config.mode == MODE_LAUNCH else None`
to `auth_status` (same conditional as status/diagnose/startup) and assert
`auth["launch"] is None` in attach mode (and the launch object in launch mode).

## Green areas

- Mode config: `ADMINBOT_E2E_BROWSER_MODE` default `launch`; `attach` accepted;
  unknown mode raises `BrowserAttachConfigError(reason=invalid_browser_mode)`
  before profile/runtime. `ADMINBOT_E2E_CDP` defaults to
  `http://127.0.0.1:9222`; non-loopback hosts, bad schemes, credentials,
  query/fragment and non-root paths are typed before any connection. (Port/
  malformed-URL handling is B1.)
- Attach never launches: the only production `launch_persistent_context` call
  is `BrowserSession._launch_persistent`; `BrowserRuntime` selects
  `_open_attach` in attach mode, and `check` in attach mode uses
  `BrowserRuntime`/`BrowserSession` attach. Tests assert
  `launch_persistent_context` is never called and no new tab/context is
  created. There is no fallback launch in the attach branch.
- Page selection: only `https://web.telegram.org/a|k` pages with an optional
  numeric chat fragment are selected; foreign-only and no-page cases raise
  typed `foreign_origin`/`browser_not_running` with
  `next_action=start_the_prepared_adminbot_e2e_chrome_shortcut`; no context/tab
  creation and no foreign-origin navigation.
- Unreachable endpoint: `connect_over_cdp(timeout=min(timeout_ms,5000))` fails
  in a bounded time and maps to `BrowserAttachError(browser_not_running)`; the
  runner stays up, publishes its IPC endpoint and reports the failure. The
  recovery path re-lists CDP targets, picks up a newly opened Telegram Web tab
  without restarting the runner, and with no tab returns the typed state.
- Invariants: allowlisted operations, canonical-chat guard (`open_chat` plus
  `recheck_chat=True`), identity comparison, runner/Scenario locks, profile
  path rules and error taxonomy for transport failures are unchanged. Attach
  uses the same IPC and `ProcessLock`; `check` cannot start a browser.
- Reporting: startup, `status` and `diagnose` include `mode`, `cdp`,
  `page_url`; `launch` is `None` in attach and the launch object in launch
  mode; `page_url` is query/fragment-stripped via the page snapshot. No
  credentials, profile paths or CDP secrets are echoed. `auth_status` only
  misses `launch` (B2).
- Docs/AGENTS: the attach lifecycle, shortcut path, default CDP endpoint,
  loopback-only rule, no-fallback, recovery and no-personal-profile wording
  match the code, except the `auth-status` `launch=null` claim (B2) and the
  unvalidated port/malformed URL gap (B1).

## RED/GREEN proof

In the archive, temporarily making `is_telegram_web_surface` accept every URL
made `test_attach_surface_is_only_telegram_web_chat` **FAIL** (6 cases). After
restoring the file the same test **PASSED** (10 cases), and the full suite
returned 234 passed / 4 skipped. The page-selection test is a real oracle.

## Verdict

**NEEDS_FIXES.** B1 (bad CDP port/malformed endpoint reaches a connection
instead of a typed startup `BrowserAttachConfigError`) and B2 (`auth-status`
omits `launch`, contrary to the explicit output contract and docs) must be
fixed and covered by tests. The attach lifecycle, no-launch guarantee,
selection/recovery, locks/guards and the rest of the reporting are otherwise
correct. The sign-in evidence `113a963b6` was not used as code proof; no live
CDP/profile action was performed.