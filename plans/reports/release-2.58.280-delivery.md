# Release 2.58.280 — delivery (production)

Дата доставки: 2026-11-30 21:23:08 UTC (restart). Целевой хост: `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`.

## 1. Идентичность доставленного кандидата

| Параметр | Значение |
|---|---|
| Candidate commit | `d774d75223fdf6488fa8fae72d6f252c37cf9707` |
| Candidate tree | `b0306a78edb61aefb278dd13f5e199abc7b7a6c5` |
| Parent | `e7ef6310dd3e946fe3d7c5384686876fad1c60fb` (product-коммит F-3) |
| Base / previous production | `0824c9dddad29d0f9ca11e9aa970b8b5e45aa343` (2.58.279, tree `41d35c9fe00e84041204f2910cce341d9eacd863`) |
| Review r1 | `8bfcc38b223cc6f395e4ec8180d82a5f1598a083` — NEEDS_FIXES (F-1) |
| Review r2 | `5e8388d906786e2d2dc860a9c1dec39d45c90329` — NEEDS_FIXES (F-3) |
| Final review r3 | `b0cdbef944deb47d86c549b040e82f89bc8c23e7`, файл `plans/reports/release-2.58.280-delta-review-r3.md`, SHA-256 `55cd6c1722f869d91d95785cc369b41ab2c046579e0192ad07130a8f8373dec2` (совпал с блобом и рабочей копией), **APPROVED_FOR_RELEASE_PREPARATION** |
| Published ref | `refs/heads/release/2.58.280` = `d774d752…` (non-force, новая ветка); `git ls-remote` вернул ровно этот SHA |
| Local worktree | `…/worktrees/c742e4de9e92c489/release-2-58-280-27de1b624364-1d81cabf` — clean, HEAD/tree/ref совпали с кандидатом |

Локальный preflight: `merge-base(0824c9dd, candidate)` = `0824c9dd`; коммитов базы вне кандидата = **0**, кандидат впереди на **13** (ff возможен). Diff base→candidate: **57 файлов** (+4056/−258); `prompts/`, `media/`, `migrations/`, `alembic/`, `AGENTS.md` — **0**; `config/settings.py` — ровно `1/1`; `git diff --check` — 0.

## 2. Pre-state производства

- `HEAD` = `0824c9dd…`, tree `41d35c9f…`, ветка `release/2.58.275`; `git status --porcelain` = только `?? .cache/`
- `APP_VERSION` = `2.58.279`; `http://127.0.0.1:8000/healthz` = 200 `{"status":"ok","version":"2.58.279"}`; `https://admin-bot.duckdns.org/healthz` = 200 (тот же body)
- unit: `active/running`, MainPID `2251481`, NRestarts `0`, ExecMainStatus `0`, start `2026-11-30 17:22:45 UTC`
- `.env` sha256 `a490fc0c814143a7e710b03d70ffe6bc13b7b4165cfebd6a8ba59f422a9fe916`; `.cache` aggregate `fc9ca921e1c322a29c007b0d5395b7f09eefce34d486d31581531c1e8538bc2d`, 2 файла
- SQLite `local_database.db`: `user_version=50`, `quick_check=ok`, 132 таблицы
- PostgreSQL config: 560 строк `bot_settings`, из них `text_connection*` — **0**
- диск: `/dev/vda1 99G, 53G занято, 41G свободно (57%)`

SSH: только по ключу (`BatchMode`, `IdentitiesOnly`, `PasswordAuthentication=no`, `ConnectTimeout=15`, `ServerAliveInterval=30`), строго последовательные сеансы (pre-state → deploy → post-verify → behavior probe → cleanup/длинные проверки → финальный read-only), без параллельных сессий, повторов авторизации и поллеров.

## 3. Доставка

```
git fetch --no-tags origin refs/heads/release/2.58.280:refs/remotes/origin/release/2.58.280
  fetched=d774d752…  mergebase=0824c9dd…  base_is_ancestor=1  head_not_in_candidate=0  candidate_ahead=13
git merge --ff-only refs/remotes/origin/release/2.58.280   → Fast-forward 0824c9ddd..d774d7522 (57 files)
  post_head=d774d75223fdf6488fa8fae72d6f252c37cf9707  post_tree=b0306a78edb61aefb278dd13f5e199abc7b7a6c5
  APP_VERSION = "2.58.280";  git status = только ?? .cache/
systemctl restart admin_bot   → restart_ts=2026-11-30 21:23:08 UTC, локальный health 200 через 6 с
```

