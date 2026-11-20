# P0-CORRECTIVE — history coverage / temporal evidence / Telegram egress (plan)

- Task: `p0-history-coverage-temporal-egress-01` (queue_position 46, P0, owner-directed next corrective).
- Owner source: `plans/owner_inputs/2026-11-21-p0-history-coverage-temporal-egress.md` (immutable excerpt, sha256 `961e81d4…`), exact `plans/current_task.md` 14705–14800.
- Map: `requirements-map.json` (37 required rows, 5 slices). Graph: `slice-graph.json`.
- Architect: `arch-contract-2026-11-21.md` — `ARCHITECT_ADJUSTMENT_REQUIRED`; boundaries below are the adjusted ones, not a new design.
- Base / deployed: `275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa` = 2.58.224. Architect reconciled against `master` `14d36f399` (2.58.224 + 2.58.225 prep); candidate and release are **TBD** and are not the mapping-time base.
- Status: mapped only. No product, test, prompt, DDL, `progress_scope.json` or `workflow_state.md` change was made by PM.

## Start gate (owner-mandated)

Code changes do not start until `mod-acl-m4b2-2.58.225` (branch `release/mod-acl-m4b2-2.58.225`, tip `09ef444d8`) is safely completed and the actual production/release SHA is fixed with runtime evidence. Do not touch that branch, its release, cherry-pick or review; do not declare 2.58.224/225 deployed without runtime proof.

Branches are cut from the **actual** production/release SHA fixed after 2.58.225, not from the preparatory master HEAD if the deployed SHA differs: `fix/p0-hc-coverage-temporal` (A then B, one serial line), `feat/p0-hc-telegram-markup` (C1, same base), C2 from the A+B tip, ACCEPT from the combined tip. One writer per file: `services/direct_chat_service.py` is used by A, B and C2, and `services/tool_router.py` by A and B, so those slices are ordered by dependency edges instead of sharing a worktree writer.

A read-only conflict audit already exists (`evidence/conflict-audit-2026-11-21.md`): no file-level overlap with B2 (web/API/JS + its own evidence). Re-run the audit against the then-current branch before the first build; if overlap appears, serialize writers instead of sharing them.

## Reused artifacts (do not re-implement)

| Contract | Where | Reuse rule |
|---|---|---|
| P0-HISTORY-ANALYSIS (pages, segments, range-isolation, depth) | `plans/features/p0-history-analysis/` | Extend existing cursor/segment/ledger path; no second history engine |
| ASAP 4.1 whole-window summary / 4.4, `summary_source_window` canon | `plans/ARCHITECTURE.md` (ASAP-4x sections), `summary_generator`/`summary_memory` | Durable window snapshot is the summary source of truth; period questions must not be answered by an old summary |
| UNIFIED-REPLY (05.11) | `plans/features/unified-reply/` | Single Writer/ResponseDocument path; no new reply pipeline |
| VMQ MEM-TIME / TIME-03 / NEXT-02 | `plans/features/vmq-onto-01/` | Natural retrieval semantics, no year quotas / recency boost |
| `chat_clock`/time injection, SourceRef, Context Composer | `services/canonical_context.py`, `services/direct_chat_service._chat_time_line`, `services/direct_context_composer.py` | One time model; no parallel clock |
| mod-acl revisions | `plans/features/mod-acl-ux-01/evidence/` | 2.58.224 baseline evidence, active 2.58.225 untouched |

## Verified code landmarks (read-only; these define the real gaps)

1. `services/direct_chat_service.py:6128-6153` — ordinary Direct calls `send_chunked_reply(bot, chat_id, text, reply_to)` with no `parse_mode`. Safe-HTML exists only for `lore`/`deep_research` and only while `len(escaped) <= 4096` (`_LORE_HTML_MAX_SINGLE_CHARS`, line 610); longer text is deliberately sent plain after `strip_lore_html`. This matches the incident exactly.
2. `services/smartmodule_utils.py:331-371` — `send_chunked_reply` splits by whitespace at `_CHUNK_LIMIT = 4096` and passes `parse_mode` to every chunk; markup-unaware chunking is why S10.20-10 restricts HTML to one message. No Markdown→Telegram markup converter exists in `services/` (`escape_lore_html`/`strip_lore_html` only manage whitelist HTML), so C1 creates `services/telegram_markup.py` and reuses `_CHUNK_LIMIT`, the chunk delay and the `telegram_send.send_text` guard.
3. `services/tool_schemas.py:332-375` — `get_recent_history` exposes only `depth`, `query`, `cursor`. There is no structured `time_window` today: A **adds** it to the existing tool (no new tool), with the range-bound path taking precedence over FTS.
4. `services/direct_chat_service.py:6508-6527` — `_history_partial` is true whenever any row is older than the oldest visible window row (always true for a multi-year chat); `services/direct_l1.py:652-657` turns it into `HISTORY_PARTIAL_LINE` (L1 planner context). `services/chat_prompts.py:515` is not the proven Writer cause: A gates the operational note on sampled turns and adds coverage semantics in `prompt_style_blocks.py`; a factory-canon change is a separate `PROMPT_MIGRATIONS` step only after payload proof.
5. `services/canonical_context.py:218-236` — `_fmt_ts` renders `msg` as `DD.MM.YYYY HH:MM` (no literal `UTC` in bytes) and `fact`/`archive` as `MM.YYYY`. B preserves the canonical bytes, adds one time-zone legend to the time line, and fixes the two genuinely local-time helpers (`_ha_fmt_ts`, `_format_timestamp`) instead of mass-editing the format.
6. Time points are plural, not one object: `_chat_time_line` (`direct_chat_service.py:6155-6169`), `capture_history_sample` (`tool_router.py:506-580`), `_history_partial`, `get_running_summary(..., time.time())`, `retrieve` (`mca_retrieval_context.py:541+`). There is no `time_snapshot`; B introduces one `turn_as_of: int` and passes it to those existing points.

