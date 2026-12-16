# Controlled production deployment — P0-MODERATION-DURABLE-HOTFIX-01 / 2.58.353

**Статус:** **DEPLOYED** на production и проверен фактическими postflight-снимками.
Восстановление существующего failed/cancelled заказа выполнено отдельно в той же
операции; его результат — в [`RESTORE.md`](RESTORE.md).

- **Задача:** `P0-MODERATION-DURABLE-HOTFIX-01` (экстренный controlled hotfix и
  авторизованное восстановление существующего обязательства).
- **Target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`.
- **Точный выложенный ref:** `61a764dacefae578d7f222e6f70d42b568aadcee`
  (`release/2.58.353-p0-moderation-hotfix`, tree
  `45a070475fec25131f821ab33cbebf4b4e608049`), продуктовая версия `2.58.353`.
- **Одобренный product candidate:** `3962dfa1ba30b7f75a9b93f2bcf5f8c18c6123e3`.
  Product code diff `3962dfa1b → 61a764dac` пуст; между ними только evidence/docs.
  Remote tip ветки после fetch — `f2d4de00c37601e3b377f6077b4b9ad0e5d034ea`
  (ещё одно evidence-only изменение `REVIEW.md` поверх `61a764dac`, без кода).
  Выложен именно утверждённый ref `61a764dac`.
- **База production до деплоя:** `a061aacd43d5726a987227deaac1dbf884663ced`
  (`release/2.58.352-p0-vote-hotfix`, версия `2.58.352`, tree
  `2f190aa11cf5d7e3721cb3387371b73d1d26faef`).

## 1. Идентичность до/после

| | До | После |
|---|---|---|
| HEAD | `a061aacd43d5726a987227deaac1dbf884663ced` | **`61a764dacefae578d7f222e6f70d42b568aadcee`** |
| Branch | `release/2.58.352-p0-vote-hotfix` | **`release/2.58.353-p0-moderation-hotfix`** |
| Tree | `2f190aa11cf5d7e3721cb3387371b73d1d26faef` | `45a070475fec25131f821ab33cbebf4b4e608049` |
| Tracked status | clean; untracked `.cache/`, `Advanced`, `App`, `Apps` | clean; те же untracked сохранены |
| Manifest `.deploy/release.json` | `2.58.352` @ `a061aacd4` | **`2.58.353` @ `61a764dac`**, previous `2.58.352` / `a061aacd4`, `deployed_at=2026-12-16T09:35:18.063961Z`, `dirty_tracked=false` |
| Health local/public | HTTP 200, `2.58.352` | **HTTP 200, `{"status":"ok","version":"2.58.353"}`** (оба) |
| systemd | active/running, PID `426810`, NRestarts `0` | active/running, PID `512249` (после деплоя), затем `513048` после рестарта для restoration; NRestarts `0`, ExecMainStatus `0` |
| Worker | один `bot.py` PID `426810` | один `bot.py` PID `513048`; старый PID остановлен |

## 2. Хронология UTC (2026-12-16)

- `09:33:33–09:34:48Z` — read-only preflight: production `2.58.352`, health 200,
  один worker, tracked clean, схема `user_version=64` / shop `56`, backup проверен.
- `09:35:15Z` — начало операции; clean stop `admin_bot`; `09:35:17Z` — unit
  `inactive/dead`, `MainPID=0`, процессов `bot.py` нет.
- `09:35:17Z` — checkout точного ref `61a764dac`; `09:35:18.063961Z` — записан
  manifest; `09:35:18Z` — старт unit; **`09:35:25Z`** — health `2.58.353` готов.
- `09:37:00Z` — повторный clean stop для восстановления (см. `RESTORE.md`);
  `09:37:04–09:37:08Z` — dry-run/restoration/repeat; `09:37:11Z` — старт unit;
  **`09:37:17Z`** — health `2.58.353` готов; финальный снимок `09:40:05Z`.

Во время простоев старый и новый worker одновременно не работали.

## 3. Preflight, backup, диск

- Production до деплоя: HEAD `a061aacd4`, ветка `release/2.58.352-p0-vote-hotfix`,
  tracked clean; единственный worker PID `426810`; health 200 `2.58.352`.
- Схема до деплоя: `PRAGMA user_version=64`, `schema_migrations` 53 (max 64),
  171 таблица / 308 индексов / 6 триггеров; `SHOP_SCHEMA_VERSION=56`.
- **Backup:** использован существующий проверенный полный backup
  `/var/www/admin_bot/backups/p0a-vote-preflight_2.58.350_20261215T210800Z.db`
  (`12,863,688,704` B, mode `640`, owner `adminbot:adminbot`, mtime
  `2026-12-15T21:08:42Z`, header `SQLite format 3\0`; SHA-256 из P0A evidence
  `e810230f76e7ecb502cee163fcc5b44a084aa9df2330cf3f24f023ee4a31a980`,
  размер/mtime не менялись). Новый 12.9 GiB дубликат не создавался: DDL/миграций
  нет, rollback — code-only, свободное место ~19 GiB (75G used / 19G avail / 80%).
- `python manage.py disk audit` (read-only): backups 45.3 GiB (db_backup 1,
  deploy_backup 2, facts_export 1, jsonl_retention 5, other 21), immutable 0.
  `python manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.

