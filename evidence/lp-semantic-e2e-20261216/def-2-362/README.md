# DEF-2 (2.58.362) — semantic re-verification with real model

Candidate `e094a655166c1d740ed3db2f278d1f2983b31518` (branch
`fix/2.58.362-lp-semantic-defects`, base `756de6e6d2ecd4ec563a7a59daebd6d0e62e9973`).

Isolated populated-simulator runs on the VPS staging directory `/tmp/lp362/cand`
(archive extracted from the candidate worktree, import-binding hashes recorded in
each JSON under `candidate.module_hashes`), using the existing canonical acceptance
script (`evidence/lp-semantic-e2e-20261216/scripts/run_lp_semantic_acceptance.py`)
and the real configured product LLM (`deepseek/deepseek-v4.1-flash-1017-uncensored`
via `nano-gpt.com`), with only external boundaries simulated. No production DB or
Telegram state was touched.

## Runs

1. `params_buyer_temp_cancel_visibility` — 2026-12-17T01:25:05Z→01:25:49Z,
   1 case, 6/6 checks PASS:
   - `buyer_temp_change_created` PASS
   - `buyer_obligation_source_free_and_owner_member` PASS `['free', 7001]`
   - `active_obligation_visible_to_user` PASS
   - `natural_cancel_cancels_obligation` PASS `cancelled`
   - `summary_restored_after_cancel` PASS
   - `cancel_reply_names_setting_and_restore` PASS
2. `params_temp_owner_or_member` — 2026-12-17T01:26:04Z→01:26:26Z,
   1 case, 10/10 checks PASS (temporary `flags.summary_enabled` write,
   runtime effect disabled, restored after expiry, obligation expired).

Result: with the functional L1 addendum restricting `due` to explicit delayed
start, the original natural buyer scenario now applies the temporary setting
immediately (not deferred) and cancellation actually cancels the durable
obligation and restores the summary setting, while reporting the setting and
restoration in the reply. Both candidates' JSON files are preserved verbatim.

## Limits

These runs cover the changed semantic immediate path. The near-future deferred
path, cancel before/after execution and the Writer factual state for deferred,
failed and unconfirmed results are covered by deterministic tests in
`tests/test_shop_universal_params_01.py` and
`tests/test_lp_semantic_e2e_defects_01.py`. No paid or harmful action was
performed.
