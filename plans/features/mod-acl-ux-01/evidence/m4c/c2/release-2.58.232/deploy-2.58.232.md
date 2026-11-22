# Deploy 2.58.232 — MOD-ACL-UX-01 M4C C2 + post-deploy embedding passive check

- **Роль:** DevOps. Хост `192.255.209.205` (`vps159032-gqg`), checkout `/var/www/admin_bot`, unit `admin_bot`.
- **Время:** 2026-11-22 12:47–13:06 +12:00 (2026-11-22 00:47–01:06 UTC).
- **Авторизация:** delta review r1 `APPROVED_FOR_DEPLOY` (master `20eecb92e`), точный tip
  `462568ed7662cf5786a543bce8ecb6618e073c87`, content tip `0fcba327f`, version 2.58.232,
  schema 48 / DDL 0; base/rollback `7a4d5724d` (2.58.231).
- **Итог: DEPLOY OK.** Deployed `462568ed7` / 2.58.232, identity `verified_deployed`, health 200
  (local + public), schema 48 / DDL 0, NRestarts 0, served bytes побайтово = reviewed candidate.
  **PD-BACKFILL-01 close condition выполнена** (vec 32 364 > 32 014; missing 4 395 < 4 660;
  спина/новой 503-серии нет), но дальнейший backfill снова внешне ограничен Google 429
  `kind=spend` (группы перепаркованы до 2026-11-23T00:05Z).
- **VERIFIED не заявляется:** это deploy-stage binding; обновление карты/строк — за PM/Reviewer.
- Машинный дубль: `deploy-2.58.232.json`. Секретов, ключей, текстов фактов и пользовательских
  данных нет. `progress_scope.json` и `workflow_state.md` не изменялись.

## 1. Идентичность выката

| Поле | Факт |
|---|---|
| Deployed SHA (`git rev-parse HEAD`) | **`462568ed7662cf5786a543bce8ecb6618e073c87`** |
| Branch | `release/mod-acl-m4c2-2.58.232` (создана на хосте из authorized SHA; `origin` = тот же SHA) |
| Content tip (product/test) | `0fcba327fab8111c666501ff75d00f4c3dcefae0` |
| Product-diff `0fcba327f..HEAD` (`services web config tests tools`) | **0 файлов** (docs/evidence-only коммит) |
| `APP_VERSION` (AST, UTF-8-sig) | 2.58.231 → **2.58.232** |
| tracked dirty | 0 (pre и post) |
| Manifest `.deploy/release.json` | `deployed_sha=462568ed7…`, `version=2.58.232`, `effect=deploy`, `dirty_tracked=false`, `previous_sha=7a4d5724d…`, `previous_version=2.58.231`, `release_branch=release/mod-acl-m4c2-2.58.232`, `deployed_at=2026-11-22T00:52:21.164625Z`, `deployer=devops-258232` |
| Identity probe (`services.deploy_identity.collect_identity`) | **`code=verified_deployed`**, `deployed_sha == checkout_sha == HEAD`, `conflict=[]`, `version_provenance {runtime=manifest=2.58.232, consistent=true}`, `process_started_at=2026-11-22T00:52:22.330Z` > `deployed_at`, upstream `refs/remotes/origin/release/mod-acl-m4c2-2.58.232` = `462568ed7…` |
| Process | `MainPID=3120058`, `ActiveState=active`, `SubState=running`, `NRestarts=0`, start `2026-11-22 00:52:22 UTC`; ровно 1 bot-процесс |

## 2. Preflight (read-only, до checkout)

| Проверка | Ожидание | Факт |
|---|---|---|
| `bot_roles` built-in | 4 | **4**: `admin`, `local_admin`, `moderator`, `user` (все `is_custom=false`) |
| `bot_admins` | 3 | **3** (`admin` 1, `moderator` 2) |
| custom-роли с `section.access`/wildcard | 0 | **0** (custom-ролей всего 0) |
| S1-hardening | не требуется | **не требуется**, деплой не останавливался |

Pre-state до изменений: HEAD `7a4d5724d`, branch `release/p0-embed-postdeploy-2.58.231`,
dirty 0, `APP_VERSION=2.58.231`, unit active/running, `NRestarts=0`, MainPID 3094919,
`/healthz` local+public 200 / 2.58.231. SQLite `5 077 426 176 B` + WAL 13 806 152 B,
`user_version=48`, 130 таблиц, `schema_migrations` 37 (max 48), `quick_check=ok`.
Свободно 62 538 932 224 B (38%) — полная копия 5.08 GB выполнима.

