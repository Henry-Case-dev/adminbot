# SHOP-UNIVERSAL-AGENCY-01 — Builder follow-up 2 handoff

- Base: `8f7427c3800de72deb5bdffb41bd34d82ac287a3` (2.58.349)
- Branch: `feat/shop-universal-agency-2026-12-15`
- Product code commit: `6429db3c9b9735a23cc646e0d8831a289fad3f1b`
- Final candidate commit: `0c74548f3be953340df2a59242e860daf008a5e4`
  (test-only avatar-duration test after the exact B6 product-code run; product
  files are byte-identical to `6429db3c9`)
- Exact B6 run candidate/tree: `6429db3c9b9735a23cc646e0d8831a289fad3f1b` /
  `9c512435e23314eaaf271f61519247c2d8bce89a`
- Scope: second Builder follow-up resolving independent Reviewer blockers
  B1/Journals, B5/`ar1:` durable refs and B4/avatar+personality_vote, plus
  optional B2/B6 improvements. No workflow DB, version manifest, production or
  deployment changes.

## Follow-up 2 fixes

- **B1 — SQLite sidecar denial.** `services/deploy_identity.py` now denies all
  SQLite DB variants `.db`, `.db3`, `.sqlite`, `.sqlite3` with any `-journal`,
  `-wal` or `-shm` sidecar via one suffix pattern; `services/source_reader.py`
  shares the same `path_is_denied`. Negative tests cover exact journal/DB3
  names plus symlink/traversal protections and allowed docs/source reads.
- **B5 — real durable `ar1:` refs.** `services/media_artifacts.py` scans active
  DB rows and decodes actual `ar1:<base64url>` artifact/media tokens, checking
  ref kind/id, artifact chat metadata, row chat scope (when present) and token
  expiry, while keeping a chat-scoped bare-id fallback. Real token references in
  active `action_directives`, `task_jobs` and `obligation_effects` rows survive
  >500 newer artifacts, other chats, DB close/reopen restart and a far-future
  prune with `keep=0`; foreign-chat, cross-chat-scoped and expired tokens are
  rejected; terminal rows release protection and artifacts are cleaned.
- **B4 — avatar and personality_vote shop services.** Canonical
  `shop_catalog.NATURAL_PRODUCTS` and `shop_service_request` schema enum now
  include `avatar` and `personality_vote`; L1 context addendum documents both
  (sealed factory prompt bytes unchanged); `handlers/shop_panel.py` routes
  natural avatar requests to the existing `awaiting_image` upload/preview flow
  (including duration/tier continuation still requiring an image) and routes
  personality_vote through the existing intake preview/confirmation/vote path.
  The capability handler only opens the canonical checkout draft: no order,
  invoice, vote or effect before explicit confirmation; forged price/chat/user
  values are ignored; server catalog/payment/vote/ACL remain authoritative.
  Cancel plans for these non-session products are accepted and answer honestly
  without buying. Existing tests expecting `avatar` as an unknown id were
  updated to a genuinely unknown id.
- **B2 optional hardening.** SafeFetcher URL streaming now receives the common
  download cap bounded by the canonical profile cap and verifies streamed size;
  `send_media(source=reply)` no longer requires the HTTP download module for
  the explicit Telegram reply path.
- **B6 evidence.** Simulator reads module-level `config.settings.APP_VERSION`
  (`product_code_version` now `2.58.349`) and hashes the changed shop/prompt/
  handler modules in candidate binding. Real-model run repeated on the updated
  candidate: **17/17 PASS** with real configured model
  (`deepseek/deepseek-v4.1-flash-1017-uncensored` via `nano-gpt.com`) in the
  isolated populated virtual chat; raw results in `b6-model-run.json`.

## Verification (exact results)

- Updated targeted suite (16 files, incl. follow-up, original contract, shop
  panel/intake/cancel/natural-purchase, avatar tier, prompt audit/migrations,
  source reader, simulator harness): **528 passed**
  (`b6-pytest-targeted.txt`).
- Broad related sweep (30 files across shop/avatar/moderation/media/direct/
  prompt/simulator contracts): **1076 passed** (`broad-related-pytest.txt`).
- Extra related suite retest (prompt/checkup/tool schemas/loops): **269 passed,
  7 failed**; all 7 are the previously recorded base-identical failures
  (`no_progress` call-count pins, checkup telemetry fake signature, catalog
  count 761 vs 703) — raw log `base-identical-retest.txt`; no candidate-only
  failures.
- Fixed a discovered candidate-only stale tool-order pin in
  `tests/test_native_media_tools_round1024.py` (it listed 8 new tools and
  omitted the 3 tools added by the first follow-up's B4: analytics, summary,
  shop request); now included in the passing broad sweep.
- Real-model B6 simulator: **17/17 PASS**, raw `b6-model-run.json`, compact
  identity `b6-identity.json`, command/isolation `b6-command.txt`, checklist
  `b6-checklist.md`. Previous exploratory 15/17 wording run retained as
  `b6-model-run-attempt1.json`; prior candidate run is preserved in Git history.
- No rendered browser/UI surface changed (canonical Telegram views/texts were
  reused; only backend capability routing, schema and model-context addendum
  changed), so no screenshot acceptance applies.

## Honest gaps / coordination

- No live Telegram E2E, real Stars payment or production deployment was run by
  Builder; B6 uses the real product handlers/router/stores/LLM with virtual
  Telegram/Stars/HTTP media boundaries. Independent Reviewer live acceptance
  remains separate.
- The follow-up does not change version manifests, workflows DB, README
  narrative or production; none were required by these blocker fixes.
