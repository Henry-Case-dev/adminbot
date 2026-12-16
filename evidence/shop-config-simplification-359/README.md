# SHOP-CONFIG-SIMPLIFICATION-01 — evidence 2.58.359

Base: `864e7a2bda60e493f7b03e5531f6545375727e6b`. Fixed candidate code: `4da737427eebe9f1a3a9d0202ee2bbfaa73eae36` (evidence commits follow: `e2bfc55062e5205d0af178674009fa4c14bc7921` + this update).
Worktree: `SHOP-CONFIG-SIMPLIFICATION-359`, branch `fix/2.58.359-shop-config-simplification`.

## What was exercised

### 1. Rendered web admin / storefront / checkout (Playwright)

Script: `scripts/playwright_checks.py` against the isolated real FastAPI candidate
stand `scripts/stand.py` (real `web.app.create_app`, real `/api/shop/*`, real
catalog/config cache and real `web/index.html` + `web/app.js`; only external PG,
Telegram initData/chat directory, Stars and semantic LLM boundaries are local
isolated stand shims). Chromium logged no page or console errors.

Scenario, as the owner then as an ordinary member:

1. Owner global scope: save moderation paid tariff grid, add `Проверка 3ч` via the
   rendered editor, toggle service payment mode to `Полностью бесплатно`, save and
   reload; saved tariffs stay in `Сохраненные тарифы` with the required caption.
2. Mobile 390 editor check: no horizontal overflow.
3. Return moderation to paid via the editor: saved tariffs match exactly.
4. Ordinary member sees moderation as simple `Бесплатно`; direct non-intake free
   personality checkout renders the arbitrary free duration controls (45 min),
   creates a zero-price 2700 s order, and has no saved tariff row in summary.
5. Owner switches the whole shop to `Полностью бесплатно`, reloads; global state
   persists and saved service tariffs are still preserved in the editor. Member
   mobile storefront shows all products `Бесплатно` without horizontal overflow.
6. Back to services, moderation paid, then chat-scope override `free`: chat A
   member sees moderation `Бесплатно`, another chat member still sees paid price.
7. Natural moderation checkout in chat A: request `замути @u5006 на 15 минут`
   (term absent from saved 1h/1d/3h grid); preview shows `Бесплатно`, `15 минут`,
   no `★`/saved tariff cards, and creates a free 900 s vote order (no invoice).

Result: `checks/playwright.txt` — **PASS, 64 checks, 0 failed, 0 page/console errors** (candidate `e2bfc5506`).
Machine details: `json/playwright_checks.json`.
Screenshots: `png/pw-*.png` (desktop 1440/1280 and mobile 390).

### 2. Telegram simulator / natural panel flow

Script: `scripts/telegram_free_sim.py` using existing
`tests/support/virtual_telegram_sim.py` (real aiogram `Dispatcher`, real shop
panel handlers, real semantic intake, real order/vote publication, isolated
virtual Telegram state) and rendered through the existing read-only
`tools/virtual_sim_viewer/render.py`.

Scenario: `/shop` → `Модерация` card → `Начать голосование` → reply to the bot's
live prompt with natural text `замути @u5005 на 15 минут` → preview → confirm.
The card shows `Стоимость: Бесплатно`, no saved tariff grid, no old stars prices;
preview shows `Замутить @u5005 на 15 минут? Бесплатно. Решает голосование.` with
`Начать голосование`; confirmed order is `AUTHORIZED_UNPAID` / `ZERO_PRICE`,
quote 0/0 for 900 s, no invoice, and a real open moderation vote is published.

Result: `checks/telegram_free.txt` — **PASS, 15 checks, 0 failed**.
Run record: `raw/telegram-sim-runs/vtsim-20261216T213439Z-shop-visual-shop-cfg359-tg-free-moderation-285754/` (exact candidate `e2bfc5506`, clean tree).
Rendered HTML: `raw/telegram-render/vtsim-20261216T213439Z-shop-visual-shop-cfg359-tg-free-moderation-285754.html`.

Boundary note: external Telegram update/state and the LLM semantic response are
simulated (`FrozenIntentLLM` deterministic fixture). This is **not** official
Telegram and not production; Stars/live Telegram were not called.

## Reproduction

