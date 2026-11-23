# VMQ-MEM-RC7 (B2 narrowed) + evidence hygiene - независимое ревью 7ded3e68a

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "VMQ-MEM-RC7 (B2 narrowed) + evidence hygiene",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "7ded3e68a0c4389349c59e22318d3f88d13d32e2",
  "product_commit": "bc96e934b9112377b47b3dee0301114a397c8dfc",
  "base": "2982fd7dc860cc4966549996168c16b10924ae21",
  "candidate_tree": "8964b4b1d11c3afc0235edbd2bdcad16d5c3ed6d",
  "base_tree": "b975b9092123956950c731526d4aef867f3dbf91",
  "contract": "08851280ecf189a4ac90cb81048f0747ca9c9611",
  "diff_hash": "4d6f423fc89abc88dc77c01e92c9edf2c8103f49",
  "scope": {
    "product_files": ["services/mca_episodes.py", "services/direct_chat_service.py"],
    "tests": ["tests/test_vmq_mem_rc7_story_bridge.py"],
    "other_product_files": 0,
    "new_store": false,
    "ddl": 0,
    "mapping_or_backfill": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "e1_threshold_changed": false,
    "rc1_5a_rewrite": false,
    "map_or_progress_touched": false
  },
  "bridge": {
    "source": "existing mca_story_episode_links -> mca_episodes.message_keys_json -> valid smart_messages",
    "canonical_refs": ["tg:<id>", "msg:<db_id>"],
    "invented_anchors": false,
    "absent_story_empty": true,
    "legacy_5_16_fake": false,
    "per_story_max": 2,
    "total_limit": 8,
    "story_ids_limit": 16,
    "main_retrieval_changed": false,
    "separate_bounded_leg": true,
    "read_only": true
  },
  "snapshot": {
    "sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
    "stories": 212,
    "episode_links": 212,
    "episodes_with_keys": 212,
    "sample_stories": 16,
    "stories_with_anchors": 5,
    "anchors_total": 8,
    "anchor_tg": 0,
    "anchor_msg": 8,
    "per_story_max": 2,
    "absent_story_anchors": false,
    "legacy_links": 0,
    "snapshot_unchanged": true,
    "probe_reproduced": true
  },
  "hygiene": {
    "head": "7ded3e68a0c4389349c59e22318d3f88d13d32e2",
    "product_commit": "bc96e934b9112377b47b3dee0301114a397c8dfc",
    "remote_equals_head": true,
    "hygiene_files": 11,
    "json_semantic_equal": true,
    "text_only_eol_trailing_ws": true,
    "product_test_diff_product_to_head": 0,
    "product_test_diff_base_to_head": "only RC7 three files",
    "rc1_evidence_absent": true,
    "foreign_import": false
  },
  "tests": {
    "focused": "5 passed",
    "builder_adversarial": "681 passed",
    "independent_broad": "803 collected; 801 passed; 2 failures reproduce on base 2982 (not RC7)",
    "preexisting": "test_nostalgia_w2 4 failures on candidate and base 2982; test_vmq_mem_slice_b quota and test_mca16 deep-sleep also fail on candidate and base 2982",
    "py_compile": 0,
    "diff_check": 0,
    "probe": "exact match with committed rc7-snapshot.json",
    "red": "base 2982 lacks story_message_anchors/bridge; new tests fail; red.txt with helper present shows direct_chat bridge failure",
    "warnings": "7 leaked aiosqlite connections warning in affected runs; not a test failure"
  },
  "rows": {
    "VMQ-MEM-02": "REVIEW",
    "VMQ-MEM-03": "REVIEW",
    "VMQ-MEM-04": "REVIEW"
  },
  "rc7_closed": true,
  "rc7_bindable": true,
  "rc7_bound": false,
  "b_row": "REVIEW",
  "b_closure": false,
  "d_closure": false,
  "whole_vmq_verified": false,
  "nonblocking_findings": [
    {
      "id": "RC7-NB-01",
      "severity": "Info",
      "status": "OPEN_NONBLOCKING",
      "where": "contract test path",
      "expected": "tests/test_vmq_mem_rc7_episode_bridge.py",
      "actual": "tests/test_vmq_mem_rc7_story_bridge.py; equivalent coverage",
      "disposition": "PM mapping/naming follow-up"
    },
    {
      "id": "RC7-NB-02",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "pre-existing test set",
      "expected": "clean adversarial set",
      "actual": "test_nostalgia_w2 4 failures and 2 additional failures are base-identical on 2982; excluded from 681",
      "disposition": "backlog outside RC7; not a release blocker"
    },
    {
      "id": "RC7-NB-03",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "mca_episodes.story_message_anchors query",
      "expected": "strict query-level bound",
      "actual": "reads all link rows for up to 32 story ids before applying per-story/global caps; snapshot has 212 links and no latency regression measured",
      "disposition": "performance follow-up/RFL"
    },
    {
      "id": "RC7-NB-04",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "test suite",
      "expected": "clean process",
      "actual": "7 leaked aiosqlite connections warning",
      "disposition": "test hygiene backlog"
    }
  ],
  "rfl": [
    "legacy 5-16 mapping/message-refs remains RFL-7; no mca_story_legacy_links and no backfill",
    "B row remains REVIEW; no B/D closure and no whole-VMQ",
    "bridge is existing-links-only; absent/legacy stories stay empty; no invented anchor",
    "main retrieval exact/lexical composition unchanged; bridge is a separate bounded leg",
    "per-story max 2, global 8, story_ids 16; query reads all link rows before cap (snapshot 212)",
    "E1 subject-threshold untouched; canonical tg/msg only",
    "vector/L1/Writer/Telegram and live production not observed; snapshot 2.58.225 < deployed 2.58.238",
    "pre-existing nostalgia/slice_b/mca16 failures are base-identical and outside RC7"
  ],
  "release_decision": "RC7 is bindable as an increment; no release/VERIFIED claim in this review. PM/release decision after binding; legacy RFL-7 remains.",
  "next_action": "PM may bind RC7 as increment evidence; VMQ-MEM-02/03/04 remain REVIEW; no VERIFIED, no B/D closure, no whole-VMQ. Reviewer does not edit map."
}
```
## 1. Scope / lineage

- Candidate HEAD 7ded3e68a0c4389349c59e22318d3f88d13d32e2 (tree 8964b4b1d11c3afc0235edbd2bdcad16d5c3ed6d), product commit bc96e934b9112377b47b3dee0301114a397c8dfc, base 2982fd7dc860cc4966549996168c16b10924ae21.
- Product diff: services/mca_episodes.py +68, services/direct_chat_service.py +55, test +179, evidence. No other product, no DDL/mapping/backfill/store, no E1/subject-threshold change, no map/progress/workflow.
- HEAD 7ded3e68a is a hygiene commit: 11 evidence docs only. Product/test diff bc96..HEAD empty; remote equals HEAD; no rc1 evidence in this lineage.
## 2. Bridge behavior

- story_message_anchors reads existing mca_story_episode_links -> mca_episodes.message_keys_json -> validates each key against smart_messages; returns canonical tg:<id>/msg:<id> only.
- Missing keys skipped; stories without links/keys return empty; legacy lore 5-16 empty; no mca_story_legacy_links, no invented anchor, no mapping/backfill.
- _build_old_episodes adds the separate bounded story leg after unchanged exact/lexical main candidates; anchors enter existing _add_anchor/episode span path. Main result order/composition unchanged.
- Snapshot read-only: 212 stories, 212 links, 212 episodes with keys; sample 16 -> 5 with anchors, 8 anchors, per-story max 2; absent story empty; legacy links 0; sha256 before/after same.
- Independent chat:db key check returns msg:<db_id>; canonical msg path is supported.
## 3. Tests / hygiene checks

- Focused RC7: 5 passed. Builder adversarial evidence: 681 passed.
- Independent broad set: 803 collected, 801 passed, 2 failures reproduce identically on base 2982 (test_vmq_mem_slice_b quota and test_mca16 deep-sleep); not RC7. test_nostalgia_w2 also has 4 failures on candidate and base 2982 (22 passed); not RC7.
- py_compile exit 0; git diff --check 2982..HEAD exit 0; snapshot probe matches committed JSON exactly.
- Base 2982 lacks story_message_anchors/bridge, so the new test file fails at import; red.txt shows the direct_chat bridge RED with helper present (1 failed, 4 passed). Candidate GREEN 5/5.
- Hygiene: 11 evidence files; all JSON semantically equal; all text equal after CRLF/trailing-whitespace normalization; product/test diff product->HEAD empty; candidate.diff 302 added / 0 removed and matches actual three-file product/test diff; rc1 absent; remote=HEAD.
## 4. Evidence hashes

| File | Size | sha256 |
|---|---:|---|
| services/mca_episodes.py | 164166 | 208f5d77655d079b428ef0d754126f965caf67007fb8a2d4f5ced1e70c3e5137 |
| services/direct_chat_service.py | 1192785 | 4503cb365cb0463c03d322955391c1fa30726b6b3169aa81d4d94ccde6b3303d |
| tests/test_vmq_mem_rc7_story_bridge.py | 7370 | 1763709b24f2020609ce19f34d0245e685848ce4ff89297df352c802e78c0640 |
| evidence/.../implementation.md | 5784 | 10d419e8edc4c257141392d51d307eb2eec2e632e306af59e76467ecc7a5509f |
| evidence/.../rc7_probe.py | 4084 | 0704b14c31e3b13081c0e7cee05c4751c736085d6ef502983f355bb95e9d133e |
| evidence/.../rc7-snapshot.json | 909 | 6e3440035f2d1b98a9c46f98f7dd1c747fc15054c25a3a0ac422dcf22e90284b |
| evidence/.../red.txt | 2259 | 0826b0426c64444e8fa79a89c59926bc3166ecaa778ff5d9fea7a8ff7d1cfafa |
| evidence/.../tests.txt | 1203 | 498051ed7df16a63f0b957e8fa9ed411c277c89b54a7a26d6efc4cfe03dbf1de |
| evidence/.../candidate.diff | 14312 | 7fa8867fde78f3e55dd363519355cf1996748515e7131d403f243d755c7bb9cc |

- Diff hash 4d6f423fc89abc88dc77c01e92c9edf2c8103f49; candidate tree 8964b4b1d11c3afc0235edbd2bdcad16d5c3ed6d; base tree b975b9092123956950c731526d4aef867f3dbf91.
## 5. Verdict / bind / release / RFL

- Verdict: APPROVED_FOR_RELEASE_PREPARATION. RC7 narrowed bridge is correct; no blocking finding.
- RC7 bindable as increment evidence (rc7_closed=true, rc7_bindable=true, rc7_bound=false). PM may bind; B row remains REVIEW; VMQ-MEM-02/03/04 remain REVIEW; no VERIFIED, no B/D closure, no whole-VMQ.
- Release: no release/VERIFIED claim in this review; PM/release decision after binding. Legacy 5-16 RFL-7 remains and is not fabricated.
- RFL: legacy 5-16 mapping/message-refs no table/backfill; bridge existing-links-only; absent/legacy empty; main exact/lexical unchanged; per-story 2/global 8/story_ids 16; query reads all link rows before cap (snapshot 212, latency not measured); E1 untouched; vector/L1/Writer/Telegram and live production not observed; snapshot 2.58.225 < deployed 2.58.238; pre-existing nostalgia/slice_b/mca16 failures base-identical and outside RC7.