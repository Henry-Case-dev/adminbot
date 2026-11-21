# Deploy 2.58.230 — P0-EMBED-503-FAILOVER (5xx failover + MSI admission, c5)

- Дата: 2026-11-21 UTC (2026-11-22 локально, +12), окно `18:26Z`–`18:43Z`.
- Задача: `p0-embed-503-failover`. Релиз: `release/p0-embed-503-failover-2.58.230`, c5 seam
  `APPROVED_FOR_DEPLOY` (`428843093`, addendum к `delta-review-r1.md`).
- Хост `vps159032-gqg` / `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- Машинный дубль: `deploy-2.58.230.json`. Секретов и пользовательских текстов нет.
- Итог: **deployed** `d86bf66d4` / 2.58.230, health 200, identity `verified_deployed`,
  schema 48/DDL 0, NRestarts 0; MSI-admission подтверждён live (`ADMITTED_COMPATIBLE`),
  apinet **не починен**. В ходе выката был инцидент прав доступа (§9) — исправлен,
  прод восстановлен и релиз доведён до конца.

## 1. Identity выката

| Поле | Факт |
|---|---|
| Deployed SHA (`git rev-parse HEAD`) | `d86bf66d408266c928e24714c2f5779a4ddf8ebe` |
| Branch | `release/p0-embed-503-failover-2.58.230` |
| Content tip (product/test) | `f90c0e59357be6c7728251bbd19b323bef5630f0` |
| Product-diff `f90c0e593..HEAD` | 0 файлов |
| `APP_VERSION` (AST `config/settings.py`) | `2.58.230` |
| `/healthz` | `{"status":"ok","version":"2.58.230"}` |
| Base / rollback | `94e227a2c096f4cc7b987c3253563bf0df442d17` (2.58.229) |
| tracked dirty | 0 |
| Manifest | `deployed_sha=d86bf66d4…`, `version=2.58.230`, `effect=deploy`, `dirty_tracked=false`, `previous_sha=94e227a2c…`, `previous_version=2.58.229`, `deployed_at=2026-11-21T18:39:20.975267Z` |
| Identity probe (`services.deploy_identity.collect_identity`) | `code=verified_deployed`, `conflict=[]`, `deployed_sha == checkout_sha == HEAD`, `version_provenance {runtime/manifest = 2.58.230, consistent=true}`, sources `release_manifest, git_head, git_cli, runtime_app_version, process_start` |
| Process | started `2026-11-21T18:39:27Z`, `ActiveState=active`, `SubState=running`, `NRestarts=0` |

Состав относительно предыдущего прода (2.58.229, байты `94e227a2c`): product-код только
`services/embedding_control_plane.py`, `services/summary_memory.py` (только docstring) и
`config/settings.py` (version stamp); `web/`, `handlers/`, `migrations/`, `database.py`,
`prompts/` — **пусто** (DDL 0). Остальные изменения диапазона — только тесты/инструменты:
2 новых P0-набора (820 строк), 2 обновлённых identity-теста и version-пины (по 1 строке).

## 2. Preflight (read-only, до рестарта)

| Alias | Host + path | Model | Quota group | PCI | Ключ |
|---|---|---|---|---|---|
| `primary` | `apinet.cloud` `/v1` | `gemini-embedding-001` | `apinet_paid` | `a93485483697c3c3` | present (hot) |
| `fallback_1` | `generativelanguage.googleapis.com` `/v1beta/openai` | `gemini-embedding-001` | `google_free_1` | `6b7e0a69d0bf080d` | present (hot) |
| `fallback_2` | `generativelanguage.googleapis.com` `/v1beta/openai` | `gemini-embedding-001` | `google_free_2` | `63488c34c6e08127` | present (hot) |

- MSI всех трёх профилей (dims 3072): `e540d4ad890e121d`.
- Active generation `graph_facts_vec`: gen 1, `active`, provider `generativelanguage.googleapis.com`,
  model `gemini-embedding-001`, dims 3072, preprocessing `casefold-strip-v1`,
  MSI `e540d4ad890e121d`; durable admission `space=e540d4ad890e121d`, `conn=a934…`,
  `checked=12`, `mean=min=1.0`, `hit5=1.0` (at 1792734815).
- `resolve_index_compat(graph_facts_vec)`: `compatible` / `ADMITTED_COMPATIBLE` / `serviceable=true`,
  `needs_probe=false`.
- Effective flags (deployed `ecp.*_enabled()`): control plane **true**, quota-group cooldown **true**,
  quota parking **true**, resume backoff **true**, priority scheduler **true**, adaptive concurrency
  **true**, async batch **false**, admission/adoption **true**.
- `df -h /`: 99G, used 35G, avail 59G (38%).
- Unit: `ActiveState=active`, `NRestarts=0`, local `/healthz` 200 (2.58.229), `EnvironmentFile=.env`,
  `ExecStart=venv/bin/python bot.py`, `User=adminbot`.

## 3. Backlog T0 / T1 / T2 (read-only счётчики; SQL в probe)

| Метрика | T0 `18:26:35Z` (2.58.229) | T1 `18:39:39Z` (post-restart) | T2 `18:39:53Z` (после bounded tick) |
|---|---:|---:|---:|
| `graph_facts` total | 36 067 | 36 068 | 36 068 |
| `graph_facts` eligible | 29 219 | 29 220 | 29 220 |
| `graph_facts_vec` rows | 31 704 | 31 704 | **31 814** |
| eligible без vec | 4 476 | 4 477 | **4 367** |
| recent 24 h без vec | 1 185 | 1 185 | 1 185 |
| `smart_archive_facts` / vec / missing | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| `EMBED_API_DEFERRED` 24 h (батчи) | 35 | 36 | 36 |
| `facts_text_only` 24 h | 153 | 154 | 154 |
| `EMBED_API_FAILED` 24 h | 0 | 0 | 0 |

Прирост `graph_facts_vec` +110 = 10 строк bounded tick + 100 строк собственного startup-backfill
бота (`SmartModule graph backfill: re-embedded 100 facts`, 18:41:47Z). Убыль missing 110
(4 477 → 4 367) соответствует этим записям. Recent-24h missing не изменился — backfill берёт
строки в порядке id, а не свежие.

### 3.1 Bounded tick (один, ограниченный)

`python -m probe --section tick --max-facts 10` — существующий `MemoryManager.embed_recovery_tick()`
на deployed-байтах, in-process потолок `_BACKFILL_MAX_FACTS/_BACKFILL_BATCH` снижен до 10
(код/конфиг не менялись, значение не персистится).

```
status: {"backfilled": 10, "backlog_archive": 0, "backlog_graph": 4377,
         "probed": false, "recovered": false, "skipped": ""}
