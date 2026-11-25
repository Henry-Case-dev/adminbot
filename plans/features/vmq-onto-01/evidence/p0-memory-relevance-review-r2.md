# P0 memory-relevance (lane B) - independent review r2 (F1/F2 corrective)

Reviewer session: `ses_dedb91aa3ffeXDm00hkcwnee3D` (independent; no product/test/evidence edits;
only this review artifact was written; the four mutations were reverted exactly).

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": "351c298c709347d929eaec576530c99b0ccf2870",
  "candidate_code_commit": "8334291c6",
  "previous_tip": "f9d3cc72b94354b0c41da404ec56d9daf3f1d172",
  "base": "e3467ccb787709650af3f493a88861e60ac51684",
  "rows_assessed": {
    "P0M-REL-01": "FAIL",
    "P0M-TIME-01": "PASS_WITH_LIMITATION",
    "P0M-DIAG-01": "PASS_WITH_LIMITATION",
    "MEM-REL-IDENTITY": "PASS_UNCHANGED",
    "MEM-REL-TIME": "PASS",
    "MEM-REL-ROLE": "PASS",
    "MEM-REL-SUBJECT": "PASS_UNCHANGED",
    "MEM-COMPOSER-TYPED": "PASS_UNCHANGED",
    "MEM-ANTI-FIRST-N": "PASS_UNCHANGED",
    "MEM-NO-GLOBAL-CAPS": "PASS",
    "RC-CF-WHO": "PARTIAL",
    "RC-SHARED-ROLES": "PASS"
  },
  "findings": {
    "blocking": ["P0M-R2-F3"],
    "resolved": ["P0M-R1-F1"],
    "partially_resolved": ["P0M-R1-F2"]
  },
  "f1_closure": {
    "status": "RESOLVED",
    "real_archive": "local_database_2026-09-04_history.db, chat -1002661910336",
    "chat_rows_2025": 810831,
    "first_240_rows_of_2025_span": "2025-01-01T00:11Z..2025-01-01T07:52Z (13 distinct users)",
    "authors_measured": {
      "147734047": {"year_rows": 39324, "in_first_240": 0},
      "940033697": {"year_rows": 31169, "in_first_240": 0},
      "138811255": {"year_rows": 110187, "in_first_240": 0}
    },
    "old_path_author_rows": 0,
    "new_read_rows_limit120": 24,
    "new_retrieve": "12/12 author-original candidates, years [2025], channels [author_window] (plus lexical for 940033697)"
  },
  "f2_closure": {
    "status": "PARTIAL - period reaches production, plan author does not reach retrieve when the pre-plan block has no facts",
    "live_leg": "period_fill=True reaches rc.retrieve (independent spy, 1 call)",
    "plan_author_facts_empty": "0 retrieve calls, block unchanged, other author's lexical text stays",
    "plan_author_facts_present_slot": "author (147734047,) + period_fill True reach retrieve; <Memory_Originals> with the author's text",
    "recipient_plan": "author_entity_ids=() on every call - role rule holds"
  },
  "root_cause_f3": "services/direct_chat_service.py:18249/18362/18366/18368 - the facts-empty early returns of _build_rag_block return the bare <Memory_Originals> text without the <RAG_Memory> wrapper; _apply_plan_memory_scope (18526-18532) replaces only a block whose str startswith('<RAG_Memory>') and returns unchanged otherwise, so the plan author/period never reach retrieve exactly in the zero-facts case the layer exists for.",
  "tests": {
    "candidate_new_suite": "10 passed (tests/test_p0_memory_relevance_r1.py)",
    "candidate_legacy_suite": "11 passed (tests/test_p0_memory_relevance.py)",
    "previous_tip_red": "9 failed / 1 passed (new test file against f9d3cc72b product code) - reproduced",
    "base_red": "same 4 failures on candidate and on previous-tip code (see base_red)",
    "regression_groups_reused": "not re-run (r1 evidence applies; diff does not touch those seams)"
  },
  "base_red": [
    "test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year",
    "test_memory_quality_contract_07.py::test_cron_path_creates_fact_and_links_edge",
    "test_memory_quality_contract_07.py::test_subject_ref_resolves_for_world_knowledge",
    "test_direct_context_scenarios_asap3.py::TestStaleSummary::test_lag400_middle_topk_under_pressure"
  ],
  "mutations": {
    "M1_author_window_back_to_asc_history_slice": "KILLED - 3 F1 tests fail",
    "M2_originals_layer_dropped": "KILLED - 2 payload tests fail",
    "M3_caps_gate_removed_recipient_as_author": "KILLED - test_recipient_is_not_promoted_to_author fails",
    "M4_message_year_window_forced_none": "KILLED - TestMessageYearWindow fails"
  },
  "probes": {
    "P_R2_1_real_archive_author_window": "PASS (old 0, new 12/12 author, years [2025])",
    "P_R2_2_plan_author_payload": "FAIL (facts-empty slot -> 0 retrieve calls; facts-present slot -> author+period)",
    "P_R2_3_recipient_not_author": "PASS",
    "P_R2_4_live_leg_period": "PASS (period_fill=True)"
  },
  "write_scope_violations": [],
  "reviewer_session": "ses_dedb91aa3ffeXDm00hkcwnee3D"
}
```

## 1. Diff scope

`git diff f9d3cc72b..351c298c7`: 7 files, +791/-55.

- `services/database.py` (+29/-?): only the additive `years` kwarg in
  `get_author_message_periods` (same SQL, index range, `ORDER BY timestamp DESC`,
  `limit//5` per year). No DDL, no new column, no schema.
