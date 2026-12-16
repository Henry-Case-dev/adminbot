# SHOP release 2.58.361 — combined acceptance evidence

Candidate code commit (clean): `b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df`. Branch: `fix/2.58.361-shop-integration` (integrated on production 2.58.360 lineage `a3c7e7641`).
Combined release: `SHOP-CONFIG-SIMPLIFICATION-01` (payment modes, saved tariffs, arbitrary free duration) + `SHOP-UX-COPY-CORRECTION-01` (owner-reference Telegram shop copy, navigation, price/active/history states).

## Scope verified on this candidate

- Shop configuration: global/per-service/chat free/inherit/paid modes; saved tariffs preserved on free toggle and restored on paid; free arbitrary supported finite/indefinite durations without tariff grid; unified canonical effective price and «Бесплатно» across admin web, storefront, Telegram and natural paths; owner-free and member-free distinct; validation 0/NULL allowed while negative/corrupt rejected; historical orders/payments/votes/obligations untouched.
- Telegram shop: main menu and nested screens (Личность/Поручения/Модерация/Аватар/Генерации) match owner reference copy; hidden disabled services without holes; real current-chat prices and canonical `★`; owner actual free as simple «Бесплатно» in cards, previews, `/shop avatar` and published vote terms; one short unavailable reason; active chat services vs personal active/purchases/history separated; indefinite term shown as «бессрочно»; replaced delivered service stays «Заменена новой услугой»; actual numeric generation balance; clarifications/confirmations/cancel/waiting/completion/errors without technical IDs, JSON or template filler.
- Integration fix verified here: explicit fixed-zero reverse moderation base keeps the active-bid auction price (`test_reverse_explicit_free_base_price_stays_valid`), while the explicit free payment-mode layer still yields free; calendar reverse consumer tests pass on merged code.
- Business logic, voting, auth, payments/orders persistence, timers, foreign-message/parallel-checkout protections and Law 14/personality preserved. Schema unchanged (`PRAGMA user_version` 65 / shop 56 / votes 55); prompts unchanged (`FACTORY_SET_SHA256_12 1ade908a92cc`, seal empty, audit 405/96/94/2/0).

## 1. Rendered Telegram shop (SHOP-UX copy) — `PASS`

Driver: `scripts/telegram_shop_copy_sim.py` using the existing populated virtual Telegram simulator (real aiogram Dispatcher, panel/shop handlers, catalog/order/vote stores) and read-only viewer `tools/virtual_sim_viewer/render.py`.
Checks: `checks/telegram_shop_copy.txt`; JSON `json/telegram_shop_copy_checks.json` — candidate `b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df`, dirty `False`, **7 runs / 41 checks PASS**.
Runs:
- `shop-visual-shopux-paid-member` — PASS, 19 checks; run `vtsim-20261216T231847Z-shop-visual-paid-member-c92be2`; HTML `raw/telegram-render/vtsim-20261216T231847Z-shop-visual-paid-member-c92be2.html`
- `shop-visual-shopux-owner-free` — PASS, 6 checks; run `vtsim-20261216T231848Z-shop-visual-owner-free-6e654b`; HTML `raw/telegram-render/vtsim-20261216T231848Z-shop-visual-owner-free-6e654b.html`
- `shop-visual-shopux-disabled-unavailable` — PASS, 3 checks; run `vtsim-20261216T231848Z-shop-visual-disabled-unavailable-0d93d0`; HTML `raw/telegram-render/vtsim-20261216T231848Z-shop-visual-disabled-unavailable-0d93d0.html`
- `shop-visual-shopux-active-history` — PASS, 7 checks; run `vtsim-20261216T231849Z-shop-visual-active-history-5f1ea3`; HTML `raw/telegram-render/vtsim-20261216T231849Z-shop-visual-active-history-5f1ea3.html`
- `shop-visual-shopux-clarification` — PASS, 2 checks; run `vtsim-20261216T231849Z-shop-visual-clarification-8de20d`; HTML `raw/telegram-render/vtsim-20261216T231849Z-shop-visual-clarification-8de20d.html`
- `shop-visual-shopux-vote-publication` — PASS, 2 checks; run `vtsim-20261216T231850Z-shop-visual-vote-publication-da8819`; HTML `raw/telegram-render/vtsim-20261216T231850Z-shop-visual-vote-publication-da8819.html`
- `shop-visual-shopux-avatar-owner-free` — PASS, 2 checks; run `vtsim-20261216T231850Z-shop-visual-avatar-owner-free-8ed0ba`; HTML `raw/telegram-render/vtsim-20261216T231850Z-shop-visual-avatar-owner-free-8ed0ba.html`

