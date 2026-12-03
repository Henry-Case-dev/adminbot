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

## r3 — live A–H deep-link defect (fixed)

The live A–H matrix (`telegram-e2e-live-ah.md`, commit `5290db2c9`) found that a
cold attach/recovery stayed on the Telegram Web chat list and reported
`dom_changed` until the canonical chat was opened by hand. Root cause:
`chat_url()` used the Bot API supergroup id (`#-1005778012842`), but Telegram Web
opens «Тестовая» only with the raw peer id (`#-5778012842`); attach also
returned before waiting for the chat/composer.

### Mapping

`config/test_environment.py` now has the single explicit web mapping:

```python
TEST_CHAT_WEB_PEER_ID: int = -TEST_CHAT_RAW_PEER_ID   # -5778012842
```

`telegram_web.web_peer_id(chat_id)` maps only the canonical test chat; every
other numeric id passes through unchanged. `chat_url()` uses it. `TEST_CHAT_ID`
(`-1005778012842`) remains the Bot API/allowlist id, and `assert_test_chat()`
still rejects the raw peer id as an API target. No handler subtracts
`1000000000000`.

### Attach and recovery

- `_open_attach()` opens the mapped deep link and calls
  `TelegramWebPage.wait_for_chat_surface()` with the bounded
  `ATTACH_CHAT_TIMEOUT_MS = 10000`: success on a visible composer or the exact
  `TEST_CHAT_TITLE`; a real login/QR screen returns immediately.
- On an `unknown` page (the chat-list case), `BrowserRuntime.probe()` opens the
  mapped link once more and waits again before classifying. `dom_changed` is
  only reported after those bounded attempts, never immediately for a chat
  list. This is the path used by `auth-status`, `status` and `_ensure_ready`.
- Guards, identity comparison, locks, profile rules, `mode`/`cdp`/`page_url`/
  `launch` reporting and the error taxonomy are unchanged. No send/sign-in/
  profile operation was added.

### Tests

```
.venv\Scripts\python.exe -m pytest tests -k telegram_e2e -q -rs
247 passed, 4 skipped, 15833 deselected
```

New coverage: `chat_url(TEST_CHAT_ID)`/`open_chat` navigate to
`#-5778012842` while `TEST_CHAT_ID` stays the Bot API id; the explicit mapping
does not alter other ids; attach opens the mapped link and recovers from a fake
chat-list page; bounded timeout produces typed `dom_changed` (not a crash or
endless retry); `wait_for_chat_surface` succeeds on composer/title and returns
false on timeout/login.

RED/GREEN: reverting only the mapping made
`test_chat_url_and_variant_detection` and
`test_open_chat_navigates_to_the_web_peer_deep_link` fail (URL showed
`#-1005778012842`); restoring passed. Disabling only the probe retry made
`test_attach_opens_mapped_chat_and_recovers_from_chat_list` fail
(`state=unknown`); restoring passed. Temporary backups were removed.

### Live transcript (attach mode, authenticated durable profile)

Initial attach (`mode=attach`, `cdp=http://127.0.0.1:9222`, `launch=null`), page
`https://web.telegram.org/k/#-5778012842`:

```json
{"authorized": true, "page_authenticated": true,
 "state": "authenticated", "reason": "composer_visible",
 "mode": "attach", "page_url": "https://web.telegram.org/k/",
 "identity": {"verified": true, "source": "user_auth",
              "expected_user_id": 9191771888, "user_id_matches": true},
 "failure": null, "next_action": "ready"}
```

**Closed tab.** Closed target `670248246B9F9AEAAE07C682D54549C1`; runner PID
`11864` stayed alive. `status` (421 ms):

```json
{"state": "transport_unavailable", "reason": "browser_not_running",
 "page_url": null, "launch": null,
 "last_failure": {"reason": "browser_not_running",
   "detail": "BrowserAttachError",
   "next_action": "start_the_prepared_adminbot_e2e_chrome_shortcut"}}
```

Reopened the prepared shortcut; the **same runner PID** recovered on its own:

```json
{"authorized": true, "page_authenticated": true,
 "state": "authenticated", "reason": "composer_visible",
 "page_url": "https://web.telegram.org/k/", "duration_ms": 10369,
 "identity": {"verified": true, "user_id_matches": true},
 "failure": null, "next_action": "ready"}
```

**Full browser restart.** Stopped only the durable-profile Chrome processes
(`39492` main and its children); CDP went down while runner PID `11864` stayed
alive. `status` (417 ms) reported `transport_unavailable` /
`browser_not_running` with the same shortcut `next_action`. Relaunched the
prepared shortcut; the first `auth-status` (10.5 s bounded wait) returned:

