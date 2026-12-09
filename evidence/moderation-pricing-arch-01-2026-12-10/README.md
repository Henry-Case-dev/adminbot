# MODERATION-PRICING-ARCH-01 — implementation evidence

Owner source: `plans/owner_inputs/2026-12-10-moderation-pricing-architecture.md`
§§2–18, 23–26, 29–30 (Law 11/12/13). Separate task
`MODERATION-ADMIN-RIGHTS-01` owns §§19–22 and is not implemented here.

Base: `4ba8ad3fc` (2.58.341, F1 + D2 + free-task).
Candidate: branch tip `feat/moderation-pricing-arch-01` (rebased onto
`4ba8ad3fc`; exact SHA in the task report; next release 2.58.342).

## Architecture delivered

- One shared duration grid `shop.products.moderation.tiers` for every long
  moderation action (mute, ban, media restriction, delete-new-messages).
  No action-level grid is read or written.
- Exactly four long-action modes in `shop.moderation.actions.<action>.pricing_mode`:
  `tiers`, `free_upto`, `free`, `disabled`.
  `free_upto_seconds` is resolved from the SAME scope as the mode; an absent
  parameter is an invalid rule, never a free fallback.
- One-shot actions (`unmute`, `unban`, `kick`, `delete_message`,
  `media_allow`) use only their own `price_xtr` + `enabled`; 0/empty = free,
  absent = `action_price_missing` (fail closed). No duration, no grid tier.
- Permanent ban is the indefinite variant of ban. Internal
  `permanent_ban`/`ban_permanent` keys are compatibility aliases only; pricing
  resolves as `temp_ban` plus the shared indefinite tariff and the ban rule.
- One server chain in `ShopCatalog.evaluate`:
  base grid/fixed → effective after the action free rule → payable after the
  verified buyer privilege. `build_quote` freezes the public effective price
  in `list_price_xtr` and the actual payable amount in `actual_price_xtr`.
  All entry points (intake, panel, Mini App, admin preview, checkout) use it.
- Accumulation: `EffectiveProduct.tier_effective_price()` evaluates the actual
  resulting continuous restriction for `free_upto` (target remaining + selected
  term, inclusive boundary). A short free extension that exceeds the limit is
  charged at the selected grid tariff for the additional term only. Unknown
  live state never becomes free. Concurrent confirmation uses the existing
  durable CAS/claim path.
- Migration `run_moderation_pricing_migration` (marker
  `shop.moderation.pricing_migration_2026_12_10`) is idempotent, preserves
  grid names/prices/durations, explicit free, disabled, one-shot fixed values,
  global/local overrides, paid orders/active effects/history. A v1
  grid-snapshot zero one-shot price is treated as `lost_grid_snapshot` and
  requires owner configuration. A legacy separate permanent-ban price is kept
  only in the migration report and blocks indefinite-ban sales
  (`shop.moderation.indefinite_price_conflict`) when it cannot be represented
  by the shared indefinite tariff; the shared grid is never rewritten.
- Admin: «Управление чатом» renamed to «Модерация»; shared grid editor,
  long-action mode rows (with free-upto duration/unit revealed only for that
  mode), one-shot availability/price rows, and a server-computed expandable
  effective-price preview (`POST /api/shop/admin/moderation/effective-preview`).
  No JS commercial engine.
- Intake confirmation passes the confirmed `expected_price_xtr`,
  `expected_conflict` and `expected_authorization` to
  `ShopPaymentService.start_purchase`; a change is a typed refusal, claim
  release and re-presented actual offer. The preview fingerprint includes the
  free/authorization basis, so owner-bypass revocation invalidates a stored
  card. The Mini App CTA uses the server `preview.free`/`preview.buttons`, not
  product-level JS price logic.

## Deterministic acceptance

`tests/test_moderation_pricing_arch_01.py` (independent expected values):

- mute 1h 100 / 1d 500 / indefinite 5000;
- ban 1h, 6h, 1d free; 7d 1000; indefinite 5000;
- media restriction all terms free;
- delete-new-messages absent/unavailable;
- kick free no term; unban 100 no term;
- free-upto 12h inclusive, no synthetic 12h tariff;
- accumulation 0+6h free, 6+6h free, 20h+6h = 250 for the additional 6h,
  24h+6h = 250, unknown state not free, indefinite never free-upto;
