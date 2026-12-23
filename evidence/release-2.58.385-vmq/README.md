# Release 2.58.385 — VMQ-ONTO-01 Q-05/Q-06 dedicated IBM bit pool, atomic claims and direct-path purity

**Branch:** `release/2.58.385-final`
**Release metadata/docs/version/evidence commit and deployed commit:**
recorded in `checks/release_identity.txt` and `DEPLOY_FINAL.md` after
release/evidence commit (deployment facts in `DEPLOY_FINAL.md`).
**Reviewed integration candidate:** `262da40c2ae547c0aaee7becae3e50cd27db7ee8`
(tree `5d76db74ce6095eb0e4625845dfb588a14bf86a3`; merge
`d7dc027f5759df7bcbc46a3835981a2ef4ad3ce0`, merge tree
`13cb7f7d4ff098e11f3feb8fc58744bb5645a371`; integration branch
`release/2.58.385-vmq` kept at this reviewed commit).
**Reviewed VMQ product candidate:** `704e394164fc824799d48f92dd6f2f5db5cee46c`
(product commit; reviewed VMQ branch HEAD
`61376bbcc482e274ecf86bbd5037af282d45440b`, tree
`13cb7f7d4ff098e11f3feb8fc58744bb5645a371`).
**Production base / rollback target 2.58.384:** release ref
`02f97bee4434edf73187a90f573c927cec162b73` (tree
`8c8492762076d7c3d3edfabd330d0f249e348ca5`), deployed product
`38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f` (tree
`21597811181bbac32bda5a4f351ff344355d9cf1`).
**Earlier rollback 2.58.383:** product
`34cbf1fe1bc70ac72273575ff71310b621d6b49e` / release ref
`49bd97fcea332f11948b9af910ba0f5195e8f4e4`.
**Date:** 23.12.2026

## Outcome

VMQ-ONTO-01 Q-05/Q-06 delivered on top of production 2.58.384, integrated
with combined owner audit 23.12.2026, R06 closure 2.58.382, VMQ Q-02/Q-03/QAN
consumer influence 2.58.384 and updated owner `AGENTS.md`:

- **Q-05 dedicated IBM bit pool and atomic full-range claims:** separate
  durable `mca_ibm_bit_pool` rows store ordered debiased measured bits with
  `job_id`/`backend`/`measured_at`/`submitted_at`/`late_to_pool`/`source_kind`;
  immutable `mca_ibm_bit_claims` rows record full bit ranges
  (`bit_start..bit_end`) in the same transaction as batch watermarks and draw
  journal. Concurrent/restart claims are contiguous and never reissued;
  trigger-aborted partial claims roll back the whole transaction; cancelled
  job recovery deposits once with `late_to_pool=1` without duplicate pool
  rows; simulator/`quasi_dists` results never enter the pool.
- **Q-06 direct-path purity/replay/source_kind:** IBM direct draw/dream uses
  deterministic ordered bits/von Neumann debias/pack/pool claims with no
  `random.Random`, `numpy.random`, `secrets`, seed expansion or PRNG mixing;
  stored pool bits + claim range deterministically replay exact values/index
  (including rejection sampling); explicit local PRNG fallback remains
  separate and labelled `source_kind=prng_fallback` with `provider=python-random`,
  `provider_id=null`, `entropy_class=null`; status exposes additive
  `source_kind`/`ibm_pool` counters without raw key/CRN/bits/fingerprint.
- **Additive schema migration v66→v67 (`ibm_bit_pool_v67`):** creates only
  `mca_ibm_bit_pool`/`mca_ibm_bit_claims` (+ indexes) with `IF NOT EXISTS`;
  existing tables/rows and old readers (`provider_reserve`,
  `last_batch_info`, legacy watermarks) are preserved; repeat initialize is
  idempotent.
