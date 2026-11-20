# Deploy 2.58.221 (W2c) — attempted, rolled back to 2.58.220

- Дата/время: **20.11.2026**, 14:14–14:32 +12:00 (02:14–02:32 UTC).
- Host: `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`.
- Target: branch `release/mod-acl-w2c-2.58.221`, tip **`8f8f3f3bc2f1f9124881e40f8db5c2b4631231f5`**, content `1c75a1d8a2b1f573c44deabab4d38bfcbc20ddbe`, `APP_VERSION=2.58.221`.
- Base/rollback: `d03027b1bc3811a0614c5a2e38342eb9e77c4ea5` (2.58.220, content `8e05e9a4`), schema 48, DDL 0.
- Delta review: `plans/features/mod-acl-ux-01/evidence/m4a/w2c/release-2.58.221/delta-review-r1.md`, verdict **APPROVED_FOR_DEPLOY**.
- Result: **ROLLED_BACK**; production is back on **2.58.220**. No VERIFIED claim.

## 1. Pre-state

| Item | Value |
|---|---|
| HEAD / branch | `d03027b1` / `release/time03-natural-2.58.220` |
| tracked dirty / untracked | 0 / 0 |
| APP_VERSION | `2.58.220` |
| manifest | `deployed_sha=d03027b1`, `version=2.58.220`, `previous=0fce97a14/2.58.219` |
| unit | active/running, `NRestarts=0`, PID 2432841, started 2026-11-19 21:16:25 UTC |
| `/healthz` local/public | 200 `2.58.220` / 200 `2.58.220` (Caddy `--resolve`) |
| active deploy procs | 0 |
| free | 61 627 MB |
| SQLite | `local_database.db` 4 591 951 872 B; WAL 12 533 072 B; `user_version=48`; 130 tables; `quick_check=ok`; smart_messages 2 098 081; source chats 6 |

## 2. Backup

| Item | Value |
|---|---|
| Path | `backups/predeploy-258221-20261120T021702Z.db` |
| Size | 4 592 107 520 B |
| sha256 | `008b4c77d011950cce00ea2790b470885adcdde8c9f677f3e9008ab7100fb7f9` |
| integrity / quick | `ok` / `ok` |
| user_version / tables | 48 / 130 |
| Backup time | 12.3 s; free after 57 247 MB |

## 3. Checkout / manifest / health

- `umask 022`; `git fetch --prune` rc 0; checkout `release/mod-acl-w2c-2.58.221` rc 0.
- `HEAD=8f8f3f3b…`, branch `release/mod-acl-w2c-2.58.221`, tracked dirty 0, `APP_VERSION=2.58.221`.
- `git diff --stat 1c75a1d8 HEAD -- . ':(exclude)plans'` → **0**; product delta `d03027b1..8f8f3f3b`: **4 files** (`config/settings.py`, `web/app.js`, `web/index.html`, `web/static/app.css`), `+278/−10` (3 web files + bump).
- Adminbot import: `IMPORT_OK 2.58.221`; `py_compile` rc 0.
- Manifest before restart: `deployed_sha=8f8f3f3b`, `version=2.58.221`, `previous_sha=d03027b1`, `previous_version=2.58.220`, `dirty_tracked=false`, `effect=deploy`, sha256 `6f277b5f…`.
- Restart rc 0; local `/healthz` 200 `2.58.221` (6 attempts); public 200 `2.58.221`; unit active, PID 2495346, NRestarts 0, start 02:23:05 UTC.
- Identity: **`verified_deployed`**, deployed/checkout `8f8f3f3b…`, dirty false, runtime/manifest consistent, previous `d03027b1/2.58.220`.
- Journal: 0 ERROR/CRITICAL, 0 Traceback, 0 startup errors; `migrations: complete | user_version=48`.
- PG settings/profiles/prompts/key/180-360: `PG_COMPARE=unchanged`.

## 4. W2c Playwright on deployed bytes — FAILED

`MOD_ACL_W2C_PORT=8811 MOD_ACL_W2C_REPORT=/tmp/deploy221-w2c.json MOD_ACL_W2C_SHOTS=/tmp/deploy221-shots venv/bin/python tools/ui_mod_acl_m4a_w2c_e2e.py` → **rc 2, failures=3**.

