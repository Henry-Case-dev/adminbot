# Deploy 2.58.222 — W2c + card-height corrective — evidence

- Дата/время: **20.11.2026**, 16:13–16:33 +12:00 (04:13–04:33 UTC).
- Host: `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`.
- Release: branch `release/mod-acl-w2c-2.58.222`, tip **`26b8880c64283457434fdbec58f65e0dd3eafd25`**, content/bump `03abd668d76befe8bc36c47c41a8e8666d47e107`, `APP_VERSION=2.58.222`.
- Base/rollback: `d03027b1bc3811a0614c5a2e38342eb9e77c4ea5` (2.58.220, content `8e05e9a4`), schema 48, DDL 0.
- Delta review: `plans/features/mod-acl-ux-01/evidence/m4a/w2c/release-2.58.222/delta-review-r1.md` (sha `88ca0d30…`), verdict **APPROVED_FOR_DEPLOY**.
- Result: **DEPLOY OK**, rollback not used. No VERIFIED claim.

## 1. Pre-state

| Item | Value |
|---|---|
| HEAD / branch | `d03027b1` / `release/time03-natural-2.58.220` |
| tracked dirty / untracked | 0 / 0 |
| APP_VERSION | `2.58.220` |
| manifest | `deployed_sha=d03027b1`, `version=2.58.220`, `effect=rollback`, `previous=8f8f3f3b/2.58.221` |
| unit | active/running, `NRestarts=0`, PID 2499726, started 02:30:06 UTC |
| `/healthz` local/public | 200 `2.58.220` / 200 `2.58.220` |
| active deploy procs | 0 |
| free | 61 374 MB |
| SQLite | `local_database.db` 4 603 047 936 B; `user_version=48`; 130 tables; `quick_check=ok`; smart_messages 2 098 111; source chats 6 |

## 2. Backup

| Item | Value |
|---|---|
| Path | `backups/predeploy-258222-20261120T041615Z.db` |
| Size | 4 603 056 128 B |
| sha256 | `dbca6225e68f4f76dba88a8fcee821aadefd1ff899b44630324e4d1197e7614b` |
| integrity / quick | `ok` / `ok` |
| user_version / tables | 48 / 130 |
| Backup time | 19.2 s; free after 56 984 MB |

## 3. Checkout / manifest / 2.58.222

- `umask 022`; fetch rc 0; checkout `release/mod-acl-w2c-2.58.222` rc 0.
- `HEAD=26b8880c…`; branch `release/mod-acl-w2c-2.58.222`; tracked dirty 0; `APP_VERSION=2.58.222`.
- `git diff --stat 03abd668 HEAD -- . ':(exclude)plans'` → **0**; product delta `d03027b1..26b8880c`: **4 files** (`config/settings.py`, `web/app.js`, `web/index.html`, `web/static/app.css`), `+284/−12` (3 web files + bump).
- Adminbot import `IMPORT_OK 2.58.222`; `py_compile` rc 0.
- Manifest before restart: `deployed_sha=26b8880c`, `version=2.58.222`, `previous_sha=d03027b1`, `previous_version=2.58.220`, `dirty_tracked=false`, `effect=deploy`, sha256 `92bd215e…`.
- Restart rc 0; local `/healthz` 200 `2.58.222` (6 attempts); public `https://admin-bot.duckdns.org/healthz` 200 `2.58.222`; unit active, PID 2523325, NRestarts 0, start 04:22:20 UTC.
- Identity: **`verified_deployed`**, deployed/checkout `26b8880c…`, dirty false, runtime/manifest `2.58.222 consistent=true`, previous `d03027b1/2.58.220`.
- Schema: startup `[database] migrations: complete | user_version=48`; post `quick_check=ok`, `user_version=48`, 130 tables; DDL/pending 0.
- Journal: 0 ERROR/CRITICAL, 0 Traceback, 0 startup errors.
- Settings/profiles/prompts/key/180-360: `PG_COMPARE=unchanged` (`bot_settings` 548/md5 `df5e0f72…`, `chat_profiles` 3/`ce69d4a6…`, `prompt_revisions` 192/`192136c8…`, `prompt_activations` 190/`04756de1…`, key rows 1/len 42/md5 `f4a7d133…`, timeout 180.0/total 360.0). Chat scope config preserved (source chats 6).

## 4. Postdeploy W2c acceptance (deployed bytes, Linux production)

