# UR-C-2a offline ContextSelection core and materializer - независимое ревью ac8220097

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-24 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта/status не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UR-C-2a offline L2 ContextSelection core and materializer",
  "verdict": "NEEDS_FIXES",
  "reviewed_tip": "ac8220097427d9f6beb56ac3d8f91011b852cfc6",
  "reviewed_core": "9690c5ad347aaa90e128e1be444cf4ffabccbaf8",
  "base": "368f35055edf996c3fde2e5c46317463ff114d19",
  "branch": "fix/ur-c-2-context-selection",
  "arch_decision": "20e55aa098e46c7296ff5ae25f8b87314bb450c5",
  "prior_ur_c_1": "b381a13de6bc4af6337c372b2e31948b24ddecd9 / 50981ca88155745abdc1a3d80632ee09b853df4e",
  "covered_ids": [
    "UR-09.1",
    "UR-09.2",
    "UR-09.6",
    "UR-09.7",
    "UR-11.6",
    "UR-BAN-04"
  ],
  "inspected_paths": [
    "services/direct_context_composer.py",
    "services/direct_chat_service.py",
    "tests/test_ur_context_selection.py",
    "plans/features/unified-reply/evidence/ur-c-2a/ur-c-2a-2026-11-24.md",
    "plans/features/unified-reply/evidence/ur-c-2/arch-decision-2026-11-24.md",
    "plans/features/unified-reply/requirements-map.json"
  ],
  "scope": {
    "product_files": [
      "services/direct_chat_service.py",
      "services/direct_context_composer.py"
    ],
    "tests": [
      "tests/test_ur_context_selection.py"
    ],
    "evidence": [
      "plans/features/unified-reply/evidence/ur-c-2a/ur-c-2a-2026-11-24.md"
    ],
    "other_product_files": 0,
    "forbidden_files_changed": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "param_catalog": 0,
    "product_test_diff": "+763/-24 in three files",
    "diff_name_status": [
      "A evidence/ur-c-2a/ur-c-2a-2026-11-24.md",
      "M services/direct_chat_service.py",
      "M services/direct_context_composer.py",
      "M tests/test_ur_context_selection.py"
    ]
  },
  "claims_verified": {
    "C1_correction": "detect_corrections sets correction=True and compressible=False on the newer user correction; the old version keeps superseded_by and priority P3. Flags are set, but allocation can still drop a P0 correction in memory tier 4 (URC2A-R1-02).",
    "C2_branch_and_order": "ROLE_REPLY_BRANCH exists with P0; ROLE_ORDER shifted; ContextSelection.reply_branch is additive; materializer uses CANONICAL_ORDER, not ROLE_ORDER. Chronology/parity is broken for the actual thread chain order (URC2A-R1-01).",
    "C3_C4_one_cut_offline": "The new helpers are offline and call no second allocator; allocate_selection implements tier 4 -> tier 3 -> tier 2, dedup records survive allocation, and fixed-P0 blocks are not part of the selection. The tier masks do not exclude P0 corrections (URC2A-R1-02), and the generic P2 drop inverts exact memory vs supporting self-output (URC2A-R1-04).",
    "materializer": "Materializer iterates the surviving selection fields and injected existing renderers; it performs no retrieval or allocation. Missing fact source emits the explicit model-output marker. Self-output/window dedup by tg_message_id is preserved by build_context_selection. Branch/thread order and fact-row typing have defects (URC2A-R1-01, URC2A-R1-03).",
    "direct_live_payload": "services/direct_chat_service.py diff has one added hunk before class DirectChatService; _compose_user_content is unchanged and still calls _composer.allocate_budget. No call sites of _build_l2_selection_candidates or _materialize_selection outside tests. 2b live switch is not enabled.",
    "live_guard_test": "test_live_compose_still_uses_block_allocator_not_2a_helpers inspects _compose_user_content and checks _composer.allocate_budget( plus absence of the two 2a helpers; it is valid for the direct method, but it does not cover the shared build_context_selection initiative path."
  },
  "tests": {
    "context_selection": "46 passed: python -m pytest tests/test_ur_context_selection.py -q -p no:cacheprovider",
    "affected_context": "324 passed: python -m pytest tests/test_ur_turn_engine.py tests/test_er08_limits_context.py tests/test_p0b_current_question_priority.py tests/test_asap2_boundary_marker.py tests/test_direct_l1_l1d_contract.py tests/test_evol_evidence_window.py tests/test_ur_context_selection.py tests/test_ur_bot_output_history.py -q -p no:cacheprovider",
    "direct_composer": "168 passed: python -m pytest tests/test_ur_d_writer.py tests/test_caps_tool_results.py tests/test_smart_exec_evidence.py tests/test_direct_context_composer_asap3.py tests/test_direct_context_scenarios_asap3.py tests/test_evol_reply_context_consumers.py -q -p no:cacheprovider",
    "py_compile": "services/direct_context_composer.py services/direct_chat_service.py tests/test_ur_context_selection.py exit 0",
    "diff_check": "git diff --check 368f35055..ac8220097 exit 0",
    "new_tests": 13,
    "old_correction_cases_updated": "3 cases: test_later_user_correction_beats_older_fact and test_late_correction_supersedes_older_fact_in_any_block[memory|fresh_neighbours]; old P1 assertion replaced by P0 + correction=True + compressible=False; old P3 and correction provenance remain asserted. Justified by C1, not weakened.",
    "discrimination_gaps": [
      "test_branch_and_thread_match_existing_renderers builds selection from a chronological _chain but passes list(reversed(chain)) to _render_branch/_render_thread; it does not test the actual _collect_thread_chain order (current -> root).",
      "test_memory_tiers_drop_episode_then_graph_then_exact uses KIND_SUMMARY_INFERENCE fragments, so it cannot catch a user correction with correction=True in memory tier 4.",
      "test_fact_episode_self_output_and_summary_tiers uses a dict fact row; the actual _build_rag_block kept rows are tuples.",
      "test_self_outputs_merge_with_window_tail_by_time supplies a window-shaped dict as the ledger source; actual ledger record shape is not exercised.",
      "test_memory_tiers_drop_episode_then_graph_then_exact has no self-output; it cannot catch exact tier 2 being dropped before supporting self-output."
    ]
  },
  "independent_challenges": [
    {
      "id": "branch-live-order",
      "observed": "chain ids 5,4,3,2,1 (current -> root), branch_hops=3: split_reply_branch returned branch msg:3,msg:2,msg:1 and thread msg:5,msg:4; old _render_branch(chain) returned msg:3,msg:4,msg:5.",
      "conclusion": "producer chooses the root side of the actual chain, not the latest reply branch"
    },
    {
      "id": "branch-materializer-sort",
      "observed": "selection reply_branch [msg:5,msg:4,msg:3], chain_order live (5:0,4:1,3:2): _materialize_selection output branch msg:5,msg:4,msg:3; old _render_branch returned msg:3,msg:4,msg:5.",
      "conclusion": "materializer sorts only thread_items, not branch_items, despite the chain_order contract"
    },
    {
      "id": "correction-tier-drop",
      "observed": "episode_rows old msg:1 and new correction msg:2; full selection has msg:2 priority=P0, correction=True, memory_tier=4; allocate at current_tokens+1 leaves only current_question, drops msg:1 as irrelevant_background and msg:2 as memory_tier_4; overflow_parts includes msg:2.",
      "conclusion": "a P0 correction is removed by the memory tier mask, violating the P0 non-eviction contract"
    },
    {
      "id": "fact-tuple",
      "observed": "fragment_from_fact_row(('chat_history', 'кредит на 348 тысяч', 1000, 'Петя', 'msg:900')) returns None; the same data as a dict returns fact:7. _build_l2_selection_candidates(fact_rows=[tuple]) yields empty memory.",
      "conclusion": "the producer does not type the actual _build_rag_block kept tuple; a 2b wiring using kept tuples would silently lose all RAG facts"
    },
    {
      "id": "exact-vs-self-output",
      "observed": "current + exact memory tier 2 + self-output P2 supporting; budget current+self-output: survivors current+self-output, exact memory dropped as low_value_memory.",
      "conclusion": "generic P2 drop uses -memory_tier and removes primary exact memory before supporting self-output, contrary to tier 2 last"
    }
  ],
  "blockers": [
    {
      "id": "URC2A-R1-01",
      "severity": "High",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "branch/thread chronology and parity fail with the actual thread chain order",
      "where": [
        "services/direct_context_composer.py:2093 split_reply_branch",
        "services/direct_chat_service.py:4861 _build_l2_selection_candidates",
        "services/direct_chat_service.py:4944 _materialize_selection",
        "services/direct_chat_service.py:11409 _collect_thread_chain (returns current -> root)"
      ],
      "expected": "the latest chat_branch_context_hops turns are P0 reply_branch and the remaining chain is P1 thread; branch and thread render chronologically like _render_branch/_render_thread; parity is tested against the actual _collect_thread_chain order",
      "actual": "with the actual chain order current -> root, split_reply_branch takes ordered[-hops:] and puts the oldest root-side turns into reply_branch; _materialize_selection sorts only thread_items and outputs branch_items in selection order, so the branch is not chronological. The parity test hides this by passing list(reversed(chain)) to the old renderers while building the new selection from chronological _chain.",
      "repro": "chain = [ChainItem(tg:5), tg:4, tg:3, tg:2, tg:1]; branch_hops=3; _build_l2_selection_candidates -> reply_branch [msg:3,msg:2,msg:1], thread [msg:5,msg:4]; _render_branch(chain) -> msg:3,msg:4,msg:5. Manually selected reply_branch [msg:5,msg:4,msg:3] with chain_order 5:0,4:1,3:2 -> materialized branch msg:5,msg:4,msg:3, old _render_branch -> msg:3,msg:4,msg:5.",
      "impact": "2b live switch would mark the oldest roots as P0 branch and the recent turns as P1 thread; payload role/priority/order is wrong and the P0 protection is applied to the wrong messages",
      "fix": "normalize the chain order in the producer (or accept an explicit chronological flag) and sort branch_items by the same chain_order used for thread; add a parity test built from the actual current -> root chain and a materializer test whose branch input is not chronological",
      "disposition": "fix before 2b; rows remain PARTIAL"
    },
    {
      "id": "URC2A-R1-02",
      "severity": "High",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "P0 user correction is dropped by the memory tier mask",
      "where": [
        "services/direct_context_composer.py:1462 detect_corrections",
        "services/direct_context_composer.py:1658 allocate_selection memory_tier_4/memory_tier_3 drops",
        "services/direct_context_composer.py:905 fragment_priority"
      ],
      "expected": "a correction is P0 and compressible=False; P0 is not evicted; only non-P0 memory is dropped in tier order 4 -> 3 -> 2; old superseded version remains P3",
      "actual": "a user correction in ROLE_MEMORY with memory_tier=4 gets correction=True and priority P0, but _drop(lambda f: f.role == ROLE_MEMORY and memory_tier >= 4, 'memory_tier_4') removes it anyway. Provenance records memory_tier_4 and an overflow_part, but the correction is absent from the payload.",
      "repro": "episode_rows old msg:1 (credit 100) and new msg:2 (na samom dele credit 300, ya oshibsya); _build_l2_selection_candidates(current_text=..., episode_rows=[old,new], budget_tokens=current_tokens+1) leaves only msg:current; dropped includes msg:1 irrelevant_background and msg:2 memory_tier_4; overflow_parts includes msg:2.",
      "impact": "UR-11.6 P0 protection is false for corrections that live in the memory/episode leg; a 2b memory leg can lose the current user correction under pressure",
      "fix": "exclude priority <= P0 / correction / compressible=False fragments from every tier and priority drop predicate (or run tier drops only on non-P0); add a tight-budget test with a correction in memory tier 4 and assert the correction survives",
      "disposition": "fix before 2b; rows remain PARTIAL"
    },
    {
      "id": "URC2A-R1-03",
      "severity": "Medium",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "fact producer does not type the actual _build_rag_block kept row",
      "where": [
        "services/direct_context_composer.py:2002 fragment_from_fact_row",
        "services/direct_chat_service.py:16697 build_rag_context(order_rag_facts_asc(kept))",
        "tests/test_ur_context_selection.py:822 test_fact_episode_self_output_and_summary_tiers"
      ],
      "expected": "the fact producer types the kept rows from the existing _build_rag_block without a second retrieval; the actual source format is covered by a test",
      "actual": "fragment_from_fact_row accepts dict-like rows only; the actual kept rows are tuples such as ('chat_history', text, ts, author, ref). A tuple returns None and _build_l2_selection_candidates(fact_rows=[tuple]) yields empty memory. The test uses a dict, and test_rag_and_episode_match_existing_renderers uses a tuple only in source_index.",
      "repro": "fragment_from_fact_row(('chat_history','kredit na 348 tysyach',1000,'Petya','msg:900')) -> None; fragment_from_fact_row({'id':7,'text':'kredit na 348 tysyach','timestamp_utc':1000,'author_id':21}) -> fact:7.",
      "impact": "if 2b passes the actual kept tuples, all RAG facts silently disappear; if 2b builds dicts, the 2a producer is not typing the actual source and the adapter contract must be specified and tested",
      "fix": "either support the actual fact tuple in fragment_from_fact_row or make the 2b out-parameter explicitly emit dict rows and add a test from the real kept tuple; do not leave the format implicit",
      "disposition": "fix or bind explicitly in 2b; rows remain PARTIAL"
    },
    {
      "id": "URC2A-R1-04",
      "severity": "Medium",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "exact memory tier is dropped before supporting self-output",
      "where": [
        "services/direct_context_composer.py:1667 allocate_selection low_value_memory",
        "services/direct_context_composer.py:1644 _drop sort key (-memory_tier, timestamp, source_id)"
      ],
      "expected": "tier 2 exact/lexical/reply memory is the last memory tier to be removed; supporting self-output (P2, authority=supporting) is removed before primary exact memory; within a tier, older first",
      "actual": "low_value_memory covers all P2 fragments and sorts by -memory_tier, so an exact memory fragment (tier 2, authority primary) is removed before a self-output fragment (tier 0, authority supporting). With current + exact memory + self-output and budget current+self-output, exact memory is dropped while self-output remains.",
      "repro": "selection(chat current, memory exact tier 2 msg:2, self_outputs bot_output:1); allocate at current.tokens()+self_output.tokens(): survivors current+bot_output:1; dropped msg:2 low_value_memory.",
      "impact": "UR-09.6 exact/lexical/reply priority is inverted against supporting self-output; 2b can drop the exact user statement while keeping a bot utterance.",
      "fix": "run tier 4/3 drops only on their tiers, then order generic P2 by authority/value (supporting/self-output before primary exact memory) with exact tier 2 last; add a test with exact memory plus self-output under pressure.",
      "disposition": "fix before 2b; rows remain PARTIAL"
    }
  ],
  "nonblocking_findings": [
    {
      "id": "URC2A-NB-01",
      "severity": "Low",
      "class": "BACKLOG_ONLY",
      "status": "OPEN_NONBLOCKING",
      "where": "services/direct_context_composer.py:2184/2208 collect_memory_fragments",
      "expected": "verbatim tier 2, graph fact tier 3, episode tier 4 are asserted directly",
      "actual": "metadata is implemented, but no test asserts collect_memory_fragments tiers; the new tier test uses hand-built KIND_SUMMARY_INFERENCE fragments",
      "disposition": "2b memory-leg test should cover the real collector output"
    },
    {
      "id": "URC2A-NB-02",
      "severity": "Low",
      "class": "BACKLOG_ONLY",
      "status": "OPEN_NONBLOCKING",
      "where": "services/direct_chat_service.py:4944 _materialize_selection self-output tail",
      "expected": "self-output tail is rendered from the actual ledger record shape by the injected row renderer",
      "actual": "test_self_outputs_merge_with_window_tail_by_time supplies a window-shaped dict for bot_output:2; the actual ledger record fields (content_text/sent_at) are not exercised",
      "disposition": "2b must adapt the ledger source or test the actual shape"
    },
    {
      "id": "URC2A-NB-03",
      "severity": "Info",
      "class": "BACKLOG_ONLY",
      "status": "OPEN_NONBLOCKING",
      "where": "plans/features/unified-reply/requirements-map.json",
      "expected": "row status and pending_reason reflect the 2a milestone accurately",
      "actual": "the six rows are PENDING with pending_reason saying build_context_selection is called only from tests and direct_chat_service does not use it; direct_chat_service.py:18036 already calls it for initiative. The candidate evidence reports these rows as PARTIAL. The map was not edited by this candidate.",
      "disposition": "PM owns the map/status update; no product change in this review"
    },
    {
      "id": "URC2A-NB-04",
      "severity": "Info",
      "class": "BACKLOG_ONLY",
      "status": "OPEN_NONBLOCKING",
      "where": "plans/features/unified-reply/evidence/ur-c-2a/ur-c-2a-2026-11-24.md",
      "expected": "the live-payload claim states exactly which live paths are unchanged",
      "actual": "the direct _compose_user_content path is unchanged and covered by the live-guard test, but shared build_context_selection/detect_corrections changes can affect the live initiative fresh-window correction selection; the evidence says the initiative path is untouched without proving that payload",
      "disposition": "clarify and cover in 2b; no second live path is switched in 2a"
    }
  ],
  "rows": {
    "UR-09.1": "PARTIAL",
    "UR-09.2": "PARTIAL",
    "UR-09.6": "PARTIAL",
    "UR-09.7": "PARTIAL",
    "UR-11.6": "PARTIAL",
    "UR-BAN-04": "PARTIAL"
  },
  "rows_verified": false,
  "whole_ur_c": false,
  "map_status_fact": "requirements-map.json rows are PENDING, not PARTIAL; pending_reason is stale about the initiative call. No VERIFIED and no row binding.",
  "ready_for_2b": false,
  "pm_bind": false,
  "two_b_scope": {
    "live_switch": "_compose_user_content builds the full selection once with budget_tokens=0, subtracts fixed P0 once, calls allocate_selection for the active payload variant, materializes and returns provenance; fallback recompose uses allocate_selection on the same full selection",
    "memory_leg": "one bounded build_memory_request + retrieve + collect_memory_fragments with address/reply-parent; URC2-RFL-01 if this cannot be added without regressing the accepted episode/RAG behavior",
    "fail_open": "one fail-open to the old block path only on an exception, degraded=True; no silent loss and no second allocator",
    "caps": "remove semantic caps from the active direct L2 path, keep safety caps; URC2-RFL-02 if allocate_budget cannot be confined to L1/fail-open",
    "tests": "new tests/test_ur_c_2_live_wiring.py plus affected 311+89 suites; bind the six rows only after independent review",
    "not_enabled_in_2a": true
  },
  "rfl": [
    "URC2A-R1-04 exact-tier/self-output order must be corrected with R1-01/02/03/04; rows remain PARTIAL.",
    "URC2-RFL-01: canonical memory leg with address/reply-parent is not in 2a; if it cannot be added in 2b, UR-09.1 remains PARTIAL and the other five can close.",
    "URC2-RFL-02: if allocate_budget cannot be confined to L1/fail-open without a second owner on L2, 2b stops and returns to Architect; no hybrid.",
    "URC2A-R1-01/02/03/04 must be fixed or explicitly bound before the 2b live switch; rows remain PARTIAL until then.",
    "No whole UR-C closure; UR-11/21/09/13 and the fixed-P0 blocks remain outside this increment."
  ],
  "next_action": "Builder fixes URC2A-R1-01 (branch/thread actual order and branch sort), URC2A-R1-02 (P0 correction must survive tier drops), URC2A-R1-03 (fact row format), and URC2A-R1-04 (exact memory tier vs supporting self-output); add discriminating tests for the real chain order, a memory-tier-4 correction, the actual kept fact row, and exact memory plus self-output pressure. Re-run 46/324/168 and py_compile/diff. 2b stays blocked; rows remain PARTIAL; no VERIFIED, no deployment.",
  "proof_limitations": [
    "Read-only review in the candidate worktree; no deploy/SSH/LLM/live production trace.",
    "Runtime proof is local pytest and local probes only; the 2b live payload does not exist yet.",
    "No owner QA is requested or assigned."
  ]
}
```
## 1. Фактический кандидат и scope

- Проверен tip **`ac8220097`** (tests + evidence), core **`9690c5ad3`** (offline core, materializer, evidence), база **`368f35055`**; ветка `fix/ur-c-2-context-selection`, worktree чистый.
- Diff `368f35055..ac8220097`: 4 файла, product/test +763/-24 в `services/direct_context_composer.py`, `services/direct_chat_service.py`, `tests/test_ur_context_selection.py` + evidence. Нет `direct_l1.py`, `mca_retrieval_context.py`, `bot_output_ledger.py`, `database.py`; нет DDL/ACL/UI/embedding/param_catalog.
- `direct_chat_service.py` имеет один добавленный hunk перед `class DirectChatService`; `_compose_user_content` не изменён. Вызовов `_build_l2_selection_candidates`/`_materialize_selection` вне тестов нет; live switch 2b не включён.

## 2. Что подтверждено

- **C1:** `detect_corrections` помечает актуальную пользовательскую правку `correction=True`/`compressible=False`, старая версия остаётся `superseded_by` -> P3. Три старых теста обновлены именно под P0 и не ослаблены.
- **C2:** `ROLE_REPLY_BRANCH` P0, `ROLE_ORDER` сдвинут, `ContextSelection.reply_branch` аддитивен; материализатор использует `CANONICAL_ORDER`, а не `ROLE_ORDER`. Порядок ветки/thread на реальном порядке цепочки неверен (URC2A-R1-01).
- **C3/C4:** новые helper'ы офлайн, второго allocator'а нет; `allocate_selection` реализует tier 4 -> 3 -> 2, dedup-записи сохраняются, fixed-P0 вне selection. Tier-маски не исключают P0-правку (URC2A-R1-02).
- Материализатор идёт по выжившим фрагментам, не делает retrieval/раскрой, использует инъекцию существующих рендереров, маркер «вывод модели» для отсутствующего fact-source, self-output/window dedup по `tg_message_id`. Дефекты формата fact-row и порядка branch/thread ниже.
- `_compose_user_content` по-прежнему вызывает `_composer.allocate_budget`; live-guard тест валиден для direct-метода. Он не покрывает общий initiative-путь `build_context_selection` (см. NB-04).

## 3. Блокеры

### URC2A-R1-01 - branch/thread на реальном порядке цепочки

`_collect_thread_chain` возвращает цепочку **current -> root**. `split_reply_branch` берёт `ordered[-hops:]`, то есть при живом порядке выбирает **корневые**, а не последние ходы. При chain `tg:5..tg:1`, `hops=3` получено `reply_branch=[msg:3,msg:2,msg:1]`, `thread=[msg:5,msg:4]`; старый `_render_branch(chain)` даёт `msg:3,msg:4,msg:5`.

Дополнительно `_materialize_selection` сортирует по `chain_order` только `thread_items`, но не `branch_items`: при вручную выбранной ветке `[msg:5,msg:4,msg:3]` и `chain_order` 5:0,4:1,3:2 ветка выводится 5,4,3 вместо хронологических 3,4,5. Тест `test_branch_and_thread_match_existing_renderers` этого не ловит: selection строится из хронологического `_chain`, а старым рендерерам передаётся `list(reversed(chain))`.

**Fix:** нормализовать порядок цепочки в producer'е или принять явный chronological-флаг; сортировать `branch_items` тем же `chain_order`; добавить parity-тест на фактическом current->root и тест материализатора с нехронологическим branch input.

### URC2A-R1-02 - P0-правка снимается memory tier

Правка в `ROLE_MEMORY` с `memory_tier=4` получает `correction=True`/P0, но `_drop(role == ROLE_MEMORY and tier >= 4, "memory_tier_4")` удаляет её. Репро: episode rows `msg:1` (старый факт) и `msg:2` (актуальная правка), budget = current+1; в payload остаётся только `msg:current`, `msg:2` уходит с `memory_tier_4` и попадает в `overflow_parts`. Это нарушает «P0 не снимается» и `UR-11.6`; новый tier-тест использует `KIND_SUMMARY_INFERENCE`, а не correction, поэтому дефект не ловит.

**Fix:** исключить `priority <= P0` / `correction` / `compressible=False` из tier- и priority-drop предикатов; добавить tight-budget тест с правкой в memory tier 4.

### URC2A-R1-03 - fact producer не принимает реальный kept row

`_build_rag_block` хранит `kept` как tuple `(origin, text, ts, author, ref)`; `fragment_from_fact_row` читает dict-поля и на tuple возвращает `None`. `_build_l2_selection_candidates(fact_rows=[tuple])` даёт пустую память. Тест использует dict; tuple есть только в `source_index` теста `test_rag_and_episode_match_existing_renderers`.

**Fix:** поддержать tuple в producer'е либо явно сделать 2b out-param dict-shaped и добавить тест на реальный kept row; не оставлять формат неявным.

### URC2A-R1-04 - exact memory tier снимается раньше supporting self-output

`low_value_memory` покрывает все P2-фрагменты и сортирует их по `-memory_tier`.
Точная memory-реплика (tier 2, authority primary) уходит раньше self-output
(tier 0, authority supporting): при current + exact memory + self-output и бюджете
current+self-output в payload остаются current+self-output, а `msg:2` уходит
с `low_value_memory`. Это инвертирует "tier 2 exact/lexical/reply - последним"
и "supporting снимается раньше primary". Тест tier-порядка не содержит
self-output и дефект не ловит.

**Fix:** tier 4/3 снимать только на своих tier-ах, затем generic P2 сортировать
по authority/ценности (supporting/self-output раньше primary exact), exact tier 2 -
последним; добавить pressure-тест exact memory + self-output.

## 4. Тесты и независимые проверки

- `tests/test_ur_context_selection.py`: **46 passed**.
- affected context suite: **324 passed** (268 старых + 46 context + 10 bot history).
- direct/composer suite: **168 passed**.
- `py_compile` exit 0; `git diff --check 368f35055..ac8220097` exit 0.
- Независимо: live-order branch probe, branch-sort probe, correction-tier probe, fact-tuple probe, exact-vs-self-output probe (точные значения в JSON `independent_challenges`). Все пять воспроизводят дефекты, не покрытые 46/324/168.
- Три обновлённых старых correction-случая - это 1 непараметризованный тест + 2 параметра `[memory|fresh_neighbours]`; старые P1-ожидания заменены на P0 + `correction=True` + `compressible=False`, старый P3 и provenance сохранены. Ослабления нет.

## 5. Rows / 2b / RFL

- Шесть строк `UR-09.1`, `UR-09.2`, `UR-09.6`, `UR-09.7`, `UR-11.6`, `UR-BAN-04` - **PARTIAL**; VERIFIED нет, whole UR-C нет, row binding не выполнять.
- `requirements-map.json` фактически держит эти строки в **PENDING** с устаревшим `pending_reason` (говорит, что `build_context_selection` вызывается только из тестов; `direct_chat_service.py:18036` вызывает его для initiative). Карта не правилась; это поле PM.
- 2b остаётся ровно: live switch в `_compose_user_content` (полная selection budget=0, fixed-P0 один раз, `allocate_selection`, материализация, provenance, fallback на той же full selection), memory leg `build_memory_request+retrieve+collect_memory_fragments`, fail-open только на исключении, снятие смысловых caps с активного пути при сохранении safety caps, новые live-wiring тесты. `URC2-RFL-01` (memory leg с адресом/reply-parent) и `URC2-RFL-02` (`allocate_budget` только L1/fail-open, без второго владельца) не закрыты.
- Нет deploy/SSH/LLM/прод; owner QA не требуется и не назначался; новых gate/порогов/промпт-ослаблений нет.