# Deploy 2.58.229 — MOD-ACL-UX-01 M4C C1 (Roles page)

- Роль: DevOps. Хост `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- Время: **22.11.2026 04:14–04:32 +12:00** (2026-11-21 16:14–16:32 UTC).
- Итог: **DEPLOY OK**, identity **`verified_deployed`**. VERIFIED этим прогоном не заявляется — передаётся Reviewer/PM.
- Машиночитаемый свод: `deploy-2.58.229.json`.
- Авторизация: delta review r1 `APPROVED_FOR_DEPLOY` (master `d93f0b979`), точный tip
  `94e227a2c096f4cc7b987c3253563bf0df442d17`; base/rollback `374dc60609986a9250170a34a48c93bf2ba85e29` (2.58.228).
  Runbook `deploy-runbook-2.58.229.md` существует на release-ветке (в `origin/master` его нет) — прочитан
  из `94e227a2c`; условия §3–§5 выполнены.

Прогресс прогона: `[####################] 100%` (recon+preflight 6.4, checkout, backup, manifest,
restart, health local/public, identity, schema/DDL, served-byte identity, digests pre==post,
journal, disk/retention, temp cleanup).

## 1. Идентичность релиза

| Поле | Значение |
|---|---|
| Ветка | `release/mod-acl-m4c1-2.58.229` |
| Deployed SHA (actual HEAD) | **`94e227a2c096f4cc7b987c3253563bf0df442d17`** |
| Content tip | `f8834c44609ef0d6463f219d7c5fd1b879d3aec6` |
| Base/rollback | `374dc60609986a9250170a34a48c93bf2ba85e29` (2.58.228, schema 48, DDL 0) |
| Версия / schema / DDL | 2.58.229 / 48 / 0 |
| Delta review | `delta-review-r1.md`, `APPROVED_FOR_DEPLOY` ровно на `94e227a2c` |

`origin/release/mod-acl-m4c1-2.58.229` = `94e227a2c…` (`git rev-parse` после `fetch --prune`; identity
`upstream_head` подтверждает тот же SHA). Product-diff content tip → HEAD
(`web services config handlers database.py migrations prompts`) **пуст** — дальше только docs-коммиты
`plans/**`; проверено на идентичном диапазоне коммитов локально (та же Git-история) и в прогоне деплоя.
`py_compile` 4 файлов (`config/settings.py`, `web/api/access.py`, `web/api/routes.py`, `services/access.py`)
на блобах `94e227a2c` — `COMPILE_OK`.

## 2. Pre-state (до checkout)

HEAD `374dc6060…` / `release/mod-acl-m4b3-2.58.228`, tracked dirty 0, `APP_VERSION=2.58.228`,
unit `active/running`, MainPID **2944369**, `NRestarts=0`, ExecMainStart `2026-11-21 10:56:30 UTC`.
Manifest до деплоя: `deployed_sha=374dc6060…`, `version=2.58.228`, previous `c8cf54c1a…/2.58.227`.
Local `/healthz` 200 `2.58.228`. SQLite: 4 991 561 728 B + WAL 13 958 592 B, `user_version=48`,
`quick_check=ok`, 129 таблиц (+1 internal `sqlite_sequence` = 130, как в предыдущих evidence),
`schema_migrations` 37 строк (max 48), row-sha16 `38df78a0ca875bb0`. Свободно 62 936 190 976 B (59G, 38%).

## 3. Preflight 6.4 (read-only, до backup)

PostgreSQL `BEGIN READ ONLY`, production:

| Запрос | Ожидание | Факт |
|---|---|---|
| (a) `bot_roles` | 4 встроенные, `is_custom=false` | **4**: `admin` (`global_admin`, `{"wildcard": true}`), `local_admin` (`sections`: limits/flags/reactions/content/chat_lore), `moderator` (`sections`: limits; actions control.start/stop/restart), `user` (`{}`) — все `is_custom=false` |
| (b) `bot_admins` | 3 | **3** |
| (c) custom-роль с `section.access`/wildcard | 0 строк | **0 строк** |

Preflight пройден; S1 не требуется. Назначения не менялись деплоем: post `bot_admins=3`
(digest pre==post).

## 4. Backup

