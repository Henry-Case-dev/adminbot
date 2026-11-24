# Deploy 2.58.243 — VMQ-MEM RC1–RC7 (code-only)

- **Роль:** DevOps (subagent). Хост `192.255.209.205` (`vps159032-gqg`),
  checkout `/var/www/admin_bot`, unit `admin_bot` (user `adminbot`).
- **Окно:** `2026-11-24T16:01:11Z` (recon) — `2026-11-24T16:28:00Z` (финальные
  проверки).
- **Авторизация:** независимое delta-ревью
  `plans/features/vmq-onto-01/evidence/release-2.58.243/delta-review-r1.md`
  (release worktree, untracked) sha256
  `0ecfc45ad7ba0e72cadbeb56423e16565579a7d63a0783a89602d57098fc4b76`
  = **`APPROVED_FOR_DEPLOY`**, candidate/tip
  `10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6`, blocking findings **0**,
  non-blocking `VMQ243-R1-N01/N02` (docs/proc, backlog). Rows
  `VMQ-MEM-02/03/04`.
- **Итог:** **DEPLOY OK**. Выложен ровно
  `10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6` (detached, tree
  `28aff208fa4641d4ac1800d993fc40e0cc4af13d`; product-дерево
  `d340bf473e9c7742ca00e019713114c33d56aa21` = test-alignment tip),
  версия **2.58.243**. Rollback — code-only `ff226ca0a` (2.58.242).
- **Режим:** code-only. DDL 0 (схема побайтно равна pre-deploy backup),
  миграций 0, флагов 0, данных не мигрировали, `requirements.txt` не менялся
  (`pip install` не требовался).
- **SSH (fail2ban-дисциплина):** 6 одиночных подключений без ретраев:
  `16:01` (recon), `16:03` (backup+checkout+manifest+restart), `16:09`
  (postdeploy + RC2/RC3), `16:26` (устранение зависшего sidecar + 31 тест +
  journal + disk cleanup), `16:27`/`16:28` (семантический KNN: два прогона,
  первый — баг собственного probe, не продукта). Auth-фейлов 0.

