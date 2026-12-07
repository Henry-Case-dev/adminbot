# Release 2.58.322 — DIRECT-CHAT-SEMANTIC-P0-01 speech merge

## Identity

- **Base:** `2.58.321` / `5a7c934342aa5dcbf00b93a8706e91fae9b7f9f6`
  (`release/2.58.321-moderation`, deployed production).
- **Candidate:** `5be27042f982d9bb73e9a2958cea048fe2df1b09`
  (`fix/semantic-p0-p06-p08-p10`, approved P06/P08/P10/TZ speech).
- **Branch:** `release/2.58.322-speech` (from `5a7c9343`).
- **Merged commit:** `2953631b75f51eb1773075f4a445ca56b249b93a`.
- **Merged tree:** `1c2c1778eee0d3c5135a11288524595b0bf23799`.
- **Merge parents:** `5a7c9343` + `5be27042`.
- **Version:** `2.58.322`.
- **Evidence date:** 2026-12-07.

## Diffs

- Merge commit `2953631b7` vs base `5a7c9343`: **23 files changed, 383
  insertions(+), 32 deletions(-)** — the candidate's speech/evidence contract
  plus the merged seal/version pins.
- Merge commit `2953631b7` vs candidate `5be27042`: **88 files changed, 18331
  insertions(+), 535 deletions(-)** — the entire 2.58.321 moderation/MTProto
  identity base, preserved.
- Including this evidence file (branch tip) vs base: 24 files, +517/-32;
  vs candidate: 89 files, +18465/-535.

## What was combined

Both contracts are kept; neither side was rolled back or weakened.

- **Speech (from `5be27042`)** — `services/direct_chat_service.py`:
  `_history_supplement_allowed`, `_evidence_contract_block` (`<Evidence_Contract>`),
  `_history_evidence_supplement` and their call sites; P06 exact `window_total`
  and per-topic counts only from `query_chat_memory`/`memory_topics`; P08 premise
  check + `History_Range_Evidence` (25.11); P10 supplement gate; TZ from
  `Chat_Time_Context`. New stand test `tests/test_direct_chat_semantic_stand.py`
  and `tests/test_direct_chat_semantic_p0.py` additions.
- **Moderation (from `5a7c9343`)** — 17 moderation classes,
  `_materialize_target`, `ServiceParams`, MTProto identity, composite
  free+protected turn (`ADMIN_ACTION_PARTIAL_FREE_PHRASE`), vote/lifecycle,
  v62/v63 schema and the `web/` changes. Unchanged.
- **Merged L1 prompt (`services/chat_prompts.py`)** — the base's
  `MODERATION-STRUCTURED-PARAMS-01` SC16 block (service_params schema/paragraph)
  wraps the SC15 literal; the candidate's historical_recall/summarization
  (`memory_scope=historical`) paragraph is appended to that same SC15 literal,
  so the final `DIRECT_L1_PLANNER_SYSTEM_PROMPT` carries **both** instruction
  sets. The old scope sentence was rewritten once (server-side identity), and
  both the old per-topic-count rule and the new recall rule remain.

## Prompt revisions (merged)

| block | label | seal |
|---|---|---|
| `direct.base.l1_planner` | `l1-planner-history-recall-counts-service-params` | `cf262e9d6386` |
| `direct.base.l2_writer` | `l2-writer-history-counts-subject` | `654b264e5a3f` |
| `FACTORY_SET_SHA256_12` | — | `25af18230141` |

`seal_integrity() == {}` and `factory_set_fingerprint() == "25af18230141"`
(matches the constant). L2 text is unchanged by the merge, so its seal is the
same as both parents.

## Version pins

`2.58.321` → `2.58.322` in the same 5 files / 9 occurrences as the 2.58.321
release (only version strings changed):

- `config/settings.py` (1) — `APP_VERSION`
- `plans/docs/param-registry-round1025.meta.md` (1) — `APP_VERSION`
- `tests/test_q07_field_stats.py` (3)
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3)
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1)

## Prompt-audit tree pin

`test_evol018_prompt_audit.py` still expects **389** audited files and passes.
The merge adds no new prompt/code files: the candidate's test files already
exist in the 2.58.321 base, so the count did not change.

## Tests (merged tree)

Speech / direct-chat:

- `test_direct_chat_semantic_stand.py`, `test_direct_chat_semantic_p0.py`,
  `test_direct_chat_speech_01.py`, `test_speech_p0_corrective_l1_route.py`
  → **90 passed**.
- Seal/canon fan-out: `test_asap_fc_voice_l1_decision_profile`,
  `test_evol_evidence_routing`, `test_evol_w17_small_canon_reqs`,
  `test_p0_goal_media_2026_11_25`, `test_p0_prompts_core`,
  `test_post_asap5_w1_writer_core` → **190 passed**.
- Remaining seal fan-out: `test_post_asap5_w2_tech_reasoning`,
  `test_prompt_migrations`, `test_asap2_clar_contract`,
  `test_asap_speech_r3b_canon`, `test_expression_isolation_followup`,
  `test_q07_field_stats` → **108 passed, 1 known base failure** (below).
- `test_direct_chat.py` → **161 passed**; `test_direct_chat_prompts.py` +
  `test_direct_chat_handlers.py` → **112 passed**.
- `test_evol018_prompt_audit.py` → passed (389).

Moderation / identity:

- 4-file core (`test_moderation_production_fix`, `test_shop_moderation_intake`,
  `test_shop_moderation_intent`, `test_mtproto_identity_01`) →
  **162 passed**.
- `pytest tests -k moderation` → **145 passed** (reproduced in chunks; the
  single whole-tree invocation restarted the tool environment before finishing,
  so the exact same selection was split across its moderation-bearing files).
- `test_shop_duration_limits` + `test_shop_vote_lifecycle_adaptive` → **49
  passed**; `test_shop_window_lifecycle_02` + `test_duration` → **44 passed**;
  `test_database.py` → **98 passed**.

Static:

- `py_compile` of all 22 changed `.py` files → **0 failures**.
- `node --check web/app.js` → exit 0.
- `git diff --cached --check` (staged merge) → clean.

### Known base failures (pre-existing, not caused by this merge)

Confirmed independently on base `5a7c9343` **and** candidate `5be27042`:

- `tests/test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`
  — `FakeDB` lacks `.db` / `record_bot_output` (test-harness stub drift).
- `tests/test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
  — `internal.lore.init` pointer `lore_worker.py:709` drifted (registry
  pointer bookkeeping, unrelated to prompts/seals).

## Rollback

- Code-only rollback to `5a7c934342aa5dcbf00b93a8706e91fae9b7f9f6` is safe.
- No schema/migration change in this merge: 2.58.321 already carries v62/v63
  and `shop_moderation_rules.match_media`; speech adds code/prompt only.

## Not performed / remaining

- **No deploy**, no production changes.
- **No Telegram live acceptance**; the Reviewer runs live separately.
- **No live stand** (LLM-dependent P05/P08/P09/P10/P12–P15 acceptance is not
  claimed here; only the deterministic stand/contract tests above).
- Review and delivery remain for the Reviewer/Orchestrator.
