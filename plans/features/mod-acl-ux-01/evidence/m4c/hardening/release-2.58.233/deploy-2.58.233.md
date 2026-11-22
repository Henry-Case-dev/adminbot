# Deploy 2.58.233 — MOD-ACL-UX-01 M4C ACL-hardening S1/S2/S3

- **Роль:** DevOps. Хост `192.255.209.205` (`vps159032-gqg`), checkout `/var/www/admin_bot`, unit `admin_bot`.
- **Период:** 2026-11-22 15:22–15:54 +12:00 (03:22–03:54 UTC).
- **Авторизация:** delta review R1 `APPROVED_FOR_DEPLOY` (conditional), master `9a2426b4b`;
  точный tip **`f232a3a30a79c074fc3d7fa75d8aa947720d76a4`** (branch `release/mod-acl-hardening-2.58.233`),
  content tip `aada3af8308149b989c543fa575b22c5736c17df`, version 2.58.233, schema 48 / DDL 0;
  base/rollback **`462568ed7662cf5786a543bce8ecb6618e073c87`** (2.58.232).
- **Итог: DEPLOY OK.** Deployed `f232a3a3` / 2.58.233; health 200 local+public; identity
  `verified_deployed`; schema 48 / DDL 0; ровно один `bot.py`, `NRestarts 0`; served bytes
  побайтово равны git-блобам (с 18 подстановками версии в index); `POST /api/admins` без
  initData → **401**; ACL 4/3/1 без custom-ролей; backup создан и проверен, rollback 2.58.232 сохранён.
- **VERIFIED не заявляется:** это deploy-stage binding. Карта/строки, live non-global TMA (SCN-01)
  и позитивный owner-write остаются за PM/Reviewer/RFL. `progress_scope.json` и
  `workflow_state.md` не менялись.
- Машинный дубль: `deploy-2.58.233.json`. Секретов, ключей и пользовательских данных нет.

## 1. Идентичность выката

| Поле | Факт |
|---|---|
| Deployed SHA (`git rev-parse HEAD`) | **`f232a3a30a79c074fc3d7fa75d8aa947720d76a4`** |
| Branch | `release/mod-acl-hardening-2.58.233` (`origin` = тот же SHA) |
| Content tip | `aada3af8308149b989c543fa575b22c5736c17df` |
| Product-diff `aada3af83..HEAD` (`services web config tests tools`) | **0 файлов** (27 docs/evidence файлов выше content tip) |
| `APP_VERSION` (runtime) | **2.58.233** (pre 2.58.232) |
| tracked dirty (pre / post) | 0 / 0 |
| Manifest `.deploy/release.json` | `deployed_sha=f232a3a3…`, `version=2.58.233`, `effect=deploy`, `dirty_tracked=false`, `previous_sha=462568ed7…`, `previous_version=2.58.232`, `release_branch=release/mod-acl-hardening-2.58.233`, `deployed_at=2026-11-22T03:39:48.253076Z`, `deployer=devops-258233` |
| Identity probe | **`code=verified_deployed`**, `conflict=[]`, `deployed_sha == checkout_sha == HEAD`, `version_provenance {runtime=2.58.233, manifest=2.58.233, consistent=true}`, `process_started_at=03:39:49.703818Z` > `deployed_at=03:39:48.253076Z`, upstream `refs/remotes/origin/release/mod-acl-hardening-2.58.233` = `f232a3a3…` |

## 2. Обязательный single-process preflight (первым, read-only)

| Проверка | Pre | Post |
|---|---|---|
| `systemctl show admin_bot -p MainPID` | `3120058` | `3155169` |
| `pgrep -af 'bot\.py'` | ровно **1** строка (`3120058 …/venv/bin/python …/bot.py`) | ровно **1** |
| MainPID = единственный процесс | да | да |
| `NRestarts` | 0 | **0** |
| `ExecStart` без `--workers` | да | — |

Условие «>1 процесса → не деплоить» не срабатывало. После рестарта процесс по-прежнему один
(`active/running`), автоматических перезапусков нет.

## 3. ACL preflight (PostgreSQL, read-only транзакция)

| Проверка | Ожидание | Факт pre | Факт post |
|---|---|---|---|
| `bot_roles` built-in | 4 | **4**: `admin`, `local_admin`, `moderator`, `user`, все `is_custom=false` | 4 |
| custom-роли | 0 | **0** | 0 |
| custom с `section.access` / wildcard | 0 | **0 / 0** | 0 / 0 |
| wildcard-роль | только `admin` | **`admin`** (`role_type=global_admin`) | то же |
| `bot_admins` | 3 | **3** (`admin` 1, `moderator` 2) | 3 |
| `chat_admins` | 1 | **1** | 1 |
| `user_version` / `quick_check` | 48 / ok | **48 / ok**, 130 таблиц | 48 / ok |

