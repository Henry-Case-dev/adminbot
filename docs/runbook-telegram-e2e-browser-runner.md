# Telegram Web runner — owner setup and agent runbook

This is the canonical Telegram E2E executor for Adminbot's «Тестовая» group.
Telethon is retired: the runner is a **standalone local process** that drives
Telegram Web through Playwright with one durable Chromium profile, and agents
talk to it through the existing `gateway_cli` JSON surface.

Canonical environment:

- group «Тестовая», Bot API chat id `-1005778012842`
- web URL `https://web.telegram.org/a/#-1005778012842`
- active account: **LightBaller**, `@LightNight35`, user id `9191771888`, DC4
- passive participants (never used as voters/senders): LightNight
  `9190579388`, LightWorker `9051401257`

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

2. Start the runner in a normal terminal. A visible Chromium window opens at
   the canonical chat URL (or at Telegram Web's normal login screen):

   ```powershell
   & "$toolVenv\Scripts\python.exe" -m tools.telegram_e2e.browser_gateway serve
   ```

3. In that visible window the owner signs in to Telegram Web **manually**,
   exactly as a human would. The runner does not click login/QR controls, does
   not read codes, and does not manage devices. After sign-in it loads the
   canonical group.

4. In a second terminal, verify through the running runner (do **not** run
   `check` while `serve` owns the profile):

   ```powershell
   python -m tools.telegram_e2e.gateway_cli --mode local auth-status
   ```

   Require `authorized=true`, `identity.verified=true`,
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
```

Override only for an isolated stand with `ADMINBOT_E2E_HOME`. Never place the
profile in a checkout/worktree, in Temp, or inside the owner's personal
browser profile. **Never reset, clear or delete the profile**: it is the only
durable sign-in.

## 2. How agents invoke it

The runner listens only on loopback (`127.0.0.1:8799` by default) and speaks
the existing one-JSON-line protocol. Agents keep using the project CLI:

```powershell
$env:ADMINBOT_E2E_MODE = "local"
$env:ADMINBOT_E2E_TCP = "127.0.0.1:8799"
$env:ADMINBOT_E2E_UPLOADS = "$env:LOCALAPPDATA\AdminbotE2E\tmp\uploads"

python -m tools.telegram_e2e.gateway_cli status
python -m tools.telegram_e2e.gateway_cli auth-status
python -m tools.telegram_e2e.gateway_cli diagnose
python -m tools.telegram_e2e.gateway_cli send --text "hello"
python -m tools.telegram_e2e.gateway_cli send --photo shot.png --caption "ui"
python -m tools.telegram_e2e.gateway_cli reply --message-id 123 --text "ok"
python -m tools.telegram_e2e.gateway_cli click --message-id 456 --text "Подтвердить"
python -m tools.telegram_e2e.gateway_cli vote --message-id 789 --option 0
python -m tools.telegram_e2e.gateway_cli messages --limit 20
python -m tools.telegram_e2e.gateway_cli wait --query "готово" --seconds 120
python -m tools.telegram_e2e.gateway_cli scenario --file scenario.json
python -m tools.telegram_e2e.gateway_cli cleanup --last 5
```

`click --index N` remains accepted for old scenarios, but a new workflow should
use `--text` (exact visible label) so it cannot click an unrelated control.
There is **no** `navigate` command and no `login` command any more.

For a multi-command flow, use the existing scenario lock:

```powershell
python -m tools.telegram_e2e.gateway_cli lock acquire --owner reviewer --ttl 180
python -m tools.telegram_e2e.gateway_cli --scenario-token <token> send --text "..."
python -m tools.telegram_e2e.gateway_cli lock release --token <token>
```

## 3. Enforced security

Code, not documentation, enforces:

- loopback-only TCP or a local socket; no public bind, no Chromium
  remote-debugging port for agents, no arbitrary CDP in the runner;
- operation allowlist: `status`, `auth_status`, `diagnose`, `send`, `reply`,
  `click`, `vote`, `messages`, `wait`, `delivery`, `member_state`,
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
| `chromium_missing` | Playwright/Chromium not installed |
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
- On a closed/crashed page the runtime reopens the profile once and reloads the
  canonical chat; after every scenario it returns to the allowed test chat.
- Operations are serialized. Scenario ownership is a TTL lock; stale locks
  disappear with TTL/process death. There is no automatic retry of
  `send`/`reply`/`click`/`vote`/`scenario`/`cleanup`; an unknown outcome must be
  checked with `messages`/`delivery` before retrying, so a duplicate send or
  purchase cannot be created silently.

## 6. Telethon retirement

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
