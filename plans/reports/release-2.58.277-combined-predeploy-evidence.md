# Release 2.58.277 — combined local predeploy evidence

- Status: locally assembled and checked; no push, no production deployment, no SSH/recon, no restart, no production read performed.
- Branch: `release/2.58.277`.
- Exact assembly base: `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (deployed production 2.58.276).
- Product assembly tip before this evidence commit: `7f916b1486ff1395d48c4742f9ba51114ebc7dcb`, tree `bb26b8187aa9fd91c5954c692586d453490f6108`, parent `717126da7e53c85c6ab4cf073e3cd3c5bf198b66`.
- The exact final evidence tip/tree is the commit containing this file; it is reported by the release-assembly command output and will be handed to the independent combined delta review.
- Rollback target for a future deployment: `30ec9a024c5e80170ae6c2702481c82a9873aaa4`.
- Product code was not rewritten: both deltas were applied with `git cherry-pick` without conflict or manual resolution; the version bump follows the existing convention exactly.

## Applied commits (source → assembly)

| # | Source SHA (reviewed) | Assembly SHA | Subject |
| - | --- | --- | --- |
| 1 | `adf6a787c2fbc84d687830a9bd7b669d70b3b15b` | `163b0dd136e8b2cd46b03e90da914b8ac8d8eb19` | fix(self-diag): credential-safe diagnostic source egress (D4-B) |
| 2 | `a1bf3ab80999e732851ae182cbfecba0720102cf` | `72b6752f509e170f07971d8b12d4c3472516e676` | docs(self-diag): bind D4-B credential-safe source egress evidence |
| 3 | `5ee318b6190a58e272c9c00b32e100552dbf08a4` | `6f9acf410626af744ff3925eb768508c468e1702` | fix(factcheck): bind quotes to real passage, reject raw search_text |
| 4 | `3c22212871cad1fb0a0bc5d10e842bfdce45cd48` | `717126da7e53c85c6ab4cf073e3cd3c5bf198b66` | fix(factcheck): close synthesized snippet-only gate, restore FC-04.7 marker |
| 5 | — (version-only) | `7f916b1486ff1395d48c4742f9ba51114ebc7dcb` | chore(release): bump 2.58.276 -> 2.58.277 (version-only, 5 files / 9 occurrences) |

All four cherry-picks applied cleanly in the required order; no conflicts, no skipped hunks, no additional product or test edits.

## Independent reviews (referenced, not copied)

| Delta | Review commit | Artifact | SHA-256 | Verdict |
| --- | --- | --- | --- | --- |
| SELF-DIAG-01 D4-B | `a403847b02a58b06dbdcd8094c8afd331d286055` | `plans/features/self-diag-01/evidence/d4b-2026-11-30/review-r1.md` | `ED94F84B02481B8B7041763D490908A5623C776FB1F062DF901CA15D28F08C01` | `APPROVED_FOR_RELEASE_PREPARATION` |
| FCT-221 corrective | `b4d59fc5923a676f3c6029f31d8ba5b88611dd2e` | `plans/features/fc-trust-01/evidence/fct-221-corrective-2026-12-01/review-r2.md` | `35043157CDAA5278EF85E188CC84A7CFA2C996AB86CE5A36B3615DC7821F1462` | `APPROVED_FOR_RELEASE_PREPARATION` |

Both SHA-256 values were recomputed from the exact review blobs (`e766f627…` and `af016e9b…`) and match the canonical review identity; the review files themselves are not duplicated by this assembly.

## Version identity

- Canonical single source: `config/settings.py` → `APP_VERSION = "2.58.277"`.
- Version-only change set matches the established convention (`2.58.275` → `2.58.276` was the same 5 files / 9 replacements): `config/settings.py` (1), `plans/docs/param-registry-round1025.meta.md` (1), `tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3), `tools/ui_mod_acl_m4b3_status_e2e.py` (1).
- No second version identity, no release-metadata mismatch: runtime probe printed `APP_VERSION= 2.58.277`.

## Exact-delta identity proofs

| Proof | Result |
| --- | --- |
| `git diff 30ec9a024 7f916b148 -- services/source_reader.py` vs `git diff 30ec9a024 adf6a787c -- services/source_reader.py` | byte-identical patches, SHA-256 `52CE1E810B6C4A4FE4501B4A208785A62D8E7CF419B2940B0EEB83404D752ED0` (both) |
| `git diff adf6a787c 7f916b148 -- services/source_reader.py` | empty (0 lines) |
| `git diff 30ec9a024 7f916b148 -- <12 FCT-221 paths>` vs `git diff 30ec9a024 3c222128 -- <same paths>` | byte-identical patches, SHA-256 `EAD76676F704D0FC45BA0362721856547D122C5D616880BD85812E95F48B5346` (both) |
| `git diff 3c222128 7f916b148 -- <12 FCT-221 paths>` | empty (0 lines) |

