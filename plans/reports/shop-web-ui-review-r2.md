# Shop web UI — independent re-review r2 (F1–F7 assembly fixes)

**Task:** EPIC-LIVING-PERSONALITY — focused re-review of the web UI F1–F7 fixes.
**Branch:** `shop-web-ui`
**Candidate product:** `1fc49e8c0` — tree `05df03b6bb3e1c5868a87263f3a8ff1eff8cf422`
**Docs/evidence:** `02c940600` — tree `d519e0488d834b0db239e403810e33e5a147b8c2` (adds 768/1024 screenshots + updated assembly report; docs-only, child of `1fc49e8c0`)
**Base:** `47d399e2257c8e152bd80a901960d116de2223a0`
**Prior review:** `plans/reports/shop-web-ui-review-r1.md` (`aa0e8cefb`)
**Reviewer:** independent, read-only product; this file is the only write.

## 1. Exact candidate

Fix product `1fc49e8c0` changes exactly 6 product files vs the r1 product `d986b9289`:

```
tests/js/shop_ui_test.js
tests/test_shop_web.py
web/api/shop.py
web/app.js
web/index.html
web/static/app.css
```

No `services/`, `handlers/`, `bot.py` edits (`git diff --name-only d986b9289..1fc49e8c0 -- services/ handlers/ bot.py` = 0). Docs commit `02c940600` only adds `admin-products-768.jpg`, `admin-products-1024.jpg`, updates `admin-products-mobile-390.jpg`/`admin-editor-desktop.jpg` and the assembly report.

## 2. Checks run

| Check | Result |
|---|---|
| `pytest tests/test_shop_web.py -q` | **29 passed** |
| `pytest tests/test_shop_ui_backend.py tests/test_shop_core.py tests/test_shop_enablement.py -q` | **92 passed** |
| `node tests/js/shop_ui_test.js` | `SHOP-UI-OK` |
| `python -m py_compile web/api/shop.py` | OK |
| `node --check web/app.js` | OK |
| `git diff --check 47d399e2..1fc49e8c0` | OK |

## 3. F1–F7 verification

### F1 — closed (independently verified)

`web/api/shop.py` now routes `personality/task/avatar` through
`_normalize_product_payload_compat` (uses `services.shop_catalog.normalize_product_payload`
when merged, identical local fallback before merge). It no longer uses the 256-char
`normalize_target_params` for these products. Independent `TestClient` probe:

```
personality core_text 257  -> invoice_created
personality text 1700      -> invoice_created
```

No `target_invalid`; the new `test_personality_long_payload_257_and_1700_is_not_rejected`
covers it. Arbitrary-length text is preserved (strip only), not truncated.

### F2 — closed (independently verified)

- UI sends shared keys: `core_text`/`request` -> `text`, `avatar_name` -> `description`,
  plus `mime_type`/`media_ref`/`file_id` (`web/app.js` `shopTargetPayload`).
- `_map_web_payload` maps both legacy and shared keys; the normalizer accepts both.
- Independent probe: `task {request:...}` -> `authorized_unpaid`; avatar
  `{description,mime_type}` and legacy `{avatar_name}` -> `invoice_created`;
  non-string `{text:123}` -> `target_invalid` with `reason=payload_invalid`
  (honest message, not a 256-char rejection).

### F4 — closed

`web/index.html` tier hint is now "Тарифы не заданы — действует цена выше." The stale
"заводская лестница" text is gone from product UI. (It appears only as a quoted
"removed" row in the assembly report.)

### F5 — closed (independent Playwright probe)

Real `app.css`, real headless Chromium, 360/390/768/1024/1440/1920:

| Width | page overflow | tabs scroll/client | tabs height | tab height | table row |
|---|---|---|---|---|---|
| 360 | 0 | 326/326 | 102 (2 rows) | 44 | stacked (2 cols) |
| 390 | 0 | 356/356 | 102 (2 rows) | 44 | stacked (2 cols) |
| 768 | 0 | 734/734 | 54 | 44 | stacked (2 cols) |
| 1024 | 0 | 990/990 | 54 | 44 | stacked (2 cols) |
| 1440 | 0 | 1098/1098 | 54 | 44 | 5-col table |
| 1920 | 0 | 1098/1098 | 54 | 44 | 5-col table |

