# Visual scope — MODERATION-PRICING-01 r6

No UI, view, copy, keyboard, callback-data or price/consent/duration/fingerprint
change is part of this fix.

- Changed files: `handlers/shop_panel.py`, `services/shop_moderation_intake.py`,
  `tests/test_moderation_target_edit_stage_panel.py`,
  `tests/test_shop_moderation_intake.py`.
- No `web/`, `media/`, `services/shop_panel.py` or UI template file changed.
- Source diff (`handlers/` + `services/`) adds no user-facing string literal and
  no callback-data literal. Command used:
  `git diff -U0 -- handlers/shop_panel.py services/shop_moderation_intake.py | grep '^+' | grep -v '^+++' | grep -E '"sp:|[А-Яа-яЁё]'`
  returned no matches.  The r6 follow-up (target-scoped predicate and
  describe-path clearing) also adds no string/callback/UI-surface change.
- User-visible behavior stays on existing surfaces: the existing truthful
  own-bot refusal text (`_REASON_TEXT["target_own_bot"]`), the existing target
  question, and the existing preview/confirm card markup. The only behavioral
  change is which provenance branch may keep the established participant and
  that the panel pointer is cleared when the durable checkout clarifies the
  target. No new card/button is introduced.
- The deterministic state tests inspect the rendered card text/keys through the
  real panel handler with a fake Telegram transport (asserting `@u5005` is not
  restored and the old confirm is stale). Rendered UI evidence from the earlier
  r5/final visual reviews remains applicable to these unchanged surfaces; no
  full Playwright/Browser Use rerun was performed for this logic-only fix
  (Law 10 / lean visual rule).
