# Controlled production deployment — P0-RELEASE-INTEGRATION-01 / release 2.58.351

**Статус:** **DEPLOYED and verified** на production target (контролируемый deploy).
Production БД не восстанавливалась, down-migration не выполнялась, активное
голосование/заказы/выплаты/обязательства не изменялись, старые backup не
удалялись, remote policy не менялась. Это deployment evidence, а не закрытие
P0 и не подтверждение будущего исхода голосования.

- **Дата/время:** 2026-12-15, production deploy 23:11:20–23:11:25 UTC;
  postflight снимок 23:15:08 UTC.
- **Источник:** owner P0 directive
  `plans/owner_inputs/2026-12-16-p0-production-recovery-durable-moderation.md`
  §3.4, §8 F01, §9–10; repo `AGENTS.md` §7/§8/§7.1.
- **Evidence base:** `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7`
  (`release/2.58.351-p0`, независимое ревью APPROVED/READY_TO_SHIP для
  controlled deployment).

## 1. Идентичность до/после

| | До | После |
|---|---|---|
| Target | `192.255.209.205` `/var/www/admin_bot`, unit `admin_bot` | тот же |
| Deployed HEAD | `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` | **`7a24af11b8eb3edb348b7160ec3fe4ef75f60df7`** |
| Branch | `release/2.58.350-lp-fixes` | **`release/2.58.351-p0`** |
| Tree | `c885277d53b03e629f66026a45f2de7ae50046b2` | `ca87a6fdf1889cd1c576ddbc4bab5d045c66b4a3` (product tree `997dc3c0f8d785e1af6c99c42b93a512d384822c`, candidate `ca37352bbc0eaa524cf2e2b84a08b21f285a47c7` + evidence docs) |
| APP_VERSION / health | `2.58.350`, HTTP 200 | **`2.58.351`**, local `/healthz` и public `https://admin-bot.duckdns.org/healthz` HTTP 200 `{"status":"ok","version":"2.58.351"}`; `/api/health` HTTP 200 |
| systemd | active/running, PID `4030434`, NRestarts 0 | active/running, PID `323661`, NRestarts `0`, ExecMainStatus `0`, ActiveEnterTimestamp `2026-12-15 23:11:25 UTC`; один процесс `bot.py` |
| `.deploy/release.json` | 2.58.350 @ `960994a0f` | 2.58.351 @ `7a24af11b`, previous 2.58.350/`960994a0f`, `dirty_tracked=false`, written `2026-12-15T23:11:25.055420Z` |
| Tracked worktree | clean | clean; pre-existing untracked `.cache/`, `Advanced`, `App`, `Apps` не тронуты |

Remote release ref `refs/heads/release/2.58.351-p0` = `7a24af11b…`
подтверждён до деплоя через `git ls-remote`.

## 2. Pre-deploy gate и backup

- Свежий read-only preflight выполнен до остановки: production `2.58.350`,
  health 200, unit active/running, один worker, tracked clean;
  `PRAGMA user_version=64`, `schema_migrations=(53,64)`,
  170 таблиц / 306 индексов / 6 триггеров; `SHOP_SCHEMA_VERSION=55`;
  `shop_runtime_cursors` и `idx_shop_orders_status_order` отсутствовали.
- **Backup decision:** использован существующий проверенный backup
  `/var/www/admin_bot/backups/p0a-vote-preflight_2.58.350_20261215T210800Z.db`
  (size `12,863,688,704` B, owner/mode `adminbot:adminbot 640`), SHA-256
  при перепроверке на хосте совпал:
  `e810230f76e7ecb502cee163fcc5b44a084aa9df2330cf3f24f023ee4a31a980`.
  Его `integrity_check=ok` и restore-тест в изоляции уже подтверждены в
  P0A evidence. Дополнительно backup открыт read-only: `user_version=64`,
  активный vote `open` с тем же deadline/IDs, 23 бюллетеня.
  Новый 12.9 GiB дубликат **не создавался**, потому что:
  1) миграция additive/schema-safe: глобальный `user_version` остаётся 64,
     shop 55→56 только добавляет таблицу/индекс, destructive DDL нет;
  2) rollback — code-only на `960994a0f`, без restore БД поверх голосов;
  3) последнее изменение бюллетеня `2026-12-15T21:06:34Z` было **до**
     backup `21:08:42Z`, то есть backup уже содержит актуальное состояние
     голосования/обязательств;
  4) свободное место до деплоя ограничено — `74G used / 20G avail (79%)`;
     дубликат 12.9G оставил бы ~7G и повышенный риск.