- `services/mca_retrieval_context.py` (+109): `_message_period_window` no longer reads
  `request.time_from/time_to`; new `_author_window_bounds` / `_window_years`; the
  `author_window` block reads `get_author_message_periods` per author, filters to the exact
  window and keeps the newest `fetch_k`. No new channel, no second retrieval pipeline.
- `services/direct_chat_service.py` (+174): live-leg `period_fill=True` for an explicit year;
  `author_uid` passed through `_apply_plan_memory_scope` -> `_build_rag_block` ->
  `_rag_unified_rows` -> `_rag_retrieve(author_uids=...)`; `_collect_originals` +
  `_render_rag_originals`; `_plan_material_author` with the `_MATERIAL_CAPS` gate.
- new `tests/test_p0_memory_relevance_r1.py`; 2 evidence files + `real_author_probe.py`.

No new engine/store/embedding call/LLM call, no migration, no artificial instruction quota
(`git diff ... | grep -i 'embed|rerank|llm|CREATE TABLE|ALTER TABLE'` finds only unchanged
comments/log strings). The live-leg vector path does switch to the existing period vector leg
when `period_fill=True` (see O3).

Critical callers read: `mca_retrieval_context.py:699-760` (windows), `2920-2988`
(author_window), `2832-2849` (period intent), `3095-3100` (message year window);
`database.py:12935-13012`; `direct_chat_service.py:13141-13152` (live leg),
`17253-17330` / `17554-17691` (period leg, originals, telemetry), `18114-18210`
(block build), `18231-18367` (render/returns), `18477-18584` (rescope),
`20543-20568` (`_plan_material_author`).

## 2. F1 (P0M-R1-F1) - RESOLVED (own real-archive measurement)

Read-only archive `C:\Code\Python\adminbot\local_database_2026-09-04_history.db`,
chat `-1002661910336`.

    rows in 2025: 810 831
    first 240 rows of 2025 (ORDER BY timestamp ASC): 2025-01-01 00:11..07:52 UTC, 13 users

    author 147734047: 39 324 rows in 2025, 0 in the first 240
    author 940033697: 31 169 rows in 2025, 0 in the first 240
    author 138811255: 110 187 rows in 2025, 0 in the first 240

Old implementation (the previous `author_window` read), same window, `limit=240`:
`get_chat_history_messages` -> 240 rows, **0** rows of each author.
New: `retrieve` with `author_uid=<author>`, `period_fill=True`, query with a year ->
**12 candidates, 12 author-original**, years `[2025]`, channels `['author_window']`
(940033697 also `lexical`), timestamps inside the author's real 2025 activity
(Oct 27 / Dec 26-31 2025). Existing read with `limit=120, years=(2025,)` returns 24 rows
(`limit//5` per year).

So the earlier defect ("dense year = one day; ASC slice sees only the first hours") is gone on
the real archive for authors that the builder did not use, and the read is bounded and
newest-first per year.

## 3. F2 (P0M-R1-F2) - PARTIAL; new blocking finding P0M-R2-F3

### What is fixed (verified)

- Live selection leg: an independent spy on `rc.retrieve` during `_compose_user_content`
  (query with an explicit year) records 1 call with `period_fill=True`; previously none.
