# SYS-VISION-SWEEP-TIMEOUT-01 — root cause and fix

## Установленная причина (код + production logs/data, только чтение)

1. **Основной источник таймаутов стадий — блокировка общего SQLite write-path/соединения**
   (см. `prod-sanitized.md`): в окнах `00:00–00:08` и днём 15.12 одновременно
   фиксируются `[vision] claim sweep timeout | 30.0s`, таймауты стадий
   `recover_stale`/`expire_deferred`/`resume_intents`/`expire_intents`/
   `media_reconcile` ровно через 30 с и `shop-votes begin immediate failed
   ... database is locked` (чужое отдельное соединение). Запросы vision не
   являются тяжёлыми: `EXPLAIN`/замер `active()` по 151 103 строкам `task_jobs`
   занимает 0.0 с (индекс `idx_task_jobs_status_next_retry`). `recover_stale`
   чаще остальных в логе потому, что это первая стадия maintenance-цикла.
   Это устраняется смежной задачей §1 (единый single-writer для `shop_votes`);
   здесь нельзя лечить увеличением `VISION_SWEEP_STAGE_TIMEOUT_SECONDS`.

2. **Собственный дефект sweep-механизма: нет durable-возобновления после отмены.**
   `media_readiness.watchdog_sweep` сначала переводит все потерянные `running`
   в `interrupted` одной транзакцией, а затем последовательно вызывает
   `recover_job`. При таймауте/отмене стадии между этими шагами оставшиеся
   строки навсегда остаются `interrupted`: выборка `recover_stale` берёт только
   `running`. В production найдено 9 таких `vision.media interrupted/worker_lost`
   (attempt=1, max_attempts=4), которые больше никогда не восстанавливались.
   Вдобавок `recover_job` делал 2–3 отдельные write-транзакции на задачу
   (`fence` → `requeue` → `set_next_retry` или `fence` → `finish` +
   отдельное закрытие analysis), поэтому на населённой очереди/медленной БД
   стадия не укладывалась в 30 с и отмена оставляла частичное состояние.

3. **Бессмысленное повторение незавершённой работы.**
   — `watchdog_sweep` считал старую `queued`-задачу потерей воркера даже при
   живом worker (очередь ждала снятия 429/breaker/слотов): каждые 5 минут
   `attempt++`, событие `vision_watchdog stalled`, затем терминал
   `worker_lost`. Production: 22 `failed/worker_lost` + 17
   `failed/deadline_exceeded` для свежих job'ов 15.12, 52 события
   `vision_watchdog stalled`, в т.ч. `job_stage=retrying`.
   — Проверка истёкшего `deadline_at` стояла раньше распознавания
   `stage=retrying`, поэтому задача в запланированном backoff повторно
   «recover»-илась на каждом проходе, сжигая попытки.
   — Не было single-flight/CAS на уровне sweep: пересекающиеся вызовы
   `watchdog_sweep` (или повторный `recover_job` одной строки) могли дважды
   выполнить recovery между чтением и записью.

## Исправление (только существующие механизмы `task_jobs`/sweep/lease)

`services/media_readiness.py`:
- `watchdog_sweep` получил внутренний `time_budget_seconds` (по умолчанию
  меньше существующего `VISION_SWEEP_STAGE_TIMEOUT_SECONDS`, сам таймаут
  **не увеличен**), честный `partial`/`deferred` и продолжение работы
  следующим проходом; прогресс хранится в самих строках `task_jobs`.
- Возобновляются осиротевшие `interrupted` (`worker_lost`/`deadline_exceeded`),
  оставшиеся после отмены/таймаута между `recover_stale` и `recover_job`;
  `delivery_unknown` по-прежнему не возобновляется.
- `recover_job` и `_bump_fence_and_requeue`/`_finish_terminal` используют
  атомарные CAS-транзакции по `fencing_token`/статусу и `delivery_unknown`
  guard: одна задача не восстанавливается дважды, старый владелец не
  перезаписывает результат, терминальный исход + закрытие analysis-строк
  выполняются одним write_transaction. `attempt` перечитывается из сохранённой
  строки.
- In-process single-flight по объекту БД: второй одновременный sweep честно
  возвращает `skipped="sweep_in_progress"`; межпроцессная безопасность
  обеспечивается CAS на строках.
- Живой `worker_alive=True` не позволяет объявлять ожидающие `queued`-задачи
  потерей воркера и сжигать попытки; `stage=retrying` проверяется до
  `deadline_at`, поэтому запланированный backoff не дёргается повторно.
  При отсутствии воркера (`worker_alive=False`) прежнее восстановление
  `queued` сохраняется.

`services/mca_vision.py`:
- `VisionMediaWorker._recover_stale` передаёт внутренний бюджет
  (`_sweep_stage_budget(VISION_SWEEP_STAGE_TIMEOUT_SECONDS)`, константа
  остаётся 30.0) и `worker_alive=self.is_alive()`; частичный прогресс
  логируется как `watchdog sweep partial` и продолжается следующим проходом.
- `is_alive()` проверяет живой планировщик и свежесть тика (обновляется в
  `_tick`/`start`); legacy fallback и heartbeat/fencing сохранены.

## Проверки

- Новый regression-набор `tests/test_sys_vision_sweep_timeout_01.py`:
  populated-очередь (30 активов/analysis + чужой job), фоновая запись в БД,
  отмена посередине recovery с продолжением, partial-бюджет и продолжение,
  возврат стадии worker'а до существующего таймаута, атомарный терминал +
  закрытие analysis, `delivery_unknown`, queued при живом/мёртвом worker,
  конкурентные sweep/recover_job и CAS без дублей — 8/8 passed.
- Регрессионные наборы Vision/media/watchdog/task_supervisor — см. `tests.md`.
- `compileall services tests/test_sys_vision_sweep_timeout_01.py` — OK.
