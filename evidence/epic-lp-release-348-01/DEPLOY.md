# EPIC-LP-RELEASE-348-01 — production deployment (2.58.348)

- **Role:** DevOps (authorized production delivery)
- **Date (UTC):** 2026-12-14, deploy window 18:03–18:52
- **Result:** **PASS (with honest notes)** — exact approved candidate deployed, migrated to
  v64, healthy; rollback ref and verified backups preserved.
- **Candidate / deployed HEAD:** `1fa059a40d4d141e78821edc6cba1ba034c58bac`
- **Deployed tree:** `d2c0688fcff0e81d217373e378ddde69105a63bb`
  (code product `0e2edcdda0adadb97ca119e54da4aecea3046df9`, product tree
  `6865f72d18183cf0b5cf73a5c9ef5f8f9349be77`; evidence child adds REVIEW.md)
- **Branch on host:** `release/2.58.348-lp-fixes`
- **Remote ref verified:** `git ls-remote origin refs/heads/release/2.58.348-lp-fixes`
  = `1fa059a40d4d141e78821edc6cba1ba034c58bac` (remote ref not moved)
- **Previous deployed / rollback ref:** `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` (2.58.347)
- **Target:** `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`
- No commit, push, branch move or release-branch modification was performed by this stage.

## 1. Pre-deploy recon (read-only)

| Check | Actual |
|---|---|
| `HEAD` / tree / branch | `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` / `3c1c32238f2a9aa9236cb82422c66f37996cbc26` / `release/2.58.347-lp-fixes` |
| Tracked status | clean; 5 pre-existing untracked paths preserved: `.cache/`, `Advanced`, `App`, `Apps`, `pre_migration_20261201_214957.db-journal` |
| Unit | `active/running`, MainPID `3833892`, NRestarts `0`, ExecMainStatus `0` |
| Health | local `/healthz` 200 `{"status":"ok","version":"2.58.347"}`; public 200 same |
| Live DB | `local_database.db` 12,418,703,360 B (WAL 16,677,792 B), `user_version=63`, max `schema_migrations=63`, tables `170`, `action_directive_events` rows `0`, columns without `content_json` |
| Disk | 99G total, 20,223,807,488 B free |
| Backups | daily `local_database_20261214.db` (11,439,009,792 B); `pre_deploy_2.58.346_...` (11,819,749,376 B); `pre_deploy_2.58.338_...` (10,388,865,024 B); `pre_migration_20261207_080727.db` (9,268,297,728 B) |
| `.env` sha256 | `cd9a6260b8e2e122924a2b493410e2d49beec9f49ad51ab1d723872b6d934442` (8348 B) |

Candidate ancestry checked locally and on host: `aa245e0ca` is an ancestor of `1fa059a40`;
version constants read on host after checkout: `APP_VERSION = 2.58.348`,
`SHOP_SCHEMA_VERSION = 55`, migration head `64`
(`directive_event_content_v64`).

## 2. Space preparation and pre-deploy backup

Migration v64 runs the existing startup backup-guard
(`services/memory_backup.py::migration_backup`), which requires free space
≥ `(db_size + wal) × 2.0` ≈ **24.87 GB** before `VACUUM INTO`. Available space was
18.8 GiB, so obsolete copies were rotated **before** restart per the existing retention
policy (deploy keep=2, pre-migration keep=1), without touching daily or current rollback
copies:

- removed `backups/pre_deploy_2.58.338_20261209T011143Z.db` (10,388,865,024 B; third
  newest deploy copy) + its `-shm`/`-wal`;
- removed `backups/pre_migration_20261207_080727.db` (9,268,297,728 B; 7-day-old
  pre-migration copy superseded by the new guard copy);
- preserved daily `local_database_20261214.db`, `pre_deploy_2.58.346_...`, facts and
  history JSONL.

Fresh pre-deploy backup created via SQLite `VACUUM INTO` from a read-only URI while the
service was running (WAL-consistent, same mechanism as the daily backup):

- **Path:** `/var/www/admin_bot/backups/pre_deploy_2.58.348_20261214T180545Z.db`
- **Size:** 11,747,778,560 B, owner `adminbot:adminbot`, mode `640`
- **SHA-256:** `ca361c2da79956a084f777d4cfcf8d0ed94f619a9156fcf67518acf9317b60ab`
- **Verification (read-only reopen):** `PRAGMA integrity_check = ok`,
  `user_version = 63`, `schema_migrations max = 63`, `action_directive_events = 0 rows`,
  tables `170`, columns without `content_json`.
- Migration backup-guard created `/var/www/admin_bot/pre_migration_20261214_181920.db`
  (11,694,288,896 B, `adminbot:adminbot`, read-back by code + independently verified
  `integrity_check = ok`, `user_version = 63`).

Free space before restart: **28,057,632,768 B** (guard passed).

## 3. Checkout, manifest, restart