```json
{
  "release": "2.58.243",
  "slice": "VMQ-MEM-RC1-RC7",
  "rows": ["VMQ-MEM-02", "VMQ-MEM-03", "VMQ-MEM-04"],
  "deploy_mode": "code-only",
  "authorization": {
    "delta_review": "plans/features/vmq-onto-01/evidence/release-2.58.243/delta-review-r1.md",
    "delta_review_sha256": "0ecfc45ad7ba0e72cadbeb56423e16565579a7d63a0783a89602d57098fc4b76",
    "verdict": "APPROVED_FOR_DEPLOY",
    "blocking_findings": 0,
    "nonblocking": ["VMQ243-R1-N01", "VMQ243-R1-N02"]
  },
  "deployed": {
    "sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
    "tree": "28aff208fa4641d4ac1800d993fc40e0cc4af13d",
    "product_tree": "d340bf473e9c7742ca00e019713114c33d56aa21",
    "checkout_mode": "detached",
    "dirty_tracked": 0,
    "version": "2.58.243",
    "base_rollback_sha": "ff226ca0ae187e8f41fa6cbb3de5317bdcce8f6e",
    "base_version": "2.58.242",
    "manifest": {
      "deployed_at": "2026-11-24T16:07:06.235924Z",
      "deployed_sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
      "previous_sha": "ff226ca0ae187e8f41fa6cbb3de5317bdcce8f6e",
      "previous_version": "2.58.242",
      "dirty_tracked": false,
      "effect": "deploy",
      "release_branch": "release/vmq-rc-2.58.243",
      "version": "2.58.243"
    },
    "restart_at": "2026-11-24T16:07:06Z",
    "main_pid": 3904044
  },
  "delta": {
    "files": 85, "services": 6, "tests": 8, "evidence": 36,
    "bump": 32, "test_alignment": 1, "release_evidence": 2,
    "migrations": 0, "web": 0, "requirements": 0, "flags": 0,
    "config": "config/settings.py — только APP_VERSION (bump)"
  },
  "preflight": {
    "head": "ff226ca0ae187e8f41fa6cbb3de5317bdcce8f6e",
    "branch": "HEAD (detached)", "dirty_tracked": 0,
    "health": {"local": "2.58.242", "public": "2.58.242"},
    "service": {"active": "active", "nrestarts": 0, "main_pid": 3878026,
                "exec_start": "2026-11-24T14:13:46Z", "procs": 1},
    "db_bytes": 5943062528,
    "disk_avail_bytes": 54035447808,
    "target_sha_present": false,
    "target_fetched_from_origin": true
  },
  "backup": {
    "path": "backups/predeploy-258243-20261124T160301Z.db",
    "bytes": 5943320576,
    "sha256": "177503513a53cbf34c430da17690e67f61427b1454a34607f10c9e458ba8cf3c",
    "quick_check": "ok", "user_version": 48, "tables": 130,
    "schema_migrations": "37/48", "graph_facts": 39839,
    "mca_episodes": 265, "schema_sha16": "93fe8dba8ba2f34b",
    "mode": "connection_backup (VACUUM INTO отвергнут на read-only source)",
    "elapsed_s": 122.7, "owner_mode": "adminbot:adminbot 600"
  },
  "post": {
    "health": {"local": "2.58.243", "public": "2.58.243", "http": 200},
    "service": {"active": "active", "nrestarts": 0, "main_pid": 3904044,
                "exec_start": "2026-11-24T16:07:11Z", "procs": 1},
    "identity": {
      "code": "verified_deployed", "reason": "",
      "deployed_sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
      "checkout_sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
      "version_provenance": {"runtime": "2.58.243",
                             "manifest": "2.58.243", "consistent": true},
      "dirty": false, "conflict": [],
      "process_started_at": "2026-11-24T16:07:11.130000Z"
    },
    "sqlite": {"user_version": 48, "tables": 130,
               "schema_migrations": "37/48",
               "schema_sha16": "93fe8dba8ba2f34b",
               "ddl": 0, "schema_identical_to_backup": true},
    "served": {
      "app_js_bytes": 2676044,
      "app_js_sha256": "52be44385c3fcddffa8f8c44c67555a6080dec8fe87a7972d58e536c264ae809",
      "disk_local_public_equal": true,
      "index_pins": "app.css?v=2.58.243, app.js?v=2.58.243",
      "web_root": 200, "root_slash": 307, "api_config_unauth": 401
    },
    "journal": {
      "restart_window_initial": {"lines": 209, "error": 0, "critical": 0,
                                 "traceback": 0, "exception": 0},
      "since_restart_final": {"lines": 1531, "error": 2, "critical": 0,
                              "traceback": 0, "exception": 0,
                              "release_markers": 0},
      "errors": "2 × services.anticliche_worker (wikipedia sources_unavailable/fetch_error) — pre-existing class, documented in 2.58.242 baseline"
    }
  },
  "release_specific": {
    "episodes": {
      "mca_episodes": 265, "by_chat": [[-1002661910336, 263], [134812796, 1], [527255716, 1]],
      "years": {"2022": 2, "2023": 144, "2024": 92, "2025": 9, "2026": 18},
      "mca_stories": 265, "mca_story_episode_links": 265, "lore_stories": 16,
      "graph_facts": 39839, "smart_messages_live": 2111101
    },
    "rc2_ranked_window": {
      "query": "что известно о конфликте Корсара с Олей в 2025 году?",
      "target_60823_exists": true,
      "old_time_order": {"target_position": null, "years": [2025],
                         "ms": 1970.4},
      "new_rank": {"target_position": 2, "target_top8": true,
                   "target_top16": true, "years": [2025],
                   "runs_ms": [696.8, 145.9, 103.1], "p50_ms": 145.9}
    },
    "rc3_period_slots": {
      "explicit_year": {"rows": 12, "years": {"2025": 12},
                        "out_of_year_dropped": 11,
                        "out_of_year_candidates": 11,
                        "year_fallback": 0, "breadth_cap": 11,
                        "period_message_candidates": 12,
                        "period_message_candidates_reason": "fact_only_consumer",
                        "selection_kept": 20, "ms": 1546.9},
      "current_state": {"query": "что сейчас происходит с ботом?",
                        "rows": 12, "years": {"2026": 12},
                        "breadth_reason": "thin_base", "breadth_cap": 2,
                        "out_of_year_dropped": 0}
    },
    "semantic_knn": {
      "smart_archive_rows": 0,
      "smart_archive_message_knn_hits": 0,
      "smart_archive_note": "message-archive embeddings пусты (0 строк) — продуктовое состояние, не регресс релиза",
      "fact_index": {"graph_facts_vec": 39952, "graph_facts_vec_chat": 38017,
                     "schema": "int8"},
      "embed": {"ok": true, "dim": 3072,
                "primary": "apinet.cloud 503 (No available channel for gemini-embedding-001)",
                "fallback": "OK (profile fallback_1)", "ms": 11070.7},
      "knn": {"k": 8, "rows": 8, "years": [2026],
              "distances": [88.9326, 89.4427, 89.8276, 90.3438,
                            90.3715, 90.4489, 90.4544, 90.7414],
              "chat_scope": [-1002661910336], "ms": 72.3}
    },
    "reserve_fallback": {
      "before": {"quantum_draws": 5399, "pseudorandom_draws": 44,
                 "reserve_remaining": 2102,
                 "provider_reserve": {"ibm_quantum": 0, "anu": 1079, "lfdr": 1023},
                 "prng_active": false, "last_fallback_reason": null},
      "after": {"quantum_draws": 5399, "pseudorandom_draws": 44,
                "reserve_remaining": 2102,
                "provider_reserve": {"ibm_quantum": 0, "anu": 1079, "lfdr": 1023},
                "prng_active": false, "last_fallback_reason": null,
                "anu_state": "active", "lfdr_state": "unverified",
                "ibm_state": "provider_unconfigured",
                "ibm_key_present": false, "ibm_crn_present": false,
                "ibm_jobs": [], "quota": {"success": 6, "failed": 0,
                                          "unknown": 0, "manual_checks": 0}},
      "errors": "auth/quota/transport — 0 в journal; apinet 503 — внешний fallback embedding, не QRNG"
    },
    "focused_tests": {"files": 7, "passed": 31, "elapsed_s": 4.80}
  },
  "settings_preserved": {
    "pg_tables": 10, "pg_rows": 995,
    "digest": "1c1df529a1deb154120b0c0c7c99445e56ae5be00c8e0bdc7d2ef5234f98b36e",
    "max_touch": {
      "bot_settings.updated_at": "2026-11-23T18:56:42Z",
      "prompt_revisions.created_at": "2026-11-17T10:20:58Z",
      "prompt_activations.created_at": "2026-11-17T10:20:58Z",
      "personas.updated_at": "2026-09-13T10:46:34Z",
      "chat_profiles.updated_at": "2026-11-24T13:45:39Z"
    },
    "note": "все MAX(touch) раньше deploy 16:07Z → сброса/записи настроек, профилей и промптов при выкате не было; прямой before-digest в этой сессии не снимался, набор таблиц 2.58.242 (1695 строк) отличается"
  },
  "disk": {
    "avail_before": 54035447808,
    "cleanup_deleted": "predeploy-258241-20261124T115812Z.db",
    "cleanup_freed_bytes": 5609562112,
    "deploy_pool_keep": 2,
    "deploy_pool_remaining": ["predeploy-258242-20261124T140248Z.db",
                              "predeploy-258243-20261124T160301Z.db"],
    "avail_final": 53694103552,
    "audit_total_before_cleanup": 22620485423,
    "own_temp_files": 0
  },
  "deviations": [
    "VACUUM INTO на read-only source отвергнут (attempt to write a readonly database) — backup выполнен Connection.backup(pages=4096) по runbook; 122.7 s",
    "message-archive semantic smoke дал 0 hits: smart_archive=0 строк (продуктовое состояние); семантическая проба выполнена по production fact-vector index graph_facts_vec (39952)",
    "embedding primary apinet.cloud вернул 503 No available channel; существующая fallback-нога ответила (dim 3072) — внешнее состояние провайдера, не регресс; auth-ошибок нет",
    "2 pre-existing ERROR services.anticliche_worker (wikipedia fetch) в journal — тот же класс, что в baseline 2.58.242",
    "первый verify-прогон завис из-за незакрытого aiosqlite соединения в собственном sidecar (KNN-блок упал до finally); процесс 3905200 убит, production-бот не затронут; повторный прогон чист",
    "RC3 probe hardcoded pass-литералы expect 10 dropped/cap, фактические данные дают 11/11 (совпадает с remeasure-2026-11-25); поведение корректно, литералы устарели",
    "delta-review-r1.md лежит untracked в release worktree и не входит в deployed tree; authorization reference, не артефакт выката"
  ],
  "not_verified": [
    "аутентифицированные TMA HTTP-пути (/api/config запись, direct turn) — только 401-граница",
    "реальный Telegram/Writer-ответ и production p95 retrieval",
    "здоровье primary embedding-ноги (503 в момент проверки; fallback сработал)",
    "IBM/QPU hardware (провайдер не сконфигурирован; paid jobs 0)",
    "smart_archive message-KNN (индекс пуст — продуктовое состояние)",
    "полный тестовый набор — только 31 focused RC-тест на deployed SHA"
  ],
  "rollback": {
    "executed": false,
    "code_only_sha": "ff226ca0ae187e8f41fa6cbb3de5317bdcce8f6e",
    "base_version": "2.58.242",
    "ddl": 0, "migrations": 0, "flags": 0, "data_migration": false,
    "backup_sha256": "177503513a53cbf34c430da17690e67f61427b1454a34607f10c9e458ba8cf3c"
  },
  "verdict": "DEPLOY_OK"
}
```

