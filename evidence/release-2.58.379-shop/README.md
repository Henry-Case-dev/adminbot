# Release 2.58.379 — shop audit (personal windows, truthful copy/addressee, private delivery)

**Branch:** `release/2.58.379-final`
**Release metadata commit:** `dce2664b063dac4c49caffb1bfaec6272771cd92`
(tree `208620559526047e8ff04e6ee2d4331a907822a1`)
**Release evidence (predeploy) commit / deployed:**
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162` (tree
`2ecc304e557774f167bd4239e65561baab220652`)
**Post-deploy evidence commit:** evidence-only child of `d6704b5c1`
(`DEPLOY_FINAL.md` + deploy checks)
**Owner audit:** `plans/owner_inputs/2026-12-23-shop-personal-windows-r06-audit.md`
(byte-identical to owner input; already present in 2.58.378 R06 base)
**Reviewed integration candidate (prior PASS):**
`4f4681e10866e96722d4fe2eedc99a6e8f23ce49` (tree
`4f7a28088a17220b979563b9cfd1558936dfca09`)
**Reviewed release-fix candidate (targeted recheck PASS):**
`3be32bd009b2198f513083177e34eeba47c1b709` (tree
`4b7277fb2095b476bbbff275e8bb0b667f35641f`; parent `4f4681e10`,
fix `fix(shop): use stable event keys for notice deliveries`)
**Independent reviews:**
`independent-review/integration-review/REVIEW.md` (PASS, candidate `4f4681e10`),
`independent-review/integration-review2/REVIEW.md` (PASS, candidate
`3be32bd00`), and `independent-review/shop-round4/REVIEW.md` (parent shop
round-4 PASS, `fa98a45dd`).
**Base / production 2.58.378 R06:** product
`a793ed63f68785b340c278657f6b29dae2489d4b` (tree
`efd402e9066aebd9b68f79d1f96944f412ef33ff`); release ref
`607474712601bcf9208727fae4e7fcc2077e234b`.
**Date:** 23.12.2026

## Outcome

Shop audit 23.12.2026 on top of production 2.58.378 R06:

- **Personal windows and private delivery**: owner/admin-observer windows use
  ephemeral/private delivery; no personal steps in the group feed; observer
  copies are read-only (no buttons, payment links or private data); personal
  purchases/answers do not leak publicly.
- **Truthful copy**: removal of charge/debit disclaimers ("Звёзды пока не
  списаны", etc.) across Telegram/Direct/Web/moderation/service texts;
  single clarification/offer by missing fields without duplicate duration
  question; canonical server price and fixed-price/tier-grid web checkout.
- **P0 §2.4 addressee ambiguity**: universal resolution from the full source
  chat roster preserving parameters, strict @username/mention/reply handling
  and clarification on conflicts; no hardcoded names/examples; typed explicit
  handle conflicts never substitute a similar name.
- **§2.5 duration**: 365 days allowed; >366 days presents truthful exact-term
  renewal vs indefinite choice without rounding; exact renewal from actual
  application; no premature vote/charge.
- **Lifecycle/storage**: safe IDs/generations, stale callback rejection,
  private invoice re-open only for buyer/payer, cleanup/retry, additive schema
  migration `user_version` 65→66 (`shop_window_deliveries_v66`:
  `shop_panel_deliveries`, `shop_panel_links`), old rows/IDs preserved;
  startup safely closes legacy public windows without personal leaks, orders
  or invoices; legacy drafts and active private windows preserved.
- **Notice logical-key fix** (found during release prep, resolved by
  `3be32bd00`): `id(message)` address reuse merged unrelated repeated
  notices; `_event_delivery_key` now uses stable message/ephemeral/update/
  callback-hash keys (fresh server nonce when absent). Honest pre-fix blocker
  history is kept in `BLOCKER.md` and `checks/blocker/`.
- **R06 2.58.378 contract preserved**: unified temporary personality across
  all visible authorial replies, P0 factcheck 2.58.376, R04/R05/R05B; PERMsoc
  remains excluded; owner prompts/Personality Core/Style/Expression/Law 14/
  settings/tariffs/rights/initiative decisions unchanged. Only shop prompt
  labels/seals (`shop.task_plan`/`shop.moderation.intent`) changed by the
  reviewed shop candidate: `FACTORY_SET_SHA256_12 0926fa66c65f`,
  `seal_integrity {}`.

## Release delta and preserved state

- Diff vs reviewed `3be32bd00` is metadata/docs/version/evidence only:
  `CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` 2.58.378 →
  2.58.379 prefix + preserved Prior history),
  `plans/docs/param-registry-round1025.meta.md`, five version fixture
  literals, and copied review/evidence files. **No runtime/product behavior
  file changed after the reviewed candidate.**
- `3be32bd00`, prior integration `4f4681e10`, and production R06 base
  `607474712` / product `a793ed63f` are ancestors of the release commit.
- Protected boundaries vs production 2.58.378: `AGENTS.md` 0 changes;
  owner prompt files 0; initiative decision/control files 0; PERMsoc plugin
  files 0; `handlers/shop_panel.py` matches reviewed fix; schema constants
  `66/56/55`; migration additive v66; no new secrets/dependencies.

## Checks (raw results in `checks/`)

| Check | Result |
|---|---|
| `python evidence/r06-personality-all-replies/scripts/run_r06_sim.py` (twice, sequential) | **231/231 PASS** both runs (`sim_check_run1/`, `sim_check_run2/`) |
| `pytest -q tests/test_r06_personality_all_replies.py` | **26 passed** |
| `pytest -q tests/test_shop*.py` | **2437 passed, 2 failed** — only documented historical base failures (`test_shop_live_corrective_01::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`, `test_shop_pending_input_plain_2026_12_12::test_edit_stage_plain_correction_keeps_the_same_checkout`) |
| `pytest -q tests/test_shop_private_windows_2026_12_23.py tests/test_shop_cancel_intent.py` | **86 passed** (includes repeated-notice regression) |
| `pytest -q tests/test_lp_combined_integration_01.py tests/test_shop_private_windows_2026_12_23.py tests/test_r04_04_qrng_matrix.py tests/test_p0_prompts_core.py` | **94 passed** |
| Integration probes (`probes/int_probe_real_world.txt`) | **20/20 PASS** (combined R06+shop, Dispatcher real routes, simulated external boundary) |
| Schema migration probe (`probes/int_probe_migration.txt`) | **5/5 PASS** (v65→v66, old order/terms/draft/IDs/window preserved, startup closure `closed=2 skipped=0`, idempotent) |
| Integration key/P08 probes (`probes/int2_probe_keys.txt`, `int2_probe_p08.txt`, `blocker/p08_postfix.txt`) | **16/16 PASS**, **6/6 P08 PASS**; repeated P08 3× all O/A/B PASS |
| B1/B3/B4 integration probes (`probes/int_r*`, `int_r3*`) | PASS (typed handles/ambiguity, stale callback rejection, DM continuation, old-public cleanup) |
| P0/R05B non-browser smoke (`test_p0_fc_*`, `test_p0_r05_fc_*`, `test_r05b_qrng_consumers/scroll_contract/layout`) | **242 passed, 2 skipped** |
| `python evidence/.../baseline_compare.py` | **7/7 baseline fixed, 0 candidate failures** |
| Invariance (`invariance_check.json`, `release_identity.txt`) | owner prompt files unchanged; only shop `services/prompt_registry.py` labels/seals changed vs 2.58.378; initiative files unchanged; `handle_initiative`/`plan_initiative_decision` 0 changed lines |
| `python evidence/.../behavioral_eval.py` | honest **`blocked_no_product_llm`** (72 samples; no configured product LLM/judge) |
| `tests/test_prompt_versioning_enforcement.py tests/test_release_manifest.py tests/test_round1025_f8_registry.py` | **76 passed, 1 failed** — known pre-existing timing flake `test_moved_checkout_after_manifest_is_mismatch_with_both_shas` (unchanged files; not waived, recorded honestly) |
| JS `tests/js/shop_*.js` + `moderation_preview_selector_test.js` | **12/12 OK**; `node --check web/app.js` OK |
| `python tools/gen_param_registry_round1025.py --check` | **CHECK OK** (768) |
| `python -m compileall -q .`; `git diff --check` | OK |
| Rendered Chromium fixed/tier-grid (`render_ui_fixed_check.json`, 1280×900 & 390×844) | **PASS** (`ok=true`, 4 scenarios, no errors/overflow/disabled CTA; fixed no blocked/tiers, tiered shows 2 real tiers, 0 orders) |
| `owner_audit_probe.py` | recorded in `checks/owner-audit-probe.json` (semantically matches reviewed JSON; timing float may differ) |

## Known/pre-existing failures and residuals

- Full shop suite has exactly the two documented historical failures above;
  not caused by this release and not waived.
- Known historical release-tools timing flake observed once during this
  preparation (`tests/test_release_manifest.py::test_moved_checkout_after_manifest_is_mismatch_with_both_shas`);
  test/tool files byte-identical to base. Not a product regression.
- Live Telegram with three real accounts A/B/V, official-client ephemeral
  delivery/disappearance observations, real Stars payments/refunds and real
  LLM semantic previews remain **NOT_VERIFIED / external live-gap**; no real
  Telegram messages/Stars were sent.
- R06 real product-LLM behavioral 72 samples remain honest
  **`blocked_no_product_llm`** (NOT_VERIFIED).
- Deployment verification is recorded in `DEPLOY_FINAL.md` after delivery.
