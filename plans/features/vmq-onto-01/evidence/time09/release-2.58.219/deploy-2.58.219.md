# Deploy 2.58.219 — VMQ-TIME-09 (per-run годы/исключения) — evidence

**Дата:** 19.11.2026, 06:03–06:09 UTC (локально 19.11.2026, UTC+12).
**Сервер:** `192.255.209.205` (VPS `vps159032-gqg`), `/var/www/admin_bot`, unit `admin_bot`.
**Кандидат:** `release/vmq-time09-2.58.219`, tip **`0fce97a14338521a24d94f560e896ebcb19f9492`**, content tip `f80cba08ff6c444395753e77885ea2e37e2f308f` (в отчёте — `f80cba08`), `APP_VERSION = "2.58.219"`.
**Независимое delta-ревью:** `plans/features/vmq-onto-01/evidence/time09/release-2.58.219/delta-review-r1.md`, sha256 `aba4911b62ca69653d6c58d9c55191341282be609f3475e2b346e8796201c0c4`, verdict **Approved for deploy of exact tip 0fce97a14** (не VERIFIED).
**Статус:** deploy выполнен на точном SHA; сервис здоров. VERIFIED не объявляется: реального direct-chat хода после выката ещё не было (`live_turn: no_real_turn`), TIME-09 остаётся READY_FOR_LIVE с одобренным nonblocking wait.

## 1. Pre-state (recon, один read-only логин)

| Поле | Факт |
|---|---|
| HEAD / branch | `e6239230656dd807ba1ba63a9913a86c09ccefef` / `release/qrng-f01-2.58.218` |
| tracked dirty / all | 0 / 0 |
| `APP_VERSION` | `2.58.218` |
| `.deploy/release.json` | `deployed_sha=e6239230`, `version=2.58.218`, `effect=deploy`, `previous=f68e7631dede326995b985bf8c3849d62def1bcb` |
| unit | `active/running`, `NRestarts=0`, MainPID 2067123, `ActiveEnterTimestamp=2026-11-18 15:55:08 UTC` |
| `/healthz` local / public | 200 `{"status":"ok","version":"2.58.218"}` / 200 то же (с сервера и с машины оператора) |
| Свободно | 66 516 930 560 B (61.95 GiB), занято 34% |
| Живая БД | `local_database.db` 4 342 423 552 B; WAL 16 801 392 B; SHM 65 536 B; `user_version=48`; 130 таблиц; `quick_check=ok` |
| Активный deploy | нет (`ps` по `release_manifest`/`git pull|fetch|checkout` пуст) |

Состояние совпало с документированным 2.58.218; остановок и импровизаций не потребовалось.

## 2. Backup и диск

| Поле | Значение |
|---|---|
| Файл | `backups/predeploy-258219-20261119T055631Z.db` (снят до checkout/рестарта) |
| Размер | 4 352 516 096 B |
| sha256 | `aa4659890ea9b97880e81bc862ea19b69438ce721f4be1298a28270b9da41a6e` |
| integrity_check / quick_check | `ok` (1 строка) / `ok` |
| user_version / таблиц | 48 / 130 |
| Метод | `sqlite3.Connection.backup`, источник открыт `mode=ro`; прочитан обратно и проверен до checkout |
| Retention | `python manage.py disk audit` → `disk cleanup --apply`: `deleted=1 bytes_freed=4 170 416 128 (3.9 GiB) skipped=0 errors=0` (удалён `predeploy-258217-…`, keep=2) |
| Остались | `predeploy-258219-…` (4 352 516 096 B) + `predeploy-258218-…` (4 199 391 232 B) — пара отката; daily `local_database_20261119.db` не тронут |
| Свободно | до 66 516 930 560 B → после backup 62.9 GiB → после cleanup 66 326 855 680 B → после установки Playwright-браузера 65 639 436 288 B |

Второй полной копии БД вручную не создавалось.

## 3. Checkout и артефакт

- `git fetch --prune origin` (rc 0) → новая ветка `origin/release/vmq-time09-2.58.219`;
  `git checkout -b release/vmq-time09-2.58.219 --track origin/release/vmq-time09-2.58.219`;
  `HEAD = 0fce97a14338521a24d94f560e896ebcb19f9492`, ветка точная, tracked dirty 0.
