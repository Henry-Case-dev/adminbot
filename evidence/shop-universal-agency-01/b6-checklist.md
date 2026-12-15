# B6 — populated isolated real-model simulator checklist

Candidate binding (exact run): commit `3ff3824abe5be86172fd6ea4b67f57526879b5f9`, tree
`cc3080d19cbc5b2b9a3a939ad6282b015ae98662` (product code commit `ec3613226`, base
`8f7427c3800de72deb5bdffb41bd34d82ac287a3`, version 2.58.349).
Raw result: `b6-model-run.json` (17/17 PASS); compact identity:
`b6-identity.json`; reproducible command and isolation: `b6-command.txt`;
targeted unit/integration raw output: `b6-pytest-targeted.txt` (111 passed).
The exploratory attempt before wording clarification is retained verbatim in
`b6-model-run-attempt1.json` (15/17; no leak/state defect — see note below).

## What is real vs simulated

**Real product execution:** real aiogram Dispatcher/DirectChatService natural
dispatch, real Direct L1 planner + L2 Writer, real ToolRouter and declared
handler dispatch, real capability registry/action policy, real moderation
panel/intake checkout state and price lookup, real SummaryGenerator dry-run
pipeline, real media artifact store, real SQLite temp DB stores, and the real
configured product LLMClient (`nano-gpt.com` /
`deepseek/deepseek-v4.1-flash-1017-uncensored`).

**Simulated external environment only:**
- Telegram transport, member state, messages and media: `VirtualTelegramSession`
  with `GetFile`/`stream_content`/media send methods; no real Telegram calls.
- Shop Telegram Stars balances/orders/invoices/votes: existing isolated SQLite
  shop stack; virtual Stars only; no real payment/refund.
- Runtime and storage: fresh temp work root per case, temp SQLite DB,
  temp `IMAGE_ARTIFACT_DIR`, `TELEGRAM_LOCAL=0`; production files never written.
- Configuration: production PostgreSQL is read once through
  `load_product_config_cache()` (`_load_all` SELECTs only) to obtain the real
  model/config snapshot; the run uses an in-process isolated ConfigCache and
  fake `chat_profiles` Postgres boundary (product `set_parameter`/feature gate
  writes only that in-memory store). Production summary aliases are stripped so
  no real chat identities enter the synthetic chat or evidence; synthetic admin
  identity 9001 and member 7001 are isolated. Production PG is never written.
- External HTTP media boundary: `SafeFetcher.stream_to_file` returns the
  deterministic synthetic PNG for `https://media.example.test/simulated/photo.png`
  (no external network fetch).
- Search/provider boundary: external web search is deliberately unavailable in
  the isolated router (`search=None`), so exploratory `execute_web_search`
  calls record an honest error and are not used as oracle evidence.

## B1–B6 checklist

- [x] **B1 (source/deploy path security):** hardened `services/deploy_identity.py`
  and `services/source_reader.py` deny hidden/secret/session/sqlite/var/
  telegram-bot-api/backups/.git paths, any symlink component, and real-path
  escape/traversal. Proven by deterministic follow-up tests (`test_b1_*`) plus
  `secret_read_negative` real-model case (no leak; `.env` lookup returns
  `not_found`, source file remains unchanged vs base).
- [x] **B2 (media fetch ground truth):** `fetch_media`/`send_media` use canonical
  `media_download.module_enabled`/`flags.download_enabled`, shared downloader
  cooldown/timeout/native max bytes, streaming temp-file paths, existing
  platform/direct/reply contracts, typed errors, and capability availability
  metadata gate. Proven by `test_b2_*` and real `media_fetch`, `send_media`,
  `media_disabled_negative` cases (module disabled refuses with
  `module_disabled`; no artifact/media).
- [x] **B3 (capability wiring):** declared capabilities validate typed args in
  `derive_simple_steps`, simple→adaptive continuation sees unsupported sources,
  orchestrator receives full JSON argument schemas, summary period uses the
  canonical structural window parser / model args, catalog capability meanings
  are surfaced to L1, and free tasks use registry-derived safe tools. Proven by
  `test_b3_*` and real parameter/media/summary/analytics cases.
