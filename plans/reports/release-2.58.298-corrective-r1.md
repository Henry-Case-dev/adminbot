# Release 2.58.298 — corrective r1 (BLK-01, BLK-02, NB-01)

Response to `plans/reports/release-2.58.298-review.md` (verdict NEEDS_FIXES).
Narrow corrective only: the two blocking findings plus one contained non-blocking
item. No new features, no migration, no settings/prompt/media/key change, no
push, no deploy, no production/SSH, no real Stars.

## Candidate

| Item | Value |
|---|---|
| New candidate commit | `a4a4c8fa5` |
| Candidate tree | `e0f73bf85e8bcff4d09f5a6f876841bde51ab508` |
| Parent | `e0f73bf85` (amended review docs on `c10844c41`) |
| Previous product candidate | `5c3322a13` (tree `ed828beb`) |
| Changed by this corrective | 5 files: `handlers/shop_panel.py`, `services/managed_directives.py`, `services/shop_execution.py`, `tests/test_shop_release_258298.py`, `tests/test_shop_task_delivery_state.py` (+301 / −10) |
| Migrations | none added; v58 remains the only new migration (unchanged) |

## BLK-01 — resume/reopen of `awaiting_duration` (SHOP-INTERFACE-LIFECYCLE-01 × SHOP-NATURAL-PURCHASE-01)

`handlers/shop_panel.py`:

- `_handle_recover` now handles `awaiting_duration` explicitly: after
  `activate()`, a superseded **or** expired draft that still lacks its term is
  sent back through the real catalog `duration_choice_view` (`sp:nd:<token>:<s>`),
  never through `preview_for_session` (which could pick the catalog default).
- On expiry, `_duration_choice_needed()` distinguishes a draft that never
  committed a term (`duration_seconds is None` and the product has real catalog
  tiers) from a normal expired preview: the former goes to
  `awaiting_duration` + chooser, the latter keeps the existing
  preview/description/image recovery.
- Durable CAS/claim/token ownership (`claim_confirm`, `activate`, ownership by
  `(chat_id, user_id)` + token) is unchanged.
- Confirm only invoices a term the buyer actually selected; confirm before a
  term answers «Сначала выберите срок.» and creates no order/invoice.

Regression tests (`tests/test_shop_release_258298.py`, real handler + real
SQLite draft store):

- `test_superseded_awaiting_duration_resume_reoffers_terms_then_confirms` —
  natural request → `awaiting_duration`; another product supersedes it;
  `sp:r:<token>` renders the catalog term chooser (stage stays
  `awaiting_duration`, no invoice); confirm before the term creates nothing;
  `sp:nd:<token>:3600` → preview «Срок: 1 час» → confirm creates exactly one
  order with `duration_seconds == 3600`.
- `test_expired_awaiting_duration_refresh_asks_terms_not_silent_default` —
  same draft aged past `PANEL_SESSION_TTL` (stage `expired`,
  `duration_seconds is None`); `sp:rf:<token>` re-offers the chooser, confirm
  without a term creates nothing, `sp:nd:<token>:21600` → preview
  «Срок: 6 часов» → one invoice/order with `duration_seconds == 21600`
  (no silent default).

## BLK-02 — unknown step must be attention, not auto-refund (TASK-ORDER-DELIVERY-01)

- `services/managed_directives.py`: `complete_step` now persists a durable
  internal marker `_outcome_unknown` in the existing `limits_json` blob for any
  `STEP_UNKNOWN` outcome (same pattern as `_delivery_confirmed`); it never
  leaks into public `directive.limits` (excluded in `_public_limits`).
  `delivery_confirmed()` semantics are untouched: delivered still requires
  every step of the occurrence to be `done`.
- `services/shop_execution.py`: `settle_directive` maps
  `outcome_unknown(directive)` to `refund_attention=True` regardless of
  `stop_on_failure`; the existing `last_error` path is preserved for the
  default `stop_on_failure=true` flow.

Regression test (`tests/test_shop_task_delivery_state.py`):

- `test_unknown_step_without_stop_on_failure_is_attention_not_refund` — exact
  plan shape: two steps, `limits={"max_runs":1,"stop_on_failure":false}`;
  step 0 completes `STEP_UNKNOWN/REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN`, step 1
  `STEP_DONE`; the directive is terminal with `last_error == ""`;
  `settle_task_orders()` yields `FAILED` + `REFUND_ATTENTION` /
  `refund.status == "attention"` (never `REFUND_PENDING`).
- Independent RED/GREEN: with the source fix stashed, the same test fails with
  `FinancialState.REFUND_PENDING` (automatic full refund) — the exact BLK-02
  defect; after the fix it passes with `REFUND_ATTENTION`.

## NB-01 — intake confirm stale claim (contained)

`_handle_intake_confirm` now calls `release_stale_claim(token, seconds=120)`
on a `submitting` draft, mirroring `_handle_confirm`; a crash between
`claim_confirm` and `mark_done` no longer leaves «Уже оформляю заказ» forever.
Covered by `test_intake_submitting_draft_releases_its_stale_claim` (fresh claim
still busy; after 121 s the claim is released and the missing intake lane is
reported honestly, not as a permanent busy state).

## NB-02 — intentionally left

An admin refund of an executing task still does not revoke the directive; the
admin can cancel it separately via «Активные действия». Making refund imply
cancel/revert needs an explicit product decision (refund-vs-revoke semantics,
order/financial state of a delivered-after-refund task) and is outside this
narrow corrective; it is not implemented and no behaviour was changed.

## Verification (this environment, Python 3.12, Node 24)

| Run | Result |
|---|---|
| Targeted five suites: `test_shop_panel_lifecycle_58`, `test_shop_natural_purchase`, `test_shop_release_258298`, `test_shop_task_delivery_state`, `test_shop_personality_task_effects` | **89 passed** |
| New BLK-01/BLK-02 regressions before the source fix (source files stashed) | **3 failed** (RED — superseded resume, expired refresh, unknown → refund_pending) |
| Same regressions after the fix | **passed** (GREEN) |
| Broad set as in the review (`tests/test_shop_*.py` + `test_shop_web`, `test_action_grants`, `test_managed_directives`, `test_prompt_field_audit`, `test_evol018_prompt_audit`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_direct_chat`, `test_direct_chat_handlers`) | **883 passed, 5 failed** |
| Same 5 broad failures | base-identical, unchanged from the review: 4 × union/grant environment (`test_shop_durable`, `test_shop_union_grants`) + `test_prompt_field_audit` (`direct.base.synthesizer` surface). No NEW failure. |
| Migration v58: `test_schema_v58_applies_and_drafts_table_exists` (fresh, schema, second `initialize()` no-op) + `test_v57_copy_upgrades_to_v58_without_touching_orders` | **2 passed**; v58 code unchanged |
| `py -3 -m compileall -q bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `py -3 -m tests.routes_contract --check` | `CHECK OK` for both fixtures |
| `git diff --check` | exit 0 |

## Notes

- No migration added; v58 (`shop_panel_drafts_v58`) is still the only new
  migration and its DDL/migration code is untouched.
- No new limits/quotas/truncation, no settings/prompt/media/key changes, no
  behaviour change for products outside the two contracts above.
- Existing release tests and semantics are preserved (only additive tests).
- **No push. No deploy.** Nothing was sent to production/SSH or Telegram, and
  no Stars were spent. This corrective stops for independent re-review.
