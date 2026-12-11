# MODERATION-342-REGRESSIONS-01 — regression acceptance evidence

Owner sources:

- `plans/owner_inputs/2026-12-10-moderation-342-regressions.md`
  («Сквозная регрессия», lines 25–26);
- `plans/owner_inputs/2026-12-10-moderation-pricing-architecture.md`
  (one shared grid, four long-action modes, one-shot prices, checkout);
- `plans/owner_inputs/2026-12-10-moderation-effective-preview-selector.md`
  (server effective preview; no separate client price engine);
- AGENTS.md Law 11–13.

Base candidate: `758f221c5`
(«fix(moderation): resolve moderation targets by id, alias and L1 context»).

Test commits:

- `f89ff011e9b1bfe6ae7a2c4afe3681e17ecff49e`
  («test(moderation): 2.58.342 pricing, storefront and save regressions»);
- `ae1db59db67e676d2c5600259e14c29a6612173d`
  («test(moderation): assert free-upto adds no tier and admin toggle is
  price-neutral»).

The final evidence commit SHA is reported in the task report (HEAD of the
worktree); this README cannot contain its own commit hash.

Scope: **tests / simulator / evidence only**. Product code
(`services/*`, `web/*`, `handlers/*`) is unchanged; this task records and
verifies behaviour, it does not fix the product.

## Scenario reconciliation (explicit, not silent)

The short task summary sentence said «мут по тарифам; бан бесплатно до суток»,
but its own boundary list («мут сутки 0 / неделя 1000; бан сутки 500») and the
authoritative owner source (line 25: «Мут бесплатно до суток; бан по тарифам;
удаление новых сообщений бесплатно до суток; медиа бесплатно до недели…»)
state the opposite assignment for mute and ban. The tests follow the owner
source and the boundary list:

- `mute` = `free_upto` one day, `temp_ban` = `tiers`,
  `delete_new_messages` = `free_upto` one day,
  `media_restrict` = `free_upto` one week;
- one-shot `unmute` 0, `unban` 300, `kick` 0, `delete_message` 0,
  `media_allow` 0;
- shared grid 1h 100 / 6h 250 / day 500 / week 1000 / indefinite 5000;
- per-chat «Разрешить модерацию администраторов» enabled.

## What the new test file verifies

`tests/test_moderation_342_regressions.py` (11 tests):

1. **Server save + effective matrix.** The scenario is written through the real
   server save unit (`web.api.shop._moderation_write_plan`, the same function
   the `POST /shop/admin/catalog/{product_key}` route uses), persisted, and
   reopened in a fresh `ShopCatalog`. Asserted prices:
   - mute 1h/6h/day 0, week 1000, indefinite 5000;
   - ban 1h 100, 6h 250, day 500, week 1000, indefinite 5000;
   - delete-new day 0, week 1000;
   - media 1h/day/week 0, indefinite 5000;
   - one-shots unmute 0 / unban 300 / kick 0 / delete_message 0 /
     media_allow 0, no term, `action_kind=one_shot`;
   - legacy `pricing_mode`/product `price_xtr` are not left as a second source.
2. **Inclusive boundary, no synthetic tariff.** Day threshold for mute,
   week threshold for media; a zero shared grid is free for every duration
   action; no 12h/24h synthetic tier is invented.
3. **Accumulation.** 18h + 6h = 24h free; 20h + 6h = 26h charges the full 6h
   tariff 250 (no 26h price, no re-charge of the owned 20h); unknown live state
   is never free.
4. **Indefinite.** Mute/ban/media indefinite 5000; standing delete-new does not
   support an indefinite effect and is not sold.
5. **Second chat + disable.** Chat B disables only its own mute; chat A and the
   inherited ban rule are unchanged; `inherit` returns chat B to the global
   rule. Admin moderation is enabled only in chat A and does not change prices.
6. **Re-save.** An unchanged editor round-trip keeps all five tier ids, terms
   and prices; a real price edit changes only that tariff.
7. **Save/error server state.** Saved `0` and `300` one-shot prices resolve as
   `CONFIGURED` (not `invalid`, the 2.58.342 screenshot defect). A missing
   one-shot price stays `action_price_missing` and a save attempt without a
   price is rejected with HTTP 422.
8. **Storefront/mini-app payload.** The real `GET /shop/catalog` route handler
   (the same endpoint consumed by `web/app.js`, including Mini App) without
   `action_key` returns the shared reference grid: `pricing_mode=tiers`,
   `price_state=configured`, `price_xtr=null`, five shared tiers with
   durations/prices, `requires_action=true`, not `free`. Per-action tier
   payloads already carry effective prices (mute day 0 / week 1000, ban day
   500). One-shot rows carry 0/300/0/0/0 with `needs_action_price=false`.
