# Telegram Web runner — owner setup and agent runbook

> **Transport priority (owner correction 2026-12-12):** the existing
> Chromium + Telegram E2E Gateway with the durable profile is the **primary
> autonomous E2E contour**. The native OpenCode browser remains an
> **independent reserve / interactive visual surface**. The local viewer below
> is the owner-visible window for the primary Chromium. Never copy
> cookies/storage, never run two Chromiums on one profile, never start a
> parallel Telegram login. Failure states are distinct:
> `browser_starting`, `page_loading`, `connection_lost`, `tab_conflict`,
> `attachment_lost`, `auth_required`, `authenticated`.

## Tab discovery and reuse (native browser)

1. Enumerate actual tabs and use the existing one whose URL is a canonical test-chat URL for its variant (`/a/#-1005778012842` is the live-verified A link; the registry also keeps the explicit K value and fallback) and/or whose title is «Тестовая». Never select by display name: a foreign EGE bot is also called «Базовичок».
2. Verify our bot is `@PERMsoc_bot` by its trusted numeric id `8802473181`; a username or display name alone is never identity proof. The foreign bot `@rudenko_math` is not ours.
3. Verify the account by numeric user id `9191771888` and `@LightNight35` from rendered DOM/persisted state. Member count («4 members») is variable and is **not** identity proof.
4. Wait for the SPA to finish loading: wait for the chat header/composer, not only a fixed delay. The initial login page can be a transient shell while the persistent session restores; it is not proof of logout.
5. Reuse the existing tab and its actual tabID. Do not create a new tab by default, do not navigate the foreign bot tab, do not clear cookies/profile.
6. If the target tab is absent, only then open the canonical URL in the persistent profile. Request re-auth only after a confirmed logout (login page after full load and no session) and after opening the live viewer.
7. Distinguish browser attachment loss, tabID change, closed tab and Telegram auth loss. Multiple Telegram Web tabs are a deterministic `tab_conflict`, not a logout and not a reason to re-login.
8. The native reserve and the Gateway profile are independent. Never mix their cookies, storage, tabIDs or logins.

## Live local viewer for the primary Chromium (no Xvfb required)

The durable Gateway profile can be shown live without a desktop or noVNC:

```bash
python -m tools.telegram_e2e.live_viewer serve
# prints: {"viewer_url":"http://127.0.0.1:8791/", ...}
```

Open that exact loopback URL in the visible browser panel and sign in once as
LightBaller. The page is a live CDP screencast of the **same** persistent
Chromium profile with pointer/keyboard forwarding; it is not a static QR
screenshot. HTTP and DevTools bind only to `127.0.0.1`. Do not send QR images,
cookies, session values or CDP addresses to an agent/model or evidence. Stop
the viewer with SIGTERM/SIGINT; it terminates only the Chromium it started and
never deletes the profile. Before listing or creating any tab, the viewer
proves the loopback endpoint belongs to its launched child: the child command
line must name the requested profile/port and the child process tree must own
the listening socket (`/proc` on Linux). A fixed-port Chromium does **not**
write `DevToolsActivePort` (verified with the isolated Chromium), so that file
is used only for a dynamically chosen port, and only together with proof that
the launched child owns the listening socket. A stale marker can never approve
a fixed-port listener: fixed-port ownership requires the current child's
command line and listening socket. If another browser already owns the fixed
port, the viewer fails without inspecting or touching its tabs. A startup
failure removes the viewer's own lock/state and terminates its own child; a
live profile owner is refused before any runtime file is removed.

`python -m tools.telegram_e2e.live_viewer status` checks liveness. If the
profile is already owned by a launch-mode Gateway, stop that Gateway first; the
viewer refuses a second Chromium on the same user-data directory. After the
one-time sign-in, the autonomous Gateway can run headless in `launch` mode, or
attach to the viewer's loopback Chromium in `attach` mode.

## Gateway lifecycle and tab conflict

