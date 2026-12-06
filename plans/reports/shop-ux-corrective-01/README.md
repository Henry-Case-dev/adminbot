# SHOP-UX-CORRECTIVE-01 — builder evidence (rev14)

- Base / parent: `9bbdebaf3a2f20e22b630d5f114745cbbd5c3fe7` (production 2.58.315)
- Branch: `fix/shop-ux-corrective-01`
- Worktree: `.../SHOP-UX-CORRECTIVE-01-1c7b3a6d5a50-3894d871`
- Candidate: tip of this branch (exact SHA returned to Orchestrator)
- Previous reviewed candidate: `241ba1e8c` (RED source for R1B/R7/R8)
- Scope: UX/shop only + tests/evidence; version, deploy, Gateway, Stars untouched.

## 1. Rev14 residuals fixed

### R1B — inherited fixed price is known
`shopAdminOpenEditor` now treats an effective `price_state=configured` +
numeric `price_xtr` as a known price even when `price_state_raw=unset`
(no local raw override). Real `invalid`/`pricing_issue` states remain unknown
and keep Save blocked. An inherited fixed price shows its value, Save is
enabled, and Save creates the local chat override (`pricing_source` becomes
`chat_product`). An unchanged inherited fixed Save is not treated as a no-op.

### R7 — storefront shows effective tier values
`shopTierViewOf` no longer replaces duration/price with «Наследует» for
`inherit=true`; public cards show actual `1 ч.` / `10 ★` from the effective
payload. The same effective values feed the shared price/checkout resolver, so
an inherited tier shows its price and stays purchasable instead of returning
the technical marker. The inheritance marker remains internal only.

### R8 — action-level indefinite is fail-closed
`shop_grants` refuses an indefinite moderation quote when `terms.params` has
no `capability`/`action_key` (target-only params). Concrete `mute`/`temp_ban`
remain allowed; rule actions remain finite. `_product_availability` uses
`action_supports_indefinite(effective.spec, effective.action_key)` instead of
`spec.supports_indefinite`.

### Small review items
- `data-shop-admin-tier-enabled` aria-label is dynamic:
  «Тариф выключен: …» / «Тариф включён: …».
- The finite-only empty-term hint «Срок обязателен» disappears when the
  field error appears, so only one message is shown.

## 2. Previously fixed (R1–R6, retained)

- R1: unknown/read-error price is not free; Save blocked; never writes 0.
- R2: compact per-tariff enabled control; disabled tier stays admin-visible
  and is hidden on the storefront; re-enable round-trip.
- R3: indefinite hint only when `supportsIndefinite`.
- R4: legacy tariff description survives rename/price/reorder.
- R5: only explicit boolean/0/1 indefinite; truthy strings are invalid.
- R6: explicit empty duration is indefinite for capable products; missing or
  invalid values are not.
- One availability switch, one price/duration element, per-chat draft binding,
  field-localized errors, compact dirty prompt, mobile cards.

## 3. Browser acceptance (rev14, real rendered UI)

Local isolated app with real FastAPI/UI/API/resolver; `MappingSettings` supplies
global catalog values while the raw cache omits the inherited personality_vote
price, reproducing `price_state_raw=unset` with effective configured 100.
`builder-browser-results.json`; screenshots:

- `review-r1b-inherited-fixed.png` — inherited fixed 100, no unknown warning,
  Save enabled; save `200`, source `chat_product`, reopen price 100.
- `review-r7-inherited-tiers.png` — storefront card shows `Час / 1 ч. / 10 ★`
  and `Сутки / 1 дн. / 50 ★`; no «Наследует»; card is not `is-unavailable`.
- `review-r7-inherited-checkout.png` — opening the card shows the inherited
  tier as `Цена тарифа 10 ★` / `Стоимость 10 ★`, no «Наследует», checkout not
  blocked (owner privilege then offers the free run).
- R2/R4: disabled tier saved, storefront hidden, reopen unchecked, re-enable
  `200`; dynamic aria labels «выключен»/«включён»; `legacy-desc` retained.
- R3: finite-only clear duration → «Срок обязателен» before Save; after Save
  only the action-level error remains (`data-shop-tier-duration-required`
  count `0`), no «Бессрочно», no modal.
- R1: task read-error chat → unknown price, Save disabled, overview/DB values
  unchanged.
- Isolation chat B/A and mobile 390 px no horizontal form scroll.
- `desktop-editor.png`, `mobile-editor.png` refreshed.

## 4. Tests

- `pytest tests -k "shop or duration"` → **1342 passed, 1 skipped**, exit 0.
- Targeted combined set (shop UX/web, catalog/config core, duration limits,
  moderation intent, panel, owner-free, durable/union grants, agentic
  execution, managed directives, duration) → **460 passed, 1 skipped**.
- `tests/test_shop_ux_corrective_01.py` → **17 passed**.
- JS: `SHOP-CHAT-CONFIG-WEB-OK`, `SHOP-UI-OK`, duplicate-keys guard `0`.

### RED on previous candidate `241ba1e8c`
Run in a disposable detached worktree at `241ba1e8c` with the new tests only:
- R1B: inherited fixed payload `priceUnknown=true`, `saveReady=false`,
  price field 100 — Save stays blocked.
- R7: inherited tier view `durationLabel='Наследует'`,
  `priceLabel='Наследует'`, `shopPriceLabel` → «Наследует».
- R8: `ActionGrantsPort.issue_for_order()` with indefinite moderation params
  `{target_user_id:1}` passes the action check and reaches `quote.scope`
  (`AttributeError`), proving the guard was absent instead of failing closed.
The new JS contract test fails at the R1B assertion on that commit; the new
R8 test fails with the same `AttributeError`. GREEN on the candidate after
the fixes. The disposable worktree was removed.

## 5. Not confirmed here (Reviewer/DevOps)

- Real PostgreSQL persistence: the same `chat_params`/`bot_settings` write seam
  runs over an in-memory PG-shaped test double.
- Deployed Telegram storefront/Mini App, public price vs owner-free end-to-end,
  and the independent 23-step §16 matrix after delivery.
- No deploy, SSH, Gateway, real Stars or version change in this candidate.
