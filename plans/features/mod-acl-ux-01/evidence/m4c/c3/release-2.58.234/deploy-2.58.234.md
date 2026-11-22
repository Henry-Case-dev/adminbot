# Deploy 2.58.234 — MOD-ACL-UX-01 M4C C3 (PG DDL 1)

- **Роль:** DevOps. Хост `192.255.209.205` (`vps159032-gqg`), checkout `/var/www/admin_bot`, unit `admin_bot`.
- **Время:** 2026-11-22 19:46–20:00 +12:00 (2026-11-22 07:46–08:00 UTC).
- **Авторизация:** delta review R2 `APPROVED_FOR_DEPLOY` (master `9aef9d3b3`), точный tip
  `56e2450d2c02e3d8ac595b9a412a121127f57b57` (branch `release/mod-acl-m4c3-2.58.234`), content tip
  `3b18ca1dd0a3e6c9c528bcbb1a2a975276dcf49f`, version 2.58.234, schema 48 / **DDL 1**
  (CHECK `chat_lore_history.field` += `access`); base/rollback `f232a3a30` (2.58.233).
- **Итог: DEPLOY OK.** Deployed `56e2450d2` / 2.58.234, identity `verified_deployed`, health 200
  (local + public), SQLite 48 / 0 миграций, PG CHECK 11 значений с `access`, `pg_available=true`,
  NRestarts 0, served bytes = reviewed кандидату, digests settings/profiles/prompts/roles/admins pre==post.
  Rollback **не потребовался**.
- **VERIFIED не заявляется:** это deploy-stage binding; обновление карты/строк — за PM/Reviewer.
- Машинный дубль: `deploy-2.58.234.json`. Секретов, ключей, текстов промптов и пользовательских
  данных нет. `progress_scope.json` и `workflow_state.md` не изменялись.

## 1. Идентичность выката

| Поле | Факт |
|---|---|
| Deployed SHA (`git rev-parse HEAD`) | **`56e2450d2c02e3d8ac595b9a412a121127f57b57`** |
| Branch / origin | `release/mod-acl-m4c3-2.58.234`; `origin/...` = тот же SHA (upstream установлен) |
| Content tip (product/test) | `3b18ca1dd0a3e6c9c528bcbb1a2a975276dcf49f` |
| Product-diff `3b18ca1dd..HEAD` (`services web config`) | **0 файлов** |
| Diff `3b18ca1dd..HEAD` по `tests tools` | только `tests/test_acl_audit.py`, docstring-only (5+/3−): формулировка B01 про raw-rollback; поведение теста не менялось |
| `APP_VERSION` (AST, UTF-8-sig) | 2.58.233 → **2.58.234** |
| tracked dirty | 0 (pre и post) |
| Manifest `.deploy/release.json` | `deployed_sha=56e2450d2…`, `version=2.58.234`, `effect=deploy`, `dirty_tracked=false`, `previous_sha=f232a3a30…`, `previous_version=2.58.233`, `release_branch=release/mod-acl-m4c3-2.58.234`, `deployed_at=2026-11-22T07:54:41.729397Z`, `deployer=devops-258234` |
| Identity probe (`services.deploy_identity.collect_identity`, `process_started_at` из systemd) | **`code=verified_deployed`**, `reason=""`, `deployed_sha == checkout_sha == HEAD`, `conflict=[]`, `version_provenance {runtime=manifest=2.58.234, consistent=true}`, `process_started_at=2026-11-22T07:54:43Z` > `deployed_at`, upstream `refs/remotes/origin/release/mod-acl-m4c3-2.58.234` = `56e2450d2…`, `sources=[release_manifest, git_head, git_cli, runtime_app_version, process_start]` |
| Process | `MainPID=3208535`, `ActiveState=active`, `SubState=running`, `NRestarts=0`, start `2026-11-22 07:54:43 UTC`; ровно **1** процесс `bot.py`, `ExecStart` без `--workers` |

## 2. Preflight (read-only, до checkout)

