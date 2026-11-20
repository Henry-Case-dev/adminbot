# Deploy 2.58.224 — MOD-ACL-UX-01 M4B B1 (Статус: пять лент + person-centric досье)

- Исполнитель: DevOps (subagent). Хост `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`.
- Деплой завершён: **20.11.2026 23:56 +12:00 (11:56 UTC)**; evidence собран 21.11.2026 00:09 +12:00.
- Итог: **DEPLOY OK**, identity **`verified_deployed`**. VERIFIED не заявляется — это решение Reviewer/PM.
- Машиночитаемо: `deploy-2.58.224.json`; постдеплойный e2e — `test-output/deploy-2.58.224-postdeploy-e2e.json`.

Прогресс доказательств: `[####################] 100%` (деплой + health/identity/schema + served bytes + B1 e2e + disk);
live-TMA матрица `[####................] 20%` (честно заблокирована авторизацией, см. §11).

## 1. Идентичность релиза

| Поле | Значение |
|---|---|
| Ветка | `release/mod-acl-m4b1-2.58.224` |
| Задеплоен tip | **`275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa`** (docs/evidence) |
| Content/bump | `57e123db7c6c2a34d1fb873fe2cb595878bd2566` |
| Product candidate | `5f8026b2fb9a1509c09df834b2154d8c3c71d393` |
| База/rollback | `40fe603f0aac853af99656bac1934ec5f3d160f9` (2.58.223) |
| Версия / схема / DDL | 2.58.224 / 48 / 0 |
| Delta review | `delta-review-r1.md` sha256 `aa8f7b9c…`, **APPROVED_FOR_DEPLOY** для exact `275a1b7c` |

`origin/release/mod-acl-m4b1-2.58.224` до деплоя = `275a1b7c…` (сверено до checkout).

## 2. Pre-state (до checkout)

HEAD `40fe603f…` / `release/mod-acl-w3-503-2.58.223`, tracked/untracked dirty 0, `APP_VERSION=2.58.223`,
unit `active/running`, `NRestarts=0`, MainPID 2608588, `/healthz` 200 `2.58.223`,
manifest `deployed_sha=40fe603f`, previous `26b8880c/2.58.222`.
DB `local_database.db` 4 677 713 920 B + WAL 14 106 912 B, `user_version=48`, 130 таблиц.
Свободно 64 291 446 784 B (59.9 GiB) — достаточно для копии 4.68 GB.

## 3. Попытки деплоя (честно: два внутренних отката)

| # | Время (UTC) | Итог | Причина |
|---|---|---|---|
| 1 | 11:43 | ABORTED → rollback | Guard DevOps вызвал `import app`; entry-модуль проекта — `bot.py`. `ModuleNotFoundError`, продукт ни при чём. Откат до манифеста/рестарта. |
| 2 | 11:50 | HEALTHY → rollback | Health 2.58.224, served bytes и схема были верны, но guard дал false-negative: systemd-таймштамп с пробелами передан одним argv-токеном (`local_unverified/no_process_start`), а счётчик `schema_migrations` ожидался 48, тогда как в проде 37 применённых строк (max=48, `pending=[]`). |
| 3 | 11:56 | **OK** | Исправленные проверки, тот же exact checkout, тот же backup. |

Оба внутренних отката оставили прод здоровым: HTTP 200 `2.58.223`, HEAD `40fe603f`, rollback-manifest.
Продуктовый код не менялся, DDL не выполнялся, данные не затрагивались.

## 4. Backup

| Параметр | Значение |
|---|---|
| Файл | `backups/predeploy-258224-20261120T113840Z.db` |
| Размер | 4 678 070 272 B |
| sha256 | `04833ebafa0362570effbde69ac073d3b0e2d5caed8d9ada76ba1079fb4fcd89` |
| integrity / quick_check | `ok` / `ok` |
| user_version / таблиц | 48 / 130 |
| Метод | `sqlite3.Connection.backup`, источник `mode=ro`; создан до первого checkout |

Копия создана один раз и **переиспользована** после проверки sha256+integrity+quick перед попытками 2 и 3:
схема/DDL между попытками не менялись. Дубликата 258224 не создавалось (иначе retention keep=2 вытеснил бы
реальную rollback-копию 258223).

## 5. Checkout и манифест

- `git fetch --prune origin` rc 0; `git checkout -B release/mod-acl-m4b1-2.58.224 origin/…` rc 0.
- HEAD `275a1b7c…`, ветка совпадает, tracked dirty 0, untracked 0, `APP_VERSION=2.58.224`.
- `py_compile bot.py manage.py config/settings.py` → `COMPILE_OK` (node на хосте отсутствует; `node --check` served `app.js` выполнен локально, rc 0).
- Diff base→HEAD: `config/settings.py` 2 строки, `web/app.js` 351, `web/index.html` 139, `web/static/app.css` 173; backend/API/DDL/prompts/storage — **0 файлов**.
- Манифест записан **до** рестарта, `2026-11-20T11:56:25.736687Z`:
  `deployed_sha=275a1b7c…`, `version=2.58.224`, `previous_sha=40fe603f…`, `previous_version=2.58.223`,
  `release_branch=release/mod-acl-m4b1-2.58.224`, `dirty_tracked=false`, `effect=deploy`.

