# Release candidate 2.58.365 — Browser Use capability

**Candidate commit:** `8deef368a85c8adb60b9ef264698cf2a9e3642ae` (`release(2.58.365): browser use capability release metadata`)
**Merge commit:** `e0aed6e6a234fa0da206386e8e4d7be1d8d3e990` (`merge(2.58.365): integrate Browser Use capability`)
**Accepted feature branch:** `feature/browser-use-capability-01` at `fbd32e4311becd6c11dc1e0f2e8c93e7343eba1f` (product code `7a9f8ca75`, independently READY_TO_SHIP)
**Production base:** `ebba4dcd502b40febbc2b7a461fe97db32859228` (production 2.58.364, accepted state)
**Release branch:** `release/2.58.365-browser-use`
**Date:** 18.12.2026
**Scope:** prepare release candidate only. No production deployment, no force push, no production changes were made.

## Candidate changes

- Clean merge of `feature/browser-use-capability-01` onto production base `ebba4dcd5` with no conflicts.
- Version bump 2.58.364 → 2.58.365 in `config/settings.py` (`APP_VERSION` and release history comment), `CHANGELOG.md`, `README.md`, and generated `plans/docs/param-registry-round1025.meta.md` (generator `tools/gen_param_registry_round1025.py`, HEAD short updated). No stale 2.58.364 version pins remain in product/tests/config metadata.
- Browser Use capability from the reviewed feature branch: `services/browser_use.py`, canonical `browser_use` capability in `services/capability_catalog.py`, thin handler in `services/universal_capabilities.py`, `direct_execution.py` screenshot→`send_media` binding, shared Vision `analyze_image_bytes` entry in `services/postgen_vision.py`, shutdown cleanup in `bot.py`, and semantic harness cases in `scripts/run_universal_agency_semantic.py`.
- Feature-specific verification and evidence preserved in `evidence/browser-use-capability-01/` (196 targeted tests PASS, 15 browser tests PASS, 4/4 real-model populated-simulator scenarios PASS, real PNG/JPEG samples, honest Telegram live gap).
- All 2.58.364 behavior, authorial prompts, personality, authority, schema (global `user_version` 65, shop schema 56, votes 55), prompt identity `FACTORY_SET_SHA256_12 1ade908a92cc` with empty `seal_integrity` are preserved. Prompt audit is 410 files / 96 candidates / 94 closed / 2 allowlist / 0 outside (only `services/browser_use.py` added, no prompt constants).

## Version / artifact identity

```text
APP_VERSION (runtime + literal): 2.58.365
plans/docs/param-registry-round1025.meta.md APP_VERSION: 2.58.365
CHANGELOG.md: ## 2.58.365 — 18.12.2026
README.md: текущая версия 2.58.365 (18.12.2026)
Schema: global user_version 65, shop 56, votes 55 (unchanged)
```

## Release verification

Executed on candidate tree (`env: /home/node/.venvs/adminbot/bin/python`, Node v22.24.0):

```text
pytest -q tests/test_browser_use_capability_01.py tests/test_evol018_prompt_audit.py \
  tests/test_tool_schemas.py tests/test_round1025_f8_registry.py tests/test_param_catalog.py \
  tests/test_release_manifest.py tests/test_identity_media_incident_364.py \
  tests/test_nostalgia_output_truncation_364.py tests/test_action_runtime_e2e.py \
  tests/test_action_runtime_media.py tests/test_action_runtime_contract.py \
  tests/test_action_runtime_authorization.py \
  -k "not test_only_known_tools_declare_chat_scope_claims"
-> 326 passed, 1 deselected

pytest -q tests/test_checkup_contract.py tests/test_direct_chat_prompts.py \
  tests/test_prompt_versioning_enforcement.py -k "not TestB1PromptTelemetry"
-> 105 passed, 4 deselected

python tools/gen_param_registry_round1025.py --check
-> CHECK OK: реестр 768 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны.

python -m compileall -q services config tests bot.py scripts/run_universal_agency_semantic.py
-> COMPILE_OK

git diff --check
-> clean (no output)

node -e "console.log('node_ok', process.version)"
-> node_ok v22.24.0

tests.version_contract.assert_version_contract()
-> VERSION_CONTRACT_OK 2.58.365
```

Feature evidence retained unchanged: `evidence/browser-use-capability-01/targeted-tests.txt` (196 passed, 1 deselected), `browser-use-tests.txt` (15 passed), `real-model-semantic.json` (4/4 PASS), `samples.json` and `samples/`.

Known pre-existing / base-identical failures observed and not caused by this release (confirmed on base `ebba4dcd5` where checked, or documented in feature evidence):
- `tests/test_action_runtime_authorization.py::test_only_known_tools_declare_chat_scope_claims` — base `read_source_code` already declares `target` (declared in feature report).
- `tests/test_checkup_contract.py::TestB1PromptTelemetry` (3 tests) — reproduced on base `ebba4dcd5`.
- `tests/test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` (`direct.base.synthesizer`) — reproduced on base `ebba4dcd5`.
- `tests/test_release_manifest.py` passed 20/20 in isolation after a transient second-level timestamp flake; base also 20/20.

## Deployment prerequisites (for DevOps after independent review)

1. Deploy candidate commit `8deef368a` (or branch ref that includes it) via the standard `git pull --ff-only` + `systemctl restart admin_bot` release workflow; verify exact deployed SHA/identity, `/healthz`, service health, logs and effective `APP_VERSION` 2.58.365.
2. Install Chromium engine for the service user on the VPS before expecting browser availability: `playwright install chromium --with-deps` (or provide an executable via `BROWSER_EXECUTABLE_PATH`). Until installed, capability `browser_use` is honestly reported unavailable rather than failing silently.
3. Verify availability and an isolated smoke check as the service user (not root/owner profile): Playwright can locate/launch Chromium, browser sessions return truthful availability, and no persistent browser profile/cookies are used. Do not mix with the authorized Telegram test profile.
4. No database migration or schema step is required (schema unchanged 65/56/55). No new required secrets/env beyond optional `BROWSER_EXECUTABLE_PATH`.

## Rollback plan

- **Code-only rollback** to production base `ebba4dcd5` / version 2.58.364 after writer quiesce (`git checkout`/reset to `ebba4dcd5` in deployment workflow and restart `admin_bot`; no DB restore). No schema migration, so old code remains compatible. Do not restore DB over accepted votes/orders; use forward-fix for state issues.
- Feature has no irreversible data migration; browser artifacts use existing `media_artifacts` (`origin=web_screenshot`) and are harmless to old code.

## Residual gaps / not claimed

- Live Telegram «Тестовая» not executed in this container (no authorized Telegram test profile; gateway endpoint stale per `evidence/browser-use-capability-01/telegram-gap.md`). Virtual Telegram transport preserved real PNG/JPEG delivery through existing `send_media`.
- Real external Vision provider call not invoked for browser screenshot analysis; shared Vision pipeline/validator adapter path verified with provider boundary isolated.
- Production Chromium engine installation and service-user smoke verification remain DevOps obligations after independent review; candidate does not claim production delivery.
