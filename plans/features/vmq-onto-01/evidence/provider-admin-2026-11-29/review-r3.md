# VMQ provider-admin — independent corrective re-review R3

- **Candidate:** `da9c12b1d2c709eeb44e61644304d6530cf0b262`
- **Base:** `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac` (production product line remains `07eb6302d`)
- **Deployed bytes reference:** `8daef97c8` (not deployed or verified by this review)
- **Prior review:** `4a95c69d7be59fb6559d6e41ff1ebd72c8f0d210`, NEEDS_FIXES solely for invalid loading-state screenshots
- **Recovery evidence:** `ca200dc761491cb54b191ce8b64b6e9b7925d76f`
- **Verdict:** **APPROVED_FOR_RELEASE_PREPARATION**

## Exact candidate and scope checks

The recovery commit is a child of the prior R2 review, and the candidate tip is unchanged. The candidate product diff from the production product line contains the intended provider-admin implementation and the R1 corrective UI/test changes; no product change was introduced by the recovery evidence or this review. The candidate's direct corrective diff remains limited to:

- `web/app.js`: `randomCheckProvider` state and provider assignment before the shared `/api/random/test` request;
- `web/index.html`: ANU result/badge scoped to `anu`, plus LfDR-card result DOM scoped to `lfdr`;
- `tests/js/round1037_random_source_test.js`: focused provider-binding, LfDR success/error and DOM-wiring assertions.

I independently re-read these paths and retained contracts from R2: global-admin protection and provider allowlist in `web/api/routes.py`; keyless, read-only LfDR adapter in `services/mca_random_source.py`; POST-body-only draft-key handling; no new persistence, fallback mutation, key echo, or QPU-job path. `random.fallback_order=[]` remains an existing valid empty-order state and is not changed by the corrective UI.

Prior review artifacts were checked unchanged in the recovery tree by blob identity:

- `review-r1.md`: blob `4b5c126ec8d3825218725559c48d395100d09038`
- `review-r2.md`: blob `a3204bc70eae46282dedc76166ef821d31932991`

## Exact checks

Run independently at the candidate tip:

| Check | Result |
|---|---:|
| `node tests/js/round1037_random_source_test.js` | exit `0`, `MCA10A-RANDOM-OK` |
| `node tests/js/qrng_ui07_provider_block_test.js` | exit `0`, `QRNG-UI07-OK` |
| `node tests/js/qrng_ui_state_test.js` | exit `0`, `QRNG-UI06-OK` |
| `node tests/js/qrng_p4_random_ui_test.js` | exit `0`, `QRNG-P4-UI-OK` |
| `node --check web/app.js` | exit `0` |
| `git diff --check da9c12b1d2c709eeb44e61644304d6530cf0b262^ da9c12b1d2c709eeb44e61644304d6530cf0b262` | exit `0` |

The focused suite is an independent behavioral oracle: incorrect `anu`/`lfdr` binding, missing LfDR success/error state, missing latency propagation, missing dedicated DOM guard, or loss of ANU scoping fails assertions.

The recovery evidence reports the canonical `.venv` run of `tools/ui_qrng_ux0810_e2e.py` with exit `0`, using the candidate's real `/static` tree. In this restored session `.venv/Scripts/python.exe` is absent, so that canonical run was not re-executed here; its committed recovery evidence was inspected rather than silently reclassified as a fresh local run.

## Independent Playwright visual recovery evidence

The committed recovery report is:

`plans/features/vmq-onto-01/evidence/provider-admin-2026-11-29/playwright-r3/lfdr-visual-report.json`

It records the canonical handler serving `candidate/web` including `candidate/web/static`, and `ok: true` for all four focused cases:

- LfDR success at **1440x900**: result visible, card visible, `Подключение работает · 12 мс · ...`, no horizontal overflow, empty page/console errors.
- LfDR error at **1440x900**: result visible, card visible, `retry later · 31 мс`, no horizontal overflow, empty page/console errors.
- LfDR success at **390x844**: same assertions and visible success result.
- LfDR error at **390x844**: same assertions and visible error result.

Screenshots are present at:

- `playwright-r3/lfdr-success-1440x900.png`
- `playwright-r3/lfdr-error-1440x900.png`
- `playwright-r3/lfdr-success-390x844.png`
- `playwright-r3/lfdr-error-390x844.png`
- canonical layout captures: `playwright-1440x900.jpg`, `playwright-390x844.jpg` (plus 1280x800 and 320x700)

The focused harness source was also inspected. It uses the canonical server, waits for the actual random module and LfDR result selector, clicks the real LfDR button, captures result text, checks card visibility, page errors, console errors and horizontal overflow, and intercepts only the read-only `/api/random/test` response. The success/error states are therefore rendered by the candidate UI, not inferred from static HTML.

## Browser Use limitation

Browser Use retry remains **NOT_PASS**. It failed before page interaction with:

```text
ModuleNotFoundError: No module named 'oci'
```

No Browser Use PASS is claimed and no approval inference is based on Browser Use. The valid canonical Playwright recovery is the evidence for this closure; Browser Use remains an environment limitation recorded explicitly.

## QM-08 limitation and release boundary

IBM credentials, IBM QPU access and external credential verification remain explicitly incomplete. QM-08 is not closed by this review.

This is approval for **release preparation only**, not deployment approval or deployment verification. No production health, effective configuration, production-byte identity, persistence, logs or rollback check was performed. No deployment claim is made.
