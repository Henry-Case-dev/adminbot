# P0 corrective 2.58.385 — continuations bound to one checkout/order (C4, E5)

Base: production 2.58.385 `4ca7ea6f07f97ca1148653d16625b1392bcc2627`
Branch: `feature/audit-385-p0-continuations`
Scope: `services/action_continuations.py`, `services/universal_capabilities.py`, `services/shop_vote_lifecycle.py`, `services/event_ingress.py`, `handlers/moderation_join.py`, `services/obligations_admin.py`, `services/shop_moderation_intent.py`, `web/api/shop.py`, related checkout/panel/catalog/tool-router seams, regression tests, this record. No deploy/version change; `services/moderation_deferred.py` is unchanged from base 2.58.385.

## Root cause

- `universal_capabilities.shop_service_request` registered post-checkout steps without any checkout/session/order-intent identity (`order_id=""`).
- `action_continuations.list_waiting(order_id=A)` matched `order_id='' OR order_id=A` for the same `chat_id+user_id`, so every unrelated draft for that buyer in that chat was dispatched for order A.
- `resume_for_target` accepted chat+buyer as a target, had no atomic claim, did not persist per-step progress, and classified a step result by `not output.startswith("ОШИБКА")`; JSON `{"status":"error","reason":"delivery_failed"}` was `ok=true`, a string error was `ok=false` but the continuation still became `done`.
- `shop_service_request` also registered a continuation even when no durable checkout existed; `_resume_goal_continuations` did not pass the order's checkout provenance (`proposal_ref`), so cross-chat continuations could not be matched by the order chat and unbound rows could not be bound to their real order.

## Before (base probe, real `DatabaseService` + `action_continuations`)

Two unbound continuations for user 7 in chat -1001, texts `A-after`/`B-after`, `resume_for_target(order_id="orderA")`:

```
calls [('A-after', '{"status": "success", "message_id": 5}'),
       ('B-after', '{"status": "success", "message_id": 5}')]
outcomes both state=done
```

JSON error result `{"status":"error","reason":"delivery_failed"}`: `state=done`, step `ok=True`.
String `"ОШИБКА send_message: boom"`: `state=done`, step `ok=False`.

## After (implemented general contract)

- Registration captures the exact durable checkout: panel draft token or intake session id, revision, checkout chat, action, and stable order intent (`shop_checkout_claim.order_id_intake`/`order_id_panel`). If no durable checkout binding exists, no continuation is registered (no orphan).
- Resumption targets only a concrete continuation or concrete order/checkout target. `list_waiting`/`resume_for_target` never select by chat+buyer alone; unbound/old orphan rows are never adopted by the nearest order.
- `shop_vote_lifecycle._resume_goal_continuations` passes the actual completed order id, the order's `proposal_ref` checkout id, and an explicit confirmed `action_result`; the matched continuation is bound to the actual order id.
- Atomic SQL CAS claim (`waiting -> resuming`, claim token); per-step durable progress/executed results; in-flight marker prevents blind repeat of a non-idempotent external action after restart; terminal confirmation is idempotent (`duplicate=True`, no dispatch).
- Standard `tool_result.classify_output` + signal parsing plus delivery confirmation from typed message output / payload `message_id` / delivery receipt for declared delivery tools. `delivery_unknown`/unconfirmed delivery is not success.
- Dependency-aware execution: action error blocks dependents but preserves independent free steps; action cancellation/refusal stops dispatch and marks `cancelled`; a dependent publication missing its bound action fact stays `waiting`; a failed/required step never yields `done` (`failed`).
- Cross-chat continuation is matched only by the checkout/order chat, executes remaining steps in its source chat context, and link revocation/denial cancels it; explicit checkout cancellation cancels waiting rows for that checkout.

After probe: only `A-after` dispatched for order A; order B and the orphan stay waiting; duplicate resume dispatches nothing; JSON/string errors are `failed`; unconfirmed `send_message` (`message_id: null`) is `failed` with `delivery_unconfirmed`.

## Integration follow-up (AUDIT-385-INTEGRATE) and deferred M3 continuation

After the first continuation candidate was reviewed and integrated, the
integration review found remaining gaps. They are fixed at the same owning
boundaries, without changing `services/moderation_deferred.py`:

