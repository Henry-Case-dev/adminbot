# Gaps — LP-LIVE-TELEGRAM-ACCEPTANCE-01 attempt 2 (2.58.361)

## Verified working live surface now

After the earlier blocked attempt, the canonical gateway (now PID `1580608`) is authenticated
in «Тестовая»: status/auth-status, recent messages, natural message send, real bot reply
(`1411`/`1412`), `/shop` panel rendering (`1413`/`1414`) and screenshot all succeed. The
required reference shop copy and button labels are present in the real official Telegram Web
chat, so the prior `unrecognized_page` transport blocker is resolved for text delivery and
screenshots.

## G1. Native inline button click blocked by current WebA adapter

Message `1414` visibly carries inline buttons in Telegram Web and `messages` text includes
their labels, but:

1. Direct gateway `click` on message `1414` with text `Мои покупки` returned raw
   `ok=false`, `code=internal_error`, `message="internal browser runner error"`
   (`raw/click-shop-mine.json`). The raw JSON has no typed error class; the running gateway
   log excerpt records the actual guard failure `error=BrowserBotIdentityUnverified` for
   request `lp-live-361-click-mine` (`raw/gateway-log-excerpt.txt`). Indirect evidence:
   `status-pre.json` has `bot_identity.verified=false`, `source=none`; message `1414`
   extraction has `sender_id=null`. The running gateway PID `1580608` was launched from a
   separate worktree (`raw/process-gateway.txt`), whose tooling differs from this older
   evidence-branch base (the snapshot's `browser_identity.py` does not contain
   `BOT_IDENTITY_JS`); the concrete typed reason is therefore evidenced by the gateway log,
   not by snapshot source. Guard refused before clicking (no mutation).
2. Scenario `click_inline_button` path (`raw/scenario-click-mine.json`) returned
   `ScenarioError: message has no enabled inline controls`. No `buttons` count field is
   stored in that raw response; `buttons=0` is an inference from the runner code
   (`browser.py` refuses with this message when `total == 0`), not a saved extraction
   value. The button labels are present in the bubble text, so the current WebA control DOM
   was not matched by the gateway button selector/painted-oracle path.

Impact: shop panel Back/Close/navigation, product screens, native button actions, native
poll creation/voting, and any action requiring an inline press cannot be proven live until
the gateway adapter is updated for this WebA DOM. No product defect is claimed; the real
Telegram panel is rendered correctly.

## G2. Member-state endpoint remains unsupported through Telegram Web

Attempt-1 already recorded `member` `ui_automation_error` (`member permissions are not
available through Telegram Web`). Same capability limitation persists; independent member
restriction apply/lift verification is therefore impossible through this gateway path.

## G3. Remaining non-executed live checks

- poll/vote via safe free moderation: not attempted (no click/vote transport; no harmful
  moderation created);
- restriction apply/lift and independent member state: not executed (G2 + safety);
- pin/unpin via safe natural path: not executed (no safe button/context path attempted).

No real Stars/payment/cleanup/delete was used. Test chat messages from this attempt remain
preserved.
