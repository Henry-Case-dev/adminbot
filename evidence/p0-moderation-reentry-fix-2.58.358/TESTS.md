# TESTS / EVIDENCE — 2.58.358

## Candidate
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-MODERATION-REENTRY-FIX-358`
- Branch: `fix/2.58.358-p0-moderation-reentry`
- Base: `864e7a2bda60e493f7b03e5531f6545375727e6b` (2.58.356)
- Version: `2.58.358`; schema unchanged (65/56/55), factory prompt unchanged.

## Focused tests
- `tests/test_p0_moderation_reentry_join_01.py`: real Dispatcher/middleware/join-router join event; membership overwrite `member` + reconcile; delayed `new_chat_members` after confirmed `kicked`.
- `tests/test_systemic_moderation_membership_01.py`: updated external-lift contract; legitimate cancellation/expiry/restart/return checks.
- `tests/test_p0_moderation_durable_hotfix_01.py`
- `tests/test_moderation_production_fix.py`
- `tests/test_evol018_prompt_audit.py`
- `tests/test_shop_vote_identity_integration.py`
- Commands/results: `logs/green-focused.txt` = 118 passed, 0 failed; `logs/red-base-focused.txt` = 2 failed (new regression cases), 1 passed on exact base archive; `logs/version-contract.txt` = VERSION_CONTRACT_OK, APP_VERSION 2.58.358, shop schema 56, votes 55; `compileall`, `node --check web/app.js`, `git diff --check` = OK.

## Live test-chat acceptance
Required by owner: real test chat experiment (ban, rejoin attempt, unban, leave, return, restore active restriction, restart behavior) is still pending before production delivery; no product deploy occurred in this worktree.