- Доступное место не расходовалось на лишнюю копию; старые backup не удалялись.
  Временные `-shm/-wal` sidecar-файлы, созданные read-only проверкой backup,
  удалены после проверки отсутствия открытых дескрипторов; основной `.db`
  не менялся, SHA-256 после проверки тот же.
- Перенос состояния БД на backup-снимок/откат БД не выполнялись и не
  планируются.

## 3. Активное голосование и обязательства (preflight == postflight)

Голосование на момент деплоя **не завершилось**: `state=open`, абсолютный
deadline **`2026-12-16T06:07:17Z`** (`closes_at=1797401237`), до деплоя ~7 ч.
Никаких действий с голосованием, правилами, сроками, голосами, заказом,
оплатой/грантом или Telegram-сообщениями не выполнялось.

| Поле | Значение (до и после деплоя) |
|---|---|
| Vote / order / grant | `235506abaff844579b648dc51417decb` / `ad403a76eb6b7b47a2e2425df4504098` / `ag1_6c83de8559a340239259d6f0d2496ae9` |
| Chat / scope | `-1002661910336` / `chat:-1002661910336` |
| Target / initiator / buyer | `479167456` / `5885953495`; `initiator_is_owner=false` |
| Действие | `ban`, `indefinite=true`, `duration_seconds=null`, `target_scope=member` |
| Deadline / revision | `2026-12-16T06:07:17Z` / `revision=1` |
| Poll / message / pin / control | `5262750125029070022` / `1283731` / `1283731` / `1283733` |
| Persisted ballots | 23 строки: `[0]` «За» = **12**, `[1]` «Против» = **10**, `[]` пусто/retracted = **1**; `max_updated_at=2026-12-15T21:06:34Z` — без потерь и без новых ручных изменений |
| Lifecycle/result/effect | `state=open`, `result_json={}`, `execution_ref=""`, `failure_reason=""`, `role_until=null`, `notified_at=null`; эффект ещё не применялся |
| Order | `moderation`, `status=executing`, `financial_state=admin_bypass`, `version=6`, `payment_charge_id=null`, `execution_ref=pending:235506…`, без повторного списания/изменения |
| Policy | `vote_policy/v1`, `approval=strictly_greater 1/2`, `quorum=0`, `required_quorum=0`, `small_chat.applied=false`, `validity_seconds=0`, hash `sha256:053079b2…209e8` — frozen без изменений |

- **Telegram read-only `getChat`** (pre-deploy ~23:09Z и post-deploy ~23:12Z):
  pinned message `1283731`, poll `5262750125029070022`, `is_closed=false`,
  `type=regular`, options `["За","Против"]`, `total_voter_count=24`,
  `voter_count=[14,10]`, pin и группа `supergroup` без изменений. Сохранённое
  расхождение persisted 12/10/1 против native 14/10 (2 голоса «За»,
  утраченные ранее из-за SQLite lock до P0AB) остаётся как есть; голоса
  вручную не подделывались/не добавлялись и не пересчитывались.
- **Остальные обязательства сохранены:** активная directive
  `md1_ad2ae9983f7149b297e58c0546b905aa` (order `7127c0ed…`,
  `expires_at=2026-12-22T05:39:15Z`, `state=active`, `run_count=0`);
  4 service claims (`held`×3, `pending/shared`×1, включая moderation claim
  активного vote); 9 paused memory jobs (`memory.topics.consolidate`,
  тот же состав ID/attempt); order status: `delivered=48`, `cancelled=38`,
  `executing=1`; effects: 25 строк без pending/unknown/failed
  (`directive_step applied=3`, `kick applied=2`, `moderation_resource superseded=11`,
  `mute reverted=3`, `mute superseded=3`, `unmute reverted=3`);
  `shop_moderation_rules=0`, `action_control_state=0`,
  `shop_vote_notifications=0` для активного vote. Все проверено до и после.

## 4. Остановка, checkout и запуск

