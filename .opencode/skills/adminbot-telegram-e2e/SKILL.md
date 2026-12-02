---
name: adminbot-telegram-e2e
description: Permanent Telegram E2E runner for Adminbot's canonical test chat «Тестовая» — Telethon over MTProto plus a browser transport (CDP attach or durable authenticated Telegram Web profile); send/reply/click/wait/cleanup primitives, safety guard, declarative scenarios, auth diagnostics, read-only DB correlation.
---

# Adminbot Telegram E2E

Use this skill when a change needs a **real Telegram chat** interaction that
cannot be proven by unit/integration tests: text/photo/album delivery, replies
to a specific message, inline-button presses, asynchronous bot replies, and
correlation with Adminbot's own durable records.

This is permanent infrastructure, not a one-off script. Do not build a second
dev harness or an always-on LLM tester.

## Two transports, one CLI

`tools/telegram_e2e/` has one primitive surface and two executors:

| transport | path | when |
|---|---|---|
| `telethon` | MTProto + dedicated session file | preferred whenever installed, reachable and authorized |
| `browser` | Telegram Web in an authenticated browser | full fallback when MTProto is unreachable |
| `auto` (default) | telethon probe → browser | Telethon wins when usable; otherwise the browser |

The runner must **not** declare an external blocker while an authenticated
browser session exists. A logged-out Playwright/Brave profile says nothing
about the owner's embedded-browser session: different profile, different
cookies.

```powershell
python -m tools.telegram_e2e --transport auto whoami
python -m tools.telegram_e2e --transport browser --cdp http://127.0.0.1:9222 send --text "hello"
python -m tools.telegram_e2e --transport browser browser-check
```

`browser` and `telethon` never fall back silently. Only `auto` chooses; an
explicit transport that cannot open fails with its own typed error.


## Required environment

Tool dependencies live only in `tools/telegram_e2e/requirements.txt`; they are
**not** product runtime requirements. Create a **separate tool venv outside the
repository and outside the product `.venv`**, for example under the workflow
workspace:

```powershell
$toolVenv = Join-Path $env:USERPROFILE ".config\opencode\WorkspaceData\tool-venvs\telegram-e2e"
python -m venv $toolVenv
& "$toolVenv\Scripts\python.exe" -m pip install -r tools/telegram_e2e/requirements.txt
# Only needed for the persistent-profile browser mode; CDP attach uses the
# already-installed browser and needs no download.
& "$toolVenv\Scripts\python.exe" -m playwright install chromium
```

Run the harness with that interpreter, e.g.
`& "$toolVenv\Scripts\python.exe" -m tools.telegram_e2e whoami`.
Never install Telethon, Playwright, asyncpg or python-socks into the product
`.venv`.

Credentials reuse the project's existing names (never print them):

- `TELEGRAM_API_ID`
- `TELEGRAM_API_HASH`

Session path:

- `ADMINBOT_TELEGRAM_SESSION` (base path; Telethon appends `.session`)
- default: `~/.config/opencode/WorkspaceData/telegram-e2e/lightnight`

The runner refuses a session path inside the repository. Session files and
credentials must stay outside the repo, logs, reports and commits.

Optional MTProto proxy:

- `ADMINBOT_TELEGRAM_PROXY=socks5://user:pass@host:port`
  (`socks4://` and `http://` are also accepted)

## Deployed gateway (preferred transport for subagents)

A permanent gateway runs on the E2E VPS as the `adminbot-e2e-gateway` systemd
unit (enabled, active) from `feat/telegram-e2e-gateway` commit `74f62aa0a`,
installed at `/opt/adminbot-e2e/app`. It owns the persistent Telethon session of
the dedicated test account and exposes a structured CLI over SSH. Subagent
sessions use it directly; the OpenCode browser or its embedded tab is not needed.

Set these before any CLI call (values are not secrets except the key path):

