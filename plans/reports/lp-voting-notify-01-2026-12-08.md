# LP-VOTING-NOTIFY-01 — two-mode vote notifications (2026-12-08)

Source: owner requirement `plans/owner_inputs/2026-12-08-voting-rich-notifications.md`
(§§1–22), which supersedes only the conflicting absolute mention ban of
`2026-12-08-voting-simplification-ux-law.md`.

## Owning contract

One owner setting, two explicit values, scoped exactly like the voting timer
table:

* `shop.votes.notification_mode` = `pin_only` (default when no applicable
  explicit value) | `pin_and_mentions`;
* global value lives in the existing hot settings cache;
* per-chat value lives in the existing `chat_params.overrides` namespace;
* absence of the chat value inherits the global value; absence of both is
  `pin_only`;
* legacy adaptive `severity`/`strategy`/`reminder` fields are never read as a
  mode and their pending outbox rows are cancelled.

The mode is frozen into `shop_votes.intent_json` and `notification_json` at
poll creation.  Changing the setting affects only later votes.

Mandatory in both modes: `pin_chat_message(chat_id, poll_message_id,
disable_notification=False)` on the poll itself.  No unpin, no re-pin for
push, no `unpinAllChatMessages`, no admin-pin interference.  The initial poll
is sent silently; the pin is the native notification.  Pin success is not a
push-delivery claim.

`pin_and_mentions` adds exactly one logical `sendRichMessage` notification of
all currently trusted human members:

* rich HTML `<details><summary>Оповещение участников</summary>…</details>`
  with no `open` attribute; every mention is inside the collapsed block;
* real `tg://user?id=...` inline mentions (display `@username` when the
  canonical identity has one, otherwise the display name); no fake
  `https://t.me/...` links, no inline buttons, no ephemeral/draft message;
* alerts enabled (`disable_notification=False`), `reply_parameters` to the
  poll and `message_thread_id` when the poll came from a forum topic;
* all current humans from the canonical registry, excluding bots and
  confirmed departed members, deduplicated by `user_id`; no activity, role,
  initiator, target or prior-voter exclusion;
* partial roster is reported honestly and never gates the poll;
* chunks only when the documented rich-message text limit (32768 characters)
  requires them; no first-N/recipient cap and no repeated recipient;
* no paid broadcast, no new HTTP client, no second scheduler/queue/registry.

## Existing infrastructure reused

* `ShopVoteStore` `shop_vote_notifications` durable outbox
  (claim/retry/fail/cancel, idempotent `(vote, step, chunk)` key);
* lifecycle worker tick (the only scheduler);
* `tg_identity` + `tg_chat_membership` participant registry and its
  MTProto/Bot API freshness metadata;
* aiogram `Bot.send_rich_message` and the installed 3.31.0 types;
* `mca_bot_outputs` provenance ledger.

New module: `services/shop_vote_notification.py`
(`ShopVoteNotificationCoordinator`, `resolve_notification_mode`,
`resolve_mention_recipients`, `build_rich_chunks`).

## Telegram/Rich API facts verified for this pass

* `sendRichMessage` returns a `Message`; `rich_message` is an
  `InputRichMessage`; `disable_notification`, `reply_parameters` and
  `message_thread_id` are supported.
* `InputRichMessage` accepts exactly one of `html`/`markdown`/`blocks`.
* `InputRichBlockDetails` is the structured equivalent of `<details>`; the
  `open` attribute/`is_open=True` is opt-in.
* `RichTextMention` (by username) and `RichTextTextMention` (by user id)
  exist; HTML `tg://user?id=...` renders as an inline mention.
* Documented limits: 32768 UTF-8 characters, 500 blocks including nested
  blocks, 16 nesting levels, 50 media, 20 table columns; no recipient cap.
* Installed aiogram 3.31.0 exposes `Bot.send_rich_message` and all
  `InputRich*`/`RichText*` types; a real `InputRichMessage(html=...)` is
  serialized by the normal session transport (verified by the test fake and
  `tools/ui_voting_timers_admin_e2e.py`).