- `git fetch origin +refs/heads/release/2.58.348-lp-fixes:refs/remotes/origin/release/2.58.348-lp-fixes`
  → `1fa059a40d4d141e78821edc6cba1ba034c58bac` exact.
- `git checkout -B release/2.58.348-lp-fixes 1fa059a40d4d141e78821edc6cba1ba034c58bac`
  (no force/reset; tracked tree clean; the same 5 untracked paths preserved).
- `venv/bin/python tools/release_manifest.py` (2026-12-14T18:18:50Z):

```json
{"deployed_at": "2026-12-14T18:18:50.567554Z",
 "deployed_sha": "1fa059a40d4d141e78821edc6cba1ba034c58bac",
 "dirty_tracked": false, "effect": "deploy",
 "previous_sha": "aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a",
 "previous_version": "2.58.347",
 "release_branch": "release/2.58.348-lp-fixes",
 "schema": 1, "version": "2.58.348"}
```

- Exactly one `systemctl restart admin_bot` at 2026-12-14T18:19:03Z, exit 0.
- Startup ran `[database] migrations: start | current=63 | pending=[64]` → backup-guard
  `VACUUM INTO` + read-back took **727.9 s** → `migration v64 applied` →
  `migrations: complete | user_version=64`. Health became available 760 s after restart
  (service was not serving during the synchronous backup guard). Final unit:
  `active/running`, MainPID `3894625`, NRestarts `0`, ExecMainStatus `0`.

## 4. Post-deploy verification

| Check | Actual |
|---|---|
| Host `HEAD` / tree / branch | `1fa059a40d4d141e78821edc6cba1ba034c58bac` / `d2c0688fcff0e81d217373e378ddde69105a63bb` / `release/2.58.348-lp-fixes` |
| Tracked status | clean; the same 5 untracked paths preserved |
| `.env` sha256 | `cd9a6260b8e2e122924a2b493410e2d49beec9f49ad51ab1d723872b6d934442` (unchanged) |
| Local `/healthz` | 200 `{"status":"ok","version":"2.58.348"}` |
| Public `https://admin-bot.duckdns.org/healthz` | 200 `{"status":"ok","version":"2.58.348"}` |
| `/api/health` | 200 `{"status":"ok"}` |
| DB `PRAGMA user_version` | **64** |
| `schema_migrations` | `(64, 'directive_event_content_v64')`, max `64`; v62/v63 preserved |
| `action_directive_events.content_json` | present; `TEXT NOT NULL DEFAULT '{}'` (`table_info`: notnull=1, dflt=`'{}'`, pk=0) |
| Existing event rows | `0` (additive; no rows rewritten) |
| Tables count | `170` before and after — no unexpected DDL |
| Shop schema | `services.shop_store.SHOP_SCHEMA_VERSION = 55` |
| Version constants | `APP_VERSION = 2.58.348`, migration head `64` |
| Served app assets | `/web/` 200 with `app.js?v=2.58.348`; `/web/app.js?v=2.58.348` 200 (3,135,808 B) contains `Транспортный таймаут модели` (1), old `15 с (по умолчанию)` absent (0); served sha256 `6f32ad1809d9a8ea051977fda07c8cd8c9e47f41a8861049c35f3d893738abce` == candidate blob |
| Other candidate file hashes match | `config/settings.py` `68f7d304...`, `services/database.py` `e2b3c600...`, `services/managed_directives.py` `213ff7a6...` |
| Startup settings/prompts | `starter bot_settings seeded: 492 (ON CONFLICT DO NOTHING)`; owner custom keys logged `CONFIG_MIGRATION_CUSTOM_PRESERVED`; `prompt_release ... changed=0 retired=2`; no reset observed |

## 5. Journal (since restart)

- `database is locked` **0**, `CRITICAL` **0**, `ImportError`/`ModuleNotFoundError` **0**.
- Pre-existing external **QRNG IBM Quantum** error (`IbmError code=invalid_instance`)
  present at startup (3 traceback occurrences); module `services/mca_random_source.py`
  unchanged by candidate.
- During the 12-minute migration guard, `loop_lag_watchdog` logged warnings and
  faulthandler thread dumps showing the event loop blocked in
  `memory_backup.py::_read_back` / `migration_backup` (expected consequence of the
  synchronous `VACUUM INTO` guard), not exceptions.
- One **new-in-journal** aiogram update error at 18:32:28:
  `InterfaceError: bad parameter or other API misuse` from
  `services/shop_panel_store.py:1675::_fetch_active_read` (shared `_read_conn` used
  from `asyncio.to_thread` filter `handlers/shop_panel.py::_has_pending_session`).
  **Unchanged code:** `services/shop_panel_store.py` has no diff between `aa245e0ca`
  and `1fa059a40`; the read connection was introduced earlier in 2.58.326
  (`60a99b333`). It occurred once (one update dropped in the routing filter); service
  remained healthy and subsequent updates processed. Counted as a pre-existing latent
  observation, not a candidate regression; rollback to 2.58.347 would not remove it.
