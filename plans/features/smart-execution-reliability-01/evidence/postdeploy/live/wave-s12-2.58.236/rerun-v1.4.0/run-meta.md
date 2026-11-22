# Run meta — SMART canary v1.4.0 (2.58.236)

- **Роль:** DevOps, read-only. Продукт/тесты/настройки не менялись; положительных записей нет.
- **SSH:** 2 последовательных коннекта (recon 15:13:16Z, основной 15:14:03–15:14:37Z); без параллельных
  сессий, без неуспешных auth, fail2ban не срабатывал.
- **Preflight (recon):** HEAD `e0cc93246…`, `APP_VERSION=2.58.236`, `/healthz` 200/2.58.236,
  `NRestarts=0`, 1 процесс `bot.py`, SQLite `user_version=48`, `/tmp` avail 62 135 623 680 B,
  `/tmp/s12-canary-v14` отсутствовал, provider-env присутствует, orphan-процессов 0.

## 1. Harness v1.4.0

| Параметр | Значение |
|---|---|
| Файл | `plans/.../live/harness/smart_live_canary.py` (planning master) |
| `HARNESS_VERSION` | **1.4.0** |
| sha256 | **`11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf`** (verified на сервере) |
| Размер | 274 101 B |
| Коммиты | `c03165921` (state production code executed in plumbing summaries) поверх `bf4d32f84` |
| Доставка | коммит **не на origin** → передан одним SSH-сеансом: локальный `tar.gz` (66 481 B) → base64 → stdin → `base64 -d \| tar -xzf - -C /tmp/s12-canary-v14` |
| Самотест | `--self-test --offline` → **PASS, failures=0** |

Примечание о транспорте: PowerShell в конце stdin-потока вывел `base64: invalid input` (хвостовой
перевод строки); архив распаковался полностью, sha256 файла совпал до запуска — на прогон не повлияло.

## 2. Команды

```bash
# доставка (один сеанс, stdin)
mkdir -p /tmp/s12-canary-v14 && base64 -d | tar -xzf - -C /tmp/s12-canary-v14

# self-test
cd /var/www/admin_bot && venv/bin/python /tmp/s12-canary-v14/smart_live_canary.py \
  --repo-path /var/www/admin_bot --self-test --offline

# live
cd /var/www/admin_bot && venv/bin/python /tmp/s12-canary-v14/smart_live_canary.py \
  --repo-path /var/www/admin_bot --db-path /var/www/admin_bot/local_database.db \
  --checkup-unit admin_bot --allow-provider-calls --max-provider-calls 4 \
  --checks effective_config,control_loop_off,caps_on_and_override,evidence_payload,local_source_read,diagnostic_variants,checkup_real,direct_continuation,i1_spool,i2_stream,k3_settings,l8_rollup \
  --expect-harness-sha256 11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf \
  --check-timeout 300 --json-out /tmp/s12-canary-v14/smart.json
```

Exit: self-test **0**, live **0**. Raw JSON: `smart.json` (124 118 B).

## 3. Provider calls / denials

| Метрика | Значение |
|---|---:|
| cap | 4 |
| used | **3** |
| denied | **0** |

Реальный `LLMError` в этом прогоне не влиял на L6 (scripted LLM) и не блокировал проверки.

## 4. Редакция и гигиена

- Harness вывел 4 сырых chat-id как ключи `i2_stream.details.last_semantic_ts`; в committed `smart.json`
  заменены на `chat-anon-1…4`. Остальные chat-идентификаторы анонимизированы самим harness (`chat-<hash8>`).
  Секретов, DSN, текстов сообщений нет; проверено regex-сканом.
- `/tmp/s12-canary-v14` удалён trap-ом; orphan-процессов не осталось; диск не затронут.
- `progress_scope.json` / `workflow_state.md` не изменялись.

## 5. Ограничения

1. L2/L6 — `plumbing`: production-код исполняется, LLM captured/scripted; реальный provider-путь
   в этих проверках не наблюдался (по дизайну v1.4.0).
2. `k3_settings` false — stale baseline 2.58.200 (см. `../forensic-k3.md`); harness не правился.
3. `VERIFIED` не заявляется: acceptability — за Reviewer/PM по requirement map.
