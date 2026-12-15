# SHOP-UNIVERSAL-AGENCY-01 — Builder handoff (review blockers B1–B6)

- Base: `8f7427c3800de72deb5bdffb41bd34d82ac287a3` (deployed 2.58.349)
- Branch: `feat/shop-universal-agency-2026-12-15`
- Product code commit: `ec36132262131eca8434040f20d4275edb7abb3d`
- Candidate commit (exact B6 run): `3ff3824abe5be86172fd6ea4b67f57526879b5f9`
  (tree `cc3080d19cbc5b2b9a3a939ad6282b015ae98662`)
- Scope: canonical capability declarations/auto-registration, universal Action
  Router tools, composition/partial/error contracts, chat-scoped durable media
  artifacts, safe source read exposure, parameter/behavior-module contracts,
  and all six independent Reviewer blockers B1–B6.
- Untouched per coordination: `services/direct_chat_service.py`,
  `handlers/shop_panel.py`, workflow DB, version manifests, production.

## B1–B6 fixes

- **B1 — SourceReader/deploy path security.** `services/deploy_identity.py`
  and `services/source_reader.py` deny hidden/credential/runtime directories,
  `.session*`, `.sqlite*`, `.db*`, `var`, `telegram-bot-api`, backups/.git and
  symlink/traversal components; `_local_target` re-checks normalized and real
  resolved containment inside the snapshot root.
- **B2 — media fetch/send ground truth.** `fetch_media`/`send_media` use the
  canonical `media_download.module_enabled` (`flags.download_enabled`) gate,
  shared download-cooldown/timeout/Telegram native max bytes, streaming temp
  files (no whole-file in memory), platform/direct/reply contracts, typed
  errors, and capability availability metadata; disabled gate returns
  `capability_disabled`/`module_disabled` without artifacts.
- **B3 — declared capability wiring.** `direct_l1` parses optional
  `capability_arguments`; `direct_execution` validates typed arguments against
  canonical schemas, supports declared capabilities (including media bind and
  summary canonical period parsing) and continues simple→adaptive on
  unsupported sources; orchestrator receives full JSON schemas and catalog
  capability meanings reach L1 context; `free_tasks` derives safe tools from
  the canonical registry. New capabilities exposed: `send_message`, `send_media`,
  `fetch_media`, `resolve_participants`, `get_parameters`, `set_parameter`,
  `get_behavior_modules`, `set_behavior_module` (28→31 total tools with B4).
- **B4 — analytics/summary/shop service tools.** Added `get_chat_analytics`,
  `summarize_chat` (real dry-run summary, no publication/memory write) and
  `shop_service_request` (delegates to existing panel/intake checkout; forged
  price/chat ids ignored; no direct order/invoice/grant/effect), with policy
  `AUTH_SERVICE_REQUEST`; read-only summary/analytics and negatives preserved.
- **B5 — durable media artifacts.** `services/media_artifacts.py` persists
  bytes under managed `image_generation.artifact_dir()/media_artifacts`, JSON
  metadata sidecars, durable `refs/` markers and active DB row scanning across
  directives/jobs/orders/effects; survives >500 new artifacts, other chats,
  image-generation prune and restart; only unreferenced tail is pruned;
  chat-scope isolation retained.
- **B6 — raw evidence + real-model simulator.** `scripts/run_universal_agency_semantic.py`
  runs the populated virtual chat with the real configured product model in
  isolated temp SQLite/runtime with simulated Telegram/Stars/HTTP media and
  read-only product config snapshot. Raw identity/SHA, command, pytest log,
  checklist and 17/17-case real-model result are recorded under this directory:
  `b6-model-run.json`, `b6-identity.json`, `b6-command.txt`, `b6-checklist.md`,
  `b6-pytest-targeted.txt` (with `b6-model-run-attempt1.json` retained as the
  exploratory 15/17 wording run). Exact limits and the separate adaptive
  tool-loop entrypoint for `shop_service_request_tool` are documented in
  `b6-checklist.md`.

## Verification

- Follow-up contract suite `tests/test_shop_universal_agency_01_followup.py`
  plus original contract suite: **50 passed** (36 + 14). Combined targeted
  suites including Direct L1/orchestrator, simulator harness, prompt audit and
  virtual Telegram state: **111 passed** (`b6-pytest-targeted.txt`).
- Real-model B6 simulator: **17/17 PASS**, including all 11 new capabilities,
  independent natural formulations, ACL negatives (`parameters_write`,
  `behavior_modules_write`, `parameters_read`), media-disabled negative and
  secret-read negative. Raw run candidate `3ff3824ab` / tree
  `cc3080d19cbc`; model `deepseek/deepseek-v4.1-flash-1017-uncensored` via
  `nano-gpt.com`; no fake model output; no production PG/Telegram/Stars effect.
- Broader targeted suite (17 related files): **622 passed, 4 failed**; all 4
  are in `base-identical-failures.txt` (existing base `no_progress` and
  parameter/catalog count pins). Existing base-identical failures remain as
  recorded; additional unchanged base files back the `test_checkup_contract`
  telemetry and `mca17c` route-pin failures (hash proof appended below).
- Exact deployed candidate was NOT deployed (Builder handoff; no production
  changes). No rendered UI surface changed (backend/tooling only), so no
  screenshot acceptance is applicable here.

## Honest gaps / coordination

- No live Telegram E2E, real Stars payment or production deployment was run by
  Builder. The B6 simulation uses virtual Telegram/Telegram Stars and a
  deterministic HTTP media boundary, with the real product LLM and real
  handlers/ToolRouter/stores; independent Reviewer live acceptance remains.
- B6 exact limitations (summary hours, isolated config boundary, adaptive
  tool-loop entrypoint for `shop_service_request`, metadata field note and
  retained attempt1) are in `b6-checklist.md`.
- Initial broad-sweep pre-existing failures are in `base-identical-failures.txt`;
  they are not caused by this branch. README main capability narrative already
  describes universal agentic tool execution; no public README edit required.