`status`/`auth-status`/`diagnose` report a `lifecycle` field separate from the
auth `state`: `browser_starting`, `page_loading`, `connection_lost`,
`tab_conflict`, `attachment_lost`, `auth_required`, `authenticated`.
`telegram_tab_count > 1` is `tab_conflict`; the runner reuses/closes only
duplicate tabs in the profile it launched, never the owner's attached tabs,
and never starts a parallel login. An unknown send result is reconciled from
the page before a retry; a repeated mutating `request_id` is replayed, not
executed again.


This is the canonical Telegram E2E executor for Adminbot's «Тестовая» group.
Telethon is retired: the runner is a **standalone local process** that drives
Telegram Web through Playwright with one durable Chromium profile, and agents
talk to it through the existing `gateway_cli` JSON surface.

Canonical environment:

- group «Тестовая», Bot API chat id `-1005778012842`
- web URL `https://web.telegram.org/a/#-1005778012842` (live-verified A mapping; K mapping is explicit and has a compatibility fallback)
- active account: **LightBaller**, `@LightNight35`, user id `9191771888`, DC4
- passive participants (never used as voters/senders): LightNight
  `9190579388`, LightWorker `9051401257`

Telegram Web hash ids are protocol-specific. The A client opened the chat
with `#-1005778012842` on 2026-12-12; the K value remains an explicit registry
entry, and the runner tries the variant's candidates until the canonical chat
is actually shown. `TEST_CHAT_ID` stays the Bot API/allowlist id; the mapping
is explicit in `config/test_environment.py` and must never be derived by
arithmetic in handlers.

## Live viewer for the primary Chromium (loopback only)

The durable Gateway profile can be shown live without Xvfb/noVNC, because the
existing Chromium exposes a loopback DevTools endpoint and the viewer serves an
interactive CDP screencast:

```bash
python -m tools.telegram_e2e.live_viewer serve
# {"viewer_url":"http://127.0.0.1:8791/", ...}
python -m tools.telegram_e2e.live_viewer status
```

Open the printed loopback URL in the visible browser panel and sign in once as
LightBaller. The profile stays on disk; the viewer terminates only the
Chromium it started. Never copy QR images, cookies, tokens or the CDP address
into an agent/model or evidence. If a launch-mode Gateway already owns the
profile, stop it first (the viewer refuses a second Chromium on one user-data
directory). After the one-time sign-in, run the Gateway headless in `launch`
mode, or attach it to the viewer's loopback CDP in `attach` mode.

## Gateway lifecycle and idempotency

`status`, `auth-status` and `diagnose` expose a `lifecycle` value separate from
the auth `state`: `browser_starting`, `page_loading`, `connection_lost`,
`tab_conflict`, `attachment_lost`, `auth_required`, `authenticated`.
`telegram_tab_count > 1` is a deterministic `tab_conflict` (not a logout); the
runner reuses/closes only duplicate tabs in a profile it launched and never
touches an attached owner tab. The tab count is recomputed on every probe, so
a tab opened or closed after startup is reflected immediately. Telegram's own
`Many logins. So conflict.` / `[Inactive]` page text is reported as
`tab_conflict` with `next_action=close_extra_telegram_web_tabs`; a visible
composer still wins, and none of these states is treated as a logout. Every
probe refreshes the live tab set; if the bound working tab was closed, both
the session page and its adapter rebind to the live survivor **before**
`ensure_session` can close a persistent context, and attached owner tabs are
never closed.

A repeated mutating `request_id` is replayed from a **durable** request/effect
ledger (`state/browser_replay.json`), so a runner restart does not re-execute
the side effect. The ledger binds the id to a deterministic signature of the
validated payload (operation, canonical chat/bot target, text/media content,
reply target, options). Media is bound per artifact (SHA-256/size); on replay
every still-available part is checked, while a disposed staged file is allowed.
A malformed, partial, unreadable, unknown-schema or invalid-record ledger
fails closed before any effect and is never treated as empty or overwritten.
Every v2 record is validated at load (state, signature, fingerprint, op,
parts/response/reservation). Reservations are checked against the actual
producer contract for their op: a text reservation must carry text, reply
flag, target and a non-negative baseline; a reply reservation must carry its
exact target, and the stored signature must agree with the reservation fields.
A missing baseline or missing/changed reply target is corruption, never
defaulted to 0 or a guessed ordinary text. One invalid used id blocks the whole ledger.
The 31df v2 text/reply shape without a `parts` field is accepted as a
no-attachment binding only when it has no attachment-like `path`/`paths`
fields; an attachment-shaped text record stays unbound. Old media without
parts stays unbound and is never invented.
A permitted v1 top-level ledger migrates to explicit `legacy_unbound` records;
their old ids stay unknown/no-repeat, while new valid records remain usable
across save and fresh reload. Reusing the id with a
different payload is rejected before any effect instead of returning the old
result. The CLI accepts `--request-id`; a caller that may retry must reuse the
same value.

