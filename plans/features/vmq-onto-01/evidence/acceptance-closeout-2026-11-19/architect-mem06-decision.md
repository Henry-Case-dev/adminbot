# VMQ-MEM-06 — architecture decision after close-out review r1

Session: `ses_e0d91b668ffecbkP3yILUniiSo` (Architect subagent), model **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`).
Date: **2026-11-19 18:23 +12:00** (UTC+12). Mode: **read-only on product code/tests**; the only write is this
artifact; no SSH, no production, no deploy, no commit, no map/status edits. Statuses are not raised.

```json
{
  "row": "VMQ-MEM-06",
  "verdict": "ARCH_REUSE_CONFIRMED",
  "candidate": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "base": "e6239230656dd807ba1ba63a9913a86c09ccefef",
  "product_change_required": false,
  "g1": "explicit_limit_no_gap",
  "g4": "explicit_limit_no_gap",
  "g2": "agent_owned_read_only_run_required",
  "conditions": [
    "bind_g1_g4_thematic_acceptance_wording",
    "g2_read_only_run_passes",
    "independent_reviewer_re_review"
  ],
  "row_status_after_decision": "PENDING",
  "next_action": "run_g2_read_only_harness"
}
```

## 1. Reviewed base and why the deployed-generation trace still applies

| Object | Exact value |
|---|---|
| Production 2.58.219 | `0fce97a14338521a24d94f560e896ebcb19f9492`; content `f80cba08ff6c444395753e77885ea2e37e2f308f`; base `e6239230656dd807ba1ba63a9913a86c09ccefef`; schema 48, DDL 0 |
| Code anchor of the close-out trace | `f68e7631dede326995b985bf8c3849d62def1bcb` (2.58.217) |
| Close-out docs | `cd6cd28eb4ee7838a244dde458b7768a6b0b8fd2` (branch `master`) |
| Review r1 | `3c0bc5ce43761ec843ce1cc19ebaa5195054a518`; verdict MEM-06=PENDING |
| Main checkout HEAD | `985f2deb26ae3ab10796e5d5274f8430565f8340` |
| Map row | `plans/features/vmq-onto-01/requirements-map.json` → `additional_requirements[req_id=VMQ-MEM-06]`, status **PENDING**, `closeout_docs_2026_11_19.status=PENDING` |
| Close-out doc sha256 | `architect-e2e-path.md` = `00129768a22e6cfcfe28a75f212241bb6c303cf6ecb9cd141581c845cc26707f` (same blob at `cd6cd28e` and HEAD) |

`0fce97a14` is the tip of `release/vmq-time09-2.58.219`, **not** an ancestor of `master`. All product
claims below were read from the exact blob (`git show 0fce97a14:<path>`, `git grep 0fce97a14`), not from the
working tree.

**Diff proof (why the f68 trace is valid for 0fce):**

| Command | Result |
|---|---|
| `git diff --stat f68e7631d 0fce97a14 -- services/direct_chat_service.py services/mca_retrieval_context.py` | 2 files, **+48/−20**; full diff = VMQ-TIME-09 `trace_id` plumbing only (no selection/rank/limit/refs/text change) |
| `git diff --stat f68e7631d 0fce97a14 -- services/database.py services/lore_compiler_service.py services/tool_router.py services/tool_schemas.py services/payload_builder.py services/turn_trace.py` | **empty** |
| `git diff --stat e6239230 0fce97a14 -- services/direct_chat_service.py services/mca_retrieval_context.py` | the same **+48/−20** (TIME-09 trace only) |

Consequence: the memory/retrieval/Lore logic of 0fce is identical to the 2.58.217 anchor except for
`trace_id` fields and the QRNG F-01/version commits. Only line numbers shift in the two TIME-09 files.
The review's code-seam checks on `e6239230` transfer; this decision re-anchors them on 0fce.

## 2. What was verified on actual `0fce97a14` code

| # | Claim | Actual anchor at 0fce | Result |
|---|---|---|---|
| 1 | One retrieval contract | `services/mca_retrieval_context.py:2516 async def retrieve`; `git grep -n "async def retrieve(" 0fce97a14 -- services` = **1** | confirmed; no second router |
| 2 | One fact-channel implementation | `services/summary_memory.py:5846 retrieve_fact_candidates`; grep = **1** | confirmed |
| 3 | Base direct-RAG request | `services/direct_chat_service.py:14923 _rag_retrieve` → `:14943-14957 RetrievalRequest(mode="specific", channels=("vector",), preserve_channel_order=True, include_self/include_direct_reply=True, scope="auto", no time_from/time_to)`; constants `:14664 _RAG_FACT_CHANNELS=("vector",)` | confirmed; base slice has no temporal predicate |
| 4 | Period fill is the same `retrieve` | `:14672 _RAG_PERIOD_CHANNELS=("lexical","vector")`, `:14678 _RAG_PERIOD_POOL=32`, `:14683 _RAG_PERIOD_SLOT_DIV=5`; gate `:14781-14806`; second call `:14850-14859`; `select_period_rows` `:14867`; append `:14907` | confirmed; slots `limit//5`; `replace_allowed` gate; only missing years |
| 5 | Episodes use the same `retrieve` | `:11038 _build_old_episodes` → `:11121 await _mca_rc.retrieve(...)` with `mode="history"`, `top_k=8`; consumer accepts only `entity_type=="message"` at `:11149`; spans `:11239-11244`; years `:11245-11258` | confirmed; L6 loss is the consumer filter, not a second search |
| 6 | Coverage/overview | `mca_rc:2401 build_retrieval_overview`, `:2434 overview_bundle_slots`, `:2492 apply_overview_to_bundle`; consumer `direct_chat_service.py:1043 _bundle_scoped_slice` prints coverage `:1083-1087`, independent periods `:1088-1092`, counterexamples `:1093-1099`, limitations `:1100-1103` | confirmed; coverage reaches L1 (`:8437 memory_hints`) and the bundle, **not** Writer text |
| 7 | ONTO-01 in the path | `mca_rc:2298 _semantic_hints`, `:2113 RetrievalOverview`, `:2139 semantic_hints` field, `:2484`/`:2512` bundle slots; stage event counts hints at `:3185`; `git grep semantic_hints 0fce97a14 -- services` = only `mca_rc` (+ tests) | confirmed: typed projection only; no candidate expansion, no Writer text |
| 8 | Source refs / chat scope | `direct_chat_service.py:891 _REF_ID_RE = (tg\|msg\|fact):\d+`, `:892 _BUNDLE_BLOCK_MAX_REFS=20`; `:12242 _build_evidence_bundle`, refs from `Conversation_Branch/Thread` + `RAG_Memory` at `:12269-12277`; v2 resolve `:12389-12409` → `services/database.py:6112-6133 resolve_source_ref_ids` with `WHERE chat_id = ?` (`:6123`) | confirmed for bundle refs; episodes are outside (see G4) |
| 9 | Writer payload | `:11298 _compose_user_content` candidates; `:6281 build_messages(system_prompt, user_blocks, time_line=...)`; `services/payload_builder.py:17 build_messages` = system + one user block; bundle/overview/L1 text not appended | confirmed: Writer sees block text (`<RAG_Memory>`, `<Old_Episode>`, …), not coverage/hints |
| 10 | Episode provenance | `:2678 _sel_row_ids` / `:2693 _sel_block` (`source_ids`, `first_ts`, `last_ts`, `years`); `services/turn_trace.py:804 _sel_block`, `:846-857` years, `:1238 note_selection` | confirmed: episode sources are in the turn trace, same chat by construction (`get_messages_around(chat_id, …)` `:11167/:11171`) |
| 11 | TIME-09 delta | `web/api/routes.py:1839 _TURN_BLOCK_SCHEMA` (+`years`, `years_present`), `:1863 _TURN_PERIOD_SCHEMA`, `:1913 _TURN_RETRIEVAL_SCHEMA`, `:2138 _turn_block_view`, `:2217 _turn_retrieval_view`, `:2648 direct_turn_diagnostics`, `:2754-2755` attach; `web/static/status-analytics.js:145 writerBlocks`, `:203 _runView`, `:283 view` | confirmed: per-run observation surface; no selection/Writer-text change |

