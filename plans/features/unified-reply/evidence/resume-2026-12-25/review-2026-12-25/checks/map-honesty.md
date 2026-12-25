# Unified-reply requirements map honesty check

Map: `plans/features/unified-reply/requirements-map.json` at HEAD
`d3b90fbf...`; compared to base `58faeb54c...` and bundle copy
(`requirements-map.json` identical to worktree).

## Counts (no inflation)

- Required items (`disposition=required`): **163** -> **157 VERIFIED / 6 PENDING**
  (base: 108 VERIFIED / 55 PENDING). Exactly 49 rows moved PENDING->VERIFIED.
- Context items: 43 PENDING (unchanged outside scope). Total `items` 206.
- Remaining PENDING required (6), reasons honest:
  `UR-17.2`, `UR-17.4`, `UR-17.6` (need live/preprod model observation; scenario
  phrases absent from 04.11 persistent history), `UR-ACC-B2` (preprod >=95%
  metric not run), `UR-ACC-D6` (source dialog.txt absent; de-identified window
  only), `UR-ACC-E9` (live_required/postdeploy; deploy prohibited in this worktree).
- `additional_requirements` byte-equivalent to base: 139 items = 46 VERIFIED +
  93 PENDING (52 required PENDING + 40 context + 1 user_excluded) — untouched.

## Evidence links (SHA-256)

- All 49 moved rows have 1-4 evidence entries (2:24, 3:18, 1:4, 4:3; 118 entries
  total), every entry has `candidate_commit=720ad5d44`, artifact path exists in
  worktree, and SHA-256 matches current file (0 missing, 0 mismatch).
- All changed rows (55 incl. 6 pending) evidence: 123 entries / 35 unique paths;
  0 missing, 0 bad hash, 0 missing SHA. Types: test 95, report 12, ui 11.
- Sample/spot checks: moved rows reference real test cases (`TestUrRes01...`,
  `TestLiveDirectToolPhase`, `TestCatalogHonesty`, `TestTimeSurface`,
  `TestPerChatTimezones`, new `test_retrieval_dedup...`, etc.) and candidate-bound
  UI report; files exist and full suite passes.
- Pending rows: `UR-ACC-B2`/`UR-ACC-D6` test-evidence entries refreshed
  hash/commit to `720ad5d44`; rows remain PENDING with updated honest reasons.
  Existing report link in those pending rows still `7edcb2b4` (pre-existing).

## Observations (minor / pre-existing)

- Top-level map `candidate_commit` remains `"5d8c8598"` and `deployed_commit=""`
  (unchanged from base), while per-row new evidence is bound to `720ad5d44` and
  README states HEAD/candidate commit. Metadata mismatch worth Reviewer attention.
- Pre-existing VERIFIED rows (outside 49): 122 of 317 evidence entries have
  SHA-256 mismatch vs current files; identical 122 mismatches already exist at
  base (candidate introduced 0 new stale hashes). Not caused by this candidate.
- Minor wording: UR-30.5 observation lists `test_missed_slot_expired`; actual
  test function is `test_expired_slot_skipped_once_with_reason` (uses
  `reason_code="missed_slot_expired"`); a few observations mention test names
  from sibling files (e.g. `test_no_second_summary_timezone_setting`,
  `test_live_l1_uses_selection_not_legacy_allocators`); properties are tested
  and pass. No inflation.

Detail: `map-spotcheck.txt`. No ship/fix verdict.
