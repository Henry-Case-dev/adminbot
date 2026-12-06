# SHOP-LIVE-01/02/03 — live corrective on 2.58.316

- **Base / production:** `60c78ec0ce237c0afae356607d4b79b33e957c6f` (2.58.316)
- **Branch:** `fix/shop-live-corrective-01`
- **Candidate:** branch tip (exact SHA returned to Orchestrator)
- **Scope:** shop editor/save/resolution + first per-chat write; no version bump,
  no deploy, no schema/migration, no new endpoint/flag.

## LIVE-01 — product-level moderation tier save broke fixed-only actions

**Cause:** a product-level `pricing_mode=tiers` was inherited by every
moderation action. Fixed-only actions (`permanent_ban`, `unmute`, `unban`,
`kick`, `delete_message`, `media_allow`) hit
`incompatible_inherited_mode`; an indefinite-only grid left
`delete_new_messages`/`media_restrict` unsupported. The tier save also erased
the product fixed price.

**Fix:**
- `services/shop_catalog.py`: when a fixed-only moderation action inherits a
  product-level tier mode, resolve the compatible fixed/free value of the same
  scope instead of inheriting the unexecutable tier mode. No price is invented
  from an unrelated tier; without a fixed/free value the historical invalid
  state remains.
- `web/api/shop.py::_pricing_write_plan`: the product tier save now pins each
  fixed-only action's current compatible fixed/free price as action-level
  keys (mode/price/tiers) before switching the product default to tiers. It
  keeps the product fixed price instead of nulling it, and rejects an
  indefinite-only product grid that would make finite-only actions
  unavailable (names `delete_new_messages`, `media_restrict`). If a fixed-only
  action has no compatible price, the save is rejected with an inline
  `tier_invalid` message naming the actions.
- The admin overview after the save reports every action available; no silent
  `invalid_price` / `not_configured`.

## LIVE-02 — finite-only personality silently saved 3600 for an empty term

**Cause:** a newly added tier started with a synthetic `1` hour default for
finite-only products, so an empty-looking row saved as 3600; the client also
sent empty terms as indefinite while the backend only rejected them after the
fact.

**Fix:**
- `web/app.js::shopAdminAddTier`: a new tier starts with an empty duration.
  For a finite-only product Save is blocked by the existing inline validation
  (“Срок обязателен” / “не поддерживает бессрочный срок”); no request is sent.
- Backend `_validate_tiers`/`canonicalize_tiers` continue to reject explicit
  empty, missing or indefinite terms for a finite-only product (regression
  tests added); no silent 3600 default exists.

## LIVE-03 — first per-chat save returned 409 for a missing profile

**Cause:** `_apply_chat_patch` raised `ChatParamsConflict(chat_id, None)` when
`chat_profiles` had no row; the UI showed a misleading concurrent-edit 409.

**Fix:**
- `services/chat_params.py::_apply_chat_patch` / `set_chat_params` accept
  `ensure_profile`/`dm`: with no token, a missing profile is created in the
  same transaction (DM keeps the canonical heavy-module OFF defaults; a group
  uses the default row). An explicit `expected_updated_at` still conflicts.
- `web/api/shop.py::_write_scope_items` requests profile creation only when
  `expected_updated_at is None`, and passes the DM flag.
- UI 409 mapping distinguishes an absent-profile conflict
  (`current_updated_at=null`) from a real concurrent edit.

## Tests

- `pytest tests -q -k "shop or duration"` → **1348 passed, 1 skipped**
  (24953 deselected), exit 0.
- Targeted combined set (shop UX/web/core/config/duration/moderation/panel/
  owner-free/grants/durable/union/agentic/managed/duration/chat_params) →
  **486 passed, 1 skipped**.
- `tests/test_shop_live_corrective_01.py` → **6 passed**.
- JS: `SHOP-UI-OK`, `SHOP-CHAT-CONFIG-WEB-OK`; duplicate-keys guard
  `duplicate-problems=0`.
- `py_compile` on changed Python files and `git diff --check`: OK.

### RED on `60c78ec0`

Disposable detached worktree with the new tests only:
- LIVE-01: fixed-only actions resolved `invalid` under the product tier grid;
  the new plan/coverage tests failed (no action pinning / compatibility guard).
- LIVE-02: the new JS test failed with a new finite-only tier
  `duration_value=1` instead of empty (the silent 3600 path).
- LIVE-03: the new shop test received the exact live 409
  `{"code":"conflict","current_updated_at":null}` for a new DM chat; the
  direct `ensure_profile` test also failed (no such contract on the base).
Base result: 5 failed, 1 passed in the new Python file (the backend-only
finite-term rejection was already present); JS failed at the new-tier default.
The disposable worktree was removed.

## Browser acceptance (real rendered app)

Local isolated app with real FastAPI/UI/API/resolver and a mutable catalog;
`plans/reports/shop-live-corrective-01/builder-browser-results.json`.

- `live-01-moderation-after-save.png` — saved a 30m/12 + indefinite/0 grid on
  «Тестовая»: save 200; all 10 moderation actions `available`, configured, no
  pricing issue; six fixed-only actions pinned to fixed 3, the four duration
  actions on tiers.
- `live-02-personality-empty-term-blocked.png` — added a finite-only tier with
  an empty term and price; Save made **0** requests, the editor stayed open,
  inline error “Этот товар не поддерживает бессрочный срок.”.
- `live-03-dm-task-saved.png` — first save in DM `9191771888` (`task` price 7)
  returned **200**, not 409; reopen showed 7; overview `price_state=configured`,
  `pricing_source=chat_product`, `availability=available`.

## Rollback / remaining

Code-only rollback to `60c78ec0` (2.58.316); no data/schema change. No version
bump, deploy, SSH, Gateway, live Telegram/Mini App or Stars action was
performed. Remaining: independent Reviewer and live re-check on the deployed
candidate (the local browser run is evidence, not a deployed acceptance).
