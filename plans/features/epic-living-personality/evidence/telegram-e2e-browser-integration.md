# Telegram E2E — browser transport integration into `master`

Status: integrated. Merge commit `c921d4a29` on `master`; parents
`ac627e8fc` (master) and `7582826a3` (review r3, branch head containing the
approved candidate `9ec315ed3`). Base `013ebf59` is not an ancestor of
`master`, so this is a real merge. The approved worktree stayed clean
(`7582826a3`, no local changes).

## 1. Merge decisions

Only `AGENTS.md` and `.opencode/skills/adminbot-telegram-e2e/SKILL.md` were
changed on both sides; git auto-merged both, and the semantic resolution was
applied by hand. Every `tools/telegram_e2e/*`, `tests/*` and `docs/*` path
takes the approved branch version (master never changed those paths, so no
Telethon code can return).

- `SKILL.md`: removed master's "Deployed gateway (preferred transport for
  subagents)" block. It documented `gateway_cli --mode ssh`, an
  `ADMINBOT_E2E_SSH_*` setup and a persistent Telethon session on the VPS. The
  approved transport retires the SSH relay (`--mode ssh` is a typed
  `transport_retired` path), so the block contradicted the architecture and
  would have sent agents to a dead path. The rest of the skill is the branch's
  browser-only text.
- `AGENTS.md`: the Telegram E2E rule now names the durable Telegram Web
  (Playwright) runner as the only transport (not "two transports", not
  "Telethon preferred"); item 9 describes the local runner + loopback IPC,
  states that `--mode ssh`, `gateway serve` and `--transport telethon` return
  typed `transport_retired`, and points at the browser runbook. Chat-identity,
  secrets, cleanup and correlation clauses are unchanged.
- Historical material that is explicitly marked retired was kept: the old
  gateway runbook header, review r1–r3 and the earlier live-smoke report.

Post-merge audit: `TRANSPORTS=("browser","auto")`; `--transport telethon` is
rejected by argparse; no `login`/`navigate` subcommand; no `open_telethon`,
`connect_client` or `interactive_login`; `--mode ssh` only appears in docs that
describe it as retired; `browser_gateway check` takes `ProcessLock` and returns
`busy` / `reason=runner_active` instead of launching a second Chromium.

## 2. Checks in the merged tree

```
py -3 -m pytest tests -k "telegram_e2e" -q -rs
184 passed, 4 skipped, 15833 deselected in 39.24s
```

Skips (4, all by design):

- `test_profile_in_main_checkout_is_refused_from_worktree` and
  `test_telethon_session_path_uses_the_same_repository_guard` skip with
  "not running from a linked worktree" — they are only reachable from a
  worktree; the approved branch runs them and reported 186 passed / 2 skipped.
  The guarantee they cover (main checkout is refused) was re-verified directly
  in this checkout (§4).
- opt-in live browser smoke (`TELEGRAM_E2E_BROWSER_SMOKE=1`);
- historical Telethon vote test (module not installed).

`py -3 -m compileall` on `tools/telegram_e2e` and the four E2E test modules:
exit 0. `git diff --check` and `git diff --cached --check`: clean.

## 3. Tool environment

- venv: `%USERPROFILE%\.config\opencode\WorkspaceData\tool-venvs\telegram-e2e-web`
  (outside the repo). Installed from `tools/telegram_e2e/requirements.txt`:
  `asyncpg 0.32.0`, `greenlet 3.5.6`, `playwright 1.65.3`. **Telethon is not
  installed.**
- `python -m playwright install chromium` exit 0; `chromium-1255` present under
  `%LOCALAPPDATA%\ms-playwright`.
- Pre-existing venv `tool-venvs\telegram-e2e` still contains `Telethon 1.46.0`
  from the retired architecture; it was left untouched and is not used.
- Canonical root `%LOCALAPPDATA%\AdminbotE2E\{profile,config,logs,tmp,state}`
  created (`tmp\uploads`, `tmp\screenshots` included). The `profile` directory
  already existed from an earlier launch (259 entries, not signed in); it was
  not cleared.

## 4. Path guards (real API, merged code)

`resolve_browser_profile_dir` accepts the canonical
`%LOCALAPPDATA%\AdminbotE2E\profile` and refuses with `SafetyError`:

- `C:\Code\Python\adminbot\prof` (main checkout),
- the approved worktree path,
- `%LOCALAPPDATA%\Temp\tg-prof` (system temp),
- `C:\Windows\Temp\tg-prof`,
- `C:\Users\main\AppData\Local\Google\Chrome\User Data` (outside
  `ADMINBOT_E2E_HOME`).

## 5. Runner verification (no sign-in performed)

`python -m tools.telegram_e2e.browser_gateway serve --tcp 127.0.0.1:8798`.
Port 8798 was used because **8799 is occupied** by an unrelated process (see
§7). Results:

