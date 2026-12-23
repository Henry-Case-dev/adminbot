# Release 2.58.385 — provenance and preserved contracts

## Identity

- Release branch: `release/2.58.385-final`.
- Release metadata/docs/version/evidence commit and deployed commit: recorded
  in `checks/release_identity.txt` and `DEPLOY_FINAL.md` on the release
  metadata/deploy commit and evidence-only follow-up commit.
- Reviewed integration candidate: `262da40c2ae547c0aaee7becae3e50cd27db7ee8`
  (tree `5d76db74ce6095eb0e4625845dfb588a14bf86a3`; branch
  `release/2.58.385-vmq` kept at this commit; integration merge
  `d7dc027f5759df7bcbc46a3835981a2ef4ad3ce0`, tree
  `13cb7f7d4ff098e11f3feb8fc58744bb5645a371`), containing reviewed VMQ product
  `704e394164fc824799d48f92dd6f2f5db5cee46c` / VMQ branch HEAD
  `61376bbcc482e274ecf86bbd5037af282d45440b`.
- Parent context: production 2.58.384 release ref
  `02f97bee4434edf73187a90f573c927cec162b73` (deployed product
  `38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f`) including combined audit 23.12,
  Action Router addendum, updated owner `AGENTS.md`, R06 2.58.382, VMQ
  Q-02/Q-03/QAN consumer influence 2.58.384.
- Ancestry chain: production 2.58.384 ref `02f97bee4` → merge `d7dc027f5` →
  docs/evidence `262da40c2` (reviewed) → release metadata/docs/version/evidence
  commit recorded in `checks/release_identity.txt` / `DEPLOY_FINAL.md`.
- Deployment base/rollback 2.58.384 `02f97bee4` / product `38c4ecb0b` and
  earlier 2.58.383 `49bd97fce` / `34cbf1fe1` are ancestors.

## Release delta vs reviewed `262da40c2`

Metadata/docs/version/evidence only:

```
M CHANGELOG.md
M README.md
M config/settings.py                     (APP_VERSION line only 2.58.384 -> 2.58.385; prior history preserved)
M plans/docs/param-registry-round1025.meta.md
M tests/js/admin_ui_r2_corrective_04_cogmap_test.js  (version fixture literal only)
M tests/js/admin_ui_r2_full_migration_test.js        (version fixture literal only)
M tests/js/r04_04_random_ui_test.js                  (version fixture literal only)
M tests/js/r05_perf_entry_test.js                    (version fixture literal only)
M tests/test_r04_04_qrng_matrix.py                   (version fixture literal only)
A evidence/release-2.58.385-vmq/**                   (reviews, owner inputs, integration evidence copy, checks, deploy evidence)
```

Product runtime files changed vs reviewed candidate: **0**.
Protected boundaries unchanged vs reviewed candidate: `AGENTS.md` exact owner
copy SHA-256 `245eccd1d28d943bf2dc698cd104ce4ed5b40e503e21bd5e2f760683a884cbc4`;
no owner prompt/personality/Style/settings/PERMsoc changes; factory
`FACTORY_SET_SHA256_12 7a703acc0b6b`, `seal_integrity {}`.

## Preserved contracts

- VMQ Q-05/Q-06: dedicated durable IBM measured-bit pool and atomic full-range
  claims with concurrency/restart/rollback/late-cancelled recovery and
  `source_kind`; IBM direct-path purity/no PRNG/seed expansion, deterministic
  replay from stored bits + claim range, separate `prng_fallback` labelling;
  additive v67 migration (`ibm_bit_pool_v67`: `mca_ibm_bit_pool`,
  `mca_ibm_bit_claims`), old tables/rows and readers preserved. Q-05/Q-06
  remain `REVIEW` (27 VERIFIED / 16 REVIEW / 7 READY_FOR_LIVE / 22 PENDING);
  Q-02/Q-03 remain `PENDING`; `slice-graph.json` absent.
- Combined audit 23.12 contracts preserved (addressee/roles/active-history,
  unmute truth, private windows/links/Message classification, durable event
  ingress/exact count/event-photo tasks, ordinary vs paid/composite
  search→chart/image, single/auto deletion coordination/indefinite/retry/cancel,
  moderation compatibility/reentry/presence, `chat_links` runtime/API/UI/revoke,
  TypedOutputs/`render_chart`/`send_media`+`deliver.media`, tool canon **34**
  with prior 32 order preserved).
- R06 closure 2.58.382 preserved (`ProtectedText(authorial=True)` contract,
  protected facts, `free_tasks` metadata, role snapshot/actual task, judge
  identity diagnostics); VMQ Q-02/Q-03/QAN consumer influence 2.58.384, P0
  factcheck 2.58.376, R04/R05/R05B, shop 2.58.379, self-diag 2.58.380
  preserved.
- Updated owner `AGENTS.md` architecture principles applied exactly.
- Schema constants changed only by reviewed additive migration: `67/56/55`
  (v66→v67 creates new tables, rewrites no existing rows); rollback to 2.58.384
  code is compatible with additive tables and preserves data.
- No new secrets/dependencies; no real IBM/QPU/paid calls, product-model calls,
  Telegram messages or Stars in preparation/deploy.

## Checks

Raw outputs in `checks/`:

- `release_identity.txt`, `version_meta.txt`, `agents_sha.txt` —
  identity/ancestry/schema/version and metadata-only delta vs `262da40c2`.
- `new_q05_q06_8.log` — 8 passed; `lp17.log` — 17 passed;
  `focused_affected.log` — 482 passed, 7 known pre-existing baseline failures;
  `combined_audit_10.log` — 358 passed (includes rendered chat-links UI);
  `r06_focused_15.log` — 614 passed; `r06_matrix.log` + `r06-scenarios/` — 73
  IDs / 231 runs passed; `r06_baseline.log` — 7/7 fixed, 0 candidate failures.
- `smoke_20.log` — 338 passed; `tool_canon_21.log` — 854 passed, 6 pre-existing
  baseline failures (candidate-induced 0); `release_tools_8.log` — 180 passed;
  `version_contract.log` — 25 passed; `cfg03_known_historical.log` — 13 passed,
  4 known historical failures.
- `migration_v66_v67_probe.py` / `.json` — `ok=true`, additive v67, single
  migration row, idempotent second init, legacy rows/readers preserved.
- `js_checks.log` — node check + 10 JS suites OK; `param_registry.txt` —
  CHECK OK 768; `compileall_diff.txt`, `commands.txt` — OK.
- Post-deploy facts in `DEPLOY_FINAL.md` and deploy check files.
