# Shop web UI assembly — compact storefront + separate admin surface

**Task:** EPIC-LIVING-PERSONALITY — rebuild the web shop surface.
**Branch:** `shop-web-ui`
**Base:** `47d399e2257c8e152bd80a901960d116de2223a0` (production 2.58.295)
**Worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\epic-living-personality-shop-w-30e60f548eb4-e7b66cf7`
**Product commit:** `1fc49e8c0` (assembly fixes F1-F7 on top of `d986b9289`; this report and screenshots are the separate docs commit on the same branch).
**Status:** implementation + focused checks complete; no push/deploy performed.

## 1. What was built

The old shop page was one long page: storefront cards, checkout fields, purchase history and an admin price list stacked together, with technical moderation fields (`mute`/`kick`/`delete_message`, Telegram user/message ids).

The rebuilt surface keeps the existing Vue app, styles, routing and API. It does **not** create a second app or frontend framework.

### User storefront (`#/shop`, `shopMode = 'store'`)

- Compact header with payment status, refresh and (global admin only) an `Управление` switch.
- Compact generation balance block with honest free-quota state; purchased credits are marked unavailable until the credits API exists.
- Three user tabs: `Витрина`, `Покупки`, `Активные`.
- Six compact product cards (2 columns on mobile, 3 on desktop): icon, human title, 1–2 line description, server price/range, availability/executor state.
- No technical ids, reason codes, payload-secret mentions or infrastructure details in the user text.
- Checkout is a dedicated modal/bottom sheet, not inline forms:
  - one dominant CTA;
  - tariffs from the server;
  - free-text inputs for personality, task, moderation and personality_vote;
  - avatar file preview with an honest "upload not connected yet" state;
  - server price, scope, duration, terms and confirmation;
  - free/NULL/0-Stars path shows `Бесплатно` / `Запустить бесплатно` / `Получить бесплатно` and never opens a Stars invoice;
  - paid path shows `Оплатить N ★` and the existing `openInvoice` flow.
- Purchase history and active actions are compact lists with honest empty/error states and buyer-only amount visibility.

### Admin surface (`shopMode = 'admin'`, global admin only)

Separate from the storefront, not stacked under it:

- Header `Управление магазином` with existing scope selector value, payment status, storefront preview and refresh.
- KPI row: revenue, purchases, active, refunds. Missing data is `—`, not fake zero.
- Tabs: `Товары | Заказы | Активные действия | Финансы | Настройки`.
- `Товары`: compact table/list with separate states for enabled, price semantics (`NULL — бесплатно`, `0 ★ — бесплатно`, `Тарифы`, `Цена задана`, `Ошибка цены`), executor readiness and purchasability. `Настроить` and `Тестировать` per product.
- Product editor drawer/modal:
  - enabled, scope, price, tier editor;
  - distinguishes NULL (empty) / 0 Stars / >0;
  - unsaved-changes warning;
  - reset price, cancel, save;
  - specialized notes for generation packages and voting parameters.
- `Заказы`: search + status/product filters, compact rows, expandable diagnostics (order id, financial state, refund state, support command).
- `Активные действия`: human action titles, scope, initiator, start/end time, cancel for grants; emergency stop/resume with confirmation.
- `Финансы`: confirmed ledger gross/refunds/net, pending refunds, confirmed refund count, source note.
- `Настройки`: payment state, secret configured (boolean only, never the value), availability provider, scope, native panel/voting honest unavailable states, executor list.

### Price semantics (owner correction 2026-12-04)

- `NULL`/unset and explicit `0 Stars` are both **free** in the web surface.
- `>0` is paid via Telegram Stars.
- Availability is a separate server field; price presence no longer determines it.
- The web checkout quotes a missing price through a read-only zero-price catalog view (`_FreePriceSettings` in `web/api/shop.py`) so a free order is created without an invoice.
- Admin free run (`kind=admin`) works with a missing commercial price; it still requires the real executor and normal safety checks.
- Free/admin orders are not counted as revenue; the finance view uses the existing ledger only.
- The product editor keeps NULL and 0 visually and semantically distinct.

### Moderation / personality_vote integration

The UI now calls the semantic intake API from the moderation lane instead of building a parallel parser:

- `POST /api/shop/describe` with `{product_key, text, session_id?}`;
- `POST /api/shop/confirm` with `{session_id}`;
- `POST /api/shop/cancel` with `{session_id}`;
- `GET /api/shop/session/{id}` is available for restore (the UI currently restores by re-opening the product and resubmitting the saved text; wiring the GET is a small follow-up once the route is merged).

Behaviour:

- `personality_vote` works fully in the web surface: free text → server preview → confirm → order/invoice state.
- `moderation` without a Telegram reply returns the server's human clarification (`target_required` / `reply_required`). The modal shows that message and explicitly tells the user to reply to the participant's message in the chat and repeat the request. It does not fake a target or create a second parser.
- If the moderation/vote routes are not merged yet, the UI shows `Семантическое оформление ещё не подключено на сервере.` instead of a generic failure.
- Admin test for moderation/personality_vote is disabled with the honest note `Тест — в чате`, because the intake API has no admin-bypass mode yet.