**Per-class loss points (A2, 18.11) — unchanged by the 0fce diff:**
L1 base slice without date; L2 `replace_allowed` gate (`auto_full_slice`); L3 slots `limit//5`; L4
`dropped_budget`; L5 subject/lexical threshold; L6 episode priority + consumer's `entity_type=="message"`
filter; L7 unavailable vector leg / operative profile. The A2 numbers are in
`plans/features/vmq-onto-01/evidence/vmq-mem/harness-deployed-2.58.217/` (§4.1–§4.4, §4.6); the 0fce diff
does not touch them.

**Honest precision note on L6.** The close-out doc says `ordered[:limit]` gives 8 episode slots. At 0fce,
`mca_rc:480 _HISTORY_EPISODE_SLICE_DIV=2` and `:3053-3070` cap episodes at `limit//2` when `rest` is
non-empty; if all candidates are episodes, the `rest=[]` branch still returns `eps[:limit]`. The A2 artifact
does not record the local `skipped` dict, so the exact 8-vs-4+4 split is not machine-proven. The conclusion
(`Old_Episode_plain` empty, `hits=0`) is measured. G2 must record candidate composition and, if available,
the `skipped` counters; do not repeat the “8 slots” claim without that data.

## 3. G1 decision — ONTO-01 hints are not in the Writer payload

