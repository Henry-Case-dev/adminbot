# Deploy 2.58.223 — W3/F-1 (503 `unavailable` vs disabled `off`) — evidence

- Дата/время: **20.11.2026**, 19:44 +12:00 (07:44 UTC). Deploy-окно 07:09–07:56 UTC.
- Host: `192.255.209.205` (`vps159032-gqg`), `/var/www/admin_bot`, unit `admin_bot`.
- Релиз: branch `release/mod-acl-w3-503-2.58.223`, tip **`40fe603f0aac853af99656bac1934ec5f3d160f9`** (docs-only evidence), content/bump `9138f2ee821aceb897cd69d3a768d5969852751c`, merge `6057bd5bbc791c78ae8102c3d143ea4de1c7a186`, base/rollback `26b8880c64283457434fdbec58f65e0dd3eafd25` (2.58.222).
- Delta review: `delta-review-r1.md`, verdict **APPROVED_FOR_DEPLOY** на exact `40fe603f`.
- Результат: **DEPLOY OK**, `verified_deployed`, rollback не использован. VERIFIED не объявляется.
- Связанные артефакты: `deploy-2.58.223.json` (машинная сводка), `deploy-2.58.223-m4a.json` (полный postdeploy e2e report).

## 1. Pre-state (до checkout)

| Поле | Факт |
|---|---|
| HEAD / branch | `26b8880c…` / `release/mod-acl-w2c-2.58.222` |
| tracked dirty | 0 (после восстановления частичного checkout, §7) |
| `APP_VERSION` | `2.58.222` |
| manifest | `deployed_sha=26b8880c`, `version=2.58.222`, `previous=d03027b1/2.58.220` |
| unit | `active/running`, `NRestarts=0`, MainPID 2523325, start 04:22:20 UTC |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.222"}` |
| Живая БД | `local_database.db` 4 637 913 088 B; WAL 13 435 352 B; SHM 32 768 B; `user_version=48`; 130 таблиц; `quick_check=ok` |
| Свободно | 59 601 657 856 B (55.5 GiB), 34G занято / 36% |

## 2. Backup

| Поле | Значение |
|---|---|
| Файл | `backups/predeploy-258223-20261120T071920Z.db` (снят до checkout/рестарта) |
| Размер | 4 626 583 552 B |
| sha256 | `78ef23d6ed7114538ebdadb40eccc7eaa850c7ffcacdc53995b57a35bee79d9f` |
| integrity / quick | `ok` / `ok` |
| user_version / таблиц | 48 / 130 |
| Метод | `sqlite3.Connection.backup`, источник `mode=ro` |
| Sidecars | `-wal` 0 B, `-shm` 32 768 B |
| Дубль | backup 07:09:43Z (`db45423e…`) снят до неудачного fetch и удалён как собственный дубль после успешной проверки 07:19:20Z; в пуле осталась одна копия 2.58.223 |

## 3. Checkout / артефакт / импорт

- `git fetch --prune origin` rc 0 (после ремонта прав, §7). Локальной ветки не было → `checkout -b release/mod-acl-w3-503-2.58.223 --track origin/...`, rc 0.
- `HEAD=40fe603f0aac853af99656bac1934ec5f3d160f9`; branch `release/mod-acl-w3-503-2.58.223`; tracked dirty 0; `APP_VERSION=2.58.223`.
- `git diff --stat 9138f2ee HEAD -- . ':(exclude)plans'` → **пусто** (docs-only tip не меняет продукт/тесты/тулы).
- Продуктовая дельта `26b8880c..HEAD` ровно: `config/settings.py` 1/1, `web/app.js` **16/7**, `web/index.html` **14/3**; `services`, `handlers`, `web/api`, `database.py`, `migrations` — **0 файлов**.
- `UNREADABLE_AS_ADMINBOT_COUNT=0`; `IMPORT_OK 2.58.223`, import rc 0.

## 4. Manifest before restart

Записан штатным `tools/release_manifest.py --effect deploy --deployer devops-258223` в **07:44:04.188197Z**, до рестарта:

```json
{"deployed_at": "2026-11-20T07:44:04.188197Z", "deployed_sha": "40fe603f0aac853af99656bac1934ec5f3d160f9", "deployer": "devops-258223", "dirty_tracked": false, "effect": "deploy", "previous_sha": "26b8880c64283457434fdbec58f65e0dd3eafd25", "previous_version": "2.58.222", "release_branch": "release/mod-acl-w3-503-2.58.223", "schema": 1, "version": "2.58.223"}
```

Проверка полей: sha/version/branch/previous совпали с авторизованным релизом. Manifest после деплоя не перезаписывался (dry-run в конце только печатает; файл на 07:53:20Z тот же).

## 5. Restart / health / schema / identity

| Проверка | Факт |
|---|---|
| `systemctl restart admin_bot` | rc 0, `restart_utc=2026-11-20T07:44:04Z` |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.223"}` |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.223"}` (с машины оператора) |
| unit | `active/running`, `NRestarts=0`, MainPID 2608588, `ActiveEnterTimestamp=2026-11-20 07:44:09 UTC` |
| schema | startup `[database] migrations: complete | user_version=48`; post `user_version=48`, 130 таблиц, `quick_check=ok`; DDL 0 |
| identity | `code=verified_deployed`; `deployed=checkout=40fe603f…`; `dirty=false`; `previous=26b8880c…/2.58.222`; `runtime=manifest=2.58.223`, `consistent=true`; `process_started_at=07:44:09Z` > `deployed_at=07:44:04.188Z`; upstream ref `origin/release/mod-acl-w3-503-2.58.223` = `40fe603f…`; `artifact.release_branch=release/mod-acl-w3-503-2.58.223`; `artifact.schema_version=null` (поле в manifest отсутствует — честно) |
| checkout после | `HEAD=40fe603f…`, branch тот же, dirty 0 |

## 6. Сохранность настроек, профилей, промптов, ключа, 180/360

Pre/post снято read-only транзакцией PostgreSQL (`BEGIN READ ONLY`) и сравнено по stable-projection sha256:

| Объект | Pre | Post | Итог |
|---|---|---|---|
| `bot_settings` | 548; max_updated_at `2026-11-18 07:40:08.346848Z`; sha `2fdb96e5…` | то же | UNCHANGED |
| `keys.*` | 18 строк; `keys.random_quantum_api_key` len 42, sha12 `dc04700393dc` | то же | PRESERVED |
| `chat_profiles` (включая per-chat `chat_params`) | 3; sha `c3e3bbc4…` | то же | UNCHANGED |
| `prompt_revisions` | 192; sha `d6b3bf97…`; max_created_at `2026-11-17T10:20:58.239941Z` | то же | UNCHANGED |
| `prompt_activations` | 190; max id 2946; sha `df915398…` | то же | UNCHANGED |
| `bot_roles` / `bot_admins` / `chat_admins` | 4 / 3 / 1; sha `4402f4fd…` / `e1d8b546…` / `4320fd3b…` | то же | UNCHANGED |
| `models.llm_timeout` / `models.llm_total_budget` | `180.0` / `360.0` | то же | UNCHANGED |

`PG_COMPARE=unchanged` по всем перечисленным объектам.

## 7. Ремонт production-репозитория (реальные отказы, не релизный код)

Деплой не начинался (checkout/restart) до устранения; сервис всё время работал на прежнем процессе.

1. **Pack без read для service user.** `pack-a9825ef3….pack` (938 193 771 B) был `0640 root:root` — `adminbot` не мог читать delta-base, `git fetch` падал `pack has 2 unresolved deltas` / `Could not read f68e7631…`. Исправлено `chmod a+r` на pack/idx/rev (остальные pack уже были world-readable).
2. **Root-owned git metadata.** `.git/index`, `.git/packed-refs`, часть `.git/refs/**` и каталоги `plans/**` принадлежали root: fetch/checkout получали `Permission denied`. Выполнено `chown -R adminbot:adminbot .git` и нормализация владельца tracked-дерева (`config web tests tools plans services handlers docs`), без изменения содержимого файлов.
3. **Stale temp pack** `tmp_pack_qpdXyj` от неудачного fetch удалён (`git fsck` до этого: только `garbage found`, `fsck_rc=0`).
4. **Частичный checkout.** Одна попытка обновила 2 файла и прервалась на создании каталога: `config/settings.py` и `plans/docs/param-registry-round1025.meta.md` стали 2.58.223 при HEAD `26b8880c`. Оба файла восстановлены из HEAD **только после** проверки, что их worktree-байты байт-идентичны целевому коммиту (`git diff 40fe603f -- <file>` пусто); других tracked-изменений не было. Процесс не перезапускался до корректного checkout (`PID 2523325`, health 2.58.222 сохранялись).

Эти действия — ремонт окружения/прав и восстановление собственного прерванного checkout; продуктовые файлы вне авторизованного релиза не менялись.

## 8. Journal

Окно `2026-11-20T07:44:04Z → 07:53:20Z`: 996 строк.

| Метрика | Факт |
|---|---|
| `Traceback (most recent call last)` | **0** |
| `ERROR`/`CRITICAL` всего | **2** |
| Из них `services.anticliche_worker` | 2 (07:49:13Z: `step=fetch status=error reason=sources_unavailable`, `step=refresh status=fetch_error reason=wikipedia`) |
| Прочие ERROR/CRITICAL | 0 |
| `[api-status]` 403 / 503 | 0 / 0 |
| `[tma-auth] valid=True` | 0; единственная запись — мой Browser Use probe 07:53:00Z `valid=False missing init data` |

Классификация 2 ERROR: это повторяющийся внешний дефект источника, не связанный с релизом — за 24 ч 10 таких же строк, в т.ч. 02:35:10Z (PID 2499726, предыдущий процесс) и 04:27:24Z (PID 2523325, 2.58.222); в 2.58.218 evidence зафиксирован тот же класс. Продуктовая дельта 2.58.223 не содержит `services` (0 файлов). Поэтому «0 ERROR» не заявляется: зафиксировано 2 внешних ERROR, 0 Traceback, 0 прочих ошибок; rollback по ним не выполнялся.

## 9. Postdeploy W3/F-1 acceptance (served/deployed bytes)

### 9.1 Отдаваемые байты = checkout релиза

| Ресурс | Checkout (файл) | Отдано приложением (loopback и public) | Вывод |
|---|---|---|---|
| `web/app.js` | sha256 `108f440f245a46d0a8dee0e4fc58947d47a563c5769af55fa027744bef5f32ea`, 2 462 378 B | тот же sha256, 2 462 378 B | **байт-идентично** |
| `web/index.html` | blob sha256 `c3ceb1b5f619ee25c8a19eea0a1ccf2d28534e956a79bc6058836d5a9b610418`, 1 431 839 B; подстановка `__APP_VERSION__ → 2.58.223` даёт `22b39a62aa2b5d2262c08ae952170f78367423c8244a767e23e2ef6e78fcd4aa`, 1 431 713 B | ровно `22b39a62…`, 1 431 713 B | подстановка воспроизведена байт-в-байт |

Public-проверка выполнена с машины оператора по `https://admin-bot.duckdns.org/web/app.js|index.html` (`Accept-Encoding: identity`).

### 9.2 E2E на этих байтах — PASS

`tools/ui_mod_acl_m4_catalog_e2e.py` (release worktree `40fe603f`, served-байты подтверждены §9.1), Playwright/Chromium, 5 viewports 1440/1280/768/390/320:

**`M4A-CATALOG-E2E OK | failures=0`**, rc 0. Полный отчёт — `deploy-2.58.223-m4a.json`.

| Причина | `state` | Текст | Итог |
|---|---|---|---|
| 0 событий | `empty` | `Записей пока нет.` | PASS |
| 403 | `denied` | `Журнал недоступен: нет доступа (403).` | PASS |
| 503 | `unavailable` | `Журнал временно недоступен (503). Повторите попытку.` — содержит 503, **не** содержит «выключена» | PASS |
| disabled / `available:false` | `off` | `Журнал недоступен: функция выключена.` — **без** 503 | PASS |
| stale 409 | `stale(409-banner)` (`data-workspace-conflict`) | `Настройка изменилась в другом окне…` + diff-выбор | PASS |

Дополнительно: deep link `#/modules/sleep/history` при 503 **остаётся** на `#/modules/sleep/history`, `panel=true`, `panelState="unavailable"`, retry-контрол доступен (`refreshDisabled=false`); pending-память вкладок сохранена (`w2b_loading={seen:true, held:true}`); 403 не превращается в 0 событий.

### 9.3 Browser Use (реальная страница)

Реальный Chrome (CDP), реальный URL `https://admin-bot.duckdns.org/web/#/modules/sleep/history`, desktop 1440×900 и 390×844:

- оба размера: баннер `Миниапп открыт без Telegram-контекста — откройте админку через кнопку меню в боте` + «Попробовать снова»; `GET /api/config` → **401**; элемента `[data-module-history-state]` нет (журнал не открывается без сессии); overflow нет (`scrollWidth==innerWidth` 390/1440).
- Легитимного аутентифицированного канала нет: после рестарта `[tma-auth] valid=True` = **0**; initData не фабриковался. Поэтому live-матрица 403/503/stale/disabled на реальной TMA-сессии **не наблюдалась**; это ограничение канала, а не pass. Матрица причин доказана e2e на served-байтах (§9.2).
- `MAC-S2-84` (реальный non-editor / `can_read=false`) остаётся **RFL**: в данных нет строк с `can_read=false`, живой non-editor сессии нет; подделка initData запрещена.

## 10. Диск / retention / временные файлы

| Шаг | Факт |
|---|---|
| `disk audit` до cleanup | deploy_backup 3 (258223/258222/258221) 12.9 GiB; db_backup 1 (4.0 GiB); total 16.9 GiB |
| `disk cleanup --apply` | `deleted=1 bytes_freed=4 592 140 288 (4.3 GiB) skipped=0 errors=0` — удалён `predeploy-258221-…` (keep=2) |
| Пул после | `predeploy-258223-…` (4 626 583 552 B) + `predeploy-258222-…` (4 603 056 128 B); daily `local_database_20261120.db` не тронут |
| Свободно после | 64 269 193 216 B (60G, 36% занято; 34G used) |
| `/tmp/*258223*` | 0; временные `deploy258223_*`, `journal258223*` удалены trap-очисткой |
| Фоновые процессы | 0 (`release_manifest|git fetch|git checkout`), никаких `nohup`/поллеров |

## 11. Rollback

Не использован. Цель `26b8880c` доступна локально (branch `release/mod-acl-w2c-2.58.222`, object читается). Схема 48/DDL 0 на обеих сторонах, данные/настройки не мигрировали. Процедура при необходимости:

```bash
cd /var/www/admin_bot
git checkout release/mod-acl-w2c-2.58.222          # 26b8880c
venv/bin/python tools/release_manifest.py --effect rollback --deployer devops-258223-rb
systemctl restart admin_bot
curl -s localhost:8000/healthz                     # 2.58.222
```

## 12. SSH / процедурные отклонения

- SSH-логинов: **10** последовательных (recon 07:03; 4 попытки deploy 07:09/07:19/07:26/07:32; успешный deploy 07:38; final 07:53; journal-классификация 07:55; плюс read-only диагностика репозитория 07:17 и 24h-классификация). Причина превышения «1 recon + 1 main» — реальные отказы fetch/checkout (права pack/refs и частичный checkout), каждый лечился отдельным коротким прогоном.
- Все логины по ключу, последовательные, без параллельных сессий, без failed auth и без ретраев после ошибки аутентификации; fail2ban не срабатывал. Значения доступов не печатались.
- Иных отклонений нет; продуктовые файлы и настройки вне авторизованного релиза не изменялись.

## 13. Остаточные ограничения

- `MAC-S10-16` получает deployed-byte доказательство (§9.2), но **VERIFIED** выставляет Reviewer/PM, не DevOps.
- Живая TMA-матрица 403/503/stale/disabled и `MAC-S2-84` — RFL по недоступности легитимной сессии (§9.3), не выдаются за pass.
- 2 внешних `anticliche` ERROR в post-окне зафиксированы честно (§8); к релизу не относятся, rollback не требовали.
