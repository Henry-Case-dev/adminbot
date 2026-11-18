# Deploy 2.58.215 — фаза A (recon + backup), без checkout и без restart

| Поле | Значение |
|---|---|
| Дата (local / UTC) | 2026-11-18 16:50–16:55 (+12) / 2026-11-18T04:50:45Z–04:54:47Z |
| Deploy SHA (цель фазы B) | `f20645f13bbd742aae380596dd9ead52b5888a84` (tip `release/p0-2.58.215`, docs-коммит поверх content tip `2b00ad035`) |
| База / откат | `ea9f760f398a5859c5e8b981c1710b1c8bf9e787` (2.58.214, deployed) |
| Restart / checkout / LLM | **нет** (выполнено ровно: recon, backup, evidence) |

## 1. Состояние production (замерено, чисто на базе)

| Проверка | Значение |
|---|---|
| `git rev-parse HEAD` | `ea9f760f398a5859c5e8b981c1710b1c8bf9e787` |
| branch | `release/mod-acl-w2b3-2.58.214` |
| tracked-dirty (`status --porcelain -uno`) | **0** |
| `APP_VERSION` | `2.58.214` |
| `.deploy/release.json` | `version=2.58.214`, `deployed_sha=ea9f760f…`, `previous=2.58.213/34c25d09…`, `dirty_tracked=false`, `schema=1`, sha256 файла `ac8260cf0ec5b48c450d23de71888841126bf6cef9dc4325898d9a3d801cc849` — **не перезаписан** |
| unit | `ActiveState=active`, `SubState=running`, `MainPID=1644510`, `NRestarts=0`, `ExecMainStartTimestamp=Tue 2026-11-17 06:39:49 UTC` (рестартов с прошлого деплоя не было) |
| `/healthz` local | `200 {"status":"ok","version":"2.58.214"}` |
| `/healthz` public | `200`, тот же JSON |
| `.git/index.lock` | отсутствует |
| deploy/git-процессы (на момент recon) | посторонних не было |

**Вывод: чист на `ea9f760f` (состояние `base`), частичных изменений нет.**

## 2. Инцидент: осиротевший detached-скрипт полного деплоя (остановлен)

При recon обнаружен процесс `/tmp/d258215b.sh`, запущенный как
`bash -c '… setsid nohup timeout 2400 bash /tmp/d258215b.sh …'` c `PPID 1`
(root, старт `04:49:53Z`, лог `/tmp/d258215b.log`). Скрипт (41 411 B,
sha256 `cfdaa2c8bf12e3229fa8f0e8bd590b6ea6dae5c5a835f2bf9a742b299e0f7912`)
содержал все стадии одноразового деплоя: A preflight/backup → **B checkout
`f20645f13` + манифест** → **C `systemctl restart`** → D disk cleanup →
**E реальный LLM-вызов (L1)** → F Vision re-drive 9 ассетов → G reconcile/retention.
То есть он через ~1 минуту выполнил бы checkout, restart и LLM-вызовы, прямо
запрещённые для этой фазы, вне пошагового контроля.

Действия: групповой `SIGTERM` по PGID `1920990` в `04:51:57Z`; через 4 с —
`none_running` (жёсткий kill не потребовался). Скрипт успел выполнить только
стадию A2 (backup, `backup_py_rc=0`, `vacuum_into bytes=3931025408`) и был
прерван на проверке копии. После остановки повторно замерено: HEAD/манифест/
unit/health — без изменений (`ea9f760f`, `NRestarts=0`).

Следы в `/tmp` (`d258215b.sh`, `d258215b.log`, `d258215.sh`, два `.stopped-*`):
назначение — воспроизводимая ссылка для фазы B, владелец DevOps, удаляются
по завершении деплоя 2.58.215. Лог стадии A1/A2 (в т.ч. `pre_manifest_ok`,
`STATE=base`) сохранён ниже как evidence.

## 3. Backup (переиспользован готовый файл, самостоятельно довалидирован)

Файл создан прерванным скриптом (`VACUUM INTO`, read-only к источнику) и
проверен мной заново после остановки процесса:

