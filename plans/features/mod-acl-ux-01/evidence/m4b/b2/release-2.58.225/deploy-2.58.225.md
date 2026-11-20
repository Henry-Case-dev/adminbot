# Deploy 2.58.225 — MOD-ACL-UX-01 M4B B2 (observer KPI/decisions + compact last call)

- Исполнитель: DevOps (subagent). Хост `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`.
- Деплой завершён: **21.11.2026 03:18 +12:00 (20.11.2026 15:18 UTC)**; evidence собран 03:32 +12:00.
- Итог: **DEPLOY OK**, identity **`verified_deployed`**. VERIFIED не заявляется — это решение Reviewer/PM.
- Машиночитаемо: `deploy-2.58.225.json`; served-byte e2e — `test-output/deploy-2.58.225-b2-served-e2e.json` (92) и `deploy-2.58.225-b1-served-e2e.json` (138).

Прогресс доказательств: `[####################] 100%` (деплой, health/identity/schema/settings/served bytes/B2+B1 e2e/диск);
live-TMA матрица `[####................] 20%` (честно заблокирована авторизацией, см. §11).

## 1. Идентичность релиза

| Поле | Значение |
|---|---|
| Ветка | `release/mod-acl-m4b2-2.58.225` |
| Задеплоен tip | **`1b7d43333b5be8fcbceff2fc82ff8436e5947e9d`** (docs/evidence) |
| Content/bump | `75b92f31d17c11ff111708b19564cb9fef978f8f` |
| Product candidate | `db92c73ce122ee09a461696ba4d0a8c69b07cbb6` |
| База/rollback | `275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa` (2.58.224) |
| Версия / схема / DDL | 2.58.225 / 48 / 0 |
| Delta review | `delta-review-r1.md` sha256 `2824372f966fe4205670970c4681d322e77200ee80f08dcaae45d377a621a599`, **APPROVED_FOR_DEPLOY** для exact `1b7d43333` |

`origin/release/mod-acl-m4b2-2.58.225` до и после деплоя = `1b7d43333…` (сверено перед checkout и повторно после рестарта).

## 2. Pre-state (до checkout)

HEAD `275a1b7c…` / `release/mod-acl-m4b1-2.58.224`, tracked/untracked dirty 0, `APP_VERSION=2.58.224`,
unit `active/running`, `NRestarts=0`, MainPID 2661360, `/healthz` 200 `2.58.224`,
manifest `deployed_sha=275a1b7c`, previous `40fe603f/2.58.223`.
DB `local_database.db` 4 721 729 536 B + WAL 12 384 752 B, `user_version=48`, 130 таблиц, `schema_migrations` 37 строк (max 48).
Свободно 64 104 796 160 B (59.7 GiB) — достаточно для копии 4.72 GB. Guard: неожиданный pre-HEAD → abort (не сработал).

## 3. Backup

| Параметр | Значение |
|---|---|
| Файл | `backups/predeploy-258225-20261120T151434Z.db` |
| Размер | 4 721 844 224 B |
| sha256 | `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7` |
| integrity / quick_check | `ok` / `ok` |
| user_version / таблиц | 48 / 130 |
| Метод | `sqlite3.Connection.backup`, источник `mode=ro`; создан до checkout (15:14:45Z, 11 s) |

Копия создана один раз. После деплоя выполнен штатный retention: удалён `predeploy-258223` (4 626 616 320 B),
оставлены `predeploy-258225` (pre-deploy 2.58.225) и `predeploy-258224` (**rollback-копия для 275a1b7c**).

## 4. Checkout и манифест

- `git fetch --prune origin` rc 0; появилась `origin/release/mod-acl-m4b2-2.58.225` = `1b7d43333…`.
- `git checkout -B release/mod-acl-m4b2-2.58.225 1b7d43333…` rc 0; HEAD `1b7d43333`, ветка совпадает, tracked dirty 0, `APP_VERSION=2.58.225`.
- `py_compile bot.py manage.py config/settings.py web/api/analytics.py web/api/memory_overview.py` → `COMPILE_OK`.
- Diffstat base→HEAD ровно как в assembly: `config/settings.py` 1/1, `web/api/analytics.py` 39/1,
  `web/api/memory_overview.py` 38/0, `web/app.js` 262/78, `web/index.html` 249/107, `web/static/app.css` 32/15;
  `services handlers database.py migrations prompts` — **0 файлов**.