| Параметр | Значение |
|---|---|
| Файл | `/var/www/admin_bot/backups/predeploy-258229-20261121T161932Z.db` |
| Размер | 4 991 950 848 B |
| sha256 | `68ce39fec830c6ce35a8cc15e47c9736b7e2d4eb57638eebd4f3cb21ae776feb` |
| integrity / quick_check | `ok` / `ok` |
| user_version / таблиц | 48 / 129 (+1 internal = 130) |
| Метод | `sqlite3.Connection.backup` из `file:local_database.db?mode=ro` |
| Rollback-копия | `predeploy-258228-20261121T104920Z.db` (4 930 584 576 B) — **сохранена** |

Sidecar-файлы `-shm`/`-wal` от проверки backup удалены сразу после верификации.

## 5. Checkout и manifest

- `git fetch --prune origin` rc 0; checkout `94e227a2c…` в `release/mod-acl-m4c1-2.58.229`, tracked dirty 0,
  `APP_VERSION=2.58.229`.
- Manifest записан **до restart** штатным `python tools/release_manifest.py --deployer devops-258229`:

```json
{"deployed_at": "2026-11-21T16:24:04.415148Z", "deployed_sha": "94e227a2c096f4cc7b987c3253563bf0df442d17", "deployer": "devops-258229", "dirty_tracked": false, "effect": "deploy", "previous_sha": "374dc60609986a9250170a34a48c93bf2ba85e29", "previous_version": "2.58.228", "release_branch": "release/mod-acl-m4c1-2.58.229", "schema": 1, "version": "2.58.229"}
```

`deployed_sha` = фактический HEAD `94e227a2c` (не evidence content tip `f8834c446`) — **REL-229-DR-01
закрыт для этого деплоя**: проверка велась против фактического манифеста.
- `systemctl restart admin_bot` rc 0 в 16:24:04Z; новый MainPID **3012610**, ExecMainStart 16:24:06Z,
  `NRestarts=0`.

## 6. Postdeploy (read-only)

| Проверка | Результат |
|---|---|
| `/healthz` local | 200 `{"status":"ok","version":"2.58.229"}` |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.229"}` (host curl и независимо с Windows по HTTPS) |
| Checkout | HEAD `94e227a2c…`, branch `release/mod-acl-m4c1-2.58.229`, tracked dirty 0, `APP_VERSION=2.58.229` |
| Schema | `user_version=48`, 129 таблиц (+1 internal = 130), `schema_migrations` 37 (max 48), row-sha16 `38df78a0ca875bb0` pre==post, `quick_check=ok` |
| DDL | `migrations: start \| current user_version=48 \| pending=[]` → `complete \| user_version=48 \| total 0.0s` → **0 DDL** |
| Identity | **`code=verified_deployed`**, `deployed_sha=checkout_sha=HEAD=94e227a2c…`, `dirty=false`, previous `374dc6060…/2.58.228`, `version_provenance` runtime=manifest=2.58.229 `consistent=true`, `process_started_at=16:24:05.820Z` > `deployed_at=16:24:04.415Z`, upstream `release/mod-acl-m4c1-2.58.229` = `94e227a2c…`, `conflict=[]` |
| `NRestarts` | 0 (16:31:26Z) |

## 7. Served-byte identity

Local (`127.0.0.1:8000`) и public (`https://admin-bot.duckdns.org`) дали **идентичные** sha256:

| Файл | sha256 | Размер | Комментарий |
|---|---|---|---|
| `/web/app.js` | `59a583fca1b514e6bdb5f791faa268ffef6af16692aad1d199e14c4cb3f288ef` | 2 551 600 | байт-в-байт = git-блоб `94e227a2c` |
| `/web/index.html` | `105d391de0c469913d6dc9ca0af3be11bc277e1eec589875b36d884bcd7e2e77` | 1 469 545 | 18× `?v=2.58.229` |
| `/web/static/app.css` | `8a55ed9db3ed74e3605588daaf09ac5a2a44515817f920feed48074350ec008d` | 520 929 | байт-в-байт = git-блоб |
| `/static/app.css` (effective) | `020adc627b8c036e29c3ee74274523a6779529cff52733c256540120144af0ed` | 520 915 | 2× version-подстановка |

