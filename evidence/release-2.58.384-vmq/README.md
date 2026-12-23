# Release 2.58.384 — VMQ-ONTO-01 Q-02/Q-03 + QAN consumer influence I-01..I-06/Q-09

**Branch:** `release/2.58.384-final`
**Release metadata/docs/version/evidence and deployed commit:**
`38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f` (tree
`21597811181bbac32bda5a4f351ff344355d9cf1`; post-deploy evidence on an
evidence-only follow-up commit; deployment facts in `DEPLOY_FINAL.md`).
**Reviewed candidate:** `0d4dddf6559ef66e6f12d8a80ee745416aaf9b54` (tree
`f49d7611bf05a9a8825e834f3a03029dae69983b`; merge
`37b9e0035536aebc9eb18775ace5abe8ccb16421`, merge tree
`892cd2358c03e93334a51db038cb3c6033a9c920`; integration branch
`release/2.58.384-vmq` kept at this reviewed commit).
**VMQ code commits:** `deb5874d36b3c465b017a990ad307ec53d3d7798` (QAN
consumer influence I-01..I-06/Q-09 fixes, including no-change truthful
nostalgia draw), reviewed branch HEAD
`797786ef802b6d500e7be3f1091fdfd5ea95f9dd` (`feature/vmq-onto-01-continuation`);
Q-02/Q-03 code `1b4f1590d2f321b32e7155da41237b011ca05814` /
candidate `cd4116b3801921c663e0541dadd54dcff3c58463` already carried on
production 2.58.381–2.58.383.
**Production base / rollback target 2.58.383:** release ref
`49bd97fcea332f11948b9af910ba0f5195e8f4e4` (tree
`37d608426df972c933b42595e32bf4f26e37ac20`), deployed product
`34cbf1fe1bc70ac72273575ff71310b621d6b49e` (tree
`09f2820b63576aac93352b617b259806e631018c`).
**Earlier rollback 2.58.382:** product
`1602efbe8dab7059e883617ccd6dd8f444c9290f` / release ref
`3e84475432b4112badcddef9ee52347bc3fad49c`.
**Date:** 23.12.2026

## Outcome

VMQ-ONTO-01 Q-02/Q-03 truthful fallback/IBM demand events and QAN consumer
influence I-01..I-06/Q-09 delivered on top of production 2.58.383, integrated
with combined owner audit 23.12.2026, R06 closure 2.58.382 and updated owner
`AGENTS.md`:

- **Q-02/Q-03 preserved and integrated:** truthful concurrent provider
  fallback/PRNG selection events, IBM on-demand-first decision/events
  (`attempted_fresh`, `joined_inflight`, `not_submitted` with truthful reason
  including `auto_refill_disabled`, `job_submitted` with job id), dream
  source provider failover transition; no blocking QPU wait in draw path.
- **QAN consumer influence I-01..I-06/Q-09:** influence traces and truthful
  delivery/persistence in archive/episodes, nostalgia, ordinary sleep, deep
  sleep, ordinary initiative and meme initiative, plus status/analytics
  visibility; no-change draw is truthful (`selection_changed=false`, no
  decision/published event), changed draw produces real output; same-pool
  comparison proves different admissible focus without forced publish.
- **Preserved:** combined audit 23.12 contracts (addressee/roles/active-history,
  unmute truth, private windows/links/Message classification, durable event
  ingress, search→chart/image, deletion coordination, moderation
  compatibility/reentry/presence, `chat_links`, TypedOutputs/`render_chart`/
  `linked_chat`, tool canon **34** with prior 32 order preserved), R06 2.58.382
  closure, updated owner `AGENTS.md` architecture principles (SHA-256
  `245eccd1d28d943bf2dc698cd104ce4ed5b40e503e21bd5e2f760683a884cbc4`).
- **Unchanged boundaries:** no owner prompt/personality/Style/Expression/
  settings/PERMsoc changes; schema constants `66/56/55` with no migration;
  factory `FACTORY_SET_SHA256_12 7a703acc0b6b`, `seal_integrity {}`.

## Release delta and preserved state

Diff vs reviewed candidate `0d4dddf6` is metadata/docs/evidence/version only:
`CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` line only
2.58.383 → 2.58.384 with prior history preserved),
`plans/docs/param-registry-round1025.meta.md`, five version fixture literals
(`tests/js/admin_ui_r2_corrective_04_cogmap_test.js`,
`admin_ui_r2_full_migration_test.js`, `r04_04_random_ui_test.js`,
`r05_perf_entry_test.js`, `tests/test_r04_04_qrng_matrix.py` — literal only),
and `evidence/release-2.58.384-vmq/**`.
**Product runtime files changed vs reviewed candidate: 0.**
Protected runtime boundaries vs reviewed candidate: 0 (`services/`, `handlers/`,
`web/`, filters, prompts/PERMsoc/settings all unchanged; only `APP_VERSION`
line in `config/settings.py`; `AGENTS.md` matches owner-updated worktree copy).

## Checks (raw outputs in `checks/`)

