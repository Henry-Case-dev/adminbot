# Deploy 2.58.244 — QRNG UX UI-08..10 (Randomness main screen + saved-order semantics, code-only)

- **Роль:** DevOps (subagent). Хост `192.255.209.205` (`vps159032-gqg`), checkout
  `/var/www/admin_bot` (detached), unit `admin_bot` (user `adminbot`, interpreter
  `venv/bin/python`, local `127.0.0.1:8000`, public `https://admin-bot.duckdns.org`).
- **Окно:** `2026-11-24T19:48:13Z` (recon) → `2026-11-24T19:56:10Z` (финальная проверка).
- **Авторизация:** независимый delta-review
  `plans/features/vmq-onto-01/evidence/release-2.58.244/delta-review-r1.md`,
  sha256 `cd1818cdaf076d92986665f6c11f84908f0f831bd17bfa8fa32368b16aaa5153` =
  **APPROVED_FOR_DEPLOY**, candidate/tip `5621bda8dd302c19fa7cda29d84c8541c5d2304a`,
  base `10f7c0f5e…`, blocking findings 0, non-blocking NB-1..NB-3.
  Строки `QAN-REC-UI-08/09/10`.
- **Итог:** **DEPLOY OK**. Выложен `5621bda8d` (tree `9ba5442170…`), версия **2.58.244**.
  Rollback — code-only `10f7c0f5e` (2.58.243). DDL 0, миграций 0, флагов 0,
  `requirements.txt` не менялся, `pip install` не требовался.
- **SSH (fail2ban-дисциплина):** 4 успешных root-логина по проектному ключу
  (`adminbot_vps`), ≥1 мин между подключениями: `19:48` (recon), `19:51–19:54`
  (backup+checkout+manifest+restart), `19:55` (postdeploy), `19:56`
  (нормализация bundle, тесты, cleanup). До этого — **1** неудачная попытка
  аутентификации дефолтным ключом (key-offer mismatch, не brute force), после
  паузы один осознанный повтор с правильным ключом; auth-циклов/поллеров нет.