Неожиданных global/wildcard у не-владельца нет; деплой не останавливался. Ручных правок
ролей/админов не выполнялось (digests pre==post, §7).

## 4. Pre-deploy backup

| Параметр | Значение |
|---|---|
| Файл | `/var/www/admin_bot/backups/predeploy-258233-20261122T032742Z.db` |
| Размер | **5 100 331 008 B** (5,100,331,008 = 1 245 198 × 4096) |
| sha256 | `6131797c8906c81c348f24433e23b9fe70d082dcceee87cacba3cd57b9bc6740` |
| integrity | `quick_check=ok`; `user_version=48` |
| Метод | SQLite backup API из `file:local_database.db?mode=ro`, пользователь `adminbot`, 23 s |
| Свободно до копии | 62 434 869 248 B (38 %) — копия 5.1 GB выполнима |
| Rollback-копия 2.58.232 | `predeploy-258232-20261122T004744Z.db` (5 077 651 456 B) — **сохранена** |
| Sidecars | `-wal` (0 B) и `-shm` (32 768 B) от read-only проверки удалены; основной `.db` не изменялся |

Полный `integrity_check` не выполнялся (`quick_check=ok`); релиз не меняет данные/DDL.

## 5. Порядок выката

1. `git fetch --prune origin`; `origin/release/mod-acl-hardening-2.58.233` = `f232a3a3…` (проверено до checkout).
2. Pre-deploy backup §4 до checkout.
3. `git checkout -B release/mod-acl-hardening-2.58.233 f232a3a3…`; проверки HEAD / dirty=0 /
   product-diff=0 / `APP_VERSION=2.58.233`.
4. `tools/release_manifest.py --deployer devops-258233` (записан фактический HEAD) → затем
   `systemctl restart admin_bot` (03:39:48Z).
5. `.env`, persisted settings, chat overrides, ключи, модели, промпты, флаги и индексы не менялись;
   reindex/backfill/LLM-чат не запускались.

## 6. Health / schema / journal

| Проверка | Результат |
|---|---|
| Local `127.0.0.1:8000/healthz` | **200** `{"status":"ok","version":"2.58.233"}` |
| Public `https://admin-bot.duckdns.org/healthz` | **200** / 2.58.233 (независимо с Windows) |
| Schema | `user_version=48` pre==post; 130 таблиц; `schema_migrations` 37 / max 48; `quick_check=ok`; WAL 11 189 952 → 4 243 632 B |
| DDL | journal: `migrations: start \| current user_version=48 \| pending=[]` → `complete \| user_version=48 \| total 0.0s` — **0 DDL** |
| Journal (с 03:39:48.253Z, 278 строк) | **0 Traceback, 0 CRITICAL/FATAL, 0 ERROR** |
| `NRestarts` | **0** |

## 7. Сохранность настроек/ACL (PostgreSQL, read-only)

`md5(string_agg(row::text, '' ORDER BY row::text))` pre (03:34Z) vs post (03:42Z) — **идентичны**:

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
MD5-значения несравнимы со evidence 2.58.232 из-за другого порядка агрегации (ORDER BY);
инвариант — равенство pre==post и совпадение количества строк (`DEP233-N02`).

## 8. Served bytes (local == public)

| URL | Размер | sha256 | Комментарий |
|---|---:|---|---|
| `/web/app.js` | 2 573 398 | `38b895d6922fa64663e3215fba44f567e6937fc63508d1bbfcbb1f0e0488d0d9` | байт-в-байт = git-блоб |
| `/web/index.html` | 1 483 574 | `4c7985020c45abb72fda09edea69c23b662c5f167116275a9941f1e8699d8afb` | = git-блоб (1 483 700) с 18 подстановками `?v=2.58.233` |
| `/web/static/app.css` | 523 708 | `9e29e5a49102854da01a492fa79e03657391fd3b592d07c8ae44f3cfba678bd6` | байт-в-байт = git-блоб |
| `/static/app.css` (effective) | 523 694 | `1e278c373af6ac05b1995fe2429b35eb5db36f2d339a574c86b707ca84f5d11f` | 2 подстановки версии (−14 B) |

Индексы: `2.58.233` — 18, `2.58.232` — 0, `__APP_VERSION__` — 0. Публичные и локальные ответы
совпали по размеру и sha256 (публичные скачаны независимо с Windows).

## 9. ACL live check (bounded, read-only)

