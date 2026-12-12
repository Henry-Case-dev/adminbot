# MODERATION-PRICING-01 / COMPOSITION-F1 — consent summary uses the current server offer

Builder engineering evidence (not independent approval, not full pricing DONE,
not a deploy). Reservation revision 46, token
`b629413b-8198-4893-aa18-8f2fb0a5dffe`.

## Candidate binding

| field | value |
|---|---|
| BASE product | `1dd0292ad7ade678b30e9f71fd4154010c08035b` |
| BASE tree | `d79fda179582f0600ad60d7fdb2ede4959a0457b` |
| BASE `web/app.js` sha256 | `71a6f0586d97a59210f855e9d956fc3cfcf549f0ae005257d41c77d1e6512e34` |
| immutable review inputs | `evidence/moderation-release-assembly-review-inputs/r2/MANIFEST.json` sha256 `88a4b7c247e6a09aca7bd407bccb339bff71adc5a0f37e4ada816830f9abeffe` (52/52 verified by the accepted executor) |
| prior accepted evidence | `evidence/commercial-consent-ui-independent/composition-1dd0292/ACCEPTANCE.md`, `browseruse.json`, `probes/`, `screens/browseruse-buyer-stale-75.png`, `screens/browseruse-buyer-stale-free.png` (read only, untouched) |
| worktree | `/scratch/worktrees/b09e23f3a1543f6e/MODERATION-PRICING-01-bc1824de100d-03546c9b` |
| product commit / tree | recorded in `candidate.json` (added in the evidence-binding commit) |

## Root cause

The accepted E1 composition is server-correct: the preview text, the confirm
button and the order/invoice path already used the current server offer. But
`web/app.js` updated only `shopIntake` after `/api/shop/describe|confirm`; the
checkout summary in `web/index.html` still read the old `shopCheckoutProduct` /
`shopCheckoutTier` catalog snapshot. After 50 → 75 (or 50 → 0) the rendered
dialog showed `75 ⭐` in the preview/CTA and `50 ★` in “Цена тарифа”,
“Стоимость”, “После оплаты” and the tariff grid. That is a material-offer
contradiction at the exact consent point.

## Fix (frontend only)

One current-offer authority derived from the server preview already in the
payload (`price_text`, `free`, `tier_id`, `duration_seconds`,
`duration_options`). No backend, handler, service, claims, order, calendar,
intake, personality or financial source was changed.

- `web/app.js`
  - `shopIntakePreviewOf` / `shopIntakeCurrentOptionOf` /
    `shopIntakeTierViewsOf` / `shopCheckoutSummaryTierOf`: reuse the existing
    tier view-model shape but drive price/name/duration from the preview.
  - `shopCheckoutTierOptions`: the consent grid lists the server-current
    durations/prices instead of the stale catalog snapshot.
  - `shopTierIsSelected`: marks the server-selected current tariff.
  - `shopSelectTier`: a preview-fixed duration is not silently replaced by a
    stale snapshot row (the user edits the request text, which resets the
    preview and asks the server again).
  - `shopCheckoutPriceLabel`, `shopCheckoutSummaryLabel`,
    `shopCheckoutFooterNote`: “Стоимость”, “После оплаты/запуска” and the
    Stars note follow the current preview, including explicit free.
  - `shopUpdateTarget` already cleared the preview on text edit; product open
    already cleared it. Added `shopResetCheckoutOffer` on chat-scope change and
    a scope-generation guard so a late describe/confirm from the previous chat
    is discarded.
- `web/index.html`: the summary rows bind to `shopCheckoutSummaryTier()`;
  `data-shop-summary-total` marks the “Стоимость” row for the rendered oracle.
  No price is hidden and no workaround/fake-free/back-end override was added.
  The storefront catalog listing keeps its public base-price source.
- Tests: new `tests/js/shop_checkout_offer_summary_test.js` with a pytest
  wrapper; the existing summary binding assertion in
  `tests/js/shop_chat_config_web_test.js` was updated to the new binding
  (same intent: an empty “Срок” row is never rendered).

## Verification (actual, finite)

### A. JS view-model RED → GREEN

- RED: same test against the frozen BASE `web/app.js` sha
  `71a6f058…` (`SHOP_APP_JS=/tmp/opencode/composition-f1/base-app.js`):
  fails `тайл-сетка берёт цену из серверного предпросмотра`
  (`['50 ★']` vs `['75 ⭐']`). Log:
  `artifacts/test-logs/js-red-base.log` (exit 1).
- GREEN: against the worktree `web/app.js` sha `433a8ea0…`:
  `SHOP-CHECKOUT-OFFER-SUMMARY-OK` (exit 0). Log:
  `artifacts/test-logs/js-green.log`.
- Covers 50→75, 50→0, unchanged 50, no-preview fallback, text edit, product
  switch, chat-scope switch and late describe/confirm responses.
