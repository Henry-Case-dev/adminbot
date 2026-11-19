# Deploy 2.58.220 — TIME-03 natural memory — evidence

- Дата/время: **20.11.2026**, 08:05–08:20 +12:00 (19.11.2026 21:05–21:20 UTC).
- Host: `192.255.209.205` (`vps159032-gqg`), `/var/www/admin_bot`, unit `admin_bot`.
- Release: branch `release/time03-natural-2.58.220`, tip **`d03027b1bc3811a0614c5a2e38342eb9e77c4ea5`**, content tip `8e05e9a4d7ae7dafba6ab4efca405149264d5ba5`, `APP_VERSION = "2.58.220"`.
- Rollback/base: `0fce97a14338521a24d94f560e896ebcb19f9492` (2.58.219, content `f80cba08`), schema 48, DDL 0.
- Delta review: `plans/features/vmq-onto-01/evidence/mem07/release-2.58.220/delta-review-r1.md`, verdict **APPROVED_FOR_DEPLOY**; decision **RELEASE_WITH_BACKLOG**.
- No migration/DDL; `.env`, persisted settings and chat overrides not edited.

## 0. Procedural deviation (honest)

The first deploy session aborted **after backup and checkout, before manifest/restart**: my script used `set -u` and read an unset helper variable (`CONTENT_DIFF_LINES`). State at abort: HEAD `d03027b1`, branch `release/time03-natural-2.58.220`, tracked clean, `APP_VERSION=2.58.220`; service process still old (health `2.58.219`); manifest still `0fce97a14/2.58.219`. One corrective session completed import check → manifest → restart → checks; no rollback was needed. SSH logins: **3** (recon + aborted main + corrective) instead of the planned 2; all sequential, key auth, no retries/parallel connections.

## 1. Pre-state

| Item | Value |
|---|---|
| HEAD / branch | `0fce97a14338521a24d94f560e896ebcb19f9492` / `release/vmq-time09-2.58.219` |
| tracked dirty / untracked | 0 / 0 |
| APP_VERSION | `2.58.219` |
| `.deploy/release.json` | `deployed_sha=0fce97a14`, `version=2.58.219`, `effect=deploy`, `previous=e6239230/2.58.218` |
| unit | active/running, `NRestarts=0`, PID 2240277, started 2026-11-19 06:03:49 UTC |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.219"}` |
| active deploy procs | 0 |
| free space | 62 268 MB |
| SQLite | `local_database.db` 4 540 248 064 B; WAL 11 993 352 B; `user_version=48`; 130 tables; `quick_check=ok` |
| smart_messages / source chats | 2 098 022 / 6 |

## 2. Backup

| Item | Value |
|---|---|
| Path | `backups/predeploy-258220-20261119T210829Z.db` |
| Size | 4 540 436 480 B |
| sha256 | `ee8f773a1edf7f1a2c6fb2f5b39e31493db8d97cb9df90a28b0c0563c8d6c21a` |
| integrity_check / quick_check | `ok` / `ok` |
| user_version / tables | 48 / 130 |
| Method | `sqlite3.Connection.backup` from `mode=ro` source; 20.5 s; no extra full copies |
| Free before / after backup | 62 268 MB / 57 937 MB |

## 3. Checkout

- `umask 022`; `git fetch --prune origin` rc 0.
- `git checkout -b release/time03-natural-2.58.220 --track origin/release/time03-natural-2.58.220` rc 0.
- `HEAD=d03027b1bc3811a0614c5a2e38342eb9e77c4ea5`, branch `release/time03-natural-2.58.220`, tracked dirty 0, `APP_VERSION=2.58.220`.
- `git diff --stat 8e05e9a4 HEAD -- . ':(exclude)plans'` → **0 lines** (product == content tip).
- Product delta `0fce97a14..d03027b1`: **6 files**, `+782/−256` (config APP_VERSION + 5 TIME-03 files).
- Import as `adminbot`: `IMPORT_OK 2.58.220` (config.settings, services.database, services.pg_db, services.mca_retrieval_context, services.direct_chat_service, services.status_service, services.param_catalog); `py_compile` rc 0.

## 4. Manifest и restart

`.deploy/release.json` записан **до** рестарта (`tools/release_manifest.py --deployer devops-258220`, mode 644, owner adminbot):

```json
{"deployed_at": "2026-11-19T21:16:23.257488Z", "deployed_sha": "d03027b1bc3811a0614c5a2e38342eb9e77c4ea5", "deployer": "devops-258220", "dirty_tracked": false, "effect": "deploy", "previous_sha": "0fce97a14338521a24d94f560e896ebcb19f9492", "previous_version": "2.58.219", "release_branch": "release/time03-natural-2.58.220", "schema": 1, "version": "2.58.220"}
```

`manifest sha256 = 0ee939ea9f80dea2be65fb10e15cefd0c9de68b0486bf304a880af3fe76be4f4`.