```json
{"authorized": true, "page_authenticated": true,
 "state": "authenticated", "reason": "composer_visible",
 "page_url": "https://web.telegram.org/k/",
 "identity": {"verified": true, "source": "user_auth",
              "expected_user_id": 9191771888, "user_id_matches": true},
 "failure": null, "next_action": "ready"}
```

The recovered tab was at
`https://web.telegram.org/k/#-5778012842`, proving the mapped deep link was
used. No manual click was needed.

`profile\Default\Network\Cookies` stayed `20480` bytes / `2026-12-03 19:45:18`;
the durable profile was not cleared or replaced. No message was sent, no QR was
scanned, no account setting was changed and the personal Chrome profile was not
used.

### r3 checks

```
.venv\Scripts\python.exe -m pytest tests -k telegram_e2e -q -rs
247 passed, 4 skipped, 15833 deselected
.venv\Scripts\python.exe -m compileall -q tools/telegram_e2e config   # rc 0
git diff --check                                                      # rc 0
```

Residual risk: the wait is intentionally bounded at 10 s per attempt; a very
slow Telegram Web load can make the first post-restart `auth-status` take up to
two bounded attempts (about 20 s) before it reports a typed failure. The
explicit web mapping covers the canonical test chat only; other
`ADMINBOT_E2E_ALLOWED_CHAT_IDS` supergroups still pass through unchanged, which
is outside this defect's scope.

## r4 — report the mapped peer id (review `f2e2cbe3`)

The independent live review found one reporting gap: the navigation and recovery
were correct, but `page_url` is intentionally sanitized (`safe_page_url` strips
query and fragment), so `status`/`auth-status`/startup could not confirm the
mapped `#-5778012842` hash.

### Fix

- `page_url` stays sanitized: `https://web.telegram.org/k/`, no fragment/query.
- `PageState` now carries `peer_id`, computed from the **real** page URL by
  `web_peer_id_from_url()`. It returns a value only for an exact numeric
  fragment on `https://web.telegram.org/a|k` with no query; otherwise `None`.
  Token/text fragments, query strings, `#-0` and foreign origins are null.
- `page_peer_id` is emitted in startup JSON, `status.browser`,
  `auth-status`, `diagnose` (via the probe payload) and `probe_report`. All
  existing fields (`mode`, `cdp`, `page_url`, `launch`) are unchanged.
- No fragment content other than the numeric peer id is copied into a report.

### Tests / RED-GREEN

```
.venv\Scripts\python.exe -m pytest tests -k telegram_e2e -q -rs
249 passed, 4 skipped, 15833 deselected
```

New tests cover: numeric fragment → value (`-5778012842`), token/query →
`None`, no fragment → `None`, foreign origin → `None`, `#-0` → `None`, the
snapshot keeping `page_url` sanitized while exposing the numeric peer id, and
attach/startup/status/auth-status/recovery asserting
`page_peer_id == -5778012842`.

### Live check (attach, same authenticated Chrome)

Startup:

```json
{"mode": "attach", "cdp": "http://127.0.0.1:9222",
 "page_url": "https://web.telegram.org/k/",
 "page_peer_id": -5778012842, "launch": null,
 "identity": {"verified": true, "user_id_matches": true}}
```

`status.browser` and `auth-status` both included:

```json
"page_url": "https://web.telegram.org/k/",
"page_peer_id": -5778012842,
"state": "authenticated", "reason": "composer_visible",
"authorized": true, "failure": null, "next_action": "ready"
```

Closed the Telegram Web target; `status` reported `page_peer_id: null` with the
typed `browser_not_running`/shortcut next action. Reopened the prepared
shortcut; the same runner recovered on its own:

```json
"authorized": true, "state": "authenticated",
"reason": "composer_visible",
"page_url": "https://web.telegram.org/k/",
"page_peer_id": -5778012842,
"duration_ms": 10367
```

The raw CDP target was `https://web.telegram.org/k/#-5778012842`. Both this live
recovery and the previous review's C/D recoveries took ~10.5 s, i.e. exactly the
10 s `wait_for_chat_surface` bound; the immediately following
`probe()` mapped-link retry recovered at once, with no `dom_changed` and no
third attempt. The bound is left at 10 s because no real failure path was
observed; the retry is the intended second bounded attempt.

Cookies remained `20480` bytes / `2026-12-03 19:45:18`; no message, QR,
profile/clear, VPN or system change. Runner stopped, endpoint and logs removed;
durable Chrome left running.
