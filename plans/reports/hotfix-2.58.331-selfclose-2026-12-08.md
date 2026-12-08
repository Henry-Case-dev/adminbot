# Hotfix 2.58.331 — LP-VOTING self-close finalization / timer note / target identity

## Identity

- Base: `62c287db27a079c7e395216ae54d027ecd958022` (deployed 2.58.331)
- Branch: `fix/lp-voting-selfclose-01`
- Version stays `2.58.331`; no version-pin or prompt change.

## Root causes

1. **Self-close finalization.** A poll created with `open_period` can close by
   its own timer while `stopPoll`/the closed update carries
   `total_voter_count=None`. `_finish_finalizing` still required a native total
   for v60, waited up to 120 s, then failed the order as `incomplete_ballots`.
   The durable ballots were already authoritative.
2. **Timer control.** The legacy voting settings endpoint edits
   `shop.votes.poll_seconds`, but new votes take their timer from the per-chat
   `shop.votes.timers` table through `resolve_vote_timer`. The payload note
   implied `poll_seconds` controls native polls; it does not for new votes.
3. **Target identity.** `_finalize_moderation` filled `target_username` only
   when the intent did not already have one. A model/established string (for
   example the initiator's `@LightNight35`) could therefore survive as the
   target mention even though `verify_target` had resolved a different member
   (`LightNight34`). Poll/control text only renders this target field, so the
   wrong handle was shown.

## Fix

- `_finish_finalizing`: at/after `closes_at`, finalize from durable ballots
  whose `updated_at` is inside the voting period. No native total required and
  no 120 s wait. Ballots exactly at the deadline count; later answers are
  recorded but excluded from the tally (`late_excluded`). The native-total
  completeness check compares against the period-counted set, so a late
  ballot cannot turn a valid closed result into `incomplete_ballots`. Same
  path yields approve/reject/tie/no-votes; restart recovery uses the same
  durable logic.
- `_finalize_moderation`: the resolved member is the authoritative target
  identity. When a member is resolved, `target_username`/`target_label` are
  replaced from `verify_target` facts before preview/publish, so a model or
  established string cannot become the poll/control mention. A message-only
  target (`target_user_id is None`, e.g. `delete_message`) has no member
  resolution and keeps the user's label/message id.
- `/api/shop/admin/overview` note now states that `poll_seconds` is only a
  legacy fallback and new polls use `shop.votes.timers`; the legacy endpoint
  docstring says the same. No second timer source was introduced;
  `session_ttl` is untouched.
- No mass/selected tagging path was added or enabled; the existing native pin
  remains the notification.

## Measured status

- **approve** (1:0, total=None, deadline reached): `VOTE_EXECUTED`, target
  restricted once, order DELIVERED, result reply once, no refund.
- **reject** (0:1): `VOTE_REJECTED`, no effect, refund pending/outbox, one
  result reply; later recovery adds no refund/result.
- **tie** (1:1): `VOTE_REJECTED`, result reason `tie`, truthful tie text, no
  effect.
- **no_votes** (0:0): `VOTE_REJECTED`, result reason `no_votes`, truthful
  no-participation text, no effect.
- **late answer**: answer exactly at `closes_at` counts; +1 s answer is
  excluded (`period_recorded=1`, `late_excluded=1`).
- **known native total + late answer**: closed snapshot `native_total=1`,
  late +1 s ballot excluded; `VOTE_EXECUTED` 1:0, no refund, not
  `incomplete_ballots`.
- **message-only target**: `delete_message` with `target_user_id=None` keeps
  the user's `@legit_handle` label.
- **resolved target**: a wrong stored label is replaced by the resolved
  member's identity (the `@u5005` case).
- **restart during finalizing**: period ballots tally and execute once.
- **timer**: `VotePolicy(poll_seconds=60, timers=...)` preview uses the
  timer table value (900), not 60.
- **identity**: resolved `@u5005` replaces a wrong stored username; preview
  text contains the resolved target and not the wrong string.

## Tests

Broad affected set (lifecycle/engine/result/pin/timers/periodic/contention,
intake, handlers, effects/store/adaptive, panel, web, direct, reply
230/220/01/rev191, vote simulation): **786 passed, 2 baseline failures**.

Same set on `62c287db`: **778 passed, same 2 baseline failures**.

Six known baselines on `62c287db`: the same prompt-audit/model-routing/
soul1/direct-contract failures as before (2 passed of the selected set).

Prompt audit test: **12 passed**; seals unchanged:
L2 `0de153f1c652`, L1 `c94bc771c346`, intent `1072c7ff323d`,
edit `e052392db016`, FACTORY `d4410e69287b`, `seal_integrity() == {}`.

Static: `py_compile` changed Python OK; `git diff --check` OK.

## Gaps

- No deploy/SSH/Telegram/Stars; live approve/reject/tie/no-votes and the real
  notification mention are not executed here.
- Tie live requires two real identities; not attempted.
- Production-scale load and real Telegram poll timing remain unproven.