## 4. Post-deploy доказательства

| Проверка | Результат |
|---|---|
| HEAD / tree | `d774d752…` / `b0306a78…` — `head_exact=1`, `tree_exact=1` |
| `APP_VERSION` (venv python) | `2.58.280` |
| Локальный health | 200 `{"status":"ok","version":"2.58.280"}` (через 6 с после restart) |
| Публичный health | `https://admin-bot.duckdns.org/healthz` — 200 `2.58.280` дважды (интервал 25 с), body идентичен |
| Unit | `active/running`, MainPID `2320839`, NRestarts `0`, ExecMainStatus `0`, стабильно на двух чтениях (12 с) |
| Journal since restart | 349 строк: Traceback **0**, CRITICAL **0**, ERROR **1**, `database is locked` **0**, ImportError/ModuleNotFoundError **0**, WARNING **1** |
| ERROR (единственный) | `services.mca_events - mca_event=INCIDENT … outcome=success … reason_code=incident_opened` — штатная структурированная запись инцидента на уровне ERROR; `services/mca_events.py` в дельте **не менялся** (0 файлов) |
| WARNING (единственный) | `services.summary_memory - embedding generation not serviceable \| index=smart_archive \| status=superseded \| gen_fp=7f6d610cc4ed new_fp=7f6d610cc4ed` — пре-существующее поведение, fingerprint не изменился |
| SQLite | `user_version=50`, `quick_check=ok`, 132 таблицы — миграции не выполнялись (50→50) |
| Реестр задач | `TEXT_TASKS=34`, `_RESERVE_TASKS=33` |
| Маршруты | зарегистрировано 5: `/model-routing`, `/model-routing/connections`, `/model-routing/connections/{connection_id}`, `/model-routing/roles/{role_id}`, `/model-routing/tasks/{task_id}` (монтируются под `/api`) |
| Отданный `/web/app.js` | sha256 `7fe265950a74545c9e4f247c9a4064a758154d334cab05f85a213279df7b2d6a`, 2 778 553 b — **побайтово равен** блобу кандидата и файлу на диске |
| Отданный `/web/static/app.css` | sha256 `f3cc2dbd0c276e1f3b2e80ad0100bc5d5ae8039fa4e2c6e844710f0923fab55f` — равен блобу кандидата |
| Отданный `/web/index.html` | = файл кандидата с подстановкой `__APP_VERSION__` → `2.58.280`: diff 64 строки = 32 замены `?v=` (иных отличий нет) |
| Дельта база→HEAD на проде | 57 файлов; `prompts/media/migrations/alembic/AGENTS.md` — 0; `config/settings.py` — 1/1 |
| Сохранность `.cache` | aggregate `fc9ca921…` и 2 файла — без изменений |
| Сохранность `.env` | sha256 `a490fc0c…` — без изменений |
| `git status` после | только `?? .cache/` |

## 5. Реальное поведение новой функциональности (production, живой HTTP API)

Проверка выполнена на работающем инстансе (`127.0.0.1:8000`) от реального global admin (`5885953495`) с валидным TMA initData; создано **одно временное подключение и удалено**, сообщения в Telegram не отправлялись.

| Шаг | Факт |
|---|---|
| `GET /api/model-routing` | 200; ключ `connections` присутствует; `text_tasks=34`; подключений до пробы — 0 |
| `GET /api/config` | 200 (851 511 b); `models.text_connections` **и** `keys.text_connection_*` в выдаче **отсутствуют** (оба флага `true`) |
| `POST /api/model-routing/connections` без ключа | 201, id `c9898015335`; в снимке `has_key=false`, `key_last4=""`; в `choices` задач **отсутствует** |
| `PUT /api/model-routing/tasks/direct.l1` с keyless | **422** `{"detail":"выберите настроенное подключение"}` (запись не производится) |
| `PUT /api/model-routing/connections/{id}` + ключ | 200, `has_key=true`; подключение появляется в `choices` |
| `PUT /api/model-routing/tasks/direct.l1` `connection:<id>` | **200**, `assignment.primary="connection:c9898015335"`, `source="own"` |
| `DELETE /api/model-routing/connections/{id}` | 200, `deleted.id=c9898015335`, `affected_tasks=["direct.l1"]` |
| `GET /api/model-routing` после | `connections=0`, полный снимок **идентичен** исходному (`snapshot_restored=true`), собственных override задач — 0 |
| PostgreSQL после | строк `text_connection*` 3 → 1 (`models.text_connections` = `""`); всего `bot_settings` 562 |

