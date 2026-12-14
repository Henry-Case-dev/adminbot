# EPIC-LP-RELEASE-01 — production deployment 2.58.347

- **Role:** DevOps (controlled deployment stage)
- **Date (UTC):** 2026-12-14, manifest 15:07:46Z, service restart/start 15:07:49Z, settle check ~15:09Z
- **Target:** VPS `192.255.209.205`, `/var/www/admin_bot`, systemd unit `admin_bot`
- **Result:** **PASS** — exact approved commit deployed, active and healthy; code-only rollback ready.
- **Deployed candidate / deployed commit:** `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a`
- **Deployed tree:** `3c1c32238f2a9aa9236cb82422c66f37996cbc26`
- **Branch:** `release/2.58.347-lp-fixes`
- **Previous deployed:** `70a34a62db228831c9209329a904a34441e6eb29` / tree `48880cc89af303e7b97871d70cf917c112d42e60` (2.58.346)
- **Remote release ref checked before deploy:** `refs/heads/release/2.58.347-lp-fixes` = `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` (exact match)
- **Version / schema:** `APP_VERSION` 2.58.347; global `PRAGMA user_version` 63; `SHOP_SCHEMA_VERSION` 55; no new DDL/migrations.
- **Production code modified by this stage:** none beyond the approved candidate checkout and `.deploy/release.json`. No push, no master merge, no real Stars/payments, no Telegram messages.

## 1. Pre-deploy recon (read-only)

| Check | Result |
|---|---|
| Host / user | `root@192.255.209.205` via authorized deploy credentials; secret values not printed or persisted in this report |
| HEAD / tree / branch | `70a34a62db228831c9209329a904a34441e6eb29` / `48880cc89af303e7b97871d70cf917c112d42e60` / `release/2.58.346-living-personality` |
| Tracked tree | clean (`0` tracked changes); 5 pre-existing untracked paths preserved unchanged (`.cache/`, `Advanced`, `App`, `Apps`, `pre_migration_20261201_214957.db-journal`) |
| Rollback refs | `70a34a62…` available; host branch `release/2.58.346-living-personality` = `70a34a62…` |
| Version / schema constants | `APP_VERSION=2.58.346`, `SHOP_SCHEMA_VERSION=55`; read-only SQLite `PRAGMA user_version=63`; reservation tables `shop_moderation_pricing_reservations` and `shop_moderation_pricing_reservation_contributions` both 0 rows; `shop_orders` 84 rows; legacy empty-order reservation rows 0 |
| Service | `admin_bot` active/running, MainPID `3130792`, `NRestarts=0`, `ExecMainStatus=0`, user `adminbot`, one bot process |
| Health | local `http://127.0.0.1:8000/healthz` 200 `{"status":"ok","version":"2.58.346"}`; public `https://admin-bot.duckdns.org/healthz` 200 same; `/api/health` 200; `/api/status` unauth 401 |
| Disk | `/dev/vda1` 99G total, 74G used, 21G free (79%) |
| Existing backups/anchors | daily `backups/local_database_20261214.db` (11G, 2026-12-14 00:06), `pre_deploy_2.58.346_20261213T024223Z.db` (12G), `pre_deploy_2.58.338_20261209T011143Z.db` (9.7G); deploy_backup pool count=2, policy keep=2 already satisfied |
| Manifest before | `.deploy/release.json`: `deployed_sha=70a34a62…`, version `2.58.346`, previous `d9cb8af…` / 2.58.345 |
| `.env` anchor | unchanged baseline: mode 600, size 8348, mtime 1796554147; SHA-256 recorded internally for pre/post comparison |

## 2. Checkout, manifest and restart

Pre-state assertions passed before any change (exact base HEAD/tree, tracked clean, rollback branch at base, remote release ref exact candidate, ancestor OK).

```
git ls-remote origin refs/heads/release/2.58.347-lp-fixes   # aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a
git fetch --no-tags origin refs/heads/release/2.58.347-lp-fixes
git merge-base --is-ancestor 70a34a62db228831c9209329a904a34441e6eb29 aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a  # OK
git checkout -b release/2.58.347-lp-fixes 70a34a62db228831c9209329a904a34441e6eb29
git merge --ff-only aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a
venv/bin/python tools/release_manifest.py
systemctl restart admin_bot
```

