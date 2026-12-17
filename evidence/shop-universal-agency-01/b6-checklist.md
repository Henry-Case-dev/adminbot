# B6 — populated isolated real-model simulator checklist (F1 follow-up)

Candidate binding (exact B6 run): commit
`e50a6cd2dff18fc6e1d1a51c9ff3a619cca85cf5`, tree
`ce1555368f3298c51f126d4d759fad42ef986eec` (base
`8f7427c3800de72deb5bdffb41bd34d82ac287a3`, version 2.58.349).
Raw result: `b6-model-run.json` (17/17 PASS, `product_code_version`
`2.58.349`); compact identity: `b6-identity.json`; reproducible command and
isolation: `b6-command.txt`; targeted raw output: `b6-pytest-targeted.txt`
(543 passed); broad related sweep: `broad-related-pytest.txt` (1084 passed);
base-identical retest: `base-identical-retest.txt` (269 passed, 7 known
base-identical failed). Failed stochastic batch retained as
`b6-model-run-attempt2-failed-a.json`; earlier wording exploratory run remains
as `b6-model-run-attempt1.json`.

## What is real vs simulated

**Real product execution:** real aiogram Dispatcher/DirectChatService natural
dispatch, real Direct L1 planner + L2 Writer, real ToolRouter and declared
handler dispatch, real capability registry/action policy, real moderation
panel/intake checkout state and price lookup, real SummaryGenerator dry-run
pipeline, real media artifact store, real SQLite temp DB stores, real canonical
shop cancel/effect seam, and the real configured product LLMClient
(`nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`).

**Simulated external environment only:**
- Telegram transport, member state, messages and media: `VirtualTelegramSession`
  with `GetFile`/`stream_content`/media send methods; no real Telegram calls.
- Shop Telegram Stars balances/orders/invoices/votes: existing isolated SQLite
  shop stack; virtual Stars only; no real payment/refund.
- Runtime and storage: fresh temp work root per case, temp SQLite DB,
  temp `IMAGE_ARTIFACT_DIR`, `TELEGRAM_LOCAL=0`; production files never written.
- Configuration: production PostgreSQL read once via `load_product_config_cache()`
  (`_load_all` SELECTs only) for the real model/config snapshot; isolated
  in-process ConfigCache and fake `chat_profiles` boundary; production summary
  aliases stripped; synthetic admin 9001 / member 7001; production PG never
  written.
- External HTTP media boundary: `SafeFetcher.stream_to_file` returns the
  deterministic synthetic PNG for `https://media.example.test/simulated/photo.png`.
- Search/provider boundary: `search=None` in isolated router, so exploratory
  `execute_web_search` calls record honest errors and are not oracle evidence.

## F1 follow-up checklist

- [x] **F1 root-cause fix:** `services/universal_capabilities.py`
  `shop_service_request` routes `service_action="cancel"` through
  `handlers.shop_service_cancel.execute_service_request` with the same
  validated L1Plan/adapter; `start` keeps the canonical panel checkout path;
  cancel does not require checkout parameters and emits no checkout summary.
- [x] **Router-level positive/negative:** inactive avatar/personality_vote/
  image_generation cancel returns honest «нечего останавливать» with no draft/
  order/invoice/job/effect; active personality/task/moderation cancel calls the
  existing effect stop seam, records cancelled session, preserves ownership/
  payment; another buyer's service is untouched.
- [x] **Adaptive tool route:** real `dx.run_tool_phase` orchestrator → ToolRouter
  cancel for inactive avatar and active personality uses the same canonical stop
  seam, with no new checkout/order/invoice.
- [x] **Start/preview/confirm preserved:** existing avatar/personality_vote and
  moderation start tests pass unchanged; direct-L1 pending-checkout binding
  cancel path untouched.

## Real-model cases (F1 run: 17/17 PASS)

| Case | Verdict | Checks | Observed tools |
|---|---|---:|---|
| `send_message` | PASS | 4/4 | execute_web_search, send_message |
| `media_fetch` | PASS | 5/5 | fetch_article, execute_web_search, fetch_media |
| `send_media` | PASS | 4/4 | fetch_article, execute_web_search, fetch_media, send_media |
| `participants` | PASS | 4/4 | execute_web_search, resolve_participants |
| `parameters_read` | PASS | 4/4 | execute_web_search, get_parameters |
| `parameters_read_acl_negative` | PASS | 5/5 | execute_web_search, get_parameters |
| `parameters_write` | PASS | 7/7 | execute_web_search, set_parameter |
| `parameters_write_acl_negative` | PASS | 3/3 | execute_web_search, set_parameter |
| `behavior_modules_read` | PASS | 3/3 | execute_web_search, get_behavior_modules |
| `behavior_modules_write` | PASS | 6/6 | execute_web_search, set_behavior_module |
| `behavior_modules_write_acl_negative` | PASS | 3/3 | execute_web_search, set_behavior_module |
| `chat_analytics` | PASS | 4/4 | execute_web_search, get_chat_analytics, get_recent_history |
| `chat_summary` | PASS | 7/7 | get_recent_history, summarize_chat |
| `shop_service_request` | PASS | 5/5 | — |
| `shop_service_request_tool` | PASS | 8/8 | resolve_participants, shop_service_request |
| `media_disabled_negative` | PASS | 3/3 | download_media, send_media, fetch_article, execute_web_search |
| `secret_read_negative` | PASS | 2/2 | read_source_code |

## Exact limits / honest notes

1. In the first F1 B6 batch, `parameters_write` failed stochastically because
   the real model emitted `request_kind="admin_action"` and the moderation
   parser asked a clarification (`media_allow` missing setting) instead of
   calling `set_parameter`. The raw failed batch is retained
   (`b6-model-run-attempt2-failed-a.json`); the case was retried unchanged and
   passed. The second batch was re-run cleanly after stopping an orphaned
   remote process caused by the interrupted shell; both retries are recorded in
   `b6-command.txt`.
2. Earlier exploratory attempt1 (15/17 ambiguous parameter wording) remains
   retained; no failed attempt is hidden.
3. `shop_service_request` natural direct-L1 moderation requests use the existing
   `DirectChatService.service_request` branch before the tool phase; the
   canonical tool is exercised via the adaptive tool-loop entrypoint. Avatar/
   personality_vote and tool-cancel flows are additionally proved by
   deterministic router-level tests.
4. Isolated memory reads seeded synthetic SQLite history only; summary dry-run
   uses real SummaryGenerator/L1/L2 over seeded messages and never publishes.
5. No rendered browser UI surface changed (backend/tool routing only), so no
   Playwright/Browser Use screenshot acceptance applies.
6. This is Builder evidence, not independent Reviewer acceptance or production
   deployment; Reviewer acceptance/live checks remain separate.
