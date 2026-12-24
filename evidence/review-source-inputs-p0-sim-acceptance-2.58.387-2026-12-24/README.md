# P0 SIM ACCEPTANCE 2.58.387 — independent review and integration record

- Task: `P0-SIM-ACCEPTANCE-2.58.387-2026-12-24`
- Owner directive 2026-12-24: simulation with real app code is primary functional acceptance.
- Base: `9b40e023b656be90a71430a0c03035b498f3eabd` (production 2.58.387)
- Candidate branch tip: `49a17787f6f429e5b96e5089607afd4c073ddb81`
- Test/fixture candidate: `e734f7712dee62a7d73250cc35a21e9033e3189a`
- Branch: `sim/2026-12-24-acceptance-2.58.387`
- Independent Reviewer: **PASS**, no blocking findings.
- Merged into `release/2.58.387-final` and pushed; merge commit `26610b8e5`.

## Scope (tests/evidence only)
- `tests/test_virtual_telegram_sim_populated.py`, `tests/test_virtual_telegram_sim_vote.py`: fixture `DEFAULT_TARGET` (5005) username aligned to `u5005` to match moderation target; product `target_identity_changed` check untouched; username-less participant coverage preserved (`SECOND_BUYER` 7002).
- `tests/test_p0_hotfix_integration_2026_12_24.py`: additive replay checks for repeated confirm callback and vote worker (one order/poll, one ban/unban, one public tally) and rejoin after kick.
- `evidence/simulation-acceptance-2.58.387-2026-12-24/`: README, results.json, pytest-final.txt.
- No product logic, prompts, owner settings or PERMsoc changed.

## Verification
- 16 focused simulation/acceptance files: `261 passed, 1 skipped` (skip due to absent local semantic-run artifact for a viewer test, not failure); 3 targeted identity-change regressions passed.
- Reviewer confirmed diff only tests/evidence, clean `git diff --check`, no secrets, honest separation of deterministic simulation vs live Telegram/LLM (live not claimed).
- Existing visual evidence reused for unchanged UI cards; no new UI change.