## 1a. Assembly fixes F1-F7

| Finding | Fix |
|---|---|
| F1 — >256 chars rejected | `web/api/shop.py` routes personality/task/avatar through `_normalize_product_payload_compat` instead of `normalize_target_params`. It uses `services.shop_catalog.normalize_product_payload` after merge and an identical web fallback before merge. Tests cover 257 and 1700 chars through `/api/shop/checkout`. |
| F2 — field mapping | Web legacy keys are mapped to shared commercial keys: `core_text`/`request` → `text`, `avatar_name` → `description`, plus `mime_type`/`media_ref`/`file_id` when present. The server accepts both forms during the transition. Tests cover personality, task and avatar with shared and legacy keys. |
| F3 — NULL vs 0 in admin | Admin overview now returns `price_state_raw` (`unset`/`null`/`zero`/`paid`/`invalid`), `price_xtr_raw` and `tiers_raw_present` from `ConfigCache`, not from effective(). The editor renders NULL as empty and 0 as `0`; save sends only changed fields and a no-op save writes nothing. Tests cover raw NULL vs 0 and no-op save. |
| F4 — stale hint | Removed `заводская лестница` from the tier editor hint. |
| F5 — 360/390 tabs and targets | Shop tabs wrap instead of using nested horizontal scroll (`scrollWidth === clientWidth` at 360/390). Tab and mobile action buttons are 44 px. Admin table switches to stacked cards at ≤1100 px to avoid overlap at 768/1024. |
| F6 — 768/1024 screenshots | Added `admin-products-768.jpg` and `admin-products-1024.jpg`; retook 390 and editor screenshots after F5/F7. |
| F7 — name/description editor | The service has no product-name/description parameter keys. The editor now shows read-only name/description and the exact gap note; editing remains an API gap. |

## 2. Files changed

| File | Change |
|---|---|
| `web/index.html` | Replaced the old shop template with compact storefront, user tabs, checkout modal, admin tabs, product editor, active-actions/finance/settings views. |
| `web/app.js` | Added storefront/admin state, price semantics, checkout modal logic, admin overview/editor/save/reset, action cancel/emergency stop, semantic intake calls, balance, filters, status formatting. |
| `web/static/app.css` | Added compact shop layout, 2/3-column cards, mobile bottom sheet, admin table/cards, editor, empty/loading/error states, 360–1920 responsiveness. |
| `web/api/shop.py` | Added `price_semantics`, executor/purchasable/admin-run fields, free-price quote path, `/api/shop/balance`, `/api/shop/admin/overview`, `/api/shop/admin/catalog/{key}`, `/api/shop/admin/actions/{id}/cancel`; NULL/0 price is free; availability no longer depends on price presence. |
| `tests/js/shop_ui_test.js` | Updated to the new UI contract: NULL/0/paid price states, free checkout copy, semantic intake states, no technical moderation fields, new markers. |
| `tests/test_shop_web.py` | Added free NULL/0 checkout, admin bypass with missing price, admin overview honesty, catalog editor NULL/0/paid, balance, and updated the old missing-price expectations. |

## 3. Verification

### Automated

- `python -m pytest tests/test_shop_web.py -q` — **29 passed** (base had 20; F1/F2/F3 coverage added).
- `python -m pytest tests/test_shop_ui_backend.py -q` — **31 passed**.
- `python -m pytest tests/test_shop_core.py -q` — **53 passed**.
- `python -m pytest tests/test_shop_enablement.py -q` — **8 passed**.
- `node tests/js/shop_ui_test.js` — `SHOP-UI-OK`.
- `node tests/js/qrng_p4_random_ui_test.js` — `QRNG-P4-UI-OK`.
- `node tests/js/round1024_budget_toggle_test.js` — `BUDGET-TOGGLE-OK`.
- `node --check web/app.js` — OK.
- `python -m py_compile web/api/shop.py` — OK.
- `git diff --check` — OK.

### Visual (Playwright, local deterministic harness)

A local-only harness served `web/` with a stubbed fetch/Telegram WebApp (no production host, no secrets, no real payments). Checked real rendered states at **1440×900**, **1024×900**, **768×900**, **390×844**, **360×780** and **1920×1080**. No horizontal overflow (`scrollWidth == clientWidth` at 360/390/1024/1920). F5 measured at 360 and 390: shop tabs wrap (`scrollHeight 100`, `scrollWidth == clientWidth`), tab height 44 px, mobile action buttons 44 px; no nested tab scroll. Admin table stacks as cards at ≤1100 px, so 768/1024 no longer overlap state badges with actions.

Screenshots (committed under `plans/features/epic-living-personality/evidence/shop-web-ui/`):

