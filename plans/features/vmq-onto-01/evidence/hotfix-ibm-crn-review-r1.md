# HOTFIX-IBM-CRN-VALIDATION-01 Review Evidence Recovery

- Verdict: `NEEDS_FIXES`
- Reviewed product candidate: `8b781d1f26d2340d57270ed386e7a08497566441`
- Parent/base: `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac`
- Product blocking findings: 0
- Sole finding: `HOTFIX-IBM-CRN-REVIEW-ARTIFACT` — previously recorded procedural finding: the requested durable review artifact could not be created in the initial review attempt.

## Independent Checks

- Focused tests: `pytest -q tests/test_qrng_p5_ibm_adapter.py tests/test_qrng_p5b_ibm_admin.py` -> 95 passed.
- Compile check: `py -3.12 -m compileall -q services/mca_random_source.py web/api/routes.py tests/test_qrng_p5_ibm_adapter.py tests/test_qrng_p5b_ibm_admin.py` -> passed.
- `git diff --check` against the supplied parent and candidate -> passed.
- Official `quantum-computing` CRN accepted.
- Empty CRN accepted; adapter path retains `open-instance`.
- Stale `quantum-compute` rejected.
- Malformed region rejected.
- Validation reason did not echo the CRN or account/instance sentinels.

## Scope and Limits

No schema/migration, UI route/layout, media, provider defaults, quotas, fallback order, RNG algorithm, or user values changed in the reviewed candidate. No credentials, IBM network, QPU, or production were used.

This recovery creates review evidence only. It does not change the prior `NEEDS_FIXES` verdict, claim approval, or claim delivery. No product candidate/worktree content was intentionally changed, no product commit was created, and queue/checkpoint and production were not touched.
