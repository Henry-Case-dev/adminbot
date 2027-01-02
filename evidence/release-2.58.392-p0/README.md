# Release 2.58.392 — P0 models/keys, diagnostics and unified admin secret forms

**Branch:** `release/2.58.392-p0`
**Task:** `P0-ADMIN-RELEASE-2027-01-02`
**Owner inputs:** `plans/owner_inputs/2026-12-25-p0-model-config-secrets-boot.md` §§1–15,
`plans/owner_inputs/2026-12-29-p0-models-delivery-pause.md` (delivery then pause).
**Production base / rollback target:** production 2.58.391 product `018e960c1f704eab7ce4de885788242086e2b8ab`
(includes `9d97e9546` boot provenance and goodmorning media `018e960c1`).
**Integrated candidates:**
- P0-1 model/key config: evidence tip `b17f6162e3b5151fb4e08f1a51de97339607f3de`, product `915f5d29a378f540cf2ba4b6ac5f4102e52dc05c`;
- P0-3 unified secrets: evidence tip `a135bba28b6b4e6db4bc31faf07b749f6f1c1506`, product `5d5635f1ac05993540720ebbd07f8eaa2680a3a1`;
- merge: `80ec9d4fc2b01ba9c8dd5131c4a18761e28142b9` (parents `b17f6162e`, `a135bba28`);
- integration test-contract fixes: `1b5dc2425`.

**Independent review:** PENDING for the merged 2.58.392 candidate — see `REVIEW_VERDICT.md`
(placeholder only; no approval is claimed here). P0-1 had independent r3/r4 evidence in
`evidence/review-source-inputs-p0-admin-model-keys-2026-12-25-r{3,4}/`, P0-3 in
`evidence/p0-admin-secret-ux-2026-12-29/`; those cover their own candidates, not this merge.
**Date:** 02.01.2027

## Outcome

2.58.392 integrates both approved P0 directions on the production 2.58.391 base without
regressing the boot/media release:

- **P0-1 (models/keys/diagnostics):** one masked API-key input (`••••••••last4`, eye only for
  new input), atomic provider/URL/model/key/role/scope save through `/api/config` with
  host-change protection and embedding fallback inheritance guards, draft-aware
  `Проверить`/model list without changing the working config, truthful availability states
  and stale-check invalidation (`modelTaskFingerprint`), reserve/primary runtime reporting,
  provider error classification with human messages and no secret echo, responsive
  desktop/mobile layout.
- **P0-3 (unified secret forms):** one `secret-field` component across admin secret forms
  (provider/model/Vision/image/embeddings/L1/random ANU+IBM/YouTube/BYOK/legacy), mask inside
  the field, eye only for new input, no plate/«Заменить»/«Удалить» in the standard form,
  explicit confirmed revoke, atomic secret batch save with `secret_states` mask refresh
  without reload, host-bound chat keys (`recipient_hint`/`RecipientChanged`), BYOK draft
  probe/revoke, contract-checked search/STT/audio-chat probes and draft YouTube proxy check.
- **Preserved:** 2.58.391 stable admin boot/watchdog (`web/static/boot-watchdog.js`,
  `web/api/access.py`, bounded preflight/retry) and media `018e960c1`.
- **Not changed:** schema/DDL (v68), auth/RBAC/ACL, owner prompts/personality/Style/Expression,
  Law 14, settings/tariffs/PERMsoc. Production settings/keys were not touched; no deploy/SSH.

## Integration corrections in this merge

- `services/llm_client.py`: kept P0-1 `_embed_fallback_profiles`/`_embed_fallback_defaults`
  resolver and P0-3 `base_url`/`RecipientChanged` BYOK resolution together.
- `web/app.js`: kept P0-1 R3-4 human `saveOwnKey`/`deleteOwnKey` error messages (single human
  toast text) together with P0-3 secret-field/atomic-save/BYOK-probe changes.
- `tests/test_round106_ia_smoke.py`: updated the stale image-generation note assertion to the
  approved P0 §6 draft-probe copy (`проверяет текущие значения формы` / `не сохраняя их`)
  without weakening probeEndpoint/testable checks.
- `tests/test_status_service.py`: STT probe fixture now returns the real `{"text": ""}`
  JSON contract (P0-3 rejects 2xx without transcript); endpoint/file assertions unchanged.

## Checks (actual results; raw logs/results in `checks/`)