- `git diff --stat f80cba08 HEAD -- . ':(exclude)plans'` → **0 строк**: дерево продукта равно content tip, последние коммиты (`fe774630f`, `0fce97a14`) — docs-only.
- Дельта продукта от базы `e6239230`: `config/settings.py` (APP_VERSION), `services/direct_chat_service.py`, `services/mca_retrieval_context.py`, `web/api/routes.py`, `web/app.js`, `web/index.html`, новый `web/static/status-analytics.js`; остальное — тесты TIME-09/пины версии и `plans/` evidence.
- Соседние линии без diff к базе (0 файлов): `services/mca_random_source.py`, `services/database.py`, `services/pg_db.py`, `services/memory_diagnostics.py`, `services/mca_process_registry.py`, `web/static/app.css`, `web/app.py`, `handlers/web.py`, `web/api/memory_overview.py`, `tests/test_qrng_f01_activation_batch_scope.py`.
  `MCA_RANDOM_BLOB_BASE = MCA_RANDOM_BLOB_HEAD = 4192f0338fa4c6766dc721c68c4989ab73538589`; `DATABASE_BLOB_BASE = HEAD = c1c9650ede9a7474bd506a50172e86be616e3919`.
- voice/vision diff = 0; migration/schema diff = 0 (схема остаётся 48, DDL 0).
- `umask 022`: изменённые файлы `644 root:root`. Проверка от `adminbot`: `UNREADABLE tracked = 0` (по `git ls-files`), `IMPORT_OK 2.58.219` (config.settings, services.database, services.pg_db, services.mca_retrieval_context, services.direct_chat_service, services.status_service, services.param_catalog), `py_compile` rc 0, `git rev-parse HEAD` под adminbot совпал.
- sha256 выложенных файлов: `web/static/status-analytics.js` `39b00422bcf2c4b43494ff962cb52ea57a361ee14fa679417585a23af17ed7c2`; `web/app.js` `ac08167bf5c79524e72915c8c3a4989c3aa7f2f686414124d15dfc7efe0f8191`; `web/api/routes.py` `4faa0a5379a9943d7b0f11403a051777eb779a033c3bc069a1b3300cb7392ee7`; `services/mca_retrieval_context.py` `65be9ff0bc50d834d3f635b13facc0731bd5288875a0c062186b7a0e5781bcdd`; `services/direct_chat_service.py` `ae4c659bcb2ac5303b84f546ef29bf11282d702d8b01b1df262737b653b91472`; `config/settings.py` `82e24a4ef1e29df9526d9a5ba4d475220656569d72b60aa6fbe63254e675c8cd`.

## 4. Манифест, рестарт, health

`.deploy/release.json` записан штатным `tools/release_manifest.py --deployer devops-258219` на фактическом checkout **до** рестарта (mode 644, читается adminbot; `.deploy` в `.gitignore`):

```json
{"deployed_at": "2026-11-19T06:03:44.160911Z", "deployed_sha": "0fce97a14338521a24d94f560e896ebcb19f9492", "deployer": "devops-258219", "dirty_tracked": false, "effect": "deploy", "previous_sha": "e6239230656dd807ba1ba63a9913a86c09ccefef", "previous_version": "2.58.218", "release_branch": "release/vmq-time09-2.58.219", "schema": 1, "version": "2.58.219"}
```

| Проверка | Факт |
|---|---|
| Рестарт | `systemctl restart admin_bot` rc 0, `RESTART_TS=2026-11-19T06:03:44Z` |
| Health | 200 на 3-й итерации (~6 s): `{"status":"ok","version":"2.58.219"}` |
| Public `/healthz` | 200 `2.58.219` с сервера и с машины оператора (`curl --resolve`) |
| unit | active/running, MainPID 2240277, `NRestarts=0`, `ActiveEnterTimestamp=2026-11-19 06:03:49 UTC` |
| HEAD ↔ manifest | `0fce97a1…` = `release.json.deployed_sha`; tracked dirty 0 |
| schema | `user_version=48`, 130 таблиц, `quick_check=ok`; журнал `migrations: complete | user_version=48`; pending/DDL 0 |
| identity (`collect_identity`) | `code=verified_deployed`, deployed/checkout `0fce97a1…`, `dirty=false`, runtime/manifest `2.58.219 consistent=true`, `previous=e6239230/2.58.218`, upstream `origin/release/vmq-time09-2.58.219 = 0fce97a1…` |