9. **Missing grid is not free.** Removing the shared grid yields
   `not_configured`, no tiers, never a fabricated free product.
10. **422 keeps input.** The real JS editor test
    (`tests/js/shop_chat_config_web_test.js`) now also asserts a 422
    `action_price_invalid` response leaves the editor/draft open, keeps the
    entered one-shot values and the other explicit 0, shows the reason on the
    exact action field, and a later retry saves the same draft. The 503
    draft-preservation case already existed and still passes.
11. **Checkout uses the effective price.** Real `ShopPaymentService` +
    throwaway SQLite + `tests/support/vote_simulation.py` (real Dispatcher,
    real order/quote/grant/worker, virtual Telegram/Stars):
    - mute day → 0, no invoice, `authorization_source=zero_price`;
    - ban week → invoice 1000;
    - unban → invoice 300, no term;
    - kick → 0, no invoice;
    - 20h owned + 6h mute → invoice 250, projected restriction 26h;
    - virtual Stars invoices are exactly 1000/300/250 (sum 1550);
    - the real executor starts all five confirmed purchases and publishes the
      native polls for the member target.

## Commands and raw results

Working directory: `/home/node/.local/share/opencode/worktree/76e8b5/mod-regress`

```bash
/scratch/temp/recovery-evidence/venv-adminbot/bin/python -m pytest \
  tests/test_moderation_342_regressions.py -v
# 11 passed, 1 warning in 3.15s

node tests/js/shop_chat_config_web_test.js
# SHOP-CHAT-CONFIG-WEB-OK

/scratch/temp/recovery-evidence/venv-adminbot/bin/python -m pytest \
  tests/test_moderation_pricing_arch_01.py \
  tests/test_moderation_admin_rights_01.py -q
# 73 passed, 2 warnings in 7.71s

/scratch/temp/recovery-evidence/venv-adminbot/bin/python -m pytest \
  tests/test_webapp_js_unit.py -q -k "shop"
# 2 passed, 51 deselected, 1 warning in 2.15s
```

Raw outputs:

- `pytest-moderation-342.txt` — new regression file, all PASSED;
- `node-shop-chat-config.txt` — real JS editor contract incl. the new 422 case;
- `pytest-moderation-related.txt` — existing moderation pricing/admin suites;
- `pytest-js-shop-subset.txt` — existing shop JS unit tests;
- `pytest-broad-unrelated-failures.txt` — exploratory broad run of
  `tests/test_webapp_js_unit.py`. It reports 13 failures in **unrelated** JS
  suites (`routing`, `round1021`, `round1024`, `round1025`, `inspector`).
  Those fixtures and `web/app.js` are untouched by this task (only
  `tests/js/shop_chat_config_web_test.js` and the new Python file changed),
  so they are a pre-existing candidate/base property, not a regression of
  this work. They are recorded here instead of hidden.

## PASS / FAIL

- PASS — owner grid, boundaries, accumulation, indefinite, second chat,
  disable/inherit, re-save, one-shot 0/300 server state, storefront payload,
  missing-grid negative, 422 draft/input preservation, checkout invoices and
  worker effect on the virtual transport.
- FAIL — none in the scope of this task.
- No product defect was found; therefore no failing product test was added and
  no product code was changed.

## Not checked / honest gaps

- **Semantic L1 is not exercised** in this file: targets are deterministic
  frozen typed moderation intents (same shape the intake freezes before a
  card is confirmed), clearly labelled in the test helpers. A semantic L1 run
  is a separate live/simulation acceptance.
- **Telegram and Stars are virtual** (`FakeTelegramSession`, in-memory invoice
  facts). Real Telegram API, real Stars and real push delivery are not
  re-checked here; the product service/executor/quote/ledger path is real.
- **Rendered UI layout** (desktop/mobile, sticky footer, preview block) is not
  re-checked visually here; this task covers the save/error contract and the
  server payload. Layout evidence belongs to the preview-selector task.
- **Restart/concurrency/recovery of moderation effects** are not re-proven
  here; they are covered by the existing pricing/durable suites and were not
  changed by this task. The test file does reopen fresh catalogs (save/reload)
  and uses a fresh SQLite per test.
- **No deployment, no production, no secrets, no `opencode.jsonc` changes.**

## Retention

All files in this directory are compact evidence (≈50 KB total, text only).
`pytest-broad-unrelated-failures.txt` is retained so the unrelated pre-existing
failures stay visible. No temporary databases, screenshots or generated
artifacts are kept: the simulation uses `tmp_path` and removes it with pytest.