- `storefront-desktop.jpg` — compact 3×2 storefront, balance, tabs, prices, free/paid labels.
- `storefront-mobile-390.jpg` — 2-column mobile grid, no overflow.
- `checkout-free-task.jpg` — NULL-price free checkout, `Запустить бесплатно`, no Stars copy.
- `checkout-paid-personality.jpg` — paid tariffs, `Оплатить 50 ★`.
- `checkout-admin-banner.jpg` — `Административный запуск — Stars не списываются.`
- `admin-products-desktop.jpg` — KPI, product table, NULL/0/paid and executor states.
- `admin-products-768.jpg` — tablet stacked catalog, no badge/action overlap.
- `admin-products-1024.jpg` — small-desktop stacked catalog, no badge/action overlap.
- `admin-products-mobile-390.jpg` — mobile admin cards, wrapped tabs, 44 px targets.
- `admin-editor-desktop.jpg` — raw NULL price, read-only name/description, tier editor, save/cancel/reset.
- `admin-orders.jpg` — filters, statuses, buyer/chat/amount.
- `admin-actions.jpg` — human action titles, scope/time, cancel, emergency stop.
- `admin-finance.jpg` — gross/refunds/net, pending/confirmed.
- `admin-settings.jpg` — payment/secret/provider/scope/executor diagnostics.

Browser Use was unavailable in this environment: the dedicated automation Chrome at `127.0.0.1:9222` was not running (`BU_CDP_URL unreachable`). The Playwright render above is the available independent visual check; this is stated honestly rather than claimed as a Browser Use pass.

## 4. API gaps / remaining work

1. **Moderation/vote routes not merged into this branch.** The UI calls `POST /api/shop/describe`, `/confirm`, `/cancel` and `GET /api/shop/session/{id}` from `shop-exec-moderation-vote` (candidate `6959796ad`). That lane must merge and include `shop_votes_router` in `web/app.py`. Until then the UI shows the honest "semantic checkout not connected" state.
2. **Service-level price semantics.** `web/api/shop.py` compensates for NULL price by quoting through a zero-price catalog view. `services/shop_catalog.py::evaluate` still reports `PRICE_MISSING`, and the native Telegram panel/other consumers that call it directly still need the service-level correction (owner correction 2026-12-04). The web UI does not edit services.
3. **Payload persistence depends on the commercial merge.** The web layer now maps legacy fields to `text`/`description`/media keys and accepts 257/1700-char input. After `b8aeda00e`, `build_quote` stores `terms["payload"]` for personality/task/avatar. Before that merge the base `build_quote` still ignores non-sensitive payloads, so the order is created but the executor input needs the merged commercial code.
4. **Admin mode for semantic intake.** `describe/confirm` have no admin bypass. The UI disables admin testing for moderation/personality_vote and says `Тест — в чате`. Needed contract: an explicit admin-mode path that still runs the real vote/execution.
5. **Full admin order list.** Only active/executing/delivered orders are exposed via `active_slot_orders`. Needed contract: `GET /api/shop/admin/orders?status=&product=&chat=&cursor=` with buyer/chat/amount/status and detail.
6. **Admin refund action.** The finance view lists confirmed/pending ledger entries, but there is no refund endpoint/button. Needed contract: `POST /api/shop/admin/orders/{id}/refund` with charge binding, idempotency and confirmation.
7. **Voting parameters.** The settings tab shows `Параметры голосований появятся после подключения соответствующего раздела.` Needed contract: `GET/POST /api/shop/admin/voting` for quorum, poll duration and window policy.
8. **Native panel status.** The settings tab shows an honest unavailable state. Needed contract: `GET /api/shop/admin/panel` (published panel, last revision, availability).
9. **Generation credits/packages.** `/api/shop/balance` reports the real daily free-quota state and `credits_available: false`. Needed contract: credit balance, package sizes/prices and purchase endpoint.
10. **Avatar upload.** The UI shows a file input/preview, but there is no web upload/media-ref API. Needed contract: multipart upload returning a server media ref usable as the avatar target.
11. **Managed-action cancel.** Grants can be cancelled; queued/running managed actions can only be stopped via the emergency-stop API. Needed contract: `POST /api/shop/admin/actions/{action_ref}/cancel` for managed actions.
12. **Executors.** In the real base runtime only `image_generation` has a registered effect; the UI shows `Скоро` for the rest. The executor lanes must register the remaining products.
13. **Mini App shell.** The shop remains a compact route inside the existing Vue app (no second app/framework, per §27). A fully isolated lightweight Mini App entry would require a separate frontend, which the architecture forbids; the current page is mobile-adaptive and does not show admin sections to non-admins.
14. **Product name/description editing (F7).** The service has no `shop.products.<key>.title/description` parameter keys. The editor shows read-only name/description and the gap note; editable fields require a catalog parameter API.

## 5. Cleanup

The local preview server and Playwright tab were temporary and are not part of the product. No production host, secrets, real payments or user data were used.