* Docs: `https://core.telegram.org/bots/api/methods/sendrichmessage.md`,
  `/types/inputrichmessage.md`, `/types/inputrichblockdetails.md`,
  `/types/richtextmention.md`, `/types/richtexttextmention.md`,
  `/rich-messages.md`.

## Reliability

* Claim state (`pending`/`sending`/`sent`/`failed`/`cancelled`) and claim
  token are the existing ones; no exactly-once claim.
* `retry_after`/FloodWait is retried at the requested time; definitive 4xx is
  a failure; a transient 5xx may retry with bounded backoff; an ambiguous
  timeout/network outcome is terminal `delivery_unknown` and is never resent.
* A crashed `sending` lease is resolved as unknown (never blind-resend).
* Pending rows for terminal votes are cancelled; a missing plan for a frozen
  mention-mode vote is recovered from the durable row (no old backlog).
* Rich delivery failure never cancels/extends the vote, changes electors or
  delays an approved effect.

## UI

One compact `Оповещение о голосованиях` block beside the timers, using the
existing global/chat scope selector:

* `Только закрепление` — «Опрос закрепляется с нативным уведомлением
  Telegram.»;
* `Закрепление + упоминания` — «Дополнительно упоминаются участники чата.
  Список упоминаний свёрнут для компактности.»;
* inherited/source state, save, confirmed notice, server error retained,
  restore inheritance for a chat override, desktop and mobile layout.

Vote details already expose `notification`: frozen mode, pin confirmed, rich
sent/not sent, included humans (not push received), partial roster,
pending/failed outbox count and the exact last Telegram error.  No chat
technical report is sent.

## Diagnostics / self-chatter

The poll and every rich chunk are written to `mca_bot_outputs` with
`source_feature=shop_vote_poll|shop_vote_notification`; the result already had
its ledger row.  Their text is not inserted into `smart_messages`, so it is
provenance/history rather than ordinary participant speech; real human
messages remain eligible for initiative and the mandatory result is unchanged.

## Wording

Mute poll questions now say `Замутить`/`Мутить` (not universal
`Ограничить`); kick/ban/delete/media/one-shot reverse questions keep their
concrete action.  A reason is displayed as `Заявленная инициатором причина`,
not as a proven rule violation.

## Verification performed (this Builder pass)

* `tests/test_shop_vote_rich_notifications.py` — 19 tests: modes/default,
  chunking 2000 recipients (no cap), roster bots/departed/partial,
  pin-only no extra message, mention-mode one closed message, frozen modes /
  settings apply next, terminal suppression, ambiguous no-resend, FloodWait
  retry, restart dedup, lost-plan recovery, 1300-recipient chunking, partial
  roster non-gate, provenance/no self-chatter, wording.
* Affected regression: 220 tests across lifecycle/adaptive/pin/effects/
  moderation/web/timers/param catalog — pass.
* Broader vote/shop regression: 187 tests — pass.
* `tools/ui_voting_timers_admin_e2e.py`: `UI-E2E PASS`, 6 viewports
  (desktop 1440/1280/1024, mobile 390/320, mobile landscape), including mode
  save, reload persistence, inheritance and mobile stacking.  Evidence:
  `plans/features/voting-timers-admin-ui-01/evidence/`.
* `py_compile`, `git diff --check` — pass.

## Honest gaps (Builder stage)

* No Telegram/SSH/Stars/deploy mutations in this pass by instruction.
* Live Rich Message acceptance (actual `sendRichMessage` response, details
  collapsed on a real client, native mention semantics, mute/closed receiver,
  possible system push) remains for the independent Reviewer/live stage.
  Push observability may remain `UNVERIFIED`, not PASS/FAIL.
* "Included mentions" is never reported as "push received"; no push metric is
  fabricated.
