# UR-B tool/evidence fix - независимое ревью 462cf1b22 / 33d6b0974

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UR-B tool/evidence minimal fix",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "code": "462cf1b22d492c771785a0c0f3d4422ff20f3eef",
  "code_parent": "ef6b190892a3b81636edfd142a7ffc64b60ba15f",
  "initial_code": "85cc4e7c1b51222e6b0f19328766bc4107ae0a25",
  "evidence": "33d6b0974b87823721ad7f8419724f4d379032c1",
  "base": "1e9168ea8edfa81d5d8fc03fb9c9bdf4106af738",
  "scope": {
    "product_files": ["services/direct_execution.py"],
    "tests": ["tests/test_unified_reply_ur_b_search_first.py"],
    "evidence": ["plans/features/unified-reply/evidence/ur-b/fix-2026-11-23/README.md"],
    "other_product_files": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "direct_diff": "+65/-0",
    "test_diff": "+127/-0",
    "combined_product_test_insertions": 192
  },
  "tool_evidence": {
    "one_structure": true,
    "tool_events_fields": ["round", "tool", "status", "error_code", "error_type", "duplicate", "attempt", "duration_ms", "out_chars", "truncated", "metered"],
    "raw_data_args_urls_snippets": false,
    "sources_source_ids_tool_trace_preserved": true,
    "trace_fields_unchanged": true,
    "direct_and_initiative_shared": true,
    "no_prompt_weakening": true
  },
  "no_growth": {
    "growth_condition": "non-duplicate, status == ok, out_chars > 0",
    "empty_error_duplicate_stop": true,
    "step_skipped": true,
    "existing_cycle_max_steps_limits_unchanged": true,
    "real_ok_event_counts": true,
    "no_infinite_loop_test": true
  },
  "tests": {
    "ur_b_search_first": "60 passed",
    "asap8_direct_d04": "35 passed",
    "live_wiring_evol_no_topic_review_fixes": "200 passed",
    "turn_d_writer_speech": "52 passed",
    "asap7_direct_l1": "37 passed",
    "ur_f_inspector_step2": "19 passed",
    "new_ur_b": 7,
    "py_compile": 0,
    "diff_check": 0,
    "red": "builder probe before fix: empty-result adaptive did not stop >120 s; new test/one dispatch covers post-fix",
    "warnings": "15 leaked aiosqlite connections in inspector run; hygiene, not failure"
  },
  "rows": {
    "UR-03.1": "PARTIAL",
    "UR-07.3": "PARTIAL",
    "UR-BAN-02": "PARTIAL",
    "UR-06.5": "PARTIAL",
    "UR-17.7": "PARTIAL / RFL",
    "UR-17.8": "PARTIAL / RFL",
    "UR-08.2": "PARTIAL / RFL"
  },
  "pm_bind_increment": true,
  "rows_verified": false,
  "whole_ur_b": false,
  "nonblocking_findings": [
    {"id": "UR-B-NB-01", "severity": "Low", "status": "OPEN_NONBLOCKING", "where": "no-growth projection", "expected": "evidence growth is more than out_chars>0", "actual": "counts any non-duplicate ok out_chars>0, even if source_ids are empty; sources are carried separately", "disposition": "follow-up if a text-only ok tool is considered non-evidence"},
    {"id": "UR-B-NB-02", "severity": "Info", "status": "OPEN_NONBLOCKING", "where": "UR-06.5 test", "expected": "live observer tick no search", "actual": "static source-token test; live tick remains RFL", "disposition": "preprod observation"},
    {"id": "UR-B-NB-03", "severity": "Info", "status": "OPEN_NONBLOCKING", "where": "provider health", "expected": "pre-planning live provider health", "actual": "existing ToolStateSnapshot capability state; live rate-limit checked at execution; architecture decision if a pre-planning probe is required", "disposition": "row PARTIAL/decision"},
    {"id": "UR-B-NB-04", "severity": "Low", "status": "OPEN_NONBLOCKING", "where": "test run", "expected": "clean test process", "actual": "15 leaked aiosqlite connections warning", "disposition": "test hygiene"}
  ],
  "rfl": [
    "UR-17.7/UR-17.8 need real agent-run live/preprod dialogue turns",
    "UR-08.2 needs owner-approved labeled set and real provider run (100%/95% coverage, privacy, no false claims)",
    "UR-06.5 live observer tick remains preprod observation",
    "UR-03.1 provider-health pre-planning is an architecture/product decision; current state remains capability snapshot + execution-time rate limit",
    "no deploy/SSH/LLM; no production trace; no owner QA; no new gate; no threshold/prompt weakening"
  ],
  "next_action": "PM may bind the UR-B increment evidence (code/tests); rows remain PARTIAL; no VERIFIED and no whole UR-B. F1/F2/F5 from UR-A remain outside this slice."
}
```
## 1. Scope / lineage

- Base `1e9168ea8` is ancestor of the code branch. Final code `462cf1b22` is a corrective on `85cc4e7c1`; evidence `33d6b0974` is docs-only on top.
- Product/test diff base->final: `services/direct_execution.py` +65/-0 and `tests/test_unified_reply_ur_b_search_first.py` +127/-0. The combined 192 insertions are product+test; the prompt's `direct_execution.py +192` is not literal. No other product, DDL/ACL/UI/embedding, or map/progress.
- No UR-A F3/F4 rewrite: base already carries those; this diff is tool/evidence only.

## 2. ToolEvidence / trace

- `ToolEvidence.tool_events` is one additive field; `_tool_events_from` projects only `round/tool/status/error_code/error_type/duplicate/attempt/duration_ms/out_chars/truncated/metered`; raw `data`, args, URLs, snippets are dropped.
- `sources`, `source_ids`, `tool_trace`, all `search_*`/published fields remain; `trace_fields()` is unchanged and R17-safe. Both direct and initiative use the same `run_tool_phase`/`_tool_evidence_from`.
- `_has_evidence_growth` is used in `run_adaptive_chain` after the denied check; it stops with `step_skipped` if the step has no non-duplicate `status=ok` event with `out_chars>0`. Existing cycle/max-steps/metered/limits are unchanged.

## 3. Tests / rows / RFL

- `test_unified_reply_ur_b_search_first.py` 60 passed (7 new); `asap8_v6_wc_direct_d04` 35; live/evol/no-topic/review 200; turn/d/e 52; asap7 direct 37; ur-f inspector 19. `py_compile`/`git diff --check` 0; 15 leaked aiosqlite connections in inspector is hygiene, not failure.
- Builder pre-fix probe: empty-result adaptive did not stop in >120 s; post-fix test asserts one dispatch/one orchestrator and `step_skipped`.
- Rows: all seven UR-B rows **PARTIAL**; no VERIFIED. UR-17.7/17.8/08.2 live/preprod RFL; UR-06.5 static observer source plus live tick RFL; UR-03.1 pre-planning provider health remains an architecture decision; UR-07.3/UR-BAN-02 code/test partial.
- Nonblocking: no-growth proxy is `out_chars>0`, not source_ids; test hygiene. No new gate, threshold or prompt weakening.