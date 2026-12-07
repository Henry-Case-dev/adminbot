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

## Review follow-up R1 (same branch, 2026-12-07)

Three review findings were fixed on top of `40774249d`. **No prompt file changed**
(`chat_prompts`, `direct_l1`, `prompt_registry`, `l2_continuation`,
`prompt_migrations` untouched), so L1/L2 seals and `FACTORY_SET_SHA256_12` stay
`2b0537682e71` / `998c53543505` / `725aa2d7517d`; `seal_integrity()` remains
`{}`. Version stays `2.58.324` (same assembly, no new release number).

### P13-DAYCAP-01 (blocker) — all days of a complete page

`_evidence_contract_block` rendered `day_counts[:10]` while also printing
«покрытие полное» and «точные счётчики по дням»: a 27-message / 12-day page
silently lost 05.12 and 06.12. The renderer now emits **every** day counted from
a complete delivered page. The incomplete-page branch is unchanged: it still
emits no day counts and only the honest partial-coverage line.

Regression test `test_evidence_contract_renders_all_days_without_silent_cap`
builds a complete 27-message page across 12 days (25.11–06.12) and asserts all
12 day counts are present. **RED on old code** (05.12/06.12 absent) → **GREEN**
on the fix.

### P06-TOPICCAP-01 — disclose the topics page instead of silent slicing

`direct_execution` requested `topics.limit = 20` and the evidence renderer cut
`topic_counts[:20]` with no disclosure. Fixes at both owning points:

- the derived step now requests the tool's existing maximum page
  (`limit: 100`, already clamped by `tool_router._topics_int`; this is not a new
  limit), and
- `_evidence_contract_block` renders every topic returned and, using the
  payload's measured `total_registered` / `offset` / `has_more`, states
  «Показаны N тем из M … остальные темы не переданы — не утверждай, что этот
  список исчерпывающий». A complete page gets no false truncation warning.

Regression test `test_evidence_contract_discloses_topics_beyond_the_returned_page`
uses 25 rendered topics with `total_registered=57, has_more=True`: all 25 are
rendered plus the N-of-M disclosure; with `total_registered=25, has_more=False`
the disclosure is absent. The derivation test now asserts `limit == 100`.
**RED on old code** (topics 21–25 absent, no disclosure, limit 20) → **GREEN**.

### EVIDENCE-BASE-03 — obsolete test, not a merge defect

`test_build_l1_context_bot_replies_caps_and_limit` asserted each bot-reply line
≤ `L1_REPLY_BLOCK_CHARS` (400). That per-line head cap was deliberately removed
by SXR-C3-02 (`services/direct_l1.py`, comment above the `bot_replies` section):
the middle/tail of the previous bot reply is plan data, so the full line is kept
and the package-level `_cap_context` budget is the only bound; real clipping
uses the visible ` … ` marker. The test failed identically on `028af9666`,
`8a11e0e1` and the merged tip, so it was not introduced by the merge and
`bot_replies` does not exceed any bot-specific limit. The test is corrected to
the current contract, not weakened: at most 3 lines, full text retained, and
each kept line's tail (`<ENDi>`) survives — a stronger assertion than the old
length-only check. Live preallocated path is `_cap_context(guard_only=True)`
(no text cut; overflow is reported in status).

### Re-run after R1

| batch | result |
|---|---|
| speech/stand (incl. 2 new tests) | **98 passed** |
| `test_direct_l1_corrective_r1.py` | **16 passed** (fixed test green) |
| `test_direct_chat.py` | **161 passed** |
| prompts+handlers | **112 passed** |
| 4-file moderation | **176 passed** |
| `-k moderation` (chunked) | **159 passed** |
| intent/edit | **146 passed** |
| panel/notify | **119 passed** |
| vote domain / cross-cutting `-k vote` | **230 / 250 passed** |
| db/audit | **133 passed, 1 known base failure** |
| seal fan-out (+ corrective) | **310 passed, 1 known base failure** |
| prompt audit | **11 passed** (389/91/89/2/0) |
| prompt versioning enforcement | **28 passed** |
| static | `py_compile`, `node --check web/app.js`, `git diff --check` clean |

The two known base failures are the same as above
(`test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`,
`test_asap2_clar_contract::test_24_truncated_window_and_branch_are_honest`),
both reproduced on `028af9666` and `8a11e0e1`.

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