- Remote fetch advanced cached `origin/release/2.58.347-lp-fixes` `6bc4810a8..aa245e0ca`; FETCH_HEAD exact `aa245e0ca…`. No force, no branch rewrite.
- Rollback branch `release/2.58.346-living-personality` was not moved and still points to `70a34a62…`.
- Post-checkout: tracked clean, 5 pre-existing untracked paths unchanged, `APP_VERSION=2.58.347`, `SHOP_SCHEMA_VERSION=55`, `allow_banned` present in `services/addressee_resolution.py` and `services/participant_directory.py`, `is_reverse_capability` present in `services/shop_moderation_intent.py`, unban test present, README contains `2.58.347`.
- Manifest written: `deployed_sha=aa245e0ca…`, `version=2.58.347`, `effect=deploy`, `previous_sha=70a34a62…`, `previous_version=2.58.346`, `release_branch=release/2.58.347-lp-fixes`, `dirty_tracked=false`, `deployed_at=2026-12-14T15:07:46.179098Z`.
- Exactly one `systemctl restart admin_bot`, `RESTART_RC=0`; local health returned `{"status":"ok","version":"2.58.347"}` 200 after ~9 s.

## 3. Post-deploy verification

| Check | Actual |
|---|---|
| `git rev-parse HEAD` | `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` |
| `git rev-parse HEAD^{tree}` | `3c1c32238f2a9aa9236cb82422c66f37996cbc26` |
| Branch / tracked dirty | `release/2.58.347-lp-fixes` / `0` |
| Version / schema constants | `APP_VERSION=2.58.347`, `SHOP_SCHEMA_VERSION=55` |
| Manifest | `.deploy/release.json` matches candidate/version, `dirty_tracked=false` |
| Service | `active/running`, MainPID `3833892`, `NRestarts=0`, `ExecMainStatus=0`, start 2026-12-14 15:07:49 UTC, user `adminbot`, one bot process; settle re-check unchanged MainPID/NRestarts |
| Local `/healthz` | HTTP 200 `{"status":"ok","version":"2.58.347"}` |
| Public `https://admin-bot.duckdns.org/healthz` | HTTP 200 `{"status":"ok","version":"2.58.347"}` |
| Local `/api/health` | HTTP 200 `{"status":"ok"}` |
| Web routes | `/web/` 200 (contains version `2.58.347` 18 times), `/web/shop` 200 (28191 bytes), `/web/app.js` 200 |
| Auth/RBAC alive | unauthenticated `/api/status` 401, `/api/shop/catalog` 401 |
| DB schema (read-only) | `user_version=63`, reservations 0, contributions 0, shop_orders 84, legacy empty-order reservation rows 0 — identical to pre-deploy; no migration ran |
| `.env` preserved | mode/size/mtime unchanged; pre/post SHA-256 identical (value not printed) |
| Owner settings/config startup | PG log `[pg_db] starter bot_settings seeded: 492 (ON CONFLICT DO NOTHING)` — existing settings/overrides not reset; no config migration or prompt DB rewrite by deploy |
| Journal since 15:07:46 UTC | 289 lines; `Traceback=3`, all in pre-existing `services/mca_random_source.py` IBM/QRNG external error (`IbmError`/`invalid_instance`); `CRITICAL=0`, `database is locked=0`, `ImportError=0`, `ModuleNotFoundError=0`, startup markers 28, config seed 1. Same pre-existing QRNG class was present before deploy (8 matches in preceding 30 min) and was documented in the 2.58.346 deploy; candidate does not modify `mca_random_source.py` |

**Prompt/settings nuance (honest):** the deployment itself did not modify `.env`, owner settings, or DB prompt data, and owner/Writer/Personality/Style prompts were not touched per the approved release evidence. The approved candidate diff vs 2.58.346 does include functional L1 addendum lines in `services/chat_prompts.py` and prompt seal pins in `services/prompt_registry.py` that were part of the approved 2.58.347 release (moderation/shop fixes), plus README and version bump.