## 1. Preflight (`16:01Z`, read-only)

| Проверка | Значение |
|---|---|
| HEAD / branch | `ff226ca0a…` / detached (`HEAD`) |
| tracked dirty | **0** |
| unit | `active/running`, `NRestarts=0`, MainPID `3878026`, exec start `14:13:46Z`, **1** процесс |
| `/healthz` local + public | 200 `2.58.242` / 200 `2.58.242` |
| SQLite | `user_version=48`, 130 таблиц, миграции `37/48`, `graph_facts=39839`, `mca_episodes=265` |
| Эпизоды по годам | 2022:2, 2023:144, 2024:92, 2025:9, 2026:18 |
| БД / диск | 5 943 062 528 B; avail `54 035 447 808 B` |
| `.deploy/release.json` (до) | `ff226ca0a` / 2.58.242, `previous_sha=3f42cfdd1` |
| deploy-пул до | `predeploy-258241`, `predeploy-258242`, daily `local_database_20261124.db` |
| target SHA | на хосте отсутствовал → `git fetch --prune origin` подтянул `release/vmq-rc-2.58.243` |

## 2. Pre-deploy backup

| Параметр | Значение |
|---|---|
| Путь | `backups/predeploy-258243-20261124T160301Z.db` |
| Байты | **5 943 320 576** |
| sha256 | `177503513a53cbf34c430da17690e67f61427b1454a34607f10c9e458ba8cf3c` |
| Integrity | `quick_check=ok`, `user_version=48`, 130 таблиц, `37/48`, `graph_facts=39839`, `mca_episodes=265` |
| Схема | `schema_sha16=93fe8dba8ba2f34b` (критерий DDL 0) |
| Владелец/режим | `adminbot:adminbot 600` |
| Метод | `Connection.backup(pages=4096)` из `mode=ro`; `VACUUM INTO` отвергнут SQLite как запись в read-only source; **122.7 с** |