| Проверка | Ожидание | Факт |
|---|---|---|
| Single-process | 1 `bot.py`, MainPID = он | **1** (`3155169`), MainPID совпал, `--workers` нет → gate пройден |
| `bot_roles` built-in | 4 | **4**: `admin`, `local_admin`, `moderator`, `user` (все `is_custom=false`) |
| `bot_admins` | 3 | **3** (`admin` 1, `moderator` 2) |
| `chat_admins` | 1 | **1** |
| custom-роли / custom с `section.access`/wildcard | 0 / 0 | **0 / 0** |
| `chat_lore_history` CHECK до DDL | 10 значений, без `access` | **10 значений**, ровно набор 2.58.233, `access` отсутствует |
| `DISTINCT field` до DDL | подмножество 10 | `auto, chat_admin, chat_keys, chat_params, gates, manual` |
| `field='access'` строк | 0 | **0**; всего `chat_lore_history` 308 строк, `1680 kB` |
| PG tools | `pg_dump`/`pg_restore` доступны | **отсутствовали** → установлен `postgresql-client-16` (server 16.15), `pg_dump/pg_restore 16.15` |
| DSN | присутствует | `POSTGRES_DSN` present (len 51; значение не печаталось) |
| Disk | достаточно для 5.1 GB копии | avail `62 341 021 696 B` (38%) |

Pre-state: HEAD `f232a3a30`, branch `release/mod-acl-hardening-2.58.233`, dirty 0, `APP_VERSION=2.58.233`,
unit active/running, `NRestarts=0`, `/healthz` local+public 200. SQLite `5 124 427 776 B`, WAL 13 839 112 B,
`user_version=48`, 130 таблиц, `schema_migrations` 37 (max 48), `quick_check=ok`, таблицы `chat_lore_history` в SQLite нет.

## 3. Pre-deploy backup

| Параметр | Значение |
|---|---|
| SQLite файл | `/var/www/admin_bot/backups/predeploy-258234-20261122T075222Z.db` |
| Размер | **5 124 427 776 B** |
| sha256 | `2765a730b16a46c611cd2e12ac13e29be43c8528ea2bec0c96087dc00b140ba2` (совпал до/после удаления пустых `-wal/-shm`) |
| integrity | `quick_check=ok`; `user_version=48`; pages 1 251 081 × 4096 |
| Метод | SQLite backup API из `file:local_database.db?mode=ro`, elapsed 13.6 s, owner `adminbot:adminbot` |
| Rollback-копия 2.58.233 | `predeploy-258233-20261122T032742Z.db` (5 100 331 008 B) — **сохранена** |
| PostgreSQL файл | `/var/www/admin_bot/backups/predeploy-258234-pg-20261122T075222Z.dump` |
| Размер / sha256 | **107 847 B** / `67d4a52c10d2314f2410c3abff557338534446c6eb536cff92fc13ef1afadcdd` |
| Содержимое | custom, `--data-only`; `chat_lore_history`, `bot_roles`, `bot_admins`, `chat_admins`; `pg_restore -l` = 15 записей, 4 TABLE DATA — восстановимость структуры дампа подтверждена |
| Метод | `pg_dump --format=custom --data-only --no-owner --no-privileges -t …` **до restart/DDL**, rc=0 |

Обе копии созданы **до** checkout/restart. Полный `integrity_check` SQLite не выполнялся (`quick_check=ok`);
PG-дамп сохранён для окна rollback (удаляется после закрытия окна / следующего релиза — 107 847 B).

## 4. Pre-deploy digests (PostgreSQL, read-only)

`md5(string_agg(row::text))` pre (07:52Z) vs post (07:55Z) — **идентичны все 7**:

| Таблица | Строк | md5 pre = post |
|---|---:|---|
| `bot_settings` | 548 | `df5e0f72dac52de4ff0c399aefaea7df` |
| `chat_profiles` | 3 | `754324b92c4c239ff1c116596fedce63` |
| `prompt_revisions` | 192 | `192136c8e7a791d9bc120785ac474294` |
| `prompt_activations` | 190 | `04756de10f7cadee0ead9a3ff3d970a3` |
| `bot_roles` | 4 | `074ccfccd71ec070146998397d18a28a` |
| `bot_admins` | 3 | `299fd609ed41db0e410a466fb88416a4` |
| `chat_admins` | 1 | `31d503dd97f6dff2649b6b18d25bd7c3` |

