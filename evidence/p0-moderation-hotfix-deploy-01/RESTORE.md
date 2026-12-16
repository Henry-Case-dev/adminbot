# Audited restoration — existing approved moderation order

Часть операции `P0-MODERATION-DURABLE-HOTFIX-01` на развёрнутом production
`61a764dac` (`2.58.353`). Восстановление выполнено generic CLI без
hardcoded production IDs; заказ/голосование/бот/чат/цель переданы аргументом и
взяты из существующих production-строк.

- **Vote:** `235506abaff844579b648dc51417decb`
- **Order:** `ad403a76eb6b7b47a2e2425df4504098`
- **Grant:** `ag1_6c83de8559a340239259d6f0d2496ae9`
- **Чат / цель:** `-1002661910336` / `479167456` (`@ghostsofm3`)
- **CLI:** `/var/www/admin_bot/venv/bin/python scripts/restore_moderation_order.py --order-id ad403a76eb6b7b47a2e2425df4504098 [--dry-run]`

## 1. Состояние до восстановления (production остановлен)

- Vote: `state=failed`, `failure_reason=target:target_not_member`,
  `approved=true`, `yes=11`, `no=10`, `recorded=22`, `valid=21`,
  `tally_source=durable_period_ballots`, `closed_source=self_closed`;
  публичный результат ранее отправлен в message `1284361`.
- Order: `status=cancelled`, `financial_state=admin_bypass`, `version=7`,
  `failure_reason=moderation_target_unavailable`,
  `payment_charge_id=null`, `refund_json=null`.
- Grant: `state=active`, usage rows `2` (order creation + vote execute, оба
  `consumed`); claims по заказу `released/failed`; effects по заказу пусты.
- Ballots: `23` строки (`[0]` За = 12, `[1]` Против = 10, `[]` пусто = 1),
  `rows_sha256=4ad55c44835a05f406f22666825219b6bcb98e01cbb2d08a7317cb52dd9f12c7`,
  max_updated_at `1797379012`.
- Raw Telegram `getChatMember` (read-only, до операции): `kicked` /
  `ChatMemberBanned`, `until_date=0` (`1970-01-01T00:00:00Z`).
- Backup: существующий P0A backup `12,863,688,704` B сохранён без изменений;
  новый 12.9 GiB дубликат не создавался.

## 2. Dry-run

`--dry-run` при остановленном worker (строго read-only путь) вернул exit `0`:

```json
{"applied": true, "changed": false, "clarification_message_id": null, "clarification_sent": false, "deferred": false, "directive_id": "", "ok": true, "order_id": "ad403a76eb6b7b47a2e2425df4504098", "reason": "dry_run_ready", "vote_id": "235506abaff844579b648dc51417decb"}
```

Dry-run распознал фактический постоянный Telegram-бан (`applied=true`),
ничего не изменил и не отправлял сообщение; main DB и WAL не менялись, новых
sidecar-файлов нет.

## 3. Фактическое восстановление

Остановленный unit (`MainPID=0`, процессов `bot.py` нет) — исключена гонка с
worker. Выполнение CLI, exit `0`:

```json
{"applied": true, "changed": true, "clarification_message_id": 1284945, "clarification_sent": true, "deferred": false, "directive_id": "md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5", "ok": true, "order_id": "ad403a76eb6b7b47a2e2425df4504098", "reason": "restored_applied", "vote_id": "235506abaff844579b648dc51417decb"}
```

Повторный запуск той же команды, exit `0`:

```json
{"applied": true, "changed": false, "clarification_message_id": 1284945, "clarification_sent": true, "deferred": false, "directive_id": "", "ok": true, "order_id": "ad403a76eb6b7b47a2e2425df4504098", "reason": "already_restored", "vote_id": "235506abaff844579b648dc51417decb"}
```

Повтор идемпотентен: тот же message_id `1284945`, `changed=false`, второго
сообщения/эффекта нет.

## 4. Фактическое состояние после restoration

- **Vote:** `state=executed`, `failure_reason=""`,
  `execution_ref=reconciled:ban:479167456`; в `result_json` сохранён аудит
  восстановления: `restoration.previous_vote_state=failed`,
  `previous_failure_reason=target:target_not_member`,
  `previous_order_status=cancelled`, `effect_state=applied`,
  `effect_capability=ban`, `effect_indefinite=true`, `effect_until=null`,
  `restoration_clarification.state=sent`, `message_id=1284945`.
