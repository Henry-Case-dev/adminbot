# Deploy 2.58.206 — поймано production (2026-11-16)

Факты из сессии DevOps; релиз `6a878fec2a3d8cc47c618772f3686e3df39d1de4`, ветка `release/p0-prod-disk-2.58.206`.

## Backup (fail-closed пройден)
- `/var/www/admin_bot/backups/pre_deploy_258206_20261116T103759Z.db`, 3 642 937 344 B.
- `integrity_check=ok`, `quick_check=ok`, `user_version=47`, 130 таблиц, `schema_migrations max=47`.
- sha256 `66a27baaeb82cd1f9c20eefe919e401506367ddb03fd837c65b38528aee7b6f9`.
- Свободно до деплоя: 70 057 616 KiB (67G, 29%).

## Checkout / manifest
- `origin/release/p0-prod-disk-2.58.206` = `6a878fec…`; HEAD=origin, dirty=0.
- `.deploy/release.json` до рестарта: deployed_sha `6a878fec…`, version 2.58.206, previous_sha `bca18c1e…`, previous_version 2.58.205, dirty_tracked=false, effect=deploy.

## Postdeploy
- unit active/running, NRestarts=0, старт 10:41:46Z.
- health local/public `{"status":"ok","version":"2.58.206"}` 200.
- schema `user_version=47`, `schema_migrations max=47`, 130 таблиц, `pending=[]`.
- identity `verified_deployed`, deployed=checkout=`6a878fec…`, dirty=false, runtime/manifest version consistent, conflict=[].
- journal с рестарта: 0 ERROR/CRITICAL/Traceback; 3 известных WARNING (embedding superseded A06, два apscheduler missed ~3.6s).
- Сохранность PG: bot_settings 548 digest `918264a2…` pre=post; chat_profiles 3 digest `6919e0b0…`; manual prompt `rev:d31300ef35a0`, sha12 `31d175065461`, retired=false; manual_active_revisions=16.
- Effective retention: `DISK_RETENTION_ENABLED=True`, `MEMORY_BACKUP_DIR=backups`, `DEPLOY_BACKUP_PATTERNS=('pre_t*.db','pre_deploy_*.db','predeploy-*.db')`, KEEP=2, `_retention_enabled()=True`.

## Retention cleanup (новый обязательный шаг)
- `disk audit`: `deploy_backup count=3 bytes=10 287 173 632`.
- dry-run: 1 кандидат `pre_deploy_258204_20261115T025835Z.db` (`deploy_keep_newest_2`, 3.1 GiB).
- `disk cleanup --apply`: `deleted=1 bytes_freed=3 289 272 320 skipped=0 errors=0`; fresh daily `local_database_20261116.db` (0.45 сут) — предусловие выполнено.
- Осталось 2 deploy-копии: `pre_deploy_258206…` (3.64G) и `pre_deploy_258205…` (3.35G); daily 1; facts 1; `dossier_jobs/`, `m0-acl-config-*` не тронуты; sidecar удалённой копии удалены, sidecar 258205 остались при своей копии; live `local_database.db` + WAL/SHM не тронуты.
- Свободно после: 69 686 128 KiB (used +371 488 KiB): новая predeploy-копия на 350 MB больше вытесненной; сам cleanup освободил 3.29 GB. `backups/` 9.4G → 9.7G.

## UI
- `/web/app.js?v=2.58.206` содержит `STATUS_DISK_WARN_PERCENT=85`, `STATUS_DISK_CRIT_PERCENT=90`, `ctlDiskAlert`; `/web/` содержит `status-disk`/`data-disk-level`; CSS — `.status-disk__alert--crit`.
- При текущих 29% заполнения уровни warn/crit на проде визуально не наблюдаются: подтверждён отдаваемый код/разметка, не состояние ≥85%.

## Откат
Не потребовался. Цель `bca18c1e` (2.58.205) и копии `pre_deploy_258205`/`258206` на месте. M2.1-ветка не деплоилась.

## Честные ограничения
- `disk audit` прогноз 9.95 GB/сут завышен включением свежей копии и не является реальным темпом роста.
- Retention-очистка впервые выполнена на проде; следующий релиз должен штатно пройти тот же шаг и оставить 2 копии.