**Verdict: not a contract gap for VMQ-MEM-06; explicit limit, no product code.**

Why the trace suffices:

1. The row acceptance lists ONTO-01 as a **component of the single `retrieve()`**, not as a content type of
   the Writer payload. `retrieve()` demonstrably builds the bounded overview (`:2401`) with
   `RetrievalOverview.semantic_hints` (`:2113/:2139`) and the stage event records `overview.hints`
   (`:3185`). ONTO-01 is therefore inside the one retrieval contract, not a second router.
2. ONTO-01's accepted contract is **typed definitions/constraints** (O-04), not candidate expansion:
   `tests/test_memory_unified_retrieval.py:518 test_semantic_hints_do_not_change_candidates` locks
   candidates/entity ids unchanged; `mca_rc:1123-1129` documents the projection as “hint, not router”.
3. Coverage/hints are delivered to L1 (`direct_chat_service.py:8437 memory_hints`) and to the in-memory
   bundle (`:2492 apply_overview_to_bundle`), but `_bundle_scoped_slice` (`:1043-1114`) never prints
   `semantic_hints`, and `build_messages` (`:6281`) only receives `user_blocks`. A Writer-text delivery of
   hints would be a **new product behavior/prompt surface**, not a missing seam of this row; it would need
   its own product decision and prompt/release checks.
4. A “minimal” change to add hints to `_bundle_scoped_slice` would not even reach the Writer: that function
   is called only for the **L1 planner** (`:8437`). Reaching the Writer would require a new user block and a
   new injection policy — clearly outside MEM-06.

Rejected alternative (for the record): add a `semantic_hints` section to `_bundle_scoped_slice`
(`services/direct_chat_service.py`) — rejected: it changes the L1 instruction surface, not the Writer, and
would present typed definitions as evidence without a product requirement.

## 4. G4 decision — `<Old_Episode>` is outside the evidence-bundle refs

**Verdict: not a contract gap; intentional limit/precedence, no product code.**

Why the trace suffices:

1. The evidence bundle is a **citable-evidence reference contract**, not a manifest of every rendered block:
   `_build_evidence_bundle` (`:12242`) parses `tg:|msg:|fact:` from `Conversation_Branch/Thread` +
   `RAG_Memory` (`:12269-12277`), caps branch/evidence lists at 20 (`:892`), and resolves existing refs
   same-chat via `resolve_source_ref_ids` (`:12389-12409` → `database.py:6123`). It is intentionally
   bounded; `selected_refs` also adds the current message.
