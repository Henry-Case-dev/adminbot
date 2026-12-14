# Product diff map — `8f7427c38` (deployed 2.58.349 lineage) → `8046e01ad`

## Approved slices merged

### 1. Personality group checkout continuation (`b1fc8d697`, branch `628fadec8`)

- `handlers/shop_panel.py` — actual forum-topic scope normalization
  (`thread_scope_of`/`_thread_id_of`), real aiogram `Message.answer`
  duplicate `message_thread_id` fix, canonical product prompts/shared
  `IMAGE_PROMPT_UI`, `open_checkout_summary`/`pending_input_context`
  continuation contract (`managed_service`, `service_id`,
  `relation=continue|edit`), no `Срок: 0 с`, panel drafts visible without
  durable intake.
- `services/direct_chat_service.py` — uses normalized thread scope; pre-L1
  pending continuation runs under the per-chat slot after the update marker
  and covers image replies; L1 `relation=continue|edit` coercion for every
  open checkout product (not only `task`).
- `services/shop_panel.py` — shared `IMAGE_PROMPT_UI` text used by card and
  L1 context.
- `scripts/run_shop_personality_group_semantic.py` — runnable populated-group
  semantic simulator (approved product script).
- Tests: new `tests/test_shop_natural_personality_group_2026_12_15.py`
  (14 regression tests); real forum markers added in
  `test_shop_interface_lifecycle_rev14.py`,
  `test_shop_interface_lifecycle_rev20.py`,
  `test_shop_pending_input_plain_2026_12_12.py`.
- Evidence: `evidence/shop-natural-purchase-01/**` (REVIEW APPROVED, logs,
  real-model JSON, rendered cards, owner directive on base).

### 2. Price/tariff contract and moderation conditions (`a48715b03`, branch `e9bc66633`)

Commits: `35c847d4a` (real effective prices/privilege note),
`b9e6360e8` (unbuyable free moderation action + stale public tariff
consent), `a48715b03` (omit resume flag on chat-scope image save), plus
evidence/docs commits.

- `services/shop_commercial_display.py` (new) — one projection of canonical
  `Offer`/`Quote`: base/effective/payable prices, `Для вас бесплатно`,
  moderation action views/conditions, frozen order price display.
- `services/shop_panel.py` — Telegram cards/preview/duration/moderation
  condition/privilege rendering through the projection; no owner-free
  public-price rewrite.
- `services/shop_moderation_intake.py` — public/effective/base tariff in
  material/confirmation fingerprint; privilege lines; dynamic action/options;
  unbuyable free-mode action excluded like canonical `evaluate()`.
- `services/shop_moderation_intent.py` — personal-free terms wording.
- `services/shop_avatar.py`, `services/shop_service.py`,
  `services/shop_vote_lifecycle.py` — avatar quote display, live moderation
  action/condition payload, vote price display.
- `web/api/shop.py` — catalog/storefront/order payloads
  (`privilege_label`, `payable_price_xtr`, `display_actions`, frozen history
  display), disabled products hidden from user storefront, scoped image
  billing/admin save guard/import fix.
- `web/app.js`, `web/index.html`, `web/static/app.css` — Web/Mini App price
  and condition display; admin chat-scope image editor omits global-only
  `resume_pending` and explains global-only resume.
- Tests: new `tests/test_shop_price_display_349_01.py` (7 tests),
  `tests/test_shop_web.py` (+183 lines incl. two admin chat-scope image save
  tests), updated JS tests (`shop_chat_config_web_test.js`,
  `shop_offer_presentation_ux_test.js`, `shop_ui_test.js`) and existing
  price/free/panel/lifecycle/avatar/visual tests.
- Evidence: `evidence/shop-price-display-349-01/**`,
  `evidence/shop-price-display-349-visual/**` (REVIEW APPROVED), owner
  directive retained on base.

## Combined runtime product delta vs deployed 2.58.349

`git diff --name-status 8f7427c38..8046e01ad -- . ':!evidence/**'`. Runtime
product files (13): `handlers/shop_panel.py`,
`services/direct_chat_service.py`, `services/shop_avatar.py`,
`services/shop_commercial_display.py` (new),
`services/shop_moderation_intake.py`, `services/shop_moderation_intent.py`,
`services/shop_panel.py`, `services/shop_service.py`,
`services/shop_vote_lifecycle.py`, `web/api/shop.py`, `web/app.js`,
`web/index.html`, `web/static/app.css`. Product simulator script:
`scripts/run_shop_personality_group_semantic.py`.

No other runtime product file changed. All deployed 2.58.349 fixes remain:
media-scope (`services/shop_moderation_intent.py`,
`services/shop_moderation_intake.py`, `services/prompt_registry.py`,
`services/direct_l1.py`, `services/managed_directives.py`,
`services/shop_vote_effects.py`, `services/shop_vote_lifecycle.py`,
`web/api/shop.py`), numeric-target continuation, avatar tier first-confirm,
ops retention (`services/disk_retention.py`, `services/memory_backup.py`).
`services/database.py`, `services/shop_store.py`,
`services/prompt_registry.py` are byte-identical to base `8f7427c38`.

## Tests / docs in candidate

- New tests: `test_shop_natural_personality_group_2026_12_15.py` (858 lines),
  `test_shop_price_display_349_01.py` (793 lines).
- Updated tests: `test_shop_web.py` (+183), JS shop tests (+153/-),
  `test_owner_free_stale_offer_01.py`, `test_shop_admin_free_status_rev50.py`,
  `test_shop_avatar_effect.py`, `test_shop_interface_lifecycle_rev14.py`,
  `test_shop_interface_lifecycle_rev20.py`, `test_shop_live_tier_rev31.py`,
  `test_shop_owner_free_privilege_01.py`, `test_shop_panel.py`,
  `test_shop_pending_input_plain_2026_12_12.py`,
  `test_shop_visual_now.py`, `test_evol018_prompt_audit.py` (+ pin 391→392
  for new `shop_commercial_display.py`, candidate counts unchanged).
- Docs: `CHANGELOG.md` 2.58.350 entry, `README.md` version references,
  `plans/docs/param-registry-round1025.meta.md`, `config/settings.py`,
  `docs/prompt-versioning-contract.md` §5 audited-file count.
  `AGENTS.md` and owner prompt/personality data were not edited.

## Safety

- No new DDL/migration (`database.py` / `shop_store.py` unchanged; schema
  64/55).
- `git diff --check` clean for non-evidence diff; no secrets/DBs/keys added;
  new binary assets only approved visual evidence packages.