- **Checkout verification before resumption**: `_resume_row` re-reads the
  durable order quote `checkout_confirmation` (`revision` + canonical
  `action`) and rejects a changed/absent confirmation with
  `checkout_unverified` before dispatching; link context (`link_id`,
  `authorized_target_chat_id`, `source_chat_id`, `link_topic_id`,
  `data_class`) is carried through claim/resume and restored into
  `ToolContext`, so a resumed cross-chat step keeps the authorized target
  chat and topic even after restart. Revoked/expired links cancel waiting
  rows without dispatch.
- **Deferred moderation fact → continuation**: a continuation bound to a
  moderation vote whose effect was deferred waits. When the deferred
  directive reaches a terminal state, the continuation resumes once from the
  durable fact:
  - applied (`vote.result.effect_state == "applied"` /
    `deferred_applied_at`) → success action result, bound continuation runs;
  - directive `cancelled` → continuation `cancelled` (`deferred_cancelled`)
    without dispatch;
  - directive `expired`/`completed` without proof of application →
    continuation `failed` (`deferred_expired`): dependent steps are blocked,
    independent free steps are preserved;
  - directive `failed` → continuation `failed` (`deferred_failed`) with the
    same dependency split.
- **Trigger hooks** call the single lifecycle seam
  `resume_deferred_moderation_continuations` (resolving the active lifecycle
  and delegating to `ShopVoteLifecycle.resume_deferred_continuations`) at the
  existing boundaries: `recover_stale` (after deferred reconciliation),
  `stop_standing_rule`, event ingress presence/admin-change, moderation join
  handler, `settle_moderation_resource`, `obligations_admin.cancel_obligation`
  and the shop web moderation-priority reconcile. Every hook is fail-safe:
  the caller's primary event/journal outcome is never broken.
- **Read-only recovery scan**: `action_continuations.list_pending_rows`
  performs a read-only scan without schema DDL, so a join event under an
  external SQLite write lock still spools and returns within its contract
  (`test_join_evidence_spools_under_db_lock_and_excludes_return` passes).
- `deferred_after_mute` path is exercised through the existing real
  `_finish_moderation_deferred(..., reason="deferred_after_mute")` on a real
  moderation vote/order (media restriction deferred behind an active mute),
  then a process restart and recovery apply the media restriction and resume
  the bound continuation once.

## Tests run (Python 3.12, `/home/node/.venvs/adminbot/bin/python`)

- Focused four-file selection:
  `pytest -q tests/test_audit_385_continuations_2026_12_23.py tests/test_audit_combined_round1_fixes_2026_12_23.py tests/test_audit_directives_addendum_2026_12_23.py tests/test_moderation_production_fix.py`
  — **96 passed**
- Deferred continuation subset in `tests/test_audit_385_continuations_2026_12_23.py -k deferred`
  — **5 passed** (applied+restart, cancellation, expiry, failure, `deferred_after_mute`+restart)
- Continuation file now covers: two orders same buyer never mix / orphan
  never adopted; duplicate confirmation idempotent; JSON/string error and
  delivery confirmation; atomic claim, concurrent claim and restart after
  first external action; dependency split; dependent waits for action fact;
  cross-chat isolation and checkout cancellation; action cancellation/refusal
  no dispatch; changed checkout action/term rejected; saved link target/topic
  restored; revoked/expired link cancellation; step idempotency fail-closed
  in a fresh process; deferred applied/cancelled/expired/failed and
  `deferred_after_mute` with restart and one-time dispatch.
- Adjacent regression runs:
  - `tests/test_systemic_moderation_membership_01.py` — **all passed** (including DB-lock spool test)
  - `tests/test_p0_moderation_reentry_join_01.py` — **passed**
  - `tests/test_p0_moderation_durable_hotfix_01.py`, `tests/test_shop_vote_periodic_obligation.py`, `tests/test_moderation_durable_slice_corrective.py`, `tests/test_shop_universal_params_01.py` — passed together with priority tests (123 passed, 1 baseline failure)
- `python -m py_compile services/shop_vote_lifecycle.py services/action_continuations.py services/event_ingress.py handlers/moderation_join.py services/obligations_admin.py services/shop_moderation_intent.py web/api/shop.py tests/test_audit_385_continuations_2026_12_23.py` — OK
- `git diff --check` — clean

