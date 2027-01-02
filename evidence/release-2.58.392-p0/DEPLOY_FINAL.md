# Release 2.58.392 — P0 models/keys + unified secret forms: production deployment and verification

**Task:** `P0-ADMIN-RELEASE-2027-01-02`.
**Target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`.
**Deployed commit HEAD:** `2fac582f4a396117e5c48cc0f217fe62ec74eadc`
(tree `8efc81162e5ad95ce2a6e13b56d21b49efb763d3`), branch
`release/2.58.392-p0`; `origin/release/2.58.392-p0` confirmed at the same
SHA before deploy.
**Deployed product/test candidate:** `bb6ea993003ed7889c8e61131331c97a3129890e`
(independently approved; unchanged; release HEAD adds evidence/verdict
metadata only).
**Independent review:** APPROVED / READY_TO_SHIP,
`evidence/release-2.58.392-p0/REVIEW_VERDICT.md`.
**Previous production / rollback target:** 2.58.391
`018e960c1f704eab7ce4de885788242086e2b8ab` (production boot+media;
tree `ae4d22bef903b8a3d13a28c5c209ccf112b5a9e5`,
branch `release/2.58.391-admin-boot`).
**Deployed at:** 2027-01-02T09:03:12Z (final controlled restart after the
concurrent first deployment at 09:02:09Z); healthy at 2027-01-02T09:03:25Z.
**Evidence correction:** this file supersedes the earlier metadata commit
`b1e9b6f21` (which recorded the first concurrent restart/MainPID `4048673`);
final running state is MainPID `4049562` on the same commit.

## Pre-deploy state (2027-01-02T08:55:32Z)

- Host HEAD `018e960c1f704eab7ce4de885788242086e2b8ab` (branch
  `release/2.58.391-admin-boot`), tracked dirty `0`; pre-existing untracked
  paths `.cache/`, `Advanced`, `App`, `Apps` preserved.
- `APP_VERSION=2.58.391`; manifest `.deploy/release.json`:
  `deployed_sha=018e960c1...`, `version=2.58.391`,
  `deployed_at=2026-12-29T04:42:44Z`.
- Service `active`/`running`, MainPID `2247643`, NRestarts `0`,
  ExecMainStatus `0`, ActiveEnter `2026-12-29 04:42:56 UTC`.
- Local `/healthz` and public `https://admin-bot.duckdns.org/healthz`:
  HTTP 200 `{"status":"ok","version":"2.58.391"}`.
- Disk `/dev/vda1`: 99G total, 42G used, **52G free (45%)**.
- SQLite schema: `user_version=68`, `181` tables (read-only check; no
  migration expected).
- Backup `status --verify --json`: `current_verified=true`,
  `verify_error=""`; verified v68 snapshot
  `backups/local_database_current.db.zst` (`created_at`
  `2027-01-02T00:31:44Z`, `size_bytes=3185524373`, sha256
  `e335f0d2470ad6d6ae14194656a438b543da1fd88749b493ec191e4fa5cb1a98`,
  `integrity_check=ok`, `roundtrip=sha256_matched`,
  `source.user_version=68`).
- `backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes --json`: `created=false`, `reused=true`,
  `reason=code_only_release_reused_verified_snapshot`; no new deploy copy.

## Deployment actions

1. `git fetch origin`; `git checkout -B release/2.58.392-p0
   2fac582f4a396117e5c48cc0f217fe62ec74eadc`; exact HEAD/tree confirmed;
   tracked dirty `0`; untracked paths preserved. Product/version blobs match
   `PROVENANCE.md` (e.g. `web/app.js` `310335f267`, `web/index.html`
   `146c4e96a8`, `web/api/routes.py` `16572ee087`, `web/static/app.css`
   `e682e2e851`, `services/llm_client.py` `cc3fe7aa4d`,
   `services/chat_keys.py` `9a6e071295`).
2. `venv/bin/python tools/release_manifest.py` at 2027-01-02T09:02:35Z wrote
   `.deploy/release.json`: `deployed_sha=2fac582f4a...`, `version=2.58.392`,
   `release_branch=release/2.58.392-p0`, `dirty_tracked=false`.
