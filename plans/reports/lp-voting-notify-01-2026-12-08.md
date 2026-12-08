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

## Independent-review fixes (rev31, 2026-12-08)

Four blocking findings were addressed in the same managed worktree; no
"alternate" notification path was introduced.

1. **Owner-only global mode (ACL).** `POST /admin/vote-notification-mode` now
   requires the explicit owner (`settings.ADMIN_USER_ID`) when `chat_id is
   None`; an effective global-admin role is not the owner.  A per-chat override
   keeps the existing authorized shop-edit scope.  The read contract reports
   `notification_mode.can_edit` separately from the timer `can_edit`, so a
   non-owner global admin still edits timers but the mode is read-only.  New
   test: `test_vote_notification_mode_global_write_is_owner_only`.
2. **One durable plan claim.** `ShopVoteStore.claim_notification_plan` /
   `finish_notification_plan` / `release_notification_plan` implement a
   `BEGIN IMMEDIATE` compare-and-set on `notification_json.plan_claim` per open
   vote (lease + bounded retry).  Concurrent publishers/recovery ticks resolve
   the full current roster and insert chunks exactly once; a crashed
   plan is completed from the durable outbox rows, never re-read into a
   different snapshot.  Recipients stay deterministic by `user_id`, with no
   first-N cap.  Tests:
   `test_concurrent_plan_claim_is_exclusive_across_connections`,
   `test_concurrent_planners_produce_one_complete_deduplicated_plan`,
   `test_roster_read_failure_releases_plan_for_retry`,
   `test_crashed_plan_with_rows_is_finished_not_replanned`.
3. **Roster freshness/provenance.** `resolve_mention_recipients` now reads the
   existing sync state's `completeness`, `last_sync_at`, `telegram_count` and
   the identity-read success.  A stale or unknown full sync is reported as
   partial (`roster_stale`/`roster_unknown`), never silently complete; a
   transient read failure no longer seals a permanent empty plan.  This is a
   diagnostic flag, not a vote gate.  Test:
   `test_stale_full_sync_is_partial_and_fresh_full_is_complete`.
4. **Close/send fencing.** The outbox claim is fenced on the vote still being
   `open`, `cancel_terminal_notifications` also cancels on `finalizing`, and
   `_deliver` re-checks `state == open` and the declared `closes_at` before the
   Telegram call.  A claimed but unsent Rich chunk is cancelled when
   finalization has begun; Rich failure never cancels the poll or the effect.
   Tests: `test_claimed_chunk_is_cancelled_when_finalization_began`,
   `test_finalizing_vote_cancels_pending_plan_before_delivery`,
   `test_rich_delivery_failure_does_not_gate_vote_finalization` (regression
   guard; already green before the fence, preserved by it).

RED/GREEN: the six defect tests fail on the pre-fix sources (claim method
absent; stale full accepted; claimed/finalizing chunks actually sent) and pass
on the fix.  The failure-not-gate test is a preserved invariant (green before
and after) rather than a defect reproducer.

Re-run (rev31): `tests/test_shop_vote_rich_notifications.py` 27 passed;
`tests/test_shop_web.py` 63 passed; affected vote/lifecycle/web/timers/param
catalog/moderation/store batch 285 passed; `py_compile` and
`git diff --check` clean.  Live Rich Message acceptance and the Reviewer's
independent Browser Use pass remain outstanding.

## Rev32 hardening (same worktree, after rev31)

The rev31 claim closed the common race but still allowed a planner whose lease
expired **while it was resolving** to append rows after a second planner had
taken over, and the outbox insert + plan seal were two transactions.  Rev32
removes that window:

* `ShopVoteStore.commit_notification_plan` verifies the claim token inside the
  same `BEGIN IMMEDIATE` that inserts every chunk and writes the sealed
  `rich`/`plan_claim=done` marker.  An overtaken planner raises
  `NotificationPlanFenced` and inserts nothing; a complete plan is always one
  atomic snapshot.
* The stored claim now carries its own `lease_seconds`; a later caller cannot
  extend an older claim's lease by passing a longer value.
* Incomplete/conflicting existing rows are never marked complete or sent:
  recovery cancels them, discards only unsent `rich_v1` rows for that vote/step,
  releases the claim for a bounded retry and replans from a fresh full roster.
  Complete rows from a crash after the atomic insert are still recovered
  without re-reading the roster.
* Delivery re-checks `state == open` **and** `plan_claim == done` immediately
  before `sendRichMessage` (not only at claim time); finalization/cancel cancels
  pending **and** in-flight claimed rows.  No stale mention after finalizing or
  cancel; poll/effect remain ungated.
