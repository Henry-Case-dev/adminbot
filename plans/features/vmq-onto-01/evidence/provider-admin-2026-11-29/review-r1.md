# VMQ provider-admin — independent review R1

- **Candidate:** `998cb5da3a435d79366b3d8f4266023caf3d8134`
- **Base:** `07eb6302d`
- **Production bytes reference:** `8daef97c8` (not deployed or verified by this review)
- **Worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-provider-admin-2026-11-29-c2a33fc7e57d-45c2a932`
- **Scope:** QM-01/02/03/04/09, available QM-07 LfDR, QM-05 docs/tests. QM-08 IBM QPU/external credentials is incomplete.
- **Verdict:** **NEEDS_FIXES**

## Independent scope and runtime-path review

I reviewed the exact candidate diff from `07eb6302d` to `998cb5da3` and traced the relevant callers and effective paths:

- `web/api/routes.py:5603-5682`: `/api/random/test` is restricted by `requires_global_admin()`, canonicalizes the provider, and allowlists ANU/LfDR/IBM. The IBM branch is documented and implemented as read-only/no-job handling; no deployment was performed.
- `web/app.js`: `checkRandomConnection(null, 'lfdr')` sends a keyless LfDR request and stores the returned check in shared `randomCheck`.
- `services/mca_random_source.py`: LfDR health/check path was inspected for keyless operation, `deposited=false`, no QPU/job submission, latency/status reporting, and fallback behavior.
- Persistence/configuration and fallback callers were inspected for the reviewed provider-admin paths. The review did not find a key echo or a new secret-persistence path. The intended keyless LfDR check uses an empty key rather than requiring or exposing a credential.
- The reviewed fallback contract includes `random.fallback_order=[]`; no evidence was found that the admin check schedules a QPU job or mutates fallback order.

## Executed evidence

The following checks were run against the candidate worktree (the full pytest run reported by Builder was interrupted and is **not** treated as green evidence):

| Check | Result |
|---|---:|
| Python compile check | exit `0` |
| `node --check web/app.js` | exit `0` |
| `git diff --check` | exit `0` |
| `qrng_ui_state_test.js` | exit `0` |
| `qrng_ui07_provider_block_test.js` | exit `0` |
| `qrng_p4_random_ui_test.js` | exit `0` |
| `qrng_ui08_main_screen_test.js` | exit `0` |
| `tools/ui_qrng_ux0810_e2e.py` Playwright harness | exit `0` |
| Independent backend LfDR smoke | passed: healthy response, `key_present=false`, `deposited=false`, latency present; no QPU path |

The candidate product commit was clean at the start of the review. Only this review evidence is being committed; product code, tests, maps, queue and candidate commit are not modified.

## UI evidence

The independent Playwright harness covered the affected provider-admin screen at the required representative viewports and additionally exercised responsive/layout checks:

- Desktop 1440px: `plans/features/vmq-onto-01/evidence/provider-admin-2026-11-29/playwright/playwright-1440x900.jpg`
- Mobile 390px: `plans/features/vmq-onto-01/evidence/provider-admin-2026-11-29/playwright/playwright-390x844.jpg`
- Additional harness captures: `playwright-320x700.jpg`, `playwright-1280x800.jpg`

The harness reported no overflow, console/page errors, or layout failure in the states it exercised, and checked provider rows and fallback-order interaction. It did **not** exercise the new LfDR click-to-result rendering path; the finding below is therefore based on direct code tracing plus the independent backend smoke, not on a false UI PASS.

### Browser Use gap

The required independent Browser Use run was attempted through the available Browser Use integration, but infrastructure was unavailable before page interaction. The exact failure was:

`ImportError: Failed to import ChatOCIRaw from browser_use.llm.oci_raw.chat: No module named 'oci'`

Therefore no Browser Use PASS is claimed. This is an evidence gap, not a substitute for the Playwright result and not a reason to conceal the material UI defect.

## Material finding

### VMQ-UI-ADMIN-001 — LfDR check result is not rendered in the LfDR provider card

**Expected:** After the keyless LfDR check completes, the LfDR provider card must show its own result, including success/error state and latency (and refreshed provider status where the card exposes it), so an administrator can determine whether the LfDR check succeeded without looking at another provider card.

**Actual:** `web/app.js:33538-33559` stores the response in the shared `randomCheck`, regardless of provider. In `web/index.html:7945-7963`, the only `v-if="randomCheck"` result block is inside the ANU card. The LfDR card's separate control at `web/index.html:8003-8012` calls the check but has no corresponding LfDR result/error/latency block. The LfDR card also does not refresh its provider badge/status as part of this click path.

**Impact:** The keyless LfDR admin operation can run successfully, but its user-visible outcome is hidden from the LfDR card (and may appear under ANU's result area). An administrator cannot reliably verify LfDR health or diagnose latency/error from the control that initiated the check. This violates the available QM-07 admin-check integration and is a release-blocking UI correctness defect for this increment.

**Required correction:** Bind the check result to the LfDR card (or use provider-scoped result state) and render success, error, and latency in that card; refresh the LfDR provider status/badge when the check contract requires it. Add a deterministic regression test that clicks the LfDR check and asserts the result appears in the LfDR card, including an error/latency state as appropriate.

## QM-08 limitation

IBM real credentials, IBM QPU access and external production credential verification were explicitly outside the available review conditions. The candidate's read-only/no-job code paths were inspected, but no claim is made that QM-08 external/QPU acceptance is complete.

## Release boundary

This review does not approve deployment and does not verify production bytes, effective production configuration, health, persistence, logs, or rollback. The candidate is **not approved for release preparation** until `VMQ-UI-ADMIN-001` is corrected and independently re-reviewed.
