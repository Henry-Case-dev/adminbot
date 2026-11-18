# Deploy 2.58.217 — QRNG-RECOVERY-01 (evidence)

**Дата:** 18.11.2026 (UTC; сервер `vps159032-gqg`).
**Кандидат:** `release/qrng-2.58.217`, tip `f68e7631dede326995b985bf8c3849d62def1bcb`, content tip `b6c9bb0bdec0f26ee72a3b7ab54c0a19f26610a0`, `APP_VERSION = 2.58.217`.
**Независимое delta-ревью:** Approved for deploy, `plans/features/vmq-onto-01/evidence/qrng-recovery/release-2.58.217/delta-review-r1.md` (master `948b9e229`).
**Статус:** deploy выполнен; ниже только фактически наблюдённое. VERIFIED не объявляется. F-01 (activation self-check) не исправлялся, как и предписано.

## 1. Identity

| Поле | Факт |
|---|---|
| Pre-deploy | HEAD `5046090c7c3a9cdc59a37a0082a5effbdda9f1c7`, branch `release/p0-2.58.216`, dirty 0, `2.58.216`, unit active, NRestarts 0, `/healthz` 200 |
| Deployed SHA (`git rev-parse HEAD`) | `f68e7631dede326995b985bf8c3849d62def1bcb` |
| Branch | `release/qrng-2.58.217` (tracking `origin/release/qrng-2.58.217`) |
| Product tree | `git diff --stat b6c9bb0b..HEAD -- . ':(exclude)plans'` → **0 строк** (равно content tip) |
| Версия | `2.58.217` |
| Checkout dirty | 0 (tracked+untracked), до и после рестарта |
| Rollback target | `5046090c7` (2.58.216) |

`.deploy/release.json` (записан штатным `tools/release_manifest.py --deployer devops-258217` **до** рестарта, mode 644 root:root):

```json
{"schema": 1, "deployed_sha": "f68e7631dede326995b985bf8c3849d62def1bcb", "version": "2.58.217",
 "deployed_at": "2026-11-18T13:17:23.313961Z", "effect": "deploy",
 "previous_sha": "5046090c7c3a9cdc59a37a0082a5effbdda9f1c7", "previous_version": "2.58.216",
 "dirty_tracked": false, "deployer": "devops-258217", "release_branch": "release/qrng-2.58.217"}
```

## 2. Первая попытка: сбой операторского слоя и откат (не дефект продукта)

- Первый рестарт `13:02:23Z` → crash loop: `PermissionError: [Errno 13] Permission denied: '/var/www/admin_bot/config/settings.py'`
  (NRestarts 8→19). Причина — **мой** `git checkout` под `umask 027`: изменённые файлы стали `640 root:root`,
  сервис работает под `User=adminbot` (`/etc/systemd/system/admin_bot.service`). Продуктовый код не при чём.
- По runbook выполнен немедленный откат: `git checkout 5046090c7`, rollback-манифест
  (`effect=rollback`, `previous=f68e7631d`), `systemctl restart admin_bot`.
  Факт: `ROLLBACK_HEALTH=200 {"status":"ok","version":"2.58.216"}`, unit active, schema 47 (миграция не начиналась —
  падение до инициализации БД), journal ERROR/CRITICAL/Traceback = 0 с рестарта отката.
- Повторный деплой того же одобренного кандидата после исправления механики: `umask 022`;
  `chmod a+r` для tracked-файлов, `a+rX` для каталогов, `.deploy/release.json` 644, `.git/refs|HEAD` читаемы;
  предрестартовая проверка **от имени adminbot** (`runuser -u adminbot -- venv/bin/python -c "import config.settings,
  services.database, services.pg_db, services.mca_random_source, services.status_service, services.param_catalog"`)
  → `IMPORT_OK 2.58.217`; `git ls-files` файлов без other-read = 0. После деплоя: `UNREADABLE_FILES_FINAL=0`.

## 3. Backup