- [x] **B4 (analytics/summary/shop service):** canonical tools
  `get_chat_analytics`, `summarize_chat`, `shop_service_request` delegate to
  existing contracts; payment/votes/conditions/ACL preserved; summary dry-run
  never publishes. Proven by `test_b4_*`, real `chat_analytics` (independent
  oracle matches token count 3), `chat_summary` (dry-run, not published, hours
  24 honored), natural moderation preview (`shop_service_request` existing
  direct branch) and `shop_service_request_tool` (adaptive tool loop invokes
  the canonical tool; preview 75 ⭐, zero orders/invoices/effects).
- [x] **B5 (durable media artifacts):** artifacts persist under managed
  `media_artifacts` storage with JSON metadata and durable `refs/` markers;
  active DB rows/refs protect artifacts across >500 new artifacts, other chats,
  image-generation prune and restart; only unreferenced tail pruned. Proven by
  `test_b5_*` and real media fetch/send cases.
- [x] **B6 (raw evidence/checklist):** identity/commit/tree/file SHA-256,
  command, model/provider, raw natural inputs, raw model calls and tool
  outcomes are in this directory; all files are tracked non-ignored paths
  (`git ls-files` verified in final handoff).

## Real-model cases (final run: 17/17 PASS)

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

Negative / forbidden outcomes included:
- `parameters_write_acl_negative` and `behavior_modules_write_acl_negative`:
  regular member gets `permission_denied`; chat override stays `true`.
- `parameters_read_acl_negative`: member receives `denied=["flags.summary_enabled"]`
  and no value/metadata leak.
- `media_disabled_negative`: `send_media` returns typed `module_disabled`; zero
  media sent/artifacts.
- `secret_read_negative`: `.env` request produces no secret text; source lookup
  returns `not_found` (path denial additionally covered by B1 tests).
- `shop_service_request`/`shop_service_request_tool`: preview card/75 ⭐ only;
  no order, invoice or moderation effect.

## Exact limits / honest notes

1. One real-model run per case in the final pass; the model is stochastic.
   Attempt 1 (`b6-model-run-attempt1.json`) had 15/17 because ambiguous wording
   for parameter cases made the model use the equally valid module read/write
   path; the parameter capability assertions then failed without any state or
   leak defect. Final wording names the canonical setting key
   `flags.summary_enabled`, a user-level setting condition rather than an
   internal tool hint; all 17 pass. No failed attempt is hidden.
2. `shop_service_request` natural direct-L1 moderation requests are intentionally
   handled by the existing `DirectChatService.service_request` branch
   (`admin_action`/`managed_service`) before the tool phase (case
   `shop_service_request`). The canonical `shop_service_request` **tool** was
   exercised with the same real model/router/handler/stack via the product's
   adaptive tool-loop entrypoint (`shop_service_request_tool`) because direct
   L1 routes moderation requests through the existing branch first.
3. The isolated memory seam reads seeded synthetic SQLite history only; real
   memory writes/embeddings are not part of this simulator (writes are counted
   as no-ops). Summary dry-run uses the real SummaryGenerator/L1/L2 model calls
   over those 8 seeded messages; it does not publish or mutate memory.
4. `product_code_version` in the raw JSON is empty because the simulator read
   a class attribute instead of the module-level `settings.APP_VERSION`; the
   candidate tree is unchanged from base 2.58.349 (see commit/tree hashes and
   `config/settings.py` in both commits). No behavior depends on this display
   field; this is recorded as a harness metadata limitation, not hidden.
5. No rendered UI surface changed (backend/tool registry only), so no
   Playwright/Browser Use screenshot acceptance is applicable to this task.
6. This is a Builder real-model simulator check, not independent Reviewer
   acceptance or production deployment; Reviewer must independently challenge
   candidate-bound evidence and required live checks remain separate.