```json
{
  "release": "2.58.244",
  "slice": "QRNG-UX-UI08-10",
  "rows": ["QAN-REC-UI-08", "QAN-REC-UI-09", "QAN-REC-UI-10"],
  "deploy_mode": "code-only",
  "authorization": {
    "delta_review": "plans/features/vmq-onto-01/evidence/release-2.58.244/delta-review-r1.md",
    "delta_review_sha256": "cd1818cdaf076d92986665f6c11f84908f0f831bd17bfa8fa32368b16aaa5153",
    "verdict": "APPROVED_FOR_DEPLOY",
    "blocking_findings": 0,
    "nonblocking": ["NB-1", "NB-2", "NB-3"]
  },
  "deployed": {
    "sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
    "tree": "9ba54421700e6f688c953152d7d59bb4837fdc56",
    "checkout_mode": "detached",
    "dirty_tracked": 0,
    "version": "2.58.244",
    "base_rollback_sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
    "base_tree": "28aff208fa4641d4ac1800d993fc40e0cc4af13d",
    "base_version": "2.58.243",
    "manifest": {
      "deployed_at": "2026-11-24T19:54:20.928085Z",
      "deployed_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
      "previous_sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
      "previous_version": "2.58.243",
      "dirty_tracked": false,
      "effect": "deploy",
      "deployer": "devops-2.58.244",
      "schema": 1,
      "version": "2.58.244"
    },
    "restart_at": "2026-11-24T19:54:22Z",
    "main_pid": 3966603
  },
  "delta": {
    "files": 50,
    "ux_slice": 16,
    "bump": 32,
    "release_evidence": 2,
    "migrations": 0,
    "requirements": 0,
    "web_api": 0,
    "database_py": 0,
    "pg_db": 0,
    "config": "config/settings.py - только APP_VERSION"
  },
  "preflight": {
    "head": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
    "branch": "HEAD (detached)",
    "dirty_tracked": 0,
    "app_version": "2.58.243",
    "manifest_previous": {"deployed_sha": "10f7c0f5e…", "version": "2.58.243",
                          "previous_sha": "ff226ca0a…", "previous_version": "2.58.242"},
    "health": {"local": "2.58.243", "public": "2.58.243", "http": 200},
    "service": {"active": "active", "nrestarts": 0, "main_pid": 3904044,
                "exec_start": "2026-11-24T16:07:11Z", "procs": 1},
    "db_bytes": 5998821376,
    "disk_avail_bytes": 53480013824,
    "served_app_sha256": "52be44385c3fcddffa8f8c44c67555a6080dec8fe87a7972d58e536c264ae809",
    "served_app_bytes": 2676044,
    "disk_app_equal_served": true
  },
  "backup": {
    "path": "backups/predeploy-258244-20261124T195140Z.db",
    "bytes": 5998964736,
    "sha256": "43572436ca05e209f3964ebeccffa5861511efc6e2c570e1e0cf7552b19533d5",
    "quick_check": "ok",
    "user_version": 48,
    "tables": 129,
    "schema_migrations": 37,
    "ddl_sha16": "dafe5a5ff1f8d6c3",
    "mode": "Connection.backup(pages=4096) из mode=ro источника",
    "elapsed_s": 17,
    "owner_mode": "adminbot:adminbot 600"
  },
  "post": {
    "health": {"local": "2.58.244", "public": "2.58.244", "http": 200},
    "service": {"active": "active", "nrestarts": 0, "main_pid": 3966603,
                "exec_start": "2026-11-24T19:54:22Z", "procs": 1},
    "identity": {
      "code": "verified_deployed", "reason": "",
      "deployed_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
      "checkout_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
      "version_provenance": {"runtime": "2.58.244", "manifest": "2.58.244", "consistent": true},
      "dirty": false, "conflict": [],
      "local_source_verification": "verified_deployed",
      "process_started_at": "2026-11-24T19:54:22.300000Z"
    },
    "sqlite": {"user_version": 48, "tables": 129, "schema_migrations": 37,
               "ddl_sha16": "dafe5a5ff1f8d6c3",
               "ddl_identical_to_backup": true, "ddl": 0},
    "served": {
      "app_js_bytes": 2688900,
      "app_js_sha256": "d63fbd8910c68521e15d478bba046639d5f184471859b39392164eb069ab5596",
      "disk_local_public_equal": true,
      "index_served_bytes": 1515698,
      "index_served_sha256": "d73c595b3893553c53e463576e1dd37db5c3eec7cfe720fe41889f9b7d85a5d4",
      "index_checkout_sha256": "bdc1efa1252c018444cc9a6aeebd5f5778fd1450e74c762ba37c4447e792e1d9",
      "index_normalized_sha256": "d73c595b3893553c53e463576e1dd37db5c3eec7cfe720fe41889f9b7d85a5d4",
      "index_normalized_identical": true,
      "version_placeholder_substitutions": 18,
      "index_pins": "app.css?v=2.58.244, app.js?v=2.58.244",
      "old_pin_2_58_243": 0,
      "web_root": 200
    },
    "journal": {
      "since_restart": {"lines": 207, "error": 0, "critical": 0,
                        "traceback": 0, "exception": 0},
      "random_related_errors": 0,
      "pre_existing_baseline": {"lines": 16072, "error": 2, "critical": 0,
                                "traceback": 1,
                                "details": "2x services.anticliche_worker wikipedia sources_unavailable/fetch_error; 1x initiative_observer LLMBadResponseError truncated_reasoning (17:25:34Z, до деплоя)"}
    },
    "tests": {"qrng_p3_selector": "53 passed (6.63 s)",
              "js_ui08": "не запускался: node отсутствует на хосте"}
  },
  "release_specific": {
    "reserve_and_draws": {
      "before": {"draws": {"quantum": 5425, "pseudorandom": 44},
                 "reserve_total": 2076,
                 "provider_reserve": {"anu": 1053, "lfdr": 1023,
                                      "ANU Quantum Numbers": 0},
                 "last_draw_at": 1795548232,
                 "last_fallback_reason": null, "last_fallback_at": null},
      "after": {"draws": {"quantum": 5425, "pseudorandom": 44},
                "reserve_total": 2076,
                "provider_reserve": {"anu": 1053, "lfdr": 1023,
                                     "ANU Quantum Numbers": 0},
                "last_draw_at": 1795548232,
                "last_fallback_reason": null, "last_fallback_at": null,
                "anu_state": {"activation_batch_id": "37cb1c1e5ff54807b51d215323b2510d",
                              "activated_at": 1791385085,
                              "key_fingerprint": "ccc30b640bbc"},
                "quota": {"account_key": "anu:trial", "period": "2026-11",
                          "success": 6, "failed": 0, "unknown": 0, "manual_checks": 0}},
      "prng_active": "false (производная: 0 новых pseudorandom-draws, last_fallback_reason=null, резерв 2076 > 0; напрямую из сервиса не читался — /api/status только с auth)",
      "continuity": "счётчики до/после restart идентичны, last_draw_at не изменился (в окне деплоя draw не было), сброса/активации PRNG нет"
    },
    "bundle_structure": {
      "method": "grep -o -F по served /web/index.html и /web/app.js; сравнение с checkout-файлами deployed SHA",
      "new": {
        "id=\"random-primary-select\"": 1,
        "data-random-controls": 1,
        "data-random-fallback-switch-state": 1,
        "data-random-fallback-note": 1,
        "data-random-now": 2,
        "data-random-provider-summary-used": 1,
        "data-random-last-draw-line": 1,
        "data-random-provider-details": 1,
        "data-random-diagnostics": 1,
        "data-random-uses": 2,
        "data-random-advanced": 1
      },
      "removed_duplicates": {
        "data-random-summary-primary": 0,
        "data-random-summary-fallback": 0,
        "data-random-summary-reserve": 0,
        "data-random-summary-last": 0,
        "data-random-effective-primary": 0,
        "data-random-activity-providers": 0
      },
      "moved_into_details": {
        "data-random-effective-chain": 1,
        "data-random-fallback-saved": 1,
        "data-random-fallback-factory": 1,
        "data-random-fallback-effective": 2
      },
      "js_functions": {
        "randomMainEffectiveProvider": 3,
        "randomProviderMainRows": 1,
        "randomFallbackComparison": 4,
        "randomFallbackEffectiveMismatch": 1,
        "randomPrimaryHint": 1,
        "randomFallbackStateChip": 1,
        "randomNowView": 1,
        "randomFallbackNote": 1
      },
      "served_equals_checkout": true
    },
    "endpoints_unauth": {
      "GET /api/config": "401 {\"detail\":\"missing init data\"}",
      "GET /api/status": "401 {\"detail\":\"missing init data\"}",
      "POST /api/random/test": "401 {\"detail\":\"missing init data\"}",
      "GET /api/random/status": "404 {\"detail\":\"Not Found\"}",
      "note": "/api/random/status в кодовой базе отсутствует (есть только POST /api/random/test); web/api/routes.py дельтой не менялся, новые поля/утечки исключены кодом"
    },
    "journal_randomicity": "0 ERROR/CRITICAL/Traceback с 'random' в тексте после restart"
  },
  "settings_preserved": {
    "source": "PostgreSQL, 10 таблиц настроек/профилей/промптов",
    "rows": {"before": 992, "after": 992},
    "digest_before": "799bbeba370f81781d76653bc7f7e6e719f94d90dc615d561c64e8719244706a",
    "digest_after": "799bbeba370f81781d76653bc7f7e6e719f94d90dc615d561c64e8719244706a",
    "equal": true,
    "per_table_sha_equal": true,
    "max_touch": {
      "bot_settings.updated_at": "2026-11-23 18:56:42Z",
      "chat_profiles.updated_at": "2026-11-24 13:45:39Z",
      "personas.updated_at": "2026-09-13 10:46:34Z",
      "prompt_revisions.created_at": "2026-11-17 10:20:58Z",
      "prompt_activations.created_at": "2026-11-17 10:20:58Z"
    }
  },
  "disk": {
    "avail_before": 53480013824,
    "audit_total_before_cleanup": 23009888047,
    "cleanup_dry_run": "candidates=1 bytes=5642412032 (predeploy-258242)",
    "cleanup_applied": {"deleted": 1, "bytes_freed": 5642412032, "errors": 0},
    "deploy_pool_keep": 2,
    "deploy_pool_remaining": ["predeploy-258243-20261124T160301Z.db",
                              "predeploy-258244-20261124T195140Z.db"],
    "daily_retained": "local_database_20261124.db (5417222144 B)",
    "avail_final": 53078499328,
    "df": "99G total, 44G used, 50G avail, 47%",
    "own_temp_files": 0
  },
  "deviations": [
    "GET /api/random/status = 404: такого endpoint в кодовой базе нет (реальный random-endpoint — POST /api/random/test, 401 без auth). Ожидание в брифе скорректировано фактом, утечек нет.",
    "Маркер adapter_not_implemented не удалён: 2 вхождения в app.js (i18n-подпись app.js:127 + комментарий app.js:33499), идентично базе; это не дублирующий chip главного экрана. Удалённые UI-маркеры (duplicate chain/factory-vs-saved/summary-*) подтверждены нулём.",
    "prng_active не прочитан из сервиса (нет auth к /api/status); приведён как производная от DB-фактов, помечено честно.",
    "Served /web/index.html по байтам отличается от checkout ровно на 18 подстановок __APP_VERSION__ → 2.58.244; после нормализации sha256 совпадает (d73c595b…). Штатное runtime-шаблонирование, не расхождение кода.",
    "node на прод-хосте отсутствует — JS-тест ui08 на deployed tree не перезапускался; Python selector 53/53 прошёл на deployed SHA.",
    "tables=129 по определению 'user tables без sqlite_%'; в evidence 2.58.243 было 130 при ином подсчёте. Pre/backup/post значения идентичны, DDL 0 подтверждён ddl_sha16.",
    "settings-digest — собственный воспроизводимый digest 10 PG-таблиц (прошлый deploy-хеш не сохранён как инструмент); pre/post/таблица-в-таблицу совпадает.",
    "Одна неудачная SSH-аутентификация дефолтным ключом до использования проектного; повторов сразу не было, пауза и один осознанный проход."
  ],
  "not_verified": [
    "Визуальная оценка Mini App (1440/390, реальные TMA-жесты) — требует Telegram initData/устройства; проверены только served-байты и структура разметки/маркеров.",
    "Live effective random-состояние через /api/status — auth-only; состояние оценено по DB-счётчикам (reserve/draws/state).",
    "Реальные новые draw/fallback после выката — в окне деплоя трафика не было (last_draw_at неизменен); поведение рантайма подтверждается при реальном использовании.",
    "JS-тесты UI (node) на хосте — node отсутствует."
  ],
  "rollback": {
    "executed": false,
    "code_only_sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
    "base_version": "2.58.243",
    "ddl": 0, "migrations": 0, "flags": 0, "data_migration": false,
    "backup_sha256": "43572436ca05e209f3964ebeccffa5861511efc6e2c570e1e0cf7552b19533d5"
  },
  "verdict": "DEPLOY_OK"
}
```

