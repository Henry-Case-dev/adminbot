# Hotfix 2.58.332 — vote notifications without mentions + negative grant revocation

## Identity

- Base: `3e4b82a200f65d382a3ec47ef7c14e3fdd13a30b` (deployed 2.58.332)
- Branch: `fix/lp-voting-notify-grant-01`
- Version stays `2.58.332`; no version-pin or prompt change.

## Root causes

1. **Mass tags.** `ShopVoteNotifier` was still wired into the production vote
   lifecycle and its `tick()` ran from `ShopVoteLifecycleWorker.tick()`. Its
   roster-driven `_build_chunks` appended `@username` tokens and emitted
   `mention`/`text_mention` entities; control/poll text also used `@username`
   through `target_label`, and the result facts prefixed the target with `@`.
   That produced the live multi-mention notifications (923/932/939) and an
   unrelated non-participant handle.
2. **Active grant after negative outcome.** `_reject` revoked the moderation
   grant only in the owner-confirmation branch. Reject/tie/no_votes left the
   `shop_moderation_action` grant active even though the order was cancelled.

## Fix

- `bot.py` no longer constructs/passes `ShopVoteNotifier`; the vote lifecycle
  receives no notifier. `ShopVoteLifecycleWorker.tick()` no longer calls a
  notification tick. The native pinned poll is the only vote notification.
- `services/shop_vote_notify.py`:
  - `Recipient.mention_text` removed;
  - `_build_chunks` returns one plain chunk, no recipients and no entities;
  - `_entities_from_payload` removed; delivery never reconstructs mentions;
  - `_valid_username`, `_utf16_len`, `MESSAGE_SAFE_BUDGET` removed as dead.
- `services/shop_moderation_intent.py::target_label` now prefers the resolved
  display name; if only a username is known it is plain text without `@`.
  No `@username` is emitted by poll/control text.
- `services/shop_vote_lifecycle.py`:
  - owner-confirmation `@username` tag removed;
  - result facts use the display label (no `@` prefix);
  - `_reject` revokes the moderation grant on every negative outcome
    (reject/tie/no_votes), with `owner_rejected` preserved for owner mode;
  - cancelled votes already revoke; repeated finalize cannot double-revoke
    because the vote transition is terminal and the grant store is idempotent.
- No roster read for notification, no mass/selected tags, no reminders.

## Grant evidence

Tests use the real `ActionGrantsPort`/`action_grants` store in the simulation
stack:

- reject 0:1 → grant `revoked`, refund pending, one result; repeated
  finalize/recovery leaves the same generation and no second refund/result;
- tie 1:1 → grant `revoked`;
- no_votes 0:0 → grant `revoked`;
- buyer cancel → grant `revoked`;
- approve 1:0 → grant is not `revoked`; effect executes once and the result
  reply is published once.

## Tests

Broad affected set (lifecycle/engine/result/pin/timers/periodic/contention,
intake/identity, handlers/effects/store/adaptive, panel/web, direct, reply,
prompt/seal/audit/version): **1083 passed, 6 baseline failures**.

Known baselines proven on `3e4b82a2`: the same 6 prompt-audit/model-routing/
soul1/direct-contract failures.

Mass-tag regression:
- every poll/control/result text contains no `@`;
- `_build_chunks` returns no `@`, no entities and no recipients;
- a spy notifier passed to the lifecycle is never ticked by the vote worker.

Static: `py_compile` changed Python OK; `git diff --check` OK.

Seals unchanged: L2 `0de153f1c652`, L1 `c94bc771c346`, intent
`1072c7ff323d`, edit `e052392db016`, FACTORY `d4410e69287b`,
`seal_integrity() == {}`. Audit remains 390/93/91/2/0.

## Gaps

- No deploy/SSH/Telegram/Stars; live notification text and real grant rows are
  not exercised here.
- The UI notification/reminder settings remain historical config keys; the
  active vote path no longer reads/uses them for notifications.
- This is not DONE and not self-approval.
