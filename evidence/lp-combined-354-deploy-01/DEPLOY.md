# Controlled production deployment — combined release 2.58.354

**Статус:** **DEPLOYED** на production `192.255.209.205:/var/www/admin_bot`
(unit `admin_bot`); развёрнут точный одобренный ref, health 200 `2.58.354`,
additive migration v65 применена, критическое состояние сохранено. Изначальная
ошибка запуска из-за root-owned `.backup.lock` исправлена без изменения схемы
и данных; подробности и честные ограничения — ниже.

- **Задача:** `LP-COMBINED-354-SYSTEMIC-MERGE-01` (READY_TO_SHIP, combined
  release `2.58.354`).
- **Target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`,
  service user `adminbot`.
- **Одобрения:** code/merge review
  `evidence/lp-combined-354-systemic-merge-01/REVIEW.md` (APPROVED
  conditional; visual condition lifted), visual review on exact candidate
  `evidence/lp-combined-354-final-visual-accept-01/REVIEW.md` (PASSED).
- **Точный выложенный ref:** `eb41c177e16c5b638bfdd4fa3f2642e5244d4659`
  (`release/2.58.354-lp`, tree
  `46f795381cd55fcb8a96eb4158342357d1053845`), версия `2.58.354`.
  Remote tip после fetch совпал: `eb41c177e16c5b638bfdd4fa3f2642e5244d4659`
  (`git ls-remote`).
- **Одобренный product candidate:** `c14067c2da9160f0bd863d94dc60af9224dfd406`
  (tree `ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d`), предок выложенного ref.
  `git diff --name-only c14067c2d..HEAD -- . ':(exclude)evidence'` пуст;
  различие — только 21 evidence-файл
  `evidence/lp-combined-354-systemic-merge-01/**`.
- **База production до деплоя:** `61a764dacefae578d7f222e6f70d42b568aadcee`
  (`release/2.58.353-p0-moderation-hotfix`, tree
  `45a070475fec25131f821ab33cbebf4b4e608049`), product `3962dfa1b`,
  версия `2.58.353`.

## 1. Идентичность до/после

| | До | После |
|---|---|---|
| HEAD | `61a764dacefae578d7f222e6f70d42b568aadcee` | **`eb41c177e16c5b638bfdd4fa3f2642e5244d4659`** |
| Branch | `release/2.58.353-p0-moderation-hotfix` | **`release/2.58.354-lp`** |
| Tree | `45a070475fec25131f821ab33cbebf4b4e608049` | `46f795381cd55fcb8a96eb4158342357d1053845` |
| Tracked status | clean; untracked `.cache/`, `Advanced`, `App`, `Apps` | clean; те же untracked сохранены |
| Manifest `.deploy/release.json` | `2.58.353` @ `61a764dac`, previous `2.58.352` | **`2.58.354` @ `eb41c177e`**, previous `2.58.353` / `61a764dac`, `deployed_at=2026-12-16T12:39:52.404487Z`, `dirty_tracked=false` |
| Health `/healthz` | HTTP 200, `2.58.353` | **HTTP 200, `{"status":"ok","version":"2.58.354"}`** |
| systemd | active/running, PID `513048`, NRestarts `0` | active/running, PID **`580191`**, NRestarts **`0`**, ExecMainStatus `0`, ActiveEnter `2026-12-16 12:55:04 UTC` |
| Worker | один `bot.py` PID `513048` | один `bot.py` PID **`580191`**; старый остановлен; двойного worker нет |
| Schema | global `user_version=64`, shop `56` | **global `user_version=65`**, `mca_incidents.job_evidence_json` присутствует, shop `56` |
| Prompt seals | intent-10 / edit-06, factory `487057e586e7` | **intent-10 / edit-06, factory `1ade908a92cc`**, prompt audit `405/96/94/2/0` |

## 2. Хронология UTC (2026-12-16)

- `12:37:56Z` — raw Telegram read-only preflight: target `479167456` —
  `ChatMemberBanned` / `kicked`, `until_date=0`.
- `12:38:10Z` — production read-only preflight snapshot: `2.58.353`, health
  200, один worker, tracked clean, schema `user_version=64` / shop `56`,
  backup/disk/state сняты.
- `12:39:41Z` — начало операции. `12:39:44Z` — clean stop `admin_bot`:
  `inactive/dead`, `MainPID=0`, процессов `bot.py` нет.
- `12:39:51Z` — fetch/checkout точного ref `eb41c177e` на новую ветку
  `release/2.58.354-lp`; tree/ref/candidate-diff проверены; untracked
  `.cache/Advanced/App/Apps` сохранены. `12:39:52Z` — записан manifest
  `2.58.354`.
- `12:39:52Z` — запущен fresh pre-deploy backup
  (`manage.py backup ensure --purpose deploy --release-class ddl --json`) при
  остановленном боте. Локальная SSH-сессия оборвалась во время длинного
  read-only `PRAGMA integrity_check` внутри создания снимка; удалённый процесс
  продолжил работу и самостоятельно опубликовал проверенный снимок
  `12:49:53Z`. Снимок и manifest независимо проверены (см. §3).
- `12:50Z` — остановлен оставшийся от оборванной SSH-сессии избыточный
  read-only `manage.py backup verify` (не нужен после integrity_check при
  создании); его transient `-wal/-shm` на копии снимка (0 B/32 KiB, main file
  не изменён) удалены. Содержимое снимка повторно сверено по SHA-256.
- `12:51:49–12:52:12Z` — `backup status --json`, `backup verify
  --checksum-only --json`, независимый пересчёт SHA-256/размера/open
  read-only: `sha256_matches_manifest=true`, `size_matches_manifest=true`,
  `legacy_count=0`, manifest `verified`/`integrity_check=ok`/`user_version=64`.
- `12:52–12:54Z` — первый запуск `admin_bot` (`12:53:08Z`) завершился ошибкой
  startup `PermissionError: 'backups/.backup.lock'`: lock-файл был создан
  root-запущенным CLI backup как `root:root 600`. Сервис остановлен
  `12:54:46Z`; **миграция не применялась** (`user_version=64`,
  `job_evidence_json=False`). `12:54:47Z` — lock переведён в
  `adminbot:adminbot 600`, доступ на open проверен от `adminbot`; снимок и
  manifest ранее переведены в `adminbot:adminbot 640` (SHA-256 не изменился).
- `12:55:04Z` — повторный старт `admin_bot`. `12:55:07–19Z` — migration
  guard переиспользовал свежий проверенный снимок (`created=False reused=True`,
  `purpose=pre_migration`, target_version=64) и применил additive v65;
  `12:55:19Z` — `user_version=65`. `12:55:31–34Z` — shop durable ready,
  Bot started, Start polling, **health 200 `2.58.354`**.
- `12:55:46Z` — approved M-01 public-result reconciliation один раз отредактировал
  Telegram message `1284361` (`vote_event 302`, `public_result_edited
  source=writer`); 3 transient `database is locked` ошибки обработки update во
  время первого 14.5-секундного `recover_stale` tickа; после `12:55:50Z`
  locks/errors нет.
- `12:56:05–07Z` — read-only `restore_moderation_order --order-id
  ad403a76… --dry-run`: exit `0`, `ok=true`, `changed=false`,
  `reason=dry_run_ready`, без clarification; DB-файлы/stat не изменились.
- `12:56:07Z` — raw Telegram post: `kicked`/`ChatMemberBanned`, `until_date=0`.
  `12:56:10Z` — deployed static checks; `12:56:25Z` — postflight snapshot
  (`user_version=65`, additive column present, все критичные данные сохранены).
- `12:58:16–39Z` — `disk audit` + dry-run/`disk cleanup --apply` от
  `adminbot`: `deleted=0 bytes_freed=0` (3 legacy-копии уже ротированы единым
  backup lifecycle при публикации current snapshot).
- `12:59:00–32Z` — obsolete p0a legacy copy сверена по SHA-256 с архивным P0A
  evidence (`e810230f…`) и удалена по single-copy политике; final `disk audit`
  показывает **одну** full DB copy (`local_database_current.db`); `df` 45%
  used. `12:59:56Z` — final state check: active PID `580191`, NRestarts `0`,
  health 200 `2.58.354`, tracked clean, temp/процессы отсутствуют.
- `13:00:17Z` — raw Telegram final: target по-прежнему
  `kicked`/`ChatMemberBanned`, `until_date=0`.

## 3. Preflight, backup и диск

- Production до деплоя: HEAD `61a764dac`, ветка
  `release/2.58.353-p0-moderation-hotfix`, tracked clean, один worker PID
  `513048`, health 200 `2.58.353`; schema `PRAGMA user_version=64`
  (`schema_migrations` 53, max 64; 171 таблица / 308 индексов / 6 триггеров;
  `mca_incidents` 22 колонки, без `job_evidence_json`; shop schema `56`,
  `shop_runtime_cursors` есть; `tg_chat_membership` 86 строк). Prompt seals до
  деплоя: intent-10/edit-06, factory `487057e586e7`.
- **Fresh verified pre-deploy backup (bot stopped, до миграции):**
  - путь `/var/www/admin_bot/backups/local_database_current.db`
  - manifest `backups/local_database_current.manifest.json`:
    `schema=1`, `format=sqlite`, `compression=none` (reason
    `insufficient_space_for_compression`), `status=verified`,
    `created_at=2026-12-16T12:49:53.372174Z`,
    `source={method:sqlite_online_backup, db_bytes:13093015552,
    wal_bytes:15927952, user_version:64}`,
    `sqlite={integrity_check:ok, user_version:64, page_count:3196574,
    schema_objects:485}`, `purposes=[deploy, pre_migration]`,
    `last_reused_at=2026-12-16T12:55:19.274412Z`.
  - размер **`13,093,167,104` байт**, SHA-256
    **`61a05fa094590f75f7b616b9e18804c681a9ccb13265eb291e2eb6568f452783`**;
    после нормализации владельца `640 adminbot:adminbot` (SHA-256 не изменился).
  - Создание выполнило полный `PRAGMA integrity_check = ok` и опубликовало
    снимок атомарно; `backup verify --checksum-only` и независимый пересчёт
    SHA-256/размера/open read-only подтвердили соответствие manifest и
    `user_version=64`. При старте migration guard переиспользовал этот же
    снимок (`created=False reused=True`) — новая 13-гигабайтная копия не
    создавалась.
- **Disk before:** `/dev/vda1` total `103,083,636` KiB, used `78,054,764` KiB,
  avail `19,769,920` KiB (**80%**). Свободного места хватило на fresh snapshot
  (1.25× DB+WAL), поэтому старые копии заранее не удалялись.
- **Single-copy retention/cleanup:**
  - при публикации current snapshot lifecycle автоматически удалил 3
    legacy-копии (matched pool): `local_database_20261216.db`
    (`12,128,468,992` B), `pre_deploy_2.58.349_20261214T213751Z.db`
    (`11,809,800,192` B), `pre_deploy_2.58.350_20261215T002355Z.db`
    (`11,839,299,584` B) — всего `35,777,568,768` B;
  - `manage.py disk audit` + dry-run/`disk cleanup --apply` от `adminbot`:
    `DRY-RUN candidates=0 bytes=0`, `APPLY deleted=0 bytes_freed=0 skipped=0
    errors=0`;
  - legacy-копия вне авто-паттернов
    `backups/p0a-vote-preflight_2.58.350_20261215T210800Z.db`
    (`12,863,688,704` B, mode `640`, owner `adminbot:adminbot`, mtime
    `2026-12-15T21:08:42.481425707Z`, SHA-256
    `e810230f76e7ecb502cee163fcc5b44a084aa9df2330cf3f24f023ee4a31a980`
    совпал с архивным P0A evidence) удалена вручную после подтверждения
    `current_verified=true` и успешной сверки SHA-256;
  - всего удалено legacy full copies: **`48,641,257,472` B (~45.3 GiB)**;
  - **осталась ровно одна** постоянная full DB copy:
    `local_database_current.db` + manifest; `legacy_count=0`, `other` содержит
    только мелкие dump/config/journal/facts файлы; live DB/WAL/SHM и
    история/evidence не тронуты;
  - **disk after:** total `103,083,636` KiB, used `43,709,168` KiB, avail
    **`54,115,516` KiB**, **45%** used; `backup status free_bytes`
    `55,414,513,664` B; final `backup verify --checksum-only ok=true`,
    SHA-256 совпал.

## 4. Проверка развёрнутого кандидата

- `APP_VERSION = 2.58.354`, `SHOP_SCHEMA_VERSION = 56`,
  `FACTORY_SET_SHA256_12 = "1ade908a92cc"`, seals
  `shop-moderation-intent-10` и `shop-moderation-edit-intent-06` присутствуют;
  prompt audit `405/96/94/2/0` (release pin; статические проверки подтвердили
  seals/registry).
- Assemble/import checks: `DurableUpdateDispatcher` импортирован и используется
  в `bot.py`; `handlers.moderation_join.moderation_join_router` импортирован,
  `setup_moderation_join(db=db, bot=bot)` вызван и router зарегистрирован;
  обработчики `chat_member`, `chat_join_request`, `new_chat_members`
  присутствуют; `allowed_updates` включает `chat_member`,
  `my_chat_member`, `chat_join_request`; `_migrate_incident_job_evidence_v65`
  присутствует. Фактический import-check из deployed venv: `rc=0`,
  `{"ok":true,"DurableUpdateDispatcher":"DurableUpdateDispatcher",
  "router":"moderation_join","setup":"setup_moderation_join",
  "restore":"restore_approved_moderation_order"}`. SHA-256 deployed-файлов —
  в [`checks/deployed-static-checks.json`](checks/deployed-static-checks.json).
- Schema: `PRAGMA user_version=65`, `schema_migrations` 54 (max 65),
  `mca_incidents` 23 колонки, `job_evidence_json` присутствует, objects
  171/308/6; shop schema `56`; `shop_runtime_cursors` есть. Лог старта:
  `[database] migrations: start | current user_version=64 | pending=[65]`,
  `memory_backup: verified fresh snapshot reused | purpose=pre_migration`,
  `[database] migration v65: +mca_incidents.job_evidence_json`,
  `migration v65 applied in 0.0s`, `migrations: complete | user_version=65`.
- Startup recovery (честно): первая попытка `12:53:08Z` упала на
  `PermissionError` root-owned `backups/.backup.lock`; схема осталась 64,
  данные не менялись. После `chown adminbot:adminbot`/`chmod 600` lock и
  нормализации снимка/manifest до `adminbot:adminbot 640` повторный старт
  `12:55:04Z` прошёл штатно; health `2.58.354` готов `12:55:34Z`.
  **Операционная находка:** запуск нового backup CLI от `root` создаёт
  root-owned lock; в runbook/CLI стоит запускать backup от service user
  `adminbot` или нормализовать ownership (не менялось в коде кандидата,
  вынесено как follow-up).
- **Logs/stability:** окно финального старта `12:55:04Z` (694 строки:
  INFO 401 / WARNING 16 / ERROR 6): 2 `mca_event=INCIDENT` takeover-строки
  (один incident), 1 известная внешняя `random.source` `IbmError`, 3
  transient `aiogram.event ERROR ... OperationalError: database is locked` в
  `12:55:46Z` во время первого `recover_stale` tick (`duration_ms=14536.98`,
  handler `handlers/alan.py`), обновления `873354351–3`.
  Окно после восстановления `12:55:50–13:00:17Z` (330 строк: INFO 321 /
  WARNING 9 / **ERROR 0**): `database is locked=0`, `APINet=0`, `HTTP 429=0`,
  `402 insufficient=0`, `403 insufficient=0`, `Traceback=0`; единственный
  `chat/completions=1`/`/v1/chat=1` — штатный успешный запрос к
  `nano-gpt.com` (`status=200`, `l2_writer`, `12:55:38Z`); 9 WARNING —
  slow `shop-vote` tick/vision sweep и recoverable OpenRouter ReadTimeout
  retry/route circuit open `62s`. После `12:55:50Z` lock/error storm нет;
  один worker, NRestarts=0.

## 5. Сохранность данных и функциональная готовность

- **Голосование/заказ/эффект/guard сохранены:** vote
  `235506abaff844579b648dc51417decb` — `state=executed`,
  `failure_reason=""`, `execution_ref=reconciled:ban:479167456`;
  order `ad403a76eb6b7b47a2e2425df4504098` — `status=delivered`,
  `version=9`, `financial_state=admin_bypass`, `execution_ref=reconciled:ban:479167456`,
  `failure_reason=None`, `payment_charge_id=None`, `payment_json=None`;
  obligation effect
  `restoration:235506abaff844579b648dc51417decb:moderation:-1:-1` —
  `effect_kind=ban`, `state=applied`,
  `provider_receipt=reconciled:ban:479167456`, `applied_at=1797413824`;
  directive `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` — `state=active`,
  `source_kind=shop_order`, trigger event `moderation_target_join`,
  chat `-1002661910336`, user `479167456`.
- **Clarification/ballots/grant/obligations:** output message `1284945`
  (`source_feature=moderation_restoration`, correlation
  `shop-vote-restoration:235506abaff844579b648dc51417decb`) присутствует
  ровно **1** раз (`clarification_output_count=1`,
  `vote_restoration_correlation_count=1`,
  `clarification_msg_1284945_total_outputs=1`); ballots: **23**,
  `[0]=12`, `[1]=10`, `[]=1`, rows hash
  `518c3b84f3dc18fd7b6f5bf9b6d9fa40331ea50687a4cae47325d57c467b1e9b`
  не изменился, max updated_at `1797379012`; grant
  `ag1_6c83de8559a340239259d6f0d2496ae9` active,
  capabilities `["shop_moderation_action"]`, usages те же 2 consumed; активных
  directives — 2 (guard + personality directive
  `md1_ad2ae9983f7149b297e58c0546b905aa`/`ob1_3223b3ec004b48b692174672da15f98e`),
  paused jobs — те же 9; **новых** order/vote/charge/effect/clarification нет:
  orders 87 (38 cancelled / 49 delivered; admin_bypass 43 / zero_price 44),
  votes 47, ballots 98, moderation rules 0, `shop_ledger` total 0 / строк
  заказа 0, `payment_charge_id=null`. Тестовые баны/голоса не выполнялись;
  restore БД поверх live-данных не выполнялся.
- **Ожидаемое new-code M-01 public-result reconciliation:** на старте `2.58.354`
  public-result message `1284361` был один раз отредактирован в truthfully
  applied состояние (`vote_event 302 public_result_edited source=writer
  message=1284361`; `result_json.public_result.presented_at=1797425738`,
  `presented_effect_ref=reconciled:ban:479167456`,
  `presented_effect_state=applied`; `vote.updated_at=1797425746`). Это
  одобренное поведение M-01 public-result reconciliation; state/effect/order/
  ballots/clarification не изменились; подробности —
  [`checks/state-preservation.json`](checks/state-preservation.json).
- **Dry-run restoration CLI:** `scripts/restore_moderation_order.py
  --order-id ad403a76eb6b7b47a2e2425df4504098 --dry-run` — exit `0`,
  `{"applied": true, "changed": false, "clarification_message_id": null,
  "clarification_sent": false, "deferred": false, "directive_id": "",
  "ok": true, "reason": "dry_run_ready",
  "vote_id": "235506abaff844579b648dc51417decb"}`; DB stat до/после идентичен.
- **Raw Telegram (read-only getChatMember/getChat):** pre `12:37:56Z`, post
  `12:56:07Z`, final `13:00:17Z` — target `479167456` в chat
  `-1002661910336`:
  `status=kicked`, `raw_type=ChatMemberBanned`, `until_date=0`
  (`1970-01-01T00:00:00Z`), `is_member=null`; chat type `supergroup`.
- **Cleanup/temps:** временный production-файл `backup-verify-snapshot.json`
  удалён; `/tmp` staging-копии отсутствуют; временных/фоновых процессов
  backup/restore/verify нет; tracked tree clean, untracked сохранены только
  `.cache/`, `Advanced`, `App`, `Apps`. Остаточные мелкие `.db-journal` 1 KiB
  и служебные dump/config/journal/facts не являются full copies и сохранены.

## 6. Rollback и ограничения

- **Rollback не потребовался.** При критическом сбое после clean
  stop/quiesce допустим **code-only rollback** на
  `61a764dacefae578d7f222e6f70d42b568aadcee`
  (`release/2.58.353-p0-moderation-hotfix`, product `3962dfa1b`, версия
  `2.58.353`): additive v65 (`mca_incidents.job_evidence_json`) игнорируется
  старым кодом (в старом ref нет обращений к `job_evidence_json` или новым
  additive shop-объектам). **DB restore поверх принятых голосов/заказов/
  restoration state запрещён** — только forward-fix состояния при
  необходимости; единственный проверенный current snapshot сохраняется.
- **Честные ограничения/находки:** первая попытка запуска была остановлена
  root-owned `.backup.lock` и исправлена сменой ownership (операционная
  находка для runbook/CLI, не изменение кандидата); в первые секунды после
  старта зафиксированы 3 transient `database is locked` ошибки update во время
  первого `recover_stale` tickа — после `12:55:50Z` их 0; raw Telegram
  проверялся только read-only `getChatMember/getChat` (без искусственных
  joins/банов/голосов и без live-сценария возвращения участника);
  отредактированное M-01 сообщение `1284361` подтверждено событием/состоянием
  БД, без отдельного чтения текста через официальный клиент; проверки
  выполнены на production и exact deployed ref, workflow task не менялся
  (Orchestrator фиксирует статус).

## Артефакты

- [`checks/preflight.json`](checks/preflight.json),
  [`checks/postflight.json`](checks/postflight.json),
  [`checks/state-preservation.json`](checks/state-preservation.json)
- [`checks/backup-verification.json`](checks/backup-verification.json),
  [`checks/backup-verify.txt`](checks/backup-verify.txt),
  [`checks/ownership.txt`](checks/ownership.txt)
- [`checks/deploy-transcript.txt`](checks/deploy-transcript.txt),
  [`checks/startup-recovery.txt`](checks/startup-recovery.txt),
  [`checks/dry-run.txt`](checks/dry-run.txt),
  [`checks/deployed-static-checks.json`](checks/deployed-static-checks.json)
- [`checks/telegram-readonly.json`](checks/telegram-readonly.json)
- [`checks/logs-summary.txt`](checks/logs-summary.txt),
  [`checks/logs-summary.json`](checks/logs-summary.json),
  [`checks/logs-summary-postrecovery.json`](checks/logs-summary-postrecovery.json),
  [`checks/postrecovery-warnings.txt`](checks/postrecovery-warnings.txt),
  [`checks/lock-excerpt.txt`](checks/lock-excerpt.txt)
- [`checks/disk-and-cleanup.txt`](checks/disk-and-cleanup.txt),
  [`checks/p0a-cleanup.txt`](checks/p0a-cleanup.txt),
  [`checks/final-check.txt`](checks/final-check.txt)