- Манифест записан **до** рестарта, `2026-11-20T15:18:41.932780Z`:
  `deployed_sha=1b7d43333…`, `version=2.58.225`, `previous_sha=275a1b7c…`, `previous_version=2.58.224`,
  `release_branch=release/mod-acl-m4b2-2.58.225`, `dirty_tracked=false`, `effect=deploy`.
  Требование deploy-conditions delta review выполнено: манифест фиксирует фактический checkout `1b7d43333`.

## 5. Рестарт, health, схема, identity

| Проверка | Результат |
|---|---|
| `systemctl restart admin_bot` | rc 0, 15:18:41Z; `active/running`, `NRestarts=0`, MainPID **2703648**, ExecMain/ActiveEnter **15:18:44Z** |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.225"}` (поднялся через 8 s, повтор через 8 s — 200) |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.225"}` (с Windows по HTTPS) |
| Схема | `user_version=48`, 130 таблиц, `schema_migrations` max 48 / 37 строк; **sha256 строк pre==post** `76ec3637…`; startup `pending=[]`, `migrations: complete / user_version=48 / total 0.0s` → **DDL 0**; `quick_check=ok` |
| Identity | `code=verified_deployed`; `deployed=checkout=1b7d43333…`; `dirty=false`; `previous=275a1b7c…/2.58.224`; `runtime=manifest=2.58.225`, `consistent=true`; `process_start=15:18:44Z` > `deployed_at=15:18:41.932Z`; upstream `refs/remotes/origin/release/mod-acl-m4b2-2.58.225` = `1b7d43333…` |
| Checkout после | HEAD `1b7d43333…`, ветка та же, tracked dirty 0 |

## 6. Сохранность настроек/профилей/промптов/ключей

PostgreSQL read-only (`BEGIN READ ONLY`), полные стабильные проекции строк (md5 по `x::text`), pre (2.58.224) vs post (2.58.225) — **все идентичны**:

| Объект | Значение | Итог |
|---|---|---|
| `bot_settings` | 548 строк, md5 `ecb33edc…`, max_updated_at `2026-11-18 07:40:08.346848Z` | UNCHANGED |
| `keys.*` | 18 ключей; `keys.random_quantum_api_key` len 40, sha12 `ccc30b640bbc` | PRESERVED |
| `models.llm_timeout` / `models.llm_total_budget` | `180.0` / `360.0` | UNCHANGED |
| `chat_profiles` (per-chat overrides) | 3, md5 `1f5040a0…` | UNCHANGED |
| `prompt_revisions` | 192, md5 `dc543aba…`, max_created_at `2026-11-17T10:20:58.239941Z` | UNCHANGED |
| `prompt_activations` | 190, md5 `295998ac…` | UNCHANGED |
| `bot_roles` / `bot_admins` / `chat_admins` | 4 / 3 / 1 (md5 совпали) | UNCHANGED |

`.env` не изменялся: mtime `2026-11-07 00:54:08Z`, sha256 `a490fc0c…`. `PG_COMPARE=unchanged`; релиз не добавляет флагов/настроек/DDL.

## 7. Served bytes = checkout

| Файл | Checkout | Отдаётся (public HTTPS) | Итог |
|---|---|---|---|
| `web/app.js` | `f64f7c29…`, 2 482 235 B | `f64f7c29…`, 2 482 235 B | **идентично** |
| `web/static/app.css` | `48407b92…`, 510 022 B | `48407b92…`, 510 022 B | **идентично** |
| `web/index.html` | `c36720b1…`, 1 441 344 B (18× `__APP_VERSION__`) | `2a81c59b…`, 1 441 218 B | равно checkout с подстановкой `2.58.225`: 18 вхождений, len 1 441 218 (=−126), **байтовое равенство** проверено |

## 8. Журнал (attribution, не «ноль»)

- Окно рестарта 15:18:41→15:22Z: 399 строк, **0 CRITICAL**, 2 Traceback + 2 ERROR — **все от старого процесса 2661360**
  в момент SIGTERM (15:18:42): `asyncio.exceptions.CancelledError` в `SummarySchedulerService._tick` и
  `NostalgiaWorker._tick` (отмена планировщика при graceful shutdown; shutdown завершился штатно
  `[shutdown] bye | elapsed_ms=1002`). Дельта релиза в `services/` = 0, к данным/DDL отношения нет.
- Новый процесс 2703648 (с 15:18:44Z, окно до 15:31Z): 677 строк, **0 CRITICAL, 0 Traceback**, 2 ERROR, 13 WARNING.
  Оба ERROR — внешний `anticliche` fetch (`sources_unavailable`, `wikipedia`) в неизменённом backend.
- База 24h Traceback: **192 до деплоя и 192 после** — новых traceback-паттернов релиз не добавил.

## 9. B2 postdeploy acceptance на served bytes

Стенд: checkout `1b7d43333` в отдельном throwaway-worktree, где `web/app.js`, `web/index.html`, `web/static/app.css`
заменены на **скачанные с прода served-байты** (sha равны checkout, §7); остальные static/vendor — того же checkout.

| Инструмент | Результат |
|---|---|
| `tools/ui_mod_acl_m4b2_status_e2e.py` (B2) | **`M4B-B2-STATUS-E2E-OK` — 92 checks / 0 failures**, 6 viewport (1920/1440/1280/768/390/320) |
| `tools/ui_mod_acl_m4b_status_e2e.py` (B1 regression) | **`M4B-STATUS-E2E-OK` — 138 checks / 0 failures** |
| `tools/ui_asap8_v63_w3_status_e2e.py` (W3) | **`W3-STATUS-E2E-OK`**; observer_kpis/no_funnel/observed 420/domains_explain/entities true, `console_errors=[]` |

Покрытие B2 (имена проверок из отчёта): `six_kpis`, `no_funnel`, `two_entities`, `top_reasons`, `recent_decisions`,
`no_conversion_note`, `domains_explain`, `exec_state_ok`, `no_h_overflow`, `health_observed` на всех 6 viewport;
`reason_click_shows_code`, `check_mock_note`, `check_no_publication`;
`data_latency/error/cost_known/cost_unknown/tokens/model/scope_global/correlation_id/trace_gap_honest`;
`empty_*` (checked_at/reason/compact/not_stretched/no_zero_zero); `fail_*` (503); `image_state_ok/named_separately/cost_visible`;
`scope_chat_named/active_intents`; независимые высоты (`empty_not_stretched`). Отчёты — в `test-output/`.

## 10. Read-only live API/data checks (D1/D3)

| Проверка | Результат |
|---|---|
| `GET /api/analytics/usage/latest` (anonymous, local) | **401** `{"detail":"missing init data"}` — auth-gate `requires_global_admin` на месте |
| `GET /api/memory/intel-funnels` (anonymous, local) | **401** `{"detail":"missing init data"}` — global-admin gate на месте |
| D1, deployed `_SELECT_STEPS_SQL` + `_step_row` на реальных строках PG (read-only) | последний correlation: 1 шаг, `latency_ms=None` (старая строка без plan_meta) — **не 0**; поля `l1_failure_mode`/`l1_finish_reason` присутствуют (пусто) |
| D1, окно 300 последних `llm_usage_events` | 280 без `plan_meta`, 20 с `latency_ms`, **0** «meta без latency» |
| D1, deployed `_opt_float` (дискриминация) | missing/empty/malformed → `None`; `'123.5'` → `123.5`; `'0'` → `0.0` (реальный ноль сохраняется) |
| D3, deployed `_initiative_domains` на реальных durable-счётчиках/`mca_events` (read-only) | `same_cohort=false`, `explain` 381 симв.; `observed=206589`, `opportunities=270`, `intents_created=0`, `sent=164`; события 24ч scan 1936 / opportunity 1; 7д scan 10950 / opportunity 29 / decided 5 / **sent 0** |

Честная оговорка: аутентифицированного HTTP-ответа этих endpoint'ов нет (нет TMA-сессии, `initData` не подделывался).
Проверено: (а) реальный auth-gate 401; (б) **фактический код деплоя** на **реальных production-данных** (D1 nullable, D3 explain).
Комбинация «0 активных намерений vs N публикаций» вживую сейчас не наблюдаема: `initiative_sent` за 7д = 0,
durable `sent` = 164 — блок и объяснение присутствуют с реальными числами, форма «N публикаций > 0» не фабриковалась.

## 11. Browser Use (реальный Chrome) — реальная страница

`https://admin-bot.duckdns.org/web/#/` (CDP, без Telegram-контекста), 1440×900 и 390×844:

