# Release 2.58.388 — pre-deploy independent review and integration record

Candidate (exact deploy target): `47aae4250` release metadata commit on
`release/2.58.388-p0-acceptance`; production base / rollback target:
`1eeff34bc80e82d3479beb78683f0446c14bb0ae` (production 2.58.387).

This file is a docs-only follow-up commit on top of the exact deploy target;
it records the existing independent Reviewer verdicts and local release
verification. No product runtime code differs between the reviewed candidates
and the deploy target.

## Independent reviews already completed

- C1-C2 candidate `d16629d22b11c959b42a088b67f346b787c52219`: Reviewer
  `READY_TO_SHIP`; product fix in `services/evidence_policy.py` (rule 5b) and
  regression test independently verified; review evidence
  `evidence/release-2.58.388-p0-acceptance/REVIEW_C1_C2.md` (commit a96bdb7ea).
- P0-FC §5 acceptance candidate `9cb846b41e458e244b895262fd5e4e317886e429`
  (includes C1-C2 fix; base d16629d22): Reviewer `READY_TO_SHIP` and
  visual-quality `passed` for all registered visual scopes; product fix in
  `services/factcheck_service.py` + `services/factcheck_renderer.py` (A14) and
  regression test independently verified; evidence
  `evidence/release-2.58.388-p0-acceptance/REVIEW_P0_FC.md` (commit 7e8906fd4).
- Integration merges: `6067ca2a3` (C1-C2), `86e58af01` (A14 + P0-FC evidence);
  all reviewed commits are ancestors of the release metadata commit
  `47aae4250`.

## Release metadata commit (47aae4250) scope

Delta vs production 2.58.387 `1eeff34bc` in runtime code is exactly:
- `services/evidence_policy.py` (+18) — reviewed C1-C2 fix;
- `services/factcheck_service.py` (+7) and `services/factcheck_renderer.py`
  (+31/-?) — reviewed A14 fix;
- `config/settings.py` APP_VERSION 2.58.387 -> 2.58.388 only (metadata);
- tests/support/evidence/docs from reviewed commits.
Prompts, personality/Style/Expression, settings/config (except APP_VERSION),
tariffs, rights and PERMsoc unchanged. No schema migration (`67/56/55`).

Local verification on release tree:
- `tests.version_contract.assert_version_contract()` OK for 2.58.388.
- `python -m py_compile config/settings.py` OK.
- `tools/gen_param_registry_round1025.py --check` OK (768 == REGISTRY).
- `pytest tests/test_release_manifest.py tests/test_r04_04_qrng_matrix.py -q`
  49 passed.
- Focused factcheck/renderer/audit tests from Builder/reviewer evidence
  (fix9 15 passed, renderer controls 3 passed; focused suite 486 passed / 2
  skipped; audit module 17 passed).
- `git diff --check` clean.

Visual-quality scopes: factcheck final Telegram messages passed by independent
Reviewer (see REVIEW_P0_FC.md; ordinary, media/OCR with documented Vision
limitation, mixed, unavailable/limits, splitting via deterministic renderer
contract, facts/links/limitations).

Production deploy and post-deploy verification are recorded in
`DEPLOY_FINAL.md` after execution.
