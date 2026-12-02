# Release 2.58.298 - independent final re-review (r3, corrective b71c33b0b)

**Verdict: APPROVED_FOR_RELEASE_PREPARATION** - BLK-03 is fixed and independently
reproduced; BLK-01/BLK-02/NB-01 are re-proven on the exact candidate; NB-03 is
fixed. No new blocking finding. No product, test, plan or production change was
made by this review; only this file was added. No push, no deploy, no SSH, no
real Stars, no live Telegram send.

## 1. Exact candidate identity

| Item | Value |
|---|---|
| Candidate commit | `b71c33b0b89edf27a2ce07bcaf44500c9228417b` |
| Actual tree of `b71c33b0b^{tree}` | `61d9fdb0e4d8485a8fda9999d81b2e051f5536ae` |
| Parent commit | `92d73368a7dd2a0f2d9d4801fa331c73ef7e5401` (review r2 docs) |
| Previous product candidate | `a4a4c8fa530f5bfbc00614a00c72971a9126c054` (tree `4dcbcd408ce92ee68ec30e1907b227d8b97730f6`) |
| Worktree HEAD at review | `33c3bff536fa560e5c22d3148d83e8ee4bdc23a9` (branch `release-2-58-298`) |
| Docs delta above candidate | `git diff b71c33b0b 33c3bff53`: 2 files, +104/-1 - corrected r1 tree row + this file added after review |
| Product/test delta vs `a4a4c8fa5` | 2 product + 2 tests, +174/-2: `handlers/shop_panel.py`, `services/managed_directives.py`, `tests/test_managed_directives.py`, `tests/test_shop_release_258298.py` |
| Migrations | none added; v58 (`shop_panel_drafts_v58`) code byte-identical to `a4a4c8fa5` (no migration file in the delta) |

Identity was verified with `git rev-parse` directly (candidate tree equals
`61d9fdb0e4d...`, parent equals `92d73368a`, prior candidate tree equals
`4dcbcd408...`). The r1 evidence tree row is now corrected to
`4dcbcd408ce92ee68ec30e1907b227d8b97730f6` (NB-01 r2 closed).

## 2. Product change under review

`handlers/shop_panel.py`:

- New `_intake_owns_term(session)` returns true for `INTAKE_PRODUCTS`
  (`MODERATION`, `PERSONALITY_VOTE`) or any draft with `intake_session_id`.
- `_duration_choice_needed()` now returns `False` for those drafts, so an
  expired intake draft follows the semantic/intake recovery path instead of
  being pushed into the catalog term chooser (the r2 BLK-03 defect).
- The `awaiting_duration` rendering block in `_handle_recover()` is additionally
  guarded by `not _intake_owns_term(session)`, so a persisted intake draft in
  that stage falls through to the intake preview / re-describe branch.

`services/managed_directives.py`:

- `update_directive()` preserves `_outcome_unknown` on an explicit limits edit,
  next to the existing `_delivery_confirmed` preservation (NB-03 r2). The marker
  stays internal: `_public_limits` filters it.

## 3. Independent evidence (this environment, Python 3.12.0, Node 24)

Probes were run outside the repository against the exact candidate tree; they
use the real `handlers.shop_panel` callback path, the real
`SQLitePanelDraftStore`, the real `ShopModerationIntake`, and configured
`shop.products.moderation.tiers`. Probe scripts are throwaway temp files and
were not added to the repo.

### BLK-03 - expired intake draft

| Check | Result |
|---|---|
| A. Natural moderation purchase (detector `duration=None`), tiers `86400/75`, draft `intake_preview` with `intake_session_id`, aged past `PANEL_SESSION_TTL` -> `sp:rf` | `intake_preview`; no «Услуга временно недоступна», no «Выбери срок», no `sp:nd:` buttons, 0 invoices/orders, view «Предложение на голосование» |
| A2. Genuine `sp:ic` after recovery | exactly 1 invoice (75 ⭐) and 1 MODERATION order |
| B. Same expired intake draft, intake lane unavailable (`intake=None`) -> `sp:rf` | `awaiting_description`, «Опишите действие ещё раз одним сообщением», no chooser, 0 invoices |
| C. Persisted intake draft forced to `awaiting_duration`, then `sp:r` (superseded) | `intake_preview`, no chooser, 0 invoices |
| C2. Persisted intake draft in `awaiting_duration`, expired past TTL -> `sp:rf` | `intake_preview`, no chooser, 0 invoices |

The guard covers a persisted intake draft in `awaiting_duration`; no path
rendered the empty `unavailable_session_view`.

### BLK-01 - superseded/expired non-intake must keep the real chooser

| Check | Result |
|---|---|
| D. Superseded PERSONALITY `awaiting_duration` -> `sp:r` | real chooser with both tiers `sp:nd:<token>:3600` and `:21600`, 0 invoices |
| D2. Premature `sp:c` before choosing | 0 invoices / 0 orders |
| D3. Choose `3600` then `sp:c` | exactly 1 invoice + 1 PERSONALITY order |

### BLK-02 - unknown step, `stop_on_failure=false`

