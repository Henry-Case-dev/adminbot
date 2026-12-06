# MODERATION-COMPLETE-01 — universal moderation corrective

- **Task:** MODERATION-INTERACTION-ACCEPT-01 (P0), EPIC-LIVING-PERSONALITY
- **Owner source:** `plans/owner_inputs/2026-12-07-moderation-complete.md` (parts I–VII, §§1–27)
- **Approved base:** `3c7c45a54c6c8aac9de1bb650a969e864e644155`
  (MODERATION-INTERACTION-CORE-01 integrated, not yet in production)
- **Code candidate:** `22ba147505ea72f724417a86fbf5788c71129283`
  (first corrective `f3f33dc828578e6fb59f01be7a64ca452961a684`; the extended
  matrix/report is `plans/reports/moderation-complete-matrix-2026-12-07.md`)
- **Branch/worktree:** `fix/moderation-complete-01` /
  `...\EPIC-LIVING-PERSONALITY-2ef6a0d1792c-b2038f69`
- **Deploy:** not performed (not assigned).

## 1. Defects fixed at the shared boundary

### 1.1 Accumulated impact was not classified (split bypass, §8/§14)

`services/shop_vote_policy.classify_consequence` used only the newest
`duration_seconds`. `services/shop_vote_conditions.build_plan_input` already
computed `projected_total_seconds`, but `_class_for_action` ignored it.

RED on `3c7c45a5` (manual probe): existing 3 h mute + new 1 h purchase with
`projected_total_seconds = 15 h` classified as **moderate** with empty issues.
A series of short purchases could therefore stay below the serious collective
consent floor while the actual restriction grew.

Fix:
- `classify_consequence(..., effective_total_seconds=...)` uses
  `max(purchased, accumulated total)` for the mute class;
- `_finite_impact_total` reads `projected_total_seconds` (or
  `existing_remaining_seconds + duration_seconds`);
- `build_plan_input` and `_class_for_action` both use the accumulated total, so
  the frozen `server_consequence`, planner bounds and validator agree.

New regression: `tests/test_shop_vote_lifecycle_adaptive.py::test_accumulated_impact_raises_the_consequence_class`.

### 1.2 No exact tariff offered no real alternatives (§3)

`services/shop_moderation_intake._preview` returned a generic "term is not in
the available tariffs" and no options. The live catalog was never shown.

Fix: for `moderation` with `invalid_tier`/`invalid_duration`, the intake builds
a clarification from the same scoped catalog (`_duration_alternative_question`
+ existing `_duration_options`). It lists only real purchasable terms with
their real prices, keeps the requested term in the pending intent and creates
no order. No rounding, no automatic nearest/indefinite substitution.

New regression: `tests/test_shop_moderation_intake.py::test_missing_exact_tier_offers_only_real_catalog_options`.

### 1.3 Standing delete was unconditional (§7)

The model prompt/schema had no message-kind condition; a purchased
"delete only photos" rule would have deleted every message of the target and
could not be represented in `shop_moderation_rules`.

Fix:
- typed `match_media` (`photo|video|document|animation|audio|voice|video_note|sticker|text`)
  in `ParsedIntent`/`IntentDraft`, prompt, frozen-intent validation and policy
  document/effect mirror;
- additive `shop_moderation_rules.match_media` column (idempotent
  `ensure_schema` migration, no destructive change);
- `handlers.shop_votes.message_media_kind` passes the formal Telegram update
  property; `handle_message` deletes only matching messages, does not count
  non-matching messages toward cadence, and never affects other participants;
- preview and poll question state the condition explicitly;
- a media filter on a one-shot action is rejected (`condition_invalid`), and
  complex semantic conditions are referred to clarification instead of being
  widened to "all messages";
- duration/action edits preserve the condition.

New regressions:
- `tests/test_moderation_production_fix.py::test_long_delete_rule_respects_media_filter_and_scope`;
- `tests/test_shop_moderation_intake.py::test_conditional_media_delete_is_explicit_before_purchase`;
- `tests/test_shop_moderation_intake.py::test_editing_term_keeps_conditional_delete_filter`;
- `tests/test_shop_moderation_intent.py::test_media_filter_is_typed_only_for_standing_delete`.

## 2. Verification run on the candidate

```text
python -m pytest \
  tests/test_moderation_interaction_core.py tests/test_moderation_indefinite.py \
  tests/test_moderation_durable_slice.py tests/test_moderation_durable_slice_corrective.py \
  tests/test_moderation_production_fix.py tests/test_moderation_review_corrections.py \
  tests/test_shop_moderation_intent.py tests/test_shop_moderation_intake.py \
  tests/test_shop_vote_lifecycle.py tests/test_shop_vote_lifecycle_adaptive.py \
  tests/test_shop_adaptive_votes.py tests/test_vote_simulation_acceptance.py \
  tests/test_shop_vote_effects.py tests/test_shop_votes_handlers.py \
  tests/test_shop_vote_notify.py tests/test_shop_vote_store.py \
  tests/test_shop_duration_limits.py tests/test_shop_release_258297.py \
  tests/test_shop_natural_purchase.py -q
# 499 passed, 1 warning
```

Baseline focused suites from the prior acceptance report (215 tests):
`221 passed` after the new regressions. Adjacent shop/directives suites:
`270 passed`. Python compile of every changed module: OK.

The prior MODERATION-INTERACTION-ACCEPT-01 blockers MI-ACC-01..10 are covered
by the already integrated `test_moderation_production_fix.py` /
`test_moderation_review_corrections.py`; those 64 tests pass on this candidate.

## 3. Extended classes and what remains

M26/M28/M29 are implemented on this candidate; see
`plans/reports/moderation-complete-matrix-2026-12-07.md` for the row-by-row
V/M/§12/§14/§15 evidence.

Still not done in this isolated run:

1. **Non-media semantic conditions** ("only messages with…", "only ads"):
   the model is instructed to ask for a formal message kind instead of widening
   the effect. Only the deterministic media-type filter is implemented.
2. **Real live matrix** (LIVE-01..18, V01–V18/M01–M30 live parts, real Stars,
   real Telegram membership, real LLM formulations unknown to Builder): not
   performed in this isolated build.
3. **Deployment/production identity/effective config**: not performed.

## 4. Forbidden-mechanism check

- No second runtime, Action Router, Writer, moderation framework or scheduler.
- No tariff/price/duration constants added; all terms come from the live
  per-chat catalog. No hardcoded tariff names or coefficient.
- No semantic regex/dictionary/phrase routing; the model supplies typed intent,
  server code validates capability, target, duration, media kind and state.
- The only schema change is an additive nullable/defaulted column with an
  idempotent migration; no user data is removed and old rows stay `match_media=''`
  (any message, current behavior).
- No test-only production command, synthetic vote, fake payment or authority
  bypass.
