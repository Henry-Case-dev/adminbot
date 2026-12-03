# Telegram E2E browser runner: attach mode (2026-12-03)

Base commit: `07dd8a562` (channel/executable launch support). The parent of
this candidate is `9adb10224`, a docs-only independent review of that launch
change; it contains no code changes to the runner.
Candidate: the commit that contains this file (no rewrite of `07dd8a562` or
`9adb10224`).

Scope: separate the browser lifecycle from the gateway lifecycle so Chrome can
be started by the interactive user/Explorer and the runner merely attaches over
loopback CDP. No login, no QR scan, no message send, no VPN/firewall/DNS change,
no profile reset. The durable profile and the prepared shortcut were reused as
they were.

## Why

`telegram-e2e-browser-network-diagnosis.md` proved that the same Chrome and
profile reach Telegram Web when started through the prepared Explorer shortcut
(connections from the VPN tunnel `10.65.1.126`) and time out when started from
the agent process tree (SYN from `192.168.0.3`). The launch chain, not the
binary or the profile, decides the routing. The gateway must therefore stop
owning the browser launch on this host.

## Design

- `ADMINBOT_E2E_BROWSER_MODE=launch` (default) keeps the previous behaviour:
  the gateway starts the durable persistent profile.
- `ADMINBOT_E2E_BROWSER_MODE=attach` starts no browser. It validates
  `ADMINBOT_E2E_CDP` (default `http://127.0.0.1:9222`) as a loopback-only
  DevTools root and connects with `playwright.chromium.connect_over_cdp`.
  `localhost`, `127.0.0.1` and `::1` are accepted; a non-loopback host,
  credentials, query/fragment or non-root path is a typed
  `BrowserAttachConfigError` (exit 2) before any connection.
- The attached page must already be `https://web.telegram.org/k/` or `/a/`
  (numeric chat fragments are allowed). A missing endpoint is typed
  `browser_not_running`; a browser with only foreign tabs is typed
  `foreign_origin`. Both carry
  `next_action=start_the_prepared_adminbot_e2e_chrome_shortcut`.
- Attach mode never creates a context or a tab, never closes the owner's page,
  never clears the profile and never launches a fallback browser.
- A closed page is recovered by re-listing CDP targets on the next probe and
  selecting a new Telegram Web tab when one appears; with none, the runner
  stays up and reports the typed state.
- `status`, `auth-status`, `diagnose` and the startup JSON expose `mode`, the
  loopback `cdp` and `page_url`; `launch` is `null` in attach mode.
- `check` runs through the same attach runtime, so it never starts a second
  Chromium and keeps the existing lock/IPC busy behaviour.
- Security: CDP is loopback-only and is never proxied through the gateway IPC.
  Agents keep using the same allowlisted `gateway_cli` operations. The fixed
  port (9222) is an explicit trade-off: DevTools is unauthenticated and must
  never be bound to a non-loopback interface.

Files: `tools/telegram_e2e/attach.py` (new pure config/URL selection),
`browser.py` (attach selection/recovery), `browser_gateway.py`
(config/runtime/output), `errors.py` (typed attach errors), tests, runbook,
skill and `AGENTS.md`.

## Automated tests

Full mandatory suite, project interpreter, from the repository root:

```
.venv\Scripts\python.exe -m pytest tests -k telegram_e2e -q
234 passed, 4 skipped, 15833 deselected
```

Baseline before this change was `206 passed, 4 skipped`; the 28 new tests cover:

- attach selects a Telegram Web `/k/` or `/a/` page and calls
  `connect_over_cdp`; `launch_persistent_context` is never called and the
  owner's page is never closed;
- unreachable endpoint -> `BrowserAttachError(reason=browser_not_running)` with
  the shortcut next action and a bounded connect timeout;
- foreign origin -> `foreign_origin`, no new page/context;
- no page -> `browser_not_running`;
- non-loopback/invalid `ADMINBOT_E2E_CDP` and unknown mode are typed and fail
  before any runtime is created;
- page-closed recovery at the session level (re-list new CDP target) and at the
  gateway runtime level (`ensure_session` re-attaches, no launch);
- `check` in attach mode uses the attach runtime and respects the lock;
- attached-page operations keep the same canonical-chat and mutating-action
  identity guards (`recheck_chat=True`, expected identity required);
