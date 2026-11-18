# Deploy 2.58.218 — QRNG-RECOVERY-01 / F-01 (evidence)

**Дата:** 18.11.2026 UTC (сервер `vps159032-gqg`, `192.255.209.205`; локальное время оператора 19.11.2026 ~04:05, UTC+12).
**Кандидат:** `release/qrng-f01-2.58.218`, tip `e6239230656dd807ba1ba63a9913a86c09ccefef`, content tip `50b1dd6b32160d1ffbe393ebfa1701987fdde7b6`, `APP_VERSION = 2.58.218`.
**Независимое delta-ревью:** Approved for deploy — `plans/features/vmq-onto-01/evidence/qrng-recovery/release-2.58.218/delta-review-r1.md` (master `abfece400ea6f19249a6fd339224ba8a6afdd6e7`).
**Статус:** deploy выполнен, сервис здоров; VERIFIED не объявляется. Фикс F-01 применяется к следующей реальной активации; live-активация искусственно не инициировалась.

## 1. Pre-state

| Поле | Факт |
|---|---|
| HEAD / branch | `f68e7631dede326995b985bf8c3849d62def1bcb` / `release/qrng-2.58.217` |
| `APP_VERSION` | `2.58.217` |
| dirty | tracked 0, all 0 |
| unit | `active/running`, `NRestarts=0`, MainPID 2032262, `ActiveEnterTimestamp=2026-11-18 13:17:24 UTC` |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.217"}` |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.217"}` (с машины оператора, `curl --resolve`; DNS DuckDNS с неё не резолвится) |
| `.deploy/release.json` | `deployed_sha=f68e7631d`, `version=2.58.217`, `effect=deploy`, `previous=5046090c7` |
| Свободно | 66 960 666 624 B (62.35 GiB), занято 34% |
| Живая БД | `local_database.db` 4 199 256 064 B; WAL 12 063 392 B; SHM 32 768 B |

## 2. Backup

| Поле | Значение |
|---|---|
| Файл | `backups/predeploy-258218-20261118T154910Z.db` (снят до checkout/рестарта) |
| Размер | 4 199 391 232 B |
| sha256 | `3207ace6aa89ef89e45f8b6c75e3f6b8c0838ecd3bc1108a30220683a303e1b1` |
| integrity / quick | `ok` / `ok` (integrity rows=1) |
| user_version / таблиц | 48 / 130 |
| Метод | `sqlite3.Connection.backup` (CLI `sqlite3` на хосте отсутствует), источник открыт `mode=ro` |
| Sidecars | `-wal` 0 B, `-shm` 32 768 B (созданы read-only проверкой) |
| Предыдущий | `predeploy-258217-20261118T125857Z.db` (4 170 383 360 B) не перезаписан |

## 3. Checkout / артефакт

- `git fetch --prune origin` → новые ветки, rc 0; локальной ветки не было → `git checkout -b release/qrng-f01-2.58.218 --track origin/...`, `git pull --ff-only` (Already up to date), `HEAD=e6239230656dd807ba1ba63a9913a86c09ccefef`.
- `git status --porcelain` после checkout: tracked 0, all 0.
- `git diff --stat 50b1dd6b..HEAD -- . ':(exclude)plans'` → 0 строк (дерево продукта равно content tip).
- Дельта от `f68e7631d`: `config/settings.py`, `services/mca_random_source.py`, пины версии в тестах/`plans/docs`, один новый тест; `plans/` evidence. Продуктовый смысл дельты — F-01 + APP_VERSION/changelog.
- Артефакт deployed-файла: blob `4192f0338fa4c6766dc721c68c4989ab73538589`, sha256 `0827075acf8f63004d16f31b8fa33e08c2c353f23d7717b141c2bf98f8d58111` — совпадает с review.

## 4. Права и импорт (урок 2.58.217)

`umask 022`; изменённые файлы после checkout — `644 root:root`; `chmod a+rX` по списку изменённых. Проверка от `adminbot`:

- `UNREADABLE_AS_ADMINBOT_COUNT=0` (find по `.py/.json/.html/.js/.css/.txt`, `.git` исключён);
- `runuser -u adminbot -- venv/bin/python -c "import config.settings, services.database, services.pg_db, services.mca_random_source, services.status_service, services.param_catalog; ..."` → `IMPORT_OK 2.58.218`;
- `.deploy/release.json` читается adminbot; `git -C /var/www/admin_bot rev-parse HEAD` под adminbot → `e6239230...` (dubious-ownership не сработал).

Рестарт выполнен только после этих проверок.

## 5. Манифест, рестарт, health, schema, identity

`.deploy/release.json` (записан штатным `tools/release_manifest.py --deployer devops-258218` до рестарта, mode 644):

```json
{"deployed_at": "2026-11-18T15:55:06.882035Z", "deployed_sha": "e6239230656dd807ba1ba63a9913a86c09ccefef", "deployer": "devops-258218", "dirty_tracked": false, "effect": "deploy", "previous_sha": "f68e7631dede326995b985bf8c3849d62def1bcb", "previous_version": "2.58.217", "release_branch": "release/qrng-f01-2.58.218", "schema": 1, "version": "2.58.218"}
```

| Проверка | Факт |
|---|---|
| Рестарт | `systemctl restart admin_bot` rc 0, `RESTART_TS=2026-11-18T15:55:06Z` |
| Health poll | 4-я итерация (~6 s) → 200 `{"status":"ok","version":"2.58.218"}` |
| unit | `active/running`, `NRestarts=0`, MainPID 2067123, `ActiveEnterTimestamp=15:55:08 UTC` |
| `/healthz` local / public | 200 / 200, version `2.58.218` (public — с машины оператора через `--resolve`) |
| schema | `PRAGMA user_version=48`; 130 таблиц; `quick_check=ok` |
| колонки `mca_random_batches` | `config_fingerprint` (notnull=0, default NULL) и `external_ref` (notnull=0, default NULL) присутствуют; DDL/миграций нет |
| identity (root `collect_identity(repo_root=...)`) | `code=verified_deployed`, `deployed=checkout=e6239230...`, `dirty=false`, `runtime=manifest=2.58.218`, `consistent=true`, `deployed_at=15:55:06.882Z`, `process_started_at=15:55:08Z`, `previous=f68e7631d` |
| checkout после | HEAD `e6239230...`, branch `release/qrng-f01-2.58.218`, dirty 0 |

**Journal since restart** (окно 15:55:06Z → 16:03:26Z, 742 строки):

| Метрика | Факт |
|---|---|
| строки уровня `ERROR`/`CRITICAL` | 2 (обе — `services.anticliche_worker`, 16:00:12Z: `sources_unavailable` и `wikipedia fetch_error`); в pre-окне 13:17→15:55 — тоже 2 такие же строки |
| `Traceback (most recent call last)` | 0 (в pre-окне старого процесса — 1, унаследованный) |
| `Permission denied` | 0 |
| упоминания `config_fingerprint`/`key_fingerprint`/`api_key`/`Bearer` | 0 |
| ошибки QRNG-провайдеров | 0 по существу; единственное regex-совпадение — ложное (INFO `anticliche_source_checked` с `local/manual`, не QRNG) |
| LLM `[status] llm error` (deepseek 503) | 4 post vs 44 pre — внешний провайдер, предсуществующее, не связано с релизом |
| startup | `[random_source] startup | {'status': 'ok', 'remaining': 541, 'provider': 'anu'}`; `migrations: complete | user_version=48` |

## 6. Сохранность настроек, профилей и промптов

| Объект | Pre | Post | Итог |
|---|---|---|---|
| `bot_settings` | 548 строк; `max(updated_at)=2026-11-18T07:40:08.346848Z` (baseline 2.58.217); ключи ниже | 548; `max(updated_at)` тот же | UNCHANGED (записи после 07:40:08Z не было) |
| `chat_profiles` | 3 строки (baseline 2.58.217) | 3 | UNCHANGED |
| `prompt_revisions` | 192 строки; `max(created_at)=2026-11-17T10:20:58.239941Z` (baseline 2.58.217) | 192; max тот же | UNCHANGED |
| `prompt_activations` | 190 строк; max `activation_id=2946` (baseline 2.58.217) | 190; max 2946 | UNCHANGED |
| `keys.random*` | 1 ключ (`keys.random_quantum_api_key`), value len 42, last4 `z5l"` | те же 1/42/`z5l"` | PRESERVED (значение не сбрасывалось) |
| `memory.random_fallback_to_pseudorandom` | `"true"` (сохранённое владельцем) | `"true"` | PRESERVED |
| `models.llm_timeout` / `models.llm_total_budget` | `180.0` / `360.0` | те же | UNCHANGED |
| SQLite `mca_random_batches` / `draws` | 7 / 4316 | 7 / 4316 | без изменений |

**Честная оговорка:** первый pre/post PG-зонд содержал ошибку SQL (внешний запрос ссылался на `max(updated_at)`/`retired` вне подзапроса с одним столбцом `x`) → `UndefinedColumnError`, поэтому **единой pre/post md5-пары** для `bot_settings`/промптов нет. Вместо неё: counts/max timestamps/значения совпадают с baseline 2.58.217 deploy evidence, а критичные значения и last4 ключа сняты pre **и** post и идентичны. Post-only md5 (для следующего сравнения): `bot_settings` `e4a9fdf02a03b3d0ab0edd6ca5a3ac29`, `chat_profiles` `c6be64a452d059f81d677073f747a40f`, `prompt_revisions` `55bef6ecf8dc4870817d332087c8bd28`, `prompt_activations` `44ec0fab5cf07c468bf4c2acb4b66751`. Прямой md5 prompts pre-deploy не заявляется.

## 7. QRNG после деплоя (read-only)

Источник: подписанный production-TMA `GET /api/status` (в процессе на сервере; токен/initData не печатались) + read-only SQLite/PG.

| Проверка | Факт |
|---|---|
| `/api/status` | HTTP 200, `bot.version=2.58.218` |
| Реестр | ровно 3: `ibm_quantum`, `anu`, `lfdr`; `lizaonair` = 0 вхождений |
| Состояния | `ibm_quantum=provider_unconfigured` (configured=false), `anu=active` (configured=true), `lfdr=unverified` (configured=true) |
| Селектор | `primary_provider=ibm_quantum`, `primary_setting_state=absent`, `resolved_primary=anu`, `effective_provider=anu`, `fallback_enabled=true`, `fallback_order=["anu","lfdr"]`, `effective_order=["ibm_quantum","anu","lfdr"]` |
| Резерв | `reserve_remaining=541`, `provider_reserve={"ibm_quantum":0,"anu":541,"lfdr":0}`, `provider_quarantined` все 0 |
| Provenance | `last_batch.provider_id=anu`, `config_matches=true`, `length=1024`; `fingerprint`-полей в `random` DTO = 0 |
| Партии | 7; последняя `68a631e7...` ANU: `reserved_upto=483`, `consumed_upto=483`, `length=1024`; `config_fingerprint` заполнен |
| Активация | `mca_random_state.activation_batch_id=37cb1c1e5ff54807b51d215323b2510d`, `activated_at=1791385085` (старая, до 2.58.218); `draws_activation_selfcheck=1` |
| Новые активации/расход | нет: counts `7/4316` и selfcheck `1` совпали pre → post; `max(created_at)` draws `1795015214` (до рестарта). `live_activation=not_checked` — искусственно не инициировалась |
| F-01 маркеры в deployed-коде | `_batch_clause` (:1248), `reserve_chunk` с keyword-only `batch_id=None` (:1347), `_confirm_activation(batch_id)` (:2761), `write_state(activation_batch_id=str(batch_id))` (:2795); 2 вызова `_confirm_activation` |
| Focused F-01 test на deployed-коде | `pytest tests/test_qrng_f01_activation_batch_scope.py -q` → **4 passed in 2.59s** (temp SQLite + инжектированный HTTP; production state не трогался; basetemp удалён) |

## 8. Диск и retention

| Шаг | Факт |
|---|---|
| `disk audit` (read-only) | total 15.2 GiB; deploy-копии 258218/258217/258216; top — новые backup'ы |
| `disk cleanup --apply` | `deleted=1 bytes_freed=4 122 779 648 (3.8 GiB) skipped=0 errors=0` — удалён `predeploy-258216-...` (keep=2) |
| Остались | `predeploy-258218-...` + `predeploy-258217-...` (rollback-пара), daily `local_database_20261118.db` |
| Живая БД | 4 199 542 784 B; WAL 4 148 872 B; SHM 32 768 B; `quick_check=ok`; user_version 48 |
| После | свободно 66 874 245 120 B (62.27 GiB) |
| Временные файлы | `/tmp` qrng/258218 leftovers = 0 (trap-очистка сработала) |

## 9. Откат

Цель `f68e7631dede326995b985bf8c3849d62def1bcb` (2.58.217) присутствует; `APP_VERSION` цели проверен. Откат не исполнялся. Процедура:

```bash
cd /var/www/admin_bot
git checkout release/qrng-2.58.217   # f68e7631d
python tools/release_manifest.py --effect rollback --deployer <label>
chmod 644 .deploy/release.json
systemctl restart admin_bot
curl -s localhost:8000/healthz       # version=2.58.217
```

Схема может остаться 48: две nullable-колонки инертны для кода 2.58.217; DDL/DROP и откат данных не выполняются.

## 10. Честные границы и процедурные отклонения

- **SSH-логинов 5, а не «1 recon + 1 main»:** recon, основной deploy, затем 3 коротких read-only сессии для закрытия собственных пробелов evidence — (1) `collect_identity` без `repo_root` дал `root_missing`, потребовался повтор с явным путём; (2) SQL-ошибка pre/post PG-зонда; (3) проверка единственного regex-совпадения по QRNG (оказалось ложным, `local/manual`). Все логины — по ключу, последовательно, без failed auth/брутфорса; fail2ban не провоцировался.
- **Journal не строго «0 ERROR/CRITICAL»:** 2 строки уровня ERROR от `anticliche_worker` (Wikipedia/sources unavailable, 16:00:12Z) — тот же паттерн был в pre-окне (2), к QRNG/2.58.218 не относится; Traceback 0, Permission denied 0, QRNG-ошибок 0.
- **PG md5 pre/post не снят** из-за ошибки запроса (см. §6); компенсировано совпадением counts/max timestamps/значений с baseline 2.58.217.
- **`last_batch.reserved/consumed`** в status-пробе не сняты (выбраны неверные имена полей DTO; фактические `reserved_upto/consumed_upto` взяты из SQLite: 483/483).
- **LLM deepseek 503** — внешний провайдер; 4 строки post vs 44 pre, к релизу не относится.
- **live-активация** не проверялась (не инициировалась); фикс применяется к следующей реальной активации. IBM paid jobs = 0.
- UI/visual не применим: `web/`, `handlers/`, строки UI байт-идентичны базе (подтверждено delta-review); визуального контракта релиз не меняет.
- Основание деплоя — независимый delta-review r1 (Approved); отдельной deploy-стадии в `requirements_gate.py` нет.
