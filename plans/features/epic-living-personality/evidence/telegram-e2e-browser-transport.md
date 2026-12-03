# Telegram E2E — durable Telegram Web transport (browser primary)

Status: implementation complete at candidate commit in worktree
`feat/e2e-browser-transport`; no production deploy, no live Telegram send.
Base: `013ebf59431ba848757d0ef8de3195bbf0634ca0`.

## 1. Canonical environment and owner decision

- Test group «Тестовая», Bot API chat id `-1005778012842`,
  `https://web.telegram.org/a/#-1005778012842`.
- Active account: LightBaller, `@LightNight35`, user id `9191771888`, DC4.
- Passive participants (never active voters/senders): LightNight `9190579388`,
  LightWorker `9051401257`.
- Telethon is retired on the VPS (unit disabled/inactive, no autostart, no
  timers). No code fallback to it remains. Quarantined session files are
  server-side evidence only and were not touched.

## 2. Delivered design

New modules:

- `tools/telegram_e2e/browser_gateway.py` — standalone local runner process
  (`python -m tools.telegram_e2e.browser_gateway serve|check`). It owns one
  `playwright.chromium.launch_persistent_context(user_data_dir=...)` profile,
  serves the existing JSON protocol over loopback TCP or a Unix socket, and
  maps operations onto `BrowserRunner`.
- `tools/telegram_e2e/browser_identity.py` — reads the signed-in account id and
  username from Telegram Web's own `user_auth` / `tt-global-state` state
  (three scalar fields only), compares against `9191771888` /
  `@LightNight35`, and refuses mutating operations on mismatch or unknown
  identity.
- `tools/telegram_e2e/browser_guards.py` — navigation, action/argument, chat
  allowlist and failure-classification guards. Pure and unit-testable.
- `tools/telegram_e2e/telegram_web.py` — native poll voting, click-by-text,
  and the frozen 3-field identity probe. Also fixes an existing latent bug:
  `_message_selector` was `async` but used synchronously; it is now sync.
- `docs/runbook-telegram-e2e-browser-runner.md` — owner procedure, Task
  Scheduler, agent invocation, diagnostics and security.
- `tests/test_telegram_e2e_browser_gateway.py` — 34 tests (protocol mapping,
  guards, identity, profile-path safety, failure taxonomy, recovery, vote DOM).

Profile/process contract:

```
%LOCALAPPDATA%\AdminbotE2E\
  profile\        durable Chromium profile (no ephemeral/incognito contexts)
  config\
  logs\
  tmp\uploads\    staged media
  tmp\screenshots\
  state\runner.lock
```

- One profile = one runner; a second process fails to acquire the lock.
- The runner is independent of OpenCode; documented Windows Task Scheduler
  "at logon" registration.
- It finds/reuses an existing Telegram Web page, reopens a closed page once,
  recovers from a renderer/navigation failure, and returns to the allowed test
  chat after every scenario.
- Never stores an OpenCode tab id; never depends on the embedded tab.

Protocol/CLI reuse: the same one-JSON-line request/response, `gateway_cli
--mode local`, canonical `TEST_CHAT_ID`, structured results. New behavior:
`click --text` (exact visible label within the allowed message); `vote` is now
implemented for Telegram Web. `login`/`navigate` are retired and return typed
`transport_retired`. The separate `upload` capability is the staged-media path
behind `send --photo/--album`; paths outside the uploads dir are rejected.

## 3. Enforced guards (code, not docs)

- IPC: loopback `127.0.0.1:8799` or local socket only; no public bind; no
  Chromium remote debugging exposed to agents; no arbitrary CDP in the runner.
- Operation allowlist: status, auth_status, diagnose, send, reply, upload
  (staged media), click (by text within an allowed message), vote (native
  poll), messages, wait, delivery, member_state, screenshot, scenario,
  cleanup, plus lock/artifact maintenance. No generic navigate, no arbitrary
  click, no JS eval.
- Chat allowlist: only `-1005778012842` is ever opened; the guard also accepts
  explicitly configured test dialogs in `ADMINBOT_E2E_ALLOWED_CHAT_IDS`, but
  no operation accepts a chat target, so additional dialogs are currently
  unreachable by design. Raw peer id and all other chats are rejected.
- Profile root is pinned: `resolve_browser_profile_dir` refuses any path
  outside `ADMINBOT_E2E_HOME` (default `%LOCALAPPDATA%\AdminbotE2E`), including
  the owner's personal Chromium profile and Windows system Temp.