- startup/status/auth-status/diagnose report `mode`, `cdp`, `page_url` and
  `launch=null` without profile paths;
- launch mode stays unchanged (existing 206 tests).

Compile and whitespace checks:

```
.venv\Scripts\python.exe -m compileall -q tools/telegram_e2e   # rc 0
git diff --check                                               # rc 0
```

## Live check on this host (2026-12-03)

Environment: installed Chrome `157.0.8103.79`, prepared shortcut
`%LOCALAPPDATA%\AdminbotE2E\config\Adminbot E2E Chrome.lnk`, durable profile
`%LOCALAPPDATA%\AdminbotE2E\profile`. No personal profile, no sign-in, no QR,
no send, no VPN/firewall/DNS change. CDP endpoint `http://127.0.0.1:9222`.

### 1. Foreign origin is refused (before opening Telegram Web)

The running Chrome exposed only `https://core.telegram.org/bots`:

```
python -m tools.telegram_e2e.browser_gateway check
RC=5
"state": "transport_unavailable"
"reason": "foreign_origin"
"failure": {"reason": "foreign_origin", "detail": "BrowserAttachError",
            "next_action": "start_the_prepared_adminbot_e2e_chrome_shortcut"}
"mode": "attach", "cdp": "http://127.0.0.1:9222", "launch": null
```

### 2. Attach after the prepared shortcut starts Telegram Web

Opening the shortcut created a normal Chrome tab:

```
title: Telegram Web
url:   https://web.telegram.org/k/
```

`browser_gateway serve` (attach mode) printed startup JSON:

```
"mode": "attach",
"cdp": "http://127.0.0.1:9222",
"page_url": "https://web.telegram.org/k/",
"launch": null,
"last_failure": {"reason": "not_signed_in", "next_action": "verify_attached_tab_or_interactive_login"}
```

`gateway_cli --mode local status`:

```
browser.mode       = attach
browser.cdp        = http://127.0.0.1:9222
browser.page_url   = https://web.telegram.org/k/
browser.state      = login_required
browser.launch     = null
canonical_chat     = -1005778012842 / «Тестовая»
```

`gateway_cli --mode local auth-status` (honest pre-auth state):

```
authorized        = false
page_authenticated= false
mode              = attach
cdp               = http://127.0.0.1:9222
page_url          = https://web.telegram.org/k/
state             = login_required
failure.reason    = not_signed_in
next_action       = verify_attached_tab_or_interactive_login
```

The profile is not signed in, so `authorized=false` is correct and no login
screen was treated as a revocation.

### 3. Page-closed recovery

Closed the Telegram Web target through the DevTools target list. Next `status`:

```
browser.state          = transport_unavailable
browser.reason         = foreign_origin   # the only remaining page was core.telegram.org
browser.last_failure.next_action = start_the_prepared_adminbot_e2e_chrome_shortcut
runner pid 24664 still alive
```

Reopened the prepared shortcut; the next `status` recovered automatically on
the same gateway process:

```
browser.state    = login_required
browser.page_url = https://web.telegram.org/k/
title            = Telegram Web
```

### 4. Gateway restart re-attaches

Stopped and restarted `browser_gateway serve` in attach mode. New startup JSON
again reported `mode=attach`, `cdp=http://127.0.0.1:9222`,
`page_url=https://web.telegram.org/k/`, `launch=null`; `auth-status` again
reported `authorized=false`, `login_required`, `not_signed_in` against the live
tab.

### 5. Unreachable endpoint is typed, fast, and the runner stays up

A `serve` process started with `ADMINBOT_E2E_CDP=http://127.0.0.1:9223` (no
listener) stayed alive and published its IPC endpoint; its startup JSON was:

```
"mode": "attach", "cdp": "http://127.0.0.1:9223", "page_url": null,
"state": "transport_unavailable",
"last_failure": {"reason": "browser_not_running", "detail": "BrowserAttachError",
                 "next_action": "start_the_prepared_adminbot_e2e_chrome_shortcut"},
"launch": null
```

`browser_gateway check` with the same port returned in ~1 s:

```
RC=5
"reason": "browser_not_running"
"failure": {"reason": "browser_not_running", "detail": "BrowserAttachError",
            "next_action": "start_the_prepared_adminbot_e2e_chrome_shortcut"}
```

