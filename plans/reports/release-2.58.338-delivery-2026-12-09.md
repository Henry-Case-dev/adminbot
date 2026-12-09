# Release 2.58.338 — combined corrective delivery

**Date:** 2026-12-09
**Deployed ref:** `9a166dad44c5f3bf767cf7fb9e2ac0ecf569d5c2` (tree `6e5c29a47c9ade8cf21c124f2cce65364ac736e6`)
**Branch on target:** `release/2.58.338-corrective` (origin ref identical to deployed SHA)
**Version:** `2.58.338`
**Previous / rollback ref:** `d34ffa56c3077e9ddb35a00ffb0110f4ecc86b27` (tree `fbf85d347e6e7e7f965ba57cfd358238edf89eb2`, 2.58.337)
**Review:** `plans/reports/release-2.58.338-corrective-2026-12-09.md` (approved exact SHA/tree; inputs `2361d444`, `c19e8106`, `3f73ffcd`)
**Deploy target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`
**Result:** deployed and healthy by code/identity/health/schema checks. **Whole release remains open** pending the separate live acceptance listed in §10.

> Note: the deployment brief named worktree `...EPIC-LIVING-PERSONALITY-2ef6a0d1792c-5fdcc452`, but that checkout holds `release/2.58.337-combined` at `d34ffa56`. The approved candidate actually lives in sibling worktree `...EPIC-LIVING-PERSONALITY-2ef6a0-5075fe686f19-485865c1`; its HEAD/tree were verified against the approved exact SHA/tree before publishing. Deployment identity is the exact SHA above, not the worktree path.

## 1. Candidate and publication

- Local candidate: HEAD `9a166dad44c5f3bf767cf7fb9e2ac0ecf569d5c2`, tree `6e5c29a47c9ade8cf21c124f2cce65364ac736e6`, tracked tree clean.
- Published **non-force** to a new origin branch: `git push origin 9a166dad...:refs/heads/release/2.58.338-corrective`.
- `git ls-remote origin refs/heads/release/2.58.338-corrective` = `9a166dad44c5f3bf767cf7fb9e2ac0ecf569d5c2` (before and after deployment).
- No product code was edited in this turn.

## 2. Pre-deploy state

- Production HEAD `d34ffa56c3077e9ddb35a00ffb0110f4ecc86b27`, branch `release/2.58.337-combined`, tracked tree clean; version `2.58.337`; unit active (MainPID 1455982, NRestarts 0, ExecMainStatus 0).
- Manifest before deploy: `deployed_sha=d34ffa56...`, `version=2.58.337`, `previous_sha=1f77eac6...` / `previous_version=2.58.336`, `dirty_tracked=false`.
- `/healthz` local and public returned HTTP 200 `{"status":"ok","version":"2.58.337"}`.
- Known pre-existing error signatures in the 40 min before deploy: recurring `services/mca_experience_jobs.py:3151` / `services/llm_client.py:2771` asyncio timeouts (`Traceback` only). No shop/current-state signatures.

## 3. Capacity and retention (reconnaissance before any backup)

- `/` was 99G total, 85G used, **8.9G free (91%)**; live DB `local_database.db` 10,388,779,008 B + 15.8 MB WAL.
- DB backup would need ~9.7 GiB, i.e. more than the free space. Audited inventory: `deploy_backup` keep=2 (`pre_deploy_2.58.337...` 9,766,113,280 B and `pre_deploy_2.58.336...` 9,726,017,536 B), `db_backup` keep=1 (`local_database_20261209.db`), one `pre_migration_20261207_080727.db` (keep 1).
- Freed exactly one verified **obsolete** deploy backup, `backups/pre_deploy_2.58.336_20261208T193426Z.db` (9,726,017,536 B; regular file, no sidecars, 2.58.336 — two versions back and the one retention `keep=2` would prune once the new backup existed). The current rollback-capable 2.58.337 pre-deploy backup was preserved. No wildcard, no DB/evidence/media deletion.
- Free after deletion: 19,266,727,936 B (~18G).

## 4. Clean stop, backup, quick_check

- `systemctl stop admin_bot` rc=0; state `inactive`; `MainPID=0`; no bot process remained (`pgrep` matched only itself) — quiesced writer.
- Consistent backup via SQLite backup API with the service stopped:
  - `backups/pre_deploy_2.58.338_20261209T011143Z.db`
  - size **10,388,865,024 B**, 46.5 s, no `-wal`/`-shm` sidecars.
  - `PRAGMA quick_check` = **ok**; `PRAGMA user_version` = **63**; `schema_migrations` = **52 rows, max 63**; 168 tables.
- Free after backup: 8,877,813,760 B (~8.3G).

## 5. Fast-forward-only checkout and manifest

- Repo `.git` owned `adminbot:adminbot`; fetch executed as `adminbot` (`GIT_TERMINAL_PROMPT=0`), rc=0, fetched `origin/release/2.58.338-corrective` at the exact SHA.
- `git merge-base --is-ancestor d34ffa56 HEAD` = true **before and after** checkout; 7 commits ahead; no reset, no force.
- Checkout: `git checkout -b release/2.58.338-corrective --track origin/release/2.58.338-corrective`; observed HEAD = exact SHA, tree = exact tree, tracked tree clean.
- Manifest written by `tools/release_manifest.py --effect deploy` **before restart**:
  - `deployed_sha=9a166dad...`, `version=2.58.338`, `release_branch=release/2.58.338-corrective`, `dirty_tracked=false`, `previous_sha=d34ffa56...`, `previous_version=2.58.337`, `deployed_at=2026-12-09T01:16:34Z`.
- No DDL/migration ran: schema `user_version` 63 → 63. No settings reset, no prompt/media change.

## 6. Restart and observed identity

- One `systemctl restart admin_bot`, rc=0.
- Unit: `active`, **MainPID 1491125**, **NRestarts 0**, **ExecMainStatus 0**, ActiveEnterTimestamp `2026-12-09 01:16:34 UTC`.
- Observed HEAD `9a166dad44c5f3bf767cf7fb9e2ac0ecf569d5c2`, tree `6e5c29a47c9ade8cf21c124f2cce65364ac736e6`, branch `release/2.58.338-corrective`, tracked status empty; `APP_VERSION = "2.58.338"`.
- Deployed identity is also exposed by the manifest above.

## 7. Health, schema, imports

- `/healthz` local `http://127.0.0.1:8000/healthz` — **2/2 HTTP 200** `{"status":"ok","version":"2.58.338"}`.
- `/healthz` public `https://admin-bot.duckdns.org/healthz` — **2/2 HTTP 200** `{"status":"ok","version":"2.58.338"}`.
- DB: `user_version=63`, `schema_migrations=(52, 63)`, 168 tables, live `quick_check=ok`.
- Startup log: `[database] migrations: start | current user_version=63 | pending=[]` followed by `migrations: complete | user_version=63 | total 0.0s`.
- Imports: `venv/bin/python -c "import bot"` → rc 0, `imports ok` (application import tree loads on the deployed checkout).

