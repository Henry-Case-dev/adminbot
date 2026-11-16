# Deploy 2.58.210 — MOD-ACL-UX-01 M4A wave 1 (prod)

Дата/время (UTC сервера): 2026-11-16 19:49:40 manifest, 19:49:44 restart.
Production `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`.

- Release: `4f8d7007efc4e6546f390f5fef147e8fbd2e8f86` (content `368e3001`; после него — только evidence + `tests/test_webapp_hotfix10_round1025.py`, проверено диффом).
- Ветка: `release/mod-acl-m4a-2.58.210`; base/rollback `37f6c76f7820bce1574e5e9d1cb2d83aa663614c` (2.58.209).
- Checkout: `git fetch origin` → `checkout -B` на exact SHA; HEAD==origin==release SHA, tracked dirty 0 до/после.
- Manifest `.deploy/release.json`: version 2.58.210, deployed_sha `4f8d7007…`, previous_sha `37f6c76f…`, previous_version 2.58.209, release_branch совпал, dirty_tracked=false, effect=deploy.

## Backup (fail-closed)
- `/var/www/admin_bot/backups/pre_deploy_258210_20261116T194702Z.db`, 3 739 361 280 B.
- sha256 `3d32ea4d84d7d180e3d7499ac47170665eb5b9b13999e5a526780440071f9a3f`.
- `integrity_check=ok`, `quick_check=ok`, `user_version=47`, 130 таблиц, `smart_messages` 2 090 741 (before=backup=after).
- Источник открывался `mode=ro`; sidecars созданы при проверке (shm 32 768, wal 0).
- Free before/after backup: 69 232 228 / 65 580 300 KB.

## Postdeploy
- local и public `/healthz`: 200 `{"status":"ok","version":"2.58.210"}` (до, сразу после и после cleanup).
- SQLite: `user_version=47`, `schema_migrations` min 12 / max 47 / count 36, `pending=[]`, 130 таблиц.
- identity `verified_deployed`: deployed=checkout=`4f8d7007…`, dirty=false, conflict=[], branch=`release/mod-acl-m4a-2.58.210`, version runtime=manifest=2.58.210, process_started_at 19:49:44.550Z > deployed_at 19:49:40.976Z.
- unit active, MainPID 1506492, NRestarts=0; journal с момента рестарта: 163 строки, 0 ERROR/CRITICAL/Traceback; повторная проверка после cleanup — 263 строки, 0 ошибок.

## Сохранность (read-only, PG)
- `bot_settings` 548, digest pre=post, added/changed/removed = 0.
- `prompts` category: 29 строк, digest/rows pre=post.
- `chat_profiles` 3: digest/rows pre=post.
- `prompt_revisions` 191, `prompt_activations` 189: digest pre=post.
- Manual prompt `rev:d31300ef35a0`: origin=manual, scope=chat, retired=false, 12 469 chars, sha256 `31d17506…b3701`, created 2026-11-14 06:11:54.954581+00 — pre=post.
- PG 180/360 (`models.llm_timeout=180.0`, `models.llm_total_budget=360.0`) не перезаписаны: updated_at 2026-11-16 12:44:24.161969+00 / .163612+00 pre=post.
- M2.1 live rows прочитаны deployed-кодом (`get_all_chat_params(pg=read-only pool)`): 3 чата, overrides 8/32/5, gates 4/1/2, keys 0, perm_overrides 0; gates_enabled 3/4/3 из 6 по чатам. Настройки не менялись, сообщения не публиковались.

