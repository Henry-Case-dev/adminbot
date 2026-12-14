# Visual evidence equivalence — 2.58.348

No new UI layout/copy was authored by this assembly except the already
approved admin L1 copy from the limits branch and docs/README text. Rendered
evidence from the approved branches is reused with source-equivalence checks;
no screenshots or interactive behavior were fabricated.

## Changed admin L1 copy (limits removal)

- Approved product code: `1cd61431c` (`OWNER-LIMITS-REMOVAL-01`).
- Independent non-author executor evidence at `00d169a97`:
  - Playwright 1.66.0 / Chromium 160.0.8195.19: **375 checks, 0 failures,
    42 PNGs**;
  - Browser Use 1.0.12 / browser-harness 0.1.16 / Chromium 156: **373 checks,
    0 failures, 18 PNGs**;
  - widths **320x568, 390x844, 1280x800**; empty, filled (20/32000/128000),
    save, reload, reopen; no overflow, old `15 с` / `512` / `1600` placeholders
    absent; description exact and wrapped.
- Artifacts retained in the merged tree:
  - `evidence/limits-removal-74fc-executor/README.md`,
    `json/playwright-result.json`, `json/browseruse-result.json`,
    `png/pw-empty-{320x568,390x844,1280x800}-card.png`,
    `png/pw-empty-*-limits-top.png`, `png/pw-filled-*-reload-card.png`,
    `png/pw-filled-1280x800-reopen-card.png`,
    `png/bu-empty-*-models.png`, `png/bu-filled-*-reload-limits.png`
    (full set also in `evidence/limits-removal-74fc/visual-rendered/`).
  - Selected SHA-256 hashes: `visual-evidence.sha256`.
- Candidate equivalence verification on merged `0e2edcdda`:
  `git diff 025dbe38c HEAD -- web/app.js services/param_catalog.py
  tests/js/asap7_f2_direct_ui_test.js` has **0 changed lines** matching the
  admin L1 default strings (`Транспортный таймаут модели`,
  `Максимум выбранной модели`, `По окну выбранной модели`, updated
  max-output description); the later web/app.js master delta is shop
  UI/Escape, not admin L1 copy. JS `asap7_f2_direct_ui_test.js` passed on the
  merged candidate (`logs/static-js.log`).

## Preserved master shop UI / Escape (web/app.js)

- Merged candidate preserves both sides of the shared file:
  - `tests/js/shop_checkout_escape_test.js` → `SHOP-CHECKOUT-ESCAPE-OK`;
  - `tests/js/shop_ui_test.js` → `SHOP-UI-OK`;
  - `shop_offer_presentation_ux_test.js`, `shop_duration_selection_test.js`,
    `shop_chat_config_web_test.js`, `shop_checkout_offer_summary_test.js` → OK;
  - source inspection in `MERGES.md` confirms `shop-checkout` modal stack,
    `_bindGlobalKeydown` full/compact registration, `shopOrderIsActive`,
    admin semantic intake and order end-label behavior remain.
- Prior rendered shop/escape evidence (2.58.347) remains applicable; this
  release changes no shop layout/markup.

## Pricing r6 (logic only; same UI)

- Approved pricing r6 review (`evidence/moderation-pricing-r6-2026-12-14/
  REVIEW.md`, SHA-256 `4b81d724…`) records "Logic-only diff; no rendered
  UI/copy/keyboard/callback/template or price/consent/duration change. Prior
  rendered evidence remains applicable to unchanged surfaces." Its
  `visual-scope.md` (SHA-256 `f0c49440…`) is retained.
- Merged candidate verification: `services/shop_moderation_intake.py`
  identical to pricing tip; `handlers/shop_panel.py` differs from pricing tip
  only by the arch extraction (5 insertions / 113 deletions, no UI copy or
  callbacks changed). Pricing 24 focused + 424 targeted tests passed.
- Approved scopes to cite:
  - `Telegram-модерация: собственный бот как цель ответа и уточнение условий`
  - `Mini App и веб-магазин: длительность, показанные условия и подтверждение
    покупки при смене контекста`

## Event context rendered fixture

- Deterministic, labelled Telegram-style fixture from the approved branch at
  product `10067a255`:
  - `evidence/shop-task-event-context-01/results/telegram-event-reply-360.png`
    (SHA-256 `e4cb12f0…`), `telegram-event-reply-1024.png`
    (`b79105fa…`), corresponding `.html` files and `rendered-checks.json`
    (`de89e730…`).
  - verified readable at 360/1024, labelled controlled fixture, no overflow or
    internal tokens.
- Honest scope: official Telegram client rendering was not exercised; this is
  local deterministic evidence, not live Telegram rendering.
- Approved visual scope: `Telegram: сообщение события и ответ поручения по его
  содержанию`.

## Approved visual scopes covered

- `Админка: описание L1 и подписи output/таймаутов после удаления ложных значений`
- `mod_direct.models.direct_l1_planner_card`
- `mod_direct.limits.limits_direct_l1_copy`
- `Telegram-модерация: собственный бот как цель ответа и уточнение условий`
- `Mini App и веб-магазин: длительность, показанные условия и подтверждение
  покупки при смене контекста`
- `Telegram: сообщение события и ответ поручения по его содержанию`

No visual-change re-render was needed for the merge itself because no
additional rendered UI/copy/markup changed beyond the approved limits copy;
the combined candidate's copy/JS was checked for exact equivalence and tests.
