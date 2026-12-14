# Independent final review — SHOP-PRICE-DISPLAY-349-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d89272501ffeoVmF44n489SVjs` (2026-12-15). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-price-349b` at evidence HEAD
> `bd270703a36ee5787c6c6c7893ee149826c69e1a`.

## Verdict: APPROVED / READY_TO_SHIP

**Product candidate:** `a48715b03cea9eceaf89a5d4393fcff6b9f81076`
(tree `899580663f390de8330dc1304f39c4986e284a99`, branch
`fix/shop-price-display-349-2026-12-14`).
**Evidence HEAD:** `bd270703a36ee5787c6c6c7893ee149826c69e1a`.

**visual_review: passed** — candidate `a48715b03cea9eceaf89a5d4393fcff6b9f81076`,
scopes exact:
- `Telegram-магазин, Web и Mini App: настроенная/действующая/фактическая цена, owner-free и отключённые товары`
- `Админка магазина: отключённые товары и управление ценами/чат-переопределениями`

**Recommended `review_ref`:** `evidence/shop-price-display-349-visual/REVIEW.md`
(package bound to `a48715b`; package `shop-price-display-349-01` contains
historical visual artifacts and GREEN logs of old candidate `b9e6360e`).

## Blocking findings

None.

## Independently verified

1. **Unified commercial contract/projection.** `services/shop_commercial_display.py`
   projects canonical `Offer`/`Quote` without recomputation: `public_price_xtr`
   from `effective_price_xtr` (action conditions/auction), `base_price_xtr`
   preserved, `payable_price_xtr` final with personal privilege;
   `order_price_display` uses frozen `Quote`/`PaymentRecord`, not current
   catalog. Wired into `shop_panel.py`, `shop_moderation_intake.py`,
   `web/api/shop.py`, `shop_vote_lifecycle.py`, `shop_avatar.py`. All
   services/surfaces checked: catalog, cards, tariffs, preview/checkout,
   payment/history/active/refunds, Telegram/Web/Mini App, admin. 0/NULL vs
   invalid/missing: invalid/missing fixed-mode not free (visually and test),
   explicit 0 free without owner-free; inheritance/local override distinct.
2. **Moderation storefront.** `moderation_action_views`/`moderation_action_display_row`
   draw actions/conditions from live catalog; disabled/unevaluated/unbuyable
   excluded; B3 fixed: `pricing_mode=free` with shared grid and no purchasable
   tiers is excluded (matches `TIER_DISABLED` in `ShopCatalog.evaluate`), test
   `test_moderation_free_action_...` and `shop_commercial_display.py:425-435`.
   Names/prices/terms/conditions not hardcoded in card; disabled products
   hidden Web/Mini App/Telegram home, visible admin (screenshots/JSON confirm).
3. **Preview/checkout.** Owner task 500★ sees 500★ + single «Для вас бесплатно»,
   payable 0; member 500★ without label; moderation ban 1d 555★/0★ owner vs
   555★ payable/invoice member; mute 1d free for all without owner-label.
   `shop_moderation_intake._material_payload` includes `effective_price_xtr`/
   `base_price_xtr`; stale 555→999 rejected `price_changed` no order/invoice;
   fresh preview 999★ + «Для вас бесплатно · 0★»; repeat order records
   `list_price_xtr=999`, `actual_price_xtr=0`; history/active preserve 555
   snapshot (`png/web-*purchases-frozen.png`, Telegram timeline, JSON).
4. **Admin.** `web/app.js:38912-38939` chat `image_generation` omits
   `resume_pending`; backend guard `web/api/shop.py:5727-5734` retained;
   `_image_billing_view` (`:1353-1391`) returns real scoped data. Visually
   confirmed in Playwright and Browser Use on `a48715b`: chat editor no resume
   checkbox with global-only explanation, save 0/free → 200 «Настройки
   сохранены.», no 422 (POST in `raw/playwright-network.jsonl:235` without
   `resume_pending`), pack_size=5/free_daily=1 inherited, global
   overview/settings unchanged (777★), reopen/reload 0/free; global editor
   still resume (750→777); disabled `personality_vote` shows «Выключен»;
   inheritance/override/0/invalid/missing distinguished; no owner-free in
   management; no overflow at 1280/390/320.
5. **Tests/evidence.** `tests/test_shop_price_display_349_01.py` substantive
   (7 tests, RED 7 failed → GREEN 7 passed); `green-affected` 402 passed;
   broad 2602 passed/5 failed and avatar/web 423 passed/15 failed; all 20
   failures identical on clean base (`base-identical-failures.txt`: 20
   failed/54 passed, matching 5+15); 8 JS tests OK. Existing test edits are
   substantive contract updates for new owner directive; no weakened/substituted
   oracles found. Visual package: Playwright 670/670 (66 PNG), independent
   Browser Use MCP own Chromium/separate stand 47962 612/612 (68 PNG; script
   does not import Playwright, raw CDP/network events and viewport screenshots),
   Telegram simulator with real Dispatcher/handlers/service/SQLite 103/103
   (12 PNG); total 1385/1385, 146 PNG. `SHA256SUMS` 179 entries including all
   146 PNG; old error screenshots replaced fixed-state; no old candidate bound
   as current artifact.

## Non-blocking notes

- **Pytest/JS logs not rerun on `a48715b`:** `evidence/shop-price-display-349-01/checks/README.md:6-8`
  and `identity.json` record GREEN candidate `b9e6360e` and old worktree; no
  separate run log on `a48715b` for new `tests/test_shop_web.py:1375+` and
  `tests/js/shop_chat_config_web_test.js:2618+`. Behavior independently
  confirmed by candidate-bound visual runs and code check; logs should be
  regenerated/rebound at next change.
- **Duplicate privilege label in web moderation checkout modal:** «Для вас
  бесплатно» appears in preview text and privilege line below
  (`web/index.html:18635` and `18666-18668`;
  `png/web-owner-1280-moderation-ban-preview.png`). Not per-tariff duplication;
  could leave one label per window.
- **Telegram simulator:** `timeline.md` shows `Checks: 0 (0 ok)` because checks
  are collected in `json/telegram_simulator_checks.json` (103/103 PASS), not
  `run.check`; no effect on result, may confuse raw log reading. Telegram
  scenarios cover cards/task preview/grouping; semantic moderation
  preview/confirm and history covered by pytest and Web visuals.
- **Evidence limits:** official Telegram client, real Telegram/Stars and
  production not checked; Telegram panels local simulation clearly labelled.
  Cryptographic sha256sum not rerun in read-only Reviewer boundary; manifest,
  composition and listed-file matches checked; hashes claimed by executor.

## Russian outcome

Все заявленные дефекты исправлены, включая чатовое сохранение
`image_generation` в админке; контракт цен, витрина модерации, stale-confirm,
история/активные/возвраты и визуальные поверхности соответствуют требованиям
владельца на точном кандидате `a48715b`; блокирующих замечаний нет —
изменение готово к отгрузке.