Tabs now wrap (`flex-wrap:wrap; overflow:visible`), no nested horizontal scroll, 44px
targets; close button is 44×44; admin table stacks at ≤1100. No page-level overflow.

### F6 — closed

`admin-products-768.jpg` and `admin-products-1024.jpg` added; `admin-products-mobile-390.jpg`
and `admin-editor-desktop.jpg` refreshed. Reviewed them: responsive layout is sound.
Browser Use is still unavailable (no live CDP automation endpoint); Playwright used, as permitted.

### F7 — closed (as scoped)

Editor now shows read-only "Название"/"Описание" with the exact note
"Название и описание задаются каталогом; отдельного API для их редактирования пока нет."
No fake editable fields; remains an external capability gap.

## 4. Remaining finding

### SHOP-WEB-R2-F1 — F3 is incomplete: admin price-state badge is wrong for tiered products / image billing key

- **Expected:** §15/§16 — the admin must show a tiered product as "Тарифы" (and a
  configured image package as paid), not "NULL — бесплатно". The editor and price column
  must agree with the badge.
- **Actual:** `web/app.js::shopAdminPriceStateLabel` (and `shopAdminPriceStateTone`) checks
  `price_state_raw === 'unset'|'null'` **before** `tiers_raw_present`. For a product with
  configured tiers and no single `price_xtr` (the normal personality/avatar state), the
  backend `_raw_price_view` returns `price_state_raw='unset'`/`'null'` and
  `tiers_raw_present=true`, so the table badge renders **"NULL — бесплатно"** (muted)
  instead of **"Тарифы"** (ok). Independent probe of the real method:
  `{price_state_raw:'unset', tiers_raw_present:true, has_tiers:true}` -> `NULL — бесплатно`;
  same for `'null'`.
- **Second case:** `_raw_price_view` reads only `spec.price_setting_key`. The corrected
  image product's canonical price is `billing.image_pack_price_xtr`; a package configured
  there returns `price_state_raw='unset'` and is shown as "NULL — бесплатно" even though
  `effective()` is configured paid. The editor also starts empty for that image price.
- **Impact:** contradictory admin UI (price column shows tiers/price, badge says NULL);
  an admin may believe a tiered/paid product has no price. No purchase-path break; the
  editor NULL-vs-0 and no-op-save fixes themselves are correct and verified.
- **Screenshot caveat:** the new 768/1024 screenshots show "Тарифы" because the stub data
  appears not to include `price_state_raw`; they do not exercise the new raw path.
- **Fix:** order the state logic as `invalid -> tiers/canonical billing -> null/unset ->
  zero -> paid`, or return a distinct `price_state_raw='tiers'` from
  `_raw_price_view`; use `product.has_tiers || product.tiers_raw_present` as the effective fallback when the raw tiers key is absent; for image, read the canonical `billing.image_pack_price_xtr` (and
  pack size) or fall back to `effective()` when raw is unset. Add a JS assertion/screenshot
  for a tiered product with raw unset.

## 5. Verdict

**NEEDS_FIXES.**

F1, F2, F4, F5, F6 and F7 are verified closed, and the F3 editor/null-vs-zero/no-op-save
behaviour is correct. The remaining defect is localized to the admin product-table
price-state badge/tone (and the image canonical billing key), which still mislabels tiered
products as NULL. Fix SHOP-WEB-R2-F1, re-run the 29/92 suites + `SHOP-UI-OK`, and add a
tiered-raw-unset assertion; then this candidate is approved for release preparation.

Assembly still requires the corrected commercial `b8aeda00e`, moderation/vote and
avatar/panel branches; F7 and the external APIs remain gaps (unchanged from r1).

