# Deploy 2.58.228 — MOD-ACL-UX-01 M4B B3 (Memory summary / lessons feed)

- Роль: DevOps. Хост `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- Завершено: **21.11.2026 23:10 +12:00 (11:10 UTC)**; restart `10:56:28Z`.
- Итог: **DEPLOY OK**, identity **`verified_deployed`**. VERIFIED не заявляется — это Reviewer/PM.
- Машиночитаемо: `deploy-2.58.228.json`.
- Авторизация: delta review r1 `APPROVED_FOR_DEPLOY` (master `bb37cc2b7`), exact tip
  `374dc60609986a9250170a34a48c93bf2ba85e29`; base/rollback `c8cf54c1ad92e8039928c531efe70efe141704bd` (2.58.227).

Прогресс деплоя: `[####################] 100%` (recon, checkout, backup, manifest,
restart, health local/public, identity, schema/DDL, served-byte identity, digests
pre==post, journal, диск/retention, очистка temp).

## 1. Релиз и артефакты

| Поле | Значение |
|---|---|
| Ветка | `release/mod-acl-m4b3-2.58.228` |
| Точный tip (deployed) | **`374dc60609986a9250170a34a48c93bf2ba85e29`** |
| Content/bump tip | `ff8a596367dc2e576e7034b980f27cddfcbb4014` |
| Reviewed candidate | `237bf6103d03cb603ca6e02b634c374431ef8654` |
| База/rollback | `c8cf54c1ad92e8039928c531efe70efe141704bd` (2.58.227, schema 48, DDL 0) |
| Версия / schema / DDL | 2.58.228 / 48 / 0 |
| Delta review | `delta-review-r1.md` (22 172 B), `APPROVED_FOR_DEPLOY` на exact `374dc6060` |

`origin/release/mod-acl-m4b3-2.58.228` после `git fetch --prune` = `374dc6060…`
(совпадает с checkout). Проверка deployed-byte identity на production-checkout:

```
git -C /var/www/admin_bot diff --name-only ff8a59636..HEAD -- web services config handlers database.py migrations prompts
# → 0 файлов
git -C /var/www/admin_bot diff --name-only c8cf54c1a..HEAD -- services handlers database.py migrations prompts config
# → только config/settings.py (version pin); services пусто
```

То есть выложены те же product-байты, что прошли ревью/тесты, плюс version pin;
`services/model_capacity.py` не входит в B3-дельту (см. §12, REL228-DR-01).

## 2. Pre-state (до checkout)

HEAD `c8cf54c1a…` / `release/lvs-l1-discovery-2.58.227` (подтверждено `git reflog`:
`c8cf54c1a HEAD@{2026-11-21 08:40:08 +0000}`), tracked dirty 0, `APP_VERSION=2.58.227`,
local `/healthz` 200 `2.58.227`, unit `active/running`. Manifest до деплоя:
`deployed_sha=c8cf54c1a…`, `version=2.58.227`, previous `1cc019ad5…/2.58.226`.
БД `local_database.db` 4 930 371 584 B + WAL 13 933 872 B, `user_version=48`,
130 таблиц, `schema_migrations` 37 строк (max 48), `quick_check=ok`, row sha16
`f2ccecf2bc0feb76`. Свободно 63 108 657 152 B (58.8 GiB).

Замечание об источнике: recon-вывод был обрезан транспортом, поэтому pre-restart
`NRestarts`/`MainPID` в этом прогоне не зафиксированы; pre-HEAD подтверждён reflog-ом
и manifest-ом, а post-restart `NRestarts=0` (§5) исключает второй автоматический рестарт.

## 3. Backup (pre-deploy)

| Параметр | Значение |
|---|---|
| Файл | `/var/www/admin_bot/backups/predeploy-258228-20261121T104920Z.db` |
| Размер | 4 930 584 576 B (4.59 GiB) |
| sha256 | `6a890d7e767b058abfbd163120c3d515359dc182367e132844eb2f6afc8f14f3` |
| integrity / quick_check | `ok` / `ok` |
| user_version / таблиц | 48 / 130 |
| Метод | `sqlite3.Connection.backup`, источник `mode=ro`; 24.1 s |
| Rollback-копия | `predeploy-258227-20261121T084009Z.db` (4 908 417 024 B) сохранена |

