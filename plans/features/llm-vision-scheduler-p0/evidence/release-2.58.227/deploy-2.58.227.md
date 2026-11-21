# Deploy 2.58.227 — LVS L1 discovery (partial NanoGPT catalog card)

- Роль: DevOps. Хост `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- Завершено: **21.11.2026 20:48 +12:00 (08:48 UTC)**; restart `08:44:44Z`.
- Итог: **DEPLOY OK**, identity **`verified_deployed`**. VERIFIED не заявляется — это Reviewer/PM.
- Машиночитаемо: `deploy-2.58.227.json`.
- Авторизация: delta review r1 `APPROVED_FOR_DEPLOY` (master `3276e2eda`), точный tip
  `c8cf54c1ad92e8039928c531efe70efe141704bd`.

Прогресс деплоя: `[####################] 100%` (checkout, backup, manifest, restart, health
local/public, identity, schema/DDL, digests pre==post, journal, capacity-проба, диск/retention).

## 1. Релиз и артефакты

| Поле | Значение |
|---|---|
| Ветка | `release/lvs-l1-discovery-2.58.227` |
| Точный tip | **`c8cf54c1ad92e8039928c531efe70efe141704bd`** |
| Content tip | `ef204bb8369f4e1d85db8670fb1ce8407a0dfc31` |
| Product commit | `77d863eb89c15f8dda27edd1568bf7e7a273896d` |
| База/rollback | `1cc019ad55bd26f465353ba97588cfc28ead859b` (2.58.226, schema 48, DDL 0) |
| Версия / schema / DDL | 2.58.227 / 48 / 0 |
| Delta review | `delta-review-r1.md` sha256 `3ff328649602a78ec3fd0c6df64a9e47f97ad6c702ac37861a96001757c58df2` (22 503 B), `APPROVED_FOR_DEPLOY` на exact `c8cf54c1a` |
| Дельта продукта | `services/model_capacity.py` **+72/−19**, новый `tests/test_lvs_l1_discovery_partial.py` 243 строки |

`origin/release/lvs-l1-discovery-2.58.227` после `git fetch --prune` = `c8cf54c1a…`
(совпадает с checkout). Коммиты базы: `77d863eb8` → `ef204bb83` (bump) → `c8cf54c1a`
(docs-only evidence). Проверка deployed-byte identity:
`git diff --name-only ef204bb83..HEAD -- services config handlers web database.py migrations prompts`
= **0 файлов** — выложены те же product-байты, что прошли ревью и тесты, плюс version pin.

## 2. Pre-state (до checkout)

HEAD `1cc019ad5…` / `release/p0-hc-2.58.226`, tracked dirty 0, `APP_VERSION=2.58.226`;
unit `active/running`, `NRestarts=0`, MainPID 2894444 (start 2026-11-21 06:55:16Z);
local `/healthz` 200 `2.58.226`; manifest `deployed_sha=1cc019ad5…`, previous
`1b7d43333…/2.58.225`. БД `local_database.db` 4 908 290 048 B + WAL 11 099 312 B,
`user_version=48`, 130 таблиц, `schema_migrations` 37 строк (max 48), `quick_check=ok`,
row sha16 `38df78a0ca875bb0`. Свободно 63 327 641 600 B (59 GiB) — guard `> 9 GB` пройден.

## 3. Backup (pre-deploy)

| Параметр | Значение |
|---|---|
| Файл | `/var/www/admin_bot/backups/predeploy-258227-20261121T084009Z.db` |
| Размер | 4 908 417 024 B (4.57 GiB) |
| sha256 | `9d5f828b2cd93b8b63b4c9f5feee6379450fedff8fdf343b989b1542cd8e02a7` |
| integrity / quick_check | `ok` / `ok` |
| user_version / таблиц | 48 / 130 |
| Метод | `sqlite3.Connection.backup`, источник `mode=ro`; 270.5 s |
| Rollback-копия | `predeploy-258226-20261121T065032Z.db` сохранена |

## 4. Checkout и manifest

