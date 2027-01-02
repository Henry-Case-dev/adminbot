# Release 2.58.393 — integrated approved fixes on production line 2.58.392

**Branch:** `release/2.58.393-integration-2027-01-02`
**Task:** `RELEASE-2.58.393-2027-01-02` (owner directive 2027-01-02, continuous autonomous queue)
**Base / rollback target:** production 2.58.392 deployed HEAD
`2fac582f4a396117e5c48cc0f217fe62ec74eadc` (product/test `bb6ea9930`, branch base
`829a835a0a7fd5f3b16ed19cf49481c3ad782548`; preserves 2.58.391 boot/media
`018e960c1` and 2.58.392 P0-1/P0-3).
**Independent review of this merged candidate:** PENDING — placeholder only, see
`REVIEW_VERDICT.md` (no approval claimed; no deploy/SSH/production changes performed).
**Date:** 02.01.2027

## Integrated scope (exactly three approved changes)

1. **AUDIT-390-DIRECTIVE-TOPIC** (`audit-390-directive-topic`, product/tests
   `325ad1d1f`, review-r2 `6a46ec403`) — trusted forum topic resolved from source
   context and carried through Action Router `shop_service_request`, panel/legacy
   paths and continuations; clarifications instead of silent whole-chat expansion.
2. **VMQ-ONTO-01** (`vmq-onto-reconcile-2026-12-25`, product/tests `516b6227e`,
   reviewed evidence/map tip `87bc783e7`) — truthful measured provider health/sample
   age/probe journal, separated IBM runtime facts, durable QAN funnel UI and
   desktop/mobile status/oversight fixes, map/evidence reconciliation.
3. **FOLLOWUP-FC-BASIS-DATE-2026-12-25** (`followup-fc-basis-date-2026-12-25`,
   product/tests `a3f7f33ac`, review `97aac4bac`) — structured `uncertainty.basis`
   contract in active factcheck analyst prompt/temporal rules; URL-path date fallback
   and false page/provider date attribution removed; prompt seal/fingerprint updated.

Preserved without changes: 2.58.391 boot/media (`media/`, boot scripts/APIs untouched),
2.58.392 P0 model/key/secret behavior (regression tests pass; see checks), owner
prompts/personality/Style/Expression, Law 14 data, settings/tariffs/PERMsoc/auth/RBAC.
Full provenance and merge-base/merge details: `PROVENANCE.md`;
changed files vs base (excluding this evidence directory): `checks/changed-files.txt`.

## Schema / migration / rollback

- Global schema/versioned migrations unchanged (v68 not bumped).
- AUDIT-390 adds nullable column `action_goal_continuations.forum_topic_id` through the
  existing idempotent `_ensure_columns` (`_NEW_COLUMNS` + `ALTER TABLE ADD COLUMN`).
  Migration compatibility checked on a 2.58.392-shaped table: old row preserved,
  new column `NULL`, repeat ensure idempotent (`checks/migration-compat.txt`).
- Code-only rollback to 2.58.392 is safe with respect to this additive nullable column
  (old code uses explicit column lists and ignores it); no data deletion/migration
  down-step is invented or claimed.

## Visual / UI scope

- VMQ scope: `Web admin Status/Oversight VMQ provider health, IBM quota/pool, funnel
  and filters UI (desktop and mobile)`; AUDIT scope: `Telegram shop directive topic
  clarification message`; FOLLOWUP-FC-BASIS-DATE: no visual scope.
- Source-branch evidence includes approved rendered checks/screenshots (VMQ Playwright
  desktop 1280x900 / mobile 390x844 in its evidence; audit rendered clarification
  text in panel test). Integration checks run `tests/js/vmq_s01_s02_ui_test.js`,
  `p0_model_keys_ui_test.js`, `p0_secret_uniform_ui_test.js`,
  `p0_admin_boot_resilience_test.js`, `round1025_f9_secret_field_test.js` (all OK)
  and `node --check web/app.js`. `tests/ui_vmq_status_analytics_e2e.py` on the
  candidate: **62/66 checks true, 0 console errors**, 4 failed checks
  (`diag_one_request_on_entry`, `analytics_shared_cache_no_second_request`,
  `mobile_tabs_44_390`, `mobile_tabs_44_320`) are identical on extracted base
  `829a835a0` (pre-existing baseline, not introduced by integration; result JSONs
  for candidate and base in `checks/results/`). Independent Reviewer must still
  confirm the final merged UI (including P0+VMQ interaction) in its review.

## Checks (actual runs on candidate; raw logs in `checks/logs/`)