`.env` sha256 `a490fc0c814143a7e710b03d70ffe6bc13b7b4165cfebd6a8ba59f422a9fe916` pre==post.
Persisted settings/chat overrides/промпты/роли/ключи/модели не менялись; reindex/backfill/live LLM не запускались.

## 5. Порядок выката

1. Gates §2 (single-process, ACL, constraint, PG tools, backups) — все до любых изменений.
2. `git fetch --prune origin`; `origin/release/mod-acl-m4c3-2.58.234` = `56e2450d2…`; `git checkout -B` на exact SHA
   (владелец/права выровнены `adminbot:adminbot`, `.git` включительно).
3. Pre-restart проверки: HEAD = authorized SHA, `dirty_tracked=0`, `APP_VERSION=2.58.234`, product-diff к content tip = 0.
4. `tools/release_manifest.py --deployer devops-258234` → manifest §1, затем `systemctl restart admin_bot` (07:54:43Z, rc=0).
5. Startup применил DDL: `[pg_db] DDL ok` (62 statement в коде), SQLite-миграций нет (`pending=[]`).

## 6. Health / schema / journal

| Проверка | Результат |
|---|---|
| Local `127.0.0.1:8000/healthz` | **200** `{"status":"ok","version":"2.58.234"}` (через 6 s после restart) |
| Public `https://admin-bot.duckdns.org/healthz` | **200** / 2.58.234 |
| SQLite | `user_version=48`; 130 таблиц; `schema_migrations` 37 / max 48; `quick_check=ok`; `chat_lore_history` отсутствует; миграций 0 (`pending=[]`) |
| `NRestarts` / процессы | **0**; 1 `bot.py`; orphan-процессов нет |
| Journal | 386 строк (первое окно) и 561 строка (до 07:59Z): **0 Traceback, 0 CRITICAL/FATAL, 0 ERROR** |
| Startup DDL-блок | `pool created` → `[pg_db] DDL ok` → `roles seeded: [admin, moderator, user, local_admin]` → `admins seeded: 3` → `starter bot_settings seeded: 483` → `migrations: start … pending=[]` → `complete` |

## 7. PG DDL 1 — фактическая проверка

| Проверка | Факт |
|---|---|
| Constraint `chat_lore_history_field_check` | `CHECK (field = ANY (ARRAY[… 'chat_keys','gates','access']))` — **11 значений**, содержит `access` |
| `SELECT DISTINCT field` | `auto, chat_admin, chat_keys, chat_params, gates, manual` — подмножество нового CHECK; `access` отсутствует, т.к. строк `access` **0** (данные, не constraint) |
| Данные `chat_lore_history` | 308 строк pre == post; `access_rows=0`; размер 1680 kB — данные не тронуты |
| DDL statements в коде | **62** (`len(pg_db.DDL_STATEMENTS)`), forward содержит `chat_lore_history_field_check` и `'access'`; новых таблиц/колонок/индексов нет |
| `pg_available` | **true** — в running-процессе `[config_cache] initialized: settings=548 roles=4 admins=3` (строка логируется только после `_pg_available=True`); предупреждения `init завершён БЕЗ PostgreSQL` нет |
| ACL данные | `bot_roles` 4 (`admin, local_admin, moderator, user`, `is_custom=false`), `bot_admins` 3 (`admin=1, moderator=2`), `chat_admins` 1 |

Идемпотентность `DROP CONSTRAINT IF EXISTS` + `ADD` доказана в `rollback-ddl-proof.md`; повторный restart
в этом окне не выполнялся (окно не требовало), production-применение подтверждено однократным startup.

## 8. Served bytes (local == public == git)

| URL | Размер | sha256 | Комментарий |
|---|---:|---|---|
| `/web/app.js` | 2 599 726 | `55acf5b6ffe28fada042da59ed4ca5e78642b8aeedbbd540ab61891cafdc6df9` | байт-в-байт = git-блоб `56e2450d2` |
| `/web/index.html` | 1 495 499 | `28e80ed2ffac72e4c431c9ff513b584fe847c2b413862a4b5bc8839c3870699e` | 18× `?v=2.58.234`, 0× `2.58.233`, 0× `__APP_VERSION__`; reverse-substitution → git-блоб (sha256 `3f3e1cf3…`, 1 495 625 B) |
| `/web/static/app.css` | 525 822 | `ba6e02a86f558a5cbf253724e8c73937901ad758fe599f26ba4b309bd1a34126` | байт-в-байт = git-блоб |
| `/static/app.css` (effective) | 525 808 | `318946d3d7eb4967b2940e5d0fb5cc6008b0096d4e084654882ed606d713aa2f` | 2 version-подстановки, −14 B; reverse → git-блоб |