```powershell
$env:ADMINBOT_E2E_SSH_HOST   = "192.255.209.205"
$env:ADMINBOT_E2E_SSH_USER   = "root"
$env:ADMINBOT_E2E_SSH_KEY    = "$env:USERPROFILE\.ssh\adminbot_vps"
$env:ADMINBOT_E2E_REMOTE_DIR = "/opt/adminbot-e2e/app"
```

`ADMINBOT_E2E_REMOTE_DIR` is **required**: the client default is
`/var/www/admin_bot` (production checkout, no gateway module), which makes the
relay return an empty response.

Run the CLI from a checkout that contains the gateway module (`74f62aa0a` or a
later integrated commit). Global options go **before** the subcommand:

```powershell
py -3 -m tools.telegram_e2e.gateway_cli --mode ssh --timeout 60 status
py -3 -m tools.telegram_e2e.gateway_cli --mode ssh --timeout 60 auth-status
py -3 -m tools.telegram_e2e.gateway_cli --mode ssh --timeout 60 send --text "probe"
py -3 -m tools.telegram_e2e.gateway_cli --mode ssh --timeout 60 messages --limit 5
py -3 -m tools.telegram_e2e.gateway_cli --mode ssh --timeout 60 cleanup --message-id <id>
```

The gateway sends only to the canonical test chat `-1005778012842` («Тестовая»)
and rejects any other chat id. Delete only your own test messages. The session is
already authorized; never re-authorize, print or copy the session, API hash or
cookies.

## Browser transport

Two browser modes, both preserving the authenticated Telegram Web session:

1. **Attach over CDP** — `TELEGRAM_E2E_CDP` or `--cdp`, for example
   `http://127.0.0.1:9222`. Playwright connects to the running browser and
   reuses its existing context. It never creates a fresh context (that loses
   cookies) and never closes the user's browser; closing the harness only
   disconnects.
2. **Dedicated persistent profile** — `launch_persistent_context` with a
   profile outside **any checkout or git worktree** of the repository and
   outside temporary directories:
   - default `~/.config/opencode/WorkspaceData/telegram-e2e/browser-profile`
   - override `TELEGRAM_E2E_BROWSER_PROFILE`
   - repo (including the main checkout when running from a worktree),
     nested-repo and temp paths are refused
   - cookies **and localStorage and IndexedDB** survive restarts, so the
     sign-in is durable

Rules for the profile:

- **Never reset, clear or delete it.** A wipe destroys the only durable
  authenticated session and forces a new interactive QR login (owner action).
- A logged-out **fresh/empty context** is not evidence of server-side
  revocation. `fresh_context_login_required` vs
  `persisted_profile_login_required` is decided by whether the durable profile
  existed **before** the browser launched, not by `localStorage` emptiness: a
  populated profile can lose its session and still have empty storage.
- On CDP attach the profile is not ours, so `browser-check` reports the
  generic `login_required` rather than claiming fresh/persisted.
- Only an explicit `AUTH_KEY_UNREGISTERED`/`SESSION_REVOKED` marker is
  reported as `server_revoked`.
- `--browser-headless` is allowed for an already-authenticated profile; the
  first interactive sign-in needs a visible window.
- Do not copy the profile into the repo, an evidence bundle or a report.
- The browser profile is not a Telethon session and cannot be converted into
  one.

## Authentication diagnostics

```powershell
python -m tools.telegram_e2e --transport browser browser-check
```

Reports one of:

| state | meaning |
|---|---|
| `authenticated` | Telegram Web composer is visible |
| `login_required` | QR/login form shown; `reason` is `fresh_context_login_required` when the durable profile did not exist before launch, `persisted_profile_login_required` when a populated profile lost its session (suspicious, still not proof of revocation), and plain `login_required` for CDP attach where the profile is not ours (storage emptiness is never used to claim "fresh") |
| `server_revoked` | explicit `AUTH_KEY_UNREGISTERED`/`SESSION_REVOKED` marker in the page or console |