| Check | Result |
|---|---|
| restart | `systemctl restart admin_bot` rc 0, 21:16:23Z |
| local `/healthz` | 200 `{"status":"ok","version":"2.58.220"}` (6 attempts, ~6 s) |
| public `/healthz` | **200** `{"status":"ok","version":"2.58.220"}` via `https://admin-bot.duckdns.org/healthz` (Caddy; checked from the operator machine) |
| unit | active/running, PID 2432841, `NRestarts=0`, started 2026-11-19 21:16:25 UTC |
| HEAD vs manifest | `d03027b1` = `deployed_sha`; tracked dirty 0 |
| schema | startup `[database] migrations: complete | user_version=48 | total 0.0s`; `user_version=48`, `quick_check=ok`; DDL/pending 0 |
| identity (`collect_identity`) | code **`verified_deployed`**, deployed/checkout `d03027b1…`, `dirty=false`, runtime/manifest `2.58.220 consistent=true`, previous `0fce97a14/2.58.219`, upstream `origin/release/time03-natural-2.58.220 = d03027b1…` |

## 5. Journal (startup + postrestart window)

- `ERROR/CRITICAL`: **0**; `Traceback`: **0**; startup/migration errors: **0**.
- `[database] migrations: complete | user_version=48 | total 0.0s` (21:16:28Z).
- No new errors attributable to 2.58.220; no `Permission denied`.

## 6. Preservation (PostgreSQL, read-only)

| Object | Pre | Post | Result |
|---|---|---|---|
| `bot_settings` | 548 rows; md5 `df5e0f72dac52de4ff0c399aefaea7df` | same | UNCHANGED |
| `chat_profiles` | 3; md5 `ce69d4a6b7c5350f8b1edf1234f1ef9f` | same | UNCHANGED |
| `prompt_revisions` | 192; md5 `192136c8e7a791d9bc120785ac474294` | same | UNCHANGED |
| `prompt_activations` | 190; md5 `04756de10f7cadee0ead9a3ff3d970a3` | same | UNCHANGED |
| `keys.random_quantum_api_key` | rows 1, len 42, md5 `f4a7d133ad212e8eafcd63f55aec9eea` | same | PRESERVED (value not printed) |
| `models.llm_timeout` / `models.llm_total_budget` | 180.0 / 360.0 | same | PRESERVED |
| `memory.random_fallback_to_pseudorandom` | true | true | PRESERVED |

`PG_COMPARE=unchanged`. Chat scope config preserved (`chat_profiles=3`); SQLite source-chat count pre 6; no DDL/data action. Post-run `smart_messages`/source-chat counters were not captured by the corrective session (its post-SQLite block returned no output); this is recorded as **not_captured**, not zero.

## 7. Disk / backup retention

`manage.py disk audit` (before cleanup): deploy_backup count=3 bytes=13 092 343 808 (12.2 GiB); db_backup 1 (3.8 GiB); total 16.0 GiB.

`manage.py disk cleanup --apply`: **deleted=1, bytes_freed=4 199 424 000 (3.9 GiB)**, skipped=0, errors=0; removed `predeploy-258218-*` (keep=2).

| Backup pool after | Size |
|---|---|
| `predeploy-258220-20261119T210829Z.db` | 4.3 GiB (rollback copy) |
| `predeploy-258219-20261119T055631Z.db` | 4.1 GiB |
| daily `local_database_20261119.db` | 3.8 GiB, untouched |

Free after cleanup: **61 953 MB**. Temp files removed (`TMP_LEFT=0`).

## 8. Rollback

Not used. Base `0fce97a14` exists; branch `release/vmq-time09-2.58.219` remains at it. If needed:

```bash
cd /var/www/admin_bot
git checkout release/vmq-time09-2.58.219      # 0fce97a14
venv/bin/python tools/release_manifest.py --effect rollback --deployer devops-258220
systemctl restart admin_bot
curl -s localhost:8000/healthz                # 2.58.219
```

No schema downgrade, DROP or data deletion; schema 48 / DDL 0 both sides.

## 9. Residual (RELEASE_WITH_BACKLOG, not a deploy blocker)

- S2/S3 real probe: `not_executed / reference_unreachable` (`row:1653613`, `row:53`; `not_in_product_pool`); not a product pass, not VERIFIED.
- S4 current/stale safety passed (`fact 1/1 any-of`, temporal 1/1, `unlabeled=0`, no archived-as-current); S4 2026 episode coverage remains a backlog gap.
- S1 3-year edge, S5 fact anchors, S6 second 2022 anchor, vector semantics, sampled-not-full suite — backlog.
- No S2/S3 real probe required for this release under the decision; no owner QA.

## 10. SSH / status

- SSH logins: **3** sequential (recon, aborted main, corrective); key auth, no parallel/repeated retries. Deviation explained in §0.
- No VERIFIED claim; PM binds the deployed status. Old VPS `198.46.175.136` is not a rollback target.
