# Gaps and blockers — LP-LIVE-TELEGRAM-ACCEPTANCE-01 attempt 1 (historical)

> **Superseded:** attempt 1 transport blocker was resolved on gateway PID 1580608. Current gaps and partial live results on production 2.58.361 are in `attempt-2-2.58.361/gaps.md` and `attempt-2-2.58.361/RESULTS.md`. The text below is retained as historical attempt-1 record.

## G1. Telegram Web transport degraded to unrecognized page (blocking all live checks)

**Status:** blocking transport gap; not fixed here (evidence-only task).

**Observable facts:**

1. At 2026-12-16 16:53:31 UTC the already-running gateway (PID `3878259`) reported a healthy authenticated Telegram Web page:
   - `state=authenticated`, `lifecycle=authenticated`, `reason=composer_visible`
   - `page_url=https://web.telegram.org/a/`, `page_peer_id=-1005778012842`
   - canonical chat `-1005778012842`, title «Тестовая»
   - account identity `9191771888` verified from `user_auth`.
2. The first read-only `messages --limit 20` request failed after ~15.3 s:
   - `ok=false`, `code=ui_automation_error`
   - message: `Telegram Web page is not recognizable as a logged-in chat (unrecognized_page)`.
3. From then on every snapshot/probe reports:
   - `state=unknown`, `lifecycle=page_loading`, `reason=unrecognized_page`
   - `has_composer=false`, `chat_title=null`, `page_peer_id=null`
   - `authorized=false`, `page_authenticated=false`
   - failure `reason=page_loading`, `next_action=wait_for_telegram_web_to_load`.
4. `messages` and `screenshot` requests fail with `network_unavailable` (`details.reason=transport_unavailable`, `retryable=true`), ~20 s per attempt.
5. Passive waiting without touching the gateway did not restore the page; the next snapshot still returned `unrecognized_page` with `has_composer=false`.
6. Gateway process `3878259` and its Chromium profile process remain alive; the durable profile remains persisted. The profile was not reset, copied or modified directly, and the gateway was not restarted (per task constraint).

**Reproduction (read-only):**

```bash
$PY -m tools.telegram_e2e.gateway_cli --mode local auth-status   # initially authenticated/composer_visible
$PY -m tools.telegram_e2e.gateway_cli --mode local messages --limit 20
# -> ui_automation_error: unrecognized_page
$PY -m tools.telegram_e2e.gateway_cli --mode local status
# -> unknown/page_loading/unrecognized_page, has_composer=false, page_peer_id=null
$PY -m tools.telegram_e2e.gateway_cli --mode local messages --limit 20
# -> network_unavailable / transport_unavailable
```

**Impact:** cannot inspect recent messages, send natural messages, interact with inline buttons or shop windows, vote, pin, or perform/verify moderation. No live product behavior was exercised, so no Adminbot product defect is claimed or ruled out.

**Not attempted per constraints:** restarting/stopping the gateway, launching another browser on the same profile, copying/clearing the profile, or manual profile recovery.

## G2. Member-state query is unsupported through Telegram Web

**Status:** implementation limitation of the Telegram Web transport.

`member --user-id 9191771888` always returns immediately (0 ms):

- `ok=false`, `code=ui_automation_error`
- message: `member permissions are not available through Telegram Web`

Raw: `raw/member-error.json`.

**Impact:** even if the page transport recovered, live member permission/restriction state cannot be verified through this gateway path as implemented. No alternative read-only verification path was attempted in this evidence-only task.

## G3. Required live checks not executed

Because G1 blocked the transport, these required checks were not executed and remain unproven:

- recent-message inspection;
- natural message + bot response/delivery verification;
- native inline buttons / shop category/product/Back/Close panel flow (no-payment path);
- native poll creation/vote via safe free moderation flow;
- restriction apply/lift with independent member-state verification;
- pin/unpin via safe natural path.

No message IDs, poll IDs, screenshots or member states were produced. No test messages were created, modified or deleted; the test chat history was left untouched by this attempt.

## G4. Screenshots unavailable

`screenshot --label live-accept-blocked` failed with `network_unavailable` / `transport_unavailable` while the page was in `page_loading`. No screenshot file should be expected; none was retained.
