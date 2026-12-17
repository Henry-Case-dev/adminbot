# TESTS — SHOP-UX-COPY-CORRECTION-01

## Python (candidate bc652da56a21a8057b86640807d076b7e4e4c6cd)
```
/scratch/oc-abvenv312/bin/python -m pytest -q tests/test_shop*.py tests/test_commercial_path*.py tests/test_owner_free*.py
```
Result: `2411 passed, 2 failed` (only pre-existing baseline failures
`test_d_owner_bypass_waives_payment_not_vote_or_checks` and
`test_k_execution_error_after_approval_refunds_and_never_claims_applied`,
reproduced on base 864e7a2bd).

Focused new contract file:
`tests/test_shop_ux_copy_correction_01.py` — 8 passed.
`tests/test_shop_avatar_effect.py`, `tests/test_shop_moderation_intake.py`,
`tests/test_shop_ux_overhaul_01.py`, `tests/test_shop_panel.py` — passed.

## JS
`node` over `tests/js/shop*.js`, `moderation_preview_selector_test.js`,
`lp_final_ui_copy_356_test.js`, and `node --check web/app.js` — all passed.

## Rendered simulator / viewer
```
ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python evidence/shop-ux-copy-correction-2.58.357/scripts/telegram_shop_copy_sim.py
/home/node/.venvs/adminbot/bin/python evidence/shop-ux-copy-correction-2.58.357/scripts/playwright_viewer_checks.py
```
Result: simulator `PASS` (7 runs, 41 checks, 0 failed, candidate bc652da56a21a8057b86640807d076b7e4e4c6cd clean);
viewer `150 passed, 0 failed`, 14 screenshots.
