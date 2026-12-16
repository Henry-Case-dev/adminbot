# P0A-LIVE-VOTE-OUTCOME-01 — фактический исход production после deadline

**Итог: FAIL относительно развёрнутого fail-closed контракта 2.58.352.** Голосование завершилось не ожидаемым `VOTE_FAILED` / `incomplete_ballots` из-за неоднозначных потерянных нативных голосов, а терминальным `failed` с причиной `target:target_not_member` после того, как система посчитала голосование принятым по durable-бюллетеням (`11 за, 10 против`) и попыталась исполнить бан. Бан/эффект фактически не применён (цель сейчас `left`, не `kicked`/`banned`), но зафиксирован `approved: true` и факт попытки исполнения; при присутствующей цели ban мог быть применён, несмотря на неразрешённое расхождение нативных/durable голосов. Дополнительно публичное сообщение о результате противоречит терминальному состоянию.

## Сверка с ожидаемым контрактом

- **Ожидалось по deployed fail-closed логике `c943afe93`:** `VOTE_FAILED` с причиной `incomplete_ballots`, без эффекта/бана, с разрешением оплаты/внимания и без исполнения модерации, поскольку pre-deadline native Telegram `15 за / 10 против` (`total 25`) расходится с durable `12 за / 10 против / 1 retracted` (`23 строки`).
- **Фактически в БД (`shop_votes`, снимок 2026-12-16T06:18:15Z):**
  - `state = failed`
  - `failure_reason = target:target_not_member`
  - `result_json.approved = true`
  - `result_json.yes = 11`, `no = 10`, `eligible = 21`, `valid = 21`
  - `result_json.recorded = 22`, `period_recorded = 22`
  - `result_json.native_total = null`, `native_options` отсутствует
  - `result_json.closed_source = self_closed`, `stopped = false`
  - `result_json.tally_source = durable_period_ballots`
  - `reason` пустой; `reconciliation` и `incomplete_ballots` отсутствуют
- **События (`shop_vote_events`, UTC):**
  - `1797401238` (06:07:18) — `finalizing`
  - `1797401240` (06:07:20) — `approved`
  - `1797401240` (06:07:20) — `executing`
  - `1797401241` (06:07:21) — `execution_failed` (`target:target_not_member`)
  - `1797401241` (06:07:21) — `poll_unpinned`
  - `1797401244` (06:07:24) — `public_result_sent` (`source=writer; message=1284361`)
- **Причина в логе (06:07:18.583Z):** `[shop-vote] poll self-closed; tallying recorded ballots | vote=235506abaff844579b648dc51417decb | error=TelegramBadRequest`.

## Нарушенный инвариант и фактическая причина

В deployed коде `c943afe93` (`services/shop_vote_lifecycle.py`):

1. `_stop_poll` при исключении `stop_poll` (здесь `TelegramBadRequest` на уже закрытом по таймеру опросе) и отсутствии сохранённого closed-snapshot возвращает после дедлайна `SimpleNamespace(is_closed=True, total_voter_count=None, self_closed=True)`.
2. `_finish_finalizing` при `v60`, `native_total is None` и `now >= closes_at` выбирает ветку `tally_source="durable_period_ballots"` и считает результат по durable-бюллетеням, **не запуская mismatch/reconciliation-проверку** (она выполняется только при наличии `native_total`/`native_options`).
3. Поэтому известное до дедлайна расхождение native `15/10` (total 25) против durable `12/10` (+1 retracted) не было сопоставлено; ветка `_fail_undecidable(... reason="incomplete_ballots")` не сработала. Fail-closed hotfix не покрывает путь «self-closed poll без закрытого update/снимка и без native_total».

Фактически durable-подсчёт дополнительно исключил одну запись (цель покинула чат: `getChatMember` -> `status=left`, поэтому `eligible=21`), получив `11/10` и `approved=true`. Затем `_apply_moderation_locked` проверил цель, получил `target_not_member`, перевёл голосование в `failed`, отменил бесплатный заказ и снял закрепление. Терминальная ошибка исполнения не отменяет дефект: `approved=true` уже было записано, grant usage `vote:...:execute` израсходован, и исполнение было начато.

## Дополнительное несоответствие публичного результата

`mca_bot_outputs` (output_id `2815`, `tg_message_id=1284361`, `sent_at=1797401244`, `delivery_status=delivered`, `content_hash=ad7ff827db56d924f81c1f00cfa3e9ae3240ffe6762142e89853d0a2492daccb`) содержит сообщение, которое:

- объявляет предложение **принятым** (`11 голосов за бессрочный бан, против 10`);
- сообщает, что эффект **пока не применён** и «ждём исполнения от бота».

Это противоречит терминальному состоянию `vote=failed`, `failure_reason=target:target_not_member`, `order=cancelled`: исполнения не будет. Исправляющего сообщения нет (событие `public_result_sent` одно, повторных доставок/outbox-строк нет). Полный текст сообщения в evidence не сохранён (санитизировано, имена/username опущены).

## Остальные проверенные факты