- `git fetch --prune origin` rc 0; guard pre-HEAD = база, tracked dirty 0.
- `git checkout -B release/lvs-l1-discovery-2.58.227 c8cf54c1a…` rc 0; HEAD `c8cf54c1a…`,
  branch корректный, tracked dirty 0, `APP_VERSION=2.58.227`.
- `py_compile` (`services/model_capacity.py`, `config/settings.py`, новый тест) = `COMPILE_OK`.
- Manifest записан **до restart**: `deployed_sha=c8cf54c1a…`, `version=2.58.227`,
  `effect=deploy`, `dirty_tracked=false`, `release_branch=release/lvs-l1-discovery-2.58.227`,
  `previous_sha=1cc019ad5…`, `previous_version=2.58.226`, `deployer=devops-258227`,
  `deployed_at=2026-11-21T08:44:44.080904Z`.
- `systemctl restart admin_bot` rc 0 (08:44:44Z); `active/running`, MainPID **2917119**,
  ExecMainStart 08:44:45Z, `NRestarts=0`.

## 5. Postdeploy (read-only)

| Проверка | Результат |
|---|---|
| `/healthz` local | 200 `{"status":"ok","version":"2.58.227"}` (08:44:50Z и 08:50:16Z) |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.227"}` (08:50:14Z, HTTPS `admin-bot.duckdns.org`) |
| Checkout | HEAD `c8cf54c1ad92e8039928c531efe70efe141704bd`, branch `release/lvs-l1-discovery-2.58.227`, tracked dirty 0, `APP_VERSION=2.58.227` |
| Schema | `user_version=48`, 130 таблиц, `schema_migrations` 37 строк (max 48), row sha16 `38df78a0ca875bb0` pre==post, `quick_check=ok` |
| DDL | startup `migrations: start | current user_version=48 | pending=[]` → `complete | user_version=48 | total 0.0s` → **0 DDL** |
| Identity | **`code=verified_deployed`**, `deployed_sha=checkout_sha=HEAD=c8cf54c1a…`, `dirty=false`, `previous=1cc019ad5…/2.58.226`, `version_provenance` runtime=manifest=2.58.227 `consistent=true`, `process_started_at=2026-11-21T08:44:45.150Z` > `deployed_at=08:44:44.080Z`, upstream `refs/remotes/origin/release/lvs-l1-discovery-2.58.227` = `c8cf54c1a…`, `reason=""`, `schema=1`, sources manifest/git_head/git_cli/runtime/process_start |
| `NRestarts` | 0 (на 08:50:16Z) |

Identity-проба с первого вызова вернула `unavailable/root_missing` из-за вызова без
`repo_root` (инструментальная ошибка вызова, не расхождение фактов); повторена read-only
с явным `repo_root=/var/www/admin_bot` — `verified_deployed` (см. §10 SSH).

## 6. Сохранность настроек/профилей/промптов

PostgreSQL read-only (`BEGIN READ ONLY`), md5 по `string_agg(row::text)`, pre (до restart) vs
post (после restart) — **идентичны**:

| Таблица | Строк | md5 pre | md5 post |
|---|---:|---|---|
| `bot_settings` | 548 | `ecb33edcd2417e34` | `ecb33edcd2417e34` |
| `chat_profiles` (chat overrides) | 3 | `1f5040a0fde22347` | `1f5040a0fde22347` |
| `prompt_revisions` | 192 | `dc543aba8235586b` | `dc543aba8235586b` |
| `prompt_activations` | 190 | `295998acd2d5bb63` | `295998acd2d5bb63` |
| `bot_roles` / `bot_admins` / `chat_admins` | 4 / 3 / 1 | `5446e7d4e1b3dbbb` / `894309cda0acae0c` / `31d503dd97f6dff2` | те же |

`.env` не менялся: размер 8 184 B, mtime `2026-11-07 00:54:08.246Z`, sha16
`a490fc0c814143a7` pre==post. Новых флагов, моделей, провайдеров, промптов и DDL нет.

## 7. Journal (атрибуция)

