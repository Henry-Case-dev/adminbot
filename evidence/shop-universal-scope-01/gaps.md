# Gaps / limits — SHOP-UNIVERSAL-SCOPE-01

- Builder produced candidate-bound deterministic tests and local rendered
  Playwright evidence on product candidate
  `c18f0dfeba44068a6288f669b4a5ebe53aefbffe`
  (tree `e4d1e2477099a955b5e4cecfdac10672d714744f`).
- Independent Reviewer approval and independent Browser Use rendered checks are
  not performed in this Builder run; they remain required by workflow and are
  performed read-only through an authorized non-authoring executor.
- Local stand is clearly labelled local/isolated: real FastAPI app,
  templates, `app.js`/`app.css`, shop routers, `ShopPaymentService`,
  `OrderService`, SQLite stores; Telegram upload/API, Stars, external
  `chat_params`, L1-intent model and global `bot_settings` storage are
  simulated at the boundary. Not an official Telegram client.
- No live Telegram/Stars payment, real production deployment, version bump,
  workflow DB edit or AGENTS edit was made. No paid provider/API calls.
- Playwright console contains 15 unrelated 503 errors from isolated admin boot
  endpoints; `page_errors` is empty and all shop scope API flows returned
  expected 200/403/422 responses.
- No database migration is required: scope policy lives in existing
  `bot_settings` / `chat_params.overrides` JSON documents.
- Full project pytest suite was not run; targeted related suites 724 passed,
  new scope tests 14 passed, JS shop/JS syntax/compileall all green; zero
  base-identical failures.
- Concurrent ownership: another Builder owns media/event files. This change
  did not edit those paths; narrow task-scope hooks in
  `services/managed_directives.py` (lines 1131–1142, 4747–4778, 5190–5205,
  5234–5239, 5246–5269, 5574–5579) and
  `services/shop_task_plan.py` (lines 1473–1483) need Orchestrator merge
  coordination if those files change concurrently.
- No workflow task state was marked by Builder.
