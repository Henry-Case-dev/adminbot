# TESTS — LP-COMBINED-354-SYSTEMIC-MERGE-01 (product c14067c2d)

Python 3.12.16: `/scratch/oc-abvenv312/bin/python`; Node 22.24. Все прогоны
на product candidate `c14067c2da9160f0bd863d94dc60af9224dfd406`; логи —
`checks/`.

| Срез | Команда/объём | Результат | Лог |
|---|---|---|---|
| systemic focused | `tests/test_systemic_moderation_membership_01.py` | **26 passed** | `checks/systemic-focused.txt` |
| systemic focused + hotfix + P0AB | systemic26 + `test_p0_moderation_durable_hotfix_01.py` (34) + `test_p0ab_durable_moderation_recovery.py` | **97 passed** (systemic baseline 94 + combined off-loop 1 + M-01 2) | `checks/focused-with-hotfix.txt` |
| hotfix focused | `tests/test_p0_moderation_durable_hotfix_01.py` | **34 passed** | `checks/hotfix-focused.txt` |
| M-01 regressions | `test_restored_deferred_edits_...` + `test_reconcile_applied_deferred_edits_...` | **2 passed** | `checks/m01-regressions.txt` |
| hotfix affected | adaptive lifecycle, selfclose, result delivery, vote integrity, lifecycle, effects, write contention, store | **160 passed** | `checks/hotfix-affected.txt` |
| vote/selfclose/T01 | `test_p0_vote_integrity_audit_01`, `test_p0_vote_selfclose_outcome_fix_01`, `test_shop_vote_active_deadline_t01_fix_01` | **35 passed** | `checks/vote-selfclose.txt` |
| moderation suite clean | все `test_moderation_*` + p0 hotfix/systemic + intake/intent; 4 known base-identical UI deselected | **741 passed, 4 deselected** | `checks/moderation-suite-clean.txt` |
| moderation suite raw | same без deselection (`live_230` 2 known base-identical failed) | **741 passed, 2 failed, 2 deselected** (failures — известные base-identical из `evidence/lp-combined-integration-01/BASE-FAILURES.md`) | `checks/moderation-suite.txt` |
| vote suite 21 files | integrity/selfclose/single-rule/availability/composition/effects/identity/lifecycle/adaptive/native-notify/periodic/pin/policy/result-delivery/store/timers/write-contention/handlers/virtual-sim/acceptance | **340 passed** | `checks/vote-suite.txt` |
| contracts suite | managed_directives×2, policy_default_deny, interval_term, current_state, prompt_audit, release_manifest | **146 passed** | `checks/contracts-suite.txt` |
| current_state | `tests/test_current_state_awareness_01.py` | **33 passed** | `checks/current-state.txt` |
| handlers | `tests/test_shop_votes_handlers.py` | **9 passed** | `checks/handlers.txt` |
| version/schema/factory/prompt/compile/node/diff | version contract, imports, prompt audit, compileall, node, diff | **2.58.354 / v65 / shop56 / votes55 / factory 1ade908a92cc / seal {} / VERSION_CONTRACT_OK / IMPORT_OK; prompt 12 passed; COMPILE_EXIT:0; NODE_CHECK_OK; DIFF_CHECK_EXIT:0** | `checks/version-prompt-compile-node.txt` |
| known pre-existing UI | `live_01::test_bot_mention_with_reply_target_uses_named_participant`, `live_220::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer` | **2 failed** — воспроизводятся на systemic base `b7af15f4d` | `checks/known-preexisting-ui.txt` |

## Base-identical / известные падения

- `live_01` и `live_220` два теста падают идентично systemic evidence/base
  `b7af15f4d` (см. `evidence/systemic-moderation-membership-20261216/checks/
  pre_existing_live01_base.txt`, `pre_existing_live220_base.txt`).
- `live_230` (`test_param_drift_with_same_panel_falls_to_direct`,
  `test_no_progress_restores_durable_params_for_next_preview`) — известные
  base-identical падения из `evidence/lp-combined-integration-01/BASE-FAILURES.md`.
- Других падений в затронутых/объединённых срезах нет; тесты не ослаблялись.