Reverse-substitution: served `index.html` (`2.58.229`→`__APP_VERSION__`, 18 замен) =
`db30ba904d60ab2cba5331089a880f00713f89c0ad2ad46eb7977fc8d385b79b` = git-блоб; served `/static/app.css`
(2 замены) = `8a55ed9d…` = git-блоб. Единственное отличие `/static/app.css`: `__APP_VERSION__` (15) →
`2.58.229` (8) ×2 = −14 B в CSS-комментарии; это документированная version-подстановка, а не устаревший
байт. Index ссылается на `/static/app.css?v=2.58.229` и `/web/app.js?v=2.58.229`. Продуктовые байты
идентичны reviewed-кандидату.

## 8. Сохранность настроек/профилей/промптов

PostgreSQL read-only, md5 `string_agg(row::text)`, pre (16:15–16:17Z) vs post (16:26–16:27Z) — **идентичны**:

| Таблица | Строк | md5 pre = post |
|---|---:|---|
| `bot_settings` | 548 | `ecb33edcd2417e34d38ff6b8f8e60214` |
| `chat_profiles` | 3 | `f176da8ebc20418ce31f8b69399dad29` |
| `prompt_revisions` | 192 | `dc543aba8235586bddf1a4c0c6aff290` |
| `prompt_activations` | 190 | `295998acd2d5bb63e25953eb0c64f7be` |
| `bot_roles` / `bot_admins` / `chat_admins` | 4 / 3 / 1 | `5446e7d4e1b3dbbb2620b900e3bd976f` / `894309cda0acae0c1b48b54769e164ab` / `31d503dd97f6dff2649b6b18d25bd7c3` |

`.env` не менялся: 8 184 B, mtime `2026-11-07 00:54:08.246Z`, sha16 `a490fc0c814143a7` pre==post.
Новых флагов/моделей/промптов/DDL нет.

## 9. Journal

- Окно деплоя `16:24:04Z → 16:27:05Z`: 413 строк, **0 ERROR, 0 CRITICAL, 0 Traceback, 0 HTTP 402**.
- Окно контроля `16:24:04Z → 16:31:26Z`: 653 строки, 0 CRITICAL, 0 Traceback, **2 ERROR** — обе
  `services.anticliche_worker` в 16:29:10Z (внешний источник Wikipedia: `sources_unavailable problems=0`
  и `fetch_error reason=wikipedia count=0`); тот же pre-existing паттерн, что на 2.58.225–2.58.228,
  к дельте C1 (web UI + read-only access) отношения не имеет.
- Shutdown старого PID 2944369: `[shutdown] bye | elapsed_ms=419`, без Traceback. Новый PID 3012610:
  `pending=[]`, `user_version=48`, DDL 0, startup recovery без аномалий.

## 10. Диск / retention / временные артефакты

- `disk audit` (после backup): deploy_backup 3 (14.8 GiB) + db_backup 1 (4.2 GiB) + facts_export 6.8 MiB
  + jsonl 5 + other 7 → total **19 385 089 975 B (18.1 GiB)**.
- `disk cleanup` (dry): 1 кандидат `predeploy-258227` (4 908 417 024 B, `deploy_keep_newest_2`).
- `disk cleanup --apply`: `deleted=1 bytes_freed=4 908 417 024 skipped=0 errors=0`; сохранены
  `predeploy-258229` (этот деплой) и `predeploy-258228` (**rollback-копия 2.58.228**).
- Свободно после: 62 841 458 688 B (~58.5 GiB, 38% used; `/dev/vda1` 35G/99G).
- Временные файлы прогона (`/tmp/.r229*`, journal-дампы) удалены; процессов `ppid=1` от агентской работы
  нет (в выборке только системные сервисы: qemu-ga, xray, rsyslogd, ModemManager, caddy).

## 11. SSH / fail2ban

4 последовательных подключения без параллельных/фоновых/циклов: recon 16:14–16:17Z, основной прогон
16:19–16:27Z, короткий read-only контроль 16:27–16:31Z, точечная очистка sidecar ~16:32Z. Auth-фейлов нет,
fail2ban не срабатывал; логин только из `deploy_commands.txt` (значения не печатались и не коммитились).

## 12. Rollback

Не использовался. База `374dc6060…` доступна (ветка 2.58.228 в удалённом origin и локальном reflog),
rollback-копия `predeploy-258228-…` сохранена; схема 48/DDL 0 — downgrade данных не нужен. При откате:
checkout `374dc6060…` (ветка `release/mod-acl-m4b3-2.58.228`) → `release_manifest.py --effect rollback` →
`systemctl restart admin_bot` → health 200 `2.58.228`, schema 48, journal без новых fatal; данные не трогать.

