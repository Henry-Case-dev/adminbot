# Release 2.58.383 — combined owner audit 23.12.2026 + R06 closure + updated AGENTS

**Branch:** `release/2.58.383-final`
**Reviewed candidate:** `671ff615177e306be769f2605868c3a278c56b28` (tree
`8b606373dc285ee79e6c2a29121360522f006ace`; integration branch
`release/2.58.383-audit` kept at this commit)
**Production base / rollback target 2.58.382:** product
`1602efbe8dab7059e883617ccd6dd8f444c9290f` (tree
`5e264f90a54a22dea47be3e64463bd1e54eb204f`), release ref
`3e84475432b4112badcddef9ee52347bc3fad49c`.
**Earlier rollback 2.58.381:** product
`f04fb2cd18b54e0c87895fe8302ced9f8c2646c0`, release ref
`ef156bd5ca0dc79eef1039b8a0af48c26b24fecd`.
**Date:** 23.12.2026

## Outcome

Combined owner audit 23.12.2026 delivered on top of production 2.58.382,
including updated owner `AGENTS.md` architecture principles and preserved R06
closure:

- unified addressee / roles / active-history gate with truthful unmute,
  private windows/links, `Message` classification;
- durable event ingress, exact count and event-photo tasks;
- ordinary vs paid/composite search → verified chart/image; TypedOutputs,
  `render_chart`, `send_media` + `deliver.media`;
- single/automatic deletion coordination, indefinite, retry and cancel;
- cooperative moderation compatibility, re-entry and presence;
- `chat_links` runtime/API/UI/revoke with source/direction/data/authority
  isolation;
- canonical tool registry **34** tools; prior 32 tools kept at indices 0..31
  in the same order, new `render_chart`/`linked_chat` appended at 32/33;
- updated owner `AGENTS.md` applied exactly (SHA-256
  `245eccd1d28d943bf2dc698cd104ce4ed5b40e503e21bd5e2f760683a884cbc4`);
- R06 closure 2.58.382 preserved; no owner prompt/personality/Style/settings/
  PERMsoc changes; only reviewed technical shop prompt labels/seals
  `shop.task_plan`/`shop.moderation.intent` changed by the combined candidate
  (`FACTORY_SET_SHA256_12 7a703acc0b6b`, `seal_integrity {}`);
- schema constants `66/56/55`, no migration expected; no new secrets, real
  model/paid calls, Telegram messages or Stars in preparation.

## Release delta and preserved state

Diff vs reviewed candidate `671ff6151` is metadata/docs/version/evidence only:
`CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` line only
2.58.382 → 2.58.383 with prior history preserved),
`plans/docs/param-registry-round1025.meta.md`, five version fixture literals
(`tests/js/admin_ui_r2_corrective_04_cogmap_test.js`,
`admin_ui_r2_full_migration_test.js`, `r04_04_random_ui_test.js`,
`r05_perf_entry_test.js`, `tests/test_r04_04_qrng_matrix.py` — literal only),
and `evidence/release-2.58.383-audit/**`.
**Product runtime files changed vs reviewed candidate: 0.**
Protected runtime boundaries vs reviewed candidate: 0 (`AGENTS.md` matches the
owner-updated worktree copy; personality/prompts/Style/settings/PERMsoc
unchanged vs reviewed candidate).

## Checks (raw outputs in `checks/`)