1. `2026-12-15T23:11:20Z` — `systemctl stop admin_bot`. Graceful shutdown
   зафиксирован в journal (`Polling stopped`, scheduler/workers stopped,
   SQLite/PG closed, `bye`).
2. `2026-12-15T23:11:24Z` — подтверждено: `ActiveState=inactive`,
   `SubState=dead`, `MainPID=0`, процессов `/var/www/admin_bot/bot.py` нет.
   Старый worker не работал во время переключения; старый и новый worker
   не исполняли эффекты конкурентно.
3. Checkout `release/2.58.351-p0` на точный `7a24af11b…`; tracked clean,
   untracked `.cache/`, `Advanced`, `App`, `Apps` сохранены.
4. `2026-12-15T23:11:25.055Z` — записан `.deploy/release.json` штатным
   `tools/release_manifest.py`.
5. `2026-12-15T23:11:25Z` — `systemctl start admin_bot`; новый MainPID
   `323661`, один процесс. Простой сервиса ≈5 секунд (23:11:20–23:11:25Z);
   health 2.58.351 подтверждён в 23:11:48Z (~23 с после старта).
6. Ошибок startup нет. В логах: `[database] migrations: current user_version=64 |
   pending=[] → complete user_version=64` (0.0s), `[shop] durable service ready`,
   `loop_lag_watchdog` запущен.

## 5. Схема и миграция

- Глобальный `PRAGMA user_version` остался **64**; `schema_migrations=(53,64)`,
  новых глобальных migration step нет.
- `SHOP_SCHEMA_VERSION` в коде = **56**; аддитивно созданы:
  `shop_runtime_cursors` (колонки `name`, `cursor`, `updated_at`) и индекс
  `idx_shop_orders_status_order`.
- Объекты после старта: **171 таблица** (+1), **308 индексов** (+2: явный
  индекс + autoindex новой таблицы), **6 триггеров**. Повторный startup
  идемпотентен (`CREATE ... IF NOT EXISTS`), данные существующих таблиц
  не изменялись; строки/счётчики голосования, заказов и обязательств
  совпали с preflight.
- Live `PRAGMA quick_check(1)` на 12.9 GB БД в окне деплоя не запускался
  (как и в предыдущем deploy 2.58.350 — ожидаемо >5 мин и лишняя I/O
  нагрузка при активном голосовании); целостность подтверждена проверенным
  backup `integrity_check=ok` + успешными read/schema/commit операциями.

## 6. Postflight: логи, APINet, NanoGPT, circuit/retry, loop/reconcile

Окно: `2026-12-15T23:11:25Z` → `23:15:08Z` (488 строк journal; санитизированная
сводка без IBM trace/секретов — [`checks/postflight.json`](checks/postflight.json)
и [`checks/postflight-logs.txt`](checks/postflight-logs.txt)).

- **APINet / `chat/completions`: 0 обращений.** В логах `chat/completions = 0`,
  `/v1/chat = 0`. Все 3 упоминания APINet — startup capability guard
  `services.model_slots` с `category=unsupported_capability`,
  `reason=embedding_only_endpoint` (`answers.reserve`, `legacy_fallback`,
  общая проверка) — **без HTTP-вызова**. Это подтверждает, что APINet
  отклонён как chat/reserve до сети. Embedding-назначение сохранено.
- **Маршруты:** startup validation приняла `answers.primary` =
  `https://nano-gpt.com/api/v1` / `deepseek/deepseek-v4.1-flash-1017-uncensored`
  и `service.primary` = `https://openrouter.ai/api/v1` /
  `nvidia/nemotron-3-ultra-550b-a55b:free` + NanoGPT answers. Health-пробы
  (`/healthz` local/public, `/api/health`) вернули 200; неавторизованный
  `/api/status` вернул 401 и не запускал chat-probe. Прямой живой
  пользовательской реплики/LLM-вызова в production этим деплоем не
  отправлялось, поэтому фактическое «NanoGPT normal dialogue/summary recovery»
  не заявляется как проверенное live — подтверждены effective route
  validation, отсутствие ошибок/шторма и нулевые APINet chat-вызовы.