| Check | Result |
|---|---|
| IPC `status` | `ok:true`, `runner.transport=browser`, `canonical_chat.id=-1005778012842`, title «Тестовая» |
| `gateway_cli --mode local auth-status` | honest `authorized:false`, `page_authenticated:false`, `state=transport_unavailable`, `reason=transient_network`, `profile_present:true` |
| `browser_gateway check` while `serve` runs | `code=busy`, `details.reason=runner_active`, exit 6; zero `ms-playwright` Chromium processes before/after — no second browser |
| guard: `gateway_cli --mode ssh status` | `code=transport_retired`, `details.use=browser_runner`, exit 2 |
| guard: scenario with `navigate` | `code=safety_error`, `reason=forbidden_action`, 0 ms |
| guard: scenario with `login` | `code=safety_error`, `reason=forbidden_action`, 0 ms |
| `--transport telethon` | argparse rejects: invalid choice (browser, auto) |
| durable profile use | Chromium wrote `Local State`/`Last Browser`/`Default` in the profile at 17:37:43 |
| stop | runner terminated; no `browser_gateway` process, no `ms-playwright` Chromium, port 8798 free, `ProcessLock` acquirable again, profile directory still present (259 entries) |

`auth-status` reported `transport_unavailable`, not `not_signed_in`, because
Telegram Web could not be loaded in the runner's Chromium (§6). A network/DOM
failure is never mapped to `not_signed_in`, so this is the designed honest
state.

Graceful stop note: `_install_signal_handlers` is a no-op on Windows
(`loop.add_signal_handler` → `NotImplementedError`, swallowed), so the only
graceful path is Ctrl+C in the runner's own console. A background runner
started from a separate shell cannot be sent that event by
`GenerateConsoleCtrlEvent` (verified twice, ignored); the test runner was
therefore terminated and the invariants above were verified afterwards. The
owner's interactive Ctrl+C uses the real console and does exercise the
`finally` shutdown.

## 6. Blocker: Telegram Web is unreachable from newly launched browser processes

`serve` reaches the browser launch, then the navigation to
`https://web.telegram.org/a/#-1005778012842` times out (15 s) and the runner
stays up with `transport_unavailable`, as designed.

Network evidence on this host:

- `curl --interface 10.65.1.126 https://web.telegram.org/` → 200
  (10.65.1.126 is the `redlinks9vl5nws` WireGuard tunnel, Red Shield VPN).
- `curl --interface 192.168.0.3 https://web.telegram.org/` → 000
  (LAN path; Telegram is not reachable there).
- Playwright Chromium, installed Chrome (headless and `channel="chrome"`),
  Edge and a plain `python` socket all time their TCP connect to
  `149.154.167.99:443` / `149.154.166.110:443`; `curl.exe` and .NET
  `TcpClient` succeed, and Telegram Desktop holds established sessions via
  10.65.1.126.
- The already-running Brave process (the `browse` extension) loads
  `web.telegram.org` and `core.telegram.org`; a freshly launched Brave with a
  temp profile does not.

Conclusion: the host's VPN split-tunnel routes newly launched processes to the
LAN path, where Telegram is blocked, while already-running apps stay on the
tunnel. This is an owner-side network configuration, not runner code. Until a
newly launched Chromium gets the VPN route, the one-time sign-in cannot
complete. No VPN setting, profile or credential was changed here.

## 7. Second environment blocker: port 8799

`127.0.0.1:8799` (the runner's default IPC port) is held by an unrelated
`node.exe` static preview server (PID 16108, `vmq-static-server.js` from the
`vmq-provider-admin` worktree, started 29.11). `serve` opens the browser before
binding, so with 8799 occupied the default command opens a window, fails to
bind and exits. Free 8799, or pass `--tcp` and set `ADMINBOT_E2E_TCP`.

## 8. Owner commands

Prerequisite (one-time, before sign-in): make sure a **fresh** browser window
can open `https://web.telegram.org`. Today only already-running processes use
the VPN tunnel, so reconnect Red Shield VPN (so its app list is re-applied) and
confirm the runner's Chromium
(`%LOCALAPPDATA%\ms-playwright\chromium-1255\chrome-win64\chrome.exe`) gets the
tunnel — add it to the VPN's app list if needed, or turn split tunneling off
for the sign-in. Port 8799 must be free as well (§7).

Sign-in (one command, visible Chromium window; nothing is typed or read by an
agent):

```powershell
cd C:\Code\Python\adminbot; & "$env:USERPROFILE\.config\opencode\WorkspaceData\tool-venvs\telegram-e2e-web\Scripts\python.exe" -m tools.telegram_e2e.browser_gateway serve
```

Verification after signing in (second terminal):

```powershell
cd C:\Code\Python\adminbot; & "$env:USERPROFILE\.config\opencode\WorkspaceData\tool-venvs\telegram-e2e-web\Scripts\python.exe" -m tools.telegram_e2e.gateway_cli --mode local auth-status
```

Expected: `authorized=true`, `identity.verified=true`,
`expected_user_id=9191771888`.

## 9. Not done / honest limits

No sign-in, no QR, no codes, no password, no Telegram message, no real chat,
no deploy. Live send/reply/click/vote/cleanup, real identity read from
Telegram Web and profile survival across restarts remain unverified until the
owner signs in once and the network blocker above is cleared.
