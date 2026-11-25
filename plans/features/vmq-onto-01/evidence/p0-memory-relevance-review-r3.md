# P0 memory-relevance (lane B) - independent review r3 (F3 corrective)

Reviewer session: `ses_ded9d8db2ffe6S4XVMZVmOCJKP` (independent; no product/test/evidence
edits by the reviewer; probes lived in one disposable run and were closed; the lane worktree
was returned to the reviewed tip with an empty `git status --porcelain`).

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "39ba8bd4a870cf93433be0d4bcad24768461d938",
  "candidate_code_commit": "c2a1d15da",
  "previous_tip": "351c298c709347d929eaec576530c99b0ccf2870",
  "base": "e3467ccb787709650af3f493a88861e60ac51684",
  "previous_review": {
    "ref": "plans/features/vmq-onto-01/evidence/p0-memory-relevance-review-r2.md",
    "sha256": "d9b40fa32a7217ab59a078e9077d04bb9c5e8fa614661746f516087e8e7a8b78"
  },
  "builder_evidence": {
    "ref": "plans/features/vmq-onto-01/evidence/p0-memory-relevance-review-r2-fixes.md",
    "sha256": "2dbd418b4e5cf3d8cbc900b896202e75dc03cc9c77777ce29b81edc6ecf41a4e",
    "hash_reproduced": true
  },
  "rows_assessed": {
    "P0M-REL-01": "PASS",
    "P0M-TIME-01": "PASS_WITH_LIMITATION",
    "P0M-DIAG-01": "PASS_WITH_LIMITATION",
    "MEM-REL-IDENTITY": "PASS_UNCHANGED",
    "MEM-REL-TIME": "PASS",
    "MEM-REL-ROLE": "PASS",
    "MEM-REL-SUBJECT": "PASS_UNCHANGED",
    "MEM-COMPOSER-TYPED": "PASS_UNCHANGED",
    "MEM-ANTI-FIRST-N": "PASS_UNCHANGED",
    "MEM-NO-GLOBAL-CAPS": "PASS",
    "RC-CF-WHO": "PASS",
    "RC-SHARED-ROLES": "PASS"
  },
  "findings": {
    "blocking": [],
    "resolved": ["P0M-R2-F3", "P0M-R1-F2"],
    "resolved_previously": ["P0M-R1-F1"],
    "backlog_only": ["P0M-R3-N1", "P0M-R3-N2", "P0M-R3-N3"]
  },
  "f3_closure": {
    "status": "RESOLVED",
    "measured_on": "real archive local_database_2026-09-04_history.db (read-only, immutable), chat -1002661910336, author 147734047, query \"поздравления 2025\"",
    "old_tip_351c298c7": {
      "pre_plan_block_len": 4476,
      "pre_plan_block_wrapped": false,
      "pre_plan_block_author_samples": 0,
      "rescope_retrieve_axes": [],
      "rescope_retrieve_calls": 0,
      "payload_len": 4476,
      "payload_unchanged": true,
      "foreign_lines_surviving": 12,
      "author_lines_in_payload": 0
    },
    "candidate_39ba8bd4a": {
      "pre_plan_block_len": 4503,
      "pre_plan_block_wrapped": true,
      "pre_plan_block_author_samples": 0,
      "rescope_retrieve_axes": [[[], false], [[147734047], true]],
      "rescope_retrieve_calls": 2,
      "payload_len": 1171,
      "payload_prefix": "<RAG_Memory>\n<Memory_Originals>\n[27.10.2025",
      "payload_author_samples": "4 of 5 independently sampled author texts",
      "payload_all_data_lines_author": "12/12 lines carry uid 147734047",
      "foreign_lines_surviving": 0,
      "rag_tags": 1
    },
    "builder_numbers_reproduced": "yes - 4503 / 2 calls / author axis / period_fill True / 1171 chars exactly"
  },
  "byte_identity_facts_path": {
    "ordinary_facts_base_vs_tip": "104 chars, sha256 20d7c752075f99746add43b00b5abb7904e615e3e47bd2b2e791f2a66f95714e - equal",
    "facts_plus_originals_prev_vs_tip": "471 chars, sha256 67ea034fc0002f2527fe106cff92ff02249917ce9242f2e67419e26d53de1aa7 - equal",
    "zero_facts_delta": "only the wrapper (+27 chars): 4476 -> 4503"
  },
  "tests": {
    "candidate_new_suite": "4 passed (tests/test_p0_memory_relevance_r2.py)",
    "candidate_with_r1_legacy": "25 passed (r2 4 + r1 10 + legacy 11)",
    "previous_tip_red": "4 failed on 351c298c7 code with the new file - reproduced",
    "adjacent_suites": "111 passed (test_ur_c_3_real_fts, test_ur_context_selection, test_history_isolation, test_memory_period_vector_leg)",
    "base_red_reproduced": [
      "test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year",
      "test_memory_quality_contract_07.py::test_cron_path_creates_fact_and_links_edge",
      "test_memory_quality_contract_07.py::test_subject_ref_resolves_for_world_knowledge"
    ],
    "base_red_note": "identical 3 failed / 8 passed on tip and on base e3467ccb7"
  },
  "mutations": {
    "M1_zero_facts_return_without_wrapper": "KILLED - 3 of 4 new tests fail",
    "M2_insertion_branch_returns_unchanged": "KILLED - test_absent_block_is_inserted_at_its_slot fails"
  },
  "probes": {
    "P_R3_1_byte_identity": "PASS (facts and facts+originals payloads byte-equal to base/previous tip)",
    "P_R3_2_real_archive_zero_facts": "PASS (old 0 calls / 4476 unchanged; new 2 calls, 1171 author-only payload)",
    "P_R3_3_duplicate_guard": "PASS (second rescope pass yields the same 1171-char payload, exactly one <RAG_Memory>)",
    "P_R3_4_recipient_not_author": "PASS (act=research rebuild: axes []/[] on both calls, block inserted, no author read)"
  },
  "write_scope_violations": [],
  "ui_gate": "not applicable - no user-visible UI/route change; only the model-input payload string changed",
  "reviewer_session": "ses_ded9d8db2ffe6S4XVMZVmOCJKP"
}
```

## 1. Diff scope (`git diff 351c298c7..39ba8bd4a`)

4 files, +380/-8:

- `services/direct_chat_service.py` (+55): the `_wrap_rag_block(body)` helper; the four
  originals-only returns plus the facts return use it; `rag_ctx["index"]` insertion when the
  pre-plan payload had no RAG block at all; period-pool reuse keyed additionally by author.
- `tests/test_p0_memory_relevance_r1.py` (10 lines): the rescope test builds the pre-plan block
  with the real `_build_rag_block` instead of a synthetic `<RAG_Memory>` placeholder.
- `tests/test_p0_memory_relevance_r2.py` (new, 220 lines, 4 tests).
- `plans/features/vmq-onto-01/evidence/p0-memory-relevance-review-r2-fixes.md` (new, 103 lines).

No new engine/store/channel/LLM call, no SQL, no schema, no embedding change, no prompt
quota. Critical seams read: `_build_rag_block` (18120-18480), its call site and `rag_ctx`
construction (11862-11883), post-plan application (6825-6840), `_apply_plan_memory_scope`
(18501-18625), period-pool reuse (17539-17600), `_apply_context_budget` budget ordering
(16539-16650), `_wrap_rag_block` idempotency.

## 2. Facts path is byte-identical (own probe)

`_build_rag_block` with an ordinary facts fixture produced the same 104-char string on base
`e3467ccb7` and candidate (same sha256), for both a plain message and an explicit-year query.
With facts + author originals the previous tip `351c298c7` and the candidate produced the same
471-char string (same sha256). The wrapper is a pure string operation applied to a body that
never starts with `<RAG_Memory>` (facts start with `[label]`/`<context>`; originals start with
`<Memory_Originals>`), so the normal payload is unchanged.

## 3. F3 closed on the real archive (own probe, read-only)

The archive was opened `mode=ro&immutable=1`; no copies, no writes. Pre-plan block built by the
real `_build_rag_block` at `memory_scope="auto"`, `author_uid=None`; plan
`capabilities_needed=('chat_memory',)`, `target_user_id=147734047`,
`response_act='historical_recall'`, `memory_scope='historical'`.

    previous tip 351c298c7: pre 4476 chars UNWRAPPED; rescope axes [] (0 retrieve calls);
                            payload unchanged 4476; 12/12 foreign lines survive; 0 author lines
    candidate 39ba8bd4a:    pre 4503 chars wrapped; rescope axes [[], F], [[147734047], T]
                            (2 retrieve calls); payload 1171 chars, prefix
                            '<RAG_Memory>\n<Memory_Originals>\n[27.10.2025';
                            12/12 payload data lines carry uid 147734047; 0 foreign lines;
                            4/5 independently sampled author texts present; one <RAG_Memory>

The 27-char difference in the pre-plan block is exactly `<RAG_Memory>` + two newlines: the
originals-only return is now tagged, which is the F3 cause the r2 review named.

## 4. Duplicate / role guards

- Two consecutive rescope passes: identical 1171-char payload, exactly one `<RAG_Memory>`.
  The second pass re-reads (pool cleared after each call) but cannot insert a second block,
  because the first pass's output is found by the `<RAG_Memory>` prefix and replaced.
- Recipient-only plan (`capabilities_needed=('web_search',)`, act `research` so the rebuild
  actually runs): axes `[]` on both retrieve calls; the block is inserted, the author is never
  read. Role rule holds.

## 5. Tests and mutations (own runs)

- Candidate: `test_p0_memory_relevance_r2.py` 4 passed; with r1 + legacy files 25 passed.
- Old code `351c298c7` + new test file: 4 failed (RED reproduced).
- Adjacent: 111 passed (`test_ur_c_3_real_fts`, `test_ur_context_selection`,
  `test_history_isolation`, `test_memory_period_vector_leg`).
- Pre-existing failures: the 3 documented tests fail identically on tip and on base
  `e3467ccb7` (3 failed / 8 passed both).
- M1 (originals-only return back to bare `originals_text`): 3 of 4 new tests fail.
- M2 (insertion branch returns the list unchanged): the insertion test fails.
- After each mutation `git checkout -- services/direct_chat_service.py`; final
  `git status --porcelain` empty, HEAD `39ba8bd4a870cf93433be0d4bcad24768461d938`.

## 6. O1 honesty (no blocker)

`_author_window_bounds` prefers `request.time_from/time_to` and otherwise uses
`_message_period_window`, which exists only for `period_intent.is_explicit_year`. For an
explicit calendar year the window is that whole year, and the per-year newest `limit//5`
read is inside it - the real-archive run returns the author's 12 originals for 2025. For a
partial range the bounded read takes the newest rows of each covering year and then filters,
so an older author activity can yield nothing (O1). The r2-fixes evidence states this
limitation explicitly and does not claim coverage; the deterministic resolver and the L1
plan signal produce explicit-year bounds only. Not a contract violation for the
explicit-calendar-year case; documented, not reclassified.

