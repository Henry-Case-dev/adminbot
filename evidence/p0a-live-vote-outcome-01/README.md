# P0A-LIVE-VOTE-OUTCOME-01 — независимая read-only проверка production после deadline

Проверка выполнена **только на чтение** после естественного дедлайна голосования `2026-12-16T06:07:17Z` (проверка production: 06:11–06:19Z) на production `192.255.209.205:/var/www/admin_bot`, deployed `2.58.352` / ref `a061aacd4` / product `c943afe93` в ветке `release/2.58.352-p0-vote-hotfix`. Изменений production, голосов, заказа, оплаты, Telegram-сообщений/callbacks, poll/vote API, БД, product/tests/AGENTS/workflow не выполнялось. Единственные изменения в этом worktree — файлы этого каталога evidence.

## Главный итог

**Фактический терминальный исход отличается от ожидаемого fail-closed контракта:** вместо `VOTE_FAILED`/`incomplete_ballots` голосование завершилось `failed` с `failure_reason=target:target_not_member` после подсчёта durable-бюллетеней как `approved=true` (`11 за, 10 против`) и попытки исполнения. Бан/эффект не применён (цель `479167456` сейчас `left`, не `kicked`/`banned`), двойного списания/возврата нет, poll снят с закрепления, но публичное сообщение `1284361` ошибочно сообщает, что предложение принято и эффект ожидает исполнения. Подробный разбор и причина — [`OUTCOME.md`](OUTCOME.md).

## Идентичность и время

- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0A-LIVE-VOTE-OUTCOME-01`, ветка `evidence/p0a-live-vote-outcome-20261216`, base `5dbc7c410b1343cf5d2c8a0f85687aeb1e09c70d`, product runtime `7eecf71820609f7858388f5bc44c37f8c6405b0c`.
- Production: `a061aacd43d5726a987227deaac1dbf884663ced` (`2.58.352`, product `c943afe93` ancestor), `/healthz` HTTP 200, systemd active/running, MainPID `426810`, `NRestarts=0`, один процесс `bot.py`.
- Снимок БД после deadline: `2026-12-16T06:14:22Z` и повторно `06:18:15Z` (состояние стабильно); Telegram read-only: `06:16:07Z`.

## Файлы evidence

- [`OUTCOME.md`](OUTCOME.md) — фактический исход, хронология, причина дефекта, сравнение с ожидаемым fail-closed контрактом, дефекты.
- [`identity.json`](identity.json) — candidate/base и deployed production identity.
- [`production-snapshot-after-deadline.json`](production-snapshot-after-deadline.json) — санитизированный read-only снимок БД после deadline (vote/result_json/events, ballots, order, grant, ledger/refunds, claims, directives, obligation effects, notifications, task jobs, spool).
- [`telegram-readonly-status.json`](telegram-readonly-status.json) — санитизированный результат GET-only Telegram Bot API (`getMe`, `getChat`, `getChatMember`).
- [`verification-matrix.md`](verification-matrix.md) — матрица PASS/FAIL/GAP по всем пунктам поручения.
- [`checks/identity-and-health.txt`](checks/identity-and-health.txt) — identity/health/systemd/process/DB/spool.
- [`checks/deadline-log-excerpt.txt`](checks/deadline-log-excerpt.txt) — санитизированная выдержка журнала финализации и сводка ошибок.
- [`checks/result-message-summary.json`](checks/result-message-summary.json) — санитизированная сводка публичного сообщения `1284361` (хэш, факты, без имён/текста).
- [`SHA256SUMS`](SHA256SUMS) — контрольные суммы файлов evidence.

## Границы и честные ограничения

- Проверка production строго read-only: SQLite открывался `file:...?mode=ro` + `PRAGMA query_only=ON`; Telegram — только GET-методы; `stopPoll`/отправка/редактирование/голосование/оплата не вызывались; тестовые сообщения не создавались.
- Прямое состояние закрытого опроса после deadline (`is_closed`, options/voter counts) — **GAP**: Bot API не даёт `getMessage`/`getPoll`, а после unpin наш poll `1283731` не является pinned; в evidence зафиксированы pre-deadline внешний снимок `15/10 total25` и production-факты (`native_total=null`, `closed_source=self_closed`, `tally_source=durable_period_ballots`).
- Секреты/credentials, `.env`, cookies, токены, приватный текст сообщений, имена/username и заголовок чата в evidence не включены.
- Временные файлы проверки находились вне worktree (`/tmp/opencode`); production-файлы не создавались. Workflow-задача не изменялась.
