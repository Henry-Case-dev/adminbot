# Deploy 2.58.226 — P0-HC (history coverage / temporal evidence / Telegram egress)

- Исполнитель: DevOps (subagent). Хост `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- Деплой завершён: **21.11.2026 18:59 +12:00 (06:59 UTC)**; restart 18:55:14 +12:00 (06:55:14 UTC).
- Итог: **DEPLOY OK**, identity **`verified_deployed`**. VERIFIED не заявляется — это решение Reviewer/PM.
- Машиночитаемо: `deploy-2.58.226.json`.
- Авторизация: delta review r2 `APPROVED_FOR_DEPLOY` (master `21d17cf1d`), точный tip
  `1cc019ad55bd26f465353ba97588cfc28ead859b`.

Прогресс доказательств: `[####################] 100%` (деплой, health local/public, identity, schema/DDL,
digests pre==post, journal, диск/retention, собственная очистка).

## 1. Идентичность релиза

| Поле | Значение |
|---|---|
| Ветка | `release/p0-hc-2.58.226` |
| Задеплоен tip | **`1cc019ad55bd26f465353ba97588cfc28ead859b`** |
| Content tip (продукт) | `5dd588201c27419d93f9414c66b9aac5557e34b9` (reviewed `REL226-F1` fix) |
| Product candidate | `4bb7e593c5d4b085290ff7f034f0f1b28b0233bb` (+ reviewed test delta `e26ebc163`, fix `a7200eba`→cherry-pick `5dd588201`) |
| База/rollback | `1b7d43333b5be8fcbceff2fc82ff8436e5947e9d` (2.58.225, schema 48, DDL 0) |
| Версия / схема / DDL | 2.58.226 / 48 / 0 |
| Delta review | `delta-review-r2.md` sha256 `86734e58935aaeb609253f6c488b4425a3a7e8a81e24fc7f714f6caede17efe2` (11 994 B), **APPROVED_FOR_DEPLOY** для exact `1cc019ad5` |

`origin/release/p0-hc-2.58.226` после `git fetch --prune` = `1cc019ad5…` (сверено до checkout),
upstream в identity после рестарта = `1cc019ad5…`.

**Provenance acceptance (без искажений):** приёмочный прогон round-5 шёл на reviewed candidate
`4bb7e593c` (+ test-only `e26ebc163`); deployed content tip `5dd588201` дополнительно содержит
reviewed `REL226-F1` fix (speech-ветка `_history_lines` — метка вместо raw `tg:`/uid).
Все acceptance-пути `_history_lines` байт-идентичны (harness вызывает её без `projection`/
`SpeechProjection`), изменённая speech-ветка покрыта regression-тестами и независимой payload-пробой
(review r2 §5). Это формулировка `REL226-N5`, а не заявление о полном совпадении байт релиза и кандидата.

## 2. Pre-state (recon, до checkout)

HEAD `1b7d43333…` / `release/mod-acl-m4b2-2.58.225`, tracked dirty 0, untracked 0,
`APP_VERSION=2.58.225`, unit `active/running`, `NRestarts=0`, MainPID 2703648 (start 2026-11-20 15:18:44Z).
`/healthz` local 200 `2.58.225`, `/api/health` 200. Manifest: `deployed_sha=1b7d43333…`,
previous `275a1b7c…/2.58.224`.
DB `local_database.db` 4 896 145 408 B + WAL 13 558 952 B, `user_version=48`, 130 таблиц,
`schema_migrations` 37 строк (max 48), `quick_check=ok`.
Свободно 63 478 407 168 B (58.9 GiB) — достаточно для копии 4.90 GB; guard `free > 8 GB` не сработал.

## 3. Backup (pre-deploy)

| Параметр | Значение |
|---|---|
| Файл | `backups/predeploy-258226-20261121T065032Z.db` |
| Размер | 4 896 280 576 B (4.56 GiB) |
| sha256 | `f9fe133e0dda6d2b36c23b14b18f905562b833132d79a3c412ced71d94625168` |
| integrity / quick_check | `ok` / `ok` |
| user_version / таблиц | 48 / 130 |
| Метод | `sqlite3.Connection.backup`, источник `mode=ro`; создан до checkout (06:50:32Z, 276.5 s) |