- Background external warnings also seen (same categories existed before restart):
  `mca16 semantic batch failed — retry next pass` (2 post vs 503 pre), anticliche
  Wikipedia `sources_unavailable` (10 pre). No recurrence of the update error after
  18:32:28; last traceback at 18:49:44 was the external mca16 retry.

## 6. Smoke on deployed checkout

Run on `/var/www/admin_bot` at deployed HEAD as user `adminbot` with
`ADMINBOT_SKIP_DOTENV=1` (root conftest), `PYTHONDONTWRITEBYTECODE=1`,
`-p no:cacheprovider`; all tests use temp/in-memory SQLite (no production DB writes):

| Group | Result |
|---|---|
| Pricing r6: `tests/test_moderation_target_edit_stage_panel.py` | **24 passed** |
| Event context: `tests/test_shop_task_event_context_01.py` | **12 passed** |
| Version/schema callers: `test_webapp_hotfix6_round1025.py`, `test_shop_claims_conflict.py`, `test_shop_durable.py` | **99 passed** |
| Limits affected 9-suite set (same command as approved review) | **252 passed, 6 failed** — same 6 base-identical node IDs recorded in approved evidence (`test_p0_l1_model_switch` 2, `test_selfdiag_corrective_research` 4) |
| Direct constant check | `version 2.58.348`, `shop 55`, `head 64` |

## 7. Disk / hygiene

- `venv/bin/python manage.py disk audit`: total 32.6 GiB
  (`db_backup 1 × 10.7 GiB`, `deploy_backup 2 × 21.9 GiB`, facts 11.7 MiB, other 293.9 KiB).
- `venv/bin/python manage.py disk cleanup --apply`:
  `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- Final disk: `/dev/vda1 99G 79G 16G 84%` (16,249,552,896 B free).
- Kept: `backups/pre_deploy_2.58.348_20261214T180545Z.db` (new rollback anchor),
  `backups/pre_deploy_2.58.346_...`, daily `local_database_20261214.db`,
  guard `pre_migration_20261214_181920.db`.
- Test temp `/tmp/pytest-of-adminbot` removed; pre-existing `/tmp/pytest-of-root`
  (06:28 UTC, not created by this stage) left untouched.
- One of my own timed-out read-only `PRAGMA quick_check` processes (`venv/bin/python -`,
  PID 3903846/3903783) was identified and terminated; confirmed no leftover process.
  Only service process remains: PID `3894625`, PPID 1, user `adminbot`,
  `venv/bin/python /var/www/admin_bot/bot.py`.
- No staging copies `/tmp/predeploy-*`, `/tmp/pre_deploy_*`, `/tmp/pre_t*`.

## 8. Rollback readiness (not executed)

- Ref `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` present on host (`git cat-file -t` = commit).
- Old 2.58.347 migration runner has max step `63`; on a `user_version=64` DB it has no
  pending steps and does not refuse a higher `user_version`. Old
  `managed_directives.py` reads `SELECT event_key, chat_id, user_id, message_id ...`
  (explicit columns, never touches `content_json`). Code-only rollback is valid on v64;
  no down-migration and no data/schema rollback.
- Procedure if needed (after clean stop/quiesce):
  `git checkout -B release/2.58.347-lp-fixes aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` →
  `venv/bin/python tools/release_manifest.py --effect rollback` →
  one `systemctl restart admin_bot`.
- If a full DB restore is chosen instead, the verified pre-v64 copy is
  `backups/pre_deploy_2.58.348_20261214T180545Z.db` (any post-deploy rows/events would be
  lost as with any snapshot restore). The automatic guard copy
  `pre_migration_20261214_181920.db` is also verified `integrity_check=ok`,
  `user_version=63`.

## 9. Gaps / honest limitations

- No live Telegram/Stars/paid checks were run by this stage (explicitly out of scope);
  only deployed health/identity, served assets, DB/schema and isolated tests.
- Real-model semantic S3 and official Telegram rendering remain unverified per the
  approved review; not claimed here.
- A full live `PRAGMA quick_check` on the 12 GB DB did not finish within the 240 s
  command timeout (aborted/killed); pre-deploy and migration-guard copies passed full
  `integrity_check = ok`, and live schema/rows are readable. No corruption signal.
- Startup downtime was ~12.7 min because the existing migration backup-guard runs a
  synchronous 11.7 GB `VACUUM INTO` + read-back in the event loop before serving; this is
  existing platform behavior, noted for future DDL releases (guard requires ≥ 2× DB free
  space; disk has 16 GiB free after deploy).
- One non-QRNG update error occurred as described in §5 in code unchanged by this release.

**Evidence files:** SSH transcripts saved under `/tmp/opencode/epic-lp-deploy-348/`
(`recon*.txt`, `stage1-backup.txt` … `stage10-stat.txt`). No secrets were printed into
this report.
