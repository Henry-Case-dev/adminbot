# VMQ provider-admin — independent corrective re-review R2

- **Candidate:** `da9c12b1d2c709eeb44e61644304d6530cf0b262`
- **Base:** `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac` (production product line remains `07eb6302d`)
- **Deployed bytes reference:** `8daef97c8` (not verified or deployed by this review)
- **Prior review:** `6870decae10513ed1d611bb1ba5694415936a776`, NEEDS_FIXES, `VMQ-UI-ADMIN-001`
- **Review artifact:** this file only; prior review and candidate product scope were not modified.
- **Verdict:** **NEEDS_FIXES**

## Addressed finding review

The corrective diff from the prior review to `da9c12b1d2c709eeb44e61644304d6530cf0b262` was limited to the expected UI state/wiring and focused regression coverage:

- `web/app.js`: adds `randomCheckProvider` state and assigns it before the shared `/api/random/test` call, including the keyless `provider='lfdr'` path.
- `web/index.html`: scopes the ANU badge/result to `randomCheckProvider === 'anu'`; adds an LfDR-card result block guarded by `randomCheckProvider === 'lfdr' && randomCheck`, with success/error reason, latency and timestamp rendering.
- `tests/js/round1037_random_source_test.js`: adds ANU provider binding assertions, LfDR success/error calls and result assertions, and both ANU/LfDR DOM binding assertions.

This closes the previously identified cross-card rendering defect at the source level: the shared state is now provider-scoped for rendering and each card has its own guarded result region.

## Contracts and security retained

I independently re-read the relevant callers and source paths rather than relying on the corrective test alone:

- `web/app.js:33539-33561`: one shared `/api/random/test` POST remains; provider is set before the request; draft secret is stripped when masked and is sent only in the POST body.
- `web/index.html:7939-7964`: ANU badge and result are now explicitly ANU-scoped; existing ANU success/error, `deposited=false`, latency and timestamp presentation remains compatible.
- `web/index.html:8003-8022`: LfDR button remains keyless and its own result DOM displays healthy/error reason, latency and timestamp.
- `web/api/routes.py:5603-5650`: shared endpoint remains protected by `requires_global_admin()`, canonicalizes and allowlists providers, and passes `payload.key` only as a draft key to the provider check path.
- `services/mca_random_source.py:950-1240`: LfDR remains a public endpoint adapter with no key requirement; its check path is read-only and separate from ANU.
- No corrective change was made to persistence, provider configuration, fallback selection, or IBM/QPU logic. No key echo or new secret-persistence path was found in the reviewed diff.
- `random.fallback_order=[]` remains an existing valid empty-order contract; the corrective UI change does not mutate it. No QPU job submission path is introduced by this correction.

## Exact checks

All commands below were run in the candidate worktree:

| Check | Result |
|---|---:|
| `node tests/js/round1037_random_source_test.js` | exit `0`, `MCA10A-RANDOM-OK` |
| `node tests/js/qrng_ui07_provider_block_test.js` | exit `0`, `QRNG-UI07-OK` |
| `node tests/js/qrng_ui_state_test.js` | exit `0`, `QRNG-UI06-OK` |
| `node tests/js/qrng_p4_random_ui_test.js` | exit `0`, `QRNG-P4-UI-OK` |
| `node --check web/app.js` | exit `0` |
| `git diff --check da9c12b1d2c709eeb44e61644304d6530cf0b262^ da9c12b1d2c709eeb44e61644304d6530cf0b262` | exit `0` |

The focused new suite is meaningful: a wrong provider binding, missing LfDR result guard, missing LfDR success/error propagation, or ANU unscoping causes an assertion failure. The suite does not assert rendered pixel layout; that gap is described below.

## Independent visual validation

### Required Playwright desktop/mobile run

The repository's intended harness is `tools/ui_qrng_ux0810_e2e.py`, but the candidate environment has no usable Python executable:

```text
python: Python was not found; run without arguments to install from the Microsoft Store, or disable this shortcut from Settings > Apps > Advanced app settings > App execution aliases.
```

The prior Builder run therefore could not be reproduced in this R2 environment. I also attempted available Playwright tooling independently at both requested sizes and captured:

- `plans/features/vmq-onto-01/evidence/provider-admin-2026-11-29/playwright-r2-independent-1440x900.jpg`
- `plans/features/vmq-onto-01/evidence/provider-admin-2026-11-29/playwright-r2-independent-390x844.jpg`

Those browser runs are **not valid application visual passes**: the temporary static server did not provide the project's `/static` dependency tree and the page remained in its loading/template state. The independent run reported 404s for the CSS/vendor assets and `ReferenceError: Vue is not defined`; therefore no claim is made that the corrected LfDR interaction was visually exercised at either viewport. Existing Builder screenshots in the prior evidence directory were not used as independent R2 visual proof.

### Browser Use retry

Browser Use was retried. It remains unavailable before page interaction with the exact error:

```text
ModuleNotFoundError: No module named 'oci'
ImportError: Failed to import ChatOCIRaw from browser_use.llm.oci_raw.chat: No module named 'oci'
```

No Browser Use PASS is claimed.

## QM-08 limitation

IBM credentials, IBM QPU access and external credential verification remain explicitly incomplete. This R2 review does not approve or close QM-08.

## Release boundary

The prior `VMQ-UI-ADMIN-001` source-level defect is corrected and the focused contracts pass, but the mandatory independent rendered Playwright validation could not be completed in this environment, and Browser Use remains unavailable. Consequently this review returns **NEEDS_FIXES** rather than `APPROVED_FOR_RELEASE_PREPARATION`. No deployment, production verification, effective-state check, or production-byte claim was made.