Rollback-копия `predeploy-258225-20261120T151434Z.db` (2.58.225) сохранена.
Retention не выполнялся вручную: `disk cleanup --apply` (deploy keep=2) удалил только
`predeploy-258224` (см. §8).

## 4. Checkout и манифест

- `git fetch --prune origin` rc 0; появились `origin/release/p0-hc-2.58.226` = `1cc019ad5…` (и ветки `p0/hc-c1`, `p0/hc-c2`).
- Guard: pre-HEAD обязан быть `1b7d43333…` — совпал; tracked dirty 0.
- `git checkout -B release/p0-hc-2.58.226 1cc019ad5…` rc 0; HEAD `1cc019ad5`, branch совпадает, tracked dirty 0, `APP_VERSION=2.58.226`.
- `python -m py_compile` на 12 product-файлах (`config/settings.py`, `services/canonical_context.py`, `services/database.py`,
  `services/direct_chat_service.py`, `services/direct_l1.py`, `services/mca_retrieval_context.py`,
  `services/prompt_style_blocks.py`, `services/summary_memory.py`, `services/telegram_markup.py`,
  `services/thread_chain.py`, `services/tool_router.py`, `services/tool_schemas.py`) → `COMPILE_OK`.
- `git diff --name-only 5dd588201..HEAD -- services config handlers web database.py migrations prompts` = **0 файлов**
  (docs-only хвост), т.е. запущенные product-байты = reviewed content tip.
- Product-дельта база→tip: 12 файлов, `+2467/−100` (`services/telegram_markup.py` 849/0,
  `services/tool_router.py` 791/31, `services/direct_chat_service.py` 562/41, `services/mca_retrieval_context.py` 104/10,
  `services/canonical_context.py` 53/5, `services/summary_memory.py` 44/6, `services/thread_chain.py` 37/2,
  `services/direct_l1.py` 13/1, `services/prompt_style_blocks.py` 6/1, `services/tool_schemas.py` 3/1,
  `services/database.py` 4/1, `config/settings.py` 1/1). Полный diff (с тестами/доками) 143 файла.
- Манифест записан **до** рестарта, `deployed_at=2026-11-21T06:55:14.526155Z`:
  `deployed_sha=1cc019ad5…`, `version=2.58.226`, `effect=deploy`, `dirty_tracked=false`,
  `release_branch=release/p0-hc-2.58.226`, `previous_sha=1b7d43333…`, `previous_version=2.58.225`, `deployer=devops-258226`.

## 5. Рестарт, health, схема, identity

