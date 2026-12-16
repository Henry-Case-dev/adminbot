# FIX — actual cause and behavior

## Root cause

`services/shop_moderation_intent.verify_target` rejected status `left` as `target_not_member`; `shop_vote_lifecycle._apply_moderation_locked` then treated that pre-check failure as a terminal execution failure, cancelled/refunded the order and released the obligation. The product decision was already approved by the vote, so absence from the chat must not revoke it. A second defect in restoration was the absence of a generic audited way to reopen the exact failed/cancelled rows after an external state was already observed.

## Implemented behavior

- Absence-tolerant capabilities (`ban`, `mute`, `media_restrict`) proceed to the native Telegram call with `allow_absent=True`. `verify_target` still protects creator/admin/bot/self/rights.
- Success is never trusted by itself. The executor (`execute_capability(confirm_applied=...)`) re-reads `getChatMember`; a ban is accepted only for the actual `ChatMemberBanned`/`kicked` state with no finite `until_date`. Unconfirmed/failed calls become durable deferred obligations (or remain active/retrying) instead of `approved=true + failed/cancelled`.
- `services/moderation_deferred` stores the obligation in `action_directives` (`targets.kind=moderation_deferred`) bound to the trusted chat/user/order/vote/grant and reuses `moderation.execute_capability` + `obligation_effects` + `DirectiveRunner`. `targets` carry the original authority binding; the executor refreshes the order version from the authoritative row so a later delivered transition cannot stale the authority.
- Join events: `chat_member`, `chat_join_request` and `new_chat_members` are registered/subscribed and immediately run the existing directive runner. `chat_member`/`my_chat_member` and `chat_join_request` are present in `allowed_updates`.
- Missed join during downtime: `ShopVoteLifecycle.recover_stale` calls `moderation_deferred.reconcile_deferred_obligations`; the existing periodic vote worker recovers it on startup/runtime without a second scheduler.
- Duplicate events and restarts: directive event dedupe, lease/CAS, moderation resource journal and the deterministic idempotency key prevent a second confirmed effect. An applied guard remains active for re-verification on a later join; it is not a kick/unban path.
- Cancel/expiry/unban: active deferred rows are visible through the existing active-service/obligation view, can be stopped through the existing moderation effect seam, expire through the directive expiry boundary, and are cancelled by an authorized reverse action (`unban`/`unmute`/`media_allow`) through `settle_moderation_resource`.
- Restoration: `restore_approved_moderation_order` validates the persisted `approved` decision, frozen target/quote, active grant and order/chat; records the previous vote/order state in audit; reopens the same rows via an explicit audited order recovery transition and vote CAS; never creates a new order/vote/charge/ballot. If `getChatMember` proves the restriction is already applied, it records an applied `obligation_effects` row and finishes the existing order/vote without calling ban again; it also creates/reuses the join guard. Otherwise it invokes the normal moderation executor, which applies or defers. A single truthful clarification is sent through the existing Telegram/ledger seam with a durable marker; a repeated invocation returns `already_restored`.
- Self-close/outcome port: `durable_capture=write_ahead_spool_v1` is written at publication; a legacy/pre-marker self-closed poll without a native snapshot fails as `incomplete_ballots` with no effect and grant revocation/refund-attention; permanent execution failures settle grant/order/public result consistently and edit an already-sent stale pending result in place.

## Invocation

```bash
python scripts/restore_moderation_order.py --order-id <existing_order_id> --dry-run
python scripts/restore_moderation_order.py --order-id <existing_order_id>
```

`--dry-run` performs validation/current-state inspection without mutations. Production identifiers are supplied only here, never stored in code/prompts/migrations.

## Honest gaps

- The actual production ban remains subject to `P0-INCIDENT-BAN-VERIFY-02`: the code treats a verified `ChatMemberBanned` as applied but keeps an active join guard; a later return through join events re-checks and re-applies a true ban if Telegram had only kicked. The final live state after the next return must be confirmed independently.
- Independent Reviewer, deploy and production live acceptance are not part of this Builder evidence.

## Reviewer re-review fixes (2026-12-16)

- The actual `getChatMember` read-back is now a default on the shared `execute_capability` boundary for every native restriction and reverse (`ban`, `mute`, `media_restrict`, `unban`, `unmute`, `media_allow`, `kick`), so present-target, absent-target, finite, indefinite, managed-directive and restoration paths cannot settle `applied` from HTTP 200 alone. Caller-specific confirmation callbacks were removed to keep one authoritative rule.
- A finite restriction is confirmed only when the observed native `until_date` matches the approved/bounded call end; an indefinite ban requires `kicked`/`banned` with no finite `until_date`. An unconfirmed state returns `target_absent_deferred`/`effect_outcome_unknown`, and the lifecycle keeps the active durable obligation/guard instead of an applied claim. The user-facing clarification text distinguishes an absent participant from an unconfirmed Telegram state.
- Media scope confirmation now uses the executor's actual narrowed/restored field set. For `media_allow`, fields that the pre-restriction snapshot already had `False` (an independent administrator restriction) must stay `False`; only the shop's own contribution is expected to become `True`.
- The restoration CLI no longer uses a sentinel bot: `--dry-run` requires the real token and performs a read-only `getChatMember` check, opens the existing schema without DDL/migrations, and returns `dry_run_ready` without sending the clarification or touching vote/order/effect rows. `--dry-run` on an already-restored order also performs no writes.
- Restoration accepts an `active` grant, including the production fact "active grant with usage already consumed". A true `consumed` grant state is rejected before any order/vote mutation (revoked/expired likewise). No new order, vote, charge or ballot is created; a repeated invocation stays `already_restored`.
- `plans/docs/param-registry-round1025.meta.md` is aligned to `2.58.353`. The combined Living Personality candidate still uses `2.58.353`; integration must bump it to `2.58.354` and reissue the registry. The 9 registry failures are pre-existing on base `a061aacd` and are not caused by this hotfix.

