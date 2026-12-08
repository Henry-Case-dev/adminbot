# SHOP-INTERFACE-LIFECYCLE-01 rev8 evidence

Candidate base: `727ef48c12075381118148b4f94bc50faf2d1bf9`
(production 2.58.333 cancel/order candidate).

## RED on base (727ef48c)

Base worktree detached at the exact base; disposable probe asserted the new
owner behaviours through the public handler/store:

- `PANEL_WINDOW_TTL` was 30 minutes (expected 2 minutes).
- `nearest_finite_tier` did not exist (ImportError).
- a requested 1h term with only 30m/2h tiers entered `awaiting_duration`
  (expected explicit `awaiting_tier` warning with nearest real term).

Logs:

- `red-base-727ef48c.txt` — `3 failed` probe output.
- `red-candidate-tests-base.txt` — the candidate test module fails collection
  on base because the new public helper/stage contracts are absent.

The RED worktree was removed after preserving these logs; no base files were
changed.

## GREEN on the candidate

- `green-rev8.txt` — `13 passed` (`tests/test_shop_interface_lifecycle_rev8.py`).
- `green-affected-suite.txt` — `301 passed` across the new rev8 tests, window
  lifecycle/cleanup/done-retry, natural purchase, moderation intake, shop web,
  and approved cancel/history/race tests.
- `green-all-shop.txt` — `1447 passed` for `tests/test_shop*.py`.

Command (Windows, project venv):

```powershell
& C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest -q <files>
```

## Residual gap

No live Telegram/Stars/deploy or rendered Playwright/Browser Use admin run was
performed (explicitly outside this assignment). The new admin endpoint and the
Vue block are covered by the shop web contract test and JS syntax check; a
live desktop/mobile rendered UI pass remains for Reviewer/DevOps acceptance.

## Pre-existing failures (base-identical, not caused by this change)

`tests/test_cfg03_param_audit.py` and `tests/test_param_catalog.py` have 5
pinned-count/audit failures on the base commit as well (`REGISTRY` 756 vs
pinned 703; registry left byte-identical by this change). They are unrelated
to the shop interface lifecycle and were not altered.
