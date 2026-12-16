# TESTS — LP-COMBINED-354-M01-FIX-01 (product 39b94cda0)

Python 3.12.16: `/scratch/oc-abvenv312/bin/python`, pytest 9.2.0; Node 22.24.
All runs on clean product candidate `39b94cda02825c3648b6e909a3858ddb9750bbde`.

| Срез | Команда/объём | Результат | Лог |
|---|---|---|---|
| focused hotfix (incl. M-01 regressions) | `pytest -q tests/test_p0_moderation_durable_hotfix_01.py` | **34 passed** | `checks/focused-hotfix-34.txt` |
| M-01 regressions only | `test_restored_deferred_edits_stale_pending_result_then_join_applied_once`, `test_reconcile_applied_deferred_edits_public_result_once` | **2 passed** | `checks/m01-regression-2.txt` |
| affected vote/lifecycle/restoration/directives | adaptive lifecycle, selfclose/outcome, result delivery, vote integrity, lifecycle, effects, write contention, store, P0AB recovery, moderation production fix, durable slice corrective, unban, managed directives | **296 passed** | `checks/affected-296.txt` |
| version/schema/factory/prompt/compile/diff | version contract, import smoke, prompt audit, compileall, node, diff | **2.58.354 / v65 / shop56 / factory 1ade908a92cc / seal {} / VERSION_CONTRACT_OK / IMPORT_OK; prompt 12 passed; COMPILE_EXIT:0; NODE_CHECK_OK; DIFF_CHECK_EXIT:0** | `checks/version-prompt-compile-diff.txt` |

M-01 regression coverage:
1. Seed legacy failed/cancelled approved moderation order with a real sent
   stale message `Голосование прошло. Действие ожидает применения.` and
   marker `state=sent`.
2. `restore_approved_moderation_order` → `restored_deferred`; old message id
   edited once in place to truthful absent-target pending-return text (no
   `ожидает применения`), exactly one clarification, marker
   `presented_effect_state=deferred`.
3. Repeat restore → `already_restored`; no extra edit/message/clarification.
4. Return join applies ban once → same message id edited once to
   `Действие выполнено` (no waiting/absent), marker `applied`; duplicate join
   and `recover_stale` add no edits/messages/events (`public_result_edited=2`,
   `deferred_applied=1`, one clarification).
5. Separate test: periodic `reconcile_deferred_obligations` applies deferred
   effect and edits same message once; repeated reconcile/recovery no-ops.

Existing `restored_applied`, result delivery, selfclose/failure correction,
periodic result-edit and resume tests are in the 296 affected pass set; no
existing test weakened.