Real durable stack, two-step plan (`tool generate_image`, `deliver`),
`limits={"max_runs":1,"stop_on_failure":False}`; step 0 completed `STEP_UNKNOWN`
(`REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN`), step 1 `STEP_DONE`.

| Check | Result |
|---|---|
| Marker path | order `FAILED`, `FinancialState.REFUND_ATTENTION`, `refund.status="attention"`, `outcome_unknown=True`, `delivery_confirmed=False`, no `last_error` |
| RED control (`managed_directives.outcome_unknown` monkeypatched to `False` for settlement only) | `REFUND_PENDING` / `refund=pending` - the marker is the deciding mechanism |
| Delivered oracle (both steps done, no unknown) | order `DELIVERED`, `delivery_confirmed=True`, no marker |

Default `stop_on_failure=true` unknown mapping (via `last_error`) is unchanged
and covered by the existing `test_unknown_outcome_is_attention_not_auto_refund`
/ `test_step_outcome_unknown_maps_to_attention` tests in the passing suite.

### NB-01 - stale intake claim releases once

| Check | Result |
|---|---|
| Fresh `sp:ic` on `submitting` draft (<120 s) | «Уже оформляю заказ», intake.confirm not called |
| `sp:ic` at 121 s | stale claim released, intake.confirm called once, draft `done` with the created `order_id` |
| Subsequent `sp:ic` | `done` path only, intake.confirm not called again |

### NB-03 - marker preserved on explicit limits edit, not public

Real claim/complete unknown step then `update_directive(limits={...})`:
`outcome_unknown` still true after edit and `"_outcome_unknown"` absent from
`directive.limits`. Pass.

## 4. Test and static runs

| Run | Result |
|---|---|
| Six targeted suites (`test_shop_panel_lifecycle_58`, `test_shop_natural_purchase`, `test_shop_release_258298`, `test_shop_task_delivery_state`, `test_shop_adaptive_votes`, `test_shop_personality_task_effects`) | **110 passed** |
| Broad set (all `tests/test_shop_*.py` + action_grants, managed_directives, prompt_field_audit, evol018_prompt_audit, expression_isolation_followup, p0_prompts_core, direct_chat, direct_chat_handlers) | **886 passed, 5 failed** |
| The same 5 failures on extracted base tree `0c71bf46262d3e2528a7f4eeb1a1cca530e1bb35` | **5 failed - base-identical** (4x union/grant env: `test_shop_durable` + 3x `test_shop_union_grants`; `test_prompt_field_audit` `direct.base.synthesizer`) |
| v58 migration (`test_schema_v58_applies_and_drafts_table_exists`, `test_v57_copy_upgrades_to_v58_without_touching_orders`) | **2 passed** |
| `py -3 -m compileall -q bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `py -3 -m tests.routes_contract --check` | CHECK OK for both fixtures |
| `git diff --check` | exit 0 |

### RED / oracle independence

The three tests added by this corrective were run against the extracted
previous product tree `a4a4c8fa5` (tree `4dcbcd408`) with the candidate test
files copied in:

`test_expired_intake_draft_with_tiers_resumes_intake_preview`,
`test_expired_intake_draft_without_live_session_asks_to_redescribe`,
`test_update_limits_preserves_unknown_outcome_marker` -> **3 failed** (RED),
and pass on the candidate. The new regressions would fail a wrong
implementation, so the oracle is independent of the fix.

## 5. Findings

No blocking finding. The r2 BLK-03 is resolved and the earlier BLK-01/BLK-02/
NB-01 remain fixed. NB-03 is resolved. No new failure, no weakened assertion
(the only changed existing test line replaced a single-tier assert with a
two-tier assert), no deleted test, no migration/settings/prompt/media/key change.

Non-blocking observations (no action required for this release):

- **NB-A (coverage limit).** The two new committed intake tests cover the
  expired `intake_preview` -> `sp:rf` path and the no-live-session restart. The
  `awaiting_duration`-persisted/intake variant is covered by this reviewer's
  independent probe (C/C2) but not by a committed test. The guard is the same
  predicate used by both paths, so this is an oracle-strength note, not a defect.
- **NB-B (defensive).** `_intake_owns_term` trusts `intake_session_id` for any
  product. In the current code that field is only written by the intake-describe
  path for `INTAKE_PRODUCTS` (the only assignment is guarded), so no non-intake
  draft can acquire it; no real path is affected.
- **NB-C (honest UI limit).** The changed surfaces are Telegram messages/inline
  keyboards, verified in the deterministic handler harness (FakeBot text and
  `callback_data`). No live Telegram/browser render was performed because the
  task forbids live sends; there is no SPA/web-UI change in this delta.

## 6. Verdict

**APPROVED_FOR_RELEASE_PREPARATION.** The corrective is contained to the
declared 2 product + 2 test files plus evidence, fixes BLK-03 without disturbing
BLK-01/BLK-02, preserves the internal marker, and shows no new failure against
the base. Proceed to the authorized release-preparation/DevOps step; final
deployment verification remains the DevOps responsibility.

No push, no deploy, no production/SSH, no real Stars were performed by this
review.