- `window.Telegram.WebApp` есть, `initData` длина **0**; `/api/config` → **401** (`missing init data`).
- Показан честный гейт: «Миниапп открыт без Telegram-контекста — откройте админку через кнопку меню в боте»;
  `[data-intel-widget]` отсутствует → статус-виджет и B2-матрица на живой странице не наблюдаемы.
- Overflow нет: 1440→1440, 390→390. Скриншоты — только во временном каталоге DevOps, в репозиторий не добавлены.
- Живой TMA нет: **легитимной сессии нет, initData не подделывался**; live-строки остаются RFL/not verified.

## 12. Live-матрица (честный статус)

| ID | Статус |
|---|---|
| MAC-S6-306 (health version/checked-at) | покрыто served-byte e2e (`health_observed`); живая страница за 401 |
| MAC-S6-331/332 (6 KPI, без псевдо-воронки) | покрыто served-byte e2e (`six_kpis`, `no_funnel`); live — 401 |
| MAC-S6-333/334/335/336 | покрыто e2e (`two_entities`, `top_reasons`, `recent_decisions`, `check_mock_note`) |
| MAC-S6-344 / S15-01 / S0-11 | пустой/unknown — покрыто e2e (`empty_*`) |
| MAC-S6-345 / MAC-AC-15 | остаются **partial** (нет полной trace-страницы); блок last-call покрыт e2e |
| MAC-S6-346 (image-only) | детерминированный стенд в e2e; **естественное событие — RFL**, не фабриковалось |
| MAC-S6-347 | независимые высоты — покрыто e2e (`empty_not_stretched`) |
| Реальный 503/пустой чат | RFL |