Viewer Playwright (`scripts/playwright_viewer_checks.py`): **150 passed, 0 failed** across desktop 1440x900 / mobile 390x844, 14 screenshots `png/pw-viewer-*.png`; 0 page/console errors, no document overflow, no clipped buttons, no legacy `⭐`, no forbidden template/tokens. JSON `json/playwright_viewer_checks.json`, checks `checks/playwright-viewer.txt`.

## 2. Rendered Telegram free-mode / natural flow — `PASS`

Driver: `scripts/telegram_free_sim.py` (same virtual simulator; real Dispatcher, live prompt reply `замути @u5005 на 15 минут` absent from saved 1h/1d/3h grid). Checks: `checks/telegram_free.txt`, JSON `json/telegram_free_checks.json` — candidate `b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df`, dirty `False`, **15 checks PASS, 0 failed**, run `vtsim-20261216T231924Z-shop-visual-shop-release-361-tg-free-moderation-a82c92`, HTML `raw/telegram-render/vtsim-20261216T231924Z-shop-visual-shop-release-361-tg-free-moderation-a82c92.html`.

## 3. Rendered web admin / storefront / checkout — `PASS`

Driver: `scripts/playwright_checks.py` against isolated real FastAPI candidate stand `scripts/stand.py` (real `web.app.create_app`, `/api/shop/*`, catalog/config cache, `web/index.html` + `web/app.js`; only external PG/initData/chat directory/Stars/LLM boundaries are local stand shims). Checks: `checks/playwright.txt`, JSON `json/playwright_checks.json` — **64 checks PASS, 0 failed, page_errors=0, console_errors=0**, candidate `b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df`, version `2.58.361`, 11 web screenshots `png/pw-*.png`.

Covers owner global/service/chat modes save/reload, saved tariffs preserved, free arbitrary duration/indefinite, ordinary member `Бесплатно`, mobile overflow, natural moderation 15m preview/order.

## Automated checks on integrated candidate

- `pytest -q tests/test_shop*.py tests/test_commercial_path*.py tests/test_owner_free*.py`: **2432 passed, 3 failed** — 2 pre-existing baseline failures `test_commercial_path_law13_e2e.py::test_d_owner_bypass_waives_payment_not_vote_or_checks` and `::test_k_execution_error_after_approval_refunds_and_never_claims_applied` (reproduced identically on base `864e7a2bd`), and `test_shop_pending_input_plain_2026_12_12.py::test_edit_stage_plain_correction_keeps_the_same_checkout` (pre-existing on production 2.58.360 `a3c7e7641` due 2.58.359 structured-plan path; not a Shop change; ShopUX branch alone passes).
- JS: `tests/js/shop*.js`, `moderation_preview_selector_test.js`, `lp_final_ui_copy_356_test.js` passed; `node --check web/app.js` OK; `compileall` OK.
- `tools/gen_param_registry_round1025.py --check`: OK (769 parameters); version contract 2.58.361 aligned (settings/meta/index placeholder).

## Limits

Local isolated populated virtual Telegram simulator/read-only viewer and isolated local FastAPI stand only; no official Telegram client, live Stars/provider calls or production deployment in this evidence. Live test-chat pass remains separate targeted check at deployment/availability.
