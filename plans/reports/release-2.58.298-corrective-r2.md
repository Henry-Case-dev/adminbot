# Release 2.58.298 — corrective r2 (BLK-03)

Narrow corrective for `plans/reports/release-2.58.298-review-r2.md`
(verdict NEEDS_FIXES, BLK-03). No new features, no migration, no
settings/prompt/media/key change, **no push, no deploy**, no production/SSH,
no real Stars, no live Telegram send.

## Candidate

| Item | Value |
|---|---|
| New candidate commit | `b71c33b0b89edf27a2ce07bcaf44500c9228417b` |
| Actual candidate tree (`b71c33b0b^{tree}`) | `61d9fdb0e4d8485a8fda9999d81b2e051f5536ae` |
| Parent (review r2 docs) | `92d73368a7dd2a0f2d9d4801fa331c73ef7e5401` |
| Previous product candidate | `a4a4c8fa530f5bfbc00614a00c72971a9126c054` (tree `4dcbcd408ce92ee68ec30e1907b227d8b97730f6`) |
| Product/test delta vs `a4a4c8fa5` | 4 files, +174 / −2: `handlers/shop_panel.py`, `services/managed_directives.py`, `tests/test_managed_directives.py`, `tests/test_shop_release_258298.py` |
| Docs delta | corrected r1 tree row (`e0f73bf85` -> `4dcbcd408`) + this report |
| Migrations | none added; v58 (`shop_panel_drafts_v58`) unchanged |

## BLK-03 — expired INTAKE draft no longer routed to an unavailable term chooser

**Cause.** The corrective-r1 `_duration_choice_needed()` only looked at
`duration_seconds is None` plus catalog tiers. Intake products
(`MODERATION`, `PERSONALITY_VOTE`) keep `duration_seconds=None` in the panel
draft (their term lives in the intake session), but the panel's typed target
for them carries only `action`; with owner-configured
`shop.products.<intake>.tiers`, the new expired branch set `awaiting_duration`
and `_send_duration_choice()` rendered
«Услуга временно недоступна: не хватает описания» with no `sp:nd:` buttons.

**Fix (`handlers/shop_panel.py`).**

- New `_intake_owns_term(session)` helper: true for `INTAKE_PRODUCTS` or any
  draft with `intake_session_id`.
- `_duration_choice_needed()` returns `False` for those drafts: the term is
  owned by the intake lane, so the expired recovery follows the existing
  semantic/intake path instead of the catalog chooser.
- The `awaiting_duration` rendering block in `_handle_recover()` is also
  guarded by `not _intake_owns_term(session)`, so a persisted intake draft in
  that stage still falls through to the intake preview/re-describe branch
  rather than the empty chooser.
- Non-intake drafts are untouched: superseded/expired `awaiting_duration` for
  personality/task/avatar still re-offers the real catalog chooser (BLK-01).

**Regression tests (`tests/test_shop_release_258298.py`, real handler + real
SQLite draft store + real intake + configured tiers).**

- `test_expired_intake_draft_with_tiers_resumes_intake_preview` — natural
  moderation purchase (detector `duration=None`) with
  `shop.products.moderation.tiers=[{86400, 75}]` -> draft
  `intake_preview`, `duration_seconds is None`, `intake_session_id` set; aged
  past `PANEL_SESSION_TTL` -> `expired`; `sp:rf` restores `intake_preview`,
  shows «Предложение на голосование», **no** «Услуга временно недоступна»,
  **no** «Выбери срок», **no** `sp:nd:` buttons, 0 invoices/orders; then
  `sp:ic` (the genuine intake flow) creates exactly one order/invoice (75 ⭐).
- `test_expired_intake_draft_without_live_session_asks_to_redescribe` — same
  expired intake draft with no live intake lane -> `awaiting_description` and
  «Опишите действие ещё раз одним сообщением», never the empty chooser.

**RED proof.** With only `handlers/shop_panel.py` stashed both new tests fail
(the old path sets `awaiting_duration` and renders the unavailable screen);
with the fix both pass.

## Contained non-blocking items

- **NB-01 (r2) — r1 evidence tree row corrected.** The r1 table now lists the
  actual tree of `a4a4c8fa5` (`4dcbcd408...`), not the parent commit.
- **NB-02 (r2) — full tier assertion.** The BLK-01 expired test now asserts
  both catalog buttons (`sp:nd:<token>:3600` and `:21600`) before pressing
  the 6-hour one.
- **NB-03 (r2) — `_outcome_unknown` preserved on explicit limits edit.**
  `update_directive()` now keeps `_outcome_unknown` alongside
  `_delivery_confirmed`; a new test
  (`test_update_limits_preserves_unknown_outcome_marker`, real
  claim/complete unknown step then explicit limits edit) proves the marker
  survives and never leaks into public `directive.limits`. RED without the
  source change, GREEN with it.

## Verification (this environment, Python 3.12, Node 24)

| Run | Result |
|---|---|
| Six targeted suites (`test_shop_panel_lifecycle_58`, `test_shop_natural_purchase`, `test_shop_release_258298`, `test_shop_task_delivery_state`, `test_shop_adaptive_votes`, `test_shop_personality_task_effects`) | **110 passed** (+2 new intake regressions vs the 108 of review r2) |
| BLK-01/BLK-02/NB-01 regression re-run (superseded, expired, intake stale claim, two unknown-outcome tests) | **6 passed** (3 + 2 + 1) |
| New NB-03 marker test | **1 passed**; **1 failed (RED)** with `services/managed_directives.py` stashed |
| Broad set (all `tests/test_shop_*.py` + action_grants, managed_directives, prompt_field_audit, evol018_prompt_audit, expression_isolation_followup, p0_prompts_core, direct_chat, direct_chat_handlers) | **886 passed, 5 failed** — the same base-identical failures as review r2: 4 × union/grant environment (`test_shop_durable`, 3 × `test_shop_union_grants`) + `test_prompt_field_audit` (`direct.base.synthesizer`); no NEW failure |
| Migration v58 (`test_schema_v58_applies_and_drafts_table_exists`, `test_v57_copy_upgrades_to_v58_without_touching_orders`) | **2 passed**; v58 code untouched |
| `py -3 -m compileall -q bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `py -3 -m tests.routes_contract --check` | `CHECK OK` for both fixtures |
| `git diff --check` | exit 0 |

## Scope / notes

- No migration added; v58 remains the only new schema and is byte-identical to
  the prior candidate.
- No settings/prompt/media/key/.env change; no deleted files; no test assertion
  weakened. The handler fix is limited to intake term ownership; non-intake
  BLK-01 behaviour is unchanged.
- The changed Telegram views were verified through the deterministic handler
  harness (FakeBot text/buttons), not a live Telegram/browser render; that is
  an honest coverage limit.
- **No push. No deploy.** Nothing was sent to production/SSH or Telegram.