## Second re-review fixes (2026-12-16)

- `scripts/restore_moderation_order.py --dry-run` no longer constructs writing stores or uses `initialize_existing`. It opens the main DB with `file:...?mode=ro&immutable=1`, uses `query_only`/read-only stores (`read_only=True` skips `ensure_schema`, WAL PRAGMA and seed/commit), and performs only `getChatMember`/SELECT reads. A CLI-level test snapshots every DB sidecar and asserts byte/mtime equality for both deferred and already-applied dry runs.
- `_state_confirms_reverse(CAP_KICK)` now requires actual absence: not banned, not member and not restricted. A no-op kick that leaves the target a member returns unconfirmed; only a real ban+unban to `left` confirms.
- A true `consumed` grant is rejected in validation before order/vote transitions; the production-shaped active grant with consumed usage remains supported and restoration is idempotent. A negative test proves no `EXECUTING` residue, event, message or effect is written on rejection.
- `moderation_deferred` confirmation context is a `contextvars.ContextVar` set/reset per execution, so concurrent join and recovery tasks cannot read each other's target/term. The pre-check and callback compare the actual bounded `until_date`; a long finite term confirms its first window and schedules the existing renewal instead of re-sending the first window forever.
- Restoration derives the original approved finite end from `effect_until`/baseline/original time and passes it as `until_override`; `_apply_moderation` preserves that end instead of extending it from the restoration moment. Already-applied finite restrictions are reconciled with the same end without a new Telegram call.

## Final re-review fixes (2026-12-16)

- `_mark_vote_deferred_applied` writes at most one `deferred_applied` event per vote; repeated ticks, re-confirmation and renewal no longer duplicate the event.
- `execute_deferred_step` builds the window chain from the original `logical_start` and passes the matching `plan`/`sub_index`. `reconcile_deferred_obligations` checks planned bounded windows, excluding elapsed ones. A long 400-day deferred term confirms the first window, schedules renewal, and the renewal is executed through the existing `DirectiveRunner`/`moderation_renewal` route; exactly one native call per window, no shift/extension.
- Restoration of an already-applied finite term uses the original bounded window and preserves the original `logical_start` in the durable guard. The applied branch now also schedules the renewal chain for remaining sub-intervals; a later join/reconcile sees the still-active original window and makes no new native call.
- Production-shaped failed rows without `effect_until` derive the original start/end from `closes_at`/`created_at` + duration and are covered by a 400-day regression test.
- CLI dry-run, kick absence, true consumed rejection, active-grant-consumed usage and task-local context behavior remain unchanged.

- Deferred/renewal boundary: an active `moderation_renewal` directive owns its sub-window; the join guard returns `renewal_owns_window` without a native call. A renewal whose `sub.end` is already the observed native end completes without a second call. Each applied window has one idempotent `deferred_applied` event keyed by `window:<sub_index>:<until>`; repeated ticks/joins/renewals do not duplicate it.
- Renewal/restoration obligation identity is canonical (`vote:<vote_id>` fallback) for grant/effect/directive so renewal `before_send` can match the applied origin. Restoration checks the `(scheduled, reason)` tuple and returns `renewal_chain_failed` instead of a false success; the applied branch no longer lets `_finish_moderation` schedule a second shifted renewal.
- Moderation join router is registered before presence/greeting routers; it always returns `UNHANDLED`, so presence handlers still run but cannot swallow an immediate moderation trigger.

- At a window boundary the active renewal directive owns the sub-window: the join guard returns `renewal_owns_window` without a call. If the guard already applied that window, the renewal completes idempotently without a second call. Events are keyed by `window:<sub_index>:<until>`: one `deferred_applied` per applied window, no duplicates on repeated tick/join/reconcile.
- Restoration checks `(scheduled, reason)` from `schedule_renewal_directive`; a failed/conflicted chain returns `renewal_chain_failed` rather than success. The applied branch schedules the remaining original plan and suppresses the shifted `_finish_moderation` renewal.
- Canonical obligation identity is `vote:<vote_id>` when the grant has none, so effect, guard and renewal share one origin. `_moderation_authority` and `_vote_authority` now agree.
- Moderation join router is registered before presence/greeting routers, and returns `UNHANDLED` after triggering, so a configured presence user's join still reaches the immediate guard.

- Window-boundary ownership: the guard does not execute a sub-window owned by an active `moderation_renewal` directive, and renewal completes without a native call when the observed state already matches `sub.end`. Events are keyed per applied window by `window:<sub_index>:<until>`; each window emits one event and repeated ticks/joins/reconcile cannot duplicate it.
- Restoration renewal scheduling checks the `(scheduled, reason)` tuple and returns `renewal_chain_failed` rather than ok; the applied branch schedules the original plan once and suppresses the shifted `_finish_moderation` chain. Obligation identity falls back to `vote:<id>` so effect/guard/renewal share one origin.
- Presence router ordering: moderation join router is registered first and returns `UNHANDLED` after triggering, so a configured presence user's join still reaches immediate guard; dispatcher-level test added.

- Renewal authority refreshes `order_version` from the current `shop_orders` row before building `AuthorityContext`, so delivered/executing version increments cannot fence the next sub-window (`effect_authority_order_mismatch`). Restoration schedules the original plan once; repeated guard confirmation preserves an active renewal instead of cancelling/duplicating it.
- Event history is keyed per applied window (`window:<sub_index>:<until>`), so a 400-day term emits one event for the first bounded window and one for the renewal window, with no duplicates across ticks/joins.
