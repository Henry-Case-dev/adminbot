---
name: adminbot-telegram-e2e
description: Permanent MTProto/Telethon E2E runner for Adminbot's canonical test chat «Тестовая» — send/reply/edit/click/vote/wait/cleanup primitives, safety guard, declarative scenarios, read-only DB correlation.
---

# Adminbot Telegram E2E

Use this skill when a change needs a **real Telegram chat** interaction that
cannot be proven by unit/integration tests: text/photo/album/video/document/
voice delivery, replies to a specific message, message edits, inline-button
presses, native poll votes, asynchronous bot replies, and correlation with
Adminbot's own durable records.

This is permanent infrastructure, not a one-off script. Do not build a second
dev harness or an always-on LLM tester.

## Required environment

Tool dependencies live only in `tools/telegram_e2e/requirements.txt`; they are
**not** product runtime requirements. Create a **separate tool venv outside the
repository and outside the product `.venv`**, for example under the workflow
workspace:

```powershell
$toolVenv = Join-Path $env:USERPROFILE ".config\opencode\WorkspaceData\tool-venvs\telegram-e2e"
python -m venv $toolVenv
& "$toolVenv\Scripts\python.exe" -m pip install -r tools/telegram_e2e/requirements.txt
```

Run the harness with that interpreter, e.g.
`& "$toolVenv\Scripts\python.exe" -m tools.telegram_e2e whoami`.
Never install Telethon, asyncpg or python-socks into the product `.venv`.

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

## Network prerequisite (honest limitation)

The current workstation cannot reach Telegram MTProto directly (six observed
timeouts, no local proxy). The LightNight **Web** session is not a Telethon
session. Therefore:

- the harness is live-ready, but a live send needs a reachable MTProto path
  (proxy or a host with MTProto access);
- never fake a live send or present a mock as real E2E;
- if MTProto is unreachable, record the exact blocked prerequisite and
  continue independent work instead of asking the owner to test.

## Safety and chat identity

The only allowed destination is:

```python
from config.test_environment import TEST_CHAT_ID
```

`assert_test_chat()` runs before any external action and rejects foreign ids,
the raw MTProto peer id and usernames. Do not hardcode the raw peer id in
handlers. Do not send to owner chats or any other chat. Do not use production
Adminbot admin rights, production bypasses or real Stars without separate
permission. Financial scenarios belong in the official Telegram test
environment; destructive fault injection belongs on an isolated stand.

## Primitives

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

All primitives return compact `MessageRecord` / dict data (message id, date,
media kind, text, sender/chat id). `raw` is kept for follow-up operations but
is excluded from `repr` and `as_dict`, so ordinary logs do not contain full
payloads. `delete_own_messages` refuses to delete messages not sent by the
test account.

## CLI

```powershell
python -m tools.telegram_e2e whoami
python -m tools.telegram_e2e send --text "hello"
python -m tools.telegram_e2e send --photo a.jpg --caption "photo"
python -m tools.telegram_e2e send --album a.jpg b.jpg --caption "album"
python -m tools.telegram_e2e reply --message-id 123 --text "reply"
python -m tools.telegram_e2e wait --query "answer" --timeout 120
python -m tools.telegram_e2e cleanup --last 10
python -m tools.telegram_e2e scenario --file scenario.json
python -m tools.telegram_e2e --dry-run send --text "validated only"
```

`--dry-run` validates the canonical chat id and payload without connecting or
sending. The CLI never prints the API hash or session path.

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

## Real vs integration vs mock

- **Real Telegram E2E**: Telethon over MTProto to `TEST_CHAT_ID`, real bot
  responses, real media and real message ids. Required when the contract is a
  Telegram interaction.
- **Integration test**: project code with a fake Bot API/DB, no network. Good
  for logic, routing, persistence and error paths.
- **Unit/mock test**: pure functions and fakes. Good for parsing, budgets,
  policy, formatting.

Do not substitute a mock for a required real Telegram contract. Do not claim a
live send succeeded when only a dry-run or mock ran.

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
- **Cleanup**: delete only messages created by the test account. Do not remove
  owner history or unrelated test artifacts.

## No owner QA

Agents run Telegram E2E themselves with this runner. Never ask the owner to
send messages/photos, press buttons, run scenarios or check results. The owner
provides technical access once, not QA. If an external prerequisite is truly
unavailable, state it precisely and keep the honest engineering status.