## 1. Pre-flight (`19:48Z`, read-only)

| Проверка | Значение |
|---|---|
| HEAD / branch | `10f7c0f5e` / detached (`HEAD`) |
| tracked dirty | **0** |
| unit | `active/running`, `NRestarts=0`, MainPID `3904044`, exec start `16:07:11Z`, **1** процесс |
| `/healthz` local + public | 200 `2.58.243` / 200 `2.58.243` |
| `.deploy/release.json` | `10f7c0f5e` / 2.58.243, `previous_sha=ff226ca0a` / 2.58.242 |
| SQLite | `user_version=48`, 129 user-таблиц, миграции `37`, `ddl_sha16=dafe5a5f…` |
| served `/web/app.js` | 2 676 044 B, sha256 `52be4438…ae809` == disk == локальный blob базы |
| БД / диск | 5 998 821 376 B; свободно 53 480 013 824 B |
| deploy-пул | `predeploy-258242`, `predeploy-258243`, daily `local_database_20261124` |
| target SHA | на хосте отсутствовал → `git fetch --prune origin`; `merge-base` = база |

## 2. Backup

| Параметр | Значение |
|---|---|
| Файл | `backups/predeploy-258244-20261124T195140Z.db` |
| Размер | **5 998 964 736 B** (БД +143 360 B к preflight) |
| sha256 | `43572436ca05e209f3964ebeccffa5861511efc6e2c570e1e0cf7552b19533d5` |
| Integrity | `quick_check=ok`, `user_version=48`, 129 таблиц, `37` миграций, `ddl_sha16=dafe5a5f…` |
| Метод/время | `Connection.backup(pages=4096)` из `mode=ro`; **17 s** |
| Владелец | `adminbot:adminbot 600` |

