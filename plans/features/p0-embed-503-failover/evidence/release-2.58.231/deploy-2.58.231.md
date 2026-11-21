# Deploy 2.58.231 — P0-EMBED-503-FAILOVER postdeploy park + bounded spend-group probe

- Дата: 2026-11-22 локально (+12:00); работы `22:39Z`–`23:13Z` (2026-11-21 UTC).
- Задача: `p0-embed-503-failover`. Релиз `release/p0-embed-postdeploy-2.58.231`,
  delta review `APPROVED_FOR_DEPLOY` (`delta-review-r1.md`, master `08047c805`).
- Хост `vps159032-gqg` / `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- Машинный дубль: `deploy-2.58.231.json`. Секретов, ключей и пользовательских текстов нет.
- Итог: **deployed** `7a4d5724d` / 2.58.231, health 200 (local+public), identity
  `verified_deployed`, schema 48 / DDL 0, NRestarts 0. Bounded-проба spend-парковки
  сработала: обе Google-группы восстановлены ровно одной пробой каждая, fallback
  записал **200** векторов, KNN-самопопадание подтверждено. После 100 элементов
  Google вернул 429 `kind=spend` — группы снова припаркованы до `00:05Z`
  (внешняя деградация, не дефект релиза). Rollback не требовался.

## 1. Identity выката

| Поле | Факт |
|---|---|
| Deployed SHA (`git rev-parse HEAD`) | `7a4d5724da04fd34821584717d63657f6fc53a50` |
| Branch | `release/p0-embed-postdeploy-2.58.231` |
| Content tip (product/test) | `08d213b5f4456d609ffb01d2528d34d43de74c6d` |
| Product-diff `08d213b5f..HEAD` | **0 файлов** (18 файлов — только `plans/.../evidence/release-2.58.231/*`) |
| `APP_VERSION` (AST `config/settings.py`) | `2.58.231` (read-gate импорта от `adminbot`: 2.58.231) |
| `/healthz` local / public | `{"status":"ok","version":"2.58.231"}` / то же |
| Base / rollback | `d86bf66d408266c928e24714c2f5779a4ddf8ebe` (2.58.230) |
| tracked dirty | 0 |
| Manifest | `deployed_sha=7a4d5724d…`, `version=2.58.231`, `effect=deploy`,
  `dirty_tracked=false`, `previous_sha=d86bf66d4…`, `previous_version=2.58.230`,
  `deployed_at=2026-11-21T22:53:45.754283Z`, `deployer=devops-258231` |
| Identity probe (`services.deploy_identity.collect_identity`) | `code=verified_deployed`,
  `deployed_sha == checkout_sha == HEAD`, `conflict=[]`,
  `version_provenance {runtime=manifest=2.58.231, consistent=true}`, sources
  `release_manifest, git_head, git_cli, runtime_app_version, process_start` |
| Process | старт `2026-11-21T22:53:48Z`, `active/running`, `NRestarts=0` (22:53:48 → 23:13:09Z) |

## 2. Preflight (read-only, до checkout)

| Alias | Host | Model | Quota group | PCI | MSI | Ключ |
|---|---|---|---|---|---|---|
| `primary` | `apinet.cloud` | `gemini-embedding-001` | `apinet_paid` | `a93485483697c3c3` | `e540d4ad890e121d` | present (hot) |
| `fallback_1` | `generativelanguage.googleapis.com` | `gemini-embedding-001` | `google_free_1` | `6b7e0a69d0bf080d` | `e540d4ad890e121d` | present (hot) |
| `fallback_2` | `generativelanguage.googleapis.com` | `gemini-embedding-001` | `google_free_2` | `63488c34c6e08127` | `e540d4ad890e121d` | present (hot) |

- Ключи `keys.embedding_api_key`, `keys.embedding_fallback_api_key`,
  `keys.embedding_fallback_api_key_2` — present в PG (hot), значения не читались/не печатались;
  `.env` содержит 5 `EMBED*`-строк, ключи слота fallback присутствуют и в env.
- Effective flags: control plane **true**, quota-group cooldown **true**, quota parking **true**,
  resume backoff **true**, priority scheduler **true**, adaptive concurrency **true**,
  async batch **false** (новых флагов релиз не вводит).
- Active generation `graph_facts_vec`: gen 1, `active`, provider
  `generativelanguage.googleapis.com`, model `gemini-embedding-001`, dims 3072,
  fingerprint `96f80838f683e1cb…` (MSI-пространство профилей — `e540d4ad890e121d`,
  `space` совпадает с durable admission, `conn=a93485483697c3c3` — провенанс).
- `embedding_quota_state` до рестарта: `google_free_1`/`google_free_2` —
  `exhausted`, `next_allowed_at=2026-11-22T00:05:00Z`, note `parked kind=spend est=utc_day_end`
  (обновлено 18:39:43Z/18:39:49Z). `primary`/`fallback_1`/`fallback_2`/`unknown` — исторические
  строки (октябрь). Ничего не редактировалось.
- Checkout до выката: `d86bf66d4`, branch `release/p0-embed-503-failover-2.58.230`,
  dirty 0, `/healthz` 200 / 2.58.230, NRestarts 0.
- Диск: `df /` 99G, used 35G, avail 59G (38%); in-place backup потребовал бы 6.4G.

## 3. Pre-deploy backup (SQLite backup API, live)

| Объект | Факт |
|---|---|
| Файл | `backups/predeploy-258231-20261121T224900Z.db` |
| Размер / sha256 | 5 064 642 560 B / `06c1fe332be865887737fa2aff5124875767e874d6eefe09fc50b453c9999faa` |
| Integrity | `quick_check=ok`; `user_version=48`; pages 1 236 485 × 4096 |
| Владелец/права | `adminbot:adminbot` 640; `-wal`/`-shm` у копии нет |
| Rollback-копия 2.58.230 | `pre_deploy_2.58.230_20261121T182912Z.db` (5 018 116 096 B) — **сохранена** |

Полный `integrity_check` этой копии в окне не выполнялся (сделан `quick_check=ok` до рестарта);
это ограничение evidence, не влияющее на выкат (БД релизом не менялась, DDL 0).

## 4. Шаги выката

1. `git fetch --prune origin` (подтянул release-ветку и `feat/mod-acl-m4c2`, `fix/embed-postdeploy-park`).
2. `git checkout -B release/p0-embed-postdeploy-2.58.231 7a4d5724d` → HEAD `7a4d5724d`, dirty 0.
3. Product-diff `08d213b5f..HEAD` — 0 (docs/evidence-only), см. §1.
4. Права/владелец tracked-файлов нормализованы (`adminbot:adminbot`, `a+r`); read-gate от
   `adminbot`: `config/settings.py` и `.env` читаемы, `APP_VERSION` = 2.58.231 (AST и импорт).
5. `tools/release_manifest.py --deployer devops-258231` (без `--dry-run`) → manifest §1, затем
   `sudo systemctl restart admin_bot` (22:53:48Z).
6. `.env`, persisted settings, chat overrides, ключи, модель, индексы и флаги не менялись;
   reindex/mass backfill/forced 503 не выполнялись.

## 5. Postdeploy: health, schema, journal, digests

| Проверка | Результат |
|---|---|
| Local `127.0.0.1:8000/healthz` | 200, `{"status":"ok","version":"2.58.231"}` (и в 23:13:09Z) |
| Public `https://admin-bot.duckdns.org/healthz` | 200, 2.58.231 |
| Schema | `user_version=48` до и после; `schema_migrations` max 48 / rows 37 до и после; startup `migrations: pending=[]`, `user_version=48` (DDL 0) |
| NRestarts | 0 (без автоматических рестартов), `MainPID` 3094919, start 22:53:48Z |
| Journal (с 22:53:45Z, 906 строк к 23:06) | 0 Traceback, 0 CRITICAL/FATAL, 0 `Permission denied`; 2 ERROR — pre-existing `anticliche_worker` (`sources_unavailable`, внешняя Wikipedia, 22:58:52Z) |
| `.env` | не менялся: sha256 `a490fc0c814143a7e710b03d70ffe6bc13b7b4165cfebd6a8ba59f422a9fe916`, 8184 B, mtime 2026-11-07T00:54:08Z (pre == post) |
| `bot_settings` (548 строк) | digest `946595c525c656f7…` pre == post |
| prompt-like (39 ключей) | digest `b319c95dee06b91f…` pre == post |
| `chat_profiles` (3) | digest `25f6183fc978c293…` pre == post; структура профилей pre == post |
| Embedding profiles | те же alias/host/model/quota/PCI/MSI; ключи present (hot); не printf'ились |
| MSI/space | профили `e540d4ad890e121d` == active generation space; `conn` apinet — провенанс |

## 6. Bounded recovery proof (фактические строки журнала)

**Startup probe (`MemoryManager.initialize`, P2).** `credential_health` после рестарта пуст,
группы из БД — spend-parked:

```
22:53:55.138 WARNING embed transport error | alias=primary | provider=apinet.cloud | error=LLMServerError
22:53:55.138 WARNING embed leg parked (no alternative) | alias=primary | provider=apinet.cloud | cooldown_s=60.0
22:53:56.220 INFO    embed fallback served | alias=fallback_1 | provider=generativelanguage.googleapis.com | items=50
22:53:56.220 WARNING embed group probe recovered | group=google_free_1 | alias=fallback_1 | items=50
22:54:04.127 WARNING embed rate limit | group=google_free_1 | state=exhausted | kind=spend | retry_after=None | cooldown_s=4255.9 | parked=1 | 429_last_10m=1
22:54:05.514 INFO    embed fallback served | alias=fallback_2 | provider=generativelanguage.googleapis.com | items=50
22:54:05.515 WARNING embed group probe recovered | group=google_free_2 | alias=fallback_2 | items=50
22:54:13.615 WARNING embed rate limit | group=google_free_2 | state=exhausted | kind=spend | retry_after=None | cooldown_s=4246.4 | parked=1 | 429_last_10m=2
22:54:13.616 WARNING SmartModule graph backfill: embed failed — deferred (EmbeddingGroupCoolingDown) | processed=200
22:54:13.616 INFO    SmartModule graph backfill: re-embedded 200 facts
```

Прочитано буквально: primary — **ровно одна** попытка (не 4), затем парковка; **ровно одна**
проба на каждую spend-паркованную Google-группу (D2), обе вернули 200 и восстановили группу
в памяти (`set_group_state(healthy, probe_ok)`), после чего Google суммарно отдал 100 элементов,
а на следующем запросе вернул 429 `kind=spend` — группы снова припаркованы (оценка до `00:05Z`),
backfill задеферрен, но 200 строк уже записаны.

**Штатный `embed_recovery_tick` #1 (≈ +600 s):**

```
23:03:54.228 WARNING embed transport error | alias=primary | provider=apinet.cloud | error=LLMServerError
23:03:54.229 WARNING embed leg parked (no alternative) | alias=primary | provider=apinet.cloud | cooldown_s=60.0
23:03:54.229 WARNING SmartModule graph backfill: embed failed — deferred (EmbeddingRetriesExhausted) | processed=0
```

Тик наступил по расписанию (600 s), сделал одну попытку primary, но повторная проба групп
заблокирована троттлингом **900 s/группа** (REL231-NB02: последние пробы 22:53:56 / 22:54:05),
поэтому `processed=0` и строка `embed recovery tick: backfill processed=…` не появилась
(она логируется только при `processed>0`). Следующая проба — следующий maintenance-tick
(≥ `23:13:54Z`), вне окна этого прогона; ручных действий не выполнялось.

## 7. Backlog T0 / T1 / T2 (read-only счётчики)

| Метрика | T0 `22:49:00Z` (2.58.230) | T1 `22:53:53Z` (сразу после рестарта) | T2 `23:06:26Z` |
|---|---:|---:|---:|
| `graph_facts` total / eligible | 36 561 / 29 690 | 36 561 / 29 690 | 36 561 / 29 690 |
| `graph_facts_vec` rows | 31 814 | 31 814 | **32 014** (+200) |
| eligible без vec | 4 860 | 4 860 | **4 660** (−200) |
| recent 24 h без vec | 1 454 | 1 454 | 1 454 |
| `smart_archive_facts` / vec | 0 / 0 | 0 / 0 | 0 / 0 |
| `EMBED_API_DEFERRED` 24 h (события / facts) | 34 / 139 | 34 / 139 | 34 / 139 |
| `EMBED_API_FAILED` 24 h | 0 | 0 | 0 |
| `vec_max_rowid` | 32 492 | 32 492 | 32 692 |

Стабильность подтверждена повторным read-only снимком `23:13:09Z`: 32 014 / 4 660 / 1 454 —
роста после T2 нет (429 держит группы parked). Прирост ровно +200 = 4 батча по 50,
записанные через fallback (2 из них — из `embedding_cache`, поэтому строк
`embed fallback served` всего 2). Recent-24h не изменился: backfill идёт по порядку id.

## 8. Реальный вектор + sqlite-vec KNN (прод-данные)

- Выбран факт, фактически записанный backfill'ом: `fact_id=32493`
  (`rowid > T0 max 32492`), origin `chat_history`, `chat_id=-1002661910336`, длина текста 67;
  новых vec-строк после T0 — 200. Текст факта и ключи не печатались.
- Один ограниченный embed того же текста через `fallback_1`
  (`llm.embed_once`, `max_retries=0`, `retry_statuses=()`): HTTP 200, 3072,
  L2 = 1.0, MSI `e540d4ad890e121d`, 402 ms.
- `SELECT fact_id, distance FROM graph_facts_vec WHERE embedding MATCH ? AND k = 5`:

| rank | fact_id | distance |
|---:|---:|---:|
| 1 | **32493** | **0.0** |
| 2 | 2075 | 0.200127 |
| 3 | 29775 | 0.206383 |
| 4 | 3627 | 0.213878 |
| 5 | 30785 | 0.219249 |

`hit_self=true`, `rank_self=1`, distance 0.0 — то есть записанный backfill'ом вектор лежит
в том же пространстве, что и свежий Google-вектор того же текста. Это семантическое
доказательство на прод-данных, а не «HTTP 200».

## 9. Bounded live alias probe (один POST на ногу, 23:06:2xZ)

| Alias | Host | HTTP | Vector | L2 | MSI | Admission | Latency |
|---|---|---:|---:|---:|---|---|---:|
| `primary` | `apinet.cloud` | **503** (`LLMServerError`) | — | — | — | — | 1653 ms |
| `fallback_1` | `generativelanguage.googleapis.com` | **200** | 3072 | 1.0 | `e540d4ad890e121d` | `ADMITTED_COMPATIBLE` | 309 ms |
| `fallback_2` | `generativelanguage.googleapis.com` | **200** | 3072 | 1.0 | `e540d4ad890e121d` | `ADMITTED_COMPATIBLE` | 311 ms |

`resolve_index_compat(graph_facts_vec)` = `state=compatible`, `class=ADMITTED_COMPATIBLE`,
`space=e540d4ad890e121d`, `conn=a93485483697c3c3`, `serviceable=true`, `needs_probe=false`.
Важно: **этот одиночный** POST получил 200 уже после 429 — значит ключи не «сожжены»,
ограничение проявляется на батчах/частоте (честная классификация: `kind=spend` — оценка
по эвристике, а не подтверждённый дневной лимит). apinet по-прежнему 503 и «починен» не заявляется.

## 10. Диск, retention, временные артефакты

| Объект | Факт |
|---|---|
| `disk audit` до cleanup | deploy_backup 3 (14.0 GiB), db_backup 1 (4.2 GiB), facts 1 (6.8 MiB), total 18.3 GiB |
| `disk cleanup --apply` | удалён `predeploy-258229` (4 991 950 848 B, 4.6 GiB), `errors=0`, `skipped=0` |
| Осталось (keep=2) | `predeploy-258231-…db` + `pre_deploy_2.58.230_…db` (rollback 2.58.230 сохранён) |
| `df /` | 35G used / 59G avail (38%) → 36G used / 59G avail (38%) |
| Temp | `/tmp/rel231` удалён; probe-процессов/orphans нет (`pgrep` пусто); `/tmp/predeploy-*` нет |

## 11. Инциденты и процедурные отклонения (без влияния на прод-код)

1. **Попытка 1 (22:48–22:49Z) прервана на pre-deploy backup.** `VACUUM INTO` на
   read-only соединении дал `sqlite3.OperationalError: attempt to write a readonly database`.
   Скрипт остановился **до** checkout/manifest/restart; прод остался на `d86bf66d4`/2.58.230
   (подтверждено preflight'ом попытки 2: HEAD, NRestarts 0, health 200/2.58.230).
   Исправление механики: существующий SQLite backup API (как в `manage.py`); backup §3 создан им.
2. **Попытка 2 (22:49–22:53Z) остановлена моим read-gate.** Checkout `7a4d5724d` уже выполнен,
   backup создан, но проверка `ast.parse` читала `config/settings.py` без `utf-8-sig` и падала
   на BOM (`invalid non-printable character U+FEFF`). Manifest не писался, рестарта не было →
   процесс продолжал работать 2.58.230 (health 200, NRestarts 0) при уже обновлённом дереве
   ≈4.5 мин (22:49:2x–22:53:45Z). Это процедурное окно смешанного состояния, не дефект продукта:
   наблюдаемых ошибок нет, рестарт и манифест выполнены следующим шагом (gate исправлен на
   `utf-8-sig`, версия проверена и AST, и импортом).
3. **Косметика харнесса:** в собранном continuation-скрипте PowerShell here-string склеил
   последнюю строку `ls -l backups/predeploy-…db` с маркером `say STEP5_read_gate` → в логе
   один безвредный `ls: cannot access ...` (файл backup создан и верифицирован в том же прогоне,
   §3). На выкат не повлияло.
4. `EmbeddingRetriesExhausted` в тике #1 — это существующий терминал «все независимые ноги
   отказали/припаркованы», а не исчерпание 4 попыток: primary припаркован после одной 503,
   а пробы групп throttled. Наблюдение к неймингу, не новое поведение и не блокер.

## 12. Ограничения и что не заявляется

- **Google 429 `kind=spend` — внешняя деградация.** После 100 элементов fallback-группы
  припаркованы; оценка `next_allowed_at=00:05Z` — эвристика (Retry-After отсутствовал).
  Одиночный probe в 23:06 дал 200, поэтому это ограничение частоты/батча, а не «ключи кончились».
  Дальнейшее восстановление (следующий tick после 900 s throttle, ≥23:13:54Z) в этом окне
  **не наблюдалось** — честный residual, без ручного вмешательства.
- **N01:** в том же процессе после spend-429 проба не обходит credential cooldown; здесь
  восстановление опиралось на рестарт (как и описано в релизе). Универсальный self-heal не заявляется.
- **N02:** мульти-ключ на группу live не проверялся (в проде один ключ на Google-группу).
- **apinet 503 остаётся** внешним; релиз его не чинит.
- **REL231-NB02/NB03:** троттлинг пробы per-group 900 s и отметка слота до `scheduler.acquire`
  наблюдались косвенно (тик #1 без пробы); специально не форсировались.
- Окно наблюдения — 22:53:48–23:13:09Z (счётчики T2 на 23:06:26Z, финальный recheck на
  23:13:09Z). Поведение после `00:05Z`, следующие тики и дальнейший backfill — фоновая
  эксплуатация, не гейт.
- `integrity_check` (полный) для backup-копии не выполнялся (§3); `quick_check=ok`.
- `schema_migrations` rows=37 при max=48 — историческая таблица; инвариант (max=user_version=48,
  pending=[]) и отсутствие DDL подтверждены.
- Evidence-коммит — только эти два файла в локальный master (`origin/master` — другая линия,
  push не выполнялся). `progress_scope.json`/`workflow_state.md` не менялись.

## 13. Rollback

Не использовался: health/version/schema/identity совпали, новых fatal нет. Целевая точка
отката — `d86bf66d4` (2.58.230, schema 48, DDL 0); её pre-deploy копия сохранена (§3, §10).
SSH: 10 последовательных одиночных логинов (1 recon + upload/run пары + 2 read-only follow-up),
без параллельных коннектов, без неудачных auth, fail2ban не срабатывал.

## 14. ADDENDUM — read-only follow-up после tick #2 (23:15:54Z)

Один read-only SSH-сеанс, окно `23:13:00–23:15:54Z`. Без рестарта, изменений, настроек,
групп, массовых вызовов и LLM. `HEAD=7a4d5724d`, dirty 0, `NRestarts=0`,
`ActiveEnterTimestamp=22:53:48Z`, `/healthz` 200 / 2.58.231. Journal за окно: 167 строк,
0 ERROR, 0 Traceback.

### 14.1 Tick #2 — фактические строки

```
23:13:52.873 INFO  embed cache | hits=0 misses=50
23:13:54.964 WARNING embed transport error | alias=primary | provider=apinet.cloud | error=LLMServerError
23:13:54.964 WARNING embed leg parked (no alternative) | alias=primary | provider=apinet.cloud | cooldown_s=60.0
23:13:54.965 WARNING SmartModule graph backfill: embed failed — deferred (EmbeddingRetriesExhausted) | processed=0
```

Счётчики за окно: `embed transport error`=1, `embed leg parked`=1, `embed group probe recovered`=0,
`embed group probe failed/skipped`=**0**, `embed rate limit`=0, `re-embedded`=0,
`EmbeddingGroupCoolingDown`=0, `EmbeddingRetriesExhausted`=1, `embed recovery tick`=0 (лог только при
`processed>0`), 402=0. То есть во втором тике **не было ни одной попытки к Google** (ни пробы, ни батча).

### 14.2 Почему пробы не было (уточнение к §6/§12)

Код 2.58.231: 429 в `_on_error` паркует **и группу**, и **credential** на один и тот же
`delay` (`mark_credential(..., cooldown_s=delay)`) — для `kind=spend` без Retry-After это
≈4256 с, до `2026-11-22T00:05:00Z`. Поэтому:

- tick #1 (23:03:54): не прошло ни 900 s с прошлой пробы группы (`22:54:05 + 900 = 23:09:05`),
  ни credential cooldown;
- tick #2 (23:13:54): 900 s throttle уже истёк, но **credential cooldown ещё активен** →
  `_pick_credential()` не возвращает Google, а `_pick_group_probe()` отсеивает credential по
  `credential_health` до проверки троттла (поэтому строки `group probe skipped` нет) →
  честный терминал без HTTP.

Это ровно **N01** (same-process 429: проба не обходит credential cooldown), а не дефект
релиза: спина нет, лишних запросов нет, каждая логическая операция делает **одну** попытку
primary и завершается.

### 14.3 Состояние групп и backlog (read-only)

| Объект | Значение |
|---|---|
| `google_free_1` | `exhausted`, `next_allowed_at=2026-11-22T00:05:00Z`, note `parked kind=spend est=utc_day_end`, `updated_at=2026-11-21T22:54:04Z` |
| `google_free_2` | то же, `updated_at=2026-11-21T22:54:13Z` |

`updated_at` совпадают с моментом live-429 → ручных правок не было.

| Метрика | T2 `23:06:26Z` | сейчас `23:15:54Z` | Δ |
|---|---:|---:|---:|
| `graph_facts_vec` rows | 32 014 | 32 014 | 0 |
| eligible без vec | 4 660 | 4 660 | 0 |
| recent 24 h без vec | 1 454 | 1 454 | 0 |
| `EMBED_API_DEFERRED` 24 h (события / facts_text_only) | 34 / 139 | 34 / 139 | 0 |
| `EMBED_API_FAILED` 24 h | 0 | 0 | 0 |
| `vec_max_rowid` | 32 692 | 32 692 | 0 |

(`154` из evidence 2.58.230 — тот же счётчик `facts_text_only` на 18:39Z другого дня трафика;
текущее значение — 139 и оно не растёт.)

### 14.4 KNN

Новых векторов после T2 **нет** (`rowid > 32692` → 0 строк), поэтому повторный KNN не выполнялся,
и ни одного embed-вызова к провайдеру в этом сеансе не делалось (экономия квоты). Доказательство
§8 (self-hit `fact_id=32493`, rank 1, distance 0.0) остаётся в силе: данные с тех пор не менялись.

### 14.5 Классификация

- **Product mechanics: OK.** Одна попытка primary на логическую операцию, ноль обращений к
  Google при активном cooldown, ноль повторов/спина, ноль дублей записи; счётчики стабильны.
- **Backfill упёрт во внешний 429** (консервативная оценка `kind=spend` ≈71 мин), а не в дефект
  продукта. Ограничение снимется само: в `00:05Z` истекают одновременно group window и
  credential cooldown, `group_blocked()` авто-восстанавливает группу (`cooldown_expired`), и
  следующий maintenance-tick пойдёт в Google напрямую (без пробы).
- **Нужен ли ещё один passive check:** да, один — read-only после `00:10Z`, чтобы зафиксировать
  факт возобновления backfill/отсутствие 429. Это фоновая эксплуатация, не гейт и не действие
  владельца; релизных блокеров нет.