## 3. Выкладка

| Шаг | Результат |
|---|---|
| `git fetch --prune origin` | rc=0; появилась `release/vmq-rc-2.58.243` |
| `git cat-file -t 10f7c0f5e` | `commit` |
| `git checkout --detach 10f7c0f5e` | rc=0; HEAD=`10f7c0f5e`, tree=`28aff208…` |
| tracked dirty после checkout | 0 |
| Дельта `ff226ca0a..HEAD` | **85** файлов; `migrations/` 0; `web/` 0; `requirements` 0; `config/` 1 (`settings.py`, только `APP_VERSION`) |
| `APP_VERSION` | `2.58.243` |
| `web/app.js` | 2 676 044 B, sha256 `52be4438…ae809` (web-дельта 0) |
| `tools/release_manifest.py --effect deploy` | rc=0, `deployed_at=16:07:06.235924Z`, `previous=ff226ca0a/2.58.242`, `dirty=false` |
| `systemctl restart admin_bot` | rc=0; health 200 `2.58.243` с ~5-й секунды |

## 4. Post-deploy: базовые проверки

| Проверка | Результат |
|---|---|
| `/healthz` local / public | 200 `2.58.243` / 200 `2.58.243` |
| Service | `active`, **`NRestarts=0`**, MainPID `3904044`, exec start `16:07:11Z`, **1** процесс |
| Identity (in-process `collect_identity`, реальный process start) | `code=verified_deployed`, `reason=""`, `deployed_sha == checkout_sha == 10f7c0f5e…`, `runtime=manifest=2.58.243`, `consistent=true`, `dirty=false`, `conflict=[]`, sources включают `process_start` |
| SQLite | `user_version=48`, 130 таблиц, `37/48`, `schema_sha16=93fe8dba…` == backup → **DDL 0** |
| Journal, первое окно после restart | 209 строк; **0 ERROR, 0 CRITICAL, 0 Traceback, 0 Exception** |
| Journal, полное окно до `16:26Z` | 1531 строка; **2 ERROR** (pre-existing `anticliche_worker`, wikipedia), 0 CRITICAL, 0 Traceback; release-маркеров (`ranked message window failed`, `legacy facade read failed`, `story anchor bridge read failed`, `episode retrieval failed`) — **0** |
| `/web/app.js` | 2 676 044 B, sha256 `52be4438…ae809` — **disk == local == public** |
| `/web/index.html` | `app.css?v=2.58.243`, `app.js?v=2.58.243` |
| `/web/` / `/` | 200 / 307 |
| `/api/config` без auth | **401** `{"detail":"missing init data"}` |

