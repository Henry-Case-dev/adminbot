# TESTS — Shop release 2.58.361

## Python (candidate b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df)
```
/scratch/oc-abvenv312/bin/python -m pytest -q tests/test_shop*.py tests/test_commercial_path*.py tests/test_owner_free*.py
```
Result: `2432 passed, 3 failed` — 2 baseline failures reproduced on base `864e7a2bd`
(`test_commercial_path_law13_e2e.py::test_d_owner_bypass_waives_payment_not_vote_or_checks`,
`::test_k_execution_error_after_approval_refunds_and_never_claims_applied`) and
1 pre-existing production-2.58.360 failure (`test_shop_pending_input_plain_2026_12_12.py::test_edit_stage_plain_correction_keeps_the_same_checkout`;
caused by 2.58.359 structured-plan path, not Shop).

Targeted new/integration contracts:
- `tests/test_shop_config_simplification_359.py`
- `tests/test_shop_ux_copy_correction_01.py` (8 tests)
- `tests/test_shop_calendar_reverse_consumer.py` (reverse auction price preserved)
- `tests/test_shop_avatar_effect.py`, `tests/test_shop_moderation_intake.py`, `tests/test_shop_ux_overhaul_01.py`, `tests/test_shop_panel.py`, `tests/test_shop_dynamic_panel.py`

## JS
`node` over `tests/js/shop*.js`, `moderation_preview_selector_test.js`,
`lp_final_ui_copy_356_test.js`; `node --check web/app.js` — passed.

## Combined rendered evidence (clean candidate)
```
ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python evidence/shop-release-2.58.361/scripts/telegram_shop_copy_sim.py
/home/node/.venvs/adminbot/bin/python evidence/shop-release-2.58.361/scripts/playwright_viewer_checks.py
ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python evidence/shop-release-2.58.361/scripts/telegram_free_sim.py
# web: stand.py --worktree <clean candidate> --root <tmp> --port 48043
STAND_URL=http://127.0.0.1:48043 STAND_META=<tmp>/meta.json /home/node/.venvs/adminbot/bin/python evidence/shop-release-2.58.361/scripts/playwright_checks.py
```
Results: Telegram copy simulator 7 runs/41 checks PASS; viewer 150 passed/0 failed,
14 screenshots; Telegram free sim 15 checks PASS; web Playwright 64 checks PASS,
0 page/console errors. All recorded candidate `b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df` dirty false
(copy/free) or same clean candidate checkout, on desktop/mobile.
