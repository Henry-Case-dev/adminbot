# HOTFIX-IBM-CRN-VALIDATION-01 Local Predeploy Assembly Evidence

- Status: assembled locally; no production deployment, SSH/recon, or restart performed.
- Branch: `release/2.58.276`
- Product candidate before this evidence commit: `0cf1a6337125af21563c6fc68f8ef4948dc67fa6`
- Final assembly evidence tip: recorded by the commit containing this file; the exact tip is reported by the delivery command output.
- Exact production assembly base: `9923cc41c1b5dc6508400ead94d4fbdec85640a9`
- Reviewed candidate: `8b781d1f26d2340d57270ed386e7a08497566441`
- Reviewed parent: `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac`
- Commit chain: `4b90cc7c99add99cb5ada0516620b972dc1dc5cb` (reviewed hotfix cherry-pick), `684a215556fd0d3e313ce9edd57e92642657afb8` (review artifact), `0cf1a6337125af21563c6fc68f8ef4948dc67fa6` (version bump), and the evidence commits following it.
- Current version: `2.58.276` (canonical version-only bump from `2.58.275`).
- Rollback target: `9923cc41c1b5dc6508400ead94d4fbdec85640a9`.

## Identity

The reviewed product/test/evidence paths retain exact stable patch identity over the reviewed delta:

- `services/mca_random_source.py`: `7d5dbc0795905cf42f6695da27f2710e685cd357`
- `tests/test_qrng_p5_ibm_adapter.py`: `8632f06c0d51a407c9bf14eb10e52a2134827315`
- `tests/test_qrng_p5b_ibm_admin.py`: `bf1741975a9f53cf631ec775dd5c79db24256707`
- `plans/features/vmq-onto-01/evidence/hotfix-ibm-crn-validation-01.md`: `03e17c10b5e21012566e1d74154e599dc84fa6fb`

Builder evidence SHA256: `4ac9e07ce3de81c0ff56a5c2489c45d4785185cdd34c01c055c5360edce865f5`.
Review artifact SHA256: `c6d2feca49b9a46988b958c3c0b8190565ac61d4e512a47029f420f3f0851de2`.

## Checks

- Focused pytest: `pytest -q tests/test_qrng_p5_ibm_adapter.py tests/test_qrng_p5b_ibm_admin.py` -> `95 passed`, 3 environment warnings (unknown timeout options and Starlette/httpx deprecation).
- Compileall: passed for `services/mca_random_source.py`, `web/api/routes.py`, and both focused test files.
- `git diff --check`: passed.
- Version contract: passed; `APP_VERSION=2.58.276`, declared version and release metadata agree.
- Version delta: exactly five files and 9 replacements from `2.58.275` to `2.58.276`; no product semantic changes in the version commit.
- No IBM credentials, IBM network, instance access, or QPU used.

## Scope

No media, schema/migration, provider default, quota, fallback-order, user-value, RNG-algorithm, or canonical queue/checkpoint changes are included. No unrelated lane changes were detected in the assembled range. The final candidate requires a separate independent delta review before any production delivery.