serving_meta: {alias: fallback_1, provider: generativelanguage.googleapis.com,
               model: gemini-embedding-001, quota_group: google_free_1}
vec_dim: 3072, vec_int8: true
```

То есть накопленный text-only backlog восстанавливается **через MSI-допущенный Google fallback**.
После 100 строк бот зафиксировал `graph backfill: embed failed — deferred
(EmbeddingRetriesExhausted)` — 503-попытки apinet расходуют attempt-бюджет; это штатная
деградация с повтором на следующем tick (600 s, потолок 500/вызов), не регрессия релиза.

## 4. Live embedding probe (один минимальный POST на alias)

Нейтральный ASCII-текст 29 символов, `max_retries=0`, `retry_statuses=()`, один вызов на профиль.

| Alias | UTC | HTTP | Класс | Vector | L2 | MSI | Admission class | Latency |
|---|---|---:|---|---:|---:|---|---|---:|
| `primary` | `18:39:41Z` | **503** | `LLMServerError` | — | — | — | — (нет вектора) | 1712 ms |
| `fallback_1` | `18:39:43Z` | **200** | — | 3072 | 1.0 | `e540d4ad890e121d` | `ADMITTED_COMPATIBLE` / serviceable | 320 ms |
| `fallback_2` | `18:39:43Z` | **200** | — | 3072 | 1.0 | `e540d4ad890e121d` | `ADMITTED_COMPATIBLE` / serviceable | 372 ms |

`admission_valid` для обеих Google-ног = **true**: durable admission, записанный под PCI apinet,
переиспользуется по MSI (`space`) — это и есть c5-контракт. **apinet по-прежнему отвечает 503;
«починен» не заявляется.** Google PCI (`6b7e…`/`6348…`) остаётся провенансом, не гейтом.

## 5. Semantic proof на deployed-байтах (temp SQLite, без записи в прод)

Отдельная временная БД (`sqlite-vec`), продуктовая schema 48, deployed-код, детерминированные
транспорты (`primary`→503, Google→вектор). Ничего не писалось в прод-БД; temp удалён.

| Case | compat | write | `graph_facts_vec` | KNN `MATCH … k=5` |
|---|---|---|---:|---|
| same MSI, apinet 503 → fallback_1 200 | `compatible` / `ADMITTED_COMPATIBLE` / serviceable | allowed | **1** | `[1]` — **hit** |
| different MSI (`text-embedding-004`) | `incompatible` / `identity_changed` / `REINDEX_REQUIRED` | denied | 0 | FTS hit=true, вектора нет |
| dims 1536 vs 3072 | `incompatible` / `dimension_changed` / `INCOMPATIBLE_DIMENSION` | denied | 0 | — |

Дополнительно воспроизведено: MSI(`gemini-embedding-001`, 3072) == `e540d4ad890e121d`;
исторический PCI-admission валиден по MSI при другом `conn`.

## 6. Postdeploy: health, schema, journal, digests

| Проверка | Результат |
|---|---|
| Local `/healthz` (`127.0.0.1:8000`) | 200 `{"status":"ok","version":"2.58.230"}` сразу после рестарта |
| Public `https://admin-bot.duckdns.org/healthz` | 200, version 2.58.230 (проверено 18:41–18:43Z) |
| Identity | `verified_deployed`, см. §1 |
| Schema | `PRAGMA user_version=48`; `schema_migrations` max=48, rows=37; копия БД до деплоя тоже `user_version=48` → DDL не применялся |
| Migrations/DDL diff | `migrations`, `database.py` — пусто |
| NRestarts | 0; `active/running`, старт 18:39:27Z |
| Journal (new pid) | 1 ERROR — `aiogram … TelegramNetworkError: Request timeout` (18:41:21Z, сеть Telegram, retry), **0 traceback**, 0 CRITICAL/FATAL |
| Journal (old pid, shutdown 18:39:25Z) | 2 traceback — `apscheduler` job `GoodmorningSchedulerService._tick` / `UptimeHeartbeatService._heartbeat` при остановке процесса 2.58.229; к новому коду не относятся |
| `.env` | не менялся: sha256 `a490fc0c814143a7e710b03d70ffe6bc13b7b4165cfebd6a8ba59f422a9fe916`, 8184 B, mtime 2026-11-07T00:54:08Z |
| `bot_settings` digest (548 строк) | `5fe7572b0de1b2bcad6e7165bb6c6113a3fc2bb32b5af6120028e9e485484a79` — pre == post |
| prompt-like digest (39 ключей) | `9982294a8e12cbca28a2eb708c3407f50e47584b677a01853cc93b8366761d4d` — pre == post |
| chat overrides digest (3 профиля) | `fee1bca029277f1607f86cf35bcc09ce185cb231f4502321403af9b64d0516ff` — pre == post |
| Embedding profiles | те же alias/host/path/model/quota/PCI, ключи present, значения не печатались |

