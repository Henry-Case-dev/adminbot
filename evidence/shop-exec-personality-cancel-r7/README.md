# Admin cancel of a paid temporary personality — evidence (r7)

- Task: `SHOP-EXEC-PERSONALITY-TASK-01`
- Blocking finding: F1 in
  `/workspace/adminbot/evidence/shop-exec-personality-task-review/REVIEW.md`
- Base candidate: `70a34a62db228831c9209329a904a34441e6eb29` / tree
  `48880cc89af303e7b97871d70cf917c112d42e60`
- Fix candidate: the commit containing this file
- Scope: `web/api/shop.py`, `services/shop_personality_effect.py`,
  `tests/test_shop_personality_admin_cancel.py` (new),
  `tests/test_shop_web.py` (stubs for the extra read). No prompt/Writer,
  price/ACL, scheduler, directive-engine, store-schema, `bot.py` wiring,
  deploy, Telegram/Stars or production changes.

## Defect and invariant

**F1 — the admin cancel reported a cancellation while the paid Core stayed live.**
`POST /api/shop/admin/directives/{id}/cancel` called only
`managed_directives.cancel_directive`. For a purchased temporary personality
that transitions the durable row, but the effective Core is the
`shop.personality` overlay applied by `prompt_composer.resolve_core_ref`, which
does not consult directive state. The admin saw
`{"ok": true, "state": "cancelled"}` while every Writer answer kept the
purchased personality until `expires_at`.

Invariant: the endpoint reports success only when the effective Core is
actually restored. A refused overlay write is `409`, an unavailable owning
effect is `503`, an unknown directive is `404` — never a "cancelled" row above
a live paid personality.

The fix does not add a second cancellation implementation: the existing
`PersonalityEffect.cancel` logic became one private primitive
(`_cancel_session`: clear overlay, then transition) used by both
`cancel(order)` (unchanged behaviour) and the new `cancel_directive(id)` that
the web control calls. The primitive refuses an empty selector
(`order_id` and `directive_id` both empty) so a cancel cannot wipe an
unrelated purchase's overlay through the whole-key removal path.

## Changes

1. `services/shop_personality_effect.py`
   - `_cancel_session(*, order_id, chat_id, directive, ...)` — the single
     clear-before-transition primitive; returns `False` when the single-writer
     removal is refused, when the chat_params PG boundary is unavailable, or
     when no selector identifies the session.
   - `cancel(order, ...)` — unchanged public behaviour, now delegating.
   - `cancel_directive(directive_id, ...)` — reads the durable directive and
     cancels through the same primitive; `False` for unknown ids.
2. `web/api/shop.py::shop_admin_cancel_directive`
   - reads the directive first (`404` when absent) to pick the owning effect;
   - `targets.kind == "shop_personality"` goes through
     `shop_personality_effect.default_effect()` (the same seam `bot.py`
     publishes) and `cancel_directive`; `503` when unwired, `409` when the
     overlay could not be removed;
   - success payload reports the durable state actually read back and
     `personality_cleared: true`;
   - generic task directives and the `moderation_admin_restore` grant
     revocation keep their existing paths.
3. `web/api/shop.py::_directive_actions` — the paid product kind
   `shop_personality` now has its own title «Временная личность»; previously
   those rows fell back to «Поручение» (`source_kind == "shop_order"`), so the
   cancel affordance described the wrong action.
4. Tests: new `tests/test_shop_personality_admin_cancel.py`; the existing
   `test_admin_directive_and_vote_cancel_dispatch` stubs gained the
   `get_directive` read (it previously stubbed only `cancel_directive`).

## UI copy scope

Affected visible surface: the shop-admin «активные действия» row title and the
cancel failure notice, both server-provided through this endpoint.

- Copy verdict: **Light**. The row title reuses the product name already
  present for the `personality` kind («Временная личность»), so the two entry
  points name the same thing the same way.
- Failure texts state the fact and the next step, without technical terms,
  em dashes or clause-joining colons:
  - `409`: «Не удалось вернуть обычную личность. Отмена не применена, личность
    продолжает действовать. Повторите попытку.»
  - `503` (unwired): «Не удалось вернуть обычную личность. Смена личности
    сейчас недоступна.»
- The existing success notice in `web/app.js` («Действие отменено.») becomes
  truthful because the overlay is now actually cleared; no markup, layout or
  styling changed, so no new rendered surface was introduced.
