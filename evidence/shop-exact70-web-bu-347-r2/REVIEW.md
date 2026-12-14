# Independent review — SHOP-EXACT70-WEB-BU-01 (r2)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8b197410ffeSYj2zpVSXfx3Fb` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected
> `/workspace/adminbot/.review-exact70` at evidence HEAD
> `5b0db5914feda10c153cfb3a99f7ce2c55d63e5a`, product candidate
> `5c4d86729ddad27c97e064be6534ef2963542c40`.

## Verdict: APPROVED / READY_TO_SHIP

Candidate for recording: `5c4d86729ddad27c97e064be6534ef2963542c40`
(product code `ec74be9dba162c6e4adab0d2d8b2d309e8238bbd`, version `2.58.347`;
evidence worktree HEAD `5b0db5914feda10c153cfb3a99f7ce2c55d63e5a`).

## Independently verified from artifacts

- **Candidate binding:** `.review-exact70` HEAD is `5b0db5914`; identity.json,
  executor_meta.json, all PW/BU JSON and verdict.json contain candidate
  `5c4d8672`, candidate_tree `82988a57`, code_commit `ec74be9db`, code_tree
  `86ddb341`, version `2.58.347`. `executor_meta.dirty` includes only
  `?? evidence/shop-exact70-web-bu-347-r2/`; no product mutation. Product diff
  `ec74be9db..5c4d86729` is empty; worktree contains approved Escape fix
  (`shop-checkout` in back-stack → `shopCancelIntake()`).
- **Served bytes:** `served-files-verify.json` `all_match=true`; served
  `web/app.js` equals committed (`e096da76…`); `index.html`/`app.css` match
  after normal version substitution; `/web/shop` checked separately (admin
  shell absent, splice contract correct); Python shop modules match commit.
- **Two independent engines:** Playwright (8 member runs + owner 1280 + owner
  320) and Browser Use (`browser-use`, separate Chrome 156, CDP
  `Input.dispatchKeyEvent`, own screenshots) — 8 member runs and owner 1280.
  Screenshots visually distinct, not repackaged Playwright.
- **Escape fix:** all 16/16 member states (main+compact × 320/360/390/1280 ×
  PW/BU) show `esc_modal_before=true` and `esc_closed=true`; X, backdrop and
  «Отмена» also 16/16. Repeated Esc on real preview session
  `personality_vote`: 8/8 — modal closed, exactly one `POST /api/shop/cancel`
  (200), third idle Esc does not duplicate cancel, storefront intact.
- **Prior surfaces:** 6 cards, prices (`от 10 ★`, `Бесплатно`, `от 25 ★`,
  `25 ★`, `от 5 ★`, `100 ★`), avatar confirm disabled / no file input, task
  free, personality 1 hour/10 ★, owner admin 7 tabs with real prices, editor
  save/reopen/restore, owner 320 without clip of status row, no overflow, no
  shop 4xx/5xx (only client `AbortError` in owner), no boot toasts. Machine
  oracle: **462/462 PASS**.
- **Visual-quality / unslop-ui:** representative PNGs checked (PW+BW:
  storefront 320/390/1280, compact 320, checkout avatar before/after Esc,
  personality modal, owner admin products/settings, editor before/after,
  owner 320). Readability, hierarchy, prices, disabled state and modal close
  are correct; no new copy/layout defects; mandatory details (price, term,
  scope, refund terms in preview) preserved. No material visual defects.

## Blocking findings

None.

## Non-blocking notes / honest gaps

- **Admin editor Escape** (`data-shop-admin-editor`): remains open after Esc —
  pre-existing behavior outside SHOP-CHECKOUT-ESCAPE and outside visual scope
  «витрина, карточки и тарифы»; honestly recorded, not a blocker.
- External boundaries simulated: Telegram Bot API/Stars, avatar profile,
  LLM intent/planner transport, `chat_params`/`bot_settings`, memory/chat_lore
  (background 503 without toasts). Real `create_app`, shop routers/services/
  stores/ACL/rendering are real. No real Telegram WebView/Stars.
- Orders not seeded — honest empty state checked, not order-detail;
  votes/history/actions honestly unavailable in the stand.
- Owner 320: global app header visually truncates (`Магаз…`, `Те…`, `a…`) —
  existing chrome outside the change, not a regression or blocker.

## Required visual_review

- `candidate`: `5c4d86729ddad27c97e064be6534ef2963542c40`
- `verdict`: `"passed"`
- `review_ref`: `evidence/shop-exact70-web-bu-347-r2/REVIEW.md`
- `scopes`:
  - `Mini App и веб-магазин: витрина, карточки и тарифы на deployed 70`
  - `Веб-магазин: checkout-модалка (полный /web/#/shop и компактный /web/shop, 320/360/390/1280): Escape, повторный Escape, X, backdrop, Отмена`
  - `Веб-магазин: карточки и модалки avatar, task, personality, personality_vote`
  - `Владелец: админ-магазин (7 вкладок, редактор товара save/reopen/restore), 1280 и 320`

## Russian outcome

Перепрогон exact-70 после одобренного Escape-фикса на точном кандидате
`5c4d86729` прошёл полностью: Escape закрывает checkout 16/16 на обоих
движках, повторный Esc даёт ровно одну отмену, прежние поверхности и
визуальное качество подтверждены, обязательных пробелов доказательств нет —
кандидат готов к контролируемой поставке.