- Окно `08:44:44Z → 08:48:22Z`: 332 строки, **0 CRITICAL, 0 Traceback, 0 ERROR, 0 `HTTP 402`**.
- Окно `08:44:44Z → 08:50:30Z`: 435 строк, **0 CRITICAL, 0 Traceback**, 2 ERROR — обе
  `services.anticliche_worker` в 08:49:49Z: `component=anticliche step=fetch status=error
  reason=sources_unavailable problems=0` и `step=refresh status=error reason=fetch_error
  reason=wikipedia count=0`. Это внешний источник (Wikipedia), тот же pre-existing паттерн,
  что фиксировался на 2.58.225/2.58.226; к дельте 2.58.227 отношения нет.
- Shutdown старого процесса 2894444: `[shutdown] bye | elapsed_ms=373`, без Traceback.
- Новый процесс 2917119: `pending=[]`, `user_version=48`, DDL 0, без fatal.

## 8. Capacity-проба (read-only, in-process, без сети/LLM)

На deployed checkout, `venv/bin/python`, каталог замокан в памяти (`_http_get_json`), кэши
очищены, `record_proven_limit` — только process-local (не персистится). Фактические поля:

```json
{
  "live_precedence_enabled": true,
  "unknown_id": {"context_window": 1000000, "source": "estimated_unknown",
    "confidence": "estimated", "window_verified": false, "estimated": true,
    "max_output": null, "max_output_source": null,
    "window_estimated_event": true},
  "partial_card_output_only": {"context_window": 1000000,
    "source": "estimated_unknown", "confidence": "estimated",
    "window_verified": false, "estimated": true, "max_output": 4096,
    "max_output_source": "provider_catalog", "supports_reasoning": true,
    "supports_tool_calling": true, "supports_json_mode": true,
    "window_estimated_event": true},
  "proven_limit_200k": {"context_window": 200000, "source": "proven_limit",
    "confidence": "verified", "window_verified": true, "estimated": false,
    "max_output": null, "max_output_source": null,
    "window_estimated_event": false},
  "proven_limit_value": 200000
}
```

Интерпретация: unknown ID → честная 1M-оценка (`estimated_unknown`, не физический предел);
частичная карточка с `max_output_tokens=4096` без `context_length` сохраняет output и
capabilities, окно остаётся оценкой; `record_proven_limit(200_000)` побеждает 1M и даёт
`verified`. Реальный каталог провайдера не вызывался.

## 9. Диск / retention / временные артефакты

- `disk audit` (до cleanup): deploy_backup 3 (13.5 GiB) + db_backup 1 (4.2 GiB) +
  facts_export 6.8 MiB + other/jsonl ≈0.2 GiB → total 17.8 GiB.
- `disk cleanup` (dry): 1 кандидат `predeploy-258225` (`deploy_keep_newest_2`).
- `disk cleanup --apply`: `deleted=1 bytes_freed=4 721 876 992 skipped=0 errors=0`;
  удалена `predeploy-258225`, сохранены `predeploy-258227` (этот деплой) и
  `predeploy-258226` (rollback-копия 2.58.226).
- Свободно после: 63 150 215 168 B (58.8 GiB, 37% used; `/dev/vda1` 35G/99G).
- `/tmp/_*227*` = 0; временных файлов в checkout нет; процессов с `ppid=1` от работы
  (release_manifest / py_compile / probe / sqlite) — 0. Проба и `py_compile` выполнялись с
  `PYTHONDONTWRITEBYTECODE=1`; journal-выгрузки удалены.

## 10. SSH / fail2ban

- 4 последовательных подключения, без параллельных и фоновых: recon `08:34:51Z` (3.5 s),
  основной прогон `08:37:26–08:48:22Z` (659 s), identity-верификация `08:50:16Z` (3.4 s),
  атрибуция journal `08:50:30Z` (3.4 s). Дополнительные два — read-only, вызваны обязательной
  identity-пробой (первый вызов без `repo_root`) и появлением 2 ERROR в journal.
- Auth-фейлов нет, fail2ban не срабатывал, логин только из `deploy_commands.txt`
  (значения не печатались и не коммитились). Значения из файла в evidence/логи не попадали.

## 11. Rollback