Baseline failures confirmed at branch HEAD without these changes:
`tests/test_moderation_authority_priority_01.py::test_default_on_restores_ban_after_external_admin_unban`,
`tests/test_shop_live_corrective_01.py::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`,
`tests/test_moderation_media_scope_01.py::test_panel_generic_media_preview_stays_whole_media`.
None are introduced by this change.

Two prior acceptance tests were updated for the tightened contract (not relaxed): they now supply a concrete continuation/order target, checkout confirmation in the order quote, and a real `message_id` in the mocked `send_message` result; link-revocation cancellation behavior is preserved.

## Why prior acceptance (2.58.383 round 1–4) missed it

- Round 1 `combined/round1/REVIEW.md` explicitly describes the continuation coverage as a “continuation unit”; the only continuation test was a single happy-path row with a fake `Router` returning success text and `resume_for_target` without any order/checkout target. With one row, chat+buyer matching looked correct.
- Round 2 added `action_continuations.resume_for_target` link recheck/revocation tests, but again created rows directly in the store with a fake router and checked only cancellation/one success. No test created two continuations for one buyer, no test exercised the real `shop_service_request` registration (where `order_id` was omitted), and no test used the real moderation completion call site to pass an order id/checkout provenance.
- `tests/test_audit_directives_addendum_2026_12_23.py::test_goal_continuation_resumes_remaining_steps_after_confirmed_action` used a mocked dispatcher and a bare `action_result={"ref":"action:done"}`; it never checked order binding, result JSON errors, delivery confirmation, duplicate confirmation, restart, cross-chat, or real object stores. Missing checkout binding was therefore invisible; round 1–4 checked helper behavior, not the claimed user path from checkout through order completion.

## Adjacent paths inspected

- `services/chat_links.py` revocation/status: still updates/cancels `action_goal_continuations` by `link_id`; new columns do not affect `list_link_dependents`; resume treats a cancelled row as terminal duplicate and never dispatches. Existing link tests pass.
- `services/universal_capabilities.py` cancellation path: before cancelling the canonical checkout it captures the durable binding and calls `cancel_for_checkout`; start path no longer creates unbound rows.
- `services/shop_panel_store.py` / `services/shop_moderation_intake.py`: used existing panel session `token/intake_session_id/revision` and `shop_checkout_claim` stable order ids plus order quote `proposal_ref`; no duplicate order router/catalog/payment and no edits there.
- `services/tool_loop.py` / `services/direct_execution.py`: `goal_continuation_pending` still stops the original plan after checkout; continuation registration only occurs when the durable checkout binding exists, so a refused/no-checkout turn does not leave an unbound continuation.
- `services/shop_vote_lifecycle.py`: `_resume_goal_continuations` passes order checkout identity and explicit action result; `resume_deferred_continuations` resolves terminal deferred facts and hooks are thin call sites at the existing trigger/reconcile/cancel boundaries. `services/moderation_deferred.py` is unchanged; the deferred terminal fact is derived from existing directive state and vote result fields.

## Residual / deliberately not done

- Existing legacy rows with empty `order_id`/`checkout_id`/`order_intent_id` are intentionally never auto-assigned to any order; they remain waiting for explicit administrative/legacy handling rather than guessing the nearest order.
- Only the moderation completion call site calls `resume_for_target`; continuations registered for other services (tasks/personality/avatar or other vote products) have a durable binding but no completion call site yet. This is an adjacent wiring gap outside the moderated P0; it cannot cross-dispatch between orders.
- Panel UI cancel callback does not cancel the continuation row (tool cancel, link revoke, action refusal/cancellation and explicit `cancel_for_checkout` do). A cancelled draft's row remains bound to its own checkout/order identity and cannot be picked by another order; lifecycle cleanup can be added later.
- The full M3 classifier path `deferred_after_mute` (`decision.defer_until` in `lifecycle._apply_moderation`) is not present in base 2.58.385's vote lifecycle; the compatible deferred path is verified through the real `_finish_moderation_deferred(..., reason="deferred_after_mute")` on a real vote/order. Once the M3 classifier branch is integrated, the same terminal-fact seam covers it without another hook.
- No live Telegram/model/Stars acceptance or deployment in this container; proof is real stores/services/ToolRouter plus controlled router/transport outputs.
- Pre-existing baseline failures listed above are untouched; the branch also does not modify `services/moderation_deferred.py` or `services/managed_directives.py`.
