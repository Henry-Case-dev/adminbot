# Merges and conflict resolution — 2.58.348

Four merges were applied sequentially on top of `3bafd1bc6` with
`git merge --no-ff`, preserving history and explicit staging. Git reported
**no textual conflicts** (`UU/AA/DD = 0`); the three-way auto-merges in
shared files were inspected and verified against both sides.

| Merge | Parents | Commit | Result |
|---|---|---|---|
| Pricing r6 | `3bafd1bc6` + `b3d9cfe13` | `4ec138fe6` | clean; pricing product/tests/evidence applied |
| Event context | `4ec138fe6` + `41b98a132` | `aacad2099` | clean; event product/tests/evidence applied |
| Limits removal | `aacad2099` + `025dbe38c` | `5e8d9f413` | clean auto-merge; inspected `web/app.js` and `services/managed_directives.py` |
| Arch extraction | `5e8d9f413` + `4980d28f9` | `b24d95120` | clean auto-merge in `handlers/shop_panel.py`; pricing changes preserved |

## Shared-file resolution details

### `web/app.js` (limits branch base `74fcbadc` vs master `3bafd1bc6`)

Auto-merged cleanly. Both sides were verified present in the merged result:

- **Preserved from master / 2.58.347 shop UI and Escape fix:** `shop-checkout`
  in the modal stack (`escClose` calls `shopCancelIntake`), `_bindGlobalKeydown`
  for full + compact web, `shopOrderIsActive` / `shopOrderEndMs` /
  `shopOrderEndLabel`, canonical admin semantic intake without the old
  "admin run unavailable" guard, and the related master shop UI changes.
- **Preserved from limits branch `1cd61431`:** admin L1 card default copy
  `Транспортный таймаут модели`, `Максимум выбранной модели`,
  `По окну выбранной модели` (lines around `directL1PlannerCard`).
- `git diff 025dbe38c HEAD -- web/app.js` contains only the later master
  deltas above; the limits admin-copy lines are identical. `node --check
  web/app.js` passed; `shop_checkout_escape_test.js` → `SHOP-CHECKOUT-ESCAPE-OK`;
  all `tests/js/shop*.js`, `asap7_f2_direct_ui_test.js` passed (`logs/static-js.log`).

### `services/managed_directives.py` (three slices meet)

Auto-merged cleanly. Verified combined behavior:

- **Shortfall R11-F1 from master:** `_RUNS_ATTEMPTED_KEY`, `_runs_attempted`,
  delivered vs attempted counters, shortfall and edit-preservation semantics
  remain intact.
- **Event context from `41b98a132`:** `ACTION_DIRECTIVE_EVENT_ADDITIVE_COLUMNS`,
  `ensure_event_content_schema`, `_event_content*`, `_event_projection`,
  `content_json` insert/select and loop data block remain intact.
- **Limits removal from `025dbe38c`:** `create_free_directive(...,
  indefinite=False)`, indefinite interval without `repeat`, `indefinite`
  column persistence and `bounded` audit detail remain intact.
- Verification: event-context 21 suites `796 passed` (includes
  `test_managed_directives*`, agentic, event-context, manager/shop contract);
  `test_shop_task_delivery_state.py` (R11) passed; limits
  `test_free_task_cancel_interval.py` passed; base-identical failures only
  (`logs/event-context-21-suites.log`, `logs/limits-affected-targeted.log`).

### `handlers/shop_panel.py` (pricing r6 + arch extraction)

Auto-merged cleanly:

- Pricing r6 changes (`is_target_scoped_missing`,
  `has_source_unavailable_target`, `reply_is_current_card`, target-scoped
  panel pointer clearing, describe/field-edit/handoff clearing) are all
  present (`git diff b3d9cfe13 HEAD -- handlers/shop_panel.py` shows only the
  arch extraction: 5 insertions, 113 deletions).
- Arch extraction aliases three service functions as the existing private
  handler names and removes the duplicate handler definitions:
  `preview_free_state`, `tier_wait_displayed_terms_match`,
  `tier_wait_is_free_vote` live in `services/shop_panel.py`.
- Pricing focused `24 passed`; pricing targeted batch `424 passed`;
  arch tier/preview/panel batch `54 + 53 passed`.

## Preservation / no-loss checks

- Pricing non-handler files vs `b3d9cfe13`: 0 diff lines.
- Event files vs `41b98a132`: 0 diff lines except `managed_directives.py`,
  whose difference is exactly the limits `indefinite` changes (78 lines).
- Arch `services/shop_panel.py` vs `4980d28f9`: 0 diff lines.
- Limits files vs `025dbe38c`: unchanged except `web/app.js` and
  `services/managed_directives.py`, whose differences are the master R11/shop
  UI/Escape deltas verified above.
- No semantic conflict required dropping either side; no unrelated product
  change was introduced.