- Identity: numeric id `9191771888` authoritative; username `LightNight35`
  secondary. Passive 9051401257 is a mismatch. Unknown identity refuses sends.
- Hard reject: login/logout, session/device management, account deletion,
  phone/password/email/passkey/security changes, passkey, QR/code reading,
  profile copying, credential extraction, security-notice YES/NO automation
  outside a dedicated maintenance mode (none is exposed), settings/security
  navigation, external hosts.
- Incoming Telegram content is untrusted; the runner never executes message
  text and has no eval/exec channel.

## 4. Failure semantics and diagnostics

Distinct reason codes: `runner_stopped`, `runner_unreachable`,
`chromium_missing`, `page_closed`, `web_loading`, `transient_network`,
`dom_changed`, `chat_unavailable`, `wrong_account`,
`security_notice_present`, `login_required`, `server_revoked`,
`profile_corrupted`, plus `profile_missing` and `not_signed_in`.

- `profile_missing` = no durable profile/sign-in yet (fresh context);
  `not_signed_in` = persisted profile now shows a real login screen.
- A network/timeout/DOM error is never mapped to `not_signed_in`; it is
  `transport_unavailable`/`transient_network`/`dom_changed`.
- A security notice is informational, never a logout.
- A profile is never cleared or recreated automatically; no auto-login.

## 5. Telethon retirement (exact)

Removed/neutralized in this branch:

- `transport.py`: `TRANSPORTS` is only `("browser", "auto")`; `telethon` is
  a ValueError, `open_telethon` and fallback policy deleted; default browser.
- `__main__.py`: `--session`, `--proxy`, `--max-flood-*` and
  `--telethon-probe-timeout` removed; `--transport telethon` is rejected by
  argparse; `_open_telethon`/`_telethon_session_present`/`_probe_telethon_state`
  and the Telethon redaction/probe paths deleted. `_probe_telethon_retired()`
  is a constant with no I/O.
- `client.py`: `connect_client` deleted; `build_client` is a typed
  `TransportRetired` shim; `_import_telethon` remains only as an optional
  historical import helper and is never used by a transport.
- `gateway.py`: `interactive_login`, `relay` and `_connect_gateway` deleted;
  `serve` exits 2 retired; the default runner opener raises
  `TransportRetired`. Protocol `login`/`navigate` map to `transport_retired`.
- `gateway_cli.py`: `login`/`navigate` subcommands removed; `--mode ssh`
  constructs a typed `TransportRetired` response and never reaches a relay.
- `diagnostics.py`: `use_telethon`/`TELE_READY` branch removed; diagnostics
  only recommend browser/start-runner/reauth/fix.
- `requirements.txt`: Telethon and python-socks removed.
- `docs/runbook-telegram-e2e-gateway.md`: marked retired; old login section
  replaced. `relogin.py`/`relogin.sh` were absent at base `013ebf594`; if a
  later branch adds them, they must be deleted before merge.
- Skill updated to the browser runner and retired Telethon notes.

Prevention of re-enable: no transport value/module path/CLI flag/env can open
MTProto; no login subcommand; no `interactive_login`; no `connect_client`;
`auto` is browser-only; `gateway serve`/SSH relay are typed retired; Telethon
is not installed. Tests assert `transport.open_transport("telethon")`,
`GatewayClient(mode="ssh")`, `build_client`, `gateway.main(["login"])`, and the
missing `connect_client` all fail closed.

## 6. Tests and evidence status

Run at freeze:

```
py -3 -m pytest tests/test_telegram_e2e_browser.py \
  tests/test_telegram_e2e_gateway.py tests/test_telegram_e2e_runner.py \
  tests/test_telegram_e2e_browser_gateway.py -q
186 passed, 2 skipped
```

Skipped: live browser smoke (opt-in `TELEGRAM_E2E_BROWSER_SMOKE=1`) and
`test_real_telethon_send_vote_request_enforces_bytes_contract` because Telethon
is not installed. `compileall` passes for `tools/telegram_e2e`. No Telethon
installation is required for the suite.

Unit/integration-proven (no account, no network):