## 3. Выкладка

| Шаг | Результат |
|---|---|
| `git fetch` + `checkout --detach 5621bda8d` | rc=0; tree `9ba5442170…` = ожидаемое; dirty 0 |
| delta `10f7c0f5e..5621bda8d` | **50** файлов: 16 UX + 32 bump + 2 release evidence; `migrations/` 0, `requirements.txt` 0, `web/api/` 0, `services/database.py`/`pg_db.py` 0 |
| `APP_VERSION` | `2.58.244` |
| `web/app.js` / `web/index.html` | 2 688 900 B `d63fbd89…` / 1 515 824 B `bdc1efa1…` |
| `tools/release_manifest.py --effect deploy` | rc=0; `deployed_at=19:54:20.928085Z`, `previous=10f7c0f5e/2.58.243`, `dirty=false`, deployer `devops-2.58.244` |
| `systemctl restart admin_bot` | rc=0; health 200 `2.58.244` с 3-й попытки (~6 s) |

## 4. Post-deploy: стандартные проверки

| Проверка | Результат |
|---|---|
| `/healthz` local / public | 200 `2.58.244` / 200 `2.58.244` |
| Service | `active/running`, **`NRestarts=0`**, MainPID `3966603`, exec start `19:54:22Z`, **1** процесс |
| Identity (in-process `collect_identity`, process start из `/proc`) | `code=verified_deployed`, `reason=""`, `deployed_sha == checkout_sha == 5621bda8d`, `runtime=manifest=2.58.244`, `consistent=true`, `dirty=false`, `conflict=[]`, `local_source_verification=verified_deployed` |
| SQLite | `user_version=48`, 129 таблиц, `37` миграций, `ddl_sha16=dafe5a5f…` == **backup** ⇒ **DDL 0** |
| Journal после restart | 207 строк; **0 ERROR / 0 CRITICAL / 0 Traceback / 0 Exception** |
| `/web/app.js` | 2 688 900 B, sha256 `d63fbd89…b5596`, **disk == local == public** |
| `/web/index.html` | served sha `d73c595b…`; после `__APP_VERSION__→2.58.244` (18 шт.) == checkout byte-for-byte |
| Pins | `app.css?v=2.58.244`, `app.js?v=2.58.244`; вхождений `2.58.243` в served index/app.js — **0** |
| `/web/` | 200 |
| Focused test на deployed SHA | `tests/test_qrng_p3_selector.py` — **53 passed** (6.63 s) |
| Pre-existing journal baseline | 16 072 строки, 2 ERROR (`anticliche_worker` wikipedia) + 1 Traceback (`initiative_observer` `LLMBadResponseError truncated_reasoning`, 17:25:34Z, до деплоя); к случайности отношения нет |

