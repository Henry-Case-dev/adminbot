# Release 2.58.382 — R06 audit 23.12 closure (short/mixed authorial messages, truthful protected statuses)

**Branch:** `release/2.58.382-r06-audit`
**Release metadata/docs/version/evidence commit:**
`d228f69b5f1913f3ed9edc38c35c14e2978f0343`
(tree `333281ec3eb9f9d510cea1d0dc97564a7acc370b`)
**Deployed predeploy package commit:** `1602efbe8dab7059e883617ccd6dd8f444c9290f`
(tree `5e264f90a54a22dea47be3e64463bd1e54eb204f`; evidence-only child of
`d228f69b5` adding `README.md`, `PROVENANCE.md`, `REVIEW_PREDEPLOY.md` and
updated identity). Post-deploy facts are recorded in `DEPLOY_FINAL.md` on an
evidence-only follow-up commit.
**Reviewed candidate:** `e263ebcb0f4a343be58e4ab4bcd786e28b4326f0` (tree
`e5dab958d3b905901f9ee2648e7ee36ed1a5f9b7`; branch
`feature/audit-r06-closure-2026-12-23` kept at this commit)
**Code commit:** `ae192a8ece95f90fe05ffa1f144d8e5dec8d4554` (exact
recognized provider prefix for judge identity).
**Independent review:**
`independent-review/round1/REVIEW.md` (FAIL: B1–B3),
`round2/REVIEW.md` (FAIL: B3 known-family catalog false negatives),
`round3/REVIEW.md` (FAIL: B3 broad `vertex*` prefix),
`round4/REVIEW.md` — **PASS** for candidate `e263ebcb0` / code
`ae192a8eca`.
**Owner inputs:** `owner-inputs/2026-12-23-addressee-unmute-shop-r06-full.md`
(full TZ §7, E1–E3, §9) and `owner-inputs/ADMINBOT-ACTION-ROUTER-ADDENDUM.md`
(universality/no-fit constraint).
**Base / production 2.58.381:** release ref
`ef156bd5ca0dc79eef1039b8a0af48c26b24fecd`; deployed product
`f04fb2cd18b54e0c87895fe8302ced9f8c2646c0` (tree
`3f1dcf9caf02ee2987a19a74019ca1104ec58deb`).
**Rollback target:** production 2.58.381 product
`f04fb2cd18b54e0c87895fe8302ced9f8c2646c0` / release ref
`ef156bd5ca0dc79eef1039b8a0af48c26b24fecd`; earlier rollback 2.58.380
`ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` / release ref
`535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c`.
**Date:** 23.12.2026

## Outcome

R06 audit 23.12 closure on top of production 2.58.381:

- **Explicit ProtectedText source contract (§7.1).**
  `services/prompt_composer.py` treats source metadata as the contract:
  `ProtectedText(authorial=True)` declares authorial text outside protected
  spans (or the whole text); a plain string or non-authorial `ProtectedText`
  (including partial protected spans) is returned exactly **before any model
  call**. Formal facts (dates, times, grouped amounts/sums, commands,
  quotes, URLs, statuses, negations) are protected structurally; invalid or
  bad model output falls back to the exact truthful template.
  Protected statuses/dates/negations cannot acquire prepended/appended
  unmute claims or free commentary; mixed authorial speech keeps exact facts.
- **Explicit producer metadata.** `handlers/summary.py`, `youtube.py`,
  `voice_transcription.py`, `video_download.py`, `search.py`, `web.py`,
  `checkup.py`, `factcheck.py`, `services/direct_chat_service.py`,
  `services/free_tasks.py`, `services/summary_generator.py`,
  `services/summary_throttling.py` and `services/factcheck_orchestrator.py`
  pass authorial/protected metadata explicitly instead of matching pool text
  or prefixes/regexes. `free_tasks` carries `ProtectedText` metadata from
  producer to sender; legacy plain strings stay safe exact statuses.
- **Short speech task/snapshot routing.** `authorial_template` /
  `authorial_short_reply` accept `task_id` and forward the real channel task
  (`summary.l2`, `direct.writer`, `youtube.summary`, `web.summary`,
  `search.digest`, `checkup.research`, `factcheck.verbalize`) through
  `persona_short_reply` to the existing model-slot registry; one effective
  run/generation id pins the role snapshot; provider trace carries the real
  task. No new admin toggle; factcheck keeps its existing route/facts.
- **Judge independence identity (§7.2).** `behavioral_eval.py` compares the
  actual generator and judge model identities (primary + fallback routes)
  via a general known public model-family/provider/date/latest alias catalog;
  unknown or custom provider-prefixed models and unknown fallback routes are
  diagnostic only, never `independent=True`; same model, matching fallback
  and recognized alias overlap remain non-independent. No secrets logged;
  unavailable judge cannot fake PASS; 72-sample behavioural scope remains
  honestly `blocked_no_product_llm` until a real product/judge pair exists.
- **Preserved behavior.** P0 factcheck 2.58.376, R04/R05/R05B, R06 2.58.378
  unified temporary personality, shop private windows/audit 2.58.379,
  self-diagnosis continuation 2.58.380, VMQ Q-02/Q-03 2.58.381, and the
  owner Action Router addendum no-fit/universality constraint. PERMsoc
  remains excluded; owner prompts, Personality Core/Style/Expression,
  Law 14, settings, tariffs, rights and initiative decisions are unchanged.
  Schema constants remain `66/56/55`; no migration expected;
  `FACTORY_SET_SHA256_12 0926fa66c65f`, `seal_integrity {}`.

## Release delta and preserved state