## Disk retention
- `disk audit` до cleanup: db_backup 1 (3.1 GiB), deploy_backup 3 (10.3 GiB), facts 1, jsonl 5, total 13.5 GiB; свежий daily `local_database_20261116.db` присутствует.
- `disk cleanup --apply`: deleted=1, bytes_freed=3 679 739 904 (3.4 GiB), errors=0 — удалена устаревшая `pre_deploy_258208_20261116T140510Z.db` вместе с sidecars (258208-файлов после нет); keep=2.
- Осталось: `pre_deploy_258210_…` + `pre_deploy_258209_…` (с sidecars); daily и facts не тронуты (mtime 2026-11-16 00:01).
- Live DB 3 739 430 912 B + WAL 786 952 + SHM 32 768 — на месте.
- Free after cleanup 69 183 572 KB (~66 GiB, 30% used).

## M4A postdeploy (deployed bytes)
- Публично `/web/app.js?v=2.58.210`: sha256 `7dd6046e3c343d2e1a0e93bbcd15574a3133c4782004449fb1061f125c23e7bc` = локально проверенный `web/app.js` кандидата; `var MODULES` = 0, `WS_MODULES` — пустой рантайм-список, заполняется из DTO; `stickyConflict` 8, `can_read` 10, `can_edit` 24.
- `/web/`: `?v=2.58.210` 17, `__APP_VERSION__` 0, `module-catalog` 2, `module-tristate` 4, `data-module-` 39.
- `/static/app.css`: `module-catalog` 9, `module-tristate` 16, `44px` 132, `repeat(4/3/2/1)` = 4/2/15/3; media-контракт 4/3/2/1 присутствует; `max-width:1100` на `.module-list`/`.module-catalog` отсутствует (единственный 1100 — `.module-quick-wrap`, вне M4A-контракта).
- DTO `registry_for_frontend()`: 21 модуль (ids 21), 5 групп, `permissions` keys `can_read,can_edit`, `catalog_order`, `state`, `gate`, `validate_registry()` = [].
- `tools/ui_mod_acl_m4_catalog_e2e.py` на извлечённом `4f8d7007`: rc=0, failures=0. 1440→4 колонки, 1280→3, 768→2, 390/320→1; 21 карточка на каждом; высота 132–162.06 (в 132–164); scrollWidth==viewport (overflow 0); 1280 first viewport 8 карточек; 409 — 1 POST, баннер «Настройка изменилась в другом окне», diff/«Применить свою»/«Загрузить серверное», без тоста «сохранена»; 390/320 rowH=btnH=44, overlap 0; denied/read-only, D6-бейджи, tri-state. Отчёт: `deployed-e2e/e2e-report-2.58.210.json`, скриншоты `deployed-e2e/catalog-*-2.58.210.png`.
- Browser Use (Chrome 156, публичный URL): шелл загружается, но Mini App без Telegram-контекста показывает auth-gate «Миниапп открыт без Telegram-контекста — откройте админку через кнопку меню в боте», карточек/каталога 0 — живой TMA-каталог не проверен (честное ограничение, не имитировалось). Скриншоты: `bu-auth-gate-1440-2.58.210.png`, `bu-auth-gate-390-2.58.210.png`.

## Ограничения
- Живой Telegram Mini App с реальным initData/клиентом недоступен агенту: каталог/tri-state/409 проверены на deployed-байтах локальным Chromium и публичной отдачей, но не в живом TMA.
- W2/W3, `#/access/roles` (M4C) и «Статус» (M4B) в релиз не входят.

## Rollback
Не потребовался: health/version/schema/identity/preservation — все проверки прошли. Цель отката `37f6c76f` (2.58.209), schema 47, DDL 0, backup `pre_deploy_258210…` присутствует; авто-rollback не срабатывал.

## Операционные заметки
Два подготовительных прогона остановились **до** изменений прода (fail-closed): (1) проверка backup использовала строгое равенство `smart_messages`, живая БД успела добавить 15 сообщений — заменено на bracket before≤backup≤after; (2) баг моего digest-хелпера (5-tuple). Оба раза checkout/restart не выполнялись, health прода оставался 2.58.209/200. Временные файлы `/tmp/_d258210*` и неудачные копии удалены; финальная проверка: `/tmp` чист, 258208 удалена с sidecars, free 69 182 992 KB.