## 6. Рестарт, health, схема, identity

| Проверка | Результат |
|---|---|
| `systemctl restart admin_bot` | rc 0, 11:56:27Z; `active/running`, `NRestarts=0`, MainPID **2661360**, ActiveEnter **11:56:38Z** |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.224"}` |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.224"}` (с сервера и повторно с Windows) |
| Схема | `user_version=48`, 130 таблиц, `schema_migrations` max 48, 37 строк; **sha256 строк pre==post** `ccd19e0d…`; startup `pending=[]` → DDL 0; `quick_check=ok` |
| Identity | `code=verified_deployed`; `deployed=checkout=275a1b7c…`; `dirty=false`; `previous=40fe603f…/2.58.223`; `runtime=manifest=2.58.224`, `consistent=true`; `process_started_at=11:56:38Z` > `deployed_at=11:56:25.736Z`; upstream `refs/remotes/origin/release/mod-acl-m4b1-2.58.224` = `275a1b7c…`; `artifact.schema_version=null` (поле в manifest отсутствует — исторически) |
| Checkout после | HEAD `275a1b7c…`, ветка та же, tracked dirty 0 |

## 7. Сохранность настроек/профилей/промптов/ключей

PostgreSQL read-only (`BEGIN READ ONLY`), полные стабильные проекции строк, pre (2.58.223) vs post (2.58.224):

| Объект | Значение | Итог |
|---|---|---|
| `bot_settings` | 548 строк, sha `cfabe264…`, max_updated_at `2026-11-18 07:40:08.346848Z` | UNCHANGED |
| `keys.*` | 18 ключей; `keys.random_quantum_api_key` len 40, sha12 `ccc30b640bbc` | PRESERVED |
| `models.llm_timeout` / `models.llm_total_budget` | `180.0` / `360.0` | UNCHANGED |
| `chat_profiles` (per-chat overrides) | 3, sha `1833aee8…` | UNCHANGED |
| `prompt_revisions` | 192, max_created_at `2026-11-17T10:20:58.239941Z`, sha `cb1e3bd6…` | UNCHANGED |
| `prompt_activations` | 190, sha `f2347351…` | UNCHANGED |
| `bot_roles` / `bot_admins` / `chat_admins` | 4 / 3 / 1 | UNCHANGED |

`PG_COMPARE=unchanged`; release не добавляет флагов/настроек/эндпоинтов/DDL.

## 8. Served bytes = checkout

| Файл | Checkout | Отдаётся (local и public) | Итог |
|---|---|---|---|
| `web/app.js` | `88d3dd2a…`, 2 472 377 B | `88d3dd2a…`, 2 472 377 B | идентично |
| `web/static/app.css` | `5f2079e5…`, 509 131 B | `5f2079e5…`, 509 131 B | идентично |
| `web/index.html` | `b4c71f83…`, 1 431 270 B (18× `__APP_VERSION__`) | `dbc38cb4…`, 1 431 144 B | равно checkout с подстановкой `2.58.224` (18 вхождений) |

Скачивание с `https://admin-bot.duckdns.org` с машины DevOps дало те же sha256; выборочно сверены
`/static/telegram-init.js` и `/static/status-analytics.js` — идентичны checkout (релиз их не менял).

## 9. Журнал — отклонение от «0 CRITICAL/Traceback» и его атрибуция

- Окно рестарта (11:56:27 → завершение проверок 11:57Z): 302 строки, **0 CRITICAL**, 3 Traceback, 1 ERROR.
- Все 4 строки — **старый процесс 2660062** в момент SIGTERM (11:56:37Z, до старта нового):
  `sqlite3.ProgrammingError: Cannot operate on a closed database` в `services.database` rollback,
  `op=task_jobs_finish` (гонка shutdown: пул закрыт раньше завершения джобы). В 24h — 1 случай, только этот PID.
- Новый процесс 2661360 (с 11:56:38Z, повторная проверка 12:05Z): **0 CRITICAL**, 2 Traceback — транспорт
  embedding к провайдеру (`LLMServerError`/`status=503`) в `embedding_control_plane.py` + `llm_client.py`;
  4 ERROR-строки: 2 события `incident_opened` (vision.media, asap8b01), 2 внешних `anticliche` fetch
  (`sources_unavailable`, `wikipedia`).
