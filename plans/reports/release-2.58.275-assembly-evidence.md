# Release candidate assembly evidence — 2.58.275

Status: assembled for independent release-candidate review only. No production approval or deployment is claimed.

## Assembly identity

- Base: `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac` (`release/2.58.275`)
- Assembly branch: `release/2.58.275-assembly`
- Candidate: `7e7f25832270e1bcf2e1d74c623fd2dcb35e9d9a`
- Product line: `2.58.275`; schema/DDL remains the base line (v50, no migration commits).
- Rollback target: deployed `8daef97c8`; previous release `731a7e51c` where applicable.

## Explicit included range

Cherry-picked source commits, in scope order:

`9ec8848a49413aa4fa29aa97e7e8da119c38d5f8`,
`9b2abcf323ab3eafffda7c34d79a9e7eb2feaddc`,
`d0e867963b8446df8f83b2be75a15edcb3c58d2e`,
`e191d7f3183c893419f42f450dd35d4d04e79869`,
`0860dbbb94b851111594f9ea95b55eb27320039e`,
`da9c12b1d2c709eeb44e61644304d6530cf0b262`,
`ca200dc761491cb54b191ce8b64b6e9b7925d76f`,
`6870decae10513ed1d611bb1ba5694415936a776`,
`4a95c69d7be59fb6559d6e41ff1ebd72c8f0d210`,
`355ffde47f84e79c62b31956851b91e096b5b07e`,
`8f152fb719f4531d1ae6c5d58c4fd0ceab1352ca`,
`c31a7041ec5e34019b83bfd89b81a0547d19a285`,
`e33dc6bb6bb2a503d9c5cbafe0de53367c889dbf`,
`1d8d8b0e70b9e73820c337a875fa6582902e55f0` (empty after conflict-safe placement; review artifact is present).
`7e7f25832270e1bcf2e1d74c623fd2dcb35e9d9a` (corrective product tip; restores the random provider and Memory_Originals composer paths).

`ca200dc` is a descendant of the VMQ product candidate `da9c12b` and contains only the approved visual evidence/test change. The VMQ Browser Use result remains NOT_PASS (`oci` absent); QM-08 remains incomplete. FCT-906 per-chat HTTP fixture limitation is retained. Memory_Originals warning 11 leaked aiosqlite connections remains disclosed. FC-TRUST F-E1 and S7 are evidence-only, product diff 0; S7 remains PARTIAL/NOT_MEASURED.

## Product diff from base

Product files included: `services/direct_chat_service.py`, `services/direct_context_composer.py`, `services/param_catalog.py`, `web/api/routes.py`, `web/app.js`, `web/index.html`, `tests/test_vmq_mem_originals_writer_delivery.py`, `tests/test_ur_ui_effective_config.py`, and `tests/js/round1037_random_source_test.js`. No FCT-136/194/211, old FCT-906 state, QM-08 product lane, or unrelated partial product lane is included.

## Evidence/review inventory

Included evidence is under `plans/features/vmq-onto-01/evidence/{vmq-mem/originals-fix-2026-11-29,provider-admin-2026-11-29}` and `plans/features/fc-trust-01/evidence/{fct-906-p2-review-2026-11-29-review-r1.md,fct-s0-s6-evidence-2026-11-29,fct-s7-live-accept-2026-11-29}`. Exact review SHAs are the source commits above: Memory `d0e867...`; FCT-906 `0860db...`; VMQ `6870de...`, `4a95c6...`, `355ffd...`; F-E1 `c31a70...`; S7 `1d8d8b...`.

## Verification boundary

Assembly ancestry and diff checks were run. Corrected focused checks are: JS `MCA10A-RANDOM-OK`, provider UI JS suites, Python `48 passed`, and node syntax/diff-check. `git diff --check` reports pre-existing whitespace in historical evidence already present in the selected source range; no new product-only whitespace issue was identified. Browser Use remains NOT_PASS; QM-08 remains incomplete; the Memory warning remains disclosed; FCT-906 retains its fixture limitation; S7 remains PARTIAL/NOT_MEASURED. Focused runtime checks remain attached to the source evidence and must be independently reviewed before any release decision. This record intentionally makes no deployment claim.
