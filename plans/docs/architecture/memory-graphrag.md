# Память, GraphRAG и SQLite

Единый владелец схемы — `services/database.py`; чтение/ранжирование — `summary_memory.py`,
`graphrag_*`, `memory_*`, `mca_*`. SQLite работает в WAL-режиме и является локальным
состоянием одного процесса бота; PostgreSQL — отдельное хранилище настроек/метаданных (см.
`postgres-config-rbac-budgets.md`). Прямое редактирование рабочей БД человеком/агентом запрещено.

## Схема

В базе реорганизации `PRAGMA user_version = 37`. Миграции:
* аддитивные (`CREATE TABLE IF NOT EXISTS`, `ADD COLUMN`, при необходимости rebuild с сохранением id);
* идемпотентные, с guard по версии/`PRAGMA table_info`, книгой `schema_migrations`
  (реестр mca-14) и авто-бэкапом перед DDL;
* версия только растёт; FTS5/`sqlite-vec` пересоздаются только когда это действительно нужно.

Группы таблиц (75 `CREATE TABLE` в `database.py`):
* сообщения/история — `smart_messages`, `message_revisions`, `message_source_records`,
  `message_counters`, `bot_replies`, `bot_reply_parents`, `relay_album_map`;
* граф/память — `graph_facts`, `graph_fact_compressions`, `nodes`, `edges`, `protected_facts`,
  `smart_archive_facts`, `embedding_cache`, `embedding_quota_state`;
* Summary — `summary_runs`, `summary_run_stages`, `summary_source_windows`,
  `chat_running_summary`, `chat_summary_levels`;
* MCA/агентность — `mca_events`, `mca_event_aggregates`, `mca_incidents`, `mca_episodes`,
  `mca_stories*`, `mca_dossier_*`, `mca_bot_outputs`, `mca_provenance_status`, `mca_source_refs`,
  `mca_intents`, `mca_experience_*`, `mca_random_*`, `mca_lessons`, `mca_behavior_rules`;
* служебное — `task_jobs`, `summary_*`, `dream_state`, `nostalgia_log`, `lore_stories`,
  `persona_dossier_overrides`, `user_prefs`, `user_presence`, `users_meta`, `throttle_state`.

Полный список — фактические `CREATE TABLE` в `database.py`, не копия в документации.

## Уровни памяти

* **L1** — окно последних сообщений диалога, источник «что обсуждали только что».
* **L2** — сырые сообщения за период + FTS5-поиск; архивные/импортированные строки имеют
  собственный provenance и retention.
* **L3** — факты `graph_facts` + векторный KNN (`float[3072]`, cosine) + FTS; дедуп, MMR,
  time-decay, importance и защита от самоподтверждения.
* **GraphRAG** — узлы `entity`, рёбра с весами/`fact_id`, TTL, STOP_LIST мета-узлов,
  ограниченный множитель важности. Пересборка/реиндекс — `graphrag_rebuild.py`
  (resume, честные fail/checkpoint), embeddings — `embedding_control_plane.py`
  (поколения/namespace, квоты, пауза/резюм).

Собственные ответы бота имеют origin `bot_self_reply` и исключены из Сна/убеждений/дедупа;
в direct-пути видны с явной пометкой «это твои прошлые слова» и критической инструкцией.

## Канонический контекст и provenance

`canonical_context.py` — единственная точка рендера строк контекста
(`[ДД.ММ.ГГГГ ЧЧ:ММ | Автор | ID | Переслано: X]: текст`), `strip_context_header`,
`resolve_item_id`, реестр точек контекста. `context_middleware.py` гарантирует, что при
бюджетном усечении заголовок остаётся, а режется тело.

`provenance.py`, `claim_envelope.py`, `message_identity.py` фиксируют SourceRef/EvidenceLink,
спикера и субъект утверждения, независимость доказательств и запрет self-reference.
`mca_provenance_status`/`mca_source_refs` — durable-след. Выдуманная цитата/число/дата —
fail-closed, а не «примерный пересказ».

## Фоновые контуры памяти

* `dream_worker.py` — «Сон»: дистилляция фактов в убеждения, decay/resurrection, парадигмы.
* `nostalgia_worker.py` — ностальгия: выборка старых эпизодов и подача.
* `lore_worker.py` + `lore_compiler_service.py` — лор чата, досье, «Летописец».
* `mca_episodes.py`/`mca_episode_jobs.py` — эпизоды/истории, продолжения, версии.
* `memory_backup.py`, `memory_maintenance.py`, `memory_health.py`, `memory_rebuild.py` —
  бэкап, retention/purge, здоровье, безопасная пересборка.

Все они используют `task_jobs`/`worker_budget` и не должны молча терять тик: занятость,
бюджет, 429 и рестарт имеют типизированные состояния.

## Retention и диск

`retention_policy.py`, `disk_retention.py`, `manage.py retention|disk`. Правила: архив/бэкап
до удаления, denylist для рабочей БД/media/env, retention только известных безопасных
категорий, без `VACUUM FULL` и ручного удаления WAL. Подробности — `docs/runbook-disk-retention.md`.

## Известные ограничения

* Векторный слой — soft-optional: при недоступном `sqlite-vec` остаётся FTS (WARNING в логе).
* `smart_archive_facts` может быть пуст по дизайну при бесконечном хранении (extract-only),
  это не сбой; L3-архив не является обязательным для текущей очереди.
* Импортированная история иммутабельна; правки — только новыми производными записями.

Тесты: `tests/test_memory_*`, `test_summary_*`, `test_mca*`, `test_graphrag_*`,
`test_provenance*`. См. `plans/ARCHITECTURE.md` §6.
