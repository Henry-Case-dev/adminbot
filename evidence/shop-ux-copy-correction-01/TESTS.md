# TESTS — SHOP-UX-COPY-CORRECTION-01

## Python (candidate ba6bd2028)
```
/scratch/oc-abvenv312/bin/python -m pytest -q tests/test_shop*.py tests/test_commercial_path*.py tests/test_owner_free*.py
```
Result: `2407 passed, 2 failed` (only pre-existing baseline failures
`test_d_owner_bypass_waives_payment_not_vote_or_checks` and
`test_k_execution_error_after_approval_refunds_and_never_claims_applied`,
reproduced on base 864e7a2bd).

Focused new contract file:
`tests/test_shop_ux_copy_correction_01.py` — 4 passed.
`tests/test_shop_target_provenance_2026_12_12.py` — 12 passed.
`tests/test_shop_dynamic_panel.py`, `tests/test_shop_panel.py` — passed.

## JS
`node` over `tests/js/shop*.js`, `moderation_preview_selector_test.js`,
`lp_final_ui_copy_356_test.js`, and `node --check web/app.js` — all passed.

## Rendered simulator / viewer
```
ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python evidence/shop-ux-copy-correction-01/scripts/telegram_shop_copy_sim.py
/home/node/.venvs/adminbot/bin/python evidence/shop-ux-copy-correction-01/scripts/playwright_viewer_checks.py
```
Result: simulator `PASS` (5 runs, 36 checks, 0 failed, candidate ba6bd2028 clean);
viewer `106 passed, 0 failed`, 10 screenshots.