## 4. Проверка развёрнутого кандидата

- `APP_VERSION = "2.58.353"`; `SHOP_SCHEMA_VERSION = 56`; глобальная схема
  `user_version=64`, `schema_migrations` 53/max64, объекты 171/308/6 — без DDL.
- Prompt seals не изменены: `shop-moderation-intent-10`,
  `shop-moderation-edit-intent-06`, `FACTORY_SET_SHA256_12 = "487057e586e7"`.
- Update gate активен: `DurableUpdateDispatcher` импортирован, в `bot.py`
  используется `dp = DurableUpdateDispatcher(storage=MemoryStorage())`.
- Moderation join handler развёрнут: импорт `handlers.moderation_join`,
  `setup_moderation_join(db=db, bot=bot)` вызывается, router зарегистрирован в
  `bot.py`; `scripts/restore_moderation_order.py` и
  `services/moderation_restoration.py` присутствуют.
- SHA-256 развёрнутых изменённых файлов зафиксированы в
  [`checks/deployed-static-checks.json`](checks/deployed-static-checks.json).

## 5. Postflight-логи и стабильность

Окно деплоя `09:35:18–09:36:58Z`: 322 строки (INFO 273, WARNING 7, ERROR 1).
Окно после restoration `09:37:04–09:40:03Z`: 391 строка (INFO 342, WARNING 7,
ERROR 1), 34 tick/recover metrics, один worker, NRestarts=0.

- Нет стартовых ошибок: `[database] migrations: complete | user_version=64`,
  `[shop] durable service ready | migration=53`, `Bot started`, `Start polling`.
- Ключевые счётчики: `chat/completions=0`, `/v1/chat=0`, `APINet=0`,
  `database is locked=0`, `poll_answer=0`, `spool=0`, `stopPoll=0`, `lag_ms=0`,
  `402 insufficient=0`, `403 insufficient=0`, `circuit=0`.
- 1 ERROR — та же внешняя фоновая ошибка `random.source`/IBM Quantum
  (`IbmError invalid_instance`), не связанная с hotfix/голосованием/заказом;
  присутствовала до операции. 7 WARNING — 3 отклонения запрещённого
  embedding-only APINet-маршрута без HTTP-вызова, 1 FTS-only notice, 2 внешних
  IBM warning, 1 unmapped reason_code.
- Единственное вхождение подстроки `429` в post-restore окне — цифры внутри
  float `shop_lock_wait_seconds` в INFO-строке метрик, не HTTP 429.
- Production temp-файлы операции (`/tmp/p0_*`) удалены; tracked tree clean.

## 6. Rollback и ограничения

- **Rollback не потребовался.** При критическом сбое после clean stop/quiesce
  допустим **code-only rollback** на `a061aacd43d5726a987227deaac1dbf884663ced`
  (`2.58.352`): схема совместима (`user_version=64`, shop `56`, DDL не было).
  **DB restore поверх принятых голосов/заказов запрещён**; исправление данных —
  только audit forward-fix. Сохранённые backup/DB/WAL/SHM не удалять.
- Восстановление executed applied без повторного ban (подробности в
  [`RESTORE.md`](RESTORE.md)); raw `getChatMember` после операции —
  `kicked`/`ChatMemberBanned`, `until_date=0`.
- Живой сценарий возвращения участника и срабатывания join guard на будущем
  join в этой операции не воспроизводился (нет искусственных joins/votes/банов);
  guard активен и проверен по состоянию БД. Независимая live-приёмка после
  возвращения остаётся отдельным шагом.
- Workflow task/статус DONE этим документом не изменяются — учитывает
  Orchestrator.

Артефакты: [`checks/preflight.json`](checks/preflight.json),
[`checks/deploy-transcript.txt`](checks/deploy-transcript.txt),
[`checks/deployed-static-checks.json`](checks/deployed-static-checks.json),
[`checks/pre-restore-snapshot.json`](checks/pre-restore-snapshot.json),
[`checks/dry-run.json`](checks/dry-run.json),
[`checks/restoration.json`](checks/restoration.json),
[`checks/post-restore-snapshot.json`](checks/post-restore-snapshot.json),
[`checks/telegram-readonly.json`](checks/telegram-readonly.json),
[`checks/postflight.json`](checks/postflight.json),
[`checks/logs-summary.txt`](checks/logs-summary.txt),
[`checks/disk-and-cleanup.txt`](checks/disk-and-cleanup.txt),
[`checks/restore-transcript.txt`](checks/restore-transcript.txt),
[`SHA256SUMS`](SHA256SUMS).