- **Бюллетени:** 23 строки, 23 уникальных участника, `12 [0] / 10 [1] / 1 []`; после deadline (`updated_at`/`first_cast_at` > deadline) записей нет. Максимальный `updated_at` — отзыв голоса `2026-12-15T23:56:52Z` (до deadline). Состав 12/10/1 совпадает с pre-deadline снимком; fabricated votes не обнаружены.
- **Заказ `ad403a76eb6b7b47a2e2425df4504098`:** `status=cancelled`, `financial_state=admin_bypass`, `version=7`, `payment_json=null`, `payment_charge_id=null`, `refund_json=null`, `failure_reason=moderation_target_unavailable`, событие `cancelled` в 06:07:21. Совокупный `shop_orders`: 48 delivered / 39 cancelled; иных исполняющихся заказов нет.
- **Деньги/ledger:** `shop_ledger` строк для заказа нет, `shop_refund_tx_bindings` нет, `shop_ledger` в целом пуст на строки (0 kinds). Двойного списания/возврата нет; оплата не списывалась (`admin_bypass`, price 0 при list 5000).
- **Grant `ag1_6c83de8559a340239259d6f0d2496ae9`:** `state=active`, `reason=shop_order`, не отозван; два usage: `shop:<order>:<grant>` и `vote:235506abaff844579b648dc51417decb:execute` (`used_at=1797401240`, `result=consumed`). Наблюдение зафиксировано; ветка `_fail_undecidable` сама по себе также не отзывает grant.
- **Claim/эффекты:** `shop_service_claims` для заказа/цели `state=released`, `release_reason=failed`; `obligation_effects` по vote/order/target — только `moderation-claim:...` в состоянии `superseded`; applied ban/mute эффекта нет; `shop_moderation_rules` для цели/голосования отсутствуют. `getChatMember` цели `479167456`: `status=left`, `is_member=null`, не `kicked`/`banned`; признаков ban/mute нет.
- **Очереди/outbox:** `shop_vote_notifications` — 0 строк; `.vote_spool` отсутствует; `public_result.state=sent` (message_id 1284361), `poll_cleanup` завершён: `poll_cleanup_done_at=1797401241`, `poll_cleanup_outcome=unpinned`, отдельного pending `poll_cleanup` нет. `action_directives` active — только существующая личностная директива `md1_ad2ae9983f7149b297e58c0546b905aa` (до 2026-12-22) сохранена; paused `task_jobs` — 9 строк `lp11b/memory.topics.consolidate` сохранены.
- **Telegram read-only (06:16:07Z, только GET):** чат `-1002661910336`, `type=supergroup`; `pinned_message` сейчас — другой опрос (`message_id=1274407`, poll `5249425783562183155`, `is_closed=false`, total 18), то есть наш poll `1283731` снят с закрепления, чужие закрепления не тронуты. Цель `479167456` — `status=left`. Бот — администратор с `can_restrict_members=true`, `can_delete_messages=true`, `can_promote_members=false`.
- **Прямое состояние закрытого опроса после deadline:** `GAP` — Bot API не имеет `getMessage`/`getPoll`, а после unpin `getChat` возвращает другой pinned message; поэтому `is_closed`/options/voter counts нашего poll `5262750125029070022` напрямую через разрешённые GET не читаются. До deadline внешний снимок: `15 за / 10 против`, total 25.
- **Prod identity/health:** `2.58.352`, ref `release/2.58.352-p0-vote-hotfix` `a061aacd43d5726a987227deaac1dbf884663ced` (product `c943afe93`, ancestor), `/healthz` HTTP 200, systemd `active/running`, MainPID `426810`, `NRestarts=0`, один процесс `bot.py`, start `04:29:30Z`; tracked diff 0. Ошибок/перезапусков/падений в vote-lifecycle после deadline нет; только предсуществующие/несвязанные ошибки (включая `participant_directory` `database is locked` в 05:44:30Z до deadline).
- **Режим проверки:** production только чтение (`sqlite3 URI mode=ro` + `PRAGMA query_only=ON`; Telegram только GET `getMe/getChat/getChatMember`); голоса, заказ, БД, Telegram-сообщения/callbacks, poll/vote API не изменялись; `stopPoll` не вызывался; тестовые сообщения не отправлялись; workflow-задача не изменялась.

## Дефекты/находки

1. **P0 / продуктовый блокер:** fail-closed реконсиляция обходится при `stopPoll` -> `TelegramBadRequest` (self-closed poll без native closed snapshot): фактический исход — `approved` + попытка исполнения и `failed target:target_not_member` вместо `VOTE_FAILED incomplete_ballots`; ожидаемый контракт не выполнен.
2. **UX/достоверность результата:** публичное сообщение `1284361` заявляет «предложение принято» и ожидание исполнения, хотя терминальное состояние — `failed`, заказ отменён, исполнение не состоится; исправления нет.
3. **Наблюдение:** grant остаётся `active` после `failed` исполнения, usage `vote:...:execute` уже `consumed` (не отозван). Требует продуктовой оценки, не исправлялось.