The report contains booleans and fixed reason codes only: no cookies, storage
values, tokens, phone numbers, session or profile paths. Exit codes:
`0` authenticated, `3` login_required, `4` server_revoked, `5` unknown.

Honest limit: the OpenCode embedded browser is a separate process. The
harness cannot enumerate or attach to its profile without an explicit CDP
endpoint; do not infer the embedded browser's login state from an unrelated
Playwright/Brave run.


## Safety and chat identity

The only allowed destination is:

```python
from config.test_environment import TEST_CHAT_ID
```

`assert_test_chat()` runs before any external action and rejects foreign ids,
the raw MTProto peer id and usernames. The browser transport additionally
opens the chat by `TEST_CHAT_ID` and verifies the visible chat title equals
`TEST_CHAT_TITLE`; a mismatch raises `BrowserChatMismatch` before any send,
click or delete. Do not hardcode the raw peer id in handlers. Do not send to
owner chats or any other chat. Do not use production Adminbot admin rights,
production bypasses or real Stars without separate permission. Financial
scenarios belong in the official Telegram test environment; destructive fault
injection belongs on an isolated stand.

## Primitives

Telethon (`telethon` transport):

```python
from tools.telegram_e2e.runner import TelegramRunner

runner = TelegramRunner(client)  # canonical chat only
await runner.send_text("hello")
await runner.send_photo("a.jpg", caption="photo")
await runner.send_album(["a.jpg", "b.jpg"], caption="album")  # 2..10
await runner.send_video("v.mp4")
await runner.send_document("d.pdf")
await runner.send_voice("v.ogg")
await runner.reply_to(123, text="reply")
await runner.reply_to(123, photo="a.jpg", caption="photo reply")
await runner.edit_message(456, text="edited")
await runner.click_inline_button(789, button_index=0)
await runner.vote_poll(790, [0, 2])
record = await runner.wait_for_message(query="answer", timeout=120)
await runner.delete_own_messages([record.message_id])
await runner.delete_last_own(limit=10)
```

Browser (`browser` transport, `BrowserRunner`):

| primitive | browser |
|---|---|
| `send_text`, `send_photo`, `send_album` (2..10) | yes |
| `reply_to` (text/photo) | yes |
| `wait_for_message`, `get_messages`, `get_message` | yes (DOM) |
| `click_inline_button` | yes |
| `delete_own_messages`, `delete_last_own` | yes (own bubbles only) |
| `edit_message`, `vote_poll`, video/document/voice | no — raises `BrowserUiError` |

All primitives return compact `MessageRecord` / dict data (message id, date,
media kind, text, sender/chat id). `raw` is kept for follow-up operations but
is excluded from `repr` and `as_dict`, so ordinary logs do not contain full
payloads. `delete_own_messages` refuses to delete messages not sent by the
test account. In the browser transport `sender_id` is `None` because Telegram
Web does not expose the account id in the DOM; own messages are identified by
the outgoing bubble flag, and deletion of a foreign bubble is refused.

A missing DOM control is a loud `BrowserUiError`, never a guess; the harness
captures a screenshot outside the repository on failure.

## CLI

```powershell
python -m tools.telegram_e2e whoami
python -m tools.telegram_e2e --transport browser browser-check
python -m tools.telegram_e2e send --text "hello"
python -m tools.telegram_e2e --transport browser --cdp http://127.0.0.1:9222 send --text "hello"
python -m tools.telegram_e2e send --photo a.jpg --caption "photo"
python -m tools.telegram_e2e send --album a.jpg b.jpg --caption "album"
python -m tools.telegram_e2e reply --message-id 123 --text "reply"
python -m tools.telegram_e2e wait --query "answer" --timeout 120
python -m tools.telegram_e2e cleanup --last 10
python -m tools.telegram_e2e scenario --file scenario.json
python -m tools.telegram_e2e --dry-run --transport browser send --text "validated only"
```

`--dry-run` validates the canonical chat id, payload and transport plan
(including profile-path rules) without connecting, launching or sending. The
CLI never prints the API hash, session path, CDP endpoint, profile path or
browser storage.

