# Shop web UI — independent review r1

**Task:** EPIC-LIVING-PERSONALITY — rebuilt web shop storefront + admin surface.
**Branch:** `shop-web-ui`
**Candidate product:** `d986b9289` — tree `1d4900495bc83cd0faf8f6994a9baa1b9fe630a4`
**Base:** `47d399e2257c8e152bd80a901960d116de2223a0` (production 2.58.295)
**Evidence commit:** `641b459d1` — tree `a6b9a214857d5a8c1e4890dea0b1a6c8d33219a5` (docs + 12 screenshots, docs-only)
**Worktree:** `...\WorkspaceData\worktrees\c742e4de9e92c489\epic-living-personality-shop-w-30e60f548eb4-e7b66cf7`
**Reviewer:** independent, read-only product; this file is the only write.

## 1. Exact-candidate verification

`git diff --name-status 47d399e22..d986b9289` = exactly 6 files, all in scope:

```
M tests/js/shop_ui_test.js
M tests/test_shop_web.py
M web/api/shop.py
M web/app.js
M web/index.html
M web/static/app.css
```

- No `services/`, `handlers/`, `bot.py`, migration or runtime-config edits.
- No new frontend framework / vendor bundle / package.json change; reuses Vue, existing CSS tokens, existing app shell.
- `git diff --check` clean; `python -m py_compile web/api/shop.py` clean; `node --check web/app.js` implied by the JS gate (loads app.js).
- Evidence commit `641b459d1` only adds `plans/reports/shop-web-ui-assembly.md` and 12 JPGs.

## 2. Checks run (independent)

| Check | Result |
|---|---|
| `pytest tests/test_shop_web.py -q` | **26 passed** |
| `pytest tests/test_shop_ui_backend.py -q` | **31 passed** |
| `pytest tests/test_shop_core.py -q` | **53 passed** |
| `pytest tests/test_shop_enablement.py -q` | **8 passed** |
| `node tests/js/shop_ui_test.js` | `SHOP-UI-OK` |
| `node tests/js/qrng_ui_state_test.js` | `QRNG-UI06-OK` |
| `node tests/js/round1024_budget_toggle_test.js` | `BUDGET-TOGGLE-OK` |
| `py_compile web/api/shop.py`, `git diff --check` | OK |

Test changes are behaviour-driven (NULL/0 = free), not deletion-to-green: the old
`test_missing_price_product_is_not_configured_and_creates_no_order` was replaced by
`test_missing_price_product_is_free_and_creates_free_order`, plus 6 new admin/free/balance tests.

## 3. Independent functional probes

### 3.1 Price semantics — correct

- `/api/shop/catalog`: NULL/unset → `price_label = "Бесплатно"`, `price_semantics = "free_unset"`, availability stays `available`; explicit `0` → `free_zero`; `>0` → `paid`. Invalid stored value is a separate config error.
- Free checkout: no invoice; `authorization_source = zero_price`; order created through the same durable path. Paid checkout: server amount only, `create_invoice`.
- Admin bypass: `kind=admin` requires global admin; Stars not charged; not revenue.

### 3.2 Free-text boundary — **defect reproduced**

Using the real `TestClient` harness (independent script):

```
personality core_text len=256 -> invoice_created
personality core_text len=257 -> status=target_invalid
  message="Цель указана неверно или относится к другому чату."
```

Cause: `web/api/shop.py::_create_order_quote` routes every non-image target through
`services.shop_catalog.normalize_target_params`, which rejects any string `> 256` chars
(`shop_catalog.py:652`). Personality/task/avatar are free-text products, not typed grant
targets. This is an artificial user-input cap and a misleading reason for a too-long
description. See F1.

## 4. Findings

Stable IDs. "Assembly" = the mandated merge of `d986b9289` with the corrected commercial
branch (`582e958f5` / `b8aeda00e`) and the moderation/vote branch (`6959796ad`).

### SHOP-WEB-R1-F1 — artificial 256-char cap on personality/task/avatar free text (blocking for assembly)

- **Expected:** §6/§16 — user enters arbitrary natural text for personality/task; no
  artificial instruction limits. The corrected service exposes
  `normalize_product_payload` (no 256 cap, accepts arbitrary-length text/description).
- **Actual:** `web/api/shop.py::_create_order_quote` calls `normalize_target_params` for
  personality/task/avatar; >256 chars → `None` → `target_invalid`, with the wrong
  user message. Verified at 256 OK / 257 rejected.
