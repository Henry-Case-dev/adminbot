# SHOP-UNIVERSAL-BASE-INTEGRATION-01 — conflicts and resolutions

Base/master: `cbf7421d0b47f37991a7476deade15934e05a986` (2.58.350).
Agency: `62ca239f79b52aa78805d7e8efa0279102e07e66` (product
`e50a6cd2dff18fc6e1d1a51c9ff3a619cca85cf5`, based on 2.58.349
`8f7427c38`). Merge commit: `0032413a36d86ff9fd1891af32b0ed8da2679e16`.

## Textual merge conflicts (3-way)

1. `docs/prompt-versioning-contract.md`
   - Head 2.58.350 added the `SHOP-PRICE-DISPLAY-349-01` paragraph
     (`services/shop_commercial_display.py`, 392 files / 95 candidates /
     93 closed / 2 allowlist / 0 outside).
   - Agency added the `SHOP-UNIVERSAL-AGENCY-01` paragraph
     (`services/capability_catalog.py`, `services/universal_capabilities.py`,
     `services/media_artifacts.py`; its branch comment carried the stale
     pre-2.58.350 93/91 counts).
   - Resolution: kept both paragraphs in chronological order and recorded the
     actual combined tree measurement: **395 files / 95 candidates / 93 closed
     code_source / 2 allowlist / 0 outside**. No prompt constants were added
     by either new module set.

2. `tests/test_evol018_prompt_audit.py`
   - Head asserted `files == 392`; agency asserted `files == 394`; the
     candidate/filter assertions were already 95 / 93 / 2 / 0 on base.
   - Resolution: kept both explanatory comments, set `files == 395` matching
     the combined tree. Verified by `pytest tests/test_evol018_prompt_audit.py`
     (12 passed including factory fingerprint/seals).

## Auto-merged shared files verified semantically

3. `handlers/shop_panel.py`
   - Auto-merge preserved both sides: 2.58.350 group checkout continuation,
     canonical product questions/thread scope, `_checkout_plan_service_id`
     and `_checkout_relation_guidance`; agency avatar upload continuation,
     `NATURAL_PRODUCTS` moderation-field guard for avatar/personality_vote
     and avatar stale-image handling.
   - Adjusted only `_checkout_plan_service_id` docstring: with agency
     `NATURAL_PRODUCTS` now containing `avatar` and `personality_vote`, open
     drafts keep their canonical natural `service_id`; the executor continues
     binding `relation=continue|edit` to the actual open product.
   - `tests/test_shop_natural_personality_group_2026_12_15.py:595` prompt pin
     updated from `service_id="personality"` to `service_id="personality_vote"`
     for the open personality_vote draft, reflecting that legitimate shared
     catalog/addendum contract change. The continuation behavior and all other
     assertions in the suite remain intact (14 passed).

4. `services/chat_prompts.py`
   - Only the agency addendum line was added (mentions `personality_vote` and
     `avatar` service ids). It is passed dynamically as `service_actions`
     data, not part of `prompt_registry.factory_texts`; therefore
     `FACTORY_SET_SHA256_12` / `factory_set_fingerprint()` remain
     `487057e586e7` and `seal_integrity()` is empty. Verified by prompt-audit
     and prompt-seal tests (36 passed combined).

5. `services/shop_catalog.py`
   - `NATURAL_PRODUCTS` now includes `PERSONALITY_VOTE` and `AVATAR`; no
     opposite-side edit, all callers/tests were run together.

## Semantic integration resolutions (needed to preserve both sides' behavior)

6. `services/direct_chat_service.py::_estimate_external_payload_tokens`
   - Symptom: with the agency catalog appended, the direct legacy suite failed
     two `Conversation_Branch` budget tests on the merged tree because the
     estimator counted 30 tool schemas (11 199 tokens) even when the service
     had `tool_router=None`; total estimated external 12 933 +
     reserve 1 600 against `CHAT_CONTEXT_BUDGET_TOKENS=16000` truncated the
     branch block (102 -> 42 tokens).
   - Root cause: the actual pipeline sends no tool definitions when no
     `tool_router` is configured (legacy and L1 tool phases both guard on
     `self.tool_router`), but the payload estimator unconditionally counted
     them.
   - Fix: count tool schemas only when `getattr(self, "tool_router", None)` is
     not None. This keeps the estimate honest when a router is present and
     restores the real no-router payload accounting. `pytest
     tests/test_direct_chat*.py` -> **416 passed**; budget/MCA-07 tests -> 41
     passed.

7. `tests/test_shop_universal_agency_01_followup.py::test_b4_shop_moderation_capability_delegates_checkout_only`
   - Symptom: passed alone / in agency suite, failed in combined broad order
     because an earlier test left `handlers.shop` global `_shop_service` set;
     `handlers.shop_panel.get_shop_panel_service()` falls back to it, so the
     "no panel service" negative check became handled.
   - Fix: test isolation only — save/clear/restore `handlers.shop.setup_shop`
     around the check. No product behavior changed. Combined broad run then
     had only the 5 pre-existing base-identical failures.

No other textual conflicts occurred. `git diff --check`, conflict-marker scan,
AST duplicate-top-level scan over all 80 changed files and `node --check
web/app.js` are recorded in `merged-symbols.txt` / `compileall.txt`.