## 3. Pre-deploy backup

| Параметр | Значение |
|---|---|
| Файл | `/var/www/admin_bot/backups/predeploy-258232-20261122T004744Z.db` |
| Размер | **5 077 651 456 B** |
| sha256 | `1512375efae56faac98416cb232940cd0e3c35efd8dc949cd2b6794a1838d4de` |
| integrity | `quick_check=ok`; `user_version=48`; pages 1 239 661 × 4096 |
| Метод | SQLite backup API из `file:local_database.db?mode=ro`, elapsed 124.8 s |
| Rollback-копия 2.58.231 | `predeploy-258231-20261121T224900Z.db` (5 064 642 560 B) — **сохранена** |
| Владелец | `adminbot:adminbot` (repo/backups — пользователь `adminbot`) |

Полный `integrity_check` не выполнялся (`quick_check=ok`); релиз не меняет данные/DDL.

## 4. Порядок выката

1. `git fetch --prune origin`; `origin/release/mod-acl-m4c2-2.58.232` = `462568ed7…` (проверено до checkout).
2. Backup §3 → `git checkout -B release/mod-acl-m4c2-2.58.232 462568ed7…`; нормализованы
   владелец/права tracked-файлов и `.git` (`adminbot:adminbot`, `a+r`).
3. Проверки до рестарта: HEAD/`dirty=0`/product-diff=0/`APP_VERSION=2.58.232`.
4. `tools/release_manifest.py --deployer devops-258232` → manifest §1, затем
   `systemctl restart admin_bot` (00:52:22Z, rc=0).
5. `.env`, persisted settings, chat overrides, ключи, модель, промпты, флаги, индексы не менялись;
   reindex/mass backfill/forced 503 не запускались.

## 5. Health / schema / journal

| Проверка | Результат |
|---|---|
| Local `127.0.0.1:8000/healthz` | 200 `{"status":"ok","version":"2.58.232"}` (и в финальном снимке) |
| Public `https://admin-bot.duckdns.org/healthz` | 200 / 2.58.232 (с хоста и независимо с Windows) |
| Schema | `user_version=48` pre==post; 130 таблиц; `schema_migrations` 37 / max 48; `quick_check=ok`; WAL 304 912 B |
| DDL | journal: `migrations: start \| current user_version=48 \| pending=[]` → `complete \| user_version=48 \| total 0.0s` → **0 DDL** |
| Journal (с 00:52:22Z, 385 строк) | **0 Traceback, 0 CRITICAL/FATAL, 0 ERROR** |
| Journal окно до 01:03Z (758 строк) | 0 Traceback; embed-строки — см. §7 |
| `NRestarts` | 0 (без автоперезапусков) |

## 6. Served bytes (local == public)

| URL | Размер | sha256 | Комментарий |
|---|---:|---|---|
| `/web/app.js` | 2 573 398 | `38b895d6922fa64663e3215fba44f567e6937fc63508d1bbfcbb1f0e0488d0d9` | байт-в-байт = git-блоб `462568ed7` |
| `/web/index.html` | 1 483 180 | `4e65f1d4a91021b60e38f5c96b61c57016a3881593f48ac1c1fc3dd3849106e5` | 18× `?v=2.58.232`, 0× `2.58.231`, 0× `__APP_VERSION__`; reverse-substitution → git-блоб `d26f2d90…` |
| `/web/static/app.css` | 523 708 | `9e29e5a49102854da01a492fa79e03657391fd3b592d07c8ae44f3cfba678bd6` | байт-в-байт = git-блоб |
| `/static/app.css` (effective) | 523 694 | `10857382878762b4af2e67fe792ab825c2ec87027812fa29fd6bd016d6707b83` | 2 version-подстановки, −14 B (комментарий) |

Локальные (host `127.0.0.1:8000`) и публичные (`https://admin-bot.duckdns.org`) ответы дали
**идентичные** размеры и sha256. Продуктовые байты идентичны reviewed-кандидату; C2 UI
(`previewResourceSuggestions`/«Проверить доступ») входит в эти же `app.js|index.html|app.css`.
Auth-вызовов не делалось.