Не использовался. База `1cc019ad5…` (2.58.226) доступна, ветка
`release/p0-hc-2.58.226` на месте, rollback-копия `predeploy-258226-…` сохранена; схема
48/DDL 0 — downgrade данных не требуется. При откате: `git reset --hard 1cc019ad5` →
`python tools/release_manifest.py --effect rollback` → restart → health 200 `2.58.226`,
schema 48, данные не трогать.

## 12. Ограничения и findings

1. Post-deploy — строго read-only: сообщений в чаты, LLM-вызовов, live-chat проверок не было.
   Live-строки `LVS-L1-32`, `LVS-OUT-01..05`, `LVS-EXEC-09` этим прогоном не покрыты (runbook
   §3.1); поведение подтверждено reviewed-тестами на тех же product-байтах.
2. `LLM HTTP 402` — внешнее ограничение провайдера; в окне деплоя таких строк 0, поводом для
   rollback не является и pass не считается.
3. `schema_migrations`: фактически **37 строк, max version 48** (не 48 строк) — совпадает с
   предыдущими деплоями 2.58.224–2.58.226; строка sha pre==post.
4. **REL227-DR-N01** (docs-расхождение, nonblocking): в `assembly.md` указано
   `model_capacity.py (+91/−19)`; фактический numstat `77d863eb8` — **+72/−19**
   (72 + 243 = 315 insertions). Деплой и identity от этого не зависят; правка docs — backlog.
5. **REL227-DR-N02** (pre-existing, nonblocking): при recorded proven limit (уровень 0)
   `max_output`/capabilities из каталога не сохраняются (проба: proven 200k →
   `max_output=null`). Поведение существовало до дельты; это backlog, не блокер.
6. `LVS-L1-R1-N01..N04` — nonblocking BACKLOG_ONLY; код не менялся.
7. PG `keys` не перечитывались: `to_regclass('public.keys')` = null; дельта не затрагивает
   ключи/провайдеров, значения не читались.
8. VERIFIED не заявляется: deploy evidence передаётся Reviewer/PM.

## 13. Санитизированные команды

```
# recon (read-only)
df -h / ; systemctl show admin_bot -p ActiveState -p SubState -p MainPID -p NRestarts -p ExecMainStartTimestamp
git -C /var/www/admin_bot rev-parse HEAD ; git branch --show-current ; git status --porcelain --untracked-files=no
curl -s http://127.0.0.1:8000/healthz ; cat .deploy/release.json ; sha256sum .env | cut -c1-16
sqlite3 read-only: pragma user_version/quick_check, schema_migrations, tables
venv/bin/python: asyncpg BEGIN READ ONLY → md5(string_agg(x::text)) для settings/profiles/prompts/roles

# deploy
git -C /var/www/admin_bot fetch --prune origin
git -C /var/www/admin_bot checkout -B release/lvs-l1-discovery-2.58.227 c8cf54c1ad92e8039928c531efe70efe141704bd
git diff --name-only ef204bb83..HEAD -- services config handlers web database.py migrations prompts   # 0
venv/bin/python -m py_compile services/model_capacity.py config/settings.py tests/test_lvs_l1_discovery_partial.py
venv/bin/python: sqlite3.Connection.backup('file:local_database.db?mode=ro' → backups/predeploy-258227-20261121T084009Z.db)
sha256sum backups/predeploy-258227-20261121T084009Z.db
venv/bin/python tools/release_manifest.py --deployer devops-258227
systemctl restart admin_bot
curl -s http://127.0.0.1:8000/healthz   # 200 2.58.227
venv/bin/python -c 'services.deploy_identity.collect_identity("/var/www/admin_bot", process_started_at=<proc>)'
journalctl -u admin_bot --since 2026-11-21T08:44:44Z --no-pager
venv/bin/python manage.py disk audit ; manage.py disk cleanup ; manage.py disk cleanup --apply
# public: GET https://admin-bot.duckdns.org/healthz (Windows, HTTPS)
```

## 14. Артефакты

- `deploy-2.58.227.md` (этот файл), `deploy-2.58.227.json` (машиночитаемый свод).
- Секреты, токены, ключи, текст сообщений и значения `.env` в evidence не включены.