- **Preserved:** combined audit 23.12 contracts (addressee/roles/active-history,
  unmute truth, private windows/links/Message classification, durable event
  ingress, search→chart/image, deletion coordination, moderation
  compatibility/reentry/presence, `chat_links`, TypedOutputs/`render_chart`/
  `send_media`+`deliver.media`, tool canon **34** with prior 32 order
  preserved), R06 2.58.382 closure, VMQ Q-02/Q-03/QAN consumer influence
  2.58.384, updated owner `AGENTS.md` architecture principles
  (SHA-256 `245eccd1d28d943bf2dc698cd104ce4ed5b40e503e21bd5e2f760683a884cbc4`).
- **Unchanged boundaries:** no owner prompt/personality/Style/Expression/
  settings/PERMsoc changes; schema constants `67/56/55` (additive v67 only);
  factory `FACTORY_SET_SHA256_12 7a703acc0b6b`, `seal_integrity {}`.

## Release delta and preserved state

Diff vs reviewed integration candidate `262da40c2` is
metadata/docs/evidence/version only: `CHANGELOG.md`, `README.md`,
`config/settings.py` (`APP_VERSION` line only 2.58.384 → 2.58.385 with prior
history preserved), `plans/docs/param-registry-round1025.meta.md`, five
version fixture literals (`tests/js/admin_ui_r2_corrective_04_cogmap_test.js`,
`admin_ui_r2_full_migration_test.js`, `r04_04_random_ui_test.js`,
`r05_perf_entry_test.js`, `tests/test_r04_04_qrng_matrix.py` — literal only),
and `evidence/release-2.58.385-vmq/**`.
**Product runtime files changed vs reviewed candidate: 0.**
Protected runtime boundaries vs reviewed candidate: 0 (`services/`, `handlers/`,
`web/`, filters, prompts/PERMsoc/settings all unchanged; only `APP_VERSION`
line in `config/settings.py`; `AGENTS.md` matches owner-updated worktree copy).

## Checks (raw outputs in `checks/`)

| Check | Result |
|---|---|
| New Q-05/Q-06 suite `tests/test_vmq_q05_q06_ibm_pool.py` | **8 passed** (`new_q05_q06_8.log`) |
| Focused affected VMQ/QRNG/R04-04/R05B/Q07/QND/status/MCA10a/VMQ-recent-window set (24 files) | **482 passed, 7 failed** (`focused_affected.log`) — the same 7 pre-existing baseline nodes reproduced on production base `02f97bee` in integration/round6 evidence (`independent-review/.../baseline_7_on_base.log`): 3 P1 migration/RBAC fixtures, 3 stale catalog/status `_no_health` fixtures, 1 pinned reason-code count; candidate-induced **0** |
| `tests/test_lp_combined_integration_01.py` + `tests/test_ur_c_sched.py` | **17 passed** (`lp17.log`; v65/v66/v67 additive migration path verified) |
| Combined audit 23.12 suite (10 files incl. rendered `test_chat_links_ui_e2e.py`, desktop/mobile) | **358 passed** (`combined_audit_10.log`) |
| R06 closure focused suite (15 files) | **614 passed** (`r06_focused_15.log`) |
| R06 simulator matrix (`run_r06_sim.py`, 73 IDs) | **231/231 passed, 0 failed** (`r06_matrix.log`, `r06-scenarios/`; existing non-fatal closed-DB teardown diagnostic printed before final JSON, exit 0) |
| R06 baseline probes (`baseline_compare.py`) | **7 fixed, 0 candidate failures** (`r06_baseline.log`) |
| Smoke selection (20 files: status service/UI, QND, R04-04 QRNG API/matrix, qrng P3/P5/P5b/F01, R05B layout/consumers, shop financial/admin status, selfdiag analytics/AC11, P0 prompts/versioning) | **338 passed, 0 failed** (`smoke_20.log`) |
| Tool canon reviewer 21-file set | **854 passed, 6 failed** (`tool_canon_21.log`) — same pre-existing baseline failures (3 `Settings` 479==478 counts, 2 download callback, 1 `read_source_code` target claim); candidate-induced **0** (reproduced on production parent in independent review) |
| Release tools/param/manifest/prompt selection (8 files: release manifest, soul version propagation, param catalog, P0 prompts core, prompt versioning, R04-04 QRNG matrix, RLR admin manifest, P0 FC release contract) | **180 passed, 0 failed** (`release_tools_8.log`) |
| Version contract (`test_soul1_core_version_propagation.py`, `test_release_manifest.py`) | **25 passed, 0 failed** (`version_contract.log`) |
| Known historical `test_cfg03_param_audit.py` | **13 passed, 4 failed** (`cfg03_known_historical.log`) — pre-existing stale dead/hidden/env lists and expected template in untouched file |
| Migration v66→v67 probe (`migration_v66_v67_probe.py`) | **ok=true** (`migration_v66_v67_probe.json`): version 67 after upgrade, second `initialize()` no-op, one migration row `(67, ibm_bit_pool_v67)`, tables `mca_ibm_bit_pool`/`mca_ibm_bit_claims`, legacy batch/draw rows preserved (`reserved_upto=1`), old readers work |
| JS / node | `node --check web/app.js` OK; 10 focused QRNG/R04-04/version-fixture JS suites OK (`js_checks.log`) |
| Param registry | **CHECK OK: реестр 768 == REGISTRY** (`param_registry.txt`) |
| Compile / diff | `py_compile` changed Python files + `compileall` key dirs OK; `git diff --check` clean (`compileall_diff.txt`) |
| Release identity | OK (`release_identity.txt`, `version_meta.txt`) |