| Проверка | Результат |
|---|---|
| `systemctl restart admin_bot` | rc 0, 06:55:14Z; `active/running`, MainPID **2894444**, ExecMain/ActiveEnter 06:55:16Z |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.226"}`; `/api/health` 200 |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.226"}` (06:58:30Z, с Windows по HTTPS) |
| Схема | `user_version=48`, 130 таблиц, `schema_migrations` 37 строк (max 48), `quick_check=ok` |
| DDL | startup `migrations: start | pending=[]` → `complete | user_version=48 | total 0.0s` → **DDL 0** |
| `schema_migrations` pre==post | sha256 строк `711b9737…` == `711b9737…` (pre — из backup-копии, post — live) |
| Identity | **`code=verified_deployed`**, `deployed_sha=checkout_sha=1cc019ad55bd26f465353ba97588cfc28ead859b`, `dirty=false`, `previous=1b7d43333…/2.58.225`, `version_provenance=runtime 2.58.226 = manifest 2.58.226, consistent=true`, `process_started_at=2026-11-21T06:55:16.130Z` > `deployed_at=06:55:14.526Z`, upstream `refs/remotes/origin/release/p0-hc-2.58.226` = `1cc019ad5…`, `reason=""` |
| `NRestarts` | 0 (после нашего restart новых автоперезапусков нет; повторная проверка 06:59:26Z) |
| Checkout после | HEAD `1cc019ad5…`, branch `release/p0-hc-2.58.226`, tracked dirty 0 |

## 6. Сохранность настроек/профилей/промптов

PostgreSQL read-only (`BEGIN READ ONLY`), md5 по `string_agg(row::text)` (первые 16 hex), pre (2.58.225) vs post (2.58.226) — **идентичны**:

| Объект | Строк | md5 pre | md5 post | Итог |
|---|---:|---|---|---|
| `bot_settings` | 548 | `ecb33edcd2417e34` | `ecb33edcd2417e34` | UNCHANGED |
| `chat_profiles` (per-chat overrides) | 3 | `1f5040a0fde22347` | `1f5040a0fde22347` | UNCHANGED |
| `prompt_revisions` | 192 | `dc543aba8235586b` | `dc543aba8235586b` | UNCHANGED |
| `prompt_activations` | 190 | `295998acd2d5bb63` | `295998acd2d5bb63` | UNCHANGED |
| `bot_roles` / `bot_admins` / `chat_admins` | 4 / 3 / 1 | `5446e7d4e1b3dbbb` / `894309cda0acae0c` / `31d503dd97f6dff2` | те же | UNCHANGED |

`keys.*` — 18 строк (значения не читались/не выводились). `.env` не изменялся:
mtime `2026-11-07 00:54:08.246Z`, размер 8184 B, sha256-префикс `a490fc0c…` pre==post.
Релиз не добавляет флагов, моделей, настроек, промптов и DDL.

## 7. Журнал (attribution)

- Окно `06:55:14Z → 06:56Z` (первый прогон): 357 строк, **0 CRITICAL, 0 Traceback, 0 ERROR, 0 `HTTP 402`**.
- Окно `06:55:14Z → 06:59:26Z` (повтор): 384 строки, **0 CRITICAL, 0 Traceback, 0 ERROR, 0 `HTTP 402`**.
- Shutdown прежнего процесса 2703648 штатный: `[shutdown] summary: stopped accepting new work`,
  `[shutdown] polling stop | graceful=True | elapsed_ms=252`; новых CancelledError/Traceback нет.
- Новый процесс 2894444: чистая инициализация, `pending=[]`, DDL 0.
- Внешний `LLM HTTP 402` в этом окне не встретился — состояние провайдерского баланса деплоем не затрагивалось
  (ни настроек, ни ключей, ни моделей не менялось); ограничение `HC-ACC-FREE-SPEECH`/`HC-ACC-NO-OBJECTIVITY`
  остаётся `not_executed` и не маскируется этим прогоном.

## 8. Диск / retention / собственная очистка

- `disk audit` (post): deploy_backup 3 (13.3 GiB) + db_backup 1 (4.2 GiB) + other/facts/jsonl ≈ 0.1 GiB → total 17.6 GiB.
- `disk cleanup` (dry): 1 кандидат `predeploy-258224` (`deploy_keep_newest_2`).
- `disk cleanup --apply`: `deleted=1 bytes_freed=4 678 070 272 skipped=0 errors=0`.
  Остались `predeploy-258226` (pre-deploy 2.58.226) + `predeploy-258225` (**rollback-копия для 1b7d43333/2.58.225**).
- Свободно после cleanup: 63 266 873 344 B (58.9 GiB, 37% used). До деплоя было 63 478 207 168 B.
- `/tmp/_*` — 0 после очистки; агентских процессов (`release_manifest|git fetch|checkout`) с `ppid=1` — 0.
- У `predeploy-258226` остался SQLite sidecar `-shm` 32 768 B (создан read-only проверкой копии),
  как и у ранее сохранённого `predeploy-258225`; категория `other`, retention-managed, данные не затронуты.
- Крупных временных копий/выгрузок не создавалось; исследовательских процессов на хосте не запускалось.

## 9. Команды (санитизировано)

```
# 1) recon (read-only)
df -h / ; systemctl show admin_bot -p ActiveState -p SubState -p MainPID -p NRestarts -p ExecMainStartTimestamp
git -C /var/www/admin_bot rev-parse HEAD ; git status --porcelain --untracked-files=no
curl -s http://127.0.0.1:8000/healthz ; cat .deploy/release.json
python3 -c 'sqlite3 read-only: pragma user_version/quick_check, schema_migrations'
venv/bin/python: asyncpg BEGIN READ ONLY → md5(string_agg(x::text)) для settings/profiles/prompts/roles

