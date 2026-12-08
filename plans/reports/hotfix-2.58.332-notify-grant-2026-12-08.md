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
- `services/shop_vote_notify.py` is deleted entirely; no import references
  remain. `services/shop_config.py::notification_settings` is removed.
- `services/param_catalog.py` no longer exposes the 13
  `shop.votes.notify.*` specs; stored legacy values stay inert.
- `services/shop_moderation_intent.py`:
  - `sanitize_target_label` strips leading `@` from every token at the
    construction boundary;
  - `target_label` prefers the resolved display name, then plain username,
    never `@`;
  - `IntentDraft.as_intent`/`as_params` sanitize stored label/username.
- All vote-path display points use the sanitizer: intake preview/offer,
  confirmation, lifecycle `_result_facts`, policy document target label and
  web vote history target/initiator labels.
- `services/shop_vote_lifecycle.py`:
  - owner-confirmation `@username` tag removed;
  - result facts use the display label (no `@` prefix);
  - `_reject` revokes the moderation grant on every negative outcome
    (reject/tie/no_votes), with structured reason from `result["reason"]`
    (`tie`, `no_votes`, ...) and `owner_rejected` preserved for owner mode;
  - cancelled votes revoke with `vote_cancelled`; repeated finalize cannot
    double-revoke because the vote transition is terminal and the grant store
    is idempotent.
- No roster read for notification, no mass/selected tags, no reminders.

## Grant evidence

Tests use the real `ActionGrantsPort`/`action_grants` store in the simulation
stack:

- reject 0:1 → grant `revoked`, reason `vote_not_passed`, refund pending, one
  result; repeated finalize/recovery leaves the same generation and no second
  refund/result;
- tie 1:1 → grant `revoked`, reason `tie`;
- no_votes 0:0 → grant `revoked`, reason `no_votes`;
- buyer cancel → grant `revoked`, reason `vote_cancelled`;
- owner reject → grant `revoked`, reason `owner_rejected`;
- approve 1:0 → grant is not `revoked`; effect executes once and the result
  reply is published once.

## Tests

Broad affected set (lifecycle/engine/result/pin/timers/periodic/contention,
intake/identity, handlers/effects/store/adaptive, panel/web/param, direct,
reply, prompt/seal/audit/version): **1128 passed, 6 baseline failures**.

Known baselines proven on `3e4b82a2`: the same 6 prompt-audit/model-routing/
soul1/direct-contract failures.

Mass-tag regression:
- message-only target label `@legit_handle` renders as `legit_handle` with no
  `@` anywhere in preview/control/result;
- resolved username still replaces a wrong stored label, as plain text;
- every poll/control/result text contains no `@`;
- a spy notifier passed to the lifecycle is never ticked by the vote worker.

Static: `py_compile` changed Python OK; import graph OK (bot.py syntax checked
separately); `git diff --check` OK.

Seals unchanged: L2 `0de153f1c652`, L1 `c94bc771c346`, intent
`1072c7ff323d`, edit `e052392db016`, FACTORY `d4410e69287b`,
`seal_integrity() == {}`. Audit is now 389/93/91/2/0 (deleted dead module).

## Gaps

- No deploy/SSH/Telegram/Stars; live notification text and real grant rows are
  not exercised here.
- The UI notification/reminder settings remain historical config keys; the
  active vote path no longer reads/uses them for notifications.
- This is not DONE and not self-approval.
