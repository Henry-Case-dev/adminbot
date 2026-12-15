# SHOP-UNIVERSAL-SCOPE-01 — F1 follow-up Builder evidence

Builder-bound logs for the F1 fix (task-scope parameter group write control and
truthful effective state for all-global-only and mixed groups) plus the
deferred `behavior` directive revocation regression.

- Task: `SHOP-UNIVERSAL-SCOPE-01`
- Branch: `feat/shop-universal-scope-2026-12-15`
- Base commit: `41ba8bf45505bf72ac6a542a345acabc47e50c5d`
- Product candidate commit: `91b0a412ed3d2770dcc5226f8896b3d53ada78e5`
- Product candidate tree: `d8d883d955033ed4153df6a83dd0cf3512bd0d47`
- Executed head: `91b0a412ed3d2770dcc5226f8896b3d53ada78e5` (this evidence
  commit only adds logs under `evidence/shop-universal-scope-01-followup/`)

## What changed

- `services/task_scope.py`: chat-scope item/group parameter write grants apply
  only to parameters that are `per_chat` and not `global_only`; global-only
  members stay denied with `not_per_chat`. Global-scope resolution/write
  decisions evaluate only the global policy layer. Parameter groups expose
  `chat_write_available`, `chat_write_mixed`, `chat_write_locked_count` without
  redefining base `available_write`.
- `services/universal_capabilities.py`: `_write_parameter_core` passes the
  explicit target scope so a chat override cannot authorize a global write.
- `web/app.js`, `web/index.html`: all-global-only group write select is
  disabled with a visible explanation in chat scope; mixed groups remain
  grantable for their per-chat subset with a truthful note; global scope keeps
  the existing control.
- `tests/test_shop_universal_scope_01.py`: regressions for `models_main` and
  `memory_random` effective state, actual `set_parameter` chat allow/deny,
  global-admin owner no-leak into global scope, global policy preservation,
  reset/inheritance, admin API save/reopen truthfulness, and deferred
  `behavior` directive revocation.
- `tests/js/shop_task_scope_ui_test.js`: JS/markup regressions for group write
  availability/value/note across all-global-only, mixed, all-per-chat and
  global-scope views.

## Checks

- `checks/scope-new-pytest.txt` — `tests/test_shop_universal_scope_01.py`:
  16 passed, 0 failed.
- `checks/targeted-pytest.txt` — scope + shop web/UI/price/owner-free +
  managed directives: 181 passed, 0 failed.
- `checks/all-shop-pytest.txt` — `tests/test_shop*.py` plus managed directives
  full-sequence and policy default-deny suites: 2244 passed, 0 failed.
- `checks/js-tests.txt` — all shop JS tests + duplicate-key guard: all rc=0.
- `checks/compileall.txt` — touched Python modules: rc=0.
- `checks/js-syntax.txt` — `node --check web/app.js`: rc=0.

## Gaps

- No version bump, deployment, workflow DB mutation or `AGENTS.md` edit.
- Existing visual evidence package `evidence/shop-universal-scope-01/` was not
  modified and remains bound to its earlier candidate; this follow-up does not
  claim visual PASS. Independent Reviewer and non-author visual executor must
  recheck the final candidate per workflow.
- No live Telegram/Stars payment or paid provider calls.
- Full repository-wide pytest was not run; all-shop plus related directive
  suites were run.