Итог по поведению: произвольные переиспользуемые подключения создаются/редактируются/удаляются, ключ никогда не возвращается, keyless-подключение легально как карточка, но не referenceable (422), `connection:<id>` назначается и очищается при удалении, `/api/config` не раскрывает новый store. F1 (display-only label, reset снимает orphan label) присутствует в отданном frontend по побайтовой идентичности `web/app.js` кандидату, проверенному в r3.

## 6. Диск и retention

- до/после: `/dev/vda1` 41G свободно (57%), без изменений
- `manage.py disk audit`: total **19.3 GiB** (db_backup 6.6 GiB ×1, deploy_backup 12.7 GiB ×2, facts_export 8.7 MiB, jsonl 31.8 KiB, other 201 KiB), immutable 0
- `manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0` — deploy-пул уже в состоянии keep=2
- временных артефактов агента на проде не осталось: `/tmp/ab280_*`, `/tmp/hzb.*` удалены (`temp_left=0`); фоновых процессов агента нет (`pgrep ab280` → none)

## 7. Откат

- `0824c9dddad29d0f9ca11e9aa970b8b5e45aa343` присутствует и является предком HEAD (`base_present=1`, `base_is_ancestor=1`)
- Схема не менялась (SQLite v50, DDL 0, миграций нет) → откат **кодовый**: `git reset --hard 0824c9dd…` + `systemctl restart admin_bot`, без отката данных
- Новые ключи конфигурации (`models.text_connections`, `models.text_task_routes`) имеют пустые значения и старым кодом не читаются

## 8. Ограничения (честно)

- **N-1 (non-blocking, из r3):** в `release-2.58.280-combined-predeploy-evidence.md` §4 числа байт/рецепт хэшей слегка расходятся с фактическими (backend 28 243 vs 27 368 и т.п.); сама идентичность входов подтверждена независимо ревьюером и мной (блоб-равенство файлов кандидата проверено напрямую). На доставку не влияет.
- Проба поведения выполнялась через **временное** подключение (создано и удалено); после неё в config-store остались только канонические пустые ключи `models.text_connections` и `models.text_task_routes` (`""`), т.е. состояние «ничего не настроено» — семантика идентична прежнему отсутствию ключей (все 34 задачи `inherited`, 0 override).
- Продуктовый путь удаления подключения оставляет «надгробие» `keys.text_connection_<id>_api_key` со значением `""`; две такие строки от моих пробных id удалены напрямую из `bot_settings` (значение `""`, ни на что не ссылаются). Это наблюдение о коде удаления — non-blocking, для отдельного решения владельца/следующего релиза.
- `quick_check` на БД 6.6 GiB занимает ~28 мин (read-only, WAL); выполнено один раз до и один раз после деплоя, оба `ok`.
- Отданный `/web/index.html` — вариант с серверной подстановкой `APP_VERSION` (штатное поведение), не побайтовый блоб.
- `.deploy/release.json` на проде содержит `deployed_sha=9923cc41` (2.58.275) и не обновлялся деплоями 2.58.276–2.58.280 — пре-существующее состояние, не трогал.
- Telegram-сообщения в рамках доставки не отправлялись (по условию задачи); 2ch/UI-санити не требовались.

## 9. Итог

Кандидат `d774d75223fdf6488fa8fae72d6f252c37cf9707` (tree `b0306a78…`, product-коммит `e7ef6310d`) доставлен на production fast-forward'ом с `0824c9dd`, сервис перезапущен в `2026-11-30 21:23:08 UTC`. Подтверждены фактическая identity (HEAD/tree/APP_VERSION), публичный и локальный health 200/2.58.280, стабильность unit (NRestarts 0), отсутствие traceback/SQLite/import-ошибок, схема v50 без миграции, побайтовая идентичность отданных `app.js`/`app.css` кандидату, сохранность `.env`/`.cache`, живое поведение CRUD подключений и отказ 422 для keyless, диск/retention и кодовый откат на `0824c9dd`. Готово к записи DONE оркестратором.
