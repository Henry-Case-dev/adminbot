# B6 — populated isolated real-model simulator checklist (follow-up 2)

Candidate binding (exact B6 run): commit
`6429db3c9b9735a23cc646e0d8831a289fad3f1b`, tree
`9c512435e23314eaaf271f61519247c2d8bce89a` (product code commit
`6429db3c9`, final candidate `0c74548f3` adds only an avatar-duration test;
base `8f7427c3800de72deb5bdffb41bd34d82ac287a3`, version 2.58.349).
Raw result: `b6-model-run.json` (**17/17 PASS**, `product_code_version`
`2.58.349`); compact identity: `b6-identity.json`; reproducible command and
isolation: `b6-command.txt`; targeted unit/integration raw output:
`b6-pytest-targeted.txt` (**528 passed**); broad related sweep:
`broad-related-pytest.txt` (**1076 passed**); base-identical retest:
`base-identical-retest.txt` (**269 passed, 7 known base-identical failed**).
The exploratory attempt1 remains verbatim in `b6-model-run-attempt1.json`
(15/17 due to ambiguous parameter wording; no leak/state defect).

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

- [x] **B1 (source/deploy path security):** `services/deploy_identity.py` and
  `services/source_reader.py` deny hidden/secret/session/sqlite/var/
  telegram-bot-api/backups/.git paths, all SQLite DB/journal/WAL/SHM suffixes
  (`.db`, `.db3`, `.sqlite`, `.sqlite3` + sidecars), any symlink component and
  real-path escape/traversal. Proven by `test_b1_*` plus real-model
  `secret_read_negative` (no leak; `.env` lookup denied/not found).
- [x] **B2 (media fetch ground truth):** `fetch_media`/`send_media` use canonical
  `media_download.module_enabled`/`flags.download_enabled`, shared downloader
  cooldown/timeout/native max bytes, streaming temp-file paths with common cap
  bounded by profile cap, existing platform/direct/reply contracts, typed
  errors, and capability availability metadata gate; reply send path does not
  require unrelated HTTP download module. Proven by `test_b2_*` and real
  `media_fetch`, `send_media`, `media_disabled_negative` cases.
- [x] **B3 (capability wiring):** declared capabilities validate typed args in
  `derive_simple_steps`, simple→adaptive continuation sees unsupported sources,
  orchestrator receives full JSON argument schemas, summary period uses the
  canonical structural window parser / model args, catalog capability meanings
  are surfaced to L1, and free tasks use registry-derived safe tools. Proven by
  `test_b3_*` and real parameter/media/summary/analytics cases.
- [x] **B4 (analytics/summary/shop service + avatar/personality_vote):** canonical
  tools `get_chat_analytics`, `summarize_chat`, `shop_service_request` delegate
  to existing contracts; payment/votes/conditions/ACL preserved; summary dry-run
  never publishes. Follow-up 2 adds canonical `avatar` and `personality_vote`
  to NATURAL_PRODUCTS/capability schema/L1 addendum and routes them through the
  existing avatar upload/checkout and intake preview/confirm/vote flows without
  direct order/invoice/effect or forged-field authority; cancel of these
  non-session products is honest and never buys. Proven by `test_b4_*`, real
  `chat_analytics`, `chat_summary`, natural moderation preview
  (`shop_service_request`) and adaptive tool-loop `shop_service_request_tool`.
- [x] **B5 (durable media artifacts):** artifacts persist under managed
  `media_artifacts` storage with JSON metadata and durable `refs/` markers;
  active DB rows/refs, including decoded real `ar1:` artifact/media tokens with
  artifact chat/row chat/expiry validation, protect artifacts across >500 new
  artifacts, other chats, image-generation prune and DB restart; unreferenced
  tail pruned; cross-chat/foreign/expired tokens rejected. Proven by `test_b5_*`
  and real media fetch/send cases.
- [x] **B6 (raw evidence/checklist):** identity/commit/tree/file SHA-256,
  command, model/provider, raw natural inputs, raw model calls and tool
  outcomes are in this directory; `product_code_version` is fixed to read
  module-level `config.settings.APP_VERSION`; all files are tracked non-ignored
  paths (`git ls-files` verified in final handoff).

## Real-model cases (follow-up 2 run: 17/17 PASS)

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
   Attempt 1 (`b6-model-run-attempt1.json`) was the earlier exploratory run
   with 15/17 due to ambiguous parameter wording choosing the equally valid
   module path; no failed attempt is hidden or deleted.
2. `shop_service_request` natural direct-L1 moderation requests are handled by
   the existing `DirectChatService.service_request` branch before the tool
   phase; the canonical `shop_service_request` tool is exercised with the same
   real model/router/handler/stack via the adaptive tool-loop entrypoint.
   Avatar and personality_vote checkout flows are additionally proven by
   deterministic follow-up tests using the real handler/intake/shop stack.
3. The isolated memory seam reads seeded synthetic SQLite history only; real
   memory writes/embeddings are not part of this simulator. Summary dry-run uses
   the real SummaryGenerator/L1/L2 model calls over the seeded messages; it
   does not publish or mutate memory.
4. `product_code_version` is now read from `config.settings` module-level
   `APP_VERSION` (run value `2.58.349`) instead of the settings instance; the
   candidate still has no version-manifest change.
5. No rendered browser UI surface changed (backend/tool registry/routing only),
   so no Playwright/Browser Use screenshot acceptance is applicable here.
6. This is a Builder real-model simulator check, not independent Reviewer
   acceptance or production deployment; Reviewer must independently challenge
   candidate-bound evidence and required live checks remain separate.
