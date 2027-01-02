# Provenance — 2.58.392 P0 models/keys + unified secrets release candidate

- Branch: `release/2.58.392-p0`
- Production base / rollback target: `018e960c1f704eab7ce4de885788242086e2b8ab` (production 2.58.391 including boot evidence `01d231e8d`/`9d97e9546` and media `018e960c1`)
- P0-1 evidence tip: `b17f6162e3b5151fb4e08f1a51de97339607f3de` (product `915f5d29a378f540cf2ba4b6ac5f4102e52dc05c`)
- P0-3 evidence tip: `a135bba28b6b4e6db4bc31faf07b749f6f1c1506` (product `5d5635f1ac05993540720ebbd07f8eaa2680a3a1`)
- Merge commit: `80ec9d4fc2b01ba9c8dd5131c4a18761e28142b9` (parents `b17f6162e`, `a135bba28`)
- Integration test-contract fixes: `1b5dc2425`
- Release metadata/evidence commit: HEAD of `release/2.58.392-p0` containing this file

## Product/test files changed vs production 2.58.391 (`018e960c1`)

Full list: `checks/changed-files.txt` (53 files, excluding evidence; ~9984 insertions / 884
deletions). Key blobs at release candidate:

- `web/app.js` `310335f2679b0b3fab3d108d6f33b448b27e7f0c`
- `web/index.html` `146c4e96a889721642fa57373bd5ba60d59738ed`
- `web/api/routes.py` `16572ee0874dc46ae1a6e0f7756a2c63f537816a`
- `web/static/app.css` `e682e2e851b0916d3233985dbfbdb1e261fab528`
- `services/llm_probe.py` `cdb3a1e57c2c2c6238061b36b0f912202dd7530e`
- `services/llm_client.py` `cc3fe7aa4d9cfa6cb7a1645feddab54f22e6fea7`
- `services/chat_keys.py` `9a6e0712956e4f4dbc140c9a24c13168b6af1630`
- `services/status_service.py` `cf8bdcd49067c963b6c9dba1c5d93dbb017af7c0`
- `services/config_cache.py` `13f2263d143e9d729290dbd93a85b17d532b4752`
- `services/youtube_transcript_engine.py` `2e5171746dc8148dfa7cde0f6d62acfd0dae35af`
- `config/settings.py` `46ac03f67657ba9d4c810af3f428f504dcba9e40` (APP_VERSION + comment only in release commit)

Release metadata commit additionally updates `CHANGELOG.md`, `README.md`,
`plans/docs/param-registry-round1025.meta.md`, `tests/test_r04_04_qrng_matrix.py`
(version fixture only), and adds this evidence directory. No protected paths
(owner prompts/personality/Style/Expression/tariffs/PERMsoc/auth/RBAC) changed.

## Check inputs

- P0-1 harness scripts copied from `/workspace/adminbot/evidence/review-source-inputs-p0-admin-model-keys-2026-12-25-r4/checks/scripts` (adapted only ROOT/output paths); P0-1 backend/browser scripts adapted from r3 review scripts into temporary run dirs with separate control dirs and synthetic keys.
- P0-3 Playwright script: `evidence/p0-admin-secret-ux-2026-12-29/check_ui.py` (unchanged), output in `p03-ui/`.
- Python `/scratch/r05-venv312/bin/python`, Chromium `/usr/bin/chromium`; all checks in isolated container; no production/SSH/deploy, no real secrets.

## Final reviewed candidate after NEEDS_FIXES

- Final reviewed product/test candidate (2.58.392, `release/2.58.392-p0`):
  `bb6ea993003ed7889c8e61131331c97a3129890e`
- Independent-review correction delta over `92b46f6f6` (5 files): `687a5903c`
  (narrow BYOK fail-open, update doubles and UI secret-field contracts, add
  regressions) and `bb6ea9930` (cover PG/storage/cache infra errors in fail-open
  with contract-error propagation; align `test_embeddings_read_path_hot` with
  shared `provider_routing` resolver). `web/` unchanged; `APP_VERSION = "2.58.392"`.
- Final verdict: `REVIEW_VERDICT.md` (APPROVED / READY_TO_SHIP); independent
  clean-candidate executor log: `checks/independent-delta-bb6ea.txt`.

## Review delta fixes (NEEDS_FIXES closure)

- Reviewer NEEDS_FIXES по `92b46f6f6`: (1) BYOK test double без `base_url` и широкий
  `except Exception` fail-open, маскировавший `TypeError`; (2) устаревшие UI-ассерты
  `secret-field__mask`.
- Fix 1: `687a5903c63fa66103fb0d66b85a8508a8a9835e` — сужение fail-open, обновление
  doubles, 2 регрессионных теста BYOK и UI-маркеров secret-field.
- Fix 2: `bb6ea993003ed7889c8e61131331c97a3129890e` — `_byok_infrastructure_error_types`
  (asyncpg/storage/cache классы) + 2 теста, синхронизация `test_embeddings_read_path_hot`
  с общим `provider_routing`.
- Итоговый продукт/тесты candidate: `bb6ea993003ed7889c8e61131331c97a3129890e`
  (независимо одобрен; см. `REVIEW_VERDICT.md`). `services/llm_client.py` blob в
  кандидате: `cc3fe7aa4d9cfa6cb7a1645feddab54f22e6fea7`.