## 7. Non-blocking observations / backlog (not blockers)

- `P0M-R3-N1` (BACKLOG_ONLY, documentation): `_apply_plan_memory_scope` docstring
  (18514-18516) still says insertion is never done after budgeting; the candidate now inserts
  in the no-block case. Code and evidence are consistent; the comment is stale.
- `P0M-R3-N2` (BACKLOG_ONLY, ordering): the insertion index is captured before
  `_apply_context_budget`/composer materialization, and the budget can drop earlier blocks
  (`_apply_context_budget` 16650 filters emptied blocks). Under memory pressure the rebuilt
  block can therefore land later than its canonical slot. Delivery is guaranteed and no
  ordering contract is broken in this slice; a pre-insert anchor search would be cleaner.
- `P0M-R3-N3` (BACKLOG_ONLY, cost): when a plan supplies a material author, the pre-plan pool
  (author `None`) is not reused, so the rescope pays one extra period read (2 retrieve calls
  instead of the old reuse). This is the deliberate cost of getting the author axis; it is
  documented in the builder evidence and is not a new mandatory LLM call.
- Unchanged residuals: O1 (above), O2 live-leg `dataclasses.replace` twin edge, O3 the
  `period_fill=True` live leg entering the existing period vector leg, N2 diagnostic
  `reason_code`, N6 no Writer leg in the replay, N8 facts/vector legs unusable on the older
  archive schema (`no such column: f.importance`, observed again in the probe and fail-open).