* `ShopVoteNotificationCoordinator.cancel` now cancels `sending` rows too, so
  the finalizer's own cancel cannot miss an in-flight claim.

New tests: `test_overtaken_planner_cannot_insert_or_seal`,
`test_incomplete_chunk_batch_is_not_sent_or_marked_complete`,
`test_transport_refence_blocks_finalization_race`.  Full rich suite: 30 passed;
affected regression 350 passed; owner ACL test in `test_shop_web.py` (63
passed); Playwright UI matrix PASS; `py_compile` and `git diff --check` clean.
No production writes/SSH/Telegram/Stars; live Rich acceptance remains with the
independent Reviewer.

## Rev43 dispatch boundary (final close/send race)

The rev32 pre-transport re-check still had a real race: finalization could
transition and cancel between the last check and the actual
`send_rich_message`, so a blocked transport could deliver after the vote was
already rejected.  Rev43 moves the boundary to the existing durable outbox:

* `ShopVoteStore.begin_notification_dispatch` is a per-vote CAS
  (`notification_json.dispatch`, generation/token/lease) that requires
  `state='open'` and a complete plan.  If finalization wins the transition
  first, the dispatcher is refused and never calls transport.
* The finalizer transitions to `finalizing` first, then
  `ShopVoteNotificationCoordinator.settle_before_terminal` waits **bounded**
  (5 s) for a known outcome.  A normal in-flight send resolves `sent`/`failed`
  and is recorded before finalization continues; a blocked send is abandoned
  as unknown, pending chunks are cancelled and the vote may complete.
* `resolve_notification_dispatch` records the outbox row and `rich_sent` in the
  same short transaction that releases dispatch ownership.  If the dispatch was
  abandoned, the late transport result is written as `late_unknown`/failed and
  never as a valid delivered notification.
* No DB write lock is held across the network await; the finalizer polls
  read-only state and sleeps between reads.
* `cancel` uses the same settle path, so buyer/admin/emergency-stop terminal
  transitions cannot complete through an in-flight send either.
* Dispatch lease is 120 s; a crash is recovered through the existing stale
  notification path.  If transport outcome cannot be known, diagnostics say
  `rich_unknown`/`late_after_terminal`; no exactly-once claim is made.

New regression (real lifecycle/store/fake transport, blocked mid-call):
`test_finalization_waits_for_blocked_transport_then_records_sent` (finalization
cannot finish until the send resolves; one transport call; `rich_sent` true;
no second send) and
`test_finalization_timeout_marks_late_transport_unknown` (bounded timeout
completes the vote; later unblock is `late_unknown`, `rich_sent` false, row
failed `late_after_terminal`, no second send).  Both fail on `d821f920`
(RED), pass on rev43 (GREEN).

Re-run: rich suite 31 passed; affected vote/web/param/moderation/store batch
351 passed; Playwright UI matrix PASS; `py_compile`, `git diff --check` clean.
Live Telegram/push and independent Browser Use remain Reviewer-stage.

## Rev52 busy-refusal fix (remaining chunks)

Independent probe found one more defect: `_deliver` treated every
`begin_notification_dispatch()` refusal as terminal and cancelled the claimed
row.  A valid in-flight lease for the **same open vote** (crash/restart
mid-send) therefore cancelled the next pending chunk; remaining chunks were
never delivered.

Fix:

* `begin_notification_dispatch` now returns a typed result:
  `ok` / `busy` / `not_open` / `no_plan` / `missing`.
* `_deliver` cancels only `not_open` (or missing/incomplete plan).
* On `busy` with the vote still open, the claimed row is returned to
  `pending` through the existing `retry_notification` method with
  `next_attempt_at >= dispatch.started_at + dispatch.lease_seconds`; no new
  runtime/scheduler.  The existing stale-outbox path resolves the crashed
  chunk as `delivery_unknown`; the deferred chunk is delivered once after the
  lease.  No duplicate recipients/chunks and no cancellation of remaining
  chunks.
* Terminal behavior is unchanged: `not_open` still cancels; terminal
  settle/late_unknown invariants are preserved.

New regression:
`test_busy_dispatch_keeps_remaining_chunk_pending_and_delivers_later` (crash
mid-send + remaining pending chunk: first tick does not cancel; later exactly
one delivery of the remaining chunk; crashed chunk becomes failed
`delivery_unknown`; vote stays open) and
`test_not_open_dispatch_refusal_still_cancels_chunk` (terminal refusal still
cancels, no transport).  Both fail on `cee1ad57` (RED) and pass on rev52
(GREEN).  Rich suite 33 passed; affected regression 353 passed; UI unchanged.