## 8. PRE == POST invariants (safe hashes/counts, no secrets)

| Item | PRE (`d34ffa56`) | POST (`9a166dad`) | Result |
| --- | --- | --- | --- |
| Prompt factory fingerprint / blocks / seal | `d4410e69287b` / 121 / `{}` | `d4410e69287b` / 121 / `{}` | equal |
| Media tree (relative names+sizes hash / files / bytes) | `b7e621d69a83ba2cb55684ffbf8d1edda8689e7deedf06fab79f5b4bf6496999` / 68 / 104,815,243 | same | equal |
| `config/chat_settings_seed.json` sha256 | `654892a82187342978393b626afe71242aaff4d3580e70fb8dab57b1fd281911` | same | equal |

No settings table exists in SQLite (168-table inventory has only FTS `*_config` internal tables); runtime settings rows were not written by this release, and the delta contains no settings/prompt/media/DDL change.

## 9. Errors after restart

`journalctl` since 01:16:30 UTC had 5 `ERROR|CRITICAL|Traceback` lines, all pre-existing typed/external and outside the changed paths:

- `random.ibm_job` → `mca_random_source.IbmError code=invalid_instance` (IBM Quantum API token/instance mismatch) at 01:16:50.
- `anticliche_worker` fetch `sources_unavailable` / `wikipedia` at 01:21:47 (scheduled first run after start; external source unavailable).

No new error in `ShopVoteLifecycle` result delivery, shop panel status, `derive_simple_steps`/`get_current_state`, router, or migrations. The earlier `mca_experience_jobs` timeout signature did not recur after this restart; it remains a known pre-existing baseline condition.

## 10. Disk audit/cleanup and retention after deploy

- `manage.py disk audit` after deploy: `deploy_backup` 2 files / 20,154,978,304 B (new 2.58.338 + 2.58.337), `db_backup` 1 / 9,766,711,296 B (today), `pre_migration` kept, `other` 24 files / 19,204,697,306 B.
- `manage.py disk cleanup --apply`: **deleted=0, bytes_freed=0, skipped=0, errors=0** — correct, because `deploy_backup` keep=2 is already satisfied by the 2.58.338 and 2.58.337 backups.
- `/` after: **99G total, 86G used, 8.3G free (92%)**. No wildcard or broad cleanup, no DB/evidence/media removal.
- Kept backups include `pre_deploy_2.58.338_20261209T011143Z.db`, `pre_deploy_2.58.337_20261208T230725Z.db`, daily `local_database_20261209.db`, and `pre_migration_20261207_080727.db`.

## 11. Rollback readiness (not used)

Code-only rollback is schema-compatible (`user_version`/schema 63 unchanged; no DDL in this release):

```bash
cd /var/www/admin_bot
systemctl stop admin_bot                       # CLEAN STOP / quiesce writers
sudo -u adminbot -H git checkout release/2.58.337-combined   # d34ffa56
sudo -u adminbot -H venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

- `d34ffa56` exists on the target (`git cat-file -t` = commit) and is an ancestor of the deployed HEAD; `origin/release/2.58.337-combined` = `d34ffa56`.
- Full DB restore is available from `backups/pre_deploy_2.58.338_20261209T011143Z.db` (v63, `quick_check=ok`). Data-level restore requires the same clean stop; already-sent Telegram messages are not restored by a code rollback.

## 12. Not performed / residual live acceptance

- No Telegram, browser, shop-order or Stars test was executed in this deployment turn, as instructed.
- Whole release remains **not DONE**. Mandatory live acceptance still pending, on this deployed ref:
  1. moderation result message on a real vote uses the execution-confirmed action/target/term (not the raw proposal text);
  2. a Direct `current_state` question is actually answered through the existing router/authorization path (not merely HTTP health);
  3. the private-DM order card shows the real lifecycle status separately from the actual price for an admin/owner-free order.
- The branch ref on origin is the exact deployed SHA. Any evidence commit for this report is published separately (evidence branch) so it cannot be mistaken for the deployed code SHA.