| Запрос без initData | local | public | Ожидание |
|---|---:|---:|---|
| `POST /api/admins` | **401** | **401** | 401 (не 200/403) |
| `GET /api/roles` | 401 | 401 | 401/403 |
| `GET /api/roles/tree` | 401 | 401 | 401/403 |
| `GET /api/admins` | 401 | 401 | 401/403 |

Позитивных write-кликов, live-чата и LLM-вызовов не выполнялось. Read-GET с реальной admin-сессией
не проверялся — **RFL**, не owner QA: детерминированные тесты и byte-identity покрывают S1/S2/S3;
live non-global TMA (SCN-01) остаётся RFL.

## 10. Диск / retention / временные артефакты

| Объект | Факт |
|---|---|
| `df /` (recon → final) | 62 434 869 248 B (38 %) → **62 402 502 656 B** (38 %) |
| `disk cleanup --apply` | `deleted=1`, `bytes_freed=5 064 642 560` (4.7 GiB) — `predeploy-258231-…db` |
| Осталось (keep=2) | `predeploy-258233-…db` + rollback `predeploy-258232-…db`; ежедневный `local_database_20261122.db`, `facts_20261122.txt` |
| Temp | `/tmp/rel233*` удалены; probe-процессов/orphans нет; sidecar-файлы backup удалены |

## 11. Инциденты и восстановление

| ID | Фаза | Суть | Влияние/восстановление |
|---|---|---|---|
| `INC-233-01` | попытка 1 | `/tmp/rel233` создан root-only (700), probe от `adminbot` не прочитал `probe.py` | До backup/checkout/restart; прод не тронут. Исправлено `chown/chmod` |
| `INC-233-02` | попытка 2, checkout | `git checkout -B` упал на создании `plans/features/mod-acl-ux-01/evidence/m4c` (`root:root 755` от прошлой root-операции). Git уже перезаписал 2 tracked-файла (`config/settings.py`, `plans/docs/param-registry-round1025.meta.md`), HEAD остался `462568ed7`, сервис не перезапускался | Сервис жил на 2.58.232 (health 200, один процесс); окно несогласованного дерева ≈6 мин. Восстановлено: `chown -R adminbot:adminbot`, `git checkout -f -B release/mod-acl-m4c2-2.58.232 462568ed7`, проверены HEAD/dirty=0/2.58.232, затем целевой checkout. Данные/настройки не менялись |
| `INC-233-03` | post / identity | `collect_identity()` без `process_started_at` по контракту даёт `local_unverified/no_process_start` | Прод не затронут; старт процесса вычислен из `ExecMainStartTimestampMonotonic` + `/proc/uptime` → `verified_deployed` |
| `INC-233-04` | диагностика | Ad-hoc SSH-команда была искажена локальным PowerShell `$(...)` и вывела состояние **локального** planning-репозитория (master `e90351a3e`) | Не является production evidence; фактическое состояние снято скриптом на хосте |

## 12. Rollback

Не использовался: health/version/schema/identity/served-bytes совпали, новых fatal нет.
Точка отката — `462568ed7662cf5786a543bce8ecb6618e073c87` (2.58.232, schema 48/DDL 0), её
pre-deploy копия сохранена. Миграций/DDL нет; data-action при откате не нужен. Откат вернёт
прежнюю (уязвимую) ACL-границу — только при доказанной регрессии кандидата.

## 13. Findings / ограничения

- **Backlog (не блокеры, не чинились):** `M4C-HARD-R1-N01` (pre-check роли в `post_admins` вне
  ACL-lock), `M4C-HARD-DR233-N01` (evidence hygiene), `M4C-HARD-DR233-N02` (нет строки в
  `plans/backlog.md`). C3 (revisions/409, durable audit, chat-override DELETE, recheck, DDL 1) — вне scope.
- **Новые:** `DEP233-N01` (root-owned каталог в репозитории ломает последующий checkout; права
  нормализованы, рекомендация — создавать каталоги от `adminbot`), `DEP233-N02` (несравнимость
  md5-дайджестов между релизами из-за порядка агрегации).
- Runbook/assembly/manifest-dry-run существуют только на release tip `f232a3a3`; на planning master
  лежат review и это deploy evidence. Backup создан в предыдущей попытке (до checkout) и проверен
  при возобновлении — второй копии нет, keep=2 сохранён.
- Не заявляется: VERIFIED/строки карты, live non-global TMA (SCN-01, RFL), позитивный owner-write,
  live-чат/LLM, полный `integrity_check` backup, release-stage `requirements_gate` (scope карты PM/Reviewer).
- SSH: 1 recon + 5 deploy/check сессий, 0 неудачных auth, параллельных коннектов нет, fail2ban не срабатывал.
