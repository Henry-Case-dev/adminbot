# Independent review: VMQ-ONTO-01 D1 assembly (2026-11-30)

## Verdict

**Approved** for assembled candidate `0259a58efde22e71a2806135e540d165e13533b6` as a documentation-only assembly of the already-absorbed D1 delta. This is not new product approval, deployment approval, or production verification.

## Identity and scope

- Checkout: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-a43b0a38`
- Candidate: `0259a58efde22e71a2806135e540d165e13533b6` (HEAD; parent `04b8486f64b98bee5fd20dd767172add2ea4e96c`)
- Baseline: `04b8486f64b98bee5fd20dd767172add2ea4e96c`; both it and approved base `1defb4e05fc3ed5cd1566b46af4eac0abd73a814` are ancestors of candidate.
- Approved original: `c92307c2e308ed610cbc2ccdc985a175d44e619c`, parent `1defb4e05fc3ed5cd1566b46af4eac0abd73a814`.
- Equivalent absorbed D1 commit: `a6f32e22a69a2b532b47bc796c4147be160882b3`, an ancestor of baseline.
- Candidate adds exactly one file over baseline: `assembly-evidence.md` (67 lines). `git diff --quiet baseline..candidate -- services tests` returned 0. No product or test delta was assembled.
- Approved delta and absorbed commit patch-id both independently compute to `e0fc0cac8a883385962caee4784c6414e7e31f4b`. The original approved commit is not an ancestor of this baseline; the equivalent absorbed commit is. The D1 test blob is identical in baseline and approved original (`ba4cb97d6f6addccd7b932b17352dafd80c8a3cd`).

## Independent checks

- `pytest tests/test_vmq_mem_slice_d.py -k "bot_origin_profile or admissible_profile or subject_material_replaces_generic" -q`: **3 passed, 40 deselected**.
- `pytest tests/test_vmq_mem07_oldrow_reservation.py tests/test_vmq_oldrow_person_delivery.py -q`: **30 passed**.
- `pytest tests/test_vmq_time09_turn_coverage.py -q`: **13 passed**; teardown warned that 8 aiosqlite connections were closed as leaked.
- `pytest tests/test_vmq_mem_slice_d.py -q`: **43 passed**.
- Source spot-check confirms the current baseline contains the D1 filter-before-replacement behavior and passes only `admissible` rows to `_rag_append_period_rows`. The independently read approved original diff is exactly the two expected files (`services/direct_chat_service.py`, `tests/test_vmq_mem_slice_d.py`); no D1 test retirement is present.
- Candidate-range file inventory contains only `plans/features/vmq-onto-01/evidence/d1-period-fill-2026-11-30-assembly/assembly-evidence.md`. No changes in `media/`, settings/flags, schema/DDL, providers, IBM/QPU or live-chat surfaces. No production, SSH, push or delivery operation was performed.

## Findings and limits

No unresolved assembly-scope defect found. Focused behavior and adjacent contracts were exercised on the exact candidate checkout; the source fix itself was already independently approved at the original candidate and was proven present in the baseline by ancestry, matching patch-id and direct source/test-blob checks. This review does not infer deployment or live behavior from assembly evidence. The TIME-09 leaked-connection warning is recorded; no test failed.

## Artifact identity

SHA256 of `assembly-evidence.md`: `33FE18F685610CC5A51C53179DEF7C001942535F828CB189B6D1AE8B2CC2CF61`