## 8. Proof limits

- Real-archive work is read-only and message-leg only; no production turn, no deploy.
- "Payload" means the exact user block list built by the production methods, not a model call.
- No visual gate applies: no UI/route/interaction changed in this candidate; the change is a
  model-input string and its prefetch key.
- Regression groups not re-run in full: the r2 evidence covers them and this diff does not
  touch those seams; the adjacent 111-pass group and the identical base-red were re-checked.

## 9. Verdict

`P0M-R2-F3` is closed with the reviewer's own real-archive reproduction: at zero facts the
plan's author + period now reach `retrieve`, the author's own speech replaces the foreign
block in the payload, the normal facts payload is byte-identical, the duplicate guard holds,
and the recipient is not promoted to author. `P0M-R1-F2` is now fully resolved; `P0M-R1-F1`
remains resolved. No blocking finding. The lane is approved for release preparation; final
VERIFIED still requires the actual deploy evidence per the workflow.

## 10. Commands used

    git diff --stat 351c298c7..39ba8bd4a
    pytest tests/test_p0_memory_relevance_r2.py tests/test_p0_memory_relevance_r1.py tests/test_p0_memory_relevance.py -q -p no:cacheprovider   # 25 passed
    git checkout 351c298c7 -- services/direct_chat_service.py ; pytest tests/test_p0_memory_relevance_r2.py -q   # 4 failed (RED)
    pytest tests/test_ur_c_3_real_fts.py tests/test_ur_context_selection.py tests/test_history_isolation.py tests/test_memory_period_vector_leg.py -q   # 111 passed
    pytest <3 base-red tests> -q   # 3 failed/8 passed on tip and on base
    python probe_identity.py <root>      # facts payload sha256 base == tip
    python probe_identity2.py <root>     # facts+originals sha256 prev == tip
    python probe_archive2.py / probe_archive3.py   # real archive: old vs new numbers above
    mutate.py <file> m1|m2 ; pytest ... ; git checkout -- <file>