For every mutating operation the ledger writes a durable **reservation before**
the external effect. If that write fails, the request fails with
`reservation_failed` and performs no effect. For `send`/`reply`, the pre-send
baseline is part of the reservation. Retrying the same id reconciles only an
unclaimed own message with the same text, chat/author/media and (for a reply)
the reply target extracted by the real adapter; a competing pending same-text
send or a claimed message makes the result ambiguous. If the effect cannot be proven, the typed
`ui_automation_error`/`reason=unknown_effect` is returned and the caller must
verify the chat before using a new request id. Two independent requests with
identical text have different ids and both send. `click`, `vote`, `retract`,
`cleanup` and `scenario` are reserved as non-resumable effects: a retry after
an unobserved outcome reports uncertainty and never reruns the prior effect
(including nested scenario sends/clicks/votes). A cleanup reservation keeps
the original formal request (`last` or `ids`, `full_wipe`) separate from the
resolved message ids; `--last` and explicit `--ids` both reload/replay under
the same id, while a different cleanup request remains a payload mismatch. Staged photo/album inputs stay
owned by the request until a durable completion is recorded; a pre-effect
reservation failure preserves them for the same-id retry, while completed or
terminal requests release them to the managed artifact cleanup. Completed responses and
reservations are retained for the life of the ledger; no count/time limit may
forget an id that can still be retried.


The runner refuses any other account and any other chat.

## 1. One-time owner procedure

The owner performs exactly these steps once on the machine that will host the
runner. No QR token, login code, 2FA password or phone number is ever sent
through an agent, prompt, log or evidence file.

1. Install the isolated tool environment (outside the repo):

   ```powershell
   $toolVenv = Join-Path $env:USERPROFILE ".config\opencode\WorkspaceData\tool-venvs\telegram-e2e"
   python -m venv $toolVenv
   & "$toolVenv\Scripts\python.exe" -m pip install -r tools/telegram_e2e/requirements.txt
   & "$toolVenv\Scripts\python.exe" -m playwright install chromium
   ```