## 13. Ограничения и findings

1. Post-deploy строго read-only: сообщений в чаты, LLM-вызовов, live-chat/TMA-сессий не было;
   `/api/roles`, `/api/roles/tree`, `/api/admins` не вызывались (нужна TMA auth). Роли проверены
   read-only SQL и served-byte identity; UI-смоук на production не выполнялся.
2. **SCN-01 (live non-global/TMA)** остаётся **RFL** — не входит в этот прогон и не заявляется VERIFIED.
3. **REL-229-DR-01** — закрыт для деплоя: манифест записан на фактический HEAD `94e227a2c`, пост-проверка
   велась против него. **REL-229-DR-02** (формулировка диапазона `git diff --check`), **BL-REL-229-01**
   (390 px affordance третьей вкладки), **BL-REL-229-02** (незакоммиченные PNG в чужом worktree) —
   backlog, не исправлялись, на деплой не влияют.
4. Pre-existing фейлы (4 pin-guard, 3 JS suite, 1 Python test) известны из delta review; в этом прогоне
   не перепрогонялись и pass не засчитаны.
5. Транспорт локального окна вывода обрезал первые ~100 строк основного прогона (как и в 2.58.228);
   недостающие backup/manifest/health значения восстановлены отдельным **read-only** контролем и
   identity-выводом, ничего не синтезировано.
6. `schema_migrations` фактически 37 строк (max 48) — совпадает с 2.58.224–2.58.228; таблиц 129 без
   internal `sqlite_sequence` (130 с ним) — та же метрика, что в предыдущих evidence.
7. VERIFIED не заявляется: production-bound evidence передаётся Reviewer/PM; 18 строк остаются
   VERIFIED-eligible.

## 14. Санитизированные команды

```
# recon (read-only)
df -h / ; systemctl show admin_bot -p ActiveState -p SubState -p MainPID -p NRestarts -p ExecMainStartTimestamp
git -C /var/www/admin_bot rev-parse HEAD ; git branch --show-current ; git status --porcelain --untracked-files=no
curl -s http://127.0.0.1:8000/healthz ; cat .deploy/release.json ; sha256sum .env | cut -c1-16
venv/bin/python: sqlite3 mode=ro (user_version/quick_check/tables/schema_migrations)
venv/bin/python: asyncpg BEGIN READ ONLY → preflight 6.4 + md5(string_agg(x::text)) настроек/ролей

# deploy
git -C /var/www/admin_bot fetch --prune origin
git -C /var/www/admin_bot checkout -B release/mod-acl-m4c1-2.58.229 94e227a2c096f4cc7b987c3253563bf0df442d17
git diff --name-only f8834c446..HEAD -- web services config handlers database.py migrations prompts   # 0
venv/bin/python: sqlite3.Connection.backup('file:local_database.db?mode=ro' → backups/predeploy-258229-20261121T161932Z.db)
sha256sum backups/predeploy-258229-20261121T161932Z.db
venv/bin/python tools/release_manifest.py --deployer devops-258229
systemctl restart admin_bot
curl -s http://127.0.0.1:8000/healthz ; curl -s https://admin-bot.duckdns.org/healthz
curl -s -o f http://127.0.0.1:8000/web/{app.js,index.html} ; /web/static/app.css ; /static/app.css
venv/bin/python -c 'services.deploy_identity.collect_identity("/var/www/admin_bot", process_started_at=<proc>)'
journalctl -u admin_bot --since 2026-11-21T16:24:04Z --no-pager
venv/bin/python manage.py disk audit ; manage.py disk cleanup ; manage.py disk cleanup --apply
```

## 15. Артефакты

- `deploy-2.58.229.md` (этот файл), `deploy-2.58.229.json` (машиночитаемый свод).
- Секреты, токены, ключи, текст сообщений и значения `.env` в evidence не включены.
- Коммит только этих двух файлов на planning master. Push не выполнялся: `origin/master` в этом
  клоне указывает на историческую точку (`24ca634be`, 2.58.128) и расходится с planning master,
  поэтому публикация без отдельного решения не выполнялась.