Digest-метод: `.env` — sha256 файла; `bot_settings`/`chat_profiles` — sha256 канонического JSON
с парами (key, sha256(value)); prompt-like — подмножество ключей (prompt/personality/expression/
style/info_text/intelligence). Секретные значения хешируются, не печатаются.

## 7. Served-byte identity web (релиз web не менял)

| Asset | Live sha256 | Blob `d86bf66d4` | Blob `94e227a2c` | Совпадение |
|---|---|---|---|---|
| `/web/app.js` | `59a583fc…f288ef` | `59a583fc…f288ef` | `59a583fc…f288ef` | live == оба блоба |
| `/web/static/app.css` | `8a55ed9d…ec008d` | `8a55ed9d…ec008d` | `8a55ed9d…ec008d` | live == оба блоба |
| `/web/index.html` | `43de71a6…19c97e` (1 469 545 B) | `db30ba90…85b79b` | `db30ba90…85b79b` | шаблон идентичен 2.58.229/2.58.230 |

`index.html` отдаётся с runtime-подстановкой: в blob нет строки `2.58.230` (0 вхождений),
в отданном документе — есть. Отличие от блоба объясняется подстановкой версии, а не изменением web.
Путь `/web/app.css` в этом релизе отдаёт 404 (реальный asset — `/web/static/app.css`); зафиксировано как наблюдение.