## Architect corrections applied (material)

- Actual payload types in this line are `EvidenceSource`/`EvidencePack`, `RetrievalCandidate`/`RetrievalResult`, `ContextPiece`, `CanonicalMessage`; `ContextFragment`/`time_known` do not exist and are not introduced (map rows `HC-TIME-EVIDENCE-WRITER`, `HC-TIME-CANDIDATE-FIELDS` updated).
- `mca_retrieval_context.retrieve` has no memory-communities/associations branch; the matrix records it as "not a Writer channel" rather than inventing a field (`HC-TIME-MATRIX`, `HC-TIME-RETRIEVAL` updated).
- `services/database.py` is needed by B only as extended read-only SELECT column lists (`get_smart_window`, `get_recent_messages`, `get_messages_around`): no DDL, indexes, ORDER BY or semantics.
- `services/summary_memory.py` is the real RAG-fact owner (origin tuple, `_fact_prefix`/`_format_origin_labeled_line`); `services/prompt_style_blocks.py` owns the one additive Writer sentence; `services/chat_prompts.py` leaves A's unconditional scope.
- `services/direct_context_composer.py` remains audit-only; voice/video notes already live in `smart_messages.text` and need verification, not a new link.

### Scope amendment r1 (Reviewer verdict `NEEDS_FIXES`, blocker `HC-B-F1`)

Evidence: `evidence/time/review-b-r1.md` (sha256 `6287eb5a…`). No new requirement, no new map row, C2 unchanged.

- **B product scope:** `+ services/thread_chain.py`, only for reply/edit propagation — `ChainItem` carries `edited_at` and `format_chain_line`/`render_speech_line` pass `reply_to`/`edited_at` into the canonical line. No ranking change, no format rewrite, no new Writer block. Rationale: `_render_thread`/`_render_branch` call `thread_chain.format_chain_line`/`render_speech_line`, so the new `get_messages_around` SELECT fields are otherwise not consumed and `<Conversation_Thread>`/`<Conversation_Branch>` still lose reply/edit.
- **B test-only scope:** `+ tests/test_history_segments.py`, a conscious fixture shape update for `test_intra_page_cut_reply_keeps_connection`: the additive reply segment shifts the cut boundary `121|122 → 120|121` (segment 3 now starts at 121). The slot must be recomputed from the actual rendered lines and the test must keep a genuine second cross-segment reply connection; deleting, deselecting or weakening it is not acceptable.
- **Payload proof (map `HC-TIME-PAYLOAD-PROOF`):** the final Writer payload must include `<Conversation_Thread>`/`<Conversation_Branch>` reply/edit lines, not only raw messages; storage/DTO evidence alone does not close this row.

## Slices (machine source: `slice-graph.json`)

