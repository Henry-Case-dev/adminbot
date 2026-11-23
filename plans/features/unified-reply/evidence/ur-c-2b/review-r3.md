# UR-C-2b live ContextSelection switch - независимое ревью r3 (d17bf2e51)

Роль: Reviewer (независимо от Builder). Дата: 2026-11-24 03:24 +12:00 (2026-11-23 15:24Z).
Режим: read-only review; единственная запись - этот артефакт в master checkout.
Код/тесты/карта/progress_scope.json/workflow_state.md не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UR-C-2b live direct L2 ContextSelection switch, r3 after URC2B-R2-01/R2-02 fixes",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "reviewed_base": "e681d2c60fcee148627b68a15a2ebb31972e49dc",
  "reviewed_tip": "d17bf2e516c77d2788896b4abc58af50ee0e607f",
  "previous_reviewed_tip": "e681d2c60fcee148627b68a15a2ebb31972e49dc",
  "branch": "fix/ur-c-2-context-selection",
  "arch_decision": "20e55aa098e46c7296ff5ae25f8b87314bb450c5",
  "review_worktree": "WorkspaceData/worktrees/c742e4de9e92c489/unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737",
  "scope": {
    "diff_from_r2": "3 files +216/-61",
    "files": [
      "services/direct_chat_service.py (90+/58-)",
      "tests/test_ur_c_2_live_wiring.py (103+/0-)",
      "plans/features/unified-reply/evidence/ur-c-2b/ur-c-2b-2026-11-24.md (23+/3-)"
    ],
    "forbidden_files_changed": 0,
    "direct_l1_mca_ledger_database_changed": 0,
    "ddl_acl_ui_embedding": 0,
    "progress_scope_or_workflow_state": 0,
    "candidate_worktree_clean": true,
    "remote_branch_equals_tip": true,
    "test_file_diff_is_addition_only": true
  },
  "r2_blockers": {
    "URC2B-R2-01": {
      "status": "CLOSED",
      "code": "services/direct_chat_service.py:13309-13334 raw capacity collects list(fixed_blocks) + raw <Current_Question> + reply-parent <Conversation_Thread>, sorts by CANONICAL_ORDER; :13336-13339 fixed_p0_tokens = tokens of actually sent fixed blocks; :13340-13369 _prepared_turn_payload gets the same pairs and per-pair event tokens; :13370-13377 explicit fallback_capacity/degraded/physical_overflow/capacity_limited.",
      "builder_test": "tests/test_ur_c_2_live_wiring.py::test_fallback_double_failure_keeps_fixed_p0 (10/10 live tests pass).",
      "discriminates": "At e681d2c60 the same test fails at tests/test_ur_c_2_live_wiring.py:401: AssertionError: assert '<UserResolutionMap>' in '<Current_Question>\nCURRENT_Q_MARKER\n</Current_Question>' - exactly the r2 defect, no unrelated failure.",
      "independent_probe": "PROBE_A (forced fallback allocate + materialize failure, reply-parent present): counts build=1 select=2 mat=2 retrieve unchanged during adapter; adapted user text contains <UserResolutionMap>, <Conversation_Thread>PARENT_REPLY_MARKER</Conversation_Thread>, <Target_User>, <Current_Question>, sandwich; kinds [map, thread, target, current, sandwich] in non-decreasing CANONICAL_ORDER; fixed_p0_tokens=84 == measured sent fixed tokens=84; policy_mode=fallback_capacity, degraded=true, physical_overflow=true, capacity_limited=true; OLD_PRIMARY_CONTEXT absent; no second build/retrieval.",
      "previous": "URC2B-R2-01 OPEN in review-r2"
    },
    "URC2B-R2-02": {
      "status": "CLOSED",
      "code": "single module-level _trace_selection_dropped at services/direct_chat_service.py:5187; nested duplicate removed; used only at :13188 inside _prepared (primary + fallback recompose). AST check: exactly one function name containing trace+drop in the module.",
      "classification": "ROLE_MEMORY: supplement:* -> history_supplement; episode:* -> episode; summary_inference without middle:/summary: -> rag; otherwise episode. Matches the materializer predicate (direct_chat_service.py:5101-5109) and _event_blocks (13052-13059).",
      "builder_test": "tests/test_ur_c_2_live_wiring.py::test_trace_dropped_classifies_episode_and_rag asserts kind/count/tokens/source_ids for both classes.",
      "discriminates": "At e681d2c60 the new test fails (AttributeError: no _trace_selection_dropped); r2 review independent probe already showed the old nested classifier labelled episode:* as rag.",
      "independent_probe": "PROBE_B live _build_user_content (budget 60, fixed 37): prepared.dropped = [{kind:episode, role:memory, reason:memory_tier_4, count:1, tokens:81, source_ids:[episode:7]}, {kind:rag, role:memory, reason:memory_tier_3, count:1, tokens:41, source_ids:[fact:9]}]. PROBE_C differential over 6 memory classes (episode:/fact:/middle:/summary:/supplement:/verbatim msg) compares materialized block kind with dropped trace kind: all 6 match.",
      "previous": "URC2B-R2-02 OPEN in review-r2"
    }
  },
  "blockers": [],
  "regressions_checked": {
    "live_success_single_allocator": "test_live_one_build_one_allocate_and_zero_block_allocator passes: build=1, select=1, allocate_budget=0, fixed_p0>0, last event block current.",
    "fixed_p0_once": "primary payload appends fixed_blocks exactly once (13018); capacity paths include them once; no double send observed in probes A/D.",
    "fallback_normal_path": "test_fallback_recompose_reuses_full_selection and test_fallback_failure_returns_capacity_not_primary pass (10/10 live).",
    "r1_findings": "R1-01 remains closed (inspector 59/59, pressure/quote cases); R1-02 remains closed for _compose_user_content adapter (normal capacity failure includes map/target/current/sandwich, no primary).",
    "tight_budget_max1": "PROBE_D budget=20 < fixed=84: selection_budget=0, primary path survives with map/target/current/sandwich, physical_overflow=true, capacity_limited=true, policy_mode=dynamic; no crash and no unfiltered payload.",
    "trace_provenance": "prepared.event_blocks kinds/roles, policy_version, dropped reasons present; memory_period passed; as_dict/turn_trace schema unchanged (R17-safe).",
    "no_new_quota": "No new instruction/token quotas or prompt caps introduced; only existing budget arithmetic touched."
  },
  "tests": {
    "live_wiring_r3": "10 passed in 5.65s (tests/test_ur_c_2_live_wiring.py)",
    "affected_context_327": "327 passed in 19.40s (test_ur_turn_engine, test_er08_limits_context, test_p0b_current_question_priority, test_asap2_boundary_marker, test_direct_l1_l1d_contract, test_evol_evidence_window, test_ur_context_selection, test_ur_bot_output_history)",
    "eighty_nine_line": "89 passed in 11.33s (test_asap7_direct_l1, test_ur_b_live_wiring, test_ur_d_writer, test_ur_e_speech)",
    "inspector": "59 passed in 9.64s (test_ur_f_inspector_step1.py), exit 0",
    "direct_chat": "161 passed in 20.49s, exit 0",
    "history_isolation": "21 passed in 5.79s, exit 0",
    "py_compile": "exit 0 (services/direct_chat_service.py, tests/test_ur_c_2_live_wiring.py)",
    "diff_check": "git diff --check e681d2c60..d17bf2e51 exit 0",
    "assertions": "No existing assertion weakened or removed: tests diff is +103/-0; no skip/xfail added; r3 only adds two focused tests and the count_tokens import."
  },
  "independent_probes": {
    "A_raw_double_failure": "reply-parent scenario forced allocate+materialize failure; all checks true; user text order: <UserResolutionMap>, <Conversation_Thread> parent text </Conversation_Thread>, <Target_User>, <Current_Question>, sandwich.",
    "B_dropped_kinds_live": "live prepared dropped rows episode/rag with honest counts/tokens/source_ids; fixed_p0=37, budget=60.",
    "C_materializer_vs_trace": "6/6 memory classes: dropped trace kind equals the block kind produced by _materialize_selection.",
    "D_tight_budget": "budget below fixed P0: explicit overflow, P0 kept, max(1,selection_budget) path safe.",
    "location": "WorkspaceData/runs/c742e4de9e92c489/ur-c-2b-review-r3-cdbf31358306/probe-d588c938d7 (probe_r3.py, probe_r3_tight.py, logs); run closed after this artifact; probes are reviewer-owned, not product tests."
  },
  "nonblocking_findings": [
    {
      "id": "URC2B-R3-NB-01",
      "severity": "Low",
      "class": "IN_SCOPE",
      "status": "OPEN_NONBLOCKING",
      "title": "raw double-failure thread is plain text: no chain header (author/uid/time) and no branch block",
      "where": "services/direct_chat_service.py:13317-13332",
      "expected": "Normal capacity/recompose paths render thread via _chain_line with header; branch stays P0 per A2 3.1.",
      "actual": "The emergency raw path emits <Conversation_Thread> escaped parent text </Conversation_Thread> without the _chain_line prefix and without reply_branch; content is preserved and separated from <Current_Question>.",
      "impact": "Only the double internal failure path (allocator raised AND materializer raised). No content loss, strictly better than r2 (r2 sent current only). If UR-09.4 is read as covering every fallback, add the chain header; otherwise backlog.",
      "disposition": "backlog, not veto"
    },
    {
      "id": "URC2B-R2-NB-01",
      "severity": "Low",
      "class": "IN_SCOPE",
      "status": "OPEN_NONBLOCKING",
      "title": "cut-header quote test name/docstring still stale",
      "where": "tests/test_ur_f_inspector_step1.py:1138",
      "expected": "Name/docstring or a real cut-header unit test.",
      "actual": "Unchanged by r3; r2 evidence still applies.",
      "impact": "Test hygiene/coverage only.",
      "disposition": "backlog"
    },
    {
      "id": "URC2B-R2-NB-02",
      "severity": "Medium",
      "class": "IN_SCOPE",
      "status": "OPEN_NONBLOCKING",
      "title": "final L2 Writer fallback still uses direct_execution.build_l2_fallback_adapter; generic adapter exception still primary-as-is",
      "where": "services/direct_chat_service.py:10913/10993; services/direct_execution.py:3112+; services/llm_client.py adapter exception path",
      "expected": "Decide explicitly whether final L2 Writer fallback must use the selection factory.",
      "actual": "Unchanged by r3; not part of the _compose_user_content adapter proven here.",
      "impact": "R1-02/R2-01 fixes are proven for the _build_user_content adapter only; do not claim universal no-primary coverage.",
      "disposition": "record as integration RFL; not a veto for this slice"
    },
    {
      "id": "URC2B-R2-NB-03",
      "severity": "Low",
      "class": "IN_SCOPE",
      "status": "OPEN_NONBLOCKING",
      "title": "turn_trace drops tokens/source_ids and counts compression events as dropped",
      "where": "services/turn_trace.py:960-990",
      "expected": "Align claim with the (reason,kind,count) consumer schema or expose tokens/ids.",
      "actual": "Unchanged by r3; prepared payload now has honest tokens/source_ids, the persisted trace schema still keeps only reason_code/kind/count.",
      "impact": "Observability semantics only; no payload impact.",
      "disposition": "backlog"
    }
  ],
  "rows": {
    "UR-09.2": "BINDABLE VERIFIED (direct-L2 slice): one build, one allocate, allocate_budget=0, single allocator owner incl. fallback recompose on the same selection, provenance kinds/roles/policy_version/dropped. PM must scope the bind to direct L2; L1 paths and the final L2-Writer fallback adapter remain outside (NB-02).",
    "UR-09.7": "BINDABLE VERIFIED: summary authority=background unit test (test_ur_context_selection:847) plus candidate-bound live summary watermark/count tests (test_summary_block_carries_window_range_not_invented_ids, test_summary_turn_composer_on_and_off_agree_on_counts in inspector 59); summary is not primary and source messages remain counted.",
    "UR-09.1": "PARTIAL (URC2-RFL-01): memory leg is wired once with addressee/reply-parent, but FakeDB has no search_messages_fts/search_graph_facts_fts, so actual old-branch retrieval content is not proven.",
    "UR-09.6": "PARTIAL: tiers 2/3/4 and drop order exist; no candidate-bound live mixed-tier order test.",
    "UR-11.6": "PARTIAL: raw fallback now keeps fixed P0 + honest tokens, normal capacity keeps current/reply-parent/fixed, part-aware materializer test passes; a candidate-bound live tight-budget correction-P0 scenario is still missing.",
    "UR-BAN-04": "PARTIAL: fact background/bot supporting/authority classes exist; full live authority matrix unproven.",
    "UR-09.3": "VERIFIED remains valid: r3 does not touch allocate_selection/P0/overflow; affected suites pass.",
    "UR-09.4": "VERIFIED remains valid for normal single-allocator paths; emergency raw thread lacks chain header (URC2B-R3-NB-01) but keeps reply-parent text.",
    "UR-09.5": "VERIFIED remains valid: self-output collection/mapping unchanged by r3.",
    "UR-09.8": "VERIFIED remains valid: allocator drop order unchanged by r3.",
    "whole_UR_C": "NO"
  },
  "pm_bind": true,
  "pm_bind_scope": ["UR-09.2", "UR-09.7"],
  "ready_for_release_preparation": true,
  "rfl": [
    "URC2-RFL-01 (UR-09.1): no real old-branch retrieval proof; FakeDB lacks FTS channels.",
    "UR-09.6 live mixed-tier order acceptance still unproven.",
    "URC2B-R2-NB-02: final L2 Writer fallback adapter separate from the proven _compose_user_content adapter; generic LLMClient adapter exception still primary-as-is.",
    "URC2B-R2-NB-03: trace consumer schema drops tokens/source_ids and counts compression events.",
    "URC2B-R2-NB-01: cut-header test hygiene.",
    "URC2B-R3-NB-01: raw emergency thread lacks chain header/branch (backlog)."
  ],
  "proof_limitations": [
    "All runtime proof is pytest-harness level with FakeDB/FakeMemory/FakeLLM; no real Telegram, DB, LLM or production.",
    "No deploy/SSH/LLM/prod action was performed; this is a pre-release engineering verdict only.",
    "Trace/provenance claims are about PreparedTurnPayload; persisted turn_trace still discards tokens/source_ids (NB-03).",
    "Discrimination check used a temporary detached worktree at e681d2c60 with the new test file copied (review probe, not a product result); the worktree was removed.",
    "Probe outputs and scripts are historical after run-close; observations are preserved in this artifact."
  ],
  "next_action": "PM may bind UR-09.2/UR-09.7 for the direct-L2 slice and start release preparation; keep UR-09.1/09.6/11.6/BAN-04 PARTIAL and whole UR-C open. Address R2-NB-02 explicitly before claiming universal no-primary fallback coverage. No deploy/SSH/LLM/prod, no owner QA assigned."
}
```

## Итог

- **R2-01 закрыт**: raw double failure сохраняет fixed P0 из `fixed_blocks` + current + reply-parent, порядок `CANONICAL_ORDER`,
  `fixed_p0_tokens` = фактически отправленным fixed-блокам; на r2 новый тест падает ровно на отсутствии `<UserResolutionMap>`.
  Независимый probe: build=1, select=2, mat=2, kinds `[map, thread, target, current, sandwich]`, fixed 84 == 84,
  primary отсутствует, повторного retrieval/build нет.
- **R2-02 закрыт**: единый module-level `_trace_selection_dropped` (одно определение, один вызов в `_prepared`),
  nested duplicate удалён; live dropped: `episode:7 -> episode (memory_tier_4, 81 tok)`, `fact:9 -> rag (memory_tier_3, 41 tok)`;
  differential по 6 классам памяти: trace kind == block kind материализатора.
- **Регрессий не найдено**: live 10, affected 327, 89, inspector 59, direct_chat 161, history 21, py_compile 0,
  `git diff --check` 0; tight budget (20 < fixed 84) сохраняет P0 с явным overflow; R1-01/R1-02 остаются закрытыми.
- **Строки**: bindable - `UR-09.2`, `UR-09.7` (в границах direct-L2); `UR-09.3/09.4/09.5/09.8` остаются VERIFIED;
  `UR-09.1/09.6/11.6/UR-BAN-04` - PARTIAL; whole UR-C не закрывается.
- **RFL не расширены**: `URC2-RFL-01`, mixed-tier order, final L2 Writer adapter (NB-02), trace count/tokens (NB-03),
  cut-header hygiene (NB-01), плюс новая nonblocking-наблюдаемость raw-thread без chain-заголовка (R3-NB-01).
