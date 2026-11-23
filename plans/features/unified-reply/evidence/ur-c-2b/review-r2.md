# UR-C-2b live ContextSelection switch - независимое ревью r2 (e681d2c60)

Роль: Reviewer (независимо от Builder). Дата: 2026-11-24 02:59 +12:00 (2026-11-23 14:59Z).
Режим: read-only review; единственная запись - этот артефакт в master checkout.
Код/тесты/карта/progress_scope.json/workflow_state.md не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UR-C-2b live direct L2 ContextSelection switch, r2 after URC2B-R1-01/R1-02 fixes",
  "verdict": "NEEDS_FIXES",
  "reviewed_tip": "e681d2c60fcee148627b68a15a2ebb31972e49dc",
  "reviewed_base": "22f69901671f83b3d7e754e57290c26344b1d6bb",
  "previous_reviewed_tip": "f4482d881cfea14623345dce7010089e318d841f",
  "branch": "fix/ur-c-2-context-selection",
  "arch_decision": "20e55aa098e46c7296ff5ae25f8b87314bb450c5",
  "scope": {
    "diff_from_r1": "4 files +306/-61",
    "files": ["services/direct_chat_service.py", "tests/test_ur_c_2_live_wiring.py", "tests/test_ur_f_inspector_step1.py", "plans/features/unified-reply/evidence/ur-c-2b/ur-c-2b-2026-11-24.md"],
    "forbidden_files_changed": 0,
    "direct_l1_mca_ledger_database_changed": 0,
    "ddl_acl_ui_embedding": 0,
    "progress_scope_or_workflow_state": 0,
    "candidate_worktree_clean": true
  },
  "r1_blockers": {
    "URC2B-R1-01": "CLOSED: inspector base=59, r1=53/6, r2=59; five pressure/quote cases use model_window=11000 and real allocate_selection pressure; fallback-tools case accepts explicit current-only capacity with <Current_Question> and policy fallback_capacity. New tests fail on r1 code (inspector 15 failed/44 passed; live 2 failed/6 passed), so they discriminate and are not merely loosened.",
    "URC2B-R1-02": "PARTIAL: normal _fallback_factory failure no longer returns incoming primary; it returns current/reply-parent + fixed P0 with fallback_capacity/degraded/physical_overflow/capacity_limited. But the raw second-level capacity fallback on materialize failure sends current only and omits fixed P0 (URC2B-R2-01); final L2 Writer fallback uses direct_execution adapter, not this factory (URC2B-R2-NB-02)."
  },
  "blockers": [
    {
      "id": "URC2B-R2-01",
      "severity": "High",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "raw capacity fallback on materialize failure loses fixed P0 and reports fixed_p0_tokens as if sent",
      "where": "services/direct_chat_service.py:13294-13345 (capacity except; capacity_texts only raw current; _prepared_turn_payload fixed_p0_tokens=fixed_tokens)",
      "expected": "A2 3.4/3.6 and Builder claim: on materialize failure the safe fallback is raw <Current_Question> plus fixed P0 (map/target/relations/protected/lore/correction/nostalgia/sandwich), with honest budget; no primary payload.",
      "actual": "When _materialize raises for fallback and capacity selection, capacity_texts contains only <Current_Question>; prepared blocks=['current']; fixed blocks absent while prepared.budget.fixed_p0_tokens=87. Target_User/map/correction lost.",
      "impact": "Double-failure path loses fixed P0 (addressee/correction) and trace claims fixed tokens were charged; contradicts claimed raw-current+fixed and A2 fixed-P0 preservation. Normal capacity failure (allocate_selection raises) is correct and includes map/target/current/sandwich.",
      "repro": "Probe runs/.../probe-55e2d9274c/probe_capacity_fixed.py: patch dcs._materialize_selection to raise on call 2+, comp.allocate_selection to raise on call 2, call _build_user_content + fallback adapter. Observed calls={'select':1,'mat':1}; adapted '<Current_Question> вопрос </Current_Question>'; HAS_TARGET=False; prepared blocks ['current']; fixed_p0_tokens=87; fallback_capacity/degraded/physical_overflow true.",
      "fix": "Append fixed_blocks to capacity_texts and to raw _prepared_turn_payload blocks/event metadata; do not report fixed_p0_tokens unless included. Add a failure test raising in _materialize and asserting fixed P0 present.",
      "disposition": "block current candidate"
    },
    {
      "id": "URC2B-R2-02",
      "severity": "Medium",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "_trace_dropped mislabels dropped episode memory as kind=rag",
      "where": "services/direct_chat_service.py:13076-13082 (ROLE_MEMORY branch: any non-supplement summary_inference -> rag)",
      "expected": "Dropped block-kind matches materialized block: source episode:/middle:/summary: is episode/global_middle; only fact:/inference without those prefixes is rag (same predicate as _event_blocks).",
      "actual": "Memory fragment kind=summary_inference, role=memory, source_id='episode:probe-1' dropped under pressure is traced as {'reason_code':'memory_tier_4','kind':'rag','count':1}; it would materialize as <Old_Episode>.",
      "impact": "Inspector/telemetry lies about which block lost content; provenance/UR-09.2 trace contract not met for this class. Model payload unaffected.",
      "repro": "Probe runs/.../probe-55e2d9274c/probe_episode_dropped_kind.py: monkeypatch comp.collect_memory_fragments to return ContextFragment(kind=summary_inference, source_id='episode:probe-1', role=memory, memory_tier=4), model_window=11000, svc.handle. Observed dropped [{'reason_code':'memory_tier_4','kind':'rag','count':1}]; blocks global_tail/current only.",
      "fix": "Mirror _event_blocks: for ROLE_MEMORY, supplement -> history_supplement; if kind==summary_inference and source not startswith ('episode:','middle:','summary:') -> rag; else episode. Add a dropped-episode regression test.",
      "disposition": "block current candidate (trace contract)"
    }
  ],
  "nonblocking_findings": [
    {
      "id": "URC2B-R2-NB-01",
      "severity": "Low",
      "class": "IN_SCOPE",
      "status": "OPEN_NONBLOCKING",
      "title": "cut-header quote test no longer exercises a cut header; name/docstring stale",
      "where": "tests/test_ur_f_inspector_step1.py::test_quote_on_cut_header_line_still_reports_delivery",
      "expected": "Replace obsolete header-cut scenario with new pressure semantics or prove a real cut path; do not claim cut header when asserting the opposite.",
      "actual": "Test now asserts 'звено 35 ' present in quote line and starts with '['; probe shows header intact: '[14.11.2023 22:13 UTC | Вася (U1) | M9]: звено 35 ...'. It checks one delivered quote but no cut-header path; docstring still says tg:720/header cut.",
      "impact": "Test hygiene/coverage only; live single allocator compresses without cut headers; legacy _chain_body_spans cut-header path remains untested by this test.",
      "fix": "Rename/update docstring to compressed-survivor contract, or add a unit test for _chain_body_spans cut-header.",
      "disposition": "backlog/follow-up, not veto"
    },
    {
      "id": "URC2B-R2-NB-02",
      "severity": "Medium",
      "class": "IN_SCOPE",
      "status": "OPEN_NONBLOCKING",
      "title": "final L2 Writer fallback uses direct_execution adapter, not the live selection factory; generic LLMClient adapter exception still sends primary",
      "where": "services/direct_chat_service.py:10852-10902 (_l2_fb_adapter from direct_execution.build_l2_fallback_adapter); services/direct_execution.py:3302-3306 (repack FAILED -> incoming); services/llm_client.py:2503-2511/2841-2845 (adapter exception -> primary SENT AS-IS); tests/test_ur_f_inspector_step1.py:1981-1996 still asserts it",
      "expected": "If every live direct-L2 fallback must be capacity-only, the final L2 Writer fallback must use the same selection/fallback policy; a raising adapter must not silently send primary.",
      "actual": "Full svc.handle probe with _FallbackClient: calls {'select':1,'build':1}; fallback body current-only via direct_execution adapter; event policy fallback_recompose; live _fallback_factory not invoked on this path. Its exception branch still returns incoming primary; existing inspector test asserts primary body for a raising adapter.",
      "impact": "R1-02 fix is proven for _compose_user_content adapter (single/tool paths), but final L2 Writer fallback integration is not re-proven. Normal L2 fallback is bounded (current-only at tiny budget) and did not leak old context; only adapter-exception path remains primary-as-is.",
      "fix": "Decide in A2/UR-C-2b scope whether final L2 Writer fallback must use the selection factory; if yes, wire it and update the old Q6 test; if no, record as explicit RFL, not as closed universal claim.",
      "disposition": "record as integration RFL; do not claim universal no-primary coverage"
    },
    {
      "id": "URC2B-R2-NB-03",
      "severity": "Low",
      "class": "IN_SCOPE",
      "status": "OPEN_NONBLOCKING",
      "title": "trace dropped counts compression events as dropped rows and event schema discards tokens/source_ids",
      "where": "services/direct_chat_service.py:13057-13102; services/turn_trace.py:960-990",
      "expected": "If claim is per-block count/tokens/source_ids, consumer should see them or claim should be limited to existing (reason,kind,count) schema.",
      "actual": "Cut-header probe: 40-chain produced thread budget_exceeded=28 plus thread compressed=24 (sum 52 > 40), because compression attempts and later drops both count. _trace_dropped computes tokens/source_ids, but turn_trace._sel_dropped emits only reason_code/kind/count.",
      "impact": "Observability semantics can overstate unique lost fragments; no payload impact. Pre-existing schema; new aggregation does not lose counts.",
      "fix": "Document count as event count, or aggregate unique source_ids/parts only; align evidence claim with event schema.",
      "disposition": "backlog/quality"
    }
  ],
  "verified_row_impact": {
    "UR-09.3": "VERIFIED_REMAINS_VALID: test_p0_overflow_is_explicit_and_keeps_full_text_available and test_long_question_keeps_middle_and_end pass on r2; r2 does not change allocate_selection/P0/split_overflow; live tight-budget probe (fixed 87 > budget 50) kept full current P0 with physical_overflow=True, not a silent cut. No regression found in normal single-allocator paths.",
    "UR-09.4": "VERIFIED_REMAINS_VALID: test_reply_branch_more_than_three_hops_keeps_authors passes; direct_context_composer/materializer author/alias/chain code unchanged by r2. Quote/thread rewrites only change expected survivors/quote ids, not author identity. Caveat: raw double-failure fallback (URC2B-R2-01) sends current only and would omit reply-parent; that is a new degraded-path gap, not a normal single-allocator regression. If the row is interpreted across every fallback path, keep it REVIEW until R2-01.",
    "UR-09.5": "VERIFIED_REMAINS_VALID: test_bot_turn_is_dialog_fact_not_style_anchor passes; live selection still collects self_outputs once and maps them to global_tail; r2 only adds trace bookkeeping. No style-anchor reintroduction or payload change observed.",
    "UR-09.8": "VERIFIED_REMAINS_VALID: test_drops_irrelevant_before_relevant passes; allocator drop order (P3 background, tier4, tier3, secondary summary, self-output, P2) unchanged in r2; max(1,budget) only prevents the 0=unbounded shortcut. No regression in drop order."
  },
  "rows": {
    "UR-09.1": "PARTIAL (URC2-RFL-01: live memory leg is wired one-call with addressee/reply-parent, but actual retrieval content from an old branch is still not proven; FakeDB has no retrieval channels)",
    "UR-09.2": "REVIEW (one build + one allocate + allocate_budget=0 proven; provenance/trace still has URC2B-R2-02 before VERIFIED; after that fix it can be considered for VERIFIED)",
    "UR-09.6": "PARTIAL (tier 2/3/4 implementation and allocator drop order exist; no candidate-bound live mixed-tier order test)",
    "UR-09.7": "REVIEW (live summary head/watermark/counts tests pass; summary authority/watermark code path is present; can be bound at REVIEW now; VERIFIED after current trace blocker and evidence binding)",
    "UR-11.6": "PARTIAL (part-aware current/reply-parent overflow and fixed blocks exist on normal path; raw fallback loses fixed P0 (R2-01) and no live correction/tight-budget acceptance beyond the failure test)",
    "UR-BAN-04": "PARTIAL (fact background/bot supporting/authority classes exist; full live authority matrix for user primary/bot supporting/summary/graph is not proven)",
    "whole_UR_C": "NO"
  },
  "pm_bind": false,
  "ready_for_release": false,
  "tests": {
    "inspector_base": "59 passed at 22f699016 (clean detached worktree)",
    "inspector_r1": "53 passed / 6 failed at f4482d881 (exact r1 state)",
    "inspector_r2": "59 passed at e681d2c60 in 11.06s",
    "inspector_new_on_r1": "15 failed / 44 passed when the new test file was copied onto r1 code (test discrimination; not a product result)",
    "live_wiring_r2": "8 passed in 5.39s",
    "live_wiring_new_on_r1": "6 passed / 2 failed (fallback failure + history supplement; test discrimination)",
    "affected_context": "327 passed in 18.59s (test_ur_turn_engine, test_er08_limits_context, test_p0b_current_question_priority, test_asap2_boundary_marker, test_direct_l1_l1d_contract, test_evol_evidence_window, test_ur_context_selection, test_ur_bot_output_history)",
    "eighty_nine_line": "89 passed in 11.09s (test_asap7_direct_l1, test_ur_b_live_wiring, test_ur_d_writer, test_ur_e_speech)",
    "direct_chat": "161 passed in 20.06s",
    "history_isolation": "21 passed in 5.60s",
    "py_compile": "exit 0 (services/direct_chat_service.py, both changed tests)",
    "diff_check": "git diff --check 22f699016..e681d2c60 exit 0"
  },
  "probes": {
    "cut_header_quote": "model_window=11000, 40 quoted chain; quote line '[14.11.2023 22:13 UTC | Вася (U1) | M9]: звено 35 ... [сокращено по бюджету] цитата ... QUOTED_DROP_SENTINEL ...'; delivered ids [735]; dropped thread budget_exceeded=28, thread compressed=24, global_tail=3. Shows the test no longer exercises a cut header.",
    "normal_capacity_failure": "allocate_selection raises on call 2: adapted has UserResolutionMap, Target_User, Current_Question, sandwich; old context absent; blocks ['map','target','current','sandwich']; policy fallback_capacity, degraded=True, physical_overflow=True.",
    "raw_capacity_failure": "allocate_selection raises on call 2 and _materialize_selection raises on call 2+: adapted <Current_Question> only; fixed_p0_tokens=87 in budget but blocks ['current']; no Target_User.",
    "episode_dropped_kind": "memory fragment source 'episode:probe-1', kind summary_inference, role memory, tier 4 dropped under pressure: dropped kind='rag', reason=memory_tier_4; materialized blocks global_tail/current.",
    "tight_budget": "primary budget 50, fixed_p0_tokens 87, selection_budget 0: physical_overflow=True, capacity_limited=True, blocks map/target/current/sandwich; full current P0 preserved; no unfiltered primary payload.",
    "full_l2_handle": "svc.handle with _FallbackClient: select calls=1, build calls=1; fallback body current-only from direct_execution adapter; policy fallback_recompose; old primary context absent."
  },
  "rfl": [
    "URC2-RFL-01 remains for UR-09.1: live memory leg request/call is wired, but actual old-branch retrieval content is not proven (FakeDB lacks search_messages_fts/search_graph_facts_fts).",
    "UR-09.6 live tier-order acceptance remains unproven; 2a unit tests cover allocator order, not live candidate mix.",
    "URC2B-R2-NB-02: final L2 Writer fallback uses direct_execution.build_l2_fallback_adapter; the new selection factory is verified at _build_user_content/adapter level. Decide/integrate explicitly; generic LLMClient adapter exception still primary-as-is.",
    "URC2B-R2-NB-03: trace dropped count includes compression events; turn_trace drops tokens/source_ids. Clarify or align.",
    "URC2B-R2-NB-01: cut-header test name/docstring stale; legacy cut-header path not covered by that test.",
    "No whole UR-C; no deploy/SSH/LLM/prod; no owner QA assigned; no map/progress_scope/workflow_state changes."
  ],
  "next_action": "Fix URC2B-R2-01 (append fixed P0 to raw capacity fallback and report honest fixed_p0_tokens) and URC2B-R2-02 (mirror _event_blocks episode/rag predicate in _trace_dropped); add focused tests for both. Re-run inspector 59, live wiring 8, affected 327, 89, 161, 21. Then re-review the exact correction set; PM binding of UR-09.2/UR-09.7 remains blocked until these are closed. UR-09.1/09.6/11.6/BAN-04 stay PARTIAL; UR-09.3/09.4/09.5/09.8 VERIFIED evidence remains valid for normal paths."
}
```

## Итог
- R1-01 закрыт: inspector 59/59; тесты дискриминируют r1/r2.
- R1-02 закрыт частично: normal capacity failure больше не отправляет primary; raw fallback при отказе materialize теряет fixed P0 (R2-01).
- R2-02: _trace_dropped помечает dropped episode memory как rag вместо episode.
- UR-09.3/09.4/09.5/09.8: VERIFIED-статусы остаются валидными для normal single-allocator path; exact evidence tests passed.
- UR-09.2/09.7: REVIEW; UR-09.1/09.6/11.6/BAN-04: PARTIAL; whole UR-C: NO; pm_bind=false.
- Следующий шаг: исправить R2-01 и R2-02, перепроверить inspector 59 / live 8 / affected 327 / 89 / 161 / 21.
- Временные probe-скрипты закрыты через workflow_housekeeping run-close после сохранения результатов; их шаги и наблюдения зафиксированы в JSON (probes/repro), путь runs/.../probe-55e2d9274c является историческим.