- Role rule: a plan with `capabilities_needed=('web_search',)`, `target_user_id=<person>`
  passes `author_entity_ids=()` on every retrieve call. Mutation M3 kills the guarding test.
- When a `<RAG_Memory>` block exists, the plan path works end-to-end at payload level: spy
  records `author_entity_ids=(147734047,)`, `period_fill=True`, and the returned block contains
  `<Memory_Originals>` with that author's own text.

### F3 (IN_SCOPE, blocking) - the plan author never reaches retrieve when facts are empty

`_build_rag_block` returns the originals layer **without** the `<RAG_Memory>` wrapper on every
facts-empty path (`return originals_text, ""`, `direct_chat_service.py:18249/18362/18366/18368`).
`_apply_plan_memory_scope` locates the block to replace with
`str(block).startswith("<RAG_Memory>")` and returns the list unchanged when it does not find one
(`direct_chat_service.py:18526-18532`). Therefore, in exactly the zero-facts situation the new
layer exists for, the plan-driven author/period leg is never called.

Reproduction (own probe, real service methods, real SQLite; zero facts; the pre-plan block
produced by `_build_rag_block` itself, not a placeholder):

    PRE-PLAN block prefix: '<Memory_Originals>\n[20.12.2025 12:00 UTC'
    starts <RAG_Memory>: False | other author's text: True | target author's text: False
    A facts-empty slot: retrieve calls=0 author_ids=[] | out changed=False | target-author in out=False
    B (synthetic <RAG_Memory> slot): retrieve calls=2 author_ids=[(), (147734047,)] period_fill=[False, True]
        | originals=True | target-author=True
    C recipient caps=web_search: retrieve calls=2 author_ids=[(), ()]

Fixture: author 147734047 wrote `совершенно другие слова автора N` in Dec 2025; another user
wrote `поздравления коллеге N`; query `поздравления 2025`; plan
`capabilities_needed=('chat_memory',)`, `target_user_id=147734047`,
`response_act='historical_recall'`.

Expected: with a plan that names the material author and a known period, the author+period reach
`retrieve`, and `<Memory_Originals>` of that author reaches the payload - including with zero
facts. Actual: 0 retrieve calls, the block is returned unchanged, and the payload keeps another
participant's lexical messages (the owner-visible wrong material) while the author's own
messages are never read.

