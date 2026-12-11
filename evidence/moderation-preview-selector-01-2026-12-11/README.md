# MODERATION-PREVIEW-SELECTOR-01 — UI evidence (2026-12-11)

Base candidate: `078fef454471fcbf6478eb3fa98c72ca0acc8834`
(worktree `/home/node/.local/share/opencode/worktree/76e8b5/mod-ui`).

Scope: `web/index.html`, `web/app.js`, `web/static/app.css`,
`tests/js/moderation_preview_selector_test.js`. The backend files
`services/shop_catalog.py` and `web/api/shop.py` were not modified (owned by
the backend Builder; the remaining contract is listed in the handoff report).

## What was checked

### 1. JavaScript contracts

`js-tests.txt` — all green:

- `node --check web/app.js`
- `tests/js/shop_chat_config_web_test.js` (existing moderation/editor suite)
- `tests/js/shop_ui_test.js`
- new `tests/js/moderation_preview_selector_test.js`
- `tests/js/app_methods_dup_keys_guard_test.js` (no duplicate method keys)

The new test proves:

- the removed bottom selector/button/technical note is absent from markup;
- the preview is requested only for `free_upto`, with the edited
  `free_upto_seconds` and the edited tariff grid;
- a changed tariff/threshold nulls the old preview and marks it for a fresh
  server call; stale responses are discarded by sequence;
- server effective tier prices are rendered as supplied, no JS price engine;
- `moderation.shared_tiers` is read as the one grid by the storefront,
  admin label helpers and checkout resolution; a product-level `FREE`
  reference does not hide or replace it;
- the one-shot "Цена не настроена" warning is hidden as soon as the draft
  contains 0/300, while an empty invalid server row still warns;
- the four full-width sections and the inline details block exist in markup.

### 2. Rendered UI (isolated static harness)

The real `web/index.html`, `web/app.js`, `web/static/app.css` and Vue vendor
build were served from the worktree. Only `/api/**` responses were mocked with
controlled fixtures (the UI/renderer and shop logic under test are real; no
production data or secrets). This is a UI/composition check, not a substitute
for the backend acceptance in the parallel backend task.

Recorded metrics:

- Viewports `1280x1000`, `1024x768`, `390x844`, `844x390`, `360x640`:
  `document.scrollWidth - innerWidth = 0`, editor body overflow `0`,
  footer does not overlap the scrollable body (`bodyBottom == footerTop`).
- A 64-char tier name plus one-shot rows at 360px: document/row/one-shot
  overflow `0`.
- Inline preview under `Мут` (`Бесплатно до…`) showed
  `1 ч / 6 ч / Сутки — Бесплатно; Неделя — 1000 ★; Бессрочно — 5000 ★`.
- Editing `Неделя` to `777` hid the old rows immediately (`previewData=null`,
  0 rendered price rows, the block showed `Считаем…`) and then showed `777 ★`.
- Changing the free window from 1 day to 6 hours recalculated to
  `1 ч / 6 ч — Бесплатно; Сутки — 500 ★; Неделя — 777 ★; Бессрочно — 5000 ★`.
- Save with a deliberately delayed server response: modal stayed open and
  `saving=true` while the request was in flight; it closed only after the
  response, with `Настройки сохранены.`; reopening showed `777`, free window
  `6 hours`, one-shot `0`.
- Server refusal (422 `action_price_invalid` for `Кик`): modal stayed open,
  the draft kept `7`, the error was rendered under `Кик`, and focus landed on
  the `Кик` price input (`data-shop-admin-one-shot-price="kick"`).
- Storefront card for a mock payload that still says product-level
  `pricing_mode=free`: card showed `Тарифы` and the real tier rows
  (`100 ★`, `500 ★`), not `Бесплатно`.
- Checkout for the same payload: selected tariff `1 час — 100 ★`,
  `Стоимость 100 ★` — not free. CTA `Продолжить`.
- Indefinite tariff row: no unit select when the duration field is empty;
  finite row keeps its unit select.

Screenshots (fixture data only; captured on the final code with the
indefinite-row unit hidden):

- `desktop-inline-preview.png` — expanded `Цены для участников` under `Мут`
  after the free window was set to 6 hours and `Неделя` to `777 ★`.
- `mobile-one-shots.png` — 390px portrait: one-shots as one line each
  (доступность / имя / Stars), single free-price hint, no horizontal overflow.
- `mobile-save-error.png` — 390px portrait: 422 refusal keeps the editor open,
  error next to `Кик`, value `7` retained, focused price field, footer clear.

## Not checked / remaining backend contract

- Real FastAPI + Telegram TMA auth and real `GET /api/shop/catalog` payload:
  browser harness mocked `/api/**`; actual server acceptance belongs to the
  backend task/live acceptance.
- The storefront consumer now understands `product.moderation.shared_tiers`
  (and falls back to `product.tiers`), but the current `_catalog_payload`
  does not attach the shared moderation grid and product-level
  `catalog.effective(MODERATION)` can still resolve to `FREE`. Required backend
  shape (either entry works with this UI):
  1. attach `product.moderation.shared_tiers = _tier_payloads(<effective
     duration-grid reference>)` to every moderation catalog product, using the
     same canonical payload as the admin overview; the array must be present
     even when empty (the consumer treats presence as authoritative and never
     falls back to a legacy/FREE product price); **and/or**
  2. make `ShopCatalog.effective(MODERATION)` without `action_key` resolve the
     one shared duration grid as a reference (`pricing_mode=tiers`,
     `price_state=configured`, `tiers`/`has_tiers` filled) when the grid
     exists, and `invalid`/unconfigured (not `FREE`) when it is absent.
  `product.availability`, `purchasable` and `storefront_price_label` must be
  derived from that same reference so the live storefront cannot state
  `Бесплатно` while tariffs exist. Action-level checkout already resolves by
  `action_key`; one-shot prices stay fixed and are unaffected.
- Mini App is the same `web/index.html`/`web/app.js`; the 390px/360px portrait
  and 844x390 landscape runs are the applicable rendered check here, not a
  separate Telegram client run.