| Check | Result |
|---|---|
| Viewports | 1680/1440/1280/768/390/320 executed |
| Catalog | 21 cards; columns 4/4/3/2/1/1; no horizontal overflow (`scrollWidth == viewport`) |
| Sidebar | 216 px at 1680/1440/1280; none at ≤768 |
| Parent chips | 16 px at 1440/1280; **44 px at 768/390/320**; hrefs `#/memory/rag` ×3, `#/permsoc` ×1 |
| Split | 1024/1152/1199 stacked (`mainTop=467`, `sideTop=649`); 1200 `629/307`; 1680 `949/467` |
| Failures | **card height 132–164 contract**: 1680 `[162,180]`; 1440 `[162,180]`; 320 `[132,162,180]` — 3 lines |

Full JSON/screenshots: `deploy-2.58.221-w2c.json`, `deploy-2.58.221-shots/`.

## 5. M4A catalog e2e on deployed bytes — FAILED

`MOD_ACL_M4A_PORT=8812 MOD_ACL_M4A_SHOTS=/tmp/deploy221-m4a-shots venv/bin/python tools/ui_mod_acl_m4_catalog_e2e.py` → **rc 1, failures=11**.

All 11 are the same card-height class:
- 1440: `mod_transcribe`, `mod_video_summary`, `mod_media_download`, `mod_images` at **179.6** (contract 132–164);
- R1 1440 badge-state card/row **179.6** (×2); R1 320 **179.6** (×2);
- R2 conflict-state card/row **179.6** (×2);
- D2 320 card/row **179.5625/179.5625** (×2);
- W2a 320 card height **132.0–179.6** (×2).

Full JSON: `deploy-2.58.221-m4a.json`.

## 6. Rollback (used)

Hard reasons from the deploy script: `schema quick_check w2c_rc w2c_failures m4a_rc m4a_failures`. The postdeploy schema probe block returned no output (timeout/empty), so its `schema/quick_check` gate contributed; independently, both W2c acceptance suites failed on deployed bytes, which the runbook defines as a blocker.

Commands/results:
- `git checkout -f release/time03-natural-2.58.220` → `HEAD=d03027b1`.
- `venv/bin/python tools/release_manifest.py --effect rollback --deployer devops-258221` → manifest `deployed_sha=d03027b1`, `version=2.58.220`, `effect=rollback`, `previous=8f8f3f3b/2.58.221`.
- `systemctl restart admin_bot`; local/public `/healthz` **200 `2.58.220`**.
- Post-rollback verification: unit active, PID 2499726, NRestarts 0; identity **`verified_deployed`** with `effect=rollback`, deployed/checkout `d03027b1`, dirty false, runtime/manifest `2.58.220 consistent=true`; SQLite `quick_check=ok`, `user_version=48`, 130 tables, smart_messages 2 098 081, source chats 6.
- No DDL, DROP, migration or user-data deletion.

## 7. Disk / backups

- `disk cleanup --apply` rc 0, deploy pool keep=2; 258219 removed, retained:
  `predeploy-258220-20261119T210829Z.db` (4.3 GiB) + `predeploy-258221-20261120T021702Z.db` (4.3 GiB). Free 61 395→61 409 MB.
- Temporary `/tmp/deploy221-*` artifacts (JSON/shots) copied to this evidence directory and removed from production (`TMP_LEFT=0`).

## 8. Browser Use

**not_executed** — the deploy script rolled back immediately after the Playwright/M4A failures; Browser Use against 2.58.221 was not run. No live TMA claim.

## 9. Residual (unchanged)

- **B-1** topbar/breadcrumb «Статус / <страница>» на module-route (pre-existing).
- **B-2** каталог 3 колонки на 1152–1199 (design 2; pre-existing, W2c не вводил).
- **B-3** serve-stub oversight (`ui_mod_acl_m4_catalog_serve.py` отдаёт пустой `runs`; tooling).
- **O-1** обрезка «Проверено: …» на 4-колоночном каталоге 1440/1680 (title сохраняет значение).
- **O-2** прозрачный padding чипа на 390 перекрывает ~6 px неинтерактивной строки.
- TIME-03 S2/S3 probe не требуется (нет product delta). 2.58.221 не задеплоен; W2c-строки остаются REVIEW.

## 10. SSH / deviations

- SSH logins: **4** sequential (recon; deploy+rollback; rollback verification; final temp cleanup). No parallel connections or auth retries.
- Deviations: postdeploy SQLite probe block returned no output (timeout/empty), so schema/quick_check was re-verified after rollback; Browser Use was not executed because rollback happened first; extra verification/cleanup sessions were required after rollback. Rollback used, as stated above.
