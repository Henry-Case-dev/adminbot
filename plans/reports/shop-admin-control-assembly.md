# SHOP-ADMIN-CONTROL-01 — assembly report

**Task:** complete the administrative shop control surface on top of production
2.58.297.

- **Base:** `0c71bf462` (production 2.58.297, schema v57)
- **Branch:** `shop-admin-control`
- **Product commits:** `b06c0f9cf0b6c531beb095ed0d1fd7028bd436fa`
  (tree `50a3a3f9e3d3be703fcf67f5d3e52781147c258c`) and follow-up UI fix
  `a8dfae51acd6d94453518fe073dd48f44e618611`
  (tree `021718debd579db01641aabf577b4cfa302fecf7`)
- **Docs commit:** this file (separate commit)
- **Deploy:** not performed (not assigned); no push.
- **Worktree:** dedicated `epic-living-personality-87cdd6f210cf-46aa48a6`,
  clean after both commits.

## 1. What was delivered

The existing storefront/admin split (2.58.297) already had: storefront checkout,
user orders, admin overview, price/tier/enabled editing, admin free run and
emergency stop. This slice completes the missing administrative operations over
the **same** services (no second payment path, no second frontend framework).

### Backend (`web/api/shop.py`, `services/*`)

| Operation | Endpoint | Service reused |
|---|---|---|
| Full order journal + filters (`q`, `status`, `product`, `scope`, `period`) | `GET /api/shop/admin/orders` | `OrderStore.list_all` (new read) |
| Order detail: content, quote, history, ledger, refund state, allowed actions | `GET /api/shop/admin/orders/{id}` | `OrderService`, ledger |
| Manual refund with idempotent guard | `POST /api/shop/admin/orders/{id}/refund` | new `ShopPaymentService.request_refund` → durable `requires_refund` outbox + `record_refund_pending`; the existing refund worker calls `refundStarPayment` |
| Product availability/price/tiers/reset | `POST /api/shop/admin/catalog/{key}` | existing config cache writer |
| Image pack size / free daily quota / package sales / resume | same endpoint (`pack_size`, `free_daily`, `stars_enabled`, `resume_pending`) | canonical `billing.*` / `limits.*` hot keys |
| Voting parameters (poll seconds, quorum, session TTL) | `GET` via overview + `POST /api/shop/admin/settings/voting` | `shop_votes.vote_policy()` hot keys |
| Native panel state | admin overview `settings.native_panel` | `handlers.shop_panel` + `services.shop_panel` |
| Generation credits + free quota + package | `GET /api/shop/balance` | `ShopPaymentService.image_credits_summary` / `services.image_credits` |
| Active directives (tasks / temporary personality) | admin overview `actions` | `services.managed_directives.list_*` (LIVE states) |
| Active votes | admin overview `actions` | `ShopVoteLifecycle.store.open_for_scope_all` |
| Cancel one grant / managed action | `POST /api/shop/admin/actions/{id}/cancel?kind=` | `revoke_grant` + new `action_grants.cancel_managed_action` |
| Cancel one directive | `POST /api/shop/admin/directives/{id}/cancel` | `managed_directives.cancel_directive` |
| Cancel one vote | `POST /api/shop/admin/votes/{id}/cancel` | `ShopVoteLifecycle.cancel(admin=True)` |
| Avatar upload / media reference | `POST /api/shop/admin/avatar/upload` (JSON+base64) | real `AvatarAssetStore.save` → `asset_id` usable by the avatar executor |
| Finance: gross/refunds/net, paid/free/admin counts, refund operations | admin overview `finance` | ledger `balance_xtr` / confirmed / outbox + `list_all` counts |

**Global vs chat separation:** catalog prices/availability are global; the chat
scope limits active actions, orders and votes. The admin overview exposes this
explicitly (`settings.inheritance`, order `scope` filter, scope label).

**Price semantics preserved:** NULL/unset and 0 Stars = free; invalid = config
error; admin free run bypasses payment but not executor/ACL. For
`image_generation`, the price write updates **both** canonical
`billing.image_pack_price_xtr` and legacy `shop.products.image_generation.price_xtr`
so `effective()` and the admin raw view agree after save.

### Frontend (`web/index.html`, `web/app.js`)

- **Orders tab** now loads the server-backed journal with five compact filters,
  expandable detail (buyer, scope, financial state, refund, content, execution
  history, ledger) and a refund button when allowed.
- **Active actions** shows logical entries with `kind`, summary, run count and a
  cancel button that dispatches grant / managed action / directive / vote.
  Emergency stop remains the existing `/api/action-control/stop` with
  confirmation.