## Declarative scenarios

`scenario` accepts JSON with ordered steps. `save_as` stores a result in the
scenario context; `$name.field` resolves it in later steps.

```json
{
  "name": "arc3-generate-reply-edit",
  "steps": [
    {
      "name": "send",
      "action": "send_text",
      "args": {"text": "Сгенерируй изображение"},
      "save_as": "sent"
    },
    {
      "name": "wait",
      "action": "wait_for_message",
      "args": {"query": "готово", "timeout": 180},
      "save_as": "bot"
    },
    {
      "name": "reply",
      "action": "reply_to",
      "args": {"message_id": "$bot.message_id", "text": "Ответ на фото"},
      "save_as": "reply"
    },
    {
      "name": "edit",
      "action": "edit_message",
      "args": {"message_id": "$reply.message_id", "text": "Ответ изменён"}
    }
  ]
}
```

Allowed actions: `send_text`, `send_photo`, `send_album`, `send_video`,
`send_document`, `send_voice`, `reply_to`, `edit_message`,
`click_inline_button`, `vote_poll`, `wait_for_message`, `get_messages`,
`delete_own_messages`.

With `--transport browser`, steps that use `edit_message`, `vote_poll`,
`send_video`, `send_document` or `send_voice` fail with `BrowserUiError`;
keep those scenarios on Telethon, or use a text/photo-only scenario in the
browser.

## Real vs integration vs mock

- **Real Telegram E2E**: Telethon over MTProto **or** Telegram Web driven in
  the authenticated browser transport, both targeting `TEST_CHAT_ID`, with
  real bot responses, real media and real server message ids. Required when
  the contract is a Telegram interaction. The browser is a real executor, not
  a mock; its limitation is DOM-level (no edit/poll/video/document/voice) and
  localized selectors.
- **Integration test**: project code with a fake Bot API/DB, no network. Good
  for logic, routing, persistence and error paths.
- **Unit/mock test**: pure functions and fakes. Good for parsing, budgets,
  policy, formatting.

Do not substitute a mock for a required real Telegram contract. Do not claim a
live send succeeded when only a dry-run or mock ran. A green test suite with a
fake page is not evidence that a live browser send worked.

## Correlation with Adminbot records

Read-only helpers for compact records (no writes, no message bodies by
default):

```python
from tools.telegram_e2e.adminbot_checks import (
    read_bot_outputs, read_media_assets, read_worker_budget,
)

read_bot_outputs(tg_message_id=123)      # mca_bot_outputs
read_media_assets(tg_message_id=123)     # mca_media_assets
await read_worker_budget(scope=f"chat:{TEST_CHAT_ID}")  # PG worker_budget
```

SQLite uses `settings.DB_PATH`; PostgreSQL uses `POSTGRES_DSN`. Both are
read-only. Omit `content_text`/`file_id` from reports unless the test needs
them.

## Failure handling

- **FloodWait**: bounded retry (default 2 retries, max 60 s per wait); longer
  waits raise `FloodWaitExceeded` instead of sleeping unbounded.
- **Revoked session**: `AuthKeyUnregisteredError`/`SessionRevokedError` become
  typed `SessionRevoked`. Re-authorize the dedicated test account safely; do
  not terminate other sessions or change security settings.
- **Browser auth**: `BrowserLoginRequired` / `BrowserSessionRevoked` /
  `BrowserUiError` are distinct. A QR screen is not assumed to be a revoked
  account; `browser-check` reports the honest state and whether the context
  looked fresh or persisted.
- **Cleanup**: delete only messages created by the test account. Do not remove
  owner history or unrelated test artifacts, and never clear the browser
  profile.

## No owner QA

Agents run Telegram E2E themselves with this runner. Never ask the owner to
send messages/photos, press buttons, run scenarios or check results. The owner
provides technical access once, not QA. If an external prerequisite is truly
unavailable, state it precisely and keep the honest engineering status.
