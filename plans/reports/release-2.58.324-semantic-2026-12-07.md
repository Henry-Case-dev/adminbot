# Release 2.58.324 — speech SEM-P0 corrective on the 2.58.323 moderation live-fix base

## Identity

- **Base (approved, deployed moderation):** `2.58.323` /
  `028af9666dd39e02171b0b129ac7e8330eaca2e9`, tree `eb2b813b…`.
- **Speech candidate:** `8a11e0e14d9d68543cd0583e13cabca235adf614`,
  tree `c2bbbd47…` (parent `ae6e0d3a`, approved P10/P06/P13/P15).
- **Branch / worktree:** `release/2.58.324-semantic-cdd` in
  `…/worktrees/c742e4de9e92c489/DIRECT-CHAT-SEMANTIC-P0-01-a14659d436d5-cdd8cf5c`.
  (`release/2.58.324-semantic` is checked out in another worktree, so this
  clean worktree used its own branch name; the commit range is the release.)
- **Real merge commit:** `3597c1ff90f91dc60a236b8defb70fbca8cd8fac`,
  tree `28d67aff0ab1dd365a6c2c26bd7d8354a6ac33f5`,
  parents `028af9666` + `8a11e0e14`.
- **Version-pin commit:** `419d94a19353b28e1c78ed69d2e4ed06c56b3074`,
  tree `9d33769aa774f2912acdaa322e39ed19ca25d2c1`.
- **Final tip:** this evidence commit (see Orchestrator result for the exact
  post-evidence SHA).
- **Version:** `2.58.324`. **Schema:** unchanged (`user_version = 63`), DDL 0,
  no migrations.
- **Evidence date:** 2026-12-07.

The merge was clean: `git merge --no-ff 8a11e0e1` on `028af9666` produced no
conflicts. An independent earlier draft merge (`0b298c689`, same parents)
produced the identical merge tree `28d67aff…`, confirming determinism; the
final candidate was rebuilt here from the two stated parents.

## Diffs

| range | scope |
|---|---|
| merge `3597c1ff9` vs base `028af9666` | **25 files, +546/−98** — all speech-side files only |
| merge `3597c1ff9` vs candidate `8a11e0e1` | **16 files, +1285/−145** — the entire 2.58.323 moderation live-fix delta, preserved |
| pin tip `419d94a1` vs base `028af9666` | **32 files, +561/−109** (adds version/fingerprint pins) |
| pin tip `419d94a1` vs candidate `8a11e0e1` | **18 files, +1291/−147** |

Byte-level contract checks on the merged tree:

- `git diff 3597c1ff9 028af9666 -- services/shop_*` → **empty**: the merged
  moderation/identity/pending bytes are exactly the approved 2.58.323 base.
- `git diff 3597c1ff9 8a11e0e1 -- services/chat_prompts.py
  services/direct_l1.py services/prompt_registry.py services/l2_continuation.py
  services/prompt_migrations.py` → **empty**: the merged prompt/direct bytes are
  exactly the approved speech candidate.

## What was combined

- **Speech (from `8a11e0e1`)** — `services/chat_prompts.py`:
  the SC16 moderation `service_params` block (from 2.58.321/2.58.323) is kept
  and the SC17 section is appended on top of it
  (`_DIRECT_L1_REFERENCE_COUNTERS_SC17`, `topic_ranking` schema field), so the
  active L1 carries **both** the moderation `service_params` instructions and
  the P10 ambiguous-reference + P06 per-topic-counter instructions.
  L2 gets exact per-day counts from a complete history page, honest
  `empty_output`, and coverage-bounded absence (`l2-writer-exact-counts-coverage`).
  `services/direct_chat_service.py`/`direct_execution.py`/`l2_continuation.py`
  carry the same evidence-contract/counts/coverage delta as the candidate.
- **Moderation (from `028af9666`)** — `services/shop_moderation_intake.py`,
  `shop_moderation_intent.py`, `shop_panel_store.py`, `shop_service.py`,
  `shop_vote_notify.py` (identity/pending contracts, read-path lock fix,
  `authorize_free` await fix, `asyncio.to_thread` tick) are byte-identical to
  the deployed 2.58.323 base. No moderation behavior changed.

## Prompt revisions (merged)

