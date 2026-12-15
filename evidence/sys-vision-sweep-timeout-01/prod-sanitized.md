# Production recon (read-only, sanitized)

Доступ: существующие authorized credentials, только чтение (`journalctl`,
`sqlite3` URI `mode=ro`); секреты/токены/личные payload'ы не сохранялись.

## Host / ref
- `/var/www/admin_bot`, HEAD `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d`
  (release/2.58.350-lp-fixes); `services/media_readiness.py` и
  `services/mca_vision.py` по SHA256 совпадают с base-кандидатом.
- Один процесс `bot.py`; параллельного vision-воркера/процесса нет.

## Сводка журнала за 3 суток (grep, санитизировано)
- `[vision] maintenance stage timeout` — 57:
  - `stage=recover_stale` 25
  - `stage=expire_deferred` 10
  - `stage=resume_intents` 8
  - `stage=media_reconcile` 7
  - `stage=expire_intents` 7
- `[vision] claim sweep timeout | 30.0s` — в тех же окнах (напр. 15.12
  00:00–00:08, 16:33, 17:44); таймауты стадий приходятся ровно на 30 с.
- В этих же окнах — повторяющиеся `services.shop_votes - WARNING -
  [shop-vote-store] begin immediate failed | attempt=3 |
  busy_timeout_ms=5000 | error=database is locked` (отдельное соединение
  `shop_votes`, см. §1 чекапа), `shop_vote_lifecycle` tracebacks.
- `mca_event=vision_watchdog` за 3 суток — 52 (stalled/worker_lost/
  deadline_exceeded; часть `job_stage=retrying`).
- `vision_rate_limited`/HTTP 429 провайдера 15.12 10:39–13:45; в этот период
  watchdog повторно «восстанавливал» queued-задачи с истечением attempt.

## Снимок production SQLite (read-only)
- `task_jobs` всего: 151 103.
- Активных (`queued`/`running`) vision-задач на момент чтения: 0; stale
  running: 0. `EXPLAIN`/замер `active()` — 0.0 с, используется
  `idx_task_jobs_status_next_retry`.
- `vision.media`: completed 18 638; failed `vision_unavailable` 828,
  `vision_failed` 695, `vision_unreadable` 154, `vision_rate_limited` 137,
  `worker_lost` 22, `deadline_exceeded` 17; cancelled 47; **interrupted
  `worker_lost` 9** (attempt=1, max_attempts=4; старые 2026-10-19…2026-12-05)
  — подтверждение потери восстановления после прерванного sweep.
- Свежие `failed/worker_lost` (22) и `failed/deadline_exceeded` (17)
  созданы 2026-12-15 10:39–13:15 UTC в окне 429-лимита и повторных stalled
  recovery.

## Вывод
Таймауты maintenance вызваны внешней блокировкой общего SQLite
write-path/соединения (смежная §1), а vision-механизм усугублял их: отсутствие
бюджета/частичного завершения, потеря `interrupted` после отмены,
много-транзакционный recovery, повторное сжигание attempt для `queued` при
живом воркере/retrying. Таймаут не увеличивался.