## 4. Checkout и manifest

- `git fetch --prune origin` rc 0; guard pre-HEAD = база, tracked dirty 0.
- `git checkout -B release/mod-acl-m4b3-2.58.228 374dc6060…` rc 0; HEAD `374dc6060…`,
  branch корректен, tracked dirty 0, `APP_VERSION=2.58.228`.
- `py_compile` (`config/settings.py`, `web/api/memory_overview.py`) = `COMPILE_OK`.
- Manifest записан **до restart**: `deployed_sha=374dc6060…`, `version=2.58.228`,
  `effect=deploy`, `dirty_tracked=false`, `release_branch=release/mod-acl-m4b3-2.58.228`,
  `previous_sha=c8cf54c1a…`, `previous_version=2.58.227`, `deployer=devops-258228`,
  `deployed_at=2026-11-21T10:56:28.907426Z`.
- `systemctl restart admin_bot` rc 0 (10:56:28Z); `active/running`, MainPID
  **2944369**, ExecMainStart 10:56:30Z, `NRestarts=0`.

## 5. Postdeploy (read-only)

| Проверка | Результат |
|---|---|
| `/healthz` local | 200 `{"status":"ok","version":"2.58.228"}` (10:56:36Z и 11:02:00Z) |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.228"}` (HTTPS `admin-bot.duckdns.org`, ~11:01 UTC) |
| Checkout | HEAD `374dc60609986a9250170a34a48c93bf2ba85e29`, branch `release/mod-acl-m4b3-2.58.228`, tracked dirty 0, `APP_VERSION=2.58.228` |
| Schema | `user_version=48`, 130 таблиц, `schema_migrations` 37 строк (max 48), row sha16 `f2ccecf2bc0feb76` pre==post, `quick_check=ok` |
| DDL | startup `migrations: start \| current user_version=48 \| pending=[]` → `complete \| user_version=48 \| total 0.0s` → **0 DDL** |
| Identity | **`code=verified_deployed`**, `deployed_sha=checkout_sha=HEAD=374dc6060…`, `dirty=false`, `previous=c8cf54c1a…/2.58.227`, `version_provenance` runtime=manifest=2.58.228 `consistent=true`, `process_started_at=2026-11-21T10:56:30.170Z` > `deployed_at=10:56:28.907Z`, upstream `refs/remotes/origin/release/mod-acl-m4b3-2.58.228` = `374dc6060…`, `reason=""`, sources release_manifest/git_head/git_cli/runtime_app_version/process_start, `conflict=[]` |
| `NRestarts` | 0 (11:02:00Z) |

## 6. Served-byte identity (без авторизации/TMA)

Скачано и с хоста (`127.0.0.1:8000`), и публично (`https://admin-bot.duckdns.org`);
значения совпали:

| Путь | sha256 | Размер | Ожидание |
|---|---|---|---|
| `/web/app.js` | `37fd2f0ccdcd120447bb59b4c8e95872bd1c82c20022f2187ea8f3c470db58c5` | 2 518 012 B | исходный файл, совпадает с reviewed |
| `/web/index.html` | `cb4e0458d62da6cb9e273a299ae141dc6fd8b67f394dddb19eb3c93844cbb4d9` | 1 456 166 B | шаблон + 18× `?v=2.58.228` |
| `/web/static/app.css` | `b6675a106df226c0468c7cda3bd3a70ce31dcbabca4b02d53738382731eb1a10` | 513 835 B | исходный файл, совпадает с reviewed |
| `/static/app.css` (effective) | `f2a9cb4c853e3e76feaa13f0c87663e164a657f9e9ada1655f7e6edb4a92b02c` | 513 821 B | 2× подстановка версии |

Реверс-проверка (снятие подстановки) даёт reviewed-хеши:

- served `index.html` с `?v=2.58.228`→`?v=__APP_VERSION__` (18 замен, 0 остатков
  `__APP_VERSION__`) = `d3e3d2b04e37ff4a192d360d90c1c5eb5263f93cc15601a5f04f41a25aba65db`;
- served `/static/app.css` (2 замены) = `b6675a106df226c0468c7cda3bd3a70ce31dcbabca4b02d53738382731eb1a10`.

