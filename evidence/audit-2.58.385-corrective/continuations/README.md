# P0 corrective 2.58.385 — continuations bound to one checkout/order (C4, E5)

Base: production 2.58.385 `4ca7ea6f07f97ca1148653d16625b1392bcc2627`
Branch: `feature/audit-385-p0-continuations`
Scope: `services/action_continuations.py`, `services/universal_capabilities.py`, `services/shop_vote_lifecycle.py` (`_resume_goal_continuations` only), regression tests, this record. No deploy/version change.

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

## Tests run (Python 3.12, `/scratch/r05-venv312`)

- `python -m pytest -q tests/test_audit_385_continuations_2026_12_23.py` — **9 passed**
  - two orders same buyer never mix; orphan never adopted; duplicate confirmation idempotent; order B gets its own text
  - JSON error, `ОШИБКА` string, unconfirmed delivery, confirmed delivery
  - concurrent claim / single dispatch; restart after first external action keeps first executed once and fails closed on interrupted non-idempotent second step
  - action failure blocks dependent step and executes independent free step; final state failed
  - dependent publication waits for missing action fact then runs after fact arrives
  - cross-chat resume isolation/source-chat execution; checkout cancellation; action cancelled/refused no dispatch
  - real user path A: `ToolRouter.dispatch("shop_service_request")` → real panel/intake checkout → continuation has checkout id/order intent/checkout chat → unrelated order does not match → concrete order resumes and binds actual order id
  - real user path B: real `ShopVoteLifecycle._apply_moderation` completes a real order/vote and dispatches the bound continuation once, binding the actual order id via `proposal_ref`
- `python -m pytest -q tests/test_audit_combined_round1_fixes_2026_12_23.py tests/test_audit_directives_addendum_2026_12_23.py tests/test_audit_385_continuations_2026_12_23.py` — **43 passed**
- `python -m pytest -q tests/test_shop_universal_agency_01_followup.py -k "shop_service or b4_personality_vote or b4_avatar or b4_policy"` — **5 passed**
- Combined final focused selection (`... -k "continuation or link_revocation or goal_continuation or b4_personality_vote or shop_service or b4_policy"` over the three audit files + followup) — **14 passed**
- `python -m py_compile services/action_continuations.py services/universal_capabilities.py services/shop_vote_lifecycle.py tests/test_audit_385_continuations_2026_12_23.py` — OK

Two prior acceptance tests were updated for the tightened contract (not relaxed): they now supply a concrete continuation/order target and a real `message_id` in the mocked `send_message` result; link-revocation cancellation behavior is preserved.

## Why prior acceptance (2.58.383 round 1–4) missed it

- Round 1 `combined/round1/REVIEW.md` explicitly describes the continuation coverage as a “continuation unit”; the only continuation test was a single happy-path row with a fake `Router` returning success text and `resume_for_target` without any order/checkout target. With one row, chat+buyer matching looked correct.
- Round 2 added `action_continuations.resume_for_target` link recheck/revocation tests, but again created rows directly in the store with a fake router and checked only cancellation/one success. No test created two continuations for one buyer, no test exercised the real `shop_service_request` registration (where `order_id` was omitted), and no test used the real moderation completion call site to pass an order id/checkout provenance.
- `tests/test_audit_directives_addendum_2026_12_23.py::test_goal_continuation_resumes_remaining_steps_after_confirmed_action` used a mocked dispatcher and a bare `action_result={"ref":"action:done"}`; it never checked order binding, result JSON errors, delivery confirmation, duplicate confirmation, restart, cross-chat, or real object stores. Missing checkout binding was therefore invisible; round 1–4 checked helper behavior, not the claimed user path from checkout through order completion.

## Adjacent paths inspected

- `services/chat_links.py` revocation/status: still updates/cancels `action_goal_continuations` by `link_id`; new columns do not affect `list_link_dependents`; resume treats a cancelled row as terminal duplicate and never dispatches. Existing link tests pass.
- `services/universal_capabilities.py` cancellation path: before cancelling the canonical checkout it captures the durable binding and calls `cancel_for_checkout`; start path no longer creates unbound rows.
- `services/shop_panel_store.py` / `services/shop_moderation_intake.py`: used existing panel session `token/intake_session_id/revision` and `shop_checkout_claim` stable order ids plus order quote `proposal_ref`; no duplicate order router/catalog/payment and no edits there.
- `services/tool_loop.py` / `services/direct_execution.py`: `goal_continuation_pending` still stops the original plan after checkout; continuation registration only occurs when the durable checkout binding exists, so a refused/no-checkout turn does not leave an unbound continuation.
- `services/shop_vote_lifecycle.py`: edit is limited to `_resume_goal_continuations`; no deletion/event-ingress changes.

## Residual / deliberately not done

- Existing legacy rows with empty `order_id`/`checkout_id`/`order_intent_id` are intentionally never auto-assigned to any order; they remain waiting for explicit administrative/legacy handling rather than guessing the nearest order.
- Only the moderation completion call site calls `resume_for_target`; continuations registered for other services (tasks/personality/avatar or other vote products) have a durable binding but no completion call site yet. This is an adjacent wiring gap outside the moderated P0; it cannot cross-dispatch between orders.
- Panel UI cancel callback does not cancel the continuation row (tool cancel, link revoke, action refusal/cancellation and explicit `cancel_for_checkout` do). A cancelled draft's row remains bound to its own checkout/order identity and cannot be picked by another order; lifecycle cleanup can be added later.
- No live Telegram/model/Stars acceptance or deployment in this container; proof is real stores/services/ToolRouter plus controlled router/transport outputs.