- **Ошибки/retry/circuit:** в окне 1 ERROR — уже существовавший внешний
  `random.source` / IBM Quantum (`invalid_instance`), не связан с P0,
  магазином/голосованием/LLM; raw traceback с внешними деталями исключён
  из evidence. Нет `429`, `402 insufficient_balance`, `403 insufficient_user_quota`,
  `database is locked`, `poll_answer` ошибок, circuit storm или повторного
  штурма провайдеров; 9 WARNING — startup capability rejections + NASA/IBM
  unrelated предупреждения, без повторов.
- **Loop lag / watchdog / reconcile:** `loop_lag_watchdog` запущен, ни одного
  warning `lag_ms`/порог 5s после старта нет. За окно 43 reconcile/ticks:
  `reconcile duration_ms 0.15–3.64`, `lock_wait_ms_max=0.0`, 5 SQL statements
  на tick, `settled=0`, `scanned=1`; `tick duration_ms` 2.6–175.57 (единичный
  более длинный тик без stall/watchdog), голосование не потеряно, новых
  голосов в окне не поступало (бюллетени те же 12/10/1).
- **Прочее:** `services.task_jobs` counts: completed +1 (149134→149135),
  failed +1 (1982→1983, тот же IBM `random.source`); paused=9 без изменений;
  moderation rules/control state пусты; `shop_vote_notifications=0`.
- **Диск:** после деплоя `df -h` = 74G used / 20G avail (79%); точный
  `statvfs`: free `21,096,677,376` B (~19.65 GiB), used 74.9%.
  `manage.py disk audit` (read-only): db_backup 1 (11.0 GiB), deploy_backup 2
  (22.0 GiB), other includes verified P0A backup (12.0 GiB), total 45.0 GiB;
  `manage.py disk cleanup` dry-run: `candidates=0 bytes=0`. `--apply` не
  запускался (нечего удалять; выполнение соответствовало бы hard constraint
  «не удалять существующие backup/данные»). Все backup, БД, WAL/SHM сохранены.

## 7. Rollback plan / status

**Статус:** rollback не потребовался, deploy стабилен.

- **Code-only rollback (проверенная совместимость):** после CLEAN STOP
  (`systemctl stop admin_bot`, подтвердить отсутствие `bot.py`) вернуть
  checkout на `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` (`release/2.58.350-lp-fixes`)
  и запустить unit. Старый код 2.58.350 не читает `shop_runtime_cursors` и
  новый индекс, данные/голоса/заказы/обязательства сохраняются; схема
  `user_version=64`, down-migration не нужна.
- **DB restore запрещён как штатный путь:** не восстанавливать backup
  (включая P0A) поверх принятых голосов/заказов/директив; при проблеме —
  forward-fix или согласованное безопасное восстановление, сохраняющее
  пользовательские данные. DB/WAL/SHM не удалять/не пересоздавать.
- Все активные обязательства, голосование, deadline, message/poll/pin/control
  IDs и ledger после деплоя проверены и сохранены.

## 8. Следующие шаги / честные ограничения (follow-up)

1. **Голосование ещё идёт:** deadline `2026-12-16T06:07:17Z` не наступил.
   После наступления срока требуется отдельная durable-проверка фактического
   исхода: tally/terminal result по ledger, применение/сверка эффекта бана
   в Telegram, unpin/cleanup/уведомления, отсутствие повторного списания.
   Не воскрешать голосование и не подделывать PASS заранее.
2. Persisted vs Telegram расхождение (12/10/1 в БД против 14/10 в native)
   сохраняется как историческое последствие двух ранее утраченных голосов
   из-за SQLite lock; деплой ничего не потерял и не добавил вручную.
3. NanoGPT live-диалог/фоновая summary-реплика в этом деплой-окне не
   отправлялась (production не используется для тестовых сообщений);
   подтверждены эффективные маршруты, отсутствие ошибок/шторма и zero APINet
   chat. Отдельная live-проверка диалога остаётся в рамках P0-приёмки/иных
   разрешённых проверок.
4. Workflow task/маркер DONE этим DevOps-документом не изменяются —
   завершение и учёт выполняет Orchestrator.

Артефакты: [`checks/preflight.json`](checks/preflight.json),
[`checks/postflight.json`](checks/postflight.json),
[`checks/postflight-logs.txt`](checks/postflight-logs.txt),
[`checks/telegram-readonly.json`](checks/telegram-readonly.json),
`SHA256SUMS`.
