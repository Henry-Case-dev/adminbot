# Release 2.58.261 — deploy evidence (FTS5 index integrity + VMQ D1)

Deployed 2026-11-27T16:13:46Z. Deployer session `ses_de241b67fffeipMn9aFdz5DLUt`.
Reviews: three independent delta reviews, all APPROVED_FOR_DEPLOY — `review-r1` `fb58b2b5…`, `review-r1b` `84c5cddf…`, `review-r1c` `2a63f1fb…`.

## Identity

| Поле | Значение |
|---|---|
| deployed_sha | `f0dc7d87841a6f3089fb4153474768f34c567e22` |
| product tip | `534c3c5c53c183ebbd43894aaf5fdf489f300cd7` (bump 2.58.261) |
| previous | `7b68bd25…` / 2.58.260 |
| manifest | `effect=deploy`, `version=2.58.261`, `deployed_at=2026-11-27T16:13:46.639119Z`, `dirty_tracked=false`, `schema=1` |
| unit | restart 16:13:49 UTC, `User=adminbot`, `ExecStart=venv/bin/python bot.py`, active/running, `NRestarts=0`, MainPID 1022067 |

Права: 83 изменённых пути `chown adminbot:adminbot`, 644/755, `umask 022`; чтение сервисным пользователем — ok, нечитаемых 0; `import_ok 2.58.261`.
Версия из трёх источников: settings, локальный `/healthz`, публичный `/healthz` — 2.58.261.

## Schema and preservation

- `user_version=49` до и после; `quick_check=ok`; tables 131 / indexes 196; DDL Δ = 0 (`migrations/`, `services/pg_db.py` не менялись; в `services/database.py` только `INSERT INTO graph_facts_fts`).
- `bot_settings` = 549, md5 всей таблицы `0c623e05465083cac16224de6e5244f9` совпал до/после.
- prompts-строки (`prompts.%`) = 29, digest `85d08afafc1923b45a680e85734593f6`.
- embedding: 4 поколения, активное gen1 `graph_facts_vec` `gemini-embedding-001` 3072 `default` active; `smart_archive` gen1–3 superseded.

## FTS repair (SQLite memory store `local_database.db`)

Перед ремонтом:
```
ok=False facts=44247 fts_docs=44247 docsize=44267 orphan_docsize=20 missing_docsize=0 db_integrity=ok (fts_integrity=skipped_readonly)  rc=1
```
`fts-repair` #1: `rebuilt=yes`, `before 44249/44249/44269 orphan=20` → `after 44249/44249/44249 orphan=0 missing=0 fts_integrity=ok db_integrity=ok`.
`fts-check` после: `ok=True 44249/44249/44249 orphan=0 missing=0` rc=0.
`fts-repair` #2: `rebuilt=no`, счётчики равны (идемпотентность).
Данные не изменены: `graph_facts=(44249, MAX 45040, SUM(LENGTH)=3027629)` до и после; `integrity_check=ok`; MATCH-смоук: `match_rows_fts=304`, `joined=266`.
Рост 44247→44249 между деплоем и ремонтом — живые записи бота, не ремонт.

Отличие от преддеплойного прогноза: `PRAGMA integrity_check` в read-only режиме не выдал `malformed inverted index`, дефект проявился как `orphan_docsize=20`; `fts-check` отработал корректно и после ремонта дал `ok=True`.

## Rollback, disk, journal

- Rollback dry-run в checkout базы `7b68bd25`: rc 0, `{deployed_sha: 7b68bd25, version: 2.58.260, effect: rollback}`; DDL 0 → откат code-only. Фактический откат не выполнялся, временный worktree удалён.
- Диск: 51G занято, **44G свободно (54 %)**, inodes 3 %; `disk audit` 18.5 GiB; `disk cleanup --apply` deleted 0 freed 0 (keep=2 соблюдён); полная копия БД не создавалась.
- Окно 16:13:46–16:28:46 UTC: 1338 строк, 2 ERROR (предсуществующий `anticliche_worker sources_unavailable`), 3 traceback: 2× `NameError: row_media_marker` (`direct_chat_service.py:19329`, перехвачено, `legacy fail-open`, ответ ушёл) и 1× `LLMBadResponseError truncated_reasoning` (обработан fallback). 5xx = 0, `loop_lag` = только старт сторожа, `graph_facts_fts` ошибок 0.
- Live-smoke: реальный обмен 16:20:13 → `[direct] reply sent | chat=-1002661910336 user=Макс`, `l2 writer mode=serious attempts=1 fallback=False`, ошибок `telegram_send` 0.

## Findings

- **`row_media_marker` NameError** — предсуществующий: присутствует и не определён в базе `7b68bd25` (строка 19319), перехватывается и не ломает ответ, но ломает live-выбор медиа (fail-open на legacy). Зарегистрирован отдельной задачей `p0-row-media-marker-nameerror-01`.
- **`truncated_reasoning` в `initiative_observer`** — обработан fallback, дельтой не менялся; остаётся в бэклоге наблюдений.
- Не покрыто: инъекция в личный чат владельца (нет user-сессии); проверен реальный естественный обмен в супергруппе.

## Итог

**Деплой 2.58.261 подтверждён**, FTS-индекс памяти починен (orphan 20 → 0, `ok=True`, идемпотентно, данные не изменены), DDL 0, откат code-only доступен.