## 5. Журнал (окно 06:03:44Z → 06:11Z, 641 строка)

| Метрика | Факт |
|---|---|
| строки уровня `ERROR`/`CRITICAL` | 2 — обе `services.anticliche_worker`: `[pipeline] step=fetch status=error reason=sources_unavailable` и `step=refresh status=fetch_error reason=wikipedia` (06:08:53Z) |
| `Traceback (most recent call last)` | 2 — обе `services.initiative_observer`: `services.llm_client.LLMBadResponseError: no final text | kind=truncated_reasoning | finish_reason=length` (06:05:39Z, 06:07:09Z) |
| Атрибуция релизу | нет: `anticliche_worker`/`initiative_observer` не входят в diff 2.58.219; в pre-окне 18.11.2026 15:55Z→19.11 06:03Z — 42 таких traceback, а те же 2 ERROR `anticliche_worker` зафиксированы в evidence деплоя 2.58.218 (§5) |
| `Permission denied` | 0 |
| ошибки миграций | 0 |
| startup | `migrations: complete | user_version=48`; `[random_source] startup | {'status': 'ok', 'remaining': 372, 'provider': 'anu'}` |

## 6. Сохранность настроек, профилей, промптов, ключей

Все значения сняты read-only **до и после** рестарта; совпали побайтово по агрегатам.

| Объект | Pre | Post | Итог |
|---|---|---|---|
| `bot_settings` | 548; `max(updated_at)=2026-11-18 07:40:08.346848Z`; md5 `f3f0089ec5d3a4e477f7e4f1fb34283f` | те же | UNCHANGED |
| `chat_profiles` | 3; `2026-11-18 12:23:52.674948Z`; md5 `df5836c1f9f59b7e88e87a2b0274ed66` | те же | UNCHANGED |
| `prompt_revisions` | 192; `2026-11-17 10:20:58.239941Z`; md5 `98ef1922b401a6c534bf6bc71cf0b623` | те же | UNCHANGED |
| `prompt_activations` | 190; `max(activation_id)=2946`; md5 `067a1c8b1d7ef19a63f3278721976c10` | те же | UNCHANGED |
| `keys.random_quantum_api_key` | 1, len 42, last4 `z5l"` | те же | PRESERVED |
| `memory.random_fallback_to_pseudorandom` | `"true"` | `"true"` | PRESERVED |
| `models.llm_timeout` / `models.llm_total_budget` | `180.0` / `360.0` | те же | UNCHANGED |
| SQLite random | batches 7; draws 4421 | batches 7; draws 4422 | +1 штатный draw после рестарта (`quantum_schedule_draw` success, 06:05:39Z), не активация |

## 7. QRNG F-01, voice, Vision

- `services/mca_random_source.py` байт-идентичен базе (blob `4192f033…`), F-01 тест не менялся; `random_source` стартовал `ok`, провайдер `anu`, резерв 372.
- voice/vision/composer/`app.css`/`app.py`/`handlers/web.py` — 0 diff к `e6239230`.
- Активаций не инициировалось; Telegram-сообщений в живые чаты не отправлялось.

## 8. Playwright на точных выложенных байтах

Первый прогон в 06:04 завершился `ok=false` c `fatal: BrowserType.launch: Executable doesn't exist at /root/.cache/ms-playwright/chromium_headless_shell-1234/...` — в окружении отсутствовал браузер Playwright (не продуктовый дефект). Установлен штатно: `venv/bin/python -m playwright install chromium` → Chrome Headless Shell 151.0.7922.34 (rev `1234`, 114.7 MiB).

Повторный прогон в самом production checkout:

```
python tests/ui_vmq_status_analytics_e2e.py --out /tmp/time09-219-playwright.json --shots /tmp/time09-219-shots
```

| Метрика | Факт |
|---|---|
| `ok` | **true** |
| checks | **66/66** (`checks_total=66`, `failed=[]`) |
| `console_errors` | `[]` |
| `routes.retrieval_coverage` | **0** |
| overflow | `no_overflow_1280=true`, `no_overflow_390=true`, `no_overflow_320=true` |
| запросы диагностики | 10 (turn=1/2, один loader/store) |
| sha256 JSON | `45b72c8d4107c9d7cd1ac814d3287bf68b4f116a4cae0f4012f4f717f090cdeb` |