## 4. Disk audit / cleanup

`venv/bin/python manage.py disk audit`:
- `db_backup`: count=1, 11439009792 B (10.7 GiB)
- `deploy_backup`: count=2, 22208614400 B (20.7 GiB) — `pre_deploy_2.58.346_…` and `pre_deploy_2.58.338_…`
- `facts_export`: 1 × 12,235,553 B; `jsonl_retention`: 5 × 32,570 B; `other`: 25 × 9,268,631,474 B; total 42,928,523,789 B (40.0 GiB)
- Disk: 99G total, 74G used, **21G free (79%)** before and after.

`venv/bin/python manage.py disk cleanup --apply`:
`deleted=0 bytes_freed=0 skipped=0 errors=0` — deploy_backup pool already at policy keep=2; no new backup was created because this is a code-only release with no DDL/migration. Existing daily and pre_deploy rollback anchors preserved. No `/tmp/epic-lp-*` leftovers; pre-existing worktree `/tmp/opencode/owner-ban-347-r2` untouched.

## 5. Deployed smoke checks

- Isolated targeted test on deployed checkout (temporary basetemp removed afterwards):
  `ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 venv/bin/python -m pytest tests/test_moderation_unban_banned_target_347.py -q -p no:cacheprovider` → **11 passed, 1 warning in 3.14s**, `PYTEST_RC=0`.
- Contract/file checks on deployed tree: `allow_banned` in addressee resolution and participant directory; `is_reverse_capability` in shop moderation intent; `tests/test_moderation_unban_banned_target_347.py` present; README version 2.58.347; `APP_VERSION=2.58.347`; `SHOP_SCHEMA_VERSION=55`.
- HTTP smoke: local/public health 200 with version `2.58.347`; `/api/health` 200; `/web/`, `/web/shop`, `/web/app.js` 200; unauth `/api/status` and `/api/shop/catalog` 401.
- Not exercised here (out of this deployment stage's claim): real Telegram client, official WebView/Mini App, Telegram Stars/payments, gateway/Telegram live flows, browser visual re-acceptance. No real external effects or owner routine QA performed. No GitHub Release/tag or API call; release branch was already at the approved candidate and no push was performed by this stage.

## 6. Rollback readiness

- Code-only rollback target: `70a34a62db228831c9209329a904a34441e6eb29` (2.58.346), tree `48880cc89af303e7b97871d70cf917c112d42e60`.
- Verified: `70a34a62…` is ancestor of deployed HEAD; host branch `release/2.58.346-living-personality` still points exactly to it; DDL/runtime diff between deployed and rollback for `services/database.py`, `services/shop_store.py`, `requirements.txt`, `services/mca_random_source.py` is empty.
- Temporary detached worktree at `70a34a62…` dry-run `tools/release_manifest.py --dry-run --effect rollback` returned `effect=rollback`, `version=2.58.346`, `deployed_sha=70a34a62…`, clean; temporary worktree removed.
- Rollback procedure if needed (quiesce writers first):

```
cd /var/www/admin_bot
git checkout release/2.58.346-living-personality
venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

No rollback was needed. `.deploy/release.json` remains the deploy manifest for `aa245e0ca…`.

## 7. Verdict

| Area | Result |
|---|---|
| Exact candidate/tree deployed | **PASS** |
| Remote approved ref matched before deploy | **PASS** |
| Version/schema identity (2.58.347 / shop 55 / PRAGMA 63) | **PASS** |
| Health local + public + routes | **PASS** |
| Startup errors attributable to deploy | **NONE** (pre-existing external QRNG IBM error only) |
| DB/settings/env preservation | **PASS** (no migration, settings not reset, `.env` hash unchanged) |
| Rollback readiness | **PASS** |
| Disk hygiene | **PASS** (no cleanup eligible; 21G free; no temp leftovers) |
| Deployed targeted unban test | **PASS** (11/11) |
| Real Telegram/Stars/WebView acceptance | Not part of this deployment stage; not claimed |