## 7. C2 GET mounted (no initData)

| Endpoint | local | public |
|---|---|---|
| `GET /api/access/effective` | **401** | **401** |
| `GET /api/access/chats/-1002661910336/param_permissions` | **401** | **401** |
| `GET /api/access/chats/-1002661910336/admins` | **401** | **401** |

Маршруты смонтированы (не 404/405), без initData отдают 401.

## 8. Сохранность настроек/ACL (PostgreSQL, read-only)

`md5(string_agg(row::text))` pre (00:47–00:48Z) vs post (00:56Z) — **идентичны**:

| Таблица | Строк | md5 pre = post |
|---|---:|---|
| `bot_settings` | 548 | `ecb33edcd2417e34d38ff6b8f8e60214` |
| `chat_profiles` | 3 | `f176da8ebc20418ce31f8b69399dad29` |
| `prompt_revisions` | 192 | `dc543aba8235586bddf1a4c0c6aff290` |
| `prompt_activations` | 190 | `295998acd2d5bb63e25953eb0c64f7be` |
| `bot_roles` | 4 | `5446e7d4e1b3dbbb2620b900e3bd976f` |
| `bot_admins` | 3 | `894309cda0acae0c1b48b54769e164ab` |
| `chat_admins` | 1 | `31d503dd97f6dff2649b6b18d25bd7c3` |

Значения совпадают с C1-деплоем 2.58.229 — релиз ничего не менял. `.env` sha256
`a490fc0c814143a7e710b03d70ffe6bc13b7b4165cfebd6a8ba59f422a9fe916` pre==post.
Embedding-профили (effective из PG): `primary` `https://apinet.cloud/v1`,
`fallback_1`/`fallback_2` `https://generativelanguage.googleapis.com/v1beta/openai`,
модель `gemini-embedding-001`; ключи всех трёх слотов present (hot), значения не читались
в evidence и не печатались.

## 9. Embedding passive check — T0/T1/T2 и группы

| Метрика | T0 `00:47:44Z` (2.58.231) | T1 `00:56:50Z` (≈+4.5 мин после restart) | T2 `01:03:01Z` (после tick) |
|---|---:|---:|---:|
| `graph_facts` total / eligible | 36 561 / 29 690 | 36 561 / 29 690 | 36 646 / 29 775 |
| `graph_facts_vec` rows | 32 164 | **32 364** | **32 364** |
| eligible без vec | 4 510 | **4 310** | **4 395** |
| recent 24 h без vec | 1 437 | 1 431 | 1 495 |
| `vec_max_rowid` | 32 842 | 33 042 | 33 042 |
| `EMBED_API_DEFERRED` 24 h (события / facts) | 32 / 134 | 30 / 128 | 26 / 107 |
| `EMBED_API_FAILED` 24 h | 0 | 0 | 0 |
| `EMBED_API_DEFERRED` за 15 мин | 0 | 0 | 0 |

T2 минус T0: **+200 векторов**, missing −115 (200 записано, 85 новых eligible фактов
добавилось за окно). `smart_archive` остаётся пустым (source empty) — не менялся.

**Состояние `embedding_quota_state` (read-only).** До деплоя `google_free_1`/`google_free_2`
были `exhausted`, `next_allowed_at=2026-11-23T00:05Z`, `updated_at=00:14:05Z/00:14:06Z`
(предыдущий процесс успел получить 429 и перепарковать группы — ожидаемого
`cooldown_expired` в 00:05Z не произошло). После рестарта обе группы **восстановлены
probe'ом** и снова перепаркованы тем же внешним 429 в `00:52:42Z/00:52:52Z`, снова
`next_allowed_at=2026-11-23T00:05Z`, note `parked kind=spend est=utc_day_end`.
Строки `fallback_1`/`fallback_2`/`primary`/`unknown` — исторические (октябрь), не менялись.

**Фактические строки журнала:**