| Поле | Значение |
|---|---|
| Файл | `backups/predeploy-258217-20261118T125857Z.db` (снят до первой попытки, schema 47; для повтора переиспользован — данные релизом не менялись, миграция не стартовала) |
| Размер | 4 170 383 360 B |
| sha256 | `c630f9cbbc0666c2e2663eb60b45eb68084e664bea77a114aad927b5770c2b33` (перепроверен: совпал) |
| integrity_check / quick_check | `ok` / `ok` |
| user_version / таблиц | 47 / 130 (129 пользовательских + `sqlite_sequence`) |
| Метод | `sqlite3.Connection.backup` (CLI `sqlite3` на хосте отсутствует) |
| Предыдущий | `predeploy-258216-20261118T083534Z.db` (4 122 746 880 B) не перезаписан |
| Sidecars | у обоих backup `-wal` 0 B, `-shm` 32 768 B (создаются read-only открытием; данных в WAL нет) |

Дополнительно миграционный backup-guard продукта создал pre-migration копию и ротировал старую
(`pre_migration_20261110_001702.db`), см. §4.

## 4. Сервис, health, schema, identity, журнал

| Проверка | Факт |
|---|---|
| unit | `active/running`, `NRestarts=0`, `ActiveEnterTimestamp=Wed 2026-11-18 13:17:24 UTC`, MainPID 2032262 |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.217"}` |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.217"}` (curl с операторской машины, `--resolve` на 192.255.209.205; DNS DuckDNS с этой машины не резолвится) |
| schema | `PRAGMA user_version=48`; `quick_check=ok`; таблиц 130 (129 user) |
| колонки `mca_random_batches` | добавлены nullable `config_fingerprint TEXT` (notnull=0, default NULL) и `external_ref TEXT` (notnull=0, default NULL); существующие 9 колонок не изменены |
| identity (root `collect_identity`) | `code=verified_deployed`, deployed=checkout=`f68e7631d`, dirty=false, runtime/manifest `2.58.217` consistent, `deployed_at=13:17:23Z`, `process_started_at=13:17:24Z` |
| startup | 165.4 s из-за migration backup-guard (`VACUUM INTO` + read-back на 4.17 GB), затем `migration v48 applied in 0.0s`, `migrations: complete | user_version=48` |
| journal с рестарта (451 строка) | ERROR/CRITICAL **0**, Traceback **0**, `Permission denied` **0**; строки `migration v48: random_batches.config_fingerprint added`, `...external_ref added`, `migrations: complete | user_version=48` |
| journal fingerprint | 1 строка — только имя колонки в INFO-строке миграции; значений ключей/отпечатков нет |
| stability | спустя 44 мин: active, NRestarts=0, `/healthz` 200, HEAD/dirty те же |

**Пусковой лог QRNG:** `[random_source] startup | {'status': 'ok', 'remaining': 636, 'provider': 'anu'}`.

## 5. Сохранность настроек/промптов/чатов (read-only PG+SQLite, pre/post в одном окне)

| Объект | Pre | Post | Итог |
|---|---|---|---|
| `bot_settings` | 548 строк, md5 `9662c2eaad9930085a328f8c20ab0d32`, max(updated_at) `2026-11-18T07:40:08Z` | те же | UNCHANGED |
| `chat_profiles` | 3 строки, md5 `3b79ec4500a69fb1e498a4d65162f5a0` | те же | UNCHANGED |
| `prompt_revisions` | 192 (retired 0), md5 `149a21e06ade85398c066e1652dc87e1` | те же | UNCHANGED |
| `prompt_activations` | 190, max id 2946, md5 `d36fa8d93c744e112f3ebc3f3eaeb84f` | те же | UNCHANGED |
| `keys.random*` | 1 ключ (`keys.random_quantum_api_key`), значение не сбрасывалось/не перезаписывалось | 1 | UNCHANGED |
| `memory.random_fallback_to_pseudorandom` | `true` (сохранённое владельцем) | `true` | PRESERVED |
| `models.llm_timeout` / `models.llm_total_budget` | `180.0` / `360.0` | те же | UNCHANGED |
| SQLite `mca_random_batches` / `mca_random_draws` | 7 / 4221 | 7 / 4221 | без изменений (7 партий получили fingerprint через штатный P1-бэкфилл, см. §6) |

## 6. QRNG после деплоя

Источник: подписанный production-token'ом TMA-GET `/api/status` (в процессе на сервере; токен/initData не печатались), плюс read-only SQLite/PG.

| Проверка | Факт |
|---|---|
| Реестр | ровно 3: `ibm_quantum`, `anu`, `lfdr`; `lizaonair` в DTO/бандле/HTML = 0 вхождений |
| Состояния | `ibm_quantum=provider_unconfigured` (configured=false, consumable=false), `anu=active` (configured=true), `lfdr=unverified` (configured=true, reserve 0) |
| Селектор | `primary_provider=ibm_quantum` (raw пуст → `primary_setting_state=absent`, канонический IBM), `resolved_primary=anu`, `effective_provider=anu`, `fallback_enabled=true`, `fallback_order=["anu","lfdr"]`, `effective_order=["ibm_quantum","anu","lfdr"]` (начинается с primary) |
| Резерв | `reserve_remaining=635`, `provider_reserve={"ibm_quantum":0,"anu":635,"lfdr":0}`, `provider_quarantined` все 0, `reserve_quarantined=0` |
| Provenance | `last_batch`: allowlist-поля + `provider_id=anu`, `config_matches=true` (**bool**), `reserved=389`, `consumed=389`; `config_fingerprint`/`key_fingerprint` в DTO отсутствуют (`fingerprint` в random-DTO = 0) |
| Партии | 7 ANU: reserved=1024 (6 шт.) и 389, consumed 361/384/610/832/768/834/389; `config_fingerprint` set (len 12) у всех 7, NULL=0; IBM-партий/`external_ref` IBM = 0. Все 7 — legacy-партии, принятые штатным P1-бэкфиллом `backfill_config_fingerprint` при `activate()` сохранённого ключа (arch P1 D2), не миграцией v48 |
| Per-chat 422 | `POST /api/config` с `X-Chat-Id` и `random.fallback_order` → **422** `{"detail":"random.fallback_order: ключ нельзя переносить на уровень чата"}`; post-check: `fallback_order` прежний, `chat_params` ни у одного из 3 чатов не содержит `random.fallback_order/primary_provider/fallback_enabled` (не персистится) |
| Draft-check | **не инициировался** (нет безопасного способа без реального draft-ключа/квоты). `deposited=false` — по коду `_run_check` и тесту `TestDraftKeyIsolation` (0 строк); live не заявляется |
| LfDR live GET | с production: `HTTP=200`, `declared_length=2`, `hex_len=4`, `parse_ok=true`, 560 мс, без ключа; сырые значения не сохранялись |
| IBM paid jobs | 0 (нет партий/`external_ref`/draws IBM; IBM `provider_unconfigured`, не зелёный) |
| Journal QRNG | ошибок провайдеров/`lfdr`/`random_source` нет; `[random_source] startup ok remaining=636 anu` |
| Cooldown | не проверялся live (не запускались ручные проверки) — не заявляется |

## 7. UI на deployed bytes

**Серверные байты:** `/web/app.js` sha256 `94901feb2f289231b84cf59d0c7ff1fac63af33726ed741d89e18bf37bca2e9f` = байт-идентичен deployed-дереву; `/web/index.html` отличается от дерева **только** подстановкой `__APP_VERSION__` → `2.58.217` (17 вхождений, `diff` 49 строк). В `app.js`/`index.html`: `lizaonair=0`, `config_fingerprint=0`, `key_fingerprint=0`; 4 вхождения `fingerprint` в index — чужая секция oversight-инцидентов, не ключи QRNG.

**Живой Chromium (public URL) технически заблокирован средой:** HTTP-заголовки 200 приходят, тело 1.26 MB HTML и 2.4 MB JS не доставляется (пустой документ); `curl` с той же машины скачивает байты полностью (sha выше). Это та же среда, что фиксировала 2.58.211/2.58.214, не дефект продукта.

**Частичный live-data рендер (локальный same-origin прокси: deployed статика + живой production `/api` только GET):**
страница загрузилась, 3 карточки с id `ibm_quantum/anu/lfdr`, `lizaonair`/`fingerprint` в тексте нет, page errors 0, mobile 390/320 — одна колонка (`scrollW=vw`). Виджеты, зависящие от тяжёлых `/api/status`/`/api/config`, получили таймауты production-API через прокси, поэтому селектор/резерв/подсказка в этом прогоне пустые — **как live UI не засчитывается**.

**Детерминированный Playwright на exact deployed bytes** (`tools/ui_qrng_p4_e2e.py`, реальные `index.html/app.js/CSS` из f68e7631d, `/api` — стабы): `ok=true`, **35/35 checks true**, `page_errors=[]`, requests=187. Ключевые: `cards=3`, `options=3`, `draft_hint=true`, `lizaonair_absent=true`, `ibm_not_green=true`, `llm_no_random_keys=true`, `llm_policy_last=true`, `llm_timeouts=true` (180/360), mobile 390/320 `oneColumn=true`, `scrollW=390/320`, `no_page_errors=true`.

**Текст подсказки в deployed `app.js`** (извлечён из константы, проверено `квот`/`не зачисля`): «Проверка черновым ключом расходует квоту провайдера; значения не зачисляются в рабочий запас. Сохранённый ключ при проверке активируется.»

## 8. Диск и retention

| Шаг | Факт |
|---|---|
| До | свободно 69 145 362 432 B (65 GB), 31% занято |
| `disk audit` до cleanup | total 14.9 GiB; deploy-копии 258217/258216/258215 |
| `disk cleanup --apply` | `deleted=1 bytes_freed=3 931 025 408 (3.7 GiB) skipped=0 errors=0` — удалён `predeploy-258215-…` (keep=2) |
| Остались | `predeploy-258217-20261118T125857Z.db` + `predeploy-258216-20261118T083534Z.db` (rollback-пара), daily `local_database_20261118.db`, `facts_20261118.txt`; pre-migration копия продукта (новая) |
| Живая БД | `local_database.db` 4 172 009 472 B, WAL 7 502 552 B, SHM 32 768 B, `quick_check(1)=ok`, user_version 48 |
| После | свободно 67 019 313 152 B (63 GB), 34% занято |
| Временные файлы | `/tmp` leftovers = 0 (проверено после всех шагов) |

## 9. Откат

```bash
cd /var/www/admin_bot
git checkout 5046090c7c3a9cdc59a37a0082a5effbdda9f1c7
python tools/release_manifest.py --effect rollback --deployer <label>
chmod 644 .deploy/release.json
systemctl restart admin_bot
curl -s localhost:8000/healthz     # version=2.58.216
```

Schema может остаться 48: две nullable-колонки инертны, код 2.58.216 их не читает, раннер применяет только `version>current`.
Данные не откатываются. Откат уже однократно упражнён вживую (§2) и вернул 2.58.216/health 200/schema 47.

## 10. Честные границы

- **Первая попытка упала по моей ошибке прав файлов** (umask), не по коду релиза; откат и повторный деплой того же SHA выполнены. Это процедурное отклонение: SSH-логинов было 11 (1 recon + операционные, включая диагностику и повторы), а не «1+1».
- **Старт занял 165 s** из-за migration backup-guard (полная pre-migration копия на 4.17 GB); health-проверка с 150 s в моём скрипте это не учла — релиз при этом поднялся штатно, рестарт-лупа нет.
- **Идемпотентность v48** подтверждена кодом (guard `version>current`, `table_info`) и cross-version probe ревьюера, но **второй рестарт на проде не выполнялся** — live no-op не наблюдался.
- **Draft-check `deposited=false`** — только код/тест, live не запускался (нет draft-ключа); cooldown live не проверялся.
- **IBM** — paid jobs = 0 по отсутствию адаптера/партий в БД, не по наблюдению внешней консоли.
- **UI live** не засчитан: Chromium не получает тело больших HTTPS-ответов в этой среде; использован частичный live-data рендер + детерминированный e2e на exact deployed bytes. Реальный TMA-клиент на устройстве не проверялся.
- `git status` перед финалом 0; `.deploy/release.json` mode 644; файлов без other-read среди tracked = 0.

## 11. Release gate

`requirements_gate.py` не имеет стадии deploy; для карты `plans/features/vmq-onto-01/requirements-map.json` срез QRNG не заведён (map привязан к `5046090c7`, slice `VMQ-A`), поэтому gate-прогон не выдаётся за зелёный. Основание деплоя — независимый delta-review r1 (Approved) на `948b9e229`.