| block | label | seal |
|---|---|---|
| `direct.base.l1_planner` | `l1-planner-ambiguity-topic-counter` | `2b0537682e71` |
| `direct.base.l2_writer` | `l2-writer-exact-counts-coverage` | `998c53543505` |
| `FACTORY_SET_SHA256_12` | — | `725aa2d7517d` |

Measured on the merged tree: `prompt_registry.seal_integrity() == {}`,
`factory_set_fingerprint() == "725aa2d7517d" == FACTORY_SET_SHA256_12`,
`sha12(DIRECT_L1_PLANNER_SYSTEM_PROMPT) == "2b0537682e71"`.

**Seal note.** L1/L2 seals did not change relative to `8a11e0e1`. Reason
(checked, not assumed): the 2.58.323 moderation commits `5cc6994..028af966`
touch no prompt file — `services/chat_prompts.py`, `direct_l1.py`,
`prompt_registry.py`, `l2_continuation.py`, `prompt_migrations.py` are
byte-identical between `ae6e0d3a` and `028af966`, and therefore the merged
prompt bytes equal the speech candidate's. `seal_integrity() == {}` and the
byte-level empty diff above prove it. No seal was copied blindly.

## Version pins

`2.58.323` → `2.58.324` in the same 5 files / 9 occurrences:

- `config/settings.py` (1) — `APP_VERSION` + release note
- `plans/docs/param-registry-round1025.meta.md` (1)
- `tests/test_q07_field_stats.py` (3)
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3)
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1)

Fingerprint pins updated to the measured merged value in
`tests/test_expression_isolation_followup.py` and `tests/test_p0_prompts_core.py`
(`25af18230141` → `725aa2d7517d`).

## Prompt-audit tree pin

