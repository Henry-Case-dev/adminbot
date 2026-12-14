# Merges and conflict resolution — 2.58.350

Two `git merge --no-ff --no-commit` merges were applied sequentially on top
of base `8f7427c38` (deployed 2.58.349 lineage). Git reported **no textual
conflicts** (`UU/AA/DD = 0`) in either merge. Auto-merged shared files were
inspected manually and both sides' behavior/tests were verified in the
combined tree.

| Merge | Parents | Commit | Result |
|---|---|---|---|
| Personality group checkout continuation | `8f7427c38` + `628fadec8` | `9f3727178` | clean; product `b1fc8d697` + evidence `25f661df2`/`882986963`/`628fadec8` + directive applied. Directive `plans/owner_inputs/2026-12-15-personality-group-checkout-conflict.md` was already identical on base master (no duplicate/change). |
| Price/tariff contract + visual package | `9f3727178` + `e9bc66633` | `ac196d0ff` | clean; commits `35c847d4a`/`fc16efd5d`/`dfc3d4214`/`b9e6360e8`/`071510dd8`/`a48715b03`/`bd270703a`/`e9bc66633` applied; price directive file already identical on base master. |

After merges: version bump `dd6005197`; prompt-audit contract/pin update
`8046e01ad` (new `services/shop_commercial_display.py` adds one audited
file: 391→392, prompt candidate counts unchanged 95/93/2/0); missing ignored
`evidence/shop-price-display-349-visual/raw/telegram-run.log` restored and
force-added in this evidence commit (hash matches approved `SHA256SUMS`).

## Shared files inspected after auto-merge

- `services/shop_moderation_intake.py` — **both retained**:
  - 2.58.349 media-scope: `condition_not_applicable` wording,
    `moderation.action_text(intent)` in preview, media scope edit rules
    (`parsed_media`/`capability_supports_media_scope`).
  - price fix: `shop_commercial_display.offer_price_display`, material
    payload `effective_price_xtr`/`base_price_xtr`, privilege labels,
    dynamic action/option payloads.
- `services/shop_moderation_intent.py` — **both retained**:
  - 2.58.349 granular `media_restrict` subset scope, permission-field map,
    media phrases, prompt instructions/seals.
  - price fix: `build_terms_text` personal-free wording.
- `services/shop_panel.py` — **both retained**: personality
  `IMAGE_PROMPT_UI` constant/rendered image prompt, and price projection in
  `display_price`/`offer_privilege_label`/`_offer_line`/`product_view`/
  `preview_view`/`duration_choice_view`/moderation conditions.
- `services/shop_vote_lifecycle.py` — **both retained**: media-scope vote
  result/condition handling and price fix `order_price_display`.
- `web/api/shop.py` — **both retained**: media-scope `_vote_conditions`
  granular media labels and price fix catalog/order/display_actions/admin
  image-save contract.
- `tests/test_shop_interface_lifecycle_rev14.py` — **both retained**:
  personality real forum markers (`is_topic_message`/`chat.is_forum`) and
  price display expectations (`Стоимость: 75 ⭐`,
  `Для вас бесплатно · 0 ⭐`).
- `handlers/shop_panel.py`, `services/direct_chat_service.py` — only the
  personality merge changed them; price branch did not. Both personality
  fixes and 2.58.349 handler behavior are intact.
- `services/shop_avatar.py`, `services/shop_service.py`,
  `web/app.js`, `web/index.html`, `web/static/app.css` — only price branch
  changed them (plus 2.58.349 avatar tier confirm earlier); preserved.

## Release commits on `release/2.58.350-lp-fixes`

1. `9f3727178` — merge personality group checkout continuation.
2. `ac196d0ff` — merge price/tariff contract + visual evidence.
3. `dd6005197` — version bump 2.58.350 (`config/settings.py`, meta, README,
   CHANGELOG).
4. `8046e01ad` — prompt-audit contract pin update for new projection module.
5. Evidence commit — `evidence/epic-lp-release-350-01/**` and restored
   `evidence/shop-price-display-349-visual/raw/telegram-run.log`.

## Integrity checks

- `git diff --check 8f7427c38 -- . ':!evidence/**'` → exit 0.
- Compileall exit 0; 34 changed Python files parsed with no duplicate
  top-level symbols; no conflict markers in changed files; `node --check
  web/app.js` OK (`checks/merged-symbols.txt`).
- Both visual packages and 2.58.349 visual package pass `sha256sum -c`
  (`checks/visual-evidence-checksums.txt`).