Артефакты (`/tmp/time09-219-playwright.json`, `/tmp/time09-219-shots`) удалены сразу после снятия сводки; leftover 0.

## 9. Живой per-run ход (исправленная §3 runbook)

Выполнен корректный read-only запрос (`event_name`, не `event`):

```sql
SELECT ts, trace_id, chat_id, outcome, reason_code, usage_json
FROM mca_events
WHERE event_name='mca07_retrieval' AND trace_id IS NOT NULL
ORDER BY ts DESC LIMIT 5;
```

| Проверка | Факт |
|---|---|
| `mca07_retrieval` всего / с `trace_id` | 4914 / **0** (до 2.58.219 продюсер не писал `trace_id`) |
| последний `direct_turn_selection` | ts `1795023732` — **до** выката (2.58.218) |
| `mca_events.max(ts)` | `1795068353` (фоновые события, не direct-chat ход) |
| Реальный ход после деплоя | отсутствует |
| **`live_turn`** | **`no_real_turn`** |

Синтетический ход в production не запускался, владелец к QA не привлекался, поллинг не выполнялся. TIME-09 остаётся `READY_FOR_LIVE`; одобренный nonblocking wait (`approved_postrelease_wait`) сохраняется, проверка выполняется при первом реальном ходе по этой же исправленной SQL.

## 10. Откат

Откат **не использовался**. Цель `e6239230656dd807ba1ba63a9913a86c09ccefef` присутствует (`git cat-file -e` ok), ветка `release/qrng-f01-2.58.218` на месте; `APP_VERSION` цели — 2.58.218, схема 48, DDL/DROP и откат данных не требуются.

```bash
cd /var/www/admin_bot
git checkout release/qrng-f01-2.58.218      # e6239230
python tools/release_manifest.py --effect rollback --deployer devops-258219
chmod 644 .deploy/release.json
systemctl restart admin_bot
curl -s localhost:8000/healthz               # version=2.58.218
```

## 11. SSH и процедурные отклонения (честно)

- **7 SSH-логинов вместо «1 recon + 1 main»**, все по ключу, последовательные, без failed auth/брутфорса/сканов: (1) recon 05:49Z; (2) основной прогон 05:54Z, остановлен **до** манифеста и рестарта на моём permission-gate; (3) продолжение 06:00Z — manifest/рестарт/проверки/cleanup; (4) проверка 06:07Z — контекст traceback и установка/повтор Playwright; (5) housekeeping 06:09Z; (6) инспекция 2 ERROR-строк; (7) классификация обоих traceback.
- **Ложное срабатывание моего permission-гейта:** в дереве нашлись 3 untracked runtime-файла `600 adminbot:adminbot` — `media/srv_cookies.txt`, `var/status_key_history.json`, `var/goodmorning_state.json`. Это данные работающего сервиса, а не файлы релиза; chmod не применялся, гейт пересчитан по `git ls-files` (0 unreadable). В прерванной сессии рестарта не было.
- **Playwright-браузер отсутствовал** в окружении: первый прогон `ok=false` (fatal launch), после `playwright install chromium` — 66/66. Установлен только headless shell rev 1234 в `/root/.cache`; продукт/данные не затронуты.
- **Runbook §3 дефектен** (подтверждено): SQL использует несуществующую колонку `event` (фактическая — `event_name`), ищет заголовки «Покрытие годов», которых нет (фактические — «Покрытие памяти по годам», `web/index.html` ×4), и упоминает поле «хост» в `retrieval[]`, которого в схеме нет (`"host"` = 0 в `status-analytics.js`). Проверка выполнена по исправленному запросу из delta-review §4; дефект документационный, не продуктовый.
- **Журнал не «0 ERROR»:** 2 ERROR (`anticliche_worker`, недоступность Wikipedia) и 2 traceback (`initiative_observer`, внешний LLM вернул `truncated_reasoning`). Оба класса предсуществующие: 42 traceback и те же 2 ERROR в pre-окне 2.58.218; к TIME-09 не относятся.
- **UI-проверка живого хода не выполнялась** по причине отсутствия реального хода; заголовки/поля проверены по выложенным байтам (`Покрытие памяти по годам` ×4, `Покрытие годов` 0, `host` 0, `retrieval-coverage` в `app.js` 0, `turn-diagnostics` в `status-analytics.js` 1).
