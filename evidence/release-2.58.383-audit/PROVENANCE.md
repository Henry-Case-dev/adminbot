# Release 2.58.383 — provenance and preserved contracts

## Identity

- Release branch: `release/2.58.383-final`.
- Reviewed integration candidate: `671ff615177e306be769f2605868c3a278c56b28`
  (tree `8b606373dc285ee79e6c2a29121360522f006ace`; branch
  `release/2.58.383-audit` kept at this commit).
- Ancestry chain: `3e844754` (production 2.58.382) + `399406308` (combined
  audit) → merge `2ef8b3ed7`; owner AGENTS `cd32590fc`; tool-canon fix
  `671ff6151` (reviewed candidate). Deployment base/rollback 2.58.382 product
  `1602efbe8dab7059e883617ccd6dd8f444c9290f` / ref `3e844754` is an ancestor.
- Release metadata/docs/version/evidence and deployed commit:
  `34cbf1fe1bc70ac72273575ff71310b621d6b49e` (tree
  `09f2820b63576aac93352b617b259806e631018c`); deployment facts in
  `DEPLOY_FINAL.md` on the evidence-only follow-up commit.

## Release delta vs reviewed `671ff6151`

Metadata/docs/version/evidence only:

```
M CHANGELOG.md
M README.md
M config/settings.py                     (APP_VERSION line only 2.58.382 -> 2.58.383; prior history preserved)
M plans/docs/param-registry-round1025.meta.md
M tests/js/admin_ui_r2_corrective_04_cogmap_test.js  (version fixture literal only)
M tests/js/admin_ui_r2_full_migration_test.js        (version fixture literal only)
M tests/js/r04_04_random_ui_test.js                  (version fixture literal only)
M tests/js/r05_perf_entry_test.js                    (version fixture literal only)
M tests/test_r04_04_qrng_matrix.py                   (version fixture literal only)
A evidence/release-2.58.383-audit/**                 (reviews, owner inputs, checks, deploy evidence)
```

Product runtime files changed vs reviewed candidate: **0**.
Protected boundaries unchanged vs reviewed candidate: `AGENTS.md` exact owner
copy SHA-256 `245eccd1d28d943bf2dc698cd104ce4ed5b40e503e21bd5e2f760683a884cbc4`;
no owner prompt/personality/Style/settings/PERMsoc changes. Only technical shop
prompt labels/seals `shop.task_plan`/`shop.moderation.intent` changed by the
reviewed combined candidate (`FACTORY_SET_SHA256_12 7a703acc0b6b`,
`seal_integrity {}`).

## Preserved contracts

- Schema constants unchanged: `66/56/55`; no schema migration expected on
  deploy; no diff in `manage.py` / `services/database.py` vs production base
  `3e844754`.
- Tool canon **34** unique entries: prior 32 in exact order indices 0..31;
  `render_chart`/`linked_chat` appended at 32/33 through the single canonical
  `services/capability_catalog.py` and existing ToolRouter/action runtime.
- Combined audit 23.12 contracts preserved (addressee/roles/active-history,
  unmute truth, private windows/links/Message classification, durable event
  ingress/exact count/event-photo tasks, ordinary vs paid/composite
  search→chart/image, single/auto deletion coordination/indefinite/retry/cancel,
  moderation compatibility/reentry/presence, chat_links runtime/API/UI/revoke,
  TypedOutputs/render_chart/send_media+deliver.media).
- R06 closure 2.58.382 preserved (`ProtectedText(authorial=True)` contract,
  protected facts, `free_tasks` metadata, role snapshot/actual task, judge
  identity diagnostics); P0 factcheck 2.58.376, R04/R05/R05B, shop 2.58.379,
  self-diag 2.58.380, VMQ Q-02/Q-03 2.58.381 preserved.
- Updated owner `AGENTS.md` architecture principles applied exactly.
- No new secrets/dependencies; no real product-model/paid calls, Telegram
  messages or Stars in preparation/deploy.

## Checks

Raw outputs in `checks/`:

- `release_identity.txt`, `version_meta.txt` — identity/ancestry/schema/version
  and metadata-only delta vs `671ff6151`.
- `combined_suite.log` — 358 passed (includes rendered chat-links UI).
- `r06_focused.log` — 614 passed; `r06_matrix.log` + `r06-scenarios/` — 73 IDs
  / 231 runs passed; `baseline_compare.log` — 7/7 fixed, 0 candidate failures;
  `e1_e3.log` — 5 passed; `e1_e3_prompt_directives.log` — 61 passed.
- `tool_canon_21.log` — 854 passed, 6 pre-existing baseline failures
  (candidate-induced 0); `tool_canon_27.log` — 1077 passed, 26 pre-existing
  failures (5 same baseline + 21 unchanged extra-file failures; no canon
  assertion failures).
- `pytest_p0_r04_r05b_shop_selfdiag_vmq_smoke.log` — 549 passed, 5 pre-existing
  failures; `baseline_checkup_on_382.log` reproduces the checkup failure on
  production base 2.58.382.
- `pytest_release_tools.log` — 185 passed; `pytest_cfg03_known_historical.log`
  — 13 passed, 4 known historical failures.
- `js_compile_checks.log` — node check + 4 JS suites OK; `param_registry.txt` —
  CHECK OK 768; `compileall.txt`, `diff_check.txt` — OK.
- Post-deploy facts in `DEPLOY_FINAL.md` and deploy check files on the same
  branch evidence follow-up.