# 2) deploy (один прогон)
git -C /var/www/admin_bot fetch --prune origin
git -C /var/www/admin_bot checkout -B release/p0-hc-2.58.226 1cc019ad55bd26f465353ba97588cfc28ead859b
venv/bin/python -m py_compile <12 product-файлов>
venv/bin/python: sqlite3.Connection.backup('file:local_database.db?mode=ro' → backups/predeploy-258226-20261121T065032Z.db)
sha256sum backups/predeploy-258226-20261121T065032Z.db
venv/bin/python tools/release_manifest.py --deployer devops-258226
systemctl restart admin_bot
curl -s http://127.0.0.1:8000/healthz  (200, 2.58.226)
venv/bin/python -c 'services.deploy_identity.collect_identity(process_started_at=<from /proc>)'
journalctl -u admin_bot --since 2026-11-21T06:55:14Z --no-pager
venv/bin/python manage.py disk audit ; disk cleanup ; disk cleanup --apply
rm -f /tmp/_h.json /tmp/_j258226.log

# 3) verify (read-only, 06:59:26Z)
systemctl show admin_bot -p ActiveState -p SubState -p MainPID -p NRestarts
git rev-parse HEAD ; git status --porcelain --untracked-files=no ; curl /healthz
journalctl -u admin_bot --since 2026-11-21T06:55:14Z --no-pager | counts
```

## 10. SSH / fail2ban

- 3 последовательных коннекта, без параллельных и без фоновых поллеров:
  recon 06:46:25Z, deploy-сессия 06:50–06:57Z, verify 06:59:26Z.
- Логин только из `deploy_commands.txt` (значения не печатались и не коммитились); auth-fail не было,
  fail2ban не срабатывал, SSH не блокировался. Сканов/брутфорса не выполнялось.

## 11. Rollback

- Не использован. Цель `1b7d43333…` (2.58.225) доступна, ветка `release/mod-acl-m4b2-2.58.225` есть локально,
  rollback-копия `predeploy-258225` на месте, схема 48/DDL 0 — данные и настройки совместимы.
- Команды: `git reset --hard 1b7d43333` → `python tools/release_manifest.py --effect rollback` → restart →
  health 200 `2.58.225`, schema 48, данные не трогать.

## 12. Ограничения

1. Post-deploy проверки — только read-only по контракту §3.1 runbook: **никаких** тестовых сообщений,
   LLM-вызовов, синтетических вопросов и правок в рабочих чатах. Поведенческая матрица P0 подтверждена
   до деплоя (round-5 acceptance на candidate + reviewed fix); на проде проверена **deployed-byte identity**
   (0 product-файлов между content tip и HEAD).
2. `HC-ACC-FREE-SPEECH` / `HC-ACC-NO-OBJECTIVITY` остаются `not_executed` из-за внешнего `LLM HTTP 402`
   (баланс провайдера) — это не дефект релиза и не повод для rollback; настройки не менялись.
3. VERIFIED не заявляется: деплой-доказательства передаются Reviewer/PM.
4. `REL226-N1`/`N2`/`N4`/`N5` — nonblocking backlog, этим прогоном не исправлялись.
5. `artifact.schema_version` в manifest не пишется (фактическая схема проверена отдельно: 48/130/37, DDL 0).
6. Live-TMA, живой Writer и реальная Telegram-доставка в этом прогоне не проверялись (нет авторизованной сессии, внешний 402).

## 13. Артефакты

- `deploy-2.58.226.md` (этот файл), `deploy-2.58.226.json` (машиночитаемый свод).
- Секретов, текстов сообщений, значений ключей и содержимого `.env` в evidence нет.