## 8. Backup, disk, временные артефакты

| Объект | Факт |
|---|---|
| Pre-deploy backup | `backups/pre_deploy_2.58.230_20261121T182912Z.db` |
| Размер | 5 018 116 096 B (SQLite backup API, live-DB, 293.3 s) |
| sha256 | `9f73fec2051e968fcf26eac43df589c66b8028601376bafc1d47998210b232b9` |
| integrity / quick | `ok` / `ok`; `user_version=48`; pages 1 225 126 × 4096 |
| Rollback-копия 2.58.229 | `backups/predeploy-258229-20261121T161932Z.db` (4 991 950 848 B) — **сохранена** |
| Пулинг после `disk cleanup --apply` (keep=2) | удалён `predeploy-258228-…` (4 930 584 576 B, 4.6 GiB), errors=0; осталось 2 deploy-backup (258229 + 258230) |
| Disk до / после | 35G used / 59G avail (38%) → 35G used / 59G avail (38%); total backups 18.2 → 13.6 GiB |
| Temp | `/tmp/rel230p` удалён trap'ом; у backup-копии удалены собственные `-shm`/`-wal`; `pgrep probe230` = 0; `/tmp/predeploy-*` = 0 |

## 9. INCIDENT P0-DEPLOY-258230-PERM-01 (первая попытка выката)

**Что произошло.** 18:34:06Z первая попытка рестарта на 2.58.230 упала:
`PermissionError: [Errno 13] Permission denied: '/var/www/admin_bot/config/settings.py'`
в `bot.py:13 → config.settings`. Процесс падал, systemd перезапускал его (до 7+ авто-рестартов),
публичный `/healthz` отдавал 502. В 18:34:47Z автоматический rollback вернул `94e227a2c`
(manifest `effect=rollback`), но сервис продолжал падать по той же причине.

**Причина.** Скрипт выката исполнялся с `umask 077`: `git checkout -B` пересоздал изменённые
tracked-файлы как `root:root` с mode 600, а unit работает под `User=adminbot`. Прежние файлы были 644.
Это дефект механики выката, не кода релиза.

**Восстановление.** 18:36:19Z: нормализованы права (178 tracked-файлов 600→644, 1 каталог),
проверено чтение от `adminbot` (`config/settings.py`, `.env`), рестарт → 200 / 2.58.229.
18:37:27Z повторный выкат: `umask 022`, `chown adminbot:adminbot` для tracked-файлов,
явный read-gate от сервисного пользователя **до** рестарта → успешный деплой 18:39:2x.

**Влияние.** HTTP недоступен ~2.5 мин (18:34:10–18:36:24Z), бот не работал; данные не пострадали
(схема 48 до/после, `.env` и настройки не менялись), бэкап до инцидента существует.
Итоговый manifest снова `effect=deploy` с `previous_sha=94e227a2c`.

**Предупреждение на будущее.** Не выкатывать с ограничивающим umask; перед рестартом проверять
чтение файлов от `User=` сервисного юнита; tracked-файлы держать `adminbot:adminbot` 644.

## 10. Ограничения и что не заявляется

- **apinet 503 остаётся** внешним отказом; live-проба снова получила 503 (1712 ms). Не «починен».
- Допуск Google — **по MSI**, как требует уточнение владельца; PCI — провенанс. Класс
  `ADMITTED_COMPATIBLE` получен переиспользованием исторического admission по `space`.