| Check | Result |
|---|---|
| VMQ `tests/test_vmq_q1_consumer_influence.py` (incl. no-change/round-3 follow-up) | **14 passed** (`vmq_consumer14.log`) |
| VMQ targeted historical set (9 files: new Q1 file, MCA-10b block a–d, `test_vmq_q02_q03_review_fixes.py` nostalgia direction, `test_status_service.py`, QND event/publication) | **140 passed** (`vmq_targeted.log`; current tree run; integration record documented 131 for its narrower selection) |
| Combined audit 23.12 suite (10 files incl. rendered `test_chat_links_ui_e2e.py`, desktop/mobile) | **358 passed** (`combined_suite.log`) |
| R06 closure focused suite (15 files) | **614 passed** (`r06_focused.log`) |
| R06 simulator matrix (`run_r06_sim.py`, 73 IDs) | **231/231 passed, 0 failed** (`r06_matrix.log`, `r06-scenarios/`) |
| R06 baseline probes (`baseline_compare.py`) | **7 fixed, 0 candidate failures** (`baseline_compare.log`) |
| Tool canon reviewer 21-file set | **854 passed, 6 failed** (`tool_canon_21.log`) — same pre-existing baseline failures (3 `Settings` 479==478, 2 download callback, 1 `read_source_code` target claim); candidate-induced **0** (reproduced on production parent in independent review) |
| P0/R04/R05B/shop/selfdiag/prompt smoke selection (20 files: status service/status UI, QND, R04-04 QRNG API/matrix, qrng P3/P5/P5b/F01, R05B layout/consumers, shop financial/admin status, selfdiag analytics/AC11, P0 prompts/versioning) | **338 passed, 0 failed** (`smoke_p0_r04_r05b_shop_selfdiag.log`) |
| Release tools/param/manifest/prompt selection (8 files: release manifest, soul version propagation, param catalog, P0 prompts core, prompt versioning, R04-04 QRNG matrix, RLR admin manifest, P0 FC release contract) | **180 passed, 0 failed** (`release_tools.log`) |
| Version contract (`test_soul1_core_version_propagation.py`, `test_release_manifest.py`) | **25 passed, 0 failed** (`version_contract_tests.log`) |
| Known historical `test_cfg03_param_audit.py` | **13 passed, 4 failed** (`cfg03_known_historical.log`) — pre-existing stale dead/hidden/env lists and expected template in untouched file |
| JS / node | `node --check web/app.js` OK; 5 JS suites OK (`js_compile_checks.log`) |
| Param registry | **CHECK OK: реестр 768 == REGISTRY** (`param_registry.txt`) |
| Compile / diff | `py_compile` changed Python files + `compileall` key dirs OK; `git diff --check` clean (`compileall.txt`) |
| Release identity | OK (`release_identity.txt`, `version_meta.txt`) |

No real product-model/paid calls, IBM/QPU/QAN calls, Telegram messages or Stars
were executed during preparation. R06 matrix/baseline ran against controlled
simulation and real-route handlers with external model/clock boundaries
simulated only.

## Independent reviews copied under `independent-review/`

- `integration-review/REVIEW.md` — **PASS** for integrated candidate
  `0d4dddf6559ef66e6f12d8a80ee745416aaf9b54` (merge `37b9e0035`, tree
  `892cd2358c03e93334a51db038cb3c6033a9c920`);
- `round5-consumer-nochange/REVIEW.md` — **PASS** for VMQ consumer influence
  code `deb5874d3` / HEAD `797786ef8`;
- `round1/REVIEW.md` (FAIL) → `round2/REVIEW.md` (**PASS** for Q-02/Q-03
  candidate `cd4116b38` / code `1b4f1590d`);
- `round3-consumer-influence/REVIEW.md` and
  `round4-consumer-fixes/REVIEW.md` (FAIL, fixes verified in round5).

Owner VMQ specs and amendments copied under `owner-inputs/`
(`2026-11-09-vmq-onto-01.md`, QRNG provider management, QRNG recovery,
multiyear memory regression, time refinement/freeze, natural retrieval metric,
embedding/VMQ/IBM/QRNG UX, IBM P5 UI correction, IBM CRN validation hotfix).

## Residual / external blockers (honest)

- **Q-02/Q-03 remain `PENDING`** in `plans/features/vmq-onto-01/requirements-map.json`
  pending independent live/preprod provider matrix evidence. Delivery and
  engineering review are not live acceptance.
- **I-01..I-06/Q-09 remain `REVIEW`**; map counts remain
  **14 REVIEW / 28 VERIFIED / 7 READY_FOR_LIVE / 24 PENDING** (72 additional
  requirements + 1 required item VMQ-A-01 = 73 total). Real preprod
  `consumer-*.json` / `same-pool-influence.json` artifacts and real provider
  matrix remain pending; `slice-graph.json` remains absent.
- **External blocked:** real IBM QPU credentials/instance/Open Plan queue/job
  (`Q-04`/`QM-08`, `blocked_external`); real external provider matrix
  (IBM/ANU/LfDR); VMQ Q-05/Q-06 pool race/purity evidence and remaining
  S/U/live rows remain backlog/pending.
- **Live checks not run:** real Telegram/Stars/real product LLM/live TMA
  semantic checks were not run in release preparation/deploy; simulator,
  deterministic real-route and local Chromium UI evidence only.
- **R06 72-sample behavioral evaluation remains `blocked_no_product_llm`**
  (no real configured product/judge model pair; no fake PASS).
- Known pre-existing test failures listed above remain honestly recorded; no
  product regression of this release.