No real product-model/paid calls, IBM/QPU/QAN calls, Telegram messages or Stars
were executed during preparation. R06 matrix/baseline ran against controlled
simulation and real-route handlers with external model/clock boundaries
simulated only.

## Independent reviews copied under `independent-review/`

- `integration-review2/REVIEW.md` — **PASS** for integrated candidate
  `262da40c2ae547c0aaee7becae3e50cd27db7ee8` (merge `d7dc027f5`, merge tree
  `13cb7f7d4ff098e11f3feb8fc58744bb5645a371`; raw independent probes/logs
  included);
- `round6-q05-q06/REVIEW.md` — **PASS** for VMQ Q-05/Q-06 product
  `704e394164fc824799d48f92dd6f2f5db5cee46c` / HEAD
  `61376bbcc482e274ecf86bbd5037af282d45440b` (raw independent probe/logs and
  baseline log included).

Owner VMQ specs and amendments copied under `owner-inputs/`; integration
evidence copied as `integration-evidence.md`; Q-05/Q-06 continuation evidence
copied as `q05-q06-continuation-evidence.md`.

## Residual / external blockers (honest)

- **Q-05/Q-06 remain `REVIEW`** in `plans/features/vmq-onto-01/requirements-map.json`
  pending independent live/preprod/provider evidence; map counts **27 VERIFIED
  / 16 REVIEW / 7 READY_FOR_LIVE / 22 PENDING** (72 additional rows; 73 total
  with required VMQ-A-01); `slice-graph.json` remains absent.
- **Q-02/Q-03 remain `PENDING`** pending independent live/preprod provider
  matrix evidence; Q-04/QM-08 remain `blocked_external` (real IBM
  QPU/credentials/instance/Open Plan queue/job); real external provider matrix
  (IBM/ANU/LfDR) remains pending.
- **Legacy pre-v67 IBM rows:** old batches without stored bits still consume
  through the legacy watermark path without new claim rows; new
  deposits/recovery create pool/claims. Carried as a compatibility residual,
  not a blocker for Q-05/Q-06.
- **Live checks not run:** real Telegram/Stars/real product LLM/live TMA
  semantic checks were not run in release preparation/deploy; simulator,
  deterministic real-route/local Chromium UI evidence only.
- **R06 72-sample behavioral evaluation remains `blocked_no_product_llm`**
  (no real configured product/judge model pair; no fake PASS).
- Known pre-existing test failures listed above remain honestly recorded; no
  product regression of this release.