- База в 24h: 181 Traceback до деплоя (11:38Z) → 187 после (12:05Z) — повторяющийся внешний/фоновый паттерн
  в неизменённом backend (дельта релиза в `services/` = 0). Stuck-джоб не осталось:
  в `task_jobs` нет строк `running` (completed 48818, failed 1014 и т.д.).
- Классификация: **не связано с 2.58.224**; зафиксировано честно, не выдаётся за ноль.

## 10. B1 postdeploy acceptance на served bytes

`tools/ui_mod_acl_m4b_status_e2e.py` (Playwright/Chromium) на серверных байтах:
served `index.html` + served `app.js`/`app.css` (sha равны checkout), неизменные static/vendor того же checkout
(в `web/static` релиз менял только `app.css`).

**`M4B-STATUS-E2E-OK` — 138 checks / 0 failures**, 6 viewport (1920/1440/1280/768/390/320):
5 лент в одном виджете (facts/beliefs/paradigms/traits/dossier), сетка 3+2 / 2+2+1 / 1 + табы,
person-centric досье (4 записи → 3 человека, «неизвестный» честно, count, provenance/дата `created_at`),
detail/provenance, pause/resume/reduced-motion, touch 44, aria/roving tabindex, empty/503,
cross-scope (delayed rows=0, возврат строк), без horizontal overflow.
Контрольный прогон на checkout до деплоя — тоже 138/0.

## 11. Browser Use (реальный Chrome) — реальная страница Статуса

`https://admin-bot.duckdns.org/web/#/` (CDP, без Telegram-контекста), 1440×900 и 390×844:

- `window.Telegram.WebApp` есть, `initData` длина **0**; `GET /api/config` → **401**;
  `GET /api/oversight/summary` → **401**.
- Показан честный гейт: «Миниапп открыт без Telegram-контекста — откройте админку через кнопку меню в боте»;
  `[data-intel-widget]` отсутствует. Overflow нет: 1440→1440, 390→390; скриншоты 1440×900 и 390×844 (temp).
- Живой B1-матрицы на авторизованной странице нет: **легитимной TMA-сессии нет, initData не подделывался**.

## 12. Live-матрица (честный статус)

| ID | Статус |
|---|---|
| `MAC-S6-307` (5 лент/сетка) | НЕ VERIFIED live — покрыто served-byte e2e; реальная страница за 401 |
| `MAC-S15-03` (переключение чата) | НЕ VERIFIED live — cross-scope покрыт e2e; live требует TMA |
| `MAC-S15-04` | остаётся B3 |
| `MAC-S0-11` | остаётся partial до B2 |
| Реальный 503/пустой чат | RFL — не фабриковался |

## 13. Диск / retention / процессы

- `disk audit` (post): deploy_backup **2** (258224 4 678 070 272 B + 258223 4 626 583 552 B),
  db_backup 1 (4.0 GiB), total 12.7 GiB.
- `disk cleanup` (dry) 0 кандидатов; `--apply` 0/0. Пул keep=2 применён в попытке 2:
  удалён `predeploy-258222` (4 603 088 896 B), оставлены 258224 + 258223 (rollback-копия).
- Свободно после: 64 214 052 864 B (59.8 GiB, 36% used); `df` 99G/34G.
- `/tmp/*258224*` — 0; агентских процессов (`release_manifest|git fetch|checkout`) — 0; temp-копий БД не создавалось.

## 14. Rollback

- Не использован для финального состояния. Цель `40fe603f…` (2.58.223) доступна: ветка
  `release/mod-acl-w3-503-2.58.223`, объекты на месте, схема 48/DDL 0, данные/настройки совместимы.
- В попытках 1 и 2 откат реально исполнялся и проверен: checkout → rollback-manifest → restart →
  HTTP 200 `2.58.223`, HEAD `40fe603f`.

## 15. Ограничения

1. Live-TMA (S6-307/S15-03) не наблюдалась: `/api/config` 401, `initData`=0; подделка initData не допускалась.
2. Served-byte e2e использует синтетический API-стенд, не production-данные.
3. `node` на прод-хосте отсутствует; синтаксис served `app.js` проверен локально (`node --check` rc 0).
4. 3 Traceback + 1 ERROR в окне рестарта относятся к shutdown старого процесса (неизменённый код);
   новый процесс даёт 2 traceback внешнего провайдера 503.
5. `MAC-S6-307`/`MAC-S15-03` остаются not VERIFIED live; реальный 503/пустой чат — RFL.
6. `artifact.schema_version=null` — поле в manifest не пишется (фактическая схема проверена отдельно: 48).

## 16. Артефакты

- `deploy-2.58.224.md` (этот файл), `deploy-2.58.224.json` (машиночитаемый свод).
- `test-output/deploy-2.58.224-postdeploy-e2e.json` (138 checks/0 failures, served bytes).
- Скриншоты e2e и Browser Use — только во временном run-каталоге DevOps, в репозиторий не добавлены.