| Check | Result |
|---|---|
| Combined audit suite (10 files incl. rendered `test_chat_links_ui_e2e.py` desktop 1280/390/320 + create/revoke/empty) | **358 passed** (`combined_suite.log`) |
| R06 focused closure suite (15 files) | **614 passed** (`r06_focused.log`) |
| R06 simulator matrix | **73 IDs / 231 variant runs, 231 passed, 0 failed** (`r06_matrix.log`, `r06-scenarios/`) |
| Baseline before/after probes | **7/7 fixed, 0 candidate failures** (`baseline_compare.log`) |
| E1–E3 closure | **5 passed** (`e1_e3.log`); prompt/directives smoke **61 passed** (`e1_e3_prompt_directives.log`) |
| Tool canon reviewer 21-file set | **854 passed, 6 failed** (`tool_canon_21.log`); 6 are pre-existing baseline failures reproduced on production base 2.58.382 (`/workspace/.../integration-review2/baseline_6_on_base.log`, copied under `independent-review/`): 3 `Settings` 479==478, 2 download callback, 1 `read_source_code` target-claim. Candidate-induced **0** |
| Tool canon 27 updated files | **1077 passed, 26 failed** (`tool_canon_27.log`): 5 are the same baseline set excluding the untouched authorization file; 21 are unchanged pre-existing failures in 7 extra files (nostalgia/factcheck/no-progress/Settings/network — also reproduced/characterized in independent review). No canonical count/order/tail assertion fails; candidate-induced **0** |
| P0/R04/R05B/shop/selfdiag/VMQ smoke (27 files) | **549 passed, 5 failed** (`pytest_p0_r04_r05b_shop_selfdiag_vmq_smoke.log`): 3 stale `test_selfdiag_corrective_research.py` test doubles, 1 known VMQ historical-quota baseline, 1 pre-existing `test_p0_checkup_core_contract.py::test_checkup_migration_is_idempotent_and_keeps_owner_custom` reproduced on extracted production 2.58.382 base (`baseline_checkup_on_382.log`) |
| Release version/manifest/param tools (7 files) | **185 passed, 0 failed** (`pytest_release_tools.log`) |
| Known historical param audit (`test_cfg03_param_audit.py`) | **13 passed, 4 failed** (`pytest_cfg03_known_historical.log`) — pre-existing stale dead/hidden/env lists and expected template in untouched file |
| JS/node | `node --check web/app.js` OK; 4 JS suites OK (`js_compile_checks.log`) |
| Param registry | **CHECK OK: реестр 768 == REGISTRY** (`param_registry.txt`) |
| Compileall / diff | OK (`compileall.txt`, `diff_check.txt`) |
| Release identity | OK (`release_identity.txt`, `version_meta.txt`) |

Note: rendered Playwright UI checks need a short `TMPDIR` (`/tmp/opencode`) so
`/usr/bin/chromium` fallback can create its singleton socket; without it the UI
tests skip/error on environment, not product.

## Additional screenshots/evidence

Rendered chat-links UI screenshots from combined candidate evidence:
`plans/features/audit-shop-addressee-unmute-2026-12-23/evidence/shots/`
(`chat_links_ui_1280.png`, `chat_links_ui_390.png`) and rendered UI is rechecked
by `tests/test_chat_links_ui_e2e.py` in this release run.

## Independent reviews copied under `independent-review/`

- `integration-review2/REVIEW.md` — **PASS** for candidate `671ff6151` /
  tree `8b606373d` (tool-canon blocker fixed; updated AGENTS re-evaluated);
  `integration-review/REVIEW.md` prior integration state;
- `combined/round1..round4/REVIEW.md` — final **PASS** round4 for combined
  candidate `3994063089304c4ef3c3d8f107cc984c8ff83e34`;
- `r06/round1..round4/REVIEW.md` — final **PASS** round4 for R06 closure
  candidate `e263ebcb0` / code `ae192a8ec`.
Owner docs copied under `owner-inputs/`: both 2026-12-23 owner specifications
and `ADMINBOT-ACTION-ROUTER-ADDENDUM.md`.

## Residual / external blockers (honest)

- Live real Telegram A/B/V/ephemeral/Stars, real product LLM and live TMA
  semantic checks were not run in this release preparation/deploy; simulator,
  real-route deterministic and local Chromium UI evidence only. No real
  external calls/messages/Stars/secrets used.
- R06 72-sample behavioral evaluation remains **`blocked_no_product_llm`**
  (no real product/judge model pair; no fake PASS).
- VMQ I-02 no-change blocker remains deferred and was not changed/included.
- Known pre-existing test failures listed above remain honestly recorded; no
  product regression of this release.