## 5. Release-specific (блокирующее для binding)

### 5.1 Эпизоды и retrieval

Живые счётчики (read-only): `mca_episodes=265` (263 основной чат, 1 и 1 в двух
других), `mca_stories=265`, `mca_story_episode_links=265`, `lore_stories=16`,
`graph_facts=39 839`, `smart_messages=2 111 101`. Годы эпизодов: 2022:2,
2023:144, 2024:92, 2025:9, 2026:18.

**RC2 (explicit-year ranked window)** на pre-deploy backup (immutable
read-only), production-код deployed SHA: target `msg 60823` существует;
старый `order=time` его **не содержит** (ids декабрьских 620877…), новый
`rank` внутри окна ставит target на **позицию 2** во всех 3 прогонах,
top-8/16 = true, годы только `{2025}`, p50 **145.9 ms** (103.1–696.8,
первый прогон холодный). PASS 4/4.

**RC3 (period slots + capacity)** на том же backup: explicit-year запрос —
**12 строк, все 2025**; `base_out_of_year_dropped=11/11`,
`base_year_fallback=0`, `breadth_cap=11`, `period_message_candidates=12`
(`fact_only_consumer`), `selection_kept=20`, 1546.9 ms. Current-state запрос —
**12 строк, все 2026**, `out_of_year_dropped=0`, `breadth_reason=thin_base`,
`breadth_cap=2`, `selection_kept=3`. Hardcoded probe-литералы ожидают 10
dropped/cap — фактические данные дают 11 (как в remeasure-2026-11-25);
поведение корректно, литералы устарели.

