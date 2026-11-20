# P0-CORRECTIVE — history coverage / temporal evidence / Telegram egress (plan)

- Task: `p0-history-coverage-temporal-egress-01` (queue_position 46, P0, owner-directed next corrective).
- Owner source: `plans/owner_inputs/2026-11-21-p0-history-coverage-temporal-egress.md` (immutable excerpt, sha256 `961e81d4…`), exact `plans/current_task.md` 14705–14800.
- Map: `requirements-map.json` (37 required rows, 4 slices). Graph: `slice-graph.json`.
- Base / deployed: `275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa` = 2.58.224. Candidate and release: **TBD** after the start gate; the map's `candidate_commit`/`deployed_commit` are the mapping-time base, not a claim of work.
- Status: mapped only. No product, test, prompt, DDL, `progress_scope.json` or `workflow_state.md` change was made by PM.

## Start gate (owner-mandated)

Code changes do not start until `mod-acl-m4b2-2.58.225` (branch `release/mod-acl-m4b2-2.58.225`, tip `09ef444d8`) is safely completed and the actual production/release SHA is fixed with runtime evidence. Do not touch that branch, its release, cherry-pick or review; do not declare 2.58.224/225 deployed without runtime proof.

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
2. `services/smartmodule_utils.py:331-371` — `send_chunked_reply` splits by whitespace at `_CHUNK_LIMIT = 4096` and passes `parse_mode` to every chunk; markup-unaware chunking is why S10.20-10 restricts HTML to one message. No Markdown→Telegram markup converter exists in `services/` (`escape_lore_html`/`strip_lore_html` only manage whitelist HTML).
3. `services/tool_schemas.py:332-375` — `get_recent_history` exposes only `depth`, `query`, `cursor`. There is no structured `time_window` today, so "the last 10 hours" can degrade to depth or FTS depending on planning.
4. `services/direct_chat_service.py:6508-6527` — `_history_partial` is true whenever any row is older than the oldest visible window row (always true for a multi-year chat); `services/direct_l1.py:652-657` turns it into `HISTORY_PARTIAL_LINE`, and the L2 canon (`services/chat_prompts.py:515`) tells the Writer to voice the knowledge boundary.
5. `services/canonical_context.py:218-239` — `_fmt_ts` renders `msg` as `DD.MM.YYYY HH:MM` but `fact`/`archive` as `MM.YYYY` (`with_time = kind == msg`). Not every month-only case is lost precision; some sources have no better data.
6. `services/canonical_context.py:313-355` and `direct_chat_service.py:6155-6169` — IANA chat zone + fallback, and a separate time point per call; consistency on one turn, DST and midnight are the audit target.

## Slices (machine source: `slice-graph.json`)

| ID | Work | Write scope (files/globs) | Depends on |
|---|---|---|---|
| `HC-COV` | A: trace + requested-period coverage via structured `time_window`, full pages/segments, cause/scope diagnostics | `services/direct_chat_service.py`, `direct_l1.py`, `direct_execution.py`, `tool_router.py`, `tool_schemas.py`, `chat_prompts.py`, three existing history tests, `tests/test_p0_hc_coverage.py`, `evidence/cov/**` | — |
| `HC-TIME` | B: temporal/source identity to Writer across existing channels, tz/DST/unknown, taxonomy | `services/canonical_context.py`, `mca_retrieval_context.py`, `direct_context_composer.py`, `direct_chat_service.py`, `tests/test_history_isolation.py`, `tests/test_p0_hc_temporal.py`, `evidence/time/**` | `HC-COV` |
| `HC-EGRESS` | C: safe structured delivery for ordinary Direct, chunk-safe markup, fallback | `services/direct_chat_service.py`, `telegram_send.py`, `response_document.py`, new `services/telegram_markup.py`, `tests/test_p0_hc_telegram_egress.py`, `evidence/egress/**` | `HC-TIME` |
| `HC-ACCEPT` | Paired baseline/candidate batteries, mandatory storage→Writer regression, compatibility and scope checks | `tests/test_p0_hc_acceptance.py`, `evidence/accept/**` | `HC-COV`, `HC-TIME`, `HC-EGRESS` |

Dependency rationale: A and B are functionally linked and share `services/direct_chat_service.py`; C shares that file too (different functions, same file), so the graph serializes writers instead of pretending parallel safety. C stays an independent **review and candidate boundary** (its own diff, tests, evidence). If a later audit proves C is confined to `telegram_send.py`/`telegram_markup.py` with zero overlap, Orchestrator may drop the `HC-TIME→HC-EGRESS` edge with recorded evidence. `smartmodule_utils.send_chunked_reply` defaults must not change (shared with `/summary`); markup-aware chunking lives in the new helper.

## Acceptance binding

- `HC-ACC-PAIRED/HISTORY/TIME/CHANNELS/TELEGRAM/FREE-SPEECH` are the owner's §5 batteries. History/time batteries run on a read-only isolated copy of the real archive with fixed settings, provider/model identity and as-of; Telegram is proven by captured Bot API payloads (`parse_mode`/`entities`/chunk text/message_id), not by messages in the working chat.
- `HC-TIME-PAYLOAD-PROOF` and `HC-ACC-CHANNELS` require at least one storage→Writer metadata loss case as a **mandatory regression test**, not a manual check.
- `HC-COMPAT-REUSE` requires the reuse table above to be checked before edits and user prompt overrides + full prompt version history to survive; a factory prompt change (the L2 boundary rule in `chat_prompts.py`) goes through the standard versioned ladder.
- `HC-SCOPE-BOUNDS` exclusions: no second retrieval/summary/store, no apinet re-embed, no new memory-store, no unjustified DDL, no global reranking change, no hidden year priority, no memory deletion, no prompt Core rewrite, no "humanization" layer.
- `HC-ACC-NO-OBJECTIVITY` + `HC-ACC-FREE-SPEECH`: accuracy of events/authors/quotes/timestamps is technical; sharp subjective interpretation, profanity and nicknames are preserved. No moralizing, censorship, "just an opinion" disclaimers or psychology filters.
- `HC-PROC-SCOPED`: scoped investigation, minimal root-cause patch, one independent Reviewer exact diff, new iteration only for a new concrete blocking defect; an unavailable production trace is recorded as an evidence limitation, not a permanent `WAITING_EXTERNAL`.
- No row is `live_required`/`postdeploy`; there is no deferred future observation and no owner QA. Agents own the verification.

## Rollback and release

Candidate and release are TBD until the start gate clears. Rollback is revert to `275a1b7c` (2.58.224); no DDL is planned, so no schema rollback is expected. If a minimal storage field becomes necessary, it must be additive, backward compatible, justified with tests, and covered by the normal pre-migration shelf procedure. Release follows the standard runbook; nothing here authorizes deploying 2.58.225.

## Reviewer contract

Independent Reviewer inspects the actual diff of each slice (not the plan), checks the real callers of `_history_partial`/`_get_recent_history`/`_send_direct_answer`, reads the assertions for discriminatory power, and runs a risk-driven counterexample: (a) a multi-year chat asked for "last 10 hours" must get a complete stored range with honest diagnostics; (b) a fact with month-only time must not acquire invented hours, and "an hour ago" must bind to a real timestamp; (c) a long `**...**` answer must arrive without raw markers, without broken entities and without duplicates. Reviewer does not fix code or approve its own repairs.
