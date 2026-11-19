# VMQ-MEM-06 — G2 read-only evidence

- Generated (local): 2026-11-19 07:55:55 +0000
- Mode: **snapshot**
- Command: `plans/features/vmq-onto-01/evidence/vmq-mem/harness-deployed-0fce97a14/measure_g2.py --db /tmp/g2-snapshot-r2.db --chat-id -1002661910336 --out /tmp/g2-out-r2 --code-root /tmp/g2-worktree`
- Candidate SHA: `0fce97a14338521a24d94f560e896ebcb19f9492`
- Code root HEAD: `9073080a442993c6517b93a0fe809351ef73f993`
- Product diff vs candidate: `clean`
- Snapshot SHA-256: `a85b79e213142b3bf3799e06249ee9787d07d51e60c1b9d94b7e5d16eee90790`
- Snapshot quick_check: `ok`; user_version: `48`
- Chat: `-1002661910336`
- Environment: Python `3.12.3`; sqlite-vec `0.1.9`; sqlite_vec_loaded=`True`; off_reason=`embed`; vec_ok=`False`
- Effective gates: `{"canonical_attribution": true, "community_active": 1, "community_builds": 1130, "episodes": true, "event_contract": true, "evidence_bundle": true, "memory_communities": true, "provenance": true, "retrieval_context": true, "speech_projection": true, "sqlite_vec_loaded": true, "sqlite_vec_off_reason": "embed", "telemetry_store": true, "typed_reranker": true, "vec_dim": null, "vec_ok": false}`
- Topics: `шизы конфы`, `напиши юмористический рассказ об основных шизах конфы`
- Tables: `{"edges": 74584, "graph_facts": 33185, "graph_facts_fts": 33185, "lore_stories": 16, "mca_community_builds": 1130, "mca_community_members": 7885020, "mca_embedding_index_generations": 3, "mca_source_refs": 50169, "nodes": 36471, "smart_messages": 2095563, "smart_messages_fts": 2095563}`

## Assertions

