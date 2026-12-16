# Controlled production deployment — P0-VOTE-HOTFIX-2.58.352-01 / 2.58.352

**Статус:** **DEPLOYED and verified** на production target. Controlled hotfix
доставлен до active vote deadline `2026-12-16T06:07:17Z`; итог голосования
после deadline в этой задаче не ожидался и не объявляется.

Production БД не восстанавливалась, destructive/новая миграция не выполнялась,
активное голосование/баллы/бюллетени/заказ/грант/пин/эффекты/правила/срок
не изменялись, `stopPoll`/vote API не вызывались, старые backup сохранены,
новый 12.9 GiB дубликат не создавался, второй worker не запускался.

- **Task:** `P0-VOTE-HOTFIX-2.58.352-01`
- **Target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`
- **Exact approved ref:** branch `release/2.58.352-p0-vote-hotfix` tip
  `a061aacd43d5726a987227deaac1dbf884663ced` (product code/tree `c943afe93`;
  delivery branch tip adds only `evidence/p0-vote-hotfix-2.58.352/*` docs,
  product code diff vs `c943afe93` is empty)
- **Base production:** `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7` / `2.58.351`
- **Независимое ревью:** APPROVED for controlled deployment (runtime code),
  с nonblocking docs-only замечанием по формулировкам `CHANGELOG.md` и
  комментария `APP_VERSION`; docs/product по указанию не редактировались.

## 1. Идентичность до/после

| | До | После |
|---|---|---|
| Target | `192.255.209.205` `/var/www/admin_bot`, unit `admin_bot` | тот же |
| Deployed HEAD | `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7` | **`a061aacd43d5726a987227deaac1dbf884663ced`** |
| Branch | `release/2.58.351-p0` | **`release/2.58.352-p0-vote-hotfix`** |
| Tree | `ca87a6fdf1889cd1c576ddbc4bab5d045c66b4a3` | `2f190aa11cf5d7e3721cb3387371b73d1d26faef` |
| APP_VERSION / health | `2.58.351`, HTTP 200 | **`2.58.352`**, local `/healthz` и public `https://admin-bot.duckdns.org/healthz` HTTP 200 `{"status":"ok","version":"2.58.352"}`, `/api/health` HTTP 200 |
| systemd | active/running, PID `323661`, NRestarts `0` | active/running, PID `426810`, NRestarts `0`, ExecMainStatus `0`, ActiveEnterTimestamp `2026-12-16 04:29:30 UTC`; один процесс `bot.py` (родитель `1`), listener `127.0.0.1:8000` у PID `426810` |
| `.deploy/release.json` | `2.58.351` @ `7a24af11b` | `2.58.352` @ `a061aacd4`, previous `2.58.351`/`7a24af11b`, release_branch `release/2.58.352-p0-vote-hotfix`, `dirty_tracked=false`, written `2026-12-16T04:29:30.632754Z` |
| Tracked worktree | clean | clean; untracked `.cache/`, `Advanced`, `App`, `Apps` сохранены |
| Manifest identity | — | `.deploy/release.json` записан штатным `tools/release_manifest.py` до старта |

Remote ref `refs/heads/release/2.58.352-p0-vote-hotfix` = `a061aacd4…`
подтверждён через `git ls-remote` и `git fetch` до остановки. На production
`git diff --name-only c943afe93 HEAD` содержит только 6 evidence-файлов
`evidence/p0-vote-hotfix-2.58.352/*`; product code diff отсутствует.
Product diff `7a24af11b → a061aacd4` соответствует одобренному минимальному
хотфиксу (vote reconcile fail-closed/spool/update gate + version 2.58.352,
tests и docs/evidence); memory/combined изменения и `mca_experience_jobs` не
входят.

## 2. Время операции (UTC)

- Read-only preflight: `04:22–04:28Z` (production `2.58.351`, health 200,
  unit active/running, один worker, tracked clean, схема 64/56, active vote
  open, backup проверен).
- Stop: команда `04:28:53Z`; graceful shutdown завершён (`elapsed_ms=408`,
  `bye`), `admin_bot.service: Deactivated successfully` в `04:28:55Z`;
  `ActiveState=inactive`, `SubState=dead`, `MainPID=0`, процессов
  `/var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py` нет.
- Checkout exact ref `a061aacd43d5726a987227deaac1dbf884663ced`: `04:29:30Z`;
  tree `2f190aa1…` подтверждён.
- Manifest written: `2026-12-16T04:29:30.632754Z`.
- Старт unit: `04:29:30Z`; health `2.58.352` готов `04:29:38Z` (local и
  public HTTP 200). Простой unit ≈35–37 с (stop → start), старт → health ≈8 с.
- Postflight финальный снимок: `2026-12-16T04:33:04Z`.

Во время простоя старый worker не работал; одновременно старый и новый
worker не исполняли эффекты; новых `poll_answer`/бюллетеней в окне не было.

## 3. Preflight и backup

- Production preflight: `7a24af11b…` / `release/2.58.351-p0` /
  `2.58.351`, local/public `/healthz` HTTP 200, systemd active/running,
  PID `323661`, `NRestarts=0`, один процесс `bot.py`, tracked clean.
- Схема до деплоя: `PRAGMA user_version=64`, `schema_migrations` 53 строки
  (max `64`), 171 таблица / 308 индексов / 6 триггеров,
  `SHOP_SCHEMA_VERSION=56`, `shop_runtime_cursors` и
  `idx_shop_orders_status_order` уже присутствуют (результат 2.58.351).
- **Backup decision:** использован существующий проверенный backup
  `/var/www/admin_bot/backups/p0a-vote-preflight_2.58.350_20261215T210800Z.db`
  (`12,863,688,704` B, mode `640`, mtime `2026-12-15T21:08:42Z`); SHA-256
  перепроверен на хосте: `e810230f76e7ecb502cee163fcc5b44a084aa9df2330cf3f24f023ee4a31a980`
  (совпадает с P0A evidence). Новый 12.9 GiB дубликат **не создавался**:
  1) нет schema/migration изменения (`user_version` 64 и shop 56 уже
     развёрнуты), destructive DDL отсутствует;
  2) rollback — code-only на `7a24af11b` без restore БД поверх голосов;
  3) свободное место до деплоя `~19.05 GiB` (`statvfs_free=20,452,261,888` B,
     `df -h`: 75G used / 20G avail / 80%); дубликат 12.9G оставил бы ~6 GiB
     и повысил риск при активном голосовании.
  После деплоя свободно `~19.04 GiB` (`statvfs_free=20,443,316,224` B).
- Старые backup сохранены без изменений: `p0a-vote-preflight…`,
  `pre_deploy_2.58.349…`, `pre_deploy_2.58.350…`,
  `local_database_20261216.db` и остальные файлы `backups/`.
  `manage.py disk audit`: db_backup 1 (11.3 GiB), deploy_backup 2 (22.0 GiB),
  other 21 (12.0 GiB), total 45.3 GiB. `manage.py disk cleanup` dry-run:
  `candidates=0 bytes=0`; `--apply`: `deleted=0 bytes_freed=0` (ничего не
  удалено). Production DB/WAL/SHM не удалялись и не пересоздавались.

## 4. Активное голосование и обязательства (preflight == postflight)

Голосование на момент деплоя **открыто**: `state=open`, deadline
**`2026-12-16T06:07:17Z`** (`closes_at=1797401237`), никаких действий с
голосованием/правилами/сроком/бюллетенями/заказом/оплатой/грантом/
Telegram-сообщениями не выполнялось.

| Поле | До и после (идентично) |
|---|---|
| Vote / order / grant | `235506abaff844579b648dc51417decb` / `ad403a76eb6b7b47a2e2425df4504098` / `ag1_6c83de8559a340239259d6f0d2496ae9` |
| Chat / scope | `-1002661910336` / `chat:-1002661910336` |
| Action / target | `ban`, `indefinite=true`, `duration_seconds=null`, `target_user_id=479167456` |
| Deadline / revision | `2026-12-16T06:07:17Z` / `revision=1` |
| Poll / message / pin / control | `5262750125029070022` / `1283731` / `1283731` / `1283733` |
| Lifecycle/result/effect | `state=open`, `result_json={}`, `execution_ref=""`, `failure_reason=""`, `role_until=null`, `notified_at=null`; эффект не применялся |
| Policy | `policy_schema_version=60`, `vote_policy/v1`, `approval=strictly_greater 1/2`, `quorum=0`, `required_quorum=0`, `small_chat.applied=false`, `validity_seconds=0`, hash `sha256:053079b2f1148fd9eab2e4286f0a3e6602b568ebec606815b4ea9bce563209e8` |
| Persisted ballots | `23` строки: `[0]` «За» = **12**, `[1]` «Против» = **10**, `[]` пусто = **1**; `rows_sha256=fe6fdc0ae6781b43f1a6294255e71a0f2088ba43f3b65e1eb1a0ff71b1f10e48`; `max_updated_at=1797379012` (`2026-12-15T23:56:52Z`) — совпало preflight / stop-baseline / postflight |
| Order | `moderation`, `status=executing`, `financial_state=admin_bypass`, `version=6`, `execution_ref=pending:235506…`, `payment_charge_id=null`, `failure_reason=null`, `updated_at=2026-12-15T18:07:17.580964+00:00` |
| Grant | `state=active`, `generation=1`, `expires_at=null`, `max_uses=null`, `authorization_source=admin_bypass`; usage `consumed` @ `1797358036` |
| Остальные обязательства | directive `md1_ad2ae9983f7149b297e58c0546b905aa` (`state=active`, `run_count=0`, `expires_at=1797917955`); 4 service claims (pending moderation + 3 held); 9 paused memory jobs (тот же состав ID/attempt/count); orders `delivered=48`, `cancelled=38`, `executing=1`; financial `admin_bypass=43`, `zero_price=44`; 25 effects без unsettled (`directive_step applied=3`, `kick applied=2`, `moderation_resource superseded=11`, `mute reverted=3`, `mute superseded=3`, `unmute reverted=3`); `shop_moderation_rules=0`, `action_control_state=0`, `shop_vote_notifications` для активного vote `0` (всего 6) |

`task_jobs` в рабочем окне: `paused=9` без изменений; `completed` вырос
`149318→149338` (+20 фоновых), `failed` `1983→1984` (+1 внешняя
`random.source`/IBM ошибка), остальные статусы без изменений — это
естественная фоновая активность, обязательства/голосование не затронуты.

**Telegram read-only `getChat`** (preflight `04:25:16Z`, postflight
`04:33:04Z`): pinned message `1283731`, poll `5262750125029070022`,
`is_closed=false`, `type=regular`, `allows_multiple_answers=false`, options
`За=15`, `Против=10`, `total_voter_count=25` — оба снимка идентичны.
Сохранённое расхождение persisted `12/10/1` против native `15/10` уже
присутствовало в preflight **до** остановки/деплоя и деплоем не изменялось
(голоса вручную не добавлялись/не пересчитывались, `stopPoll` не вызывался).
Именно этот mismatch закрывается fail-closed логикой хотфикса при
reconcile/закрытии; фактический terminal outcome после deadline проверяется
отдельно.

## 5. Схема, миграция, prompt seals, update gate

- `PRAGMA user_version=64`, `schema_migrations` 53 (max `64`), объекты
  171 таблица / 308 индексов / 6 триггеров — без изменений; новых DDL нет.
  Startup: `[database] migrations: start | current user_version=64 | pending=[]`
  → `complete | user_version=64 | total 0.0s`; `[shop] durable service ready |
  migration=53`; `[shop-migration] startup report | state=applied`;
  `[moderation-pricing-migration] startup report | state=applied`.
- `SHOP_SCHEMA_VERSION=56`; `shop_runtime_cursors` и
  `idx_shop_orders_status_order` присутствуют.
- **Prompt seals (deployed `services/prompt_registry.py`):**
  `shop.moderation.intent = "shop-moderation-intent-10"` (line 454),
  `shop.moderation.edit_intent = "shop-moderation-edit-intent-06"` (line 456),
  `FACTORY_SET_SHA256_12 = "487057e586e7"` (line 3439). Не изменялись.
- **Update gate активен:** deployed `bot.py:30` —
  `from services.telegram_update_gate import DurableUpdateDispatcher`,
  `bot.py:290` — `dp = DurableUpdateDispatcher(storage=MemoryStorage())`;
  `services/telegram_update_gate.py` sha256
  `3669ebdef47ddd3d7593678e3974d165b5458a37821a2241f1ba2f2ba20cdbbc`;
  проверка импортом в production venv: `DurableUpdateDispatcher
  ['poll', 'poll_answer']`. Один worker PID `426810`, старый PID `323661`
  остановлен; дублирующего worker нет.

## 6. Postflight: логи, APINet, reconcile, диск

Окно `2026-12-16T04:29:30Z → 04:33:04Z` (214 с; 513 строк journal,
санитизированная сводка без секретов — [`checks/logs-summary.txt`](checks/logs-summary.txt),
[`checks/postflight.json`](checks/postflight.json)).

- Уровни: INFO 462, WARNING 9, ERROR 1. Startup-ошибок нет; штатный
  `[loop_lag] watchdog started`, `Bot started, listening for messages...`,
  `aiogram.dispatcher - INFO - Start polling`. `loop_lag`/`lag_ms` warning: 0.
- **APINet / chat:** `chat/completions = 0`, `/v1/chat = 0`;
  3 упоминания `apinet.cloud` — startup capability guard
  `unsupported_capability`/`embedding_only_endpoint` (`answers.reserve`,
  `legacy_fallback`, capability check) без HTTP-вызова; embedding-назначение
  сохранено. `stopPoll=0`, `poll_answer=0` в окне, `spool` ошибок 0,
  spool-каталог не создавался (блокировок записи не было).
- **Ошибки/шторм:** `database is locked = 0`, `429 = 0`,
  `402 insufficient = 0`, `403 insufficient = 0`, `circuit = 0`.
  1 ERROR и traceback — уже существовавшая внешняя
  `random.source`/IBM Quantum (`IbmError invalid_instance`), не связана с
  hotfix/голосованием/магазином/LLM; raw stack исключён из evidence.
  9 WARNING — 3 APINet capability rejections, FTS-only notice,
  2 внешних IBM warnings + unmapped reason_code, 2 `[shop-vote] tick slow`
  (`1202.30 ms` и `1103.05 ms`, стадия `cancel_stopped`, `lock_wait=0`,
  без ошибок и без пропуска reconcile/голосования; информационно).
- **Reconcile/tick:** 42 reconcile ticks: `duration_ms 0.22–2.78`,
  `lock_wait_ms_max=0.0`, `sql=5`, `scanned=1`, `settled=0` (голосование
  открыто, новых голосов в окне не было); tick metrics 40 шт.
  `2.81–121.5 ms` (+2 slow-warning ticks выше). Watchdog запущен.
- **Диск/cleanup:** `df -h` 75G used / 20G avail (80%); `disk audit`
  read-only выполнен; `disk cleanup --apply` удалил `0` файлов/`0` байт;
  все backup/DB/WAL/SHM сохранены.

## 7. Rollback и границы

**Rollback не потребовался.** При критическом сбое допустим **code-only
rollback** на `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7` (`2.58.351`)
после CLEAN STOP/подтверждения отсутствия `bot.py`: схема совместима
(`user_version=64`, shop 56 уже были в 2.58.351), миграция/DDL не менялись.
**DB restore запрещён как штатный путь:** не восстанавливать backup поверх
принятых голосов/заказов/директив (forward-fix); не удалять DB/WAL/SHM;
не вызывать `stopPoll`/vote API и не изменять активное голосование,
правила, срок, заказ, оплату, грант, пин.

Честные ограничения:
1. Исход активного голосования после `2026-12-16T06:07:17Z` в этой задаче
   не ожидался и не проверялся; требуется отдельная проверка terminal
   состояния/ledger/эффекта/уведомлений/refund-attention после deadline.
   При сохранении mismatch persisted `12/10/1` vs native хотфикс должен
   закрыться честным `VOTE_FAILED incomplete_ballots` без бана/эффекта, а не
   одобрением; это ожидание контракта, не заявленный фактический исход.
2. Persisted vs native расхождение существовало до деплоя; голоса не
   подделывались и не пересчитывались.
3. Nonblocking docs-only замечание ревьюера (`CHANGELOG.md`/комментарий
   `APP_VERSION`) намеренно не правилось до деплоя; product code соответствует
   одобренному `c943afe93`.
4. Workflow task/маркер DONE этим DevOps-документом не изменяются —
   завершение и учёт выполняет Orchestrator.

Артефакты: [`checks/preflight.json`](checks/preflight.json),
[`checks/postflight.json`](checks/postflight.json),
[`checks/telegram-preflight.json`](checks/telegram-preflight.json),
[`checks/telegram-postflight.json`](checks/telegram-postflight.json),
[`checks/logs-summary.txt`](checks/logs-summary.txt),
[`checks/disk-and-cleanup.txt`](checks/disk-and-cleanup.txt),
[`checks/deploy-transcript.txt`](checks/deploy-transcript.txt),
`SHA256SUMS`.