- `node tests/js/shop_ui_test.js` (real `web/app.js` methods) passes; no
  rendered screenshots of the admin panel are claimed here (see *Not claimed*).

## Tests

New `tests/test_shop_personality_admin_cancel.py` drives the real FastAPI app
(`create_app` + `httpx.ASGITransport`), the real SQLite control DB, the real
directive engine, the real `PersonalityEffect`/`ChatParamsPersonalityStore`
seam (only the PG pool boundary is a double) and reads the outcome back
through the real `prompt_composer.resolve_core_ref` the Writer uses:

- `test_admin_cancel_restores_base_core_and_is_truthful` — purchase/install a
  temporary personality (Core resolves `source="temporary"`), admin cancel,
  then assert base Core, `CANCELLED` row, overlay gone and a truthful body.
- `test_admin_action_row_names_the_paid_personality` — the admin row the
  operator actually clicks is titled «Временная личность».
- `test_cancel_clears_only_the_directive_chat` — a second chat's paid
  personality stays live (the route cancels the directive's own chat only).
- `test_task_directive_cancel_leaves_personality_overlay_live` — negative
  control: a generic task cancel never touches the paid Core.
- `test_cancel_that_cannot_clear_overlay_reports_no_success` — negative
  control: with the single writer down the call is `409`, the row stays
  `ACTIVE`, the paid Core still resolves; after the writer recovers the same
  cancel converges to `200` and base Core.
- `test_unwired_effect_does_not_report_cancelled` — negative control: without
  the owning effect the route refuses (`503`) instead of cancelling only the
  row.
- `test_unknown_directive_cancel_is_404` — honest not-found mapping.
- `test_admin_only` — a normal participant gets `403` and the paid Core stays.

### Base control (`70a34a62`)

Product files temporarily restored to base, new tests present
(`BASE-70a34a62-RED.txt`): **5 failed, 3 passed**. The failures are exactly
the defect and the copy: paid Core still live after `200`
(`test_admin_cancel_restores_base_core_and_is_truthful`,
`test_cancel_clears_only_the_directive_chat`), success over a refused/absent
overlay (`test_cancel_that_cannot_clear_overlay_reports_no_success`,
`test_unwired_effect_does_not_report_cancelled`), and the «Поручение» row
title (`test_admin_action_row_names_the_paid_personality`). The three passing
tests are the negative controls that must hold on both revisions (task-cancel
isolation, unknown `404`, admin-only `403`).

### Candidate

```text
tests/test_shop_personality_admin_cancel.py                      8 passed
affected suites (web/admin/cancel/panel/personality/task/
  managed/durable/ui)                                          441 passed
node tests/js/shop_ui_test.js                               SHOP-UI-OK
broad tests/test_shop_*.py                       1904 passed, 4 failed
py_compile (changed modules)                                     OK
git diff --check                                               clean
```

The 4 broad failures are pre-existing on the base commit and unrelated to the
admin cancel route; `BASE-70a34a62-preexisting-failures.txt` reproduces the
same 4 names with the product files restored to `70a34a62`:

```text
test_shop_settlement_fix_2026_12_12.py::test_two_compatible_shared_purchases_both_hold
test_shop_settlement_fix_r2_2026_12_12.py::test_compatible_shared_behavior_overlays_coexist_and_survive_cancel
test_shop_settlement_fix_r4_2026_12_13.py::test_reverse_free_agreement_zero_price_is_not_rejected
test_shop_task_plan_contract_2026_12_12.py::test_opposite_chatwide_task_purchase_is_refused
```

They belong to the claims/shared-overlay area, not to this change; the
personality cancel/clear invariants they touch are covered here by the new
tests instead.

Logs: `CANDIDATE-affected-suites.txt`, `BROAD-shop-all-candidate.txt`,
`BASE-70a34a62-RED.txt`, `BASE-70a34a62-preexisting-failures.txt`.

## Not claimed

- F2 from the review (rendered/real-Writer evidence that a purchased
  personality is used and restored in an actual conversation) is **not**
  addressed; no visual or conversational approval is claimed here.
- No live Telegram/Stars/LLM/deploy/production action and no concurrency
  simulation beyond the deterministic order assumed by the writer/CAS tests.