3. Exactly one controlled `systemctl restart admin_bot` by this execution at
   2027-01-02T09:03:12Z, `RESTART_RC=0`; readiness confirmed at
   2027-01-02T09:03:25Z (12 s), MainPID `4049562`.

### Concurrent-deploy anomaly (recorded, resolved safely)

During the pre-deploy backup verification window, a concurrent SSH session
started checkout of the same approved branch at 09:02:09Z and restarted
`admin_bot` at 09:02:24Z (MainPID `4048673`) before this execution completed
its own checkout at 09:02:33Z. Because this execution then rewrote
`.deploy/release.json` at 09:02:35Z (after that earlier process start), the
manifest `deployed_at` would have postdated the running process and produced
`process_predates_deploy` in deploy identity. To restore a consistent
deployment record, one controlled restart at 09:03:12Z was performed against
the unchanged exact commit `2fac582f4a...`; runtime deploy identity then
reported `verified_deployed`. The manifest `previous_sha=2fac582f4a...`
reflects this concurrent action; the actual rollback target remains
`018e960c1f704eab7ce4de885788242086e2b8ab` (2.58.391).

## Post-deploy verification (2027-01-02T09:03:48Z)

| Check | Result |
|---|---|
| Host HEAD / tree / branch | `2fac582f4a396117e5c48cc0f217fe62ec74eadc` / `8efc81162e5ad95ce2a6e13b56d21b49efb763d3` / `release/2.58.392-p0` |
| Host APP_VERSION / tracked dirty | `2.58.392` / `0` tracked; untracked `.cache/`, `Advanced`, `App`, `Apps` preserved |
| Provenance blobs | Key blobs match `PROVENANCE.md`: `web/app.js` `310335f267`, `web/index.html` `146c4e96a8`, `web/api/routes.py` `16572ee087`, `web/static/app.css` `e682e2e851`, `services/llm_probe.py` `cdb3a1e57c`, `services/llm_client.py` `cc3fe7aa4d`, `services/chat_keys.py` `9a6e071295`, `services/status_service.py` `cf8bdcd490`, `services/config_cache.py` `13f2263d14`, `services/youtube_transcript_engine.py` `2e5171746d`, `config/settings.py` `46ac03f676` |
| Media / boot preservation | `git diff 018e960c1 2fac582f4 -- media/` empty; goodmorning files 15–19 present with expected blobs; `boot-watchdog.js` preserved and served with matching hash |
| Root redirect | `GET /` → HTTP 307, `location: /web/` |
| Manifest | `deployed_sha=2fac582f4a...`, `version=2.58.392`, `deployed_at=2027-01-02T09:02:35Z`, `effect=deploy`, `dirty_tracked=false` |
| Unit | `active`/`running`, MainPID `4049562`, NRestarts `0`, ExecMainStatus `0`, ActiveEnter `Sat 2027-01-02 09:03:14 UTC` |
| Runtime deploy identity | `code=verified_deployed`, `reason=""`, `conflict=[]`, deployed/checkout SHA match, `dirty=false` |
| Local `/healthz` | HTTP 200, `cache-control: no-store`, `{"status":"ok","version":"2.58.392"}` |
| Public `https://admin-bot.duckdns.org/healthz` (from VPS) | HTTP 200, `{"status":"ok","version":"2.58.392"}` |
| `/api/health` (no auth) | HTTP 200 `{"status":"ok"}` |
| `/api/status`, `/api/config`, `/api/config/keys/status`, `/api/config/keys/own`, `/api/model-routing`, `/api/access/chats`, `/api/me` (no auth) | HTTP 401 `{"detail":"missing init data"}` — routes mounted, auth/RBAC intact |
| Admin shell `/web/` | HTTP 200, 1,924,505 bytes; served HTML has version `2.58.392`, `/web/app.js?v=2.58.392&h=6569b3dafcd8`, `secret-field` markers (40), `data-provider-cancel` (5), `data-block-save-error` (4) |
| `/web/app.js` | HTTP 200, 3,665,340 bytes, sha256 `6569b3dafcd84717f045ed7ef2b626ba423f6d41535a33a4977154e24afbe9e5` (matches deployed file) |
| `/static/app.css` | HTTP 200, 606,932 bytes, rendered sha256 `9c3cd4ea4fa186efa8812267bae60f165252314a31a3b5c87afaa5c1453c204d`, version `2.58.392` present |
| `/static/boot-watchdog.js` | HTTP 200, 4,883 bytes, sha256 `d9d8201d16d992eac4832fef6b0b34bab513a5c8f6a53bcecdd228dedeac9406` (preserved 2.58.391 asset), `__adminbotBootRetry`/`__adminbotBootStage` markers present |
| SQLite schema after boot | `user_version=68`, `181` tables (unchanged, no migration) |
| Startup journal | New PID 4049562: `Bot started, listening for messages...` 09:03:24Z; `[webapp] lifespan started \| pg_available=True` 09:03:24Z |
| Startup journal anomaly (pre-existing, first concurrent restart) | At 09:02:36Z background `operation_id=random.source` failed with IBM Quantum account blocked (`IbmError`); identical failure occurred on previous PID 2247643 at prior startup 2026-12-29 04:43:05Z. Not a deploy regression; final service healthy. |
| Journal `err..crit` since final restart | **0 entries** |
| `manage.py disk audit` | db_backup 1 × 3.0 GiB, facts_export 1 × 14.5 MiB, jsonl_retention 5 × 31.8 KiB, other 22 × 263 KiB; total 3.0 GiB; forecast 3.3 GiB/30d |
| `manage.py disk cleanup --apply` | `deleted=0 bytes_freed=0 skipped=0 errors=0` |
| Disk after deploy | 99G total, 42G used, **52G free (45%)** |
| Backup after deploy | `current_verified=true`, `verify_error=""`; verified v68 snapshot still present and reusable |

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
`backups/local_database_current.db.zst` remains available for full restore if
ever needed.