| Check | Result | Artifact |
|---|---|---|
| Focused pytest (14 files: P0-1/P0-3 runtime, UI model/secret, chat keys, embed fallback, probe routing, connections, tasks, routing UI, status, F9, round106, BYOK image, config cache) | **303 passed, 7 pre-existing baseline failures** (identical node IDs fail on extracted base `018e960c1`) | `checks/logs/pytest-focused.txt`, `checks/logs/pytest-baseline-018e960c1.txt` |
| Boot tests (`test_p0_admin_boot_resilience.py`, `test_p0_admin_boot_ui.py`) | **12 passed** | `checks/logs/pytest-boot.txt` |
| Release manifest + QRNG matrix (`test_release_manifest.py`, `test_r04_04_qrng_matrix.py`) | **49 passed** | `checks/logs/pytest-release-manifest-qrng.txt` |
| Version contract | `VERSION_CONTRACT_OK` | `checks/logs/version_contract.txt` |
| Node contracts (16 files incl. `p0_model_keys_ui_test`, `p0_secret_uniform_ui_test`, `p0_admin_boot_resilience_test`, boot seam, F9 secret/savebar/save-state, ANU taxonomy, QRNG, YouTube proxy, image/vision key, UX screens, W12) + `node --check web/app.js` | all exit 0 | `checks/logs/node-contracts.txt` |
| P0-1 independent r4-style harnesses on merged code: properties backend / properties node / targeted backend / targeted UI node | **40/40, 18/18, 72/72, 31/31**, exit 0 | `checks/{r4-properties-backend.json,r4-properties-node.json,targeted-backend.json,targeted-ui-node.json}`, `checks/logs/` |
| P0-1 backend/API harness (real FastAPI + fake PG/provider): main / extra | **59/59, 67/67**, exit 0 | `checks/backend-checks.json`, `checks/backend-extra.json`, `checks/logs/p01-*` |
| P0-1 Playwright UI harness desktop 1440/1280, mobile 390/320 (mask, draft probe, errors, host guard, reserve, no-secret) | **77/77 checks, 13 observations**, exit 0 | `checks/p01-ui-checks.json`, `checks/logs/p01-browser-checks.txt` |
| P0-3 Playwright UI harness chat-BYKO + ANU integration, 1440/1280/390/320 | **8 scenarios × 11 flags true**, exit 0; 16 PNG screenshots | `p03-ui/checks.json`, `p03-ui/*.png`, `checks/logs/p03-ui.txt` |
| `py_compile` changed Python, `node --check`, `git diff --check` | OK | `checks/logs/syntax.txt` |
| Param registry `--check`, routes contract `--check` | `CHECK OK` | `checks/logs/param-registry-check.txt`, `checks/logs/routes-contract-check.txt` |

### Pre-existing baseline failures (not regressions)

The same 7 failures fail identically on an extracted clean production base `018e960c1`
(`checks/logs/pytest-baseline-018e960c1.txt`):
`test_webapp_f9_round1025.py::{TestInvariants::test_catalog_delta_zero, test_app_version_contract, test_csp_zero_build}`,
`test_round106_ia_smoke.py::{TestCatalogInvariant106::test_counts, TestRuntimeGates::test_youtube_gate_only_summary, TestModulesAndAi::test_modules_exactly_11, TestA6A7A9::test_access_windows}`.
`test_app_version_contract`'s own `v2.58.34` README snapshot literal and the catalog/CSP
assertions are stale baseline; this release did not weaken them.
The previously known P0-1 failure `TestProviderBlockTestability::test_image_generation_probe_contract`
now passes on the merged candidate (assertion aligned to approved copy).

## Limitations / honest gaps

- All provider/LLM/Telegram checks are local simulation (fake PG/ConfigStore, loopback fake
  providers, synthetic keys); no real external providers, Telegram Web/Mini App or Stars
  were called. Real production settings/keys were not touched.
- No deploy/SSH/live acceptance was performed; independent review of the merged candidate
  and production delivery remain pending for Orchestrator/Reviewer/DevOps.
- P0-1 browser harness copy needed a visibility-predicate fix for P0-3's closed
  `<details>` secret-revoke control (`el.checkVisibility()`); its hidden child still has a
  layout box in Chromium. Visible screenshot/`elementFromPoint` confirmed no user-visible
  overlap; this is recorded as a harness correction, not a product change.
- Full unrelated `tests/js/*` suite (with pre-existing unrelated failures) and full repo
  pytest were not rerun; scope is the affected P0/boot/release contracts.