### 4.1 Card-height long content — PASS
`MOD_ACL_W2C_CARD_HEIGHT_PORT=8822 ... tools/ui_mod_acl_w2c_card_height_e2e.py` → **rc 0, failures=0**, 3 viewports.

| Viewport | 4 media cards height | titleH | descH | labelH |
|---|---|---|---|---|
| 1680 | 162.06 | 18 | 32 | 13 |
| 1440 | 162.06 | 18 | 32 | 13 |
| 320 | 162.06 | 18 | 32 | 13 |

Cards `mod_transcribe`, `mod_video_summary`, `mod_media_download`, `mod_images`; titles are full strings in DOM (title clamp applied). JSON: `deploy-2.58.222-cardheight.json`; shots: `deploy-2.58.222-shots/card-height-*.png`.

### 4.2 W2c Playwright 6 viewports — PASS
`tools/ui_mod_acl_m4a_w2c_e2e.py` → **rc 0, failures=0**, 1680/1440/1280/768/390/320.
- 21 cards; columns 4/4/3/2/1/1; sidebar 216 at desktop; parent chips 16 px desktop, **44 px at 768/390/320**; hrefs `#/memory/rag` ×3, `#/permsoc` ×1.
- Split: 1024/1152/1199 one column (`mainTop=467`, `sideTop=649`); 1200 `629/307`; 1680 `949/467`.
- No horizontal overflow at any viewport; deep links and flows pass.

### 4.3 M4A catalog e2e — PASS
`tools/ui_mod_acl_m4_catalog_e2e.py` → **`M4A-CATALOG-E2E OK | failures=0`**, 5 viewports (1280/1440/768/390/320), including 409/badge/D2/mobile-height checks.

### 4.4 Browser Use / real Chrome media row — PASS
Local serve stub from the **same release web bytes** (`web/index.html` + `web/static/*`), real Chrome via CDP; scope `Audit Chat`; 21 cards.

| Viewport | 4 media heights | titleH | full `:title` | label scroll/client | docW/innerW |
|---|---|---|---|---|---|
| 1680 | 160.76 | 17.5 | yes (full long title) | 13/13 | 1665/1680 |
| 1440 | 160.76 | 17.5 | yes | 13/13 | 1425/1440 |
| 320 | 160.76 | 17.5 | yes | 13/13 | 320/320 |

Ellipsis active (`titleH=17.5`), labels not clipped, no page horizontal overflow. JSON: `deploy-2.58.222-browseruse.json`; shots: `deploy-2.58.222-shots/media-*.png`. Limitation: local serve stub with TMA audit stub, not a live authenticated TMA session.

## 5. Disk / backups / temp

- `disk audit` then `disk cleanup --apply` rc 0, keep=2: 258220 removed; retained `predeploy-258221-20261120T021702Z.db` (4.3 GiB) + `predeploy-258222-20261120T041615Z.db` (4.3 GiB); daily untouched.
- Free after cleanup 61 308→61 295 MB. Production `/tmp/deploy222-*` removed (`TMP_LEFT=0`).

## 6. Rollback

Not used. Base `d03027b1` remains available; command if needed:

```bash
cd /var/www/admin_bot
git checkout release/time03-natural-2.58.220      # d03027b1
venv/bin/python tools/release_manifest.py --effect rollback --deployer devops-258222
systemctl restart admin_bot
curl -s localhost:8000/healthz                    # 2.58.220
```

No schema downgrade/DROP/user-data deletion; schema 48/DDL 0 both sides.

## 7. Residual / limitations

- W2c-строки MAC-S5-NAV-01/LAY-01/WF-01 и card-height (CAT-01) — deployed-byte evidence собрана; **VERIFIED выставляет PM/Reviewer**, не DevOps.
- Backlog unchanged: B-1 topbar/breadcrumb «Статус / <страница>», B-2 каталог 3 колонки 1152–1199, B-3 serve-stub oversight, O-1/O-2 косметические наблюдения; N-1 docs precision (app.css +5/−1) — backlog.
- Card-height long-content titles are synthetic but realistic; Linux production fonts covered by the deployed Playwright run; Browser Use covered real Chrome on the same web bytes.
- No S2/S3 TIME-03 probe (no product delta).

## 8. SSH / deviations

- SSH logins: **3** sequential (recon; deploy+acceptance; final temp cleanup/verification). No parallel connections or auth retries.
- Deviations: none material. Postdeploy temp artifacts were copied to evidence and removed in the final session; Browser Use used the local serve stub (not a live authenticated TMA) and is recorded as such.
