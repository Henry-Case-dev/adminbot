# Release 2.58.276 — combined local predeploy evidence

- Status: locally assembled and checked; no production deployment, SSH/recon, pull, or restart performed.
- Branch: `release/2.58.276`.
- Exact assembly base: `9923cc41c1b5dc6508400ead94d4fbdec85640a9`.
- Product assembly tip before this evidence commit: `8680427545a81ce113211b39b27e83c0856e4feb`, tree `253dda43687b6fe0f8082aaaa2cbe09bab010948`.
- Version remains `2.58.276`; no second version identity or bump was created.
- Rollback target: `9923cc41c1b5dc6508400ead94d4fbdec85640a9`.
- The exact final evidence tip/tree is the commit containing this file and is reported by the release-assembly command output and remote ref.

## IBM CRN hotfix identity

- Reviewed candidate: `8b781d1f26d2340d57270ed386e7a08497566441`, parent `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac`.
- Release commits: `4b90cc7c99add99cb5ada0516620b972dc1dc5cb` (reviewed delta), `684a215556fd0d3e313ce9edd57e92642657afb8` (review artifact), `0cf1a6337125af21563c6fc68f8ef4948dc67fa6` (single canonical version bump).
- Existing IBM assembly evidence remains byte-identical: `plans/features/vmq-onto-01/evidence/hotfix-ibm-crn-assembly-2.58.276.md`, SHA256 `e169db396476102bd356a52375722dc40bfe3015df15e1000626d81e6625db89`.
- Builder evidence SHA256: `4ac9e07ce3de81c0ff56a5c2489c45d4785185cdd34c01c055c5360edce865f5`.
- Review artifact SHA256: `c6d2feca49b9a46988b958c3c0b8190565ac61d4e512a47029f420f3f0851de2`.
- The four reviewed IBM path stable patch IDs remain those recorded in the IBM assembly evidence.

## FCT-906 identity

- Reviewed candidate: `e191d7f3183c893419f42f450dd35d4d04e79869`, parent `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac`.
- Reviewed scope: only `services/param_catalog.py`, `web/api/routes.py`, and `tests/test_ur_ui_effective_config.py`; `86` additions and `4` deletions.
- The delta was already present in the exact assembly base as patch-equivalent commit `c1ec3ef4f9aa42d344b7b99337b0f0d8c62c7490`; both commits have stable patch ID `31dd468b9968d656e9c37ee4e27b6c936ecdef93`.
- Attempting to cherry-pick `e191d7f3` was therefore empty; it was safely skipped without a commit or file mutation. No duplicate product commit was created.
- No later commit from base to the product assembly tip changes the three FCT paths.
- Independent review artifact is present byte-identically at `plans/features/fc-trust-01/evidence/fct-906-p2-review-2026-11-29-review-r1.md`, SHA256 `4dc82c1fc65261e227efdf88e126f3f1058380bf576a34d20ccbe2d5d7d4db1c`, verdict `APPROVED_FOR_RELEASE_PREPARATION`.

## Verification

- `pytest -q tests/test_ur_ui_effective_config.py` -> `38 passed`, 3 environment warnings.
- `pytest -q tests/test_factcheck_resources.py tests/test_fc_trust_retrieval.py` -> `90 passed`, 2 environment warnings.
- `pytest -q tests/test_qrng_p5_ibm_adapter.py tests/test_qrng_p5b_ibm_admin.py` -> `95 passed`, 3 environment warnings.
- Warnings are the known unknown pytest timeout options and, where applicable, Starlette/httpx deprecation.
- Compileall passed for affected FCT/IBM Python and focused test files.
- Version contract passed with `APP_VERSION=2.58.276` and matching release metadata.
- `git diff --check` passed against the exact assembly base.
- No IBM credentials, IBM network, instance access, QPU, Telegram traffic, or production access was used.

## Scope and limitations

No DDL/schema/migration, flags, prompts, media, provider defaults, quotas, fallback order, user values, RNG algorithm, canonical queue/checkpoint, unrelated route, or unrelated UI change was introduced by this increment. FCT-906 retains the reviewed limitation that its focused API fixture exercises global scope while the route source and existing resolver tests establish chat/global priority; no deployed per-chat request was performed. The exact final combined candidate requires a new independent delta review before production delivery.