- **Finance** shows gross / refunds / net, paid / free (0★) / admin run counts,
  pending refunds and refund operations with an order link.
- **Settings** has a real voting-parameter editor, native-panel state, generation
  package/quota state and global-vs-chat inheritance notes.
- **Product editor** adds image pack size / free daily quota / sales / resume and
  an avatar upload that stores a genuine media reference; the user storefront
  stays a separate surface.
- No duplicate huge admin cards; technical ids appear only in admin detail.

## 2. Tests and results

Baseline was measured on the untouched `0c71bf462` worktree before edits.

| Check | Base | Candidate |
|---|---|---|
| `pytest tests/test_shop_web.py tests/test_shop_ui_backend.py -q` | **61 passed** | **71 passed** (40 + 31; 10 new admin tests) |
| `pytest tests/test_action_grants.py -q` | 27 passed | **28 passed** (+1 managed-action cancel) |
| Broad shop set: ui_backend, core, enablement, panel, votes handlers/lifecycle/store/effects, avatar effect, union grants, durable, image credits | **318 passed** | **318 passed** |
| Final combined focused run (web, ui_backend, action_grants, core, enablement, panel, vote lifecycle, avatar effect) | — | **271 passed** |
| `node --check web/app.js` | OK | OK |
| `node tests/js/shop_ui_test.js` | `SHOP-UI-OK` | `SHOP-UI-OK` (new admin journal/voting/pack/credits assertions) |
| `pytest tests/test_webapp_js_unit.py -q` | **13 failed / 38 passed** | **13 failed / 38 passed** — identical pre-existing failures (`APP_VERSION 2.58.34` pins, `_embedModelSwapGuard`, prov-grid, etc.); `test_js_unit_shop_ui` passes. **No new failures.** |
| `python -m tests.routes_contract --check` | OK | OK after `--emit` (shop manifest 16 routes) |
| `pytest tests/test_asap7_cover_preview.py tests/test_fc_trust_s6_aggregate_api.py -q` | — | **30 passed** |
| `python -m py_compile` changed modules/tests | — | OK |
| `git diff --check` | — | clean |

New coverage includes: NULL vs 0 vs paid, no-op save, 0 Stars, admin free run,
order list/detail/filter, refund guard + idempotency + non-admin + free-order
rejection, image pack/canonical price, voting write/empty/limit/no-PG, real
credits + chat_required, avatar upload validation/reference, directive/vote
cancel dispatch and 404 mapping, managed-action cancel isolation and idempotency.

## 3. Visual acceptance (Playwright, real render)

Ran the real FastAPI app (`create_app`) with a minimal fake ConfigCache and a
real in-memory shop service (no production access, no real Stars charge), then
loaded `/web/`, signed in as a global admin via signed initData and drove the
admin surface.

- Desktop 1440×1000 and mobile 390×844: products, orders, order detail, finance,
  settings, image-generation editor.
- Horizontal overflow: **0** on both viewports.
- Confirmed: KPI, four-tab layout, compact table on desktop / vertical cards on
  mobile, order detail with real content, refund-state messaging, finance counts,
  neutral voting editor, image pack fields and upload control.
- Screenshots retained outside the repo:
  `WorkspaceData/runs/…/probe-96971c8b34/shop_admin_*_{desktop,mobile}.png`
  (12 images). They are intentionally not committed to keep the repo clean.
- Browser Use was unavailable (no live CDP endpoint); Playwright used as the
  permitted alternative.

## 4. Remaining gaps (honest)

1. **Product name/description editing** is not supported by the catalog: titles
   and summaries are fixed `ProductSpec` constants with no setting keys or API.
   The editor shows them read-only with an explicit note. A deeper change to the
   catalog/config registry would be required.
2. **Applied avatar-session admin cancel** has no dedicated API. Revoking the
   grant prevents further execution, and the avatar lifecycle restores the
   baseline at expiry; the admin actions list represents an avatar change by its
   order/grant, not as a separate cancellable session.
3. **Vote cancel** requires the in-process vote lifecycle (wired by `bot.py`);
   without it the endpoint returns an honest 503. Directives/grants require the
   control DB and degrade to explicit unavailable notes when absent.
4. `shop.votes.*` parameters are saved as the existing hot keys the vote engine
   already reads; they were not added to the generic `param_catalog` to avoid
   reissuing its frozen baselines in this slice.

No prices, flags, saved user settings, production data or real charges were
changed during implementation or testing.
