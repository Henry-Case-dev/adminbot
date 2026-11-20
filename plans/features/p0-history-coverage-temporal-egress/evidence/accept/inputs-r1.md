# HC-ACCEPT inputs r1 — production snapshot + effective config (read-only)

```json
{
  "schema": "p0-hc-accept-inputs-r1",
  "task": "p0-history-coverage-temporal-egress-01",
  "slice": "HC-ACCEPT",
  "kind": "read-only production inputs (no deploy, no restart, no DB write)",
  "candidate": "not applicable - inputs lane, no product diff",
  "production_version": "2.58.225",
  "production_sha": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "snapshot_sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
  "snapshot_size_bytes": 4721844224,
  "archive_as_of_utc": "2026-11-20T15:14:26Z",
  "schema_user_version": 48,
  "recommended_chat_id": -1002661910336,
  "secondary_chat_id": -1004482340693,
  "verdict": "INPUTS_READY (pinned snapshot + config; Telegram payload capture still pending)",
  "supported_rows": ["HC-ACC-PAIRED (inputs)", "HC-ACC-HISTORY (inputs)", "HC-ACC-TIME (inputs)", "HC-ACC-CHANNELS (inputs)"],
  "not_supported_by_this_lane": ["HC-ACC-TELEGRAM", "HC-ACC-FREE-SPEECH", "HC-ACC-NO-OBJECTIVITY"],
  "evidence_owner": "DevOps",
  "evidence_runs": 2
}
```

## 1. Что сделано и чего не сделано

Собраны входы для paired baseline/candidate батарей `HC-ACCEPT` на реальном архиве production 2.58.225:
точный predeploy-снимок БД, его хеш/схема/статистика, as-of, кандидаты чатов и провенанс effective config.

Не выполнялось (и не должно было): деплой, рестарт, `git pull`, запись в production БД, изменение `.env`/настроек,
создание файлов на сервере, переиндексация, вызов LLM от имени бота.

## 2. Production identity (runtime, не декларация)

| Поле | Значение |
|---|---|
| commit | `1b7d43333b5be8fcbceff2fc82ff8436e5947e9d` |
| ветка | `release/mod-acl-m4b2-2.58.225` (не `master`) |
| `git status --porcelain` | пусто (чистое дерево) |
| `APP_VERSION` (config/settings.py) | `2.58.225` |
| schema в коде | `_SCHEMA_VERSION_RANDOM_BATCH_PROVENANCE = 48` |
| unit `admin_bot` | `active/running`, `NRestarts=0`, старт `2026-11-20T15:18:44Z`, MainPID 2703648 |
| ExecStart | `/var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py` |
| HTTP `https://admin-bot.duckdns.org/healthz` | `200 {"status":"ok","version":"2.58.225"}` |
| HTTP `/api/health` | `200` |
| диск `/` | 99G, занято 34G, свободно 60G (37%) |
| `backups/` | 13G |

Совпадает с фактическим base, зафиксированным в `evidence/cov/review-a-r1.md` (`1b7d43333…`), то есть снапшот снят ровно с работающего релиза, а не с подготовительного `master`.

## 3. Snapshot

- remote: `/var/www/admin_bot/backups/predeploy-258225-20261120T151434Z.db`
- size `4 721 844 224` B, mtime `2026-11-20T15:14:45Z`
- `sha256 = b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7`
- рядом `-wal` = **0 байт**, `-shm` = 32 KiB → копия самодостаточна для состояния 15:14:45Z
- `PRAGMA user_version = 48` = schema, объявленная в коде prod; `PRAGMA quick_check = ok`
- `journal_mode = wal`, `page_size 4096`, `page_count 1 152 794`, `freelist 2`
- объектов схемы: 129 таблиц + 121 индекс; `schema_sha256 = e4d96607aa32413a87ffb26b4831b12fe7d3c032d445f018a5f4f1c7b7308714`
- ключевые счётчики: `smart_messages 2 100 590`, `mca_bot_outputs 1 815`, `summary_source_windows 28`, `chat_running_summary 2`

Локальная копия: `C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc\snapshot-2.58.225.db`
(вне Git-репозитория, 4 721 844 224 B). Проверка копии: sha256 совпал с remote,
локальный `quick_check = ok`, схема-хеш и счётчики идентичны → копия действительно тот же архив,
а не усечённый файл.

Рядом лежат `accept-inputs.json` (машиночитаемые входы) и `effective-config.json` (провенанс конфигурации).

## 4. As-of

`as_of = max(smart_messages.timestamp) = 1795187666 = 2026-11-20T15:14:26Z`.

Это момент backup-копии, а не «сейчас»: production продолжил работу после 15:14Z (live DB 4.78 GB, WAL 13 MB).
ACCEPT-прогоны обязаны фиксировать этот as-of и не подмешивать более поздние сообщения.