### 5.2 Year-scoped поведение (наблюдение)

- Старый явный год **не подменяется текущим**: все 12 отобранных строк —
  2025, 11 кандидатов другого года отброшены с кодом out-of-year.
- Текущее состояние **не выдаёт старый факт за текущий**: все 12 строк — 2026;
  старых строк в выдаче нет.
- Целевое сообщение 2025 года достижимо и ранжируется (позиция 2), а не
  вытесняется декабрьскими сообщениями.

### 5.3 Semantic retrieval smoke

`smart_archive` (message-эмбеддинги) — **0 строк**, поэтому message-KNN дал 0
hits; это продуктовое состояние, не регресс. Семантическая проба выполнена по
production fact-vector index `graph_facts_vec`: **39 952** вектора (38 017
основного чата), int8-схема. Реальный embed (dim **3072**) и KNN: **8 строк**,
все **2026**, chat-scope только `-1002661910336`, distance 88.93–90.74,
KNN **72.3 ms**. Embedding primary `apinet.cloud` вернул **503** («No available
channel for gemini-embedding-001»), существующая fallback-нога ответила
успешно; auth-ошибок нет.

### 5.4 Reserve / fallback

До рестарта (`16:01Z`, pre-deploy snapshot) и после (`16:10Z`, live
read-only): quantum draws **5399 → 5399**, pseudorandom **44 → 44**,
reserve **2102 → 2102** (ANU **1079**, LfDr **1023**, quarantined 0),
`prng_active=false`, `last_fallback_reason=null`, fallback order
`[anu, lfdr]`, ANU active, LfDr unverified, IBM `provider_unconfigured`
(key/CRN отсутствуют, jobs `[]`). Квота: success 6, failed 0, unknown 0,
manual 0. Auth/quota/transport-ошибок в journal нет. Счётчики не сброшены,
скрытого PRNG нет.

### 5.5 Тесты

31 focused RC-тест на deployed SHA: **31 passed in 4.80s**
(`tests/test_vmq_mem_rc{1,2,3,4,5a,6a,7}_*.py`).

## 6. Сохранность настроек/профилей/промптов

Read-only digest PostgreSQL по 10 таблицам (995 строк):
`1c1df529a1deb154120b0c0c7c99445e56ae5be00c8e0bdc7d2ef5234f98b36e`.
Все `MAX(touch)` раньше deploy: `bot_settings.updated_at=2026-11-23
18:56:42Z`, `prompt_revisions/activations.created_at=2026-11-17`,
`personas.updated_at=2026-09-13`, `chat_profiles.updated_at=2026-11-24
13:45:39Z` (< 16:07Z). Сброса/записи при выкате не было. Прямой before-digest
в этой сессии не снимался; набор таблиц 2.58.242 (1695 строк) отличается,
поэтому сверка идёт по timestamp-инварианту, а не по равенству digest.

## 7. Диск / retention (P0-PROD-DISK-01)

| Шаг | Результат |
|---|---|
| `manage.py disk audit` | deploy_backup 3 (16.0 GiB), db_backup 1 (5.0 GiB), facts 1, jsonl 5, other 6; total 21.1 GiB |
| `manage.py disk cleanup --apply` (deploy keep=2) | `deleted=1 bytes_freed=5 609 562 112` — `predeploy-258241-…db` |
| Deploy-пул после | `predeploy-258242-…db` + `predeploy-258243-…db` (keep=2) |
| Свободно | `54 035 447 808` → **`53 694 103 552 B` (47% used)** |
| Свои temp/partial | `/tmp/_rc2_243.json`, `/tmp/_rc3_243.json`, pytest tmp — удалены, `TEMP_ABSENT` |

Оставлено для отката: `predeploy-258243-…db` (sha256 §2) +
`predeploy-258242-…db` (предыдущий релиз).

## 8. Отклонения и их устранение (честно)

1. **VACUUM INTO.** SQLite отверг `VACUUM INTO` на read-only source
   (`attempt to write a readonly database`); backup выполнен
   `Connection.backup(pages=4096)` — путь, разрешённый runbook. Целостность и
   схема проверены, 122.7 с.
