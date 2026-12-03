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
- `tests/test_telegram_e2e_browser_gateway.py` — 29 tests (protocol mapping,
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
- Chat allowlist: `-1005778012842` plus explicit
  `ADMINBOT_E2E_ALLOWED_CHAT_IDS`; raw peer id and all other chats rejected.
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

- `gateway.py`: deleted `interactive_login` (QR, phone, 2FA, code callbacks)
  and the `gateway login` subcommand. Protocol `login` now raises
  `TransportRetired` and maps to `transport_retired`.
- `gateway_cli.py`: removed the `login` and `navigate` subcommands.
- `gateway.py`: `navigate` returns `transport_retired`; `auth_status` and
  `diagnose` report the browser runner instead of probing a Telethon session.
- `__main__.py`: Telethon probing returns `retired` without opening a session.
- `transport.py`: `auto` is browser-only and never probes/falls back to
  Telethon; default transport is `browser`.
- `requirements.txt`: Telethon and python-socks removed; explicit legacy import
  fails with typed `TelethonUnavailable`.
- `docs/runbook-telegram-e2e-gateway.md`: marked retired; the old login section
  replaced with the browser runner pointer. No `relogin` helper exists at this
  baseline; if a later branch adds one, it must be deleted before merge.
- Skill updated to the browser runner and retired Telethon notes.

Prevention of re-enable: no login subcommand/flag, no `interactive_login`, no
`auto` fallback, no Telethon dependency installed, and tests assert
`gateway.main(["login"])` is rejected and `_probe_telethon_state` returns
`retired` without connecting.

## 6. Tests and evidence status

Run at freeze:

```
py -3 -m pytest tests/test_telegram_e2e_browser.py \
  tests/test_telegram_e2e_gateway.py tests/test_telegram_e2e_runner.py \
  tests/test_telegram_e2e_browser_gateway.py -q
181 passed, 2 skipped
```

Skipped: one live browser smoke (opt-in `TELEGRAM_E2E_BROWSER_SMOKE=1`) and one
linked-worktree-only profile test (not a linked worktree here). `compileall`
passes for `tools/telegram_e2e`. No Telethon installation is required for the
tests; the legacy client is imported lazily behind fakes.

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
4. Run `browser_gateway check`; expect `authenticated` and
   `identity.verified=true` (account `9191771888`).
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

## 9. Remaining work / integration notes

- Owner performs the one manual sign-in; then A–D/E/H can be observed live.
- `member_state` remains a typed unsupported operation on the browser path
  (no permissions API in Telegram Web); it is accepted by the protocol and
  fails loudly rather than inventing data.
- Video/document/voice sends remain unsupported on the browser path.
- No deploy/push was performed from this candidate.