No new prompt/code files were introduced by the merge. The audited counts are
still **389 files / 91 candidates / 89 code_source / 2 allowlist / 0 outside**
(the speech candidate's SC17 reassignment is the 91st candidate). §5 of
`docs/prompt-versioning-contract.md` already states this in `8a11e0e1`;
`tests/test_evol018_prompt_audit.py` passes unchanged (11 passed). The number
therefore did **not** change at merge time.

## Tests (merged tree, Python 3.12.0, pytest 9.1.1, Windows)

| batch | result |
|---|---|
| speech/stand: `test_direct_chat_semantic_stand`, `test_direct_chat_semantic_p0`, `test_direct_chat_speech_01`, `test_speech_p0_corrective_l1_route` | **96 passed** |
| `test_direct_chat.py` | **161 passed** |
| `test_direct_chat_prompts.py` + `test_direct_chat_handlers.py` | **112 passed** |
| 4-file moderation/identity: `test_moderation_production_fix`, `test_shop_moderation_intake`, `test_shop_moderation_intent`, `test_mtproto_identity_01` | **176 passed** |
| `pytest tests -k moderation` | **159 passed** (reproduced in chunks: 100+37+5+9+8; whole-tree run restarted the host, so the identical selection was split) |
| intent/edit: `test_shop_natural_purchase`, `test_shop_cancel_intent`, `test_direct_execution_image_edit_derivation`, `test_asap8_v63_b04_edit_contract`, `test_shop_editable_preview_2026_12_04`, `test_shop_preview_term_2026_12_05` | **146 passed** |
| panel/notify: `test_shop_panel`, `test_shop_dynamic_panel`, `test_shop_vote_notify`, `test_shop_preview_term_2026_12_05` | **119 passed** |
| vote domain: 9 `test_shop_vote*` files + `test_shop_adaptive_votes` + `test_vote_simulation_acceptance` | **230 passed**; cross-cutting `-k vote` over the wider shop files → **250 passed** |
| db/audit: `test_database`, `test_acl_audit`, `test_prompt_field_audit`, `test_evol018_prompt_audit` | **133 passed, 1 known base failure** |
| seal fan-out: `test_asap_fc_voice_l1_decision_profile`, `test_evol_evidence_routing`, `test_evol_w17_small_canon_reqs`, `test_p0_goal_media_2026_11_25`, `test_p0_prompts_core`, `test_post_asap5_w1_writer_core`, `test_post_asap5_w2_tech_reasoning`, `test_prompt_migrations`, `test_asap2_clar_contract`, `test_asap_speech_r3b_canon`, `test_expression_isolation_followup`, `test_q07_field_stats` | **298 passed, 1 known base failure** |
| `test_evol018_prompt_audit.py` | **11 passed** (389/91/89/2/0) |
| `test_prompt_versioning_enforcement.py` | **28 passed** |
| static | `py_compile` 30 changed `.py` files OK; `node --check web/app.js` OK; `git diff --check 028af9666..HEAD` clean |

### Known base failures (pre-existing, not caused by this merge)

Both reproduce on `028af9666` **and** `8a11e0e1`:

- `tests/test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
  — `direct.base.synthesizer (prompts.direct_chat_synthesizer_system_prompt,
  ui=catalog)` has no reachable edit surface.
- `tests/test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`
  — test harness FakeDB lacks `.db`/`record_bot_output` (stub drift).

## Review follow-up R2 (owner corrective, 2026-12-07)

`1919bbad1` was committed by a prior worker after independent review and
contained the **rejected** fix shape: it raised the topics page from 20 to 100
and added «Показаны N тем из M … остальные не переданы». The owner explicitly
forbids raising a limit or replacing a limit with a warning. This corrective
commit removes both from the final tree and replaces them with full-range
aggregation on the server side. **No prompt file changed** (`chat_prompts`,
`prompt_registry`, `l2_continuation`, `prompt_migrations` untouched; the R2
tests are not prompt inputs), so L1/L2 seals and `FACTORY_SET_SHA256_12` stay
`2b0537682e71` / `998c53543505` / `725aa2d7517d`; `seal_integrity()` remains
`{}`. Version stays `2.58.324` (same assembly, no new release number).

### Removed from `1919bbad1`

- `direct_execution.derive_simple_steps` no longer requests `topics.limit = 100`
  (and never `20`): it requests `order="messages"` and lets the tool return the
  final selection.
- `_evidence_contract_block` no longer reads `total_registered` / `offset` /
  `has_more` to print a N-of-M disclosure; all returned exact counts are
  rendered and nothing is described as «остальные темы не переданы».

### P13 — exact per-day counts by SQL over the full range

`tool_router.capture_history_range` now runs
`SELECT date(timestamp,'unixepoch'), COUNT(*) … GROUP BY day` over the same
full-range predicate as the existing `available` COUNT. The aggregate is stored
in the captured range (`day_counts`, `day_counts_source="sql_full_range"`) and
`_evidence_contract_block` prefers it, so the count no longer depends on how
many rows fit into one delivered page. The renderer emits **every** day (the
old `day_counts[:10]` is gone). The delivered page is now used only for the
honest coverage line and as a fallback when no captured range exists. An
all-available-history span (`lower == 0`) does not dump per-day history; its
exact total is already carried by `window_total`. If a model explicitly asks
the history tool for a *different* window than the captured turn, the page's
`sample_id` no longer matches the captured sample and the contract falls back to
the delivered page instead of attributing one window's day counts to another.

REG R1 `test_capture_range_day_counts_are_sql_over_full_range` builds a real
range over the 27-message / **12-day** fixture (2025-06-15 + 11 days in
Nov–Dec 2026, beyond the old 10-day cap) and asserts the exact per-day counts,
`sum == window_total == 27`, and that all 12 day lines reach the Writer with
**no delivered page at all**. It also asserts the all-history span carries
`window_total` without a per-day dump.

### P06 — full-registry ranking, then the final selection

`memory_topics.list_topics(..., order="messages")` now loads **every active
topic** (no `LIMIT` before measurement), computes the existing exact per-topic
aggregates, sorts by measured message count, and only then slices `limit` /
`offset`. `totals` are computed over the full measured set
(`totals_scope="ranked_full_set"`), `ranked_total` is reported, and `has_more`
reflects the full ranked set. The default `order="recent"` path is unchanged.
`derive_simple_steps` uses the ranked order with no page override; the tool's
default page is the user-facing «no more than N» selection, not a research cap.
The evidence contract renders the exact returned counts and marks the order
(`порядок — по числу сообщений`) without any N-of-M warning.

REG R1 `test_ranked_catalog_researches_full_registry_not_a_page` builds **25**
topics with message counts 1..25 and proves the top-10 is `t25..t16` by exact
count (not a recency/arbitrary page), `ranked_total == 25`, full-set totals
(`messages == 325`), and the same result through the existing tool.

### bot_replies — no blind clip and no count cap in the real read

The blind 400-char per-line clip was removed earlier by SXR-C3-02. R2 removed
the redundant `[:3]` slice in `build_l1_context`, but independent review found
the real read still capped at 3 (`_recent_bot_replies(limit=3)` + SQL `LIMIT`),
and production callers never overrode it. R3 (below) removes that count cap in
the actual reader: it now returns every reply inside the relevant time window;
the package-level `_cap_context` token budget is the only delivery bound and it
marks real clipping with the visible ` … ` marker.

### Affected-class audit (current implementation)

- `_evidence_contract_block`: no `[:N]` slices remain for days/topics; exact
  counts are rendered in full; a page is never presented as a complete range.
- History: `capture_history_range` day counts are full-range SQL; the delivered
  page keeps its existing `_HISTORY_PAGE_ROWS` size with cursor continuation and
  honest `has_next`/`incomplete`, so pagination — not truncation — bounds one
  tool response.
- Topics: `_topics_int(limit, 10, 1, 100)` is the final-selection/HTTP page
  bound, not an intermediate research cap; the research aggregate covers every
  active topic. `MAX_SERIES_POINTS` / `EPISODE_LINKS_MAX` are per-topic card
  display bounds with explicit `series_truncated` / `links_truncated` flags and
  do not affect the catalog ranking.
- `bot_replies`: no per-line clip and no hidden count slice; the package budget
  in `_cap_context` is the real model-context bound and marks real clipping.
- `direct_execution`: the topic-ranking step no longer carries an arbitrary
  page size; it carries only the semantic order and lets the tool select.

### Re-run after R2

| batch | result |
|---|---|
| speech/stand (`semantic_stand`, `semantic_p0`, `speech_01`, `speech_p0_corrective_l1_route`) | **100 passed** |
| `test_direct_chat.py` | **161 passed** |
| prompts+handlers (`test_direct_chat_prompts`, `test_direct_chat_handlers`) | **112 passed** |
| L1/topics contract (`test_direct_l1_corrective_r1`, `test_lp11c_topic_consumers`, `test_lp11a_memory_topics`) | **35 passed** |
| 4-file moderation/identity | **176 passed** |
| `-k moderation` (chunked over all matching files) | **159 passed** |
| intent/edit | **146 passed** |
| panel/notify | **119 passed** |
| vote domain / cross-cutting `-k vote` | **230 / 250 passed** |
| db/audit | **133 passed, 1 known base failure** |
| seal fan-out (+ corrective) | **298 passed, 1 known base failure** |
| prompt audit | **11 passed** (389/91/89/2/0) |
| prompt versioning enforcement | **28 passed** |
| static | `py_compile` changed `.py` OK; `node --check web/app.js` OK; `git diff --check 1919bbad1` clean |

The two known base failures are the same as above
(`test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`,
`test_asap2_clar_contract::test_24_truncated_window_and_branch_are_honest`),
both reproduced on `028af9666` and `8a11e0e1`. `test_asap_speech_i_matrix.py`
has 9 pre-existing failures on `1919bbad1` **before** this corrective work
(random/initiative provider fallback path, `silent` instead of `sent`); this
diff does not touch that path and did not change the count.

## Review follow-up R3 — two confirmed caps in the same class

Independent review of `94b98ee6e` found that two limits were still real on the
production paths (not only in the test helpers). Both are fixed in R3; the
already-approved SQL GROUP BY, `sample_id` guard, full active-topic ranking and
seals are unchanged.

### BOT-REPLIES-CAP-01 — count cap in the REAL read

`DirectChatService._recent_bot_replies(limit=3)` executed
`... ORDER BY last_used_at DESC LIMIT 3`, and both production callers
(`_plan_direct_l1` at the direct path and the initiative path) called it without
an override. The earlier `[:3]` removal in `build_l1_context` therefore did not
help: L1 still saw at most 3 replies.

Fix: the reader no longer takes a count cap and the SQL has no `LIMIT`; it
returns every reply inside the relevant time window, oldest→newest. The window
is the existing objective window (`CHAT_BOT_REPLIED_RECENTLY_SECONDS` for
Direct, `limits.summary_window_hours` for initiative), and `bot_replies` itself
is the existing TTL/LRU cache (cap 200 per 63.1), so this is not a whole-table
scan. Delivery is bounded by the objective L1 token budget in `_cap_context`,
which marks real clipping with ` … `.

- REG R3 `test_recent_bot_replies_full_window_reaches_l1_planning_context`
  (real SQLite): 5 stored replies → `_recent_bot_replies` returns all 5; the
  same `build_l1_context` used by `_plan_direct_l1` carries an important
  reference from the EARLIEST reply with a sufficient budget.
- REG R3 `test_direct_l1_planning_payload_keeps_more_than_three_bot_replies`
  exercises the production `_plan_direct_l1` planning call with 5 replies and
  asserts the real L1 user payload contains every reply, including the early
  important reference (no second cap in the planning path).
- `test_recent_bot_replies_reads_window_ordered_fail_open` now asserts no
  `LIMIT` in the SQL and no hidden `limit` argument.
- **RED on `94b98ee6e`:** the real read returned 3 (`assert 3 == 5`).
  **GREEN** on R3.

### HISTORY-FALLBACK-CAP-01 — `10000` in the duck-typed fallback

`tool_router.capture_history_range` fell back to
`db.get_recent_messages(chat_id, 10000)` for `available`, and R2 added a second
identical `10000` read for day counts. On a window with >10000 messages the
boundary/count/daily sums were understated even though the reader can paginate.

Fix: a single `_history_read_full_window` reads the full `[lower..upper]` window
with the documented keyset continuation (`anchor` + `after`) until the reader is
exhausted; there is no `10000`/replacement count ceiling. If the reader cannot
paginate, capture fails honestly instead of presenting a partial read as full.
Day counts reuse that same full ordered set (no second read).

- REG R3 `test_fallback_reads_beyond_10000_without_partial_coverage` builds a
  duck-typed DB (no aiosqlite connect, 10050 in-window rows across 12 days, plus
  out-of-period and foreign-chat rows) and asserts `available == window_total ==
  10050`, exact `anchor_ts`/`oldest_ts`/`window_from`/`window_to`, every daily
  sum (sum == 10050, exact per-day distribution) and foreign-chat exclusion.
- **RED on `94b98ee6e`:** fallback reported 10000 / partial day sums.
  **GREEN** on R3.

### Re-run after R3

| batch | result |
|---|---|
| touched direct/tool (hc coverage, corrective R1, semantic stand/p0, vmq, lp11a/lp11c) | **216 passed** |
| `test_direct_chat.py` | **161 passed** |
| prompts+handlers | **112 passed** |
| 4-file moderation/identity | **176 passed** |
| `-k moderation` (chunked) | **159 passed** |
| db/audit | **133 passed, 1 known base failure** |
| seal fan-out (+ corrective) | **299 passed, 1 known base failure** |
| prompt audit / versioning | **11 / 28 passed** |
| `test_asap_speech_i_matrix.py` | **16 passed, 9 failed** — identical on base `40774249d` and `94b98ee6e`; not caused by this diff |
| static | `py_compile` changed `.py` OK; `git diff --check 94b98ee6e` clean |

No prompt file changed, so L1/L2 seals and `FACTORY_SET_SHA256_12` remain
`2b0537682e71` / `998c53543505` / `725aa2d7517d`.

## Review follow-up R4 — BOT-REPLIES-CACHE-01

Independent review of `a457be3c6` confirmed that R3 removed the real count cap
but `_recent_bot_replies` still read only the TTL/LRU `bot_replies` cache
(3600 s / top 200 per 63.1). A delivered promise older than the LRU/TTL/window
therefore disappeared from L1 even though it is in the durable append-only
ledger (`mca_bot_outputs`). The cache is not authoritative memory.

Fix (owning read in `direct_chat_service`, no new runtime/index/classifier/cap):

- `_recent_bot_replies` now merges the cache (fast optimization) with the
  existing durable ledger read-path `bot_output_ledger.list_bot_output_history`
  for the SAME relevant window. `_bot_output_history_window` pages the ledger
  by `sent_at` until the window is exhausted; the ledger page (200) is a read
  page with continuation, not a volume cap. Ledger rows are authoritative
  (delivered-only, latest revision, chronological); cache rows only fill gaps
  (gate OFF / pre-ledger / failed ledger write). Dedup is by `tg_message_id`;
  cache never overwrites a ledger row.
- Optional `anchor_tg_message_id` recovers the exact bot message the human is
  replying to through `resolve_bot_output_by_tg`, even when it is older than
  both the 600 s window and the cache TTL (address selection).
- The Direct production call site passes
  `anchor_tg_message_id=_replied_message_id(message)`. The initiative caller
  keeps its own window (`window_seconds=limits.summary_window_hours`); the
  durable recovery obeys that window and the chat scope. No cross-chat read.
- Delivery volume is still bounded by the objective L1 token budget; the
  reader does not stuff the whole ledger history into the model, only the
  relevant window plus the addressed reply.

RED/GREEN (real paths, not an injected list):

- REG R4 `test_recent_bot_replies_recovers_durable_history_and_anchor`: 250
  delivered ledger rows in the 600 s window + a 4000 s anchored reply; the
  cache is written through its real LRU (200), evicting the earliest promise;
  another chat has a row. The production reader returns all 250 + the anchor
  (cache+ledger dedup), the earliest promise and the anchor survive, the other
  chat does not leak, and the same output reaches `build_l1_context`.
- REG R4 `test_direct_l1_planning_payload_keeps_more_than_three_bot_replies`
  now uses the real reader + `_replied_message_id(message)` and then the real
  `_plan_direct_l1`; the L1 user payload contains every in-window reply and the
  old anchored promise. (The previous version injected a ready tuple and
  passed on the parent; it was replaced.)
- REG R4 `test_recent_bot_replies_initiative_scope_uses_durable_window`: the
  initiative window includes only its in-window ledger reply; an older ledger
  reply and a foreign-chat reply are excluded.
- **RED on `a457be3c6`:** `anchor_tg_message_id` is unknown and the cache-only
  reader drops the evicted/older promise. **GREEN** on R4.

### Re-run after R4

| batch | result |
|---|---|
| direct/tool broad (`direct_chat`, prompts, handlers, hc coverage, semantic stand/p0, vmq, lp11a/lp11c, corrective R1, FC voice L1 incl. R4 tests) | **509 passed** |
| 4-file moderation/identity | **176 passed** |
| `-k moderation` (chunked over all matching files) | **159 passed** |
| db/audit | **133 passed, 1 known base failure** |
| seal fan-out (+ corrective) | **299 passed, 1 known base failure** |
| `test_asap_speech_i_matrix.py` | **16 passed, 9 failed** — identical on base `40774249d` and `94b98ee6e` |
| VMQ broad (`vmq_m1`, `vmq_mem_slice_b`) | **51 passed, 4 failed** — identical baseline (test_vmq_m1 ×3, memsliceB ×1) |
| static | `py_compile` changed `.py` OK; `git diff --check a457be3c6` clean |

## Review follow-up R5 — R4-1/R4-2/R4-3

Independent review of `a4ce260c` confirmed the eviction/TTL/window recovery,
but found three completeness/error-honesty defects in the new pagination.

### R4-1 (blocking) — dedup page size drove exhaustion

`_bot_output_history_window` stopped when `len(page) < 200`, but
`list_bot_output_history` returns the DEDUPLICATED page (one row per
`tg_message_id`, latest revision). A full raw page containing a revision had
`len(page) == 199`, so later in-window rows were never read (probe: 250 distinct
+ revision 2 of the earliest → 199/250).

Fix:
- `bot_output_ledger.read_bot_output_history_raw` reads RAW rows with a keyset
  on `(sent_at, output_id)` (strictly after the last raw row), all delivery
  statuses, until a raw page is shorter than the page size. Exhaustion is based
  on the RAW page, not the deduplicated count.
- `bot_output_ledger.dedupe_bot_output_history` dedups the latest revision per
  `tg_message_id` over the WHOLE window (not per page), so a revision/duplicate
  at a page or second boundary cannot drop later rows.
- `db.list_bot_outputs_between` is unchanged; no `database.py` edit. The additive
  raw reader lives in the existing ledger module. No new runtime/index/cap.

### R4-2 — cache could resurrect a non-delivered ledger row

The merge only added `delivered` ledger rows and then supplemented cache, so a
`failed`/`unknown` latest row for the same `tg_message_id` did not suppress the
cache (probe: `failed-output` + cache → cache text returned).

Fix: `dedupe_bot_output_history` returns both the delivered history and the set
of AUTHORITATIVE `tg_message_id`s (latest row of any status). `_recent_bot_replies`
suppresses cache for every authoritative key; the delivered text comes from the
ledger, a non-delivered latest status yields no text and no cache resurrection.
Cache remains valid only for keys the ledger does not know (gate OFF /
pre-ledger / failed ledger write), preserving legacy semantics.

### R4-3 — mid-pagination fault presented as complete

The old loop returned the first 200 rows with only a warning when page 2 raised,
so a partial window looked complete; the docstring claimed the opposite.

Fix: the raw reader PROPAGATES read faults (`RuntimeError` from the underlying
error) and can expose the already-read prefix through `partial_out`.
`_bot_output_history_window` returns `(rows, authoritative, status)` with
`status ∈ {ok, unavailable, error}`; on `error` the prefix is returned as an
explicit PARTIAL, never as a complete window. `_recent_bot_replies` accepts
`status_out` and sets `partial`/`reason`/`ledger_status`. The Direct and
initiative production callers pass the flag to `build_l1_context`; the protected
section `[ИСТОРИЯ ОТВЕТОВ БОТА (неполная)]` tells L1 the history is incomplete
and not to claim absence. Gate OFF / pre-ledger DB is `unavailable` (cache
legacy), not an error.

RED/GREEN (real SQLite; RED on `a4ce260c`, GREEN after):

- `test_bot_output_window_survives_revision_group_at_page_boundary` — 250 rows
  + revision 2 at the same `sent_at`: **199/250 RED**, **250/250 GREEN**, latest
  revision wins, `ответ 249` present.
- `test_bot_output_window_same_second_beyond_one_page` — 250 same-second + 100
  later: **350/350** via keyset continuation.
- `test_cache_does_not_resurrect_non_delivered_ledger` — failed latest + cache:
  cache text absent; gate OFF keeps the cache legacy.
- `test_ledger_midpage_fault_is_typed_partial_not_complete` — first raw page 200,
  second raises: `status.partial=True`, `ledger_status=error`, 200-row prefix
  (not 250) and the L1 context carries `[ИСТОРИЯ ОТВЕТОВ БОТА (неполная)]`.

### Re-run after R5

| batch | result |
|---|---|
| direct/tool broad (`direct_chat`, prompts, handlers, hc coverage, semantic stand/p0, vmq recent, lp11a/lp11c, corrective R1, FC voice L1, UR-14/UR-23 ledger) | **524 passed** |
| 4-file moderation/identity | **176 passed** |
| `-k moderation` (chunked; prior/current) | **159 passed** |
| db/audit | **133 passed, 1 known base failure** |
| seal fan-out (+ corrective) | **299 passed, 1 known base failure** |
| `test_asap_speech_i_matrix.py` | **16 passed, 9 failed** — baseline |
| VMQ broad (`vmq_m1`, `vmq_mem_slice_b`) | **51 passed, 4 failed** — baseline |
| static | `py_compile` changed `.py` OK; `git diff --check a4ce260c` clean |

No prompt file changed, so L1/L2 seals and `FACTORY_SET_SHA256_12` remain
`2b0537682e71` / `998c53543505` / `725aa2d7517d`.

**Live-only:** the model-level positive P-classes (P05/P06/P08/P09/P10/P11/
P12/P13/P14/P15) still require the configured provider on the VPS stand; this
sandbox proves the deterministic retrieval, aggregation, ranking, count,
error/partial and contract behavior only.

## Rollback

- Code-only rollback to `028af9666dd39e02171b0b129ac7e8330eaca2e9`
  (2.58.323) is safe.
- No schema/migration change in this merge: v63 already present in 2.58.323;
  speech adds code/prompt only.

## Not performed / remaining

- **No deploy** and no production changes.
- **No Telegram live acceptance**; Reviewer runs live separately.
- **No model stand**: the LLM-dependent P06/P10/P13/P15 behavior is not
  claimed here; only deterministic contract/stand tests above are evidence.
- Independent review and delivery remain for the Reviewer/Orchestrator.
