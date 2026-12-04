# Release 2.58.310 — delivery

**Date:** 2026-12-05
**Released:** 2.58.310
**Deployed ref:** `6d1e66862055429d9126f93b71d55533798ed0de`
**Previous ref:** `533ec498e5ab0b2b937fb3d3108b7c63b02f7e8a` (2.58.309)
**Review:** `5eadeecc338cd4f43bf6e1296d79a8913b2ba5f1` (APPROVED)
**Assembly:** report `6d1e66862`; version step `1b7f8f8b5`

## Contents

| Candidate | Tip | Review |
|---|---|---|
| LP-VOTING-LIFECYCLE-01 (includes approved notify a3123fe56) | `f02fbda82` | `d01b68c91` |
| IMG-ACTION-ROUTER-01 | `6824b6df6` | `da5f18d97` |
| LP-REQUEST-KIND-01 | `a77d343d` | `601e9850` |
| LP-SHOP-REACTION-01 | `88d89ad8c` | `2c40b323` |
| LLM-BUDGET-BASIS-01 | `5c678cc8a` | `e61b3b59` |

The notification coordinator is inside the lifecycle history and is not merged twice. The release includes the adaptive v60 voting lifecycle, the image Action Router execution/reference fixes, the request-kind category, the reaction guard, the interactive budget deadline and the notification seam.

## Verification

- Deployed identity: `6d1e66862`; tree `dbb2753efccf006fc598b0d7957a29d386c91172` matches the candidate; no extra tracked commits; `APP_VERSION = 2.58.310` and `assert_version_contract()` passes.
- Pre-deploy backup: `backups/pre_deploy_258310_20261204T202227Z.db`, 9,040,044,032 B (8.5G), `quick_check=ok`, `user_version=59`.
- Startup guard backup: `pre_migration_20261204_202859.db`, 8,512,499,712 B, full `integrity_check` and version 59.
- One restart; guard completed in 634.4 s, v60 applied in 0.0 s; `NRestarts=0`, active, PID 3964182.
- Local and public `/healthz`: HTTP 200, version 2.58.310.
- Schema `user_version=60`; six triggers present: `shop_votes_no_delete`, `no_duplicate_insert`, `no_key_collision`, `policy_immutable`, `poll_id_immutable`, `timing_immutable`.
- v59 legacy data preserved: six rows with hash `5820fdae…`, ballot 4; v60 columns and outbox present with defaults.
- Factory seal `bd9e3f3cd932`; fingerprint matches; `seal_integrity() = {}`.
- Image simulator OFF; no simulator state; no paid image generation.
- Apinet read-only probe: `ok=true`, HTTP 200, requested `deepseek-v4.1-flash`, returned `deepseek-v4.1-flash-1017` (reference), `status=reasoning_only` because the diagnostic 256-token budget was consumed by reasoning; endpoint and key are functional.
- Live `quick_check=ok`; zero CRITICAL, traceback or HTTP 500 since start.
- Drain: paid/executing 0, task_jobs running/pending 0 before restart. After: orders 33 (25 delivered, 8 cancelled) unchanged; ledger 0; claims 3 unchanged (2 held, 1 released); no replay.
- Disk: old deploy backup 6,816,780,288 B removed by retention; keep=2 preserved `pre_deploy_258296` and `pre_deploy_258310`; 33G free (66%).

## Rollback

Code rollback to `533ec498e` plus DB restore from `pre_deploy_258310_20261204T202227Z.db` or `pre_migration_20261204_202859.db`. The v60 migration is additive and old code does not read the new columns/triggers; full schema rollback requires the v59 backup. Rollback was not used.

## Not included

ACTION-RUNTIME, shop and voting live product acceptance; UI acceptance. These remain separate tasks and the simulator was not enabled globally.
