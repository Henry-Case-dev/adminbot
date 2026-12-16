# SHOP-UX-COPY-CORRECTION-01 — Telegram shop owner copy (2.58.357)

Base: `864e7a2bda60e493f7b03e5531f6545375727e6b` (2.58.356). Candidate code: `ba6bd2028750ce70fa5b33a6ee4d9feaf19a91fa` on branch `fix/2.58.357-shop-ux-copy` (evidence commit follows).
Owner reference: `plans/owner_inputs/2026-12-16-shop-ux-copy-correction.md`.

## Delivered scope

- Main menu reference lines/buttons, compact round buttons, hidden disabled services (no empty slots), separate `Мои покупки` / `История услуг` / `Мои активные услуги`, compact chat-active block for all participants with content/state/term, and in-process votes/orders shown compactly.
- Reference screens for `Личность` (two ways, factual cheaper line only when true, hidden disabled way), `Поручения`, `Модерация` (one short unavailable reason, no unavailable tariffs/CTA), `Аватар`, `Генерации` (actual balance and dynamic packs).
- Current-chat real prices and canonical `★`; zero/NULL/owner-free as simple `Бесплатно` (owner sees actual free checkout, no stale public price or duplicate privilege line); hidden unavailable/disabled tariffs; completed effect sessions no longer misreported as active in personal active list/purchases.
- Reference checkout instructions, content confirmations, preview terms/prices/conditions, clarification wording, cancellation/waiting/completion, errors and history/active screens without technical IDs, JSON, internal names or template filler. Voting, authorization, payment/order logic, persistence, timers, foreign-message/parallel-checkout protections and Law 14/personality unchanged.
- Version/docs/CHANGELOG updated to 2.58.357; schema `PRAGMA user_version` 65 / shop 56 / votes 55 and prompt identity `FACTORY_SET_SHA256_12 1ade908a92cc`, `seal_integrity {}`, audit 405/96/94/2/0 unchanged.

## Rendered populated Telegram simulator acceptance

Driver: `scripts/telegram_shop_copy_sim.py` using existing
`tests/support/virtual_telegram_sim.py` (real aiogram Dispatcher, real panel
handlers, real catalog/order/vote stores) and the existing read-only viewer
`tools/virtual_sim_viewer/render.py`. Checks: `checks/telegram_shop_copy.txt`,
JSON `json/telegram_shop_copy_checks.json` (candidate `ba6bd2028750ce70fa5b33a6ee4d9feaf19a91fa`,
dirty `False`), HTML in `raw/telegram-render/`, raw runs in
`raw/telegram-sim-runs/`.

Runs:
- `shop-visual-shopux-paid-member` — PASS, 19 checks; run `vtsim-20261216T222011Z-shop-visual-paid-member-83f681`; HTML `raw/telegram-render/vtsim-20261216T222011Z-shop-visual-paid-member-83f681.html`
- `shop-visual-shopux-owner-free` — PASS, 6 checks; run `vtsim-20261216T222012Z-shop-visual-owner-free-22476f`; HTML `raw/telegram-render/vtsim-20261216T222012Z-shop-visual-owner-free-22476f.html`
- `shop-visual-shopux-disabled-unavailable` — PASS, 3 checks; run `vtsim-20261216T222012Z-shop-visual-disabled-unavailable-b05f38`; HTML `raw/telegram-render/vtsim-20261216T222012Z-shop-visual-disabled-unavailable-b05f38.html`
- `shop-visual-shopux-active-history` — PASS, 6 checks; run `vtsim-20261216T222012Z-shop-visual-active-history-d45dfa`; HTML `raw/telegram-render/vtsim-20261216T222012Z-shop-visual-active-history-d45dfa.html`
- `shop-visual-shopux-clarification` — PASS, 2 checks; run `vtsim-20261216T222013Z-shop-visual-clarification-63e5d4`; HTML `raw/telegram-render/vtsim-20261216T222013Z-shop-visual-clarification-63e5d4.html`

States rendered: ordinary member paid/prompt/content-confirm/cancel/duration/preview/payment-waiting; owner-free cards and preview; disabled task hidden + moderation vote-unavailable short reason + invalid-price unavailable; free active services of chat (personality, long task, avatar by another participant, moderation mute) + personal active/purchases/history separation; moderation clarification + cancel.

Viewer Playwright checks (`scripts/playwright_viewer_checks.py`) on the actual
rendered HTML for all 5 runs at desktop 1440x900 and mobile 390x844:
**106 passed, 0 failed**, 0 page/console errors,
no horizontal overflow, no clipped buttons, simulation badges visible,
no legacy `⭐`, no forbidden technical/template tokens. Screenshots:
`png/pw-viewer-*.png` (10 images); checks in
`checks/playwright-viewer.txt`, JSON `json/playwright_viewer_checks.json`.

## Automated checks

- `pytest -q tests/test_shop*.py tests/test_commercial_path*.py tests/test_owner_free*.py`:
  **2407 passed, 2 failed** — both pre-existing baseline failures
  `test_d_owner_bypass_waives_payment_not_vote_or_checks` and
  `test_k_execution_error_after_approval_refunds_and_never_claims_applied`
  in `test_commercial_path_law13_e2e.py`, reproduced identically on base
  `864e7a2bd`; all other tests passed.
- JS: `tests/js/shop*.js`, `moderation_preview_selector_test.js`,
  `lp_final_ui_copy_356_test.js` passed; `node --check web/app.js` OK.
- Version/prompt/schema structure unchanged; no production deploy in this branch.

## Limits

Isolated local populated virtual Telegram simulator + read-only viewer only;
no official Telegram client, live Telegram/Stars/provider calls or production
deployment. Browser-use/Playwright viewer checks are rendered evidence, not
owner routine QA. A real test-chat live pass remains a separate targeted check
when authorized test account is available (owner directive §Приемка).