Contract: `P0M-REL-01` acceptance ("в отбор и в Writer попадает материал, пригодный для
конкретной задачи"); owner §3 roles/material; the r1 F2 blocker's own requirement that the
author/period be reachable from production.

Coverage gap that let this pass: `test_rescope_passes_author_and_period_to_retrieve` hands the
rescope a hand-written `"<RAG_Memory>\nконтекст без фактов\n</RAG_Memory>"` placeholder, which
production does not produce for a facts-empty package; `test_block_renders_author_originals`
never asserts the wrapper. A test must build the pre-plan block with `_build_rag_block` on a
zero-facts fixture.

Minimal repair (not implemented by the reviewer): return the originals layer inside
`<RAG_Memory>` from every `_build_rag_block` path (consistent with the function's own contract),
or let `_apply_plan_memory_scope` insert the rebuilt block at `rag_ctx["index"]` when no tagged
block exists; add the zero-facts rescope test.

## 4. Tests and base-red (own runs, worktree at the reviewed tip)

    pytest tests/test_p0_memory_relevance_r1.py tests/test_p0_memory_relevance.py -q -p no:cacheprovider
    # 21 passed (10 new + 11 legacy)

    git checkout f9d3cc72b -- services/{database,direct_chat_service,mca_retrieval_context}.py
    pytest tests/test_p0_memory_relevance_r1.py -q -p no:cacheprovider
    # 9 failed, 1 passed  (the year-window test is the passing one, as documented)
    git checkout 351c298c7 -- ... ; git status --porcelain   # empty

Base-red (candidate vs previous-tip code, identical):

    test_vmq_mem_slice_b::...::test_quota_is_bounded_by_slots_and_never_adds_current_year  FAIL both
    test_memory_quality_contract_07::test_cron_path_creates_fact_and_links_edge            FAIL both
    test_memory_quality_contract_07::test_subject_ref_resolves_for_world_knowledge         FAIL both
    test_direct_context_scenarios_asap3::TestStaleSummary::test_lag400_middle_topk_under_pressure FAIL both
    (candidate: 3 failed/8 passed + direct 1 failed/12 passed; previous tip: identical)

The F1/F2 tests are not tautologies: they call the real SQLite reads, the real `retrieve`, the
real `_apply_plan_memory_scope`/`_build_rag_block`, and the real live-leg composition; the
remaining coverage hole is the untagged originals-only pre-block (F3).

## 5. Mutations (each applied in the lane worktree, then reverted)

| Mutation | Result |
|---|---|
| M1 `author_window` back to the old ASC `get_chat_history_messages` slice | KILLED - 3 F1 tests fail |
| M2 `_render_rag_originals` returns "" (layer dropped) | KILLED - 2 payload tests fail |
| M3 `_plan_material_author` caps gate removed (recipient becomes author) | KILLED - role test fails |
| M4 `_message_period_window` forced to `None` (year window removed) | KILLED - year-window test fails |

After each: `git checkout 351c298c7 -- <file>`; final `git status --porcelain` empty,
`git rev-parse HEAD` = `351c298c709347d929eaec576530c99b0ccf2870`.

## 6. Rows

- `P0M-REL-01` FAIL - F3: in the facts-empty package the plan's author/period never reach
  retrieval and the Writer gets other participants' lexical messages. At the retrieval level
  (author+period supplied) the real-archive result is correct, so the defect is the production
  wiring seam above, not F1.
- `P0M-TIME-01` PASS_WITH_LIMITATION - labelled (author, period) verified on real data
  (12/12 author, 12/12 year 2025; control without period invents no horizon); live leg carries
  the explicit year. Limitation: for a partial `time_from/time_to` range the bounded read takes
  the newest rows of each year and then filters to the range, so a range whose author activity
  is older than the newest `limit//5` rows of the year can yield nothing (O1) - not the
  explicit-year contract, but it must be stated, not implied by "newest in year".
- `P0M-DIAG-01` PASS_WITH_LIMITATION - unchanged from r1 (local fixture, no Writer leg; N6).
- Identity/subject/time/anti-first-N/no-global-caps rows: unchanged by this diff, r1 proof
  applies (no edits in those seams).
- `RC-CF-WHO` PARTIAL - period reaches production; the author reaches it only when a
  facts-bearing RAG block already exists (F3).
- `RC-SHARED-ROLES` PASS - recipient is not promoted to author (C probe; M3 killed).

## 7. Remaining / non-blocking

- `P0M-R1-N2` (diagnostic `reason_code` can stay `subject_mismatch` for an author-only package)
  unchanged; diagnostic only.
- `P0M-R1-N6` (no Writer leg in the diagnostic replay) unchanged, honestly stated.
- `P0M-R1-N8` (facts/vector legs unusable on the local archive: `no such column: f.importance`)
  unchanged; message legs are what was measured.
- O1 bounded partial-range sampling (above) - suggest documenting next to residual 4.
- O2 live leg uses `dataclasses.replace(request, period_fill=True)`; a non-dataclass
  `build_memory_request` twin would raise and the broad `except` would silently empty the whole
  live memory leg for year queries (compat edge, no production twin known).
- O3 with `period_fill=True` the live leg now enters the existing period vector leg
  (`memory.period_fill_candidates`) instead of `_search_graph_facts`; contract-aligned, but not
  covered by a live-shape test.
- Backlog B1/B2 from r1 remain backlog (message embeddings; structured L1 author/period).

## 8. Proof limits

- Real-archive work is read-only and message-leg only (older schema); no production turn.
- The Writer is not invoked (no network); "Writer payload" means the exact user block list
  built by the production methods, not a model call.
- No deploy, merge or push by the reviewer; mutations restored exactly.

## 9. Commands

    # F1 (own probe)
    python probe_f1_r2.py            # old ASC 0 rows; new retrieve 12/12 author, years [2025]
    # F2 payload (own probe)
    python probe_f2_r2b.py           # A: 0 calls; B: author+period; C: no author
    # tests / red / mutations
    pytest tests/test_p0_memory_relevance_r1.py tests/test_p0_memory_relevance.py -q -p no:cacheprovider
    git checkout f9d3cc72b -- services/{database,direct_chat_service,mca_retrieval_context}.py
    pytest tests/test_p0_memory_relevance_r1.py -q -p no:cacheprovider      # 9 failed / 1 passed
    python mutate*.py <worktree> m1|m2|m3|m4 ; pytest ... ; git checkout 351c298c7 -- <file>
    git status --porcelain   # empty ; git rev-parse HEAD   # 351c298c7

Probes ran in `WorkspaceData/runs/.../probe-b5324bf65b` and are closed after this review.
