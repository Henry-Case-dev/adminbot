# SHOP-INTERFACE-LIFECYCLE-01 rev50 evidence

Deployed base: `d34ffa56c3077e9ddb35a00ffb0110f4ecc86b27` (clean merge of the
deployed release; it contains the approved rev37 `defe2fae00966eacf833477dd115d794c6dca22c`).
No state/router/current-state files were changed in this rev.

## Defect

`services/shop_panel.py::status_text` special-cased `AUTHORIZED_UNPAID` +
`FinancialState.ADMIN_BYPASS` as `"Бесплатный запуск владельца"`. That

- mislabeled every verified global admin as the owner, and
- replaced the real lifecycle status at the authorization stage, while the
  same text flowed into `purchases_text` and `order_card_view`.

`order_price_text` already renders the real price (`Бесплатно`), so status and
price were conflated only by this branch.

## Fix

`status_text` now treats a free/admin authorization as the lifecycle state
`"Бесплатный запуск"` for any identity. Queued/authorized/pending/executing/
completed/cancelled/failed stages keep their existing real wording; the actual
price stays `Бесплатно` via `order_price_text` in the purchases list. No role
branch, no new mechanism, no routing change.

## RED on `d34ffa56`

`red-base-d34ffa56.txt` — `3 failed, 2 passed`:

- `test_admin_bypass_stages_show_real_status_not_owner_label` — the
  authorization view still said `Бесплатный запуск владельца`;
- `test_owner_and_global_admin_bypass_render_identically` — the owner/global
  admin views differed only by the role label;
- `test_admin_free_run_is_shown_as_free_without_revenue` — same stale label on
  the real panel-confirm card;
- the pending (`AWAITING_PAYMENT`) stage and the existing generic status
  wording already passed, as expected.

## GREEN

- `green-focused-rev50.txt` — `5 passed`:
  `test_shop_admin_free_status_rev50.py` (3) plus the real panel-confirm
  regression and the existing status-wording contract.
- `green-all-shop-rev50.txt` — `1490 passed` for `tests/test_shop*.py`
  (exit 0).
- `static-checks-rev50.txt` — `node --check web/app.js`, `py_compile` and
  `git diff --check` pass.

## Regressions added

`tests/test_shop_admin_free_status_rev50.py` uses real `OrderService` orders and
real panel views:

- pending/awaiting-payment admin quote → `Ожидаю оплату` + `Бесплатно`;
- authorized → `Бесплатный запуск`, not an applied state;
- executing → `Выполняю поручение`;
- delivered → `Действует до …` (or completed at wall clock in the list);
- failed → `Не получилось. Звёзды не списаны`;
- cancelled → `Отменено`;
- owner and another verified global admin render identically;
- `purchases_text` and `order_card_view` never contain the role label and keep
  the price separate.

## Residual

- No production/SSH/Telegram/Stars/deploy/push/version change here.
- The private-DM rendered retest is a post-delivery acceptance step; this rev
  preserves the existing DM routing and proves the rendered content in tests.
