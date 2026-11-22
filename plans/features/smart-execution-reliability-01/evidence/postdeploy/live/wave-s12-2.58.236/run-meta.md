# S12-ACCEPT live canary — run meta (2.58.236)

- **Release:** `e0cc932469e92fb0c79aa3ef4f7045e85257e695` / **2.58.236**, branch
  `release/exp-e-trunc-lag-2.58.236`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- **Роль:** DevOps, **read-only canary**. Продукт/тесты/настройки не менялись; положительных ACL/write-операций нет.
- **Окно (UTC):** recon 14:07:06Z; SMART 14:07:58 → 14:08:48Z; FC 14:08:48 → 14:08:50Z.
- **SSH:** 2 последовательных коннекта (recon + основной прогон), без параллельных/фоновых циклов и ретраев.
- **Не VERIFIED:** это evidence для независимого Reviewer/PM; acceptability решается requirement map.

## 1. Preflight

| Параметр | Факт |
|---|---|
| `git rev-parse HEAD` | `e0cc932469e92fb0c79aa3ef4f7045e85257e695` |
| `APP_VERSION` | 2.58.236 |
| `/healthz` | `{"status":"ok","version":"2.58.236"}` |
| Unit | active/running, `NRestarts=0`, **1** процесс `bot.py` |
| tracked dirty | 0 |
| SQLite | `user_version=48` |
| Manifest | `deployed_sha=e0cc93246…`, `version=2.58.236`, `deployed_at=2026-11-22T12:40:48.924198Z` |
| `/tmp` avail | 62 153 449 472 B |
| Python | 3.12.3 (venv) |

## 2. Harness identity

Harness-файлы **отсутствуют в deployed release-ветке**, поэтому взяты из git-объектов
(`git cat-file blob`, read-only) и проверены по sha256 до запуска:

| Harness | Git blob | Размер | sha256 (verified) |
|---|---|---:|---|
| `smart_live_canary.py` v1.3.0 | `3b98c3e4e4f22bb3738aa366a9505e4c6afe809d` | 246 059 | `39600b90ebc0e7b6873846e1e2db1f512c0d5c8478ed5edf2f94c0acdad41119` |
| `fc_live_canary.py` v1.4.0 | `f5888a2501dcb3a43a85c77467b595ee5637c187` | 238 983 | `afcd6ee00ffe332cf64503e7ec05e9845483f73e7745627fe910763a7776e3f1` |

`harness_identity.tracked=false`, note «harness file is outside a Git repository» — ожидаемо для
`/tmp`-копии; привязка обеспечена `--expect-harness-sha256` (совпал у обоих, запуск не прерван).

## 3. Точные команды

```bash
TMP=/tmp/s12-canary-20261122T140758Z   # owner adminbot, удалён trap-ом в finally
git -C /var/www/admin_bot cat-file blob 3b98c3e4e4f22bb3738aa366a9505e4c6afe809d > $TMP/smart_live_canary.py
git -C /var/www/admin_bot cat-file blob f5888a2501dcb3a43a85c77467b595ee5637c187 > $TMP/fc_live_canary.py

cd /var/www/admin_bot && venv/bin/python $TMP/smart_live_canary.py \
  --repo-path /var/www/admin_bot --db-path /var/www/admin_bot/local_database.db \
  --checkup-unit admin_bot --allow-provider-calls --max-provider-calls 4 \
  --checks effective_config,control_loop_off,caps_on_and_override,evidence_payload,local_source_read,diagnostic_variants,checkup_real,direct_continuation,i1_spool,i2_stream,k3_settings,l8_rollup \
  --expect-harness-sha256 39600b90ebc0e7b6873846e1e2db1f512c0d5c8478ed5edf2f94c0acdad41119 \
  --check-timeout 300 --json-out $TMP/smart.json

cd /var/www/admin_bot && venv/bin/python $TMP/fc_live_canary.py \
  --repo-root /var/www/admin_bot --allow-provider-calls --max-provider-calls 3 \
  --checks budget_scenarios,metric_distinguishability,production_smoke \
  --expect-harness-sha256 afcd6ee00ffe332cf64503e7ec05e9845483f73e7745627fe910763a7776e3f1 \
  --json-out $TMP/fc.json
```

Exit codes: **SMART rc=0**, **FC rc=0**. Общий размер raw JSON: smart 106 980 B, fc 55 531 B.

## 4. Provider calls / denials

| Harness | cap | used | denied | Комментарий |
|---|---:|---:|---:|---|
| SMART | 4 | **3** | 0 | `checkup_real` ×1, `direct_continuation` ×1, `diagnostic_variants` v5 ×1 (завершился `LLMError` провайдера) |
| FC | 3 | **0** | 0 | `production_smoke` **пропущен** до вызова: `provider_budget_insufficient` (нужно ~10, доступно 3) |

Внешний `LLMError` зафиксирован как состояние провайдера, а не как вердикт продукта (см. `smart-summary.md`, L6).

## 5. Ограничения и гигиена

- Один и тот же прогон не повторялся; harness не правился; `--max-provider-calls` не повышался.
- Telegram I/O отсутствует (StubBot), SQLite только `mode=ro` + `query_only=ON`, PG — read-only `SELECT`.
- **Редакция:** harness вывел 3 сырых значения вида `-100…` внутри текста отчёта чекапа и 2 сырых
  chat-id как ключи карты `last_semantic_ts`. В committed JSON они заменены на `-100XXXXXXX`,
  `chat-anon-1`, `chat-anon-2` (5 значений). Остальные chat-идентификаторы в JSON анонимизированы
  самим harness (`chat-<hash8>`). Секретов/ключей/DSN в evidence нет.
- `/tmp/s12-canary-*` удалён trap-ом; orphan-процессов не осталось, диск не затронут.
- Ограничения по существу: часть проверок — `plumbing` (scripted doubles) и не является
  production-наблюдением; `production_smoke` не запускался из-за cap; `k3_settings` зафиксировал
  изменение настроек **вне** окна деплоя и не смог его атрибутировать.