| ID | Work | Write scope (files/globs) | Depends on |
|---|---|---|---|
| `HC-COV` | A: trace + requested-period coverage via added structured `time_window`, full pages/segments, cause/scope diagnostics | `services/direct_chat_service.py`, `direct_l1.py`, `direct_execution.py`, `tool_router.py`, `tool_schemas.py`, `prompt_style_blocks.py` (one phrase), three existing history tests, `tests/test_p0_hc_coverage.py`, `evidence/cov/**` | — |
| `HC-TIME` | B: temporal/source identity to Writer across existing channels, `turn_as_of`, tz/DST/unknown, taxonomy | `services/canonical_context.py`, `mca_retrieval_context.py`, `summary_memory.py`, `database.py` (read-only SELECT lists), `tool_router.py` (`_format_timestamp`, reply/edit in `_history_lines`), `thread_chain.py` (reply/edit propagation only), `direct_chat_service.py` (not `_send_direct_answer`), `direct_context_composer.py` (audit), `tests/test_history_isolation.py`, `tests/test_history_segments.py` (test-only fixture shape), `tests/test_p0_hc_temporal.py`, `evidence/time/**` | `HC-COV` |
| `HC-EGRESS-C1` | C1: new markup module — decide/render/split/send, tag-safe chunking, partial-failure fallback | new `services/telegram_markup.py`, `tests/test_p0_hc_telegram_egress.py`, `evidence/egress/**` | — (parallel with A) |
| `HC-EGRESS` | C2: call-site in `_send_direct_answer` for ordinary Direct | `services/direct_chat_service.py` (`_send_direct_answer` only), `services/response_document.py` (only with proven additive hint), `evidence/egress/**` | `HC-TIME`, `HC-EGRESS-C1` |
| `HC-ACCEPT` | Paired baseline/candidate batteries, mandatory storage→Writer regression, compatibility and scope checks | `tests/test_p0_hc_acceptance.py`, `evidence/accept/**` | `HC-COV`, `HC-TIME`, `HC-EGRESS` |

Dependency rationale: A and B are functionally linked and share `services/direct_chat_service.py` and `services/tool_router.py`; C2 touches `_send_direct_answer` in the same file, so the graph serializes writers instead of pretending parallel safety. C1 is genuinely parallel with A (new module + its tests + evidence only, zero call-site and zero shared product file) and is a separate review/candidate lane. C2 runs after B and consumes C1. `smartmodule_utils.send_chunked_reply` defaults must not change (shared with `/summary`); markup-aware chunking lives in the new module.

## Acceptance binding

- `HC-ACC-PAIRED/HISTORY/TIME/CHANNELS/TELEGRAM/FREE-SPEECH` are the owner's §5 batteries. History/time batteries run on a read-only isolated copy of the real archive with fixed settings, provider/model identity and as-of; Telegram is proven by captured Bot API payloads (`parse_mode`/`entities`/chunk text/message_id), not by messages in the working chat.
- `HC-TIME-PAYLOAD-PROOF` and `HC-ACC-CHANNELS` require at least one storage→Writer metadata loss case as a **mandatory regression test**, not a manual check.
- `HC-COMPAT-REUSE` requires the reuse table above to be checked before edits and user prompt overrides + full prompt version history to survive. `services/chat_prompts.py` is **not** changed by A: the L1 boundary line reaches the planner, not the Writer; if payload proof shows the canon itself causes a false caveat, that is a separate `PROMPT_MIGRATIONS` step on the standard ladder, never an overwrite of manual values.
- `HC-SCOPE-BOUNDS` exclusions: no second retrieval/summary/store, no apinet re-embed, no new memory-store, no unjustified DDL (B touches `database.py` only to extend existing read-only SELECT lists), no global reranking change, no hidden year priority, no memory deletion, no prompt Core rewrite, no "humanization" layer.
- `HC-ACC-NO-OBJECTIVITY` + `HC-ACC-FREE-SPEECH`: accuracy of events/authors/quotes/timestamps is technical; sharp subjective interpretation, profanity and nicknames are preserved. No moralizing, censorship, "just an opinion" disclaimers or psychology filters.
- `HC-PROC-SCOPED`: scoped investigation, minimal root-cause patch, one independent Reviewer exact diff, new iteration only for a new concrete blocking defect; an unavailable production trace is recorded as an evidence limitation, not a permanent `WAITING_EXTERNAL`.
- No row is `live_required`/`postdeploy`; there is no deferred future observation and no owner QA. Agents own the verification.

## Rollback and release

Candidate and release are TBD until the start gate clears. Rollback is revert to `275a1b7c` (2.58.224); no DDL is planned, so no schema rollback is expected. If a minimal storage field becomes necessary, it must be additive, backward compatible, justified with tests, and covered by the normal pre-migration shelf procedure. Release follows the standard runbook; nothing here authorizes deploying 2.58.225.

## Reviewer contract

Independent Reviewer inspects the actual diff of each slice (not the plan), checks the real callers of `_history_partial`/`_get_recent_history`/`_send_direct_answer`, reads the assertions for discriminatory power, and runs a risk-driven counterexample: (a) a multi-year chat asked for "last 10 hours" must get a complete stored range with honest diagnostics; (b) a fact with month-only time must not acquire invented hours, and "an hour ago" must bind to a real timestamp; (c) a long `**...**` answer must arrive without raw markers, without broken entities and without duplicates. Reviewer does not fix code or approve its own repairs.