- Semantic KNN-доказательство выполнено на deployed-байтах с детерминированными транспортами
  в temp-БД (функциональный путь), а не на прод-данных; прод-векторы подтверждены live-пробой
  (3072, l2 1.0, MSI `e540`) и фактической записью 110 строк (10 tick + 100 startup backfill).
- Backfill после 100 строк задеферрен (`EmbeddingRetriesExhausted`, apinet 503); остаток 4 367
  строк — наблюдение, не атрибутируется одному вызову.
- `schema_migrations` rows=37 при max=48 — историческая таблица; инвариант (max=user_version=48)
  и отсутствие DDL подтверждены.
- `settings.APP_VERSION` не является полем `Settings`; версия подтверждена AST `config/settings.py`,
  manifest и `/healthz`.
- `SCN-01`/402-сценарии LLM к этому релизу не относятся и не смешивались.
- Evidence-коммит сделан в локальный planning-master; `origin/master` — другая линия
  (`24ca634be`, 2.58.128), push не выполнялся.

## 11. ADDENDUM — Residual check после выката (read-only)

Окно `2026-11-21T18:39:27Z` → `18:48:23Z` (≈9 мин после рестарта). Один read-only SSH-сеанс:
только `journalctl`, `systemctl show`, локальный `/healthz` и SQLite `mode=ro` + `query_only`
с deployed `sqlite_vec`. Записей в прод, рестартов, вызовов провайдеров и ручного recovery **не было**.
Тот же checkout `d86bf66d4`, dirty 0, `NRestarts=0`, pid 3041591, `/healthz` 200 / 2.58.230.
Journal за окно: 516 строк.

### 11.1 Journal counts (окно после рестарта)

| Метрика | Кол-во |
|---|---:|
| `LLMServerError` | 5 |
| `embed transport error` | 5 (все `alias=primary`, `provider=apinet.cloud`) |
| `503` | 5 |
| `apinet` | 6 (5 transport + 1 park) |
| `EmbeddingRetriesExhausted` | 1 |
| `embed leg unavailable` | 1 (`alias=primary`, `cooldown_s=60.0`, `18:39:38Z`) |
| `embed fallback served` | 2 (`fallback_1` ×1, `fallback_2` ×1) |
| `graph backfill` | 2 |
| `re-embedded` | 1 (`re-embedded 100 facts`, `18:41:47Z`) |
| `credential auth_failed` | 0 |
| `route not admitted` / `not admitted` | 0 |
| `embed recovery tick` | 0 (первый tick ещё не наступил, см. §11.4) |
| `402` | 0 |
| `mca_event=INCIDENT` | 0 |

### 11.2 apinet: сколько реальных попыток и был ли burst

- Реальных HTTP-попыток к apinet после рестарта — **ровно 5**, каждая один POST (`max_retries=0`,
  `retry_statuses=()`), все `LLMServerError` 503: первая `18:39:38Z`, последняя `18:41:47Z`.
- Первая же неудача дала `embed leg unavailable | alias=primary … cooldown_s=60.0` (`18:39:38Z`),
  т.е. нога была припаркована на 60 s.
- После парковки primary пробовали **ещё 4 раза** (`18:39:38Z`–`18:41:47Z`) — это ожидаемое
  поведение: cooldown временный, нога снова становится кандидатом после его истечения. Это не
  «обход парковки» и не возврат дефекта c1.
- После `18:41:47Z` — **ноль** новых обращений к apinet в течение следующих ~6.5 мин: burst
  закончился вместе со startup-backfill'ом, новых embed-запросов не было.
- Атрибуция: 5 попыток = 1 probe-embed при инициализации vec + startup-backfill батчи;
  один логический батч исчерпал attempt-бюджет (`EmbeddingRetriesExhausted` ×1) и был отложен.

### 11.3 Provenance записанных векторов и текущий backlog