## 13. Диск / retention / процессы

- `disk audit` (post): deploy_backup 3 → 14 026 498 048 B; db_backup 1 (4.0 GiB); total 17.1 GiB.
- `disk cleanup` (dry) 1 кандидат → `--apply`: `deleted=1 bytes_freed=4 626 616 320`, `errors=0`
  (`predeploy-258223` по `deploy_keep_newest_2`); остались `predeploy-258225` + `predeploy-258224` (rollback).
- Свободно после: 64 009 154 560 B (59.6 GiB, 37% used).
- `/tmp/_*` — 0; агентских процессов (`release_manifest|git fetch|checkout`) — 0; временных копий БД не осталось.

## 14. Rollback

- Не использован. Цель `275a1b7c…` (2.58.224) доступна: commit в объектной базе (`git cat-file -t` → commit),
  ветка `release/mod-acl-m4b1-2.58.224`, pre-deploy backup `predeploy-258224` и `predeploy-258225` на месте,
  схема 48/DDL 0, данные/настройки совместимы.
- Команды: `git reset --hard 275a1b7c` → `python tools/release_manifest.py --effect rollback` → restart → health 200 `2.58.224`.

## 15. SSH / fail2ban

- 5 последовательных коннектов, без параллельных и без фоновых поллеров: recon (15:12Z), deploy-сессия (15:14–15:22Z),
  verify (15:26Z), verify2 (15:30:35Z), verify3 (15:30:53Z). Одна пара коннектов (verify2→verify3) — ~16 s,
  это отклонение от «~1/мин»; auth-fail не было, `failed_auth=0`, fail2ban не срабатывал, SSH не блокировался.
- Логины — только из `deploy_commands.txt` (значения в evidence не попадают).

## 16. Ограничения

1. Живой TMA нет: `/api/config` 401, `initData`=0; подделка initData не допускалась → live-матрица не наблюдалась.
2. Served-byte e2e использует синтетический API-стенд, не production-данные.
3. `node` на прод-хосте отсутствует; JS-синтаксис подтверждён байтовым равенством served `app.js` = checkout и e2e-прогоном.
4. 2 Traceback в окне рестарта — `CancelledError` старого процесса при graceful shutdown (неизменённый код); новый процесс даёт 0 traceback.
5. NB-3/NB-4/NB-5/NB-6/BL-1 остаются open nonblocking; OBS-320-HEALTH-WRAP и OBS-EMPTY-TOP-CARD — backlog only.
6. `artifact.schema_version` в manifest не пишется (фактическая схема проверена отдельно: 48/130).

## 17. Артефакты

- `deploy-2.58.225.md` (этот файл), `deploy-2.58.225.json` (машиночитаемый свод).
- `test-output/deploy-2.58.225-b2-served-e2e.json` (92/0), `test-output/deploy-2.58.225-b1-served-e2e.json` (138/0).
- Скриншоты e2e и Browser Use — только во временном каталоге DevOps, в репозиторий не добавлены; throwaway-worktree удалён.
