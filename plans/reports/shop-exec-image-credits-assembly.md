# Shop image credits + free-price semantics — assembly evidence

**Branch:** `shop-exec-image-credits` (dedicated worktree).
**Base:** `47d399e2257c8e152bd80a901960d116de2223a0` (production 2.58.295, schema v53).
**Product commits:** `582e958f5a9d35c37a2d78148d34446d70be8ac5` (initial) + `043ab91eb005b0e4cc6db1beb743dcf57f711aea` (review fixes), final tree `49d772ea222fd792be4b1857762e012e1d6ebe06`.
**Worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\shop-exec-image-credits-bc2b695e7497-b0e9aa71`.
**Docs commit:** separate commit for this file only.

## 1. Scope actually implemented

1. `IMAGE-STARS-CREDITS-20261107` reconciliation:
   - generation **packages** (default 3) instead of one prompt-bound generation;
   - personal free daily quota per `(chat_id, telegram_user_id)`, `0` = unlimited;
   - durable paid-credit lots per order/charge, cumulative, long-lived;
   - atomic reservation before generation; debit only after confirmed delivery;
   - release on generation failure / confirmed non-delivery;
   - idempotent package grant by order; package purchase without prompt;
   - optional resume of the original blocked request after the grant;
   - no second scheduler/provider pipeline: existing `ShopEffectRegistry`,
     `task_jobs`, Action Grants, `image_generation` produce/deliver are reused.
2. `SHOP-PRICE-FREE-SEMANTICS-01`:
   - NULL/unset/not configured price = **free** at catalog/evaluate/quote/checkout;
   - explicit `0` Stars = free; `>0` = normal Stars;
   - invalid price = explicit configuration error (`INVALID_PRICE`), never 0;
   - no implicit `FACTORY_STARTER_TIERS`; only explicitly saved prices/tiers
     create a paid product; saved non-zero values are preserved;
   - availability is the separate `shop.products.<key>.enabled` setting
     (and the existing module/executor/vote/rights checks), never price presence;
   - free orders use the real order → grant → queue → worker → delivery path,
     no invoice/pre-checkout/secret/successful_payment/revenue ledger entry.
3. `ADMIN-BYPASS-FIX-01`:
   - verified global admin bypass is payment-only; missing/invalid commercial
     price no longer blocks an implemented product;
   - disabled product, scope, target/payload validity, vote/slot/rights and
     executor availability still block;
   - no fake payment, no revenue, no user tariff change.

`web/`, `handlers/`, and `bot.py` were **not edited** (owned by other lanes).

## 2. Catalog / quote contract

### `ShopCatalog.effective(product)`

| Input | Result |
|---|---|
| price key absent/NULL/empty | `price_state=CONFIGURED`, `price_xtr=0`, no `PRICE_MISSING` |
| explicit `0` | same: free |
| explicit `>0` (or explicit tiers) | `CONFIGURED`, paid |
| invalid value (`"abc"`, negative, bool, float) | `INVALID`, `price_xtr=None` |
| `shop.products.<key>.enabled=false` | `enabled=False` (availability), price unchanged |

- `FACTORY_STARTER_TIERS` removed. Only explicitly saved `price_xtr`/`tiers`
  create paid prices. Saved owner values audited in tests: personality
  `10/25/50/150`, avatar `5/15` are preserved **when saved**.
- `image_generation`:
  - `pack_size` from `billing.image_paid_pack_size` (default 3, positive int,
    string digits accepted; invalid falls back to 3);
  - price from `billing.image_pack_price_xtr`, with legacy
    `shop.products.image_generation.price_xtr` still honored if billing is unset;
  - sales switch: `billing.image_stars_enabled` (default true) AND product enabled;
  - no duration tiers.

### `ShopCatalog.evaluate()`

- No `PRICE_MISSING` and no price-derived unavailability.
- `INVALID_PRICE` still blocks non-admin.
- Global admin bypass removes only price reasons; all execution-safety reasons stay.
- `image_generation` no longer requires a prompt (`TARGET_REQUIRED_PRODUCTS`
  contains only moderation/personality_vote).

### `ShopCatalog.build_quote()`

- Free (`NULL`/0): `list_price_xtr=0`, `actual_price_xtr=0`,
  `authorization_source=ZERO_PRICE`, no secret required.
- Positive: `authorization_source=STARS`, exact immutable `list_price_xtr`.
- Admin bypass: `ADMIN_BYPASS`, `actual_price_xtr=0`, `list_price_xtr` keeps the
  configured snapshot if any.
- `image_generation` immutable terms:
  - `unit="generation"`, `pack_size=<snapshot>`,
    `pricing_key="billing.image_pack_price_xtr"`;
  - optional `resume_prompt`, `origin_request_id`, `reply_to_message_id` when the
    purchase started from a blocked request; a storefront package purchase has
    none of them and needs no prompt.
- Generic payload passthrough for `personality`, `task`, `avatar`:
  - `quote.terms["payload"]` keeps validated `text`, `description`, `file_id`,
    `asset_id`, `media_ref`, `mime_type`, `reply_to_message_id`;
  - text is **not truncated** by an artificial quota; unknown keys are ignored;
    wrong types/empty values → `TARGET_UNAVAILABLE` before payment;
  - `chat_id`, if present, must match the quote scope.
- `ShopContextProvider.context_for_order()` restores `terms["payload"]` (and
  legacy `terms["params"]`) so pre-checkout / restart keep the input.

## 3. Free checkout / execution path

- `ShopPaymentService.start_purchase()` free path:
  `quote.requires_stars == False` → `authorize_free` → `_enqueue_after_paid` →
  Action Grant + `task_jobs`; never `create_invoice`, never `_require_secret`.
- Worker/gate/consume/delivery are the existing ones. A failed free order becomes
  `cancelled` (human text “Бесплатный запуск отменён”), not a refund.
- `shop_store` receives no fake payment/credit ledger row; `outbox_entries()` stays
  empty for a free order (tested).
- Restart/replay: the same durable order/job is reused; package grant is unique
  by `order_id`; a second worker tick does not grant twice.
- Admin free run is `ADMIN_BYPASS`, zero revenue, same fulfillment.
- Existing positive prices: unchanged; `STARS` invoice path is untouched.

## 4. Image credit ledger (migration v56)

Additive block, delimited in `services/database.py`
(`_SCHEMA_VERSION_IMAGE_CREDITS = 56`,
`_migrate_image_credits_v56`, step `image_credits_v56`) **after** shop v53.
Release assembly must order v54 (directives) and any moderation v55 before it.
No edits to v54/v55 or their modules.

Tables (`services/image_credits.py`, owner of DDL):

- `image_credit_lots`: one row per order, `quantity/consumed/reserved/revoked/
  frozen`, scope `(chat_id,user_id)`, origin source/charge.
- `image_credit_reservations`: unique `idem_key`, source
  `free|free_unlimited|paid`, lot, chat day, status `reserved|committed|
  released|denied`.
- `image_free_usage`: `(chat_id,user_id,day)` → used.

Semantics:

- free quota checked first; `0` = unlimited and never spends paid credits;
- paid lots consumed FIFO; available = quantity − consumed − reserved − revoked
  − frozen; conditional UPDATE prevents concurrent overspend;
- `commit` only from `reserved`, once; `release` only from `reserved`, once;
- free release restores the same day's usage; paid release restores the reserved
  unit without a debit;
- restart persists balance because it is SQLite `DatabaseService` state;
- migration tested on a simulated v53 copy: 53 → 56, shop tables retained,
  credit tables created, migration book exactly one v56 row.

Effect (`services/shop_image_effect.py`):

- orders with `terms["pack_size"]` → idempotent credit grant; no provider call;
  returns `image-credits:<order_id>`; worker marks `delivered`;
- legacy one-image orders (no `pack_size`) keep the previous hardened
  generate/deliver branch for in-flight pre-change orders; no new order is
  created in that shape;
- optional resume after grant: normal `produce_artifact`/`deliver_artifact`
  with the origin correlation; generation failure does not fail/refund the
  purchase; image-path idempotency prevents double generation/send.

Generation path (`services/image_generation.py`):

- when a durable `db` is available and a real `user_id` is known, user
  generation reserves free/paid entitlement first, then shared provider budget
  (`worker_budget` per-user journal type, no per-chat product quota);
- delivery success commits exactly one entitlement; generation failure or
  confirmed send failure releases it; shared budget settlement is unchanged;
- covers/initiative/vision paths do not use this path (independent);
- `payment_entitlement` legacy shop branch remains for old orders only.

Configuration keys (param catalog + config cache defaults):

- `limits.image_free_per_user_per_chat_daily` = 1, `0` = unlimited;
- `billing.image_paid_pack_size` = 3, positive int;
- `billing.image_pack_price_xtr` = unset (NULL = free), `>=0`;
- `billing.image_stars_enabled` = true (new sales; spending still allowed when false);
- `billing.image_resume_pending_request` = true.

## 5. API/service contract for the native panel and Mini App

No `web/` edits in this branch. The UI lane can rely on:

1. `ShopCatalog.effective(ProductKey.IMAGE_GENERATION)` →
   `pack_size`, `price_xtr`, `price_state`, `enabled`.
2. `ShopPaymentService.image_credits_summary(user_id=..., chat_id=...)` →
   - `available: bool`, `reason` (only when unavailable; e.g. `chat_required`,
     `ledger_unavailable`);
   - `pack_size`, `price_state`, `price_xtr`, `price_label`
     (`"Бесплатно"` / `"25 ⭐"` / `"Цена не задана"` only for invalid);
   - `sales_enabled`, `can_purchase`;
   - `free_limit`, `free_used`, `free_remaining` (`None` = unlimited),
     `free_unlimited`, `paid_available` (reservations already subtracted).
3. Existing `/api/shop/orders` remains the purchase history source; no second
   history endpoint.
4. Quote payload for product lanes: `quote.terms["payload"]` exact keys above.
5. `image_generation` package terms for the executor:
   `unit`, `pack_size`, `pricing_key`, optional `resume_prompt`,
   `origin_request_id`, `reply_to_message_id`.

Wiring note for the bot/UI lane (not edited here): pass the durable DB to the
service/UI, e.g. `ShopPaymentService(..., image_credits_db=db)` and/or call
`image_generation.set_entitlement_db(db)` once at bootstrap. The image path also
uses the `db` already passed by tool/direct callers.

## 6. Verification

Candidate runs (worktree, `.venv` Python 3.12 / pytest 9.1.1):

| Suite | Result |
|---|---|
| `test_shop_core`, `test_shop_enablement`, `test_shop_web`, `test_shop_image_credits`, `test_shop_image_effect`, `test_shop_durable`, `test_shop_ui_backend`, `test_shop_union_grants` | **247 passed** |
| `test_shop_image_credits` alone | **38 passed** |
| image/budget/action-grants/database/catalog set (18 files, slow repo-scan test deselected) | **599 passed, 14 failed** |
| `python -m tests.routes_contract --check` | **CHECK OK** (main + shop manifest) |
| `compileall` (services + new/changed shop tests) | **0** |
| `git diff --check` | **0** |

The 14 failures in the broad set are not in the changed shop/image code:
- base `47d399e2` spot-check reproduced
  `test_budget_overrides_merge...::test_delete_parity_removes_exactly_one`
  and `test_budget_global_toggle...::test_master_off_overrides_context_on`
  with the same `_FakeChatParams.set_chat_params() missing 'removed'` /
  `direct_chat_service` TypeError;
- the rest are the known base-red budget/menu/JS harness drift
  (`web/app.js` structure) recorded by the 2.58.294 review’s pre-existing
  failures;
- `test_ia_inventory...::test_no_orphan_tabs` is the same pre-existing
  `web/app.js` `MODULES` structural drift, not a catalog pin.
Catalog/fixture tests (`test_round1025_f8_registry.py`,
`test_ia_inventory...` counters/keys) are green: `--check` prints
`CHECK OK: реестр 700 == REGISTRY`.

New/updated tests cover: v56 migration on fresh DB and simulated v53 copy;
per-user/per-chat free quota and day reset; unlimited free; idempotent and
cumulative packages; concurrent reservations; commit once/release restore;
restart persistence; delivered generation charges once; failed generation and
failed delivery release; package effect zero/admin/stars/replay; NULL-free order
through the real worker without secret; 0 and >0 price authorization; invalid
price error; availability independent of price; saved non-zero prices; no
factory tiers; admin bypass with missing/zero/positive price and execution-safety
negatives; generic payload preservation for personality/task/avatar; config
surface.

## 6.1 Independent-review fixes (r1)

- **B1 (quota exhaustion → unknown):** `capability_registry._FAILURE_CODE_BY_REASON`
  now maps `quota_exhausted` → `quota_exhausted`; `image_generation` maps
  `quota_exhausted` to the quota reason class/code and `image_denial_details`
  appends the `/shop buy image_generation` offer for both `budget` and
  `quota_exhausted`. E2E test: exhausted free quota → offer present → package
  purchase → automatic resume consumes exactly one credit.
- **B2 (registry fixtures):** generator reissued
  `plans/docs/param-registry-round1025.tsv`,
  `screen-map-round1025.md`, `param-registry-round1025.meta.md` for 700 keys;
  `catalog_baseline.json` / `f8_baseline.json` updated to 700/299; hardcoded
  294 delta and meta 695/294 pins updated. `gen --check`:
  `CHECK OK: реестр 700 == REGISTRY`.
- **B3 (long payload):** `ShopContextProvider._typed_target` uses
  `normalize_product_payload` for personality/task/avatar instead of the
  256-char `normalize_target_params`; `context_for_order` restores the full
  payload. Tests cover 1700+ chars through quote, context/restart and
  `start_purchase`.
- **N1:** billing `image_pack_price_xtr` description now says NULL = free.
- **N2:** `image_credits.reconcile_stale_reservations()` releases stale
  `reserved` units once (no debit); tested no double charge.
- **N4:** confirmed full refund calls `revoke_order_credits_sync()`; freezes all
  not-yet-consumed units (in-flight included), tested.
- **N6:** cover path test proves `reserve_credit` is never called; Vision and
  initiative use the same independent paths.
- **N5:** admin-bypass display remains UI-lane; service state exposes
  `ADMIN_BYPASS`/free authorization.

## 7. Limitations / not tested live

- No real Telegram/Stars invoice, payment, refund or live Mini App run in this
  branch; no real charges were made. The free path is exercised through the real
  `ShopPaymentService` → grant → `task_jobs` → worker with a temp DB.
- Full refund revocation of unused paid credits is wired: confirmed full refund
  calls `image_credits.revoke_order_credits_sync()` from
  `_finalize_confirmed_refund`; it freezes every not-yet-consumed unit
  (including in-flight reservations) so a later release/commit cannot
  resurrect a refunded credit.
- `billing.image_order_ui_cleanup_minutes` / user status texts are UI-lane work;
  the service exposes data, not the final panel copy.
- Registry fixtures/TSV/screen-map were reissued for 700 keys
  (`catalog_baseline.json`, `f8_baseline.json`, `plans/docs/*`); the generator
  `--check` is green. One legacy UI-structure test
  (`test_ia_inventory...::test_no_orphan_tabs`) remains red from the existing
  `web/app.js` `MODULES` drift, not from catalog growth.
- Paths without a durable `db` fall back to legacy per-chat quota; production
  direct/tool callers already pass `db`. Bot/UI wiring remains with those lanes.
- Worktree retained (not removed) for review/assembly; branch not pushed or
  deployed.

## 8. Live-verifiable behavior for DevOps

1. With no saved image price, `/shop`/panel shows the package as free
   (`price_label="Бесплатно"`), no invoice/secret is required, order becomes
   `authorized_unpaid` then `delivered`, and credits increase by `pack_size`.
2. With `billing.image_pack_price_xtr=25`, a normal user gets a Stars invoice;
   admin free run does not create revenue and still delivers.
3. A free daily generation decrements `free_remaining`; the next request without
   credits is denied with the package offer; buying a pack adds
   `paid_available`; a delivered generation reduces it by one; a failed
   generation/delivery leaves it unchanged.
4. Restart preserves `paid_available`; the same order cannot grant twice.
5. Setting an invalid value via `/api/config` yields `INVALID_PRICE` (blocked),
   not a free or changed product.
