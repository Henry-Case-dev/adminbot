# Release 2.58.309 — delivery

**Date:** 2026-12-05
**Released:** 2.58.309
**Deployed ref:** `533ec498e5ab0b2b937fb3d3108b7c63b02f7e8a`
**Previous ref:** `9c4caa67e4624da74f76ff4beec73e6c13bf3000` (2.58.308)
**Review:** `ec078fd600f25a9f79c6078596103607d67fadb2` (APPROVED)
**Assembly:** `6e8863111` (merge tip `28e74307d`), version commit `0a00e6025`

## Contents

Seven independently approved candidates, merged without rewriting their content:

| Candidate | Tip | Review |
|---|---|---|
| LP-VOTING-POLICY-01 | `97f26f163` | `0232408d3` |
| LP-VOTING-PROFILE-01 | `07b14ebbd` | `988074697` |
| MODEL-PROBE-ALIAS-01 | `1549c7f9d` | `8a75320c8` |
| IMG-SIM-01 | `358780ba` | `54a32e1f` |
| IMG-ERROR-CLASS-01 | `3b2d7974` | `692fefbf` |
| LP-PLAN-INTERVAL-FORM-01 | `773c9053` | `7fe48409` |
| SHOP-PREVIEW-TERM-01 | `483b8947` | `4bc05348` |

The request-kind, notification, reaction and budget fixes are a separate follow-up release.

## Verification

- Deployed identity: `verified_deployed`; `deployed_sha = checkout_sha = 533ec498e`; dirty tracked files false; manifest not stale.
- `APP_VERSION = 2.58.309`; runtime, declared and release-meta versions agree; version contract passes.
- Local `/healthz` and public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `{"status":"ok","version":"2.58.309"}`.
- Service: active/running, MainPID 3909787, `NRestarts=0`, `ExecMainStatus=0`.
- Schema `PRAGMA user_version = 59`; migrations 48/max 59; DDL 0; `services/database.py` is byte-identical to the base (`afd16c5dbf6e4eee6033b45f0888783196693fe2`).
- Factory seal `7e7936b59928`; `factory_set_fingerprint() = 7e7936b59928`; `seal_integrity() = {}`; counts 122/121/121/109/43 (42 unique)/79.
- Image-provider simulator: `IMAGE_PROVIDER_SIMULATION_ENABLED=False`; no simulator state; no paid image generation performed.
- Apinet read-only probe: `ok=true`, HTTP 200, 2524 ms, requested `deepseek-v4.1-flash`, returned `deepseek-v4.1-flash-1017`; saved settings and keys unchanged.
- Drain before restart: zero open paid executions, zero executing jobs, zero active task jobs. Orders 33 (25 delivered, 8 cancelled, all zero-price); ledger 0. No personal core claims touched.
- Logs since start: zero CRITICAL and zero HTTP 500. Three ERRORs: one pre-existing `shop_natural_purchase` LLM timeout with the old 8 s module budget, two external Wikipedia/source-unavailable events. Tracebacks: the same timeout and two known `shop_vote_lifecycle: database is locked` residuals. No new deploy-path regression.
- Disk: `/` 99G, 36G free (63%). `disk audit` 21.2 GiB (one db backup 7.7, two deploy backups 13.5); `disk cleanup --apply` deleted 0, keep=2 honoured.

## Rollback

`9c4caa67e` is present and is an ancestor of the deployed ref. Code-only rollback: `git checkout -B release/2.58.308 9c4caa67e`, `tools/release_manifest.py --effect rollback`, one restart. Schema remains 59; the database was not changed. Rollback was not used.

## Not included

Product acceptance of ACTION-RUNTIME/shop and live Telegram scenarios; long-term personality quality evaluation. These remain separate tasks.
