# VMQ-MEM-RC6a (C2 persona-card metadata/alias; E1 excluded) - независимое ревью 2982fd7d

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "VMQ-MEM-RC6a (C2 persona-card metadata/alias; E1 excluded)",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "2982fd7dc860cc4966549996168c16b10924ae21",
  "base": "4828f30a9b1dfb98771f0e8de20c07ae5f2ded95",
  "candidate_tree": "b975b9092123956950c731526d4aef867f3dbf91",
  "base_tree": "53b9286a620db4fada5c6c2942606a78327a7cd9",
  "contract": "08851280ecf189a4ac90cb81048f0747ca9c9611",
  "diff_hash": "bccda6691b4cbfafc21ea356d8707ea824a4847b",
  "scope": {
    "product_files": ["services/database.py", "services/mca_retrieval_context.py"],
    "tests": ["tests/test_vmq_mem_rc6a_persona_card.py"],
    "other_product_files": 0,
    "new_store": false,
    "ddl": 0,
    "backfill": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "e1_threshold_changed": false,
    "map_or_progress_touched": false
  },
  "card": {
    "facts_order_preserved": true,
    "facts_meta_fields": ["fact", "message_timestamp", "created_at", "source_ref_id", "tg_message_id"],
    "facts_meta_order_matches_facts": true,
    "source_ref_id": "existing subject_ref_id; no invented source",
    "legacy_timestamp_null": "honest; no fake year",
    "exact_name_preserved": true,
    "alias_links_extended": true,
    "alias_cap": 8,
    "no_over_broad_alias_observed": true
  },
  "snapshot": {
    "sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
    "exact": {"facts": 7, "facts_meta": 7, "order": true, "years": {"2026": 7}, "source_refs": 7, "tg_sources": 6, "links": 0},
    "alias": {"facts": 7, "facts_meta": 7, "order": true, "years": {"2026": 7}, "source_refs": 7, "tg_sources": 6, "links": 20},
    "exact_zero_reason": "snapshot has no exact user node 'Леха'; exact-node fixture test covers exact-name path",
    "probe_reproduced": true
  },
  "relations": {
    "signature": "getter(..., user_id=..., alias_names=...) with TypeError fallback",
    "alias_passthrough": true,
    "exact_name_still_present": true,
    "current_state_unaffected": true,
    "e1_threshold": 2
  },
  "tests": {
    "focused": "3 passed",
    "affected": "728 passed",
    "py_compile": 0,
    "diff_check": 0,
    "red": "base 4828f30a9: all 3 new semantic tests fail (facts_meta absent, alias kw/links absent, relations empty)",
    "green": "candidate: 3 focused passed; exact/alias metadata/links and relations projection pass",
    "warnings": "7 leaked aiosqlite connections warning; not a test failure"
  },
  "rows": {
    "VMQ-MEM-02": "REVIEW",
    "VMQ-MEM-03": "REVIEW",
    "VMQ-MEM-04": "REVIEW"
  },
  "rc6a_closed": true,
  "rc6a_bindable": true,
  "rc6a_bound": false,
  "c2_evidence": true,
  "e1_deferred": true,
  "rc5b_existing_data_separate": true,
  "b_closure": false,
  "d_closure": false,
  "whole_vmq_verified": false,
  "nonblocking_findings": [
    {
      "id": "RC6a-NB-01",
      "severity": "Info",
      "status": "OPEN_NONBLOCKING",
      "where": "contract test path",
      "expected": "tests/test_vmq_mem_rc6_persona_card.py",
      "actual": "tests/test_vmq_mem_rc6a_persona_card.py; equivalent coverage",
      "disposition": "PM mapping/naming follow-up; not a product blocker"
    },
    {
      "id": "RC6a-NB-02",
      "severity": "Info",
      "status": "OPEN_NONBLOCKING",
      "where": "DirectChatService.get_persona_card call",
      "expected": "alias benefit for the user-visible card",
      "actual": "call still passes only canon name; alias path is covered by _relations_projection and explicit alias_names; direct-chat card alias benefit depends on canon resolver",
      "disposition": "integration follow-up; not a release blocker"
    },
    {
      "id": "RC6a-NB-03",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "test suite",
      "expected": "clean test process",
      "actual": "7 leaked aiosqlite connections warning; 728 passed",
      "disposition": "test hygiene backlog"
    }
  ],
  "rfl": [
    "RC5b existing 598/6810 world rows remain a separate data/read-path decision; no rewrite/backfill",
    "E1 subject-threshold excluded; PERIOD_MIN_SHARED_STEMS=2 unchanged",
    "alias_names are caller-provided names; no alias table/store/DDL; cap 8",
    "exact snapshot has no exact user node 'Леха', so 0 links are measurement-consistent; exact fixture test covers exact-name path",
    "facts_meta.source_ref_id is the existing subject_ref_id, not a new fact-source column",
    "card years from created_at/message_timestamp; legacy NULL honest",
    "vector/L1/Writer/Telegram and live production not observed",
    "snapshot 2.58.225 < deployed 2.58.238"
  ],
  "next_action": "PM may bind RC6a as C2 increment evidence; VMQ-MEM-02/03/04 remain REVIEW; E1 deferred; RC5b separate; no VERIFIED, no whole-VMQ. Reviewer does not edit map."
}
```
## 1. Scope / lineage

- Candidate `2982fd7dc860cc4966549996168c16b10924ae21` (tree `b975b9092123956950c731526d4aef867f3dbf91`), base `4828f30a9b1dfb98771f0e8de20c07ae5f2ded95` (RC5a approved, tree `53b9286a620db4fada5c6c2942606a78327a7cd9`), branch `fix/vmq-mem-rc6a`.
- Product diff: `services/database.py` +34/-8, `services/mca_retrieval_context.py` +22/-4; test +108; evidence. No other product files, no new store/DDL/backfill, no E1/threshold change, no map/progress/workflow.
- `candidate.diff` added/deleted line multisets match actual product/test diff (164/12; three-file product/test set). Candidate worktree clean.

## 2. Card / alias behavior

- `get_persona_card` keeps `facts` as the same string list in the same `weight DESC, created_at DESC` order. Parallel `facts_meta` uses the same row order and carries `fact`, `message_timestamp`, `created_at`, `subject_ref_id`, `tg_message_id`.
- `source_ref_id` is the existing stable `subject_ref_id`; no new column or invented source. Legacy `message_timestamp=NULL` remains NULL; consumers can honestly fall back or show unknown year.
- `alias_names` is an additive bounded list (exact name first; up to 8); the links SQL matches user nodes by exact name or aliases, preserving exact-name behavior and extending alias links. No alias table/store/DDL.
- `_relations_projection` passes `query` + `request.subject_names` as alias names, with a compatibility `TypeError` fallback to the old signature. Exact name remains in the list; alias-only nodes are reachable. E1 threshold is untouched.
- Snapshot: exact `Леха` 7 facts/meta, 2026, 7 subject_refs, 6 tg, 0 links (no exact user node in snapshot); alias `леха вдовин` 7 facts/meta, 2026, 7 refs, 6 tg, **20 links**. Probe re-run matches committed `rc6a-snapshot.json` exactly.
- Fixture tests cover exact node links, alias extension, facts order/meta, and relations alias pass-through. No over-broad alias observed; alias list is caller-provided and bounded.
## 3. Tests / RED-GREEN

- Focused: 3 passed; affected: 728 passed; 7 leaked aiosqlite connections warning (hygiene, not failure).
- py_compile exit 0; git diff --check exit 0.
- Base 4828f30a9 RED independently reproduced: all 3 new tests fail (facts_meta absent; alias kw/links absent; relations empty).
- Candidate GREEN: exact/alias metadata and links, relations alias pass-through; snapshot probe exact match; E1 threshold 2 unchanged.
## 4. Evidence hashes

| File | Size | sha256 |
|---|---:|---|
| services/database.py | 787907 | 25fee2e424f121ed9e741eeee1abf45630a7574b5f2381a76c0a2cc9888581a0 |
| services/mca_retrieval_context.py | 226958 | 4571539765b5e0bc744676c3a7e1606e893196ccef0482de928c089bbd92f9c9 |
| tests/test_vmq_mem_rc6a_persona_card.py | 4240 | 5335f740e72d3c25567003f85f8e88faffdfb8a72c4e1db3a8ae75ff83a6d2d4 |
| evidence/.../implementation.md | 4926 | 7e3cdeea91ef2c789f977c110c4f7f68fb8459338fcefe40a77fe6ae98ff7a96 |
| evidence/.../rc6a_probe.py | 3387 | dd5c7cd3695f64774e7b523631582d546306790a3d53c968c9834fc2d6932172 |
| evidence/.../rc6a-snapshot.json | 1657 | a376a7919467d96e11e8c0619bc18ac2bfcf4d25446b519044b6884441cf9232 |
| evidence/.../tests.txt | 1281 | 7818ae2db78aeb4016c92b14cf65afc2023b3042e0a8e589b2d39cee10b36885 |
| evidence/.../candidate.diff | 9389 | cb6a543670dc167fd2234f2a487fd082fcaf61fd82bf484d1c52549201572ef7 |

- R1 diff hash bccda6691b4cbfafc21ea356d8707ea824a4847b; candidate tree b975b9092123956950c731526d4aef867f3dbf91; base tree 53b9286a620db4fada5c6c2942606a78327a7cd9.
## 5. Verdict / bind / RFL

- Verdict: APPROVED_FOR_RELEASE_PREPARATION. RC6a read-path C2 increment is correct; no blocker found.
- RC6a bindable as increment evidence (rc6a_closed=true, rc6a_bindable=true, rc6a_bound=false). PM may bind; VMQ-MEM-02/03/04 remain REVIEW; E1 deferred; RC5b separate.
- RFL: existing 598/6810 world rows are not rewritten; C card years/links remain RC6a evidence, no E1 threshold/card claim beyond C2; alias_names are caller-provided and capped at 8; no alias store/DDL; exact snapshot has no exact user node so 0 links is measurement-consistent (fixture covers exact node); facts_meta.source_ref_id is existing subject_ref_id, not a new source column; years use created_at/message_timestamp, legacy NULL honest; vector/L1/Writer/Telegram and live production not observed; snapshot 2.58.225 < deployed 2.58.238.