# TELEGRAM-LIVE-RESTORE-01 — harness restored, live session blocked by missing browser

Date: 2026-12-11 (UTC). Base: `2.58.344` (`f06b503`), worktree
`telegram-live` (detached HEAD).

## Result

| Item | Fact |
| --- | --- |
| Harness restored | commit `9f7b176` — 29 files byte-identical to `origin/e2e-vote-poll-selector-01` (`c4a99725d`) for `tools/telegram_e2e/**`, both Telegram E2E runbooks and the `adminbot-telegram-e2e` skill |
| Product code from the old branch | none carried over |
| Canonical registry addition | `config/test_environment.py::TEST_CHAT_WEB_PEER_ID` (imported by the restored `telegram_web.py`; AGENTS.md §6 names this constant) |
| Tool venv | `/scratch/cache/tool-venvs/telegram-e2e` (outside the repo), Python 3.11.2, playwright 1.66.0, asyncpg 0.32.0 |
| Runtime requirements | untouched |
| Existing sessions/profiles | none existed; none created, reset or deleted |

## Live probe (loopback runner, attach mode)

`python -m tools.telegram_e2e.browser_gateway serve` stayed up and published
its loopback endpoint; `gateway_cli --mode local status|auth-status|diagnose`
returned:

- `state=transport_unavailable`, `reason=browser_not_running`
- `profile_present=false`, `playwright_available=true`
- `identity.verified=false`, `authorized=false`
- `next_action=start_the_prepared_adminbot_e2e_chrome_shortcut`
- `canonical_chat = {id: -1005778012842, title: "Тестовая"}`

Environment facts (this container): no `~/.local/share/AdminbotE2E` profile,
nothing listening on loopback 9222, no `DISPLAY`, no host-mounted Chrome
profile. Attach mode never launches a browser and created no profile.

## Checked / not checked

- Checked: harness imports, CLI surface, runner start/stop, endpoint
  publication, typed failure taxonomy and next-action for the missing browser,
  `browser_gateway check` delegation to the running runner (no second launch).
- Not checked (impossible without the durable authenticated browser):
  Telegram `getChat`/title/membership/rights, reading new messages, sending a
  short line, receiving the Adminbot reply, reply/inline button, available
  vote. These must run once the owner starts the prepared Chrome and the
  runner reconnects.

## Next owner action

On the machine that holds the durable Telegram Web profile:

1. Start `%LOCALAPPDATA%\AdminbotE2E\config\Adminbot E2E Chrome.lnk` (or the
   matching Task Scheduler job). It opens Chrome with the durable profile and
   the loopback DevTools endpoint.
2. In that window open `https://web.telegram.org/a/#-5778012842`. If Telegram
   Web shows a login screen, sign in **in that window** as LightBaller
   (`@LightNight35`, id `9191771888`) — QR/code stay in that window and are
   never sent to an agent.
3. Run the runner on that same machine:
   `python -m tools.telegram_e2e.browser_gateway serve` with
   `ADMINBOT_E2E_BROWSER_MODE=attach`.
4. Then `gateway_cli --mode local auth-status` must report
   `authorized=true`, `identity.verified=true`, `chat_title=Тестовая`.

No session, QR, cookie, code or credential is stored in this evidence.
