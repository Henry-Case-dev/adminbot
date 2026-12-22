# Release 2.58.376 — P0 factcheck mechanism release

**Branch:** `release/2.58.376-p0`
**Owner decision / scope:** `plans/ADMINBOT-P0-FACTCHECK-RELEASE-AND-AGENT-CONTEXT.md`
**Reviewed candidate HEAD:** `ea31c7d453f0fcb15524418794315728327a2c30`
**Reviewed product candidate:** `a0d4a05e1ea052026dc3276ef2e57524bac37070`
**Independent engineering review:** `/workspace/adminbot/evidence/review-source-inputs-adminbot-p0/final-release-review3/validation.md` — **PASS**
**Release metadata commit:** `a07c4c2db` (version `2.58.376`; metadata/docs/version fixtures only)
**Base / production 2.58.375:** product `4e6dc4b044b57688e4c73b7897501679a401f419`; release ref `5d97fe2082bb327985b518dfdc71a491b6fec9f8`
**Date:** 22.12.2026

## Outcome

A person sending a disputed message gets truthful factcheck output from mechanism revised per owner decision §3:

- **§3.1 Source availability:** removed heuristic rejection of non-empty document text (length/word/dot/error-line dictionaries); kept HTTP status, transport, safe-address/rights and format checks; non-empty content reaches semantic assessment with rationale+quote requirements; real HTTP errors never become evidence; empty extraction uses the existing alternative path.
- **§3.2 Single verdict:** one structural per-claim verdict/evidence merge across `factcheck_service`, `temporal_factcheck` and `factcheck_renderer`; no dependency on free-text notes/placeholders, no free-text `basis` override (only structured closed-kind `basis` on claims without external evidence), no renderer re-decision, no raw unverified Writer draft delivery.
- **§3.3 Numeric values/units:** removed shared `0.0001` tolerance; exact comparison in compatible units with sign/metric/period/base checks, percent vs percentage point separation, server recomputation, explicit precision/rounding rule only.
- **§3.4 Any language:** removed alphabet whitelist in service-token cleanup; model owns role; server enforces IDs/coverage/conflicts; pure separators remain formatting; Writer content in any script is preserved.
- **§3.5 Dates and independence:** no mass URL date rewriting; dates come from opened material; source independence uses model-declared origin groups with per-claim accounting, no invented independent-source count.
- **AGENTS.md (§2):** permanent assignment/return/review/handover context rules integrated into existing Law 02, Enforcement and §§1, 5 without a new law, report or queue.

## Release delta and preserved state

- Diff reviewed candidate `ea31c7d45..a07c4c2db` is metadata/docs/version only: `CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` line only), `plans/docs/param-registry-round1025.meta.md`, and version literals in five existing JS/Python test fixtures.
- Product runtime in the release branch is identical to reviewed product candidate `a0d4a05e1` and to reviewed HEAD `ea31c7d45`.
- Production 2.58.375 base (`4e6dc4b04`, release ref `5d97fe208`) is an ancestor of the release commit; reviewed candidate is an ancestor.
- No R05B product/asset changes; `web/` is identical to 2.58.375; no new dependencies, secrets, migrations, tariffs or rights.
- Owner-authored prompts, Personality Core/Style/Expression, settings and Law 14 are unchanged. Technical factcheck service prompt contracts in the reviewed candidate (`SCOPE_ANALYSIS_SYSTEM`, `TEMPORAL_ANALYST_SYSTEM`, `TEMPORAL_VALIDATOR_SYSTEM` and `prompt_registry` labels/seals for `factcheck.subject`, `temporal.analyst`, `temporal.validator`) update the factory set pin from `1ade908a92cc` to `f2fcbcef6056`; `seal_integrity()` is empty (`{}`).
- Schema unchanged: global `user_version 65`, `SHOP_SCHEMA_VERSION 56`, `SHOP_VOTES_SCHEMA_VERSION 55`; no DDL/migration.

## Verification (this release execution)

Raw checks: `checks/release_checks.txt`, `checks/pytest_targeted.txt`, `PROVENANCE.md`.

- Version contract and `param-registry --check`: OK (`APP_VERSION=2.58.376`).
- `compileall -q -f services config handlers web tests`: exit 0.
- JS syntax of changed JS test fixtures: OK; `web/` unchanged vs 2.58.375.
- `git diff --check`: clean.
- Targeted P0/factcheck + all changed test files + release/version/deploy-identity tests: **1484 passed, 11 skipped, 7 pre-existing failures** (6 `tests/test_asap_fc_voice01_verbalizer.py` baseline debt documented in `plans/features/r05-fc-p0/evidence/live-fix/evidence.md`; 1 `test_deploy_identity_d4b::test_missing_root_or_commit_is_honest`, reproduced unchanged on production 2.58.375 HEAD `5d97fe208`).
- Independent review3 evidence: 26/26 probes pass, focused 234 passed/7 skipped, extended 355 passed, prompt pins `f2fcbcef6056`/seal `{}`.

## Deployment / rollback

- Standard §7 deploy on `192.255.209.205:/var/www/admin_bot`, service `admin_bot`: fetch/checkout exact pushed release commit, `tools/release_manifest.py`, one controlled `systemctl restart admin_bot`, preserve `.env`, DB, media, caches and pre-existing untracked runtime files. No Telegram/production chat messages or config changes.
- Rollback target: production 2.58.375 product `4e6dc4b044b57688e4c73b7897501679a401f419` / release ref `5d97fe2082bb327985b518dfdc71a491b6fec9f8`; code-only rollback after writer quiesce, schema unchanged 65/56/55, no DB restore. Earlier rollback: 2.58.374 `96797a6dc46364b21508398b10d932fd54c3ee6c`.
- Final deployment record: `DEPLOY_FINAL.md`.

## Final deployment

Deployed 2026-12-22 05:44:05–22 UTC at exact pushed release commit `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e` (tree `ad5e9662c21ada775e65a3fcc6d2eff432574e0f`), version `2.58.376`, verified health/identity/schema/preserved owner prompts/settings, rollback to `4e6dc4b04` / `5d97fe208` ready. Details: `DEPLOY_FINAL.md`.

## Honest residual

- External live LLM/Vision functionality remains unverified: provider balance/quota unavailable; full 17-case live matrix was not re-run per owner release decision. Release is authorized by owner decision; residual stays open separately with exact resume condition. No fake live PASS is claimed.
- `SafeFetcher.stream_to_file` non-2xx depends on downstream media validation (unchanged non-blocking audit note).
- Diagnostic-only `derive_execution_state.proof_basis` may report `logical` when a structured basis exists alongside confirmed coverage; does not alter verdicts.