## 5. Чаты (только id и counts, без текста)

| chat_id | сообщений | первое (UTC) | последнее (UTC) | авторов | bot-строк в истории | bot-outputs (`mca_bot_outputs`, для трёх аудируемых чатов) |
|---|---:|---|---|---:|---:|---:|
| **-1002661910336** | 2 087 571 | 2022-12-07T13:31:38Z | 2026-11-20T15:14:26Z | 266 | 394 | 1404 |
| -1004482340693 | 12 791 | 2026-10-08T16:24:13Z | 2026-11-20T13:28:46Z | 15 | 0 | 400 |
| 5885953495 | 203 | 2026-08-22T15:53:45Z | 2026-11-18T06:51:48Z | 1 | 0 | 10 |
| 1313107079 | 9 | 2026-08-30T08:48:14Z | 2026-11-15T10:18:54Z | 1 | 0 | не запрашивалось |

Bot user id взят из `mca_bot_outputs.bot_user_id` (значение `8802473181`), а не из секретов.
Строки бота внутри `smart_messages` есть только в `-1002661910336` и только за
`2026-09-01T09:36:42Z … 2026-09-04T10:40:12Z` (394 шт.); остальные bot-выходы живут в `mca_bot_outputs`
(1815 строк на 4 чата). Это надо учитывать в батарее `HC-ACC-CHANNELS`/`HC-TIME-PAYLOAD-PROOF`:
«user+bot» в истории — это ровно этот короткий интервал, а не весь архив.

**Рекомендация: primary `-1002661910336`.** Причины: только он даёт окна 400/2000 сообщений и по-настоящему
многостраничные сегменты (2.09M строк, 266 авторов, 2022-12…2026-11, многотемность), и только в нём есть
bot-строки внутри истории. **Secondary `-1004482340693`** — 12.8k сообщений, 15 авторов, 400 bot-outputs,
плотная свежая активность: удобен для 10ч/24ч и latency-чувствительных прогонов без гигантских выборок.
Третий (`5885953495`) — личный монолог, для парных батарей не показателен.

## 6. Effective config (провенанс, без секретов)

`measurement_source`: живой `/proc/<MainPID>/environ` (157 ключей) + импорт `config.settings` интерпретатором
юнита (`venv/bin/python`, cwd `/var/www/admin_bot`) + sha256 файла `.env`. Значения не подставлялись из репозитория,
поэтому «effective» — это то, что реально видит процесс.

- `.env`: `sha256 a490fc0c814143a7e710b03d70ffe6bc13b7b4165cfebd6a8ba59f422a9fe916`, 8184 B, 157 ключей
- значения settings: `sha256 285480b9018997faa9d8216b39f817d4c93ad4dcf42a137cd5f043fa39faeb87`
- файл провенанса: `effective-config.json`, `sha256 150627befe24299e005fe2b53fc194ff6c54f7f67f9c57f543e1e0e9151b9f95`

Закреплённые значения, важные для сопоставимости baseline/candidate:

| ключ | значение |
|---|---|
| `LLM_MODEL_NAME` / fallback | `deepseek-v4-flash` / `deepseek-v4-flash` |
| `EMBEDDING_MODEL_NAME` | `gemini-embedding-001` |
| LLM endpoint host | `https://nano-gpt.com` (fallback `https://api.deepseek.com`) |
| `GOODMORNING_TZ` / `CHAT_TIMEZONE` | `Asia/Yekaterinburg` / пусто → зона берётся из дефолта кода |
| `CHAT_CONTEXT_BUDGET_TOKENS` / ceiling / fill | 24000 / 32000 / 0.8 |
| `CHAT_MODEL_CONTEXT_WINDOW` / resolver | `null` / `true` (окно резолвится динамически) |
| `MCA_EGRESS_GUARD_ENABLED` | `true` |
| `GRAPH_RAG_ENABLED` / `GRAPH_RAG_FACTS_LIMIT` | `true` / 10 |
| `SUMMARY_ENABLED` / durable source window | `true` / `true` |
| `DIRECT_L1_ENABLED` | `true` |

Секреты: 17 имён (API keys, DSN, токены) зафиксированы только как «present» — значения не читались и не печатались.

## 7. Команды (санитизировано)

Оба SSH-подключения — по паролю из `deploy_commands.txt`, без ретраев; неудачных auth не было (0).
Скрипты передавались через `bash -s` (stdin), поэтому на сервере не создавалось ни одного файла.