2. `<Old_Episode>` is a **P0 verbatim corpus block**. Its provenance is the episode span in the turn trace:
   `stats["spans"]` with `source_ids`, `first_ts`, `last_ts` (`:11239-11244`) and `years` (`:11245-11258`);
   `_sel_block` (`:2693-2729`) / `turn_trace._sel_block` (`:804`) put the same ids in
   `direct_turn_selection`. `get_messages_around(chat_id, …)` (`:11167/:11171`) enforces the same chat.
   A source id from the span resolves to the original row/message in that chat; the episode block does not
   need a second ref system.
3. Adding episode messages to bundle refs would: change `context_version` (it hashes `selected_refs`,
   `mca_rc:358-378`), consume the per-list 20-ref cap and potentially evict RAG fact refs, and require a new
   span→ref policy (all messages? anchor? cap) that MEM-06 does not define. That is a new contract, not a
   minimal repair.
4. This is consistent with P0-HA isolation: episode material is a separately tagged P0 block and must not be
   turned into generic evidence items that compete with the full-range account.

Rejected alternative (for the record): parse `<Old_Episode>` in `_build_evidence_bundle` and append its
`msg:`/`tg:` refs to `evidence_refs`/`selected_refs` (`services/direct_chat_service.py`) — rejected:
changes `context_version`, cap pressure, and episode-ref granularity; the existing span trace already
provides same-chat provenance.

**Precision note (source refs under speech projection).** The direct turn passes a `SpeechProjection`
(`:5257`, `:5318`), and under `flags.context_speech_projection` the RAG header may render a run label instead
of `fact:<id>` (`summary_memory.py:2424-2432`; `canonical_context.py:723/746`). In that state
`_build_evidence_bundle` may parse **zero** `fact:` refs from `<RAG_Memory>`. This is not a MEM-06 blocker:
the same-chat provenance remains `out_memory["source_ids"]`/`grounds` (`:15520-15530`) and the bundle refs
when present. G2 must record the projection state and both counts; the acceptance wording below must not
claim bundle refs are the only source-ref path.

## 5. G2 — exact run contract (the only missing evidence)

**Owner:** Builder/Reviewer/DevOps agent (read-only). **Not owner QA.** **Nonblocking** for unrelated work;
it is the closure dependency of MEM-06 only. No product code, no LLM, no Telegram, no writes to production.

### 5.1 Data and environment

- One consistent snapshot via `sqlite3.Connection.backup` from a source opened `mode=ro` (the A2 method),
  `PRAGMA quick_check`, `user_version`, sha256; gzip only for transfer; check free space before (≥6 GiB).
  Do **not** copy a live DB file; do **not** leave the snapshot on production — delete it, its `-wal`/`-shm`
  and helpers after the run; keep compact JSON/hashes only.
- Chat: `-1002661910336` (same as A2).
- Code: worktree at `0fce97a14` (or content `f80cba08`), `.venv` Python 3.12, `sqlite-vec` loaded, hot cache
  empty → factory gates; LLM/embedding clients replaced by a failing stub; no network.
- Record effective gates: `MCA_RETRIEVAL_CONTEXT_ENABLED`, `MCA_EVIDENCE_BUNDLE_ENABLED`,
  `MCA_TYPED_RERANKER_ENABLED`, the community-channel gate, telemetry/event contract, speech projection
  flag.
- Base harness: reuse `plans/features/vmq-onto-01/evidence/vmq-mem/harness-slice-d-2026-11-15/measure.py`
  (method-level, no LLM);
  add only a small G2 probe for the Lore material/overview/bundle. Do not create a new pipeline or test
  platform.

### 5.2 Part A — retrieval classes (sanity on 0fce; expected shape from A2)

Queries: the A2 eight (`A1_auto`, `A1_historical`, `A1P_auto`, `A1P_historical`, `D_2023`, `T2_auto`,
`T2_plan_hist`, `T3_current`) plus `Old_Episode_2023`, `Old_Episode_plain`; profile classes P1/P2/P3 use the
A2 people probe `"что ты знаешь про <top author_name>?"` for uids `485008070`, `138811255`, `1313107079`
if cheap. Record per class:

