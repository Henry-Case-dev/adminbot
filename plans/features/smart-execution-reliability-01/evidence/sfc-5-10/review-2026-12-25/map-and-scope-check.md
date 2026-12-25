# SFC-5-10 scope and map check — 2026-12-25

Candidate worktree read-only: `/scratch/worktrees/b09e23f3a1543f6e/smart-exec-resume-2026-12-25-7282869d6023-5e5739dd`
HEAD `83315c3a274ce13f60e9b06c3b6abd6eedfebf10`; base `58faeb54c26427776b8c2d4135cf98453d986b98`. Worktree clean.

## Scope / identity

`git diff --name-only base..83315c3a` → only 9 paths:
5 new files under `plans/features/smart-execution-reliability-01/evidence/sfc-5-10/` plus 4 `requirements-map*.json` files. Zero product/test/config changes; `scope.txt` saved.

## Map verification

- Canonical workspace maps (`/workspace/adminbot/plans/features/smart-execution-reliability-01/`) are byte-identical to candidate worktree for 3 of 4 maps; `requirements-map-fc-amendment.json` differs in exactly **2 rows**: `MAN-SFC-5-10-562` and `MAN-SFC-5-10-564`, both `READY_FOR_LIVE → VERIFIED`, each with 3 appended evidence items (production + 2 tests). No other row/status/evidence changed (checked all 776 FC records).
- FC amendment counts: **705 required records, all 705 VERIFIED; unique req_id 87/87 VERIFIED**; 71 context/duplicate records remain PENDING. No other rows inflated.
- Both SFC-5-10 rows have `status=VERIFIED`, `disposition=required`, acceptance text, and evidence entries including:
  - production `ab2b59349` effective config (`production-effective-config-2026-12-25.md`, sha256 matches file);
  - test `ab2b59349` real-path simulation (`real-path-simulation-2026-12-25.md`, sha256 matches);
  - test probe output (`real_path_probe_output.json`, sha256 matches);
  - binding artifact `sfc-5-10/binding-2026-12-25-258389.md` (sha256 matches).
- Binding metadata `binding_2026_12_25_sfc510_258389`: release 2.58.389, deployed_commit `ab2b593493f696f68d4428effcf4dc09876a016c`, code candidate `0e4a144db476a1535ae3a2b79a7cce30354ad866`, honest scope/live limit note, no whole-epic DONE claim. All 5 bundle evidence file hashes match.
- Honest note in binding/docs that production saved values equal new defaults (materialized 2026-11-27), so no distinct old numeric saved budget exists in production; old-budget OFF transition is isolated real-storage simulation. Matches independent production read and probe.

## Minor observation / limit

- Older-wave evidence paths referenced by the pre-existing parts of the two map rows (e.g. `review-s14-80c83d24.md`, `fc-resources/binding-s14-80c83d24.md`, postdeploy live files) are not present in this worktree/canonical workspace tree (same absence in the workspace map before candidate), so their hashes were not re-verified; this is pre-existing map content, not introduced by this evidence-only candidate. All new SFC-5-10 artifacts exist and hash-match.
