# Simulation acceptance 2.58.387 (2026-12-24)

**Task:** `P0-SIM-ACCEPTANCE-2.58.387-2026-12-24`
**Branch:** `sim/2026-12-24-acceptance-2.58.387`
**Base production:** `9b40e023b656be90a71430a0c03035b498f3eabd` (2.58.387)
**Test/fixture candidate:** `e734f7712dee62a7d73250cc35a21e9033e3189a`
**Scope:** only tests/fixtures and this evidence; no product logic, prompts,
settings or PERMsoc changed. Product-code diff vs base is empty.

## 1. Reproduced simulator failure and fix

On base `9b40e023b`, `tests/test_virtual_telegram_sim_populated.py::
test_populated_chat_parallel_votes_stars_and_viewer` failed
(`assert 'FAIL' == 'PASS'`). The run log showed the real product rejection
`failure_reason=target_identity_changed` for both orders because fixture
`_people()` declared `DEFAULT_TARGET` (5005) with `username=None` while
`moderation_target()` / `_policy()` declared `target_username="u5005"`.
The product correctly refused to execute on changed target identity; the test
fixture was inconsistent. The same fixture mismatch existed in
`tests/test_virtual_telegram_sim_vote.py` (`_people`, `_fixed_people`) and
caused 12 failures there (`target_identity_changed` on default target).

**Fix:** `DEFAULT_TARGET` fixture participant now has `username="u5005"`
matching the moderation target. Username-less participant coverage remains on
`SECOND_BUYER` (7002, `username=None`) in the populated scenario. The product
identity-change check was not weakened or changed.

Targeted identity-change tests remain green:
`test_typed_username_status_is_reported_without_reasking`,
`test_exact_username_and_same_id_conflict_rules`,
`test_confirm_revalidates_changed_username_binding` — 3 passed.

## 2. Verification run

Exact command and result: `pytest-final.txt`.

```
261 passed, 1 skipped, 2 warnings in 63.24s
```

Skipped: `tests/test_virtual_sim_viewer.py::
test_real_semantic_log_renders_ingress_and_title` (requires existing local
semantic run log; not a failure).

Environment note: cached Playwright browsers are revisions 1248/1259 while the
installed package expects 1260. Ran with `PLAYWRIGHT_BROWSERS_PATH` pointing to
a temporary symlink mapping 1260 -> existing 1259 under `/tmp/opencode`;
repository and product were untouched. Without that env the two live-DOM
viewer tests fail to launch Chromium for the environment reason only.

## 3. Acceptance-point coverage

| Acceptance point | Test evidence |
|---|---|
| Group/topic reply and personal menu in source chat/topic | `test_p0_group_delivery_2026_12_24.py` (17 cases, incl. real Dispatcher `test_real_dispatcher_update_group_topic_with_old_private_window`); `test_p0_hotfix_integration_2026_12_24.py::test_integration_group_free_kick_full_journey` |
| No automatic DM; DM only on technical impossibility; neutral safe fallback; no personal leak | `test_p0_group_delivery_2026_12_24.py`: `test_group_topic_menu_is_ephemeral_and_does_not_edit_old_private_window`, `test_ephemeral_edit_failure_replaces_in_group_without_dm`, `test_non_admin_group_menu_falls_back_to_dm_per_amendment`, `test_transport_unsupported_uses_dm_or_url_neutral_without_personal_leak`, `test_unexpected_public_ephemeral_is_cleaned_and_no_dm_is_sent`, `test_wrong_receiver_ephemeral_is_cleaned_and_no_dm_is_sent`, `test_wrong_topic_ephemeral_is_cleaned_and_no_dm_is_sent`; integration `test_integration_fallback_only_on_technical_impossibility` |
| Free kick = 0 Stars, no invoice/payment/ledger, free keeps rights/target/vote checks, corrupt/missing not free | `test_p0_free_pricing_2026_12_24.py` (19 cases, incl. `test_owner_price_matrix_through_real_catalog`, `test_matrix_through_production_resolver_and_settings_loader`, `test_corrupt_and_unreadable_config_are_not_free`, `test_incomplete_migration_never_authorizes_free`, `test_free_keeps_rights_member_target_and_vote_checks`, `test_free_kick_intake_confirm_no_invoice`, `test_panel_save_free_reopen_restart_and_restore_paid`); integration full journey asserts `ZERO_PRICE`, no invoices, balance 0 |
| Paid neighboring chat preserved | `test_p0_free_pricing_2026_12_24.py::test_paid_neighboring_chat_is_preserved`; matrix/form save-restart cases |
| Kick leaves absence without lingering ban, rejoin possible | `test_virtual_telegram_sim_vote.py::test_kick_product_effect_is_absence_and_allows_rejoin`; `test_virtual_telegram_sim_state.py::test_membership_semantics_ban_kick_unban_leave_rejoin_and_roles`; integration full journey (added rejoin assertion after kick) |
| Negative vote / outcome not applied | `test_p0_hotfix_integration_2026_12_24.py::test_integration_group_free_kick_full_journey` (2 za / 1 protiv, approved with single-decision rule, public tally); `test_virtual_telegram_sim_vote.py::test_single_decision_rule_is_chat_size_independent`; `test_vote_simulation_acceptance.py` tie/rejection/self-close cases |
| Idempotent repeat: repeated callback/update/worker does not create second order, vote, sanction or duplicate terminal card | Integration full journey now replays same `shopmod:ok` callback, re-runs vote worker after execution and asserts one order/poll, single ban+unban pair, one terminal public result; `test_audit_385_continuations_2026_12_23.py` duplicate confirmation/idempotency cases; `test_virtual_telegram_sim_vote.py::test_restart_preserves_virtual_state_without_duplicate_effect` |
| P0 attribution / continuations / deletion / M3 / C1-C2 deterministic | `test_audit_385_p0_attribution_2026_12_23.py` (11), `test_audit_385_continuations_2026_12_23.py` (23), `test_audit_385_deletion_p0_2026_12_23.py` (7), `test_audit_385_m3_c1c2_2026_12_23.py` (12), `test_audit_combined_round1_fixes_2026_12_23.py` (15), `test_audit_directives_addendum_2026_12_23.py` (19), `test_audit_addressee_unmute_shop_2026_12_23.py` (28) — all passed |
| Virtual simulator state/votes/restart and viewer | `test_virtual_telegram_sim_state.py`, `test_virtual_telegram_sim_populated.py` (parallel votes + Stars ledger + viewer render), `test_virtual_telegram_sim_vote.py`, `test_vote_simulation_acceptance.py` (25), `test_virtual_sim_viewer.py` (38 passed + 1 skip), `test_virtual_sim_viewer_real_run.py` |
| Visual/rendered cards | Existing visual review evidence in `evidence/audit-2.58.385-corrective/*/README.md` and release evidence `evidence/release-2.58.387-audit/README.md`; rendered card text/buttons/poll/public result and viewer render covered by integration/populated/viewer tests above. No new UI change in this task. |

## 4. Residual / not claimed

- This evidence is isolated deterministic simulation on the real product stack
  with virtual Telegram/Stars transport and frozen semantic payloads; no live
  Telegram session or natural-LLM chart run was claimed.
- `test_real_semantic_log_renders_ingress_and_title` remains skipped due to
  absent local semantic run artifact, not a code failure.
- No product defect was found beyond the fixture identity mismatch; the
  product's `target_identity_changed` rejection behaved correctly.