```json
{"query_sha256": "...", "rows": 10, "row_years": {"2026": 10},
 "period": {"policy": "...", "replace_allowed": 0, "period_skipped": "...", "pool": 0,
            "kept": 0, "historical_quota": 0, "multi_year_quota": 0,
            "dropped_subject": 0, "dropped_budget": 0, "dropped_status": 0,
            "dropped_out_of_target_year": 0, "dropped_unknown_year": 0,
            "vector_leg": "...", "vector_rows": 0},
 "writer": {"rag_rendered": true, "rag_years": {"2026": 10}, "rag_chars": 1003,
            "episode_rendered": false, "episode_years": {}, "episode_skip": "empty"},
 "old_episode": {"period_intent": "...", "year_window": [], "hits": 0, "messages": 0,
                 "spans": [{"source_ids": [], "source_count": 0,
                            "first_ts": 0, "last_ts": 0}],
                 "years": {}, "empty": true,
                 "candidate_composition": {"episode": 8, "graph_fact": 0, "message": 0}}}
```

`candidate_composition` is one extra read-only `retrieve()` with the same `RetrievalRequest`
(`mode="history"`, `top_k=8`, `reply_depth=0`), grouped by `entity_type`/`channel` (counts only). It makes
L6 exact without product changes.

**`MEM06-THEMATIC` component probe:** one read-only
`retrieve(RetrievalRequest(chat_id=<chat>, query=<A1 query>, mode="thematic", top_k=8))`; record
`channels_used`, candidate count, `status`/`reason_code`, and the `community` count. This exercises the
existing `thematic` mode/community contract (the row's “тематические линии” as it exists in code), not a
dedicated multi-year line (VMQ-MEM-03).

Expected shape (not exact counts; corpus changed since 18.11):

| Class | Expected | Failure signal |
|---|---|---|
| `A1_auto` / `A1P_auto` | rows 10, all 2026; `replace_allowed=0`; `period_skipped` in `auto_full_slice/auto_thin_slice/auto_no_replace`; `Old_Episode_plain` empty | any pre-2026 base row; period fill silently replacing current |
| `A1_historical` / `A1P_historical` | 2026 majority + ≥1 pre-2026 row; pool>0, kept>0; `dropped_budget`/`dropped_subject` recorded | no pre-2026 row; no pool/kept |
| `D_2023` | ≥1 2023 row; `replace_allowed=1`; other-year rows only with `dropped_out_of_target_year>0` | 2023 absent; 2024/2025 mixed in without a drop reason |
| `T2_plan_hist` | same as historical; plan signal `plan_act` recorded | plan signal ignored |
| `T3_current` | rows 10, all 2026; no fill (current question) | old rows replace current |
| `Old_Episode_2023` | non-empty; only 2023; spans with source_ids | 2025/2026 mixed in |
| `Old_Episode_plain` | empty (A2 baseline); candidate composition explains why | non-empty without explanation |

### 5.3 Part B — Lore material (the actual G2 gap)

Call the two existing readers **without LLM synthesis**, exactly as `LoreCompilerService.compile` does
(`services/lore_compiler_service.py:116/137`):

```python
graph = await db.lore_graph_slice(chat_id, topic, depth=2, max_facts=30)
match = build_fts_query(topic_tokens(topic))
dense = await db.lore_dense_dialogs(chat_id, match, max_dialogs=3,
                                    window_minutes=30, since_ts=0)
```

Topics (bounded to two, both recorded): `"шизы конфы"` and the A1 query
`"напиши юмористический рассказ об основных шизах конфы"` (the A1 topic variant). Render with the same
`_graph_facts`/`_dialog_pairs` + `SpeechProjection` (no `llm.generate`) to get the exact line/char counts.
Record:

```json
{"topic": "...", "topic_tokens": ["..."],
 "graph": {"nodes": 61, "edges": 120, "facts": 1,
           "fact_years": {"2026": 1}},
 "dense": {"total": 0, "earliest": 0, "latest": 0, "dialogs": 3, "rows": 0,
           "row_years": {}, "windows": [{"start": 0, "end": 0, "rows": 0,
                                          "years": {}}]},
 "rendered": {"graph_lines": 0, "dialog_lines": 0, "chars": 0},
 "included_last_ts": 0}
```

Expected shape: `dense.dialogs=3`; `dense.rows>0`; `row_years` includes **at least two pre-2024 years**
(the 2.58.179 §7 shape: 2022×72, 2023×47, 119 rows; exact counts will drift). `graph.facts` may be 2026-only.
Failure: `dense.rows=0`, no pre-2024 year, or fewer than 3 windows → report `fail`, do not close MEM-06.

### 5.4 Probes for G1/G4 (machine-checkable)

- **G1:** for a query with a known subject/project, call `_rag_unified_rows(..., include_overview=True)`,
  record `overview.state`, `len(overview.semantic_hints)`, `bundle.semantic_hints` after
  `apply_overview_to_bundle`, and check that no hint `text`/`label` substring appears in the
  `build_messages` payload. Assert candidates with/without hints are identical (the existing test is the
  minimum; the probe is a runtime confirmation).
- **G4:** build the bundle from actual `user_blocks` containing `<RAG_Memory>` + `<Old_Episode>`; record
  `bundle.evidence`/`selected_refs` counts and `episode_refs` (expected 0); record `episode_source_ids`
  count; resolve 5 sampled episode ids against `smart_messages` with the same `chat_id` (expected 5/5).
  Record the speech-projection state and `bundle.fact_refs` separately (labels vs `fact:` refs).

### 5.5 Evidence format and assertions

- `plans/features/vmq-onto-01/evidence/vmq-mem/harness-deployed-0fce97a14/g2-mem06.json` — compact,
  no message/fact text, only ids/counts/years/timestamps/hashes.
- `.../g2-mem06-summary.md` — command, candidate SHA, snapshot SHA, chat id, topics, tables, per-assertion
  `pass|fail|not_executed`, honest limitations.
- `.../g2-mem06-hashes.txt` — snapshot/harness sha256.
- Assertion ids: `MEM06-A1-AUTO`, `MEM06-A1-HIST`, `MEM06-A1P-AUTO`, `MEM06-A1P-HIST`, `MEM06-D2023`,
  `MEM06-T2-AUTO`, `MEM06-T2-PLANHIST`, `MEM06-T3-CURRENT`, `MEM06-OLD23`, `MEM06-OLDP`,
  `MEM06-P1`, `MEM06-P2`, `MEM06-P3`, `MEM06-THEMATIC`, `MEM06-LORE-GRAPH`, `MEM06-LORE-DENSE`,
  `MEM06-G1-HINTS`, `MEM06-G4-REFS`, `MEM06-CHAT-SCOPE`. Each has `expected`, `actual`, `status`.
- If the snapshot cannot be taken, publish `not_executed` with the exact technical reason; MEM-06 stays
  PENDING. Do not substitute the 2.58.179 numbers for a new run.

## 6. Interaction with VMQ-TIME-09 per-run coverage UI

**It is an observation surface, not a MEM-06 closer.** It helps in three concrete ways and no more:

1. `direct_turn_selection.blocks[].years` now projects **Writer** block years for `rag` and `episode`
   separately (`web/static/status-analytics.js:145 writerBlocks`), including `rendered=false` +
   `skip_reason`. This is a per-run check of G5 (“coverage is visible in the admin at the Writer-block
   level”), not coverage text in the Writer payload.
2. `mca07_retrieval` events are linked by `trace_id` and projected as per-call `years`/`excluded`
   (`routes.py:2217`, `:2754`); `period_selection` is filtered out, and the period data stays in
   `selection.memory_period`. This makes L1/L3/L4/L5 visible per run after a real turn.
3. It does **not** show ONTO hints, episode source ids, or the Lore material. `mca07_retrieval` is not
   emitted by `lore_graph_slice`/`lore_dense_dialogs`, so the creative asymmetry remains a G2 harness
   question. Its production path is not yet observed (`live_turn: no_real_turn` in the 2.58.219 deploy
   evidence); do not cite the UI as production proof. Do not reopen TIME-09 scope.

## 7. Binding acceptance wording (docs-only; no code)

Recommended amendment for the `VMQ-MEM-06` row (PM/Orchestrator to bind; this artifact does not edit the map):

> **VMQ-MEM-06 acceptance (binding clarification).** Architect traces on actual code the path
> `question → one retrieval contract retrieve() → coverage/overview → source-ref/chat-scope validation →
> Writer payload`. The single contract covers the base GraphRAG fact channel, period fill, the episode path
> (`mode="history"`), the existing `thematic` mode/community contract where applicable, and the ONTO-01
> overview projection. **ONTO-01 contribution** is typed definitions/constraints in the same
> retrieve/overview/bundle (`RetrievalOverview.semantic_hints`, stage `overview.hints`); it does not add
> candidates and is not rendered into the Writer text. **`<Old_Episode>`** is a P0 verbatim block outside
> the bundle's per-list 20-ref caps; its provenance is the episode span (`source_ids`, `first_ts`, `last_ts`) in
> `direct_turn_selection`, same chat by construction. A dedicated multi-year thematic-line entity is
> VMQ-MEM-03, not this row. For the five classes (A1/A1P/D/T2/T3) and P1–P3 the trace shows loss points
> L1–L7; the creative asymmetry is the existing Lore builder outside `retrieve()`. No second router,
> separate summary pipeline, or phrase dictionaries in the route. G2 evidence: `<path/sha>`.

If the Reviewer insists on a **literal** “thematic line” object or on ONTO hints as Writer text, MEM-06
cannot close under the current code: the former is VMQ-MEM-03 (`REAL_GAP`), the latter is a new product
slice. The recommended reading above is consistent with the approved MEM-08 inventory and the existing
M-04/O-04 contracts.

## 8. Write scope, dependencies, risks

| Item | Value |
|---|---|
| Product write scope | **none** |
| Evidence write scope | `plans/features/vmq-onto-01/evidence/vmq-mem/harness-deployed-0fce97a14/` (G2 artifacts); link from the close-out doc/map by Orchestrator |
| Docs binding | row acceptance clarification + G2 artifact reference; PM/Orchestrator, no product code |
| Dependencies | read-only DB copy (DevOps/Builder); existing A2 harness; Reviewer re-review. No dependency on TIME-09 live turn; no owner QA |
| Release implications | none; G2 is evidence-only, no deploy/version/schema change |
| Risks | corpus drift (use shape, record actuals); vector leg `compat_not_proven` (do not claim semantic retrieval); L6 8-vs-4+4 not machine-proven (record composition); speech projection can zero bundle `fact:` refs (record both paths); literal wording of “thematic lines”/ONTO (bind the clarification) |
| Rollback | none (read-only); if G2 fails, row stays PENDING, no product state changed |

## 9. Residual gaps (explicit, not hidden)

| ID | Gap | Disposition |
|---|---|---|
| R1 | Dedicated multi-year **thematic line** does not exist as an entity; `thematic` is a retrieval mode/community channel, episodes are `lore_stories` | MEM-03 owns it (`REAL_GAP`); MEM-06 must not claim it. Recommended wording in §7; literal reading blocks MEM-06 on MEM-03 |
| R2 | L6 “8 episode slots” wording vs `_HISTORY_EPISODE_SLICE_DIV=2`; A2 has no `skipped` counters | G2 records candidate composition; correct the doc if the split differs. Conclusion (empty plain episode) is measured |
| R3 | G3 (four-stage candidate→accepted→rendered→Writer table for all blocks) remains TIME-04 | Not a MEM-06 blocker; TIME-09 covers Writer/retrieval per run, not all stages |
| R4 | G5: coverage is in L1/bundle/trace, not in Writer text | Accepted limit; TIME-09 makes it visible in the admin; a payload-text version is a separate product slice |
| R5 | Vector leg `compat_not_proven`, `vector_rows=0` in A2 | Environment limitation; L7 is reported honestly, not a code contract |
| R6 | Speech projection may replace `fact:` refs with labels; bundle `fact_refs` can be 0 | G2 records projection state; provenance remains `out_memory.source_ids`/`grounds`; wording does not claim bundle refs are universal |
| R7 | TIME-09 production per-run path not yet observed (`live_turn: no_real_turn`) | TIME-09’s own postdeploy wait; not MEM-06 evidence; do not cite as proof |

## 10. Commands / results (reproducible, read-only)

| Command | Result |
|---|---|
| `git rev-parse HEAD; git status --short` | HEAD `985f2deb2`; untracked third-party files only (not touched) |
| `git merge-base --is-ancestor 0fce97a14 HEAD` | **not ancestor**; release branch `release/vmq-time09-2.58.219`; inspected via `git show` |
| `git diff --stat f68e7631d 0fce97a14 -- services/direct_chat_service.py services/mca_retrieval_context.py` | 2 files, +48/−20 (TIME-09 trace only) |
| `git diff --stat f68e7631d 0fce97a14 -- services/database.py services/lore_compiler_service.py services/tool_router.py services/tool_schemas.py services/payload_builder.py services/turn_trace.py` | empty |
| `git grep -n "async def retrieve(" 0fce97a14 -- services` | 1 (`mca_rc:2516`) |
| `git grep -n "def retrieve_fact_candidates" 0fce97a14 -- services` | 1 (`summary_memory:5846`) |
| `git grep -n "semantic_hints" 0fce97a14 -- services` | only `mca_rc` (2113/2139/2298/2401/2434/2465/2484/2492/2512/3185) + tests |
| `git show 0fce97a14:services/direct_chat_service.py` ranges `1043-1114, 11038-11258, 12242-12277, 14691-14958, 15201-15533, 15535-15632` | confirmed the anchors in §2 |
| `git show 0fce97a14:services/mca_retrieval_context.py` ranges `1319, 1341, 1361, 2113-2139, 2298, 2401-2512, 2516, 3008-3072, 3185-3193` | confirmed |
| `git show 0fce97a14:services/database.py` ranges `6112-6133, 9725-9986` | confirmed same-chat resolver + Lore readers |
| `git show 0fce97a14:web/api/routes.py` ranges `1839-1919, 2138-2285, 2648-2755`; `web/static/status-analytics.js` `1-6, 145-162, 203-235, 283-351` | confirmed TIME-09 observation surface |
| `py` read of `requirements-map.json` `additional_requirements[VMQ-MEM-06]` | status PENDING; acceptance text; closeout remaining G1/G2/G4 |
| `py` read of `evidence/vmq-mem/harness-deployed-2.58.217/measure.json` + `summary.md` | A1–T3 years, `Old_Episode_plain` `hits=0`, `vector_leg=compat_not_proven` |
| `git cat-file blob 985f2deb2:.../architect-e2e-path.md` → sha256 | `00129768...` (matches the review binding) |

No pytest/Playwright/LLM/production run was executed in this decision. The G2 run is specified, not done.

## 11. Disposition / next action

| Row | Status after this decision | Reason |
|---|---|---|
| `VMQ-MEM-06` | **PENDING** | Architecture reuse confirmed; closure requires G2 evidence + binding wording; no product code |
| `VMQ-MEM-05` / `VMQ-MEM-08` | unchanged (approved by review r1) | out of scope |
| `VMQ-MEM-03` | unchanged (REVIEW/REAL_GAP) | thematic-line owner; not reopened |
| `VMQ-TIME-09` | unchanged (READY_FOR_LIVE / postdeploy wait) | observation surface only; not reopened |

**Next single action:** run the G2 read-only harness on a fresh `0fce97a14` DB copy (agent-owned; no product
code), publish `g2-mem06.json` + summary + hashes, then bind the §7 wording and send MEM-06 to the Reviewer.
No release, no VERIFIED, no owner QA.