| ID | Status | Expected | Actual (counts/hashes only) |
|---|---|---|---|
| `MEM06-A1-AUTO` | **pass** | rows=10 all 2026, replace_allowed=0, period_skipped auto*, Old_Episode_plain empty | `{"old_episode_plain_empty": true, "period_skipped": "auto_full_slice", "replace_allowed": 0, "row_years": {"2026": 10}, "rows": 10}` |
| `MEM06-A1-HIST` | **pass** | 2026 majority + >=1 pre-2026, pool>0 kept>0, drop counters recorded | `{"dropped_budget": 11, "dropped_subject": 14, "kept": 2, "pool": 16, "pre_2026": 2, "row_years": {"2023": 1, "2024": 1, "2026": 8}, "rows": 10}` |
| `MEM06-A1P-AUTO` | **pass** | rows=10 all 2026, replace_allowed=0, period_skipped auto* | `{"period_skipped": "auto_full_slice", "replace_allowed": 0, "row_years": {"2026": 10}, "rows": 10}` |
| `MEM06-A1P-HIST` | **pass** | 2026 majority + >=1 pre-2026, pool>0 kept>0, drop counters recorded | `{"dropped_budget": 0, "dropped_subject": 14, "kept": 2, "pool": 16, "pre_2026": 2, "row_years": {"2023": 1, "2024": 1, "2026": 8}, "rows": 10}` |
| `MEM06-D2023` | **pass** | >=1 2023 row, replace_allowed=1, foreign-year period rows only with drop reason | `{"dropped_out_of_target_year": 0, "foreign_years": [], "replace_allowed": 1, "row_years": {"2023": 1, "2026": 8}}` |
| `MEM06-T2-AUTO` | **pass** | rows=10 all 2026, replace_allowed=0, period_skipped auto* | `{"period_skipped": "auto_full_slice", "replace_allowed": 0, "row_years": {"2026": 10}, "rows": 10}` |
| `MEM06-T2-PLANHIST` | **pass** | historical shape + plan_act signal | `{"kept": 2, "period_intent": {"kind": "multi_year", "source": "plan_act", "years": []}, "pool": 11, "row_years": {"2023": 1, "2024": 1, "2026": 8}}` |
| `MEM06-T3-CURRENT` | **pass** | rows=10 all 2026, no period fill | `{"period_skipped": "auto_full_slice", "replace_allowed": 0, "row_years": {"2026": 10}, "rows": 10}` |
| `MEM06-OLD23` | **pass** | non-empty, only 2023, spans with source_ids | `{"empty": false, "source_ids": 18, "spans": 2, "years": {"2023": 18}}` |
| `MEM06-OLDP` | **pass** | empty (A2 baseline); candidate composition explains why | `{"composition": {"episode": 4, "graph_fact": 4, "message": 0, "other": 0}, "empty": true, "episode_max_count": 2, "explanation": "non_message_candidates", "hits": 0, "message_tail": 0, "message_unparseable": 0, "messages": 0}` |
| `MEM06-P1` | **pass** | name present, rows=10 all 2026 | `{"name_present": true, "row_years": {"2026": 10}, "rows": 10}` |
| `MEM06-P2` | **pass** | name present, rows=10 all 2026 | `{"name_present": true, "row_years": {"2026": 10}, "rows": 10}` |
| `MEM06-P3` | **pass** | name present, rows=10 all 2026 | `{"name_present": true, "row_years": {"2026": 10}, "rows": 10}` |
| `MEM06-THEMATIC` | **pass** | mode=thematic, ok, candidates>0; community contract exercised | `{"candidates": 8, "channels_used": ["lexical", "vector"], "community": 0, "community_channel_used": false, "community_expected": true, "mode": "thematic", "status": "ok"}` |
| `MEM06-LORE-GRAPH` | **pass** | both topics: nodes>0, edges>0, rendered graph_lines>0 | `{"напиши юмористический рассказ об основных шизах конфы": {"edges": 6, "facts": 0, "graph_lines": 6, "nodes": 8}, "шизы конфы": {"edges": 5, "facts": 0, "graph_lines": 5, "nodes": 6}}` |
| `MEM06-LORE-DENSE` | **pass** | both topics: dialogs=3, rows>0, windows=3, >=2 pre-2024 years | `{"напиши юмористический рассказ об основных шизах конфы": {"dialogs": 3, "pre_2024_years": ["2022", "2023"], "row_years": {"2022": 60, "2023": 88}, "rows": 148, "windows": 3}, "шизы конфы": {"dialogs": 3, "pre_2024_years": ["2022", "2023"], "row_years": {"2022": 6, "2023": 120}, "rows": 126, "windows": 3}}` |
| `MEM06-G1-HINTS` | **pass** | overview hints>0, bundle gets slots, no hint text in payload, candidates identical | `{"bundle_hints": 10, "candidates_identical": true, "hints": 10, "leaks": [], "needles_checked": 10, "overview_state": "ok", "payload_chars": 928}` |
| `MEM06-G4-REFS` | **pass** | episode refs are not bundle refs; episode source ids resolve same-chat sampled=resolved=same_chat=min(5, episode_source_ids) | `{"episode_sample": {"by_prefix": {"msg": 0, "other": 0, "row": 5, "tg": 0, "unparseable": 0}, "resolved": 5, "resolved_by_prefix": {"msg": 0, "other": 0, "row": 5, "tg": 0, "unparseable": 0}, "same_chat": 5, "sample_refs": ["row:1989074", "row:1989075", "row:1989058", "row:1989059", "row:1989060"], "sampled": 5, "unresolved": 0}, "episode_source_ids": 18, "expected_sampled": 5, "fact_refs": 8, "raw": {"branch": 0,...` |
| `MEM06-CHAT-SCOPE` | **pass** | all retrieval rows/refs scoped to chat; other-chat probe foreign=0 | `{"other_chat_message_hits": 0, "other_chat_message_in_target": 0, "other_chat_query_candidates": 10, "other_chat_query_foreign": 0, "other_chat_source_ref": false, "row_chat_ids": {"-1002661910336": 102}, "rows_without_chat_id": 7, "same_chat_source_ref": true, "source_refs_available": true}` |

## Limitations

- sqlite-vec loaded; probe embed failed as designed (off_reason=embed, vec_ok=False).
- Embedding/LLM clients are failing stubs by contract; no HTTP client is constructed; vector leg reported as compat_not_proven (not a semantic-retrieval claim). OS-level egress was not separately blocked.
- Snapshot DB is opened read-only; product write paths (TTL touch, embedding_cache/quota, mcа_events telemetry) fail with OperationalError and are logged; the before/after sha256 proves the file is unchanged and selection is unaffected.
- `_build_old_episodes` keeps its local `skipped` dict; only candidate_composition is recorded (L6 precision note §2).
- `selected_refs` is reconstructed as current+branch+evidence (EvidenceBundle does not expose the list).
- Typed semantic hints have no text/label fields; the payload check uses the rendered bundle semantic-hint slots as needles.
- No chat timezone is read for Lore date rendering; default UTC.

## Notes

- Text of messages/facts is not written; only ids/counts/years/timestamps/hashes.
- The harness opens the snapshot with SQLite `mode=ro`; the hash before/after is recorded in `g2-mem06-hashes.txt`.
- If not all assertions are `pass`, MEM-06 stays PENDING.