| Поле | Значение |
|---|---|
| path | `backups/predeploy-258215-20261118T044953Z.db` (до переименования `.predeploy-…`, mtime `04:51:05Z`) |
| bytes | `3 931 025 408` |
| owner/mode | `root:root 644` (как у прошлых deploy-копий) |
| sha256 | `cd2698c19f8c942e8e46838722eae813b60c7e190c3b4d6c1ffcc5ed91287dde` |
| `PRAGMA quick_check` | `ok` |
| `PRAGMA integrity_check` | `ok` |
| `user_version` | `47` (совпадает с живой БД: `src_user_version=47`) |
| таблиц (`sqlite_master`, type=table) | `130` (в живой БД тоже `130`) |
| `journal_mode` копии | `delete`; sidecar-файлов (`-wal`/`-shm`) нет |
| контроль содержимого | `smart_messages` = `2 092 894` строк, `max(id)` = `2 415 122`; `schema_migrations` = `36` строк, `min=12..max=47` |
| независимое подтверждение | `/tmp/d258215_verify.json` (другая линия, `04:53Z`): тот же sha256, `integrity=ok`, `quick=ok`, `user_version=47`, `tables=130` |

Имя приведено к retention-паттерну `predeploy-*` (скрытая `.predeploy-*`
не попадала бы в deploy-пул cleanup).

## 4. Свободное место

| Момент | avail `backups`/`/` | need = 2×(db+wal) |
|---|---|---|
| перед копией (A2) | `69 555 294 208` B | `8 207 789 520` B (db `4 090 236 928` + wal `13 657 832`) |
| после копии и очистки (`04:54:47Z`) | `65 624 137 728` B (≈61.1 GiB, 35% used) | запас ≈7.9× |

Условие `avail ≥ 2×(db+wal)` выполнено с большим запасом; retention keep=2
на деплое удалит `pre_deploy_258213_*` (2.58.213), оставив 214 и 215.

## 5. Манифест (production не менялся)

Действующий `.deploy/release.json` 2.58.214 оставлен как есть. Манифест
2.58.215 пишется **в фазе B до рестарта**, на фактическом checkout:

```
cd /var/www/admin_bot && venv/bin/python tools/release_manifest.py
```

Скрипт (ветка `release/p0-2.58.215`, `tools/release_manifest.py`) сам снимает
`deployed_sha = git rev-parse HEAD` (`f20645f13…`), `version` — из
`APP_VERSION` этого checkout (`2.58.215`), `previous_*` — из действующего
валидного манифеста (`2.58.214` / `ea9f760f…`), `deployed_at` — UTC-время
записи, и отклоняет грязное tracked-дерево. Ожидаемое содержимое после
записи (для сверки в фазе B):

```json
{"schema": 1, "deployed_sha": "f20645f13bbd742aae380596dd9ead52b5888a84", "version": "2.58.215",
 "effect": "deploy", "release_branch": "release/p0-2.58.215",
 "previous_sha": "ea9f760f398a5859c5e8b981c1710b1c8bf9e787", "previous_version": "2.58.214",
 "dirty_tracked": false, "deployed_at": "<UTC записи>"}
```

Отличие от `manifest-dry-run.json` (`deployed_sha=2b00ad03…`) объяснено там же:
dry-run снят на content tip, а docs-коммит `f20645f13` не меняет продуктовых
байтов — честный deploy-time манифест фиксирует фактический checkout SHA.

## 6. Убрано (мусор прерванных попыток, до 04:47–04:49Z)

- `backups/predeploy-258215-20261118T044747Z.db-journal` (1024 B, пары `.db` нет);
- `…044804Z.db-journal` (1024 B), `…044813Z.db-journal` (1024 B);
- `.deploy/deploy-258215.lock` (0 B, держатель мёртв, `flock` снят вместе с процессом).

Не тронуты: `pre_deploy_258213_*`, `pre_deploy_258214_*`, daily-бэкапы, `media/`,
настройки, пользовательские данные.

## 7. Готовность к фазе B и остаток

Готово: production чист на базе, unit healthy без рестартов, backup валиден и
именован, 61 GiB свободно, мусор убран, `index.lock`/зависших процессов нет.

Фаза B (не выполнялась): `git fetch` + `git checkout --detach f20645f13` →
проверка `APP_VERSION=2.58.215`/tracked-dirty=0 → запись манифеста скриптом →
`systemctl restart admin_bot` → post-identity (`HEAD`, `/healthz` = `2.58.215`,
`NRestarts`, `user_version=47`, локальный+публичный healthz, `journalctl`).

**Риск для фазы B:** на хосте параллельно работала вторая линия (её следы
`/tmp/d258215_verify.*`, `04:52–04:53Z`) — перед checkout+restart нужен один
писатель (lock/единственная сессия), иначе возможны гонка манифеста и двойной
рестарт.

Не делалось и не заявляется: restart, checkout, disk cleanup/retention,
правки настроек, голосовые файлы/права, любые LLM-вызовы, live-проверки L1/
Vision/Scheduler (это C–G после рестарта).