- **Impact:** a long personality/task description cannot be bought; misleading error.
- **Fix point:** during assembly, route `PAYLOAD_PASSTHROUGH_PRODUCTS`
  (personality/task/avatar) through `normalize_product_payload` (or otherwise bypass the
  256 cap) and return a "description too long / invalid" message instead of "target invalid".
- **Classification:** web-layer defect, must be fixed in assembly (cannot be fixed alone
  against base because the corrected normalizer exists only in `582e958f5`).

### SHOP-WEB-R1-F2 — web payload keys do not match the corrected service (assembly blocker)

- **Expected:** after assembly, personality/task/avatar text is persisted in
  `quote.terms["payload"]` by `normalize_product_payload` and reaches the executor.
- **Actual:** the web sends `{core_text}`, `{request}`, `{avatar_name}`
  (`web/app.js` `shopTargetPayload`, lines 34420–34439). The corrected
  `services/shop_catalog.normalize_product_payload` accepts only
  `text|description|file_id|asset_id|media_ref|mime_type`. `build_quote`/`evaluate`
  raise `TARGET_UNAVAILABLE` when `context.target` is truthy but normalizes to `None`.
- **Consequence of a naive merge:** personality/task checkout fails with
  `offer_unavailable`; the builder's gap #3 ("free text not persisted") is only half the
  seam — after assembly it becomes a hard rejection, not a silent drop.
- **Fix point:** align the web target keys to the corrected contract (e.g. `text` /
  `description`, file/asset keys for avatar) and/or add an adapter in `_create_order_quote`.
- **Classification:** assembly integration blocker; the candidate predates the corrected
  branch, so this is the explicit "re-check the web layer" item.

### SHOP-WEB-R1-F3 — admin NULL vs 0 distinction collapses after the corrected catalog (assembly blocker, §16)

- **Expected:** §16 — admin must distinguish "price not set (NULL)" from "price 0 Stars",
  and a NULL product must not silently become 0.
- **Actual:** `582e958f5` changes `ShopCatalog.effective()` so an unset price returns
  `PriceState.CONFIGURED, price=0` (removes `FACTORY_STARTER_TIERS`). The candidate's
  `/api/shop/admin/overview` derives `price_state`/`price_semantics` from
  `effective()`, so both NULL and explicit 0 become `configured`/`free_zero`; the editor
  shows `0 ★ — бесплатно` for both. Opening a NULL product and pressing Save writes
  `price_xtr = 0` (silent NULL→0).
- **Impact:** the builder's claim "editor keeps NULL and 0 visually and semantically
  distinct" is true only on the base; after assembly the §16 distinction is lost and a
  saved owner value changes.
- **Fix point:** admin API must read the raw setting (or expose a `price_configured`
  flag) so the editor can show NULL vs 0 and preserve NULL on no-op save. Do **not**
  merely update the test expectation from `missing` to `configured` — that would hide the
  regression.
- **Classification:** assembly integration blocker / requirement conflict; may warrant
  Architect/Arbiter if the corrected service cannot expose the distinction.

### SHOP-WEB-R1-F4 — stale "factory ladder" microcopy (minor)

- **Expected:** after `582e958f5`, an unset price is simply free; no factory tier ladder.
- **Actual:** `web/index.html` editor hint says "Тарифы не заданы — действует цена выше
  или заводская лестница." (`index.html:17715`), and the builder report repeats factory
  ladder behaviour.
- **Impact:** admin is told a non-existent pricing rule; low but real misdirection.
- **Classification:** minor copy fix in assembly.

### SHOP-WEB-R1-F5 — mobile admin tabs / touch targets (minor)

- At 360/390 px the 5 admin tabs overflow into an internal horizontal scroller
  (`scrollWidth 467` vs `clientWidth 326/356`, `overflow-x:auto`, scrollbar hidden), so
  `Финансы`/`Настройки` are off-screen with no visible affordance.