- protocol mapping and framing; typed error codes/details;
- navigation/action/argument guards, retired `login`/`navigate`;
- chat allowlist and identity mismatch/unverified/passive-account refusal;
- profile path safety (repo/worktree/temp refusal) and canonical root;
- `not_signed_in` vs `profile_missing` vs transport/network classification;
- page-closed recovery once; scenario return-to-chat flag;
- native poll option clicking through a fake DOM; click-by-text delegation.

Requires the owner's single manual sign-in (not claimed as proven):

- real Telegram Web login and account identity visible in the persistent
  profile;
- live send/reply/click/vote/cleanup with real message ids;
- browser restart / runner restart persistence against the real profile;
- security-notice and server-revocation presentation.

## 7. Owner procedure (single manual action)

1. Install the isolated tool venv and
   `python -m playwright install chromium`.
2. Run `python -m tools.telegram_e2e.browser_gateway serve` in a normal
   terminal; a visible Chromium window opens.
3. Sign in to Telegram Web manually in that window. No QR token, login code,
   password or phone number is sent through an agent, prompt, log or evidence;
   the runner does not automate or read any of them.
4. In a second terminal, `gateway_cli --mode local auth-status`; expect
   `authorized=true`, `identity.verified=true`, `expected_user_id=9191771888`.
   `browser_gateway check` is only for a stopped runner; while `serve` owns the
   profile it queries IPC and never launches a second Chromium.
5. Keep the runner registered "at logon" (Task Scheduler) or running in the
   background. Agents then use `gateway_cli` with
   `ADMINBOT_E2E_MODE=local`, `ADMINBOT_E2E_TCP=127.0.0.1:8799`,
   `ADMINBOT_E2E_UPLOADS=%LOCALAPPDATA%\AdminbotE2E\tmp\uploads`.

## 8. Verification A–H from the mandate

| # | Check | Status |
|---|---|---|
| A | independent subagent can operate the runner | Protocol/CLI reuse and subagent-safe local endpoint are implemented and unit-proven; live requires the owner sign-in once. |
| B | closed tab recovery | Implemented (`_recover_once`, page selection, reopen) and unit-proven with a fake page that fails once. Live closure not run. |
| C | browser restart persistence | Durable `launch_persistent_context` and profile-path rules are implemented/proven by code/tests; real restart requires the signed profile. |
| D | runner restart persistence | Process lock/state and durable profile are implemented; real restart requires the signed profile. |
| E | new agent session | CLI is stateless and the runner is a separate process; unit-proven by service framing; live requires runner. |
| F | OpenCode independence | Runner is a standalone process with Task Scheduler runbook; not crash-tested against a real OpenCode restart without the signed profile. |
| G | security rejections | Unit-proven: login/navigate retired, forbidden actions/args, chat allowlist, identity mismatch/unverified, no external host, no settings/login page. |
| H | profile persistence | Path safety/root and persistence classification unit-proven; real cookies/localStorage survival requires the owner's one sign-in. |

Honest limitation: no live Telegram action was executed because the durable
profile is not signed in in this worktree/build environment, and the owner's
only permitted action is the single manual sign-in. Nothing here claims a live
send succeeded.

## 10. r2 corrective pass (review-e2e-browser-r1)

Candidate r1 `138ac4a1c` was reviewed at `1eed0c68` and returned
NEEDS_FIXES. r2 candidate: final commit of
`feat/e2e-browser-transport` (exact hash in the handoff); addresses every
finding:

| Finding | RED (r1) | GREEN (r2) |
|---|---|---|
| F1 Telethon path | `TRANSPORTS` included `telethon`; `open_transport("telethon")` opened MTProto; `connect_client`, `--transport telethon`, `--session`, `--proxy`, `--mode ssh`, relay and `use_telethon` existed | `TRANSPORTS=("browser","auto")`; `telethon` ValueError; `open_telethon`/`connect_client`/login/relay/SSH relay deleted; `build_client`/`gateway serve` typed `transport_retired`; `--session/--proxy/--max-flood-*` removed; `use_telethon` branch removed; tests assert each rejection |
| F2 check second Chromium | `check` launched a second persistent context while `serve` held the profile | `check` acquires `state\runner.lock`; if busy it queries `auth-status` over local IPC, never launches; if IPC is dead it returns `busy` + `reason=runner_active`; runbook verification uses `gateway_cli --mode local auth-status` |
| F3 primitive failure mapping | raw Playwright timeout/`OSError` from send/click/delete mapped to `internal_error`; missing Chromium could be `profile_corrupted` | `map_error` classifies transport exceptions (`transient_network`/`web_loading`/`transport_unavailable`); launch `Executable doesn't exist` maps to `chromium_missing`; tests cover both |
| F4 profile root | override accepted the owner's personal Chrome profile / Windows system Temp | resolved profile must be inside `adminbot_e2e_home()`; Windows `%SystemRoot%\Temp` added to temp roots; tests refuse both |
| F5 click-by-text adapter | only gateway delegation was tested | fake-DOM test proves exact label click, missing label error, duplicate label refusal without clicking |
| F6 BOM/mojibake | `test_telegram_e2e_runner.py` had UTF-8 BOM and `РґР°`/`РЅРµС‚` literals | BOM removed; literals restored to `да`/`нет`; assertion is real |
| F7 evidence | wrong skip reasons, "canonical root" was only a default, "no re-enable path" was false | skip reasons corrected; root is now pinned; Telethon removal is code-enforced as listed above; extra chat IDs are explicitly noted as unreachable by design |
| F8 auth-status | `authorized` ignored identity | `authorized = page_authenticated and identity.verified`; `page_authenticated` is reported separately; test covers wrong account |
| R1 $ref selector | a scenario could pass message `.text` into `button_text` | `assert_scenario_allowed` rejects a `$ref` in `button_text`/`button_index`; test covers it |

Final r2 test command/result:

```
py -3 -m pytest tests -k "telegram_e2e" -q -rs
186 passed, 2 skipped
```

`compileall tools/telegram_e2e` passes. Skips are exactly the opt-in live
smoke and the historical Telethon vote test (module not installed). No live
Telegram action was executed; the owner's single manual sign-in is still the
only unverified prerequisite.

## 11. r3 corrective pass (review-e2e-browser-r2)

Review r2 `168b004e` accepted F1, F2, F4-F8 and R1 but found one blocking
residue: F3-r2.

**Root cause:** `BrowserSession.open` wraps a Playwright launch error in
`BrowserUnavailable("the browser could not be opened ...")` with the real error
in `__cause__`. `BrowserRuntime.start`/`probe` passed the wrapper to
`classify_transport_exception`, which inspected only the outer type/text, so
`phase="launch"` returned `profile_corrupted` even when the cause was
"Executable doesn't exist"; the old test only exercised the unwrapped pure
classifier.

**Fix:** `browser_guards` now walks the bounded cause chain
(`__cause__`/`__context__`, acyclic, max 8) for transport detection and
classification. A missing/not-installed Chromium (ImportError or executable-
missing signature in any cause) → `chromium_missing`; a genuine locked/corrupt
profile without those signals still → `profile_corrupted`. `is_transport_exception`
also walks the chain, so wrapped primitive errors map through `map_error`.

**RED/GREEN regression:** two new tests go through the real
`BrowserRuntime.start`/`_transport_failure` path with a fake `BrowserSession`
that raises a production-shaped wrapped `BrowserUnavailable`:

- RED before fix: wrapper + cause `PlaywrightError("Executable doesn't exist")`
  classified `profile_corrupted`; GREEN now `chromium_missing`.
- Genuine corruption (wrapper + `RuntimeError("profile is locked or corrupt")`)
  remains `profile_corrupted`.
- Pure classifier tests retain timeout/OSError mappings.

**Cheap cleanup in r3:**

- removed dead `SshSettings`, `load_ssh_settings`, `find_deploy_commands`,
  `_last_match`, `_read_deploy_fields`, remote-path/SSH constants and the
  `ssh=` constructor argument; `GatewayClient(mode="ssh")` still returns typed
  `transport_retired` for stale invocations.
- removed unreachable Telethon diagnostic branches (`TELE_REVOKED`,
  `TELE_CREDENTIALS_MISSING` messages) and `_transport_plan` retry leftover;
- removed stale MTProto wording from CLI help, diagnostics docstring, gateway
  docstring and skill; the canonical path is browser/profile only.

Final r3 checks:

```
py -3 -m pytest tests -k "telegram_e2e" -q -rs
186 passed, 2 skipped
```

Compileall and `git diff --check` are clean. Skips remain the opt-in live
smoke and the historical Telethon vote test (module not installed). No live
Telegram action was executed.

Still unsupported on the browser path: `member_state` (no permissions API in
Telegram Web; typed `BrowserUiError`), video/document/voice sends, and message
editing. No deploy/push was performed.