No hang, no retry loop, no launch.

### 6. Durable profile intact

`profile\Default\Network\Cookies` kept `Length=20480` and
`LastWriteTime=2026-12-03 16:04:29` across attach, page close/reopen and
gateway restart; file count stayed 861. The runner never wrote credentials,
never cleared the profile and never used a personal profile.

## Pre-auth acceptance status

Attach-mode engineering acceptance is complete: mode/config validation,
connect/select, typed failures, recovery, restart, outputs, tests and docs are
covered. The remaining external step is the same single interactive sign-in on
the dedicated test account, which is a credential action that must be performed
by the owner in the visible browser (no QR/code ever passes through an agent).
After that, the existing identity (`9191771888`) and canonical-chat checks can
be verified through `auth-status`; no new engineering work is implied by this
step.

## r2 — fixes for independent review `a65edaf0`

The independent review of `b10da22d7` (`review-e2e-attach-r1.md`) raised two
blocking findings. The r2 candidate is the commit containing this note; its
parent is `a65edaf0` (review evidence only, no code). No live browser, CDP
endpoint or durable profile was touched while making or testing these fixes;
all verification below used fakes/unit tests only.

### B1 — CDP endpoint validation (fixed)

`validate_attach_cdp` now:

- wraps `urlsplit` in `try/except ValueError` and raises
  `BrowserAttachConfigError(reason="invalid_cdp_endpoint")` for a malformed URL
  (including malformed IPv6 such as `http://[::1:9222`);
- requires an explicit numeric `parts.port` in `1..65535`: `notaport`, `99999`,
  `0`, `:`, and a missing port are all typed config errors;
- keeps rejecting non-loopback hosts (`non_loopback_cdp`), non-http(s)/ws(s)
  schemes, credentials, query/fragment and non-root paths.

The check runs both in `resolve_config` (attach mode) and in the direct
`BrowserSession(BrowserTarget(mode=attach, cdp_url=...))` constructor, before
any Playwright import/connection/launch.

Coverage: `test_attach_bad_cdp_port_or_url_is_typed` is parameterized over
`http://127.0.0.1:notaport`, `:99999`, `:0`, `http://127.0.0.1:`,
`http://127.0.0.1`, `http://[::1:9222`; each asserts both the pure validator and
the direct session constructor raise the typed reason. Valid controls
`http://127.0.0.1:9222`, `http://localhost:9333`, `http://[::1]:9222` remain
accepted. `test_attach_config_is_typed_and_fails_before_connect` also covers
`http://127.0.0.1:notaport` through `resolve_config`/`main(check)`.

### B2 — `auth_status` launch field (fixed)

`auth_status` now emits the same conditional field as `status`, `diagnose` and
startup:

```python
"launch": self.config.launch.as_dict() if self.config.mode == MODE_LAUNCH else None
```

`gateway_cli auth-status` and `browser_gateway check` (AUTH_STATUS) inherit it.
Tests assert `auth["launch"] is None` in attach mode and the effective launch
object (`{"channel": "msedge", "executable": None}`) in launch mode; the
launch-mode test also asserts no profile path leaks into the auth report.

### RED/GREEN evidence

- B1: temporarily removing the `urlsplit` wrap and port validation made
  `test_attach_bad_cdp_port_or_url_is_typed` fail **6/6** (raw `ValueError` for
  malformed IPv6; the other five were accepted). Restoring the file (SHA256
  verified against a temporary backup) made it **6 passed**.
- B2: temporarily removing the `auth_status` launch block made
  `test_attach_runtime_never_launches_and_reports_mode_cdp_page` and
  `test_status_and_diagnose_report_launch_without_profile_paths` fail with
  `KeyError: 'launch'`. Restoring the file made both **passed**.

### r2 checks

```
.venv\Scripts\python.exe -m pytest tests -k telegram_e2e -q -rs
241 passed, 4 skipped, 15833 deselected
.venv\Scripts\python.exe -m compileall -q tools/telegram_e2e   # rc 0
git diff --check                                               # rc 0
```

The four skips are unchanged and environmental: two linked-worktree tests (main
checkout is not a linked worktree), the opt-in live browser smoke, and the
real-Telethon vote test (Telethon retired/not installed). No live browser or
durable-profile action was performed for this r2 fix.