```text
# connect #1 (recon) и #2 (main) — одиночные, timeout 15s на connect
git rev-parse HEAD; git branch --show-current; git status --porcelain
systemctl show admin_bot -p ActiveState -p SubState -p MainPID -p NRestarts -p ExecMainStartTimestamp -p ExecStart
df -h /; du -sh backups
sha256sum backups/predeploy-258225-20261120T151434Z.db
stat -c '%n %s %Y' backups/predeploy-258225-20261120T151434Z.db
ls -l local_database.db local_database.db-wal

# read-only SQL через python (venv/bin/python), без записи:
sqlite3.connect("file:<db>?mode=ro", uri=True); PRAGMA query_only=ON
PRAGMA user_version; PRAGMA quick_check; PRAGMA journal_mode; PRAGMA page_count
SELECT chat_id, count(*), MIN(timestamp), MAX(timestamp), COUNT(DISTINCT user_id)
  FROM smart_messages GROUP BY chat_id ORDER BY 2 DESC LIMIT 6
SELECT user_id, count(*), MAX(timestamp) FROM smart_messages WHERE chat_id=? GROUP BY user_id ORDER BY 2 DESC LIMIT 5
SELECT DISTINCT bot_user_id FROM mca_bot_outputs WHERE bot_user_id IS NOT NULL
SELECT count(*) FROM smart_messages WHERE chat_id=? AND user_id=?   -- bot-строки
SELECT count(*) FROM mca_bot_outputs WHERE chat_id=?                 -- bot-выходы

# effective config:
cat /proc/<MainPID>/environ            # только чтение, в python-парсер
venv/bin/python - <<'PY' ... from config.settings import settings ... PY   # PYTHONDONTWRITEBYTECODE=1
sha256sum /var/www/admin_bot/.env      # файл хешировался, содержимое не выводилось
```

Копирование: один SFTP-канал на том же подключении #2, 4.72 GB, ~6.1 MB/s, локальный sha256 сверен с remote.

## 8. Cleanup и доказательство неизменности

| Проверка | Результат |
|---|---|
| sha256 backup до работы | `b907d4c1…3e06e7` |
| sha256 backup после работы | `b907d4c1…3e06e7` (идентичен) |
| mtime backup до/после | `1795187685` / `1795187685` |
| временные файлы на сервере | 0 (скрипты шли через stdin) |
| `__pycache__`/`*.pyc` новее 30 мин | нет (`PYTHONDONTWRITEBYTECODE=1`) |
| `find /var/www/admin_bot /tmp -newermt '-30 minutes' -type f` | пусто (кроме live DB/backups, исключены) |
| процессы с `ppid=1` после работы | только предсуществующие системные демоны (multipathd, fail2ban-server, polkitd, qemu-ga, udisksd, xray, containerd, rsyslogd, ModemManager) — наших нет |
| health после работы | `/healthz 200`, `/api/health 200` |

## 9. Ограничения и что осталось неизвестным

1. **`HC-ACC-TELEGRAM` не покрыт**: payload-захват Bot API (`parse_mode`/`entities`/chunks/message_id) в этой линии не делался — нужен harness-шаг C1/C2.
2. **`HC-ACC-FREE-SPEECH` / `HC-ACC-NO-OBJECTIVITY`** — содержательные проверки Writer, входы для них даны (снимок + модель), но доказательства не создаются DevOps-линией.
3. **Bot/user split**: разделимы только 394 bot-строки (bot uid `8802473181`, 2026-09-01…04). Для остального периода bot-сторона доступна лишь как `mca_bot_outputs`, не как строки истории.
4. **Динамическая capacity**: `CHAT_MODEL_CONTEXT_WINDOW=null` + resolver ON → ACCEPT-прогон обязан записать фактически резолвнутое окно в момент прогона; предполагать 24000/32000 нельзя.
5. **`CHAT_TIMEZONE` пуст**: зона — фабричный дефолт (`Asia/Yekaterinburg`, подтверждён смещением `+05:00` в логах), а не чатовый override. Для DST/полуночных кейсов это надо фиксировать явно.
6. **`POSTGRES_DSN` присутствует в env**, но хранилище релиза — SQLite (`local_database.db` 4.78 GB); DSN не опрашивался, overrides `bot_settings` к этому деплою не применяются.
7. **Снапшот не live-БД**: `-wal` 0 байт, восстановление WAL-крайних случаев на нём проверять нельзя.
8. Ветка prod — `release/mod-acl-m4b2-2.58.225`, не `master`; при последующих сверках «master == prod» нельзя.

## 10. Как использовать в ACCEPT

- брать локальную копию `snapshot-2.58.225.db` (sha `b907d4c1…`), открывать `mode=ro&immutable=1`;
- жёстко закрепить: as-of `2026-11-20T15:14:26Z`, модель `deepseek-v4-flash`, провайдер `nano-gpt.com`,
  tz `Asia/Yekaterinburg`, бюджеты 24000/32000/0.8, resolver ON (с записью фактического окна);
- primary-чат `-1002661910336`, secondary `-1004482340693`;
- не подмешивать live-БД и не «освежать» as-of: это разные состояния архива.