```bash
# terminal A
ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 \
/home/node/.venvs/adminbot/bin/python evidence/shop-config-simplification-359/scripts/stand.py \
  --worktree "$PWD" --root /tmp/opencode/shop-cfg-359/pw --port 48041

# terminal B (after the stand is ready)
STAND_URL=http://127.0.0.1:48041 \
STAND_META=/tmp/opencode/shop-cfg-359/pw/meta.json \
/home/node/.venvs/adminbot/bin/python evidence/shop-config-simplification-359/scripts/playwright_checks.py

# Telegram simulator (isolated temp dir, no stand needed)
ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 \
/home/node/.venvs/adminbot/bin/python evidence/shop-config-simplification-359/scripts/telegram_free_sim.py
```


## Review corrective r1 (96f92e765)

- Free natural duration resolution now treats `payment_mode == free` (including saved tariff grids) as free: personality/avatar arbitrary duration no longer falls back to a saved tariff or default; covered by focused tests and Telegram simulator checks `telegram.natural_free_personality_duration_with_saved_tiers` / `...avatar...`.
- Legacy payment-mode conflicts fixed: explicit chat `payment_mode=inherit` is stored as an explicit marker and follows global service mode while ignoring legacy local `pricing_mode=free`/zero markers; explicit `paid` over legacy free restores saved local/global paid shape (or honestly invalid `fixed_price_missing`, never free); global service free over legacy local paid resolves free and reports inherited override; legacy moderation without action rules restores paid grid. Covered through actual API save/reload (`test_web_api_chat_inherit_save_and_reload_paid_global`) and resolver tests.
- Chat editor inherited global/global-shop free without local tariff grid is recognized by `shopAdminIsFreeDraft` (effective payment mode), allowing save and rendering free notes/saved-tariffs caption; covered by JS contract and rendered Playwright checks. Playwright evidence expanded to chat inherit save/reload/restore and inherited global-free editor checks (64 checks); Telegram simulator rerun on exact candidate (11 checks, clean run metadata).

## Review corrective r2 (4da737427)

- Preserved migrated default-free semantics: a scope without explicit `pricing_mode`/`payment_mode` after applied migration stays `DEFAULT_FREE` (price 0, `pricing_source=default_free`) instead of being forced through paid-shape recovery; explicit paid over an empty default-free scope remains honestly unconfigured. Covered by `test_migration_applied_default_free_without_layer_is_not_paid_recovered` and the existing `test_shop_chat_config_core` / `commercial_path_law13` default-free contracts.
- Legacy image package key `billing.image_pack_price_xtr` now affects only `image_generation`; it no longer turns chat/personality/etc. into paid mode. Covered by `test_image_pack_price_key_does_not_make_other_products_paid`.
- Telegram evidence now drives full natural-message Dispatcher paths for free personality and avatar with saved paid tariff grids: 15-minute natural request absent from grid reaches preview/preview order/900s free quote (personality confirmed order), plus moderation 15m flow. `checks/telegram_free.txt` is now generated from the matching JSON run (15 checks); run metadata records exact clean candidate `e2bfc5506`.

## Engineering checks run on this candidate

- `tests/test_shop_config_simplification_359.py`, `tests/test_shop_moderation_intake.py`,
  `tests/test_shop_duration_selection_01.py`, `tests/test_shop_visual_now.py`,
  `tests/test_shop_price_display_349_01.py`, `tests/test_shop_panel.py`,
  `tests/test_shop_panel_lifecycle_58.py`, `tests/test_shop_dynamic_panel.py`,
  `tests/test_shop_chat_config_core.py`, `tests/test_shop_admin_inheritance_reset.py`,
  `tests/test_shop_web.py`: **349 passed**.
- `tests/test_commercial_path_law13_e2e.py`: 3 pre-existing baseline failures
  (`test_b_paid_kick_through_shop_panel` old copy assertion, `test_d_owner_bypass_...`
  and `test_k_execution_error_...`) reproduce identically on base `864e7a2bd`;
  all other tests in that file passed.
- JS: `node tests/js/shop_config_simplification_test.js`,
  `shop_duration_selection_test.js`, `shop_checkout_offer_summary_test.js`,
  `shop_ui_test.js`: **all passed**.
- `tools/gen_param_registry_round1025.py --check`: **OK (769 params)**;
  `python -m tests.routes_contract --check`: **OK**; `node --check web/app.js`: OK.
- No schema changes; saved settings/order/vote preservation covered by tests and
  rendered flow. No production deploy or merge performed in this assignment.
