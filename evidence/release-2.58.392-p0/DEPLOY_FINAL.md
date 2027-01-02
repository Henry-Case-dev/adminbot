# Release 2.58.392 — P0 models/keys + unified admin secrets: production deployment and verification

**Task:** `P0-ADMIN-RELEASE-2027-01-02` (P0).
**Target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`.
**Deployed commit HEAD:** `2fac582f4a396117e5c48cc0f217fe62ec74eadc`
(tree `8efc81162e5ad95ce2a6e13b56d21b49efb763d3`), branch
`release/2.58.392-p0`; pushed to `origin` at this exact SHA before deploy.
**Deployed product/test candidate:** `bb6ea993003ed7889c8e61131331c97a3129890e`
(approved, unchanged); `2fac582f4` differs only by evidence/review metadata
(`git diff --name-only bb6ea9930 2fac582f4` → evidence only).
**Independent review:** APPROVED / READY_TO_SHIP,
`evidence/release-2.58.392-p0/REVIEW_VERDICT.md`.
**Previous production / rollback target:** 2.58.391 product
`018e960c1f704eab7ce4de885788242086e2b8ab` (tree
`ae4d22bef903b8a3d13a28c5c209ccf112b5a9e5`, branch
`release/2.58.391-admin-boot`, including boot evidence `9d97e9546` and
goodmorning media `018e960c1`).
**Deployed at:** 2027-01-02T09:02:09Z; healthy at 2027-01-02T09:02:34Z.

## Pre-deploy state (2027-01-02T08:55–09:02Z)

- Host HEAD `018e960c1f704eab7ce4de885788242086e2b8ab`, tree
  `ae4d22bef903b8a3d13a28c5c209ccf112b5a9e5`, branch
  `release/2.58.391-admin-boot`; APP_VERSION `2.58.391`; tracked tree clean;
  pre-existing untracked paths `.cache/`, `Advanced`, `App`, `Apps` preserved.
- Manifest before deploy: deployed_sha `018e960c1f704eab7ce4de885788242086e2b8ab`,
  version `2.58.391`, release_branch `release/2.58.391-admin-boot`,
  deployed_at 2026-12-29T04:42:44Z.
- Service `active`/`running`, MainPID `2247643`, NRestarts `0`, ExecMainStatus
  `0`; local `http://127.0.0.1:8000/healthz` and public
  `https://admin-bot.duckdns.org/healthz` HTTP 200
  `{"status":"ok","version":"2.58.391"}`.
- SQLite schema before deploy: `user_version=68`, 181 tables.
- Disk `/dev/vda1`: 99G total, 42G used, **52G free (45%)**.
- Backup state: `current_verified=true`, `verify_error=""`; verified v68
  code-only-compatible snapshot `backups/local_database_current.db.zst`
  (created 2027-01-02T00:31:44Z, 3,185,524,373 bytes, sha256
  `e335f0d2470ad6d6ae14194656a438b543da1fd88749b493ec191e4fa5cb1a98`,
  manifest sqlite integrity_check `ok`, roundtrip sha256 matched,
  source user_version 68).
- `backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes --json` → `created=False`, `reused=True`,
  rc 0, reason `code_only_release_reused_verified_snapshot`; existing snapshot
  reused, no new full copy created.

## Deployment actions

1. `git fetch origin release/2.58.392-p0`; `FETCH_HEAD` =
   `2fac582f4a396117e5c48cc0f217fe62ec74eadc`; `git checkout -B
   release/2.58.392-p0 2fac582f4a396117e5c48cc0f217fe62ec74eadc`;
   tracked dirty 0 before and after; untracked files preserved; exact
   HEAD/tree confirmed.
2. `venv/bin/python tools/release_manifest.py` at 2027-01-02T09:02:09Z wrote
   `.deploy/release.json`:
   `deployed_sha=2fac582f4a396117e5c48cc0f217fe62ec74eadc`, `version=2.58.392`,
   `previous_sha=018e960c1f704eab7ce4de885788242086e2b8ab`, `previous_version=2.58.391`,
   `release_branch=release/2.58.392-p0`, `dirty_tracked=false`.
3. Exactly one `systemctl restart admin_bot` at 2027-01-02T09:02:09Z,
   `RESTART_RC=0`. Unit `ActiveEnterTimestamp` 2027-01-02T09:02:24Z;
   readiness confirmed at 2027-01-02T09:02:34Z.

## Post-deploy verification (2027-01-02T09:02:24–09:04Z)