- **Order:** `status=delivered`, `financial_state=admin_bypass` (без изменений),
  `version=9`, `execution_ref=reconciled:ban:479167456`,
  `failure_reason=null`, `payment_charge_id=null`, `payment_json=null`,
  `refund_json=null`. История сохраняет cancelled-переход (`event 2997`) и
  добавляет `approved_moderation_restoration` (`2998`) и delivered (`2999`).
- **Effect:** одна запись `ban/state=applied`,
  `resource_key=moderation:-1002661910336:479167456:ban`,
  `provider_receipt=reconciled:ban:479167456`, `obligation_id=vote:235506...`;
  повторного ban-вызова не было. `moderation_resource` запись осталась
  `superseded` как прежде.
- **Guard на будущий join:** directive
  `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5`, `state=active`, `run_count=0`,
  trigger `moderation_target_join` (`chat_id=-1002661910336`,
  `user_id=479167456`), target kind `moderation_deferred`,
  `deferred_reason=reconciled_applied_guard`, `indefinite=true`,
  `obligation_id=vote:235506...`. Guard остаётся активным для будущего
  возвращения участника; никаких искусственных joins не выполнялось.
- **Grant/claims/ledger:** grant `active` (без изменений), usage rows те же 2,
  claims по заказу `released/failed` без изменений, активные claims других
  заказов 3 без изменений; новых order/vote/charge/refund/ballot нет.
  Публичное сообщение `1284361` отредактировано в Telegram (событие
  `public_result_edited source=fallback`), ledger-строка `2815` сохраняет
  исторический исходный текст первой доставки. Clarification доставлен ровно
  один раз: output `2824`, message `1284945`, `delivery_status=delivered`,
  `correlation_id=shop-vote-restoration:235506...`, текст:
  «Уточнение по голосованию: решение о бане принято. Telegram показывает
  участника заблокированным; бот сохраняет активную проверку ограничения.»
  Счётчик `restoration_output_count=1`.
- **Сохранность остального:** всего orders `87` (cancelled `39→38`,
  delivered `48→49`, изменён только этот заказ), votes `47`, ballots `98`
  (этот vote: `23`, распределение `12/10/1`, hash не изменился), notifications
  `6`, paused jobs `9` (те же ID/attempt), active directives `2`
  (существующая `md1_ad2ae...` сохранена + новый guard), effects: добавлен
  только `ban applied` этого восстановления.
- **Raw Telegram после restore и в финальном снимке** (read-only GET):
  `kicked` / `ChatMemberBanned`, `until_date=0` — участник остаётся
  заблокированным, unban/kick не вызывались.

## 5. Сервис после restoration

Unit запущен `09:37:11Z`, health `{"status":"ok","version":"2.58.353"}` готов
`09:37:17Z` (local и public HTTP 200); один worker PID `513048`, NRestarts `0`,
ExecMainStatus `0`. Логи окна `09:37:04–09:40:03Z`: 391 строка, стартовых
ошибок нет, `database is locked=0`, `poll_answer=0`, `stopPoll=0`,
`chat/completions=0`, `APINet=0`, `402/403/circuit=0`; единственная ERROR —
внешняя фоновая `random.source`/IBM `IbmError invalid_instance`, не связанная
с hotfix/восстановлением.

## 6. Ограничения и rollback

- Фактический сценарий последующего возвращения участника и запуска join guard
  не воспроизводился (искусственные joins/votes/баны запрещены); guard активен
  по БД, raw-состояние бана подтверждено. Живая проверка возвращения остаётся
  отдельной задачей.
- Rollback кода (если бы потребовался) — только code-only на `a061aacd4`
  (`2.58.352`) после clean stop; **не восстанавливать DB поверх принятых
  голосов/заказов**, Restoration-аудит сохраняется (forward-fix). Rollback не
  выполнялся: операция завершена штатно.
- Production temp-файлы операции удалены; workflow task/статус не изменялись.

Артефакты: [`checks/pre-restore-snapshot.json`](checks/pre-restore-snapshot.json),
[`checks/dry-run.json`](checks/dry-run.json),
[`checks/restoration.json`](checks/restoration.json),
[`checks/post-restore-snapshot.json`](checks/post-restore-snapshot.json),
[`checks/telegram-readonly.json`](checks/telegram-readonly.json),
[`checks/postflight.json`](checks/postflight.json),
[`checks/logs-summary.txt`](checks/logs-summary.txt),
[`checks/restore-transcript.txt`](checks/restore-transcript.txt),
[`SHA256SUMS`](SHA256SUMS).
