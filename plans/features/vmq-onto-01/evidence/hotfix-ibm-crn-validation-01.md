# HOTFIX-IBM-CRN-VALIDATION-01 Builder Evidence

- Base: `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac` (`release/2.58.275`)
- Scope: accept IBM Quantum Platform `quantum-computing` CRNs; retain empty-CRN instance-name behavior; retain secret redaction and specific form errors.
- Changed paths: `services/mca_random_source.py`, `tests/test_qrng_p5_ibm_adapter.py`, `tests/test_qrng_p5b_ibm_admin.py`.
- No provider settings, quota, fallback order, user values, RNG algorithm, UI routes, migrations, media, or shared active-lane files changed.

## Verification

- Baseline on exact base: `pytest -q tests/test_qrng_p5_ibm_adapter.py tests/test_qrng_p5b_ibm_admin.py` -> 91 passed.
- Candidate: same command -> 95 passed.
- Syntax: `py -3.12 -m compileall -q services/mca_random_source.py web/api/routes.py tests/test_qrng_p5_ibm_adapter.py tests/test_qrng_p5b_ibm_admin.py` -> passed.
- `git diff --check` -> passed.
- Tests cover HTTP save/read of official CRN and empty CRN with `open-instance`, adapter factory CRN pass-through, rejection with specific `service` reason and no CRN echo, and existing key/CRN response/log redaction contracts.
- Limits: all IBM interactions use local fakes; no IBM credentials, network access, instance access, or QPU quota used. Three environment warnings remain: unknown pytest timeout config options and Starlette/httpx deprecation.
- Review and deployment are not claimed by this Builder evidence.