2. **Message-archive KNN = 0.** `smart_archive` пуст (0 строк), поэтому
   message-семантика дала 0 hits; семантическая проба перенесена на
   production fact-vector index `graph_facts_vec` (39952) — 8 hits, 2026.
3. **Embedding primary 503.** `apinet.cloud` вернул 503 по
   `gemini-embedding-001`; существующая fallback-нога ответила (dim 3072).
   Это внешнее состояние провайдера (класс документирован в 2.58.230/231), не
   регресс 2.58.243; auth-ошибок нет.
4. **Pre-existing journal ERROR.** 2 ERROR `services.anticliche_worker`
   (wikipedia sources_unavailable / fetch_error) — тот же класс, что в
   baseline 2.58.242; к эпизодам/retrieval/QRNG не относятся.
5. **Зависший sidecar.** В первом verify-прогоне KNN-блок упал до `finally`
   (мой баг импорта `config.settings`), незакрытое aiosqlite-соединение
   удержало процесс; процесс `3905200` убит, повторный прогон чист.
   Production-бот не затронут (PID 3904044 не менялся).
6. **RC3 probe-литералы.** Hardcoded `10` для dropped/cap не совпадает с
   фактическими данными (11/11, как в remeasure-2026-11-25); assertions
   поведения (все 2025 / все 2026) прошли.
7. **Delta review untracked.** `delta-review-r1.md` лежит в release worktree и
   не входит в deployed tree; это authorization reference.

## 9. Что не проверено / ограничения

1. Аутентифицированные TMA-пути (`/api/config` запись, direct turn) не
   вызывались — проверена только 401-граница; TMA-сессия не фабриковалась.
2. Реальный Telegram/Writer-ответ и production p95 retrieval не измерялись;
   RC2/RC3 — read-only пробы на pre-deploy backup.
3. Здоровье primary embedding-ноги не подтверждено: в момент проверки 503;
   fallback-нога работает.
4. IBM/QPU hardware не проверялся: провайдер не сконфигурирован, key/CRN
   отсутствуют, paid jobs 0; VERIFIED по hardware не заявляется.
5. `smart_archive` message-KNN не проверен: индекс пуст (0 строк) —
   продуктовое состояние, не свойство релиза.
6. Полный тестовый набор не прогонялся; выполнены 31 focused RC-тест на
   deployed SHA. Pre-existing README-пин и graphrag-падения не перепроверялись.
7. `requirements_gate release` не запускался: деплой по независимому
   `APPROVED_FOR_DEPLOY` и мандату Orchestrator; строки остаются REVIEW.

## 10. Rollback

Code-only: `git checkout --detach ff226ca0ae187e8f41fa6cbb3de5317bdcce8f6e`
(2.58.242) + `systemctl restart admin_bot`; manifest `--effect rollback`.
DDL 0, миграций 0, флагов 0, данных не мигрировали; схема остаётся 48.
Rollback-копия — `predeploy-258243-20261124T160301Z.db` (sha256 §2).
Rollback не выполнялся.

## 11. Воспроизводимость (без секретов)

- Preflight/backup/deploy: `ssh -i <key> root@192.255.209.205 'bash -s'` —
  `git fetch --prune origin`, `git checkout --detach 10f7c0f5e`,
  `tools/release_manifest.py --effect deploy`, `systemctl restart admin_bot`.
- Backup: `sqlite3.connect("file:…?mode=ro")` + `Connection.backup(pages=4096)`
  → `.partial` → rename; `PRAGMA quick_check`.
- Проверки: `runuser -u adminbot -- env HOME=/home/adminbot ./venv/bin/python`
  (cwd `/var/www/admin_bot`): `services.deploy_identity`,
  `services.config_cache._load_all` (read-only), `services.mca_random_source`,
  committed RC2/RC3 probes на backup (`mode=ro&immutable=1`),
  `graph_facts_vec` int8 KNN.
- 31 focused RC-тестов на deployed SHA.