То есть прод отдаёт ровно байты tip `374dc6060` + документированную подстановку
`__APP_VERSION__`→`2.58.228`. Локально ожидание `cb4e0458…`/`f2a9cb4c…` вычислено из
файлов tip независимо и совпало с прод-значениями байт-в-байт.

## 7. Сохранность настроек/профилей/промптов

PostgreSQL read-only (`BEGIN READ ONLY`), md5 по `string_agg(row::text)`, pre (до restart)
vs post (после restart) — **идентичны**:

| Таблица | Строк | md5 pre | md5 post |
|---|---:|---|---|
| `bot_settings` | 548 | `ecb33edcd2417e34` | `ecb33edcd2417e34` |
| `chat_profiles` (chat overrides) | 3 | `1f5040a0fde22347` | `1f5040a0fde22347` |
| `prompt_revisions` | 192 | `dc543aba8235586b` | `dc543aba8235586b` |
| `prompt_activations` | 190 | `295998acd2d5bb63` | `295998acd2d5bb63` |
| `bot_roles` / `bot_admins` / `chat_admins` | 4 / 3 / 1 | `5446e7d4e1b3dbbb` / `894309cda0acae0c` / `31d503dd97f6dff2` | те же |

`to_regclass('public.keys')` = null (как и на 2.58.227); ключи/провайдеры не читались.
`.env` не менялся: 8 184 B, mtime `2026-11-07 00:54:08.246Z`, sha16
`a490fc0c814143a7` pre==post. Новых флагов, моделей, промптов и DDL нет.

## 8. Journal (атрибуция)

- Окно `10:56:28Z → 11:02:00Z`: 518 строк, **0 CRITICAL, 0 Traceback, 0 `HTTP 402`**,
  2 ERROR — обе `services.anticliche_worker` в 11:01:34Z:
  `component=anticliche step=fetch status=error reason=sources_unavailable problems=0`
  и `step=refresh status=error reason=fetch_error reason=wikipedia count=0`.
  Это внешний источник (Wikipedia), тот же pre-existing паттерн, что на 2.58.225–2.58.227;
  к B3-дельте (web UI + read-only `facts_*`) отношения нет.
- Shutdown старого процесса 2917119: `[shutdown] bye | elapsed_ms=478`, без Traceback.
- Новый процесс 2944369: `pending=[]`, `user_version=48`, DDL 0, без fatal.

## 9. Диск / retention / временные артефакты

- `disk audit` (до cleanup): deploy_backup 3 (14.7 GiB) + db_backup 1 (4.2 GiB) +
  facts_export 6.8 MiB + jsonl 5 + other 7 → total 18.0 GiB.
- `disk cleanup` (dry): 1 кандидат `predeploy-258226` (`deploy_keep_newest_2`).
- `disk cleanup --apply`: `deleted=1 bytes_freed=4 896 313 344 skipped=0 errors=0`;
  удалена `predeploy-258226`, сохранены `predeploy-258228` (этот деплой) и
  `predeploy-258227` (rollback-копия 2.58.227).
- Свободно после: 63 080 841 216 B (58.7 GiB, 38% used; `/dev/vda1` 35G/99G).
- `/tmp/.r228*` = 0; probe/journal/temp-копии удалены в том же прогоне; процессов
  с `ppid=1` от работы (release_manifest / py_compile / probe / curl) — 0
  (в выборке только системные сервисы и сам `bot.py`).

## 10. SSH / fail2ban

- 4 последовательных подключения, без параллельных/фоновых/циклов: recon (~10:43Z),
  основной прогон 10:49–11:00Z, статус 11:02Z, атрибуция journal ~11:10Z.
- Auth-фейлов нет, fail2ban не срабатывал, логин только из `deploy_commands.txt`
  (значения не печатались и не коммитились, в evidence не попали).

## 11. Rollback

Не использовался. База `c8cf54c1a…` доступна, ветка `release/lvs-l1-discovery-2.58.227`
на месте (reflog: checkout «из» неё), rollback-копия `predeploy-258227-…` сохранена;
схема 48/DDL 0 — downgrade данных не требуется. При откате:
`git checkout -B release/lvs-l1-discovery-2.58.227 c8cf54c1a` →
`python tools/release_manifest.py --effect rollback` → `systemctl restart admin_bot` →
health 200 `2.58.227`, schema 48, journal без новых fatal; данные не трогать.