Локальные и публичные ответы дали идентичные размеры и sha256; `app_js_equals_git=True`,
`index_reverse_substituted_equals_git=True`, `static_css_reverse_equals_git=True`.

## 9. Auth boundary (без initData, positive writes не выполнялись)

| Endpoint | local | public |
|---|---|---|
| `GET /api/roles` | **401** | **401** |
| `GET /api/roles/tree` | **401** | **401** |
| `GET /api/admins` | **401** | **401** |
| `GET /api/access/audit` | **401** | **401** |
| `POST /api/admins` (body `{}`) | **401** | **401** |

Маршруты смонтированы (не 404/405). 403 для non-admin и 200 для global admin в этом окне не проверялись:
реальной не-admin/initData-сессии у DevOps нет — honest RFL, не owner QA.

## 10. Disk / гигиена production

| Проверка | Факт |
|---|---|
| `disk audit` | топ: `predeploy-258234…db` 5 124 427 776 B, `predeploy-258233…db` 5 100 331 008 B, `local_database_20261122.db` 4 784 300 032 B, `facts_20261122.txt` 7 334 764 B, PG-дамп 107 847 B |
| `disk cleanup --apply` | `deleted=1 bytes_freed=5 077 651 456` (predeploy-258232), `skipped=0 errors=0` — deploy-пул **keep=2** (258234 + 258233) |
| Свободно | `62 361 608 192 B` (38%), было 62 341 021 696 B (38%) |
| Свои временные артефакты | удалены `-wal`(0 B)/`-shm`(32 768 B) копии бэкапа; прочие temp-файлы не создавались; orphan-процессов 0 |

## 11. Rollback (не потребовался)

- Условие выбора записано заранее: raw `f232a3a3` — только при `access_rows=0`; при `>0` — prepared
  `be23f5eff7287b02e2e91d9b5a5af2b474198beb` (CHECK 11). Фактически `access_rows=0` и DDL/health прошли,
  поэтому rollback не выполнялся, второй restart не делался.
- Prepared target остаётся доступным (branch `rollback/mod-acl-m4c3-ddl-compatible` = `be23f5eff`, проверено в fetch).

## 12. Отклонения и ограничения

1. **PG-клиент отсутствовал на хосте** (`pg_dump`/`pg_restore` not found) — установлен `postgresql-client-16`
   под server 16.15. Изменений сервиса/конфига нет, restart не требовался. Без этого обязательный PG-бэкап
   по runbook §2.6 был невозможен, поэтому установка выполнена до любых мутаций checkout (гейт прошёл).
2. Первый identity-probe из CLI вернул `local_unverified/no_process_start`: `sudo` сбрасывал `STARTED_ISO`
   (env_reset), `process_started_at` не дошёл. Повторный probe через `sudo -u adminbot env` → `verified_deployed`
   на том же манифесте; повторного деплоя/рестарта не требовалось.
3. Формулировка задания «`DISTINCT field` включает `access`» расходится с runbook §4: `DISTINCT` считается по
   данным, где `access`-строк 0, поэтому список = 6 legacy-значений (подмножество 11-значного CHECK). Constraint
   при этом реально содержит `access`.
4. SSH: 4 успешных коннекта (recon, основной, identity-fix, pg_available) вместо «1+1» из-за п.1–2 и проверки
   `pg_available` в running-процессе. Параллельных коннектов, неудачных auth и ретраев не было; fail2ban не сработал.
5. Полный `integrity_check` 5.1 GB копии не выполнялся (`quick_check=ok`); релиз не меняет SQLite-данные.
6. **RFL (не проверено, не owner QA):** реальная non-admin initData-сессия → 403; global-admin 200;
   живой TMA natural 409/revoke/local_admin. Это postdeploy-наблюдение, а не блокер выката.
7. `C3-R1-N02…N08`, `N01–N04` остаются backlog; продукт не расширялся.