## 5. Release-specific (blocking)

### 5.1 Reserve / draw continuity

| Показатель | До restart | После restart |
|---|---|---|
| quantum draws | 5425 | **5425** |
| pseudorandom draws | 44 | **44** |
| reserve total | 2076 | **2076** |
| ANU reserve | 1053 | **1053** |
| LfDr reserve | 1023 | **1023** |
| `last_draw_at` | 1795548232 | **1795548232** |
| `last_fallback_reason` | null | **null** |
| ANU activation batch / `activated_at` | `37cb1c1e…` / 1791385085 | без изменений |
| quota (2026-11) | 6/0/0/0 | **6/0/0/0** |

Счётчики непрерывны, сброса нет, PRNG-активации нет (0 новых pseudorandom-draws,
резерв не обнулён, причина fallback отсутствует). `prng_active` напрямую из
сервиса не читался (auth-only API) — значение производное, помечено в JSON.

### 5.2 Структура главного экрана в served bundle

Один primary select (`#random-primary-select`, 1), один auto-fallback toggle
(`data-random-fallback-switch-state`, 1), одна последовательность резервов с
сохранённым chip/note (`-fallback-note` 1), 4 закрытые секции
(`provider-details`, `diagnostics`, `uses`, `advanced` — по 1), «сейчас
используется» (`data-random-now` 2) и строка последнего draw
(`data-random-last-draw-line` 1).