```
00:52:33.903 WARNING embed group probe recovered | group=google_free_1 | alias=fallback_1 | items=50
00:52:43.537 WARNING embed group probe recovered | group=google_free_2 | alias=fallback_2 | items=50
00:52:52.220 INFO    SmartModule graph backfill: re-embedded 200 facts
01:02:27.197 INFO    SmartModule: embedding index serviceable | index=graph_facts_vec | class=ADMITTED_COMPATIBLE
01:02:28.966 WARNING embed transport error | alias=primary | provider=apinet.cloud | error=LLMServerError
01:02:28.966 WARNING embed leg parked (no alternative) | alias=primary | cooldown_s=60.0
01:02:28.966 WARNING SmartModule graph backfill: embed failed — deferred (EmbeddingRetriesExhausted) | processed=0
```

Первый maintenance-tick наступил по расписанию (`interval[0:10:00]`, 01:02:26Z). Он сделал
**одну** попытку primary (apinet 503 → park 60 s); Google-группы отсечены credential
cooldown'ом/429, поэтому `processed=0` — без спина, без серии 429 и без новых 503.
Окно 00:52–01:03: `transport error`=2, `leg parked`=2, `rate limit`=2 (оба — startup-батч
Google), `group probe recovered`=2, `re-embedded`=1 (+200), `Traceback`=0.

## 10. Реальный вектор + KNN (stored vector, без API-вызова)

Новый факт `fact_id=32843` (`rowid` 32 843 > T0 max 32 842) — вектор записан backfill'ом.
KNN по **сохранённому** вектору (`SELECT embedding … WHERE rowid=?` → `MATCH ? AND k=5`),
текст и ключи не печатались:

| rank | fact_id | distance |
|---:|---:|---:|
| 1 | **32 843** | **0.0** |
| 2 | 32 845 | 0.064926 |
| 3 | 32 885 | 0.080452 |
| 4 | 32 844 | 0.089346 |
| 5 | 32 886 | 0.089439 |

`hit_self=true`, `rank_self=1` — записанный вектор лежит в том же пространстве, что и
соседние свежие векторы (семантическая проверка на прод-данных, без внешнего вызова).

## 11. Bounded live alias probe (один POST на ногу)

| Alias | Host | HTTP | Vector | Dims | MSI | Latency |
|---|---|---:|---:|---:|---|---:|
| `primary` | `apinet.cloud` | **503** (`LLMServerError`, «No available channel…») | — | — | — | 1 604 ms |
| `fallback_1` | `generativelanguage.googleapis.com` | **200** | 3072 | 3072 | `e540d4ad890e121d` | 383 ms |
| `fallback_2` | `generativelanguage.googleapis.com` | **200** | 3072 | 3072 | `e540d4ad890e121d` | 409 ms |

Active generation: gen 1, `active`, provider `generativelanguage.googleapis.com`,
`gemini-embedding-001`, dims 3072, fingerprint `96f80838f683e1cb…`, config_revision
`adopt1:e540d4ad890e121d:a93485483697c3c3:12:1.000000:1.000000:1.0000:1792734815`.
`admission_recorded` = `ADMITTED_COMPATIBLE` (`space=e540d4ad890e121d`,
`conn=a93485483697c3c3`, checked=12, mean=min=hit5=1.0); `current_msi == active_msi` →
`msi_match=true`, PCI профиля `a93485483697c3c3`. **apinet 503 остаётся внешним и не «починен».**

## 12. Диск / retention / временные артефакты

| Объект | Факт |
|---|---|
| `df /` до / после | 62 538 932 224 B avail (38%) → 62 472 957 952 B (38%) |
| `disk cleanup` dry-run | 1 кандидат: `pre_deploy_2.58.230_20261121T182912Z.db` (5 018 116 096 B), `reason=deploy_keep_newest_2` |
| `disk cleanup --apply` | `deleted=1`, `bytes_freed=5 018 116 096` (4.7 GiB), `skipped=0`, `errors=0` |
| Осталось (keep=2) | `predeploy-258232-…db` + `predeploy-258231-…db` (rollback 2.58.231), ежедневный `local_database_20261122.db`, `facts_20261122.txt` |
| Temp | `/tmp/rel232` удалён; probe-процессов/orphans нет; на проде не осталось копий/выгрузок этой проверки |

## 13. Rollback

Не использовался: health/version/schema/identity/served-bytes совпали, новых fatal нет.
Точка отката — `7a4d5724da04fd34821584717d63657f6fc53a50` (2.58.231, schema 48/DDL 0);
её pre-deploy копия сохранена (§3, §12). Данные/settings/ключи/флаги не менялись —
data-action при откате не нужен.