The 12 FCT-221 paths checked: `services/factcheck_service.py`, `services/factcheck_planner.py`, `tests/test_factcheck_fc_r1_fix.py`, `tests/test_fc_trust_acceptance.py`, `tests/test_fc_trust_fct221_corrective.py`, `tests/test_fc_trust_relation_binding.py`, `tests/test_fc_trust_s4_reliability.py`, `tests/test_asap8_v6_p1_d10_temporal.py`, `tests/test_evol_fc_evidence_style.py`, `tests/test_fc_trust_verdict.py`, `tests/test_ur26_init_fc_payloads.py`, `plans/features/fc-trust-01/evidence/fct-221-corrective-2026-12-01/corrective.md`.

`services/source_reader.py` delta is exactly `132 7` (`git diff --numstat 30ec9a024 7f916b148`), matching the reviewed product delta.

## Changed files (base → product assembly tip)

```
1   1   config/settings.py
1   1   plans/docs/param-registry-round1025.meta.md
173 0   plans/features/fc-trust-01/evidence/fct-221-corrective-2026-12-01/corrective.md
11  0   plans/features/self-diag-01/evidence/d4b-2026-11-30/README.md
114 0   plans/features/self-diag-01/evidence/d4b-2026-11-30/binding-d4b-adf6a787c2fbc84d687830a9bd7b669d70b3b15b.md
7   0   services/factcheck_planner.py
100 19  services/factcheck_service.py
132 7   services/source_reader.py
7   1   tests/test_asap8_v6_p1_d10_temporal.py
8   1   tests/test_evol_fc_evidence_style.py
4   1   tests/test_factcheck_fc_r1_fix.py
105 15  tests/test_fc_trust_acceptance.py
370 0   tests/test_fc_trust_fct221_corrective.py
13  11  tests/test_fc_trust_relation_binding.py
6   2   tests/test_fc_trust_s4_reliability.py
19  13  tests/test_fc_trust_verdict.py
3   3   tests/test_q07_field_stats.py
337 0   tests/test_source_reader_diagnostic_egress.py
8   3   tests/test_ur26_init_fc_payloads.py
3   3   tools/ui_mod_acl_m4b2_status_e2e.py
1   1   tools/ui_mod_acl_m4b3_status_e2e.py
```

This evidence file is the only additional change in the following evidence commit.

## Combined verification (real counts)

Interpreter: project venv Python 3.12.0 (`C:\Code\Python\adminbot\.venv`), run from this worktree; `pytest -q -p no:cacheprovider`.

| Run | Result |
| --- | --- |
| Required batch as literally listed (27 `test_factcheck_*`, 15 `test_fc_trust_*` + `test_fc_backend_corrective`, `test_source_reader_diagnostic_egress`, six source-reader/identity suites = 50 files) | **19 failed, 1242 passed, 7 skipped** (81.3 s) |
| Same batch excluding the two pre-existing state-leaking files (`test_factcheck_renderer_cfg06.py`, `test_factcheck_w6_cfg06.py`; 48 files) | **1219 passed, 7 skipped** (74.2 s), exit 0 |
| `tests/test_source_reader_diagnostic_egress.py` alone | 8 passed |
| `tests/test_fc_trust_fct221_corrective.py` alone | 11 passed |
| `tests/test_fc_trust_acceptance.py` alone | 12 passed, 7 skipped (live) |
| `python -m compileall -q services config tests` | exit 0 |
| `git diff --check` | exit 0 |

## Pre-existing failure classification (not caused by either delta)

The 19 failures of the literal batch are exactly 11 `test_fc_trust_acceptance.py::test_s7_*` plus 8 `test_fc_trust_fct221_corrective.py` real-planner tests, all failing at `план обязан построиться` / `NoneType has no attribute 'claims'`.

- Root cause: `tests/test_factcheck_renderer_cfg06.py` (`TestOrchestratorW5Delivery`, line ~632) and `tests/test_factcheck_w6_cfg06.py` (`test_budget_deadline_honest_degradation`, `test_off_planner_none_and_handler_imports_clean`) mutate `settings.FACTCHECK_PIPELINE_V2_ENABLED` with `object.__setattr__` and restore it to `False` instead of the incoming value, so every later planner-dependent test in the same pytest process runs with the planner OFF.
- The same two files cause the identical 11 `test_fc_trust_acceptance.py::test_s7_*` failures at the untouched base `30ec9a024` (same interpreter, same command, base worktree): `11 failed, 37 passed, 7 skipped`, identical test IDs. Both polluter files themselves pass alone on base and on the assembly (36 passed / 6 passed), and their bytes are unchanged by both deltas.
- `tests/test_fc_trust_fct221_corrective.py` does not exist at base (it is introduced by this corrective), so it cannot be reproduced there; all 11 of its tests pass alone and in the clean 48-file batch, and its 8 combined-run failures are produced by the same unchanged leaked flag (verified: renderer + suite → 8 failed; w6 + suite → 8 failed).
- No test, product file or configuration was changed to silence this; the isolation debt is reported for a separate, scoped follow-up.

## Scope and non-claims

- No DDL/schema/migration, flag default, prompt, media, provider, quota, fallback, credentials, canonical queue/checkpoint or unrelated route changed by this assembly.
- No push, no tag, no deploy, no SSH, no production read/write, no live Telegram or external provider call.
- The assembled candidate is not reviewed as a combined delta yet: it stops for independent combined delta review before any delivery step.
