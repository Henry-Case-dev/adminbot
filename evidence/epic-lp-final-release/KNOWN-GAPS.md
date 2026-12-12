# Known gaps — base assembly (not frozen, not accepted)

## Pending approved inputs

- **Owner-free R5** is not in the candidate. R4 `b495ff4f` / code `9e5049123`
  received NEEDS_FIXES (rules material false stale, policy race, legacy edit,
  raw payload) and was deliberately not applied. The final owner-free commit
  is expected in a follow-up message.
- **Final freeze** (2.58.346 `APP_VERSION`, release note, registry pin,
  `evidence/epic-lp-final-release` freeze record) is deferred until owner-free
  R5 is applied and reviewed.
- No deploy, push, master merge, rendered/virtual acceptance, or DONE claim.

## Pre-existing failures (not caused by this assembly)

Reproduced on the input base; logs in `logs/`:

| Test | Reproduced on |
|---|---|
| `test_shop_settlement_fix_2026_12_12.py::test_two_compatible_shared_purchases_both_hold` | B `b4f3396a1` (`logs/preexisting-on-B.txt`) |
| `test_shop_settlement_fix_r2_2026_12_12.py::test_compatible_shared_behavior_overlays_coexist_and_survive_cancel` | B `b4f3396a1` |
| `test_shop_settlement_fix_r4_2026_12_13.py::test_reverse_free_agreement_zero_price_is_not_rejected` | B `b4f3396a1` |
| `test_shop_task_plan_contract_2026_12_12.py::test_opposite_chatwide_task_purchase_is_refused` | B `b4f3396a1`; also documented at agentic base `1fd2908de` in `evidence/shop-task-root-fix-r5/results/preexisting_claims_1fd.txt` |
| `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window` | B `b4f3396a1` and A `cc03a4c77` |
| `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` (`direct.base.synthesizer` has no catalog surface) | production `d9cb8af` (`logs/preexisting-on-d9cb8af.txt`) |

The broad `tests/test_shop_*.py tests/test_moderation_*.py` run is
**2260 passed, 5 failed**, and all 5 failures above are pre-existing. The
focused slice/prompt run is **468 passed, 1 failed** (the pre-existing prompt
surface gap).

## Test-oracle adaptations made during integration (not weakened)

- Personality legacy cancel test now asserts the newer r6 contract (directive
  ACTIVE on refused overlay clear).
- Media action-label assertion follows the merged canonical label.
- Web R5 stale-confirm tests now assert the merged server behavior (current
  preview + new fingerprint, no order/invoice) instead of a bare
  `unavailable`; they still require explicit re-confirmation.
- JS test contexts provide the web R5 methods they call.
- Prompt registry count pin and contract §2 updated for the agentic semantic
  block (122/121/109/43/79).

## Unverified / not produced in this stage

- Rendered desktop/mobile/Mini App visual acceptance and independent
  Browser Use review.
- Virtual-populated-chat semantic acceptance.
- Deployment identity/health (no deploy).
- Final owner-free/text and package identity.
- Visual scope surfaces (admin/shop storefront/checkout/intake/panel) remain
  to be rendered on the frozen candidate.

## Integration notes for the next stage

- The L1 open-checkout summary prefers B's factual summary and suppresses A's
  parallel pending cue to avoid the same section twice; the summary now
  carries the panel's pending purpose and is topic-scoped.
- Web R5 client stale-refresh is retained, but the merged canonical server
  already refreshes on stale confirm; the extra `describe` path remains a
  safe fallback.
- The final release must still bump `APP_VERSION` to 2.58.346, add the release
  note, update the registry pin, and verify schema/rollback facts.
