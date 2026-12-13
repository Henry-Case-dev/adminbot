# Known gaps — frozen candidate (not accepted, not deployed)

## Included and frozen

- Full owner-free R4–R7 product/test chain (`99711ca7e`…`1ba7fbe4a`). R4 alone
  had NEEDS_FIXES; R5–R7 build on it and R7 is the approved final. No R5/R6/R7
  commit was applied without its R4 base.
- `APP_VERSION = 2.58.346`, release note, registry pin.
- Shop schema revision **55** (additive per-order reservation contribution
  table); global PRAGMA user_version stays **63**. No new global DDL beyond the
  approved additive reservation table.
- Rollback: code-only to `d9cb8af` (2.58.345) after CLEAN STOP/quiesce of shop
  writers; the additive reservation tables remain safe/unread by old code.

## Pre-existing failures (not caused by this assembly)

Reproduced on the input base; logs in `logs/`:

| Test | Reproduced on |
|---|---|
| `test_shop_settlement_fix_2026_12_12.py::test_two_compatible_shared_purchases_both_hold` | B `b4f3396a1` |
| `test_shop_settlement_fix_r2_2026_12_12.py::test_compatible_shared_behavior_overlays_coexist_and_survive_cancel` | B `b4f3396a1` |
| `test_shop_settlement_fix_r4_2026_12_13.py::test_reverse_free_agreement_zero_price_is_not_rejected` | B `b4f3396a1` |
| `test_shop_task_plan_contract_2026_12_12.py::test_opposite_chatwide_task_purchase_is_refused` | B `b4f3396a1`; documented at `1fd2908de` in `evidence/shop-task-root-fix-r5/results/preexisting_claims_1fd.txt` |
| `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window` | B `b4f3396a1`, A `cc03a4c77` |
| `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` (`direct.base.synthesizer` has no catalog surface) | production `d9cb8af` |

Final results: owner-free **42/42**; focused **468 passed / 1 pre-existing
failed**; broad **2260 passed / 5 pre-existing failed**; virtual suite
**59 passed / 1 pre-existing skip** after the F4 test-only oracle update.

## Oracle adaptations made during integration (not weakened)

- Personality legacy cancel test asserts the newer r6 contract (ACTIVE on
  refused overlay clear).
- Media action-label assertion follows the merged canonical label.
- Web R5 stale-confirm tests assert the merged server refresh (current preview
  + new fingerprint, no order/invoice, explicit re-confirmation).
- JS test contexts provide the web R5 methods they call.
- Prompt registry count pin/§2 updated for `shop.task_event.semantic`
  (122/121/109/43/79).
- Panel free hint references the merged title «Мои активные услуги» while
  keeping owner-free R7's no-payment copy.

## Reviewer findings closed in this follow-up

- **F1:** canonical `source-review/` now contains the full exact
  `candidate.diff` vs `d9cb8af` (product/tests/docs/config, no evidence), exact
  critical-file copies, `IDENTITY.json`, changed files and hashes.
- **F4:** test-only virtual oracle now expects «Начать голосование»; virtual
  suite **59 passed / 1 skipped**, product unchanged.
- **F5:** `source-review/version-schema.log` and
  `version-contract-pytest.txt` contain actual source lines and raw
  version-contract/`test_release_manifest.py` results: `2.58.346`, pin
  `2.58.346`, shop schema `55`, global `63`; only the approved additive
  reservation table/index is added, no new global migration.

## F6 admin visual re-run

- Fixed in owning components (`web/app.js`, `web/index.html`, `web/api/shop.py`):
  logical active-action dedupe/KPI, moderation action+target, avatar vs
  personality label, human financial/duration/scope, free/admin amount.
- Seed links directives to their order id; terminal-order grants are not
  active work.
- Real-backend admin visual: **79/79 Playwright checks**, independent Browser
  Use desktop/mobile; **7 logical rows = KPI 7**, no duplicate order row,
  `Мут/Бан/Запрет медиа · цель @u5005`, `Смена аватара`,
  `Временная личность`, `Оплачено звёздами`, `6 часов`,
  `Чат: Тестовая (isolated executor)`, free/admin `Административный запуск`,
  no horizontal overflow. Evidence: `admin-ui-fix/`.

## Remaining Review / acceptance work

- **F2:** independent runtime verification of personality E1/E2 on the exact
  candidate (cancel/clear, restart/maintenance after triple failure,
  DELIVERED+old marker+lookup failure, expiry+marker+UNAVAILABLE,
  lineage/Writer payload).
- **F3:** final Telegram visual scope (Playwright/Browser Use on the virtual
  viewer for shop/moderation/personality, owner-free CTA, mobile 390/320/844
  and desktop).
- Independent adversarial Review of the frozen candidate.
- Deployment identity/health only after approval.
