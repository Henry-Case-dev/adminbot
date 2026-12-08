# SHOP-INTERFACE-LIFECYCLE-01 rev20 evidence

Base re-review candidate: `202ddd16dd58083b8d840c504cd10c51c2c5a393`.

## RED on 202ddd16d

Detached worktree at the candidate; only the new rev20 regression module was
copied in:

- `red-base-202ddd16d.txt` — `4 failed`:
  intake moderation duplicate exact, intake personality duplicate exact,
  handler `ifd` tier-id carry, forum-topic session resend thread.

The worktree was removed after preserving the log.

## GREEN

- `green-rev20.txt` — `4 passed` (`tests/test_shop_interface_lifecycle_rev20.py`).
- `green-affected-suite.txt` — `313 passed` across rev20/rev14/rev8, window
  lifecycle/cleanup/done-retry, cancel/history/race, natural purchase, intake
  and shop web.
- `green-all-shop.txt` — `1461 passed` for `tests/test_shop*.py`.
- Commands: project venv pytest, `node --check web/app.js`, `py_compile`,
  `git diff --check`.

## Residual gaps

- `tests/test_cfg03_param_audit.py` / `tests/test_param_catalog.py` keep the
  same 5 base-identical pinned-count failures (756 vs 703).
- No live Telegram/Stars/deploy or rendered Playwright/Browser Use pass was
  performed (outside this assignment).
- Reviewer copy observations (quorum wording in intake `_decision_line`,
  owner-privilege strings in shop panel) remain deferred to the UX-copy task as
  assigned; this fix does not broaden into that surface.
