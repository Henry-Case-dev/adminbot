# SHOP-INTERFACE-LIFECYCLE-01 rev14 evidence

Base rejected candidate: `63244f0c6ca4a2d0c7d15a9b87d2b9bef45d0501`.

## RED on 63244f0c

Detached worktree at the rejected candidate; the rev14 regression module and
the Node JS harness were copied in (no source edits):

- `red-base-63244f0c.txt` — `8 failed, 1 passed`:
  duplicate exact duration, idle TTL during wait, cancel durable intake,
  owner actual price, recovered warning deadline, forum topic key, JS
  scope/origin/epoch, JS dirty guards. The concurrent SQLite CAS test passed
  on the base too (it is an added guard, not a base defect).

The detached worktree was removed after preserving the log.

## GREEN on the candidate

- `green-rev14.txt` — `9 passed` (7 handler/store regressions + 2 JS tests).
- `green-affected-suite.txt` — `339 passed` across rev14/rev8, window
  lifecycle/cleanup/done-retry, approved cancel/history/race, natural
  purchase, intake, shop web and owner-free tests.
- `green-all-shop.txt` — `1457 passed` for `tests/test_shop*.py`.

Commands use the project venv:

```powershell
& C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest -q <files>
node --check web/app.js
```

## Residual gaps

- No live Telegram/Stars/deploy or rendered Playwright/Browser Use pass was
  performed (outside this assignment). The admin Vue block is exercised by the
  Node harness and the server contract by FastAPI tests.
- `tests/test_cfg03_param_audit.py` / `tests/test_param_catalog.py` keep the
  same 5 base-identical pinned-count failures (756 vs 703); this change does
  not touch the registry.