## 14. PD-BACKFILL-01 — close condition

- `graph_facts_vec` = **32 364 > 32 014** ✓
- eligible missing = **4 395 < 4 660** ✓ (и уже на T0 было 4 510 — дренаж 00:14Z до деплоя)
- Спина нет: одна попытка primary на операцию, каждая Google-группа — одна проба на старте,
  `processed=0` на тике, `Traceback=0`, новых 503-серий нет ✓
- **Условие закрытия выполнено.** Остаточное ограничение внешнее: Google снова отдал 429
  `kind=spend`, группы перепаркованы до `2026-11-23T00:05Z`; полный дренаж 4 395 фактов
  в этом окне не наблюдался и вручную не форсировался (без reindex, без правки групп/ключей).

## 15. Findings / процедурные замечания

| ID | Влияние | Статус |
|---|---|---|
| `REL232-F1` | +3 TypeError матрицы `ui_round1025_matrix` только на stub `{}`; реальный `/api/roles/tree` всегда отдаёт `sections` | non-blocking, stub-only; не блокер, код не менялся |
| `REL232-F2` | assembly/runbook указывают sha256 review/contract, не совпадающие с blob'ами. Фактически проверено: `review-r1.md` sha256 `e3cfdef1…a0544` (34 191 B), `c2-contract-2026-11-22.md` sha256 `4db672d7…a1ea` (73 195 B); commit/path/blob SHA-1 верны | non-blocking evidence accuracy; деплой не затронут |
| `REL232-F3` | `[object Object]` в raw detail-строке preview-ошибок 403/503/404/422; title/hint корректны | cosmetic, BACKLOG_ONLY (C3/next patch) |
| `BL-REL-229-01` | tab-strip 390/320 шире контейнера (C1 visual polish) | существующий backlog, не воспроизводился этим прогоном |
| `PG-COMPARE-WARN` | `pg_probe.py post` не смог машинно сравнить с pre-файлом: `/tmp/rel232` создан root (755), `adminbot` не смог записать `pg_pre.json` → `FileNotFoundError`; в pre и post — `WRITE_WARN:PermissionError` | процедурное, без влияния на прод: равенство digest'ов подтверждено сравнением двух фактических JSON-выводов (§8), все 7 md5 совпадают |
| `SCRATCH-INFO` | T0 `vec_rows`=32 164 > 32 014 из evidence 2.58.231: между 23:15Z и 00:47Z предыдущий процесс успел записать +150 (перепарковка 00:14Z) | учтено в §9, не дефект |

## 16. Ограничения и что не заявляется

- Это deploy-stage binding: карта/строки `MAC-S8-520`, `MAC-S8-PREV-01` не переводились в
  VERIFIED этим прогоном — это решение PM/Reviewer.
- C2 read-only live-проверка в TMA (реальный non-global актор, SCN-01) остаётся **RFL**;
  owner QA не назначается. UI-поведение подтверждено byte-identity к reviewed-кандидату и
  e2e-прогонами сборки, не новым интерактивным прогоном на проде.
- Served-byte identity и health проверены на public HTTPS с двух сторон и локально; C2 UI
  в браузере на проде не открывался (нет live initData/non-global сессии).
- Полный `integrity_check` backup-копии не выполнялся (`quick_check=ok`).
- `schema_migrations` 37 строк при max 48 — историческая таблица; инвариант
  (max = `user_version` = 48, `pending=[]`, 0 DDL) подтверждён.
- Google 429 `kind=spend` — внешняя деградация, оценка `next_allowed_at` эвристическая
  (Retry-After отсутствовал); apinet 503 — внешний, релизом не чинился.
- SSH: 1 recon + 1 основной сеанс, без параллельных коннектов, без неудачных auth,
  fail2ban не срабатывал.
- `requirements_gate.py check --stage release --candidate 462568ed7 --deployed-commit 462568ed7`
  механически красный: `stage=release inventory=279 manual=102 scoped=288 errors=290`.
  Это состояние **всей карты** MOD-ACL-UX-01 (множество PENDING/REVIEW строк вне C2), а не
  дефект этого деплоя; согласуется с `proof_limitations` delta-review. Скоуп-релиз авторизован
  delta review `APPROVED_FOR_DEPLOY`; карту не менял.
