# Фоновые воркеры и планировщики

Все фоновые процессы стартуют из `bot.py` **до** `dp.start_polling`, кроме случаев, где важен
порядок (Summary — до polling; остальные — по готовности зависимостей). Остановка — единый
graceful-shutdown (`_safe`), чтобы не терять durable-записи и не оставлять сирот.

## Список

| Компонент | Файл | Роль |
|---|---|---|
| `SummarySchedulerService` | `services/summary_scheduler.py` | периодические сводки (APScheduler) |
| `SchedulerService` | `services/scheduler.py` | реакции/присутствие, таймеры |
| `GoodmorningSchedulerService` | `services/goodmorning_scheduler.py` | утренняя рассылка |
| `LoreWorker` | `services/lore_worker.py` + `lore_notify.py` | авто-лор, досье |
| `DreamWorker` | `services/dream_worker.py` | сон/убеждения |
| `NostalgiaWorker` | `services/nostalgia_worker.py` | ностальгия |
| `AntiClicheWorker` | `services/anticliche_worker.py` | обновление анти-клише кэша |
| `VisionMediaWorker` | `services/mca_vision.py` | распознавание медиа |
| `MemoryBackupService` | `services/memory_backup.py` | ежедневный бэкап/экспорт |
| `MemoryMaintenanceService` | `services/memory_maintenance.py` | retention/purge/консолидация |
| `ChatParamsNotify` | `services/chat_params_notify.py` | LISTEN изменений настроек |
| `TaskSupervisor`/`TaskJobStore` | `services/task_supervisor.py` | durable-очередь задач |
| `mca_events` flusher | `services/mca_events.py` | спул/телеметрия событий |
| `uptime_heartbeat` | `services/uptime_heartbeat.py` | аптайм в PG |

## Инварианты

* **Один владелец SQLite** — единственный процесс бота; фоновые задачи используют общий
  `DatabaseService`, не открывают второй writer.
* **Durable-состояние** — задачи/прогоны пишутся в `task_jobs`/`summary_runs`/`mca_*`;
  рестарт не должен превращать `running` в вечный лок: есть TTL/резюм/честный `interrupted`.
* **Идемпотентность** — повторный тик/повторная доставка не дублирует эффект; ключи
  (`import_key`, `run_id`, content-hash) защищают от дублей.
* **Занятость не равна ошибке** — `QueueFullError`/`skipped: maximum running instances`
  логируются как состояние, а не как падение; очередь/повтор — штатный путь.
* **Бюджет фона** — `worker_budget`/`budget_limits`; при исчерпании — пауза с возобновлением,
  а не потеря задачи.
* **Секреты** — в логи только классы/числа/ID; полные URL/токены не пишутся (R17).

## Управление

`manage.py` (`retention`, `memory`, `rebuild-dossiers`, `disk`, `aliases`, `import_history`)
и TMA (`/api/oversight`, `/api/memory/*`, `/api/control/*`). Долгие ручные операции —
foreground/TTY или transient-процесс с cleanup; бесконтрольные `nohup`/`&` запрещены.

## Диск и retention

`services/disk_retention.py` + `docs/runbook-disk-retention.md`: dry-run по умолчанию,
allowlist категорий, denylist рабочих БД/media/env, keep-политика бэкапов. После деплоя —
`python manage.py disk audit` и `disk cleanup --apply` по действующему runbook.

## Тесты

`tests/test_*scheduler*`, `test_mca0*`, `test_task_supervisor*`, `test_memory_*retention*`,
`test_disk*`, `test_uptime*`, `test_graceful*`. Управляемое время — виртуальные часы/инъекция
времени, не ожидание реальных суток.

См. `plans/ARCHITECTURE.md` §10, `plans/docs/architecture/agentic-mca-observability.md`.