- missing one-shot price not free; explicit 0 free;
- global/chat inheritance and two-chat independence;
- owner privilege: effective 500, payable 0;
- permanent ban uses ban rule/shared indefinite tariff; separate key ignored;
- migration preserves grid/free/disabled/positive one-shot; lost v1 zero kick
  blocked; differing permanent-ban price recorded and only indefinite ban
  blocked; no grid rewrite;
- quote list/effective vs actual/authorization separation;
- fingerprint differs by authorization basis.

## Checks run on the rebased candidate

- `tests/test_moderation_pricing_arch_01.py` → 13 passed (independent expected
  values, including migration determinism).
- `pytest tests/test_shop_core.py tests/test_shop_moderation_intake.py
  tests/test_shop_owner_free_privilege_01.py
  tests/test_commercial_path_parity_01.py tests/test_shop_chat_config_core.py`
  with the 11-test acceptance version → 230 passed. The added migration
  determinism test makes the acceptance file 12 passed (run separately).
- full `pytest tests -k "shop or moderation"` on the pre-rebase tree
  → 1689 passed, 0 failed (known unrelated JS suite items not in this filter).
- `node tests/js/shop_chat_config_web_test.js` → SHOP-CHAT-CONFIG-WEB-OK.
- `node tests/js/shop_ui_test.js` → SHOP-UI-OK.
- `py_compile` for all changed Python modules.

## Rev8 review fixes

- Legacy `enabled=false` on a long action is preserved as mode `disabled`
  regardless of the product mode, and runtime `_resolve_enabled` honors it.
- Missing/invalid one-shot price no longer becomes explicit free 0: the admin
  row blocks saving, omitted rows are not written, and the server rejects any
  touched one-shot whose effective price is not configured.
- Long-action rows render local/global source and a chat reset («Как глобально»);
  unchanged inherited modes are not frozen, and `inherit` removes the local rule.
- Accumulation is serialized by a durable per-target reservation
  (`shop_moderation_pricing_reservations`) created before order/invoice. The
  quote freezes `restriction_revision`; start_purchase refuses a stale
  revision/reservation and the provider reads the reserved future end.
  Rejection, execution failure and cancellation release the reservation; a
  successful effect keeps it until the reserved end.
  The existing vote lifecycle now calls `_settle_moderation_commerce` after the
  proven effect (failures are audited, not turned into a second executor).
- `free_upto` is offered only for mute/ban, where a real remaining restriction
  source exists; media/delete-new-messages reject the mode instead of showing a
  free preview and a paid offer.
- The preview discloses a projected total beyond the free boundary with the
  additional cost.
- The indefinite-ban migration conflict is visible in the admin editor, marks
  the indefinite tariff unavailable, and is cleared only by an explicit owner
  action (`resolve_indefinite_conflict`).
- Web tier display uses server `effective_price_xtr`/`effective_free`.
- The v2 migration refuses to rewrite scopes that v1 deliberately blocked
  (`blocked_source_mismatch`, unexpected local override, test-chat local shop,
  missing target).
- Param catalog count updated for the 5 net new keys.

## Rev8 checks

- `pytest tests/test_moderation_pricing_arch_01.py` → 19 passed (includes a
  faithful PG-path idempotency run, v1 guard coverage, and a
  provider/reservation concurrency case).
- `pytest tests/test_param_catalog.py` → 43 passed.
- `pytest tests -k "shop or moderation"` → 1716 passed, 0 failed.
- Focused shop suites (core, intake, owner privilege, commercial parity,
  chat config, live corrective, enablement, UI backend, vote lifecycle/effects,
  moderation interaction, outcome reaction) → all green; exact runs are in the
  task record.
- `node tests/js/shop_chat_config_web_test.js` → SHOP-CHAT-CONFIG-WEB-OK.
- `node tests/js/shop_ui_test.js` → SHOP-UI-OK.

## Not done / handed to independent review

- No deployment.
- Rendered Playwright + independent Browser Use verification of the admin
  editor and user/Mini App surfaces on desktop/mobile is still required by the
  final §28 acceptance step. The UI is server-sourced so the effective-price
  preview and user prices can be exercised without a JS pricing engine.
- MODERATION-ADMIN-RIGHTS-01 (§§19–22) remains separate.
