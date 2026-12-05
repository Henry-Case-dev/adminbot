# Агентный слой MCA и наблюдаемость

MCA — набор сквозных контрактов, а не отдельный «второй бот». Каждый контракт имеет одного
владельца-модуль, durable-состояние (SQLite/PG) и честные типизированные статусы.

## События и исполнение

* `services/mca_events.py` — контракт события (`build_event`/`emit`/`query`), спул и
  периодический flush; событие без полей R17, с `run_id`/`reason_code`.
* `services/agentic_events.py` — фильтрация/эмиссия агентных событий для графа исполнения.
* `services/task_supervisor.py` — `TaskSupervisor`/`TaskJobStore`/`QueueFullError`:
  транзакционное владение задачей (fencing token), статусы `queued/running/paused/
  interrupted/failed/completed`; «занято/бюджет/429» не превращается в ложный `completed`.
* `services/pipeline_events.py`, `pipeline_analytics.py`, `execution_graph_source.py` —
  стадийные события и план/факт прогона для Inspector.
* `services/llm_circuit_breaker.py`, `mca_watchdog.py`, `uptime_heartbeat.py` — защита от
  зависаний/лавины ошибок и честный аптайм.

## Идентичность, provenance, цитаты

* `message_identity.py` — логическое сообщение (TG id ↔ внутренний id), ревизии.
* `canonical_messages.py`, `quote_resolver.py`, `thread_chain.py` — reply/цитата/пересылка,
  единая лестница разрешения.
* `provenance.py` — `SourceRef`/`EvidenceLink`, независимость доказательств, запрет
  self-reference; `graphrag_provenance.py` — привязка фактов графа.
* `claim_envelope.py` — спикер ≠ субъект, отрицания/коррекции, запрет выдуманных цитат.
* `bot_output_ledger.py` — durable ledger только фактически доставленных ответов бота.

## Память/опыт/инициатива

* `mca_retrieval_context.py` — EvidenceBundle, бюджеты контекста, protected spans.
* `mca_intents.py` — единый контур незавершённых намерений; инициатива без второго контура.
* `mca_experience.py`/`mca_experience_jobs.py` — банк опыта и проверяемые уроки.
* `mca_episodes.py`/`mca_episode_jobs.py` — эпизоды/истории, версии, продолжения.
* `mca_random_source.py`/`mca_exploration.py` — единый источник случайности
  (quantum/pseudorandom) и применения; без скрытых повторных источников.
* `mca_self_model.py`, `mca_humor_feedback.py`, `mca_style_scope.py` — персона/опыт/стиль.

## Наблюдаемость и инциденты

* `mca_trace.py`, `mca_process_registry.py` — реестр процессов (code-declared), trace/span.
* `mca_incidents.py` — инциденты и их изменения.
* `chat_statistics.py`, `memory_health.py`, `status_service.py` — честные метрики.
* `web/api/oversight*.py`, `web/api/analytics*.py` — read-only витрины; RBAC и
  отсутствие данных отражаются явно.

## Правила для новых агентных возможностей

1. Не создавать второй контур: использовать существующие `task_jobs`, `mca_events`,
   `provenance`, `ResponseDocument`/`action runtime`-слой.
2. Любое действие, обещанное пользователю, должно реально регистрироваться и исполняться;
   «сказал, что сделал» без события/записи — дефект.
3. Durable-статус переживает рестарт; повтор идемпотентен; отмена/таймаут/нехватка бюджета —
   отдельные терминальные состояния.
4. Ограничения (шаги, повторы, время, число инструментов) — только механизм целостности,
   с проверкой §0; предел одного вызова не является пределом задачи.
5. Секреты, персональные данные и полные промпты не попадают в события/логи.

## Тесты

`tests/test_mca*`, `test_task_supervisor*`, `test_provenance*`, `test_agentic*`,
`test_pipeline*`, `test_execution_graph*`, `test_oversight*`. Живые сценарии — Telegram E2E
в «Тестовой»; симуляция внешнего мира — изолированная, не подменяет реальную бизнес-логику.

См. `plans/ARCHITECTURE.md` §8, `plans/docs/architecture/web-tma.md`.
