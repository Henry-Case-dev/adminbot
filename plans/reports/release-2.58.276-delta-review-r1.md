# Release 2.58.276 — independent combined delta review r1

Дата: 2026-11-29. Роль: independent Reviewer.

## Verdict

**APPROVED_FOR_RELEASE_PREPARATION**

Exact candidate: `2cc57bd1f7bf5ec7a758deb647496a6db14bf613`

Exact tree: `c86efff024e47cfd6cf59e4eb88cbd2abb88891a`

Branch/remote: `release/2.58.276`; direct `git ls-remote` returned the exact candidate for `refs/heads/release/2.58.276`.

Production/base and rollback reference: `9923cc41c1b5dc6508400ead94d4fbdec85640a9`.

This verdict approves the exact candidate for release preparation only. No deployment, production identity, effective production configuration, health, SSH, Telegram, IBM network, credentials, instance access, or QPU was used or verified.

## Identity, cleanliness, and changed paths

Before this review artifact was written, candidate worktree and index were clean (`git status --porcelain` empty; tracked and index diffs empty). `HEAD`, branch, exact tree, local remote-tracking ref, and direct remote ref matched the identities above. Merge-base with production/base was the production/base commit.

The complete base-to-candidate inventory is 12 paths: IBM product `services/mca_random_source.py`; focused IBM tests `tests/test_qrng_p5_ibm_adapter.py`, `tests/test_qrng_p5b_ibm_admin.py`; version-only paths `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`; IBM validation/review/assembly evidence; and the combined predeploy evidence. No DDL, schema, migration, media, prompt, flag/default, provider-order, quota, canonical queue, or checkpoint path changed.

Combined evidence `plans/reports/release-2.58.276-combined-predeploy-evidence.md` independently hashes to `0e3787c5c6af2a6dec6146b97b4cd5b8a8e169b6790fb1a687ae253df761f16e`.

## Delta equivalence and integration

### FCT-906

Reviewed candidate `e191d7f3183c893419f42f450dd35d4d04e79869` and assembled/base commit `c1ec3ef4f9aa42d344b7b99337b0f0d8c62c7490` both have stable patch-id `31dd468b9968d656e9c37ee4e27b6c936ecdef93`. No commit after production/base changes its three paths (`services/param_catalog.py`, `web/api/routes.py`, `tests/test_ur_ui_effective_config.py`), so no duplicate application, conflict, or drift exists. Prior review artifact hash matches `4dc82c1fc65261e227efdf88e126f3f1058380bf576a34d20ccbe2d5d7d4db1c`.

The route resolves `budget_gate.resolve_budgets(chat_id)` and passes its effective state into catalog metadata. OFF makes only the seven enforcement-limit keys inactive with the explicit reason; ON restores active metadata. Structural `factcheck_page_size` and `factcheck_claim_portion` remain active. Runtime uses the same resolver and existing tests exercise chat-scoped ON/OFF and source behavior. Limitation retained honestly: the focused API fixture invokes global scope; no deployed or live per-chat request was performed. Source wiring plus existing resolver/runtime tests support the per-chat contract but are not claimed as live production proof.

### IBM CRN

Reviewed candidate `8b781d1f26d2340d57270ed386e7a08497566441` and assembled commit `4b90cc7c99add99cb5ada0516620b972dc1dc5cb` both have stable patch-id `c5886a1cb26365ddb2b28eaf2b826fa889535470`. The reviewed IBM product/test/validation paths are exact at final HEAD; no drift or duplicate conflict exists. Prior review hash matches `c6d2feca49b9a46988b958c3c0b8190565ac61d4e512a47029f420f3f0851de2`.

Inspection confirms accepted CRNs require service token `quantum-computing`; malformed/old `quantum-compute` values fail specifically without echoing the supplied CRN. Empty CRN remains valid and `_default_qiskit_service` uses `(crn or instance)`, preserving `open-instance`. Injected service-factory tests prove both saved-CRN and empty-CRN paths without network. Provider error text replaces API key/full CRN and passes the existing log sanitizer with a 160-character bound; sentinel assertions independently cover account/instance leakage.

## Independent measured verification

- `pytest -q tests/test_ur_ui_effective_config.py` -> **38 passed**, 3 known environment/deprecation warnings.
- `pytest -q tests/test_factcheck_resources.py tests/test_fc_trust_retrieval.py` -> **90 passed**, 2 known pytest-option warnings.
- `pytest -q tests/test_qrng_p5_ibm_adapter.py tests/test_qrng_p5b_ibm_admin.py` -> **95 passed**, 3 known environment/deprecation warnings.
- `compileall` over affected FCT/IBM product and focused tests -> passed.
- `git diff --check production/base..candidate` -> passed.
- Version contract probe -> `APP_VERSION=2.58.276`; version commit is exactly five paths/nine replacements, and release metadata/evidence identify the same version.
- Evidence hashes independently matched: IBM assembly `e169db396476102bd356a52375722dc40bfe3015df15e1000626d81e6625db89`, IBM builder/validation `4ac9e07ce3de81c0ff56a5c2489c45d4785185cdd34c01c055c5360edce865f5`, IBM review and FCT review hashes listed above.

## Findings and limitations

Stable blocking findings: none.

Actual limitations: no production/deployment proof; no IBM network, credentials, instance, or QPU proof; no live per-chat FCT API request. These are not hidden or replaced by inference and do not block local release preparation for the reviewed code-only/evidence delta.