| Check | Result |
|---|---|
| Host HEAD / tree / branch | `2fac582f4a396117e5c48cc0f217fe62ec74eadc` / `8efc81162e5ad95ce2a6e13b56d21b49efb763d3` / `release/2.58.392-p0` |
| Host APP_VERSION / tracked dirty | `2.58.392` / `0` tracked |
| Provenance blobs | 11/11 match `PROVENANCE.md` (`web/app.js 310335f...`, `web/index.html 146c4e9...`, `web/api/routes.py 16572ee...`, `web/static/app.css e682e2e...`, `services/llm_probe.py cdb3a1e...`, `services/llm_client.py cc3fe7a...`, `services/chat_keys.py 9a6e071...`, `services/status_service.py cf8bdcd...`, `services/config_cache.py 13f2263...`, `services/youtube_transcript_engine.py 2e51717...`, `config/settings.py 46ac03f...`) |
| Media / boot preservation | `git diff 018e960c1 2fac582f4 -- media/` empty; goodmorning files 15–19 present with expected sizes; untracked `.cache/`, `Advanced`, `App`, `Apps` still present |
| Unit | `active`/`running`, MainPID `4048673`, NRestarts `0`, ExecMainStatus `0` |
| Local `/healthz` | HTTP 200, `cache-control: no-store`, `{"status":"ok","version":"2.58.392"}` |
| Public `https://admin-bot.duckdns.org/healthz` | HTTP 200, same JSON |
| SQLite schema after boot | `user_version=68`, 181 tables (unchanged, no migration) |
| Served `/web/` admin shell | HTTP 200 (1,924,505 bytes), `meta name="app-version" content="2.58.392"`, 41 matches for `model-picker-tpl`/`secret-field` markers |
| Served `/web/app.js` | HTTP 200 (3,665,340 bytes); sha256 `6569b3dafcd84717f045ed7ef2b626ba423f6d41535a33a4977154e24afbe9e5` matches deployed file |
| Served `/static/app.css` | HTTP 200 (606,932 bytes); rendered font URL `material-symbols-rounded.woff2?v=2.58.392` |
| Served `/static/boot-watchdog.js` | HTTP 200 (4,883 bytes); sha256 `d9d8201d16d992eac4832fef6b0b34bab513a5c8f6a53bcecdd228dedeac9406` matches deployed file; contains `__adminbotBootRetry`/`__adminbotBootStage` |
| `/api/health` (no auth) | HTTP 200 `{"status":"ok"}` |
| `/api/status`, `/api/access/chats`, `/api/me`, `/api/config` (no auth) | HTTP 401 `{"detail":"missing init data"}` — routes mounted, auth/RBAC intact |
| Startup journal (new PID 4048673) | Scheduler/workers started; `Bot started, listening for messages...` 09:02:32Z; `[webapp] lifespan started \| pg_available=True` 09:02:33Z |
| Startup journal anomaly (pre-existing) | At 09:02:36Z background `operation_id=random.source` failed with IBM Quantum account blocked (`IbmError`, `Cannot log in to the account because it is blocked`); identical failure occurred on previous PID 2247643 at its prior startup 2026-12-29 04:43:05Z. Not a deploy regression; service healthy. `journalctl -p err..crit` since restart returned no entries. |
| Root redirect | `GET /` → HTTP 307, `location: /web/`; no settings/keys mutated during verification |
| `manage.py disk audit` | db_backup 1 × 3.0 GiB, facts_export 1 × 14.5 MiB, jsonl 5 × 31.8 KiB, other 22 × 263.0 KiB; total 3.0 GiB; forecast 3.3 GiB/30d |
| `manage.py disk cleanup --apply` | `deleted=0 bytes_freed=0 (0.0 B) skipped=0 errors=0` |
| Disk after deploy | 99G total, 42G used, **52G free (45%)** |
| Backup after deploy | `current_verified=true`, `verify_error=""`; snapshot sha256 `e335f0d...` unchanged; ensure reused existing verified v68 snapshot (no new copy) |

## Rollback (prepared, NOT executed)

Code-only rollback to production 2.58.391
`018e960c1f704eab7ce4de885788242086e2b8ab`, branch
`release/2.58.391-admin-boot`, schema unchanged v68, data preserved:

```
cd /var/www/admin_bot
git checkout -B release/2.58.391-admin-boot 018e960c1f704eab7ce4de885788242086e2b8ab
venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

Verified rollback branch/commit exists on host
(`git rev-parse release/2.58.391-admin-boot` =
`018e960c1f704eab7ce4de885788242086e2b8ab`). Verified v68 snapshot
`backups/local_database_current.db.zst` remains available for full restore
if ever needed.

## Honest limitations

- Deployment verification covers exact identity/tree, manifest, service
  health, version, changed web assets served from production, API mount/auth
  sanity, schema preservation, backup reuse/verification state, media
  preservation and disk hygiene. No DDL or production settings/keys changes
  occurred; no real Telegram, paid provider, Stars or live user actions were
  performed.
- Full `backup verify` decompression/roundtrip was not re-run end-to-end as
  part of this delivery; existing verified manifest state
  (`current_verified=true`, `verify_error=""`, verified 2027-01-02T00:31:44Z)
  and code-only `backup ensure` reuse were relied upon. No new backup copy was
  created.
- No live Android Telegram Mini App or external network client rendering was
  verified as part of this production deploy; local simulated UI checks are
  recorded in the independent review evidence.