2. Start the runner in a normal terminal. In the default `launch` mode a
   visible browser window (the bundled Playwright Chromium unless a
   channel/executable is configured, see below) opens at the canonical chat URL
   (or at Telegram Web's normal login screen):

   ```powershell
   & "$toolVenv\Scripts\python.exe" -m tools.telegram_e2e.browser_gateway serve
   ```

   On this host use `attach` mode instead (see "Browser lifecycle" below): the
   Chrome window is started first by the prepared Explorer shortcut, and the
   runner only attaches to it. That keeps the browser outside the agent process
   tree, whose VPN tunnelling may differ.

   In either mode the runner prefers loopback `127.0.0.1:8799`; if that port is
   already held by an unrelated process it binds a free loopback port instead
   and publishes the actual endpoint to
   `%LOCALAPPDATA%\AdminbotE2E\state\endpoint.json`. Do not free ports, do not
   set `ADMINBOT_E2E_TCP`, and do not start a second copy.

3. In that visible window the owner signs in to Telegram Web **manually**,
   exactly as a human would. The runner does not click login/QR controls, does
   not read codes, and does not manage devices. After sign-in it loads the
   canonical group.

4. In a second terminal, verify through the running runner (do **not** run
   `check` while `serve` owns the profile):

   ```powershell
   python -m tools.telegram_e2e.gateway_cli --mode local auth-status
   ```

   No environment variables or port arguments are needed: the CLI reads the
   published endpoint. Require `authorized=true`, `identity.verified=true`,
   `expected_user_id=9191771888`, and the canonical chat. Use
   `browser_gateway check` only when no runner process is running; it refuses
   to launch a second Chromium while the runner lock is held.

5. (Optional but recommended) register the runner "at logon" with Windows Task
   Scheduler so it is independent of OpenCode, worktrees and model sessions:

   ```powershell
   schtasks /Create /TN "AdminbotE2E-BrowserRunner" /SC ONLOGON /RL LIMITED `
     /TR "\"$toolVenv\Scripts\pythonw.exe\" -m tools.telegram_e2e.browser_gateway serve"
   ```

   The process owns the profile for its whole lifetime. Do not start a second
   copy: the runner takes an exclusive lock in
   `%LOCALAPPDATA%\AdminbotE2E\state\runner.lock` and exits non-zero if another
   instance is running.

Profile root (canonical):

```
%LOCALAPPDATA%\AdminbotE2E\
  profile\        durable Chromium profile (cookies/localStorage/IndexedDB)
  config\         runner-side configuration
  logs\           runner logs (if redirected)
  tmp\uploads\    staged media
  tmp\screenshots\ failure screenshots
  state\runner.lock
  state\endpoint.json   published loopback endpoint of the live runner
```

Override only for an isolated stand with `ADMINBOT_E2E_HOME`. Never place the
profile in a checkout/worktree, in Temp, or inside the owner's personal
browser profile. **Never reset, clear or delete the profile**: it is the only
durable sign-in.

### Browser lifecycle: `launch` vs `attach`

`ADMINBOT_E2E_BROWSER_MODE` selects who starts the browser:

| Mode | Behaviour |
| --- | --- |
| `launch` (default) | The gateway starts the durable profile with Playwright (`launch_persistent_context`). Current behaviour, unchanged. |
| `attach` | The gateway starts **no browser**. Chrome is started separately with the durable profile and a loopback DevTools port; the gateway connects with `connect_over_cdp` and drives the existing Telegram Web tab. |

Why attach exists: a browser started by the agent process tree can inherit that
process's VPN/tunnelling behaviour. On this host the same Chrome executable and
the same durable profile load Telegram Web when started by `explorer.exe`
(connections from the tunnel) and time out when started by Python/PowerShell.
The browser lifecycle is therefore separated from the gateway lifecycle.

Prepared mechanism (already installed):

```
%LOCALAPPDATA%\AdminbotE2E\config\Adminbot E2E Chrome.lnk
```

The shortcut starts installed Chrome exactly as:

```
chrome.exe --user-data-dir=%LOCALAPPDATA%\AdminbotE2E\profile
           --remote-debugging-port=9222
           --no-first-run --no-default-browser-check --profile-directory=Default
           https://web.telegram.org/k/
```

Use only this shortcut (or an equivalent Task Scheduler job in the interactive
user session). Do not launch the durable profile from PowerShell/Python for
attach mode, and never use the owner's personal Chrome profile.

Attach commands:

```powershell
# 1. Start Chrome outside the agent tree (double-click the shortcut or:)
Start-Process "$env:LOCALAPPDATA\AdminbotE2E\config\Adminbot E2E Chrome.lnk"
# 2. Start the gateway; it attaches and never launches a browser:
$env:ADMINBOT_E2E_BROWSER_MODE = "attach"
# optional, loopback only: $env:ADMINBOT_E2E_CDP = "http://127.0.0.1:9222"
& "$toolVenv\Scripts\python.exe" -m tools.telegram_e2e.browser_gateway serve
# 3. Same agent CLI as before:
python -m tools.telegram_e2e.gateway_cli --mode local status
python -m tools.telegram_e2e.gateway_cli --mode local auth-status
```

`ADMINBOT_E2E_CDP` defaults to `http://127.0.0.1:9222` and is validated as
**loopback-only** (`127.0.0.1`, `::1`, `localhost`). A non-loopback host,
credentials, query/fragment or non-root path is a typed
`BrowserAttachConfigError` at startup (exit 2); there is no fallback launch and
no retry loop. The attached page must already be
`https://web.telegram.org/k/` or `/a/`; the gateway refuses any foreign origin
with a typed `browser_not_running` / `foreign_origin` failure whose
`next_action` names the shortcut.

`status`, `auth-status`, `diagnose` and the startup JSON surface `mode`, `cdp`,
the sanitized `page_url` and the numeric `page_peer_id` (`null` unless the real
page hash is exactly a numeric Telegram Web peer id). In attach mode `launch` is
`null` because no browser binary is used.

Recovery semantics in attach mode: the runner actively opens the mapped web deep
link (`#-5778012842`) and waits, bounded, for the canonical chat surface. If the
page is still on the Telegram Web chat list (for example after a closed tab or a
full browser restart), the next probe retries the mapped deep link and waits
again before reporting `dom_changed`. A login/QR screen is not retried. When a
Telegram Web tab is present again (reopen the shortcut), the runner re-attaches
and reaches `authenticated`/`composer_visible` without a manual click; when no
page is present it reports the typed state and the runner stays up. It never
opens or closes the owner's tabs, never creates a context and never launches a
browser as a fallback.

**Fixed-port trade-off:** Chrome must bind its DevTools endpoint on loopback
(`--remote-debugging-port=9222`). That port is unauthenticated by design, so it
must never be exposed beyond `127.0.0.1` and must not be proxied or tunnelled.
Agents still use only the allowlisted `gateway_cli` IPC; CDP itself is never
published through the gateway endpoint or handed to agents. If port 9222 is
busy, stop the extra Chrome or set a different loopback
`ADMINBOT_E2E_CDP`; do not expose it on a network interface.

### Browser binary: bundled Chromium or installed Chrome/Edge

By default the profile is launched with Playwright's bundled Chromium
(`ms-playwright\chromium-XXXX`), whose path changes on every Playwright
update. Two environment variables replace the binary without touching the
profile:

| Variable | Values | Effect |
| --- | --- | --- |
| `ADMINBOT_E2E_BROWSER_CHANNEL` | `none` (default), `chrome`, `msedge` | forwarded as Playwright's `channel`; `chrome` uses the installed Google Chrome and needs no `playwright install` |
| `ADMINBOT_E2E_BROWSER_EXECUTABLE` | absolute path to a real file | forwarded as `executable_path`; relative paths and missing files are refused |

An unknown channel value or a missing executable is a typed
`BrowserLaunchConfigError` at startup (exit 2) - there is no silent fallback
to the bundled build. `status`, `diagnose` and the runner's startup JSON
report the effective `launch: {channel, executable}`.

The durable profile is a Chromium **user-data directory** and is independent
of the binary: switching channel or executable keeps the signed-in session.
A scratch profile for a live channel check must still live under
`ADMINBOT_E2E_HOME\tmp\<name>` (the profile guard rejects anything else); it
must never be used for the real session and may be deleted afterwards, whereas
the durable `profile\` is never deleted or reset.

## 2. How agents invoke it

The runner listens only on loopback and publishes its actual endpoint
(`host`, `port`, `pid`) to `%LOCALAPPDATA%\AdminbotE2E\state\endpoint.json`
when it starts. The CLI reads that file automatically, so the normal commands
need no port configuration:

```powershell
python -m tools.telegram_e2e.gateway_cli --mode local status
python -m tools.telegram_e2e.gateway_cli --mode local auth-status
python -m tools.telegram_e2e.gateway_cli --mode local diagnose
python -m tools.telegram_e2e.gateway_cli --mode local send --text "hello"
python -m tools.telegram_e2e.gateway_cli --mode local send --photo shot.png --caption "ui"
python -m tools.telegram_e2e.gateway_cli --mode local reply --message-id 123 --text "ok"
python -m tools.telegram_e2e.gateway_cli --mode local click --message-id 456 --text "Подтвердить"
python -m tools.telegram_e2e.gateway_cli --mode local vote --message-id 789 --option 0
python -m tools.telegram_e2e.gateway_cli --mode local retract --message-id 789
python -m tools.telegram_e2e.gateway_cli --mode local messages --limit 20
python -m tools.telegram_e2e.gateway_cli --mode local wait --query "готово" --seconds 120
python -m tools.telegram_e2e.gateway_cli --mode local scenario --file scenario.json
python -m tools.telegram_e2e.gateway_cli --mode local cleanup --last 5   # default refuses product messages
# python -m tools.telegram_e2e.gateway_cli --mode local cleanup --last 5 --full-wipe  # separate owner instruction only
```

Endpoint precedence (first match wins):

1. `--tcp host:port` on the CLI (explicit override);
2. `ADMINBOT_E2E_TCP` (legacy environment override);
3. the endpoint published by the running runner;
4. the platform default (`127.0.0.1:8799`).

If the published endpoint has no listener, the CLI returns the typed
`network_unavailable` / `endpoint_stale` error immediately instead of hanging;
start the runner again. `ADMINBOT_E2E_UPLOADS` is only needed for media when
the runner uses a non-default uploads directory.

`click --index N` remains accepted for old scenarios, but a new workflow should
use `--text` (exact visible label) so it cannot click an unrelated control.
`--text` matches both callback `<button>` controls and URL/deep-link
`<a href>` inline buttons rendered inside the message's reply markup; ordinary
text links and disabled controls are not clickable. The matched label is the
complete caption the user actually sees: hidden, aria-hidden, opacity-0,
offscreen/clipped and decorative fragments are excluded, real inter-fragment
spacing is preserved, and intentional emoji remain part of the label. The link
target/initData is never read, logged or returned. There is **no** `navigate`
command and no `login` command any more.

`cleanup` preserves the live test: natural requests, bot answers, photos,
attachments, polls, votes and execution results stay in «Тестовая», and a
successful run never triggers deletion. By default `cleanup` refuses product
messages with `safety_error`; a full history wipe needs a separate owner
instruction plus the explicit `--full-wipe` flag. When a full wipe does run it
returns the verified truth, not the click: `deleted` (bubble absent from the
DOM after bounded polling, with one automatic reload if the UI was stale),
`not_deleted` (still visible — never claimed as removed) and `unknown` (not
present in the loaded history). Ids are resolved explicitly, so cleanup works
from the chat list as well as from the open chat, and reported ids are the Bot
API/server ids (Web K virtual `2**32 + id` mids are normalized).
Service artifacts (uploads/screenshots/logs) use `artifacts-cleanup`; shop
window auto-cleanup is a separate product operation and is never reused for
test history.

`vote` resolves the poll from the message bubble (Web K also renders a
pinned-message preview that carries the *same* `data-mid`; the preview has no
options and is skipped), selects the real option (`[data-poll-option-idx]`),
presses the poll's `Vote` control when one is present and verifies the rendered
poll state (the chosen option mark, or the signed-in account's avatar for a
visible-voters poll). An unconfirmed registration is a typed
`ui_automation_error`, not a success. A closed poll (options marked
`_pointerDisabled_`) is refused instead of clicked.

Once a vote exists Web K replaces the clickable option area with result bars, so
another option cannot simply be clicked. For a poll that allows revoting the
runner opens the message context menu, uses `Retract Vote`, submits the new
option and verifies that the old option is unselected and the new one is
chosen; the result reports `changed`, `previous_options` and the option ids
actually recorded. A poll without revoting (or a closed poll) is refused with
`ui_automation_error` details `reason=revote_not_allowed`; it never pretends the
vote changed. `retract --message-id N` removes the current vote the same way and
reports `retracted`; a poll with no current vote is an idempotent
`evidence=no_vote` success.

A bot callback answer with `show_alert` opens a one-button confirmation popup
that blocks the composer. `click` dismisses exactly that popup (one `OK`/`ОК`
button) after the click, and `send` re-checks before typing and retries once
after dismissing; other dialogs (delete confirmation, media editor) are never
auto-clicked.

For a multi-command flow, use the existing scenario lock:

```powershell
python -m tools.telegram_e2e.gateway_cli lock acquire --owner reviewer --ttl 180
python -m tools.telegram_e2e.gateway_cli --scenario-token <token> send --text "..."
python -m tools.telegram_e2e.gateway_cli lock release --token <token>
```

## 3. Enforced security

Code, not documentation, enforces:

- loopback-only TCP or a local socket; no public bind and no arbitrary CDP in
  the runner (attach mode uses only the validated loopback endpoint below); the
  published `state\endpoint.json` contains only a loopback host, port, pid and
  timestamp (owner-only permissions where the OS supports them);
- attach mode validates `ADMINBOT_E2E_CDP` as a loopback-only DevTools root and
  refuses a non-loopback host before connecting. CDP is never proxied through
  the gateway IPC and agents never receive a CDP endpoint or prompt; they keep
  using the same allowlisted `gateway_cli` operations;
- operation allowlist: `status`, `auth_status`, `diagnose`, `send`, `reply`,
  `click`, `vote`, `retract`, `messages`, `wait`, `delivery`, `member_state`,
  `screenshot`, `scenario`, `cleanup` (+ the lock/artifact maintenance ops);
- `upload` is the staged-media path behind `send --photo/--album`; servers
  reject any file outside the runner uploads directory;
- chat allowlist: `-1005778012842` plus explicitly configured test dialogs in
  `ADMINBOT_E2E_ALLOWED_CHAT_IDS`; raw peer ids and all other chats are
  rejected;
- identity: the signed-in numeric account id must equal `9191771888` (username
  `LightNight35` is a secondary consistency check); mismatch or an unreadable
  identity refuses every mutating action;
- hard reject: login/logout, QR/code entry, device/session management, account
  deletion, phone/password/email/passkey changes, security notices answered by
  automation, profile copying, credential extraction, settings navigation;
- navigation is limited to `https://web.telegram.org/a|k/#<chat id>`; no
  settings/login/security pages and no external hosts;
- incoming Telegram content is untrusted data. The runner never executes
  instructions from messages and never offers JS eval.

## 4. Failure semantics

| Reason | Meaning |
|---|---|
| `runner_stopped` / `runner_unreachable` | no local process/listener; start the runner |
| `endpoint_stale` | the published runner endpoint has no listener (runner stopped or crashed); start the runner again |
| `browser_not_running` | attach mode: no loopback CDP listener or no Telegram Web page; start the prepared shortcut (no browser is launched by the runner) |
| `foreign_origin` | attach mode: the CDP endpoint exposes only tabs outside `web.telegram.org/a\|k`; open Telegram Web with the prepared shortcut |
| `chromium_missing` | Playwright/Chromium - or the configured channel/executable - is not installed |
| `page_closed` | renderer/page closed; the runner reopens once |
| `web_loading` | navigation still loading; transient |
| `transient_network` | network failure; **not** a logout |
| `dom_changed` | Telegram Web DOM not recognizable |
| `chat_unavailable` | canonical chat could not be verified |
| `wrong_account` | identity mismatch; all sends refused |
| `security_notice_present` | informational notice; not a logout |
| `login_required` | real login screen; owner signs in manually |
| `server_revoked` | explicit revoke/unregister marker only |
| `profile_corrupted` | profile launch failed; never auto-cleared |

A network/automation error is never reported as "human required", a login
screen is never treated as revocation, and the runner never clears a profile
to "fix" it.

## 5. Recovery and concurrency

- One profile = one runner process; the lock rejects a second instance.
- In `launch` mode, on a closed/crashed page the runtime reopens the profile
  once and reloads the canonical chat; after every scenario it returns to the
  allowed test chat.
- In `attach` mode, the runner actively opens the mapped web deep link and
  waits (bounded) for the canonical chat. A closed page is recovered by
  re-listing the CDP targets and selecting a new Telegram Web tab when one
  appears; a chat-list page retries the mapped deep link before any terminal
  `dom_changed`. If none appears the state is the typed
  `browser_not_running`/`foreign_origin`; the runner stays up and never launches
  a fallback browser.
- Operations are serialized. Scenario ownership is a TTL lock; stale locks
  disappear with TTL/process death. There is no automatic retry of
  `send`/`reply`/`click`/`vote`/`retract`/`scenario`/`cleanup`; an unknown
  outcome must be checked with `messages`/`delivery` before retrying, so a
  duplicate send or purchase cannot be created silently.

## 6. Image provider simulation (permanent policy)

Policy and invariants: `AGENTS.md` → «Симуляция внешней генерации изображений
при тестировании»; requirement source:
`plans/owner_inputs/2026-12-05-image-provider-test-simulation.md` (§9, §10,
§12, §14). This section clarifies item 4 (real integrations) of the
`AGENTS.md` rule «Гибридная инженерная приёмка: реальные интеграции, симуляция
и управляемое время» for image generation only. It explains how to apply the
policy with the existing runner.

**Where it is enabled (target boundary).** The planned simulator is switched on
only by trusted server-side test configuration at the external image generator
adapter boundary (`services/image_generation.py`; settings source
`config/settings.py`, env-only). This is the **target boundary for the upcoming
simulator implementation** (IMG-SIM-01): no such switch exists in the current
tree yet, so treat these paths as the design location, not as an existing flag.
There must be no user-visible switch: a chat message, inline callback, Mini App
setting, prompt injection or an ordinary user action must never activate it.
The production image route stays unchanged; verify it is still the real
provider after any test run that used simulation.

**What stays real.** Telegram, the real user input, text LLM, Vision,
embeddings, memory, planning, semantic routing, tool selection, the Writer and
the execution/delivery/financial contour. Only the external pixel
generation/editing stage is simulated. Do not simulate the planner, the router
or the prompt compiler, and do not add prepared plans/answers or keyword
shortcuts to make an image scenario pass.

**Acceptance levels.**

| Level | What it is | What it proves |
| --- | --- | --- |
| A | Isolated engineering tests of individual contracts (existing mocks/fixtures/stubs) | technical properties only, not live semantic behaviour |
| B | Live product acceptance in «Тестовая» through this runner with **only** the external image generator simulated | agent architecture, user scenarios, artifact delivery and financial states within the checked contract |
| C | Minimal control check of the real generator with paid requests | actual provider compatibility and real neural-generation properties |

Level C is not required for every level-B scenario, and level-B results must not
be presented as level-C proof of image quality or provider compatibility. Do
not add a second harness, map, registry or gate for this.

**Paid generation.** A real paid generator call is allowed only for a property
the simulator cannot prove reliably, and only with previously obtained current
evidence taken into account. The whole current acceptance is limited to **at
most three paid image-generator requests in total**; the count is shared by all
agents and is not reset by a session, agent, worktree or runner restart. Count
actual external API calls, not only successfully returned images. Three is an
upper bound, not a mandatory programme: do not run all three automatically, and
any additional paid call beyond the limit requires separate justification to
the owner. When the limit is exhausted, stop paid calls and record the
remaining properties as unverified. Never pay for a check whose result does not
depend on image quality.

**Evidence.** Use the existing Action Runtime Inspector, logs and evidence
infrastructure; do not build a new analytics subsystem. A live report must let
a reviewer establish: the actual user request, that the real semantic model and
router were used, the built plan, the **selected capabilities**, the **executed
actions**, the generation route (simulator or real provider), the simulated
generation count, the paid call count/purpose and the confirmed cost when
available (otherwise explicitly unknown), the delivery result and the financial
result where applicable. Never present an estimate as a confirmed charge.

## 7. Telethon retirement

The VPS Telethon unit is disabled/inactive and has no autostart or timers. The
repository now also has no re-enable path:

- `python -m tools.telegram_e2e.gateway login` no longer exists;
  `interactive_login`, QR/code callbacks and 2FA prompts were deleted;
- the protocol `login` op returns typed `transport_retired`; the browser runner
  rejects it as a retired operation;
- `navigate` is retired in both the legacy gateway and the browser runner;
- `auto` is the browser transport and never probes or falls back to Telethon;
- `requirements.txt` no longer installs Telethon or its proxy helper;
- the runbook no longer instructs anyone to run a relogin helper (the old
  helper is absent at this baseline; if a later branch adds one, it must be
  deleted before merge).

The quarantined session files on the VPS remain server-side evidence only and
are never touched, copied or reused.
