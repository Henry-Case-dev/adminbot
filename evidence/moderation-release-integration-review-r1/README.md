# MODERATION-RELEASE-INTEGRATION-01 — accessible review package

This package is an evidence/accessibility bridge only. It does not change product or test code and does not claim acceptance.

## Immutable candidate identity

- Product candidate: `40d5f7c9456d8e88bb89ddf7873d52eb9d772ba9`
- Candidate tree: `90e7e47d43762acce89665de7af801ee876ecebc`
- Evidence-only source commit: `70320025e4ed0c1b5ecfb600846340fa12a2c441`
- Evidence-only tree: `946f6d9927acbcecc5d12a1cc3a4eae29b673c16`
- Parent of evidence-only commit is the product candidate. The original corrective-base identity is recorded in `corrective/README.md`.
- `candidate.diff` is the full binary-safe Git diff from corrective base `40467460dac9e6b9814ec5bbf569d2e23ba4591b` to product candidate.

The exact candidate source files changed by that diff are copied under `source/` for direct inspection. Their paths are preserved below `source/`; `.txt` is used only to keep this evidence directory from being collected as Python tests.

Changed source/test paths: `services/shop_moderation_intake.py`, `services/shop_moderation_intent.py`, `tests/test_virtual_semantic_p3_target_fallback.py`.

## Reproduction logs

`logs/1.txt`, `logs/2.txt`, and `logs/3.txt` contain the three commands from `corrective/README.md`, rerun from a clean checkout at the evidence-only commit with the project Python 3.12.16 environment. All exited 0:

- 308 passed, 2 warnings, 18.30 s
- 167 passed, 16 warnings, 36.98 s
- 170 passed, 1 warning, 13.76 s

`logs/run.txt` records identity, status, command order, exit codes, timestamps, and final status. `SHA256SUMS` covers all package payload files, including this README; the manifest's own digest is reported by the handoff separately.

## Scope and limits

The rerun is engineering evidence only. It does not perform Telegram, Stars, live Writer, browser rendering, independent review, deployment, or product acceptance. The corrective source report remains in `corrective/README.md`; its original limits and prior development failures are retained unchanged.
