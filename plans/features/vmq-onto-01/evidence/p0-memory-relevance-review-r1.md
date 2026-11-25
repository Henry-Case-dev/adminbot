# P0 memory-relevance (lane B) - independent review r1

Reviewer session: `ses_dee15c5beffeH5tOZDjREkuVWU` (independent; no product/test/evidence edits).

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": "f9d3cc72b94354b0c41da404ec56d9daf3f1d172",
  "candidate_code_commit": "709e15b74",
  "candidate_evidence_commit": "f9d3cc72b",
  "base": "e3467ccb787709650af3f493a88861e60ac51684",
  "merge_target_note": "base is 2.58.245; 2.58.246 (78abc866c) is deployed, so the merge target differs. Not judged here.",
  "rows_assessed": {
    "P0M-REL-01": "FAIL",
    "P0M-TIME-01": "FAIL",
    "P0M-DIAG-01": "PASS_WITH_LIMITATION",
    "MEM-REL-IDENTITY": "PASS",
    "MEM-REL-TIME": "PASS_UNCHANGED",
    "MEM-REL-ROLE": "PASS_UNCHANGED",
    "MEM-REL-SUBJECT": "PASS",
    "MEM-COMPOSER-TYPED": "PASS",
    "MEM-ANTI-FIRST-N": "PASS",
    "MEM-NO-GLOBAL-CAPS": "PASS",
    "RC-CF-WHO": "PARTIAL",
    "RC-SHARED-ROLES": "PARTIAL"
  },
  "blocking_findings": ["F1", "F2"],
  "nonblocking_findings": ["N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8"],
  "backlog_findings": ["B1", "B2"],
  "tests": {
    "candidate_new_suite": "11 passed (tests/test_p0_memory_relevance.py)",
    "base_new_suite": "10 failed, 1 passed",
    "pre_existing_memory_group": "3 failed / 195 passed - identical on base",
    "pre_existing_direct_group": "7 failed / 26 passed - identical on base",
    "targeted_suites_a": "203 passed",
    "targeted_suites_b": "1 failed / 314 passed - same failure on base; evidence claim 'test_vmq_mem_* all green' is wrong"
  },
  "base_red": [
    "TestAuthorVsMention::test_addressee_is_not_an_author_filter",
    "TestAuthorVsMention::test_explicit_author_constraint_selects_only_that_author",
    "TestAuthorVsMention::test_fact_without_speaker_has_no_invented_author",
    "TestRoleSeparation::test_request_keeps_source_author_and_recipient_apart",
    "TestRoleSeparation::test_material_is_authored_by_source_not_recipient",
    "TestPeriodScope::test_year_window_applies_to_author_messages",
    "TestPeriodScope::test_without_period_no_year_window_is_invented",
    "TestPeriodScope::test_thin_result_is_not_filled_with_other_material",
    "TestPrefixOrIsOnlyACandidateGenerator::test_service_prefix_match_ranks_below_content_match",
    "TestServiceMetadataSurface::test_counts_do_not_open_the_result"
  ],
  "mutations": {
    "M1_participants_as_author_allowlist_restored": "KILLED (4 new tests fail)",
    "M2_author_fts_pushdown_removed": "SURVIVED suite (11 passed); KILLED by reviewer probe P7 (author package becomes empty)",
    "M3_year_window_on_messages_removed": "SURVIVED suite and P8/P9b; base behaves identically -> block is behaviourally redundant for the final package",
    "M4_prefix_only_demotion_removed": "KILLED (1 new test fails)"
  },
  "probes": {
    "P1_author_vs_mention": "PASS (authors {777}, years [2025]; note reason_code subject_mismatch)",
    "P2_author_period": "PASS (year 2025 only; no window invented without period)",
    "P3_role_separation": "PASS (author=(777), subject=(888), speaker=None)",
    "P4_thin_not_filled": "PASS (empty + RETRIEVAL_EMPTY)",
    "P5_prefix_or_volume": "PASS (content first, prefix-only kept)",
    "P6_live_leg_shape": "OBSERVATION: period_fill=False, years [2024], 1 unrelated candidate",
    "P7_author_pushdown": "PASS on candidate (author found among 60 others); FAILS with M2",
    "R1_real_archive_author_year": "12/12 author, 12/12 year 2025, channels ('lexical',) - author_window contributed 0",
    "R2_real_archive_live_leg": "12 candidates, years {2025:8, 2026:4}, 9 authors, 0 by source author",
    "R3_real_archive_author_only": "12/12 author, 2025",
    "RA_author_window_density": "author 138811255: 122722 msgs in 2025 but 0 of the first 240 window rows -> channel picks nothing",
    "RB_existing_author_read": "get_author_message_periods -> 48 rows (24x2024, 24x2025) in 0.77s"
  },
  "write_scope_violations": [],
  "ddl_new_stores_new_llm_calls": "none",
  "reviewer_session": "ses_dee15c5beffeH5tOZDjREkuVWU"
}
```

## 1. What was inspected

Diff `e3467ccb7..f9d3cc72b` (8 files, +980/-62): `services/mca_retrieval_context.py`,
`services/direct_execution.py`, `services/tool_router.py`, 2 test files, evidence.
No changes in `tool_loop`/finalization/lore paths; no DDL, no new store, no embedding change,
no new LLM call, no scheduler, no trigger dictionary (the year comes from the existing
`resolve_period_intent`; content tokens reuse `_MESSAGE_WINDOW_STOPWORDS` and `stem_word`).

Critical callers read: `direct_chat_service.py:13134-13142` (live memory leg),
`direct_chat_service.py:17490-17610` + `_rag_rows_from_result` (period leg),
`direct_execution.py:679-697`, `tool_router.py:2702-2850`, `database.py:9466-9538`
(`search_messages_fts` + `author_ids`), `database.py:11194-11219`
(`get_chat_history_messages`), `database.py:12935-13003` (`get_author_message_periods`).

## 2. Environment and commands

    cd <worktree> ; python -m pytest tests/test_p0_memory_relevance.py -q -p no:cacheprovider
    # candidate: 11 passed
    # base (git archive e3467ccb7 into WorkspaceData/runs/.../base + same test file):
    #   10 failed, 1 passed
    pytest tests/test_memory_quality_contract_07.py tests/test_speech_p0_a2_memory.py \
           tests/test_tool_router.py tests/test_mca15_chat_statistics_round1028.py \
           tests/test_mca07_retrieval_context_round1027.py
    # candidate 3 failed / 195 passed ; base identical 3 failed / 195 passed
    pytest tests/test_direct_context_scenarios_asap3.py tests/test_direct_fallback_recompose_asap32.py \
           tests/test_direct_l1_corrective_r1.py
    # candidate 7 failed / 26 passed ; base identical

Real-archive probes (read-only via `DatabaseService.initialize_readonly()`), archive
`C:\Code\Python\adminbot\local_database_2026-09-04_history.db` (1,928,453 messages;
chat `-1002661910336` = 1,928,313). Facts legs are not usable on this archive
(`no such column: f.importance`, older schema); message legs are what is measured.

## 3. Blocking findings

### F1 (IN_SCOPE, High) - author_window does not return the author's messages over a real period

`retrieve()` reads `db.get_chat_history_messages(chat, from, to, limit=fetch_k*20)` and then
keeps the newest of those rows. That read is `ORDER BY timestamp ASC ... LIMIT`, so the
channel only sees the FIRST `fetch_k*20` messages of the period and sorts the author's hits
newest-first inside that small slice. On a dense real archive a year is one day:

    year 2025: get_chat_history_messages(limit=240) -> rows=240 covering 2025-01-01
               00:11..08:32 UTC, 14 distinct users; author 138811255 has 122,722 messages
               in 2025 -> 0 in the slice
    year 2024: author 138811255 38,959 in year -> 0 in slice
    year 2026: author 138811255 43,287 in year -> 0 in slice
    R1 (author=138811255, query "congratulations 2025", period_fill=True):
               12 candidates, 12/12 author, 12/12 year 2025, channels=('lexical',)
               author_window contributed 0 rows
    existing read: get_author_message_periods(chat, 138811255, 120, reference_year=2026)
               -> 48 rows (24 x 2024, 24 x 2025) in 0.77 s

Expected (own code comment and evidence residual 4: "newest in the window", "a very dense year
yields the newest author's lines"): bounded author lines in the requested period. Actual: zero
rows for authors who did not write in the first hours of the period, silently - the channel is
indistinguishable from "no material" while the material exists (122k rows) and an existing
bounded author-period read returns it.

Contract violated: `P0M-REL-01` acceptance ("material suitable for the task reaches the
selection and the Writer ... check on the real archive") and `P0M-TIME-01` ("labelled
(author, period) set on real data"). The synthetic fixture (<=6 rows) cannot expose this; the
evidence residual states the opposite of the observed behaviour.

Reproducer: `r2_real_archive.py`, `r6_dbg_multi.py`, `r7_dbg_periods.py` (temp run dir; see 5).
Minimal cause-level repair: reuse the existing author-period read (`get_author_message_periods`,
or the same SQL author filter) instead of sampling the oldest N rows of the window.

### F2 (IN_SCOPE, High) - the author axis / message period window are not reachable from the reply path; the year still never reaches the live memory leg

- `author_entity_ids` is assigned only inside `build_memory_request` (line 2022). No product
  caller passes `author_uid`/`author_uids`: the only production builder is
  `direct_chat_service.py:13134-13140` (chat, topic, addressee, reply-parent, name, trigger).
  Therefore the `_apply_filters` author constraint, the FTS `author_ids` pushdown and the whole
  `author_window` channel are unreachable in production - including when the planner supplies
  `author` to `query_chat_memory` (that path filters in `summary_memory`, not through
  `retrieve`). Evidence residual 2 ("retrieval now honours it end-to-end") is misleading.
- The same live leg passes no period: `period_fill=False`, `time_from/time_to=None`, so
  `_message_period_window(...)` returns None and an explicit year in the request is ignored:
  `P6`: topic with an explicit year -> years [2024], 1 candidate (an unrelated message).
  On the real archive `R2`: 12 candidates, years {2025:8, 2026:4}, 9 different authors, 0 by
  the requested author, texts like "2025", "year 2025", "Nikita write to him".
- The direct-RAG period leg does pass `period_fill=True`, but its consumer keeps facts only
  (`_rag_rows_from_result` -> `fact_rows`; `period_message_candidates_used=0`, reason
  `fact_only_consumer`, lines 17554-17595), so the year-scoped original messages produced by
  the new window never reach the payload there either.
- Removing `participants` as an author allowlist (correct per RC1) leaves that leg with no
  author constraint at all: on the fixture, base returned 0 candidates (wrongly narrowed);
  candidate returns only another person's message; on the real archive it returns 9 authors.
  Before the fix the leg was wrongly narrow, now it is unconstrained - the role defect moved
  instead of being resolved on the path the user's turn actually uses.

Contract violated: owner input section 3, lines 123/127/129 ("find congratulations actually
written by this person", "roles must be preserved at all search/selection/packing/generation
stages", "when a period is given, apply it to the material it constrains"), `P0M-TIME-01`
("a request for the author's messages over the past year must not silently become a search of
his mentions over four years"), and the deliverable's own established cause RC2-3
(`direct_chat_service.py:13134-13142`), listed in evidence section 1 but neither fixed nor
declared as a residual.

## 4. Non-blocking findings

- N1 Evidence says the targeted suites including `test_vmq_mem_*` are "all green";
  `tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year`
  fails identically on base and candidate (pre-existing, not caused here). The claim is
  inaccurate.
- N2 `reason_code` stays `subject_mismatch` for a package made only of the requested author's
  messages when author != subject (`P1`). Diagnostic only: nothing gates on `use_memory`
  (only `retrieve()` sets `reason_code`). The claim "removes the false subject_mismatch"
  holds only for author == subject.
- N3 Test discrimination: M2 (pushdown removed) and M3 (message year window removed) survive
  all 11 new tests. The pushdown is proven only by reviewer probe P7; the year-window block is
  not proven by anything (see N4).
- N4 The message year window (`_year_window`) is behaviourally redundant for the final package:
  with `period_fill` + explicit year the existing target-year selection already drops other
  years, and base returns the same result for `P9b` (60 crammed 2024 matches + one 2025 match).
  Evidence RC2-1 ("messages were read over the whole history") is therefore not established as
  a cause for period requests; the effective period fix is the tool-side year argument.
- N5 Any request with `time_from/time_to` (e.g. `bind_quantitative_range`, P0-HA isolation) now
  sends the message FTS through the new window with `order="time"` (newest N inside the range)
  instead of rank-then-post-filter. No failing test, but the selection basis of an accepted
  contract changes and is uncovered.
- N6 `P0M-DIAG-01` replay uses a synthetic fixture (<=6 messages) and no Writer leg; the owner
  source asked for actual data and the same Writer "where possible". The localisation
  (candidate acquisition + role mapping, before Writer) is still valid and the amendment allows
  stopping once sufficient - recorded as a proof limitation, not a defect.
- N7 Prefix-only material can still form a whole package when nothing else matches (`P6`: one
  unrelated candidate, status ok). Documented residual 5; on the real archive the live-leg
  package is entirely of this kind. Not a blocker (the candidate generator may include such
  rows), but it is the substance of the owner complaint about random material and must not be
  read as "retrieval fixed".
- N8 Facts/vector legs could not be exercised on the local archive (old schema:
  `no such column: f.importance`); fact attribution is verified at unit level only.

## 5. Probe / mutation commands (temp run dir, closed after review)

    python r1_probe.py <worktree>          # P1..P7 counterexamples
    python r8_year_on_messages.py <wt>     # P8  (passes; also passes with M3)
    python r9b_year_discrim.py <wt|base>   # P9b (identical on base)
    python r2_real_archive.py <wt>         # R1..R3 on the read-only archive
    python r6_dbg_multi.py / r7_dbg_periods.py   # density + existing author read
    python r10_base_vs_cand.py <base|wt>   # RC1 and live-leg period, base vs candidate
    python mutate2.py services/mca_retrieval_context.py m1|m2|m3|m4
    git checkout -- services/mca_retrieval_context.py && git status --porcelain   # empty
    git rev-parse HEAD                                                             # f9d3cc72b...

All mutations were reverted; `git status --porcelain` empty and HEAD at the reviewed tip after
each run.

## 6. Residual vs defect

Confirmed residuals (honest, not blockers by themselves): lexical-only originals without
author+period; planner-supplied `author`; no rolling "past year" resolution
(`_memory_step_years("... past year") == ()`); bounded sampling; order-only prefix demotion.

Defects (blocking): F1 - the one mechanism meant to bridge the lexical gap returns nothing on a
real dense period (and the existing author-period read already does it); F2 - the author
axis/period are not connected to the reply path, and the period loss in the live leg (established
cause RC2-3) remains unfixed and undocumented.

## 7. Positive confirmations (kept)

- Role separation at the contract level is real: `author_entity_ids` (author),
  `subject_entity_ids` (about/recipient), `participants` (prior only),
  `reply_target_entity_id` are distinct; `speaker_entity_id` no longer receives the addressee
  (`P3`, `test_request_keeps_source_author_and_recipient_apart`; mutation M1 killed).
- Fact attribution: `author_id = speaker_author_id` only; unknown author stays `None`
  (`test_fact_without_speaker_has_no_invented_author`).
- Period applied at the API level when author+period are supplied (`P1`/`P2`/`R1`/`R3`:
  12/12 author, 12/12 year; no invented horizon without a period).
- Author pushdown before LIMIT works at scale (`P7`, `R3`); mutation M2 kills it.
- Thin result is not filled with random material (`P4`).
- Prefix-OR is demoted, not removed (`P5`); mutation M4 kills the demotion.
- Tool output: material first, derived facts labelled, service block last
  (`test_counts_do_not_open_the_result`). The 6 modified legacy assertions encode the old
  prose header "wide prefix search ...: N messages" that is the defect itself; each
  modification matches the owner clause about retrieval diagnostics becoming the narration
  surface, and no assertion was relaxed without that contract reason.
- `direct_execution` year wiring: `_memory_step_years` -> (2025,), (2023, 2024), () for no
  year / relative year.

## 8. Convergence notes

New findings; no prior review of this candidate exists (r1). F1 and F2 are independent: fixing
only the wiring exposes F1; fixing only the sampling leaves the capability unreachable.
`P0M-DIAG-01` remains limited only by the real-archive/Writer proof gap (N6), which is not a
blocker. B1/B2 stay backlog: message-level embeddings/index for differently-worded originals
(explicitly out of P0) and wiring a structured L1 author/period into the memory leg.