## Honest limitations

- Verification covered exact identity, service state, version, provenance
  blobs, media/boot preservation, served changed admin shell/assets, root
  redirect, auth route sanity, runtime deploy identity, schema preservation,
  backup verification/rollback readiness and disk hygiene. No schema/DDL,
  production keys/settings, prompts/personality or tariffs were changed.
- Full `backup verify` decompression/roundtrip was not re-run end-to-end as
  part of this delivery; existing verified manifest state
  (`current_verified=true`, `verify_error=""`, verified 2027-01-02T00:31:44Z)
  and code-only `backup ensure` reuse were relied upon. No new backup copy was
  created.
- Public healthz was checked from the VPS itself because container DNS for
  `admin-bot.duckdns.org` may be unavailable; no service failure is inferred
  from container DNS.
- Real Telegram Mini App/browser UI, live providers, Stars and paid calls were
  not exercised in production; rendered-UI/boot checks remain those of the
  independent review (local Playwright/simulation). No production settings or
  provider keys were modified.
- Deployment window had a concurrent restart by another session (documented
  above); final running process is this execution's controlled restart on the
  exact approved commit.

## Acceptance scenarios (evidence map)

- `models-runtime`: independent review APPROVED/READY_TO_SHIP on product/test
  candidate `bb6ea9930` (`REVIEW_VERDICT.md`) with clean-candidate executor
  25/25 BYOK/resolver/embedding hot-path tests + 7/7 UI/contract tests; production
  serves 2.58.392 admin shell/API routes with auth intact.
- `secret-forms`: unified secret-field markers present in served `/web/`
  (`secret-field` markers 40) and contract tests; P0-3 independent Playwright
  evidence (8/8 scenarios × 11 flags, desktop/mobile) applies because `web/` is
  unchanged from `92b46f6f6` to `bb6ea9930`/`2fac582f4`.
- `boot-preserved`: `git diff 018e960c1 2fac582f4 -- media/` empty; goodmorning
  15–19 present; `boot-watchdog.js` served with matching hash; boot tests 12
  passed on the candidate.
- `visual-quality`: scopes `admin-models-ui`, `admin-secret-forms` independently
  approved in `REVIEW_VERDICT.md`; prior independent visual/Playwright evidence
  remains applicable (UI/CSS/app.js unchanged); production serves the same
  assets (hashes recorded above).
- `production-verification`: deployed HEAD `2fac582f4`, APP_VERSION `2.58.392`,
  unit active, local/public `/healthz` 200, schema v68 unchanged, disk/backup
  verified, rollback target `018e960c1` present (see Post-deploy verification).
