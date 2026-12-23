# Release 2.58.384 — provenance and preserved contracts

## Identity

- Release branch: `release/2.58.384-final`.
- Release metadata/docs/version/evidence and deployed commit:
  `38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f` (tree
  `21597811181bbac32bda5a4f351ff344355d9cf1`); deployment facts in
  `DEPLOY_FINAL.md` on the evidence-only follow-up commit.
- Reviewed integration candidate: `0d4dddf6559ef66e6f12d8a80ee745416aaf9b54`
  (tree `f49d7611bf05a9a8825e834f3a03029dae69983b`; branch
  `release/2.58.384-vmq` kept at this commit; integration merge
  `37b9e0035536aebc9eb18775ace5abe8ccb16421`, tree
  `892cd2358c03e93334a51db038cb3c6033a9c920`).
- VMQ delta parents: production 2.58.383 release ref
  `49bd97fcea332f11948b9af910ba0f5195e8f4e4` (deployed product
  `34cbf1fe1bc70ac72273575ff71310b621d6b49e`) + reviewed VMQ
  `797786ef802b6d500e7be3f1091fdfd5ea95f9dd` (code `deb5874d3`; Q-02/Q-03
  code `1b4f1590d` carried from 2.58.381).
- Ancestry chain: production 2.58.383 ref `49bd97f` → merge `37b9e0035` →
  docs/evidence `0d4dddf6` (reviewed) → release metadata/docs/version/evidence
  commit + deployed commit recorded in `checks/release_identity.txt` and
  `DEPLOY_FINAL.md`.
- Deployment base/rollback 2.58.383 `49bd97f` / product `34cbf1fe1` and
  earlier 2.58.382 `3e844754` / `1602efbe8` are ancestors.

## Release delta vs reviewed `0d4dddf6`

Metadata/docs/version/evidence only:

```
M CHANGELOG.md
M README.md
M config/settings.py                     (APP_VERSION line only 2.58.383 -> 2.58.384; prior history preserved)
M plans/docs/param-registry-round1025.meta.md
M tests/js/admin_ui_r2_corrective_04_cogmap_test.js  (version fixture literal only)
M tests/js/admin_ui_r2_full_migration_test.js        (version fixture literal only)
M tests/js/r04_04_random_ui_test.js                  (version fixture literal only)
M tests/js/r05_perf_entry_test.js                    (version fixture literal only)
M tests/test_r04_04_qrng_matrix.py                   (version fixture literal only)
A evidence/release-2.58.384-vmq/**                   (reviews, owner inputs, integration evidence copy, checks, deploy evidence)
```

Product runtime files changed vs reviewed candidate: **0**.
Protected boundaries unchanged vs reviewed candidate: `AGENTS.md` exact owner
copy SHA-256 `245eccd1d28d943bf2dc698cd104ce4ed5b40e503e21bd5e2f760683a884cbc4`;
no owner prompt/personality/Style/settings/PERMsoc changes; factory
`FACTORY_SET_SHA256_12 7a703acc0b6b`, `seal_integrity {}`.

## Preserved contracts

- VMQ Q-02/Q-03 truthful concurrent fallback/PRNG and IBM demand events,
  dream failover transition; QAN consumer influence I-01..I-06/Q-09 with
  no-change truthful and changed-draw real output; VMQ Q-02/Q-03 map rows
  remain `PENDING`, I-01..I-06/Q-09 remain `REVIEW` (14 REVIEW / 28 VERIFIED /
  7 READY_FOR_LIVE / 24 PENDING over 73 required items); `slice-graph.json`
  absent.
- Combined audit 23.12 contracts preserved (addressee/roles/active-history,
  unmute truth, private windows/links/Message classification, durable event
  ingress/exact count/event-photo tasks, ordinary vs paid/composite
  search→chart/image, single/auto deletion coordination/indefinite/retry/cancel,
  moderation compatibility/reentry/presence, `chat_links` runtime/API/UI/revoke,
  TypedOutputs/`render_chart`/`send_media`+`deliver.media`, tool canon **34**
  with prior 32 order preserved).
- R06 closure 2.58.382 preserved (`ProtectedText(authorial=True)` contract,
  protected facts, `free_tasks` metadata, role snapshot/actual task, judge
  identity diagnostics); P0 factcheck 2.58.376, R04/R05/R05B, shop 2.58.379,
  self-diag 2.58.380, VMQ Q-02/Q-03 2.58.381 preserved.
- Updated owner `AGENTS.md` architecture principles applied exactly.
- Schema constants unchanged: `66/56/55`; no schema migration expected on
  deploy; no diff in `manage.py`/`services/database.py` vs production base.
- No new secrets/dependencies; no real IBM/QPU/paid calls, product-model calls,
  Telegram messages or Stars in preparation/deploy.

## Checks

Raw outputs in `checks/`:

- `release_identity.txt`, `version_meta.txt` — identity/ancestry/schema/version
  and metadata-only delta vs `0d4dddf6`.
- `vmq_consumer14.log` — 14 passed; `vmq_targeted.log` — 140 passed (9 files);
  `combined_suite.log` — 358 passed (includes rendered chat-links UI);
  `r06_focused.log` — 614 passed; `r06_matrix.log` + `r06-scenarios/` — 73 IDs
  / 231 runs passed; `baseline_compare.log` — 7/7 fixed, 0 candidate failures.
- `tool_canon_21.log` — 854 passed, 6 pre-existing baseline failures
  (candidate-induced 0); `smoke_p0_r04_r05b_shop_selfdiag.log` — 338 passed;
  `release_tools.log` — 180 passed; `version_contract_tests.log` — 25 passed;
  `cfg03_known_historical.log` — 13 passed, 4 known historical failures.
- `js_compile_checks.log` — node check + 5 JS suites OK; `param_registry.txt` —
  CHECK OK 768; `compileall.txt`, `diff_check` — OK.
- Post-deploy facts in `DEPLOY_FINAL.md` and deploy check files on the same
  branch evidence follow-up.
