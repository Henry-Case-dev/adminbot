# Browser runner: launch channel / explicit executable (2026-12-03)

Scope: the durable Telegram Web runner must be able to launch the installed
Google Chrome (or Edge, or an explicit binary) instead of Playwright's
versioned `ms-playwright/chromium-XXXX` build, whose path changes on every
Playwright update. The durable profile, guards, identity check, single-instance
lock, endpoint publication/discovery, error mapping and operation allowlist
are unchanged.

## What changed

- `tools/telegram_e2e/browser.py`
  - `BrowserLaunch` (channel + absolute executable) and `validate_launch` /
    `resolve_launch_options`; `BrowserTarget` carries and reports it;
    `BrowserSession` forwards `channel` / `executable_path` to
    `launch_persistent_context` and validates before Playwright starts.
- `tools/telegram_e2e/errors.py`: typed `BrowserLaunchConfigError`
  (`unknown_channel`, `executable_not_absolute`, `executable_missing`), raised
  before any launch so a typo never silently falls back to the bundled build.
- `tools/telegram_e2e/browser_gateway.py`: `BrowserGatewayConfig.launch`,
  resolved in `resolve_config`; persistent target wired; `launch` reported in
  the startup JSON, `status`, `diagnose` and the one-shot `check` report;
  `main` exits 2 with the typed error on an invalid value.
- `tools/telegram_e2e/__init__.py`: exports `BrowserLaunch`,
  `BrowserLaunchConfigError`, `resolve_launch_options`.
- `docs/runbook-telegram-e2e-browser-runner.md` and
  `.opencode/skills/adminbot-telegram-e2e/SKILL.md`: channel/executable
  paragraph, scratch-vs-durable profile rule, binary-independent profile.

Contract:

| Variable | Values | Playwright |
| --- | --- | --- |
| `ADMINBOT_E2E_BROWSER_CHANNEL` | `none` (default), `chrome`, `msedge` | `channel` |
| `ADMINBOT_E2E_BROWSER_EXECUTABLE` | absolute path to an existing file | `executable_path` |

Unknown channel or relative/missing executable -> `BrowserLaunchConfigError`
at startup, exit 2, no browser launched, no fallback.

## Tests

`py -3 -m pytest tests -k "telegram_e2e" -q -rs`
-> **206 passed, 4 skipped** (baseline before this change: 194 passed,
4 skipped; the 12 new contract tests are in `tests/test_telegram_e2e_browser.py`
and `tests/test_telegram_e2e_browser_gateway.py`).

Covered: default launch passes exactly `{user_data_dir, headless}` (bundled
build unchanged); `chrome`/`msedge` forwarded as `channel` and trimmed;
explicit binary validated and forwarded without inventing a channel; unknown
channel typed at `resolve_launch_options`, at `resolve_browser_target` and at
`BrowserSession` construction; relative and missing executables typed (path
not echoed); gateway `resolve_config` forwards both variables; invalid channel
makes `main` exit 2 without launching (`BrowserRuntime` never called);
startup payload / `status` / `diagnose` report `launch` and no profile path.

`py -3 -m compileall` -> rc 0. `git diff --check` -> clean.

## Live check (real runner, no sign-in)

Scratch profile `%LOCALAPPDATA%\AdminbotE2E\tmp\channel-check` (never the
durable `profile`), scratch endpoint file under
`%LOCALAPPDATA%\AdminbotE2E\tmp\channel-check-state`, isolated loopback port
`127.0.0.1:0`:

```
ADMINBOT_E2E_BROWSER_CHANNEL=chrome
TELEGRAM_E2E_BROWSER_PROFILE=%LOCALAPPDATA%\AdminbotE2E\tmp\channel-check
ADMINBOT_E2E_ENDPOINT_FILE=%LOCALAPPDATA%\AdminbotE2E\tmp\channel-check-state\endpoint.json
ADMINBOT_E2E_TCP=127.0.0.1:0
```

`browser_gateway serve` startup JSON (verbatim, no secret material):

```json
{"ok": true, "runner": "browser", "endpoint": "tcp:127.0.0.1:65095", "port_fallback": false, "endpoint_published": true, "profile_persistence": "fresh", "launch": {"channel": "chrome", "executable": null}, "state": "not_checked", "identity": null, "hint": "Owner: sign in manually once in the visible browser window. Agents: use `python -m tools.telegram_e2e.gateway_cli --mode local ...`; the runner publishes its loopback endpoint and the CLI discovers it (no port juggling)."}
```

- Installed Chrome `C:\Program Files\Google\Chrome\Application\chrome.exe`
  launched with the scratch `--user-data-dir` and wrote it (`18` entries;
  `profile_present=true`). The durable `profile` was not opened or modified.
- IPC answered over the published loopback endpoint:
  `op=status ok=True duration_ms=31227`, `launch={"channel":"chrome","executable":null}`.
- Telegram reachability: **failed as expected** under the current Red Shield
  split tunnel (browser traffic leaves via `192.168.0.3`; the ISP path to
  Telegram is blocked). `state=transport_unavailable`,
  `reason=transient_network`, `last_failure.reason=transient_network` — a
  network failure, per the existing diagnosis
  (`telegram-e2e-browser-network-diagnosis.md`), not a logout and not a
  channel/executable defect. No VPN setting, extension, personal profile or
  sign-in was touched.
- Clean stop: endpoint file cleared, `serve` `finally` ran (Playwright/Chrome
  closed), no Chrome process with `channel-check` in its command line remains,
  and only the scratch profile/state directories were deleted. The durable
  `state/runner.lock` file remains by design (the OS lock is released on
  process exit).

Deviation: on Windows, `CTRL_BREAK`/`TerminateProcess` to a child kills it
without running `finally`, so the check drove the real
`browser_gateway.serve(config)` (same `resolve_config` env path, runtime,
Playwright launch, IPC server and startup JSON) inside a driver and cancelled
the serve task — the same `finally` a Ctrl+C runs. The driver and its log were
temporary and removed after this evidence was written.

Unrelated observation: at 19:22:04 `explorer.exe` opened a Chrome window on the
durable profile with `--remote-debugging-port=9222`; it was not started or
touched by this check (the scratch run used a different user-data-dir and port).

## Not changed

No second browser path, no second Chromium, no change to the profile guard,
identity comparison, chat guard, lock, endpoint file format, error taxonomy
for transport failures, or the operation allowlist.