- Existing affected tests: `SHOP-UI-OK`, `SHOP-CHAT-CONFIG-WEB-OK`,
  `METHODS-DUP-KEYS-OK ... duplicate-problems=0`;
  `pytest tests/test_webapp_js_unit.py -k shop` 3 passed and
  `test_js_save_422_keeps_draft_and_input` 1 passed. Logs:
  `artifacts/test-logs/js-existing.log`, `artifacts/test-logs/pytest.log`.

### B. Real rendered composition — RED 39/56, GREEN 56/56

Real frozen FastAPI app (`create_app`), real PostgreSQL `ConfigCache`/scoped
chat price, real SQLite order/ledger, real `ShopModerationIntake`,
`ShopPaymentService`, `OrderService`, quote/CAS and invoice transport double.
Only the external Telegram transport and the deterministic intent payload are
doubles; there is no fake frontend. Isolated ports 8917 (BASE) / 8918 (fixed),
isolated PG/SQLite under the managed scratch. No real Telegram/Stars/LLM/
production/owner profile/Gateway/8791/8799/9222.

The probe (`probes/probe_summary.py`, adapted from the accepted composition
probe) independently reads **all** price-bearing surfaces, not just the
preview and button: the duration-grid prices, “Цена тарифа”, “Стоимость”, the
“После оплаты/запуска” row, the Stars footer note, the preview text and the
CTA.

- BASE `1dd0292` (frozen `git archive`): **39/56 passed, 17 failed**. The
  failures are exactly the stale fields:
  `desktop_50_initial_grid_current`, `desktop_50_initial_summary_current`,
  `desktop_stale_75_grid_current`, `desktop_stale_75_summary_current`,
  `desktop_stale_75_no_stale_50`, `desktop_paid_initial_grid_current`,
  `desktop_paid_initial_summary_current`, `desktop_stale_free_grid_current`,
  `desktop_stale_free_summary_current`, `desktop_stale_free_when_current`,
  `desktop_stale_free_footer_current`, `desktop_stale_free_no_stale_50`,
  `desktop_stable_50_grid_current`, `desktop_stable_50_summary_current`,
  `mobile_stale_75_grid_current`, `mobile_stale_75_summary_current`,
  `mobile_stale_75_no_stale_50`. Artifacts: `artifacts-red/ui_results.jsonl`,
  `artifacts-red/ui_summary.json`; screens `red-base-stale-75.png`,
  `red-base-stale-free.png` (preview 75/Бесплатно + CTA 75/Запустить while
  grid/Цена/Стоимость stay 50 and “После оплаты”).
- Fixed worktree: **56/56 passed**. Artifacts: `artifacts/ui_results.jsonl`,
  `artifacts/ui_summary.json`; screens `screens/desktop-*`, `screens/mobile-*`.

Scenarios proven on both desktop 1440×1000 and mobile 390×844:

1. **50 → 75**: preview 50; admin UI save 75; stale confirm refreshes the card
   and shows 75 in grid `1 день`, “Цена тарифа”, “Стоимость”, “После оплаты”
   and CTA; **0 orders / 0 invoices** before the fresh click; fresh confirm →
   **1 order** `awaiting_payment` `actual_price_xtr=75`, **1 invoice**.
2. **50 → 0**: stale confirm shows free in grid/“Цена тарифа”/“Стоимость”,
   “После запуска”, CTA “Запустить голосование”; **0 orders / 0 invoices**;
   fresh confirm → **1 free order** `actual_price_xtr=0`, `payment_json=null`,
   **0 invoices**.
3. **Unchanged 50**: 50 everywhere, one order + one invoice; identical
   duplicate confirm adds no second order/invoice.
4. **Mobile 390×844**: admin save/reopen 75, buyer summary 75 everywhere,
   confirm → one order/invoice; `sw == cw == iw == 390` (no overflow).

No stale price snapshot remains at the consent point; the order/invoice
effects stay server-gated and happen only after the fresh explicit confirm.

## Unknowns / limits

- This is Builder evidence, not independent approval. The independent
  executor and Reviewer must rerun the frozen candidate themselves.
- Backend behavior (fingerprint, zero-effect stale confirm, one invoice/free
  order) was already accepted under E1 and is intentionally unchanged here.
- The public storefront/catalog listing still shows the public base price
  before a preview; only the consent card uses the current server offer.
- No version bump, release, deploy, push or queue mutation. No full admin
  audit and no rerun of unrelated suites (known baseline failures preserved).

## Retained / cleanup

- New evidence: `evidence/moderation-price-summary-fix/` (`probes/`,
  `artifacts*/`, `screens/`, this report, `candidate.json`).
- Old inputs and the accepted composition evidence are untouched.
- Managed scratch retained while this task is open:
  `/scratch/runs/b09e23f3a1543f6e/MODERATION-PRICING-01-bc1824de100d/probe-52948c5d41`
  (frozen BASE archive, harness, probe, isolated PG/SQLite, logs).
- The web app/PostgreSQL/browser processes are stopped after the checks; no
  recursive cleanup, no housekeeping apply, no worktree removal.