Diff vs reviewed candidate `e263ebcb0` is metadata/docs/version/evidence only:
`CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` line only,
2.58.381 → 2.58.382 prefix with prior history preserved),
`plans/docs/param-registry-round1025.meta.md`, five version fixture files
(`tests/js/admin_ui_r2_corrective_04_cogmap_test.js`,
`admin_ui_r2_full_migration_test.js`, `r04_04_random_ui_test.js`,
`r05_perf_entry_test.js`, `tests/test_r04_04_qrng_matrix.py` — literal only),
and `evidence/release-2.58.382-r06-audit/**`.
**Product runtime files changed vs reviewed candidate: 0.**
`e263ebcb0` (including code `ae192a8ec`) is an ancestor of the release
commit; feature branch `feature/audit-r06-closure-2026-12-23` remains at
`e263ebcb0`. Protected boundaries vs reviewed candidate and production base
2.58.381: `AGENTS.md` 0 changes; owner prompt/personality/Style/settings
runtime files 0; PERMsoc 0; prompt registry/shop panel 0; initiative decision
files 0; web shell/assets unchanged (`web/app.js` sha256
`f0baf35e3b2d…`, `web/index.html` sha256 `3440ecd3725f…`); no new
secrets/dependencies.

## Checks (raw outputs in `checks/`)

| Check | Result |
|---|---|
| Focused R06 closure suite (15 files: audit closure + personality all-replies + summary/throttle/concurrency/voice/checkup/web/search/youtube/video/free-task/shop-cancel/llm-client/egress) | **614 passed, 0 failed** (`pytest_focused_r06_closure.log`) |
| R06 simulator matrix (73 IDs, O/A/B + C/D) | **231/231 passed, 0 failed** (`r06_matrix.log`, `r06-scenarios/`) |
| Baseline before/after probes | **7/7 baseline failures fixed, 0 candidate failures** (`baseline_compare.log`, `before-after.*`) |
| Prompt/initiative invariance | prompt constant diff `{}`; owner speech/style/genre/factory prompt edits **0**; no prompt/initiative files changed vs production base `ef156bd5`; known pre-existing old-08a `prompt_registry.py` file-hash difference and `handle_initiative` style-plumbing lines only (`prompt_initiative_invariance.log`, `prompt-initiative-invariance.*`) |
| E1–E3 / independent probes on release candidate | E1/E2 real-route probe PASS (role once non-buyer summary, protected status 0 calls, long Direct role once, neighbor isolation, checkup role once; `probe_independent_e1e2.log`); B1/B2/B3 probe PASS (`probe_independent_probe.log`, `probe_independent_probe_date_handlers.log`, `probe_independent_probe_r3.log`, `probe_independent_probe_r4.log`, `probe_catalog_probe.log`) — dates/grouped sums exact fallback, handler statuses 0 calls, exact Vertex aliases recognized, arbitrary `vertex*`/custom/unknown diagnostic only |
| P0/R04/R05B/R06/shop/selfdiag/VMQ targeted smoke (16 files) | **258 passed, 3 failed** (`pytest_p0_r04_r05b_r06_shop_selfdiag_vmq_smoke.log`); all 3 are the known pre-existing stale test doubles in untouched `tests/test_selfdiag_corrective_research.py` calling `_l1_reply_block(budget_tokens=...)` without later `preserve` kwarg (product signature from 2.58.379; unchanged here). Separate Playwright-dependent `tests/test_r04_01_scroll_regression.py` could not launch Chromium in this container (2 errors, environment; `pytest_smoke_with_playwright_env.log`) |
| Release version/prompt/manifest/param pytest (7 clean files) | **187 passed, 0 failed** (`pytest_release_tools.log`) |
| Known historical release-audit files (2 untouched files: prompt field audit, webapp_hotfix7) | **14 passed, 5 failed** (`pytest_release_tools_known_historical.log`); pre-existing stale prompt-surface and heartbeat/catalog assertions in untouched files relative production base `ef156bd5` (no diff in `services/prompt_registry.py`, `web/app.js`, `services/prompt_catalog.py`), not caused by this release |
| `python tools/gen_param_registry_round1025.py --check` | **CHECK OK: реестр 768 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны** (`param_registry.txt`) |
| JS tests (modified fixtures + QRNG/R04/R05 suites) and `node --check web/app.js` | **all OK** (`js_tests.log`) |
| `compileall` changed Python files; `git diff --check` | OK (`compileall.txt`, `diff_check.txt`) |
| Release identity/ancestry/protected-boundary/delta check | OK (`release_identity.txt`, `version_meta.txt`) |
| Behavioral evaluator | honest **`blocked_no_product_llm`** (`behavioral_eval.log`, `behavioral-eval/`); no real model/paid calls |

## Residual / external blockers (honest)

- **Live product/judge model behavioral acceptance remains
  `blocked_no_product_llm`:** the 72-sample (12 control IDs × 3 repetitions ×
  A/B) behavioural evaluation was not executed against a real configured
  product LLM + independent judge pair in this container. No fake PASS.
- **Real Telegram/browser semantic acceptance was not run** during release
  preparation/deploy; deterministic simulator/handler/storage evidence and
  production health/identity checks only. No real Telegram messages, Stars,
  paid calls or production secrets were used.
- **Combined audit 23.12 branch remains separate and active:** addressee
  selection/unmute/private delivery/directives/moderation/action-router work
  (owner full spec §2–6, §8 A–D) is not included in this R06 closure release;
  the Action Router addendum was treated only as a general no-fit constraint.
- Known pre-existing test failures listed above remain honestly recorded;
  no production or external calls were made during release preparation.