- `.shop-tab` `min-height:36px` (contract's mobile touch target is ~44 px).
- Page-level horizontal overflow is **0** at all widths; product table converts to cards,
  so the §15/§24 hard requirement is met. This is a discoverability/a11y nit, not a block.
- Numeric technical ids also appear in admin main rows (`чат -1005…`, `инициатор 1234…`,
  raw `state`), not only in the expandable diagnostic block. Acceptable for an admin
  surface but worth humanising.

### SHOP-WEB-R1-F6 — visual evidence width coverage (minor, mitigated)

- Committed screenshots cover desktop 1440 and mobile 390 only; the builder's own report
  says it checked 360/390/1440/1920 but not 768/1024, and no 768/1024 screenshots exist.
- I ran an **independent Playwright** layout probe of the real shop CSS at
  360/390/768/1024/1440/1920 (see §5); page overflow = 0 at every width, grid = 2 cols at
  ≤390 and 3 cols at ≥768. The missing screenshots are therefore not blocking, but the
  §24 matrix is not screenshot-complete.

### SHOP-WEB-R1-F7 — editor lacks name/description fields (minor, §16 / service capability)

- §16 lists "Название товара / Пользовательское описание" in the editor; the candidate
  editor only exposes enabled, scope, price, tiers. This is likely a missing service
  capability (catalog titles/descriptions are spec-fixed), so classify as an external
  capability gap, not a blocking UI defect.

## 5. Visual review (real render, not DOM-only)

Inspected all 12 committed screenshots (real Playwright renders): storefront desktop
(3×2, compact, human descriptions, server prices, free labels), storefront mobile 390
(2-col, no page overflow), free checkout (Запустить бесплатно, no Stars), paid checkout
(server tariffs, one dominant CTA), admin banner, admin products desktop (KPI, separate
enabled/price/executor/purchasable states), admin products mobile, editor, orders,
active actions, finance, settings. No decorative fake data, no payload-secret text, no
technical mute/kick fields in user text.

Independent Playwright probe (real Chromium, real `app.css` shop rules, headless):

| Width | pageOverflow | grid columns | tabs overflow | modal panel |
|---|---|---|---|---|
| 360 | 0 | 2 | +141 (scroller) | 360 |
| 390 | 0 | 2 | +111 (scroller) | 390 |
| 768 | 0 | 3 | 0 | 562 |
| 1024 | 0 | 3 | 0 | 562 |
| 1440 | 0 | 3 | 0 | 562 |
| 1920 | 0 | 3 | 0 | 562 |

Browser Use: not available in this environment (no live CDP automation endpoint
confirmed); Playwright used, as the task permits. This is stated honestly rather than
claimed as a Browser Use pass. The full-app screenshots are the builder's Playwright
renders; my probe independently covers the missing widths.

## 6. Integration surface

### Moderation / personality_vote — compatible (positive)

- UI calls `POST /api/shop/describe` `{product_key,text,session_id?}`,
  `POST /api/shop/confirm` `{session_id}`, `POST /api/shop/cancel` `{session_id}`.
- `6959796ad:web/api/shop_votes.py` defines exactly `shop_votes_router`
  (`/shop/describe|confirm|cancel|session`, `DescribeBody{product_key,text,session_id}`)
  and `web/app.py` includes it. Signatures match. No second parser in the UI.
- `6959796ad` also makes `/api/shop/checkout` return `semantic_intake_required` for
  `TARGET_SCOPED_PRODUCTS`, consistent with the UI routing those to intake.
- Router merge into `web/app.py` is still required in assembly; until then the UI's 404
  message ("Семантическое оформление ещё не подключено на сервере.") is honest.

### Price semantics — acceptable seam, service fix mandatory

The web `_FreePriceSettings`/`_free_price_catalog` compensation is a read-only zero-price
quote so free orders never create an invoice. It does not hide a service defect once
`582e958f5` is assembled, but the service-level semantics must be present (native panel
and other consumers call `ShopCatalog` directly). Assembly must use `582e958f5`; the web
tests that assert `price_state == "missing"` will then go red — treat that as the signal
to reconcile F3, not to relabel NULL as 0.

### External API gaps (not UI defects; honestly surfaced in UI)

Full admin order journal (only active/executing orders exposed), admin refund endpoint,
voting-parameter API, native-panel status API, generation credits/packages + balance,
avatar upload/media-ref API, managed-action cancel endpoint, remaining executor
registration, semantic-intake admin mode. Each is shown as a note/disabled control, not a
fake action. Not blocking for this UI candidate; blocking for full §17–§21 acceptance.

## 7. Verdict

**APPROVED_FOR_RELEASE_PREPARATION.**

The candidate is a sound compact storefront + separated admin surface: correct price
semantics, honest free/paid/empty/error states, one dominant checkout CTA, buyer-only
amounts, no technical ids in user text, no new framework, and passing focused suites.
Approval is for **release preparation**, not production: assembly MUST use the corrected
commercial/moderation branches **and apply F1/F2/F3**, otherwise:
- personality/task free-text >256 chars is rejected (F1);
- a naive merge makes personality/task checkout fail with `TARGET_UNAVAILABLE` (F2);
- the admin loses the NULL-vs-0 distinction and may silently write 0 over NULL (F3).

Do not merge `d986b9289` as-is onto the corrected services without that web-layer
reconciliation; do not "fix" F3 by changing the test expectation alone. F4–F7 are minor
follow-ups.
