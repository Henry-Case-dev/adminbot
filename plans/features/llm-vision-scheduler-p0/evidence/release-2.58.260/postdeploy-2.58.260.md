# Release 2.58.260 — deploy evidence (F-STALL-01 loop-lag watchdog + MOD-ACL card fix)

Состояние снято read-only 2026-11-28 после перезапуска рабочего окружения; деплой выполнен ранее
(`.deploy/release.json` → `deployed_at=2026-11-27T15:22:44.291007Z`, deployer `devops-2.58.260`).
Независимое дельта-ревью: `review-r1/review-r1.md` sha256 `ff5e5210…` APPROVED_FOR_DEPLOY; assembly `assembly.md` sha `3302a1ad…`.

## Идентичность

| Поле | Значение |
|---|---|
| deployed_sha | `7b68bd25d6f35df23695090c9a049c1173210987` |
| product tip | `e967d1d0831c2a72af001d1a43a95a46d7ea9c36` (bump 2.58.260) |
| previous | `1defb4e05fc3ed5cd1566b46af4eac0abd73a814` / 2.58.259 |
| APP_VERSION | 2.58.260 (settings, локальный healthz, публичный healthz) |
| manifest | `effect=deploy`, `version=2.58.260`, `schema=1`, `previous_version=2.58.259`, `dirty_tracked=false` |
| unit | `ActiveState=active`, `SubState=running`, `NRestarts=0`, `MainPID=1005778`, `ExecMainStartTimestamp=2026-11-27 15:22:46 UTC`, `User=adminbot`, `ExecStart=venv/bin/python bot.py`, `127.0.0.1:8000` |

`HEAD == deployed_sha`, `git status` пуст. Согласование по времени: mtime `web/app.js` 15:22:43 < manifest 15:22:44 < старт unit 15:22:46.

## Проверки

1. HTTP: `http://127.0.0.1:8000/healthz` → 200 `{"status":"ok","version":"2.58.260"}`; публичный `https://admin-bot.duckdns.org/healthz` → тот же body.
2. Bundle: `web/index.html` содержит только шаблон `src="/web/app.js?v=__APP_VERSION__"`; отданный HTML несёт единственный токен `2.58.260` (0 пинов `2.58.259`, 0 плейсхолдеров). `sha256(web/app.js)` на диске = `8d741a40ed8d06a93ef9e46870c98869415c14bb0c40e22170a16181338e999a` (2 729 538 B) — отданный по HTTPS `/web/app.js` побайтово совпадает. `/app.js` и `/static/app.js` — SPA-fallback, не бандл.
3. Хранилище: активный стор — **PostgreSQL** (`adminbot`, контейнер `adminbot-postgres`, 21 MB): 30 таблиц, 53 индекса, `bot_settings` 549 (совпадает с `config_cache settings=549`), невалидных constraint 0, роли 4 / админы 3. `PRAGMA`-проверки к активному стору неприменимы — SQLite-файлы на хосте есть, но не являются активной базой настроек. Таблиц `prompts`/`*vec*` в PG нет: промпты приходят из `prompt_release_policy` (на старте `release=evol-016-cutover, blocks=112, changed=0, retired=0`).
4. **Сторож задержек:** в journal `services.loop_lag_watchdog - INFO - [loop_lag] watchdog started | warn_s=5.000 tick_s=1.000 min_interval_s=60.000` — заводские значения, сторож отработал при старте. Переопределений нет (`systemctl show … Environment=` пусто, `grep LOOP_LAG .env` = 0). Записей о превышении `loop_lag` за 11 минут — 0. Отдельного имени потока в `/proc/<pid>/task/*/comm` нет (Python не переименовывает comm; все 15 потоков — `python`), liveness подтверждён строкой старта и отсутствием срабатываний.
5. Журнал 15:22:46→15:33:56 UTC (881 строка): 2 ERROR/CRITICAL/Traceback — оба предсуществующие и не связанные с релизом (`anticliche step=fetch status=error reason=sources_unavailable`, `step=refresh reason=fetch_error`). Упоминаний `mod_acl` — 0.
6. Диск: `/` 99G, занято 51G, свободно **44G (54 %)**, inodes 3 %. `disk audit`: итого 18.5 GiB в `backups` — db_backup 5.9 GiB ×1, deploy_backup 12.7 GiB ×2 (`predeploy-258257`, `predeploy-258258`), facts_export 8 MiB. Прогноз при текущем темпе 48.4 GiB / 30 дней — retention deploy-пула (keep=2) на границе, применить при следующем релизе/обслуживании.
7. База отката: `git cat-file -t 1defb4e05` → commit; dry-run не запускался (пишет манифест), база отката на месте. DDL Δ = 0, откат code-only.

## Ограничения доказательств

- Счётчик 5xx недоступен: фронт — Caddy, `/var/log/caddy` пуст, access-лога нет; публичные `/` и `/healthz` отдают 200.
- Векторная таблица `graph_facts_vec` и SQLite-целостность в этом сеансе не проверялись: активный стор настроек — PostgreSQL, где таких таблиц нет. Уточнение важно для задачи `p0-fts-index-integrity-01`: дефект `graph_facts_fts` найден в `local_database.db` (SQLite-стор памяти), поэтому `memory fts-check/repair` должен применяться к этому файлу, а не к PG.
- Модельное поведение на живом вводе не проверялось (инъекция в реальный чат не выполнялась).

## Итог

**Деплой 2.58.260 подтверждён:** HEAD `7b68bd25` == `deployed_sha`, дерево чистое, `dirty_tracked=false`, версия 2.58.260 из трёх независимых источников, отданный `/web/app.js` побайтово равен диску, unit active/running без рестартов, сторож запущен с заводскими порогами и не срабатывал, новых ошибок в журнале нет.