| Check | Result | Artifact |
|---|---|---|
| Audit/shop focused suite | **370 passed, 2 pre-existing baseline failures** (`test_shop_panel::test_active_personality_can_be_stopped_by_owner_and_foreign_denied`, `test_shop_universal_agency_01_followup::test_f1_tool_cancel_respects_ownership`; both fail identically on extracted base `829a835a0`) | `checks/logs/pytest-audit390.txt`, `checks/logs/pytest-baseline-829a835a0.txt` |
| Followup factcheck basis suite | **103 passed** | `checks/logs/pytest-fc-basis.txt` |
| Followup verbalizer file | **34 passed, 6 pre-existing baseline failures** (same 6 fail on base `829a835a0`) | `checks/logs/pytest-fc-voice-verb.txt`, `checks/logs/pytest-baseline-829a835a0.txt` |
| VMQ focused suite (health + status + IBM demand/pool + funnel) | **139 passed** (also independent run: 76 passed on 5 files `test_vmq_s01_s02_provider_health.py`, `test_status_service.py`, `test_vmq_q03_ibm_demand.py`, `test_vmq_q05_q06_ibm_pool.py`, `test_vmq_s03_run_funnel.py`) | `checks/logs/pytest-vmq.txt` |
| P0/boot/media suite | **236 passed, 9 pre-existing baseline failures** (`test_goodmorning.py`; all 9 also fail on base `829a835a0`; 2.58.391 boot files and media unchanged) | `checks/logs/pytest-p0-boot-media.txt`, `checks/logs/pytest-baseline-goodmorning-shop-829a835a0.txt` |
| Release manifest / version / param registry / QRNG fixture | Manifest file run: **77 passed, 1 transient failure** (`test_moved_checkout_after_manifest_is_mismatch_with_both_shas`), then **20 passed × 3 consecutive reruns** (`pytest-manifest-run1..3.txt`); independent combined run `test_release_manifest.py` + `test_r04_04_qrng_matrix.py` passed; `VERSION_CONTRACT_OK 2.58.393`; param registry `CHECK OK`; routes contract `CHECK OK` | `checks/logs/pytest-manifest-version-param.txt`, `checks/logs/pytest-manifest-run{1,2,3}.txt`, `checks/logs/version-contract.txt`, `checks/logs/param-registry-check.txt`, `checks/logs/routes-contract-check.txt` |
| P0 focused regression (15 files: UI model/secret, chat keys, BYOK image, embed fallback, probe routing, P0 runtime/UI/secret, model connections/routing) | **297 passed, 18 failures identical on base `829a835a0`** (pre-existing baseline: stale UI/layout snapshots, catalog counts, f9/round106, budget master-priority) | integration run verified against extracted base `829a835a0` |
| P0 boot/cache/release run | **66 passed, 4 failures in `test_p0_admin_cache_toggle_save.py` identical on base `829a835a0`** (no `param_permissions` table fixture) | integration run verified against extracted base `829a835a0` |
| Node UI contracts | 9 files rc=0: `p0_admin_boot_resilience_test.js`, `p0_model_keys_ui_test.js`, `p0_secret_uniform_ui_test.js`, `p0_vision_ui_test.js`, `round1028_anu_taxonomy_p0_test.js`, `vmq_s01_s02_ui_test.js`, `evol_glass_seam_test.js`, `round1025_f9_secret_field_test.js`, `round1024_image_key_test.js`; `node --check web/app.js` and `web/static/boot-watchdog.js` rc=0 | `checks/logs/node-contracts.txt`, `checks/logs/node-check.txt` |
| Playwright VMQ status/analytics e2e | **62/66 checks true, 0 console errors**; 4 failed checks (`diag_one_request_on_entry`, `analytics_shared_cache_no_second_request`, `mobile_tabs_44_390`, `mobile_tabs_44_320`) identical on base `829a835a0` (pre-existing baseline) | `checks/results/playwright-vmq-status-analytics-candidate.json`, `checks/results/playwright-vmq-status-analytics-base-829a835a0.json`, `checks/results/playwright-vmq-status-analytics.txt` |
| Syntax / diff / conflict / protected paths | `py_compile` 29 changed Python files OK; node syntax OK; `git diff --check` OK; no conflict markers; media/boot/owner prompts/personality/Style/Expression/PERMsoc unchanged | `checks/integrity.txt` |

### Pre-existing baseline failures (not regressions)

Confirmed on extracted clean base `829a835a0` in this isolated environment:
- `tests/test_shop_panel.py::test_active_personality_can_be_stopped_by_owner_and_foreign_denied`
- `tests/test_shop_universal_agency_01_followup.py::test_f1_tool_cancel_respects_ownership`
- 9 `tests/test_goodmorning.py` failures (7 `TestGoodmorningQuantumSelection` + 2
  `TestGoodmorningRandomSourceIntegration`) — fail identically on base; media and
  boot code unchanged by this release
- 6 `tests/test_asap_fc_voice01_verbalizer.py` composition failures (fixture/turn
  snapshot mismatch; unchanged by the one-line test alignment in FOLLOWUP)
- 4 `tests/test_p0_admin_cache_toggle_save.py` failures (missing `param_permissions`
  fixture table in test setup)
- 18 stale UI/layout/catalog/master-priority failures in the P0 focused batch
  (identical node IDs on base `829a835a0`)
- 4 `tests/ui_vmq_status_analytics_e2e.py` checks (`diag_one_request_on_entry`,
  `analytics_shared_cache_no_second_request`, `mobile_tabs_44_390`,
  `mobile_tabs_44_320`) fail identically on base `829a835a0` (candidate and base
  JSON results captured; 62/66 true, 0 console errors)
No tests were weakened or skipped to pass; no paid external LLM/Telegram/YouTube/network
calls were made. `tests/test_release_manifest.py` flaked once on the isolated
post-deploy-mismatch test during concurrent runs and passed 3 consecutive reruns plus
the combined run; recorded honestly rather than hidden.

## Limitations / remaining review points

- All checks are local/isolated simulation/mocks; no real external providers, IBM QPU,
  Telegram Web/Mini App, Stars, YouTube/search/STT, or production deployment tested.
- Independent review of the merged 2.58.393 candidate is required; source-branch
  approvals do not substitute for it (see `REVIEW_VERDICT.md`).
- VMQ rendered visual check for the exact merged candidate over the 2.58.392 admin
  shell (desktop/mobile) remains a Reviewer acceptance point; node UI tests and
  source-branch screenshot evidence are available.
- Schema change is additive/local idempotent column only; no versioned migration or
  down-migration is added. Reviewer should confirm the rollback wording.
- Full unrelated test suite was not rerun; baseline failures above remain as recorded
  pre-existing debt outside this release's approved scope.