| Источник записи | Строк | Провенанс |
|---|---:|---|
| Startup-backfill бота (2 батча × 50) | 100 | `embed fallback served`: `fallback_1` (1 батч) + `fallback_2` (1 батч), `graph backfill: re-embedded 100 facts` `18:41:47Z` |
| Bounded tick выката (`--max-facts 10`) | 10 | `serving_meta.alias=fallback_1`, `google_free_1` |
| **Итого прирост после T1** | **110** | ни одной записи через primary |

Текущие read-only counts (`18:48:23Z`) **совпадают с T2** — новых записей за 9 мин нет:

| Метрика | T2 `18:39:53Z` | сейчас `18:48:23Z` |
|---|---:|---:|
| `graph_facts_vec` rows | 31 814 | 31 814 |
| eligible missing | 4 367 | 4 367 |
| recent 24 h missing | 1 185 | 1 185 |
| `facts_text_only` 24 h | 154 | 154 |
| `graph_facts` total / eligible | 36 068 / 29 220 | 36 068 / 29 220 |
| `EMBED_API_DEFERRED` 24 h (батчи) | 36 | 36 (последний `18:32:41Z`, до деплоя) |
| `smart_archive` facts / vec | 0 / 0 | 0 / 0 |

### 11.4 Штатный 600 s tick: расписание и наблюдаемость

- `MemoryMaintenance` регистрирует `_tick_embed_recovery` **безусловно** (вне флагов) через
  `IntervalTrigger(seconds=_EMBED_RECOVERY_TICK_SECONDS=600)`, `max_instances=1`, `coalesce=True`.
  При `IntervalTrigger` без `start_date` первый запуск = старт планировщика + 600 s, т.е. ≈`18:49:3xZ`.
- В окне проверки (`18:48:23Z`) первый tick **ещё не был должен**, поэтому 0 строк
  `embed recovery tick` — это отсутствие запуска по расписанию, а **не** признак зависания.
  Косвенная liveness: `NRestarts=0`, `/healthz` 200, сторонние джобы тикают (`VisionMediaWorker._tick`
  каждые 5 s), после `18:41:47Z` в журнале нет ERROR/Traceback.
- Ручной recovery/backfill **не запускался** (по условию). Подтверждение следующего tick —
  пассивное наблюдение в штатном окне; отдельного гейта или действия владельца не создаётся.

### 11.5 Классификация

**Это штатная bounded деградация, не residual burst.**

- Вся embed-активность уложилась в ~2.3 мин startup-фазы (probe + 2 батча backfill), затем тишина.
- 5 реальных 503 — это ровно «одна попытка на батч к мёртвой ноге», а не цикл/шторм; ни одного
  успешного ответа apinet и ни одной попытки после `18:41:47Z`.
- Записи ограничены 110 строками, счётчики стабильны 9 мин, дублей нет (`vec` 31 814 без роста).
- Остановка backfill — штатный `deferred (EmbeddingRetriesExhausted)` с продолжением на следующем
  tick (600 s, потолок 500/вызов), а не отказ релиза.

**Backlog-фикс не требуется как обязательный.** Неблокирующие кандидаты в существующий backlog
(не корректива, не блокер выката, код в этом прогоне не менялся):

1. Backfill останавливается на первом исчерпанном батче (`break` → `deferred`), поэтому остаток
   4 367 строк ждёт tick-каденцию, хотя fallback допущен и работоспособен. Оптимизация пропускной
   способности, не корректности.
2. Каждый батч всё ещё тратит одну попытку на припаркованный primary (cooldown 60 s < cadence 600 s):
   мелкий оверхед и шум в логах; можно исключать припаркованную ногу для repair-приоритета.

### 11.6 Что осталось неразрешённым этим окном

- 2 строки журнала содержат подстроку `embed rate limit` **без** `alias=`; их точный класс/группа
  в этом прогоне не сняты, 429 не подтверждён и не опровергнут. На классификацию не влияет:
  primary-отказы — 503, а deferral вызван `EmbeddingRetriesExhausted`, не rate-limit'ом.
  Если понадобится — отдельная read-only выборка этих двух строк и `embedding_quota_state`.
- Запуск следующего 600 s tick и фактическое продолжение backfill в этом окне не наблюдались
  (не наступили).