## 12. Ограничения и findings

1. Post-deploy — строго read-only: сообщений в чаты, LLM-вызовов, live-chat проверок
   и TMA-сессии не было. Поведение B3 подтверждено reviewed-тестами и Browser Use
   Reviewer-а на идентичных байтах; этот прогон даёт deployed-byte identity.
2. **REL228-DR-01** (docs-accuracy, nonblocking; корректная формулировка): проверка
   `git diff 237bf6103..ff8a59636 -- services …` в `assembly.md` §1 не пуста —
   `services/model_capacity.py` отличается **+72/−19**, но это **контент 2.58.227,
   присутствующий на базе** и отсутствовавший в B3-ветке; независимая проверка
   `git diff c8cf54c1a..374dc6060 -- services handlers database.py migrations prompts`
   **пуста**, т.е. deployed `services` байт-в-байт равны базе 2.58.227 и **не входят
   в B3-дельту**. Правка assembly — docs-only, код не менялся.
3. **REL228-DR-02..05** — backlog, не исправлялись: manifest dry-run привязан к
   content tip; косметический путь PNG в B3 e2e-инструменте; generic `#record` для
   строки фида; усечение `<последнее обновление>` на 390/360 (полное значение в
   title/aria).
4. `schema_migrations`: фактически **37 строк, max version 48** (не 48 строк) —
   совпадает с 2.58.224–2.58.227; row sha pre==post.
5. `LLM HTTP 402` — внешнее ограничение провайдера; в окне деплоя таких строк 0,
   поводом для rollback не является и pass не считается.
6. `MAC-S6-SCN-01` остаётся **READY_FOR_LIVE / RFL**; live TMA/Telegram-наблюдение
   этим прогоном не покрыто и не заявляется.
7. VERIFIED не заявляется: deploy evidence передаётся Reviewer/PM.

## 13. Санитизированные команды

```
# recon (read-only)
df -h / ; systemctl show admin_bot -p ActiveState -p SubState -p MainPID -p NRestarts -p ExecMainStartTimestamp
git -C /var/www/admin_bot rev-parse HEAD ; git branch --show-current ; git status --porcelain --untracked-files=no
curl -s http://127.0.0.1:8000/healthz ; cat .deploy/release.json ; sha256sum .env | cut -c1-16
venv/bin/python: sqlite3 read-only (user_version/quick_check/schema_migrations/tables)
venv/bin/python: asyncpg BEGIN READ ONLY → md5(string_agg(x::text)) для settings/profiles/prompts/roles

# deploy
git -C /var/www/admin_bot fetch --prune origin
git -C /var/www/admin_bot checkout -B release/mod-acl-m4b3-2.58.228 374dc60609986a9250170a34a48c93bf2ba85e29
git diff --name-only ff8a59636..HEAD -- web services config handlers database.py migrations prompts   # 0
venv/bin/python -m py_compile config/settings.py web/api/memory_overview.py
venv/bin/python: sqlite3.Connection.backup('file:local_database.db?mode=ro' → backups/predeploy-258228-20261121T104920Z.db)
sha256sum backups/predeploy-258228-20261121T104920Z.db
venv/bin/python tools/release_manifest.py --deployer devops-258228
systemctl restart admin_bot
curl -s http://127.0.0.1:8000/healthz                      # 200 2.58.228
curl -s -o f http://127.0.0.1:8000/web/{app.js,index.html} ; /static/app.css
venv/bin/python -c 'services.deploy_identity.collect_identity("/var/www/admin_bot", process_started_at=<proc>)'
journalctl -u admin_bot --since 2026-11-21T10:56:28Z --no-pager
venv/bin/python manage.py disk audit ; manage.py disk cleanup ; manage.py disk cleanup --apply
# public: GET https://admin-bot.duckdns.org/healthz и /web/*.js|html|css (Windows, HTTPS)
```

## 14. Артефакты

- `deploy-2.58.228.md` (этот файл), `deploy-2.58.228.json` (машиночитаемый свод).
- Секреты, токены, ключи, текст сообщений и значения `.env` в evidence не включены.
