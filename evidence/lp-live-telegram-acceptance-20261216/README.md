# LP-LIVE-TELEGRAM-ACCEPTANCE-01 — live Telegram acceptance evidence (blocked transport)

- Task: `LP-LIVE-TELEGRAM-ACCEPTANCE-01`
- Date: 2026-12-16 (UTC)
- Base commit: `864e7a2bda60e493f7b03e5531f6545375727e6b`
- Branch: `evidence/lp-live-telegram-acceptance-20261216`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/LP-LIVE-TELEGRAM-ACCEPT-20261216`
- Scope: evidence only; no product, API, workflow or profile edits.
- Outcome: **BLOCKED by Telegram Web browser transport degradation** after the first read attempt. No live Telegram action was executed.

## Verified transport and identity facts (before degradation)

The already-running gateway (`gateway_pid=3878259`, loopback endpoint `127.0.0.1:8799`, `mode=launch`, `profile_persistence=persisted`) initially reported:

- Canonical chat id: `-1005778012842`, title: `Тестовая`.
- Telegram Web page URL (sanitized): `https://web.telegram.org/a/`.
- Initial page peer id: `-1005778012842`.
- Account identity: `expected_user_id=9191771888`, `user_id_matches=true`, `source=user_auth`, `verified=true`.
- Initial auth state: `authenticated` / lifecycle `authenticated`, `reason=composer_visible`, `page_authenticated=true`, `authorized=true`.
- Bot identity: `expected_bot_id=8802473181`, `verified=false` (`unverified` at initial check).
- Member-state operation: not supported through Telegram Web by implementation; `member --user-id 9191771888` returns `ui_automation_error` `member permissions are not available through Telegram Web` (duration 0 ms).

Raw initial responses: `raw/auth-status-initial.json`, `raw/diagnose-initial.json`.

## Transport failure observed

The first read-only `messages --limit 20` request failed with `ui_automation_error`:
`Telegram Web page is not recognizable as a logged-in chat (unrecognized_page)`
(`raw/messages-initial-error.json`, request `c7957c7e9bf04ae4afaaa2e06524569d`, duration 15327 ms).

After that failure the gateway page entered a persistent `page_loading` / `unrecognized_page` state:

- Current `status`/`auth-status`/`diagnose`: `state=unknown`, `lifecycle=page_loading`, `reason=unrecognized_page`, `has_composer=false`, `chat_title=null`, `page_peer_id=null`, `authorized=false`, `page_authenticated=false`.
- `messages` and `screenshot` requests fail with `network_unavailable` (`details.reason=transport_unavailable`), `retryable=true`.
- The gateway process (`3878259`) and its Chromium profile process remained alive; the durable profile remained persisted and was not reset, copied or modified.
- Waiting without issuing gateway requests for several minutes did not restore the page; the state remained `unrecognized_page` with `has_composer=false`.
- `member_state` remains unavailable by design through Telegram Web (`raw/member-error.json`).

Raw current responses: `raw/status-after-wait.json`, `raw/auth-status-current.json`, `raw/diagnose-current.json`, `raw/screenshot-error.json`, `raw/messages-retry-error.json`, `raw/gateway-request-log.txt`.

## Live actions

None of the required mutating live checks could be executed because the transport never returned to an authenticated chat surface:

- natural message + delivery/response: **NOT EXECUTED**;
- native inline buttons / shop windows: **NOT EXECUTED**;
- native poll / vote: **NOT EXECUTED**;
- restriction / lift restriction: **NOT EXECUTED**;
- pin / unpin: **NOT EXECUTED**;
- recent-message inspection: **FAILED** (`unrecognized_page` / `transport_unavailable`).

No message IDs, poll IDs or member states were produced. See `RESULTS.md` and `gaps.md` for per-action status and exact gaps.

## Safety constraints preserved

- Gateway PID `3878259` was not stopped or restarted.
- No second gateway, native browser, Playwright context or other Chromium was started on the durable profile.
- Profile cookies/storage were not cleared, copied, printed or edited.
- No Telegram messages were sent, edited, deleted, cleaned up, voted on, clicked, pinned, moderated or purchased.
- No production data was mutated; only read-only gateway requests were issued.
- Evidence contains sanitized gateway responses only (no cookies, tokens, CDP URLs, QR/profile data or private chat contents).

## Evidence inventory

- `identity.json` — sanitized verified identity/chat facts and transport state.
- `RESULTS.md` — per-required-check expected/actual/result/message id/poll/member state.
- `commands.md` — commands used and raw response mapping.
- `gaps.md` — exact transport and member-state gaps, reproduction details, and what was not proven.
- `raw/` — sanitized raw gateway JSON responses, request log excerpt, and process-safety notes.
- `SHA256SUMS` — checksums for the evidence files.

No screenshots were produced because `screenshot` failed with `network_unavailable` while the page was in `page_loading`.


## Attempt 2 — 2026-12-16 UTC (production 2.58.361, gateway PID 1580608)

The canonical gateway was re-verified authenticated in «Тестовая» (persisted profile, no reset):
status/auth-status/messages succeeded; natural message `1411` was delivered and real bot
replied `1412`; `/shop` produced real bot panel `1414` with owner-reference copy and native
button labels; screenshot retained. Direct click failed `BrowserBotIdentityUnverified`, and
scenario click reported `message has no enabled inline controls` on current WebA; member-state
endpoint remains unsupported. No cleanup/delete/paid/harmful action was performed; all created
test messages are preserved. Full per-check results, gaps, commands, raw responses and
screenshot are under `attempt-2-2.58.361/`.
