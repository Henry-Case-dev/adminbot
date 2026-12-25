# Release 2.58.388 — production deployment and verification

Target: `192.255.209.205:/var/www/admin_bot`.
Deployed commit: `47aae425097ec22ed9a3a428ad1f891c8c982e87`
(tree `03690e202d0ede6361017880ab1a4f5efe07dae8`), branch
`release/2.58.388-final`, pushed to origin.
Production base / rollback target: `1eeff34bc80e82d3479beb78683f0446c14bb0ae`
(production 2.58.387, tree `9152d03c81624cbe2931576de959decd0e0e8b4f`).
Review/predeploy record: `REVIEW_PREDEPLOY.md` (docs-only follow-up commit on
release/2.58.388-p0-acceptance) and independent reviews
`REVIEW_C1_C2.md` + `REVIEW_P0_FC.md`.

## Release content

Product runtime changes vs production 2.58.387:
- `services/evidence_policy.py` — C1-C2 fix: plan `conversation_only` +
  `search_intent=not_applicable` without claims/declared external read does not
  require web search; explicit search/verify/recheck and research/open_world
  preserved.
- `services/factcheck_service.py`, `services/factcheck_renderer.py` — A14 fix:
  `merge_claim_coverage` carries structured `semantic_role` (incl. forecast
  fallback by `claim_type`); renderer labels opinion/forecast as non-factual,
  removes false missing-evidence footer, keeps honest disclosure for factual
  parts.
- `config/settings.py` — APP_VERSION 2.58.387 -> 2.58.388 metadata only;
  `CHANGELOG.md`, `README.md`, `plans/docs/param-registry-round1025.meta.md`,
  version fixture in `tests/test_r04_04_qrng_matrix.py`, tests/evidence/docs.
No prompt/personality/Style/Expression/settings/tariffs/rights/PERMsoc changes;
no schema migration (`67/56/55`). Independent Reviewer READY_TO_SHIP on both
candidates; visual-quality passed for registered factcheck scope.

## Pre-deploy state (captured 2026-12-25T00:16:46Z)

- Git: HEAD `1eeff34bc80e82d3479beb78683f0446c14bb0ae`, tree
  `9152d03c81624cbe2931576de959decd0e0e8b4f`, branch
  `release/2.58.387-final`, tracked dirty 0, untracked top-level 4 unchanged
  (`.cache/`, `Advanced`, `App`, `Apps`); APP_VERSION 2.58.387.
- Manifest: deployed_sha `1eeff34bc...`, version 2.58.387.
- Service `admin_bot`: active, PID 130575; local `/healthz` HTTP 200
  `{"status":"ok","version":"2.58.387"}` with `Cache-Control: no-store`.
- Remote fetch `origin release/2.58.388-final` fetched exact
  `47aae425097ec22ed9a3a428ad1f891c8c982e87`; ancestry check confirmed
  `1eeff34bc...` is ancestor; target tree
  `03690e202d0ede6361017880ab1a4f5efe07dae8`.
- Disk `/dev/vda1` 99G, 38G used, 56G avail (41%).

## Local release verification (before deploy)

- version contract OK for 2.58.388; `py_compile config/settings.py` OK.
- `tools/gen_param_registry_round1025.py --check` — CHECK OK.
- `pytest tests/test_release_manifest.py tests/test_r04_04_qrng_matrix.py -q`
  — 49 passed.
- Builder/Reviewer focused evidence: `tests/test_p0_fc_live_fix9.py` 15 passed;
  renderer chunking/media caveat + writer inversion/URL + irony controls 3
  passed; focused factcheck suite 486 passed / 2 skipped; audit module 17
  passed.

## Deploy actions

1. Checked out exact deployed commit as root in `/var/www/admin_bot`:
   `git checkout -B release/2.58.388-final 47aae425097ec22ed9a3a428ad1f891c8c982e87`;
   HEAD/tree exact; tracked dirty 0; untracked 4 unchanged.
2. `runuser -u adminbot -- venv/bin/python tools/release_manifest.py` wrote
   `.deploy/release.json`: deployed_sha `47aae425097ec22ed9a3a428ad1f891c8c982e87`,
   version `2.58.388`, previous_sha `1eeff34bc80e82d3479beb78683f0446c14bb0ae`,
   previous_version `2.58.387`, effect `deploy`, dirty_tracked false, schema 1,
   deployed_at `2026-12-25T00:16:57.669017Z`.
3. One controlled `systemctl restart admin_bot`, rc 0.

## Post-deploy verification (captured 2026-12-25T00:17:38Z–00:17:45Z)

- Service `admin_bot`: active, MainPID 383834, NRestarts 0, ExecMainStatus 0.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`,
  body `{"status":"ok","version":"2.58.388"}`.
- Production HEAD `47aae425097ec22ed9a3a428ad1f891c8c982e87`, tree
  `03690e202d0ede6361017880ab1a4f5efe07dae8`, branch
  `release/2.58.388-final`; deployed blob hashes:
  `services/evidence_policy.py` `300b57d161915c04f838ea0eea5b693e8de3549a`,
  `services/factcheck_renderer.py` `ef97c5ab4cc63610a7ddfa39f462c5dc02d88e8b`,
  `services/factcheck_service.py` `0274394c341e867fb8e246c46e6f828031fd7970`.
- Read-only deployed import probe as `adminbot`: `IMPORT_OK 2.58.388 True True`
  (merge_claim_coverage / renderer bindings importable); hidden H1 theme
  scan in `services prompts config` = 0 matches; SQLite `user_version=67`,
  user tables 179 (no migration).
- New PID log window: only pre-existing IBM `random.source` permission_denied
  events (known external provider issue, same category as prior release) plus
  normal scheduler/vote lifecycle INFO lines; no changed-module error/traceback.
- `manage.py disk audit` OK; `manage.py disk cleanup --apply` deleted 0 bytes,
  skipped 0, errors 0. Disk 99G/38G/56G (41%).

## Live Telegram / production LLM

No live Telegram messages, real Stars or production LLM/Vision calls were
performed during deploy. Functional acceptance is the simulation-first
available-model evidence under `evidence/p0-factcheck-acceptance-2026-12-24/`
and `evidence/audit-2.58.385-corrective/.../natural-available-model-2026-12-24/`
(DeepSeek V4.1 Flash agent-in-the-loop, simulated external environment);
live Telegram/paid provider remains additional nonblocking proof per Law 15.

## Rollback

Checkout `1eeff34bc80e82d3479beb78683f0446c14bb0ae` (2.58.387) as `adminbot`,
one controlled `systemctl restart admin_bot`, confirm `/healthz` version
`2.58.387`. No schema migration in 2.58.388, so no schema downgrade/restore
needed; `.env`/DB/data/config preserved.