Старые дубли удалены с главного: `data-random-summary-primary/-fallback/
-reserve/-last`, `data-random-effective-primary`, `data-random-activity-providers`
— **0** вхождений. Прежние `effective-chain` и `saved/factory/effective` чипы
остались только внутри диагностики (по 1), дублей нет.

Замечание по `adapter_not_implemented`: маркер присутствует 2 раза в app.js
(i18n-подпись + комментарий) — ровно как в базе; это не UI-duplicate, удаление
не требовалось. Ожидание брифа скорректировано фактом.

### 5.3 JSON endpoints без auth

| Endpoint | Код | Тело |
|---|---|---|
| `GET /api/config` | 401 | `{"detail":"missing init data"}` |
| `GET /api/status` | 401 | `{"detail":"missing init data"}` |
| `POST /api/random/test` | 401 | `{"detail":"missing init data"}` |
| `GET /api/random/status` | **404** | `{"detail":"Not Found"}` |

`/api/random/status` в кодовой базе не существует (единственный random-endpoint —
`POST /api/random/test`); `web/api/routes.py` дельтой не менялся, поэтому новые
поля/утечки исключены. 404 — корректный ответ на несуществующий путь.

### 5.4 Journal по случайности

После restart — 0 строк с `random` + `ERROR/CRITICAL/Traceback`. Ошибок
источников/квот/транспорта случайности нет.

## 6. Настройки/профили/промпты

Digest 10 PG-таблиц (`bot_settings`, `chat_profiles`, `chat_keys`, `personas`,
`persona_state`, `persona_traits`, `prompt_revisions`, `prompt_activations`,
`bot_roles`, `param_permissions`): **992 строки до и после**, digest
`799bbeba…4706a` идентичен, per-table sha совпадают, `MAX(updated_at/created_at)`
не сдвинулись ⇒ пользовательские настройки не сброшены.

## 7. Диск и retention

`manage.py disk audit`: 21.4 GiB до cleanup. `cleanup --apply` удалил ровно 1
файл `predeploy-258242-20261124T140248Z.db` (**5 642 412 032 B**), keep=2:
остались `predeploy-258243` (5.94 GB), `predeploy-258244` (6.00 GB) и дневной
`local_database_20261124.db` (5.42 GB). Свободно **53 078 499 328 B** (50G, 47%).
Свои временные файлы (`/tmp/ops-258244-*`) удалены, `tmp_left=0`.

## 8. Rollback

Code-only `10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6` (2.58.243) + restart,
manifest `--effect rollback`. DDL/миграций/флагов нет; данные/схему v48 не
откатывать; `requirements.txt` не менялся. Backup для восстановления:
`backups/predeploy-258244-20261124T195140Z.db`
sha256 `43572436ca05e209f3964ebeccffa5861511efc6e2c570e1e0cf7552b19533d5`.

## 9. Честные границы

- Визуальная проверка TMA (реальные жесты, скролл, «Проверено», состояния
  провайдеров на экране) не выполнялась: нужен Telegram initData/устройство.
  Проверены served-байты, структура и маркеры.
- Live `/api/status` random-состояние недоступно без auth; reserve/draws/state
  взяты из БД read-only.
- Новых draw/fallback в окне деплоя не было (`last_draw_at` неизменен) —
  рантайм-поведение проявится при реальном использовании; счётчики непрерывны.
- `node` на хосте отсутствует — JS UI-тест на deployed tree не перезапускался
  (на том же tree он прогнан в delta-review).
