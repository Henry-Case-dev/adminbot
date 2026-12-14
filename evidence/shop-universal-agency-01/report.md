# SHOP-UNIVERSAL-AGENCY-01 — Builder handoff

- Base: `8f7427c3800de72deb5bdffb41bd34d82ac287a3` (deployed 2.58.349)
- Branch: `feat/shop-universal-agency-2026-12-15`
- Code commit: `f57999f0aeed3a9d2aeaeb2d37b5f989667baa84`
- Scope: canonical capability declarations/auto-registration, universal Action Router tools, composition/partial/error contracts, chat-scoped media artifacts, safe source read exposure, parameter/behavior-module contracts.
- Untouched per parallel-lane coordination: `services/direct_chat_service.py`, `handlers/shop_panel.py`, workflow DB, version manifests, production.

## Contracts added/changed

- `services/capability_catalog.py`: canonical `CapabilityDeclaration` registry. `register_capability` synchronizes in place into tool schemas, direct capabilities, capability metadata/registry, tool-result category/idempotency, metered sets, action policy and loaded views; `unregister_capability` removes non-builtin declarations and restores views. Handlers may be dotted `module:function` references resolved lazily. Optional `enabled` / `enabled_for_chat` gates are evaluated by schema/registry/runtime dispatch.
- `services/universal_capabilities.py`: thin handlers for 8 new canonical capabilities; each delegates to existing services (Telegram send, media send/fetch, addressee resolution/aliases, param catalog/ACL/chat params, module registry/feature gates). No phrase/keyword handlers and no business-logic copies.
- `services/media_artifacts.py`: chat-scoped stored asset files under `image_generation.artifact_dir()` with best-effort `mca_media_assets` registration; cross-chat asset/ref access rejected.
- `services/media_send.py`, `services/telegram_send.py`, `services/native_media.py`: reusable `send_media_asset`, sanitized text send, audio support in native media resolution/transcription schema description.
- `services/tool_router.py`, `services/action_runtime.py`: catalog handler fallback, declaration gate at execution, typed output publishing (`text`/`artifact`/`message`/`delivery`) for A→B handoff; stable media step ids.
- `services/direct_execution.py`, `services/tool_loop.py`: `bind` support in deterministic simple chains; partial result propagation and honest partial limitation/gap reporting instead of fabricated full success; identical failed non-idempotent effect is not dispatched twice.
- `services/capability_registry.py`, `services/action_policy.py`, `services/tool_result.py`, `services/direct_capabilities.py`, `services/tool_schemas.py`: new auth classes `chat_write` and `config_write` (both `REQUIRE_USER_TURN`, not grant classes), `external_write` tool-result category, declaration-driven idempotency/metadata, 28 canonical tool schemas.
- `services/managed_directives.py`: `read_source_code` no longer forbidden for the tool loop (it remains guarded by canonical `SourceReader` scope/policy); `prompt_readback` remains forbidden.
- `docs/prompt-versioning-contract.md`: prompt-audit file pin updated for the 3 new service files (no new prompt constants; 93 candidates / 91 closed / 2 allowlist / 0 outside).

## Verification (candidate)

- New contract suite: `tests/test_shop_universal_agency_01.py` — **14 passed**. Covers declarations/metadata, dynamic auto-registration/unregistration, `fetch_media`→`send_media` handoff (loop plan + simple bind), `recognize_image`→`fact_check` handoff, safe source-read allowed/forbidden negatives (`README`/`docs` allowed; `.env`, DB, deploy commands, credentials, secret-named service, backups, traversal denied; `shell` rejected), participants/aliases/ambiguity, parameter read/write ACL/protected keys/chat scope, behavior modules, forged arguments/scope, partial failure/no duplicate effect, missing/unavailable no fake success, 10-step useful multi-step loop without artificial limit.
- Targeted related suites (24 files + new suite): **809 passed**, 0 failed (`targeted-tests.txt`).
- Broad related sweep (`/tmp/opencode/ar_tests.txt`, 161 files): 4312 passed, 1 skipped, 79 failed. Of those, `test_evol018_prompt_audit` was caused solely by the 3 new service files and now passes after updating the documented file pin; the remaining 78 failures are reproduced on the base tree (75 directly as isolated nodes, 3 order-dependent nodes reproduced on base with the same preceding files). See `base-identical-failures.txt`.
- Base RED probe: `services.capability_catalog` absent on base (`ModuleNotFoundError`), canonical tools = 20 (candidate = 28).

## Honest gaps / coordination

- No live Telegram E2E was run by Builder: all external boundaries (Telegram, HTTP fetch, vision/factcheck transport, DB not under test) are faked in deterministic tests; real handlers, ToolRouter, tool loop, direct execution, policy, registry and source reader are exercised. Independent Reviewer/live acceptance remains.
- `findings/broad-sweep`: many failures in the broad sweep are pre-existing on base in this isolated environment; they are not caused by this branch. Details in `base-identical-failures.txt`.
- No product UI surface changes (backend/tooling only), so no rendered UI checks were applicable.
- README main capability list already describes universal agentic tool execution; no public README edit required by this internal contract change.
