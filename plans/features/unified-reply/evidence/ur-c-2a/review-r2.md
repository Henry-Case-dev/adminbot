# UR-C-2a re-review URC2A-R1-01..04 - 22f699016

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-24 (UTC). Режим: read-only re-review; единственная запись - этот артефакт в master checkout. Код/тесты/карта/status не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UR-C-2a offline core - re-review URC2A-R1-01..R1-04",
  "verdict": "APPROVED_FOR_2B",
  "reviewed_tip": "22f69901671f83b3d7e754e57290c26344b1d6bb",
  "reviewed_prior": "ac8220097427d9f6beb56ac3d8f91011b852cfc6",
  "base": "368f35055edf996c3fde2e5c46317463ff114d19",
  "branch": "fix/ur-c-2-context-selection",
  "arch_decision": "20e55aa098e46c7296ff5ae25f8b87314bb450c5",
  "prior_review": "plans/features/unified-reply/evidence/ur-c-2a/review-r1.md",
  "blocker_status": {
    "URC2A-R1-01": "CLOSED",
    "URC2A-R1-02": "CLOSED",
    "URC2A-R1-03": "CLOSED",
    "URC2A-R1-04": "CLOSED"
  },
  "covered_ids": ["UR-09.1", "UR-09.2", "UR-09.6", "UR-09.7", "UR-11.6", "UR-BAN-04"],
  "inspected_paths": [
    "services/direct_context_composer.py",
    "services/direct_chat_service.py",
    "tests/test_ur_context_selection.py",
    "plans/features/unified-reply/evidence/ur-c-2a/ur-c-2a-2026-11-24.md",
    "plans/features/unified-reply/evidence/ur-c-2a/review-r1.md",
    "plans/features/unified-reply/evidence/ur-c-2/arch-decision-2026-11-24.md",
    "plans/features/unified-reply/requirements-map.json"
  ],
  "scope": {
    "diff_from_prior": "+248/-68 in four files: evidence, direct_chat_service.py, direct_context_composer.py, test_ur_context_selection.py",
    "product_test_files": ["services/direct_chat_service.py", "services/direct_context_composer.py", "tests/test_ur_context_selection.py"],
    "product_test_diff_from_base": "+916/-24",
    "forbidden_files_changed": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "param_catalog": 0,
    "live_switch": "OFF: _compose_user_content unchanged; only one added hunk before class DirectChatService; no _build_l2_selection_candidates/_materialize_selection call sites outside tests"
  },
  "fix_verification": {
    "URC2A-R1-01": {
      "status": "CLOSED",
      "where": ["services/direct_chat_service.py:4861 _build_l2_selection_candidates", "services/direct_chat_service.py:4948 _materialize_selection", "services/direct_context_composer.py:2148 split_reply_branch"],
      "fact": "_build_l2_selection_candidates accepts the real _collect_thread_chain order current->root and reverses it once to chronological root->current before split_reply_branch. _materialize_selection sorts both branch_items and thread_items by chain_order (root=0), not only thread. The parity test now feeds the real service chain to _render_branch/_render_thread without reversed substitution.",
      "independent_probe": "real chain ids 5,4,3,2,1; branch_hops=3: branch [msg:3,msg:4,msg:5], thread [msg:1,msg:2]; materialized branch order 3,4,5; old _render_branch order 3,4,5; thread byte parity True.",
      "test": "test_branch_is_p0_projection_without_duplicating_thread and test_branch_and_thread_match_existing_renderers on real service chain; 16 URC2a passed."
    },
    "URC2A-R1-02": {
      "status": "CLOSED",
      "where": ["services/direct_context_composer.py:1641 _drop central guard", "services/direct_context_composer.py:2013 fragment_from_fact_row"],
      "fact": "Every _drop path now skips fragments with priority <= P0 before any removal, so tier-4/tier-3, secondary_summary and low_value_memory cannot drop current/reply-parent/branch/correction. The correction stays in the payload; overflow is explicit; the final P0-not-kept scan cannot add a dropped correction because it is kept.",
      "independent_probe": "episode rows old msg:1 and new msg:2 with Russian correction phrase; full has msg:2 priority=P0 correction=True memory_tier=4; tight budget=current+1 leaves current+msg:2; msg:1 dropped as irrelevant_background; msg:2 absent from dropped; overflow=True; included=18 > budget.",
      "test": "test_p0_correction_in_memory_tier4_survives_pressure; 16 URC2a passed."
    },
    "URC2A-R1-03": {
      "status": "CLOSED",
      "where": ["services/direct_context_composer.py:2010 fragment_from_fact_row"],
      "fact": "The producer accepts the canonical _build_rag_block tuple (origin, fact, rag_ts, author, item_id, ...) as well as dict/sqlite rows. A tuple with item_id msg:900 yields source_id msg:900, tg_message_id 900, ts 1000, author label Petya, memory tier 3 and background authority; dict id=7 still yields fact:7.",
      "independent_probe": "fragment_from_fact_row(('chat_history','kredit 348',1000,'Petya','msg:900','',False,'')) -> msg:900/900/tier 3; dict {'id':7,'text':'kredit','timestamp_utc':1000} -> fact:7.",
      "test": "test_fact_row_accepts_real_kept_tuple and tuple-based test_rag_and_episode_match_existing_renderers; 16 URC2a passed."
    },
    "URC2A-R1-04": {
      "status": "CLOSED",
      "where": ["services/direct_context_composer.py:1671 low_value_memory", "services/direct_context_composer.py:1674 separate ROLE_SELF_OUTPUT drop"],
      "fact": "Supporting self-output is dropped in a separate P2 pass before generic P2. Exact memory tier 2 survives the tested pressure; self-output is removed with reason_code low_value_memory.",
      "independent_probe": "current + exact memory tier 2 msg:701 + self-output bot_output:3; budget=current+exact+1: survivors current+msg:701; bot_output:3 dropped low_value_memory; exact not dropped.",
      "test": "test_exact_memory_outranks_supporting_self_output; 16 URC2a passed."
    }
  },
  "tests": {
    "urc2a": "16 passed: python -m pytest tests/test_ur_context_selection.py -q -p no:cacheprovider -k URC2a",
    "context_selection": "49 passed: python -m pytest tests/test_ur_context_selection.py -q -p no:cacheprovider",
    "affected_context": "327 passed: python -m pytest tests/test_ur_turn_engine.py tests/test_er08_limits_context.py tests/test_p0b_current_question_priority.py tests/test_asap2_boundary_marker.py tests/test_direct_l1_l1d_contract.py tests/test_evol_evidence_window.py tests/test_ur_context_selection.py tests/test_ur_bot_output_history.py -q -p no:cacheprovider",
    "direct_composer": "168 passed: python -m pytest tests/test_ur_d_writer.py tests/test_caps_tool_results.py tests/test_smart_exec_evidence.py tests/test_direct_context_composer_asap3.py tests/test_direct_context_scenarios_asap3.py tests/test_evol_reply_context_consumers.py -q -p no:cacheprovider",
    "py_compile": "services/direct_context_composer.py services/direct_chat_service.py tests/test_ur_context_selection.py exit 0",
    "diff_check": "git diff --check 368f35055..22f699016 exit 0",
    "assertions": "The new tests exercise the real current->root chain, a real correction in memory tier 4, a real kept tuple, and exact memory versus supporting self-output. The three old correction tests still assert P0/correction/compressible=False and old P3; no weakening.",
    "red_green": "The prior review independently reproduced the old failures; the new tests target those exact shapes and pass on the fixed candidate."
  },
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
  "map_status_fact": "requirements-map.json still shows the six rows PENDING with the stale pending_reason about build_context_selection being test-only; direct_chat_service.py:18036 calls it for initiative. No map edit was made.",
  "ready_for_2b": true,
  "pm_bind": false,
  "two_b_scope": {
    "live_switch": "_compose_user_content builds the full selection once with budget_tokens=0, subtracts fixed P0 once, calls allocate_selection for the active payload variant, materializes and returns provenance; fallback recompose uses allocate_selection on the same full selection.",
    "memory_leg": "one bounded build_memory_request + retrieve + collect_memory_fragments with address/reply-parent; URC2-RFL-01 if this cannot be added without regressing the accepted episode/RAG behavior.",
    "fail_open": "one fail-open to the old block path only on an exception, degraded=True; no silent loss and no second allocator.",
    "caps": "remove semantic caps from the active direct L2 path, keep safety caps; URC2-RFL-02 if allocate_budget cannot be confined to L1/fail-open.",
    "tests": "new tests/test_ur_c_2_live_wiring.py plus affected 311+89 suites; bind the six rows only after independent review.",
    "not_enabled_in_2a": true
  },
  "nonblocking_findings": [
    {
      "id": "URC2A-NB-01",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "services/direct_context_composer.py:2173/2241 collect_memory_fragments",
      "expected": "verbatim tier 2, graph fact tier 3, episode tier 4 are asserted directly",
      "actual": "the metadata is implemented, but no new test asserts collect_memory_fragments tiers directly; the tier test uses hand-built fragments",
      "disposition": "2b memory-leg test should cover the real collector output"
    },
    {
      "id": "URC2A-NB-02",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "services/direct_chat_service.py:4948 _materialize_selection self-output tail",
      "expected": "self-output tail is rendered from the actual ledger record shape by the injected row renderer",
      "actual": "test_self_outputs_merge_with_window_tail_by_time supplies a window-shaped dict for bot_output:2; actual ledger record fields content_text/sent_at are not exercised",
      "disposition": "2b must adapt the ledger source or test the actual shape"
    },
    {
      "id": "URC2A-NB-03",
      "severity": "Info",
      "status": "OPEN_NONBLOCKING",
      "where": "plans/features/unified-reply/requirements-map.json",
      "expected": "row status and pending_reason reflect the 2a milestone accurately",
      "actual": "six rows remain PENDING with a stale pending_reason; the candidate evidence calls them PARTIAL. No map edit was made by this candidate.",
      "disposition": "PM owns the map/status update; no product change in this review"
    },
    {
      "id": "URC2A-NB-04",
      "severity": "Info",
      "status": "CLARIFIED",
      "where": "plans/features/unified-reply/evidence/ur-c-2a/ur-c-2a-2026-11-24.md",
      "expected": "the live-payload claim states exactly which paths are unchanged",
      "actual": "the updated evidence acknowledges that the shared allocate_selection changes affect initiative consumers and says affected/initiative tests cover them; direct _compose_user_content remains unchanged. This is a clarification, not a 2a blocker.",
      "disposition": "keep the 2b live test explicit"
    },
    {
      "id": "URC2A-NB-05",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "services/direct_context_composer.py:2010 fragment_from_fact_row",
      "expected": "RAG facts use the A2 authority split: user fact primary, inference/graph background",
      "actual": "the producer defaults every fact to AUTHORITY_BACKGROUND; it exposes an authority parameter, but the tuple/dict tests do not classify a user fact as primary",
      "disposition": "2b must pass authority by origin or add a tested adapter; not a 2a blocker"
    }
  ],
  "rfl": [
    "URC2-RFL-01: canonical memory leg with address/reply-parent is not in 2a; if it cannot be added in 2b, UR-09.1 remains PARTIAL and the other five can close.",
    "URC2-RFL-02: if allocate_budget cannot be confined to L1/fail-open without a second owner on L2, 2b stops and returns to Architect; no hybrid.",
    "2b must pass the real current->root chain into _build_l2_selection_candidates and a chronological root=0 chain_order into _materialize_selection; source_index must cover ChainItem/row/fact tuple/ledger record.",
    "Summary head preface, current/reply overflow parts, history_supplement and the fixed P0 blocks remain outside 2a and are 2b materialization work.",
    "Rows remain PARTIAL; no VERIFIED; no whole UR-C closure.",
    "No deploy/SSH/LLM/live production trace; no owner QA is requested or assigned."
  ],
  "next_action": "2a is approved for the 2b live switch. Keep 2b scoped to the live switch, one canonical memory leg, fail-open only on exception, and removal of semantic caps with safety caps retained; keep the six rows PARTIAL until the 2b candidate-bound review. No deployment is authorized by this review.",
  "proof_limitations": [
    "Read-only re-review in the candidate worktree; no deploy/SSH/LLM/live production trace.",
    "Runtime proof is local pytest and local probes only; the 2b live payload does not exist yet.",
    "No owner QA is requested or assigned."
  ]
}
```
## 1. Кандидат и scope

- Повторно проверен tip **`22f699016`**, prior **`ac8220097`**, база **`368f35055`**; ветка `fix/ur-c-2-context-selection`, worktree чистый.
- Diff `ac8220097..22f699016`: только evidence, `services/direct_context_composer.py`, `services/direct_chat_service.py`, `tests/test_ur_context_selection.py`; product/test от базы +916/-24. Нет `direct_l1.py`, `mca_retrieval_context.py`, `bot_output_ledger.py`, `database.py`, DDL/ACL/UI/embedding/param_catalog.
- `direct_chat_service.py` имеет только один добавленный hunk перед `class DirectChatService`; `_compose_user_content` не изменён. Вызовов 2a-helpers вне тестов нет; live switch 2b выключен.

## 2. Закрытие R1-01..R1-04

### R1-01 - branch/thread на реальном порядке

`_build_l2_selection_candidates` принимает реальный `_collect_thread_chain` current->root и один раз разворачивает его в root->current перед `split_reply_branch`. `_materialize_selection` сортирует по `chain_order` (root=0) **и branch_items, и thread_items**, а не только thread. Parity-тест передаёт реальный service chain в `_render_branch`/`_render_thread` без reversed-подмены.

Независимый прогон: chain `tg:5..tg:1`, hops=3 даёт branch `msg:3,msg:4,msg:5`, thread `msg:1,msg:2`; материализованная ветка 3,4,5; старый `_render_branch` 3,4,5; thread byte parity True. **CLOSED.**

### R1-02 - P0 не вытесняется tier-drop

В `_drop` добавлен центральный guard: фрагменты с `priority <= P0` пропускаются до любой проверки бюджета. Это покрывает tier-4, tier-3, secondary_summary и low_value_memory; compression и overflow снимают только не-P0. P0-правка остаётся, overflow явный, silent loss нет.

Независимый прогон: episode old `msg:1` и new correction `msg:2` (P0, correction=True, tier 4), budget=current+1: выживают current+`msg:2`; `msg:1` уходит `irrelevant_background`; `msg:2` отсутствует в dropped; `overflow=True`; `included_tokens=18 > budget`. **CLOSED.**

### R1-03 - реальный kept tuple

`fragment_from_fact_row` принимает canonical tuple `_build_rag_block` `(origin, fact, rag_ts, author, item_id, ...)` и dict/sqlite row. Tuple `('chat_history','kredit 348',1000,'Petya','msg:900','',False,'')` даёт `msg:900`, `tg_message_id=900`, ts 1000, author label Petya, tier 3, background. Dict `{'id':7,...}` по-прежнему даёт `fact:7`.

RAG parity-тест теперь передаёт tuple в producer и tuple в `source_index`; блок `<RAG_Memory>` совпадает с `build_rag_context([fact])`. **CLOSED.**

### R1-04 - exact memory против supporting self-output

Добавлен отдельный drop `ROLE_SELF_OUTPUT` перед generic P2. Exact memory tier 2 не теряется под протестированным давлением; supporting self-output уходит с `low_value_memory`.

Независимый прогон: current + exact `msg:701` tier 2 + `bot_output:3`; budget=current+exact+1: выживают current+`msg:701`; `bot_output:3` dropped `low_value_memory`; exact не dropped. **CLOSED.**

## 3. Тесты и дискриминация

- `-k URC2a`: **16 passed**; полный `test_ur_context_selection.py`: **49 passed**.
- affected context suite: **327 passed**; direct/composer: **168 passed**.
- `py_compile` exit 0; `git diff --check 368f35055..22f699016` exit 0.
- Новые тесты бьют именно старые RED-формы: реальный current->root chain, P0-правка в tier 4, canonical kept tuple, exact memory против self-output; `test_branch_and_thread_match_existing_renderers` больше не подменяет вход старых рендереров reversed-списком.
- Три старых correction-теста по-прежнему проверяют P0 + `correction=True` + `compressible=False` и old P3; ослабления нет.

## 4. Rows / 2b / RFL

- Шесть строк `UR-09.1`, `UR-09.2`, `UR-09.6`, `UR-09.7`, `UR-11.6`, `UR-BAN-04` - **PARTIAL**; VERIFIED нет, whole UR-C нет; row binding не выполнять в 2a.
- `requirements-map.json` фактически держит их в **PENDING** с устаревшим `pending_reason`; карта не правилась, это поле PM.
- 2a готова к 2b: live switch в `_compose_user_content` (полная selection budget=0, fixed-P0 один раз, `allocate_selection`, материализация, provenance, fallback на той же full selection), memory leg с адресом/reply-parent, fail-open только на исключении, снятие смысловых caps при сохранении safety caps, live-wiring тесты.
- `URC2-RFL-01` (memory leg) и `URC2-RFL-02` (`allocate_budget` только L1/fail-open) остаются за 2b. В 2b также: передавать реальный current->root chain в producer и хронологический root=0 `chain_order` в materializer; закрыть `source_index` для ChainItem/row/fact tuple/ledger; вынести summary head/overflow parts/history_supplement/fixed P0 в материализацию 2b.
- Nonblocking: `URC2A-NB-01` (collect_memory_fragments tiers без прямого теста), `URC2A-NB-02` (форма реального ledger source), `URC2A-NB-03` (PENDING/устаревший map), `URC2A-NB-04` (уточнение про initiative в evidence - CLARIFIED), `URC2A-NB-05` (authority RAG facts: default background, 2b должен классифицировать user fact primary).
- Нет deploy/SSH/LLM/прод; owner QA не требуется и не назначался; новых gate/порогов/промпт-ослаблений нет.