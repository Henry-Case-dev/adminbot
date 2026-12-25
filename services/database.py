import asyncio
import contextlib
import dataclasses
import datetime
import functools
import hashlib
import importlib.util
import json
import logging
import re
import time
import uuid
from typing import Awaitable, Callable

import aiosqlite
from pathlib import Path

from config.settings import settings
from services import hot_config as hot
from services import audit_redaction as _audit_redaction
from services import sqlite_write_gate as _write_gate
from services.sqlite_write_gate import get_write_gate
from services.mca_gates import (
    schema_migrations_enabled as _schema_migrations_enabled,
    summary_singleflight_enabled as _summary_singleflight_enabled,
    tx_ownership_enabled as _tx_ownership_enabled,
)
from services.graph_stoplist import (
    METAFACT_PENALTY_IMPORTANCE,
    is_center_stopword,
    is_metafact_stopword,
)
from services.provenance import BOT_ORIGINS
from services.user_relations import decay_weight, decide_stage, \
    relations_limits, stage_candidate

logger = logging.getLogger(__name__)

# P0-HA (снапшот 2026-10-29, §3.2): физический размер ОДНОГО чтения БД для
# get_recent_messages (постраничная выборка). Это технический предел
# отдельного запроса, НЕ общий потолок выборки: число страниц определяется
# запрошенным объёмом (limit) и фактическим наличием строк — верхнего
# предела выборки нет.
_RECENT_MESSAGES_PAGE_SIZE = 500

# ── Тумблер memory.infinite_retention (фаза 2, T-756): гейты TTL/retention ──
# ON = «сырьё и факты памяти не удаляются и не сжимаются по TTL/ретенции»
# (для исторического импорта). Список точек-гейтов (самодокументация):
#   G1 summary_memory.compress_and_purge — extract-only ветка (без сжатия/
#      удаления/архива); пачки импортированных строк (import_key IS NOT NULL)
#      исключаются из extract (get_smart_raw exclude_imported=True);
#      обработанные live-строки помечаются history_processed=1
#      (mark_smart_messages_processed) — повторный крон не пере-экстрактит;
#   G2 summary_memory._purge_archive — skip (архив живёт до OFF);
#   G3 database.purge_expired_graph_facts (:1261) — return 0 без SQL;
#   G4 database.purge_unconfirmed_graph_facts (:1792) — return 0;
#   G5 database.trim_compression_log (:1814) — return 0;
#   G6 memory_maintenance.review — фазы expired/unconfirmed/trim скипаются
#      самими гейтами G3-G5 (merge-фазы — слияние, не удаление — работают).
# Явные команды «забудь»/«/clear» работают всегда (гейтов не имеют).
# Чтение: hot.get("memory.infinite_retention", settings.INFINITE_RETENTION).
# Импорт hot_config циклов не создаёт: hot_config → param_catalog →
# config.settings; param_catalog не импортирует database.py.

_RETENTION_PG_KEY = "memory.infinite_retention"


async def _infinite_retention_on(chat_id=None) -> bool:
    """ON-состояние тумблера бессрочного хранения (фолбэк False без кэша).

    B03.5 (v6.3): global ИЛИ per-chat override. `chat_id=None` — только
    global (`memory.infinite_retention`); для конкретного чата явный
    chat_params.overrides['memory.infinite_retention']=True включает
    бессрочный режим НЕЗАВИСИМО от остальных чатов (global может быть OFF).
    Global ON доминирует (ON у всех). Fail-open: недоступный chat_params →
    global-значение (поведение baseline)."""
    g = bool(hot.get(_RETENTION_PG_KEY, settings.INFINITE_RETENTION))
    if g or chat_id is None:
        return g
    try:
        from services.chat_params import get_chat_param_defaulted
        override = await get_chat_param_defaulted(
            int(chat_id), _RETENTION_PG_KEY, None)
    except Exception:
        return False
    return bool(override) if override is not None else False


async def _infinite_retention_chat_ids(chat_ids) -> set:
    """B03.5: подмножество chat_ids с per-chat бессрочным режимом.

    Bounded-фильтр для глобального purge-прохода: override читается через
    кэш chat_params (один вызов на чат, только среди чатов-кандидатов)."""
    result: set = set()
    for chat_id in set(int(c) for c in chat_ids or ()):
        if await _infinite_retention_on(chat_id):
            result.add(chat_id)
    return result

_BUSY_TIMEOUT_MS = 5000          # R46-8: «database is locked» → ждём до 5с
_REFRESH_ACTIVE_CAP = 5000       # recalc_chat_users: потолок участников окна

# ── F0.5 (раунд 10.25, ADR-1025-5 — AMEND ADR-1024-18) ─────────────────────
# Bounded retry на `database is locked` для main write-path + сериализация
# многошаговых транзакций (single-writer). Зеркало memory_rebuild.py:71-72 и
# smart_cache.py:33-35; значения — локальные константы.
_LOCK_RETRIES = 3                # зеркало services/memory_rebuild.py:71
_LOCK_BACKOFF = 0.1              # зеркало services/memory_rebuild.py:72

# ── T-5150r (prod-инцидент старта 2.58.64, retry-деплой mca-20) ─────────────
# Окно DDL-миграций. На время `_run_migrations` busy_timeout соединения
# поднимается 5с → 30с: внешний держатель write-лока (CLI/чужой процесс) не
# должен ронять старт с `database is locked` раньше, чем шаг успеет дождаться
# лока. Плюс bounded retry самого шага: шаги идемпотентны по контракту mca-14
# (self-guard `sqlite_master`/`PRAGMA table_info`, повтор — no-op), поэтому
# перезапуск шага после locked безопасен.
_MIGRATION_BUSY_TIMEOUT_MS = 30000
_MIGRATION_LOCK_RETRIES = 3
_MIGRATION_LOCK_BACKOFF_S = 2.0

# In-process счётчики lock-контеншна канонические и общие для всех SQLite-
# писателей процесса (`services.sqlite_write_gate`): основной connection,
# магазин, голосования, панель, аватар, журнал мемов, smart_cache, файловые
# брони. Δ DDL = 0: метрика = лог + счётчик; сброс процесса = сброс счётчика.
def database_lock_exhausted_total() -> int:
    """Число исчерпаний retry на `database is locked` во всех подсистемах.

    Δ DDL = 0 (PG-таблиц/миграций нет). Сброс процесса = сброс счётчика;
    само событие остаётся в логе (`event=database_lock_exhausted`)."""
    return _write_gate.database_lock_exhausted_total()


def database_lock_retry_total() -> int:
    """Число выполненных retry на `database is locked` во всех подсистемах.

    Δ DDL = 0 (in-process счётчик); сброс процесса = сброс счётчика."""
    return _write_gate.database_lock_retry_total()


def _lock_resilience_enabled() -> bool:
    """F0.5: kill-switch `DB_LOCK_RESILIENCE_ENABLED` (env-only ClassVar,
    default ON). OFF → ровно прежнее поведение: без сериализации и повторов."""
    return bool(getattr(settings, "DB_LOCK_RESILIENCE_ENABLED", True))


# MODERATION-MTPROTO-IDENTITY-01: evidence authority for membership writes.
# A low-authority observation must never downgrade a live/full Telegram fact.
_TG_AUTHORITY_MESSAGE = 10
_TG_AUTHORITY_PARTIAL = 40
_TG_AUTHORITY_ADDRESSED = 70
_TG_AUTHORITY_FULL_SYNC = 90
_TG_AUTHORITY_LIVE = 100
_TG_AUTHORITY_BY_SOURCE = {
    "message_author": _TG_AUTHORITY_MESSAGE,
    "mtproto_partial_sync": _TG_AUTHORITY_PARTIAL,
    "mtproto_addressed": _TG_AUTHORITY_ADDRESSED,
    "mtproto_full_sync": _TG_AUTHORITY_FULL_SYNC,
    "bot_api_event": _TG_AUTHORITY_LIVE,
    "bot_api_my_chat_member": _TG_AUTHORITY_LIVE,
    "bot_api_get_chat_member": _TG_AUTHORITY_LIVE,
}

_SCHEMA_VERSION = 1              # PRAGMA user_version; 0 = до Epic 46 (R46-8)
_SCHEMA_VERSION_DIRECT_CHAT = 2  # Epic 50 (58.7): user_version 1→2
_SCHEMA_VERSION_EPIC60 = 3       # Epic 60 (63.3): user_version 2→3
_SCHEMA_VERSION_VIDEO_ORIGINS = 4  # Раунд 3 (3.6/B7): user_version 3→4
_SCHEMA_VERSION_USER_MEMORY = 5  # Раунд 4 (T-713, 3.4.3): user_version 4→5
_SCHEMA_VERSION_CHAT_PROTECTED_FACTS = 6  # Раунд 5 (T-731, 3.2.1): 5→6
_SCHEMA_VERSION_HISTORY_IMPORT = 7  # Фаза 2 (T-758): 6→7 (message_timestamp +
                                    # history_import + smart_messages.import_key)
_SCHEMA_VERSION_AGI_MEMORY_V8 = 8  # Раунд 9 (T-822, spec §3.3.1): 7→8 —
                                # graph_facts rebuild (importance/source_ids/
                                # kind/belief_meta + origin 'derived_belief').
                                # Историческая ступень каскада — НЕ цель.
_SCHEMA_VERSION_AGI_MEMORY = 9   # Раунд 10.14 (F1 anti-echo-self-reply,
                                # ADR-1014-2 D2 / spec §2.1): 8→9 — graph_facts
                                # rebuild (origin '+ bot_self_reply').
                                # Историческая ступень каскада — НЕ цель.
_SCHEMA_VERSION_EDGES_FACT_ID = 10  # Раунд 10.18 (F3 graph-density-scoring-
                                # stoplist, ADR-1018-3 D1): 9→10 — edges
                                # ADD COLUMN fact_id (provenance ребра → факт
                                # для скоринга Σ importance). Историческая
                                # ступень каскада — НЕ текущая цель.
_SCHEMA_VERSION_IMPORT_KEY_CHAT_SCOPE = 11  # Раунд 10.19 (F7 memory-
                                # retention-health, ADR-1019-6 D1b/D7, UPD3
                                # п.2): 10→11 — изоляция импорта по чату:
                                # idx_smart_messages_import_key (ГЛОБАЛЬНЫЙ
                                # UNIQUE) → idx_smart_messages_chat_import_key
                                # UNIQUE(chat_id, import_key); import_checkpoints
                                # ключ (path, chat_id). Формула import_key НЕ
                                # меняется (идемпотентность 1.27M строк).
                                # Это ТЕКУЩАЯ цель user_version.
_SCHEMA_VERSION_GRAPH_FACTS_V12 = 12  # Раунд 10.20 (БЛОК 7.3b, ADR-1020-1
                                # ред. 3 / ADR-1020-7 §3, T-1924): 11→12 —
                                # graph_facts ADD COLUMN tg_message_id INTEGER
                                # (nullable) + forward_from TEXT NOT NULL
                                # DEFAULT '' (provenance: ID-политика `tg:` и
                                # сегмент «Переслано:»). PG — no-op (таблицы
                                # graph_facts в PG нет). Это ТЕКУЩАЯ цель.

# ── Раунд 10.27 (MCA Wave 0, `mca-14-schema-additive`, ADR-1027-1 D1/D8) ────
# v13 — книга реестра применённых миграций (`schema_migrations`). Δ DDL
# волны 0: v13 (mca-14) → v14 (mca-01, `task_jobs`) → v15 (mca-13,
# `mca_events`). Индексов у книги нет: `version INTEGER PRIMARY KEY` —
# rowid-алиас, отдельной индексной записи не требует (D5: индексы только
# по реальным запросам/EXPLAIN). Аддитивность: только `CREATE TABLE IF NOT
# EXISTS`; старые таблицы/ID не трогаются (D3).
_SCHEMA_VERSION_SCHEMA_MIGRATIONS = 13
_SCHEMA_MIGRATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version INTEGER PRIMARY KEY, "
    "name TEXT NOT NULL, "
    "applied_at INTEGER NOT NULL, "
    "checksum TEXT NOT NULL)"
)

# ── Раунд 10.27 (MCA Wave 0, `mca-01-tx-task-supervisor`, ADR-1027-3 D5/D10) ──
# v14 — durable-очередь фоновых задач `task_jobs` (рамка §1.1.1). Каждая
# будущая DDL-фича добавляет СВОЮ строку реестра; эта — `mca-01`. Старые
# таблицы/ID не трогаются (аддитивно). PG — no-op.
_SCHEMA_VERSION_TASK_JOBS = 14
_TASK_JOBS_DDL = (
    "CREATE TABLE IF NOT EXISTS task_jobs ("
    "job_id TEXT PRIMARY KEY, "
    "owner TEXT NOT NULL, "
    "kind TEXT NOT NULL, "
    "coalesce_key TEXT, "
    "payload TEXT, "
    "status TEXT NOT NULL, "
    "reason_code TEXT, "
    "result_ref TEXT, "
    "error_code TEXT, "
    "attempt INTEGER NOT NULL DEFAULT 0, "
    "max_attempts INTEGER NOT NULL DEFAULT 1, "
    "deadline_at INTEGER, "
    "heartbeat_at INTEGER, "
    "generation INTEGER NOT NULL DEFAULT 0, "
    "fencing_token INTEGER NOT NULL DEFAULT 0, "
    "created_at INTEGER NOT NULL, "
    "updated_at INTEGER NOT NULL, "
    "finished_at INTEGER)"
)
# Индексы v14 — по реальным запросам планировщика (T-3740):
#   * выборка очереди по статусу в порядке создания (recover/next);
#   * singleflight по активным `coalesce_key` (unique partial).
_TASK_JOBS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_task_jobs_status_created "
    "ON task_jobs (status, created_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_task_jobs_coalesce_active "
    "ON task_jobs (coalesce_key) WHERE coalesce_key IS NOT NULL "
    "AND status IN ('queued', 'running')",
)

# ── Раунд 10.27 (MCA Wave 0, `mca-13-event-contract`, ADR-1027-2 D4/D11) ─────
# v15 — durable-стор терминальных событий `mca_events` + агрегаты (рамка
# §1.1.2). Единственный store телеметрии; `mca-17a` читает ЕГО, второй не
# создаётся. Старые таблицы/ID не трогаются. PG — no-op.
_SCHEMA_VERSION_MCA_EVENTS = 15
_MCA_EVENTS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_events ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "ts INTEGER NOT NULL, "
    "level TEXT NOT NULL, "
    "event_name TEXT NOT NULL, "
    "outcome TEXT NOT NULL, "
    "trace_id TEXT, "
    "operation_id TEXT, "
    "parent_operation_id TEXT, "
    "chat_id INTEGER, "
    "component TEXT, "
    "stage TEXT, "
    "reason_code TEXT, "
    "duration_ms INTEGER, "
    "attempt INTEGER, "
    "config_version TEXT, "
    "model TEXT, "
    "provider TEXT, "
    "entity_ids TEXT, "
    "usage_json TEXT, "
    "error_json TEXT, "
    "source_ref_json TEXT)"
)
_MCA_EVENT_AGGREGATES_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_event_aggregates ("
    "fingerprint TEXT PRIMARY KEY, "
    "count INTEGER NOT NULL DEFAULT 0, "
    "first_ts INTEGER NOT NULL, "
    "last_ts INTEGER NOT NULL, "
    "first_trace_id TEXT, "
    "first_error_json TEXT)"
)
# Индексы v15 — по реальным фильтрам §17.4 (trace/chat+component/reason/ts).
_MCA_EVENTS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_events_ts ON mca_events (ts)",
    "CREATE INDEX IF NOT EXISTS idx_mca_events_trace ON mca_events (trace_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_events_chat_component "
    "ON mca_events (chat_id, component)",
    "CREATE INDEX IF NOT EXISTS idx_mca_events_reason "
    "ON mca_events (reason_code)",
)

# ── Раунд 10.27 (MCA Wave 1, `mca-03-message-identity`, ADR-1027-4 D3/D7/D11) ─
# v16 — логическая идентичность `(chat_id, tg_message_id)`, время события,
# роли, версии и mapping `chat_id`. Всё АДДИТИВНО (ALTER ADD COLUMN + CREATE
# TABLE/INDEX IF NOT EXISTS); старые `id`/`timestamp`/FTS не переименовываются
# и не удаляются (mca-14 D3). Новые nullable-колонки = честный unknown.
_SCHEMA_VERSION_MESSAGE_IDENTITY = 16
# 18 nullable-колонок `smart_messages` (порядок = порядок DDL spec §5).
_MESSAGE_IDENTITY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("sent_at", "INTEGER"),
    ("ingested_at", "INTEGER"),
    ("edited_at", "INTEGER"),
    ("sent_at_source", "TEXT"),
    ("source_kind", "TEXT"),
    ("namespace", "TEXT"),
    ("source_record_id", "TEXT"),
    ("caption", "TEXT"),
    ("content_hash", "TEXT"),
    ("media_ref", "TEXT"),
    ("reply_to_kind", "TEXT"),
    ("reply_to_author_id", "INTEGER"),
    ("quote_text", "TEXT"),
    ("quote_author_id", "INTEGER"),
    ("forward_author_id", "INTEGER"),
    ("message_state", "TEXT"),
    ("state_evidence", "TEXT"),
    ("current_revision", "INTEGER"),
)
# Вхождения сообщений (namespace + stable local record id, НЕ Telegram ID).
_MESSAGE_SOURCE_RECORDS_DDL = (
    "CREATE TABLE IF NOT EXISTS message_source_records ("
    "source_record_id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "message_id INTEGER NOT NULL, "
    "namespace TEXT NOT NULL, "
    "local_record_id TEXT, "
    "tg_message_id INTEGER, "
    "chat_id INTEGER NOT NULL, "
    "source_kind TEXT NOT NULL, "
    "observed_at INTEGER NOT NULL, "
    "UNIQUE (namespace, local_record_id))"
)
# Версии сообщений (редакция/исчезновение по свидетельству).
_MESSAGE_REVISIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS message_revisions ("
    "revision_id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "message_id INTEGER NOT NULL, "
    "chat_id INTEGER NOT NULL, "
    "tg_message_id INTEGER, "
    "revision_no INTEGER NOT NULL, "
    "revision_kind TEXT NOT NULL, "
    "text TEXT, "
    "caption TEXT, "
    "content_hash TEXT NOT NULL, "
    "evidence_kind TEXT, "
    "editor_user_id INTEGER, "
    "created_at INTEGER NOT NULL, "
    "UNIQUE (message_id, revision_no))"
)
# Явный mapping исторических смен chat_id (только по подтверждённым данным).
_CHAT_ID_MIGRATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS chat_id_migrations ("
    "old_chat_id INTEGER NOT NULL, "
    "new_chat_id INTEGER NOT NULL, "
    "evidence TEXT NOT NULL, "
    "observed_at INTEGER NOT NULL, "
    "PRIMARY KEY (old_chat_id, new_chat_id))"
)
_MESSAGE_IDENTITY_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_message_source_records_message "
    "ON message_source_records(message_id)",
    "CREATE INDEX IF NOT EXISTS idx_message_source_records_chat_tg "
    "ON message_source_records(chat_id, tg_message_id)",
    "CREATE INDEX IF NOT EXISTS idx_message_revisions_message "
    "ON message_revisions(message_id, revision_no)",
)
# Индексы `smart_messages` по каноническому lookup/окну дат (EXPLAIN сверен:
# lookup `chat_id+tg_message_id` и `chat_id+sent_at`).
_SMART_MESSAGES_IDENTITY_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_smart_messages_chat_tg "
    "ON smart_messages(chat_id, tg_message_id)",
    "CREATE INDEX IF NOT EXISTS idx_smart_messages_chat_sent "
    "ON smart_messages(chat_id, sent_at)",
)
# Partial UNIQUE — усиливает каноничность live-строк; создаётся ТОЛЬКО при
# прохождении duplicate pre-check (иначе legacy-дубли сломали бы миграцию).
_SMART_MESSAGES_LIVE_UNIQUE_DDL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_smart_messages_chat_tg_live_unique "
    "ON smart_messages(chat_id, tg_message_id) "
    "WHERE tg_message_id IS NOT NULL AND import_key IS NULL"
)
# Backfill bounded/resumable: guard `sent_at_source IS NULL`, батчами.
_MESSAGE_IDENTITY_BACKFILL_BATCH = 1000
_LEGACY_IMPORT_NAMESPACE = "legacy_import_v1"

# ── Раунд 10.27 (MCA Wave 1, `mca-04a-provenance-contract`, ADR-1027-6 D1/D10) ─
# v17 — типизированные ссылки на источники (`mca_source_refs`), связь
# «объект ↔ источник» (`mca_evidence_links`), статусы происхождения
# (`mca_provenance_status`) + 6 nullable-колонок `graph_facts`. Всё АДДИТИВНО
# (`CREATE TABLE/INDEX IF NOT EXISTS` + `ALTER ADD COLUMN` под guard); старые
# таблицы/ID/FTS/`origin` CHECK не переименовываются и не удаляются (mca-14
# D3). Новые nullable-колонки = честный unknown. PG — no-op (рамка §1.2.2).
# Backfill — ТОЛЬКО прямые ссылки (без семантического поиска: иначе ложный
# `original` — A09/D6).
_SCHEMA_VERSION_PROVENANCE = 17
_PROVENANCE_BACKFILL_BATCH = 500

_PROVENANCE_SOURCE_REFS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_source_refs ("
    "source_ref_id    INTEGER PRIMARY KEY AUTOINCREMENT, "
    "store            TEXT NOT NULL, "
    "entity_type      TEXT NOT NULL, "
    "entity_id        TEXT NOT NULL, "
    "chat_id          INTEGER, "
    "revision         TEXT, "
    "tg_message_id    INTEGER, "
    "dataset_id       TEXT, "
    "source_record_id TEXT, "
    "resolution       TEXT, "
    "created_at       INTEGER NOT NULL)"
)
_PROVENANCE_SOURCE_REFS_INDEX_DDL = (
    # Дедуп типизированного адреса в (store, entity_type) пространстве.
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_source_refs_dedup "
    "ON mca_source_refs(store, entity_type, entity_id, "
    "COALESCE(chat_id, -1), COALESCE(revision, ''))",
    # Резолв/листинг по чату и типу (subject-scope/диагностика).
    "CREATE INDEX IF NOT EXISTS idx_mca_source_refs_chat_type "
    "ON mca_source_refs(chat_id, entity_type)",
)
_PROVENANCE_EVIDENCE_LINKS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_evidence_links ("
    "link_id           INTEGER PRIMARY KEY AUTOINCREMENT, "
    "subject_ref_id    INTEGER NOT NULL, "
    "source_ref_id     INTEGER NOT NULL, "
    "link_type         TEXT NOT NULL, "
    "method            TEXT NOT NULL, "
    "verification      TEXT NOT NULL, "
    "independence      TEXT NOT NULL, "
    "claim_key         TEXT, "
    "extractor_version TEXT, "
    "basis             TEXT, "
    "checks_json       TEXT, "
    "established_at    INTEGER NOT NULL, "
    "created_at        INTEGER NOT NULL)"
)
_PROVENANCE_EVIDENCE_LINKS_INDEX_DDL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_evidence_links_dedup "
    "ON mca_evidence_links(subject_ref_id, source_ref_id, link_type, "
    "COALESCE(claim_key, ''))",
    # Сбор evidence по объекту (A09/A88: «из чего получено»).
    "CREATE INDEX IF NOT EXISTS idx_mca_evidence_links_subject "
    "ON mca_evidence_links(subject_ref_id, link_type)",
    # «Что выведено из источника» (обратный запрос).
    "CREATE INDEX IF NOT EXISTS idx_mca_evidence_links_source "
    "ON mca_evidence_links(source_ref_id)",
)
_PROVENANCE_STATUS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_provenance_status ("
    "object_ref_id     INTEGER PRIMARY KEY, "
    "origin_status     TEXT NOT NULL, "
    "conflict_status   TEXT NOT NULL, "
    "freshness_status  TEXT NOT NULL, "
    "coverage_status   TEXT NOT NULL, "
    "coverage_covered  INTEGER, "
    "coverage_total    INTEGER, "
    "extractor_version TEXT, "
    "updated_at        INTEGER NOT NULL)"
)
# 6 nullable-колонок `graph_facts` (порядок = порядок DDL spec §5).
_PROVENANCE_FACT_COLUMNS: tuple[tuple[str, str], ...] = (
    ("subject_ref_id", "INTEGER"),
    ("attribution_method", "TEXT"),
    ("assertion_kind", "TEXT"),
    ("speaker_author_id", "INTEGER"),
    ("extractor_version", "TEXT"),
    ("provenance_channel", "TEXT"),
)
_PROVENANCE_FACT_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_graph_facts_subject_ref "
    "ON graph_facts(subject_ref_id, status)",
)

# ── Раунд 10.27 (MCA Wave 1, `mca-07-retrieval-context`, ADR-1027-7 D4/D12) ──
# v18 — durable-реестр поколений/fingerprint векторных индексов
# (`mca_embedding_index_generations`, +3 индекса) и 5 nullable-колонок
# `embedding_cache` (identity-аудит). Всё АДДИТИВНО (`CREATE ... IF NOT EXISTS`
# + `ALTER ADD COLUMN` под guard); vec-таблицы (`smart_archive`/`graph_facts_vec`)
# НЕ модифицируются (vec0 не поддерживает ALTER; их идентичность обслуживается
# реестром поколений). Старые таблицы/ID/FTS/vec-данные не переименовываются и
# не удаляются (mca-14 D3). Новые nullable-колонки = честный unknown; backfill
# не требуется. PG — no-op (рамка §1.2.3). Бронь: v18 за mca-07 → mca-04b v19+.
_SCHEMA_VERSION_EMBEDDING_IDENTITY = 18

# Статусы поколения индекса (реестр identity).
_EMBEDDING_GENERATION_STATUSES = (
    "active", "building", "superseded", "failed")

_MCA_EMBEDDING_INDEX_GENERATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_embedding_index_generations ("
    "generation_id         INTEGER PRIMARY KEY AUTOINCREMENT, "
    "index_name            TEXT NOT NULL, "
    "generation            INTEGER NOT NULL, "
    "fingerprint           TEXT NOT NULL, "
    "provider              TEXT, "
    "model                 TEXT, "
    "dims                  INTEGER, "
    "preprocessing_version TEXT, "
    "endpoint_fingerprint  TEXT, "
    "namespace             TEXT NOT NULL DEFAULT 'default', "
    "config_revision       TEXT, "
    "status                TEXT NOT NULL, "
    "created_at            INTEGER NOT NULL, "
    "activated_at          INTEGER, "
    "superseded_at         INTEGER)"
)
_MCA_EMBEDDING_INDEX_GENERATIONS_INDEX_DDL = (
    # Монотонность поколений per индекс (основа выбора активного); счётчик
    # общий на индекс → shadow-имена `{index}_g{gen}` глобально однозначны.
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_eig_name_gen "
    "ON mca_embedding_index_generations(index_name, generation)",
    # Ровно одно активное поколение на (namespace, index) — инвариант §8.1
    # (ASAP 6): chat/namespace-scoped ACTIVE. v18 создавал per-index вариант
    # (`idx_mca_eig_active`) — заменяется шагом v34; на свежей БД сразу NS.
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_eig_active_ns "
    "ON mca_embedding_index_generations(namespace, index_name) "
    "WHERE status = 'active'",
    # Ownership-выборки/монотонность per namespace (§8.1).
    "CREATE INDEX IF NOT EXISTS idx_mca_eig_ns_gen "
    "ON mca_embedding_index_generations(namespace, index_name, generation)",
    # Lookup по fingerprint (mismatch/диагностика/аудит-связь).
    "CREATE INDEX IF NOT EXISTS idx_mca_eig_fingerprint "
    "ON mca_embedding_index_generations(fingerprint)",
)
# 5 nullable identity-колонок `embedding_cache` (порядок = порядок DDL spec §5).
_EMBEDDING_CACHE_IDENTITY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("provider", "TEXT"),
    ("model", "TEXT"),
    ("preprocessing_version", "TEXT"),
    ("endpoint_fingerprint", "TEXT"),
    ("identity_fingerprint", "TEXT"),
)

# ── Раунд 10.27 (MCA Wave 0 — остаток, `mca-17a-observability-core`, ADR-1027-8 D2) ─
# v19 — durable run/incident-состояние + correlation/span-колонки поверх
# `task_jobs`/`mca_events`. Механизм `mca-14` (§93): аддитивно/идемпотентно,
# self-guard по `sqlite_master`/`PRAGMA table_info`, `user_version` +1, повторный
# прогон — no-op, PG — no-op. `mca_process_registry` НЕ создаётся (реестр
# code-declared, D1). `event_id` = `mca_events.id`; `start`/`end` = `ts`;
# `heartbeat_at`/`fencing_token`/`generation`/`attempt`/`deadline_at` в
# `task_jobs` НЕ дублируются (v14). Бронь: v19 за `mca-17a` → `mca-04b` v20+.
_SCHEMA_VERSION_OBSERVABILITY = 19

# 5.1.1. `mca_pipeline_runs` — durable run/root-job state.
_MCA_PIPELINE_RUNS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_pipeline_runs ("
    "pipeline_run_id   TEXT PRIMARY KEY, "
    "pipeline_type     TEXT NOT NULL, "
    "pipeline_version  TEXT NOT NULL, "
    "root_job_id       TEXT, "
    "status            TEXT NOT NULL, "
    "reason_code       TEXT, "
    "started_at        INTEGER NOT NULL, "
    "finished_at       INTEGER, "
    "heartbeat_at      INTEGER, "
    "progress_at       INTEGER, "
    "deadline_at       INTEGER, "
    "checkpoint_ref    TEXT, "
    "config_version    TEXT, "
    "created_at        INTEGER NOT NULL, "
    "updated_at        INTEGER NOT NULL)"
)
_MCA_PIPELINE_RUNS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_pipeline_runs_status "
    "ON mca_pipeline_runs (status, started_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_pipeline_runs_type_started "
    "ON mca_pipeline_runs (pipeline_type, started_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_pipeline_runs_root_job "
    "ON mca_pipeline_runs (root_job_id)",
)

# 5.1.2. `mca_incidents` — durable инциденты (acknowledged ≠ resolved).
_MCA_INCIDENTS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_incidents ("
    "incident_id        TEXT PRIMARY KEY, "
    "fingerprint        TEXT NOT NULL, "
    "process_id         TEXT, "
    "pipeline_type      TEXT, "
    "stage              TEXT, "
    "severity           TEXT NOT NULL, "
    "title              TEXT, "
    "first_ts           INTEGER NOT NULL, "
    "last_ts            INTEGER NOT NULL, "
    "repeat_count       INTEGER NOT NULL DEFAULT 1, "
    "jobs_json          TEXT, "
    "chats_json         TEXT, "
    "impact             TEXT, "
    "fallback_used      INTEGER NOT NULL DEFAULT 0, "
    "first_trace_id     TEXT, "
    "last_trace_id      TEXT, "
    "acknowledged_at    INTEGER, "
    "acknowledged_by    INTEGER, "
    "resolved_at        INTEGER, "
    "resolution_evidence TEXT, "
    "job_evidence_json  TEXT, "
    "created_at         INTEGER NOT NULL, "
    "updated_at         INTEGER NOT NULL)"
)
_MCA_INCIDENTS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_incidents_fingerprint "
    "ON mca_incidents (fingerprint, last_ts)",
    "CREATE INDEX IF NOT EXISTS idx_mca_incidents_active "
    "ON mca_incidents (resolved_at, last_ts)",
    "CREATE INDEX IF NOT EXISTS idx_mca_incidents_severity "
    "ON mca_incidents (severity, last_ts)",
)

# 5.1.3. `task_jobs` — correlation/span/progress (8 nullable).
_TASK_JOBS_CORRELATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("pipeline_run_id", "TEXT"),
    ("span_id", "TEXT"),
    ("parent_span_id", "TEXT"),
    ("causation_id", "TEXT"),
    ("attempt_id", "TEXT"),
    ("progress_at", "INTEGER"),
    ("next_retry_at", "INTEGER"),
    ("checkpoint_ref", "TEXT"),
)
_TASK_JOBS_CORRELATION_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_task_jobs_pipeline_run "
    "ON task_jobs (pipeline_run_id)",
    "CREATE INDEX IF NOT EXISTS idx_task_jobs_status_heartbeat "
    "ON task_jobs (status, heartbeat_at)",
    "CREATE INDEX IF NOT EXISTS idx_task_jobs_status_next_retry "
    "ON task_jobs (status, next_retry_at)",
)

# 5.1.4. `mca_events` — расширение span-контракта §27.3 (15 nullable).
_MCA_EVENTS_SPAN_COLUMNS: tuple[tuple[str, str], ...] = (
    ("pipeline_run_id", "TEXT"),
    ("pipeline_type", "TEXT"),
    ("pipeline_version", "TEXT"),
    ("span_id", "TEXT"),
    ("parent_span_id", "TEXT"),
    ("linked_span_ids", "TEXT"),
    ("job_id", "TEXT"),
    ("attempt_id", "TEXT"),
    ("causation_id", "TEXT"),
    ("event_sequence", "INTEGER"),
    ("status", "TEXT"),
    ("heartbeat_at", "INTEGER"),
    ("progress_at", "INTEGER"),
    ("deadline_at", "INTEGER"),
    ("checkpoint_ref", "TEXT"),
)
_MCA_EVENTS_SPAN_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_events_pipeline_run "
    "ON mca_events (pipeline_run_id, event_sequence)",
    "CREATE INDEX IF NOT EXISTS idx_mca_events_span "
    "ON mca_events (span_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_events_status "
    "ON mca_events (status)",
)

# ── Раунд 10.27 (MCA Wave 2, `mca-04b-dossier-rebuild`, ADR-1027-9 D8/D13) ──
# v20 — staging/generation исправления досье (§8.3.4): регистр поколений +
# staging-элементы + nullable-тег `graph_facts.dossier_generation_id`
# (NULL = legacy/честный unknown). Механизм `mca-14` (§93): аддитивно/
# идемпотентно, self-guard по `sqlite_master`/`PRAGMA table_info`,
# `user_version` 19→20, повторный прогон — no-op, PG — no-op (GEN-R4).
# Старые таблицы/ID/FTS/vec/`origin` CHECK сохранены. Бронь: v20 за
# `mca-04b` (рамка §1.2.5); **v21 остаётся свободной** (не объявляется).
# Точный DDL — spec §5.2 (нормативный текст, Builder — по нему).
_SCHEMA_VERSION_DOSSIER_STAGING = 20

_MCA_DOSSIER_GENERATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_dossier_generations ("
    "generation_id            TEXT PRIMARY KEY, "
    "chat_id                  INTEGER NOT NULL, "
    "subject_ref_id           INTEGER NOT NULL, "
    "state                    TEXT NOT NULL, "
    "scope_kind               TEXT, "
    "range_from_ts            INTEGER, "
    "range_to_ts              INTEGER, "
    "snapshot_boundary_ts     INTEGER, "
    "snapshot_boundary_id     INTEGER, "
    "extractor_version        TEXT NOT NULL, "
    "kernel_version           TEXT, "
    "counters_json            TEXT, "
    "staging_ref              TEXT, "
    "supersedes_generation_id TEXT, "
    "backup_ref               TEXT, "
    "created_at               INTEGER NOT NULL, "
    "activated_at             INTEGER, "
    "finished_at              INTEGER)"
)
_MCA_DOSSIER_GENERATIONS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_dossier_gen_subject "
    "ON mca_dossier_generations (chat_id, subject_ref_id, state)",
    # Ровно одна активная версия на (chat, subject) — partial UNIQUE.
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_dossier_gen_active "
    "ON mca_dossier_generations (chat_id, subject_ref_id) "
    "WHERE state = 'active'",
)
_MCA_DOSSIER_STAGING_ITEMS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_dossier_staging_items ("
    "staging_id         INTEGER PRIMARY KEY AUTOINCREMENT, "
    "generation_id      TEXT NOT NULL, "
    "item_kind          TEXT NOT NULL, "
    "subject_ref_id     INTEGER, "
    "source_ref_id      INTEGER, "
    "classification     TEXT, "
    "payload_json       TEXT NOT NULL, "
    "verification       TEXT NOT NULL, "
    "extractor_version  TEXT, "
    "created_at         INTEGER NOT NULL)"
)
_MCA_DOSSIER_STAGING_ITEMS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_dossier_staging_gen "
    "ON mca_dossier_staging_items (generation_id, item_kind)",
)
# Nullable-колонка `graph_facts` (ALTER под guard `PRAGMA table_info`);
# NULL = legacy/unknown (читатели используют активное поколение).
_GRAPH_FACTS_DOSSIER_GENERATION_COLUMN = ("dossier_generation_id", "TEXT")
_GRAPH_FACTS_DOSSIER_GENERATION_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_graph_facts_dossier_gen "
    "ON graph_facts (dossier_generation_id)",
)
# Закрытый набор состояний поколения (spec §4.4/D8).
DOSSIER_GENERATION_STATES = frozenset(
    {"building", "active", "superseded", "failed"})
# Закрытый набор kind staged-элементов (spec §5.2).
DOSSIER_STAGING_ITEM_KINDS = frozenset(
    {"portrait", "person_fact", "meme", "tree"})
# Закрытый набор verification staged-элементов.
DOSSIER_STAGING_VERIFICATIONS = frozenset(
    {"verified", "tentative", "unknown", "rejected"})

# ── Раунд 10.27 (MCA Wave 2, `mca-05-episodes-stories`, ADR-1027-12 D2) ─────
# v21 — Episode/Story-модель (§9.1/§9.2): 7 таблиц + индексы «по реальным
# запросам» (ADR-1027-12 §5). Механизм `mca-14` (§93): аддитивно/
# идемпотентно, self-guard по `sqlite_master`/`PRAGMA table_info`,
# `user_version` 20→21, повторный прогон — no-op, PG — no-op (GEN-R4).
# Старые `lore_stories`/ID/потребители НЕ трогаются. Nullable = честный
# unknown. Override-колонки `mca_stories` — nullable ALTER под guard
# (ручные правки переживают пересборку — A13). `state` истории
# (`open/closed/uncertain`) ≠ статус job (`task_status_ref`) — разные поля.
_SCHEMA_VERSION_EPISODES_STORIES = 21

_MCA_EPISODES_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_episodes ("
    "episode_id          TEXT PRIMARY KEY, "
    "chat_id             INTEGER NOT NULL, "
    "title               TEXT NOT NULL DEFAULT '', "
    "summary             TEXT NOT NULL DEFAULT '', "
    "participants_json   TEXT NOT NULL DEFAULT '[]', "
    "event_start_ts      INTEGER, "
    "event_end_ts        INTEGER, "
    "discovered_at       INTEGER NOT NULL, "
    "updated_at          INTEGER NOT NULL, "
    "claims_json         TEXT NOT NULL DEFAULT '[]', "
    "outcome             TEXT NOT NULL DEFAULT '', "
    "open_questions      TEXT NOT NULL DEFAULT '', "
    "message_keys_json   TEXT NOT NULL DEFAULT '[]', "
    "segment_key         TEXT NOT NULL DEFAULT '', "
    "extraction_version  TEXT NOT NULL DEFAULT '', "
    "mapping_status      TEXT NOT NULL DEFAULT 'unmapped', "
    "recheck_pending     INTEGER NOT NULL DEFAULT 0, "
    "UNIQUE (chat_id, segment_key))"
)
_MCA_STORIES_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_stories ("
    "story_id             TEXT PRIMARY KEY, "
    "chat_id              INTEGER NOT NULL, "
    "title                TEXT NOT NULL DEFAULT '', "
    "summary              TEXT NOT NULL DEFAULT '', "
    "participants_json    TEXT NOT NULL DEFAULT '[]', "
    "event_start_ts       INTEGER, "
    "event_end_ts         INTEGER, "
    "discovered_at        INTEGER NOT NULL, "
    "updated_at           INTEGER NOT NULL, "
    "claims_json          TEXT NOT NULL DEFAULT '[]', "
    "outcome              TEXT NOT NULL DEFAULT '', "
    "open_questions       TEXT NOT NULL DEFAULT '', "
    "state                TEXT NOT NULL DEFAULT 'open', "
    "verification         TEXT NOT NULL DEFAULT 'unknown', "
    "excluded_from_retrieval INTEGER NOT NULL DEFAULT 0, "
    "active_version_id    TEXT, "
    "expected_version     INTEGER NOT NULL DEFAULT 1, "
    "extractor_version    TEXT NOT NULL DEFAULT '', "
    "task_status_ref      TEXT, "
    "override_title       TEXT, "
    "override_summary     TEXT, "
    "override_outcome     TEXT, "
    "override_state       TEXT, "
    "override_open_questions TEXT)"
)
_MCA_STORY_VERSIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_story_versions ("
    "version_id          TEXT PRIMARY KEY, "
    "story_id            TEXT NOT NULL, "
    "version_no          INTEGER NOT NULL, "
    "payload_json        TEXT NOT NULL, "
    "created_at          INTEGER NOT NULL, "
    "created_by          TEXT NOT NULL DEFAULT 'pipeline', "
    "extractor_version   TEXT, "
    "UNIQUE (story_id, version_no))"
)
_MCA_STORY_EPISODE_LINKS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_story_episode_links ("
    "story_id            TEXT NOT NULL, "
    "episode_id          TEXT NOT NULL, "
    "order_no            INTEGER NOT NULL DEFAULT 0, "
    "PRIMARY KEY (story_id, episode_id))"
)
_MCA_STORY_CONTINUATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_story_continuations ("
    "continuation_id     INTEGER PRIMARY KEY AUTOINCREMENT, "
    "from_episode_id     TEXT NOT NULL, "
    "to_episode_id       TEXT NOT NULL, "
    "confirmation_json   TEXT, "
    "status              TEXT NOT NULL DEFAULT 'candidate', "
    "created_at          INTEGER NOT NULL, "
    "UNIQUE (from_episode_id, to_episode_id))"
)
_MCA_STORY_REDIRECTS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_story_redirects ("
    "old_kind            TEXT NOT NULL, "
    "old_id              TEXT NOT NULL, "
    "new_kind            TEXT NOT NULL, "
    "new_id              TEXT NOT NULL, "
    "created_at          INTEGER NOT NULL, "
    "PRIMARY KEY (old_kind, old_id))"
)
_MCA_STORY_LEGACY_LINKS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_story_legacy_links ("
    "lore_story_id       INTEGER PRIMARY KEY, "
    "story_id            TEXT, "
    "mapping_status      TEXT NOT NULL DEFAULT 'unmapped', "
    "updated_at          INTEGER NOT NULL DEFAULT 0)"
)
# Индексы v21 — по фактическим запросам репозитория (ADR-1027-12 §5):
#   * chat-scope списки эпизодов/историй (фасад/канал mca-07, витрина mca-12);
#   * state-фильтр историй;
#   * реверс-lookup «эпизод → история» и «история → legacy-запись»;
#   * redirect — PK (old_kind, old_id) покрывает резолв.
_MCA_EPISODES_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_episodes_chat_updated "
    "ON mca_episodes (chat_id, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_stories_chat_updated "
    "ON mca_stories (chat_id, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_stories_chat_state "
    "ON mca_stories (chat_id, state)",
    "CREATE INDEX IF NOT EXISTS idx_mca_story_episode_links_episode "
    "ON mca_story_episode_links (episode_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_story_continuations_to "
    "ON mca_story_continuations (to_episode_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_story_legacy_links_story "
    "ON mca_story_legacy_links (story_id)",
)
# Override-колонки `mca_stories` — nullable ALTER под guard (A13: ручные
# правки переживают пересборку; NULL = override нет, автоматика не трогает).
_MCA_STORIES_OVERRIDE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("override_title", "TEXT"),
    ("override_summary", "TEXT"),
    ("override_outcome", "TEXT"),
    ("override_state", "TEXT"),
    ("override_open_questions", "TEXT"),
)
# Закрытые наборы mca-05 (ADR-1027-12 D3/D8).
EPISODE_STORY_STATES = frozenset({"open", "closed", "uncertain"})
EPISODE_MAPPING_STATUSES = frozenset({"mapped", "legacy", "unmapped"})
EPISODE_CONTINUATION_STATUSES = frozenset(
    {"candidate", "confirmed", "rejected"})
# «Исход неизвестен» — честный маркер (§9.1; финал не выдумывается).
# Значение — единый источник из канона промптов (re-export).
from services.mca_episode_prompts import (  # noqa: E402
    EPISODE_UNKNOWN_OUTCOME,
)

# ── Раунд 10.27 (MCA-22 FINAL INTEGRATION, spec §4.1 / ADR-1028-6 D2/D10) ──
# Durable Own Output Ledger — ЕДИНСТВЕННАЯ DDL-дельта фичи: v22 `mca_bot_outputs`
# (+3 индекса). Аддитивно/идемпотентно (self-guard `sqlite_master`), PG — no-op
# (memory-контур SQLite-only; `pg_db.py` вне diff). §31-обоснование: reuse
# `smart_messages` загрязнял бы human-only corpus (FTS/окно/L1/L2/persona/
# GraphRAG), reuse `bot_replies` ломал бы контракт TTL-кеша 63.1. Append-only:
# правка собственного сообщения → новая revision-строка (не UPDATE).
_SCHEMA_VERSION_BOT_OUTPUTS = 22

BOT_OUTPUT_KINDS = frozenset({
    "direct_reply", "autonomous_reply", "rich_message", "media_caption",
    # ASAP 8 (F6, §13.3): инициативная доставка — отдельный честный kind
    # (direct_output_kind(TRIGGER_INITIATIVE)); раньше молча коэрсился в
    # `other`, и funnel `sent` в Status был неизмерим.
    "initiative_reply", "other",
    # MEME-PIPELINE-REFactor-01 / INIT-COORD: инициативный мем. Без своего
    # kind вывод мема молча коэрсился в `other`, и существующие антифлуд/
    # cooldown-хелперы (`_last_bot_output_age`) не видели картинку — текстовая
    # инициатива могла ответить сразу после мема. DDL не меняется: колонка
    # `output_kind` та же, расширяется только закрытый набор значений.
    "meme_initiative",
    # SELF-DIAG-01 corrective (13.11.2026, owner §4): доставленный отчёт
    # чекапа — структурный kind, по которому L1 получает полноценное
    # сообщение разговора (не лексический разбор текста).
    "checkup_report",
})
BOT_OUTPUT_DELIVERY_STATUSES = frozenset({"delivered", "failed", "unknown"})

_MCA_BOT_OUTPUTS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_bot_outputs ("
    "output_id        INTEGER PRIMARY KEY AUTOINCREMENT, "
    "bot_user_id      INTEGER, "
    "chat_id          INTEGER NOT NULL, "
    "tg_message_id    INTEGER, "
    "revision_no      INTEGER NOT NULL DEFAULT 1, "
    "sent_at          INTEGER, "
    "parent_message_ref TEXT, "
    "output_kind      TEXT NOT NULL, "
    "content_text     TEXT, "
    "content_ref      TEXT, "
    "content_hash     TEXT, "
    "correlation_id   TEXT, "
    "source_feature   TEXT, "
    "delivery_status  TEXT NOT NULL DEFAULT 'delivered', "
    "created_at       INTEGER NOT NULL)"
)
_MCA_BOT_OUTPUTS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_bot_outputs_chat_tg "
    "ON mca_bot_outputs (chat_id, tg_message_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_bot_outputs_hash "
    "ON mca_bot_outputs (content_hash)",
    "CREATE INDEX IF NOT EXISTS idx_mca_bot_outputs_corr "
    "ON mca_bot_outputs (correlation_id)",
)

# ── ASAP-4 волна A (spec §1/§7, ADR-1028-7 D1; 02.10.2026) ──────────────────
# v23 — Embedding Control Plane: runtime-состояние quota-групп (`embedding_
# quota_state`) + 3 аддитивные nullable-колонки реестра поколений v18
# (pause_reason / next_allowed_at / attempts_total — AM-1: 429 → paused_
# rate_limit, НЕ terminal failed; checkpoint/progress/attempt history).
# Аддитивно: CREATE TABLE IF NOT EXISTS + ALTER ADD COLUMN под guard
# `PRAGMA table_info`; НИ ОДНОГО UPDATE существующих строк; повторный
# прогон — no-op; PG — no-op (спека §7: credential-метаданные — конфиг).
# Обратимость: DROP embedding_quota_state безопасен; новые колонки
# NULL/default — старый код совместим.
_SCHEMA_VERSION_EMBEDDING_CONTROL_PLANE = 23

# ── ASAP 4.1 волна 2 (эпик asap-4-1-durable-whole-window-summary, spec
# §10.1 + ADR-1028-8 D1): durable per-run snapshot полного окна Саммари.
# Аддитивно (CREATE TABLE IF NOT EXISTS); НИ ОДНОГО UPDATE/DELETE
# существующих строк при миграции; повторный прогон — no-op; PG — no-op
# (Summary живёт в SQLite; cover_style_* PG-таблицы не трогаются).
# Обратимость: DROP summary_source_windows безопасен (таблица не читается
# старым кодом). `user_version 23→24`.
_SCHEMA_VERSION_SUMMARY_SOURCE_WINDOW = 24

_SUMMARY_SOURCE_WINDOWS_DDL = (
    "CREATE TABLE IF NOT EXISTS summary_source_windows ("
    "run_id                TEXT PRIMARY KEY, "
    "chat_id               INTEGER NOT NULL, "
    "window_from           INTEGER, "
    "window_to             INTEGER, "
    "source_message_count  INTEGER NOT NULL, "
    "messages_json         TEXT NOT NULL, "
    "created_at            INTEGER NOT NULL)"
)

# ── ASAP 4.1 волна 5 (эпик asap-4-1-durable-whole-window-summary, spec
# §5 E.1/§10.2–§10.3 + ADR-1028-8 D6): durable SummaryRun — dedicated
# additive SQLite-таблицы `summary_runs` (стабильный run_id PK; state
# machine §20; publication_status/result_ref; pipeline_health) +
# `summary_run_stages` (append-only §50.54). Носитель — НЕ task_jobs
# payload (L-EXTRA-6 не наследуется) и НЕ перегрузка mca_pipeline_runs
# (тот остаётся root-lifecycle/heartbeat mca-17a). Аддитивно
# (CREATE TABLE IF NOT EXISTS); НИ ОДНОГО UPDATE/DELETE существующих
# строк ПРИ МИГРАЦИИ (checkpoint-UPDATE самих run-строк — runtime
# семантика store'а, не миграции); повторный прогон — no-op; PG — no-op.
# Обратимость: DROP обеих таблиц безопасен (не читаются старым кодом).
# `user_version` остаётся 24 (spec §10: v24 = 3 таблицы всего).

_SUMMARY_RUNS_DDL = (
    "CREATE TABLE IF NOT EXISTS summary_runs ("
    "run_id                    TEXT PRIMARY KEY, "
    "chat_id                   INTEGER NOT NULL, "
    "state                     TEXT NOT NULL DEFAULT 'CREATED', "
    "manual                    INTEGER NOT NULL DEFAULT 0, "
    "window_from               INTEGER, "
    "window_to                 INTEGER, "
    "source_ref                TEXT, "
    "publication_status        TEXT, "
    "publication_result_ref    TEXT, "
    "pipeline_health           TEXT, "
    "created_at                INTEGER NOT NULL, "
    "updated_at                INTEGER NOT NULL)"
)

_SUMMARY_RUNS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_summary_runs_state "
    "ON summary_runs (state)",
    "CREATE INDEX IF NOT EXISTS idx_summary_runs_chat "
    "ON summary_runs (chat_id, created_at)",
)

_SUMMARY_RUN_STAGES_DDL = (
    "CREATE TABLE IF NOT EXISTS summary_run_stages ("
    "id                 INTEGER PRIMARY KEY AUTOINCREMENT, "
    "run_id             TEXT NOT NULL, "
    "stage              TEXT NOT NULL, "
    "status             TEXT NOT NULL, "
    "started_at         INTEGER NOT NULL, "
    "last_activity_at   INTEGER, "
    "finished_at        INTEGER, "
    "attempt            INTEGER NOT NULL DEFAULT 0, "
    "provider           TEXT, "
    "model              TEXT, "
    "result_ref         TEXT, "
    "reason_code        TEXT)"
)

_SUMMARY_RUN_STAGES_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_summary_run_stages_run "
    "ON summary_run_stages (run_id, id)",
)

# ── mca-06 T-4727 (spec §7.2/§11.2, ADR-1028-9 D5): durable отчёт прогона
# сна. Δ DDL = v25 — ровно 2 nullable-колонки `mca_pipeline_runs`
# (`chat_id` — пер-чат прогоны сна, NULL = глобальный; `report_json` —
# bounded R17-safe отчёт §7.2) + 1 индекс под реальные запросы витрины.
# Аддитивно/идемпотентно через реестр `mca-14` (guard `PRAGMA table_info`),
# повторный прогон — no-op, PG — no-op (GEN-R4). Обратимость: колонки
# nullable, старый код их не читает; индекс DROP безопасен. НЕ
# `task_jobs.payload` (урок L-EXTRA-6); второй run-store не создаётся.
_SCHEMA_VERSION_DREAM_RUNS = 25

_MCA_PIPELINE_RUNS_DREAM_COLUMNS: tuple[tuple[str, str], ...] = (
    ("chat_id", "INTEGER"),
    ("report_json", "TEXT"),
)
_MCA_PIPELINE_RUNS_CHAT_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_pipeline_runs_chat "
    "ON mca_pipeline_runs (pipeline_type, chat_id, started_at)",
)

# ── mca-08 T-4903 (spec §5.1, ADR-1028-11 D3; санкция §9.1): v26 — scoped-
# просьбы по стилю/темам (участник/чат/тема). Ровно ОДНА аддитивная таблица
# `mca_style_requests` + 2 индекса. Хранится только канонический ключ
# `directive` (серверный текст); свободный текст пользователя не сохраняется
# (topic_key — нормализованная метка-условие темы). Аддитивно/идемпотентно
# (`CREATE ... IF NOT EXISTS`), повтор — no-op, PG — no-op (GEN-R4); старый
# код таблицу не читает (rollback-safe). Backfill не требуется.
_SCHEMA_VERSION_STYLE_REQUESTS = 26

_STYLE_REQUESTS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_style_requests ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "chat_id INTEGER NOT NULL, "
    "scope TEXT NOT NULL CHECK (scope IN ('participant','chat','topic')), "
    "participant_id INTEGER, "
    "topic_key TEXT, "
    "facet TEXT NOT NULL, "
    "directive TEXT NOT NULL, "
    "set_by INTEGER NOT NULL, "
    "source TEXT NOT NULL CHECK (source IN ('command','message')), "
    "source_message_id INTEGER, "
    "created_at REAL NOT NULL, "
    "expires_at REAL, "
    "revoked_at REAL, "
    "superseded_by INTEGER, "
    "CHECK ((scope='participant' AND participant_id IS NOT NULL "
    "AND topic_key IS NULL) "
    "OR (scope='chat' AND participant_id IS NULL AND topic_key IS NULL) "
    "OR (scope='topic' AND participant_id IS NULL AND topic_key IS NOT NULL)))"
)

_STYLE_REQUESTS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_style_requests_active "
    "ON mca_style_requests(chat_id, scope, revoked_at, expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_style_requests_participant "
    "ON mca_style_requests(chat_id, participant_id, revoked_at)",
)

# ── mca-10a T-4968 (ADR-1028-14 D2, санкция §13.1): v27 — durable-запас
# RandomSource: 4 аддитивные таблицы + 3 индекса (точные имена/колонки —
# spec §3). Аддитивно/идемпотентно (`CREATE ... IF NOT EXISTS` под
# self-guard `sqlite_master`), повтор — no-op, PG — no-op (GEN-R4); старый
# код таблицы не читает (rollback-safe), backfill не требуется. Файловый
# store отклонён (второй write-механизм) — запись только через mca-01.
_SCHEMA_VERSION_RANDOM_SOURCE = 27

_RANDOM_BATCHES_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_random_batches ("
    "batch_id TEXT PRIMARY KEY, "
    "provider TEXT NOT NULL, "
    "data_type TEXT NOT NULL, "
    "length INTEGER NOT NULL, "
    "values_json TEXT NOT NULL, "
    "reserved_upto INTEGER NOT NULL DEFAULT 0, "
    "consumed_upto INTEGER NOT NULL DEFAULT 0, "
    "source TEXT NOT NULL DEFAULT 'quantum', "
    "created_at INTEGER NOT NULL)"
)
_RANDOM_BATCHES_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_random_batches_created "
    "ON mca_random_batches(created_at)",
)
_RANDOM_DRAWS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_random_draws ("
    "draw_id TEXT PRIMARY KEY, "
    "created_at INTEGER NOT NULL, "
    "chat_id INTEGER, "
    "purpose TEXT, "
    "source TEXT, "
    "provider TEXT, "
    "batch_id TEXT, "
    "value REAL, "
    "candidates_json TEXT, "
    "pool_size INTEGER, "
    "probability REAL, "
    "policy_version TEXT, "
    "selected_id TEXT, "
    "fallback_reason TEXT, "
    "config_version TEXT)"
)
_RANDOM_DRAWS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_random_draws_created "
    "ON mca_random_draws(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_random_draws_chat "
    "ON mca_random_draws(chat_id, created_at)",
)
_RANDOM_QUOTA_STATE_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_random_quota_state ("
    "account_key TEXT PRIMARY KEY, "
    "period TEXT NOT NULL, "
    "success INTEGER NOT NULL DEFAULT 0, "
    "failed INTEGER NOT NULL DEFAULT 0, "
    "unknown INTEGER NOT NULL DEFAULT 0, "
    "manual_checks INTEGER NOT NULL DEFAULT 0, "
    "last_success_at INTEGER, "
    "last_failure_at INTEGER, "
    "last_reason TEXT, "
    "updated_at INTEGER)"
)
_RANDOM_STATE_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_random_state ("
    "scope TEXT PRIMARY KEY, "
    "key_fingerprint TEXT, "
    "activation_batch_id TEXT, "
    "activated_at INTEGER, "
    "last_fallback_reason TEXT, "
    "last_fallback_at INTEGER, "
    "updated_at INTEGER NOT NULL)"
)

# ── mca-16 T-4991 (ADR-1028-15 D2/D8, санкция §12.1): v28 — банк опыта:
# 4 аддитивные таблицы (эпизоды/feedback/уроки/применения) + 9 индексов
# (точные колонки — spec §2/§3/§6). Аддитивно/идемпотентно
# (`CREATE ... IF NOT EXISTS` под self-guard `sqlite_master`), повтор — no-op,
# PG — no-op (GEN-R4); старый код таблицы не читает (rollback-safe), backfill
# не требуется (пустые таблицы = честный unknown). R17: только ID/коды/числа/
# enum/ссылки — сырой текст/секреты/CoT не хранятся.
_SCHEMA_VERSION_EXPERIENCE = 28

_EXPERIENCE_EPISODES_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_experience_episodes ("
    "episode_id TEXT PRIMARY KEY, "
    "idempotency_key TEXT NOT NULL, "
    "created_at INTEGER NOT NULL, "
    "updated_at INTEGER NOT NULL, "
    "scope TEXT NOT NULL CHECK (scope IN "
    "('global','chat','user_in_chat','task')), "
    "chat_id INTEGER, "
    "user_id INTEGER, "
    "task_type TEXT, "
    "operation_id TEXT, "
    "trace_id TEXT, "
    "source_ref_json TEXT, "
    "decision_json TEXT, "
    "tool_ids_json TEXT, "
    "metric_ids_json TEXT, "
    "lesson_ids_json TEXT, "
    "output_ref TEXT, "
    "outcome_kind TEXT NOT NULL CHECK (outcome_kind IN "
    "('success','failure','unknown')), "
    "outcome_source TEXT NOT NULL CHECK (outcome_source IN "
    "('technical','explicit','social','llm_hypothesis')), "
    "outcome_reliability TEXT NOT NULL CHECK (outcome_reliability IN "
    "('verified','weak','hypothesis')), "
    "feedback_ids_json TEXT, "
    "model_version TEXT, "
    "tool_schema_hash TEXT, "
    "config_version TEXT)"
)
_EXPERIENCE_EPISODES_INDEX_DDL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_experience_episodes_idem "
    "ON mca_experience_episodes(idempotency_key)",
    "CREATE INDEX IF NOT EXISTS idx_mca_experience_episodes_chat_created "
    "ON mca_experience_episodes(chat_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_experience_episodes_scope_task "
    "ON mca_experience_episodes(scope, task_type)",
)
_EXPERIENCE_FEEDBACK_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_experience_feedback ("
    "feedback_id TEXT PRIMARY KEY, "
    "dedup_key TEXT NOT NULL, "
    "source_kind TEXT NOT NULL CHECK (source_kind IN "
    "('owner_correction','participant_correction','social_reaction',"
    "'llm_hypothesis','technical')), "
    "reliability TEXT NOT NULL CHECK (reliability IN "
    "('verified','weak','hypothesis')), "
    "authority TEXT NOT NULL CHECK (authority IN "
    "('owner','participant','system')), "
    "status TEXT NOT NULL CHECK (status IN "
    "('active','cancelled','corrected')), "
    "supersedes_id TEXT, "
    "chat_id INTEGER, "
    "trace_id TEXT, "
    "operation_id TEXT, "
    "episode_id TEXT, "
    "signal_json TEXT, "
    "ts INTEGER NOT NULL)"
)
_EXPERIENCE_FEEDBACK_INDEX_DDL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_experience_feedback_dedup "
    "ON mca_experience_feedback(dedup_key)",
    "CREATE INDEX IF NOT EXISTS idx_mca_experience_feedback_chat_created "
    "ON mca_experience_feedback(chat_id, ts)",
)
_LESSONS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_lessons ("
    "lesson_id TEXT NOT NULL, "
    "version INTEGER NOT NULL, "
    "type TEXT NOT NULL CHECK (type IN "
    "('tool_usage','retrieval','context','social_preference',"
    "'failure_pattern')), "
    "scope TEXT NOT NULL CHECK (scope IN "
    "('global','chat','user_in_chat','task')), "
    "scope_chat_id INTEGER, "
    "scope_user_id INTEGER, "
    "applicability TEXT, "
    "recommendation TEXT NOT NULL, "
    "exceptions TEXT, "
    "status TEXT NOT NULL CHECK (status IN "
    "('candidate','validated','active','suspended','superseded')), "
    "source_ref_id INTEGER, "
    "supersedes_lesson_id TEXT, "
    "supersedes_version INTEGER, "
    "merged_from_json TEXT, "
    "compat_tool_schema_hash TEXT, "
    "compat_model_fingerprint TEXT, "
    "compat_config_version TEXT, "
    "recheck_required INTEGER NOT NULL DEFAULT 0, "
    "historical INTEGER NOT NULL DEFAULT 0, "
    "unverified INTEGER NOT NULL DEFAULT 0, "
    "last_validated_at INTEGER, "
    "counters_success INTEGER NOT NULL DEFAULT 0, "
    "counters_failure INTEGER NOT NULL DEFAULT 0, "
    "counters_unknown INTEGER NOT NULL DEFAULT 0, "
    "applications_count INTEGER NOT NULL DEFAULT 0, "
    "policy_version TEXT, "
    "proposal_version TEXT, "
    "validator_version TEXT, "
    "created_at INTEGER NOT NULL, "
    "updated_at INTEGER NOT NULL, "
    "PRIMARY KEY (lesson_id, version))"
)
_LESSONS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_lessons_status_scope "
    "ON mca_lessons(status, scope, scope_chat_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_lessons_type_status "
    "ON mca_lessons(type, status)",
)
_LESSON_APPLICATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_lesson_applications ("
    "application_id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "dedup_key TEXT NOT NULL, "
    "lesson_id TEXT NOT NULL, "
    "lesson_version INTEGER NOT NULL, "
    "application_ref TEXT, "
    "trace_id TEXT, "
    "chat_id INTEGER, "
    "applied_at INTEGER NOT NULL, "
    "measurement TEXT, "
    "outcome TEXT NOT NULL DEFAULT 'unknown' CHECK (outcome IN "
    "('success','failure','unknown')), "
    "outcome_source TEXT, "
    "reliability TEXT, "
    "outcome_ref TEXT, "
    "linked_at INTEGER)"
)
_LESSON_APPLICATIONS_INDEX_DDL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_lesson_applications_dedup "
    "ON mca_lesson_applications(dedup_key)",
    "CREATE INDEX IF NOT EXISTS idx_mca_lesson_applications_lesson "
    "ON mca_lesson_applications(lesson_id, lesson_version, applied_at)",
)

# ── mca-09 T-5020 (ADR-1028-16 D8, санкция §11.1): v29 — Intent:
# 1 аддитивная таблица `mca_intents` (поля spec §2/D2) + 4 индекса
# (UNIQUE `dedup_key`; `(chat_id,status,next_check_at)`;
# `(status,next_check_at)`; `(chat_id,kind,status)`). Аддитивно/идемпотентно
# (`CREATE ... IF NOT EXISTS` под self-guard `sqlite_master`), повтор — no-op,
# PG — no-op (memory-контур SQLite-only), backfill нет (пустая таблица —
# честный unknown), старый код v29 не читает (cold-совместимо). R17: только
# ID/коды/enum/числа/refs — сырой текст/секреты/CoT не хранятся.
_SCHEMA_VERSION_INTENTS = 29

_INTENTS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_intents ("
    "intent_id TEXT PRIMARY KEY, "
    "chat_id INTEGER NOT NULL, "
    "kind TEXT NOT NULL CHECK (kind IN "
    "('follow_up','answer_extension','topic_interest','open_dispute')), "
    "subject_ids_json TEXT, "
    "topic_refs_json TEXT, "
    "goal TEXT, "
    "reason TEXT, "
    "origin TEXT NOT NULL CHECK (origin IN "
    "('unanswered_question','explicit_request','unfinished_topic',"
    "'search_result')), "
    "source_refs_json TEXT, "
    "created_at INTEGER NOT NULL, "
    "updated_at INTEGER NOT NULL, "
    "not_before INTEGER, "
    "expires_at INTEGER, "
    "activation_condition TEXT CHECK (activation_condition IS NULL OR "
    "activation_condition IN "
    "('time_due','new_reply','topic_resume','event_change','search_completed')), "
    "status TEXT NOT NULL CHECK (status IN "
    "('pending','deferred','fulfilled','abandoned','expired')), "
    "attempts INTEGER NOT NULL DEFAULT 0, "
    "last_evaluated_context_version TEXT, "
    "priority INTEGER NOT NULL DEFAULT 0, "
    "linked_action_id TEXT, "
    "dedup_key TEXT NOT NULL, "
    "merged_into_id TEXT, "
    "archived_at INTEGER, "
    "next_check_at INTEGER)"
)
_INTENTS_INDEX_DDL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_intents_dedup "
    "ON mca_intents(dedup_key)",
    "CREATE INDEX IF NOT EXISTS idx_mca_intents_chat_status_due "
    "ON mca_intents(chat_id, status, next_check_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_intents_status_due "
    "ON mca_intents(status, next_check_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_intents_chat_kind_status "
    "ON mca_intents(chat_id, kind, status)",
)

# ── mca-10b T-5051…T-5056 (ADR-1028-17 D15, санкция spec §13.1): v30 —
# строго аддитивный набор применений случайности: ALTER `mca_episodes`
# (+2 nullable-колонки давности + 1 индекс) + 3 доменные таблицы
# (`mca_associations` / `mca_archive_coverage` / `mca_belief_reviews`) +
# индексы. Аддитивно/идемпотентно (`CREATE … IF NOT EXISTS` под self-guard
# `sqlite_master`, ALTER под guard `PRAGMA table_info`), повтор — no-op,
# PG — no-op (GEN-R4, memory-контур SQLite-only), backfill нет (NULL = честный
# unknown; пустые таблицы старый код не читает — cold-совместимо).
# Контракт ExplorationRequest/Result в DDL НЕ нуждается (журнал — `mca_events`,
# jobs — `task_jobs`, conversation-исходы — `random_metadata` v22; обоснование
# Δ≠0 — spec §13.1: индексированные min/order-by выборки, stale-lookups,
# durable material_refs_hash). R17: только ID/коды/enum/числа/refs.
_SCHEMA_VERSION_RANDOM_USES = 30

# (`имя`, SQL-декларация) — порядок ALTER `mca_episodes`: поиск во сне ≠
# рассказ (`last_retrieved_at` — любой retrieval; `last_used_in_chat_at` —
# только подтверждённая доставка в чат).
_MCA_EPISODES_RANDOM_USES_COLUMNS: tuple[tuple[str, str], ...] = (
    ("last_retrieved_at", "REAL"),
    ("last_used_in_chat_at", "REAL"),
)
_MCA_EPISODES_RANDOM_USES_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_episodes_last_used "
    "ON mca_episodes(last_used_in_chat_at)",
)

_MCA_ASSOCIATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_associations ("
    "association_id     TEXT PRIMARY KEY, "
    "chat_id            INTEGER NOT NULL, "
    "link_type          TEXT NOT NULL CHECK (link_type IN "
    "('analogy','motif','contrast','continuation','insufficient')), "
    "a_event_id         TEXT NOT NULL, "
    "a_version          INTEGER NOT NULL DEFAULT 1, "
    "b_event_id         TEXT NOT NULL, "
    "b_version          INTEGER NOT NULL DEFAULT 1, "
    "status             TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN "
    "('candidate','accepted','rejected','stale')), "
    "basis              TEXT, "
    "job_id             TEXT, "
    "created_at         INTEGER NOT NULL, "
    "updated_at         INTEGER NOT NULL)"
)
# side-ref+версия — точечные stale-lookups при изменении любой стороны (D9).
_MCA_ASSOCIATIONS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_associations_chat_status "
    "ON mca_associations(chat_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_mca_associations_side_a "
    "ON mca_associations(a_event_id, a_version)",
    "CREATE INDEX IF NOT EXISTS idx_mca_associations_side_b "
    "ON mca_associations(b_event_id, b_version)",
)

# Карта покрытия периодов архива (`chat_id`, `period`='YYYY-MM'); PK
# (chat_id, period) покрывает санкционированный idx (chat_id, period) —
# дублирующий индекс не создаётся. «Нет истории» ≠ «не обработано»
# (msgs_total>0/verified_unique=0 — честный непокрытый период).
_MCA_ARCHIVE_COVERAGE_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_archive_coverage ("
    "chat_id            INTEGER NOT NULL, "
    "period             TEXT NOT NULL, "
    "msgs_total         INTEGER NOT NULL DEFAULT 0, "
    "verified_unique    INTEGER NOT NULL DEFAULT 0, "
    "episodes           INTEGER NOT NULL DEFAULT 0, "
    "last_explored_at   INTEGER, "
    "extractor_version  TEXT NOT NULL DEFAULT '', "
    "updated_at         INTEGER NOT NULL, "
    "PRIMARY KEY (chat_id, period))"
)

# Книга отзывов убеждений (D8): durable `material_refs_hash` — защита от
# колебаний (те же материалы → kept, версия не растёт).
_MCA_BELIEF_REVIEWS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_belief_reviews ("
    "review_id          TEXT PRIMARY KEY, "
    "belief_id          TEXT NOT NULL, "
    "chat_id            INTEGER, "
    "reviewed_at        INTEGER NOT NULL, "
    "material_refs_hash TEXT NOT NULL DEFAULT '', "
    "outcome            TEXT NOT NULL CHECK (outcome IN "
    "('kept','narrowed','split','disputed','replaced')), "
    "grounds_json       TEXT, "
    "reason_code        TEXT, "
    "job_id             TEXT)"
)
_MCA_BELIEF_REVIEWS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_belief_reviews_belief_reviewed "
    "ON mca_belief_reviews(belief_id, reviewed_at)",
)

# ── mca-18 T-5075…T-5078 (ADR-1028-18 D1/D4/D5, санкция spec §8.1): v31 —
# строго аддитивный набор SelfModel: 4 доменные таблицы (`mca_self_identity`
# singleton-агент; `mca_trait_observations`; `mca_behavior_rules`;
# `mca_adoption_links`) + 9 nullable-колонок `graph_facts` (контракт
# mca-03/04a РАСШИРЯЕТСЯ, второго контракта памяти нет) + индексы.
# Аддитивно/идемпотентно (`CREATE … IF NOT EXISTS` под self-guard
# `sqlite_master`, ALTER под guard `PRAGMA table_info`), повтор — no-op,
# PG — no-op (GEN-R4; `pg_db.py`: personas/persona_traits/persona_state не
# изменяются), backfill нет (NULL = честный unknown; NULL memory_kind =
# legacy world_fact), старый код v30 не читает (cold-совместимо).
# REUSE: `graph_facts.weight/status/last_confirmed_at/supersedes` (Epic 60),
# provenance v17 (`mca_source_refs`/`mca_evidence_links`/
# `mca_provenance_status` + subject_ref_id/attribution_method/...).
# R17: только ID/коды/enum/числа/refs-JSON; raw_text — дословный артефакт
# наблюдения черты (контракт D5, R17-маскирование на выдаче — sanitize).
_SCHEMA_VERSION_SELF_MODEL = 31

# Субъект self — singleton: стабильный `agent_id` (UUID), переживает смену
# токена/модели; смена Telegram-аккаунта — ЯВНЫЙ rebind (bot_user_id),
# не по похожему имени (§28.2 `:1517`). Сид-строка — в самой миграции
# (ON CONFLICT DO NOTHING → идемпотентно).
_SELF_IDENTITY_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_self_identity ("
    "id          BOOLEAN PRIMARY KEY CHECK (id), "
    "agent_id    TEXT NOT NULL, "
    "bot_user_id INTEGER, "
    "bound_at    INTEGER, "
    "note        TEXT, "
    "updated_at  INTEGER NOT NULL)"
)

# Наблюдение черты (D5): дословный raw_text + нормализат + источники
# (mca-04a SourceRef-id) + статус субъекта (self доказан / ambiguous / other).
_TRAIT_OBSERVATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_trait_observations ("
    "id              INTEGER PRIMARY KEY AUTOINCREMENT, "
    "agent_id        TEXT NOT NULL, "
    "chat_id         INTEGER, "
    "dimension       TEXT, "
    "raw_text        TEXT NOT NULL, "
    "normalized      TEXT, "
    "source_refs     TEXT, "
    "subject_status  TEXT NOT NULL DEFAULT 'ambiguous' CHECK (subject_status IN "
    "('self','ambiguous','other')), "
    "observed_at     INTEGER NOT NULL, "
    "source_chat_id  INTEGER, "
    "legacy_ref      INTEGER, "
    "created_at      INTEGER NOT NULL)"
)
_TRAIT_OBSERVATIONS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_trait_obs_agent_observed "
    "ON mca_trait_observations(agent_id, observed_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_mca_trait_obs_chat_observed "
    "ON mca_trait_observations(chat_id, observed_at DESC)",
)

# Применяемое правило (D5): стадии observed→candidate→active/rejected/
# suspended/superseded; version/event_dedup_hash — анти-самоусиление (A61).
_BEHAVIOR_RULES_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_behavior_rules ("
    "id                       INTEGER PRIMARY KEY AUTOINCREMENT, "
    "agent_id                 TEXT NOT NULL, "
    "dimension                TEXT NOT NULL, "
    "target_value             REAL, "
    "strength                 REAL, "
    "confidence_basis         TEXT, "
    "scope                    TEXT CHECK (scope IS NULL OR scope IN "
    "('global','chat')), "
    "applicability            TEXT, "
    "exclusions               TEXT, "
    "expiry_at                INTEGER, "
    "review_at                INTEGER, "
    "examples                 TEXT, "
    "counterexamples          TEXT, "
    "status                   TEXT NOT NULL DEFAULT 'observed' CHECK (status IN "
    "('observed','candidate','active','rejected','suspended','superseded')), "
    "status_reason            TEXT, "
    "source_observation_ids   TEXT, "
    "version                  INTEGER NOT NULL DEFAULT 1, "
    "event_dedup_hash         TEXT, "
    "updated_at               INTEGER NOT NULL)"
)
_BEHAVIOR_RULES_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_behavior_rules_agent_status_dim "
    "ON mca_behavior_rules(agent_id, status, dimension)",
    "CREATE INDEX IF NOT EXISTS idx_mca_behavior_rules_scope_status "
    "ON mca_behavior_rules(scope, status)",
)

# Принятие собственного мнения (D4): «я предпочитаю X» ОБЯЗАТЕЛЬНО с
# основаниями (basis_refs — mca_source_refs-id) и временем; повтор фразы
# группой сам по себе мнение не создаёт (§28.3 `:1546`).
_MCA_ADOPTION_LINKS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_adoption_links ("
    "id                INTEGER PRIMARY KEY AUTOINCREMENT, "
    "subject_entity_id TEXT NOT NULL DEFAULT 'self', "
    "opinion_ref       TEXT NOT NULL, "
    "basis_refs        TEXT NOT NULL, "
    "adopted_at        INTEGER NOT NULL, "
    "direction         TEXT NOT NULL DEFAULT 'adopted' CHECK (direction IN "
    "('adopted','rejected','reverted')), "
    "UNIQUE (subject_entity_id, opinion_ref))"
)

# (`имя`, SQL-декларация) — порядок ALTER `graph_facts` (спецификация §8.1,
# точный набор): субъект/говорящий (стабильные ID mca-03), перспектива,
# вид памяти (NULL = legacy world_fact), область действия, период действия,
# база уверенности (JSON), ревизия. `status`/`supersedes`/`weight` — REUSE.
_SELF_MODEL_FACT_COLUMNS: tuple[tuple[str, str], ...] = (
    ("subject_entity_id", "TEXT"),
    ("speaker_entity_id", "TEXT"),
    ("perspective", "TEXT CHECK (perspective IS NULL OR perspective IN "
     "('self','other','quoted','third_party','ambiguous'))"),
    ("memory_kind", "TEXT CHECK (memory_kind IS NULL OR memory_kind IN "
     "('world_fact','self_event','self_trait','opinion','belief',"
     "'paradigm','mood','lesson'))"),
    ("scope", "TEXT CHECK (scope IS NULL OR scope IN ('global','chat'))"),
    ("valid_from", "INTEGER"),
    ("valid_to", "INTEGER"),
    ("confidence_basis", "TEXT"),
    ("revision", "INTEGER NOT NULL DEFAULT 1"),
)
_SELF_MODEL_FACT_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_graph_facts_kind_status "
    "ON graph_facts(chat_id, memory_kind, status)",
    "CREATE INDEX IF NOT EXISTS idx_graph_facts_subject_entity "
    "ON graph_facts(subject_entity_id)",
)

# ── mca-19 T-5100…T-5102 (ADR-1028-19 D2/D3/D13, санкция spec §8.1): v32 —
# строго аддитивный набор Vision: Origin-блок `smart_messages` (+10
# nullable-колонок под guard `PRAGMA table_info`; sent_at/ingested_at/
# edited_at/caption/content_hash/current_revision/forward_author_id — REUSE
# v16 mca-03, `_MESSAGE_IDENTITY_COLUMNS`; `forward_source` остаётся
# display-строкой summary) + `mca_media_assets` + `mca_media_analyses`
# (CHECK-статусы + UNIQUE-гранула = ключ idempotent upsert + atomic
# singleflight) + 4 индекса. Аддитивно/идемпотентно (`CREATE … IF NOT
# EXISTS` под self-guard `sqlite_master`, ALTER под guard), повтор — no-op,
# backfill нет (NULL = честный unknown/legacy), старый код v31 не читает
# (cold-совместимо), PG — no-op (GEN-R4; pg_db.py вне diff).
# Обоснование Δ DDL ≠ 0 — ADR D3: без реальных колонок/ограничений
# невозможны CAS/fencing по revision, idempotent upsert и honest legacy
# (JSON-блоб в smart_messages смешал бы raw с производными).
# R17: raw-байты/OCR-текст приватного — НЕ в событиях; в таблицах —
# контент по своему назначению (raw-сообщение/производные), доступ —
# под действующими правами.
_SCHEMA_VERSION_MEDIA_VISION = 32

# Origin-блок §29.1 (`:1622`): тип MessageOrigin + доступные ID оригинала +
# thread/topic + связь альбома. Порядок = порядок DDL spec D1.
_SMART_MESSAGES_ORIGIN_COLUMNS: tuple[tuple[str, str], ...] = (
    ("sender_chat_id", "INTEGER"),
    ("origin_type", "TEXT CHECK (origin_type IS NULL OR origin_type IN "
     "('user','hidden_user','chat','channel'))"),
    ("origin_sent_at", "INTEGER"),
    ("origin_sender_user_id", "INTEGER"),
    ("origin_chat_id", "INTEGER"),
    ("origin_message_id", "INTEGER"),
    ("origin_display_name", "TEXT"),
    ("origin_author_signature", "TEXT"),
    ("thread_id", "INTEGER"),
    ("media_group_id", "TEXT"),
)

# MediaAsset (T-5101): канонический реестр полученных изображений.
# Идентичность — (chat_id, tg_message_id, file_unique_id, size_variant);
# asset_id — стабильный хеш этой четвёрки (детерминированный, см.
# `make_asset_id`). content_hash — после безопасной загрузки (NULL до).
_MCA_MEDIA_ASSETS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_media_assets ("
    "asset_id        TEXT PRIMARY KEY, "
    "message_key     TEXT, "
    "chat_id         INTEGER, "
    "tg_message_id   INTEGER, "
    "asset_kind      TEXT, "
    "file_id         TEXT, "
    "file_unique_id  TEXT, "
    "size_variant    TEXT, "
    "content_hash    TEXT, "
    "mime            TEXT, "
    "byte_size       INTEGER, "
    "width           INTEGER, "
    "height          INTEGER, "
    "media_group_id  TEXT, "
    "revision        INTEGER NOT NULL DEFAULT 1, "
    "created_at      INTEGER, "
    "updated_at      INTEGER)"
)
_MCA_MEDIA_ASSETS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_media_assets_chat_tg "
    "ON mca_media_assets(chat_id, tg_message_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_media_assets_file_unique "
    "ON mca_media_assets(file_unique_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_media_assets_content_hash "
    "ON mca_media_assets(content_hash)",
)

# MediaAnalysis (T-5101): производные разборы asset'а. Статусы различимы
# (`no_text` ≠ `unreadable` ≠ `unsupported` ≠ `unavailable` ≠ `failed`;
# no_text — валидный исход «текста нет», не ошибка). self_reported_confidence
# — имя фиксирует: self-reported VLM ≠ измеренная точность. UNIQUE-гранула —
# ключ идемпотентного upsert + atomic singleflight (D2/CA-19-9).
_MCA_MEDIA_ANALYSES_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_media_analyses ("
    "id                        INTEGER PRIMARY KEY AUTOINCREMENT, "
    "asset_id                  TEXT, "
    "access_scope              TEXT, "
    "analysis_schema_version   INTEGER, "
    "analyzer_provider         TEXT, "
    "analyzer_model            TEXT, "
    "analyzer_config_revision  TEXT, "
    "prompt_version            TEXT, "
    "quality_profile           TEXT, "
    "status                    TEXT NOT NULL DEFAULT 'pending' CHECK (status IN "
    "('pending','running','ready','no_text','unreadable','unsupported',"
    "'unavailable','failed')), "
    "revision                  INTEGER NOT NULL DEFAULT 1, "
    "ocr_blocks                TEXT, "
    "visual_description        TEXT, "
    "uncertainty               TEXT, "
    "source_coordinates        TEXT, "
    "quality_flags             TEXT, "
    "error_reason              TEXT, "
    "self_reported_confidence  TEXT, "
    "config_revision           TEXT, "
    "started_at                INTEGER, "
    "completed_at              INTEGER, "
    "created_at                INTEGER, "
    "updated_at                INTEGER, "
    "UNIQUE (asset_id, access_scope, analysis_schema_version, "
    "analyzer_config_revision, quality_profile, revision))"
)
_MCA_MEDIA_ANALYSES_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_media_analyses_scope_status "
    "ON mca_media_analyses(access_scope, status)",
)

# ── mca-20 T-5132+ (ADR-1028-20 D3/D13, санкция spec §7.1): v33 — строго
# аддитивный набор Temporal Factcheck: `mca_factcheck_runs` (durable
# run-запись: envelope-метаданные + TemporalVerdict + stage_trace; CHECK-enum
# на factual_verdict/temporal_status/source_type = честные статусы, TH-11) +
# `mca_factcheck_evidence` (evidence-контракт D9: URL/support/published_at +
# происхождение/retrieved_at/отношение к части) + 3 индекса (scope- и
# chat-выборки для виджета «Аналитики», D14). Аддитивно/идемпотентно
# (`CREATE … IF NOT EXISTS` под self-guard `sqlite_master`), повтор — no-op,
# backfill нет (таблицы новые, legacy-строк нет), старый код v32 не читает
# (cold-совместимо), PG — no-op (GEN-R4; pg_db.py вне diff).
# Обоснование Δ DDL ≠ 0 — ADR D3: виджет/trace обязаны работать на реальных
# запусках (A73) — durable run+evidence с периодами, честным provenance и
# scope-выборкой; события mca-13 не годятся (payload-раздувание + R17-риск +
# нет выборки по scope), JSON-блоб лишил бы детали прав и выборку.
# R17: claim-текст/evidence-support — durable-записи под access_scope (своё
# назначение — аналитика под действующими правами); в СОБЫТИЯ контент не
# попадает (только id/коды/стадии/числа).
_SCHEMA_VERSION_FACTCHECK_TEMPORAL = 33

# ── Раунд 10.27 (ASAP 6 §8, `mca-14` реестр): v34 — ownership поколений ─────
# `mca_embedding_index_generations` получает `namespace` (NOT NULL DEFAULT
# 'default': существующие строки = namespace default — обратная совместимость,
# retrieval-инварианты не ломаются) и `config_revision` (13G.1: stale-worker
# guard при смене конфига во время rebuild). Инвариант §8.1 «(namespace,
# index) → ровно одна ACTIVE» — partial UNIQUE-индекс с per-index
# (`idx_mca_eig_active`) заменяется на per-namespace+index
# (`idx_mca_eig_active_ns`); замена КОНТРОЛИРУЮЩЕГО индекса аддитивна по
# данным (строки/ID/vec-таблицы не трогаются, mca-14 D3). Аддитивно/
# идемпотентно (guard `PRAGMA table_info`); PG — no-op. Бронь: v34 за
# ASAP 6 §8 (P2-D-embed-scope).
_SCHEMA_VERSION_EMBEDDING_GENERATION_NS = 34

# ── ASAP 7 (F2, architecture §1.10): v35 — durable-оси плана L1 Planner ────
# Аддитивная nullable-колонка `plan_meta JSONB` в PG-таблице
# `llm_usage_events` (строки шага `l1_planner`). Таблица живёт ТОЛЬКО в
# PostgreSQL (pg_db.py) — SQLite её не имеет, поэтому шаг v35 на SQLite —
# bookkeeping версии (guard `sqlite_master`; честный no-op без DDL), а
# фактический DDL применяет идемпотентный `PgDatabase.init()`
# (DDL_STATEMENTS: `ALTER TABLE ... ADD COLUMN IF NOT EXISTS plan_meta
# JSONB`). Backup-guard runner'а (VACUUM INTO + read-back) покрывает шаг v35
# как любую новую ступень; read-back колонки — тест лейна на fake-pool.
# Аддитивно: старый код колонку не читает, откат — cold git revert (колонка
# инертна). Бронь: v35 за ASAP 7 F2 (Wave 3).
_SCHEMA_VERSION_LLM_USAGE_PLAN_META = 35

# ── SOUL-1 / W4 (SOUL-07, design-source-of-truth §2.3): v36 — Sample Library ─
# Единственная новая таблица слайса: `humor_samples` (построчный CRUD, архив,
# ревизия, фильтры, версия библиотеки для A/B, технические поля учёта
# применений). DDL/индексы живут в модуле-владельце
# `services.mca_sample_library`, чтобы «одна таблица — один владелец»: здесь
# только идемпотентная ступень миграции + `PRAGMA user_version`.
# Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` под self-guard
# `sqlite_master`); НИ ОДНОГО UPDATE/DELETE существующих строк; повтор —
# no-op; backfill не требуется (пустая таблица = честный «библиотеки нет»);
# PG — no-op (GEN-R4, memory-контур SQLite-only, как v28/v30). Откат: cold
# git revert (пустая таблица инертна; старый код её не читает).
# v37 (ADD-SAMPLES-UX §1/§3): аддитивные колонки категории/режима/tombstone/
# owner-правки + бэкфил категорий по правилу миграции (данные не теряются).
# Версия v36 сохранена отдельной константой (один MigrationStep на версию).
_SCHEMA_VERSION_HUMOR_SAMPLES = 37
_SCHEMA_VERSION_HUMOR_SAMPLES_V36 = 36

# ── EVOL-015 (Telegram quote propagation, 30.10.2026): v38 ──────────────────
# Полные метаданные цитаты в `smart_messages`: text/author уже были (v16),
# v38 добавляет `position`/`is_manual`/`entities` из Bot API `TextQuote`.
# Аддитивные nullable-колонки = честный unknown; строки без quote-данных
# ведут себя ровно как раньше (OFF-паритет). `quote_position` хранится
# ВЕРБАТИМ (UTF-16 code units, Bot API TextQuote.position) — НЕ пересчитывается
# поиском по тексту (повторяющиеся подстроки/эмодзи/переносы безопасны по
# построению). `quote_entities` — safe JSON только со скалярными полями
# (type/offset/length/url/user_id/language/custom_emoji_id), bounded.
# PG — no-op (memory-контур SQLite-only, как v16/v28/v30/v36; `smart_messages`
# в pg_db не создаётся). Откат: cold git revert (колонки инертны, старый код
# v37 их не читает).
_SCHEMA_VERSION_QUOTE_METADATA = 38
_QUOTE_METADATA_COLUMNS: tuple[tuple[str, str], ...] = (
    ("quote_position", "INTEGER"),
    ("quote_is_manual", "INTEGER"),
    ("quote_entities", "TEXT"),
)

# ── EVOL-016 (30.10.2026): v39 — журнал версий/активаций промптов ───────────
# Таблицы `prompt_revisions`/`prompt_activations` живут в PostgreSQL (тот же
# контур долговечности, что bot_settings). DDL — дословно в pg_db
# `.DDL_STATEMENTS` (идемпотентный CREATE TABLE/INDEX IF NOT EXISTS; до
# интеграции применялся лениво `prompt_release_policy.ensure_journal` —
# те же выражения, путь остаётся совместимым). SQLite-шаг — только книга
# схемы (прецедент v35: SQLite no-op + `PRAGMA user_version`), данных в
# SQLite нет: журнал НЕ второй источник правды, активные байты читаются из
# `bot_settings`/chat-override как раньше. Откат: cold git revert (таблицы
# инертны, старый код их не читает).
_SCHEMA_VERSION_PROMPT_JOURNAL = 39

# ── EVOL-014 (30.10.2026): v40 — журнал суточной квоты инициативных мемов ───
# Таблицы `meme_initiative_reservation` / `meme_initiative_attempt` живут в
# SQLite (memory-контур; журнал квоты — файл той же БД, что и сообщения).
# DDL — ОДИН владелец: `services.meme_initiative` → `SCHEMA_DDL_SQLITE`
# (`CREATE TABLE/INDEX IF NOT EXISTS`); шаг не держит вторую копию текста,
# а вызывает модульный набор выражений. Горячий путь таблицу не создаёт:
# отсутствие таблицы остаётся честным `schema_absent` (нет генерации и
# вызова провайдера), но теперь это признак НЕприменённой миграции, а не
# штатное состояние. Аддитивно: ни одного UPDATE/DELETE существующих строк,
# повтор шага — no-op, данных не теряется. PG — no-op (журнала квоты на PG
# нет: `pg_db`-таблицы под него не регистрируются, см. docstring шага).
# Откат: cold git revert (таблицы инертны, старый код v39 их не читает).
_SCHEMA_VERSION_MEME_QUOTA = 40

# ── MEME-PIPELINE-REFactor-01 / INIT-COORD (03.11.2026, arch §3.2) ──────────
# v41 — аддитивная таблица брони публикации `chat_publish_claim` (PK
# `chat_id`, одна строка на чат). Обеспечивает «ровно одну публикацию» при
# одновременной готовности двух механизмов и N воркерах/процессах: атомарность
# даёт compare-and-set `UPSERT` по PK, а не in-process блокировка. DDL —
# дословно у модуля-владельца (`publication_coordination.CLAIM_DDL_SQLITE`,
# `CREATE TABLE IF NOT EXISTS`); шаг его только применяет, второй копии нет.
# Аддитивно: ни одного UPDATE/DELETE существующих строк, индекс не нужен (PK),
# backfill не требуется (пустая таблица = «броней нет»), повтор — no-op.
# PG — no-op: состояние отправки живёт в операционной SQLite рядом с
# `mca_bot_outputs` (PG-копия не читается никем и выдавала бы несуществующую
# поддержку). Откат: cold git revert (таблица инертна, код v40 её не читает).
# ── UNIFIED-REPLY UR-C-SCHED (arch contract §4.2; 06.11.2026): v42 —
# аддитивная таблица брони слотов расписания `slot_claims` (PK
# kind+chat_id+local_date+local_slot). DDL — в модуле-владельце механизма
# (`services.slot_claims.SLOT_CLAIMS_DDL_SQLITE`, IF NOT EXISTS); шаг его
# только применяет. Идемпотентно, повтор — no-op, PG — no-op (расписание
# живёт в операционной SQLite рядом с summary_runs). Обратимость: DROP
# таблицы безопасен (не читается старым кодом). `user_version` 41→42.
_SCHEMA_VERSION_SLOT_CLAIMS = 42

_SCHEMA_VERSION_PUBLISH_CLAIM = 41

# ── EPIC-MEMORY-COGNITIVE-02 / MEMORY-02 (contracts §5.1; 07.11.2026): v43 ──
# Ровно один аддитивный шаг эпика — таблица канонической идентичности
# `mca_entity_canonical` (PK chat_id+entity_type+member_node_id) + 2 индекса,
# включая частичный UNIQUE (chat_id, entity_type, stable_kind, stable_value)
# WHERE status='active' AND stable_kind IS NOT NULL (ID-11: один узел ↔ не
# более одной активной устойчивой идентичности и один stable_value ↔ один узел).
# DDL — дословно в модуле-владельце (`services.entity_resolver`
# `ENTITY_CANONICAL_DDL_SQLITE`/`ENTITY_CANONICAL_INDEX_DDL`, IF NOT EXISTS);
# шаг только применяет его, второй копии выражений здесь нет. Существующие
# `nodes`/`edges`/`graph_facts` НЕ меняются (ни ALTER, ни DROP), ни одного
# UPDATE/DELETE существующих строк, backfill в шаге не выполняется (засев
# `B2-0` — отдельный идемпотентный шаг §5.3), повтор — no-op. PG — no-op
# (memory-контур SQLite-only, как v28/v30). Обратимость поведенческая: старый
# код таблицу не читает, все чтения/записи стоят за гейтом
# `MCA_MEMORY_IDENTITY_ENABLED` (default OFF) — cold git revert безопасен.
_SCHEMA_VERSION_ENTITY_CANONICAL = 43

# ── EPIC-MEMORY-COGNITIVE-02 / MEMORY-07 (contracts §5.1; 08.11.2026): v44 ──
# Второй (и последний) аддитивный шаг эпика — таблицы семантических сообществ
# `mca_community_builds` (PK build_id, индекс chat_id+status+started_at DESC) и
# `mca_community_members` (PK chat_id+build_id+community_id+node_id + 2
# индекса). Вынесен отдельным шагом, а не дописан в v43: v43 остаётся ровно
# одной миграцией канонической идентичности (§0.5, §5.1). DDL — дословно в
# модуле-владельце (`services.memory_communities`: `COMMUNITY_BUILDS_DDL_SQLITE`
# / `COMMUNITY_MEMBERS_DDL_SQLITE` / `COMMUNITY_INDEX_DDL`, везде IF NOT
# EXISTS); шаг только применяет его. Существующие `nodes`/`edges`/`graph_facts`
# НЕ меняются, backfill в шаге нет (сборка `B4` — отдельная идемпотентная
# волна), повтор — no-op. Шаг применяется безусловно при старте, независимо от
# гейта: при `MCA_MEMORY_COMMUNITIES_ENABLED=OFF` таблицы существуют и
# инертны — их никто не читает и не пишет, поведение прежнее. PG — no-op
# (memory-контур SQLite-only, как v28/v30). Обратимость поведенческая: старый
# код таблиц не знает, `DROP` не требуется.
_SCHEMA_VERSION_MEMORY_COMMUNITIES = 44

# ── VMQ-ONTO-01 / VMQ-V (VOICE-01 P0, 09.11.2026): v45 ──────────────────────
# Один Telegram voice/document-with-audio = один оригинальный source-ref
# (`chat_id` + `tg_message_id` — существующие колонки, второго медиа-реестра
# нет). Текст STT — ВЕРСИЯ содержимого этого source-ref: `transcript_status`
# (`pending|ready|failed|unavailable`), монотонная `transcript_revision`,
# `transcript_updated_at` и нормализованная `transcript_reason` (честное
# различие «ещё идёт» / «не удалось» / «нет расшифровки»).
# Аддитивно: `ALTER ADD COLUMN` под guard `PRAGMA table_info`, backfill НЕ
# требуется ('' = строка никогда не проходила STT — не «готово»), повтор —
# no-op, PG — no-op (контур сообщений SQLite-only). Старый код этих колонок
# не читает; откат — cold git revert (колонки инертны).
_SCHEMA_VERSION_VOICE_TRANSCRIPT = 45
_VOICE_TRANSCRIPT_COLUMNS: tuple[tuple[str, str], ...] = (
    ("transcript_status", "TEXT NOT NULL DEFAULT ''"),
    ("transcript_revision", "INTEGER NOT NULL DEFAULT 0"),
    ("transcript_updated_at", "INTEGER"),
    ("transcript_reason", "TEXT NOT NULL DEFAULT ''"),
)

# MOD-ACL-UX-01 amendment (09.11.2026): v46 — семантический контракт уроков.
# Аддитивные nullable/default-колонки `mca_lessons` (source refs, scope,
# origin, confidence, contradictions, temporal applicability) + таблица
# сервер-канонических шаблонов + сид из закрытого каталога. Backfill нет:
# старые уроки = origin_kind NULL / confirmation_count 0 / rank 1.0; старый
# код новые поля не читает (cold-совместимо). DDL — в модуле-владельце
# `services.mca_experience`, шаг его только применяет. Повтор — no-op.
_SCHEMA_VERSION_LESSON_SEMANTIC = 46

# QND-NONDET (owner corrective 2026-11-10; contract
# `smart-module-semantic-routing/quantum-nondeterminism-contract.md` §1): v47 —
# ровно одна аддитивная таблица `semantic_schedule` (PK chat_id+mechanism):
# durable-момент следующей СМЫСЛОВОЙ проверки, параметры/значение последнего
# draw, lease конкурентных прогонов, `scan_requested_at` событийного сигнала.
# DDL — в модуле-владельце механизма (`services.semantic_schedule.
# SEMANTIC_SCHEDULE_DDL_SQLITE`, IF NOT EXISTS + индекс); шаг только применяет
# его. Backfill НЕТ: пустая таблица = «расписания ещё нет», первый heartbeat
# делает единственный draw (`reason="no_state"`). Повтор — no-op, PG — no-op
# (расписание живёт в операционной SQLite рядом с задачами/слотами).
# Обратимость поведенческая: старый код таблицу не читает — cold git revert,
# down-миграции нет (таблица остаётся инертной).
_SCHEMA_VERSION_SEMANTIC_SCHEDULE = 47

# ── QRNG P1 (QAN-REC `PROV-02`/`KEY-01..04`, arch-decision 2026-11-17 §3 D2):
# v48 — RandomStore schema step: ровно две аддитивные nullable-колонки
# `mca_random_batches` (`config_fingerprint` — привязка партии к действующей
# конфигурации провайдера, `external_ref` — batch_id/job_id провайдера).
# Отдельный version-константа random-стора: шаг v47 (`semantic_schedule`) НЕ
# меняется. Аддитивно (`ALTER TABLE ADD COLUMN` под guard `PRAGMA table_info`),
# повтор — no-op, PG — no-op (random-таблиц в pg_db нет). Старый код колонки не
# читает (rollback-safe), существующие строки/значения не переписываются;
# backfill fingerprint выполняется сервисом при известном действующем ключе
# (`RandomSourceService.sync_batch_provenance`), не миграцией: у миграции нет
# доступа к effective-ключу (PG bot_settings), а выдуманный отпечаток был бы
# ложным provenance.
_SCHEMA_VERSION_RANDOM_BATCH_PROVENANCE = 48

# SELF-DIAG-01 D6 (`SD1-D6-20`): v49 — одна аддитивная таблица числовых
# срезов `self_diag_samples` (+ индекс по `ts`). DDL — дословно в
# модуле-владельце (`services.self_diag_samples`), шаг его только применяет
# (прецедент v42 `slot_claims`). Backfill нет, существующие таблицы не
# меняются, старый код таблицу не читает (cold revert безопасен).
_SCHEMA_VERSION_SELF_DIAG_SAMPLES = 49

#: FCT-S6 U1 (D-S6-1, отдельный релиз): v50 — сшивка run↔pipeline↔отправка.
#: Аддитивные nullable-колонки: `mca_factcheck_runs.correlation_id`
#: (= `pipeline_run_id` / `mca_bot_outputs.correlation_id`) + индекс для
#: выборки по нему; `mca_factcheck_evidence` получает `evidence_id` (ev-N),
#: `opened`, `strength` (роль `relation` уже существует с v33).
#: Существующие строки остаются как есть (NULL), backfill нет.
_SCHEMA_VERSION_FACTCHECK_RUN_LINK = 50

#: LP-11-A TOPIC-REGISTRY (explicit schema release): v51 — две аддитивные
#: таблицы устойчивой идентичности тем (`mca_topics`) и ссылок тема↔эпизод/
#: история (`mca_topic_links`) + 4 индекса. DDL — дословно в модуле-владельце
#: (`services.memory_topics`), шаг только применяет его; второй копии здесь
#: нет (прецедент v49 `self_diag_samples`). `nodes`/`edges` не меняются,
#: переиндексации/backfill нет. Повтор и legacy-БД — no-op
#: (`CREATE ... IF NOT EXISTS`), PG — no-op (операционный SQLite-реестр).
#: Откат: `DROP TABLE mca_topic_links; DROP TABLE mca_topics;
#: PRAGMA user_version = 50;` — старый код таблицы не читает, данные истории
#: не затрагиваются.
_SCHEMA_VERSION_MEMORY_TOPICS = 51
# EPIC-SHOP-01 (v0.6 §4): v53 - durable store магазина. Grants занимают v52
# (отдельный candidate); shop DDL не меняет таблицы v52.
_SCHEMA_VERSION_SHOP = 53
#: EPIC-LIVING-PERSONALITY §7/§8.1: v55 — durable нативные голосования
#: (`shop_votes`, `shop_vote_ballots`, `shop_vote_events`,
#: `shop_moderation_rules`) и семантические checkout-сеансы
#: (`shop_checkout_sessions`). v54 (управляемые директивы) применяется ДО
#: v55; этот шаг не переиспользует и не меняет v52/v53.
_SCHEMA_VERSION_SHOP_VOTES = 55
# IMAGE-STARS-CREDITS-20261107: v56 — durable кредитный ledger генераций
# (lots/reservations/free daily usage). v54/v55 применяются ПЕРЕД этим шагом;
# сортировка по version сохраняет порядок.
_SCHEMA_VERSION_IMAGE_CREDITS = 56
# ── SHOP-AVATAR-SLICE (EPIC-LIVING-PERSONALITY §8.2-8.3) — begin ────────────
# v57 — durable avatar sessions/events.  Release assembly renumbers the
# standalone v56 step to v57 so it runs after v54/v55/v56.  Assembly order:
# v54 -> v55 -> v56 -> v57.  Assembled v57 rollback is 56 (code-only revert is
# safe before v57 applies; after it applies, forward-fix or DB restore).
_SCHEMA_VERSION_SHOP_AVATAR = 57
# ── SHOP-AVATAR-SLICE — end ─────────────────────────────────────────────────
# ── SHOP-INTERFACE-LIFECYCLE-01 (P0 «dead confirm») — begin ─────────────────
# v58 — additive durable panel checkout drafts (`shop_panel_drafts`).  A
# visible preview survives /shop reopen and bot restart; expiry never deletes
# the row or typed text.  DDL lives in the owner module
# `services.shop_panel_store`, this step only applies it.  Old code does not
# read the table (cold revert safe); rollback: DROP table + user_version=57.
_SCHEMA_VERSION_SHOP_PANEL_DRAFTS = 58
# ── SHOP-INTERFACE-LIFECYCLE-01 — end ───────────────────────────────────────
# ── SHOP-CONFLICT-MODEL-01 (A) — begin ──────────────────────────────────────
# v59 — additive server-side conflict/claim tables (`shop_service_claims`,
# `shop_replacements`) + the partial unique exclusive-holder index.  DDL lives
# verbatim in the owner module `services.shop_claims`; this step only applies
# it.  No backfill, no ALTER of existing tables.  2.58.298 code never reads
# these tables, so a code-only rollback after v59 is safe (the runner skips
# pending steps only; no "schema ahead" failure exists).
_SCHEMA_VERSION_SHOP_CLAIMS = 59
#: Adaptive voting v60: policy fixation columns/triggers + ballot first_cast.
_SCHEMA_VERSION_SHOP_VOTE_POLICY = 60
#: SHOP-WINDOW-LIFECYCLE-02: v61 — additive current-shop-window registry
#: (``shop_panel_windows``).  It is transport identity only: owner
#: (chat_id,user_id), message_id and activity/expiry.  Additive only; old code
#: does not read the table (cold revert safe).  The durable checkout drafts
#: (v58) keep their own 24h lifetime; the visual window has an independent
#: short lifetime and is cleaned by the existing shop maintenance loop.
_SCHEMA_VERSION_SHOP_PANEL_WINDOWS = 61
#: OBLIGATIONS-CORE: v62 — additive durable obligation substrate shared by the
#: moderation slice and the full core. Adds only nullable/defaulted columns and
#: one journal table (``obligation_effects``); DDL lives in
#: ``services.obligation_effects``. Old code never reads the new columns/table,
#: so a code-only rollback after v62 is safe.
_SCHEMA_VERSION_OBLIGATIONS = 62

#: v63 - forward additive upgrade of an already-v62 effect journal. The runner
#: skips v62 once ``user_version`` is 62, so later journal columns need their
#: own idempotent step for existing and fresh databases alike.
_SCHEMA_VERSION_OBLIGATION_EFFECTS = 63

#: SHOP-TASK-EVENT-CONTEXT-01: v64 — additive event occurrence content
#: (``action_directive_events.content_json``). The v54 table predates it, and
#: the migration runner skips v54 once ``user_version >= 54``; this guarded
#: step adds the column to existing and fresh databases alike. Old rows keep
#: ``{}`` and old code never reads the column (cold revert safe).
_SCHEMA_VERSION_DIRECTIVE_EVENT_CONTENT = 64
#: SHOP-PRIVATE-WINDOWS-2026-12-23: v66 — additive per-recipient delivery
#: records and opaque private-continuation links.
_SCHEMA_VERSION_SHOP_WINDOW_DELIVERIES = 66
#: VMQ-ONTO-01 Q-05/Q-06: v67 — additive separate IBM measured-bit pool
#: (`mca_ibm_bit_pool`) and atomic full-bit-range claims
#: (`mca_ibm_bit_claims`). DDL lives in the owner module
#: `services.mca_random_source`; no existing table/row is rewritten.
_SCHEMA_VERSION_IBM_BIT_POOL = 67
#: VMQ-ONTO-01 S-03: v68 — additive durable QAN run-funnel aggregate rows
#: (`mca_random_funnel_runs`), owned by `services.mca_exploration`; survives
#: mca_events TTL/prune without rewriting existing tables/events.
_SCHEMA_VERSION_RANDOM_FUNNEL = 68

#: SYS-WATCHDOG-INCIDENT-RECONCILE-01: v65 — additive incident job-evidence
#: (``mca_incidents.job_evidence_json``). Retention prunes terminal task_jobs
#: rows, but incident reconciliation/audit still needs the minimal final
#: outcome of linked jobs. The guarded/idempotent step adds the nullable
#: column to existing v64 databases; old rows keep NULL and old code never
#: reads the column (cold revert safe).
_SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE = 65
# ── SHOP-CONFLICT-MODEL-01 — end ────────────────────────────────────────────


def _action_grants_module_available() -> bool:
    """True when the grants candidate (v52) is present in this build.

    The shop branch intentionally ships without v52; a release assembly must
    merge grants so 52 is applied before 53. The guard below turns the
    irreversible "v53 already applied, v52 skipped" state into a visible
    startup failure instead of a silent missing-schema shop.
    """
    try:
        return importlib.util.find_spec("services.action_grants") is not None
    except Exception:      # noqa: BLE001 — detection must not crash startup
        return False


#: EPIC-LIVING-PERSONALITY v0.6 (§3/§5.3/§6.2/§7.6/§9.1): v52 — durable
#: action grants/control: `action_grants`, `action_grant_usages`,
#: `action_control_state`, `action_control_audit`,
#: `action_managed_actions` + indexes. DDL — дословно
#: в модуле-владельце (`services.action_grants`), шаг только применяет его.
#: Аддитивно (`CREATE ... IF NOT EXISTS`), backfill нет, существующие
#: таблицы не меняются, PG — no-op. Откат: DROP пяти таблиц +
#: `PRAGMA user_version = 51`; старый код их не читает.
_SCHEMA_VERSION_ACTION_GRANTS = 52

#: EPIC-LIVING-PERSONALITY v0.6 (§6): v54 — durable managed directives:
#: `action_directives`, `action_directive_steps`, `action_directive_events`,
#: `action_directive_audit` + indexes. DDL — дословно в модуле-владельце
#: (`services.managed_directives`), шаг только применяет его. Аддитивно
#: (`CREATE ... IF NOT EXISTS`), backfill нет, существующие таблицы не
#: меняются, PG — no-op. Интеграционное требование: v53 (shop) должен
#: применяться до v54 в итоговой ветке; на изолированной ветке без v53 шаг
#: всё равно аддитивен и не читает shop-таблицы. Откат: DROP четырёх таблиц +
#: `PRAGMA user_version = 53`; старый код их не читает.
_SCHEMA_VERSION_MANAGED_DIRECTIVES = 54

_FACTCHECK_RUN_LINK_COLUMNS: tuple[tuple[str, str], ...] = (
    ("correlation_id", "TEXT"),
)
_FACTCHECK_EVIDENCE_LINK_COLUMNS: tuple[tuple[str, str], ...] = (
    ("evidence_id", "TEXT"),
    ("opened", "INTEGER"),
    ("strength", "TEXT"),
)
_MCA_FACTCHECK_RUN_CORRELATION_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_factcheck_runs_correlation "
    "ON mca_factcheck_runs(correlation_id)")

_RANDOM_BATCHES_PROVENANCE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("config_fingerprint", "TEXT"),
    ("external_ref", "TEXT"),
)

_MCA_FACTCHECK_RUNS_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_factcheck_runs ("
    "run_id              TEXT PRIMARY KEY, "
    "access_scope        TEXT NOT NULL, "
    "chat_id             INTEGER, "
    "trigger_tg_message_id INTEGER, "
    "target_tg_message_id INTEGER, "
    "target_revision     INTEGER, "
    "target_content_hash TEXT, "
    "claim_text          TEXT, "
    "claim_span          TEXT, "
    "source_type         TEXT CHECK (source_type IS NULL OR source_type IN "
    "('text','caption','ocr','transcript','url','free_text')), "
    "attribution         TEXT, "
    "origin_type         TEXT, "
    "repost_received_at  INTEGER, "
    "original_published_at INTEGER, "
    "original_published_precision TEXT, "
    "claim_period_from   INTEGER, "
    "claim_period_to     INTEGER, "
    "date_source         TEXT, "
    "date_timezone       TEXT, "
    "date_uncertainty    TEXT, "
    "requested_mode      TEXT, "
    "assessment_mode     TEXT, "
    "analysis_as_of      INTEGER, "
    "related_asset_id    TEXT, "
    "related_analysis_revision INTEGER, "
    "factual_verdict     TEXT CHECK (factual_verdict IS NULL OR "
    "factual_verdict IN ('supported','refuted','mixed',"
    "'insufficient_evidence')), "
    "temporal_status     TEXT CHECK (temporal_status IS NULL OR "
    "temporal_status IN ('current','outdated','old_but_valid',"
    "'misleading_reuse','unknown')), "
    "evaluated_period    TEXT, "
    "verdict_text        TEXT, "
    "verdict_uncertainty TEXT, "
    "stage_trace         TEXT, "
    "fallback_used       INTEGER NOT NULL DEFAULT 0, "
    "cache_hit           INTEGER NOT NULL DEFAULT 0, "
    "pipeline_version    TEXT, "
    "tz_resolution_version TEXT, "
    "reason              TEXT, "
    "revision            INTEGER NOT NULL DEFAULT 1, "
    "created_at          INTEGER, "
    "updated_at          INTEGER)"
)
_MCA_FACTCHECK_RUNS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_factcheck_runs_chat_time "
    "ON mca_factcheck_runs(chat_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_mca_factcheck_runs_scope_time "
    "ON mca_factcheck_runs(access_scope, created_at)",
)
_MCA_FACTCHECK_EVIDENCE_DDL = (
    "CREATE TABLE IF NOT EXISTS mca_factcheck_evidence ("
    "id                  INTEGER PRIMARY KEY AUTOINCREMENT, "
    "run_id              TEXT, "
    "claim_part          TEXT, "
    "url                 TEXT, "
    "support             TEXT, "
    "source_ref          TEXT, "
    "published_at        INTEGER, "
    "published_at_source TEXT, "
    "retrieved_at        INTEGER, "
    "temporal_relevance  TEXT, "
    "relation            TEXT, "
    "source_kind         TEXT, "
    "created_at          INTEGER)"
)
_MCA_FACTCHECK_EVIDENCE_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_factcheck_evidence_run "
    "ON mca_factcheck_evidence(run_id)",
)


def _json_dumps_or_none(value) -> str | None:
    """mca-20: JSON-объект → строка; None/пусто → NULL (v33-колонки)."""
    if value is None:
        return None
    if isinstance(value, str):
        return value or None
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return None


def _summary_window_unique_violation(exc: BaseException) -> bool:
    """IntegrityError «UNIQUE constraint» → write-once guard snapshot'а."""
    try:
        return type(exc).__name__ == "IntegrityError" \
            and "UNIQUE" in str(getattr(exc, "args", ())).upper()
    except Exception:      # pragma: no cover - защитная ветка
        return False

EMBEDDING_QUOTA_GROUP_STATES = frozenset(
    {"healthy", "cooling_down", "exhausted", "unknown"})

_EMBEDDING_QUOTA_STATE_DDL = (
    "CREATE TABLE IF NOT EXISTS embedding_quota_state ("
    "quota_group_id  TEXT PRIMARY KEY, "
    "state           TEXT NOT NULL DEFAULT 'healthy', "
    "next_allowed_at INTEGER, "
    "note            TEXT, "
    "updated_at      INTEGER NOT NULL DEFAULT 0)"
)

# Аддитивные колонки реестра поколений (v18) — порядок (имя, SQL-декларация).
_EMBEDDING_GENERATIONS_V23_COLUMNS: tuple[tuple[str, str], ...] = (
    ("pause_reason", "TEXT"),
    ("next_allowed_at", "INTEGER"),
    ("attempts_total", "INTEGER NOT NULL DEFAULT 0"),
)

# Раунд 3 (3.6/B7, T-693): полный список origin для CHECK graph_facts — в ОДНОМ
# месте (CREATE TABLE + пересоздание в _migrate_direct_chat_v2 + миграции v4/v5).
# Включает ВНЕШНИЕ скобки списка IN (формат вставки в «CHECK (origin IN %s)»).
# user_memory (раунд 4, T-713/FR-D2): память-команды «запомни» — явные факты
# юзера/чата, без LLM-экстракции (graph_facts достаточно, nodes/edges НЕ
# создаются — см. spec 3.4.3 п.5).
# history_import (фаза 2, T-758): импортированные GraphRAG-факты истории —
# вес 0.3, expires_at NULL (вечно), message_timestamp = дата сообщения.
# derived_belief (раунд 9, T-822, spec §3.3.1): убеждения DreamWorker
# («сон») — единый CHECK; вступает в силу при rebuild graph_facts (v8).
# bot_self_reply (раунд 10.14, F1 anti-echo-self-reply, ADR-1014-2 D1):
# ЧЕСТНЫЙ 11-й origin для собственных сообщений бота (суть ответа, LLM-
# экстрактор); не переиспользует status='self_reply'. Вступает в силу при
# rebuild graph_facts (v9). Вес 0.2, важность 2, target_user NULL.
_GRAPH_FACT_ORIGINS_SQL = (
    "('chat_history', 'search_fact', 'youtube_content', 'web_content', "
    "'bot_direct_reply', 'voice_transcript', 'video_transcript', 'user_memory', "
    "'history_import', 'derived_belief', 'bot_self_reply')"
)

# Раунд 9 (AGI Memory, spec §3.3.2, T-823): importance-правило БЕЗ LLM на
# записи фактов (единая точка — insert_graph_fact при importance=None).
# База по origin (§3.3.2; derived_belief через правило НЕ ходит — DreamWorker
# передаёт явный importance) + бонусы: +1 текст содержит год/число ≥3 цифр,
# +1 длина ≥200 симв.; clamp 1..10 — записываемые факты никогда не 0 (Q8).
_IMPORTANCE_BASE = {
    "user_memory": 6,
    "chat_history": 4,
    "bot_direct_reply": 3,
    "history_import": 2,
    "voice_transcript": 2,
    "video_transcript": 2,
    "youtube_content": 3,
    "web_content": 3,
    "search_fact": 3,
    # Раунд 10.14 (F1 anti-echo-self-reply, ADR-1014-2 D3): собственные
    # высказывания бота — НИЖЕ пользовательских (bot_direct_reply=3).
    "bot_self_reply": 2,
}
_RE_YEAR_OR_NUM3 = re.compile(r"\b(?:19|20)\d{2}\b|\b\d{3,}\b")


def rule_importance(origin: str, fact: str) -> int:
    """Правило важности §3.3.2: база по origin + бонусы (год/число ≥3 цифр,
    длина ≥200 симв.), clamp 1..10. Чистая функция (тесты границ/дефолтов)."""
    base = int(_IMPORTANCE_BASE.get(str(origin or ""), 0))
    text = str(fact or "")
    if _RE_YEAR_OR_NUM3.search(text):
        base += 1
    if len(text) >= 200:
        base += 1
    return max(1, min(10, base))

_EDGE_WEIGHT_CAP = 5             # Epic 60 (66.3/T-459 тема 5): подтверждение
                                 # связи +инкремент, cap 5 — вес не растёт вечно


def row_get(row, key, default=None):
    """Field accessor: if row has .get (dict) — row.get(key, default);
    otherwise row[key], falling back to default on KeyError/IndexError/TypeError."""
    if hasattr(row, "get"):
        return row.get(key, default)
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


# ── MCA-15 (T-4923/T-4926, ADR-1028-12 D1/D3): единые фильтры измерения ─────
# Один источник SQL-фрагментов для count и examples: фильтры действуют в SQL
# ДО LIMIT (автор/окно/quote-forward/source-kind/watermark), display name —
# подпись, ключ — канонический user_id. Дефолты («any»/«include», нули/None)
# не добавляют ни одного условия → байт-паритет прежних вызовов.
def _message_measure_filters(*, since_ts: int = 0, until_ts: int = 0,
                             author_ids=None, source_kind: str = "any",
                             quote_forward: str = "include",
                             max_id=None, after_id=None) -> tuple[str, list]:
    sql = ""
    params: list = []
    if since_ts:
        sql += " AND m.timestamp >= ?"
        params.append(int(since_ts))
    if until_ts:
        sql += " AND m.timestamp <= ?"
        params.append(int(until_ts))
    if max_id is not None:
        sql += " AND m.id <= ?"
        params.append(int(max_id))
    if after_id is not None:
        sql += " AND m.id > ?"
        params.append(int(after_id))
    ids = []
    for value in author_ids or ():
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            continue
    if ids:
        sql += " AND m.user_id IN (" + ",".join("?" * len(ids)) + ")"
        params.extend(ids)
    if source_kind == "live":
        sql += " AND m.import_key IS NULL"
    elif source_kind == "import":
        sql += " AND m.import_key IS NOT NULL"
    if quote_forward == "exclude":
        sql += (" AND COALESCE(m.is_forward, 0) = 0 "
                "AND COALESCE(m.forward_source, '') = '' "
                "AND COALESCE(m.quote_text, '') = ''")
    elif quote_forward == "only":
        sql += (" AND (COALESCE(m.is_forward, 0) = 1 "
                "OR COALESCE(m.forward_source, '') <> '' "
                "OR COALESCE(m.quote_text, '') <> '')")
    return sql, params


def parse_belief_meta(raw) -> dict:
    """Единый парсер `belief_meta` (S10.13-13).

    Принимает dict / JSON-строку / None. Битое, не-JSON и не-dict значение →
    ``{}`` (fail-open, никогда не бросает). Три прежних дубля-парсера
    (`database._parse_belief_meta`, `dream_worker._belief_meta`,
    `summary_memory._belief_base_weight`) сведены сюда — рассинхрон форматов
    между воркером сна и read-path исключён."""
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        loaded = json.loads(str(raw))
    except (ValueError, TypeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _parse_source_ids(raw) -> list[int]:
    """`source_ids` JSON → список целых id-источников (fail-open → []).

    MCA-04a (v17 backfill, T-3821): existing `source_ids` belief/paradigm
    типизируются в `derived_from`-SourceRef раннера; битое/не-список значение
    честно игнорируется (не выдумываем id)."""
    if raw is None:
        return []
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    out: list[int] = []
    for item in data:
        if isinstance(item, bool):
            continue
        if isinstance(item, int):
            out.append(int(item))
        elif isinstance(item, str) and item.strip().lstrip("-").isdigit():
            out.append(int(item.strip()))
    return out


# ── «Летописец» (раунд 10.20, БЛОК 1, ADR-1020-4): модульные хелперы ────────
# Токены топика для casefold-матча узлов графа и FTS.
_LORE_TOKEN_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)
# Потолок скана узлов чата при поиске узла топика (детерминированно по id).
_LORE_NODE_SCAN_LIMIT = 2000


# ── P0 corrective 25.10.2026 (§3): provenance старых `lore_stories` ────────
# Владелец: «летопись» нельзя массово чистить/удалять, но неподтверждённые
# старые истории не должны становиться фактическими свидетельствами.
# Поэтому — аддитивные nullable-колонки (user_version НЕ поднимается,
# прецедент bot_reply_parents/chat_summary_levels) + единый предикат чтения.
_LORE_STORIES_PROVENANCE_COLUMNS = (
    ("origin", "TEXT"),
    ("status", "TEXT"),
    ("excluded_from_retrieval", "INTEGER DEFAULT 0"),
    ("provenance_note", "TEXT"),
)
# ЕДИНЫЙ предикат извлечения: baseline (`list_lore_stories`) и legacy-ветка
# фасада (`mca_episodes.list_stories_for_retrieval`) обязаны фильтровать
# одинаково, иначе при выключенном гейте фасада контент возвращается
# (класс дефекта mca_retrieval_context.py:741-749). NULL = legacy/unknown
# (weak hint, как `provenance_backed=False` в mca-07), НЕ rejected.
LORE_STORIES_RETRIEVAL_PREDICATE = (
    "COALESCE(excluded_from_retrieval, 0) = 0 "
    "AND COALESCE(status, '') != 'rejected'")

# Разовая ТОЧЕЧНАЯ метка только доказанных bot-answer строк (owner §3:
# «точечное исправление достоверности или исключение из фактического
# извлечения с сохранением исторических данных»). Не bulk-UPDATE по legacy.
# Каждая запись: (chat_id, story_id, created_at, story_chars, min_lcp, note).
# identity-гард (created_at + длина текста) не даёт метке лечь на
# перезаписанную/другую строку; `mca_bot_outputs` (durable ledger собственных
# доставленных ответов) даёт LCP-подтверждение ≥ min_lcp И ≥ 25% рассказа.
# created_at/story_chars=None → только LCP-гард (без audit-отпечатка).
_LORE_SELF_ECHO_QUARANTINE = (
    (-1002661910336, 4, 1792873555, 1660, 400,
     "audit 25.10.2026: lcp=1071/1658 vs own delivered tg=1175257 "
     "(выдуманная ретро-датировка «декабрь 2022»); источник-строка "
     "сохранена, исключена из извлечения"),
    (-1002661910336, 3, None, None, 400,
     "кандидат по LCP-критерию (>=400 симв. и >=25% рассказа совпадают "
     "с собственным доставленным ответом); метка только при совпадении"),
)
_LORE_SELF_ECHO_ORIGIN = "bot_self_echo"
_LORE_SELF_ECHO_MIN_RATIO = 0.25
_LORE_SELF_ECHO_QUARANTINE_NOTE_PREFIX = "p0-corrective-2026-10-25"


def _lcp_length(a: str, b: str) -> int:
    """Длина наибольшей общей ПОДСТРОКИ (longest common substring) двух
    текстов — критерий self-echo из аудита P0 (рассказ дословно повторяет
    доставленный ответ бота). Не префикс: совпадение начинается в середине."""
    a = str(a or "")
    b = str(b or "")
    if not a or not b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    # difflib: O(n*m) на одном вызове; вызывается только для явного списка
    # id и только пока строка не помечена (разово, не на каждом чтении).
    import difflib
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return int(matcher.find_longest_match(0, len(a), 0, len(b)).size)


def _lore_fact_row(row: dict) -> dict:
    """Строка ``graph_facts`` → структурный факт «Летописца» (R16).

    ``rag_ts`` = message_timestamp (дата источника) или created_at — та же
    логика, что в RAG/скоринге; пустые поля не выдумываются."""
    rag_ts = row.get("message_timestamp") or row.get("created_at") or 0
    return {
        "id": int(row.get("id") or 0),
        "fact": str(row.get("fact") or ""),
        "target_user": row.get("target_user"),
        "rag_ts": int(rag_ts or 0),
        "kind": str(row.get("kind") or "fact"),
        "origin": str(row.get("origin") or ""),
        "status": str(row.get("status") or ""),
        "weight": float(row.get("weight") or 0.0),
    }


def _dossier_render_portrait(payload: dict) -> str:
    """mca-04b: рендер портрета из staged-payload (REUSE правила
    `dossier_prompts.render_generated_portrait`; fail-open → '')."""
    try:
        from services.dossier_prompts import render_generated_portrait
        return str(render_generated_portrait(
            payload.get("portrait"),
            [str(x).strip() for x in (payload.get("patterns") or [])
             if str(x).strip()],
            [str(x).strip() for x in (payload.get("themes") or [])
             if str(x).strip()],
        ) or "")
    except Exception:
        return ""


def _provenance_extractor_version() -> str:
    """Версия экстрактора контракта §8.3.2 (REUSE `provenance`)."""
    try:
        from services import provenance
        return str(provenance.EXTRACTOR_VERSION)
    except Exception:
        return "unknown"


@dataclasses.dataclass(frozen=True)
class MigrationStep:
    """Шаг реестра миграций (ADR-1027-1 D1).

    `version` — целое, строго +1 между шагами; `name` — стабильный
    человекочитаемый идентификатор (пишется в книгу); `apply` — async
    callable(DatabaseService) -> None, идемпотентный (self-guard по
    `sqlite_master`/`PRAGMA table_info`) и фиксирующий `PRAGMA user_version`.
    """

    version: int
    name: str
    apply: Callable[[object], Awaitable[None]]


def _serialized_write(method):
    """B-MCA01-1 (ADR-1027-3 D3): обернуть доменный write-метод
    `DatabaseService` в single-writer lock.

    Гарантирует, что прямые `self.db.execute(...)+commit()` внутри метода
    не интерливятся с чужой открытой транзакцией (`write_transaction`):
    метод и `write_transaction` используют один и тот же `self._lock`
    (через `_single_writer`, reentrancy по задаче). Пакетные (многошаговые)
    транзакции оформляются явно через `write_transaction`.

    Обёртка НЕ меняет сигнатуру/возврат метода; применяется точечно к
    write-методам (чтения не оборачиваются, чтобы не сериализовать чтения).
    """
    @functools.wraps(method)
    async def _wrapped(self, *args, **kwargs):
        async with self._single_writer():
            return await method(self, *args, **kwargs)
    return _wrapped


def _require_write_owner(service, op_name: str) -> None:
    """B-MCA01-1: `commit=False`-запись обязана идти внутри чужой транзакции.

    Иначе частичный write утёк бы на общую connection без владельца (ровно
    класс дефекта §5.1). Вызывающий обязан держать `serialized()`/
    `write_transaction()` в ТОЙ ЖЕ задаче (reentrancy тем же owner'ом)."""
    if service._write_owner is not asyncio.current_task():
        raise RuntimeError(
            f"{op_name}(commit=False) вызван вне serialized()/"
            "write_transaction() — открытая транзакция утекла бы на общую "
            "connection (ADR-1027-3 D3)")


class _DatabaseGateLock:
    """Совместимый адаптер `DatabaseService._lock` поверх канонического gate.

    Сохраняет прежний async-API (`await db._lock.acquire()` / `release()`)
    для тестов и внешних вызовов, но использует тот же single-writer gate,
    что `write_transaction`, `serialized()` и sync-хранилища.
    """

    def __init__(self, gate) -> None:
        self._gate = gate

    @staticmethod
    def _token():
        try:
            task = asyncio.current_task()
        except RuntimeError:
            task = None
        return task if task is not None else _write_gate.sync_token()

    async def acquire(self) -> None:
        await self._gate.acquire_async(self._token())

    def release(self) -> None:
        self._gate.release(self._token())

    def locked(self) -> bool:
        return self._gate.is_locked()


class DatabaseService:
    """Async SQLite wrapper using aiosqlite. Manages schema, connections, and all queries."""
    
    _SCHEMA_SQL = """
        CREATE TABLE IF NOT EXISTS user_presence (
            user_id    INTEGER NOT NULL,
            chat_id    INTEGER NOT NULL,
            is_present INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (user_id, chat_id)
        );
        
        CREATE TABLE IF NOT EXISTS message_counters (
            chat_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            count   INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, user_id)
        );
        
        CREATE TABLE IF NOT EXISTS dead_page_posts (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id   INTEGER NOT NULL,
            slot      TEXT    NOT NULL,
            date      TEXT    NOT NULL,
            timestamp INTEGER
        );

        CREATE TABLE IF NOT EXISTS channel_state (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS relay_album_map (
            message_id INTEGER PRIMARY KEY,
            media_group_id TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_relay_album_media_group ON relay_album_map(media_group_id);

        -- ── SmartModule: Summary (Epic 24) ─────────────────────────
        -- R1: сырьё всех сообщений чата (+author_name — резолв A8 на момент сохранения;
        -- Epic 28: is_forward/forward_source — forward-маркировка, R28-1;
        -- Epic 50 (58.7): tg_message_id — id TG-сообщения для цепочек <Conversation_Thread>)
        CREATE TABLE IF NOT EXISTS smart_messages (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER,
            chat_id         INTEGER NOT NULL,
            text            TEXT,
            reply_to_id     INTEGER,
            timestamp       INTEGER NOT NULL,
            media_type      TEXT NOT NULL DEFAULT 'text',
            author_name     TEXT NOT NULL DEFAULT '',
            is_forward      INTEGER NOT NULL DEFAULT 0,
            forward_source  TEXT NOT NULL DEFAULT '',
            tg_message_id   INTEGER,
            -- VMQ-V (VOICE-01 P0, 09.11.2026): расшифровка — ВЕРСИЯ
            -- содержимого этого source-ref, а не отдельная реплика.
            -- '' = не медиа-STT-строка / статус ещё не выставлялся
            -- (pending|ready|failed|unavailable — см. миграцию v45).
            transcript_status      TEXT NOT NULL DEFAULT '',
            transcript_revision    INTEGER NOT NULL DEFAULT 0,
            transcript_updated_at  INTEGER,
            transcript_reason      TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_smart_messages_chat_ts ON smart_messages(chat_id, timestamp);
        -- idx_smart_messages_tg создаётся в _migrate_direct_chat_v2 (старые БД
        -- не имеют колонки tg_message_id до ALTER — индекс тут упал бы)

        -- FTS5 над сырьём L1/L2 (встроенный, без расширений) — L2-RAG + фоллбек
        CREATE VIRTUAL TABLE IF NOT EXISTS smart_messages_fts USING fts5(
            text, content='smart_messages', content_rowid='id', tokenize='unicode61'
        );

        -- L3: архивные факты — обычная таблица (пишется ВСЕГДА при сжатии)
        CREATE TABLE IF NOT EXISTS smart_archive_facts (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id   INTEGER NOT NULL,
            fact      TEXT NOT NULL,
            timestamp INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_archive_facts_chat_ts ON smart_archive_facts(chat_id, timestamp);
        CREATE VIRTUAL TABLE IF NOT EXISTS smart_archive_facts_fts USING fts5(
            fact, content='smart_archive_facts', content_rowid='id', tokenize='unicode61'
        );

        -- L3: векторы создаются ЛЕНИВО из MemoryManager.initialize()
        -- (только если sqlite-vec загрузился; dim из конфига EMBEDDING_DIM)

        -- ── GraphRAG: граф знаний (Epic 26/46) ──────────────────
        CREATE TABLE IF NOT EXISTS nodes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id     INTEGER NOT NULL,
            entity_name TEXT NOT NULL,
            entity_type TEXT NOT NULL CHECK (entity_type IN ('user', 'topic', 'event', 'fact')),
            origin      TEXT NOT NULL DEFAULT 'chat_history',
            expires_at  INTEGER,
            UNIQUE (chat_id, entity_name)
        );
        CREATE INDEX IF NOT EXISTS idx_nodes_chat_type ON nodes(chat_id, entity_type);

        CREATE TABLE IF NOT EXISTS edges (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id       INTEGER NOT NULL,
            source_id     INTEGER NOT NULL REFERENCES nodes(id),
            target_id     INTEGER NOT NULL REFERENCES nodes(id),
            relation_type TEXT NOT NULL,
            weight        INTEGER NOT NULL DEFAULT 1,
            last_updated  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            origin        TEXT NOT NULL DEFAULT 'chat_history',
            expires_at    INTEGER,
            -- Раунд 10.18 (F3, ADR-1018-3 D1): provenance ребра → факт
            -- graph_facts.id для скоринга Σ importance. Nullable; legacy
            -- рёбра остаются NULL осознанно (ниже — COALESCE(importance, weight)).
            fact_id       INTEGER,
            UNIQUE (source_id, target_id, relation_type)
        );
        CREATE INDEX IF NOT EXISTS idx_edges_source ON edges(source_id);
        CREATE INDEX IF NOT EXISTS idx_edges_target ON edges(target_id);
        CREATE INDEX IF NOT EXISTS idx_edges_chat_weight ON edges(chat_id, weight);
        -- idx_edges_fact_id создаётся в _migrate_edges_fact_id_v10 (legacy-БД
        -- до миграции не имеют колонки fact_id — CREATE INDEX здесь упал бы).

        -- GraphRAG v2 (Epic 46, Section 55.3): факты гибридного RAG
        -- (origin/expires_at — ТЗ R46-1; TTL-исключение — ленивое WHERE, D175;
        -- Epic 50 (58.7): CHECK + 'bot_direct_reply' и target_user — пересоздание
        -- в _migrate_direct_chat_v2 для старых БД;
        -- Раунд 3 (3.6/B7): + 'voice_transcript'/'video_transcript' (Epic 67
        -- кружочки и видео-инъекции молча скипались — CHECK их не пускал))
        CREATE TABLE IF NOT EXISTS graph_facts (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id    INTEGER NOT NULL,
            fact       TEXT NOT NULL,
            origin     TEXT NOT NULL DEFAULT 'chat_history' CHECK (origin IN
                       ('chat_history', 'search_fact', 'youtube_content', 'web_content',
                        'bot_direct_reply', 'voice_transcript', 'video_transcript')),
            expires_at INTEGER,
            created_at INTEGER NOT NULL,
            target_user TEXT,
            -- Раунд 10.20 (БЛОК 7.3b, ADR-1020-1 ред. 3 / ADR-1020-7 §3,
            -- T-1924): provenance факта — id TG-сообщения-источника
            -- (ID-политика `tg:`) и источник пересылки (сегмент «Переслано:»).
            -- Схема-база; для legacy-БД колонки добавляет
            -- `_migrate_graph_facts_metadata_v12` (идемпотентно).
            tg_message_id INTEGER,
            forward_from  TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_graph_facts_chat_origin ON graph_facts(chat_id, origin);
        -- idx_graph_facts_target_user создаётся в _migrate_direct_chat_v2
        -- (старые БД не имеют колонки target_user до пересоздания)
        CREATE VIRTUAL TABLE IF NOT EXISTS graph_facts_fts USING fts5(
            fact, content='graph_facts', content_rowid='id', tokenize='unicode61'
        );

        -- ── Smart Cache (Epic 51, Section 59.2, D209) ────────────
        -- Аддитивное хранилище Exact Match Cache; user_version НЕ поднимается
        -- (кэш — новое хранилище, не миграция, R51-5).
        CREATE TABLE IF NOT EXISTS smart_cache (
            key        TEXT PRIMARY KEY,
            payload    TEXT NOT NULL,
            created_at REAL NOT NULL
        );

        -- ── Dead page repost map (Epic 52, Section 61.6.2, T-417) ──
        -- Маппинг «репост Славика (в группе) → dead page бота (id в группе)»
        -- для детекта удаления репоста через InaccessibleMessage. Аддитивно,
        -- CREATE IF NOT EXISTS (миграций нет, R52-8).
        -- Индекс по (chat_id, repost_msg_id) НЕ создаём отдельно — UNIQUE
        -- авто-создаёт его (sqlite_autoindex, L4 review-fix).
        CREATE TABLE IF NOT EXISTS dead_page_repost_map (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id       INTEGER NOT NULL,
            repost_msg_id INTEGER NOT NULL,          -- message_id репоста Славика в группе
            bot_msg_ids   TEXT    NOT NULL,          -- JSON-массив id dead page бота в группе
            created_at    REAL    NOT NULL,          -- time.time()
            UNIQUE (chat_id, repost_msg_id)
        );

        -- ── Раунд 8 (Context-Layer X-Features, spec §3.G1, T-800/T-804) ──
        -- Аддитивные структуры, user_version НЕ поднимается (RUNTIME WARNING,
        -- NFR-4). bot_reply_parents: parent-линк «бот-ответ → на какое сообщение
        -- отвечал» — Conversation_Thread ходит СКВОЗЬ бот-сообщения без
        -- миграции v8; TTL/LRU — тот же паттерн, что bot_replies (63.1).
        CREATE TABLE IF NOT EXISTS bot_reply_parents (
            chat_id INTEGER NOT NULL,
            tg_message_id INTEGER NOT NULL,
            parent_tg_message_id INTEGER,
            last_used_at REAL NOT NULL,
            PRIMARY KEY (chat_id, tg_message_id)
        );
        -- chat_summary_levels (E2/T-804): уровни конспекта — level 1 =
        -- chat_running_summary (широкий не строится из него), level 2 =
        -- «широкий фон» (сжатие ПРЕДЫДУЩЕГО L1 тем же COMPRESS_PROMPT).
        -- msg_count_highwater — raw_count prev-L1 на момент сборки; перезапись
        -- L2 меньшим окном запрещена (highwater-условие). TTL уровня не вводится.
        CREATE TABLE IF NOT EXISTS chat_summary_levels (
            chat_id INTEGER NOT NULL,
            level INTEGER NOT NULL,
            summary TEXT NOT NULL,
            updated_at REAL NOT NULL,
            msg_count_highwater INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, level)
        );

        -- ── Раунд 9 (AGI Memory, spec §3.1.1, T-816): users_meta ────────
        -- Карточка «отношений» участника чата. Аддитивно, CREATE IF NOT
        -- EXISTS, user_version НЕ поднимается (RUNTIME WARNING; образец
        -- bot_reply_parents/chat_summary_levels выше).
        -- first_seen/last_seen — по всей истории чата (агрегат refresh;
        -- first_seen импортированных «стариков» уходит в 2024 — цель
        -- фичи, Q5); msg_count — счётчик-касание (touch, +1 на сообщение),
        -- refresh перезаписывает авторитетным all-time COUNT(*);
        -- active_days/activity_score — 30д-окно с decay 0.5^((now-ts)/14д);
        -- relationship_stage — АВТО-стадия (manual живёт в PG relations);
        -- last_stage_change — маркер анти-отката (§3.1.2);
        -- last_recalc_at — TTL-метка ленивого пересчёта
        -- (limits.relations_recalc_ttl_minutes).
        CREATE TABLE IF NOT EXISTS users_meta (
            chat_id            INTEGER NOT NULL,
            user_id            INTEGER NOT NULL,
            first_seen         INTEGER,              -- unix ts первого сообщения
            last_seen          INTEGER,              -- unix ts последнего сообщения
            msg_count          INTEGER NOT NULL DEFAULT 0,   -- всего (touch/refresh)
            active_days        INTEGER NOT NULL DEFAULT 0,   -- уникальных дней в 30д-окне
            activity_score     REAL    NOT NULL DEFAULT 0,   -- Σ 0.5^((now-ts)/half-life) за 30д
            relationship_stage TEXT    NOT NULL DEFAULT 'stranger',  -- авто-стадия (manual в PG)
            last_stage_change  INTEGER,               -- unix ts последнего изменения стадии
            last_recalc_at     INTEGER NOT NULL DEFAULT 0,   -- unix ts пересчёта (TTL-метка)
            PRIMARY KEY (chat_id, user_id)
        );
        CREATE INDEX IF NOT EXISTS idx_users_meta_chat_last
            ON users_meta (chat_id, last_seen DESC);

        -- ── MODERATION-MTPROTO-IDENTITY-01 (2026-12-07): каноническая
        -- идентичность Telegram-пользователя (глобальная) и его членство в
        -- конкретном чате. Это не второй реестр алиасов (алиасы остаются в
        -- summary_aliases/config) и не замена users_meta (активность и
        -- отношения). Сведения обновляются Bot API-событиями, авторами
        -- сообщений, адресными MTProto-запросами и фоновыми сверками;
        -- membership отделён от глобальной identity. Аддитивно:
        -- CREATE IF NOT EXISTS, user_version НЕ поднимается (прецедент
        -- users_meta/persona_dossier_overrides). Удаление таблиц = откат.
        CREATE TABLE IF NOT EXISTS tg_identity (
            user_id        INTEGER PRIMARY KEY,
            username       TEXT    NOT NULL DEFAULT '',
            username_norm  TEXT    NOT NULL DEFAULT '',
            first_name     TEXT    NOT NULL DEFAULT '',
            last_name      TEXT    NOT NULL DEFAULT '',
            is_bot         INTEGER NOT NULL DEFAULT 0,
            access_hash    INTEGER NOT NULL DEFAULT 0,
            source         TEXT    NOT NULL DEFAULT '',
            confidence     REAL    NOT NULL DEFAULT 0,
            updated_at     INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_tg_identity_username
            ON tg_identity (username_norm);
        -- Исторический username полезен для поиска, но НЕ является
        -- доказательством актуальной идентичности (только current username
        -- в tg_identity/справка из contacts.resolveUsername).
        CREATE TABLE IF NOT EXISTS tg_identity_username_history (
            user_id        INTEGER NOT NULL,
            username_norm  TEXT    NOT NULL,
            first_seen     INTEGER NOT NULL DEFAULT 0,
            last_seen      INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, username_norm)
        );
        CREATE INDEX IF NOT EXISTS idx_tg_identity_history_username
            ON tg_identity_username_history (username_norm);
        CREATE TABLE IF NOT EXISTS tg_chat_membership (
            chat_id        INTEGER NOT NULL,
            user_id        INTEGER NOT NULL,
            status         TEXT    NOT NULL DEFAULT 'unknown',
            is_member      INTEGER,
            rights_json    TEXT    NOT NULL DEFAULT '',
            source         TEXT    NOT NULL DEFAULT '',
            confidence     REAL    NOT NULL DEFAULT 0,
            authority      INTEGER NOT NULL DEFAULT 0,
            generation     INTEGER NOT NULL DEFAULT 0,
            updated_at     INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, user_id)
        );
        CREATE INDEX IF NOT EXISTS idx_tg_chat_membership_chat
            ON tg_chat_membership (chat_id, status);
        -- Состояние синхронизации участников конкретного чата: полнота,
        -- причина недоступности, Telegram-count, retry_after (FloodWait),
        -- кэш InputPeer (access_hash) для корректного MTProto InputPeer.
        CREATE TABLE IF NOT EXISTS tg_chat_sync_state (
            chat_id          INTEGER PRIMARY KEY,
            peer_json        TEXT    NOT NULL DEFAULT '',
            telegram_count   INTEGER,
            known_count      INTEGER NOT NULL DEFAULT 0,
            completeness     TEXT    NOT NULL DEFAULT 'unknown',
            reason           TEXT    NOT NULL DEFAULT '',
            source           TEXT    NOT NULL DEFAULT '',
            last_sync_at     INTEGER NOT NULL DEFAULT 0,
            last_attempt_at  INTEGER NOT NULL DEFAULT 0,
            retry_after_at   INTEGER NOT NULL DEFAULT 0,
            updated_at       INTEGER NOT NULL DEFAULT 0
        );

        -- ── Раунд 10.20 (БЛОК 3.2/T-1896): ручные правки Досье участника ──
        -- Аддитивное хранилище, CREATE IF NOT EXISTS, user_version НЕ
        -- поднимается (прецедент smart_cache/bot_reply_parents/users_meta).
        -- Ключ — (chat_id, user_id) (R16: id — ключ, не имя). traits —
        -- свободный текст ручной правки, который UI показывает рядом с
        -- досье, собранным PersonalityExtractor'ом. Удаление строки = откат.
        CREATE TABLE IF NOT EXISTS persona_dossier_overrides (
            chat_id    INTEGER NOT NULL,
            user_id    INTEGER NOT NULL,
            traits     TEXT    NOT NULL DEFAULT '',
            updated_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, user_id)
        );

        -- ── Раунд 10.20 (БЛОК 1/О7, ADR-1020-4 п.4, T-1891): «Летописец» ──
        -- UPD-хранилище историй. Аддитивно, CREATE IF NOT EXISTS,
        -- user_version НЕ поднимается (прецеденты smart_cache/
        -- bot_reply_parents/persona_dossier_overrides; RUNTIME WARNING).
        -- topic_key = normalize_text(topic) (services/smart_cache.py);
        -- UNIQUE (chat_id, topic_key) — hit → is_update + previous_story_at;
        -- last_ts — last_seen на момент компиляции (дотягивание новых
        -- сообщений только с ts > last_ts). Удаление таблицы = откат.
        CREATE TABLE IF NOT EXISTS lore_stories (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id    INTEGER NOT NULL,
            topic_key  TEXT    NOT NULL,
            topic      TEXT    NOT NULL,
            story      TEXT    NOT NULL,
            last_ts    INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            origin                 TEXT,
            status                 TEXT,
            excluded_from_retrieval INTEGER DEFAULT 0,
            provenance_note        TEXT,
            UNIQUE (chat_id, topic_key)
        );
        -- P0 corrective 25.10.2026 (§3): provenance старых историй
        -- аддитивно (nullable, user_version НЕ поднимается; прецедент
        -- bot_reply_parents/chat_summary_levels). Существующие строки
        -- остаются с NULL = честный unknown; «летопись» не удаляется.
        -- Для уже созданных БД колонки досоздаёт
        -- `_ensure_lore_stories_provenance` (идемпотентно).

        -- ── Раунд 9 (AGI Memory, spec §3.4.1, T-824): «сон» — DreamWorker ──
        -- Аддитивные структуры, user_version НЕ поднимается (RUNTIME WARNING;
        -- образец bot_reply_parents выше). dream_state — watermark «сна» per
        -- chat (PK chat_id; §3.4.2): last_run_at — unix ts последнего тика,
        -- last_processed_fact_id — max обработанный graph_facts.id чата
        -- (двигается только по успеху полного тик-батча чата).
        CREATE TABLE IF NOT EXISTS dream_state (
            chat_id INTEGER PRIMARY KEY,
            last_run_at INTEGER,
            last_processed_fact_id INTEGER NOT NULL DEFAULT 0
        );
        -- memory_dream_log — аудит «снов» (D-13): одна строка на тик-чат
        -- (kind='run', cluster_id NULL) + одна строка на попытку дистилляции
        -- (kind='distilled' | 'skipped' | 'error'); status:
        -- 'ok'/'unchanged'/'error'/'window_skip'. tokens — оценка
        -- max(1, len/4) промпта+ответа (денежный суточный бюджет §3.4.4
        -- считается суммой по этой колонке за local-сутки).
        CREATE TABLE IF NOT EXISTS memory_dream_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            run_at INTEGER NOT NULL,
            kind TEXT NOT NULL DEFAULT 'run',
            cluster_id INTEGER,
            source_ids TEXT,
            belief_id INTEGER,
            tokens INTEGER NOT NULL DEFAULT 0,
            status TEXT
        );
        -- ── Раунд 9 (AGI Memory, spec §3.5.2, T-827): ностальгия ──────────
        -- Аудит срабатываний слоя B (NostalgiaWorker). Аддитивно, CREATE IF
        -- NOT EXISTS, user_version НЕ поднимается (образцы выше; RUNTIME
        -- WARNING). Одна строка на событие тика чата ПОСЛЕ «дорогих» шагов
        -- (candidate/threshold/llm/send — spec §3.5.3); дешёвые гейты
        -- (тишина/quiet hours/cooldown/лимиты) строк НЕ пишут.
        -- kind: 'year_back' | 'golden' | 'none'; fact_id — graph_facts.id
        -- для 'golden'; status: 'sent' | 'skipped' | 'error';
        -- meta — JSON {reason, candidate_text, ...}.
        CREATE TABLE IF NOT EXISTS nostalgia_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            ts INTEGER NOT NULL,                 -- unix ts события
            kind TEXT NOT NULL DEFAULT 'golden', -- 'year_back' | 'golden' | 'none'
            fact_id INTEGER,                     -- graph_facts.id (для 'golden')
            status TEXT NOT NULL,                -- 'sent' | 'skipped' | 'error'
            meta TEXT,                           -- JSON: reason, candidate_text, llm_skipped
            created_at INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_nostalgia_log_chat_ts
            ON nostalgia_log (chat_id, ts);
    """
    
    def __init__(self, db_path: str):
        self.db_path = Path(db_path)
        self.db: aiosqlite.Connection | None = None
        # F0.5 + SQLITE-LOCK-CONTENTION-01: единый gate процесса на файл БД.
        # Тот же gate используют sync-хранилища (shop_votes/shop_store/...),
        # поэтому in-process писатели не конкурируют через SQLite busy_timeout.
        self._gate = get_write_gate(self.db_path)
        self._lock = _DatabaseGateLock(self._gate)
        # T-3735 (ADR-1027-3 D2): True после провала rollback/восстановления —
        # connection в неизвестном состоянии; следующий write_transaction
        # делает явную попытку восстановления и видимую ошибку в логе.
        self._connection_degraded = False
        # B-MCA01-1 (ADR-1027-3 D3): задача, владеющая single-writer lock в
        # данный момент. Нужна для reentrancy: `_serialized_write`-методы и
        # `write_transaction`, вызванные вложенно в одной задаче, не должны
        # повторно брать `self._lock` (дедлок).
        self._write_owner: asyncio.Task | None = None

    # ── B-MCA01-1 (ADR-1027-3 D3): единый single-writer для всех записей ────

    @contextlib.asynccontextmanager
    async def _single_writer(self):
        """Single-writer lock с reentrancy по задаче.

        Все доменные write-методы `DatabaseService` защищены этим же lock
        (`_serialized_write`), что и `write_transaction`. Пока lock удерживает
        задача, её вложенные записи не пере-захватывают lock (owner-проверка);
        чужие задачи ждут освобождения. Это закрывает класс дефекта §5.1
        (интерливинг прямых `execute+commit` с чужой открытой транзакцией).
        """
        task = asyncio.current_task()
        if self._write_owner is task:
            yield
            return
        await self._gate.acquire_async(task)
        self._write_owner = task
        try:
            yield
        finally:
            self._write_owner = None
            self._gate.release(task)

    def serialized(self):
        """Публичный single-writer контекст для доменных модулей (ADR-1027-3 D3).

        Внешние модули (`summary_memory`, `chat_lore`, `dossier_rebuild_jobs`,
        `memory_rebuild`, `persistent_throttling`, maintenance), которые по
        историческим причинам писали напрямую через `db.db.execute()+commit`,
        оборачивают write-блок в `async with db.serialized():`. Тем самым их
        записи сериализуются с `write_transaction` и декорированными
        методами (`_serialized_write`) на ОДНОМ lock — интерливинг чужой
        открытой транзакции (класс дефекта §5.1) невозможен.

        Reentrancy по задаче: вложенные декорированные вызовы внутри блока
        не пере-захватывают lock."""
        return self._single_writer()

    # ── F0.5 (раунд 10.25, ADR-1025-5): bounded retry + single-writer ──────

    @staticmethod
    def _is_locked(exc: BaseException) -> bool:
        """F0.5: True только для `OperationalError` с `locked` в тексте.

        Прочие исключения (в т.ч. OperationalError по другим причинам) не
        ретраятся — маскирование неретраибельных дефектов запрещено."""
        return _write_gate.is_locked_error(exc)

    def _note_lock_exhausted(self, op_name: str, attempts: int,
                             exc: BaseException, chat_id=None) -> None:
        """F0.5: явный структурный WARNING при исчерпании попыток + счётчик.

        R17: логируем op/attempts/chat_id и текст исключения — содержимое
        фактов/ответов в лог НЕ попадает. `exc_info=True` сохраняет причину."""
        _write_gate.note_lock_exhausted(
            "database", op_name, attempts, exc,
            chat_id=chat_id, log=logger)

    async def write_transaction(self, op, *, op_name: str = "write",
                                chat_id=None, commit_if=None):
        """Single-writer обёртка логической транзакции (F0.5 + MCA-01 §5.1).

        `op(conn)` выполняет НЕСКОЛЬКО стейтментов и НЕ коммитит сам; коммит
        делает эта обёртка. `self._lock` держится на **всё время** транзакции —
        включая `COMMIT`/`ROLLBACK` и отменоустойчивую очистку (устраняет
        self-lock `database is locked`). При `locked` — bounded retry
        (`_LOCK_RETRIES`, backoff 0.1/0.2/0.4с), `rollback` перед повтором,
        повтор **всей** транзакции. Исчерпание → WARNING + счётчик + re-raise
        (fail-open остаётся за вызывающим хендлером — T-2450).

        **Владение транзакцией (§5.1, ADR-1027-3 D1; `MCA_TX_OWNERSHIP_ENABLED`
        default ON):** транзакцией владеет ТОЛЬКО задача, реально получившая
        lock. Провал acquisition (в т.ч. отмена ожидающего) не попадает в ветку
        rollback и не может откатить чужую/уже освобождённую транзакцию;
        `rollback` вызывается **внутри** `async with self._lock`. Отмена
        владельца выполняет очистку под lock (не оставляет открытую
        транзакцию следующему писателю).

        **Known-state (§5.1, ADR-1027-3 D2):** провал `COMMIT`/`ROLLBACK`
        переводит connection в известное состояние (новый `ROLLBACK` под
        lock) и делает ошибку видимой в логе; при неустранимости connection
        помечается degraded, следующий вызов пробует явное восстановление
        (`ROLLBACK`) и при провале — видимая ошибка (без тихого
        «неизвестного» состояния).

        `commit_if(result)` — необязательный предикат: `False` → commit НЕ
        делается (baseline-паритет для методов, коммитящих только при
        изменениях, напр. `touch_graph_facts`). `None` → коммит всегда.

        `MCA_TX_OWNERSHIP_ENABLED=false` → **точный паритет baseline**
        (7165ff7): одна попытка без сериализации/повторов, rollback вне lock,
        отмена ожидающего откатывает общую connection (дефект §5.1 сохраняется
        по дизайну OFF); путь `DB_LOCK_RESILIENCE_ENABLED=false` — как был."""
        if _tx_ownership_enabled() and _lock_resilience_enabled():
            return await self._write_transaction_owned(op, op_name,
                                                       chat_id, commit_if)
        return await self._write_transaction_baseline(op, op_name, commit_if,
                                                      chat_id)

    async def _write_transaction_baseline(self, op, op_name: str,
                                          commit_if=None, chat_id=None):
        """Паритет baseline 7165ff7 (`MCA_TX_OWNERSHIP_ENABLED=false` или
        `DB_LOCK_RESILIENCE_ENABLED=false`).

        Одна попытка; при `DB_LOCK_RESILIENCE_ENABLED=false` вообще без
        блокировки. Rollback — на ЛЮБОЕ исключение (включая
        `BaseException`/`CancelledError`, M-1), и, как в baseline, **вне
        lock** — отменённый ожидающий тоже откатывает общую connection."""
        if not _lock_resilience_enabled():
            logger.debug(
                "database: write_transaction baseline (resilience OFF) | op=%s",
                op_name)
            try:
                result = await op(self.db)
                if commit_if is None or commit_if(result):
                    await self.db.commit()
                else:
                    # commit_if=False: op мог выполнить DML, открыв неявную
                    # transaction на общем соединении. Её обязательно закрыть
                    # rollback'ом, иначе SQLite write-lock удерживается после
                    # возврата (чужие соединения получают database is locked).
                    await self._best_effort_rollback(op_name)
                return result
            except BaseException:
                # M-1 (ревью): BaseException (в т.ч. CancelledError) — тоже
                # откатываем, чтобы огрызки не подхватил следующий писатель.
                await self._best_effort_rollback(op_name)
                raise
        attempt = 0
        while True:
            try:
                async with self._single_writer():
                    result = await op(self.db)
                    if commit_if is None or commit_if(result):
                        await self.db.commit()
                    else:
                        await self._best_effort_rollback(op_name)
                    return result
            except BaseException as exc:
                # F0.5 (ревью): rollback на ЛЮБОЕ исключение (в т.ч.
                # BaseException/CancelledError) — иначе частичная транзакция
                # остаётся на общем соединении и может быть закоммичена
                # следующей операцией. Retry — только для `locked`.
                await self._best_effort_rollback(op_name)
                if not self._is_locked(exc):
                    raise
                if attempt >= _LOCK_RETRIES:
                    self._note_lock_exhausted(op_name, attempt + 1, exc,
                                              chat_id=chat_id)
                    raise
                attempt += 1
                _write_gate.note_lock_retry()
                await asyncio.sleep(_LOCK_BACKOFF * (2 ** (attempt - 1)))

    async def _write_transaction_owned(self, op, op_name: str, chat_id,
                                       commit_if=None):
        """MCA-01 §5.1: владение транзакцией под lock + known-state.

        `async with self._lock` стоит **вне** `try`: провал acquisition
        (включая отмену ожидающего `CancelledError` на входе в `with`) не
        попадает в ветку очистки и не трогает чужую транзакцию. Внутри lock —
        `BEGIN` (SQLite неявный `BEGIN` от первого DML, если транзакции нет),
        тело `op`, `COMMIT`; на исключение — очистка под тем же lock."""
        if self.db is None:
            raise RuntimeError(
                "write_transaction: connection is not open (initialize() "
                "не вызван)")
        attempt = 0
        last_exc: BaseException | None = None
        while True:
            async with self._single_writer():
                if self._connection_degraded:
                    # B-MCA01-4 / D2: recovery-rollback выполняется СТРОГО под
                    # `self._lock` (иначе мог бы откатить чужую in-flight
                    # транзакцию). Провал → видимая ошибка (не тихое
                    # «неизвестное состояние»).
                    self._connection_degraded = not \
                        await self._safe_rollback_locked(
                            op_name, "recover-degraded")
                    if self._connection_degraded:
                        logger.error(
                            "database: connection unrecoverable | event="
                            "database_connection_unrecoverable | op=%s",
                            op_name)
                try:
                    result = await op(self.db)
                    if commit_if is None or commit_if(result):
                        await self._commit_locked(op_name)
                    else:
                        # No-op transaction (e.g. touch_graph_facts matched
                        # zero rows): close it inside the lock so the shared
                        # connection never leaks SQLite's write-lock after
                        # WriteGate is released for the next writer.
                        degraded = not await self._safe_rollback_locked(
                            op_name, "commit-skipped")
                        if degraded:
                            self._connection_degraded = True
                            logger.error(
                                "database: rollback failed — connection marked "
                                "unrecoverable | event=database_connection_"
                                "unrecoverable | op=%s", op_name)
                            raise RuntimeError(
                                "database: rollback failed after skipped "
                                "commit | op=%s" % op_name)
                    return result
                except BaseException as exc:
                    last_exc = exc
                    # rollback ВНУТРИ lock — владелец очищает свою
                    # транзакцию; чужой/уже освобождённой не касается.
                    degraded = not await self._safe_rollback_locked(
                        op_name, "op-error")
                    if degraded:
                        self._connection_degraded = True
                        logger.error(
                            "database: rollback failed — connection marked "
                            "unrecoverable | event=database_connection_"
                            "unrecoverable | op=%s", op_name, exc_info=True)
                    if not self._is_locked(exc):
                        raise
                    # retry/backoff только после выхода из lock (п. §5.1:
                    # «Retry/backoff после освобождения lock»).
            if attempt >= _LOCK_RETRIES:
                self._note_lock_exhausted(op_name, attempt + 1,
                                          last_exc, chat_id)
                raise last_exc
            attempt += 1
            _write_gate.note_lock_retry()
            await asyncio.sleep(_LOCK_BACKOFF * (2 ** (attempt - 1)))

    async def _commit_locked(self, op_name: str) -> None:
        """`COMMIT` под lock; провал → очистка rollback'ом (known-state).

        Ошибка коммита не глотается: поднимается наверх, но перед этим
        выполняется `ROLLBACK`, чтобы следующая операция не подхватила
        частичную транзакцию (D2)."""
        try:
            await self.db.commit()
        except BaseException:
            degraded = not await self._safe_rollback_locked(
                op_name, "commit-error")
            if degraded:
                self._connection_degraded = True
                logger.error(
                    "database: commit+rollback failed — connection marked "
                    "unrecoverable | event=database_connection_unrecoverable | "
                    "op=%s", op_name, exc_info=True)
            raise

    async def _safe_rollback_locked(self, op_name: str, phase: str) -> bool:
        """Rollback в известное состояние. `False` — rollback провалился
        (connection degraded); `True` — транзакция закрыта.

        Вызывается ТОЛЬКО под `self._lock` (phase: `op-error`,
        `commit-error`, `recover-degraded`). R17: имя op/фаза без контента."""
        try:
            await self.db.rollback()
            return True
        except BaseException:
            logger.warning(
                "database: rollback failed | event=database_rollback_failed | "
                "op=%s | phase=%s", op_name, phase)
            return False

    async def _best_effort_rollback(self, op_name: str = "write") -> None:
        """F0.5 baseline: best-effort rollback; провал — только debug.

        Сохранён для OFF-паритета (`MCA_TX_OWNERSHIP_ENABLED=false` /
        `DB_LOCK_RESILIENCE_ENABLED=false`)."""
        try:
            await self.db.rollback()
        except Exception:
            logger.debug("database: rollback failed (best-effort) | op=%s",
                         op_name, exc_info=True)

    # ── Раунд 10.27 (MCA Wave 0, `mca-14-schema-additive`, ADR-1027-1 D1) ──
    # Реестр шагов миграций. Каждая будущая DDL-фича добавляет СВОЮ строку
    # (не правит общую последовательность); шаги применяются по возрастанию
    # `version`; `PRAGMA user_version` сохраняется как маркер; книга
    # `schema_migrations` даёт аудит/дрейф-детект.
    #
    # Legacy-БД (v1…v12 без книги): шаги v1…v12 НЕ переисполняются — они уже
    # зафиксированы `user_version`, а раннер применяет только `version >
    # current`. Книга back-fill'ится одним baseline-рядом. Существующие
    # методы `_migrate_*` переиспользуются как тела шагов (REUSE).

    @staticmethod
    def migration_steps() -> list["MigrationStep"]:
        """Упорядоченный реестр шагов миграций (по возрастанию версии).

        REUSE (ADR-1027-1 D1): существующие методы `_migrate_*` переиспользуются
        как тела шагов без переписывания. v1…v12 — исторические ступени
        (fresh-БД проигрывает их с нуля; legacy-БД пропускает по
        `version > current`). v13 (`schema_migrations`) — волна 0 `mca-14`;
        v14 (`task_jobs`, `mca-01`) и v15 (`mca_events`, `mca-13`)
        добавляются своими фичами отдельными строками."""
        from services import slot_claims  # v42: имя шага у владельца DDL
        from services import entity_resolver  # v43: DDL идентичности у владельца
        from services import memory_communities  # v44: DDL сообществ у владельца
        from services import self_diag_samples  # v49: DDL срезов у владельца
        from services import memory_topics  # v51: DDL реестра тем у владельца
        from services import action_grants  # v52: DDL grant/stop у владельца
        from services import managed_directives  # v54: DDL директив у владельца
        from services import shop_votes  # v55: DDL голосований у владельца
        from services import image_credits  # v56: DDL кредитов у владельца
        from services import shop_avatar  # v57: DDL аватара у владельца
        from services import shop_panel_store  # v58: DDL черновиков панели
        from services import shop_claims  # v59: DDL claims/replacements
        return [
            MigrationStep(1, "graphrag_v2",
                          lambda svc: svc._migrate_graphrag_v2()),
            MigrationStep(2, "direct_chat_v2",
                          lambda svc: svc._migrate_direct_chat_v2()),
            MigrationStep(3, "epic60_v3",
                          lambda svc: svc._migrate_epic60_v3()),
            MigrationStep(4, "video_origins_v4",
                          lambda svc: svc._migrate_video_origins_v4()),
            MigrationStep(5, "user_memory_v5",
                          lambda svc: svc._migrate_user_memory_v5()),
            MigrationStep(6, "chat_protected_facts_v6",
                          lambda svc: svc._migrate_chat_protected_facts_v6()),
            MigrationStep(7, "history_import_v7",
                          lambda svc: svc._migrate_history_import_v7()),
            MigrationStep(8, "agi_memory_v8",
                          lambda svc: svc._migrate_agi_memory_v8()),
            MigrationStep(9, "self_origin_v9",
                          lambda svc: svc._migrate_self_origin_v9()),
            MigrationStep(10, "edges_fact_id_v10",
                          lambda svc: svc._migrate_edges_fact_id_v10()),
            MigrationStep(11, "import_key_chat_scope_v11",
                          lambda svc: svc._migrate_import_key_chat_scope_v11()),
            MigrationStep(12, "graph_facts_metadata_v12",
                          lambda svc: svc._migrate_graph_facts_metadata_v12()),
            MigrationStep(_SCHEMA_VERSION_SCHEMA_MIGRATIONS,
                          "schema_migrations_book",
                          lambda svc: svc._migrate_schema_migrations_v13()),
            MigrationStep(_SCHEMA_VERSION_TASK_JOBS,
                          "task_jobs",
                          lambda svc: svc._migrate_task_jobs_v14()),
            MigrationStep(_SCHEMA_VERSION_MCA_EVENTS,
                          "mca_events",
                          lambda svc: svc._migrate_mca_events_v15()),
            MigrationStep(_SCHEMA_VERSION_MESSAGE_IDENTITY,
                          "message_identity",
                          lambda svc: svc._migrate_message_identity_v16()),
            MigrationStep(_SCHEMA_VERSION_PROVENANCE,
                          "provenance_contract",
                          lambda svc: svc._migrate_provenance_v17()),
            MigrationStep(_SCHEMA_VERSION_EMBEDDING_IDENTITY,
                          "embedding_identity",
                          lambda svc: svc._migrate_embedding_identity_v18()),
            MigrationStep(_SCHEMA_VERSION_OBSERVABILITY,
                          "observability_core",
                          lambda svc: svc._migrate_observability_v19()),
            MigrationStep(_SCHEMA_VERSION_DOSSIER_STAGING,
                          "dossier_staging",
                          lambda svc: svc._migrate_dossier_staging_v20()),
            MigrationStep(_SCHEMA_VERSION_EPISODES_STORIES,
                          "episodes_stories",
                          lambda svc: svc._migrate_episodes_stories_v21()),
            MigrationStep(_SCHEMA_VERSION_BOT_OUTPUTS,
                          "bot_outputs_ledger",
                          lambda svc: svc._migrate_bot_outputs_v22()),
            MigrationStep(_SCHEMA_VERSION_EMBEDDING_CONTROL_PLANE,
                          "embedding_control_plane",
                          lambda svc: svc._migrate_embedding_control_plane_v23()),
            MigrationStep(_SCHEMA_VERSION_SUMMARY_SOURCE_WINDOW,
                          "summary_source_windows",
                          lambda svc: svc._migrate_summary_source_window_v24()),
            # mca-06 (ADR-1028-9 D5): v25 — 2 nullable-колонки
            # `mca_pipeline_runs` (chat_id/report_json) + индекс; аддитивно,
            # повтор — no-op, PG — no-op.
            MigrationStep(_SCHEMA_VERSION_DREAM_RUNS,
                          "dream_run_reports",
                          lambda svc: svc._migrate_dream_runs_v25()),
            # mca-08 (ADR-1028-11 D3, санкция §9.1): v26 — одна аддитивная
            # таблица `mca_style_requests` + 2 индекса (без backfill,
            # PG — no-op, старый код таблицу не читает).
            MigrationStep(_SCHEMA_VERSION_STYLE_REQUESTS,
                          "style_requests",
                          lambda svc: svc._migrate_style_requests_v26()),
            # mca-10a (ADR-1028-14 D2, санкция §13.1): v27 — 4 аддитивные
            # таблицы RandomSource (batches/draws/quota_state/state) + 3
            # индекса; durable-запас/watermark/журнал draw/квота/активация.
            # Повтор — no-op, PG — no-op, старый код таблицы не читает.
            MigrationStep(_SCHEMA_VERSION_RANDOM_SOURCE,
                          "random_source",
                          lambda svc: svc._migrate_random_source_v27()),
            # mca-16 (ADR-1028-15 D8, санкция §12.1): v28 — 4 аддитивные
            # таблицы банка опыта (episodes/feedback/lessons/applications)
            # + 9 индексов; идемпотентно, повтор — no-op, PG — no-op,
            # старый код таблицы не читает (cold-совместимо).
            MigrationStep(_SCHEMA_VERSION_EXPERIENCE,
                          "experience_bank",
                          lambda svc: svc._migrate_experience_v28()),
            # mca-09 (ADR-1028-16 D8, санкция §11.1): v29 — 1 аддитивная
            # таблица `mca_intents` + 4 индекса (UNIQUE dedup_key; chat/status/
            # due; status/due; chat/kind/status). Идемпотентно, повтор — no-op,
            # PG — no-op, старый код v29 не читает (cold-совместимо).
            MigrationStep(_SCHEMA_VERSION_INTENTS,
                          "intents",
                          lambda svc: svc._migrate_intents_v29()),
            # mca-10b (ADR-1028-17 D15, санкция spec §13.1): v30 — строго
            # аддитивный набор применений случайности: ALTER `mca_episodes`
            # (+2 nullable-колонки давности + 1 индекс) + 3 доменные таблицы
            # (`mca_associations`/`mca_archive_coverage`/`mca_belief_reviews`)
            # + индексы. Идемпотентно, повтор — no-op, PG — no-op, старый код
            # v30 не читает (cold-совместимо; v29 мультивалидна).
            MigrationStep(_SCHEMA_VERSION_RANDOM_USES,
                          "random_uses",
                          lambda svc: svc._migrate_random_uses_v30()),
            # mca-18 (ADR-1028-18 D1/D4/D5, санкция spec §8.1): v31 — строго
            # аддитивный набор SelfModel: 4 доменные таблицы
            # (`mca_self_identity` + сид-строка ON CONFLICT DO NOTHING /
            # `mca_trait_observations` / `mca_behavior_rules` /
            # `mca_adoption_links`) + 9 nullable-колонок `graph_facts`
            # (расширение единого контракта mca-03/04a) + индексы.
            # Идемпотентно, повтор — no-op, PG — no-op, старый код v30
            # не читает (cold-совместимо).
            MigrationStep(_SCHEMA_VERSION_SELF_MODEL,
                          "self_model",
                          lambda svc: svc._migrate_self_model_v31()),
            # mca-19 (ADR-1028-19 D2/D3/D13, санкция spec §8.1): v32 — строго
            # аддитивный набор Vision: smart_messages +10 Origin-колонок
            # (расширение контракта mca-03) + `mca_media_assets` +
            # `mca_media_analyses` (CHECK-статусы + UNIQUE-гранула) + 4
            # индекса. Идемпотентно, повтор — no-op, PG — no-op, старый код
            # v31 не читает (cold-совместимо).
            MigrationStep(_SCHEMA_VERSION_MEDIA_VISION,
                          "media_vision",
                          lambda svc: svc._migrate_media_vision_v32()),
            # mca-20 (ADR-1028-20 D3/D13, санкция spec §7.1): v33 — строго
            # аддитивный набор Temporal Factcheck: 2 доменные таблицы
            # (`mca_factcheck_runs` CHECK-enum вердиктов/источника +
            # `mca_factcheck_evidence` evidence-контракт) + 3 индекса.
            # Идемпотентно, повтор — no-op, PG — no-op, старый код v32 не
            # читает (cold-совместимо).
            MigrationStep(_SCHEMA_VERSION_FACTCHECK_TEMPORAL,
                          "factcheck_temporal",
                          lambda svc: svc._migrate_factcheck_temporal_v33()),
            # ASAP 6 §8 (P1, mca-14 реестр): ownership поколений векторов —
            # `namespace` (NOT NULL DEFAULT 'default', существующие строки =
            # default) + `config_revision`; ACTIVE-unique per (namespace,
            # index) (§8.1). Аддитивно/идемпотентно, данные не трогаются.
            MigrationStep(_SCHEMA_VERSION_EMBEDDING_GENERATION_NS,
                          "embedding_generation_namespace_v34",
                          lambda svc:
                          svc._migrate_embedding_generation_ns_v34()),
            # ASAP 7 (F2, §1.10): v35 — plan_meta JSONB NULL в
            # llm_usage_events (PG-only; SQLite-шаг = честный bookkeeping
            # no-op, фактический DDL — PgDatabase.init). Аддитивно,
            # идемпотентно, backup-guard runner'а до шага.
            MigrationStep(_SCHEMA_VERSION_LLM_USAGE_PLAN_META,
                          "llm_usage_plan_meta_v35",
                          lambda svc:
                          svc._migrate_llm_usage_plan_meta_v35()),
            # ASAP 4.1 волна 5 (T-4616, spec §10.2–§10.3): v24 = 3 таблицы
            # (summary_source_windows + summary_runs + summary_run_stages).
            # Один MigrationStep на версию — книга `schema_migrations` имеет
            # PK=version (одна строка на версию; три шага затирали бы друг
            # друга INSERT OR REPLACE). Полный DDL-набор v24 применяется
            # внутри `_migrate_summary_source_window_v24` (шаги 2/3 —
            # self-guarded хелперы того же шага); шаги аддитивные,
            # повтор — no-op.
            # SOUL-1 / W4 (SOUL-07): v36 — таблица `humor_samples`
            # (Few-Shot библиотека слайса W4; DDL — в модуле-владельце).
            MigrationStep(_SCHEMA_VERSION_HUMOR_SAMPLES_V36,
                          "humor_samples_v36",
                          lambda svc: svc._migrate_humor_samples_v36()),
            # ADD-SAMPLES-UX (§1/§3): v37 — категории + явный режим мата +
            # tombstone/owner-метки (аддитивные колонки + бэкфил категорий;
            # идемпотентно, обратимо по данным, строки не теряются).
            MigrationStep(_SCHEMA_VERSION_HUMOR_SAMPLES,
                          "humor_samples_v37",
                          lambda svc: svc._migrate_humor_samples_v37()),
            # EVOL-015 (30.10.2026): v38 — 3 аддитивные nullable-колонки
            # цитаты `smart_messages` (quote_position/quote_is_manual/
            # quote_entities; quote_text/quote_author_id существуют с v16).
            # Идемпотентно (guard PRAGMA table_info), повтор — no-op,
            # PG — no-op, backfill не требуется (старые строки = честный
            # unknown, цитаты задним числом не дорисовываются).
            MigrationStep(_SCHEMA_VERSION_QUOTE_METADATA,
                          "quote_metadata_v38",
                          lambda svc: svc._migrate_quote_metadata_v38()),
            # EVOL-016 (30.10.2026): v39 — книга схемы журнала версий/
            # активаций промптов (prompt_revisions/prompt_activations —
            # PG-only; фактический DDL — pg_db.DDL_STATEMENTS + ленивый
            # prompt_release_policy.ensure_journal, идемпотентно). SQLite
            # no-op, как v35; повтор — no-op, PG-down не блокирует версию.
            MigrationStep(_SCHEMA_VERSION_PROMPT_JOURNAL,
                          "prompt_revision_journal_v39",
                          lambda svc: svc._migrate_prompt_journal_v39()),
            # EVOL-014 (30.10.2026): v40 — аддитивные таблицы журнала
            # суточной квоты мемов (`meme_initiative_reservation` +
            # `meme_initiative_attempt`) + 2 индекса. DDL — в модуле-владельце
            # (`meme_initiative.SCHEMA_DDL_SQLITE`, IF NOT EXISTS), шаг его
            # только применяет: своей копии DDL не держит. Идемпотентно,
            # повтор — no-op, PG — no-op, старый код v39 таблицы не читает.
            MigrationStep(_SCHEMA_VERSION_MEME_QUOTA,
                          "meme_quota_journal_v40",
                          lambda svc: svc._migrate_meme_quota_v40()),
            # MEME-PIPELINE-REFactor-01 / INIT-COORD (03.11.2026): v41 —
            # аддитивная таблица брони публикации `chat_publish_claim` (PK
            # `chat_id`). DDL — в модуле-владельце
            # (`publication_coordination.CLAIM_DDL_SQLITE`, IF NOT EXISTS),
            # шаг его только применяет. Идемпотентно, повтор — no-op, PG —
            # no-op, старый код v40 таблицу не читает.
            MigrationStep(_SCHEMA_VERSION_PUBLISH_CLAIM,
                          "chat_publish_claim_v41",
                          lambda svc: svc._migrate_publish_claim_v41()),
            # UNIFIED-REPLY UR-C-SCHED (arch contract §4.2; 06.11.2026):
            # v42 — аддитивная таблица брони слотов расписания
            # `slot_claims` (PK kind+chat_id+local_date+local_slot).
            # DDL — в модуле-владельце механизма
            # (`services.slot_claims.SLOT_CLAIMS_DDL_SQLITE`, IF NOT
            # EXISTS), шаг его только применяет. Идемпотентно, повтор —
            # no-op, PG — no-op, старый код v41 таблицу не читает.
            MigrationStep(_SCHEMA_VERSION_SLOT_CLAIMS,
                          slot_claims.SLOT_CLAIMS_MIGRATION_STEP_NAME,
                          lambda svc: svc._migrate_slot_claims_v42()),
            # EPIC-MEMORY-COGNITIVE-02 / MEMORY-02 (contracts §5.1): v43 —
            # аддитивная таблица канонической идентичности
            # `mca_entity_canonical` (PK chat_id+entity_type+member_node_id) +
            # частичный UNIQUE инварианта ID-11 + индекс canonical_node_id.
            # DDL — в модуле-владельце (`services.entity_resolver`), шаг его
            # только применяет. Идемпотентно, повтор — no-op, PG — no-op,
            # существующие таблицы не меняются, старый код v43 не читает.
            MigrationStep(_SCHEMA_VERSION_ENTITY_CANONICAL,
                          entity_resolver.ENTITY_CANONICAL_MIGRATION_STEP_NAME,
                          lambda svc: svc._migrate_entity_canonical_v43()),
            # EPIC-MEMORY-COGNITIVE-02 / MEMORY-07 (contracts §5.1): v44 —
            # таблицы семантических сообществ `mca_community_builds`
            # (PK build_id) и `mca_community_members` (PK chat_id+build_id+
            # community_id+node_id) + 3 индекса. DDL — в модуле-владельце
            # (`services.memory_communities`), шаг его только применяет.
            # Идемпотентно, повтор — no-op, PG — no-op, существующая схема
            # (включая v43) не меняется, backfill нет: при выключенном гейте
            # таблицы инертны.
            MigrationStep(_SCHEMA_VERSION_MEMORY_COMMUNITIES,
                          memory_communities.COMMUNITIES_MIGRATION_STEP_NAME,
                          lambda svc: svc._migrate_communities_v44()),
            # VMQ-ONTO-01 / VMQ-V (VOICE-01 P0, 09.11.2026): v45 — версия
            # расшифровки голосового source-ref. Аддитивные nullable-колонки
            # `smart_messages` (+`transcript_reason`), backfill НЕТ (пустой
            # статус = честное «STT не сохранял результат»), существующие
            # строки/поведение не меняются, повтор — no-op.
            MigrationStep(_SCHEMA_VERSION_VOICE_TRANSCRIPT,
                          "voice_transcript_v45",
                          lambda svc: svc._migrate_voice_transcript_v45()),
            # MOD-ACL-UX-01 amendment (09.11.2026): v46 — семантический
            # контракт уроков: аддитивные колонки `mca_lessons` +
            # `mca_lessons_semantic_templates` + сид сервер-канонических
            # формулировок. DDL — в модуле-владельце
            # (`services.mca_experience`), шаг его только применяет.
            # Идемпотентно (guard PRAGMA table_info / CREATE IF NOT EXISTS /
            # INSERT OR IGNORE), backfill нет, PG — no-op.
            MigrationStep(_SCHEMA_VERSION_LESSON_SEMANTIC,
                          "lesson_semantic_v46",
                          lambda svc: svc._migrate_lesson_semantic_v46()),
            # QND-NONDET (owner corrective 2026-11-10): v47 — аддитивная
            # таблица пер-чатового квантового расписания смысловой проверки
            # `semantic_schedule`. DDL — дословно в модуле-владельце
            # (`services.semantic_schedule`), здесь только применение.
            # Идемпотентно (CREATE IF NOT EXISTS), backfill нет, PG — no-op.
            MigrationStep(_SCHEMA_VERSION_SEMANTIC_SCHEDULE,
                          "semantic_schedule_v47",
                          lambda svc: svc._migrate_semantic_schedule_v47()),
            # QRNG P1 (QAN-REC PROV-02/KEY-01..04, arch §3 D2): v48 —
            # RandomStore-шаг схемы: две аддитивные nullable-колонки
            # `mca_random_batches` (`config_fingerprint`, `external_ref`).
            # Идемпотентно (guard `sqlite_master` + `PRAGMA table_info`),
            # повтор — no-op, PG — no-op, старый код колонки не читает.
            MigrationStep(_SCHEMA_VERSION_RANDOM_BATCH_PROVENANCE,
                          "random_batch_provenance_v48",
                          lambda svc: svc._migrate_random_batch_provenance_v48()),
            # SELF-DIAG-01 D6 (`SD1-D6-20`): v49 — одна аддитивная таблица
            # derived-срезов `self_diag_samples` + индекс `ts`. DDL — в
            # модуле-владельце (`services.self_diag_samples`); шаг только
            # применяет его. Backfill нет, PG — no-op, старый код таблицу не
            # читает (cold git revert безопасен).
            MigrationStep(_SCHEMA_VERSION_SELF_DIAG_SAMPLES,
                          self_diag_samples.SELF_DIAG_SAMPLES_MIGRATION_STEP_NAME,
                          lambda svc: svc._migrate_self_diag_samples_v49()),
            # FCT-S6 U1 (D-S6-1, отдельный релиз): v50 — сшивка durable
            # прогона с `pipeline_run_id`/`mca_bot_outputs.correlation_id` и
            # сохранение провенанса evidence (ev-N/открыт/сила). Только
            # аддитивные nullable-колонки + индекс; строки не переписываются.
            MigrationStep(_SCHEMA_VERSION_FACTCHECK_RUN_LINK,
                          "factcheck_run_link_v50",
                          lambda svc: svc._migrate_factcheck_run_link_v50()),
            # LP-11-A TOPIC-REGISTRY: v51 — две аддитивные таблицы
            # (`mca_topics`, `mca_topic_links`) + индексы. DDL — в модуле-
            # владельце (`services.memory_topics`), шаг только применяет его.
            # Backfill нет, `nodes`/`edges` не меняются, PG — no-op, старый
            # код таблицы не читает (cold revert безопасен).
            MigrationStep(_SCHEMA_VERSION_MEMORY_TOPICS,
                          memory_topics.MEMORY_TOPICS_MIGRATION_STEP_NAME,
                          lambda svc: svc._migrate_memory_topics_v51()),
            # EPIC-LIVING-PERSONALITY v0.6 (§3/§5.3/§6.2/§7.6/§9.1): v52 —
            # durable grant/stop foundation: 4 аддитивные таблицы + индексы.
            # DDL — в модуле-владельце (`services.action_grants`), шаг его
            # только применяет. Backfill нет, PG — no-op, старый код таблицы
            # не читает (cold revert безопасен).
            MigrationStep(_SCHEMA_VERSION_ACTION_GRANTS,
                          action_grants.ACTION_GRANTS_MIGRATION_STEP_NAME,
                          lambda svc: svc._migrate_action_grants_v52()),
            # EPIC-SHOP-01 (v0.6 §4): v53 - durable orders/events/ledger/
            # idempotency магазина. Аддитивно (`CREATE ... IF NOT EXISTS`),
            # без изменений v52 grants; DDL живёт в `services.shop_store`.
            MigrationStep(_SCHEMA_VERSION_SHOP,
                          "shop_durable_v53",
                          lambda svc: svc._migrate_shop_v53()),
            # EPIC-LIVING-PERSONALITY v0.6 (§6): v54 — durable managed
            # directives: 4 аддитивные таблицы + индексы. DDL — в модуле-
            # владельце (`services.managed_directives`), шаг его только
            # применяет. Backfill нет, PG — no-op, старый код таблицы не
            # читает (cold revert безопасен). Интеграция: shop v53 — до v54.
            MigrationStep(_SCHEMA_VERSION_MANAGED_DIRECTIVES,
                          managed_directives.DIRECTIVES_MIGRATION_STEP_NAME,
                          lambda svc: svc._migrate_managed_directives_v54()),
            # EPIC-LIVING-PERSONALITY §7/§8.1: v55 — durable нативные
            # голосования модерации/личности и семантические checkout-сеансы.
            # Аддитивно (`CREATE ... IF NOT EXISTS`), DDL — у владельца
            # (`services.shop_votes`), v52/v53 не меняются. v54 (директивы)
            # применяется ПЕРЕД этим шагом.
            MigrationStep(_SCHEMA_VERSION_SHOP_VOTES,
                          shop_votes.SHOP_VOTES_MIGRATION_STEP_NAME,
                          lambda svc: svc._migrate_shop_votes_v55()),
            # IMAGE-STARS-CREDITS-20261107: v56 — внутренний кредитный ledger
            # генераций (lots по order/charge, атомарные резервы, free day).
            # Строго аддитивно; DDL — в модуле `services.image_credits`.
            MigrationStep(_SCHEMA_VERSION_IMAGE_CREDITS,
                          image_credits.IMAGE_CREDITS_MIGRATION_STEP_NAME,
                          lambda svc: svc._migrate_image_credits_v56()),
            # ── SHOP-AVATAR-SLICE (EPIC-LIVING-PERSONALITY §8.2-8.3) — begin ──
            # v57 — durable avatar session/restore facts.  Additive only;
            # renumbered from the standalone v56 so it runs after v54-v56.
            MigrationStep(_SCHEMA_VERSION_SHOP_AVATAR,
                          "shop_avatar_v57",
                          lambda svc: svc._migrate_shop_avatar_v57()),
            # ── SHOP-AVATAR-SLICE — end ─────────────────────────────────────
            # SHOP-INTERFACE-LIFECYCLE-01: v58 — durable panel checkout
            # drafts.  Additive (`CREATE ... IF NOT EXISTS`), DDL in the owner
            # module `services.shop_panel_store`, no existing row is changed.
            MigrationStep(
                _SCHEMA_VERSION_SHOP_PANEL_DRAFTS,
                shop_panel_store.SHOP_PANEL_DRAFTS_MIGRATION_STEP_NAME,
                lambda svc: svc._migrate_shop_panel_drafts_v58()),
            # SHOP-CONFLICT-MODEL-01 (Wave 1 A): v59 — durable claim rows and
            # replacement tokens.  Additive only; DDL in `services.shop_claims`.
            # Must run after v58 (sorted by version) and never renumber v58.
            MigrationStep(
                _SCHEMA_VERSION_SHOP_CLAIMS,
                shop_claims.SHOP_CLAIMS_MIGRATION_STEP_NAME,
                lambda svc: svc._migrate_shop_claims_v59()),
            # EPIC-LIVING-PERSONALITY adaptive voting v60: additive policy
            # columns, ballot first_cast_at, notification outbox (already
            # created by the approved NOTIFY change) and immutable triggers.
            # DDL is owned by ``services.shop_votes``.
            MigrationStep(
                _SCHEMA_VERSION_SHOP_VOTE_POLICY,
                shop_votes.SHOP_VOTE_POLICY_MIGRATION_STEP_NAME,
                lambda svc: svc._migrate_shop_vote_policy_v60()),
            # SHOP-WINDOW-LIFECYCLE-02: v61 — additive registry of the single
            # current shop window per user/chat.  DDL is owned by
            # ``services.shop_panel_store``; no row is backfilled and old code
            # never reads it (cold revert safe).
            MigrationStep(
                _SCHEMA_VERSION_SHOP_PANEL_WINDOWS,
                shop_panel_store.SHOP_PANEL_WINDOWS_MIGRATION_STEP_NAME,
                lambda svc: svc._migrate_shop_panel_windows_v61()),
            # OBLIGATIONS-CORE: v62 — additive obligation identity,
            # explicit indefinite, logical run keys, and the single
            # ``obligation_effects`` journal. DDL is owned by
            # ``services.obligation_effects`` (applied verbatim); repeat runs
            # are no-ops and existing data is kept.
            MigrationStep(
                _SCHEMA_VERSION_OBLIGATIONS,
                "obligations_v62",
                lambda svc: svc._migrate_obligations_v62()),
            # OBLIGATIONS-CORE follow-up: v63 - ensure the additive journal
            # columns exist on a database already marked v62. Additive and
            # idempotent; no row is rewritten.
            MigrationStep(
                _SCHEMA_VERSION_OBLIGATION_EFFECTS,
                "obligations_effect_journal_v63",
                lambda svc: svc._migrate_obligation_effects_v63()),
            # SHOP-TASK-EVENT-CONTEXT-01: v64 - additive content/provenance
            # column on the durable event occurrence row so the authorized
            # executor receives the actual matched event text/media after
            # persistence/restart. Guarded/idempotent; no row is rewritten.
            MigrationStep(
                _SCHEMA_VERSION_DIRECTIVE_EVENT_CONTENT,
                "directive_event_content_v64",
                lambda svc: svc._migrate_directive_event_content_v64()),
            # SYS-WATCHDOG-INCIDENT-RECONCILE-01: v65 - additive job-outcome
            # evidence on durable incidents so retention can prune terminal
            # task_jobs rows without losing reconciliation/audit proof.
            # Guarded/idempotent; no row is rewritten.
            MigrationStep(
                _SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE,
                "incident_job_evidence_v65",
                lambda svc: svc._migrate_incident_job_evidence_v65()),
            # SHOP-PRIVATE-WINDOWS-2026-12-23: v66 - additive per-recipient
            # delivery records and opaque private-continuation links.
            MigrationStep(
                _SCHEMA_VERSION_SHOP_WINDOW_DELIVERIES,
                shop_panel_store.SHOP_WINDOW_DELIVERIES_MIGRATION_STEP_NAME,
                lambda svc: svc._migrate_shop_window_deliveries_v66()),
            # VMQ-ONTO-01 Q-05/Q-06: v67 — additive dedicated IBM bit pool
            # and atomic bit-range claim ledger. DDL is owned by
            # `services.mca_random_source`; no existing table/row is rewritten.
            MigrationStep(
                _SCHEMA_VERSION_IBM_BIT_POOL,
                "ibm_bit_pool_v67",
                lambda svc: svc._migrate_ibm_bit_pool_v67()),
            # VMQ-ONTO-01 S-03: v68 — durable QAN run funnel rows.
            MigrationStep(
                _SCHEMA_VERSION_RANDOM_FUNNEL,
                "random_funnel_v68",
                lambda svc: svc._migrate_random_funnel_v68()),
        ]

    async def _guard_shop_requires_grants(self, current: int) -> None:
        """Refuse a v53 database that never received the v52 grants schema.

        ``_run_migrations`` skips steps with ``version <= current``. If a
        shop-only candidate ever reached v53, a later grants release with
        step 52 would be skipped forever. Detecting the missing tables at
        startup is the only safe recovery signal (repair: apply v52 DDL and
        backfill, or restore a pre-v53 backup).
        """
        if current < _SCHEMA_VERSION_SHOP:
            return
        if not _action_grants_module_available():
            return
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name='action_grants'")
        if await cursor.fetchone() is None:
            raise RuntimeError(
                "[database] shop schema v53 is applied without the v52 "
                "action_grants schema; release must apply v52 before v53. "
                "Refusing to start with a silently missing grants store.")

    @staticmethod
    def _directives_module_available() -> bool:
        """True when the v54 managed-directives module is present in this build."""
        try:
            return importlib.util.find_spec(
                "services.managed_directives") is not None
        except Exception:      # noqa: BLE001 — detection must not crash startup
            return False

    async def _guard_shop_votes_requires_directives(self, current: int) -> None:
        """Refuse a v55 database that never received the v54 directives schema.

        Same hazard as v52/v53: the runner skips steps with
        ``version <= current``. The release assembler must apply v54 before
        v55; a build that applied v55 without v54 would skip directives
        forever. The guard is inert in branches where the v54 module does not
        exist yet.
        """
        if current < _SCHEMA_VERSION_SHOP_VOTES:
            return
        if not self._directives_module_available():
            return
        try:
            from services import managed_directives
        except Exception:      # pragma: no cover — module present but broken
            return
        # The v54 owner module names its table ``ACTION_DIRECTIVES_TABLE``;
        # keep the legacy alias only for older standalone stubs.
        table = str(
            getattr(managed_directives, "ACTION_DIRECTIVES_TABLE", "")
            or getattr(managed_directives, "DIRECTIVES_TABLE", "") or "")
        if not table:
            return
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (table,))
        if await cursor.fetchone() is None:
            raise RuntimeError(
                "[database] shop votes schema v55 is applied without the v54 "
                "managed-directives schema; release must apply v54 before v55. "
                "Refusing to start with a silently missing directives store.")

    @staticmethod
    def _step_checksum(step: "MigrationStep") -> str:
        """Стабильный checksum шага (аудит/дрейф-детект).

        R17: хэшируется только версия/имя шага — не содержимое БД, не пути."""
        return hashlib.sha256(
            f"{step.version}:{step.name}".encode("utf-8")).hexdigest()

    async def _run_migrations(self) -> None:
        """Идемпотентный версионируемый runner (ADR-1027-1 D1).

        `current = PRAGMA user_version`; применяются шаги со `version >
        current` по возрастанию; книга `schema_migrations` дописывается
        идемпотентно (`INSERT OR REPLACE`); `user_version` фиксирует сам шаг.

        Legacy-БД (v1…v12 без книги): baseline-ряд `version=current, name=
        'legacy_baseline'` → шаги v1…v12 не исполняются повторно. Повторный
        запуск на актуальной БД — no-op (0 изменений, 0 дублей).

        T-5150r: полный стартовый след цепочки guard→DDL→book на INFO — на
        проде замирание 2.58.64 между backup-guard'ом и DDL не оставило в
        логе ни одной точки отсчёта. Плюс busy_timeout окно 30с и bounded
        retry шага на `database is locked` (см. константы выше).
        """
        cursor = await self.db.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        current = int(row[0]) if row is not None else 0
        steps = sorted(self.migration_steps(), key=lambda s: s.version)
        pending = [s.version for s in steps if s.version > current]
        await self._guard_shop_requires_grants(current)
        await self._guard_shop_votes_requires_directives(current)
        runner_started = time.monotonic()
        logger.info("[database] migrations: start | current user_version=%d | "
                    "pending=%s", current, pending)
        # MCA-14 (ADR-1027-1 D2): backup ПЕРЕД применением ЛЮБЫХ новых шагов
        # (включая книгу v13) — `VACUUM INTO` + free-space + read-back.
        # Провал → явный отказ применять (никакого частичного применения).
        # Свежая БД (current == 0) не содержит данных — бэкапить нечего.
        if current > 0 and any(s.version > current for s in steps):
            from services.memory_backup import migration_backup
            guard_started = time.monotonic()
            logger.info("[database] migration backup-guard: start | "
                        "target_version=%d (VACUUM INTO + read-back копии; "
                        "на прод-объёме может занимать минуты)", current)
            await migration_backup(self, target_version=current)
            logger.info("[database] migration backup-guard: done in %.1fs",
                        time.monotonic() - guard_started)
        # B-MCA14-1: книга создаётся БЕЗ выставления `user_version` (иначе
        # pre-call поднял бы маркер до 13 → на свежей БД при сбое раннего шага
        # повторный `initialize()` пропустил бы v1…v12). Версию v13 фиксирует
        # сам шаг v13 в общем цикле (по возрастанию, после v12).
        # T-5150r: на всё DDL-окно busy_timeout 5с → 30с (внешний лок — ждать,
        # а не падать); возврат к 5с — в finally.
        await self.db.execute(
            f"PRAGMA busy_timeout = {_MIGRATION_BUSY_TIMEOUT_MS}")
        try:
            await self._ensure_migration_book()
            applied_versions: set[int] = set()
            try:
                cursor = await self.db.execute(
                    "SELECT version FROM schema_migrations")
                applied_versions = {int(r[0]) for r in await cursor.fetchall()}
            except Exception:
                logger.warning("[database] migration book read failed", exc_info=True)
            if current > 0 and current not in applied_versions:
                # legacy v1…v12 без книги → один baseline-ряд (аудит/дрейф).
                await self.db.execute(
                    "INSERT OR REPLACE INTO schema_migrations "
                    "(version, name, applied_at, checksum) VALUES (?, ?, ?, ?)",
                    (current, "legacy_baseline", int(time.time()),
                     hashlib.sha256(b"legacy_baseline").hexdigest()))
                await self.db.commit()
            for step in steps:
                if step.version <= current:
                    continue
                # L-MCA14-3 (санкционированное исключение): runner работает на этапе
                # `initialize()` ДО старта сервинга/конкурентных писателей, поэтому
                # прямые `execute+commit` здесь безопасны и не интерливятся с чужой
                # транзакцией (нет второго писателя). Доменные записи после старта
                # идут только через single-writer (см. `_serialized_write`).
                attempt = 0
                step_started = time.monotonic()
                while True:
                    try:
                        if attempt:
                            logger.warning(
                                "[database] migration v%d: retry %d/%d after "
                                "`database is locked` | %s", step.version,
                                attempt, _MIGRATION_LOCK_RETRIES, step.name)
                        await step.apply(self)
                        break
                    except aiosqlite.OperationalError as exc:
                        # T-5150r: bounded retry — шаг идемпотентен (self-guard,
                        # повтор no-op), частично применённый шаг безопасно
                        # перезапускается. Прочие OperationalError — raise.
                        if ("database is locked" not in str(exc)
                                or attempt >= _MIGRATION_LOCK_RETRIES):
                            raise
                        attempt += 1
                        await asyncio.sleep(_MIGRATION_LOCK_BACKOFF_S)
                await self.db.execute(
                    "INSERT OR REPLACE INTO schema_migrations "
                    "(version, name, applied_at, checksum) VALUES (?, ?, ?, ?)",
                    (step.version, step.name, int(time.time()),
                     self._step_checksum(step)))
                await self.db.commit()
                logger.info("[database] migration v%d applied in %.1fs | %s",
                            step.version,
                            time.monotonic() - step_started, step.name)
        finally:
            try:
                await self.db.execute(
                    f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
            except Exception:
                logger.debug("[database] busy_timeout restore failed",
                             exc_info=True)
        cursor = await self.db.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        logger.info("[database] migrations: complete | user_version=%d | "
                    "total %.1fs", int(row[0]),
                    time.monotonic() - runner_started)

    async def _ensure_migration_book(self) -> None:
        """B-MCA14-1: создать книгу `schema_migrations`, НЕ трогая
        `user_version` (книга нужна раннеру для аудита/дрейф-детекта до
        применения шагов; версия фиксируется шагом v13 в общем цикле)."""
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            ("schema_migrations",))
        if await cursor.fetchone() is None:
            await self.db.execute(_SCHEMA_MIGRATIONS_DDL)
            await self.db.commit()

    async def _migrate_schema_migrations_v13(self) -> None:
        """v13 (`mca-14-schema-additive`, ADR-1027-1 D1/D8): книга реестра.

        Аддитивно (`CREATE TABLE IF NOT EXISTS`), self-guard по
        `sqlite_master`; повторный запуск — no-op. Старые таблицы/ID НЕ
        трогаются (D3). PG — no-op (SQLite-механизм). `user_version = 13`
        ставится ТОЛЬКО если текущая версия меньше 13 — шаг не понижает
        маркер уже применённых v14/v15 (монотонность)."""
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            ("schema_migrations",))
        if await cursor.fetchone() is None:
            await self.db.execute(_SCHEMA_MIGRATIONS_DDL)
            await self.db.commit()
            logger.info("[database] migration v13: schema_migrations book")
        cursor = await self.db.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        current = int(row[0]) if row is not None else 0
        if current < _SCHEMA_VERSION_SCHEMA_MIGRATIONS:
            await self.db.execute(
                f"PRAGMA user_version = {_SCHEMA_VERSION_SCHEMA_MIGRATIONS}")
            await self.db.commit()

    async def _migrate_task_jobs_v14(self) -> None:
        """v14 (`mca-01-tx-task-supervisor`, ADR-1027-3 D5/D10): durable-очередь
        фоновых задач `task_jobs` + 2 индекса (рамка §1.1.1).

        Аддитивно (`CREATE TABLE IF NOT EXISTS` + `CREATE INDEX IF NOT
        EXISTS`); self-guard по `sqlite_master`; повторный запуск — no-op.
        Старые таблицы/ID НЕ трогаются (mca-14 D3). PG — no-op. Фиксирует
        `PRAGMA user_version = 14` безусловно (прецедент v9…v13)."""
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            ("task_jobs",))
        if await cursor.fetchone() is None:
            await self.db.execute(_TASK_JOBS_DDL)
            await self.db.commit()
            logger.info("[database] migration v14: task_jobs durable queue")
        for ddl in _TASK_JOBS_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_TASK_JOBS}")
        await self.db.commit()

    async def _migrate_mca_events_v15(self) -> None:
        """v15 (`mca-13-event-contract`, ADR-1027-2 D4/D11): durable-стор
        терминальных событий `mca_events` + `mca_event_aggregates` + 4 индекса
        (рамка §1.1.2). Единственный store телеметрии (второй запрещён).

        Аддитивно (`CREATE TABLE IF NOT EXISTS`); self-guard по
        `sqlite_master`; повторный запуск — no-op. Старые таблицы/ID НЕ
        трогаются. PG — no-op. Фиксирует `PRAGMA user_version = 15`."""
        for table, ddl in (("mca_events", _MCA_EVENTS_DDL),
                           ("mca_event_aggregates",
                            _MCA_EVENT_AGGREGATES_DDL)):
            cursor = await self.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table,))
            if await cursor.fetchone() is None:
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v15: %s", table)
        for ddl in _MCA_EVENTS_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_MCA_EVENTS}")
        await self.db.commit()

    async def _smart_messages_columns(self) -> set:
        """Имена колонок `smart_messages` (guard для ALTER ADD COLUMN)."""
        cursor = await self.db.execute("PRAGMA table_info(smart_messages)")
        return {r["name"] for r in await cursor.fetchall()}

    async def count_duplicate_identity_rows(self, chat_id: int | None = None) -> int:
        """Число legacy live-групп с дублем `(chat_id, tg_message_id)`.

        Нужен для duplicate pre-check v16 (ADR-1027-4 D7): при наличии дублей
        partial UNIQUE НЕ создаётся (иначе миграция упала бы), эмитится WARN
        `duplicate_identity_rows`; старые записи сохраняются. Устойчиво к
        усечённой synthetic-legacy без `import_key` (тогда живых/импортных
        различий нет — считаем по всем строкам с tg_message_id).

        MCA-15 (T-4925, ADR-1028-12 D2): аддитивный `chat_id` — dedup-проверка
        области измерения; None → глобальная проверка (прежнее поведение)."""
        cols = await self._smart_messages_columns()
        where = ("WHERE tg_message_id IS NOT NULL AND import_key IS NULL"
                 if "import_key" in cols
                 else "WHERE tg_message_id IS NOT NULL")
        params: list = []
        if chat_id is not None:
            where += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(
            "SELECT COUNT(*) AS c FROM ("
            f"SELECT chat_id, tg_message_id FROM smart_messages {where} "
            "GROUP BY chat_id, tg_message_id HAVING COUNT(*) > 1)",
            tuple(params))
        row = await cursor.fetchone()
        return int(row["c"]) if row is not None else 0

    async def _migrate_message_identity_v16_backfill(self,
                                                     has_import_key: bool) -> None:
        """Bounded/resumable backfill (ADR-1027-4 D3/D7).

        Guard `sent_at_source IS NULL` → повторный прогон no-op; обрабатывается
        пачками. Импорт: `sent_at=timestamp` (`import_date`), namespace/record
        id. Live-legacy: `sent_at=NULL` (`legacy_unverified`) — `timestamp`
        НЕ переносится (это время записи, не события). Для усечённой
        synthetic-legacy без `import_key` все строки трактуются как live."""
        if has_import_key:
            while True:
                cursor = await self.db.execute(
                    "UPDATE smart_messages SET "
                    "source_kind='import', namespace=?, "
                    "source_record_id='k:'||import_key, "
                    "sent_at=timestamp, sent_at_source='import_date', "
                    "reply_to_kind='export' "
                    "WHERE import_key IS NOT NULL AND sent_at_source IS NULL "
                    "AND id IN (SELECT id FROM smart_messages "
                    "WHERE import_key IS NOT NULL AND sent_at_source IS NULL "
                    "LIMIT ?)",
                    (_LEGACY_IMPORT_NAMESPACE,
                     _MESSAGE_IDENTITY_BACKFILL_BATCH))
                await self.db.commit()
                if cursor.rowcount <= 0:
                    break
        live_where = "import_key IS NULL" if has_import_key else "1 = 1"
        while True:
            cursor = await self.db.execute(
                "UPDATE smart_messages SET "
                "source_kind='live', sent_at=NULL, ingested_at=NULL, "
                f"sent_at_source='legacy_unverified' WHERE {live_where} "
                "AND sent_at_source IS NULL "
                "AND id IN (SELECT id FROM smart_messages "
                f"WHERE {live_where} AND sent_at_source IS NULL LIMIT ?)",
                (_MESSAGE_IDENTITY_BACKFILL_BATCH,))
            await self.db.commit()
            if cursor.rowcount <= 0:
                break

    async def _migrate_message_identity_v16(self) -> None:
        """v16 (`mca-03-message-identity`, ADR-1027-4 D3/D7/D11): логическая
        идентичность `(chat_id, tg_message_id)`, поля времени/ролей, версии,
        mapping `chat_id`.

        Аддитивно (`ALTER ADD COLUMN` под guard `PRAGMA table_info` +
        `CREATE ... IF NOT EXISTS`); self-guard; повторный прогон — no-op.
        Старые `id`/`timestamp`/FTS сохраняются. PG — no-op. Duplicate
        pre-check перед partial UNIQUE; backfill bounded/resumable."""
        cols = await self._smart_messages_columns()
        for name, decl in _MESSAGE_IDENTITY_COLUMNS:
            if name not in cols:
                await self.db.execute(
                    f"ALTER TABLE smart_messages ADD COLUMN {name} {decl}")
        await self.db.commit()
        for table, ddl in (("message_source_records",
                            _MESSAGE_SOURCE_RECORDS_DDL),
                           ("message_revisions", _MESSAGE_REVISIONS_DDL),
                           ("chat_id_migrations", _CHAT_ID_MIGRATIONS_DDL)):
            cursor = await self.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table,))
            if await cursor.fetchone() is None:
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v16: %s", table)
        for ddl in (_MESSAGE_IDENTITY_INDEX_DDL
                    + _SMART_MESSAGES_IDENTITY_INDEX_DDL):
            await self.db.execute(ddl)
        await self.db.commit()
        duplicates = await self.count_duplicate_identity_rows()
        has_import_key = "import_key" in cols
        if duplicates:
            # WARN через контракт MCA-13 + структурный лог; UNIQUE не создаётся.
            from services import message_identity as _mi
            _mi.emit_duplicate_identity_warning(duplicates)
        if not duplicates and has_import_key:
            await self.db.execute(_SMART_MESSAGES_LIVE_UNIQUE_DDL)
            await self.db.commit()
        await self._migrate_message_identity_v16_backfill(has_import_key)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_MESSAGE_IDENTITY}")
        await self.db.commit()

    async def _migrate_quote_metadata_v38(self) -> None:
        """v38 (EVOL-015): полные метаданные цитаты `smart_messages`.

        Аддитивно (`ALTER ADD COLUMN` под guard `PRAGMA table_info`);
        self-guard; повторный прогон — no-op. PG — no-op (memory-контур
        SQLite-only). Backfill НЕ требуется: старые строки без quote-
        метаданных = честный unknown (задним числом цитаты не дорисовываются,
        история не «подтверждается» ретроспективно)."""
        cols = await self._smart_messages_columns()
        for name, decl in _QUOTE_METADATA_COLUMNS:
            if name not in cols:
                await self.db.execute(
                    f"ALTER TABLE smart_messages ADD COLUMN {name} {decl}")
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_QUOTE_METADATA}")
        await self.db.commit()

    async def _migrate_prompt_journal_v39(self) -> None:
        """v39 (EVOL-016): книга схемы журнала версий/активаций промптов.

        Данных в SQLite нет: prompt_revisions/prompt_activations живут в
        PostgreSQL (тот же контур долговечности, что bot_settings). DDL —
        дословно в pg_db.DDL_STATEMENTS: выполняет PgDatabase.init() при
        старте (CREATE TABLE/INDEX IF NOT EXISTS, повтор — no-op); ленивый
        prompt_release_policy.ensure_journal остаётся совместимым путём
        (те же выражения). Защитная ветка не нужна: SQLite-таблиц с этими
        именами не существует по построению (PG-only, ничего их не создаёт).
        PG-down не блокирует фиксацию версии (как v35). Откат: cold git
        revert (таблицы инертны, старый код их не читает)."""
        logger.info(
            "[database] migration v39: prompt journal PG-only — SQLite "
            "no-op (DDL применяет PgDatabase.init/ensure_journal)")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_PROMPT_JOURNAL}")
        await self.db.commit()

    async def _migrate_meme_quota_v40(self) -> None:
        """v40 (EVOL-014): журнал суточной квоты инициативных мемов.

        Аддитивно: две новые таблицы (`meme_initiative_reservation`,
        `meme_initiative_attempt`) + два индекса. DDL — дословно в
        модуле-владельце `services.meme_initiative` (`SCHEMA_DDL_SQLITE`:
        `CREATE TABLE/INDEX IF NOT EXISTS`); шаг применяет именно его, второй
        копии выражений здесь нет — иначе схема разъехалась бы молча.
        Повтор и legacy-БД, где таблицы уже созданы тестами, — no-op.
        Существующие строки не UPDATE/DELETE-ятся; backfill не нужен
        (пустой журнал = честный «расхода нет»).

        PG — no-op: журнала квоты на PostgreSQL нет (журнал — SQLite-файл
        рядом с сообщениями; `SqliteQuotaLedger` открывается по пути БД).
        Таблицы в `pg_db.DDL_STATEMENTS` НЕ регистрируются: пустые PG-таблицы
        ничего не читает, и они выдавали бы несуществующую поддержку PG.
        Откат: cold git revert (таблицы инертны, код v39 их не читает)."""
        from services import meme_initiative as meme
        for statement in meme.SCHEMA_DDL_SQLITE:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v40: %s, %s",
                    meme.RESERVATION_TABLE, meme.ATTEMPT_TABLE)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_MEME_QUOTA}")
        await self.db.commit()

    async def _migrate_publish_claim_v41(self) -> None:
        """v41 (INIT-COORD): бронь публикации `chat_publish_claim`.

        Аддитивно: одна новая таблица (PK `chat_id`), без индексов и без
        backfill. DDL — дословно в модуле-владельце
        (`services.publication_coordination.CLAIM_DDL_SQLITE`); шаг применяет
        именно его, второй копии выражений здесь нет. Повтор и legacy-БД, где
        таблица уже создана тестами, — no-op. Существующие строки не
        UPDATE/DELETE-ятся; пустая таблица = честное «броней нет».

        PG — no-op: состояние отправки живёт в операционной SQLite рядом с
        журналом выводов. Откат: cold git revert (таблица инертна)."""
        from services import publication_coordination as pub
        for statement in pub.CLAIM_DDL_SQLITE:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v41: %s", pub.CLAIM_TABLE)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_PUBLISH_CLAIM}")
        await self.db.commit()

    async def _migrate_slot_claims_v42(self) -> None:
        """v42 (UNIFIED-REPLY UR-C-SCHED, arch contract §4.2): бронь
        слотов расписания `slot_claims`.

        Аддитивно: одна новая таблица (PK kind+chat_id+local_date+
        local_slot) + 1 индекс, без backfill. DDL — дословно в модуле-
        владельце механизма (`services.slot_claims.SLOT_CLAIMS_DDL_
        SQLITE`); шаг применяет именно его, второй копии выражений здесь
        нет. Повтор и legacy-БД, где таблица уже создана тестами, —
        no-op. Существующие строки не UPDATE/DELETE-ятся; пустая таблица
        = честное «слотов не бранилось».

        PG — no-op: расписание живёт в операционной SQLite рядом с
        summary_runs. Откат: cold git revert (таблица инертна)."""
        from services import slot_claims
        for statement in slot_claims.SLOT_CLAIMS_DDL_SQLITE:
            await self.db.execute(statement)
        for statement in slot_claims._SLOT_CLAIMS_INDEX_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v42: %s",
                    slot_claims.SLOT_CLAIMS_TABLE)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SLOT_CLAIMS}")
        await self.db.commit()

    async def _migrate_entity_canonical_v43(self) -> None:
        """v43 (EPIC-MEMORY-COGNITIVE-02 / MEMORY-02, contracts §5.1):
        таблица канонической идентичности `mca_entity_canonical`.

        Аддитивно: одна новая таблица (PK chat_id+entity_type+member_node_id) +
        частичный UNIQUE инварианта ID-11 (один узел ↔ не более одной активной
        устойчивой идентичности, один `stable_value` ↔ один узел) + индекс
        `(chat_id, canonical_node_id)`. DDL — дословно в модуле-владельце
        (`services.entity_resolver.ENTITY_CANONICAL_DDL_SQLITE` /
        `ENTITY_CANONICAL_INDEX_DDL`); шаг применяет именно его, второй копии
        выражений здесь нет. Существующие `nodes`/`edges`/`graph_facts` не
        меняются, backfill не выполняется (засев `B2-0` — отдельный
        идемпотентный шаг §5.3), повтор — no-op.

        PG — no-op: контур памяти SQLite-only (как v28/v30). Обратимость
        поведенческая: старый код таблицу не читает, все обращения стоят за
        гейтом `MCA_MEMORY_IDENTITY_ENABLED` (default OFF), поэтому cold git
        revert безопасен и `DROP` не требуется."""
        from services import entity_resolver
        for statement in entity_resolver.ENTITY_CANONICAL_DDL_SQLITE:
            await self.db.execute(statement)
        for statement in entity_resolver.ENTITY_CANONICAL_INDEX_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v43: %s",
                    entity_resolver.ENTITY_CANONICAL_TABLE)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_ENTITY_CANONICAL}")
        await self.db.commit()

    async def _migrate_communities_v44(self) -> None:
        """v44 (EPIC-MEMORY-COGNITIVE-02 / MEMORY-07, contracts §5.1):
        таблицы семантических сообществ `mca_community_builds` /
        `mca_community_members`.

        Аддитивно: реестр сборок (PK `build_id`, индекс
        `(chat_id, status, started_at DESC)`) + версионное членство
        (PK `(chat_id, build_id, community_id, node_id)` + индексы по узлу и
        по сообществу), без backfill. DDL — дословно в модуле-владельце
        (`services.memory_communities.COMMUNITY_BUILDS_DDL_SQLITE` /
        `COMMUNITY_MEMBERS_DDL_SQLITE` / `COMMUNITY_INDEX_DDL`); шаг
        применяет именно его, второй копии выражений здесь нет. v43
        (`mca_entity_canonical`) не трогается: шаг её не читает и не требует,
        существующие `nodes`/`edges`/`graph_facts` не меняются.

        Повтор, legacy-БД и частично созданный набор объектов — no-op
        (`CREATE ... IF NOT EXISTS`). Шаг применяется безусловно при старте:
        при выключенном гейте `MCA_MEMORY_COMMUNITIES_ENABLED` таблицы
        существуют и инертны (пустая сборка = честное «сообществ не
        строилось»).

        PG — no-op: контур памяти SQLite-only (как v28/v30). Обратимость
        поведенческая: старый код таблиц не читает, `DROP` не требуется."""
        from services import memory_communities
        for statement in memory_communities.COMMUNITY_BUILDS_DDL_SQLITE:
            await self.db.execute(statement)
        for statement in memory_communities.COMMUNITY_MEMBERS_DDL_SQLITE:
            await self.db.execute(statement)
        for statement in memory_communities.COMMUNITY_INDEX_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v44: %s, %s",
                    memory_communities.COMMUNITY_BUILDS_TABLE,
                    memory_communities.COMMUNITY_MEMBERS_TABLE)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_MEMORY_COMMUNITIES}")
        await self.db.commit()

    async def _migrate_voice_transcript_v45(self) -> None:
        """v45 (VMQ-ONTO-01 / VMQ-V, VOICE-01 P0): версия расшифровки.

        Аддитивно (`ALTER ADD COLUMN` под guard `PRAGMA table_info`) в
        `smart_messages`: `transcript_status` ('': не STT-строка),
        `transcript_revision` (монотонная версия СОДЕРЖИМОГО), `transcript_updated_at`,
        `transcript_reason` (нормализованная причина отказа/отсутствия).
        Второго медиа-реестра и второй таблицы нет: source-ref — существующая
        пара `(chat_id, tg_message_id)`.

        Backfill НЕ требуется: пустой статус = честное «STT не сохранял
        результат», а не «готово». Существующие строки не UPDATE/DELETE-ятся,
        поведение прежнее, повтор и legacy-БД — no-op. PG — no-op (контур
        сообщений SQLite-only). Обратимость: cold git revert, колонки инертны.
        """
        cols = await self._smart_messages_columns()
        added = []
        for name, decl in _VOICE_TRANSCRIPT_COLUMNS:
            if name in cols:
                continue
            await self.db.execute(
                f"ALTER TABLE smart_messages ADD COLUMN {name} {decl}")
            added.append(name)
        await self.db.commit()
        logger.info("[database] migration v45: smart_messages transcript "
                    "columns (added=%s)", added or "-")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_VOICE_TRANSCRIPT}")
        await self.db.commit()

    async def _migrate_lesson_semantic_v46(self) -> None:
        """v46 (MOD-ACL-UX-01 amendment, 09.11.2026): семантический контракт.

        Аддитивно к `mca_lessons`: confirmation_count, independent_sources,
        origin_kind, semantic_rule_key, semantic_scope_key, temporal_rank,
        superseded_at, semantic_confidence, contradiction_count,
        applicability_version. Плюс таблица
        `mca_lessons_semantic_templates` с сидом закрытого каталога.

        Идемпотентно: `ALTER ADD COLUMN` под guard `PRAGMA table_info`,
        `CREATE TABLE IF NOT EXISTS`, `INSERT OR IGNORE` по UNIQUE
        (lesson_type, rule_key). Backfill НЕТ: старые уроки получают
        origin_kind=NULL / rank=1.0 / 0 подтверждений — честное «источник
        неизвестен», а не выдуманная семантика. Повтор — no-op, PG — no-op
        (память SQLite-only). Откат — cold git revert (поля инертны)."""
        from services import mca_experience as experience
        cursor = await self.db.execute("PRAGMA table_info(mca_lessons)")
        cols = {r["name"] for r in await cursor.fetchall()}
        added: list[str] = []
        if cols:
            for name, decl in experience._LESSON_SEMANTIC_COLUMNS:
                if name in cols:
                    continue
                await self.db.execute(
                    f"ALTER TABLE mca_lessons ADD COLUMN {name} {decl}")
                added.append(name)
        await self.db.execute(experience.LESSON_SEMANTIC_TEMPLATES_DDL)
        seeded = 0
        for row in experience.canonical_template_seed_rows(int(time.time())):
            cursor = await self.db.execute(
                "INSERT OR IGNORE INTO mca_lessons_semantic_templates "
                "(template_id, lesson_type, rule_key, template_text, "
                "scope_pattern, origin_kinds, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", tuple(row))
            seeded += int(cursor.rowcount or 0)
        await self.db.commit()
        logger.info("[database] migration v46: lesson semantic columns "
                    "(added=%s, templates_seeded=%d)", added or "-", seeded)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_LESSON_SEMANTIC}")
        await self.db.commit()

    async def _migrate_semantic_schedule_v47(self) -> None:
        """v47 (QND-NONDET §1): durable пер-чатовое расписание проверки.

        Одна аддитивная таблица `semantic_schedule` (DDL — в модуле-владельце,
        `CREATE TABLE IF NOT EXISTS` + индекс) и ничего больше: существующие
        таблицы не меняются, ни одного UPDATE/DELETE/backfill.

        Идемпотентно (повтор — no-op), PG — no-op (операционная SQLite).
        Откат поведенческий: старый код таблицу не читает."""
        from services import semantic_schedule
        await self.db.execute(semantic_schedule.SEMANTIC_SCHEDULE_DDL_SQLITE)
        for statement in semantic_schedule.SEMANTIC_SCHEDULE_INDEX_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v47: semantic_schedule table ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SEMANTIC_SCHEDULE}")
        await self.db.commit()

    async def _migrate_random_batch_provenance_v48(self) -> None:
        """v48 (QRNG P1, QAN-REC PROV-02/KEY-01..04; arch §3 D2): две
        аддитивные nullable-колонки `mca_random_batches`
        (`config_fingerprint`, `external_ref`).

        Аддитивно (`ALTER TABLE ADD COLUMN` под guard `PRAGMA table_info`),
        НИ ОДНОГО UPDATE/DELETE существующих строк (backfill fingerprint
        делает сервис при известном действующем ключе — у миграции его нет),
        повтор — no-op, PG — no-op (random-стора в pg_db нет). Старый код
        колонки не читает (cold rollback-safe). Фиксирует
        `PRAGMA user_version = 48`."""
        if not await self._table_exists("mca_random_batches"):
            # v27 создаёт таблицу раньше; на частично-мигрированной БД без неё
            # шаг честно no-op (колонки появятся вместе с таблицей).
            await self.db.execute(
                f"PRAGMA user_version = "
                f"{_SCHEMA_VERSION_RANDOM_BATCH_PROVENANCE}")
            await self.db.commit()
            return
        cols = await self._table_columns("mca_random_batches")
        for name, decl in _RANDOM_BATCHES_PROVENANCE_COLUMNS:
            if name in cols:
                continue
            await self.db.execute(
                f"ALTER TABLE mca_random_batches ADD COLUMN {name} {decl}")
            logger.info("[database] migration v48: random_batches.%s added",
                        name)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_RANDOM_BATCH_PROVENANCE}")
        await self.db.commit()

    async def _migrate_random_funnel_v68(self) -> None:
        """v68 (VMQ-ONTO-01 S-03): durable QAN run-funnel aggregate table.

        Additive only (`CREATE TABLE/INDEX IF NOT EXISTS`; DDL owned by
        `services.mca_exploration`), existing tables/events are not rewritten;
        repeated initialization is a no-op; PG — no-op."""
        from services import mca_exploration
        for statement in mca_exploration.RANDOM_FUNNEL_DDL_SQLITE_STATEMENTS:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v68: random funnel ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_RANDOM_FUNNEL}")
        await self.db.commit()

    async def _migrate_ibm_bit_pool_v67(self) -> None:
        """v67 (VMQ-ONTO-01 Q-05/Q-06): отдельный IBM-пул измеренных битов и
        журнал атомарных claims по полным bit ranges.

        Строго аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS`, DDL — в модуле-
        владельце `services.mca_random_source`), существующие таблицы/строки
        не меняются; повтор — no-op; PG — no-op (операционный SQLite-пул).
        Откат поведенческий: старый код таблицы не читает."""
        from services import mca_random_source
        for statement in mca_random_source.IBM_POOL_DDL_SQLITE_STATEMENTS:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v67: IBM bit pool/claims ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_IBM_BIT_POOL}")
        await self.db.commit()

    async def _migrate_self_diag_samples_v49(self) -> None:
        """v49 (SELF-DIAG-01 D6, `SD1-D6-20`): таблица derived-срезов
        `self_diag_samples` (+ индекс `ts`).

        Аддитивно: одна новая таблица, ни одной правки существующих таблиц,
        ни одного UPDATE/DELETE/backfill. DDL — дословно в модуле-владельце
        (`services.self_diag_samples.SELF_DIAG_SAMPLES_DDL_SQLITE`), шаг
        применяет именно его; второй копии выражений здесь нет. Повтор и
        legacy-БД — no-op (`CREATE ... IF NOT EXISTS`).

        PG — no-op: числовой ряд операционной SQLite. Откат поведенческий:
        старый код таблицу не читает, `user_version=49` не мешает старому
        раннеру (он применяет только шаги выше текущей версии)."""
        from services import self_diag_samples
        await self.db.executescript(
            self_diag_samples.SELF_DIAG_SAMPLES_DDL_SQLITE)
        for statement in self_diag_samples.SELF_DIAG_SAMPLES_INDEX_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v49: %s table ready",
                    self_diag_samples.SELF_DIAG_SAMPLES_TABLE)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SELF_DIAG_SAMPLES}")
        await self.db.commit()

    async def _migrate_factcheck_run_link_v50(self) -> None:
        """v50 (FCT-S6 U1, D-S6-1): сшивка прогона и сохранение провенанса.

        Аддитивно, без UPDATE/DELETE/backfill существующих строк:

        * `mca_factcheck_runs.correlation_id TEXT` — тот же id, что
          `pipeline_run_id` событий и `mca_bot_outputs.correlation_id`;
          индекс `idx_mca_factcheck_runs_correlation` для выборки/join;
        * `mca_factcheck_evidence.evidence_id TEXT` (ev-N текущего прогона),
          `opened INTEGER`, `strength TEXT` (колонка `relation` существует
          с v33 и теперь реально заполняется).

        Идемпотентно (`PRAGMA table_info`-guard), повтор — no-op, PG — no-op
        (числовой SQLite-ряд). Старый код колонки не читает — cold revert
        безопасен.

        Откат (ручной, документирован в evidence):
        `DROP INDEX idx_mca_factcheck_runs_correlation;`
        `ALTER TABLE mca_factcheck_runs DROP COLUMN correlation_id;`
        `ALTER TABLE mca_factcheck_evidence DROP COLUMN evidence_id/opened/strength;`
        затем `PRAGMA user_version = 49`. Данные строк не меняются."""
        if await self._table_exists("mca_factcheck_runs"):
            cols = await self._table_columns("mca_factcheck_runs")
            for name, decl in _FACTCHECK_RUN_LINK_COLUMNS:
                if name in cols:
                    continue
                await self.db.execute(
                    f"ALTER TABLE mca_factcheck_runs ADD COLUMN {name} {decl}")
                logger.info("[database] migration v50: factcheck_runs.%s added",
                            name)
            await self.db.execute(_MCA_FACTCHECK_RUN_CORRELATION_INDEX_DDL)
        if await self._table_exists("mca_factcheck_evidence"):
            cols = await self._table_columns("mca_factcheck_evidence")
            for name, decl in _FACTCHECK_EVIDENCE_LINK_COLUMNS:
                if name in cols:
                    continue
                await self.db.execute(
                    "ALTER TABLE mca_factcheck_evidence ADD COLUMN "
                    f"{name} {decl}")
                logger.info("[database] migration v50: factcheck_evidence.%s "
                            "added", name)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_FACTCHECK_RUN_LINK}")
        await self.db.commit()

    async def _migrate_memory_topics_v51(self) -> None:
        """v51 (LP-11-A TOPIC-REGISTRY): реестр тем + ссылки на эпизоды.

        Аддитивно: две новые таблицы и 4 индекса, ни одной правки
        `nodes`/`edges`/`smart_messages`/`mca_episodes`, ни одного
        UPDATE/DELETE/backfill. DDL — дословно в модуле-владельце
        (`services.memory_topics`), шаг применяет именно его.

        Повтор и legacy-БД — no-op (`CREATE ... IF NOT EXISTS`). PG — no-op:
        операционный SQLite-реестр. Откат поведенческий: старый код таблицы
        не читает; полный откат — `DROP TABLE mca_topic_links; DROP TABLE
        mca_topics; PRAGMA user_version = 50;` (данные истории не трогаются).
        """
        from services import memory_topics
        await self.db.executescript(
            memory_topics.MCA_TOPICS_DDL_SQLITE)
        await self.db.executescript(
            memory_topics.MCA_TOPIC_LINKS_DDL_SQLITE)
        for statement in memory_topics.MCA_TOPIC_INDEX_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v51: %s/%s tables ready",
                    memory_topics.MCA_TOPICS_TABLE,
                    memory_topics.MCA_TOPIC_LINKS_TABLE)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_MEMORY_TOPICS}")
        await self.db.commit()

    async def _migrate_action_grants_v52(self) -> None:
        """v52 (EPIC-LIVING-PERSONALITY v0.6 §3/§5.3/§6.2/§7.6/§9.1).

        Аддитивно: `action_grants` (durable server grants),
        `action_grant_usages` (идемпотентное потребление),
        `action_control_state` (emergency stop),
        `action_control_audit` (аудит stop/clear) и
        `action_managed_actions` (отменяемые managed actions) + индексы.
        Ни одной правки существующих таблиц, ни UPDATE/DELETE/backfill.
        DDL — дословно в модуле-владельце (`services.action_grants`), шаг
        применяет именно его. Повтор/legacy-БД — no-op
        (`CREATE ... IF NOT EXISTS`). PG — no-op (операционный SQLite-реестр).
        Откат поведенческий: старый код таблицы не читает; полный откат —
        DROP пяти таблиц + `PRAGMA user_version = 51`.
        """
        from services import action_grants
        for statement in action_grants.ACTION_GRANTS_DDL_SQLITE:
            await self.db.execute(statement)
        for statement in action_grants.ACTION_GRANTS_INDEX_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info(
            "[database] migration v52: %s/%s/%s/%s/%s tables ready",
            action_grants.ACTION_GRANTS_TABLE,
            action_grants.ACTION_GRANT_USAGES_TABLE,
            action_grants.ACTION_CONTROL_TABLE,
            action_grants.ACTION_CONTROL_AUDIT_TABLE,
            action_grants.ACTION_MANAGED_ACTIONS_TABLE)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_ACTION_GRANTS}")
        await self.db.commit()

    async def _migrate_shop_v53(self) -> None:
        """v53 (EPIC-SHOP-01): durable store магазина.

        Аддитивно: ``shop_orders``, ``shop_order_events``, ``shop_ledger``,
        ``shop_idempotency``, ``shop_refund_tx_bindings``,
        ``shop_moderation_pricing_reservations`` (shop schema revision 54,
        2.58.342) and per-order
        ``shop_moderation_pricing_reservation_contributions`` (revision 55)
        + индексы. Таблицы grants (v52) не трогаются, backfill нет.
        Идемпотентно (``CREATE ... IF NOT EXISTS``); откат —
        ``DROP TABLE shop_idempotency; DROP TABLE shop_ledger;
        DROP TABLE shop_order_events; DROP TABLE shop_orders;
        PRAGMA user_version = 52;``. Новые reservation-таблицы аддитивны и
        старым кодом не читаются: rollback оставляет их, безопасно.
        """
        from services import shop_store
        for statement in shop_store.SHOP_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v53: shop durable tables ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SHOP}")
        await self.db.commit()

    async def _migrate_managed_directives_v54(self) -> None:
        """v54 (EPIC-LIVING-PERSONALITY v0.6 §6): durable managed directives.

        Аддитивно: `action_directives` (определение/состояние директивы),
        `action_directive_steps` (per-step/resume/lease),
        `action_directive_events` (устойчивый dedup событий) и
        `action_directive_audit` (аудит жизненного цикла/шагов) + индексы.
        Ни одной правки существующих таблиц, ни UPDATE/DELETE/backfill.
        DDL — дословно в модуле-владельце (`services.managed_directives`),
        шаг применяет именно его. Повтор/legacy-БД — no-op
        (`CREATE ... IF NOT EXISTS`). PG — no-op (операционный SQLite-реестр).
        Откат: DROP четырёх таблиц + `PRAGMA user_version = 53`; старый код
        таблицы не читает. v53 (shop) в итоговой ветке применяется до v54.
        """
        from services import managed_directives
        for statement in managed_directives.ACTION_DIRECTIVES_DDL_SQLITE:
            await self.db.execute(statement)
        for statement in managed_directives.ACTION_DIRECTIVES_INDEX_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info(
            "[database] migration v54: %s/%s/%s/%s tables ready",
            managed_directives.ACTION_DIRECTIVES_TABLE,
            managed_directives.ACTION_DIRECTIVE_STEPS_TABLE,
            managed_directives.ACTION_DIRECTIVE_EVENTS_TABLE,
            managed_directives.ACTION_DIRECTIVE_AUDIT_TABLE)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_MANAGED_DIRECTIVES}")
        await self.db.commit()

    async def _migrate_shop_votes_v55(self) -> None:
        """v55 (EPIC-LIVING-PERSONALITY §7/§8.1): нативные голосования.

        Аддитивно: ``shop_votes`` (durable lifecycle опроса),
        ``shop_vote_ballots`` (проверяемые голоса), ``shop_vote_events``
        (аудит), ``shop_moderation_rules`` (длительные правила удаления) и
        ``shop_checkout_sessions`` (семантический сеанс покупки) + индексы.
        Ни одной правки v52/v53, ни UPDATE/DELETE/backfill. DDL — дословно в
        модуле-владельце (``services.shop_votes``). Повтор/legacy-БД — no-op
        (``CREATE ... IF NOT EXISTS``); PG — no-op. Откат поведенческий: старый
        код таблицы не читает; полный откат — DROP пяти таблиц +
        ``PRAGMA user_version = 54``.
        """
        from services import shop_votes
        for statement in shop_votes.SHOP_VOTES_DDL_ALL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v55: shop vote tables ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SHOP_VOTES}")
        await self.db.commit()

    async def _migrate_image_credits_v56(self) -> None:
        """v56 (IMAGE-STARS-CREDITS-20261107): кредитный ledger генераций.

        Аддитивно: ``image_credit_lots`` (начисления по order/charge),
        ``image_credit_reservations`` (атомарные free/paid резервы) и
        ``image_free_usage`` (персональная суточная квота) + индексы.
        Существующие таблицы (shop v53, grants v52) не меняются, backfill
        нет. Идемпотентно (``CREATE ... IF NOT EXISTS``). Поведенческий
        откат: старый код таблицы не читает; схема удаляется только вместе
        с ``PRAGMA user_version = 55``.
        """
        from services import image_credits
        for statement in image_credits.IMAGE_CREDITS_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v56: image credit ledger ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_IMAGE_CREDITS}")
        await self.db.commit()

    async def _migrate_shop_avatar_v57(self) -> None:
        """v57 (EPIC-LIVING-PERSONALITY §8.2-8.3): durable avatar sessions.

        Additive only: ``shop_avatar_sessions`` (source/baseline refs, applied
        photo identity, paid window, restore state) and
        ``shop_avatar_events`` (append-only audit) + two indexes.  DDL lives
        in the owner module ``services.shop_avatar``; this step applies it
        verbatim.  No existing shop/grants table is changed, no backfill is
        required, a repeat run is a no-op (``CREATE ... IF NOT EXISTS``), and
        old code does not read these tables (cold revert is safe).
        Assembled v57 rollback: DROP the two tables + ``PRAGMA user_version = 56``.
        """
        from services import shop_avatar
        for statement in shop_avatar.SHOP_AVATAR_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v57: avatar sessions/events ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SHOP_AVATAR}")
        await self.db.commit()

    async def _migrate_shop_panel_drafts_v58(self) -> None:
        """v58 (SHOP-INTERFACE-LIFECYCLE-01): durable panel checkout drafts.

        Additive only: ``shop_panel_drafts`` + two indexes.  DDL lives in the
        owner module ``services.shop_panel_store``; this step applies it
        verbatim.  No existing table/row is changed, a repeat run is a no-op,
        and old code does not read the table (cold revert safe).
        """
        from services import shop_panel_store
        for statement in shop_panel_store.SHOP_PANEL_DRAFTS_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v58: shop panel drafts ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SHOP_PANEL_DRAFTS}")
        await self.db.commit()

    async def _migrate_shop_vote_policy_v60(self) -> None:
        """v60 adaptive voting: additive policy fixation and immutability.

        The same statements are applied idempotently by
        ``ShopVoteStore.ensure_schema``; this migration keeps the durable
        version in step and runs before workers start.  Column existence is
        guarded by ``PRAGMA table_info`` because SQLite has no
        ``ADD COLUMN IF NOT EXISTS``.  No row is rewritten.
        """
        from services import shop_votes
        for statement in shop_votes.SHOP_VOTES_DDL_ALL:
            await self.db.execute(statement)
        for table, columns in (
                (shop_votes.SHOP_VOTES_TABLE,
                 shop_votes.SHOP_VOTES_ADDITIVE_COLUMNS),
                (shop_votes.SHOP_VOTE_BALLOTS_TABLE,
                 shop_votes.SHOP_VOTE_BALLOT_ADDITIVE_COLUMNS)):
            cursor = await self.db.execute(f"PRAGMA table_info({table})")
            existing = {str(row["name"]) if hasattr(row, "keys") else str(row[1])
                        for row in await cursor.fetchall()}
            for name, ddl in columns:
                if name not in existing:
                    await self.db.execute(
                        f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
        await self.db.execute(
            "CREATE INDEX IF NOT EXISTS idx_shop_votes_valid_until "
            "ON shop_votes(state, valid_until)")
        for statement in shop_votes.SHOP_VOTE_POLICY_TRIGGERS:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v60: adaptive vote policy ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SHOP_VOTE_POLICY}")
        await self.db.commit()

    async def _migrate_shop_panel_windows_v61(self) -> None:
        """v61 (SHOP-WINDOW-LIFECYCLE-02): current shop-window registry.

        Additive only: ``shop_panel_windows`` + one index.  The same DDL is
        applied idempotently by ``SQLitePanelDraftStore.ensure_schema``; this
        step keeps the durable version in sync before workers start.  No
        existing table/row is changed and the old code does not read it.
        """
        from services import shop_panel_store
        for statement in shop_panel_store.SHOP_PANEL_WINDOWS_DDL:
            await self.db.execute(statement)
        for statement in shop_panel_store.SHOP_PANEL_DRAFTS_SINGLE_ACTIVE_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v61: shop window registry ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SHOP_PANEL_WINDOWS}")
        await self.db.commit()

    async def _migrate_shop_window_deliveries_v66(self) -> None:
        """v66: additive per-recipient shop delivery + private-link tables."""
        from services import shop_panel_store
        for statement in shop_panel_store.SHOP_WINDOW_DELIVERIES_DDL:
            await self.db.execute(statement)
        await self.db.commit()
        logger.info("[database] migration v66: shop window deliveries ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SHOP_WINDOW_DELIVERIES}")
        await self.db.commit()

    async def _migrate_obligations_v62(self) -> None:
        """v62 (OBLIGATIONS-CORE): additive obligation identity + journal."""
        from services import obligation_effects
        await obligation_effects.apply_v62(self.db)
        cursor = await self.db.execute("PRAGMA user_version")
        current = int((await cursor.fetchone())[0])
        if current < _SCHEMA_VERSION_OBLIGATIONS:
            await self.db.execute(
                f"PRAGMA user_version = {_SCHEMA_VERSION_OBLIGATIONS}")
        await self.db.commit()
        logger.info(
            "[database] migration v62: obligation substrate ready")

    async def _migrate_obligation_effects_v63(self) -> None:
        """v63: install the additive effect-journal columns on existing v62 DBs."""
        from services import obligation_effects
        await obligation_effects.ensure_journal_schema(self.db)
        cursor = await self.db.execute("PRAGMA user_version")
        current = int((await cursor.fetchone())[0])
        if current < _SCHEMA_VERSION_OBLIGATION_EFFECTS:
            await self.db.execute(
                f"PRAGMA user_version = {_SCHEMA_VERSION_OBLIGATION_EFFECTS}")
        await self.db.commit()
        logger.info(
            "[database] migration v63: effect journal shape ready")

    async def _migrate_directive_event_content_v64(self) -> None:
        """v64: store matched event content on the durable occurrence row.

        Additive only: ``action_directive_events.content_json``. Reuses the
        owner DDL and its ``PRAGMA table_info`` guard, so it is idempotent on
        fresh and already-v63 databases and rewrites no existing row.
        """
        from services import managed_directives
        for statement in managed_directives.ACTION_DIRECTIVES_DDL_SQLITE:
            await self.db.execute(statement)
        await managed_directives.ensure_event_content_schema(self.db)
        await self.db.commit()
        cursor = await self.db.execute("PRAGMA user_version")
        current = int((await cursor.fetchone())[0])
        if current < _SCHEMA_VERSION_DIRECTIVE_EVENT_CONTENT:
            await self.db.execute(
                f"PRAGMA user_version = {_SCHEMA_VERSION_DIRECTIVE_EVENT_CONTENT}")
        await self.db.commit()
        logger.info(
            "[database] migration v64: directive event content ready")

    async def _migrate_incident_job_evidence_v65(self) -> None:
        """v65: preserve minimal linked-job outcomes on incident rows.

        Additive only: ``mca_incidents.job_evidence_json``. Guarded by
        ``PRAGMA table_info`` and idempotent on fresh/already-v64 databases;
        existing incident rows are not rewritten.
        """
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name='mca_incidents'")
        if await cursor.fetchone() is not None:
            cols = await self._table_columns("mca_incidents")
            if "job_evidence_json" not in cols:
                await self.db.execute(
                    "ALTER TABLE mca_incidents "
                    "ADD COLUMN job_evidence_json TEXT")
                logger.info(
                    "[database] migration v65: +mca_incidents.job_evidence_json")
        await self.db.commit()
        cursor = await self.db.execute("PRAGMA user_version")
        current = int((await cursor.fetchone())[0])
        if current < _SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE:
            await self.db.execute(
                f"PRAGMA user_version = {_SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE}")
        await self.db.commit()
        logger.info(
            "[database] migration v65: incident job evidence ready")

    async def _migrate_shop_claims_v59(self) -> None:
        """v59 (SHOP-CONFLICT-MODEL-01 A): claim/conflict primitives.

        Additive only: ``shop_service_claims``, ``shop_replacements`` and the
        partial unique exclusive-holder index.  DDL lives verbatim in
        ``services.shop_claims``; no existing table is altered, no backfill is
        performed, and a repeat run is a no-op.  The partial index is the
        physical race arbiter, so its presence and shape are asserted here
        (design risk #2); a degraded SQLite build fails startup instead of
        silently allowing two exclusive holders.
        """
        import sqlite3
        from services import shop_claims
        if sqlite3.sqlite_version_info < (3, 8, 0):  # pragma: no cover
            raise RuntimeError(
                "[database] SQLite 3.8+ is required for the v59 partial "
                f"unique claim index; found {sqlite3.sqlite_version}")
        for statement in shop_claims.SHOP_CLAIMS_DDL:
            await self.db.execute(statement)
        cursor = await self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' "
            "AND name='idx_shop_claim_exclusive_holder'")
        row = await cursor.fetchone()
        index_sql = str(row[0] or "") if row is not None else ""
        if ("WHERE" not in index_sql.upper()
                or "pending" not in index_sql
                or "held" not in index_sql):
            raise RuntimeError(
                "[database] v59 exclusive-claim partial index is missing or "
                "not partial; refusing to start without the race arbiter")
        await self.db.commit()
        logger.info("[database] migration v59: shop service claims ready")
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SHOP_CLAIMS}")
        await self.db.commit()

    async def append_factcheck_run_stage(self, *, correlation_id: str,
                                         stage: str, outcome: str,
                                         extra: dict | None = None) -> bool:
        """Дописать стадию в `stage_trace` прогона по correlation_id.

        FCT-S6 U1: `deliver` становится известен только после фактической
        отправки, поэтому run пишется до доставки, а трасса дополняется
        append-only строкой (вердикт/текст/evidence не меняются). FCT-902:
        ``extra`` — additive R17-safe якоря стадии (digest/размер без текста)."""
        if not correlation_id:
            return False

        async def _body(conn):
            cur = await conn.execute(
                "SELECT run_id, stage_trace FROM mca_factcheck_runs "
                "WHERE correlation_id = ? ORDER BY created_at DESC, run_id "
                "DESC LIMIT 1", (str(correlation_id),))
            row = await cur.fetchone()
            if row is None:
                return False
            try:
                trace = json.loads(row["stage_trace"] or "[]")
            except (TypeError, ValueError):
                trace = []
            if not isinstance(trace, list):
                trace = []
            entry = {"stage": str(stage), "outcome": str(outcome)}
            if isinstance(extra, dict):
                entry.update(_audit_redaction.mask_value(extra))
            trace.append(entry)
            await conn.execute(
                "UPDATE mca_factcheck_runs SET stage_trace = ?, "
                "updated_at = ? WHERE run_id = ?",
                (json.dumps(trace, ensure_ascii=False), int(time.time()),
                 row["run_id"]))
            return True

        return bool(await self.write_transaction(
            _body, op_name="append_factcheck_run_stage"))

    async def _graph_facts_columns(self) -> set:
        """Имена колонок `graph_facts` (guard для ALTER ADD COLUMN v17)."""
        cursor = await self.db.execute("PRAGMA table_info(graph_facts)")
        return {r["name"] for r in await cursor.fetchall()}

    # ── Раунд 10.27 (MCA Wave 1, `mca-04a-provenance-contract`, ADR-1027-6) ─
    # v17-хелперы записи. Во время миграции (initialize) прямые execute+commit
    # санкционированы (L-MCA14-3: раннер работает до старта писателей); в
    # рантайме доменные записи идут через `write_transaction` (`provenance.py`).

    async def _provenance_resolve_ref(self, *, store: str, entity_type: str,
                                      entity_id: str, chat_id=None,
                                      revision=None, tg_message_id=None,
                                      dataset_id=None, source_record_id=None,
                                      resolution=None, now: int) -> int | None:
        """Get-or-create SourceRef с дедупом по (store,type,id,chat,revision)."""
        await self.db.execute(
            "INSERT OR IGNORE INTO mca_source_refs (store, entity_type, "
            "entity_id, chat_id, revision, tg_message_id, dataset_id, "
            "source_record_id, resolution, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (str(store), str(entity_type), str(entity_id), chat_id, revision,
             tg_message_id, dataset_id, source_record_id, resolution, int(now)))
        cursor = await self.db.execute(
            "SELECT source_ref_id FROM mca_source_refs WHERE store = ? AND "
            "entity_type = ? AND entity_id = ? AND COALESCE(chat_id, -1) = "
            "COALESCE(?, -1) AND COALESCE(revision, '') = COALESCE(?, '')",
            (str(store), str(entity_type), str(entity_id), chat_id, revision))
        row = await cursor.fetchone()
        return int(row["source_ref_id"]) if row is not None else None

    async def _provenance_link(self, subject_ref_id: int, source_ref_id: int,
                               link_type: str, method: str, verification: str,
                               independence: str, now: int, *,
                               claim_key=None, basis=None, checks_json=None,
                               extractor_version=None) -> None:
        """Идемпотентная EvidenceLink (дедуп по объект+источник+тип+claim)."""
        await self.db.execute(
            "INSERT OR IGNORE INTO mca_evidence_links (subject_ref_id, "
            "source_ref_id, link_type, method, verification, independence, "
            "claim_key, extractor_version, basis, checks_json, established_at, "
            "created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (int(subject_ref_id), int(source_ref_id), str(link_type),
             str(method), str(verification), str(independence), claim_key,
             extractor_version, basis, checks_json, int(now), int(now)))

    async def _provenance_set_status(self, object_ref_id: int,
                                     origin_status: str, now: int) -> None:
        """Origin/конфликт/актуальность/покрытие объекта (1:1 с SourceRef)."""
        await self.db.execute(
            "INSERT OR REPLACE INTO mca_provenance_status (object_ref_id, "
            "origin_status, conflict_status, freshness_status, "
            "coverage_status, coverage_covered, coverage_total, "
            "extractor_version, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (int(object_ref_id), str(origin_status), "unknown", "unknown",
             "unknown", None, None, None, int(now)))

    async def _migrate_provenance_v17_backfill(self) -> None:
        """Bounded/resumable backfill v17 — **только прямые ссылки** (D6/A09).

        (1) объектный SourceRef + `mca_provenance_status` на каждый
        `graph_facts` (guard — отсутствие объектного SourceRef); `origin_status`
        = `original` **только** при сохранённом прямом источнике
        (`tg_message_id IS NOT NULL` → message SourceRef + `derived_from` +
        `verified`), иначе честный `unknown`. (2) существующие `source_ids`
        belief/paradigm → `derived_from` SourceRefs (dedup идемпотентен).
        Семантический поиск НЕ выполняется (ложный `original` запрещён)."""
        now = int(time.time())
        while True:
            cursor = await self.db.execute(
                "SELECT f.id AS id, f.chat_id AS chat_id, "
                "f.tg_message_id AS tg_message_id FROM graph_facts f "
                "WHERE NOT EXISTS (SELECT 1 FROM mca_source_refs r "
                "WHERE r.store = 'sqlite' AND r.entity_type = 'graph_fact' "
                "AND r.entity_id = CAST(f.id AS TEXT)) "
                "ORDER BY f.id LIMIT ?", (_PROVENANCE_BACKFILL_BATCH,))
            rows = await cursor.fetchall()
            if not rows:
                break
            for row in rows:
                fid = int(row["id"])
                chat_id = row["chat_id"]
                tg = row["tg_message_id"]
                obj_ref = await self._provenance_resolve_ref(
                    store="sqlite", entity_type="graph_fact",
                    entity_id=str(fid), chat_id=chat_id,
                    resolution="resolved", now=now)
                origin_status = "unknown"
                if tg is not None and obj_ref is not None:
                    msg_key = await self._smart_message_entity_id(
                        int(chat_id) if chat_id is not None else None, int(tg))
                    src_ref = await self._provenance_resolve_ref(
                        store="sqlite", entity_type="message",
                        entity_id=msg_key, chat_id=chat_id,
                        tg_message_id=int(tg), resolution="resolved", now=now)
                    if src_ref is not None:
                        await self._provenance_link(
                            obj_ref, src_ref, "derived_from",
                            "migration_backfill", "verified", "unknown", now,
                            basis="backfill: direct tg_message_id")
                        origin_status = "original"
                if obj_ref is not None:
                    await self._provenance_set_status(obj_ref, origin_status,
                                                      now)
            await self.db.commit()
        # (2) source_ids (belief/paradigm) → derived_from (идемпотентный dedup).
        # Guard: колонка `source_ids` (v8) может отсутствовать на усечённой
        # legacy-БД — тогда прямых id-источников нет, шаг честно no-op.
        cols = await self._graph_facts_columns()
        if "source_ids" not in cols:
            return
        cursor_id = 0
        while True:
            cursor = await self.db.execute(
                "SELECT id, chat_id, source_ids FROM graph_facts "
                "WHERE source_ids IS NOT NULL AND source_ids != '' AND id > ? "
                "ORDER BY id LIMIT ?",
                (cursor_id, _PROVENANCE_BACKFILL_BATCH))
            rows = await cursor.fetchall()
            if not rows:
                break
            for row in rows:
                cursor_id = int(row["id"])
                src_ids = _parse_source_ids(row["source_ids"])
                if not src_ids:
                    continue
                chat_id = row["chat_id"]
                obj_ref = await self._provenance_resolve_ref(
                    store="sqlite", entity_type="graph_fact",
                    entity_id=str(cursor_id), chat_id=chat_id,
                    resolution="resolved", now=now)
                if obj_ref is None:
                    continue
                for sid in src_ids:
                    if sid == cursor_id:
                        continue
                    ref = await self._provenance_resolve_ref(
                        store="sqlite", entity_type="graph_fact",
                        entity_id=str(sid), chat_id=chat_id,
                        resolution="resolved", now=now)
                    if ref is not None:
                        await self._provenance_link(
                            obj_ref, ref, "derived_from", "migration_backfill",
                            "verified", "unknown", now,
                            basis="backfill: source_ids")
            await self.db.commit()

    async def _smart_message_entity_id(self, chat_id, tg_message_id) -> str:
        """`entity_id` message-SourceRef: канонический `smart_messages.id`
        при наличии строки, иначе `tg:<tg_message_id>` (opaque, не смешивается
        с внутренним ID; TG-ID остаётся отдельным полем)."""
        if chat_id is not None and tg_message_id is not None:
            try:
                cursor = await self.db.execute(
                    "SELECT id FROM smart_messages WHERE chat_id = ? AND "
                    "tg_message_id = ? LIMIT 1", (int(chat_id),
                                                  int(tg_message_id)))
                row = await cursor.fetchone()
                if row is not None:
                    return str(int(row["id"]))
            except Exception:
                logger.debug("[database] smart_messages id lookup failed",
                             exc_info=True)
        return f"tg:{int(tg_message_id)}" if tg_message_id is not None else ""

    async def _migrate_provenance_v17(self) -> None:
        """v17 (`mca-04a-provenance-contract`, ADR-1027-6 D1/D10): SourceRef/
        EvidenceLink/статусы происхождения + 6 nullable-колонок `graph_facts`.

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` + `ALTER ADD COLUMN` под
        guard `PRAGMA table_info`); self-guard по `sqlite_master`; повторный
        прогон — no-op. Старые таблицы/ID/FTS/`origin` CHECK НЕ трогаются.
        Backfill — только прямые ссылки (bounded/resumable). Фиксирует
        `PRAGMA user_version = 17`."""
        for table, ddl in (
                ("mca_source_refs", _PROVENANCE_SOURCE_REFS_DDL),
                ("mca_evidence_links", _PROVENANCE_EVIDENCE_LINKS_DDL),
                ("mca_provenance_status", _PROVENANCE_STATUS_DDL)):
            cursor = await self.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table,))
            if await cursor.fetchone() is None:
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v17: %s", table)
        for ddl in (_PROVENANCE_SOURCE_REFS_INDEX_DDL
                    + _PROVENANCE_EVIDENCE_LINKS_INDEX_DDL):
            await self.db.execute(ddl)
        await self.db.commit()
        cols = await self._graph_facts_columns()
        for name, decl in _PROVENANCE_FACT_COLUMNS:
            if name not in cols:
                await self.db.execute(
                    f"ALTER TABLE graph_facts ADD COLUMN {name} {decl}")
        await self.db.commit()
        for ddl in _PROVENANCE_FACT_INDEX_DDL:
            # Self-guard (spec §5): индекс `(subject_ref_id, status)` требует
            # колонку `status` (v8). На реальной legacy-БД она есть; на
            # синтетической/усечённой — деградируем до индекса по субъекту,
            # чтобы аддитивный шаг не падал (старые данные не читаются иначе).
            if "status" not in cols and "status" in ddl:
                ddl = ("CREATE INDEX IF NOT EXISTS idx_graph_facts_subject_ref "
                       "ON graph_facts(subject_ref_id)")
            await self.db.execute(ddl)
        await self.db.commit()
        await self._migrate_provenance_v17_backfill()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_PROVENANCE}")
        await self.db.commit()

    async def _embedding_cache_columns(self) -> set:
        """Имена колонок `embedding_cache` (guard для ALTER ADD COLUMN v18)."""
        cursor = await self.db.execute("PRAGMA table_info(embedding_cache)")
        return {r["name"] for r in await cursor.fetchall()}

    async def _migrate_embedding_identity_v18(self) -> None:
        """v18 (`mca-07-retrieval-context`, ADR-1027-7 D4/D12): durable-реестр
        поколений/fingerprint векторных индексов
        (`mca_embedding_index_generations` + 3 индекса) и 5 nullable identity-
        колонок `embedding_cache`.

        Аддитивно (`CREATE ... IF NOT EXISTS` + `ALTER ADD COLUMN` под guard
        `PRAGMA table_info`); self-guard; повторный прогон — no-op. Vec-таблицы
        (`smart_archive`/`graph_facts_vec`) НЕ модифицируются; старые
        таблицы/ID/FTS/vec-данные не трогаются. `nullable` = честный unknown;
        backfill не требуется. Фиксирует `PRAGMA user_version = 18`."""
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            ("mca_embedding_index_generations",))
        if await cursor.fetchone() is None:
            await self.db.execute(_MCA_EMBEDDING_INDEX_GENERATIONS_DDL)
            await self.db.commit()
            logger.info("[database] migration v18: mca_embedding_index_"
                        "generations")
        for ddl in _MCA_EMBEDDING_INDEX_GENERATIONS_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        # `embedding_cache` создаётся в Epic 60 (v3) — на реальной БД колонки
        # есть; guard `PRAGMA table_info` (аддитивный ALTER идемпотентен).
        # Синтетическая/усечённая legacy-БД может не иметь таблицы вовсе —
        # тогда шаг честно no-op (колонки появятся вместе с таблицей позже).
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            ("embedding_cache",))
        if await cursor.fetchone() is not None:
            cols = await self._embedding_cache_columns()
            for name, decl in _EMBEDDING_CACHE_IDENTITY_COLUMNS:
                if name not in cols:
                    await self.db.execute(
                        f"ALTER TABLE embedding_cache ADD COLUMN {name} {decl}")
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_EMBEDDING_IDENTITY}")
        await self.db.commit()

    async def _table_columns(self, table: str) -> set:
        """Имена колонок произвольной таблицы (guard для ALTER ADD COLUMN)."""
        cursor = await self.db.execute(f"PRAGMA table_info({table})")
        return {r["name"] for r in await cursor.fetchall()}

    async def _ensure_lore_stories_provenance(self) -> int:
        """P0 corrective 25.10.2026 (§3): аддитивные provenance-колонки
        `lore_stories` (`origin`/`status`/`excluded_from_retrieval`/
        `provenance_note`) для УЖЕ существующих БД.

        Идемпотентно (`PRAGMA table_info`-guard), `user_version` НЕ
        поднимается (прецедент `bot_reply_parents`/`chat_summary_levels`).
        НИ ОДНОГО UPDATE/DELETE существующих строк: старые истории остаются
        `NULL` = честный unknown. Возвращает число реально добавленных
        колонок (0 на повторном прогоне)."""
        added = 0
        try:
            if not await self._table_exists("lore_stories"):
                return 0
            cols = await self._table_columns("lore_stories")
            for name, decl in _LORE_STORIES_PROVENANCE_COLUMNS:
                if name in cols:
                    continue
                await self.db.execute(
                    f"ALTER TABLE lore_stories ADD COLUMN {name} {decl}")
                added += 1
            if added:
                await self.db.commit()
                logger.info(
                    "[database] lore_stories provenance: %d колонок добавлено "
                    "(аддитивно, user_version не менялся)", added)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("[database] lore_stories provenance ensure failed",
                           exc_info=True)
        return added

    async def _ensure_protected_facts_subject_ref(self) -> int:
        """P0 corrective 25.10.2026 (F5): аддитивная колонка
        `protected_facts.subject_ref_id` (Telegram user ID) для существующих
        БД — чтобы личные защищённые факты читались после переименования.

        Идемпотентно (`PRAGMA table_info`-guard), `user_version` НЕ
        поднимается. Существующие строки остаются `NULL` = привязки по ID
        нет → чтение честно падает на прежний `user_name`. Возвращает 1 при
        реальном добавлении, 0 на повторе."""
        try:
            if not await self._table_exists("protected_facts"):
                return 0
            cols = await self._table_columns("protected_facts")
            if "subject_ref_id" in cols:
                return 0
            await self.db.execute(
                "ALTER TABLE protected_facts ADD COLUMN subject_ref_id INTEGER")
            await self.db.commit()
            logger.info(
                "[database] protected_facts.subject_ref_id добавлена "
                "(аддитивно, user_version не менялся)")
            return 1
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning(
                "[database] protected_facts subject_ref ensure failed",
                exc_info=True)
            return 0

    async def _quarantine_known_self_echo_lore_stories(self) -> int:
        """Разовая точечная метка доказанных self-echo историй (owner §3).

        Только записи из явного списка `_LORE_SELF_ECHO_QUARANTINE` И только
        при совпадении identity-гарда (chat/id/created_at/длина текста) —
        никакого bulk по legacy. Строка НЕ удаляется и не переписывается:
        ставится `origin='bot_self_echo'`, `status='rejected'`,
        `excluded_from_retrieval=1`, `provenance_note` — и она уходит из
        фактического извлечения (baseline + фасад), оставаясь в БД/админке.
        Повторный прогон — no-op (уже помеченные пропускаются).
        Обратимость: `UPDATE … SET status=NULL, excluded_from_retrieval=0`.
        Возвращает число помеченных строк."""
        marked = 0
        try:
            if not await self._table_exists("lore_stories"):
                return 0
            cols = await self._table_columns("lore_stories")
            if not {"origin", "status", "excluded_from_retrieval",
                    "provenance_note"}.issubset(cols):
                return 0
            ledger = await self._table_exists("mca_bot_outputs")
            for (chat_id, story_id, created_at, story_chars,
                 min_lcp, note) in _LORE_SELF_ECHO_QUARANTINE:
                cursor = await self.db.execute(
                    "SELECT id, chat_id, story, created_at, origin, status, "
                    "excluded_from_retrieval FROM lore_stories "
                    "WHERE chat_id = ? AND id = ?",
                    (int(chat_id), int(story_id)))
                row = await cursor.fetchone()
                if row is None:
                    continue
                if int(row["excluded_from_retrieval"] or 0) and str(
                        row["status"] or "") == "rejected":
                    continue                    # уже помечена (idempotent)
                if created_at is not None and int(row["created_at"]) != int(
                        created_at):
                    logger.info(
                        "[database] lore self-echo skip: id=%s created_at "
                        "изменился (строка перезаписана)", story_id)
                    continue
                story = str(row["story"] or "")
                if story_chars is not None and len(story) != int(story_chars):
                    logger.info(
                        "[database] lore self-echo skip: id=%s длина текста "
                        "не совпала с аудитом", story_id)
                    continue
                lcp = 0
                if ledger:
                    # Ограничение стоимости: только доставленные ответы в
                    # окне ±6 ч вокруг создания рассказа (наблюдаемый +77 c)
                    # и не короче порога; полный скан истории не нужен.
                    win = int(row["created_at"] or 0)
                    cursor = await self.db.execute(
                        "SELECT content_text FROM mca_bot_outputs "
                        "WHERE chat_id = ? AND content_text IS NOT NULL "
                        "AND COALESCE(delivery_status, 'delivered') "
                        "!= 'failed' "
                        "AND (sent_at IS NULL OR sent_at BETWEEN ? AND ?) "
                        "AND length(content_text) >= ? "
                        "ORDER BY ABS(COALESCE(sent_at, 0) - ?) LIMIT 50",
                        (int(chat_id), win - 21600, win + 21600,
                         int(min_lcp), win))
                    for out in await cursor.fetchall():
                        lcp = max(lcp, _lcp_length(story,
                                                   str(out["content_text"])))
                ratio = (float(lcp) / float(len(story))) if story else 0.0
                proven = (lcp >= int(min_lcp)
                          and ratio >= _LORE_SELF_ECHO_MIN_RATIO)
                # audit-отпечаток (created_at + точная длина текста) уже
                # доказан разбором P0 25.10.2026; LCP — дополнительное
                # подтверждение, когда durable ledger доступен.
                audited = created_at is not None and story_chars is not None
                if not proven and not audited:
                    logger.info(
                        "[database] lore self-echo skip: id=%s lcp=%d/%d "
                        "(порог %d, %.0f%%)", story_id, lcp, len(story),
                        int(min_lcp), _LORE_SELF_ECHO_MIN_RATIO * 100)
                    continue
                await self.db.execute(
                    "UPDATE lore_stories SET origin = ?, status = ?, "
                    "excluded_from_retrieval = 1, provenance_note = ? "
                    "WHERE chat_id = ? AND id = ? AND "
                    "COALESCE(excluded_from_retrieval, 0) = 0",
                    (_LORE_SELF_ECHO_ORIGIN, "rejected",
                     f"{_LORE_SELF_ECHO_QUARANTINE_NOTE_PREFIX} "
                     f"bot_self_echo (lcp={lcp}): {note}",
                     int(chat_id), int(story_id)))
                marked += 1
                logger.warning(
                    "[database] lore self-echo помечена (сохранена в БД, "
                    "исключена из извлечения): chat=%s id=%s lcp=%d",
                    chat_id, story_id, lcp)
            if marked:
                await self.db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("[database] lore self-echo quarantine failed",
                           exc_info=True)
        return marked

    async def _table_exists(self, table: str) -> bool:
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (table,))
        return await cursor.fetchone() is not None

    async def _migrate_observability_v19(self) -> None:
        """v19 (`mca-17a-observability-core`, ADR-1027-8 D2): durable run/
        incident-состояние + correlation/span-колонки.

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` + `ALTER ADD COLUMN` под
        guard `PRAGMA table_info`); self-guard по `sqlite_master`; повторный
        прогон — no-op. `mca_process_registry` НЕ создаётся (реестр
        code-declared, D1). Старые таблицы/ID/vec-данные не трогаются.
        Всё `nullable` = честный unknown. PG — no-op. Фиксирует
        `PRAGMA user_version = 19`."""
        for table, ddl in (("mca_pipeline_runs", _MCA_PIPELINE_RUNS_DDL),
                           ("mca_incidents", _MCA_INCIDENTS_DDL)):
            if not await self._table_exists(table):
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v19: %s", table)
        for ddl in (_MCA_PIPELINE_RUNS_INDEX_DDL
                    + _MCA_INCIDENTS_INDEX_DDL):
            await self.db.execute(ddl)
        await self.db.commit()
        # task_jobs (v14) — correlation/span/progress; guard каждой колонки.
        if await self._table_exists("task_jobs"):
            cols = await self._table_columns("task_jobs")
            for name, decl in _TASK_JOBS_CORRELATION_COLUMNS:
                if name not in cols:
                    await self.db.execute(
                        f"ALTER TABLE task_jobs ADD COLUMN {name} {decl}")
            await self.db.commit()
            for ddl in _TASK_JOBS_CORRELATION_INDEX_DDL:
                await self.db.execute(ddl)
            await self.db.commit()
        # mca_events (v15) — расширение §27.3; guard каждой колонки.
        if await self._table_exists("mca_events"):
            cols = await self._table_columns("mca_events")
            for name, decl in _MCA_EVENTS_SPAN_COLUMNS:
                if name not in cols:
                    await self.db.execute(
                        f"ALTER TABLE mca_events ADD COLUMN {name} {decl}")
            await self.db.commit()
            for ddl in _MCA_EVENTS_SPAN_INDEX_DDL:
                await self.db.execute(ddl)
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_OBSERVABILITY}")
        await self.db.commit()

    async def _migrate_dossier_staging_v20(self) -> None:
        """v20 (`mca-04b-dossier-rebuild`, ADR-1027-9 D8/D13): регистр
        поколений + staging досье + nullable-тег `graph_facts`.

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` + `ALTER ADD COLUMN`
        под guard `PRAGMA table_info`); self-guard по `sqlite_master`;
        повторный прогон — no-op. Старые таблицы/ID/FTS/vec/`origin` CHECK
        не трогаются; `nullable` = честный unknown (legacy-строки без
        поколения). PG — no-op (GEN-R4). Фиксирует
        `PRAGMA user_version = 20`."""
        if not await self._table_exists("mca_dossier_generations"):
            await self.db.execute(_MCA_DOSSIER_GENERATIONS_DDL)
            await self.db.commit()
            logger.info("[database] migration v20: mca_dossier_generations")
        for ddl in _MCA_DOSSIER_GENERATIONS_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        if not await self._table_exists("mca_dossier_staging_items"):
            await self.db.execute(_MCA_DOSSIER_STAGING_ITEMS_DDL)
            await self.db.commit()
            logger.info("[database] migration v20: mca_dossier_staging_items")
        for ddl in _MCA_DOSSIER_STAGING_ITEMS_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        # graph_facts — nullable-тег поколения (guard каждой колонки).
        if await self._table_exists("graph_facts"):
            cols = await self._table_columns("graph_facts")
            name, decl = _GRAPH_FACTS_DOSSIER_GENERATION_COLUMN
            if name not in cols:
                await self.db.execute(
                    f"ALTER TABLE graph_facts ADD COLUMN {name} {decl}")
                await self.db.commit()
                logger.info("[database] migration v20: graph_facts.%s", name)
            for ddl in _GRAPH_FACTS_DOSSIER_GENERATION_INDEX_DDL:
                await self.db.execute(ddl)
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_DOSSIER_STAGING}")
        await self.db.commit()

    async def _migrate_episodes_stories_v21(self) -> None:
        """v21 (`mca-05-episodes-stories`, ADR-1027-12 D2/§5): Episode/Story-
        модель — 7 таблиц + индексы + nullable override-колонки `mca_stories`.

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` + `ALTER ADD COLUMN`
        под guard `PRAGMA table_info`); self-guard по `sqlite_master`;
        повторный прогон — no-op. Старые `lore_stories`/ID/потребители НЕ
        трогаются (паритет legacy); `nullable` = честный unknown. PG —
        no-op (GEN-R4). Фиксирует `PRAGMA user_version = 21`."""
        for table, ddl in (
                ("mca_episodes", _MCA_EPISODES_DDL),
                ("mca_stories", _MCA_STORIES_DDL),
                ("mca_story_versions", _MCA_STORY_VERSIONS_DDL),
                ("mca_story_episode_links", _MCA_STORY_EPISODE_LINKS_DDL),
                ("mca_story_continuations", _MCA_STORY_CONTINUATIONS_DDL),
                ("mca_story_redirects", _MCA_STORY_REDIRECTS_DDL),
                ("mca_story_legacy_links", _MCA_STORY_LEGACY_LINKS_DDL)):
            if not await self._table_exists(table):
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v21: %s", table)
        for ddl in _MCA_EPISODES_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        # Override-колонки (guard каждой — свежесозданная таблица уже имеет
        # их из DDL; legacy-созданная без них достраивается ALTER'ом).
        if await self._table_exists("mca_stories"):
            cols = await self._table_columns("mca_stories")
            for name, decl in _MCA_STORIES_OVERRIDE_COLUMNS:
                if name not in cols:
                    await self.db.execute(
                        f"ALTER TABLE mca_stories ADD COLUMN {name} {decl}")
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_EPISODES_STORIES}")
        await self.db.commit()

    async def _migrate_bot_outputs_v22(self) -> None:
        """v22 (`mca-22-attribution-memory-coherence`, spec §4.1/ADR-1028-6
        D2/D10): Durable Own Output Ledger — таблица `mca_bot_outputs` +
        3 индекса.

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS`, self-guard по
        `sqlite_master`); повторный прогон — no-op; существующие таблицы
        (`smart_messages`/`bot_replies`/прочие) НЕ трогаются. Append-only
        по контракту (UPDATE не выполняется ни в одной ветке кода). PG —
        no-op. Фиксирует `PRAGMA user_version = 22`."""
        if not await self._table_exists("mca_bot_outputs"):
            await self.db.execute(_MCA_BOT_OUTPUTS_DDL)
            await self.db.commit()
            logger.info("[database] migration v22: mca_bot_outputs")
        for ddl in _MCA_BOT_OUTPUTS_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_BOT_OUTPUTS}")
        await self.db.commit()

    async def _migrate_embedding_control_plane_v23(self) -> None:
        """v23 (`asap-4-embedding-graphrag-cover-runtime`, spec §1 A.1/§7 +
        ADR-1028-7 D1/AM-1): Embedding Control Plane — таблица
        `embedding_quota_state` (runtime-состояние quota-групп) + 3
        аддитивные nullable-колонки реестра поколений v18 (`pause_reason`,
        `next_allowed_at`, `attempts_total`).

        Аддитивно: `CREATE TABLE IF NOT EXISTS` + `ALTER TABLE ADD COLUMN`
        под guard `PRAGMA table_info`; НИ ОДНОГО UPDATE существующих строк;
        повторный прогон — no-op (self-guard); PG — no-op (спека §7).
        Обратимость: DROP новой таблицы безопасен; колонки NULL/default
        совместимы со старым кодом. Фиксирует `PRAGMA user_version = 23`."""
        if not await self._table_exists("embedding_quota_state"):
            await self.db.execute(_EMBEDDING_QUOTA_STATE_DDL)
            await self.db.commit()
            logger.info("[database] migration v23: embedding_quota_state")
        if await self._table_exists("mca_embedding_index_generations"):
            cols = await self._table_columns("mca_embedding_index_generations")
            for name, decl in _EMBEDDING_GENERATIONS_V23_COLUMNS:
                if name not in cols:
                    await self.db.execute(
                        f"ALTER TABLE mca_embedding_index_generations "
                        f"ADD COLUMN {name} {decl}")
                    logger.info(
                        "[database] migration v23: generations.%s added",
                        name)
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = "
            f"{_SCHEMA_VERSION_EMBEDDING_CONTROL_PLANE}")
        await self.db.commit()

    async def _migrate_summary_source_window_v24(self) -> None:
        """v24 (`asap-4-1-durable-whole-window-summary`, spec §10.1 + §1 A.1
        + ADR-1028-8 D1): immutable per-run snapshot окна Саммари — таблица
        `summary_source_windows` (run_id PK, messages_json write-once).

        Аддитивно (`CREATE TABLE IF NOT EXISTS`); НИ ОДНОГО UPDATE/DELETE
        существующих строк; повторный прогон — no-op (self-guard по
        `sqlite_master`); PG — no-op (спека §0.1). Обратимость: DROP
        таблицы безопасен (не читается старым кодом). Фиксирует
        `PRAGMA user_version = 24`.

        Один шаг на версию v24: тут же применяются DDL таблиц 2/3
        (`summary_runs`/`summary_run_stages` — T-4616, self-guarded
        хелперы); покрывает и частично-мигрированные v24-БД (барьер
        `version > current` пропустил бы отдельные шаги при
        user_version=24 без таблиц)."""
        if not await self._table_exists("summary_source_windows"):
            await self.db.execute(_SUMMARY_SOURCE_WINDOWS_DDL)
            await self.db.commit()
            logger.info("[database] migration v24: summary_source_windows")
        await self._migrate_summary_runs_v24()
        await self._migrate_summary_run_stages_v24()
        await self.db.execute(
            f"PRAGMA user_version = "
            f"{_SCHEMA_VERSION_SUMMARY_SOURCE_WINDOW}")
        await self.db.commit()

    async def _migrate_summary_runs_v24(self) -> None:
        """v24, таблица 2 (T-4616, spec §10.2 + §5 E.1; ADR-1028-8 D6):
        durable SummaryRun — `summary_runs` (стабильный run_id PK, state
        machine §20, publication_status/result_ref, pipeline_health).

        Аддитивно (`CREATE TABLE IF NOT EXISTS` + индексы); НИ ОДНОГО
        UPDATE/DELETE существующих строк при миграции; повторный прогон —
        no-op (self-guard); PG — no-op (спека §0.1). Обратимость: DROP
        таблицы безопасен (не читается старым кодом). Фиксирует
        `PRAGMA user_version = 24` (спека §10: v24 = 3 таблицы)."""
        if not await self._table_exists("summary_runs"):
            await self.db.execute(_SUMMARY_RUNS_DDL)
            await self.db.commit()
            logger.info("[database] migration v24: summary_runs")
        for ddl in _SUMMARY_RUNS_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = "
            f"{_SCHEMA_VERSION_SUMMARY_SOURCE_WINDOW}")
        await self.db.commit()

    async def _migrate_summary_run_stages_v24(self) -> None:
        """v24, таблица 3 (T-4616, spec §10.3 + §5 E.1; ADR-1028-8 D6):
        append-only stage events `summary_run_stages` (§50.54-схема).

        Аддитивно (`CREATE TABLE IF NOT EXISTS` + индекс); НИ ОДНОГО
        UPDATE/DELETE существующих строк при миграции; повторный прогон —
        no-op (self-guard); PG — no-op. Обратимость: DROP таблицы безопасен.
        Фиксирует `PRAGMA user_version = 24`."""
        if not await self._table_exists("summary_run_stages"):
            await self.db.execute(_SUMMARY_RUN_STAGES_DDL)
            await self.db.commit()
            logger.info("[database] migration v24: summary_run_stages")
        for ddl in _SUMMARY_RUN_STAGES_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = "
            f"{_SCHEMA_VERSION_SUMMARY_SOURCE_WINDOW}")
        await self.db.commit()

    async def _migrate_dream_runs_v25(self) -> None:
        """v25 (`mca-06-sleep-paradigms`, spec §7.2/§11.2, ADR-1028-9 D5):
        durable отчёт прогона сна — 2 nullable-колонки `mca_pipeline_runs`
        (`chat_id`, `report_json`) + индекс `idx_mca_pipeline_runs_chat`.

        Аддитивно (`ALTER TABLE ADD COLUMN` под guard `PRAGMA table_info` +
        `CREATE INDEX IF NOT EXISTS`); НИ ОДНОГО UPDATE/DELETE существующих
        строк; повторный прогон — no-op (self-guard по `sqlite_master`); PG —
        no-op (GEN-R4). Обратимость: nullable-колонки старым кодом не
        читаются. Фиксирует `PRAGMA user_version = 25`."""
        if not await self._table_exists("mca_pipeline_runs"):
            # v19 создаёт таблицу раньше; на частично-мигрированной БД без неё
            # шаг честно no-op (колонки появятся вместе с таблицей).
            await self.db.execute(
                f"PRAGMA user_version = {_SCHEMA_VERSION_DREAM_RUNS}")
            await self.db.commit()
            return
        cols = await self._table_columns("mca_pipeline_runs")
        for name, decl in _MCA_PIPELINE_RUNS_DREAM_COLUMNS:
            if name not in cols:
                await self.db.execute(
                    f"ALTER TABLE mca_pipeline_runs ADD COLUMN {name} {decl}")
                logger.info("[database] migration v25: pipeline_runs.%s added",
                            name)
        await self.db.commit()
        for ddl in _MCA_PIPELINE_RUNS_CHAT_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_DREAM_RUNS}")
        await self.db.commit()

    async def _migrate_style_requests_v26(self) -> None:
        """v26 (`mca-08-character-speech` T-4903, spec §5.1, ADR-1028-11 D3):
        scoped-просьбы по стилю/темам — таблица `mca_style_requests` +
        `idx_mca_style_requests_active`/`idx_mca_style_requests_participant`.

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` под self-guard
        `sqlite_master`); НИ ОДНОГО UPDATE/DELETE существующих строк; повтор —
        no-op; backfill не требуется (старый код таблицу не читает); PG —
        no-op (GEN-R4). Фиксирует `PRAGMA user_version = 26`."""
        if not await self._table_exists("mca_style_requests"):
            await self.db.execute(_STYLE_REQUESTS_DDL)
            await self.db.commit()
            logger.info("[database] migration v26: mca_style_requests")
        for ddl in _STYLE_REQUESTS_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_STYLE_REQUESTS}")
        await self.db.commit()

    async def _migrate_random_source_v27(self) -> None:
        """v27 (`mca-10a-random-source-anu` T-4968, ADR-1028-14 D2,
        санкция §13.1): durable-запас/журнал/квота/активация RandomSource —
        `mca_random_batches` + `mca_random_draws` + `mca_random_quota_state`
        + `mca_random_state` + 3 индекса.

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` под self-guard
        `sqlite_master`); НИ ОДНОГО UPDATE/DELETE существующих строк; повтор —
        no-op; backfill не требуется (старый код таблицы не читает); PG —
        no-op (GEN-R4). Фиксирует `PRAGMA user_version = 27`."""
        for table, ddl in (
                ("mca_random_batches", _RANDOM_BATCHES_DDL),
                ("mca_random_draws", _RANDOM_DRAWS_DDL),
                ("mca_random_quota_state", _RANDOM_QUOTA_STATE_DDL),
                ("mca_random_state", _RANDOM_STATE_DDL)):
            if not await self._table_exists(table):
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v27: %s", table)
        for ddl in (_RANDOM_BATCHES_INDEX_DDL + _RANDOM_DRAWS_INDEX_DDL):
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_RANDOM_SOURCE}")
        await self.db.commit()

    async def _migrate_experience_v28(self) -> None:
        """v28 (`mca-16-experience-lessons` T-4991, ADR-1028-15 D8,
        санкция §12.1): банк опыта — `mca_experience_episodes` +
        `mca_experience_feedback` + `mca_lessons` +
        `mca_lesson_applications` + 9 индексов.

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` под self-guard
        `sqlite_master`); НИ ОДНОГО UPDATE/DELETE существующих строк; повтор —
        no-op; backfill не требуется (пустые таблицы = честный unknown; старый
        код таблицы не читает); PG — no-op (GEN-R4). Фиксирует
        `PRAGMA user_version = 28`."""
        for table, ddl in (
                ("mca_experience_episodes", _EXPERIENCE_EPISODES_DDL),
                ("mca_experience_feedback", _EXPERIENCE_FEEDBACK_DDL),
                ("mca_lessons", _LESSONS_DDL),
                ("mca_lesson_applications", _LESSON_APPLICATIONS_DDL)):
            if not await self._table_exists(table):
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v28: %s", table)
        for ddl in (_EXPERIENCE_EPISODES_INDEX_DDL
                    + _EXPERIENCE_FEEDBACK_INDEX_DDL
                    + _LESSONS_INDEX_DDL
                    + _LESSON_APPLICATIONS_INDEX_DDL):
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_EXPERIENCE}")
        await self.db.commit()

    async def _migrate_intents_v29(self) -> None:
        """v29 (`mca-09-intents-initiative` T-5020, ADR-1028-16 D8,
        санкция §11.1): Intent — `mca_intents` + 4 индекса.

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` под self-guard
        `sqlite_master`); НИ ОДНОГО UPDATE/DELETE существующих строк; повтор —
        no-op; backfill не требуется (пустая таблица = честный unknown; старый
        код таблицу не читает); PG — no-op (GEN-R4). Фиксирует
        `PRAGMA user_version = 29`."""
        if not await self._table_exists("mca_intents"):
            await self.db.execute(_INTENTS_DDL)
            await self.db.commit()
            logger.info("[database] migration v29: mca_intents")
        for ddl in _INTENTS_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_INTENTS}")
        await self.db.commit()

    async def _migrate_random_uses_v30(self) -> None:
        """v30 (`mca-10b-random-applications` T-5051…T-5056, ADR-1028-17 D15,
        санкция spec §13.1): применения случайности — ALTER `mca_episodes`
        (+`last_retrieved_at`/`last_used_in_chat_at` + индекс давности
        использования в чате) + `mca_associations` (D9: версии сторон/
        candidate/accepted/rejected/stale, side-ref stale-lookups) +
        `mca_archive_coverage` (D7: карта покрытия периодов) +
        `mca_belief_reviews` (D8: durable `material_refs_hash`).

        Аддитивно (ALTER под guard `PRAGMA table_info`; CREATE TABLE/INDEX
        IF NOT EXISTS под self-guard `sqlite_master`); НИ ОДНОГО UPDATE/DELETE
        существующих строк; повтор — no-op; backfill не требуется (NULL/пустая
        таблица = честный unknown; старый код v29 не читает — cold-совместимо);
        PG — no-op (GEN-R4). Фиксирует `PRAGMA user_version = 30`."""
        if await self._table_exists("mca_episodes"):
            cols = await self._table_columns("mca_episodes")
            for name, decl in _MCA_EPISODES_RANDOM_USES_COLUMNS:
                if name not in cols:
                    await self.db.execute(
                        f"ALTER TABLE mca_episodes ADD COLUMN {name} {decl}")
                    logger.info("[database] migration v30: mca_episodes.%s "
                                "added", name)
            await self.db.commit()
        for ddl in _MCA_EPISODES_RANDOM_USES_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        for table, ddl in (
                ("mca_associations", _MCA_ASSOCIATIONS_DDL),
                ("mca_archive_coverage", _MCA_ARCHIVE_COVERAGE_DDL),
                ("mca_belief_reviews", _MCA_BELIEF_REVIEWS_DDL)):
            if not await self._table_exists(table):
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v30: %s", table)
        for ddl in (_MCA_ASSOCIATIONS_INDEX_DDL
                    + _MCA_BELIEF_REVIEWS_INDEX_DDL):
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_RANDOM_USES}")
        await self.db.commit()

    async def _migrate_self_model_v31(self) -> None:
        """v31 (`mca-18-self-model` T-5075…T-5078, ADR-1028-18 D1/D4/D5,
        санкция spec §8.1): SelfModel — `mca_self_identity` (+ сид-строка
        стабильного agent_id) + `mca_trait_observations` +
        `mca_behavior_rules` + `mca_adoption_links` + 9 nullable-колонок
        `graph_facts` (расширение контракта mca-03/04a; REUSE status/
        supersedes/weight/provenance v17) + индексы.

        Аддитивно (ALTER под guard `PRAGMA table_info`; CREATE TABLE/INDEX
        IF NOT EXISTS под self-guard `sqlite_master`); НИ ОДНОГО UPDATE/DELETE
        существующих строк; повтор — no-op; backfill не требуется (NULL =
        честный unknown; NULL memory_kind = legacy world_fact; старый код
        v30 не читает — cold-совместимо); PG — no-op (GEN-R4). Сид agent_id
        — uuid4 при первом применении (ON CONFLICT DO NOTHING). Фиксирует
        `PRAGMA user_version = 31`."""
        for table, ddl in (
                ("mca_self_identity", _SELF_IDENTITY_DDL),
                ("mca_trait_observations", _TRAIT_OBSERVATIONS_DDL),
                ("mca_behavior_rules", _BEHAVIOR_RULES_DDL),
                ("mca_adoption_links", _MCA_ADOPTION_LINKS_DDL)):
            if not await self._table_exists(table):
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v31: %s", table)
        for ddl in (_TRAIT_OBSERVATIONS_INDEX_DDL
                    + _BEHAVIOR_RULES_INDEX_DDL):
            await self.db.execute(ddl)
        await self.db.commit()
        # graph_facts: 9 nullable-колонок контракта mca-03/04a — каждая под
        # guard `PRAGMA table_info` (v17-колонки/старые БД не трогаются).
        if await self._table_exists("graph_facts"):
            cols = await self._table_columns("graph_facts")
            for name, decl in _SELF_MODEL_FACT_COLUMNS:
                if name not in cols:
                    await self.db.execute(
                        f"ALTER TABLE graph_facts ADD COLUMN {name} {decl}")
                    logger.info("[database] migration v31: graph_facts.%s "
                                "added", name)
            await self.db.commit()
        for ddl in _SELF_MODEL_FACT_INDEX_DDL:
            # Self-guard (прецедент v17 spec §5): индекс
            # `(chat_id, memory_kind, status)` требует колонку `status`
            # (REUSE Epic 60). На реальной legacy-БД она есть; на
            # синтетической/усечённой — деградация до индекса по
            # (chat_id, memory_kind), чтобы аддитивный шаг не падал.
            if "status" not in cols and "status" in ddl:
                ddl = ("CREATE INDEX IF NOT EXISTS "
                       "idx_graph_facts_kind_status "
                       "ON graph_facts(chat_id, memory_kind)")
            await self.db.execute(ddl)
        await self.db.commit()
        # Сид субъекта self: ровно одна строка (id CHECK(true)); повтор и
        # конкурентные воркеры — no-op. agent_id — стабильный UUID.
        if await self._table_exists("mca_self_identity"):
            await self.db.execute(
                "INSERT INTO mca_self_identity (id, agent_id, bound_at, "
                "updated_at) VALUES (true, ?, ?, ?) "
                "ON CONFLICT(id) DO NOTHING",
                (str(uuid.uuid4()), int(time.time()), int(time.time())))
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_SELF_MODEL}")
        await self.db.commit()

    async def _migrate_media_vision_v32(self) -> None:
        """v32 (`mca-19-image-understanding` T-5100…T-5102, ADR-1028-19
        D2/D3/D13, санкция spec §8.1): Vision — Origin-блок `smart_messages`
        (+10 nullable-колонок: sender_chat_id/origin_*/thread_id/
        media_group_id; расширение контракта mca-03, старые строки не
        переписываются — время не ретроспективно) + `mca_media_assets` +
        `mca_media_analyses` (CHECK-статусы + UNIQUE-гранула = идемпотентный
        upsert/atomic singleflight) + 4 индекса.

        Аддитивно (ALTER под guard `PRAGMA table_info`; CREATE TABLE/INDEX
        IF NOT EXISTS под self-guard `sqlite_master`); НИ ОДНОГО UPDATE/DELETE
        существующих строк; повтор — no-op; backfill не требуется (NULL =
        честный legacy/unknown; старый код v31 не читает — cold-совместимо);
        PG — no-op (GEN-R4). Фиксирует `PRAGMA user_version = 32`."""
        if await self._table_exists("smart_messages"):
            cols = await self._table_columns("smart_messages")
            for name, decl in _SMART_MESSAGES_ORIGIN_COLUMNS:
                if name not in cols:
                    await self.db.execute(
                        f"ALTER TABLE smart_messages ADD COLUMN {name} {decl}")
                    logger.info("[database] migration v32: smart_messages.%s "
                                "added", name)
            await self.db.commit()
        for table, ddl in (
                ("mca_media_assets", _MCA_MEDIA_ASSETS_DDL),
                ("mca_media_analyses", _MCA_MEDIA_ANALYSES_DDL)):
            if not await self._table_exists(table):
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v32: %s", table)
        for ddl in (_MCA_MEDIA_ASSETS_INDEX_DDL
                    + _MCA_MEDIA_ANALYSES_INDEX_DDL):
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_MEDIA_VISION}")
        await self.db.commit()

    async def _migrate_factcheck_temporal_v33(self) -> None:
        """v33 (`mca-20-temporal-factcheck` T-5132+, ADR-1028-20 D3/D13,
        санкция spec §7.1): Temporal Factcheck — `mca_factcheck_runs`
        (durable run: envelope-метаданные + TemporalVerdict + stage_trace;
        CHECK-enum честных статусов, TH-11) + `mca_factcheck_evidence`
        (evidence-контракт D9) + 3 индекса (scope/chat-выборки виджета,
        D14).

        Аддитивно (`CREATE TABLE/INDEX IF NOT EXISTS` под self-guard
        `sqlite_master`); НИ ОДНОГО UPDATE/DELETE существующих строк;
        повтор — no-op; backfill не требуется (таблицы новые); старый код
        v32 не читает — cold-совместимо; PG — no-op (GEN-R4). Фиксирует
        `PRAGMA user_version = 33`."""
        for table, ddl in (
                ("mca_factcheck_runs", _MCA_FACTCHECK_RUNS_DDL),
                ("mca_factcheck_evidence", _MCA_FACTCHECK_EVIDENCE_DDL)):
            if not await self._table_exists(table):
                await self.db.execute(ddl)
                await self.db.commit()
                logger.info("[database] migration v33: %s", table)
        for ddl in (_MCA_FACTCHECK_RUNS_INDEX_DDL
                    + _MCA_FACTCHECK_EVIDENCE_INDEX_DDL):
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_FACTCHECK_TEMPORAL}")
        await self.db.commit()

    async def _migrate_embedding_generation_ns_v34(self) -> None:
        """v34 (ASAP 6 §8, `mca-14` реестр): ownership поколений векторов.

        - `mca_embedding_index_generations.namespace` (NOT NULL DEFAULT
          'default') — chat/namespace ownership ACTIVE-поколения (§8.1);
          существующие строки получают namespace 'default' (обратная
          совместимость: существующая память продолжает обслуживаться);
        - `config_revision` (nullable) — материал для stale-worker guard
          при смене конфига во время rebuild (§8.5/13G.1);
        - partial UNIQUE-индекс ACTIVE: per-index (`idx_mca_eig_active`)
          → per-(namespace, index) (`idx_mca_eig_active_ns`) — замена
          контролирующего индекса БЕЗ касания строк/ID/vec-таблиц (mca-14
          D3); данные не переименовываются и не удаляются.

        Аддитивно (guard `PRAGMA table_info`), повторный прогон — no-op;
        PG — no-op (рамка §1.2.3). Фиксирует `PRAGMA user_version = 34`."""
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            ("mca_embedding_index_generations",))
        if await cursor.fetchone() is not None:
            cols = await self._table_columns("mca_embedding_index_generations")
            if "namespace" not in cols:
                await self.db.execute(
                    "ALTER TABLE mca_embedding_index_generations "
                    "ADD COLUMN namespace TEXT NOT NULL DEFAULT 'default'")
                logger.info("[database] migration v34: +namespace")
            if "config_revision" not in cols:
                await self.db.execute(
                    "ALTER TABLE mca_embedding_index_generations "
                    "ADD COLUMN config_revision TEXT")
                logger.info("[database] migration v34: +config_revision")
            # Дефолт-namespace для легаси-строк (idempotent; с NOT NULL
            # DEFAULT NULL-значений не бывает — честный no-op).
            await self.db.execute(
                "UPDATE mca_embedding_index_generations "
                "SET namespace = 'default' WHERE namespace IS NULL")
            await self.db.commit()
        # Инвариант §8.1: ровно одна ACTIVE на (namespace, index_name).
        await self.db.execute("DROP INDEX IF EXISTS idx_mca_eig_active")
        await self.db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_mca_eig_active_ns "
            "ON mca_embedding_index_generations(namespace, index_name) "
            "WHERE status = 'active'")
        await self.db.execute(
            "CREATE INDEX IF NOT EXISTS idx_mca_eig_ns_gen "
            "ON mca_embedding_index_generations(namespace, index_name, "
            "generation)")
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = "
            f"{_SCHEMA_VERSION_EMBEDDING_GENERATION_NS}")
        await self.db.commit()

    async def _migrate_llm_usage_plan_meta_v35(self) -> None:
        """v35 (ASAP 7 F2, architecture §1.10): plan_meta JSONB NULL в
        `llm_usage_events` — durable-оси плана L1 Planner (§18 ТЗ).

        Таблица PG-only (pg_db.py, SQLite её не создаёт) → на SQLite шаг
        фиксирует только версию v35 (аудит-книга `schema_migrations`),
        фактический `ALTER TABLE ... ADD COLUMN IF NOT EXISTS plan_meta
        JSONB` выполняет идемпотентный `PgDatabase.init()` при старте
        (DDL_STATEMENTS; повтор — no-op, nullable — старые строки не
        трогаются). Защитная ветка: если SQLite-таблица вдруг существует
        (нестандартная сборка) — зеркалим колонку с тем же self-guard.
        Откат: cold git revert (колонка инертна, старый код не читает)."""
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            ("llm_usage_events",))
        if await cursor.fetchone() is not None:
            cols = await self._table_columns("llm_usage_events")
            if "plan_meta" not in cols:
                await self.db.execute(
                    "ALTER TABLE llm_usage_events "
                    "ADD COLUMN plan_meta TEXT")
                logger.info("[database] migration v35: +plan_meta (mirror)")
            await self.db.commit()
        else:
            logger.info(
                "[database] migration v35: llm_usage_events PG-only — "
                "SQLite no-op (DDL применяет PgDatabase.init)")
        await self.db.execute(
            f"PRAGMA user_version = "
            f"{_SCHEMA_VERSION_LLM_USAGE_PLAN_META}")
        await self.db.commit()

    async def _migrate_humor_samples_v36(self) -> None:
        """v36 (SOUL-1 / W4, SOUL-07 + design §2.3): таблица `humor_samples`
        — Few-Shot библиотека примеров (единственная новая таблица слайса).

        DDL и индексы — в модуле-владельце `services.mca_sample_library`
        (одна таблица — один владелец); здесь идемпотентная ступень:
        `CREATE TABLE/INDEX IF NOT EXISTS` под self-guard `sqlite_master`,
        затем `PRAGMA user_version = 36`. Повтор — no-op; существующие строки
        не трогаются (UPDATE/DELETE нет); пустая таблица = честное состояние
        «библиотеки нет» (никакого backfill и никакого синтетического
        «одобрения владельцем»). PG — no-op (GEN-R4: memory-контур
        SQLite-only, как v28/v30)."""
        from services import mca_sample_library as _samples
        if not await self._table_exists("humor_samples"):
            await self.db.execute(_samples.SAMPLES_DDL)
            await self.db.commit()
            logger.info("[database] migration v36: humor_samples")
        for ddl in _samples.SAMPLES_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_HUMOR_SAMPLES_V36}")
        await self.db.commit()

    async def _migrate_humor_samples_v37(self) -> None:
        """v37 (ADD-SAMPLES-UX §1/§3): категории + явный режим мата +
        tombstone/owner-метки в `humor_samples`.

        Аддитивно и обратимо по данным: шесть колонок через `ALTER TABLE ADD
        COLUMN` под guard `PRAGMA table_info` (повтор — no-op), затем бэкфил
        категорий по правилу миграции (`backfill_categories_v37`:
        expression_register/режимные теги → «Мат» с явным режимом, приёмы
        Humor Craft → «Юмор», неоднозначное `other` остаётся `legacy` —
        владелец переклассифицирует сам). ID/ревизии/approved/содержимое/
        scope/архив/история/A-B не изменяются; удаляемых строк нет.
        Свежая БД получает полный DDL (v37-форма) — бэкфил no-op.
        PG — no-op (GEN-R4: memory-контур SQLite-only)."""
        from services import mca_sample_library as _samples
        if not await self._table_exists("humor_samples"):
            await self.db.execute(_samples.SAMPLES_DDL)
            await self.db.commit()
            logger.info("[database] migration v37: humor_samples (fresh)")
        else:
            cursor = await self.db.execute("PRAGMA table_info(humor_samples)")
            existing = {row[1] for row in await cursor.fetchall()}
            added: list[str] = []
            for name, ddl in _samples.SAMPLES_V37_ADD_COLUMNS:
                if name in existing:
                    continue
                await self.db.execute(ddl)
                added.append(name)
            if added:
                await self.db.commit()
                logger.info("[database] migration v37: humor_samples "
                            "+columns %s", added)
        for ddl in _samples.SAMPLES_INDEX_DDL:
            await self.db.execute(ddl)
        await self.db.commit()
        backfill = await _samples.backfill_categories_v37(self)
        await self.db.commit()
        logger.info("[database] migration v37: category backfill %s", backfill)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_HUMOR_SAMPLES}")
        await self.db.commit()

    # ── mca-20 (ADR-1028-20 D1/D3/D9): Temporal Factcheck — тонкие методы
    # ЕДИНОГО контракта v33. Валидность домена enforced вызывающим
    # (`services/temporal_factcheck.py`); схема — последний рубеж (CHECK).
    # Записи — только через `write_transaction` (mca-01, D16); чтение
    # виджета — под access_scope/chat-фильтром вызывающего (R17/TH-8).

    async def get_smart_message_origin_block(self, chat_id: int,
                                             tg_message_id: int):
        """Origin-блок v32 для сборки TemporalClaimEnvelope (D2): тип
        MessageOrigin + дата оригинала + идентичность/версия цели. None —
        нет записи (envelope собирается с explicit unknown origin, D3)."""
        cursor = await self.db.execute(
            "SELECT chat_id, tg_message_id, text, caption, sent_at, "
            "content_hash, current_revision, origin_type, origin_sent_at, "
            "origin_sender_user_id, origin_chat_id, origin_display_name, "
            "author_name, forward_source "
            "FROM smart_messages WHERE chat_id = ? AND tg_message_id = ?",
            (chat_id, tg_message_id))
        return await cursor.fetchone()

    async def record_factcheck_run(self, rec: dict) -> bool:
        """Write-once INSERT run-записи (v33). run_id PK; повторный run_id →
        False (no-op, без перезаписи — честный аудит прогонов)."""
        run_id = str(rec["run_id"])
        now = int(time.time())
        rec = _audit_redaction.mask_value(rec)

        async def _body(conn):
            cur = await conn.execute(
                "INSERT INTO mca_factcheck_runs (run_id, correlation_id, "
                "access_scope, "
                "chat_id, trigger_tg_message_id, target_tg_message_id, "
                "target_revision, target_content_hash, claim_text, "
                "claim_span, source_type, attribution, origin_type, "
                "repost_received_at, original_published_at, "
                "original_published_precision, claim_period_from, "
                "claim_period_to, date_source, date_timezone, "
                "date_uncertainty, requested_mode, assessment_mode, "
                "analysis_as_of, related_asset_id, related_analysis_revision, "
                "factual_verdict, temporal_status, evaluated_period, "
                "verdict_text, verdict_uncertainty, stage_trace, "
                "fallback_used, cache_hit, pipeline_version, "
                "tz_resolution_version, reason, revision, created_at, "
                "updated_at) VALUES (" + ",".join(["?"] * 40) + ") "
                "ON CONFLICT(run_id) DO NOTHING",
                (run_id, rec.get("correlation_id"),
                 str(rec.get("access_scope") or "global"),
                 rec.get("chat_id"), rec.get("trigger_tg_message_id"),
                 rec.get("target_tg_message_id"), rec.get("target_revision"),
                 rec.get("target_content_hash"), rec.get("claim_text"),
                 _json_dumps_or_none(rec.get("claim_span")),
                 rec.get("source_type"),
                 _json_dumps_or_none(rec.get("attribution")),
                 rec.get("origin_type"), rec.get("repost_received_at"),
                 rec.get("original_published_at"),
                 rec.get("original_published_precision"),
                 rec.get("claim_period_from"), rec.get("claim_period_to"),
                 rec.get("date_source"), rec.get("date_timezone"),
                 _json_dumps_or_none(rec.get("date_uncertainty")),
                 rec.get("requested_mode"), rec.get("assessment_mode"),
                 rec.get("analysis_as_of"), rec.get("related_asset_id"),
                 rec.get("related_analysis_revision"),
                 rec.get("factual_verdict"), rec.get("temporal_status"),
                 _json_dumps_or_none(rec.get("evaluated_period")),
                 rec.get("verdict_text"),
                 _json_dumps_or_none(rec.get("verdict_uncertainty")),
                 _json_dumps_or_none(rec.get("stage_trace")),
                 1 if rec.get("fallback_used") else 0,
                 1 if rec.get("cache_hit") else 0,
                 rec.get("pipeline_version"),
                 rec.get("tz_resolution_version"), rec.get("reason"),
                 int(rec.get("revision", 1)), now, now))
            return cur.rowcount > 0

        return bool(await self.write_transaction(
            _body, op_name="record_factcheck_run"))

    async def record_factcheck_evidence(self, run_id: str,
                                        rows: list[dict], *,
                                        max_rows: int = 20) -> int:
        """Пакетная запись evidence-строк прогона (v33, D9). Потолок
        `max_rows` (env `MCA_TEMPORAL_MAX_EVIDENCE_PER_RUN` клампит
        вызывающий) — защита от раздувания. Возвращает число вставленных."""

        async def _body(conn):
            inserted = 0
            now = int(time.time())
            for raw_row in rows[:max(0, int(max_rows))]:
                row = _audit_redaction.mask_value(raw_row)
                await conn.execute(
                    "INSERT INTO mca_factcheck_evidence (run_id, evidence_id, "
                    "claim_part, "
                    "url, support, source_ref, published_at, "
                    "published_at_source, retrieved_at, temporal_relevance, "
                    "relation, source_kind, opened, strength, created_at) "
                    "VALUES (" + ",".join(["?"] * 15) + ")",
                    (run_id, row.get("evidence_id"), row.get("claim_part"),
                     row.get("url"),
                     row.get("support"),
                     _json_dumps_or_none(row.get("source_ref")),
                     row.get("published_at"), row.get("published_at_source"),
                     row.get("retrieved_at"), row.get("temporal_relevance"),
                     row.get("relation"), row.get("source_kind"),
                     (1 if row.get("opened") else 0)
                     if row.get("opened") is not None else None,
                     row.get("strength"), now))
                inserted += 1
            return inserted

        return int(await self.write_transaction(
            _body, op_name="record_factcheck_evidence"))

    async def list_factcheck_runs(self, *, chat_id: int | None = None,
                                  access_scope: str | None = None,
                                  limit: int = 50) -> list:
        """Последние runs для виджета «Аналитики» (D14). chat_id/access_scope
        заданы → фильтр (scope-выборка, TH-8); оба None → вся система
        (вызывающий обязан проверить global-admin)."""
        limit = max(1, min(int(limit or 50), 200))
        where, params = [], []
        if chat_id is not None:
            where.append("chat_id = ?")
            params.append(int(chat_id))
        if access_scope:
            where.append("access_scope = ?")
            params.append(str(access_scope))
        sql = ("SELECT * FROM mca_factcheck_runs "
               + (f"WHERE {' AND '.join(where)} " if where else "")
               + "ORDER BY created_at DESC, run_id DESC LIMIT ?")
        params.append(limit)
        cursor = await self.db.execute(sql, tuple(params))
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_factcheck_run(self, run_id: str):
        """Детали run по id (D14: timeline/каскад дат/trace). None — нет."""
        cursor = await self.db.execute(
            "SELECT * FROM mca_factcheck_runs WHERE run_id = ?",
            (str(run_id),))
        row = await cursor.fetchone()
        return dict(row) if row is not None else None

    async def get_factcheck_evidence(self, run_id: str) -> list:
        """Evidence-карточки прогона (D14)."""
        cursor = await self.db.execute(
            "SELECT * FROM mca_factcheck_evidence WHERE run_id = ? "
            "ORDER BY id ASC", (str(run_id),))
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    # ── mca-19 (ADR-1028-19 D2/D19): MediaAsset/MediaAnalysis — тонкие
    # методы ЕДИНОГО контракта v32. Валидность домена enforced вызывающим
    # (`services/mca_vision.py`); схема — последний рубеж (CHECK/UNIQUE).
    # Записи — только через `write_transaction` (mca-01). Кросс-чат
    # изоляция кеша — `access_scope` в ключе анализа/UNIQUE-грануле (TH-5).

    async def upsert_media_asset(self, rec: dict) -> str:
        """Get-or-create MediaAsset по детерминированному `asset_id`.

        Повторное наблюдение того же (chat, tg_id, file_unique_id, variant)
        не создаёт вторую строку; изменяемые поля (file_id/mime/геометрия/
        media_group) обновляются, `revision`/`content_hash` не трогаются
        (content_hash ставит только безопасная загрузка). Возвращает
        asset_id."""
        asset_id = str(rec["asset_id"])
        now = int(time.time())

        async def _body(conn):
            await conn.execute(
                "INSERT INTO mca_media_assets (asset_id, message_key, "
                "chat_id, tg_message_id, asset_kind, file_id, file_unique_id, "
                "size_variant, mime, byte_size, width, height, "
                "media_group_id, revision, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(asset_id) DO UPDATE SET "
                "message_key=COALESCE(excluded.message_key, message_key), "
                "file_id=COALESCE(excluded.file_id, file_id), "
                "mime=COALESCE(excluded.mime, mime), "
                "byte_size=COALESCE(excluded.byte_size, byte_size), "
                "width=COALESCE(excluded.width, width), "
                "height=COALESCE(excluded.height, height), "
                "media_group_id=COALESCE(excluded.media_group_id, "
                "media_group_id), "
                "updated_at=excluded.updated_at",
                (asset_id, rec.get("message_key"), rec.get("chat_id"),
                 rec.get("tg_message_id"), rec.get("asset_kind"),
                 rec.get("file_id"), rec.get("file_unique_id"),
                 rec.get("size_variant"), rec.get("mime"),
                 rec.get("byte_size"), rec.get("width"), rec.get("height"),
                 rec.get("media_group_id"), int(rec.get("revision", 1)),
                 now, now))
            return asset_id

        return str(await self.write_transaction(
            _body, op_name="upsert_media_asset"))

    async def set_media_asset_content_hash(self, asset_id: str,
                                           content_hash: str,
                                           *, expected_revision: int | None = None
                                           ) -> int | None:
        """CAS-привязка content-hash после безопасной загрузки (D19).

        `expected_revision` задан → fencing: обновление только при совпадении
        revision (возвращает НОВЫЙ revision; None = stale — гонку проиграли).
        Без expected — безусловная привязка (возвращает новый revision)."""

        async def _body(conn):
            if expected_revision is None:
                cur = await conn.execute(
                    "UPDATE mca_media_assets SET content_hash=?, "
                    "revision=revision+1, updated_at=? WHERE asset_id=?",
                    (content_hash, int(time.time()), asset_id))
            else:
                cur = await conn.execute(
                    "UPDATE mca_media_assets SET content_hash=?, "
                    "revision=revision+1, updated_at=? "
                    "WHERE asset_id=? AND revision=?",
                    (content_hash, int(time.time()), asset_id,
                     int(expected_revision)))
            return cur.rowcount or 0

        changed = int(await self.write_transaction(
            _body, op_name="set_media_asset_content_hash"))
        if not changed:
            return None
        cur = await self.db.execute(
            "SELECT revision FROM mca_media_assets WHERE asset_id=?",
            (asset_id,))
        row = await cur.fetchone()
        return int(row["revision"]) if row is not None else None

    async def get_media_assets_for_message(self, chat_id: int,
                                           tg_message_id: int) -> list[dict]:
        """Активы сообщения (альбом → несколько asset_id, общая
        media_group_id); сортировка по asset_id — детерминизм."""
        cur = await self.db.execute(
            "SELECT * FROM mca_media_assets "
            "WHERE chat_id=? AND tg_message_id=? ORDER BY asset_id",
            (int(chat_id), int(tg_message_id)))
        return [dict(r) for r in await cur.fetchall()]

    async def record_media_analysis(self, rec: dict) -> int:
        """Idempotent upsert MediaAnalysis по UNIQUE-грануле (D2/D19).

        Повтор той же гранулы (asset, scope, schema_version, config_revision,
        quality_profile, revision) из двух workers атомарен: второй получает
        СУЩЕСТВУЮЩИЙ id (singleflight, CA-19-9). Failed/pending не становятся
        success-кешем — это делает `get_ready_analysis`. Возвращает id."""
        now = int(time.time())

        async def _body(conn):
            cur = await conn.execute(
                "INSERT INTO mca_media_analyses (asset_id, access_scope, "
                "analysis_schema_version, analyzer_provider, analyzer_model, "
                "analyzer_config_revision, prompt_version, quality_profile, "
                "status, revision, config_revision, started_at, created_at, "
                "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT (asset_id, access_scope, analysis_schema_version,"
                " analyzer_config_revision, quality_profile, revision) "
                "DO NOTHING",
                (rec.get("asset_id"), rec.get("access_scope"),
                 int(rec.get("analysis_schema_version", 1)),
                 rec.get("analyzer_provider"), rec.get("analyzer_model"),
                 rec.get("analyzer_config_revision"),
                 rec.get("prompt_version"), rec.get("quality_profile"),
                 rec.get("status", "pending"),
                 int(rec.get("revision", 1)), rec.get("config_revision"),
                 rec.get("started_at", now), now, now))
            # Rework R1 (H-1, review T-5124): честное ветвление по rowcount.
            # Сработал ON CONFLICT DO NOTHING (rowcount=0) → cur.lastrowid —
            # stale rowid последней ЧУЖОЙ вставки shared-соединения, а НЕ id
            # нашей гранулы (прежний «truthy lastrowid» возвращал
            # несуществующий/чужой id → повторный платный vision-вызов с
            # потерей результата либо CAS-перезапись чужой analysis-строки).
            if (cur.rowcount or 0) > 0:
                return int(cur.lastrowid)
            # Конфликт UNIQUE-гранулы: истинный id уже существующей строки —
            # семантика «уже есть — вот он» (singleflight, CA-19-9).
            cur2 = await conn.execute(
                "SELECT id FROM mca_media_analyses WHERE asset_id=? AND "
                "access_scope=? AND analysis_schema_version=? AND "
                "analyzer_config_revision IS ? AND quality_profile=? AND "
                "revision=?",
                (rec.get("asset_id"), rec.get("access_scope"),
                 int(rec.get("analysis_schema_version", 1)),
                 rec.get("analyzer_config_revision"),
                 rec.get("quality_profile"), int(rec.get("revision", 1))))
            row = await cur2.fetchone()
            return int(row["id"]) if row is not None else 0

        return int(await self.write_transaction(
            _body, op_name="record_media_analysis"))

    async def finish_media_analysis(
            self, analysis_id: int, *, expected_revision: int, status: str,
            ocr_blocks=None, visual_description=None, uncertainty=None,
            source_coordinates=None, quality_flags=None, error_reason=None,
            self_reported_confidence=None, completed_at=None) -> bool:
        """CAS-завершение анализа (fencing по revision, D10/A66).

        Старый job (`expected_revision` не совпал) НЕ перезаписывает новый
        результат — возвращает False (stale discarded). `status` валидируется
        CHECK-ом схемы; честный исход: ready/no_text/unreadable/unsupported/
        unavailable/failed + error_reason для неуспеха."""
        import json as _json

        def _j(value):
            return _json.dumps(value, ensure_ascii=False) if value is not None \
                else None

        async def _body(conn):
            cur = await conn.execute(
                "UPDATE mca_media_analyses SET status=?, ocr_blocks=?, "
                "visual_description=?, uncertainty=?, source_coordinates=?, "
                "quality_flags=?, error_reason=?, self_reported_confidence=?, "
                "completed_at=COALESCE(?, ?), revision=revision+1, "
                "updated_at=? WHERE id=? AND revision=?",
                (status, _j(ocr_blocks), visual_description, _j(uncertainty),
                 _j(source_coordinates), _j(quality_flags), error_reason,
                 _j(self_reported_confidence), completed_at, int(time.time()),
                 int(time.time()), int(analysis_id), int(expected_revision)))
            return cur.rowcount or 0

        changed = int(await self.write_transaction(
            _body, op_name="finish_media_analysis"))
        return bool(changed)

    async def get_media_analysis(self, analysis_id: int) -> dict | None:
        cur = await self.db.execute(
            "SELECT * FROM mca_media_analyses WHERE id=?", (int(analysis_id),))
        row = await cur.fetchone()
        return dict(row) if row is not None else None

    async def get_ready_analysis(
            self, asset_id: str, access_scope: str, *,
            analysis_schema_version: int = 1,
            analyzer_config_revision: str | None = None,
            quality_profile: str = "default") -> dict | None:
        """Success-кеш по грануле: ТОЛЬКО status='ready' (failed/pending/
        unavailable не переиспользуются — D19). `revision` (CAS-счётчик
        результата) в ключ НЕ входит — гранула идентифицирует строку.
        MCA-19 Wave 2 (D19 `:1719`): `analyzer_config_revision=None` →
        БЕЗ фильтра по конфигурации анализатора — «смена модели сама по
        себе не инвалидирует успешные результаты» (reuse-ключ не содержит
        config; прецедент find_ready_analysis_by_content_hash).
        Заданное значение фильтруется точно (IS ?). Не-«ready» → None
        (честный промах кеша)."""
        if analyzer_config_revision is None:
            cur = await self.db.execute(
                "SELECT * FROM mca_media_analyses WHERE asset_id=? AND "
                "access_scope=? AND analysis_schema_version=? AND "
                "quality_profile=? AND status='ready' "
                "ORDER BY id DESC LIMIT 1",
                (asset_id, access_scope, int(analysis_schema_version),
                 quality_profile))
        else:
            cur = await self.db.execute(
                "SELECT * FROM mca_media_analyses WHERE asset_id=? AND "
                "access_scope=? AND analysis_schema_version=? AND "
                "analyzer_config_revision IS ? AND quality_profile=? AND "
                "status='ready' ORDER BY id DESC LIMIT 1",
                (asset_id, access_scope, int(analysis_schema_version),
                 analyzer_config_revision, quality_profile))
        row = await cur.fetchone()
        return dict(row) if row is not None else None

    async def find_ready_analysis_by_content_hash(
            self, content_hash: str, access_scope: str, *,
            analysis_schema_version: int = 1,
            quality_profile: str = "default") -> dict | None:
        """Кеш по байтам (D19): join через `mca_media_assets.content_hash`.

        Кросс-чат изоляция: `access_scope` — часть условия; анализ чужого
        scope не возвращается (TH-5, негативный тест SC-R3c). Автор/дата/
        пересылка берутся вызывающим из ТЕКУЩЕГО сообщения, не из кеша."""
        cur = await self.db.execute(
            "SELECT a.* FROM mca_media_analyses a "
            "JOIN mca_media_assets m ON m.asset_id = a.asset_id "
            "WHERE m.content_hash=? AND a.access_scope=? AND "
            "a.analysis_schema_version=? AND a.quality_profile=? AND "
            "a.status='ready' ORDER BY a.id DESC LIMIT 1",
            (content_hash, access_scope, int(analysis_schema_version),
             quality_profile))
        row = await cur.fetchone()
        return dict(row) if row is not None else None

    # ── mca-18 (ADR-1028-18 D1/D4): SelfModel — идентичность/типированная
    # память. Тонкие методы ЕДИНОГО контракта (graph_facts + v31); валидность
    # домена (запреты §28.3) enforced вызывающим (`services/mca_self_model.py`)
    # до записи; схема — последний рубеж (CHECK). Записи — только через
    # `write_transaction` (mca-01).

    async def get_self_identity(self) -> dict | None:
        """Субъект self (singleton `mca_self_identity`, v31). Fail-open:
        None = честный unknown (ошибка чтения НЕ сворачивается в пустоту —
        разрыв §28.1 `:1509`; различение ошибок — T-5087)."""
        try:
            cursor = await self.db.execute(
                "SELECT agent_id, bot_user_id, bound_at, note, updated_at "
                "FROM mca_self_identity WHERE id = true LIMIT 1")
            row = await cursor.fetchone()
        except Exception:
            logger.warning("[mca18] self identity read failed",
                           exc_info=True)
            return None
        if row is None:
            return None
        return {
            "agent_id": row["agent_id"],
            "bot_user_id": row["bot_user_id"],
            "bound_at": row["bound_at"],
            "note": row["note"],
            "updated_at": row["updated_at"],
        }

    async def rebind_self_identity(self, *, bot_user_id: int | None,
                                   note: str | None = None) -> dict | None:
        """ЯВНЫЙ rebind Telegram-аккаунта (admin-действие, §28.2 `:1517`):
        обновляет только `bot_user_id`/`bound_at`/`note`; `agent_id` НЕ
        меняется (стабильная идентичность переживает смену токена/модели/
        аккаунта-привязки). Через `write_transaction` (mca-01)."""
        now = int(time.time())

        async def _body(conn):
            await conn.execute(
                "UPDATE mca_self_identity SET bot_user_id = ?, bound_at = ?, "
                "note = ?, updated_at = ? WHERE id = true",
                (int(bot_user_id) if bot_user_id is not None else None,
                 now, (note or "").strip()[:200] or None, now))
            cursor = await conn.execute(
                "SELECT agent_id, bot_user_id, bound_at, note, updated_at "
                "FROM mca_self_identity WHERE id = true LIMIT 1")
            row = await cursor.fetchone()
            return dict(row) if row is not None else None

        return await self.write_transaction(_body, op_name="self_rebind")

    async def save_typed_fact(
            self, *, chat_id: int, fact: str, origin: str = "chat_history",
            expires_at: int | None = None, created_at: int | None = None,
            target_user: str | None = None, subject_entity_id: str | None
            = None, speaker_entity_id: str | None = None,
            perspective: str | None = None, memory_kind: str | None = None,
            scope: str | None = None, valid_from: int | None = None,
            valid_to: int | None = None, confidence_basis: str | None = None,
            weight: float = 0.5) -> int | None:
        """Типированная запись в СУЩЕСТВУЮЩУЮ `graph_facts` (расширение
        контракта mca-03/04a, НЕ копия графа): v31-колонки
        subject/speaker/perspective/memory_kind/scope/validity/confidence;
        `status`/`supersedes`/`weight`/provenance v17 — REUSE. CHECK схемы —
        последний рубеж (валидность enum); доменные запреты §28.3 enforced
        вызывающим до записи. FTS поддерживается. Через `write_transaction`
        (mca-01). Fail-open: None (пишущий путь фичи честно различает)."""
        text = str(fact or "").strip()
        if not text:
            return None
        ts = int(created_at if created_at is not None else time.time())

        async def _body(conn):
            cursor = await conn.execute(
                "INSERT INTO graph_facts (chat_id, fact, origin, expires_at, "
                "created_at, target_user, status, weight, last_confirmed_at, "
                "subject_entity_id, speaker_entity_id, perspective, "
                "memory_kind, scope, valid_from, valid_to, confidence_basis, "
                "revision) VALUES (?,?,?,?,?,?, 'confirmed', ?, ?, "
                "?,?,?,?,?,?,?,?,1)",
                (int(chat_id), text, origin, expires_at, ts, target_user,
                 float(weight), ts, subject_entity_id, speaker_entity_id,
                 perspective, memory_kind, scope, valid_from, valid_to,
                 confidence_basis))
            fid = int(cursor.lastrowid)
            await conn.execute(
                "INSERT INTO graph_facts_fts(rowid, fact) VALUES (?, ?)",
                (fid, text))
            return fid

        try:
            return await self.write_transaction(_body,
                                                op_name="typed_fact_save")
        except Exception:
            logger.warning("[mca18] typed fact save failed | chat=%s "
                           "| kind=%s", chat_id, memory_kind, exc_info=True)
            return None

    _TYPED_FACT_KEYS = ("id", "chat_id", "fact", "origin", "status", "weight",
                        "subject_entity_id", "speaker_entity_id",
                        "perspective", "memory_kind", "scope", "valid_from",
                        "valid_to", "confidence_basis", "revision",
                        "created_at")

    async def get_typed_fact(self, fact_id: int) -> dict | None:
        """Чтение типированного факта (roundtrip компилятора/тестов)."""
        try:
            cursor = await self.db.execute(
                "SELECT id, chat_id, fact, origin, status, weight, "
                "subject_entity_id, speaker_entity_id, perspective, "
                "memory_kind, scope, valid_from, valid_to, "
                "confidence_basis, revision, created_at FROM graph_facts "
                "WHERE id = ?", (int(fact_id),))
            row = await cursor.fetchone()
        except Exception:
            logger.warning("[mca18] typed fact read failed", exc_info=True)
            return None
        if row is None:
            return None
        return {k: row[k] for k in self._TYPED_FACT_KEYS}

    async def record_adoption_link(
            self, *, opinion_ref: str, basis_refs, adopted_at: int | None
            = None, subject_entity_id: str = "self",
            direction: str = "adopted") -> int | None:
        """Связь принятия мнения (v31 `mca_adoption_links`, D4): «я
        предпочитаю X» существует ТОЛЬКО с непустыми основаниями
        (`basis_refs` — mca_source_refs-id) и временем. Пустые основания →
        ValueError (повтор фразы группой сам по себе мнение не создаёт,
        §28.3 `:1546`). UNIQUE (subject, opinion_ref) — повторная запись
        того же мнения не дублируется (возвращает существующий id)."""
        bases = tuple(str(b) for b in (basis_refs or ()) if str(b).strip())
        if not bases or not str(opinion_ref or "").strip():
            raise ValueError(
                "adoption_link requires basis_refs and opinion_ref")
        ts = int(adopted_at if adopted_at is not None else time.time())

        async def _body(conn):
            cursor = await conn.execute(
                "INSERT INTO mca_adoption_links (subject_entity_id, "
                "opinion_ref, basis_refs, adopted_at, direction) "
                "VALUES (?,?,?,?,?) ON CONFLICT(subject_entity_id, "
                "opinion_ref) DO NOTHING",
                (subject_entity_id, str(opinion_ref).strip(),
                 json.dumps(bases, ensure_ascii=False), ts, direction))
            if cursor.lastrowid:
                return int(cursor.lastrowid)
            cursor = await conn.execute(
                "SELECT id FROM mca_adoption_links WHERE subject_entity_id "
                "= ? AND opinion_ref = ?",
                (subject_entity_id, str(opinion_ref).strip()))
            row = await cursor.fetchone()
            return int(row["id"]) if row is not None else None

        return await self.write_transaction(_body, op_name="adoption_link")

    async def list_adoption_links(self, subject_entity_id: str = "self"
                                  ) -> list[dict]:
        """Активные adoption-связи субъекта (позиции snapshot'а)."""
        try:
            cursor = await self.db.execute(
                "SELECT id, subject_entity_id, opinion_ref, basis_refs, "
                "adopted_at, direction FROM mca_adoption_links "
                "WHERE subject_entity_id = ? AND direction = 'adopted' "
                "ORDER BY adopted_at DESC, id DESC",
                (subject_entity_id,))
            rows = await cursor.fetchall()
        except Exception:
            logger.warning("[mca18] adoption links read failed",
                           exc_info=True)
            return []
        out: list[dict] = []
        for row in rows:
            try:
                bases = tuple(json.loads(row["basis_refs"] or "[]"))
            except (TypeError, ValueError):
                bases = ()
            out.append({
                "id": row["id"],
                "subject_entity_id": row["subject_entity_id"],
                "opinion_ref": row["opinion_ref"],
                "basis_refs": tuple(str(b) for b in bases),
                "adopted_at": row["adopted_at"],
                "direction": row["direction"],
            })
        return out

    async def observation_exists_by_legacy_ref(self, legacy_ref: int
                                               ) -> bool:
        """Идемпотентность legacy-разбора: observation с этим `legacy_ref`
        уже существует (повтор = no-op, D8)."""
        try:
            cursor = await self.db.execute(
                "SELECT 1 FROM mca_trait_observations WHERE legacy_ref = ? "
                "LIMIT 1", (int(legacy_ref),))
            return await cursor.fetchone() is not None
        except Exception:
            logger.warning("[mca18] legacy ref lookup failed",
                           exc_info=True)
            return True      # fail-closed: не порождаем дубли

    async def list_behavior_rules(self, agent_id: str,
                                  status: str = "active") -> list[dict]:
        """Правила черт субъекта по статусу (компилированное view черт
        snapshot'а; DDL v31 готов, lifecycle-запись — блок C)."""
        try:
            cursor = await self.db.execute(
                "SELECT id, agent_id, dimension, target_value, strength, "
                "confidence_basis, scope, applicability, exclusions, "
                "expiry_at, review_at, status, status_reason, "
                "source_observation_ids, version, "
                "event_dedup_hash, updated_at FROM mca_behavior_rules "
                "WHERE agent_id = ? AND status = ? "
                "ORDER BY updated_at DESC, id DESC",
                (agent_id, status))
            rows = await cursor.fetchall()
        except Exception:
            logger.warning("[mca18] behavior rules read failed",
                           exc_info=True)
            return []
        out: list[dict] = []
        for row in rows:
            out.append({
                "id": row["id"],
                "agent_id": row["agent_id"],
                "dimension": row["dimension"],
                "target_value": row["target_value"],
                "strength": row["strength"],
                "confidence_basis": row["confidence_basis"],
                "scope": row["scope"],
                "applicability": row["applicability"],
                "exclusions": row["exclusions"],
                "expiry_at": row["expiry_at"],
                "review_at": row["review_at"],
                "status": row["status"],
                "status_reason": row["status_reason"],
                "source_observation_ids": row["source_observation_ids"],
                "version": row["version"],
                "event_dedup_hash": row["event_dedup_hash"],
                "updated_at": row["updated_at"],
            })
        return out

    # ── mca-22 (ADR-1028-6 D2): Durable Own Output Ledger — write/read ──────
    # Запись ТОЛЬКО реально доставленных outputs (недоставленный draft — не
    # «слова бота»; `delivery_status='failed'` не пишется write-path'ом фичи).
    # Правка собственного сообщения → новая revision-строка (append-only,
    # UPDATE/DELETE не выполняются). R17: content_hash — sha256 текста.

    async def record_bot_output(
            self, *, chat_id: int, bot_user_id: int | None = None,
            tg_message_id: int | None = None, revision_no: int = 1,
            sent_at: int | None = None, parent_message_ref: str | None = None,
            output_kind: str = "direct_reply", content_text: str | None = None,
            content_ref: str | None = None, content_hash: str | None = None,
            correlation_id: str | None = None, source_feature: str | None
            = None, delivery_status: str = "delivered",
            created_at: int | None = None) -> int | None:
        """Записать доставленный output бота (append-only). Fail-open: None.

        Косвенный маркер недоставленного — write-path фичи не вызывает этот
        метод (reason_code `bot_output_undelivered_skipped`), в таблице
        `delivery_status` остаётся контрактом схемы."""
        if output_kind not in BOT_OUTPUT_KINDS:
            output_kind = "other"
        if delivery_status not in BOT_OUTPUT_DELIVERY_STATUSES:
            delivery_status = "unknown"
        now = int(created_at if created_at is not None else time.time())

        async def _body(conn):
            cursor = await conn.execute(
                "INSERT INTO mca_bot_outputs (bot_user_id, chat_id, "
                "tg_message_id, revision_no, sent_at, parent_message_ref, "
                "output_kind, content_text, content_ref, content_hash, "
                "correlation_id, source_feature, delivery_status, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (bot_user_id, int(chat_id), tg_message_id,
                 max(1, int(revision_no or 1)), sent_at, parent_message_ref,
                 output_kind, content_text, content_ref, content_hash,
                 correlation_id, source_feature, delivery_status, now))
            return int(cursor.lastrowid)

        try:
            return await self.write_transaction(
                _body, op_name="bot_output_record")
        except Exception:
            logger.warning("[mca22] bot_output record failed | chat=%s",
                           chat_id, exc_info=True)
            return None

    @staticmethod
    def _bot_output_row_to_dict(row) -> dict | None:
        if row is None:
            return None
        keys = ("output_id", "bot_user_id", "chat_id", "tg_message_id",
                "revision_no", "sent_at", "parent_message_ref", "output_kind",
                "content_text", "content_ref", "content_hash",
                "correlation_id", "source_feature", "delivery_status",
                "created_at")
        return {k: row[k] for k in keys}

    async def get_bot_output_by_tg(self, chat_id: int,
                                   tg_message_id: int) -> dict | None:
        """Ledger-строка по `(chat_id, tg_message_id)` — последняя revision."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM mca_bot_outputs "
                "WHERE chat_id = ? AND tg_message_id = ? "
                "ORDER BY revision_no DESC, output_id DESC LIMIT 1",
                (int(chat_id), int(tg_message_id)))
            return self._bot_output_row_to_dict(await cursor.fetchone())
        except Exception:
            return None

    async def find_bot_outputs_by_hash(self, chat_id: int, content_hash: str,
                                       limit: int = 5) -> list[dict]:
        """Exact-match поиск по content_hash в чате (quote-priority 5)."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM mca_bot_outputs "
                "WHERE chat_id = ? AND content_hash = ? AND "
                "delivery_status = 'delivered' "
                "ORDER BY output_id DESC LIMIT ?",
                (int(chat_id), str(content_hash), max(1, int(limit))))
            rows = await cursor.fetchall()
            return [d for d in (self._bot_output_row_to_dict(r)
                                for r in rows) if d is not None]
        except Exception:
            return []

    async def list_bot_outputs_between(self, chat_id: int, *, since_ts: int = 0,
                                       until_ts: int = 0, limit: int = 200,
                                       kinds: tuple[str, ...] | None = None
                                       ) -> list[dict]:
        """Delivered-outputs чата в диапазоне `sent_at` (UR-23 read-path).

        Аддитивный read-only доступ к ДОСТАВЛЕННЫМ строкам ledger'а для
        хронологии хода: диапазон `[since_ts, until_ts]`, ASC по фактической
        отправке (неизвестное время `sent_at IS NULL` остаётся вне диапазона
        и честно не датируется). `kinds` — фильтр `output_kind` (None = все).
        Индексы v22 (`chat_tg`/`hash`/`corr`) сохраняются; новых DDL нет."""
        try:
            clauses = ["chat_id = ?", "delivery_status = 'delivered'"]
            params: list = [int(chat_id)]
            if since_ts:
                clauses.append("sent_at IS NOT NULL AND sent_at >= ?")
                params.append(int(since_ts))
            if until_ts:
                clauses.append("(sent_at IS NULL OR sent_at <= ?)")
                params.append(int(until_ts))
            if kinds:
                marks = ",".join("?" for _ in kinds)
                clauses.append(f"output_kind IN ({marks})")
                params.extend(kinds)
            sql = ("SELECT * FROM mca_bot_outputs WHERE "
                   + " AND ".join(clauses)
                   + " ORDER BY sent_at ASC, output_id ASC LIMIT ?")
            params.append(max(1, int(limit)))
            cursor = await self.db.execute(sql, tuple(params))
            rows = await cursor.fetchall()
            return [d for d in (self._bot_output_row_to_dict(r)
                                for r in rows) if d is not None]
        except Exception:
            return []

    async def get_bot_output_revisions(self, chat_id: int,
                                       tg_message_id: int) -> list[dict]:
        """Все ревизии одного собственного сообщения (UR-23.3/23.4).

        Append-only: правка = новая строка; актуальная — `revision_no` max.
        История доступна только для явного вопроса о правке."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM mca_bot_outputs "
                "WHERE chat_id = ? AND tg_message_id = ? "
                "ORDER BY revision_no ASC, output_id ASC",
                (int(chat_id), int(tg_message_id)))
            rows = await cursor.fetchall()
            return [d for d in (self._bot_output_row_to_dict(r)
                                for r in rows) if d is not None]
        except Exception:
            return []

    async def list_recent_bot_outputs(self, chat_id: int, limit: int = 20,
                                      kinds: tuple[str, ...] | None = None
                                      ) -> list[dict]:
        """Последние delivered-outputs чата (thread_chain/история обещаний).

        kinds — фильтр по `output_kind` (None = все)."""
        try:
            if kinds:
                marks = ",".join("?" for _ in kinds)
                sql = (f"SELECT * FROM mca_bot_outputs WHERE chat_id = ? AND "
                       f"delivery_status = 'delivered' AND output_kind IN "
                       f"({marks}) ORDER BY output_id DESC LIMIT ?")
                params = (int(chat_id), *kinds, max(1, int(limit)))
            else:
                sql = ("SELECT * FROM mca_bot_outputs WHERE chat_id = ? AND "
                       "delivery_status = 'delivered' "
                       "ORDER BY output_id DESC LIMIT ?")
                params = (int(chat_id), max(1, int(limit)))
            cursor = await self.db.execute(sql, params)
            rows = await cursor.fetchall()
            return [d for d in (self._bot_output_row_to_dict(r)
                                for r in rows) if d is not None]
        except Exception:
            return []

    # ── ASAP 4.1 волна 2 (ADR-1028-8 D1, spec §1 A.1): durable per-run
    # snapshot окна Саммари (`summary_source_windows`, v24). Write-once:
    # INSERT без overwrite; повторный INSERT → IntegrityError → False
    # (guard-инвариант: UPDATE messages_json после создания = дефект —
    # UPDATE строки не существует ни в одной ветке кода, закреплён тестом).
    # R17: messages_json живёт только в БД, наружу не логируется.

    async def save_summary_source_window(
            self, *, run_id: str, chat_id: int, window_from: int | None,
            window_to: int | None, source_message_count: int,
            messages_json: str, created_at: int) -> bool:
        """Write-once запись snapshot'а окна (single write в SOURCE_READY).

        ``True`` — записан; ``False`` — run_id уже существует (в т.ч. незави-
        симый совпадающий run) — fail-open, без overwrite. Никогда не бросает."""
        async def _body(conn):
            cursor = await conn.execute(
                "INSERT INTO summary_source_windows (run_id, chat_id, "
                "window_from, window_to, source_message_count, "
                "messages_json, created_at) VALUES (?,?,?,?,?,?,?)",
                (str(run_id), int(chat_id), window_from, window_to,
                 int(source_message_count), str(messages_json),
                 int(created_at)))
            return True

        try:
            return await self.write_transaction(
                _body, op_name="summary_source_window_save")
        except Exception as exc:
            # Write-once guard: повторный INSERT того же run_id — честный
            # сигнал «snapshot уже создан» (без overwrite/UPDATE).
            if _summary_window_unique_violation(exc):
                logger.info(
                    "[summary41] source window already exists (write-once) | "
                    "run_id=%s", str(run_id)[:64])
                return False
            logger.warning(
                "[summary41] source window save failed | run_id=%s",
                str(run_id)[:64], exc_info=True)
            return False

    async def get_summary_source_window(self, run_id: str) -> dict | None:
        """Прочитать snapshot row по run_id (restart-safe; fail-open → None)."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM summary_source_windows WHERE run_id = ?",
                (str(run_id),))
            row = await cursor.fetchone()
            if row is None:
                return None
            return {
                "run_id": row["run_id"],
                "chat_id": row["chat_id"],
                "window_from": row["window_from"],
                "window_to": row["window_to"],
                "source_message_count": row["source_message_count"],
                "messages_json": row["messages_json"],
                "created_at": row["created_at"],
            }
        except Exception:
            logger.warning("[summary41] source window read failed "
                           "| run_id=%s", str(run_id)[:64], exc_info=True)
            return None

    async def purge_summary_source_windows(self, *, before_ts: int) -> int:
        """TTL-очистка snapshot'ов (единственный удалитель окон; только эта
        таблица, НИ ОДНОЙ существующей SQL). Fail-open → 0."""
        async def _body(conn):
            cursor = await conn.execute(
                "DELETE FROM summary_source_windows WHERE created_at < ?",
                (int(before_ts),))
            return int(cursor.rowcount or 0)

        try:
            return await self.write_transaction(
                _body, op_name="summary_source_window_purge")
        except Exception:
            logger.warning("[summary41] source window purge failed",
                           exc_info=True)
            return 0

    async def purge_summary_source_windows_gated(
            self, *, before_ts: int, terminal_states: tuple[str, ...]) -> int:
        """TTL-очистка окон с гейтом незавершённых run'ов (T-4616, spec §5
        E.1: purge только после DONE/FAILED).

        Удаляет окна старше горизонта, чей run терминален ИЛИ отсутствует
        в `summary_runs` (window-only контур волны 2 — совместимо: окна без
        run-row очищаются как раньше). Fail-open → 0."""
        states = tuple(str(s) for s in (terminal_states or ()))
        if not states:
            return await self.purge_summary_source_windows(before_ts=before_ts)

        async def _body(conn):
            marks = ",".join("?" for _ in states)
            cursor = await conn.execute(
                "DELETE FROM summary_source_windows WHERE created_at < ? AND "
                "run_id NOT IN (SELECT run_id FROM summary_runs WHERE "
                f"state NOT IN ({marks}))",
                (int(before_ts), *states))
            return int(cursor.rowcount or 0)

        try:
            return await self.write_transaction(
                _body, op_name="summary_source_window_purge_gated")
        except Exception:
            # fail-open: гейт не должен блокировать очистку — обычный путь.
            return await self.purge_summary_source_windows(before_ts=before_ts)

    # ── ASAP 4.1 волна 5 (T-4616/T-4617, spec §5 E.1/E.2; ADR-1028-8 D6):
    # durable SummaryRun (`summary_runs`) + append-only stage events
    # (`summary_run_stages`). Checkpoint run-state — ЗДЕСЬ, не в task_jobs
    # payload (L-EXTRA-6 не наследуется); mca_pipeline_runs не перегружается.
    # R17: в строках только state-машина/числа/safe refs (никаких текстов).

    _SUMMARY_RUN_COLS = ("run_id", "chat_id", "state", "manual",
                         "window_from", "window_to", "source_ref",
                         "publication_status", "publication_result_ref",
                         "pipeline_health", "created_at", "updated_at")

    async def create_summary_run(
            self, *, run_id: str, chat_id: int, state: str = "CREATED",
            manual: bool = False, created_at: int | None = None) -> bool:
        """Создать run-row (стабильный run_id, один раз; INSERT OR IGNORE
        — повторный вызов того же run_id идемпотентен). Fail-open → False."""
        now = int(created_at if created_at is not None else time.time())

        async def _body(conn):
            cursor = await conn.execute(
                "INSERT OR IGNORE INTO summary_runs (run_id, chat_id, state, "
                "manual, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                (str(run_id), int(chat_id), str(state or "CREATED"),
                 1 if manual else 0, now, now))
            return int(cursor.rowcount or 0)

        try:
            return bool(await self.write_transaction(
                _body, op_name="summary_run_create"))
        except Exception:
            logger.warning("[summary41] run create failed | run_id=%s",
                           str(run_id)[:64], exc_info=True)
            return False

    async def update_summary_run_state(
            self, run_id: str, state: str, *, window_from: int | None = None,
            window_to: int | None = None, source_ref: str | None = None,
            pipeline_health: str | None = None) -> bool:
        """Checkpoint run-state (§20 state machine; не immutable — это
        checkpoint, в отличие от write-once snapshot'а окна). Adдитивные
        поля пишутся только при переданных not-None значениях."""
        sets = ["state = ?", "updated_at = ?"]
        params: list = [str(state), int(time.time())]
        if window_from is not None:
            sets.append("window_from = ?")
            params.append(int(window_from))
        if window_to is not None:
            sets.append("window_to = ?")
            params.append(int(window_to))
        if source_ref is not None:
            sets.append("source_ref = ?")
            params.append(str(source_ref))
        if pipeline_health is not None:
            sets.append("pipeline_health = ?")
            params.append(str(pipeline_health))
        params.append(str(run_id))

        async def _body(conn):
            cursor = await conn.execute(
                f"UPDATE summary_runs SET {', '.join(sets)} "
                "WHERE run_id = ?", tuple(params))
            return cursor.rowcount

        try:
            return bool(await self.write_transaction(
                _body, op_name="summary_run_state"))
        except Exception:
            logger.warning("[summary41] run state update failed | run_id=%s",
                           str(run_id)[:64], exc_info=True)
            return False

    async def set_summary_run_publication(
            self, run_id: str, publication_status: str, *,
            result_ref: str | None = None) -> bool:
        """publication_status (T-4617: PUBLISHING фиксируется ДО отправки;
        published/failed — по исходу). Существующий published никогда не
        перезаписывается (идемпотентность — двойной финал невозможен)."""
        async def _body(conn):
            cursor = await conn.execute(
                "SELECT publication_status FROM summary_runs WHERE "
                "run_id = ?", (str(run_id),))
            row = await cursor.fetchone()
            if row is None:
                return 0
            if str(row["publication_status"] or "") == "published":
                return 0        # уже опубликован — no-op (идемпотентность)
            if result_ref is not None:
                cursor = await conn.execute(
                    "UPDATE summary_runs SET publication_status = ?, "
                    "publication_result_ref = ?, updated_at = ? "
                    "WHERE run_id = ?",
                    (str(publication_status),
                     str(result_ref), int(time.time()), str(run_id)))
            else:
                cursor = await conn.execute(
                    "UPDATE summary_runs SET publication_status = ?, "
                    "updated_at = ? WHERE run_id = ?",
                    (str(publication_status), int(time.time()), str(run_id)))
            return cursor.rowcount

        try:
            return bool(await self.write_transaction(
                _body, op_name="summary_run_publication"))
        except Exception:
            logger.warning("[summary41] run publication update failed "
                           "| run_id=%s", str(run_id)[:64], exc_info=True)
            return False

    async def get_summary_run(self, run_id: str) -> dict | None:
        """Прочитать run-row (restart-safe resume; fail-open → None)."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM summary_runs WHERE run_id = ?", (str(run_id),))
            row = await cursor.fetchone()
            if row is None:
                return None
            return {k: row[k] for k in self._SUMMARY_RUN_COLS}
        except Exception:
            logger.warning("[summary41] run read failed | run_id=%s",
                           str(run_id)[:64], exc_info=True)
            return None

    async def get_active_summary_run_for_chat(self, chat_id: int) -> dict | None:
        """Незавершённый run чата (T-4617 resume §21: рестарт не начинает
        Summary заново — докатывается ЭТОТ run). Терминальные состояния
        исключены; самый свежий по created_at."""
        marks = ",".join("?" for _ in ("DONE", "DEGRADED", "FAILED"))
        try:
            cursor = await self.db.execute(
                "SELECT * FROM summary_runs WHERE chat_id = ? AND "
                f"state NOT IN ({marks}) ORDER BY created_at DESC LIMIT 1",
                (int(chat_id), "DONE", "DEGRADED", "FAILED"))
            row = await cursor.fetchone()
            if row is None:
                return None
            return {k: row[k] for k in self._SUMMARY_RUN_COLS}
        except Exception:
            logger.warning("[summary41] active run read failed | chat=%s",
                           chat_id, exc_info=True)
            return None

    async def get_bot_output_by_correlation(
            self, chat_id: int, correlation_id: str) -> dict | None:
        """Последний доставленный output run'а по correlation_id
        (T-4617 reconcile kill-in-PUBLISHING: sent unknown → ledger-факт).
        Индекс `idx_mca_bot_outputs_corr`; fail-open → None."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM mca_bot_outputs WHERE chat_id = ? AND "
                "correlation_id = ? AND delivery_status = 'delivered' "
                "ORDER BY output_id DESC LIMIT 1",
                (int(chat_id), str(correlation_id)))
            row = await cursor.fetchone()
            return self._bot_output_row_to_dict(row) if row is not None \
                else None
        except Exception:
            return None

    async def get_bot_output_by_content_ref(
            self, chat_id: int, content_ref: str) -> dict | None:
        """Последний доставленный output по точной ссылке на артефакт.

        Read-only fallback для durable эффекта магазина: рестарт с
        ``effect_delivering`` сверяет ``artifact:<asset_id>``, чтобы не
        отправлять вторую копию. Новых таблиц/DDL нет; fail-open → None."""
        key = str(content_ref or "").strip()
        if not key:
            return None
        try:
            cursor = await self.db.execute(
                "SELECT * FROM mca_bot_outputs WHERE chat_id = ? AND "
                "content_ref = ? AND delivery_status = 'delivered' "
                "ORDER BY output_id DESC LIMIT 1",
                (int(chat_id), key))
            row = await cursor.fetchone()
            return self._bot_output_row_to_dict(row) if row is not None \
                else None
        except Exception:
            return None

    async def record_summary_run_stage(
            self, run_id: str, stage: str, *, status: str = "ok",
            started_at: int | None = None, attempt: int = 0,
            provider: str | None = None, model: str | None = None,
            result_ref: str | None = None,
            reason_code: str | None = None) -> int | None:
        """Append-only stage event (§50.54, T-4616): одна строка на
        завершённую стадию/попытку (retry = НОВАЯ строка; история не
        переиспользуется и не удаляется — единственный UPDATE surface у
        таблицы отсутствует вовсе). Возвращает stage_id (fail-open → None)."""
        now = int(time.time())
        start = int(started_at) if started_at is not None else now

        async def _body(conn):
            cursor = await conn.execute(
                "INSERT INTO summary_run_stages (run_id, stage, status, "
                "started_at, last_activity_at, finished_at, attempt, "
                "provider, model, result_ref, reason_code) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (str(run_id), str(stage), str(status), start, now, now,
                 max(0, int(attempt or 0)),
                 str(provider) if provider else None,
                 str(model) if model else None,
                 str(result_ref) if result_ref else None,
                 str(reason_code) if reason_code else None))
            return int(cursor.lastrowid)

        try:
            return await self.write_transaction(
                _body, op_name="summary_run_stage_record")
        except Exception:
            logger.warning("[summary41] stage record failed | run_id=%s "
                           "| stage=%s", str(run_id)[:64], str(stage),
                           exc_info=True)
            return None

    async def list_summary_run_stages(self, run_id: str) -> list[dict]:
        """Stage-история run'а (append-only порядок; источник Inspector'а
        зоны G — structured state, не парсинг логов)."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM summary_run_stages WHERE run_id = ? "
                "ORDER BY id ASC", (str(run_id),))
            rows = await cursor.fetchall()
            out = []
            for row in rows:
                out.append({
                    "id": row["id"], "run_id": row["run_id"],
                    "stage": row["stage"], "status": row["status"],
                    "started_at": row["started_at"],
                    "last_activity_at": row["last_activity_at"],
                    "finished_at": row["finished_at"],
                    "attempt": row["attempt"], "provider": row["provider"],
                    "model": row["model"], "result_ref": row["result_ref"],
                    "reason_code": row["reason_code"]})
            return out
        except Exception:
            logger.warning("[summary41] stage list failed | run_id=%s",
                           str(run_id)[:64], exc_info=True)
            return []

    async def last_completed_summary_run_stage(self, run_id: str
                                               ) -> dict | None:
        """Последняя успешно завершённая стадия (resume после рестарта,
        §21: продолжение с неё)."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM summary_run_stages WHERE run_id = ? AND "
                "status IN ('ok', 'degraded') ORDER BY id DESC LIMIT 1",
                (str(run_id),))
            row = await cursor.fetchone()
            if row is None:
                return None
            return {"stage": row["stage"], "status": row["status"],
                    "finished_at": row["finished_at"],
                    "attempt": row["attempt"],
                    "result_ref": row["result_ref"]}
        except Exception:
            logger.warning("[summary41] stage read failed | run_id=%s",
                           str(run_id)[:64], exc_info=True)
            return None

    async def purge_expired_summary_runs(
            self, *, before_ts: int, terminal_states: tuple[str, ...]) -> int:
        """TTL-очистка run'ов + стадий (T-4616: гейт ТОЛЬКО после
        DONE/FAILED/DEGRADED — незавершённые/активные run'ы не задеваются;
        их окна защищены тем же гейтом). Возвращает число удалённых run'ов."""
        states = tuple(str(s) for s in (terminal_states or ()))
        if not states:
            return 0

        async def _body(conn):
            marks = ",".join("?" for _ in states)
            cursor = await conn.execute(
                "SELECT run_id FROM summary_runs WHERE updated_at < ? AND "
                f"state IN ({marks})", (int(before_ts), *states))
            ids = [r["run_id"] for r in await cursor.fetchall()]
            for rid in ids:
                await conn.execute(
                    "DELETE FROM summary_run_stages WHERE run_id = ?", (rid,))
                await conn.execute(
                    "DELETE FROM summary_source_windows WHERE run_id = ?",
                    (rid,))
                await conn.execute(
                    "DELETE FROM summary_runs WHERE run_id = ?", (rid,))
            return len(ids)

        try:
            return int(await self.write_transaction(
                _body, op_name="summary_run_purge") or 0)
        except Exception:
            logger.warning("[summary41] run purge failed", exc_info=True)
            return 0

    async def resolve_source_ref_ids(self, chat_id: int,
                                     entity_pairs: list[tuple[str, str]]
                                     ) -> dict[tuple[str, str], int]:
        """Batched get-or-lookup SourceRef id по (entity_type, entity_id)
        (mca-04a; ОДИН SELECT, без N+1 — §30). Только существующие ссылки
        попадают в результат (создание — обязанность producers, не read)."""
        if not entity_pairs:
            return {}
        try:
            marks = ",".join("(?,?)" for _ in entity_pairs)
            sql = (f"SELECT entity_type, entity_id, source_ref_id "
                   f"FROM mca_source_refs WHERE chat_id = ? AND "
                   f"(entity_type, entity_id) IN ({marks})")
            params: list = [int(chat_id)]
            for etype, eid in entity_pairs:
                params.extend([str(etype), str(eid)])
            cursor = await self.db.execute(sql, tuple(params))
            rows = await cursor.fetchall()
            return {(r["entity_type"], r["entity_id"]):
                    int(r["source_ref_id"]) for r in rows}
        except Exception:
            return {}

    # ── mca-04b (ADR-1027-9 D8): регистр поколений + staging + активация ────
    # Атомарная активация — одна короткая транзакция под single-writer
    # (`write_transaction`); прежняя версия (`active`) → `superseded` и
    # остаётся в `graph_facts` (не удаляется); повтор/рестарт идемпотентны.
    # MCA14-R3: без долгой транзакции (чтение/LLM/staging — снаружи).

    async def create_dossier_generation(
            self, chat_id: int, subject_ref_id: int, *,
            scope_kind: str | None = None, range_from_ts: int | None = None,
            range_to_ts: int | None = None, snapshot_boundary_ts: int | None
            = None, snapshot_boundary_id: int | None = None,
            extractor_version: str | None = None,
            kernel_version: str | None = None, counters_json: str | None
            = None, staging_ref: str | None = None,
            supersedes_generation_id: str | None = None,
            backup_ref: str | None = None,
            now: int | None = None) -> str | None:
        """Зарегистрировать поколение досье со статусом `building`.

        Возвращает `generation_id` (UUID4 hex) или None (fail-open: ошибка/
        provenance-реестр недоступен). Одна `active` на (chat, subject)
        гарантируется partial UNIQUE при активации."""
        import uuid
        generation_id = uuid.uuid4().hex
        ts = int(now if now is not None else time.time())

        async def _body(_conn):
            await self.db.execute(
                "INSERT INTO mca_dossier_generations (generation_id, chat_id, "
                "subject_ref_id, state, scope_kind, range_from_ts, "
                "range_to_ts, snapshot_boundary_ts, snapshot_boundary_id, "
                "extractor_version, kernel_version, counters_json, "
                "staging_ref, supersedes_generation_id, backup_ref, "
                "created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (generation_id, int(chat_id), int(subject_ref_id), "building",
                 scope_kind, range_from_ts, range_to_ts, snapshot_boundary_ts,
                 snapshot_boundary_id,
                 str(extractor_version or "unknown"), kernel_version,
                 counters_json, staging_ref, supersedes_generation_id,
                 backup_ref, ts))
            return generation_id

        try:
            return await self.write_transaction(
                _body, op_name="dossier_generation_create")
        except Exception:
            logger.warning("[database] dossier generation create failed",
                           exc_info=True)
            return None

    async def get_dossier_generation(self, generation_id: str) -> dict | None:
        """Поколение по id или None (fail-open)."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM mca_dossier_generations WHERE generation_id = ?",
                (str(generation_id),))
            row = await cursor.fetchone()
            return dict(row) if row is not None else None
        except Exception:
            logger.debug("[database] dossier generation read failed",
                         exc_info=True)
            return None

    async def get_active_dossier_generation(
            self, chat_id: int, subject_ref_id: int) -> dict | None:
        """Активное поколение (chat, subject) или None (fail-open)."""
        try:
            cursor = await self.db.execute(
                "SELECT * FROM mca_dossier_generations WHERE chat_id = ? AND "
                "subject_ref_id = ? AND state = 'active'",
                (int(chat_id), int(subject_ref_id)))
            row = await cursor.fetchone()
            return dict(row) if row is not None else None
        except Exception:
            logger.debug("[database] active dossier generation read failed",
                         exc_info=True)
            return None

    async def set_dossier_generation_state(
            self, generation_id: str, state: str, *,
            counters_json: str | None = None, staging_ref: str | None = None,
            backup_ref: str | None = None, finished: bool = False,
            now: int | None = None) -> bool:
        """Обновить состояние поколения (building→failed/active и т. п.).

        Активацию выполняет `activate_dossier_generation` (атомарно) — здесь
        только служебные переходы (failed/superseded вручную не ставятся).
        False — поколение не найдено/ошибка."""
        if state not in (DOSSIER_GENERATION_STATES - {"active", "superseded"}):
            logger.warning(
                "[database] set_dossier_generation_state: state=%s не "
                "допустим через этот путь (активация — атомарная)", state)
            return False
        ts = int(now if now is not None else time.time())
        sets = ["state = ?"]
        params: list = [state]
        if counters_json is not None:
            sets.append("counters_json = ?")
            params.append(counters_json)
        if staging_ref is not None:
            sets.append("staging_ref = ?")
            params.append(staging_ref)
        if backup_ref is not None:
            sets.append("backup_ref = ?")
            params.append(backup_ref)
        if finished:
            sets.append("finished_at = ?")
            params.append(ts)

        async def _body(_conn):
            await self.db.execute(
                f"UPDATE mca_dossier_generations SET {', '.join(sets)} "
                "WHERE generation_id = ?", [*params, str(generation_id)])
            return True

        try:
            return bool(await self.write_transaction(
                _body, op_name="dossier_generation_state"))
        except Exception:
            logger.warning("[database] dossier generation state update failed",
                           exc_info=True)
            return False

    async def insert_dossier_staging_item(
            self, generation_id: str, item_kind: str, *,
            subject_ref_id: int | None = None, source_ref_id: int | None
            = None, classification: str | None = None, payload: dict | None
            = None, verification: str = "tentative",
            extractor_version: str | None = None,
            now: int | None = None) -> int | None:
        """Добавить staged-элемент (до активации читателям не виден).

        Возвращает `staging_id` или None (fail-open). `payload` — R17-safe
        структура (без сырого контекста)."""
        if item_kind not in DOSSIER_STAGING_ITEM_KINDS:
            logger.warning("[database] staging item kind=%s недопустим",
                           item_kind)
            return None
        if verification not in DOSSIER_STAGING_VERIFICATIONS:
            verification = "tentative"
        ts = int(now if now is not None else time.time())

        async def _body(_conn):
            cursor = await self.db.execute(
                "INSERT INTO mca_dossier_staging_items (generation_id, "
                "item_kind, subject_ref_id, source_ref_id, classification, "
                "payload_json, verification, extractor_version, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (str(generation_id), item_kind, subject_ref_id, source_ref_id,
                 classification,
                 json.dumps(payload or {}, ensure_ascii=False), verification,
                 extractor_version, ts))
            return int(cursor.lastrowid or 0)

        try:
            return await self.write_transaction(
                _body, op_name="dossier_staging_insert")
        except Exception:
            logger.warning("[database] staging item insert failed",
                           exc_info=True)
            return None

    async def list_dossier_staging_items(
            self, generation_id: str) -> list[dict]:
        """Staged-элементы поколения (по `staging_id` ASC)."""
        try:
            cursor = await self.db.execute(
                "SELECT staging_id, generation_id, item_kind, subject_ref_id, "
                "source_ref_id, classification, payload_json, verification, "
                "extractor_version, created_at FROM mca_dossier_staging_items "
                "WHERE generation_id = ? ORDER BY staging_id ASC",
                (str(generation_id),))
            return [dict(r) for r in await cursor.fetchall()]
        except Exception:
            logger.debug("[database] staging items read failed",
                         exc_info=True)
            return []

    async def activate_dossier_generation(
            self, generation_id: str, *, now: int | None = None) -> dict:
        """Атомарная активация поколения досье (ADR-1027-9 D8, SC-12).

        Одна короткая транзакция под single-writer:
          1. применить staged-элементы к `graph_facts`
             (с `dossier_generation_id` = поколение; идемпотентно — дедуп
             портрет/личный факт/мем);
          2. прежнее `active` (chat, subject) → `superseded` (+superseded_at);
          3. поколение `building` → `active` (+activated_at).

        Идемпотентно: повтор на `active`-поколении — no-op (ничего не
        удваивается). Строки `superseded`-поколения НЕ удаляются (прежняя
        версия доступна до замены/для rollback). Ручные правки
        (`persona_dossier_overrides`) и исходные сообщения не затрагиваются.
        Возврат: `{"applied", "superseded_generation_id", "state"}`.
        Бросает `ValueError` при недопустимом переходе (failed/unknown)."""
        ts = int(now if now is not None else time.time())
        result = {"applied": 0, "superseded_generation_id": None,
                  "state": "unknown"}

        async def _body(_conn):
            cursor = await self.db.execute(
                "SELECT generation_id, chat_id, subject_ref_id, state, "
                "supersedes_generation_id FROM mca_dossier_generations "
                "WHERE generation_id = ?", (str(generation_id),))
            gen = await cursor.fetchone()
            if gen is None:
                raise ValueError("generation_not_found")
            if gen["state"] == "active":
                # Идемпотентный повтор — ничего не применяем повторно.
                result["state"] = "active"
                return result
            if gen["state"] != "building":
                raise ValueError(f"generation_state_invalid:{gen['state']}")
            chat_id = int(gen["chat_id"])
            subject_ref_id = int(gen["subject_ref_id"])
            # 1. Применить staged-элементы (идемпотентно).
            cursor = await self.db.execute(
                "SELECT staging_id, item_kind, subject_ref_id, source_ref_id, "
                "classification, payload_json, verification, "
                "extractor_version FROM mca_dossier_staging_items "
                "WHERE generation_id = ? ORDER BY staging_id ASC",
                (str(generation_id),))
            items = await cursor.fetchall()
            applied = 0
            for item in items:
                try:
                    payload = json.loads(item["payload_json"] or "{}")
                except (TypeError, ValueError):
                    payload = {}
                kind = str(item["item_kind"] or "")
                target = str(payload.get("target_user") or "").strip()
                if kind == "portrait":
                    text = _dossier_render_portrait(payload)
                    if not text or not target:
                        continue
                    cursor = await self.db.execute(
                        "SELECT id FROM graph_facts WHERE chat_id = ? AND "
                        "target_user = ? AND status = 'dossier_portrait' "
                        "ORDER BY id DESC LIMIT 1", (chat_id, target))
                    row = await cursor.fetchone()
                    meta_json = json.dumps({
                        "generated": True, "generator": "layer_b",
                        "contract_version": 2,
                        "generation_id": str(generation_id),
                        "patterns": [str(x) for x in
                                     (payload.get("patterns") or [])],
                        "themes": [str(x) for x in
                                   (payload.get("themes") or [])],
                        "updated_at": ts,
                    }, ensure_ascii=False)
                    if row is None:
                        cursor = await self.db.execute(
                            "INSERT INTO graph_facts (chat_id, fact, origin, "
                            "expires_at, created_at, target_user, status, "
                            "weight, last_confirmed_at, importance, kind, "
                            "belief_meta, dossier_generation_id) "
                            "VALUES (?,?,'chat_history',NULL,?,?,"
                            "'dossier_portrait',0.3,?,"
                            "5,'fact',?,?)",
                            (chat_id, text, ts, target, ts, meta_json,
                             str(generation_id)))
                        fid = cursor.lastrowid
                        # FTSI-ACC-01 (p0-fts-index-integrity-01): прямой
                        # INSERT в обход insert_graph_fact обязан писать и
                        # FTS-строку — иначе портрет остаётся вне индекса
                        # (missing docsize) до следующей активации/rebuild.
                        await self.db.execute(
                            "INSERT INTO graph_facts_fts(rowid, fact) "
                            "VALUES (?, ?)", (fid, text))
                    else:
                        fid = int(row["id"])
                        # FIX (инвариант 10): прежний портрет — в историю
                        # meta (не стирается), строка обновляется на месте.
                        cursor = await self.db.execute(
                            "SELECT belief_meta FROM graph_facts WHERE "
                            "id = ?", (fid,))
                        old = await cursor.fetchone()
                        prev_meta: dict = {}
                        try:
                            parsed = json.loads(
                                (old["belief_meta"] if old else "") or "{}")
                            if isinstance(parsed, dict):
                                prev_meta = parsed
                        except (TypeError, ValueError):
                            prev_meta = {}
                        history = list(prev_meta.get("portrait_history") or [])
                        prev_text = prev_meta.get("previous_text")
                        if prev_text:
                            history.append({
                                "text": str(prev_text)[:400],
                                "updated_at": int(
                                    prev_meta.get("updated_at") or 0)})
                        history = history[-4:]
                        prev_meta.update({
                            "previous_text": text,
                            "portrait_history": history,
                            "updated_at": ts,
                            "generation_id": str(generation_id),
                        })
                        await self.db.execute(
                            "DELETE FROM graph_facts_fts WHERE rowid = ?",
                            (fid,))
                        await self.db.execute(
                            "UPDATE graph_facts SET fact = ?, belief_meta = ?,"
                            " created_at = ?, dossier_generation_id = ? "
                            "WHERE id = ?",
                            (text, json.dumps(prev_meta, ensure_ascii=False),
                             ts, str(generation_id), fid))
                        await self.db.execute(
                            "INSERT INTO graph_facts_fts(rowid, fact) "
                            "VALUES (?, ?)", (fid, text))
                    applied += 1
                elif kind == "person_fact":
                    text = str(payload.get("text") or "").strip()
                    if not text:
                        continue
                    cursor = await self.db.execute(
                        "SELECT 1 FROM graph_facts WHERE chat_id = ? AND "
                        "fact = ? AND status = 'unconfirmed' LIMIT 1",
                        (chat_id, text))
                    if await cursor.fetchone() is not None:
                        continue                     # дедуп (идемпотентность)
                    method = payload.get("attribution_method") or "third_party"
                    akind = payload.get("assertion_kind") or "unknown"
                    cursor = await self.db.execute(
                        "INSERT INTO graph_facts (chat_id, fact, origin, "
                        "expires_at, created_at, target_user, status, weight,"
                        " last_confirmed_at, importance, kind, "
                        "subject_ref_id, attribution_method, assertion_kind,"
                        " extractor_version, provenance_channel, "
                        "dossier_generation_id) "
                        "VALUES (?,?,'chat_history',NULL,?,?,'unconfirmed',"
                        "0.5,?,5,'fact',"
                        "?,?,?,?,'dossier_layer_b',?)",
                        (chat_id, text, ts, target, ts,
                         item["subject_ref_id"], method, akind,
                         item["extractor_version"]
                         or _provenance_extractor_version(),
                         str(generation_id)))
                    fid = cursor.lastrowid
                    await self.db.execute(
                        "INSERT INTO graph_facts_fts(rowid, fact) VALUES "
                        "(?, ?)", (fid, text))
                    applied += 1
                elif kind == "meme":
                    text = str(payload.get("text") or "").strip()
                    if not text or not target:
                        continue
                    cursor = await self.db.execute(
                        "SELECT 1 FROM graph_facts WHERE chat_id = ? AND "
                        "target_user = ? AND fact = ? AND status = "
                        "'chat_meme' LIMIT 1", (chat_id, target, text))
                    if await cursor.fetchone() is not None:
                        continue
                    cursor = await self.db.execute(
                        "INSERT INTO graph_facts (chat_id, fact, origin, "
                        "expires_at, created_at, target_user, status, weight,"
                        " last_confirmed_at, importance, kind, belief_meta, "
                        "dossier_generation_id) "
                        "VALUES (?,?,'chat_history',NULL,?,?,'chat_meme',0.4,"
                        "?,5,'fact',"
                        "?,?)",
                        (chat_id, text, ts, target, ts,
                         json.dumps({"meme": True, "source": "dossier",
                                     "classified_by": "llm",
                                     "confidence": 0.8, "created_at": ts},
                                    ensure_ascii=False),
                         str(generation_id)))
                    fid = cursor.lastrowid
                    await self.db.execute(
                        "INSERT INTO graph_facts_fts(rowid, fact) VALUES "
                        "(?, ?)", (fid, text))
                    applied += 1
            result["applied"] = applied
            # 2. Прежнее active → superseded.
            cursor = await self.db.execute(
                "SELECT generation_id FROM mca_dossier_generations WHERE "
                "chat_id = ? AND subject_ref_id = ? AND state = 'active'",
                (chat_id, subject_ref_id))
            prev = await cursor.fetchone()
            if prev is not None:
                await self.db.execute(
                    "UPDATE mca_dossier_generations SET state = 'superseded',"
                    " finished_at = ? WHERE generation_id = ?",
                    (ts, prev["generation_id"]))
                result["superseded_generation_id"] = prev["generation_id"]
            # 3. building → active.
            await self.db.execute(
                "UPDATE mca_dossier_generations SET state = 'active', "
                "activated_at = ?, finished_at = ? WHERE generation_id = ?",
                (ts, ts, str(generation_id)))
            result["state"] = "active"
            return result

        return await self.write_transaction(
            _body, op_name="dossier_generation_activate")

    # ── D12 (asap5-final-fixes, T-5258, 13D/13E): state machine реестра ────
    # Словарь статусов РАСШИРЯЕТСЯ значениями state machine миграций поверх
    # существующего TEXT-столбца (CHECK нет; per-chat = index-namespace):
    # ACTIVE_OLD → BUILDING_TARGET → CATCHING_UP → READY → atomic PROMOTE
    # (active) + FAILED/SUPERSEDED/CANCELLED/BLOCKED. ΔDDL = 0.
    EGEN_ACTIVE_OLD = "active_old"
    EGEN_BUILDING_TARGET = "building_target"
    EGEN_CATCHING_UP = "catching_up"
    EGEN_READY = "ready"
    EGEN_BLOCKED = "blocked"

    _EGEN_TRANSITIONS: dict[str, frozenset] = {
        # машина миграций (13E)
        "building": frozenset({"building_target", "blocked", "failed",
                               "superseded", "cancelled"}),
        "building_target": frozenset({"catching_up", "blocked", "failed",
                                      "superseded", "cancelled"}),
        "catching_up": frozenset({"ready", "building_target", "blocked",
                                  "failed", "superseded", "cancelled"}),
        "ready": frozenset({"active", "catching_up", "failed",
                            "superseded", "cancelled"}),
        "active_old": frozenset({"superseded", "active"}),
        # терминалы/легаси: валидатор НЕ пускает тихий выход (frozen);
        # легаси-пути (_activate и др.) работают напрямую с SQL и этот
        # OPT-IN хелпер не используют.
        "active": frozenset({"superseded", "active_old"}),
        "validated": frozenset({"active", "failed", "superseded"}),
        "failed": frozenset({"building", "building_target"}),
        "superseded": frozenset(),
        "cancelled": frozenset(),
        "blocked": frozenset({"building_target", "building", "failed",
                              "cancelled", "superseded"}),
    }

    async def set_embedding_generation_status(self, generation_id: str,
                                              new_status: str) -> bool:
        """Валидированный переход статуса поколения (D12, 13E). Известные
        пары «старый→новый» разрешает словарь; легаси-переходы существующих
        путей (_activate и др.) не через этот хелпер — он OPT-IN для
        migration-машины. Неизвестная пара → False (без тихой перезаписи).
        Fail-open: ошибка БД → False."""
        new_status = str(new_status or "").strip()
        if not new_status or not str(generation_id):
            return False
        try:
            cursor = await self.db.execute(
                "SELECT status FROM mca_embedding_index_generations "
                "WHERE generation_id = ?", (str(generation_id),))
            row = await cursor.fetchone()
            if row is None:
                return False
            old = str(row["status"] or "")
            allowed = self._EGEN_TRANSITIONS.get(old)
            if allowed is not None and new_status not in allowed:
                return False
            now = int(time.time())
            sets = ["status = ?"]
            params: list = [new_status]
            if new_status == "active":
                sets.append("activated_at = ?")
                params.append(now)
                sets.append("superseded_at = NULL")
            elif new_status == "superseded":
                sets.append("superseded_at = ?")
                params.append(now)
            params.append(str(generation_id))
            await self.db.execute(
                "UPDATE mca_embedding_index_generations SET "
                + ", ".join(sets) + " WHERE generation_id = ?", tuple(params))
            await self.db.commit()
            return True
        except Exception:
            logger.warning("[database] set_embedding_generation_status failed",
                           exc_info=True)
            return False

    async def get_active_embedding_generations(self) -> list[dict]:
        """Все активные поколения (инвариант §8.1 «(namespace, index) → одна
        ACTIVE» моделируется namespace+index + partial UNIQUE; хелпер —
        аудит)."""
        try:
            cursor = await self.db.execute(
                "SELECT generation_id, index_name, generation, fingerprint, "
                "provider, model, dims, status, namespace, created_at, "
                "activated_at FROM mca_embedding_index_generations "
                "WHERE status = 'active'")
            return [dict(r) for r in await cursor.fetchall()]
        except Exception:
            logger.debug("[database] active generations read failed",
                         exc_info=True)
            return []

    async def activate_embedding_generation(
            self, index_name: str, generation_id: str) -> dict | None:
        """N-MCA07-1 (ADR-1027-9 D12/spec §4.8): single-writer операция
        активации vec-поколения (REUSE v18 — без новой таблицы).

        Текущее `active` ТОГО ЖЕ namespace → `superseded` (+superseded_at);
        целевое (`building`/`ready`/`failed`) → `active` (+activated_at).
        Повтор на уже активном — no-op. `ensure_embedding_generation` при
        существующем active остаётся no-op (A06 не нарушается). Гейт —
        `MCA_EMBEDDING_GENERATION_ACTIVATION_ENABLED` (проверяет вызывающий).
        Возврат — dict операции или None (не найдено/ошибка)."""
        now = int(time.time())
        result: dict | None = None

        async def _body(_conn):
            cursor = await self.db.execute(
                "SELECT generation_id, index_name, namespace, status FROM "
                "mca_embedding_index_generations WHERE generation_id = ?",
                (str(generation_id),))
            target = await cursor.fetchone()
            if target is None:
                return None
            if str(target["index_name"]) != str(index_name):
                return None
            if target["status"] == "active":
                return {"generation_id": str(generation_id),
                        "status": "active", "superseded_generation_id": None}
            if target["status"] not in ("building", "ready", "failed"):
                return None
            ns = str(target["namespace"] or "default")
            cursor = await self.db.execute(
                "SELECT generation_id FROM mca_embedding_index_generations "
                "WHERE index_name = ? AND namespace = ? AND "
                "status = 'active'", (str(index_name), ns))
            prev = await cursor.fetchone()
            if prev is not None:
                await self.db.execute(
                    "UPDATE mca_embedding_index_generations SET status = "
                    "'superseded', superseded_at = ? WHERE generation_id = ?",
                    (now, prev["generation_id"]))
            await self.db.execute(
                "UPDATE mca_embedding_index_generations SET status = "
                "'active', activated_at = ?, superseded_at = NULL WHERE "
                "generation_id = ?", (now, str(generation_id)))
            return {"generation_id": str(generation_id), "status": "active",
                    "superseded_generation_id": (
                        prev["generation_id"] if prev is not None else None)}

        try:
            async with self.serialized():
                result = await _body(self.db)
                await self.db.commit()
            return result
        except Exception:
            logger.warning("[database] activate_embedding_generation failed",
                           exc_info=True)
            return None

    async def facts_without_evidence_links(
            self, chat_id: int, *, target_user: str | None = None,
            limit: int = 5) -> list[dict]:
        """Confirmed-факты чата/(участника) без прямой EvidenceLink
        (read-time reconstruction — mca-04b T-3896/T-3903, bounded).

        Кандидаты — свежие первыми (SQL LIMIT = bounded-скан); фильтр «нет
        derived_from/supports» — в Python через `get_evidence_links`
        (идемпотентно: у факта с уже записанной связкой
        `reconstruct_fact_provenance` сам no-op). Fail-open → []."""
        sql = ("SELECT id, fact, chat_id, target_user FROM graph_facts "
               "WHERE chat_id = ? AND status = 'confirmed' AND kind = 'fact' ")
        params: list = [int(chat_id)]
        if target_user:
            sql += "AND target_user = ? "
            params.append(str(target_user))
        sql += "ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(max(1, int(limit)) * 4)
        try:
            cursor = await self.db.execute(sql, params)
            rows = [dict(r) for r in await cursor.fetchall()]
        except Exception:
            return []
        out: list[dict] = []
        for row in rows:
            try:
                from services import provenance as _prov
                ref = await _prov.resolve_source_ref(
                    self, _prov.graph_fact_source_ref(chat_id, row["id"]))
                if ref is None:
                    continue
                links = await _prov.get_evidence_links(self, ref)
                if not any(str(l.get("link_type")) in
                           ("derived_from", "supports") for l in links):
                    out.append(row)
            except Exception:
                continue
            if len(out) >= max(1, int(limit)):
                break
        return out

    _EGEN_ROW_COLS = (
        "generation_id, index_name, generation, fingerprint, provider, "
        "model, dims, preprocessing_version, endpoint_fingerprint, "
        "namespace, config_revision, status, created_at, activated_at, "
        "superseded_at, pause_reason, next_allowed_at, attempts_total")

    async def get_active_embedding_generation(
            self, index_name: str, *,
            namespace: str = "default") -> dict | None:
        """Активное поколение (namespace, index) — инвариант §8.1 (ASAP 6).

        Существующие легаси-строки имеют namespace 'default' (v34), поэтому
        вызов без namespace сохраняет прежнюю семантику (O(1) по
        `idx_mca_eig_active_ns`). Fail-open: любая ошибка → None (честная
        деградация вызывающего)."""
        try:
            cursor = await self.db.execute(
                f"SELECT {self._EGEN_ROW_COLS} FROM "
                "mca_embedding_index_generations "
                "WHERE index_name = ? AND namespace = ? AND status = 'active'",
                (str(index_name), str(namespace or "default")))
            row = await cursor.fetchone()
            return dict(row) if row is not None else None
        except Exception:
            logger.debug("[database] active embedding generation read failed",
                         exc_info=True)
            return None

    async def get_latest_embedding_generation(
            self, index_name: str, *,
            namespace: str = "default") -> dict | None:
        """Последнее (старшее `generation`) поколение (namespace, index),
        любой статус.

        Нужно guard'у A06: `building`/`superseded`/`failed` — тоже карантин.
        Fail-open: ошибка → None."""
        try:
            cursor = await self.db.execute(
                f"SELECT {self._EGEN_ROW_COLS} FROM "
                "mca_embedding_index_generations "
                "WHERE index_name = ? AND namespace = ? "
                "ORDER BY generation DESC LIMIT 1",
                (str(index_name), str(namespace or "default")))
            row = await cursor.fetchone()
            return dict(row) if row is not None else None
        except Exception:
            logger.debug("[database] latest embedding generation read failed",
                         exc_info=True)
            return None

    async def get_embedding_generation(
            self, index_name: str, generation: int, *,
            namespace: str = "default") -> dict | None:
        """Поколение по номеру в scope (namespace, index) — stale-worker
        guard §8.5 (worker перечитывает строку перед каждым чанком/promote).
        Fail-open: ошибка → None."""
        try:
            cursor = await self.db.execute(
                f"SELECT {self._EGEN_ROW_COLS} FROM "
                "mca_embedding_index_generations "
                "WHERE index_name = ? AND generation = ? AND namespace = ?",
                (str(index_name), int(generation),
                 str(namespace or "default")))
            row = await cursor.fetchone()
            return dict(row) if row is not None else None
        except Exception:
            logger.debug("[database] embedding generation read failed",
                         exc_info=True)
            return None

    async def get_generation_by_fingerprint(
            self, index_name: str, fingerprint: str, *,
            namespace: str = "default") -> dict | None:
        """Поколение (namespace, index) по fingerprint (использует
        `idx_mca_eig_fingerprint`).

        Аудит/guard A06: позволяет узнать, есть ли уже поколение для данного
        fingerprint (и каким статусом). Fail-open: ошибка → None."""
        if not fingerprint:
            return None
        try:
            cursor = await self.db.execute(
                f"SELECT {self._EGEN_ROW_COLS} FROM "
                "mca_embedding_index_generations "
                "WHERE index_name = ? AND fingerprint = ? AND namespace = ? "
                "ORDER BY generation DESC LIMIT 1",
                (str(index_name), str(fingerprint),
                 str(namespace or "default")))
            row = await cursor.fetchone()
            return dict(row) if row is not None else None
        except Exception:
            logger.debug("[database] fingerprint generation read failed",
                         exc_info=True)
            return None

    async def ensure_embedding_generation(
            self, index_name: str, fingerprint: str, *, provider=None,
            model=None, dims=None, preprocessing_version=None,
            endpoint_fingerprint=None, activate: bool = True,
            namespace: str = "default",
            config_revision: str | None = None) -> dict | None:
        """Get-or-create поколения (идемпотентно, single-writer).

        MCA-07 B-MCA07-1 (A06): **никогда не затирает существующее активное
        поколение**. Если активное поколение есть и его fingerprint отличается —
        оно НЕ помечается `superseded` (оно описывает модель, построившую
        текущие векторы); возвращается как есть, а несовместимость гейтится
        вызывающим (`_index_generation_ok`).

        §8.1 (ASAP 6): ACTIVE-уникальность — в scope (namespace, index);
        легаси-вызовы (без namespace) остаются в namespace 'default'.
        При отсутствии активного поколения новое регистрируется со статусом
        `active` (``activate=True``, если векторы построены текущим конфигом)
        или `building` (``activate=False`` — карантин до перестройки `mca-04b`).
        Повторный вызов с тем же fingerprint активного — no-op.
        Fail-open: ошибка → None."""
        if not fingerprint:
            return None
        namespace = str(namespace or "default")
        async with self.serialized():
            existing = await self.get_active_embedding_generation(
                index_name, namespace=namespace)
            if existing is not None:
                # Никогда не подменяем активное поколение (A06).
                return existing
            now = int(time.time())
            status = "active" if activate else "building"
            activated = now if activate else None
            try:
                cursor = await self.db.execute(
                    "SELECT COALESCE(MAX(generation), 0) AS m FROM "
                    "mca_embedding_index_generations WHERE index_name = ?",
                    (str(index_name),))
                row = await cursor.fetchone()
                next_gen = int(row["m"] or 0) + 1
                await self.db.execute(
                    "INSERT INTO mca_embedding_index_generations "
                    "(index_name, generation, fingerprint, provider, model, "
                    "dims, preprocessing_version, endpoint_fingerprint, "
                    "namespace, config_revision, status, created_at, "
                    "activated_at, superseded_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)",
                    (str(index_name), next_gen, str(fingerprint), provider,
                     model, dims, preprocessing_version, endpoint_fingerprint,
                     namespace, config_revision, status, now, activated))
                await self.db.commit()
                logger.info("[database] embedding generation registered | "
                            "index=%s ns=%s gen=%d status=%s", index_name,
                            namespace, next_gen, status)
            except Exception:
                await self.db.rollback()
                logger.warning("[database] ensure_embedding_generation failed",
                               exc_info=True)
                return None
            return await self.get_active_embedding_generation(
                index_name, namespace=namespace)

    async def register_embedding_target_generation(
            self, index_name: str, fingerprint: str, *, provider=None,
            model=None, dims=None, preprocessing_version=None,
            endpoint_fingerprint=None, namespace: str = "default",
            config_revision: str | None = None) -> int | None:
        """D12 (13D.3, T-5258) + §8.4 (ASAP 6): зарегистрировать НОВУЮ
        target-генерацию (status=`building`, далее state machine через
        `set_embedding_generation_status`) при УЖЕ существующем активном
        поколении другого identity, в scope (namespace, index).
        `ensure_embedding_generation` здесь не подходит (A06: возвращает
        существующее active и не вставляет). Инвариант §8.1: active остаётся
        ровно один per namespace (partial UNIQUE `idx_mca_eig_active_ns`).

        Идемпотентно по fingerprint в scope (namespace, index): повторный
        вызов (рестарт/тик планировщика/двойной schedule) возвращает номер
        СУЩЕСТВУЮЩЕЙ строки вместо дубля `building` — check+insert выполняется
        под тем же single-writer lock'ом, поэтому гонка двух планировщиков
        не плодит поколения (EMBED-REBUILD-MECHANISM, 23.10.2026).
        Возвращает generation (номер) или None. Fail-open."""
        if not fingerprint:
            return None
        namespace = str(namespace or "default")
        try:
            async with self.serialized():
                now = int(time.time())
                cursor = await self.db.execute(
                    "SELECT generation, status FROM "
                    "mca_embedding_index_generations WHERE index_name = ? "
                    "AND fingerprint = ? AND namespace = ? "
                    "ORDER BY generation DESC LIMIT 1",
                    (str(index_name), str(fingerprint), namespace))
                existing = await cursor.fetchone()
                if existing is not None and str(existing["status"] or "") in (
                        "building", "validated", "building_target",
                        "catching_up", "ready", "active"):
                    return int(existing["generation"] or 0) or None
                cursor = await self.db.execute(
                    "SELECT COALESCE(MAX(generation), 0) AS m FROM "
                    "mca_embedding_index_generations WHERE index_name = ?",
                    (str(index_name),))
                row = await cursor.fetchone()
                next_gen = int(row["m"] or 0) + 1
                await self.db.execute(
                    "INSERT INTO mca_embedding_index_generations "
                    "(index_name, generation, fingerprint, provider, model, "
                    "dims, preprocessing_version, endpoint_fingerprint, "
                    "namespace, config_revision, status, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(index_name), next_gen, str(fingerprint), provider,
                     model, dims, preprocessing_version, endpoint_fingerprint,
                     namespace, config_revision, "building", now))
                await self.db.commit()
                return next_gen
        except Exception:
            await self.db.rollback()
            logger.warning("[database] register_embedding_target failed",
                           exc_info=True)
            return None

    async def supersede_building_generations(
            self, index_name: str, *, namespace: str = "default",
            keep_fingerprint: str | None = None) -> int:
        """§8.5 (ASAP 6): незавершённые targets (`building`/`building_target`/
        `catching_up`/`ready`) scope (namespace, index) с ИНЫМ identity →
        `superseded` (stale worker больше не может их promote). Возвращает
        число superseded. Fail-open: ошибка → 0."""
        namespace = str(namespace or "default")
        try:
            async with self.serialized():
                now = int(time.time())
                if keep_fingerprint:
                    cursor = await self.db.execute(
                        "UPDATE mca_embedding_index_generations SET status = "
                        "'superseded', superseded_at = ? WHERE index_name = ? "
                        "AND namespace = ? AND status IN ('building', "
                        "'building_target', 'catching_up', 'ready') AND "
                        "fingerprint != ?",
                        (now, str(index_name), namespace,
                         str(keep_fingerprint)))
                else:
                    cursor = await self.db.execute(
                        "UPDATE mca_embedding_index_generations SET status = "
                        "'superseded', superseded_at = ? WHERE index_name = ? "
                        "AND namespace = ? AND status IN ('building', "
                        "'building_target', 'catching_up', 'ready')",
                        (now, str(index_name), namespace))
                await self.db.commit()
                return int(cursor.rowcount or 0)
        except Exception:
            await self.db.rollback()
            logger.warning("[database] supersede_building_generations failed",
                           exc_info=True)
            return 0

    async def promote_embedding_generation(
            self, index_name: str, generation_id: str, *,
            namespace: str = "default", expected_fingerprint: str | None = None,
            expected_config_revision: str | None = None,
            data_swap=None) -> dict | None:
        """§8.4/§8.5/13E.3 (ASAP 6): АТОМАРНАЯ promotion target-поколения.

        В ОДНОЙ транзакции (single-writer, `serialized`):
        1. target-строка перечитывается и валидируется: scope (namespace,
           index), статус `ready`, `fingerprint`/`config_revision` совпадают
           с ожиданием — иначе None (stale worker не может promote, §8.5);
        2. `data_swap(conn)` — опциональный физический swap live↔shadow
           (namespace 'default': DROP live → CREATE → копия из shadow только
           живых source-строк → DROP shadow; DDL в SQLite транзакционен —
           откат возвращает прежнюю таблицу, прецедент graphrag `_activate`);
        3. прежняя ACTIVE → `active_old` (rollback-кандидат, 13E.3, НЕ
           удаляется); target → `active` (+activated_at).

        Readers не смешивают поколения: реестр-«указатель» переключается
        атомарно с данными. Возврат dict или None (guard/refuse)."""
        namespace = str(namespace or "default")
        try:
            async with self.serialized():
                now = int(time.time())
                cursor = await self.db.execute(
                    f"SELECT {self._EGEN_ROW_COLS} FROM "
                    "mca_embedding_index_generations WHERE generation_id = ?",
                    (str(generation_id),))
                target = await cursor.fetchone()
                if target is None:
                    return None
                if str(target["index_name"]) != str(index_name) or \
                        str(target["namespace"] or "default") != namespace:
                    return None
                if str(target["status"] or "") != "ready":
                    return None
                if expected_fingerprint is not None and \
                        str(target["fingerprint"] or "") != \
                        str(expected_fingerprint):
                    return None
                if expected_config_revision is not None and \
                        str(target["config_revision"] or "") != \
                        str(expected_config_revision):
                    return None
                if data_swap is not None:
                    await data_swap(self.db)
                cursor = await self.db.execute(
                    "SELECT generation_id FROM mca_embedding_index_generations "
                    "WHERE index_name = ? AND namespace = ? AND "
                    "status = 'active' AND generation_id != ?",
                    (str(index_name), namespace, str(generation_id)))
                prev = await cursor.fetchone()
                if prev is not None:
                    await self.db.execute(
                        "UPDATE mca_embedding_index_generations SET status = "
                        "'active_old', superseded_at = ? WHERE "
                        "generation_id = ?", (now, prev["generation_id"]))
                await self.db.execute(
                    "UPDATE mca_embedding_index_generations SET status = "
                    "'active', activated_at = ?, superseded_at = NULL WHERE "
                    "generation_id = ?", (now, str(generation_id)))
                await self.db.commit()
                logger.info("[database] embedding generation promoted | "
                            "index=%s ns=%s gen=%s rollback=%s", index_name,
                            namespace, target["generation"],
                            prev["generation_id"] if prev is not None else "-")
                return {"promoted_generation_id": str(generation_id),
                        "generation": int(target["generation"]),
                        "rollback_generation_id": (
                            str(prev["generation_id"])
                            if prev is not None else None)}
        except Exception:
            await self.db.rollback()
            logger.warning("[database] promote_embedding_generation failed",
                           exc_info=True)
            return None

    async def adopt_embedding_generation(
            self, index_name: str, fingerprint: str, *, admission: str,
            namespace: str = "default") -> dict | None:
        """EMBED-IDENTITY-COMPAT (23.10.2026): принять СУЩЕСТВУЮЩЕЕ
        поколение как ACTIVE без перестройки (смена только API-шлюза).

        Одна `serialized()`-транзакция: проверяет отсутствие ДРУГОГО ACTIVE
        (инвариант §8.1/partial UNIQUE `idx_mca_eig_active_ns`), ставит
        `status='active'` + `activated_at` + `config_revision=<допуск>`.
        `fingerprint`/`provider`/`endpoint_fingerprint` НЕ перезаписываются —
        это провенанс: векторы построены прежним подключением.

        Fail-closed: нет строки/чужой непарсимый `config_revision`/ошибка →
        None. Идемпотентно: повторный adopt с тем же допуском — no-op."""
        if not fingerprint or not admission:
            return None
        namespace = str(namespace or "default")
        try:
            from services.embedding_control_plane import parse_admission
        except Exception:      # pragma: no cover — модуль всегда в комплекте
            return None
        try:
            async with self.serialized():
                cursor = await self.db.execute(
                    f"SELECT {self._EGEN_ROW_COLS} FROM "
                    "mca_embedding_index_generations WHERE index_name = ? "
                    "AND fingerprint = ? AND namespace = ? "
                    "ORDER BY generation DESC LIMIT 1",
                    (str(index_name), str(fingerprint), namespace))
                row = await cursor.fetchone()
                if row is None:
                    return None
                row = dict(row)
                cursor = await self.db.execute(
                    "SELECT generation_id, fingerprint FROM "
                    "mca_embedding_index_generations WHERE index_name = ? "
                    "AND namespace = ? AND status = 'active'",
                    (str(index_name), namespace))
                active = await cursor.fetchone()
                if active is not None and \
                        str(active["generation_id"]) != str(row["generation_id"]):
                    # Другой ACTIVE: adopt не подменяет авторитет сёрвинга.
                    return None
                previous = str(row.get("config_revision") or "")
                if previous and previous != str(admission) and \
                        parse_admission(previous) is None:
                    # Чужой (миграционный) revision не перезаписываем.
                    return None
                if str(row.get("status") or "") == "active" and \
                        previous == str(admission):
                    return row          # идемпотентно
                now = int(time.time())
                activated = (row.get("activated_at")
                             if str(row.get("status") or "") == "active"
                             else now)
                await self.db.execute(
                    "UPDATE mca_embedding_index_generations SET "
                    "status = 'active', activated_at = ?, config_revision = ?, "
                    "superseded_at = NULL WHERE generation_id = ?",
                    (activated or now, str(admission),
                     str(row["generation_id"])))
                await self.db.commit()
                logger.warning(
                    "[database] embedding generation ADOPTED (gateway compat)"
                    " | index=%s ns=%s gen=%s fp=%s", index_name, namespace,
                    row.get("generation"), str(fingerprint)[:12])
                row.update({"status": "active", "config_revision": str(admission),
                            "activated_at": activated or now})
                return row
        except Exception:
            await self.db.rollback()
            logger.warning("[database] adopt_embedding_generation failed",
                           exc_info=True)
            return None

    async def _ensure_tg_membership_authority(self) -> None:
        """Idempotently add the additive ``authority`` column (old branch DB)."""
        try:
            cursor = await self.db.execute("PRAGMA table_info(tg_chat_membership)")
            columns = {str(row[1]) for row in await cursor.fetchall()}
            if "authority" not in columns:
                await self.db.execute(
                    "ALTER TABLE tg_chat_membership ADD COLUMN "
                    "authority INTEGER NOT NULL DEFAULT 0")
                await self.db.commit()
        except Exception:      # noqa: BLE001 — missing table is handled by DDL
            logger.debug("[database] tg membership authority guard skipped",
                         exc_info=True)

    async def _ensure_tg_membership_generation(self) -> None:
        """Idempotently add the additive CAS ``generation`` column.

        Additive/self-guarded, like ``authority``: user_version is not bumped
        because the column is discovered by presence and old DBs default to 0.
        """
        try:
            cursor = await self.db.execute("PRAGMA table_info(tg_chat_membership)")
            columns = {str(row[1]) for row in await cursor.fetchall()}
            if "generation" not in columns:
                await self.db.execute(
                    "ALTER TABLE tg_chat_membership ADD COLUMN "
                    "generation INTEGER NOT NULL DEFAULT 0")
                await self.db.commit()
        except Exception:      # noqa: BLE001 — missing table is handled by DDL
            logger.debug("[database] tg membership generation guard skipped",
                         exc_info=True)

    async def initialize(self) -> None:
        """Open connection, create tables, enable WAL mode."""
        # Re-initialization (e.g. a test asserting idempotency) must release the
        # previous connection first; otherwise each call leaked an aiosqlite
        # connection + its background thread.
        if self.db is not None:
            try:
                await self.db.close()
            except Exception:      # noqa: BLE001 — already closed/broken
                pass
            self.db = None
        self.db = await aiosqlite.connect(str(self.db_path))
        self.db.row_factory = aiosqlite.Row
        await self.db.execute("PRAGMA journal_mode=WAL")
        await self.db.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
        # Epic 60 (63.1, T-459 тема 9): single-writer — synchronous=NORMAL
        # (WAL-журнал уже есть).
        await self.db.execute("PRAGMA synchronous=NORMAL")
        await self.db.executescript(self._SCHEMA_SQL)
        await self.db.commit()
        # MODERATION-MTPROTO-IDENTITY-01: additive columns for a DB created by
        # an earlier build of this branch (CREATE IF NOT EXISTS cannot add them).
        await self._ensure_tg_membership_authority()
        await self._ensure_tg_membership_generation()
        if _schema_migrations_enabled():
            # MCA-14 (ADR-1027-1 D1): версионируемый идемпотентный runner +
            # backup/read-back обвязка (v13+). OFF → legacy hardcoded-путь
            # (точный паритет baseline 7165ff7).
            await self._run_migrations()
            # Startup reconciliation for the additive effect journal: an
            # installation can already report the current schema version (or
            # carry a book row) while a later additive journal column is still
            # missing after a restore/rollback. Idempotent, no row rewrite;
            # the same shape upgrade also exists as migration v63.
            from services import obligation_effects
            await obligation_effects.ensure_journal_schema(self.db)
        else:
            logger.debug(
                "database: schema migrations runner OFF (legacy path)")
            await self._migrate_graphrag_v2()
            await self._migrate_direct_chat_v2()
            await self._migrate_epic60_v3()
            await self._migrate_video_origins_v4()
            await self._migrate_user_memory_v5()
            await self._migrate_chat_protected_facts_v6()
            await self._migrate_history_import_v7()
            await self._migrate_agi_memory_v8()
            await self._migrate_self_origin_v9()
            await self._migrate_edges_fact_id_v10()
            await self._migrate_import_key_chat_scope_v11()
            await self._migrate_graph_facts_metadata_v12()

        # P0 corrective 25.10.2026 (§3): provenance старых `lore_stories`.
        # Аддитивно и идемпотентно, user_version НЕ поднимается; метка —
        # только доказанные строки из явного списка (без bulk-чистки).
        await self._ensure_lore_stories_provenance()
        await self._quarantine_known_self_echo_lore_stories()
        # P0 corrective 25.10.2026 (F5): protected_facts читаются/чистятся по
        # устойчивому Telegram ID, а не только по имени. Колонка аддитивная,
        # идемпотентная, user_version НЕ поднимается.
        await self._ensure_protected_facts_subject_ref()

        # Migration: add timestamp column if missing (Dead Page V2)
        try:
            await self.db.execute("ALTER TABLE dead_page_posts ADD COLUMN timestamp INTEGER")
            await self.db.commit()
        except aiosqlite.OperationalError:
            pass  # Column already exists

        # Epic 28 (R28-1): forward-marking columns for existing smart_messages tables
        try:
            await self.db.execute(
                "ALTER TABLE smart_messages ADD COLUMN is_forward INTEGER NOT NULL DEFAULT 0"
            )
            await self.db.commit()
        except aiosqlite.OperationalError:
            pass  # Column already exists
        try:
            await self.db.execute(
                "ALTER TABLE smart_messages ADD COLUMN forward_source TEXT NOT NULL DEFAULT ''"
            )
            await self.db.commit()
        except aiosqlite.OperationalError:
            pass  # Column already exists

        # GraphRAG (Epic 26): log the actual FK pragma state (Q4).
        # FK constraints are declared as documentation only — we never enable
        # the pragma because it would change semantics of the existing connection.
        try:
            cursor = await self.db.execute("PRAGMA foreign_keys")
            row = await cursor.fetchone()
            logger.debug("PRAGMA foreign_keys = %s (declared as docs, not enforced — Q4)",
                         row[0] if row is not None else None)
        except Exception:
            logger.debug("PRAGMA foreign_keys check failed", exc_info=True)

    async def initialize_existing(self) -> None:
        """Открыть УЖЕ существующую/мигрированную БД БЕЗ DDL и миграций.

        10.20 (CLI retention, ADR-1020-5 п.6, T-1910a): внешний CLI при ЖИВОМ
        боте (`manage.py retention --apply`) не должен конкурировать с
        основным процессом за DDL-лок — схема уже создана, `user_version`
        поднят. Здесь только соединение + WAL/busy_timeout (R13: не падать на
        «database is locked»). Свежая/пустая БД → ошибка уровня запроса
        (утилите нужна готовая схема) — вызывающий fail-safe.

        S10.20-13: мягкая валидация существования/схемы — неверный путь или
        пустой файл дают понятную ошибку вместо «deleted=0» по несуществующим
        таблицам (R17: без полного пути в тексте).

        Исключение из «без DDL»: идемпотентные аддитивные колонки
        `tg_chat_membership.authority` и `tg_chat_membership.generation`
        (нужны каноническому реестру и атомарной CAS-записи).
        """
        is_memory = str(self.db_path) in (":memory:", "")
        if not is_memory and not self.db_path.exists():
            raise FileNotFoundError(
                f"БД не найдена: {self.db_path.name} — retention работает "
                "только по существующей схеме (проверьте путь)")
        self.db = await aiosqlite.connect(str(self.db_path))
        self.db.row_factory = aiosqlite.Row
        await self.db.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
        await self.db.execute("PRAGMA journal_mode=WAL")
        # Epic 60 (63.1): single-writer — synchronous=NORMAL (WAL-журнал есть).
        await self.db.execute("PRAGMA synchronous=NORMAL")
        # S10.20-13: пустая/чужая БД → понятная ошибка до любых запросов.
        try:
            cursor = await self.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' LIMIT 1")
            has_tables = await cursor.fetchone() is not None
        except Exception:
            has_tables = False
        if not has_tables:
            await self.db.close()
            self.db = None
            raise RuntimeError(
                "В БД нет таблиц — схема не найдена (это не рабочая база "
                "adminbot)")
        # Narrow additive upgrades required by the identity directory even on
        # the existing-DB CLI path (no other DDL/migrations here).
        await self._ensure_tg_membership_authority()
        await self._ensure_tg_membership_generation()

    async def initialize_readonly(self) -> None:
        """Открыть существующую БД СТРОГО READ-ONLY (S10.21-6).

        Для `manage.py memory audit`: никакого DDL/миграций и PRAGMA,
        меняющих состояние (в т.ч. `journal_mode`). SQLite URI `mode=ro`
        блокирует любую запись. Отсутствие файла/таблиц — явная ошибка (файл
        НЕ создаётся). Fail-closed: вызывающий сам решает, что показать."""
        raw = str(self.db_path)
        is_memory = raw in (":memory:", "")
        if not is_memory and not self.db_path.exists():
            raise FileNotFoundError(
                f"readonly: БД не найдена: {self.db_path.name}")
        if is_memory:
            raise FileNotFoundError(
                "readonly: требуется существующий файл БД")
        uri = self.db_path.resolve().as_uri() + "?mode=ro&immutable=1"
        self.db = await aiosqlite.connect(uri, uri=True)
        self.db.row_factory = aiosqlite.Row
        await self.db.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
        try:
            cursor = await self.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' LIMIT 1")
            has_tables = await cursor.fetchone() is not None
        except Exception:
            has_tables = False
        if not has_tables:
            await self.db.close()
            self.db = None
            raise RuntimeError(
                "В БД нет таблиц — схема не найдена (это не рабочая база "
                "adminbot)")

    async def _migrate_graphrag_v2(self) -> None:
        """Идемпотентная миграция Epic 46 (55.3): origin/expires_at в nodes/edges,
        CHECK entity_type + 'fact' (пересоздание nodes с сохранением id),
        PRAGMA user_version = 1. Повторный запуск — no-op."""
        for table in ("nodes", "edges"):
            for sql in (
                f"ALTER TABLE {table} ADD COLUMN origin TEXT NOT NULL DEFAULT 'chat_history'",
                f"ALTER TABLE {table} ADD COLUMN expires_at INTEGER",
            ):
                try:
                    await self.db.execute(sql)
                    await self.db.commit()
                except aiosqlite.OperationalError:
                    pass                        # колонка уже есть
        cursor = await self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='nodes'"
        )
        row = await cursor.fetchone()
        if row and row["sql"] and "'fact'" not in row["sql"]:
            # SQLite не умеет ALTER CHECK — пересоздание с сохранением id (55.1 #4)
            await self.db.executescript(
                "ALTER TABLE nodes RENAME TO nodes_old; "
                "CREATE TABLE nodes (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "chat_id INTEGER NOT NULL, entity_name TEXT NOT NULL, "
                "entity_type TEXT NOT NULL CHECK (entity_type IN "
                "('user','topic','event','fact')), "
                "origin TEXT NOT NULL DEFAULT 'chat_history', expires_at INTEGER, "
                "UNIQUE (chat_id, entity_name)); "
                "INSERT INTO nodes (id, chat_id, entity_name, entity_type, origin, expires_at) "
                "SELECT id, chat_id, entity_name, entity_type, 'chat_history', NULL "
                "FROM nodes_old; "
                "DROP TABLE nodes_old; "
                "CREATE INDEX IF NOT EXISTS idx_nodes_chat_type ON nodes(chat_id, entity_type);"
            )
            await self.db.commit()
        await self.db.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
        await self.db.commit()

    async def _migrate_direct_chat_v2(self) -> None:
        """Идемпотентная миграция Epic 50 (58.7, D201): (а) graph_facts —
        CHECK-расширение 'bot_direct_reply' + target_user через пересоздание
        (SQLite не умеет ALTER CHECK; id сохраняются → FTS/vec валидны БЕЗ
        пересоздания); (б) smart_messages.tg_message_id + индекс; (в)
        PRAGMA user_version = 2. Повторный запуск — no-op (guard + PRAGMA).
        Прецедент _migrate_graphrag_v2 (55.3)."""
        # (б) tg_message_id — ALTER для старых БД (новая схема уже имеет колонку)
        try:
            await self.db.execute("ALTER TABLE smart_messages ADD COLUMN tg_message_id INTEGER")
            await self.db.commit()
        except aiosqlite.OperationalError:
            pass                        # колонка уже есть
        await self.db.execute(
            "CREATE INDEX IF NOT EXISTS idx_smart_messages_tg ON smart_messages(chat_id, tg_message_id)")
        await self.db.commit()
        # (а) graph_facts: CHECK-расширение через пересоздание
        cursor = await self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='graph_facts'"
        )
        row = await cursor.fetchone()
        if row and row["sql"] and "bot_direct_reply" not in row["sql"]:
            await self.db.executescript(
                "ALTER TABLE graph_facts RENAME TO graph_facts_old; "
                "CREATE TABLE graph_facts ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, "
                "fact TEXT NOT NULL, "
                "origin TEXT NOT NULL DEFAULT 'chat_history' CHECK (origin IN "
                + _GRAPH_FACT_ORIGINS_SQL + "), "
                "expires_at INTEGER, created_at INTEGER NOT NULL, target_user TEXT); "
                "INSERT INTO graph_facts (id, chat_id, fact, origin, expires_at, created_at, target_user) "
                "SELECT id, chat_id, fact, origin, expires_at, created_at, NULL FROM graph_facts_old; "
                "DROP TABLE graph_facts_old; "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_chat_origin ON graph_facts(chat_id, origin); "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_target_user ON graph_facts(chat_id, target_user);"
            )
            await self.db.commit()
        # (в)
        await self.db.execute(f"PRAGMA user_version = {_SCHEMA_VERSION_DIRECT_CHAT}")
        await self.db.commit()

    async def _migrate_epic60_v3(self) -> None:
        """Идемпотентная миграция Epic 60 (63.3, D245): user_version 2→3.
        ТОЛЬКО CREATE/ALTER (никаких пересозданий с потерей данных; guard по
        CREATE IF NOT EXISTS + try/except OperationalError на ALTER):
        1. throttle_state (63.1) + индекс;
        2. bot_replies (63.1 — персистентный _bot_replies, TTL+LRU);
        3. user_prefs (65.5: tone-пресет; стачка живёт в throttle_state
           scope='direct_silence' — 65.3);
        4. embedding_cache (64.4);
        5. chat_running_summary (64.6);
        6. graph_fact_compressions (64.2 — лог сжатий);
        7. protected_facts (65.10);
        8. graph_facts: weight/status/last_confirmed_at (backfill=created_at,
           66.3)/supersedes — НЕ пересоздавать CHECK (origins не меняются);
        9. edges: created_at (backfill из strftime('%s', last_updated) — 66.3);
        10. PRAGMA user_version = 3.
        Повторный запуск — no-op. Прецеденты _migrate_graphrag_v2 /
        _migrate_direct_chat_v2."""
        await self.db.executescript(
            "CREATE TABLE IF NOT EXISTS throttle_state ("
            "scope TEXT NOT NULL, chat_id INTEGER NOT NULL, "
            "user_id INTEGER NOT NULL, burst_left INTEGER, "
            "last_ts REAL NOT NULL, "
            "PRIMARY KEY (scope, chat_id, user_id)); "
            "CREATE INDEX IF NOT EXISTS idx_throttle_state_ts "
            "ON throttle_state(last_ts); "
            "CREATE TABLE IF NOT EXISTS bot_replies ("
            "chat_id INTEGER, tg_message_id INTEGER, text TEXT NOT NULL, "
            "last_used_at REAL NOT NULL, "
            "PRIMARY KEY (chat_id, tg_message_id)); "
            "CREATE TABLE IF NOT EXISTS user_prefs ("
            "chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
            "tone_preset TEXT, PRIMARY KEY (chat_id, user_id)); "
            "CREATE TABLE IF NOT EXISTS embedding_cache ("
            "text_hash TEXT PRIMARY KEY, text TEXT NOT NULL, "
            "vector TEXT NOT NULL, dim INTEGER NOT NULL, "
            "created_at REAL NOT NULL, last_used_at REAL NOT NULL); "
            "CREATE INDEX IF NOT EXISTS idx_embedding_cache_lru "
            "ON embedding_cache(last_used_at); "
            "CREATE TABLE IF NOT EXISTS chat_running_summary ("
            "chat_id INTEGER PRIMARY KEY, summary TEXT NOT NULL, "
            "window_start_ts INTEGER NOT NULL, window_end_ts INTEGER NOT NULL, "
            "raw_count INTEGER NOT NULL, created_at REAL NOT NULL, "
            "expires_at REAL NOT NULL); "
            "CREATE TABLE IF NOT EXISTS graph_fact_compressions ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, "
            "fact_id INTEGER, fact_before TEXT NOT NULL, fact_after TEXT, "
            "reason TEXT NOT NULL, created_at REAL NOT NULL); "
            "CREATE TABLE IF NOT EXISTS protected_facts ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, "
            "user_name TEXT NOT NULL, fact TEXT NOT NULL, "
            "created_at REAL NOT NULL, UNIQUE (chat_id, user_name, fact));"
        )
        await self.db.commit()
        for sql in (
            "ALTER TABLE graph_facts ADD COLUMN weight REAL NOT NULL DEFAULT 0.5",
            "ALTER TABLE graph_facts ADD COLUMN status TEXT NOT NULL DEFAULT 'confirmed'",
            "ALTER TABLE graph_facts ADD COLUMN last_confirmed_at INTEGER",
            "ALTER TABLE graph_facts ADD COLUMN supersedes INTEGER",
            "ALTER TABLE edges ADD COLUMN created_at INTEGER",
        ):
            try:
                await self.db.execute(sql)
                await self.db.commit()
            except aiosqlite.OperationalError:
                pass                        # колонка уже есть (повторный запуск)
        # backfill: last_confirmed_at = created_at (66.3); edges.created_at —
        # из существующей колонки last_updated ('YYYY-MM-DD HH:MM:SS' UTC).
        await self.db.execute(
            "UPDATE graph_facts SET last_confirmed_at = created_at "
            "WHERE last_confirmed_at IS NULL")
        await self.db.execute(
            "UPDATE edges SET created_at = CAST(strftime('%s', last_updated) AS INTEGER) "
            "WHERE created_at IS NULL")
        await self.db.commit()
        await self.db.execute(f"PRAGMA user_version = {_SCHEMA_VERSION_EPIC60}")
        await self.db.commit()

    async def _migrate_video_origins_v4(self) -> None:
        """Раунд 3 (3.6/B7, T-693): CHECK graph_facts.origin + 'voice_transcript'/
        'video_transcript' через пересоздание с сохранением ВСЕХ колонок
        (id, chat_id, fact, origin, expires_at, created_at, target_user,
        weight, status, last_confirmed_at, supersedes — статусы/веса Epic 60
        добавлялись отдельными ALTER, в rebuild включаем) + INSERT…SELECT +
        DROP old + индексы; PRAGMA user_version = 4. Повторный запуск — no-op
        (guard '"video_transcript" not in sql' + PRAGMA). FTS5 graph_facts_fts
        НЕ пересоздаётся (content-таблица пересоздана с теми же rowid —
        прецедент D201; content='graph_facts' резолвится динамически).
        Заметка (3.6): PostgreSQL-схемы graph_facts СЕЙЧАС НЕТ (pg_db.py —
        только bot_settings/bot_roles/bot_admins/uptime_events); эпик 86
        «GraphRAG→PG» — будущий, при его реализации origin-список
        синхронизировать."""
        cursor = await self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='graph_facts'"
        )
        row = await cursor.fetchone()
        if row and row["sql"] and "video_transcript" not in row["sql"]:
            logger.info(
                "[database] migration v4: graph_facts origins rebuild "
                "(voice/video_transcript)")
            await self.db.executescript(
                "ALTER TABLE graph_facts RENAME TO graph_facts_old; "
                "CREATE TABLE graph_facts ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, "
                "fact TEXT NOT NULL, "
                "origin TEXT NOT NULL DEFAULT 'chat_history' CHECK (origin IN "
                + _GRAPH_FACT_ORIGINS_SQL + "), "
                "expires_at INTEGER, created_at INTEGER NOT NULL, target_user TEXT, "
                "weight REAL NOT NULL DEFAULT 0.5, "
                "status TEXT NOT NULL DEFAULT 'confirmed', "
                "last_confirmed_at INTEGER, supersedes INTEGER); "
                "INSERT INTO graph_facts (id, chat_id, fact, origin, expires_at, "
                "created_at, target_user, weight, status, last_confirmed_at, "
                "supersedes) "
                "SELECT id, chat_id, fact, origin, expires_at, created_at, "
                "target_user, weight, status, last_confirmed_at, supersedes "
                "FROM graph_facts_old; "
                "DROP TABLE graph_facts_old; "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_chat_origin "
                "ON graph_facts(chat_id, origin); "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_target_user "
                "ON graph_facts(chat_id, target_user);"
            )
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_VIDEO_ORIGINS}")
        await self.db.commit()

    async def _migrate_user_memory_v5(self) -> None:
        """Раунд 4 (T-713, spec 3.4.3): CHECK graph_facts.origin + 'user_memory'
        через пересоздание с сохранением ВСЕХ колонок (точная копия паттерна
        _migrate_video_origins_v4): guard по sqlite_master ('user_memory' ещё
        не в CHECK) → ALTER RENAME + CREATE (origin-список из
        _GRAPH_FACT_ORIGINS_SQL — единое место) + INSERT…SELECT + DROP old +
        индексы; PRAGMA user_version = 5. Повторный запуск — no-op. FTS5
        graph_facts_fts НЕ пересоздаётся (rowid сохранены — прецедент D201).
        Новых таблиц нет. PostgreSQL-схемы graph_facts по-прежнему НЕТ
        (pg_db.py — только bot_settings/роли/админы/uptime_events); при
        реализации эпика 86 origin-список синхронизировать."""
        cursor = await self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='graph_facts'"
        )
        row = await cursor.fetchone()
        if row and row["sql"] and "user_memory" not in row["sql"]:
            logger.info(
                "[database] migration v5: graph_facts origins rebuild "
                "(user_memory)")
            await self.db.executescript(
                "ALTER TABLE graph_facts RENAME TO graph_facts_old; "
                "CREATE TABLE graph_facts ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, "
                "fact TEXT NOT NULL, "
                "origin TEXT NOT NULL DEFAULT 'chat_history' CHECK (origin IN "
                + _GRAPH_FACT_ORIGINS_SQL + "), "
                "expires_at INTEGER, created_at INTEGER NOT NULL, target_user TEXT, "
                "weight REAL NOT NULL DEFAULT 0.5, "
                "status TEXT NOT NULL DEFAULT 'confirmed', "
                "last_confirmed_at INTEGER, supersedes INTEGER); "
                "INSERT INTO graph_facts (id, chat_id, fact, origin, expires_at, "
                "created_at, target_user, weight, status, last_confirmed_at, "
                "supersedes) "
                "SELECT id, chat_id, fact, origin, expires_at, created_at, "
                "target_user, weight, status, last_confirmed_at, supersedes "
                "FROM graph_facts_old; "
                "DROP TABLE graph_facts_old; "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_chat_origin "
                "ON graph_facts(chat_id, origin); "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_target_user "
                "ON graph_facts(chat_id, target_user);"
            )
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_USER_MEMORY}")
        await self.db.commit()

    async def _migrate_chat_protected_facts_v6(self) -> None:
        """Раунд 5 (T-731, spec 3.2.1, FR-C1): protected_facts.user_name →
        nullable (чат-уровневые факты — «лор чата», user_name NULL, видны всем
        юзерам чата) через пересоздание с сохранением id (прецедент D201 /
        _migrate_user_memory_v5): guard по sqlite_master ('user_name TEXT NOT
        NULL' ещё в CREATE) → ALTER RENAME + CREATE (user_name TEXT без NOT
        NULL; UNIQUE (chat_id, user_name, fact) сохраняется) + частичный
        уникальный индекс idx_protected_facts_chat_level (чат-уровневые
        уникальны по (chat_id, fact): в SQLite NULL != NULL, обычный UNIQUE
        их не защищает от дублей) + INSERT…SELECT + DROP old; PRAGMA
        user_version = 6. Повторный запуск — no-op (guard false → только
        PRAGMA). Старые данные — только user_name NOT NULL → конфликтов при
        копировании нет; id сохраняются (FTS/ссылки не затронуты).
        CREATE в _migrate_epic60_v3 НЕ меняется (свежая БД проходит v3→v6;
        rebuild пустой таблицы — дешёвый)."""
        cursor = await self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='protected_facts'"
        )
        row = await cursor.fetchone()
        if row and row["sql"] and "user_name TEXT NOT NULL" in row["sql"]:
            logger.info(
                "[database] migration v6: protected_facts rebuild "
                "(chat-level user_name NULL)")
            await self.db.executescript(
                "ALTER TABLE protected_facts RENAME TO protected_facts_old; "
                "CREATE TABLE protected_facts ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, "
                "user_name TEXT, fact TEXT NOT NULL, created_at REAL NOT NULL, "
                "UNIQUE (chat_id, user_name, fact)); "
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_protected_facts_chat_level "
                "ON protected_facts(chat_id, fact) WHERE user_name IS NULL; "
                "INSERT INTO protected_facts (id, chat_id, user_name, fact, created_at) "
                "SELECT id, chat_id, user_name, fact, created_at "
                "FROM protected_facts_old; "
                "DROP TABLE protected_facts_old;"
            )
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_CHAT_PROTECTED_FACTS}")
        await self.db.commit()

    async def _migrate_history_import_v7(self) -> None:
        """Фаза 2 (T-758, spec 3.4/FR-6): user_version 6→7. Три независимые
        части, каждая идемпотентная (повторный запуск — no-op, только PRAGMA):

        (а) graph_facts rebuild по паттерну _migrate_user_memory_v5 (D201):
        + колонка message_timestamp INTEGER (nullable), CHECK origin +=
        'history_import' (список из _GRAPH_FACT_ORIGINS_SQL — единое место),
        все 11 существующих колонок сохраняются, INSERT…SELECT копирует
        message_timestamp = NULL → backfill = created_at (рендер COALESCE не
        меняет вывода для существующих фактов); индексы (chat_origin,
        target_user) воссоздаются; + частичный UNIQUE-индекс
        idx_graph_facts_history_import (chat_id, fact, message_timestamp) WHERE
        origin='history_import' AND message_timestamp IS NOT NULL —
        идемпотентность Graph-этапа/переноса дельты. FTS5 graph_facts_fts НЕ
        пересоздаётся (rowid сохранены — прецедент D201/v4/v5). GUARD по
        колонке message_timestamp (в sqlite_master CREATE-тексте): свежая БД
        после v5-rebuild уже содержит 'history_import' в CHECK (константа
        пополнена), но НЕ колонку — guard по origin не сработал бы.

        (б) smart_messages: import_key TEXT + history_processed INTEGER NOT
        NULL DEFAULT 0 — только ALTER-веткой (CREATE TABLE не трогаем;
        прецедент tg_message_id) + частичные индексы:
        idx_smart_messages_import_key (UNIQUE, WHERE import_key IS NOT NULL —
        идемпотентность FTS-импорта) и idx_smart_messages_history_pending
        (chat_id, history_processed, WHERE history_processed = 0 — выборка
        пачек Graph-воркера). Внешняя FTS5 smart_messages_fts не затрагивается
        (rebuild не происходит — rowid валидны).

        (в) PRAGMA user_version = 7.
        """
        cursor = await self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='graph_facts'"
        )
        row = await cursor.fetchone()
        if row and row["sql"] and "message_timestamp" not in row["sql"]:
            logger.info(
                "[database] migration v7: graph_facts rebuild "
                "(message_timestamp + history_import origin)")
            await self.db.executescript(
                "ALTER TABLE graph_facts RENAME TO graph_facts_old; "
                "CREATE TABLE graph_facts ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, "
                "fact TEXT NOT NULL, "
                "origin TEXT NOT NULL DEFAULT 'chat_history' CHECK (origin IN "
                + _GRAPH_FACT_ORIGINS_SQL + "), "
                "expires_at INTEGER, created_at INTEGER NOT NULL, target_user TEXT, "
                "weight REAL NOT NULL DEFAULT 0.5, "
                "status TEXT NOT NULL DEFAULT 'confirmed', "
                "last_confirmed_at INTEGER, supersedes INTEGER, "
                "message_timestamp INTEGER); "
                "INSERT INTO graph_facts (id, chat_id, fact, origin, expires_at, "
                "created_at, target_user, weight, status, last_confirmed_at, "
                "supersedes, message_timestamp) "
                "SELECT id, chat_id, fact, origin, expires_at, created_at, "
                "target_user, weight, status, last_confirmed_at, supersedes, NULL "
                "FROM graph_facts_old; "
                "DROP TABLE graph_facts_old; "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_chat_origin "
                "ON graph_facts(chat_id, origin); "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_target_user "
                "ON graph_facts(chat_id, target_user);"
            )
            # backfill: существующие факты рендерятся как раньше (COALESCE)
            await self.db.execute(
                "UPDATE graph_facts SET message_timestamp = created_at "
                "WHERE message_timestamp IS NULL")
            await self.db.commit()
        # частичный UNIQUE-индекс идемпотентности (после backfill — guard)
        await self.db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_graph_facts_history_import "
            "ON graph_facts(chat_id, fact, message_timestamp) "
            "WHERE origin='history_import' AND message_timestamp IS NOT NULL")
        await self.db.commit()
        # (б) smart_messages: ALTER-ветка (как tg_message_id; fresh CREATE не трогаем)
        for alter_sql in (
            "ALTER TABLE smart_messages ADD COLUMN import_key TEXT",
            "ALTER TABLE smart_messages ADD COLUMN history_processed "
            "INTEGER NOT NULL DEFAULT 0",
        ):
            try:
                await self.db.execute(alter_sql)
                await self.db.commit()
            except aiosqlite.OperationalError:
                pass                        # колонка уже есть (повторный запуск)
        await self.db.execute(
            "CREATE INDEX IF NOT EXISTS idx_smart_messages_history_pending "
            "ON smart_messages(chat_id, history_processed) "
            "WHERE history_processed = 0")
        await self.db.commit()
        # F7 (v11, ADR-1019-6 D1b): глобальный UNIQUE-индекс создаётся ТОЛЬКО
        # до v11. После v11 живёт chat-scoped `idx_smart_messages_chat_import_key`
        # — иначе v7 на каждом старте пересоздавал бы глобальный UNIQUE и снова
        # подавлял импорт одного контента во второй чат (cross-chat дефект).
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND name='idx_smart_messages_chat_import_key'")
        if await cursor.fetchone() is None:
            await self.db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_smart_messages_import_key "
                "ON smart_messages(import_key) WHERE import_key IS NOT NULL")
        await self.db.commit()
        # (в)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_HISTORY_IMPORT}")
        await self.db.commit()

    async def _migrate_agi_memory_v8(self) -> None:
        """Раунд 9 (T-822, spec §3.3.1/FR-8, AC-3): user_version 7→8.

        rebuild graph_facts по образцу _migrate_history_import_v7 (guard по
        sqlite_master): 12 существующих колонок сохраняются + новые
        `importance INTEGER NOT NULL DEFAULT 0`, `source_ids TEXT`,
        `kind TEXT NOT NULL DEFAULT 'fact' CHECK(kind IN ('fact','belief'))`,
        `belief_meta TEXT`; CHECK origin расширяется 'derived_belief'
        (список _GRAPH_FACT_ORIGINS_SQL — единое место). id сохраняются —
        FTS5 graph_facts_fts НЕ пересоздаётся (rowid валидны). После
        INSERT…SELECT: backfill importance правилом §3.3.2 БЕЗ LLM (два
        UPDATE: (а) база по origin CASE, (б) +1 при length(fact)>=200 c
        MIN(10,…) — clamp); DROP legacy; индексы v7 повторяются + новые
        idx_graph_facts_chat_kind (chat_id, kind) и частичный
        idx_graph_facts_beliefs (chat_id) WHERE kind='belief'
        (сон/ностальгия/API). PRAGMA user_version = 8. Повторный запуск —
        no-op (guard: 'importance' уже в CREATE-тексте)."""
        cursor = await self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='graph_facts'"
        )
        row = await cursor.fetchone()
        if row and row["sql"] and "importance" not in row["sql"]:
            logger.info(
                "[database] migration v8: graph_facts rebuild "
                "(importance/source_ids/kind/belief_meta + derived_belief)")
            await self.db.executescript(
                "ALTER TABLE graph_facts RENAME TO graph_facts_v8_legacy; "
                "CREATE TABLE graph_facts ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, "
                "fact TEXT NOT NULL, "
                "origin TEXT NOT NULL DEFAULT 'chat_history' CHECK (origin IN "
                + _GRAPH_FACT_ORIGINS_SQL + "), "
                "expires_at INTEGER, created_at INTEGER NOT NULL, target_user TEXT, "
                "weight REAL NOT NULL DEFAULT 0.5, "
                "status TEXT NOT NULL DEFAULT 'confirmed', "
                "last_confirmed_at INTEGER, supersedes INTEGER, "
                "message_timestamp INTEGER, "
                "importance INTEGER NOT NULL DEFAULT 0, "
                "source_ids TEXT, "
                "kind TEXT NOT NULL DEFAULT 'fact' "
                "CHECK (kind IN ('fact','belief')), "
                "belief_meta TEXT); "
                "INSERT INTO graph_facts (id, chat_id, fact, origin, expires_at, "
                "created_at, target_user, weight, status, last_confirmed_at, "
                "supersedes, message_timestamp) "
                "SELECT id, chat_id, fact, origin, expires_at, created_at, "
                "target_user, weight, status, last_confirmed_at, supersedes, "
                "message_timestamp FROM graph_facts_v8_legacy; "
                "DROP TABLE graph_facts_v8_legacy; "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_chat_origin "
                "ON graph_facts(chat_id, origin); "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_target_user "
                "ON graph_facts(chat_id, target_user); "
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_graph_facts_history_import "
                "ON graph_facts(chat_id, fact, message_timestamp) "
                "WHERE origin='history_import' AND message_timestamp IS NOT NULL; "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_chat_kind "
                "ON graph_facts(chat_id, kind); "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_beliefs "
                "ON graph_facts(chat_id) WHERE kind='belief';"
            )
            # (а) база по origin (§3.3.2); (б) +1 длина ≥200 (clamp MIN)
            await self.db.execute(
                "UPDATE graph_facts SET importance = CASE origin "
                "WHEN 'user_memory' THEN 6 WHEN 'chat_history' THEN 4 "
                "WHEN 'history_import' THEN 2 WHEN 'bot_direct_reply' THEN 3 "
                "WHEN 'voice_transcript' THEN 2 WHEN 'video_transcript' THEN 2 "
                "WHEN 'search_fact' THEN 3 WHEN 'youtube_content' THEN 3 "
                "WHEN 'web_content' THEN 3 WHEN 'bot_self_reply' THEN 2 END")
            await self.db.execute(
                "UPDATE graph_facts SET importance = MIN(10, importance + 1) "
                "WHERE length(fact) >= 200")
            await self.db.commit()
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_AGI_MEMORY_V8}")
        await self.db.commit()

    async def _migrate_self_origin_v9(self) -> None:
        """Раунд 10.14 (F1 anti-echo-self-reply, ADR-1014-2 D2 / spec §2.1):
        user_version 8→9. CHECK graph_facts.origin расширяется ЧЕСТНЫМ
        11-м origin 'bot_self_reply' через rebuild (SQLite не умеет ALTER
        CHECK) — образец _migrate_agi_memory_v8 / _migrate_history_import_v7.

        - GUARD (идемпотентность): rebuild ТОЛЬКО если 'bot_self_reply' нет в
          CREATE-тексте graph_facts (sqlite_master). Повторный запуск — no-op.
          ВАЖНО: ``PRAGMA user_version = 9`` ставится ВСЕГДА (вне guard):
          свежая БД проходит через v5/v7/v8-rebuild, которые интерполируют
          уже обновлённый _GRAPH_FACT_ORIGINS_SQL (origin присутствует) —
          rebuild корректно пропускается, но версия всё равно фиксируется.
        - REBUILD копирует ВСЕ 16 колонок v8 (id, chat_id, fact, origin,
          expires_at, created_at, target_user, weight, status,
          last_confirmed_at, supersedes, message_timestamp, importance,
          source_ids, kind, belief_meta) 1:1 — id сохраняются, поэтому FTS5
          graph_facts_fts (content='graph_facts') и vec0 graph_facts_vec
          (rowid=fact_id) остаются валидными БЕЗ пересоздания (прецедент
          D201). Данные НЕ теряются.
        - Индексы v8 пересоздаются (5): idx_graph_facts_chat_origin,
          idx_graph_facts_target_user, idx_graph_facts_history_import
          (partial UNIQUE), idx_graph_facts_chat_kind, idx_graph_facts_beliefs
          (partial).
        - Обратимость (откат, документирован в ADR §D2): перед git revert —
          ``UPDATE graph_facts SET origin='bot_direct_reply'
          WHERE origin='bot_self_reply'`` (иначе старый CHECK отклонит строки);
          сама миграция повторно не срабатывает (guard по 'bot_self_reply')."""
        cursor = await self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='graph_facts'"
        )
        row = await cursor.fetchone()
        if row and row["sql"] and "bot_self_reply" not in row["sql"]:
            logger.info(
                "[database] migration v9: graph_facts origins rebuild "
                "(bot_self_reply)")
            await self.db.executescript(
                "ALTER TABLE graph_facts RENAME TO graph_facts_v9_legacy; "
                "CREATE TABLE graph_facts ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, "
                "fact TEXT NOT NULL, "
                "origin TEXT NOT NULL DEFAULT 'chat_history' CHECK (origin IN "
                + _GRAPH_FACT_ORIGINS_SQL + "), "
                "expires_at INTEGER, created_at INTEGER NOT NULL, target_user TEXT, "
                "weight REAL NOT NULL DEFAULT 0.5, "
                "status TEXT NOT NULL DEFAULT 'confirmed', "
                "last_confirmed_at INTEGER, supersedes INTEGER, "
                "message_timestamp INTEGER, "
                "importance INTEGER NOT NULL DEFAULT 0, "
                "source_ids TEXT, "
                "kind TEXT NOT NULL DEFAULT 'fact' "
                "CHECK (kind IN ('fact','belief')), "
                "belief_meta TEXT); "
                "INSERT INTO graph_facts (id, chat_id, fact, origin, expires_at, "
                "created_at, target_user, weight, status, last_confirmed_at, "
                "supersedes, message_timestamp, importance, source_ids, kind, "
                "belief_meta) "
                "SELECT id, chat_id, fact, origin, expires_at, created_at, "
                "target_user, weight, status, last_confirmed_at, supersedes, "
                "message_timestamp, importance, source_ids, kind, belief_meta "
                "FROM graph_facts_v9_legacy; "
                "DROP TABLE graph_facts_v9_legacy; "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_chat_origin "
                "ON graph_facts(chat_id, origin); "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_target_user "
                "ON graph_facts(chat_id, target_user); "
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_graph_facts_history_import "
                "ON graph_facts(chat_id, fact, message_timestamp) "
                "WHERE origin='history_import' AND message_timestamp IS NOT NULL; "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_chat_kind "
                "ON graph_facts(chat_id, kind); "
                "CREATE INDEX IF NOT EXISTS idx_graph_facts_beliefs "
                "ON graph_facts(chat_id) WHERE kind='belief';"
            )
            await self.db.commit()
        # user_version фиксируется БЕЗУСЛОВНО (вне guard) — см. docstring.
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_AGI_MEMORY}")
        await self.db.commit()

    async def _migrate_edges_fact_id_v10(self) -> None:
        """Раунд 10.18 (F3 graph-density-scoring-stoplist, ADR-1018-3 D1):
        user_version 9→10. `ALTER TABLE edges ADD COLUMN fact_id INTEGER`
        (nullable, БЕЗ rebuild) + индекс `idx_edges_fact_id` — provenance
        ребра → `graph_facts.id` для скоринга `Σ importance` (T-1728).

        - ADD COLUMN без rebuild: FTS5 `graph_facts_fts` (content='graph_facts')
          и vec `graph_facts_vec` (rowid=fact_id) НЕ затрагиваются, id строк не
          меняются, данные не теряются (миграция касается ТОЛЬКО `edges`).
        - GUARD (идемпотентность): колонка добавляется ТОЛЬКО если 'fact_id'
          нет в `PRAGMA table_info(edges)`; повторный запуск — no-op.
        - ``PRAGMA user_version = 10`` ставится ВСЕГДА, вне guard (свежая БД
          уже имеет fact_id из `_SCHEMA_SQL`, но версию всё равно фиксируем —
          прецедент `_migrate_self_origin_v9`).
        - Legacy-рёбра: `fact_id` остаётся NULL осознанно — backfill по
          triple-строке недетерминирован (ADR-1018-3 A7); формула скоринга для
          NULL деградирует к `COALESCE(f.importance, e.weight)`.
        - Обратный путь отката: колонка аддитивна и безвредна → ``git revert``
          безопасен. Полный откат схемы:
          ``DROP INDEX IF EXISTS idx_edges_fact_id`` +
          ``ALTER TABLE edges DROP COLUMN fact_id`` (SQLite ≥3.35) +
          ``PRAGMA user_version = 9`` — данные не теряются."""
        cursor = await self.db.execute("PRAGMA table_info(edges)")
        cols = {row["name"] for row in await cursor.fetchall()}
        if "fact_id" not in cols:
            logger.info(
                "[database] migration v10: edges.fact_id (provenance факта)")
            await self.db.execute(
                "ALTER TABLE edges ADD COLUMN fact_id INTEGER")
        # Индекс создаётся ВСЕГДА (вне guard): на legacy-БД колонки ещё не
        # было при отработке _SCHEMA_SQL, поэтому индекс живёт здесь.
        await self.db.execute(
            "CREATE INDEX IF NOT EXISTS idx_edges_fact_id ON edges(fact_id)")
        await self.db.commit()
        # user_version фиксируется БЕЗУСЛОВНО (вне guard) — см. docstring.
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_EDGES_FACT_ID}")
        await self.db.commit()

    async def _migrate_import_key_chat_scope_v11(self) -> None:
        """F7 (10.19, ADR-1019-6 D1b/D7; UPD3 п.2): user_version 10→11.

        Изоляция импортированной истории по чату (латентный cross-chat дефект):
        `import_key = sha256(ts|user_id|text)` НЕ включает `chat_id`, а индекс
        `idx_smart_messages_import_key` был ГЛОБАЛЬНЫМ UNIQUE → импорт одного
        и того же контента в два чата молча подавлял строку второго
        (`INSERT OR IGNORE`). `import_checkpoints` ключевался только `path` →
        второй чат видел чужой «done».

        (а) `smart_messages`: DROP глобального UNIQUE +
        CREATE `idx_smart_messages_chat_import_key UNIQUE(chat_id, import_key)
        WHERE import_key IS NOT NULL`. Глобальный UNIQUE СИЛЬНЕЕ пер-чат, поэтому
        на существующих 1.27M строк индекс создаётся без конфликтов. Формула
        `import_key` НЕ меняется (идемпотентность сохранена).
        (б) `import_checkpoints`: rebuild — ключ `(path, chat_id)`. Legacy-строки
        (без чата) получают `chat_id=0` (unscoped; повторный импорт в реальный
        чат не считается «завершённым»). Таблица создаётся лениво
        `tools.history_import.checkpoints.ensure_table` — если её ещё нет, шаг
        no-op (новая схема будет создана сразу с `chat_id`).
        (в) ``PRAGMA user_version = 11`` ставится ВСЕГДА, вне guard (прецедент
        v9/v10 — свежая БД тоже фиксирует версию).

        FTS5 `smart_messages_fts` (content='smart_messages', rowid=id) и vec-слои
        НЕ затрагиваются (таблица-источник не пересоздаётся, id/rowid валидны).
        Идемпотентно (guard по `sqlite_master`/`PRAGMA table_info`).
        Обратный путь отката: `DROP INDEX IF EXISTS
        idx_smart_messages_chat_import_key` + `CREATE UNIQUE INDEX
        idx_smart_messages_import_key ON smart_messages(import_key) WHERE
        import_key IS NOT NULL`; у `import_checkpoints` — `ALTER TABLE … RENAME`
        к старой DDL (path PK); `PRAGMA user_version = 10` — данные не теряются.
        """
        # (а) chat-scoped UNIQUE вместо глобального.
        await self.db.execute("DROP INDEX IF EXISTS idx_smart_messages_import_key")
        # MCA-14 (v13 runner, REUSE): на древних/частичных фикстурах колонки
        # `import_key` может не быть — v7 rebuild обычно её создаёт, но guard
        # по `PRAGMA table_info` делает шаг безопасным при любом составе
        # (idempotent self-guard, ADR-1027-1 D1). Нет колонки → нечего
        # индексировать, шаг фиксирует только user_version.
        cursor = await self.db.execute("PRAGMA table_info(smart_messages)")
        _sm_cols = {row["name"] for row in await cursor.fetchall()}
        if "import_key" not in _sm_cols:
            logger.info(
                "[database] migration v11: smart_messages.import_key отсутствует "
                "— индекс/rebuild пропущены (guard)")
            await self.db.execute(
                f"PRAGMA user_version = {_SCHEMA_VERSION_IMPORT_KEY_CHAT_SCOPE}")
            await self.db.commit()
            return
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND name='idx_smart_messages_chat_import_key'")
        if await cursor.fetchone() is None:
            logger.info(
                "[database] migration v11: import_key chat-scoped UNIQUE "
                "(cross-chat isolation)")
            await self.db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "idx_smart_messages_chat_import_key "
                "ON smart_messages(chat_id, import_key) "
                "WHERE import_key IS NOT NULL")
        await self.db.commit()
        # (б) import_checkpoints: ключ (path, chat_id).
        cursor = await self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name='import_checkpoints'")
        if await cursor.fetchone() is not None:
            cursor = await self.db.execute("PRAGMA table_info(import_checkpoints)")
            cols = {row["name"] for row in await cursor.fetchall()}
            if "chat_id" not in cols:
                logger.info(
                    "[database] migration v11: import_checkpoints chat-scoped "
                    "(path, chat_id)")
                # D-Low (ревью Батча E): rebuild в ОДНОЙ транзакции
                # (DROP old-хвоста → RENAME → CREATE → INSERT → DROP old),
                # иначе между шагами остаётся промежуточное состояние и
                # повторный прогон падает на «import_checkpoints_old exists».
                await self.db.execute("BEGIN")
                try:
                    await self.db.execute(
                        "DROP TABLE IF EXISTS import_checkpoints_old")
                    await self.db.execute(
                        "ALTER TABLE import_checkpoints "
                        "RENAME TO import_checkpoints_old")
                    await self.db.execute(
                        "CREATE TABLE import_checkpoints ("
                        "path TEXT NOT NULL, "
                        "chat_id INTEGER NOT NULL DEFAULT 0, "
                        "processed INTEGER NOT NULL DEFAULT 0, total INTEGER, "
                        "done INTEGER NOT NULL DEFAULT 0, updated_at INTEGER, "
                        "PRIMARY KEY (path, chat_id))")
                    await self.db.execute(
                        "INSERT INTO import_checkpoints "
                        "(path, chat_id, processed, total, done, updated_at) "
                        "SELECT path, 0, processed, total, done, updated_at "
                        "FROM import_checkpoints_old")
                    await self.db.execute(
                        "DROP TABLE IF EXISTS import_checkpoints_old")
                    await self.db.commit()
                except Exception:
                    await self.db.rollback()
                    raise
        # (в)
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_IMPORT_KEY_CHAT_SCOPE}")
        await self.db.commit()

    async def _migrate_graph_facts_metadata_v12(self) -> None:
        """Раунд 10.20 (БЛОК 7.3b, ADR-1020-1 ред. 3 / ADR-1020-7 §3, T-1924):
        user_version 11→12. `graph_facts` += `tg_message_id INTEGER` (nullable)
        и `forward_from TEXT NOT NULL DEFAULT ''` — provenance факта для
        ID-политики `tg:`/`fact:` и сегмента «Переслано:» (Tier-A строк фактов).

        - GUARD (идемпотентность): колонки добавляются ТОЛЬКО если их нет в
          `PRAGMA table_info(graph_facts)`; повторный запуск — no-op. На свежей
          БД `_SCHEMA_SQL` уже содержит колонки → guard пропускает ALTER.
        - ADD COLUMN без rebuild: FTS5 `graph_facts_fts` (content='graph_facts',
          rowid=id) и vec0 `graph_facts_vec` (rowid=fact_id) НЕ затрагиваются,
          id/rowid строк не меняются, данные не теряются (прецедент D201/v10).
        - Новых индексов НЕТ (документировано: запросов по `tg_message_id` нет;
          `idx_graph_facts_chat_origin` сохраняется).
        - Legacy-строки: `tg_message_id` = NULL (честное опускание ID, R16);
          `forward_from` = '' (= не forward).
        - ``PRAGMA user_version = 12`` ставится ВСЕГДА, вне guard (прецедент
          v9/v10/v11 — свежая БД тоже фиксирует версию).
        - **PG — no-op:** таблицы `graph_facts` в PostgreSQL нет
          (`pg_db.py` — только settings/роли/админы/uptime_events);
          phantom-таблицу НЕ создаём (вне скоупа).
        - Обратный путь отката: колонки аддитивны и безвредны → `git revert`
          безопасен; полный откат — `ALTER TABLE graph_facts DROP COLUMN
          tg_message_id` + `DROP COLUMN forward_from` (SQLite ≥3.35) +
          `PRAGMA user_version = 11` — данные не теряются."""
        cursor = await self.db.execute("PRAGMA table_info(graph_facts)")
        cols = {row["name"] for row in await cursor.fetchall()}
        additions = []
        if "tg_message_id" not in cols:
            additions.append(("tg_message_id",
                              "ALTER TABLE graph_facts ADD COLUMN "
                              "tg_message_id INTEGER"))
        if "forward_from" not in cols:
            additions.append(("forward_from",
                              "ALTER TABLE graph_facts ADD COLUMN "
                              "forward_from TEXT NOT NULL DEFAULT ''"))
        for name, sql in additions:
            logger.info(
                "[database] migration v12: graph_facts.%s (provenance факта)",
                name)
            await self.db.execute(sql)
        if additions:
            await self.db.commit()
        # user_version фиксируется БЕЗУСЛОВНО (вне guard) — см. docstring.
        await self.db.execute(
            f"PRAGMA user_version = {_SCHEMA_VERSION_GRAPH_FACTS_V12}")
        await self.db.commit()

    async def close(self) -> None:
        if self.db:
            await self.db.close()
    # ── Slava Presence ──────────────────────────────────
    
    @_serialized_write
    async def set_presence(self, user_id: int, chat_id: int, present: bool) -> None:
        await self.db.execute(
            "INSERT OR REPLACE INTO user_presence (user_id, chat_id, is_present) VALUES (?, ?, ?)",
            (user_id, chat_id, 1 if present else 0)
        )
        await self.db.commit()
    
    async def is_present(self, user_id: int, chat_id: int) -> bool:
        cursor = await self.db.execute(
            "SELECT is_present FROM user_presence WHERE user_id = ? AND chat_id = ?",
            (user_id, chat_id)
        )
        row = await cursor.fetchone()
        return bool(row and row["is_present"])
    
    async def get_present_chats(self, user_id: int) -> list[int]:
        cursor = await self.db.execute(
            "SELECT chat_id FROM user_presence WHERE user_id = ? AND is_present = 1",
            (user_id,)
        )
        rows = await cursor.fetchall()
        return [row["chat_id"] for row in rows]
    
    # ── Message Counters ────────────────────────────────
    
    @_serialized_write
    async def increment_and_get_count(self, chat_id: int, user_id: int) -> int:
        """Atomically increment counter and return new value."""
        # B-MCA01-1: single-writer уже удерживается декоратором `_serialized_write`
        # (через `_single_writer`); повторный `async with self._lock` был бы
        # самодедлоком (Lock нереентерабельный).
        await self.db.execute(
            "INSERT INTO message_counters (chat_id, user_id, count) "
            "VALUES (?, ?, 1) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET count = count + 1",
            (chat_id, user_id)
        )
        await self.db.commit()
        cursor = await self.db.execute(
            "SELECT count FROM message_counters WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id)
        )
        row = await cursor.fetchone()
        return row["count"] if row else 0
    
    async def get_count(self, chat_id: int, user_id: int) -> int:
        cursor = await self.db.execute(
            "SELECT count FROM message_counters WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id)
        )
        row = await cursor.fetchone()
        return row["count"] if row else 0
    
    # ── Dead Page Posts ─────────────────────────────────

    async def was_dead_page_recently(self, chat_id: int, cooldown_seconds: int) -> bool:
        """Check if a dead page was posted in this chat within the last N seconds."""
        cutoff = int(time.time()) - cooldown_seconds
        cursor = await self.db.execute(
            "SELECT 1 FROM dead_page_posts WHERE chat_id = ? AND slot = 'repost' AND timestamp > ?",
            (chat_id, cutoff)
        )
        row = await cursor.fetchone()
        return row is not None

    @_serialized_write
    async def record_dead_page_post(self, chat_id: int, slot: str) -> None:
        """Record that a dead page post was made."""
        today = datetime.date.today().isoformat()
        now_ts = int(time.time())
        await self.db.execute(
            "INSERT INTO dead_page_posts (chat_id, slot, date, timestamp) VALUES (?, ?, ?, ?)",
            (chat_id, slot, today, now_ts)
        )
        await self.db.commit()

    # ── Леха activity (код-ключи alan_last_msg:* не переименовываются) ──

    async def get_alan_last_message_ts(self, chat_id: int) -> float | None:
        """Get the timestamp of Леха's last message in a chat."""
        key = f"alan_last_msg:{chat_id}"
        cursor = await self.db.execute(
            "SELECT value FROM channel_state WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        if row:
            try:
                return float(row["value"])
            except (ValueError, TypeError):
                return None
        return None

    @_serialized_write
    async def set_alan_last_message_ts(self, chat_id: int, timestamp: float) -> None:
        """Record the timestamp of Леха's last message in a chat."""
        key = f"alan_last_msg:{chat_id}"
        await self.db.execute(
            "INSERT OR REPLACE INTO channel_state (key, value) VALUES (?, ?)",
            (key, str(timestamp))
        )
        await self.db.commit()

    # ── Channel State ───────────────────────────────────

    async def get_last_known_message_id(self, channel_id: int = 0) -> int | None:
        """Get the last known message_id in the relay channel."""
        key = f"last_msg_id:{channel_id}" if channel_id else "last_known_message_id"
        cursor = await self.db.execute(
            "SELECT value FROM channel_state WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        if row:
            return int(row["value"])
        return None

    @_serialized_write
    async def update_last_known_message_id(self, msg_id: int, channel_id: int = 0) -> None:
        """Update the last known message_id in the relay channel."""
        key = f"last_msg_id:{channel_id}" if channel_id else "last_known_message_id"
        await self.db.execute(
            "INSERT OR REPLACE INTO channel_state (key, value) VALUES (?, ?)",
            (key, str(msg_id))
        )
        await self.db.commit()

    # ── Dead Page Anti-Repeat (Epic 22 / D54) ─────────────

    async def get_dead_page_last_sent(self, chat_id: int) -> int | None:
        """Primary relay-channel msg_id forwarded into this chat last time (anti-repeat).

        Uses channel_state key `dead_page_last_sent:{chat_id}`. Returns None when
        the key is missing or holds a broken (non-int) value.
        """
        key = f"dead_page_last_sent:{chat_id}"
        cursor = await self.db.execute(
            "SELECT value FROM channel_state WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        if row:
            try:
                return int(row["value"])
            except (ValueError, TypeError):
                return None
        return None

    @_serialized_write
    async def set_dead_page_last_sent(self, chat_id: int, msg_id: int) -> None:
        """Record the primary relay-channel msg_id forwarded into this chat."""
        key = f"dead_page_last_sent:{chat_id}"
        await self.db.execute(
            "INSERT OR REPLACE INTO channel_state (key, value) VALUES (?, ?)",
            (key, str(msg_id)),
        )
        await self.db.commit()

    # ── Dead Page Repost Map (Epic 52 / T-417, Section 61.6.2) ─────

    _DEAD_PAGE_REPOST_MAP_TTL_SECONDS = 86400   # 24ч
    _DEAD_PAGE_REPOST_MAP_CAP = 500             # cap-очистка

    @_serialized_write
    async def record_dead_page_repost_map(
        self, chat_id: int, repost_msg_id: int, bot_msg_ids: list[int]
    ) -> None:
        """INSERT OR REPLACE маппинга {репост Славика → dead page бота}.

        Ленивая TTL-очистка (> 24ч) + cap-очистка (оставить последние 500 по id).
        """
        now = time.time()
        await self.db.execute(
            "DELETE FROM dead_page_repost_map WHERE created_at < ?",
            (now - self._DEAD_PAGE_REPOST_MAP_TTL_SECONDS,),
        )
        await self.db.execute(
            "INSERT OR REPLACE INTO dead_page_repost_map "
            "(chat_id, repost_msg_id, bot_msg_ids, created_at) VALUES (?, ?, ?, ?)",
            (chat_id, repost_msg_id, json.dumps(bot_msg_ids), now),
        )
        # cap-очистка ПОСЛЕ вставки: оставить последние CAP по id (иначе
        # количество осциллирует 500/501 на границе)
        await self.db.execute(
            "DELETE FROM dead_page_repost_map WHERE id NOT IN "
            "(SELECT id FROM dead_page_repost_map ORDER BY id DESC LIMIT ?)",
            (self._DEAD_PAGE_REPOST_MAP_CAP,),
        )
        await self.db.commit()
        logger.info(
            "[dead_page_repost_map] recorded | chat=%s | repost_msg_id=%s | bot_ids=%s",
            chat_id, repost_msg_id, bot_msg_ids,
        )

    async def get_dead_page_repost_map(self, chat_id: int, repost_msg_id: int) -> list[int] | None:
        """bot_msg_ids по (chat_id, repost_msg_id); None = маппинга нет."""
        cursor = await self.db.execute(
            "SELECT bot_msg_ids FROM dead_page_repost_map "
            "WHERE chat_id = ? AND repost_msg_id = ?",
            (chat_id, repost_msg_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        try:
            return json.loads(row["bot_msg_ids"])
        except (ValueError, TypeError):
            logger.warning(
                "[dead_page_repost_map] broken JSON | chat=%s | repost_msg_id=%s",
                chat_id, repost_msg_id,
            )
            return None

    @_serialized_write
    async def delete_dead_page_repost_map(self, chat_id: int, repost_msg_id: int) -> None:
        """Снять маппинг (срабатывание ровно один раз на пару (чат, репост))."""
        await self.db.execute(
            "DELETE FROM dead_page_repost_map WHERE chat_id = ? AND repost_msg_id = ?",
            (chat_id, repost_msg_id),
        )
        await self.db.commit()

    @_serialized_write
    async def try_claim_dead_page_repost_map(
        self, chat_id: int, repost_msg_id: int
    ) -> bool:
        """Атомарно снять маппинг; True = claim выполнен, False = уже снят.

        M2 (review-fix): DELETE + rowcount — при двойном reply на удалённый
        репост в одном цикле оба хендлера успевают прочитать маппинг до
        delete, но фразу отправляет ровно первый claimer.
        """
        cursor = await self.db.execute(
            "DELETE FROM dead_page_repost_map WHERE chat_id = ? AND repost_msg_id = ?",
            (chat_id, repost_msg_id),
        )
        await self.db.commit()
        return cursor.rowcount == 1

    # ── Slavic Photo Counter (Epic 12) ──

    @_serialized_write
    async def slavic_photo_count_tick(self, chat_id: int, interval: int) -> bool:
        """Increment Slava's photo counter. Returns True if photo should be sent.

        Counter auto-resets after reaching the configured interval.
        Uses channel_state key: slavic_photo:{chat_id}
        """
        key = f"slavic_photo:{chat_id}"
        logger.debug("slavic_photo_count_tick: key=%s interval=%d", key, interval)
        # B-MCA01-1: single-writer уже удерживается `@_serialized_write` —
        # повторный `async with self._lock` здесь дал бы self-дедлок.
        cursor = await self.db.execute(
            "SELECT value FROM channel_state WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        current = int(row["value"]) if row else 0
        logger.debug("slavic_photo_count_tick: current=%d", current)
        new_count = current + 1
        logger.debug("slavic_photo_count_tick: new_count=%d", new_count)
        if new_count >= interval:
            logger.debug("slavic_photo_count_tick: interval reached, resetting counter")
            await self.db.execute(
                "INSERT OR REPLACE INTO channel_state (key, value) VALUES (?, ?)",
                (key, "0"),
            )
            await self.db.commit()
            return True
        else:
            logger.debug("slavic_photo_count_tick: incrementing counter to %d", new_count)
            await self.db.execute(
                "INSERT OR REPLACE INTO channel_state (key, value) VALUES (?, ?)",
                (key, str(new_count)),
            )
            await self.db.commit()
            return False

    # ── Relay Album Map (Epic 14) ──────────────────────

    @_serialized_write
    async def save_relay_album_map(self, message_id: int, media_group_id: str) -> None:
        """Save media_group_id for a relay channel message. Idempotent."""
        await self.db.execute(
            "INSERT OR REPLACE INTO relay_album_map (message_id, media_group_id) VALUES (?, ?)",
            (message_id, media_group_id),
        )
        await self.db.commit()

    async def get_relay_media_group_id(self, message_id: int) -> str | None:
        """Get media_group_id for a relay channel message. Returns None if not found."""
        cursor = await self.db.execute(
            "SELECT media_group_id FROM relay_album_map WHERE message_id = ?",
            (message_id,),
        )
        row = await cursor.fetchone()
        return row["media_group_id"] if row else None

    async def get_relay_album_message_ids(self, media_group_id: str) -> list[int]:
        """Get all message_ids belonging to the same media group, sorted ascending."""
        cursor = await self.db.execute(
            "SELECT message_id FROM relay_album_map WHERE media_group_id = ? ORDER BY message_id ASC",
            (media_group_id,),
        )
        rows = await cursor.fetchall()
        return [row["message_id"] for row in rows]

    # ── SmartModule: Summary (Epic 24) ──────────────────

    @_serialized_write
    async def save_smart_message(
        self,
        user_id: int,
        chat_id: int,
        text: str | None,
        reply_to_id: int | None,
        timestamp: int,
        media_type: str,
        author_name: str,
        is_forward: bool = False,
        forward_source: str = "",
        message_id: int | None = None,
        *,
        sender_chat_id: int | None = None,
        origin_type: str | None = None,
        origin_sent_at: int | None = None,
        origin_sender_user_id: int | None = None,
        origin_chat_id: int | None = None,
        origin_message_id: int | None = None,
        origin_display_name: str | None = None,
        origin_author_signature: str | None = None,
        thread_id: int | None = None,
        media_group_id: str | None = None,
        quote_text: str | None = None,
        quote_author_id: int | None = None,
        quote_position: int | None = None,
        quote_is_manual: int | None = None,
        quote_entities: str | None = None,
    ) -> int:
        """Insert a chat message into smart_messages + FTS index. Returns the new row id.
        Epic 50 (58.7, D201): message_id = TG message_id (для reply-цепочек
        <Conversation_Thread>); None → NULL (легаси-вызовы без изменений).
        MCA-19 (ADR-1028-19 D2): keyword-only Origin-блок (v32) — все значения
        optional с default None; legacy-вызовы не меняются (NULL = честный
        unknown, OFF-паритет).
        EVOL-015 (v38): keyword-only quote-блок — полные метаданные цитаты;
        default None → NULL (legacy-вызовы байт-в-байт)."""
        cursor = await self.db.execute(
            "INSERT INTO smart_messages "
            "(user_id, chat_id, text, reply_to_id, timestamp, media_type, author_name, "
            "is_forward, forward_source, tg_message_id, sender_chat_id, "
            "origin_type, origin_sent_at, origin_sender_user_id, origin_chat_id, "
            "origin_message_id, origin_display_name, origin_author_signature, "
            "thread_id, media_group_id, "
            "quote_text, quote_author_id, quote_position, quote_is_manual, "
            "quote_entities) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, chat_id, text, reply_to_id, timestamp, media_type, author_name,
             int(is_forward), forward_source, message_id, sender_chat_id,
             origin_type, origin_sent_at, origin_sender_user_id,
             origin_chat_id, origin_message_id, origin_display_name,
             origin_author_signature, thread_id, media_group_id,
             quote_text, quote_author_id, quote_position, quote_is_manual,
             quote_entities),
        )
        row_id = cursor.lastrowid
        if text:
            await self.db.execute(
                "INSERT INTO smart_messages_fts(rowid, text) VALUES (?, ?)",
                (row_id, text),
            )
        # Раунд 9 (spec §3.1.1, T-816): «касание» users_meta на сообщение
        # юзера. 1 UPSERT по PK (~1 мс), внутри текущей транзакции (commit
        # ниже). fail-open: сбой НЕ роняет сохранение (NFR-4/NFR-7); импорт
        # истории (user_id NULL) и бот-строки сюда не попадают.
        if user_id is not None:
            try:
                await self.touch_user_meta(chat_id, user_id, timestamp)
            except Exception:
                logger.warning(
                    "[database] touch_user_meta failed — fail-open | "
                    "chat_id=%s user_id=%s", chat_id, user_id, exc_info=True)
        await self.db.commit()
        return row_id

    @_serialized_write
    async def update_smart_message_text(self, chat_id: int, tg_message_id: int,
                                        text: str) -> int:
        """Epic 67 (Section 71.3, D267): инъекция транскрипта в smart_messages
        вместо плейсхолдера «[голосовое]». Матч по (chat_id, tg_message_id);
        возвращает число обновлённых строк (0 = observer не сохранил — no-op).
        FTS-индекс пересобирается под новый текст."""
        cursor = await self.db.execute(
            "SELECT id, text FROM smart_messages WHERE chat_id = ? AND tg_message_id = ?",
            (chat_id, tg_message_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return 0
        row_id = row["id"]
        old_text = row["text"] or ""
        # FTS5 external-content: индекс удаляется, ПОКА content-строка ещё
        # содержит старый текст, иначе FTS5 сверяет термы индекса с уже
        # обновлённым content и падает «database disk image is malformed»
        # (бой при повторной расшифровке того же source-ref).
        if old_text and old_text != text:
            await self.db.execute(
                "DELETE FROM smart_messages_fts WHERE rowid = ?", (row_id,))
        await self.db.execute(
            "UPDATE smart_messages SET text = ? WHERE id = ?", (text, row_id))
        if text and old_text != text:
            await self.db.execute(
                "INSERT INTO smart_messages_fts(rowid, text) VALUES (?, ?)",
                (row_id, text),
            )
        await self.db.commit()
        return 1

    # ── VMQ-V (VOICE-01 P0): версия расшифровки голосового source-ref ───────
    # Один Telegram voice/document-with-audio = один source-ref
    # `(chat_id, tg_message_id)`; текст STT — версия содержимого ЭТОЙ строки.
    # Отдельной таблицы/реестра нет: `transcript_*` живут в `smart_messages`
    # (миграция v45).

    TRANSCRIPT_STATUSES = ("pending", "ready", "failed", "unavailable")

    @_serialized_write
    async def set_smart_message_transcript(
            self, chat_id: int, tg_message_id: int, *, status: str,
            text: str | None = None, reason: str = "") -> int:
        """Записать ВЕРСИЮ расшифровки source-ref; вернуть revision (−1 = нет строки).

        ``status='ready'`` + ``text`` — публикует содержимое: текст заменяет
        плейсхолдер, `transcript_revision` растёт ТОЛЬКО при реальной смене
        текста (повторная публикация того же текста revision не двигает),
        FTS переиндексируется. ``pending``/``failed``/``unavailable`` текст
        НЕ трогают (уже полученная расшифровка не стирается) и revision не
        меняют: revision — версия СОДЕРЖИМОГО, а не попытки.
        ``ready`` без текста и без прежнего текста → честный `unavailable`
        (`empty_transcript`): «готово без содержимого» не выдаётся за речь.

        Возвращает фактическую revision строки (−1, если observer не сохранил
        строку: no-op). Для `ready` revision ≥ 1; для `pending` на свежей
        строке revision остаётся 0 — это версия содержимого, а не попытки.
        Неизвестный статус → ValueError (вызывающий обязан передавать
        словарь выше)."""
        if status not in self.TRANSCRIPT_STATUSES:
            raise ValueError(f"unknown transcript status: {status!r}")
        try:
            chat_id = int(chat_id)
            tg_message_id = int(tg_message_id)
        except (TypeError, ValueError):
            return -1
        cursor = await self.db.execute(
            "SELECT id, text, transcript_status, transcript_revision "
            "FROM smart_messages WHERE chat_id = ? AND tg_message_id = ?",
            (int(chat_id), int(tg_message_id)),
        )
        row = await cursor.fetchone()
        if row is None:
            return -1
        row_id = int(row["id"])
        old_text = str(row["text"] or "")
        revision = int(row["transcript_revision"] or 0)
        now = int(time.time())
        new_text = old_text
        new_status = status
        new_reason = str(reason or "")[:120]
        if status == "ready":
            candidate = old_text if text is None else str(text)
            if not candidate.strip():
                new_status = "unavailable"
                new_reason = new_reason or "empty_transcript"
            else:
                new_text = candidate
                if new_text != old_text:
                    revision = max(revision, 0) + 1
                elif revision <= 0:
                    # legacy-строка: текст есть, версии ещё не было — фиксируем.
                    revision = 1
                new_reason = ""
        else:
            new_reason = new_reason or status
        # FTS5 external-content: удаление индекса — ДО обновления content,
        # иначе термы индекса не совпадут с новой строкой и FTS5 вернёт
        # «database disk image is malformed» (повторная расшифровка того же
        # source-ref — штатный путь, не ошибка).
        if new_text != old_text and old_text:
            await self.db.execute(
                "DELETE FROM smart_messages_fts WHERE rowid = ?", (row_id,))
        await self.db.execute(
            "UPDATE smart_messages SET text = ?, transcript_status = ?, "
            "transcript_revision = ?, transcript_updated_at = ?, "
            "transcript_reason = ? WHERE id = ?",
            (new_text, new_status, revision, now, new_reason, row_id),
        )
        if new_text != old_text and new_text:
            await self.db.execute(
                "INSERT INTO smart_messages_fts(rowid, text) VALUES (?, ?)",
                (row_id, new_text),
            )
        await self.db.commit()
        return revision

    async def get_voice_window(self, chat_id: int, since_ts: int,
                               limit: int = 120) -> list:
        """Строки окна чата с колонками версии расшифровки (ASC).

        Один чат (`chat_id`), поэтому cross-chat изоляция — по построению.
        Возвращает и НЕ-голосовые строки: разрешение группы соседних
        голосовых требует видеть, чем ряд прерывается (текст/фото).
        Ошибка БД пробрасывается; пусто — «в окне нет сообщений»."""
        cursor = await self.db.execute(
            "SELECT id, user_id, chat_id, text, caption, reply_to_id, timestamp, "
            "media_type, author_name, is_forward, forward_source, tg_message_id, "
            "sent_at, transcript_status, transcript_revision, "
            "transcript_updated_at, transcript_reason "
            "FROM smart_messages WHERE chat_id = ? AND timestamp >= ? "
            "ORDER BY timestamp DESC, id DESC LIMIT ?",
            (int(chat_id), int(since_ts), int(limit)),
        )
        rows = list(await cursor.fetchall())
        rows.reverse()
        return rows

    async def count_voice_sources(self, chat_id: int,
                                  before_tg_id: int | None = None) -> int:
        """Сколько голосовых source-ref'ов есть в чате ВСЕГО (не в окне).

        Нужен, чтобы «в недавнем окне ряда нет» не превращалось в ложное
        «голосовых сообщений не было»: окно ограничено по времени, а источник
        остаётся в чате."""
        sql = ("SELECT COUNT(*) AS n FROM smart_messages WHERE chat_id = ? "
               "AND (media_type = 'voice' OR (media_type = 'video' AND "
               "transcript_status <> ''))")
        params: list = [int(chat_id)]
        if before_tg_id is not None:
            sql += " AND tg_message_id IS NOT NULL AND tg_message_id < ?"
            params.append(int(before_tg_id))
        cursor = await self.db.execute(sql, tuple(params))
        row = await cursor.fetchone()
        try:
            return int(row["n"])
        except (TypeError, ValueError, KeyError):
            return 0

    async def get_transcript_states(self, chat_id: int, tg_message_ids) -> dict:
        """Актуальные состояния расшифровок по source-ref'ам (один запрос).

        ``{tg_message_id: row}``; отсутствующие id в словарь не попадают
        (вызывающий отличает «нет такой строки» от «нет расшифровки»)."""
        ids = []
        for value in tg_message_ids or ():
            try:
                value = int(value)
            except (TypeError, ValueError):
                continue
            if value and value not in ids:
                ids.append(value)
        if not ids:
            return {}
        marks = ",".join("?" for _ in ids)
        cursor = await self.db.execute(
            "SELECT tg_message_id, text, caption, reply_to_id, timestamp, "
            "media_type, author_name, is_forward, forward_source, "
            "transcript_status, transcript_revision, transcript_updated_at, "
            "transcript_reason FROM smart_messages "
            f"WHERE chat_id = ? AND tg_message_id IN ({marks})",
            (int(chat_id), *ids),
        )
        out: dict = {}
        for row in await cursor.fetchall():
            try:
                key = int(row["tg_message_id"])
            except (TypeError, ValueError):
                continue
            out[key] = row
        return out

    async def get_smart_window(self, chat_id: int, since_ts: int, limit: int) -> list:
        """L1: messages within the generation window (timestamp >= since_ts), ASC order.
        EVOL-015: +5 quote-колонок (текст/автор/позиция/is_manual/entities) —
        контекст-сборка видит выделенный фрагмент; потребители без quote —
        без изменений (именованный доступ)."""
        cursor = await self.db.execute(
            "SELECT id, user_id, chat_id, text, reply_to_id, timestamp, media_type, author_name, "
            "is_forward, forward_source, tg_message_id, "
            "sent_at, edited_at, reply_to_author_id, "
            "quote_text, quote_author_id, quote_position, quote_is_manual, quote_entities "
            "FROM smart_messages WHERE chat_id = ? AND timestamp >= ? "
            "ORDER BY timestamp DESC LIMIT ?",
            (chat_id, since_ts, limit),
        )
        rows = await cursor.fetchall()
        rows.reverse()
        return rows

    async def get_smart_raw(self, chat_id: int, older_than_ts: int, limit: int,
                            exclude_imported: bool = False,
                            exclude_processed: bool = False) -> list:
        """L2/сжатие: messages older than the cutoff timestamp, ASC order.
        Фаза 2 (T-756, G1): exclude_imported=True → + AND import_key IS NULL
        (импортированные строки графом пополняются ТОЛЬКО Graph-воркером по
        history_processed — крон-LLM-экстракция по ним не гоняется);
        exclude_processed=True → + AND history_processed = 0 (extract-only:
        live-строки после успешной экстракции помечаются
        mark_smart_messages_processed — повторный крон их не пере-экстрактит)."""
        sql = (
            "SELECT id, user_id, chat_id, text, reply_to_id, timestamp, media_type, "
            "author_name, is_forward, forward_source, tg_message_id, "
            "quote_text, quote_author_id, quote_position, quote_is_manual, quote_entities "
            "FROM smart_messages WHERE chat_id = ? AND timestamp < ? "
        )
        if exclude_imported:
            sql += "AND import_key IS NULL "
        if exclude_processed:
            sql += "AND history_processed = 0 "
        sql += "ORDER BY timestamp ASC LIMIT ?"
        cursor = await self.db.execute(sql, (chat_id, older_than_ts, limit))
        return await cursor.fetchall()

    async def get_recent_messages(self, chat_id: int, limit: int, *,
                                  anchor: tuple | None = None,
                                  after: tuple | None = None) -> list:
        """Epic 65: ПОСЛЕДНИЕ limit сообщений чата, хронологически (ASC).
        Для chat_context фактчека/поиска (обогащение контекста вокруг цели).

        P0-HA (снапшот 2026-10-29, §3.2/§7): порядок детерминированный —
        ORDER BY timestamp DESC, id DESC (PK как tie-break: равные timestamp
        дают стабильные «последние N»). limit > _RECENT_MESSAGES_PAGE_SIZE
        читается постранично keyset-курсором по (timestamp, id) — страницы
        агрегируются ровно до min(доступно, limit); новый общий потолок
        выборки НЕ вводится. Возвращаемый порядок — ASC (как раньше).

        P0-HA TRUNC-PAGES (архконтракт §1, узкое расширение write scope —
        только эти kwargs, второй reader запрещён): ``anchor`` задаёт
        фиксированное окно выборки ``(anchor_ts, anchor_id, oldest_ts,
        oldest_id)`` (оба края включительно) — чтение идёт ВПЕРЁД по ASC с
        LIMIT = limit (одна страница инструмента, целые сообщения);
        ``after=(after_ts, after_id)`` — точка продолжения (строго позже
        неё). Дефолты None — прежнее поведение «последние N» байт-в-байт
        (DESC-чтение + reverse), прочие вызывающие не затронуты."""
        try:
            total = int(limit)
        except (TypeError, ValueError):
            return []
        if total <= 0:
            return []
        sql = (
            "SELECT id, user_id, chat_id, text, reply_to_id, timestamp, media_type, author_name, "
            "is_forward, forward_source, tg_message_id, "
            "sent_at, edited_at, reply_to_author_id, "
            "quote_text, quote_author_id, quote_position, quote_is_manual, quote_entities "
            "FROM smart_messages WHERE chat_id = ? "
        )
        if anchor is not None:
            # Окно выборки [oldest..anchor] включительно, ASC вперёд.
            if (not isinstance(anchor, (tuple, list)) or len(anchor) != 4):
                raise ValueError("anchor must be (ts, id, ts, id)")
            try:
                a_ts, a_id, o_ts, o_id = (int(v) for v in anchor)
            except (TypeError, ValueError):
                raise ValueError("anchor must contain 4 ints") from None
            sql += ("AND (timestamp < ? OR (timestamp = ? AND id <= ?)) "
                    "AND (timestamp > ? OR (timestamp = ? AND id >= ?)) ")
            params: list = [chat_id, a_ts, a_ts, a_id, o_ts, o_ts, o_id]
            if after is not None:
                if not isinstance(after, (tuple, list)) or len(after) != 2:
                    raise ValueError("after must be (ts, id)")
                try:
                    f_ts, f_id = (int(v) for v in after)
                except (TypeError, ValueError):
                    raise ValueError("after must contain 2 ints") from None
                sql += ("AND (timestamp > ? OR (timestamp = ? AND id > ?)) ")
                params.extend([f_ts, f_ts, f_id])
            cursor = await self.db.execute(
                sql + "ORDER BY timestamp ASC, id ASC LIMIT ?", params + [total])
            return await cursor.fetchall()
        if total <= _RECENT_MESSAGES_PAGE_SIZE:
            cursor = await self.db.execute(
                sql + "ORDER BY timestamp DESC, id DESC LIMIT ?",
                (chat_id, total),
            )
            rows = await cursor.fetchall()
            rows.reverse()                 # DESC-выборка → хронологический порядок
            return rows
        # Постраничное чтение (один запрос = одна страница, без huge LIMIT):
        # keyset-курсор назад по (timestamp DESC, id DESC); новые вставки
        # (большие ts/id) не смешиваются с уже прочитанными страницами.
        selected: list = []
        last_ts: int | None = None
        last_id: int | None = None
        remaining = total
        while remaining > 0:
            page = min(_RECENT_MESSAGES_PAGE_SIZE, remaining)
            if last_ts is None:
                cursor = await self.db.execute(
                    sql + "ORDER BY timestamp DESC, id DESC LIMIT ?",
                    (chat_id, page),
                )
            else:
                cursor = await self.db.execute(
                    sql + "AND (timestamp < ? OR (timestamp = ? AND id < ?)) "
                          "ORDER BY timestamp DESC, id DESC LIMIT ?",
                    (chat_id, last_ts, last_ts, last_id, page),
                )
            batch = await cursor.fetchall()
            if not batch:
                break
            selected.extend(batch)
            remaining -= len(batch)
            tail = batch[-1]
            last_ts = tail["timestamp"]
            last_id = tail["id"]
            if len(batch) < page:
                break                      # выборка исчерпана раньше limit
        selected.reverse()                 # DESC-страницы → хронологический порядок
        return selected


    async def get_messages_around(self, chat_id: int, target_tg_message_id,
                                  before: int, after: int, *,
                                  target_row_id: int | None = None) -> list:
        """Раунд 10.23 (F2, ADR-1023-2): двунаправленное окно вокруг целевого
        сообщения (anchor) — ``before`` старше якоря + сам якорь + ``after``
        новее, хронологически ASC (по ``id``). Каждое сообщение включается
        ровно один раз (якорь — из отдельного SELECT).
        Fail-open: пустой/нечисловой anchor, якорь не найден, ошибка БД →
        legacy ``get_recent_messages(before + after)`` (прежнее поведение).

        VMQ-MEM (дефект 2 измерения 2.58.179): аддитивный keyword-only
        ``target_row_id`` — якорь по `smart_messages.id`, когда у строки нет
        ``tg_message_id`` (импортированная история; ID-политика ADR-1020-1 п.4
        отдаёт её как ``msg:<row>``). ``target_row_id`` приоритетнее tg-якоря;
        без него поведение байт-в-байт прежнее."""
        try:
            before = max(0, int(before or 0))
            after = max(0, int(after or 0))
        except (TypeError, ValueError):
            before = after = 0
        _fields = ("id, user_id, chat_id, text, caption, reply_to_id, "
                   "timestamp, media_type, author_name, is_forward, "
                   "forward_source, tg_message_id, "
                   "sent_at, edited_at, reply_to_author_id")
        try:
            anchor_id = None
            # VMQ-MEM (дефект 2): якорь по строке корпуса (`msg:<row>`) —
            # приоритетнее tg-якоря, т.к. у импортированных сообщений
            # `tg_message_id` может не быть вовсе.
            if target_row_id not in (None, "", 0):
                try:
                    row_anchor = int(target_row_id)
                except (TypeError, ValueError):
                    row_anchor = None
                if row_anchor is not None:
                    cursor = await self.db.execute(
                        "SELECT id FROM smart_messages "
                        "WHERE chat_id = ? AND id = ? LIMIT 1",
                        (chat_id, row_anchor),
                    )
                    anchor_row = await cursor.fetchone()
                    anchor_id = (anchor_row["id"]
                                 if anchor_row is not None else None)
            if anchor_id is None and target_tg_message_id not in (None, "", 0):
                cursor = await self.db.execute(
                    "SELECT id FROM smart_messages "
                    "WHERE chat_id = ? AND tg_message_id = ? "
                    "ORDER BY id ASC LIMIT 1",
                    (chat_id, int(target_tg_message_id)),
                )
                anchor_row = await cursor.fetchone()
                anchor_id = anchor_row["id"] if anchor_row is not None else None
            if anchor_id is None:
                return await self.get_recent_messages(chat_id, before + after)
            older: list = []
            if before:
                cursor = await self.db.execute(
                    f"SELECT {_fields} FROM smart_messages "
                    "WHERE chat_id = ? AND id < ? ORDER BY id DESC LIMIT ?",
                    (chat_id, anchor_id, before),
                )
                older = list(await cursor.fetchall())
                older.reverse()            # DESC-выборка → ASC
            cursor = await self.db.execute(
                f"SELECT {_fields} FROM smart_messages "
                "WHERE chat_id = ? AND id = ?",
                (chat_id, anchor_id),
            )
            anchor = await cursor.fetchone()
            newer: list = []
            if after:
                cursor = await self.db.execute(
                    f"SELECT {_fields} FROM smart_messages "
                    "WHERE chat_id = ? AND id > ? ORDER BY id ASC LIMIT ?",
                    (chat_id, anchor_id, after),
                )
                newer = list(await cursor.fetchall())
            result = older
            if anchor is not None:
                result.append(anchor)
            result.extend(newer)
            return result
        except Exception:
            logger.warning(
                "db: get_messages_around failed — fallback к последним | "
                "chat=%s", chat_id, exc_info=True)
            try:
                return await self.get_recent_messages(chat_id, before + after)
            except Exception:
                logger.warning("db: get_recent_messages fallback failed | "
                               "chat=%s", chat_id, exc_info=True)
                return []


    async def get_smart_message_by_tg_id(self, chat_id: int, tg_message_id: int):
        """Epic 50 (58.7, D201): строка smart_messages по TG message_id
        (рекурсия reply-цепочек <Conversation_Thread>); None — нет записи.

        MCA-03 (ADR-1027-4 D1): chat-scoped lookup — канонический ключ
        `(chat_id, tg_message_id)`; возвращаются и поля идентичности/времени/
        ролей/версий (v16)."""
        cursor = await self.db.execute(
            "SELECT id, user_id, chat_id, text, reply_to_id, timestamp, media_type, author_name, "
            "is_forward, forward_source, tg_message_id, "
            "caption, sent_at, ingested_at, edited_at, sent_at_source, "
            "source_kind, namespace, source_record_id, content_hash, media_ref, "
            "reply_to_kind, reply_to_author_id, quote_text, quote_author_id, "
            "quote_position, quote_is_manual, quote_entities, "
            "forward_author_id, message_state, state_evidence, current_revision, "
            "media_group_id, transcript_status, transcript_revision, "
            "transcript_updated_at, transcript_reason "
            "FROM smart_messages WHERE chat_id = ? AND tg_message_id = ?",
            (chat_id, tg_message_id),
        )
        return await cursor.fetchone()

    async def get_smart_messages_by_media_group(self, chat_id: int,
                                                media_group_id: str) -> list:
        """P0-FACTCHECK media (owner 25.10.2026 §3.3): все сохранённые
        элементы альбома ОДНОГО чата, хронологически ASC по ``tg_message_id``.

        Durable-источник реконструкции публикации: Telegram кладёт caption
        только на один элемент media group, а in-memory
        ``media_group_buffer`` живёт 60 с и пуст после рестарта. Запрос строго
        по ``media_group_id`` в том же ``chat_id`` — соседние сообщения вне
        группы не подмешиваются по построению.

        ``reply_to_id`` нужен уточнению владельца 25.10.2026: текст поста
        может быть ОТДЕЛЬНЫМ сообщением, на которое отвечает альбом.

        Ошибка БД пробрасывается (вызывающий сам решает, как честно пометить
        неполноту); пустой список — «элементов не сохранено», не ошибка."""
        cursor = await self.db.execute(
            "SELECT id, chat_id, tg_message_id, text, caption, media_type, "
            "author_name, is_forward, forward_source, sent_at, timestamp, "
            "origin_type, origin_sent_at, origin_display_name, "
            "media_group_id, reply_to_id FROM smart_messages "
            "WHERE chat_id = ? AND media_group_id = ? "
            "AND tg_message_id IS NOT NULL "
            "ORDER BY tg_message_id ASC",
            (int(chat_id), str(media_group_id)),
        )
        return list(await cursor.fetchall())

    async def get_smart_messages_reply_to(self, chat_id: int,
                                          reply_to_id: int, *,
                                          media_only: bool = False,
                                          limit: int = 10) -> list:
        """Сообщения одного чата, отвечающие на ``reply_to_id`` (ASC).

        Уточнение владельца 25.10.2026: ответ «Фактчек» на ТЕКСТОВУЮ часть
        поста обязан дать тот же охват, что ответ на любое его фото. Если
        альбом прикреплён ответом к текстовому сообщению, его элементы
        находятся здесь по структурной связи ``reply_to_id`` — не по
        соседству (соседние сообщения вне поста не объединяются).

        ``media_only`` → только элементы медиагрупп (альбом публикации).
        Ошибка БД пробрасывается; пустой список — связей нет."""
        sql = ("SELECT id, chat_id, tg_message_id, text, caption, media_type, "
               "author_name, is_forward, forward_source, sent_at, timestamp, "
               "origin_type, origin_sent_at, origin_display_name, "
               "media_group_id, reply_to_id FROM smart_messages "
               "WHERE chat_id = ? AND reply_to_id = ? "
               "AND tg_message_id IS NOT NULL ")
        if media_only:
            sql += "AND media_group_id IS NOT NULL "
        sql += "ORDER BY tg_message_id ASC LIMIT ?"
        cursor = await self.db.execute(
            sql, (int(chat_id), int(reply_to_id), int(limit)))
        return list(await cursor.fetchall())

    # ── Раунд 10.27 (MCA Wave 1, `mca-03-message-identity`, ADR-1027-4) ─────
    # Канонический get-or-create/версии/mapping. Все доменные записи — через
    # единый write-механизм `mca-01` (`write_transaction`), не прямым commit.

    async def save_smart_message_identity(self, rec: dict) -> int:
        """Канонический write сообщения (ADR-1027-4 D1/D2/D3).

        Lookup по `(chat_id, tg_message_id)` ДО вставки: живое повторное
        наблюдение того же TG-сообщения не создаёт вторую строку; изменение
        текста/подписи обновляет canonical source (FTS пересобирается). Новый
        ряд получает `initial`-версию и source record. `timestamp` (legacy) не
        переименовывается; `sent_at`/`ingested_at` пишутся отдельно."""
        chat_id = int(rec["chat_id"])
        tg = rec.get("tg_message_id")
        text = rec.get("text")
        caption = rec.get("caption")
        content_hash = rec.get("content_hash")
        now = int(time.time())

        async def _record_occurrence(conn, message_id: int) -> None:
            """Вхождение (namespace + local record id) для canonical source.

            Вызывается и на insert, и на существующей строке (M-MCA03-4):
            live-наблюдение импортной копии добавляет live-вхождение к тому же
            canonical source; `INSERT OR IGNORE` (UNIQUE namespace+local) —
            повторная запись идемпотентна."""
            namespace = rec.get("namespace")
            source_record_id = rec.get("source_record_id")
            if namespace and source_record_id:
                await conn.execute(
                    "INSERT OR IGNORE INTO message_source_records "
                    "(message_id, namespace, local_record_id, tg_message_id, "
                    "chat_id, source_kind, observed_at) VALUES (?,?,?,?,?,?,?)",
                    (message_id, namespace, source_record_id, tg, chat_id,
                     rec.get("source_kind") or "unknown",
                     rec.get("ingested_at", now)))

        async def _body(conn):
            existing = None
            if tg is not None:
                cur = await conn.execute(
                    "SELECT id FROM smart_messages "
                    "WHERE chat_id = ? AND tg_message_id = ?", (chat_id, tg))
                existing = await cur.fetchone()
            if existing is not None:
                message_id = int(existing["id"])
                cur = await conn.execute(
                    "SELECT text, caption FROM smart_messages WHERE id = ?",
                    (message_id,))
                prev = await cur.fetchone()
                changed = (text != prev["text"]) or (caption != prev["caption"])
                if changed:
                    # FTS external-content: удаление ДО UPDATE контент-таблицы
                    # (иначе FTS5 читает уже новый текст и не снимает старые
                    # токены).
                    if prev["text"]:
                        await conn.execute(
                            "DELETE FROM smart_messages_fts WHERE rowid = ?",
                            (message_id,))
                    await conn.execute(
                        "UPDATE smart_messages SET text=?, caption=?, "
                        "content_hash=?, media_ref=COALESCE(?, media_ref), "
                        "sent_at=COALESCE(sent_at, ?), "
                        "ingested_at=COALESCE(ingested_at, ?), "
                        "sent_at_source=COALESCE(sent_at_source, ?), "
                        "source_kind=COALESCE(source_kind, ?), "
                        + ", ".join(f"{name}=COALESCE({name}, ?)"
                                    for name, _ in
                                    _SMART_MESSAGES_ORIGIN_COLUMNS)
                        + " WHERE id=?",
                        (text, caption, content_hash, rec.get("media_ref"),
                         rec.get("sent_at"), rec.get("ingested_at", now),
                         rec.get("sent_at_source"), rec.get("source_kind"),
                         *[rec.get(name)
                           for name, _ in _SMART_MESSAGES_ORIGIN_COLUMNS],
                         message_id))
                    if text:
                        await conn.execute(
                            "INSERT INTO smart_messages_fts(rowid, text) "
                            "VALUES (?, ?)", (message_id, text))
                else:
                    await conn.execute(
                        "UPDATE smart_messages SET "
                        "sent_at=COALESCE(sent_at, ?), "
                        "ingested_at=COALESCE(ingested_at, ?), "
                        "sent_at_source=COALESCE(sent_at_source, ?), "
                        "source_kind=COALESCE(source_kind, ?), "
                        + ", ".join(f"{name}=COALESCE({name}, ?)"
                                    for name, _ in
                                    _SMART_MESSAGES_ORIGIN_COLUMNS)
                        + " WHERE id=?",
                        (rec.get("sent_at"), rec.get("ingested_at", now),
                         rec.get("sent_at_source"), rec.get("source_kind"),
                         *[rec.get(name)
                           for name, _ in _SMART_MESSAGES_ORIGIN_COLUMNS],
                         message_id))
                await _record_occurrence(conn, message_id)
                return message_id
            cur = await conn.execute(
                "INSERT INTO smart_messages (user_id, chat_id, text, "
                "reply_to_id, timestamp, media_type, author_name, is_forward, "
                "forward_source, tg_message_id, caption, sent_at, ingested_at, "
                "edited_at, sent_at_source, source_kind, namespace, "
                "source_record_id, content_hash, media_ref, reply_to_kind, "
                "reply_to_author_id, quote_text, quote_author_id, "
                "quote_position, quote_is_manual, quote_entities, "
                "forward_author_id, message_state, state_evidence, "
                "current_revision, "
                + ", ".join(name for name, _ in
                            _SMART_MESSAGES_ORIGIN_COLUMNS)
                + ") "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,"
                "?,?,?,?,"
                + ",".join("?" * len(_SMART_MESSAGES_ORIGIN_COLUMNS)) + ")",
                (rec.get("user_id"), chat_id, text, rec.get("reply_to_id"),
                 int(rec.get("timestamp", now)), rec.get("media_type", "text"),
                 rec.get("author_name", ""), int(bool(rec.get("is_forward"))),
                 rec.get("forward_source", ""), tg, caption, rec.get("sent_at"),
                 rec.get("ingested_at", now), rec.get("edited_at"),
                 rec.get("sent_at_source"), rec.get("source_kind"),
                 rec.get("namespace"), rec.get("source_record_id"),
                 content_hash, rec.get("media_ref"), rec.get("reply_to_kind"),
                 rec.get("reply_to_author_id"), rec.get("quote_text"),
                 rec.get("quote_author_id"), rec.get("quote_position"),
                 rec.get("quote_is_manual"), rec.get("quote_entities"),
                 rec.get("forward_author_id"),
                 rec.get("message_state"), rec.get("state_evidence"),
                 rec.get("current_revision", 1),
                 *[rec.get(name)
                   for name, _ in _SMART_MESSAGES_ORIGIN_COLUMNS]))
            message_id = int(cur.lastrowid)
            if text:
                await conn.execute(
                    "INSERT INTO smart_messages_fts(rowid, text) VALUES (?, ?)",
                    (message_id, text))
            revision_no = int(rec.get("current_revision", 1) or 1)
            await conn.execute(
                "INSERT INTO message_revisions (message_id, chat_id, "
                "tg_message_id, revision_no, revision_kind, text, caption, "
                "content_hash, evidence_kind, editor_user_id, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (message_id, chat_id, tg, revision_no, "initial", text,
                 caption, content_hash or "", None, None, now))
            await _record_occurrence(conn, message_id)
            return message_id

        message_id = await self.write_transaction(
            _body, op_name="save_smart_message_identity")
        user_id = rec.get("user_id")
        if user_id is not None:
            try:
                await self.touch_user_meta(
                    chat_id, user_id, int(rec.get("timestamp", now)))
            except Exception:
                logger.warning(
                    "[database] touch_user_meta failed — fail-open | "
                    "chat_id=%s user_id=%s", chat_id, user_id, exc_info=True)
        return message_id

    async def apply_message_revision(self, *, message_id: int, chat_id: int,
                                     tg_message_id, revision_kind: str,
                                     text, caption=None, content_hash=None,
                                     edited_at=None, evidence_kind=None,
                                     editor_user_id=None) -> int:
        """Append версии + обновление canonical source + FTS (D5).

        `current_revision` = номер новой версии (актуальна только последняя);
        FTS пересобирается под новый текст."""
        async def _body(conn):
            cur = await conn.execute(
                "SELECT COALESCE(MAX(revision_no), 0) AS m "
                "FROM message_revisions WHERE message_id = ?", (message_id,))
            next_no = int((await cur.fetchone())["m"]) + 1
            cur = await conn.execute(
                "SELECT text FROM smart_messages WHERE id = ?", (message_id,))
            prev = await cur.fetchone()
            old_text = prev["text"] if prev is not None else None
            # FTS external-content: удаление ДО UPDATE контент-таблицы.
            if old_text:
                await conn.execute(
                    "DELETE FROM smart_messages_fts WHERE rowid = ?",
                    (message_id,))
            await conn.execute(
                "UPDATE smart_messages SET text=?, caption=?, content_hash=?, "
                "edited_at=COALESCE(?, edited_at), current_revision=?, "
                "message_state=COALESCE(message_state, 'active') WHERE id=?",
                (text, caption, content_hash, edited_at, next_no, message_id))
            if text:
                await conn.execute(
                    "INSERT INTO smart_messages_fts(rowid, text) VALUES (?, ?)",
                    (message_id, text))
            await conn.execute(
                "INSERT INTO message_revisions (message_id, chat_id, "
                "tg_message_id, revision_no, revision_kind, text, caption, "
                "content_hash, evidence_kind, editor_user_id, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (message_id, chat_id, tg_message_id, next_no, revision_kind,
                 text, caption, content_hash or "", evidence_kind,
                 editor_user_id, int(time.time())))
            return next_no

        return int(await self.write_transaction(
            _body, op_name="apply_message_revision"))

    async def apply_message_state(self, *, message_id: int, state: str,
                                  evidence: str, revision_kind=None,
                                  chat_id=None, tg_message_id=None,
                                  editor_user_id=None) -> int:
        """Смена `message_state` + версия-свидетельство (D5).

        Вызывается только при непустом `evidence` (проверяет контракт)."""
        async def _body(conn):
            cur = await conn.execute(
                "SELECT chat_id, tg_message_id, text, caption, content_hash "
                "FROM smart_messages WHERE id = ?", (message_id,))
            row = await cur.fetchone()
            if row is None:
                return 0
            cur = await conn.execute(
                "SELECT COALESCE(MAX(revision_no), 0) AS m "
                "FROM message_revisions WHERE message_id = ?", (message_id,))
            next_no = int((await cur.fetchone())["m"]) + 1
            await conn.execute(
                "UPDATE smart_messages SET message_state=?, state_evidence=?, "
                "current_revision=? WHERE id=?",
                (state, evidence, next_no, message_id))
            await conn.execute(
                "INSERT INTO message_revisions (message_id, chat_id, "
                "tg_message_id, revision_no, revision_kind, text, caption, "
                "content_hash, evidence_kind, editor_user_id, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (message_id, row["chat_id"], row["tg_message_id"], next_no,
                 revision_kind or state, row["text"], row["caption"],
                 row["content_hash"] or "", evidence, editor_user_id,
                 int(time.time())))
            return next_no

        return int(await self.write_transaction(
            _body, op_name="apply_message_state"))

    async def insert_message_source_record(self, *, message_id: int,
                                           namespace: str,
                                           local_record_id, tg_message_id,
                                           chat_id: int, source_kind: str,
                                           observed_at=None) -> bool:
        """Вхождение сообщения (namespace + stable local record id) — D2.

        `local_record_id`/`source_record_id` — локальные, НЕ Telegram ID;
        UNIQUE(namespace, local_record_id) → повторный импорт идемпотентен."""
        async def _body(conn):
            cur = await conn.execute(
                "INSERT OR IGNORE INTO message_source_records "
                "(message_id, namespace, local_record_id, tg_message_id, "
                "chat_id, source_kind, observed_at) VALUES (?,?,?,?,?,?,?)",
                (message_id, namespace, local_record_id, tg_message_id,
                 chat_id, source_kind,
                 int(observed_at if observed_at is not None else time.time())))
            return cur.rowcount

        return bool(await self.write_transaction(
            _body, op_name="insert_message_source_record"))

    async def upsert_chat_id_migration(self, *, old_chat_id: int,
                                       new_chat_id: int, evidence: str,
                                       observed_at=None) -> bool:
        """Явный mapping смены `chat_id` по подтверждённым метаданным (D6)."""
        async def _body(conn):
            await conn.execute(
                "INSERT OR REPLACE INTO chat_id_migrations "
                "(old_chat_id, new_chat_id, evidence, observed_at) "
                "VALUES (?,?,?,?)",
                (old_chat_id, new_chat_id, evidence,
                 int(observed_at if observed_at is not None else time.time())))

        await self.write_transaction(
            _body, op_name="upsert_chat_id_migration")
        return True

    async def resolve_canonical_chat_id(self, chat_id: int, *,
                                        max_hops: int = 10) -> int:
        """Канонический `chat_id` по цепочке mapping (D6), с защитой от цикла."""
        current = int(chat_id)
        seen: set[int] = set()
        for _ in range(max(1, int(max_hops))):
            cursor = await self.db.execute(
                "SELECT new_chat_id FROM chat_id_migrations "
                "WHERE old_chat_id = ?", (current,))
            row = await cursor.fetchone()
            if row is None:
                break
            nxt = int(row["new_chat_id"])
            if nxt == current or nxt in seen:
                break
            seen.add(current)
            current = nxt
        return current

    async def get_message_source_records(self, message_id: int) -> list:
        """Вхождения canonical source (D2) — для provenance-потребителей."""
        cursor = await self.db.execute(
            "SELECT source_record_id, message_id, namespace, local_record_id, "
            "tg_message_id, chat_id, source_kind, observed_at "
            "FROM message_source_records WHERE message_id = ? "
            "ORDER BY source_record_id", (message_id,))
        return await cursor.fetchall()

    async def get_message_revisions(self, message_id: int) -> list:
        """Версии сообщения по возрастанию `revision_no` (D5)."""
        cursor = await self.db.execute(
            "SELECT revision_id, message_id, chat_id, tg_message_id, "
            "revision_no, revision_kind, text, caption, content_hash, "
            "evidence_kind, editor_user_id, created_at "
            "FROM message_revisions WHERE message_id = ? "
            "ORDER BY revision_no", (message_id,))
        return await cursor.fetchall()

    @_serialized_write
    async def delete_smart_messages_older_than(self, chat_id: int, cutoff_ts: int) -> int:
        """Delete messages (+ FTS rows) older than cutoff. Returns count of deleted rows."""
        await self.db.execute(
            "DELETE FROM smart_messages_fts WHERE rowid IN "
            "(SELECT id FROM smart_messages WHERE chat_id = ? AND timestamp < ? "
            "AND text IS NOT NULL AND text != '')",
            (chat_id, cutoff_ts),
        )
        cursor = await self.db.execute(
            "DELETE FROM smart_messages WHERE chat_id = ? AND timestamp < ?",
            (chat_id, cutoff_ts),
        )
        await self.db.commit()
        return cursor.rowcount

    async def _delete_fts_rows(self, chat_id: int, ids: list[int]) -> None:
        """FTS5-строки указанных id чата (external-content). НЕ коммитит.

        D-2.5 (Low, ревью итерации 4): общий хелпер для
        `delete_smart_messages_by_ids` и `purge_imported_history` (раньше
        FTS-удаление в purge инлайнилось, а его docstring ссылался на метод
        как на единственный путь). `aiosqlite.DatabaseError` (rowid вне
        индекса — рассинхрон/legacy) поднимается наверх: обрабатывает
        вызывающий."""
        placeholders = ",".join("?" for _ in ids)
        await self.db.execute(
            f"DELETE FROM smart_messages_fts WHERE rowid IN "
            f"(SELECT id FROM smart_messages WHERE chat_id = ? "
            f"AND id IN ({placeholders}) AND text IS NOT NULL AND text != '')",
            [int(chat_id), *ids])

    @_serialized_write
    async def delete_smart_messages_by_ids(self, chat_id: int, ids: list[int]) -> int:
        """Delete specific messages (+ FTS rows) of a chat. Returns count deleted."""
        if not ids:
            return 0
        await self._delete_fts_rows(chat_id, ids)
        placeholders = ",".join("?" for _ in ids)
        cursor = await self.db.execute(
            f"DELETE FROM smart_messages WHERE chat_id = ? AND id IN ({placeholders})",
            [chat_id, *ids],
        )
        await self.db.commit()
        return cursor.rowcount

    @_serialized_write
    async def mark_smart_messages_processed(self, chat_id: int,
                                            ids: list[int]) -> int:
        """Фаза 2 (T-756/G1, fix): маркер обработанности live-строк
        (history_processed=1) ПОСЛЕ успешной extract-only экстракции окна —
        повторный крон (4×/день) не пере-экстрактит те же строки вечно
        (инфляция весов рёбер). Только live-строки (import_key IS NULL):
        выборка extract-ветки и выборка Graph-воркера (import_key IS NOT
        NULL AND history_processed = 0) не пересекаются. Returns count."""
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        cursor = await self.db.execute(
            f"UPDATE smart_messages SET history_processed = 1 "
            f"WHERE chat_id = ? AND import_key IS NULL "
            f"AND id IN ({placeholders})",
            [chat_id, *ids])
        await self.db.commit()
        return cursor.rowcount

    # ── F7 (10.19, ADR-1019-6 D1/D4): retention импорта + метрики памяти ────

    async def select_imported_history(self, chat_id: int, cutoff_ts: int,
                                      after_id: int = 0,
                                      limit: int = 2000) -> list:
        """F7: пачка импортированных строк чата для архивации перед purge
        (`import_key IS NOT NULL AND history_processed = 1 AND timestamp <
        cutoff`, id > after_id, ORDER BY id). Только чтение (fail-open на
        вызывающем)."""
        cursor = await self.db.execute(
            "SELECT id, chat_id, user_id, text, reply_to_id, timestamp, "
            "media_type, author_name, is_forward, forward_source, "
            "tg_message_id, import_key, history_processed "
            "FROM smart_messages WHERE chat_id = ? AND import_key IS NOT NULL "
            "AND history_processed = 1 AND timestamp < ? AND id > ? "
            "ORDER BY id LIMIT ?",
            (int(chat_id), int(cutoff_ts), int(after_id), max(1, int(limit))))
        return await cursor.fetchall()

    @_serialized_write
    async def purge_imported_history(self, *, chat_cutoffs: dict[int, int],
                                     batch: int = 2000,
                                     dry_run: bool = False,
                                     chat_max_ids: dict[int, int] | None = None
                                     ) -> dict:
        """F7 (ADR-1019-6 D1/D2; ADR-1019-8 D5): удаление импортированной истории
        `smart_messages` по **keyword-only allow-list** чатов.

        Удаляются строки `WHERE chat_id = ? AND import_key IS NOT NULL AND
        history_processed = 1 AND timestamp < chat_cutoffs[chat_id]` (+ строки
        FTS5 через внутренний `_delete_fts_rows`), батчами `batch`.
        Маппинг `chat_cutoffs` **обязателен** (нет дефолта): «удалить всем по
        глобальному сроку» невозможно по построению — вызывающий обязан
        заранее отфильтровать «вечные» чаты через
        `retention_policy.imported_history_purge_allowed` (чаты с retention `0` сюда не
        попадает никогда). `dry_run=True` → ТОЛЬКО подсчёт кандидатов.

        D-7 (ревью Батча E): `chat_max_ids` фиксирует ВЕРХНЮЮ границу id,
        реально заархивированную для чата (`id <= max_id` в дополнение к
        `timestamp < cutoff`). Строки, ставшие `history_processed=1` между
        снапшотом архива и удалением, имеют id > заархивированного максимума
        и НЕ удаляются (вызывающий дополнительно сверяет
        `candidates == archived`). Без `chat_max_ids` поведение прежнее
        (idempotent по `timestamp`).

        `candidates` — фактическое число подходящих строк (не `deleted`).
        Идемпотентно. Возвращает
        `{candidates, deleted, batches, dry_run}`."""
        out = {"candidates": 0, "deleted": 0, "batches": 0,
               "dry_run": bool(dry_run)}
        if not chat_cutoffs:
            return out
        batch = max(1, int(batch))
        max_ids = chat_max_ids or {}

        def _where(chat_id: int, cutoff: int) -> tuple[str, list]:
            sql = ("chat_id = ? AND import_key IS NOT NULL "
                   "AND history_processed = 1 AND timestamp < ?")
            params: list = [int(chat_id), int(cutoff)]
            max_id = max_ids.get(int(chat_id))
            if max_id is not None:
                sql += " AND id <= ?"
                params.append(int(max_id))
            return sql, params

        for chat_id, cutoff in chat_cutoffs.items():
            where, params = _where(chat_id, cutoff)
            cursor = await self.db.execute(
                f"SELECT COUNT(*) AS c FROM smart_messages WHERE {where}",
                params)
            row = await cursor.fetchone()
            out["candidates"] += int(row["c"]) if row else 0
        if dry_run:
            return out
        for chat_id, cutoff in chat_cutoffs.items():
            where, params = _where(chat_id, cutoff)
            while True:
                cursor = await self.db.execute(
                    f"SELECT id FROM smart_messages WHERE {where} "
                    f"ORDER BY id LIMIT ?", [*params, batch])
                ids = [row["id"] for row in await cursor.fetchall()]
                if not ids:
                    break
                placeholders = ",".join("?" for _ in ids)
                # FTS5 external-content: удаление rowid, отсутствующего в
                # индексе (рассинхрон ФС↔БД/legacy-строки), поднимает
                # DatabaseError — основной DELETE при этом обязан пройти
                # (поиск JOIN'ит smart_messages, stale-строки невидимы).
                try:
                    await self._delete_fts_rows(chat_id, ids)
                except aiosqlite.DatabaseError:
                    logger.warning(
                        "[database] import purge: FTS delete skipped "
                        "(out-of-sync index) | chat=%s | batch=%d",
                        chat_id, len(ids))
                cursor = await self.db.execute(
                    f"DELETE FROM smart_messages WHERE chat_id = ? "
                    f"AND id IN ({placeholders})", [int(chat_id), *ids])
                await self.db.commit()
                out["deleted"] += int(cursor.rowcount or 0)
                out["batches"] += 1
                if len(ids) < batch:
                    break
        return out

    async def count_smart_messages(self, chat_id: int | None = None) -> int:
        """F7/D4: число строк сырья (всего или по чату)."""
        sql = "SELECT COUNT(*) AS c FROM smart_messages"
        params: list = []
        if chat_id is not None:
            sql += " WHERE chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    async def count_overdue_facts(self, chat_id: int | None = None) -> int:
        """F7/D4: «просроченные» факты (expires_at < now, статус не
        терминальный). R17: только число.
        P0-квота: 'archived_fact' (вытеснено квотой без удаления) — тоже
        терминальный для счётчика: не live-знание, действий не требует."""
        sql = ("SELECT COUNT(*) AS c FROM graph_facts "
               "WHERE expires_at IS NOT NULL AND expires_at < ? "
               "AND status NOT IN ('expired', 'archived_belief', "
               "'archived_fact')")
        params: list = [int(time.time())]
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    async def count_unconfirmed_facts(self, chat_id: int | None = None) -> int:
        """F7/D4: неподтверждённые факты (`status='unconfirmed'`)."""
        sql = "SELECT COUNT(*) AS c FROM graph_facts WHERE status = 'unconfirmed'"
        params: list = []
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    @_serialized_write
    async def save_archive_fact(self, chat_id: int, fact: str, timestamp: int) -> int:
        """L3: save a compressed archive fact (+ FTS row). Returns the new fact id."""
        cursor = await self.db.execute(
            "INSERT INTO smart_archive_facts (chat_id, fact, timestamp) VALUES (?, ?, ?)",
            (chat_id, fact, timestamp),
        )
        fact_id = cursor.lastrowid
        await self.db.execute(
            "INSERT INTO smart_archive_facts_fts(rowid, fact) VALUES (?, ?)",
            (fact_id, fact),
        )
        await self.db.commit()
        return fact_id

    @_serialized_write
    async def delete_archive_facts_older_than(self, chat_id: int, cutoff_ts: int) -> int:
        """Delete archive facts (+ FTS rows) older than cutoff. Returns count deleted."""
        await self.db.execute(
            "DELETE FROM smart_archive_facts_fts WHERE rowid IN "
            "(SELECT id FROM smart_archive_facts WHERE chat_id = ? AND timestamp < ?)",
            (chat_id, cutoff_ts),
        )
        cursor = await self.db.execute(
            "DELETE FROM smart_archive_facts WHERE chat_id = ? AND timestamp < ?",
            (chat_id, cutoff_ts),
        )
        await self.db.commit()
        return cursor.rowcount

    async def search_messages_fts(self, chat_id: int, match_query: str, limit: int,
                                  *, since_ts: int = 0, until_ts: int = 0,
                                  author_ids=None, source_kind: str = "any",
                                  quote_forward: str = "include",
                                  max_id=None, after_id=None,
                                  order: str = "rank") -> list:
        """L2-RAG / фоллбек: FTS5 search over raw messages, ordered by rank.

        10.20 (БЛОК 2.8, ADR-1020-2): аддитивно отдаём `tg_message_id` —
        для ID-политики канонического рендера (`tg:` приоритетнее `msg:`).

        MCA-15 (T-4924, ADR-1028-12 D1): аддитивные keyword-only фильтры
        измерения (`since/until/author_ids/source_kind/quote_forward/max_id`)
        — в SQL ДО LIMIT; `after_id` включает bounded keyset-скан
        (ORDER BY m.id) для occurrences. Дефолты → прежнее поведение
        байт-в-байт.

        VMQ-MEM (дефект 3 измерения 2.58.179): аддитивный ``order``.
        ``order="rank"`` (дефолт) — прежний план: FTS5 стримит совпадения в
        порядке bm25, а фильтры `chat_id`/`timestamp` живут в content-таблице,
        поэтому строка `smart_messages` читается на КАЖДОЕ совпадение корпуса
        (план «SCAN smart_messages_fts → SEARCH m USING INTEGER PRIMARY KEY»).
        Стоимость такого плана — O(весь match-set), а не O(limit): на реальной
        копии архива (1 928 453 строки) замерено 12,59 млн VM-шагов ради 40
        строк выдачи — источник наблюдённого зависания год-окна на 2,07 млн
        сообщений (измерение 2.58.179 §6.1).
        ``order="time"`` включается ТОЛЬКО при заданном окне (`since_ts`/
        `until_ts`) и ведёт запрос от `idx_smart_messages_chat_ts`: диапазон
        окна + ОДИН проход doclist'ов FTS (rowid-множество материализуется
        один раз), сортировка по времени; строки контента нужны только для
        выдачи. Стоимость пропорциональна окну, а не корпусу (3,36 млн
        VM-шагов в том же замере); порядок — по времени, а не по
        релевантности, поэтому вызывающий обязан честно назвать sampling."""
        where, params = _message_measure_filters(
            since_ts=since_ts, until_ts=until_ts, author_ids=author_ids,
            source_kind=source_kind, quote_forward=quote_forward,
            max_id=max_id, after_id=after_id)
        if (order == "time" and after_id is None
                and (since_ts or until_ts)):
            # VMQ-MEM (дефект 3): bounded план, пропорциональный ОКНУ.
            # Внутренний SELECT — один проход doclist'ов FTS (rowid-множество,
            # материал читается один раз и кладётся в эфемерный индекс), а
            # внешний — диапазон `idx_smart_messages_chat_ts`; строки контента
            # читаются только для выдачи (`LIMIT`).
            cursor = await self.db.execute(
                "SELECT m.id, m.user_id, m.chat_id, m.text, m.reply_to_id, "
                "m.timestamp, m.media_type, m.author_name, m.is_forward, "
                "m.forward_source, m.tg_message_id "
                "FROM smart_messages m "
                "WHERE m.chat_id = ? AND m.id IN "
                "(SELECT rowid FROM smart_messages_fts "
                "WHERE smart_messages_fts MATCH ?)"
                + where +
                " ORDER BY m.timestamp DESC, m.id DESC LIMIT ?",
                tuple([chat_id, match_query] + params + [limit]),
            )
            return await cursor.fetchall()
        if order not in ("rank", "time"):
            logger.warning("[database] search_messages_fts: unknown order — "
                           "rank | order=%r", order)
        order_sql = ("m.id" if after_id is not None
                     else "smart_messages_fts.rank")
        cursor = await self.db.execute(
            "SELECT m.id, m.user_id, m.chat_id, m.text, m.reply_to_id, m.timestamp, "
            "m.media_type, m.author_name, m.is_forward, m.forward_source, "
            "m.tg_message_id "
            "FROM smart_messages_fts JOIN smart_messages m ON m.id = smart_messages_fts.rowid "
            "WHERE smart_messages_fts MATCH ? AND m.chat_id = ?"
            + where +
            f" ORDER BY {order_sql} LIMIT ?",
            tuple([match_query, chat_id] + params + [limit]),
        )
        return await cursor.fetchall()

    async def search_messages_fts_ranked_window(
            self, chat_id: int, match_query: str, limit: int,
            since_ts: int, until_ts: int, *, candidate_cap: int = 128
    ) -> list[dict]:
        """Bounded explicit-year message rank (VMQ-MEM RC2/D3).

        Сначала bounded time-index candidate cap (`m.id IN (SELECT rowid FROM
        smart_messages_fts MATCH ?)` + `ORDER BY m.timestamp DESC LIMIT cap`),
        затем FTS `rank` только для этих candidate rowid. Это не time-срез:
        финальный порядок — `rank`, но candidate pool честно ограничен
        `candidate_cap` (sampling); полный rank-скан года не выполняется.
        Возвращает dict-строки с `_fts_rank`; ошибки не бросает ([]).
        """
        try:
            cap = max(1, min(int(candidate_cap), 2000))
            cursor = await self.db.execute(
                "SELECT m.id, m.user_id, m.chat_id, m.text, m.reply_to_id, "
                "m.timestamp, m.media_type, m.author_name, m.is_forward, "
                "m.forward_source, m.tg_message_id "
                "FROM smart_messages m WHERE m.chat_id = ? "
                "AND m.timestamp >= ? AND m.timestamp <= ? "
                "AND m.id IN (SELECT rowid FROM smart_messages_fts "
                "WHERE smart_messages_fts MATCH ?) "
                "ORDER BY m.timestamp DESC, m.id DESC LIMIT ?",
                (int(chat_id), int(since_ts), int(until_ts),
                 match_query, cap))
            rows = [dict(row) for row in await cursor.fetchall()]
            if not rows:
                return []
            ids = [int(row["id"]) for row in rows]
            placeholders = ",".join("?" for _ in ids)
            cursor = await self.db.execute(
                "SELECT rowid, rank FROM smart_messages_fts "
                f"WHERE smart_messages_fts MATCH ? AND rowid IN ({placeholders})",
                (match_query, *ids))
            ranks = {int(row["rowid"]): float(row["rank"])
                     for row in await cursor.fetchall()}
            for row in rows:
                row["_fts_rank"] = ranks.get(int(row["id"]), 0.0)
            rows.sort(key=lambda row: (float(row["_fts_rank"]),
                                       int(row["id"])))
            return rows[:max(1, int(limit))]
        except Exception:
            logger.warning("[database] ranked message window failed — empty",
                           exc_info=True)
            return []

    async def search_messages_fts_count(self, chat_id: int, match_query: str,
                                        since_ts: int = 0, *,
                                        until_ts: int = 0, author_ids=None,
                                        source_kind: str = "any",
                                        quote_forward: str = "include",
                                        max_id=None) -> dict:
        """(count, first_seen, last_seen) по FTS-совпадениям smart_messages.
        since_ts>0 — окно по timestamp (в SQL, не пост-фильтр top-N).
        Bugfix-раунд 04.09.2026 (Часть 2, FR-19): точный счётчик для
        query_chat_memory (строки режутся top-40 по rank ДО фильтра окна —
        точное «N раз в окне» из выборки не извлекается).

        MCA-15 (T-4925, ADR-1028-12 D2): аддитивно `max_id` (watermark
        `{max_id,max_timestamp}` — число и примеры из одной версии) и
        `unknown_count` (совпавшие строки без канонического user_id);
        фильтры измерения — те же, что у examples (один источник)."""
        where, params = _message_measure_filters(
            since_ts=since_ts, until_ts=until_ts, author_ids=author_ids,
            source_kind=source_kind, quote_forward=quote_forward, max_id=max_id)
        sql = ("SELECT COUNT(*) AS cnt, MIN(m.timestamp) AS first_ts, "
               "MAX(m.timestamp) AS last_ts, MAX(m.id) AS max_id, "
               "SUM(CASE WHEN m.user_id IS NULL THEN 1 ELSE 0 END) AS unknown_cnt "
               "FROM smart_messages m "
               "WHERE m.chat_id = ? AND m.id IN "
               "(SELECT rowid FROM smart_messages_fts WHERE smart_messages_fts MATCH ?)"
               + where)
        cursor = await self.db.execute(sql, tuple([chat_id, match_query] + params))
        row = await cursor.fetchone()
        return {"count": int(row_get(row, "cnt", 0) or 0) if row else 0,
                "first_seen": row_get(row, "first_ts") if row else None,
                "last_seen": row_get(row, "last_ts") if row else None,
                "max_id": row_get(row, "max_id") if row else None,
                "unknown_count": (int(row_get(row, "unknown_cnt", 0) or 0)
                                  if row else 0)}

    async def search_messages_fts_count_by_author(self, chat_id: int,
                                                  match_query: str,
                                                  since_ts: int = 0,
                                                  until_ts: int = 0, *,
                                                  author_ids=None,
                                                  source_kind: str = "any",
                                                  quote_forward: str = "include",
                                                  max_id=None) -> dict:
        """10.20 (БЛОК 2.8, ADR-1020-2 п.2, R16): счётчик упоминаний
        FTS-совпадений smart_messages с РАЗБИВКОЙ ПО АВТОРАМ.

        Возвращает ``{"count", "first_seen", "last_seen", "max_id",
        "unknown_count", "by_author": [{"author_name", "user_id", "count"},
        ...]}`` — ``by_author`` отсортирован по убыванию count (имя резолвит
        вызывающий тем же R16-каскадом `tool_router._resolve_name`: здесь
        отдаём сырые author_name+user_id, чтобы каскад алиасов/ников работал —
        имя НЕ выдумываем).

        ``since_ts``/``until_ts`` (>0) — окно по timestamp В SQL (не
        пост-фильтр top-N, прецедент `search_messages_fts_count`).

        MCA-15 (T-4924/T-4925, ADR-1028-12 D1/D2): аддитивные фильтры
        измерения (author_ids/source_kind/quote_forward/max_id) — в SQL до
        LIMIT; канонический ключ — user_id, ``author_name`` — подпись.
        `unknown_count` — совпавшие строки без user_id (не сливаются).
        Дефолты → прежнее поведение байт-в-байт."""
        where, params = _message_measure_filters(
            since_ts=since_ts, until_ts=until_ts, author_ids=author_ids,
            source_kind=source_kind, quote_forward=quote_forward, max_id=max_id)
        sql = ("SELECT COUNT(*) AS cnt, MIN(m.timestamp) AS first_ts, "
               "MAX(m.timestamp) AS last_ts, MAX(m.id) AS max_id, "
               "SUM(CASE WHEN m.user_id IS NULL THEN 1 ELSE 0 END) AS unknown_cnt, "
               "COALESCE(m.author_name, '') AS author_name, "
               "m.user_id AS user_id "
               "FROM smart_messages m "
               "WHERE m.chat_id = ? AND m.id IN "
               "(SELECT rowid FROM smart_messages_fts "
               "WHERE smart_messages_fts MATCH ?)"
               + where +
               " GROUP BY COALESCE(m.author_name, ''), m.user_id")
        cursor = await self.db.execute(sql, tuple([chat_id, match_query] + params))
        rows = await cursor.fetchall()
        total = 0
        first_ts = None
        last_ts = None
        max_id = None
        unknown_count = 0
        by_author: list[dict] = []
        for row in rows:
            chunk = int(row_get(row, "cnt", 0) or 0)
            total += chunk
            first = row_get(row, "first_ts")
            last = row_get(row, "last_ts")
            row_max = row_get(row, "max_id")
            if first is not None and (first_ts is None or first < first_ts):
                first_ts = first
            if last is not None and (last_ts is None or last > last_ts):
                last_ts = last
            if row_max is not None and (max_id is None or row_max > max_id):
                max_id = row_max
            unknown_count += int(row_get(row, "unknown_cnt", 0) or 0)
            by_author.append({
                "author_name": row_get(row, "author_name", "") or "",
                "user_id": row_get(row, "user_id"),
                "count": chunk,
            })
        by_author.sort(key=lambda item: (-item["count"],
                                         str(item["author_name"])))
        return {"count": total, "first_seen": first_ts, "last_seen": last_ts,
                "max_id": max_id, "unknown_count": unknown_count,
                "by_author": by_author}

    # ── «Летописец» (раунд 10.20, БЛОК 1, ADR-1020-4, T-1888/T-1889/T-1891) ──

    async def get_lore_story(self, chat_id: int, topic_key: str) -> dict | None:
        """UPD-hit «Летописца» (T-1891): сохранённая история по
        ``(chat_id, normalize_text(topic))`` или None. Ошибки чтения —
        пустой результат (диалог не роняется, NFR-4).

        Provenance-колонки возвращаются вместе со строкой: вызывающий
        (компилятор) обязан не подавать помеченный self-echo как «Известную
        базу» (P0 corrective §3). Сама строка при этом НЕ удаляется."""
        try:
            cursor = await self.db.execute(
                "SELECT id, chat_id, topic_key, topic, story, last_ts, "
                "created_at, updated_at, origin, status, "
                "excluded_from_retrieval, provenance_note FROM lore_stories "
                "WHERE chat_id = ? AND topic_key = ?",
                (chat_id, str(topic_key or "")))
            row = await cursor.fetchone()
            return dict(row) if row else None
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("[database] get_lore_story failed — None | "
                           "chat=%s", chat_id, exc_info=True)
            return None

    async def list_lore_stories(self, chat_id: int, limit: int = 200) -> list:
        """MCA-07 (T-3845): bounded-список сохранённых историй «Летописца»
        чата (эпизоды-фасад; REUSE `lore_stories`, второй каталог запрещён).

        P0 corrective (§3): исключает помеченные self-echo строки тем же
        предикатом, что legacy-ветка фасада `mca_episodes`.
        Ошибка чтения → [] (деградация, не бросает)."""
        try:
            cursor = await self.db.execute(
                "SELECT id, chat_id, topic_key, topic, story, last_ts, "
                "created_at, updated_at FROM lore_stories WHERE chat_id = ? "
                "AND " + LORE_STORIES_RETRIEVAL_PREDICATE + " "
                "ORDER BY updated_at DESC LIMIT ?",
                (int(chat_id), max(1, int(limit))))
            return await cursor.fetchall()
        except Exception:
            logger.warning("[database] list_lore_stories failed — empty | "
                           "chat=%s", chat_id, exc_info=True)
            return []

    @_serialized_write
    async def upsert_lore_story(self, chat_id: int, topic_key: str, topic: str,
                                story: str, last_ts: int = 0) -> None:
        """Запись истории «Летописца» (T-1891): UPSERT по UNIQUE
        ``(chat_id, topic_key)``; ``last_ts`` — last_seen на момент компиляции
        (для дотягивания новых сообщений ``ts > last_ts``). Ошибки — WARNING
        (деградация без UPD, NFR-4), НЕ бросает.

        P0 corrective (§3): provenance описывает ХРАНИМЫЙ текст. Перезапись
        рассказа новой генерацией снимает прежнюю метку self-echo (текста,
        к которому она относилась, больше нет) — иначе исправленный рассказ
        остался бы навсегда невидимым для извлечения."""
        now = int(time.time())
        try:
            await self.db.execute(
                "INSERT INTO lore_stories "
                "(chat_id, topic_key, topic, story, last_ts, created_at, "
                "updated_at, origin, status, excluded_from_retrieval, "
                "provenance_note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, "
                "NULL) "
                "ON CONFLICT(chat_id, topic_key) DO UPDATE SET "
                "topic = excluded.topic, story = excluded.story, "
                "last_ts = excluded.last_ts, updated_at = excluded.updated_at, "
                "origin = excluded.origin, status = NULL, "
                "excluded_from_retrieval = 0, provenance_note = NULL",
                (chat_id, str(topic_key or ""), str(topic or ""),
                 str(story or ""), int(last_ts or 0), now, now,
                 "lore_compiler"))
            await self.db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("[database] upsert_lore_story failed | chat=%s",
                           chat_id, exc_info=True)

    async def lore_graph_slice(self, chat_id: int, topic: str, *,
                               depth: int = 2, max_nodes: int = 20,
                               max_edges: int = 120,
                               max_facts: int = 30) -> dict:
        """Шаг А «Летописца» (T-1888): структурный срез графа вокруг топика.

        Узел топика (``nodes.entity_name`` casefold-содержит токен темы) →
        связи 1..``depth`` уровня в ОБЕ стороны (``edges``: relation_type/
        weight/fact_id-provenance, ADR-1018-3 D1) → привязанные факты и
        Убеждения (``graph_facts`` по ``edge.fact_id``).

        Возврат ``{"nodes": [...], "edges": [...], "facts": [...]}`` (сырые
        строки). Детерминизм: узлы/рёбра — по id, факты — ASC по
        ``(rag_ts, id)``. Рендер ``format_context_item(kind="fact")`` — на
        сервисе. НЕ бросает: ошибка → пустой срез + WARNING.

        M2 (S10.20-8): поиск узла топика — детерминированный скан первых
        ``_LORE_NODE_SCAN_LIMIT`` (=2000) узлов чата по ``id``; узлы сверх
        лимита срезом не находятся (перф-защита на росте БД, осознанный кап)."""
        empty = {"nodes": [], "edges": [], "facts": []}
        seeds = sorted({tok for tok in _LORE_TOKEN_RE.findall(
            str(topic or "").casefold()) if len(tok) >= 3})
        if not seeds:
            return dict(empty)
        try:
            cap_depth = min(max(1, int(depth)), 2)
            cap_nodes = max(1, int(max_nodes))
            cap_edges = max(1, int(max_edges))
            cursor = await self.db.execute(
                "SELECT id, entity_name, entity_type FROM nodes "
                "WHERE chat_id = ? ORDER BY id LIMIT ?",
                (chat_id, _LORE_NODE_SCAN_LIMIT))
            nodes: dict[int, dict] = {}
            for row in (dict(r) for r in await cursor.fetchall()):
                name = str(row.get("entity_name") or "")
                if not any(seed in name.casefold() for seed in seeds):
                    continue
                nodes[int(row["id"])] = {
                    "id": int(row["id"]),
                    "entity_name": name,
                    "entity_type": str(row.get("entity_type") or ""),
                }
                if len(nodes) >= cap_nodes:
                    break
            if not nodes:
                return dict(empty)
            frontier = set(nodes)
            edge_keys: set[tuple] = set()
            edges: list[dict] = []
            for _ in range(cap_depth):
                if not frontier or len(edges) >= cap_edges:
                    break
                front = sorted(frontier)
                placeholders = ",".join("?" * len(front))
                cursor = await self.db.execute(
                    "SELECT e.source_id AS sid, e.target_id AS tid, "
                    "e.relation_type AS rel, e.weight AS weight, "
                    "e.fact_id AS fact_id, ns.entity_name AS sname, "
                    "nt.entity_name AS tname FROM edges e "
                    "JOIN nodes ns ON ns.id = e.source_id "
                    "JOIN nodes nt ON nt.id = e.target_id "
                    "WHERE e.chat_id = ? AND (e.source_id IN (" + placeholders
                    + ") OR e.target_id IN (" + placeholders + ")) "
                    "ORDER BY e.source_id, e.target_id, e.relation_type "
                    "LIMIT ?",
                    [chat_id] + front + front + [cap_edges])
                next_frontier: set[int] = set()
                for row in (dict(r) for r in await cursor.fetchall()):
                    sid = int(row["sid"])
                    tid = int(row["tid"])
                    key = (sid, tid, str(row["rel"] or ""))
                    if key in edge_keys:
                        continue
                    if len(edges) >= cap_edges:
                        break
                    edge_keys.add(key)
                    edges.append({
                        "source_id": sid, "target_id": tid,
                        "relation_type": key[2],
                        "source": str(row.get("sname") or ""),
                        "target": str(row.get("tname") or ""),
                        "weight": int(row.get("weight") or 0),
                        "fact_id": row.get("fact_id"),
                    })
                    for nid, nname in ((sid, row.get("sname")),
                                       (tid, row.get("tname"))):
                        if nid not in nodes:
                            nodes[nid] = {"id": nid,
                                          "entity_name": str(nname or ""),
                                          "entity_type": ""}
                            next_frontier.add(nid)
                frontier = next_frontier
            facts: list[dict] = []
            fact_ids = sorted({int(edge["fact_id"]) for edge in edges
                               if edge.get("fact_id")})
            if fact_ids:
                placeholders = ",".join("?" * len(fact_ids))
                # P0 corrective (§3, шаг 3 цепочки): self-echo НЕ входит в
                # «Факты графа памяти» нового рассказа. Источник множества —
                # существующий provenance (`BOT_ORIGINS`), второго списка нет.
                bot_origins = sorted(BOT_ORIGINS)
                origin_marks = ",".join("?" * len(bot_origins))
                cursor = await self.db.execute(
                    "SELECT id, fact, target_user, created_at, "
                    "message_timestamp, kind, origin, status, weight "
                    "FROM graph_facts WHERE chat_id = ? AND id IN ("
                    + placeholders + ") AND COALESCE(origin, '') NOT IN ("
                    + origin_marks + ") AND COALESCE(status, '') "
                    "!= 'tentative' ORDER BY id",
                    [chat_id] + fact_ids + bot_origins)
                facts = [_lore_fact_row(dict(r))
                         for r in await cursor.fetchall()]
            facts.sort(key=lambda f: (int(f.get("rag_ts") or 0),
                                      int(f.get("id") or 0)))
            return {"nodes": list(nodes.values()), "edges": edges,
                    "facts": facts[:max(1, int(max_facts))]}
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("[database] lore_graph_slice failed — empty | "
                           "chat=%s", chat_id, exc_info=True)
            return dict(empty)

    async def _dense_dialog_hits_asc(self, chat_id: int, match: str,
                                     since: int, scan_cap: int) -> list[int]:
        """Хронологический ASC-скан совпадений (легаси-путь и фолбэк
        stride-сэмпла; один источник запроса)."""
        sql = ("SELECT m.id, m.timestamp FROM smart_messages m "
               "WHERE m.chat_id = ? AND m.id IN "
               "(SELECT rowid FROM smart_messages_fts "
               "WHERE smart_messages_fts MATCH ?)")
        params: list = [chat_id, match]
        if since:
            sql += " AND m.timestamp > ?"
            params.append(since)
        sql += " ORDER BY m.timestamp ASC, m.id ASC LIMIT ?"
        params.append(scan_cap)
        cursor = await self.db.execute(sql, tuple(params))
        return [int(r["timestamp"] or 0) for r in await cursor.fetchall()]

    async def lore_dense_dialogs(self, chat_id: int, match_query: str, *,
                                 max_dialogs: int = 3,
                                 window_minutes: int = 30,
                                 since_ts: int = 0,
                                 max_scan: int = 300,
                                 max_window_rows: int = 60) -> dict:
        """Шаг Б «Летописца» (T-1889): хронология упоминаний топика.

        FTS-совпадения ``smart_messages`` → ``earliest``/``latest``/``total``
        (точный COUNT) → жадное бакетирование по ``window_minutes`` → топ-N
        бакетов по плотности совпадений (тай-брейк — раннее окно) → ПОЛНЫЙ
        текст окна **строго ASC** (``timestamp, id``).

        ``since_ts>0`` — UPD-режим: только новые сообщения ``ts > since_ts``.
        Возврат ``{"earliest", "latest", "total", "dialogs": [[row, ...], ...]}``
        (окна — ASC по началу). НЕ бросает: ошибка → пустая структура.

        P0-DELTA (дефект 3 аудита p0-delta-analysis): когда совпадений
        больше ``max_scan``, скан берёт СТРАЙД-СЭМПЛ по всему периоду
        (ROW_NUMBER % stride по точному ``total``), а не «первые max_scan
        ASC» — поздние периоды больше не выпадают из окон «Летописца» у
        темы с тысячами упоминаний. total <= max_scan → прежний полный ASC
        скан байт-в-байт; ошибка window-функции (SQLite < 3.25) → fail-open
        на прежний ASC-скан."""
        empty = {"earliest": None, "latest": None, "total": 0, "dialogs": []}
        match = str(match_query or "").strip()
        if not match:
            return dict(empty)
        try:
            since = int(since_ts or 0)
            sql_count = (
                "SELECT COUNT(*) AS cnt, MIN(m.timestamp) AS first_ts, "
                "MAX(m.timestamp) AS last_ts FROM smart_messages m "
                "WHERE m.chat_id = ? AND m.id IN "
                "(SELECT rowid FROM smart_messages_fts "
                "WHERE smart_messages_fts MATCH ?)")
            params: list = [chat_id, match]
            if since:
                sql_count += " AND m.timestamp > ?"
                params.append(since)
            cursor = await self.db.execute(sql_count, tuple(params))
            row = await cursor.fetchone()
            total = int(row["cnt"] or 0) if row else 0
            earliest = row["first_ts"] if row else None
            latest = row["last_ts"] if row else None
            if not total:
                return dict(empty)
            scan_cap = max(1, int(max_scan))
            stride = max(1, -(-total // scan_cap))
            if stride > 1:
                # Страйд-сэмпл по всему периоду (P0-DELTA дефект 3):
                # ~scan_cap совпадений, равномерно по хронологии.
                sql = (
                    "SELECT id, timestamp FROM ("
                    "SELECT m.id AS id, m.timestamp AS timestamp, "
                    "ROW_NUMBER() OVER (ORDER BY m.timestamp ASC, m.id ASC) "
                    "AS rn "
                    "FROM smart_messages m "
                    "WHERE m.chat_id = ? AND m.id IN "
                    "(SELECT rowid FROM smart_messages_fts "
                    "WHERE smart_messages_fts MATCH ?)")
                params = [chat_id, match]
                if since:
                    sql += " AND m.timestamp > ?"
                    params.append(since)
                sql += ") WHERE rn % ? = 0 " \
                       "ORDER BY timestamp ASC, id ASC LIMIT ?"
                params.extend([stride, scan_cap])
                try:
                    cursor = await self.db.execute(sql, tuple(params))
                    hits = [int(r["timestamp"] or 0)
                            for r in await cursor.fetchall()]
                except Exception:
                    # SQLite без window-функций → прежний ASC-скан (fail-open)
                    logger.warning("[database] lore_dense_dialogs stride "
                                   "sample failed — legacy ASC scan",
                                   exc_info=True)
                    hits = []
                if not hits:
                    hits = await self._dense_dialog_hits_asc(
                        chat_id, match, since, scan_cap)
            else:
                hits = await self._dense_dialog_hits_asc(
                    chat_id, match, since, scan_cap)
            if not hits:
                return {"earliest": earliest, "latest": latest, "total": total,
                        "dialogs": []}
            window = max(1, int(window_minutes)) * 60
            buckets: list[tuple[int, int, int]] = []
            start: int | None = None
            end = 0
            count = 0
            for ts in hits:
                if start is None:
                    start, end, count = ts, ts + window, 1
                elif ts <= end:
                    count += 1
                else:
                    buckets.append((start, end, count))
                    start, end, count = ts, ts + window, 1
            if start is not None:
                buckets.append((start, end, count))
            top = sorted(buckets, key=lambda b: (-b[2], b[0]))[
                :max(1, int(max_dialogs))]
            top.sort(key=lambda b: b[0])
            dialogs: list[list[dict]] = []
            for win_start, win_end, _cnt in top:
                cursor = await self.db.execute(
                    "SELECT id, user_id, author_name, text, timestamp, "
                    "media_type, is_forward, forward_source, tg_message_id "
                    "FROM smart_messages WHERE chat_id = ? AND timestamp >= ? "
                    "AND timestamp <= ? ORDER BY timestamp ASC, id ASC LIMIT ?",
                    (chat_id, win_start, win_end, max(1, int(max_window_rows))))
                dialogs.append([dict(r) for r in await cursor.fetchall()])
            return {"earliest": earliest, "latest": latest, "total": total,
                    "dialogs": dialogs}
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("[database] lore_dense_dialogs failed — empty | "
                           "chat=%s", chat_id, exc_info=True)
            return dict(empty)

    async def search_archive_fts(self, chat_id: int, match_query: str, limit: int) -> list[str]:
        """L3 фоллбек: FTS5 search over archive facts, ordered by rank."""
        cursor = await self.db.execute(
            "SELECT f.fact FROM smart_archive_facts_fts "
            "JOIN smart_archive_facts f ON f.id = smart_archive_facts_fts.rowid "
            "WHERE smart_archive_facts_fts MATCH ? AND f.chat_id = ? "
            "ORDER BY smart_archive_facts_fts.rank LIMIT ?",
            (match_query, chat_id, limit),
        )
        rows = await cursor.fetchall()
        return [row["fact"] for row in rows]

    async def get_smart_chat_ids(self) -> list[int]:
        """Distinct chat ids that have at least one saved message."""
        cursor = await self.db.execute("SELECT DISTINCT chat_id FROM smart_messages")
        rows = await cursor.fetchall()
        return [row["chat_id"] for row in rows]

    # ── GraphRAG: nodes/edges (Epic 26, Section 35.2) ───────

    async def get_nodes_by_ids(self, chat_id: int, node_ids) -> list:
        """MEMORY-06 (§4.4): bounded чтение узлов ПО ID для entity-канала.

        Возвращает ``[{id, entity_name, entity_type, canonical_node_id}]``:
        `canonical_node_id` — активный redirect C-1 (`mca_entity_canonical`)
        либо ``None`` (узел как есть). Только `id IN (...)` в chat scope плюс
        один bounded SELECT по канонической таблице: полного скана `nodes`
        нет, второго поиска не создаётся, ничего не пишется."""
        ids: list[int] = []
        for value in node_ids or ():
            try:
                node = int(value)
            except (TypeError, ValueError):
                continue
            if node and node not in ids:
                ids.append(node)
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        cursor = await self.db.execute(
            f"SELECT id, entity_name, entity_type FROM nodes "
            f"WHERE chat_id = ? AND id IN ({placeholders})",
            [chat_id, *ids])
        rows = [dict(row) for row in await cursor.fetchall()]
        if not rows:
            return []
        canonical: dict[int, int] = {}
        try:
            cursor = await self.db.execute(
                "SELECT member_node_id, canonical_node_id "
                "FROM mca_entity_canonical "
                f"WHERE chat_id = ? AND status = 'active' "
                f"AND member_node_id IN ({placeholders})",
                [chat_id, *ids])
            canonical = {int(row["member_node_id"]):
                         int(row["canonical_node_id"])
                         for row in await cursor.fetchall()}
        except Exception:
            canonical = {}      # таблица/миграция недоступна → узел как есть
        for row in rows:
            row["canonical_node_id"] = canonical.get(int(row["id"]))
        return rows

    async def upsert_node(self, chat_id: int, entity_name: str, entity_type: str,
                          origin: str = "chat_history", expires_at=None,
                          commit: bool = True) -> int:
        """INSERT OR IGNORE (ключ chat_id+entity_name): существующий узел сохраняет
        СВОЙ тип/origin (не перезаписывается); новые получают origin/expires_at.

        Раунд 10.24 (F1, ADR-1024-6 D3): `commit=False` — запись остаётся в
        текущей транзакции вызывающего (атомарная фаза B graph-extract);
        дефолт True сохраняет поведение всех прочих вызовов.

        B-MCA01-1 (D3): при `commit=True` — общий механизм
        (`write_transaction`, single-writer + retry); при `commit=False`
        транзакцией владеет ВЫЗЫВАЮЩИЙ (обязан держать `serialized()`/
        `write_transaction` — иначе открытая транзакция утекла бы на общую
        connection)."""
        async def _body(conn):
            await conn.execute(
                "INSERT OR IGNORE INTO nodes (chat_id, entity_name, "
                "entity_type, origin, expires_at) VALUES (?, ?, ?, ?, ?)",
                (chat_id, entity_name, entity_type, origin, expires_at),
            )
            cursor = await conn.execute(
                "SELECT id FROM nodes WHERE chat_id = ? AND entity_name = ?",
                (chat_id, entity_name),
            )
            row = await cursor.fetchone()
            return row["id"]

        if not commit:
            _require_write_owner(self, "upsert_node")
            return await _body(self.db)
        return await self.write_transaction(_body, op_name="upsert_node")

    @_serialized_write
    async def upsert_edge(
        self,
        source_id: int,
        target_id: int,
        relation_type: str,
        weight_increment: int = 1,
        origin: str = "chat_history",
        expires_at=None,
        fact_id: int | None = None,
        commit: bool = True,
    ) -> None:
        """Merge a graph edge; duplicate (source,target,relation) bumps weight (D70).

        chat_id is taken from the source node (both nodes always belong to the
        same chat by construction). One statement → atomic. Epic 46 (55.3):
        origin/expires_at записываются. Epic 60 (66.3, T-481): подтверждение
        связи — +инкремент с cap 5 (T-459 тема 5: «+1 cap 5»), last_updated =
        CURRENT_TIMESTAMP (сброс затухания).

        Раунд 10.18 (F3, ADR-1018-3 D1): `fact_id` — provenance ребра →
        `graph_facts.id` (скоринг Σ importance). Дефолт None сохраняет ВСЕ
        существующие вызовы (cron `_extract_and_save_graph` — осознанный NULL).
        При конфликте `fact_id = COALESCE(excluded.fact_id, edges.fact_id)`:
        новый точный факт перезаписывает NULL-legacy, но НЕ затирается NULL-ом.

        B3-5 (атомарность fact+edge): `commit=False` оставляет запись в текущей
        транзакции — вызывающий (`_memorize_facts_inner`) коммитит пару
        `insert_graph_fact`+`upsert_edge` ОДНИМ commit и откатывает при сбое
        второго шага. Дефолт True — поведение всех прочих вызовов неизменно.

        B-MCA01-1 (D3): при `commit=True` — `write_transaction`
        (single-writer); при `commit=False` транзакцией владеет ВЫЗЫВАЮЩИЙ."""
        async def _body(conn):
            cursor = await conn.execute(
                "INSERT INTO edges (chat_id, source_id, target_id, "
                "relation_type, weight, origin, expires_at, fact_id) "
                "SELECT chat_id, ?, ?, ?, ?, ?, ?, ? FROM nodes WHERE id = ? "
                "ON CONFLICT(source_id, target_id, relation_type) DO UPDATE SET "
                "weight = MIN(weight + excluded.weight, ?), "
                "last_updated = CURRENT_TIMESTAMP, "
                "fact_id = COALESCE(excluded.fact_id, edges.fact_id)",
                (source_id, target_id, relation_type, weight_increment, origin,
                 expires_at, fact_id, source_id, _EDGE_WEIGHT_CAP),
            )
            # S10.18-33: `INSERT … SELECT … FROM nodes WHERE id = ?` при
            # отсутствующем узле-источнике вставляет 0 строк — факт мог остаться
            # закоммиченным без ребра. Fail-open: WARNING (транзакцию не ломаем —
            # вызывающий сам коммитит/откатывает пару fact+edge, B3-5).
            if cursor.rowcount == 0:
                logger.warning(
                    "[database] upsert_edge: source node id=%s not found — edge "
                    "NOT written (fail-open) | target_id=%s | relation=%s",
                    source_id, target_id, relation_type)

        if not commit:
            _require_write_owner(self, "upsert_edge")
            return await _body(self.db)
        return await self.write_transaction(_body, op_name="upsert_edge")

    async def match_nodes(
        self, chat_id: int, user_names: list[str], topic_keywords: list[str]
    ) -> list[int]:
        """Node ids matched by exact user names or topic substring LIKE (35.5).
        Epic 50 (58.8): сущности origin='bot_direct_reply' в /summary-справки
        НЕ попадают (R26-3-фильтр от direct-диалогов)."""
        conditions = []
        params: list = []
        if user_names:
            placeholders = ",".join("?" for _ in user_names)
            conditions.append(f"(entity_type = 'user' AND entity_name IN ({placeholders}))")
            params.extend(user_names)
        if topic_keywords:
            like_clauses = " OR ".join("entity_name LIKE ?" for _ in topic_keywords)
            conditions.append(f"(entity_type = 'topic' AND ({like_clauses}))")
            params.extend(f"%{kw}%" for kw in topic_keywords)
        if not conditions:
            return []
        sql = ("SELECT id FROM nodes WHERE chat_id = ? AND origin != 'bot_direct_reply' AND ("
               + " OR ".join(conditions) + ")")
        cursor = await self.db.execute(sql, [chat_id, *params])
        rows = await cursor.fetchall()
        return [row["id"] for row in rows]

    async def get_top_edges(self, chat_id: int, entity_ids: list[int], limit: int) -> list:
        """Top edges incident to any of entity_ids, weight DESC (35.5).
        Epic 50 (58.8): фильтр origin='bot_direct_reply' (рёбра и оба конца)."""
        if not entity_ids:
            return []
        placeholders = ",".join("?" for _ in entity_ids)
        cursor = await self.db.execute(
            "SELECT e.id, e.chat_id, e.source_id, e.target_id, e.relation_type, "
            "e.weight, e.last_updated, "
            "s.entity_name AS source_name, s.entity_type AS source_type, "
            "t.entity_name AS target_name, t.entity_type AS target_type "
            "FROM edges e "
            "JOIN nodes s ON s.id = e.source_id "
            "JOIN nodes t ON t.id = e.target_id "
            f"WHERE e.chat_id = ? AND (e.source_id IN ({placeholders}) "
            f"OR e.target_id IN ({placeholders})) "
            "AND e.origin != 'bot_direct_reply' "
            "AND s.origin != 'bot_direct_reply' AND t.origin != 'bot_direct_reply' "
            "ORDER BY e.weight DESC, e.last_updated DESC, e.id DESC "
            "LIMIT ?",
            [chat_id, *entity_ids, *entity_ids, limit],
        )
        return await cursor.fetchall()

    async def get_top_edges_all(self, chat_id: int, limit: int) -> list:
        """Chat-wide top edges, weight DESC (cold-graph fallback, 35.5).
        Epic 50 (58.8): фильтр origin='bot_direct_reply' (рёбра и оба конца)."""
        cursor = await self.db.execute(
            "SELECT e.id, e.chat_id, e.source_id, e.target_id, e.relation_type, "
            "e.weight, e.last_updated, "
            "s.entity_name AS source_name, s.entity_type AS source_type, "
            "t.entity_name AS target_name, t.entity_type AS target_type "
            "FROM edges e "
            "JOIN nodes s ON s.id = e.source_id "
            "JOIN nodes t ON t.id = e.target_id "
            "WHERE e.chat_id = ? "
            "AND e.origin != 'bot_direct_reply' "
            "AND s.origin != 'bot_direct_reply' AND t.origin != 'bot_direct_reply' "
            "ORDER BY e.weight DESC, e.last_updated DESC, e.id DESC "
            "LIMIT ?",
            (chat_id, limit),
        )
        return await cursor.fetchall()

    # ── GraphRAG v2 (Epic 46, Section 55.3): graph_facts ─────────

    async def insert_graph_fact(self, chat_id, fact, origin, expires_at,
                                target_user=None, status="confirmed",
                                supersedes=None, weight=None,
                                message_timestamp: int | None = None,
                                or_ignore: bool = False,
                                importance: int | None = None,
                                source_ids: str | None = None,
                                kind: str | None = None,
                                belief_meta: str | None = None,
                                subject: str | None = None,
                                object: str | None = None,
                                commit: bool = True,
                                tg_message_id: int | None = None,
                                forward_from: str = "",
                                subject_ref_id: int | None = None,
                                attribution_method: str | None = None,
                                assertion_kind: str | None = None,
                                speaker_author_id: int | None = None,
                                extractor_version: str | None = None,
                                provenance_channel: str | None = None,
                                dossier_generation_id: str | None = None
                                ) -> int:
        """Факт-строка (+FTS-индекс). Возвращает id. Epic 50 (58.8, D205):
        target_user — имя обращающегося (origin='bot_direct_reply'); created_at
        ставится автоматически (int(time.time())). Epic 60 (64.1/64.2):
        status ('confirmed' default | 'unconfirmed' — зона 0.85–0.95) и
        supersedes (id инвалидированного предшественника). Epic 60 (66.1/66.3,
        T-479/T-481): weight 0..1 (None → 0.5; вне [0,1] — кламп + WARNING),
        last_confirmed_at = created_at (факт рождается подтверждённым).
        Фаза 2 (T-758, spec 3.4): message_timestamp — дата сообщения-источника
        (Graph-воркер истории; origin='history_import'); None для live-вызовов
        (поведение не меняется; рендер COALESCE использует created_at).
        Фаза 2 (T-763, Graph-воркер): or_ignore=True → INSERT OR IGNORE:
        дубль по частичному UNIQUE-индексу idx_graph_facts_history_import
        (chat_id, fact, message_timestamp, origin='history_import') молча
        пропускается → возврат 0 и БЕЗ FTS-строки (FTS5 external content не
        знает о дублях rowid — edge 5 spec; идемпотентность повторных
        прогонов/переноса дельты FR-10). Live-путь (or_ignore=False) —
        ровно прежний INSERT (дубль → IntegrityError, как и раньше).
        Раунд 9 (T-822/T-823, spec §3.3.1/§3.3.2): + колонки v8.
        importance=None → правило rule_importance (никогда не 0 на записи,
        Q8); явный importance — clamp 1..10. kind: None → 'fact'
        ('belief' — только DreamWorker). source_ids — JSON-массив id
        фактов-источников, belief_meta — JSON-метаданные (только beliefs).
        B3-5 (атомарность fact+edge): `commit=False` оставляет строку факта и
        FTS-строку в текущей транзакции — вызывающий (`_memorize_facts_inner`)
        коммитит пару с `upsert_edge(..., commit=False)` ОДНИМ commit.
        Дефолт True — поведение всех прочих вызовов неизменно.
        F5 (T-1744, ADR-1018-5 D2): аддитивные `subject`/`object` — для
        программного хард-лимита importance мета-фактов (стоп-лист
        `METAFACT_PENALTY_STOPLIST` → imp=min(imp,1)); None → прежнее
        поведение (дефолты).
        Раунд 10.20 (БЛОК 7.3b, ADR-1020-1 ред. 3, T-1924): аддитивные
        `tg_message_id`/`forward_from` — provenance факта (ID-политика `tg:`
        и сегмент «Переслано:» в канонической строке). None/'' → прежнее
        поведение (R16: не выдумываем). Существующие вызовы НЕ меняются.
        mca-04b (ADR-1027-9 D8): аддитивный `dossier_generation_id` — тег
        поколения при активации staging (NULL = legacy/честный unknown);
        существующие вызовы НЕ меняются."""
        w = 0.5 if weight is None else float(weight)
        if not 0.0 <= w <= 1.0:
            logger.warning("graph fact weight %s outside [0,1] — clamped (66.1)", w)
            w = min(1.0, max(0.0, w))
        imp = (rule_importance(origin, str(fact or "")) if importance is None
               else max(1, min(10, int(importance))))
        # F5 (T-1744, ADR-1018-5 D2/D3): программный хард-лимит мета-фактов.
        # Если нормализованный subject ИЛИ object строго равен слову
        # METAFACT_PENALTY_STOPLIST («видеосообщение/голосовое/фото/кружочек/
        # ссылка/стикер») → importance = min(imp, 1), независимо от
        # rule_importance()/LLM. Мета-факты СОХРАНЯЮТСЯ (не удаляются), но не
        # проходят гейты Сна и не доминируют в RAG. subject/object=None (крон,
        # direct-reply) → срез не применяется (осознанное ограничение, D2).
        if is_metafact_stopword(subject) or is_metafact_stopword(object):
            imp = min(imp, METAFACT_PENALTY_IMPORTANCE)
        k = "belief" if kind == "belief" else "fact"
        now = int(time.time())
        insert_sql = (
            "INSERT OR IGNORE INTO graph_facts "
            if or_ignore else
            "INSERT INTO graph_facts ")
        _insert_args = (chat_id, fact, origin, expires_at, now, target_user,
                        status, supersedes, w, now, message_timestamp, imp, k,
                        source_ids, belief_meta, tg_message_id,
                        str(forward_from or ""),
                        subject_ref_id, attribution_method, assertion_kind,
                        speaker_author_id, extractor_version,
                        provenance_channel, dossier_generation_id)

        async def _body(conn):
            cursor = await conn.execute(
                insert_sql +
                "(chat_id, fact, origin, expires_at, created_at, "
                "target_user, status, supersedes, weight, last_confirmed_at, "
                "message_timestamp, importance, kind, source_ids, belief_meta, "
                "tg_message_id, forward_from, subject_ref_id, "
                "attribution_method, assertion_kind, speaker_author_id, "
                "extractor_version, provenance_channel, "
                "dossier_generation_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "?, ?, ?, ?, ?, ?, ?)",
                _insert_args)
            if cursor.rowcount == 0:
                # дубль (INSERT OR IGNORE) — FTS-строку НЕ пишем (edge 5),
                # коммитить нечего
                return 0
            fid = cursor.lastrowid
            await conn.execute(
                "INSERT INTO graph_facts_fts(rowid, fact) VALUES (?, ?)",
                (fid, fact))
            return fid

        if not commit:
            # B3-5 (атомарность fact+edge): вызывающий коммитит пару сам —
            # обёртку write_transaction НЕ применяем (её commit сломал бы пару).
            return await _body(self.db)
        # F0.5: сериализация + bounded retry (одна логическая транзакция).
        return await self.write_transaction(
            _body, op_name="insert_graph_fact", chat_id=chat_id)

    # ── Раунд 9 (AGI Memory, spec §3.4, T-824/T-825): «сон» (DreamWorker) ──
    # Watermark/аудит-таблицы — dream_state/memory_dream_log (CREATE IF NOT
    # EXISTS в _SCHEMA_SQL). Короткие транзакции, одно соединение WAL.
    # Всё состояние per chat_id (NFR-3); глобальные суточные бюджеты —
    # агрегатами по memory_dream_log за local-сутки (§3.4.4).

    async def get_dream_state(self, chat_id: int) -> dict | None:
        """Watermark-строка чата (dream_state) или None (тик ещё не был)."""
        cursor = await self.db.execute(
            "SELECT chat_id, last_run_at, last_processed_fact_id "
            "FROM dream_state WHERE chat_id = ?", (chat_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

    @_serialized_write
    async def set_dream_state(self, chat_id: int, *, last_run_at: int,
                              last_processed_fact_id: int) -> None:
        """UPSERT watermark «сна» чата (конец успешного тик-батча, §3.4.2)."""
        await self.db.execute(
            "INSERT INTO dream_state (chat_id, last_run_at, last_processed_fact_id) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET "
            "last_run_at = excluded.last_run_at, "
            "last_processed_fact_id = excluded.last_processed_fact_id",
            (chat_id, int(last_run_at), int(last_processed_fact_id)))
        await self.db.commit()

    async def get_dream_candidate_chats(self, now_ts: int, *, origins,
                                        initial_window_hours: int,
                                        min_new_facts: int,
                                        max_chats: int | None,
                                        quiet_after_ts: int | None = None
                                        ) -> list[dict]:
        """Чаты-кандидаты тика (Q9/§3.4.2): новые confirmed kind='fact'
        (id > watermark для чатов со строкой dream_state; created_at в окне
        прогрева — для чатов БЕЗ строки), новых ≥ min_new_facts; сортировка
        по числу новых DESC, лимит max_chats (None — без лимита: effective
        budgets OFF не ограничивает число обрабатываемых чатов).
        quiet_after_ts — «не пик»: чат с сообщениями в окне тишины
        исключается (smart_messages)."""
        in_origins = ",".join("?" * len(origins))
        sql = (
            "SELECT f.chat_id AS chat_id, COUNT(*) AS new_count, "
            "MAX(f.id) AS max_fact_id FROM graph_facts f "
            "LEFT JOIN dream_state ds ON ds.chat_id = f.chat_id "
            "WHERE f.status = 'confirmed' AND f.kind = 'fact' "
            f"AND f.origin IN ({in_origins}) "
            "AND (f.expires_at IS NULL OR f.expires_at > ?) "
            "AND ((ds.chat_id IS NOT NULL "
            "AND f.id > ds.last_processed_fact_id) "
            "OR (ds.chat_id IS NULL AND f.created_at >= ?)) "
        )
        params: list = [*origins, now_ts,
                        now_ts - int(initial_window_hours) * 3600]
        if quiet_after_ts is not None:
            sql += ("AND NOT EXISTS (SELECT 1 FROM smart_messages s "
                    "WHERE s.chat_id = f.chat_id AND s.timestamp >= ?) ")
            params.append(int(quiet_after_ts))
        sql += ("GROUP BY f.chat_id HAVING COUNT(*) >= ? "
                "ORDER BY new_count DESC, f.chat_id ASC ")
        params.append(int(min_new_facts))
        if max_chats is not None:
            sql += "LIMIT ?"
            params.append(int(max_chats))
        cursor = await self.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]

    async def get_dream_candidates(self, chat_id: int, now_ts: int, *,
                                   origins, since_id: int = 0,
                                   since_ts: int | None = None,
                                   limit: int | None = 1000,
                                   statuses: tuple[str, ...] = ("confirmed",)
                                   ) -> list:
        """Кандидаты чата: kind='fact' живые в списке origins и ``statuses``
        (default только ``confirmed`` — паритет прежнего контракта), id ASC.
        since_id>0 → новые после watermark (id > since_id); иначе —
        created_at >= since_ts (окно прогрева первого «сна», §3.4.2).
        Лимит строк — потолок одного тик-батча чата (хвост доберёт
        следующий тик: watermark двигается до MAX обработанного).

        ``statuses`` нужен адресным читателям (persona traits: self-факты
        ``bot_self_reply`` пишутся ``tentative`` по SPEECH-P0-A2 и не должны
        исчезать из развития личности из-за фильтра ``confirmed``)."""
        in_origins = ",".join("?" * len(origins))
        in_statuses = ",".join("?" * len(statuses))
        sql = (
            "SELECT id, fact, origin, created_at, message_timestamp, "
            "importance, weight FROM graph_facts "
            "WHERE chat_id = ? AND kind = 'fact' "
            f"AND status IN ({in_statuses}) "
            f"AND origin IN ({in_origins}) "
            "AND (expires_at IS NULL OR expires_at > ?) "
        )
        params: list = [chat_id, *statuses, *origins, now_ts]
        if since_id and int(since_id) > 0:
            sql += "AND id > ? "
            params.append(int(since_id))
        else:
            sql += "AND created_at >= ? "
            params.append(int(since_ts or 0))
        sql += "ORDER BY id ASC "
        if limit is not None:
            sql += "LIMIT ?"
            params.append(int(limit))
        cursor = await self.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]

    async def get_self_reply_facts(self, chat_id: int, now_ts: int, *,
                                   since_id: int = 0,
                                   since_ts: int | None = None,
                                   limit: int = 50) -> list:
        """Self-факты бота (origin='bot_self_reply') для развития личности.

        Собственные ответы бота пишутся ``status='tentative'`` (SPEECH-P0-A2:
        не подтверждённое знание о мире), поэтому для traits-контура читаются
        и confirmed, и tentative живые факты чата; остальные read-path'ы
        продолжают видеть только confirmed через ``get_dream_candidates``."""
        return await self.get_dream_candidates(
            chat_id, now_ts, origins=("bot_self_reply",),
            since_id=since_id, since_ts=since_ts, limit=limit,
            statuses=("confirmed", "tentative"))

    # ── Раунд 9 (фикс-раунд, spec §3.2.1 п.4/major-2): имена из графа ─────
    # Источник ИМЁН для FTS dig_into_lore: BFS по nodes/edges (имена людей/
    # тем из графа знаний) + фолбэк target_user фактов. Best-effort:
    # методы НЕ бросают (пусто при ошибке/пустом графе).

    async def dig_graph_related_names(self, chat_id: int, seed_terms,
                                      *, max_depth: int = 2,
                                      cap: int = 40) -> list[str]:
        """BFS по рёбрам графа от узлов, чьи entity_name (casefold) содержат
        токен из seed_terms (len >= 4): возвращает имена узлов уровней 0..N
        (N = max_depth, hop = одно ребро), до cap имён. Пусто — узлы/рёбра
        не найдены. НЕ бросает (любая ошибка → [])."""
        seeds = sorted({str(t).casefold().strip()
                        for t in (seed_terms or [])
                        if len(str(t).strip()) >= 4})
        if not seeds or int(max_depth) < 1:
            return []
        try:
            like = " OR ".join("entity_name LIKE ?" for _ in seeds)
            cursor = await self.db.execute(
                "SELECT id, entity_name FROM nodes WHERE chat_id = ? AND "
                f"({like}) LIMIT ?",
                [chat_id] + [f"%{s}%" for s in seeds] + [int(cap)])
            start_rows = [dict(row) for row in await cursor.fetchall()]
            if not start_rows:
                return []
            names: list[str] = []
            seen_ids: set[int] = set()
            for row in start_rows:
                name = str(row.get("entity_name") or "").strip()
                if name and name not in names:
                    names.append(name)
                seen_ids.add(int(row["id"]))
            layer_ids = {int(r["id"]) for r in start_rows}
            for _ in range(min(int(max_depth), 5)):
                if not layer_ids:
                    break
                if len(names) >= int(cap):
                    break
                placeholders = ",".join("?" * len(layer_ids))
                cursor = await self.db.execute(
                    "SELECT e.target_id AS nid, n.entity_name AS ename "
                    "FROM edges e JOIN nodes n ON n.id = e.target_id "
                    "WHERE e.chat_id = ? AND e.source_id IN (" +
                    placeholders + ") AND n.entity_name IS NOT NULL "
                    "AND n.entity_name != '' LIMIT ?",
                    [chat_id] + sorted(layer_ids) + [int(cap)])
                rows = await cursor.fetchall()
                next_ids: set[int] = set()
                for row in rows:
                    nid = int(row["nid"])
                    if nid in seen_ids:
                        continue
                    seen_ids.add(nid)
                    next_ids.add(nid)
                    name = str(row["ename"] or "").strip()
                    if name and name not in names:
                        names.append(name)
                    if len(names) >= int(cap):
                        break
                layer_ids = next_ids
            return names
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning(
                "[database] dig_graph_related_names failed — empty | "
                "chat=%s", chat_id, exc_info=True)
            return []

    async def dig_fallback_target_names(self, chat_id: int, seed_terms,
                                        cap: int = 300) -> list[str]:
        """Фолбэк spec п.4: DISTINCT target_user фактов чата (confirmed,
        непустые), чьи имена (casefold) содержат токен из seed_terms.
        Best-effort — ошибка/пусто → []."""
        seeds = {str(t).casefold().strip()
                 for t in (seed_terms or []) if str(t).strip()}
        if not seeds:
            return []
        try:
            cursor = await self.db.execute(
                "SELECT DISTINCT target_user FROM graph_facts "
                "WHERE chat_id = ? AND status = 'confirmed' "
                "AND target_user IS NOT NULL AND length(target_user) > 1 "
                "LIMIT ?", (chat_id, int(cap)))
            rows = await cursor.fetchall()
            out: list[str] = []
            for row in rows:
                name = str(row["target_user"] or "").strip()
                low = name.casefold()
                if any(s in low for s in seeds) and name not in out:
                    out.append(name)
            return out
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning(
                "[database] dig_fallback_target_names failed — empty | "
                "chat=%s", chat_id, exc_info=True)
            return []

    async def get_chat_protected_texts(self, chat_id: int) -> list[str]:
        """Тексты protected_facts чата (chat-level user_name NULL + per-user) —
        гейт protected-семантики кандидатов «сна» (§3.4.3; до 500 текстов)."""
        cursor = await self.db.execute(
            "SELECT fact FROM protected_facts WHERE chat_id = ?", (chat_id,))
        return [str(row["fact"] or "") for row in await cursor.fetchall()]

    @_serialized_write
    async def log_dream_event(self, chat_id: int, run_at: int, *, kind: str,
                              cluster_id: int | None = None,
                              source_ids: str | None = None,
                              belief_id: int | None = None,
                              tokens: int = 0,
                              status: str | None = None) -> int:
        """Строка аудита memory_dream_log (D-13/§3.4.6). kind: 'run' на
        тик-чат; 'distilled'/'skipped'/'error' на попытку дистилляции."""
        cursor = await self.db.execute(
            "INSERT INTO memory_dream_log "
            "(chat_id, run_at, kind, cluster_id, source_ids, belief_id, "
            "tokens, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (chat_id, int(run_at), kind, cluster_id, source_ids, belief_id,
             int(tokens or 0), status))
        await self.db.commit()
        return cursor.lastrowid

    async def count_dream_log(self, since_ts: int, *, kind: str,
                              chat_id: int | None = None) -> int:
        """Счётчик строк лога за local-сутки (суточный бюджет §3.4.4:
        дистилляции считаются по kind='distilled').

        F7/S10.18-1: `chat_id` — per-chat учёт расхода (None — глобально, как
        раньше). Схема `memory_dream_log` уже содержит `chat_id` — DDL не
        нужен; глобальное событие decay пишется с `chat_id=0` и в per-chat
        бюджет дистилляций не попадает (другой kind)."""
        sql = ("SELECT COUNT(*) AS c FROM memory_dream_log "
               "WHERE kind = ? AND run_at >= ?")
        params: list = [kind, int(since_ts)]
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    async def sum_dream_log_tokens(self, since_ts: int,
                                   kind: str | None = None,
                                   *, chat_id: int | None = None) -> int:
        """Оценка токенов за local-сутки (денежный бюджет §3.4.4): сумма
        memory_dream_log.tokens (max(1, len/4) промпта+ответа). F3/T-1438:
        опциональный `kind` — суточный токен-кап глубокого сна считается
        только по строкам kind='deep_run' (без смешения с обычным сном).

        F7/S10.18-1: `chat_id` — per-chat сумма токенов (None — глобально)."""
        sql = ("SELECT COALESCE(SUM(tokens), 0) AS s FROM memory_dream_log "
               "WHERE run_at >= ?")
        params: list = [int(since_ts)]
        if kind:
            sql += " AND kind = ?"
            params.append(str(kind))
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["s"]) if row else 0

    async def list_beliefs_for_supersede(self, chat_id: int,
                                         limit: int = 20) -> list:
        """Живые beliefs чата для supersede-поиска (§3.4.6/D-6): kind='belief',
        confirmed, supersedes IS NULL; свежие первыми (created_at DESC)."""
        cursor = await self.db.execute(
            "SELECT id, fact FROM graph_facts "
            "WHERE chat_id = ? AND kind = 'belief' AND status = 'confirmed' "
            "AND supersedes IS NULL "
            "ORDER BY created_at DESC, id DESC LIMIT ?", (chat_id, limit))
        return await cursor.fetchall()

    @_serialized_write
    async def mark_belief_superseded(self, old_id: int, new_id: int) -> None:
        """Новый belief заменил старый того же чата/темы (D-6): старый
        остаётся (status не меняется — RAG ранжит), supersedes фиксирует
        замену (spec §3.4.6)."""
        await self.db.execute(
            "UPDATE graph_facts SET supersedes = ? WHERE id = ?",
            (int(new_id), int(old_id)))
        await self.db.commit()

    # ── F2 (cognition-belief-decay, spec §2/§4): decay + resurrection ───────
    # Модель: archived_belief — значение существующей колонки status (CHECK
    # отсутствует), БЕЗ DDL; base_weight/archived_at/decay_months/
    # last_reinforced_fact_id/resurrected_at/resurrections — JSON belief_meta.

    _BELIEF_COLS = ("id, chat_id, fact, origin, status, weight, "
                    "last_confirmed_at, message_timestamp, created_at, "
                    "target_user, belief_meta")

    @staticmethod
    def _parse_belief_meta(raw) -> dict:
        """belief_meta (JSON-строка/None) → dict (битое → {}, fail-open).

        S10.13-13: делегирует единому `parse_belief_meta` (модульный хелпер),
        сохранён как тонкая обёртка для обратной совместимости вызовов."""
        return parse_belief_meta(raw)

    async def list_confirmed_beliefs(self, chat_id: int | None = None,
                                     limit: int = 1000) -> list[dict]:
        """Активные beliefs (kind='belief', status='confirmed') — кандидаты
        декай-шага (F2/T-1425). chat_id None → все чаты.

        S10.13-3: F3-парадигмы (marker `belief_meta.type='paradigm'`) исключены
        из отбора — «вечный» исторический слой не охлаждается общей формулой
        (spec F3 §2). Обычные beliefs тоже пишутся `origin='derived_belief'`,
        поэтому различаем только по JSON-маркеру (не по origin)."""
        marker = '%"type":"paradigm"%'
        marker_spaced = '%"type": "paradigm"%'
        sql = (f"SELECT {self._BELIEF_COLS} FROM graph_facts "
               "WHERE kind = 'belief' AND status = 'confirmed' "
               "AND (belief_meta IS NULL OR (belief_meta NOT LIKE ? "
               "AND belief_meta NOT LIKE ?)) ")
        params: list = [marker, marker_spaced]
        if chat_id is not None:
            sql += "AND chat_id = ? "
            params.append(int(chat_id))
        sql += "ORDER BY id ASC LIMIT ?"
        params.append(int(limit))
        cursor = await self.db.execute(sql, params)
        return [dict(r) for r in await cursor.fetchall()]

    async def list_archived_beliefs(self, chat_id: int | None = None,
                                    limit: int = 200) -> list[dict]:
        """Архивные beliefs (status='archived_belief') чата/всех — источник
        резонанса/реаниматора/граф-активации (F2/T-1427…T-1429)."""
        sql = (f"SELECT {self._BELIEF_COLS} FROM graph_facts "
               "WHERE kind = 'belief' AND status = 'archived_belief' ")
        params: list = []
        if chat_id is not None:
            sql += "AND chat_id = ? "
            params.append(int(chat_id))
        sql += "ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        cursor = await self.db.execute(sql, params)
        return [dict(r) for r in await cursor.fetchall()]

    async def list_new_confirmed_facts(self, chat_id: int, since_id: int,
                                       now_ts: int | None = None,
                                       limit: int = 500) -> list[dict]:
        """Новые сырые факты чата (kind='fact', status='confirmed', живые,
        id > since_id) — кандидаты «подкрепления» belief (F2/T-1425, §2):
        фильтр по якорному токену делает вызывающий в Python.
        Раунд 10.14 (F1, ADR-1014-2 D6): self-факты исключены по origin."""
        now = int(now_ts if now_ts is not None else time.time())
        cursor = await self.db.execute(
            "SELECT id, fact FROM graph_facts "
            "WHERE chat_id = ? AND kind = 'fact' AND status = 'confirmed' "
            "AND origin != 'bot_self_reply' "
            "AND id > ? AND (expires_at IS NULL OR expires_at > ?) "
            "ORDER BY id ASC LIMIT ?",
            (int(chat_id), int(since_id), now, int(limit)))
        return [dict(r) for r in await cursor.fetchall()]

    @_serialized_write
    async def set_belief_status(self, belief_id: int, status: str, *,
                                weight: float | None = None,
                                last_confirmed_at: int | None = None,
                                belief_meta_patch: dict | None = None) -> bool:
        """Обновление статуса belief + опционально веса/даты/патча
        belief_meta (merge с текущим JSON). True — строка обновлена.
        Единая точка декай-архива/восстановления (F2, БЕЗ DDL)."""
        sets = ["status = ?"]
        params: list = [str(status)]
        if weight is not None:
            sets.append("weight = ?")
            params.append(max(0.0, min(1.0, float(weight))))
        if last_confirmed_at is not None:
            sets.append("last_confirmed_at = ?")
            params.append(int(last_confirmed_at))
        if belief_meta_patch:
            cursor = await self.db.execute(
                "SELECT belief_meta FROM graph_facts WHERE id = ? AND "
                "kind = 'belief'", (int(belief_id),))
            row = await cursor.fetchone()
            if row is None:
                return False
            meta = self._parse_belief_meta(row["belief_meta"])
            meta.update(belief_meta_patch)
            sets.append("belief_meta = ?")
            params.append(json.dumps(meta, ensure_ascii=False))
        params.append(int(belief_id))
        cursor = await self.db.execute(
            f"UPDATE graph_facts SET {', '.join(sets)} "
            "WHERE id = ? AND kind = 'belief'", params)
        await self.db.commit()
        return bool(cursor.rowcount)

    async def reinforce_belief(self, belief_id: int, weight: float,
                               now_ts: int, last_fact_id: int) -> bool:
        """Подкрепление belief новым сырым фактом (F2/T-1425, §2):
        last_confirmed_at=now, weight=base, belief_meta.last_reinforced_fact_id
        = max(id фактов)."""
        return await self.set_belief_status(
            belief_id, "confirmed", weight=weight, last_confirmed_at=now_ts,
            belief_meta_patch={"last_reinforced_fact_id": int(last_fact_id)})

    async def resurrect_belief(self, belief_id: int, weight: float,
                               now_ts: int) -> bool:
        """Воскрешение архивного belief (F2/T-1427/T-1428, §4.2/§4.3):
        status='confirmed', weight=base, last_confirmed_at=now,
        belief_meta.resurrected_at=now + resurrections+=1 (счётчик телеметрии).
        Дату события архива (archived_at) сохраняем — история."""
        cursor = await self.db.execute(
            "SELECT belief_meta FROM graph_facts WHERE id = ? AND "
            "kind = 'belief'", (int(belief_id),))
        row = await cursor.fetchone()
        if row is None:
            return False
        meta = self._parse_belief_meta(row["belief_meta"])
        meta["resurrected_at"] = int(now_ts)
        meta["resurrections"] = int(meta.get("resurrections") or 0) + 1
        return await self.set_belief_status(
            belief_id, "confirmed", weight=weight, last_confirmed_at=now_ts,
            belief_meta_patch=meta)

    async def count_beliefs_by_status(self) -> dict:
        """Счётчики beliefs по статусу (телеметрия F2/T-1430): все kind=
        'belief' (включая legacy unconfirmed), КРОМЕ F3-парадигм — у них
        отдельная телеметрия (`count_paradigms`), иначе «активные убеждения»
        завышены (S10.13-3/-6)."""
        cursor = await self.db.execute(
            "SELECT status, COUNT(*) AS c FROM graph_facts "
            "WHERE kind = 'belief' "
            "AND (belief_meta IS NULL OR (belief_meta NOT LIKE ? "
            "AND belief_meta NOT LIKE ?)) GROUP BY status",
            ('%"type":"paradigm"%', '%"type": "paradigm"%'))
        return {str(r["status"] or ""): int(r["c"])
                for r in await cursor.fetchall()}

    async def last_decay_run(self) -> int | None:
        """run_at последнего прогона декай-шага (kind='decay_run') или None
        — интервальный гейт раз в BELIEF_DECAY_INTERVAL_DAYS (F2/T-1425)."""
        cursor = await self.db.execute(
            "SELECT MAX(run_at) AS ts FROM memory_dream_log "
            "WHERE kind = 'decay_run'")
        row = await cursor.fetchone()
        return int(row["ts"]) if row and row["ts"] is not None else None

    # ── F3 (cognition-deep-sleep, spec §3/§6): маркеры глубокого сна ────────
    # Идемпотентность/cooldown — через memory_dream_log(kind='deep_run'),
    # парадигмы — через belief_meta.type='paradigm' (ноль DDL).

    async def last_deep_run(self, chat_id: int | None = None) -> int | None:
        """run_at последнего УСПЕШНОГО прогона глубокого сна (kind='deep_run').
        chat_id=None → глобальный максимум; задан → по конкретному чату.
        None — прогонов ещё не было (для отображения last_run_at/идемпотентности)."""
        sql = ("SELECT MAX(run_at) AS ts FROM memory_dream_log "
               "WHERE kind = 'deep_run'")
        params: list = []
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["ts"]) if row and row["ts"] is not None else None

    async def last_deep_attempt(self, chat_id: int | None = None) -> int | None:
        """run_at последней ПОПЫТКИ глубокого сна (kind='deep_run' ИЛИ
        'deep_skip') — гейт cooldown (S10.13-2). Скип-прогоны
        (no_anchors/unchanged/duplicate/error/budget_skip) тоже пишут
        `memory_dream_log`, иначе попытки повторяются каждый тик/after_sleep."""
        sql = ("SELECT MAX(run_at) AS ts FROM memory_dream_log "
               "WHERE kind IN ('deep_run', 'deep_skip')")
        params: list = []
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["ts"]) if row and row["ts"] is not None else None

    # Скип-статусы глубокого сна, потратившие LLM-токены (стоимостной учёт).
    _DEEP_SKIP_COST_STATUSES = ("error", "unchanged", "duplicate")

    async def count_deep_attempts(self, since_ts: int, *,
                                  chat_id: int | None = None) -> int:
        """Число стоимостных прогонов глубокого сна за local-сутки (S10.13-2):
        успешные (`deep_run`) + скипы, потратившие токены (`deep_skip` со
        status error/unchanged/duplicate). Пре-LLM скипы no_anchors/budget_skip
        НЕ считаются — они не мешают обходу остальных чатов.

        mca-06 T-4723 (spec §6.1, D9/О3): `chat_id` — per-chat доступность
        (тот же kind/status-набор + `AND chat_id = ?`); None — глобальная
        защита ресурсов (прежнее поведение, паритет 2.58.48 бит-в-бит)."""
        sql = ("SELECT COUNT(*) AS c FROM memory_dream_log "
               "WHERE run_at >= ? AND (kind = 'deep_run' OR "
               "(kind = 'deep_skip' AND status IN (?, ?, ?)))")
        params: list = [int(since_ts)] + list(self._DEEP_SKIP_COST_STATUSES)
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    async def count_deep_attempts_all(self, since_ts: int, *,
                                      chat_id: int | None = None) -> int:
        """D14 (asap5-final-fixes, T-5264): ВСЕ попытки глубокого сна за
        период — `deep_run` + `deep_skip` ЛЮБОГО статуса, включая пре-LLM
        скип (no_anchors/no_context/insufficient_evidence/budget_skip).
        Нужен капу bootstrap-класса C (иначе 6/сутки были бы фикцией:
        дешёвые скип-попытки не считались бы). `count_deep_attempts`
        (стоимостной) остаётся как был — паритет 2.58.48."""
        sql = ("SELECT COUNT(*) AS c FROM memory_dream_log "
               "WHERE run_at >= ? AND kind IN ('deep_run', 'deep_skip')")
        params: list = [int(since_ts)]
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    async def deep_error_state(self, chat_id: int) -> tuple[int | None, int]:
        """Состояние ошибок глубокого сна чата для ограниченного backoff
        (mca-06 T-4724, spec §6.2).

        Возвращает `(last_error_ts, streak)`: `streak` — число подряд идущих
        (свежих вниз) `deep_skip`/status='error' строк до первой не-error
        попытки; `last_error_ts` — время самой свежей ошибки. Нет ошибок/
        ошибка перекрыта успешной попыткой → `(None, 0)`. Bounded LIMIT 50."""
        cursor = await self.db.execute(
            "SELECT run_at, status FROM memory_dream_log "
            "WHERE chat_id = ? AND kind IN ('deep_run', 'deep_skip') "
            "ORDER BY run_at DESC, id DESC LIMIT 50", (int(chat_id),))
        last_error: int | None = None
        streak = 0
        for row in await cursor.fetchall():
            if str(row["status"] or "") == "error":
                if last_error is None:
                    last_error = int(row["run_at"])
                streak += 1
            else:
                break
        return last_error, streak

    async def latest_dream_data_ts(self, chat_id: int) -> int | None:
        """Время самых свежих dream-кандидатов/эпизодов чата (mca-06 T-4724).

        Сигнал «появились новые данные после последней ошибки» → backoff
        сбрасывается (ограниченный ретрай). Источники — graph_facts источников
        `_DREAM_SOURCE_ORIGINS` и `mca_episodes` (если таблица есть). Fail-open
        → None (нет данных/ошибка)."""
        best: int | None = None
        origins = ("chat_history", "history_import", "bot_direct_reply",
                   "user_memory")
        try:
            placeholders = ",".join("?" for _ in origins)
            cursor = await self.db.execute(
                f"SELECT MAX(created_at) AS m FROM graph_facts "
                f"WHERE chat_id = ? AND origin IN ({placeholders})",
                (int(chat_id), *origins))
            row = await cursor.fetchone()
            if row is not None and row["m"] is not None:
                best = int(row["m"])
        except Exception:
            pass
        try:
            cursor = await self.db.execute(
                "SELECT MAX(discovered_at) AS m FROM mca_episodes "
                "WHERE chat_id = ?", (int(chat_id),))
            row = await cursor.fetchone()
            if row is not None and row["m"] is not None:
                best = max(best, int(row["m"])) if best is not None \
                    else int(row["m"])
        except Exception:
            pass
        return best


    async def count_paradigms(self, chat_id: int | None = None) -> int:
        """Число парадигм глубокого сна (kind='belief' + маркер
        belief_meta.type='paradigm'); chat_id=None → по всей базе. Учитываем
        оба варианта сериализации JSON (компактный и с пробелом после ':')."""
        sql = ("SELECT COUNT(*) AS c FROM graph_facts "
               "WHERE kind = 'belief' AND (belief_meta LIKE ? "
               "OR belief_meta LIKE ?)")
        params: list = ['%"type":"paradigm"%', '%"type": "paradigm"%']
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    async def list_chat_nodes(self, chat_id: int, limit: int = 100) -> list:
        """Узлы графа чата (id/entity_name) — кандидаты граф-активации
        (F2/T-1429, spec §4.4): matcher имён делает вызывающий в Python."""
        cursor = await self.db.execute(
            "SELECT id, entity_name FROM nodes "
            "WHERE chat_id = ? AND entity_name IS NOT NULL "
            "AND entity_name != '' ORDER BY id ASC LIMIT ?",
            (int(chat_id), int(limit)))
        return [dict(r) for r in await cursor.fetchall()]

    # ── API beliefs/логи (Раунд 9, spec §3.6.2, T-829/F2): read-only
    #    методы для web/api/memory_agi.py + мягкое удаление (D-7) ─────────

    async def list_recent_beliefs(self, chat_id: int | None = None,
                                   limit: int | None = 50,
                                   status: str | None = None,
                                   belief_type: str | None = None) -> list:
        """Последние beliefs (kind='belief', DESC по id) для TMA «Синтез
        (сон)» (spec §3.6.2). chat_id=None → все чаты; v8-колонки
        importance/source_ids/belief_meta в SELECT (парсит API).
        F2/T-1430 (spec §3): status=None → без фильтра (дашборд видит архив);
        status='confirmed'|'archived_belief' → только этот статус.
        F3/T-1438 (spec §2): belief_type — 'paradigm' (мета-факты глубокого
        сна, belief_meta.type='paradigm') | 'belief' (обычные убеждения) |
        None (все kind='belief'); фильтр по JSON-маркеру без DDL."""
        cols = ("id, chat_id, fact, origin, status, supersedes, weight, "
                "importance, source_ids, belief_meta, created_at, "
                "last_confirmed_at")
        where = ["kind = 'belief'"]
        params: list = []
        if chat_id is not None:
            where.append("chat_id = ?")
            params.append(int(chat_id))
        if status:
            where.append("status = ?")
            params.append(str(status))
        marker = '%"type":"paradigm"%'
        marker_spaced = '%"type": "paradigm"%'
        if belief_type == "paradigm":
            where.append("(belief_meta LIKE ? OR belief_meta LIKE ?)")
            params.extend([marker, marker_spaced])
        elif belief_type in ("belief", "non_paradigm"):
            where.append("(belief_meta IS NULL OR (belief_meta NOT LIKE ? "
                         "AND belief_meta NOT LIKE ?))")
            params.extend([marker, marker_spaced])
        sql = ("SELECT " + cols + " FROM graph_facts WHERE "
               + " AND ".join(where) + " ORDER BY id DESC ")
        if limit is not None:
            sql += "LIMIT ?"
            params.append(int(limit))
        cursor = await self.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]

    async def get_graph_fact(self, fact_id: int) -> dict | None:
        """Строка graph_facts по id (для beliefs-эндпоинтов: DELETE/protect
        — проверка kind='belief'; 404 при отсутствии)."""
        cursor = await self.db.execute(
            "SELECT id, chat_id, fact, kind, status FROM graph_facts "
            "WHERE id = ?", (int(fact_id),))
        row = await cursor.fetchone()
        return dict(row) if row is not None else None

    @_serialized_write
    async def soft_delete_belief(self, fact_id: int) -> bool:
        """Мягкое удаление belief (spec §3.4.8/D-7): status='unconfirmed',
        last_confirmed_at=NULL — belief исключается из RAG (status-фильтр
        confirmed везде), вычищается существующим review-воркером.
        Hard-delete не делаем (согласованность FTS5/vec0). True — удалён;
        False — id нет/не belief (404 в API)."""
        cursor = await self.db.execute(
            "UPDATE graph_facts SET status = 'unconfirmed', "
            "last_confirmed_at = NULL WHERE id = ? AND kind = 'belief'",
            (int(fact_id),))
        await self.db.commit()
        return bool(cursor.rowcount)

    @_serialized_write
    async def protect_belief_text(self, chat_id: int, text: str) -> bool:
        """«Сделать protected» (spec §3.4.8): текст belief → protected_facts
        чата (user_name NULL — chat-level, INSERT OR IGNORE на уникальном
        индексе чат-уровня v6). True — строка добавлена; False — уже была.
        Belief остаётся в графе; гейт «сна» (§3.4.3) его больше не тронет."""
        cursor = await self.db.execute(
            "INSERT OR IGNORE INTO protected_facts "
            "(chat_id, user_name, fact, created_at) VALUES (?, NULL, ?, ?)",
            (int(chat_id), str(text), int(time.time())))
        await self.db.commit()
        return bool(cursor.rowcount)

    async def recent_dream_log(self, limit: int = 100,
                               chat_id: int | None = None) -> list:
        """Последние строки memory_dream_log (TMA «последние сны», spec
        §3.6.2): DESC по id; chat_id — фильтр чата (None — все чаты)."""
        if chat_id is None:
            cursor = await self.db.execute(
                "SELECT id, chat_id, run_at, kind, cluster_id, source_ids, "
                "belief_id, tokens, status FROM memory_dream_log "
                "ORDER BY id DESC LIMIT ?", (int(limit),))
        else:
            cursor = await self.db.execute(
                "SELECT id, chat_id, run_at, kind, cluster_id, source_ids, "
                "belief_id, tokens, status FROM memory_dream_log "
                "WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
                (int(chat_id), int(limit)))
        return [dict(row) for row in await cursor.fetchall()]

    # ── ностальгия (Раунд 9, spec §3.5.2, T-827/E2): nostalgia_log и
    #    SQLite-хелперы условий тика/кандидатов ──────────────────────────

    @_serialized_write
    async def log_nostalgia(self, chat_id: int, ts: int, *, kind: str = "golden",
                            fact_id: int | None = None,
                            status: str = "skipped",
                            meta: str | None = None) -> int:
        """Строка аудита nostalgia_log (§3.5.2): событие «дорогого» шага тика
        (candidate/threshold/llm/send). kind: 'year_back'|'golden'|'none';
        status: 'sent'|'skipped'|'error'; meta — JSON-строка (reason и пр.)."""
        cursor = await self.db.execute(
            "INSERT INTO nostalgia_log "
            "(chat_id, ts, kind, fact_id, status, meta, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (int(chat_id), int(ts), kind, fact_id, status, meta, int(ts)))
        await self.db.commit()
        return cursor.lastrowid

    async def count_nostalgia_sent_since(self, chat_id: int,
                                          since_ts: int) -> int:
        """Счётчик status='sent' чата за период (local-сутки — дневной лимит
        §3.5.3 п.5: лимит тратят ТОЛЬКО отправки)."""
        cursor = await self.db.execute(
            "SELECT COUNT(*) AS c FROM nostalgia_log "
            "WHERE chat_id = ? AND status = 'sent' AND ts >= ?",
            (int(chat_id), int(since_ts)))
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    async def recent_nostalgia_sent(self, chat_id: int, since_ts: int | None,
                                    limit: int) -> list:
        """Последние status='sent' чата (ts DESC). since_ts=None → по всей
        истории (cooldown §3.5.3 п.4); окно 24 ч — Q14 (неотвеченные)."""
        if since_ts is not None:
            cursor = await self.db.execute(
                "SELECT id, ts, kind, fact_id, status, meta FROM nostalgia_log "
                "WHERE chat_id = ? AND status = 'sent' AND ts >= ? "
                "ORDER BY ts DESC, id DESC LIMIT ?",
                (int(chat_id), int(since_ts), int(limit)))
        else:
            cursor = await self.db.execute(
                "SELECT id, ts, kind, fact_id, status, meta FROM nostalgia_log "
                "WHERE chat_id = ? AND status = 'sent' "
                "ORDER BY ts DESC, id DESC LIMIT ?",
                (int(chat_id), int(limit)))
        return await cursor.fetchall()

    async def recent_nostalgia_log(self, chat_id: int | None = None,
                                   limit: int = 100) -> list:
        """Последние строки nostalgia_log ЛЮБЫХ статусов (TMA «последние
        срабатывания», spec §3.6.2): DESC по id; chat_id=None → все чаты.
        meta — JSON-строка (парсит вызывающий)."""
        if chat_id is None:
            cursor = await self.db.execute(
                "SELECT id, chat_id, ts, kind, fact_id, status, meta "
                "FROM nostalgia_log ORDER BY id DESC LIMIT ?",
                (int(limit),))
        else:
            cursor = await self.db.execute(
                "SELECT id, chat_id, ts, kind, fact_id, status, meta "
                "FROM nostalgia_log WHERE chat_id = ? "
                "ORDER BY id DESC LIMIT ?", (int(chat_id), int(limit)))
        return [dict(row) for row in await cursor.fetchall()]

    async def get_last_user_message_ts(self, chat_id: int,
                                       bot_id: int | None) -> int | None:
        """ts последнего ЮЗЕРСКОГО сообщения чата (бот исключён — §3.5.3
        п.7/п.15: бот-строки в smart_messages не пишутся, но фильтр
        обязателен — импорт истории). None → у юзеров истории нет вовсе."""
        cursor = await self.db.execute(
            "SELECT MAX(timestamp) AS ts FROM smart_messages "
            "WHERE chat_id = ? AND user_id IS NOT NULL AND user_id != ?",
            (int(chat_id), int(bot_id or 0)))
        row = await cursor.fetchone()
        if row is None or row["ts"] is None:
            return None
        return int(row["ts"])

    async def count_user_messages_after(self, chat_id: int,
                                        bot_id: int | None,
                                        after_ts: int) -> int:
        """Юзерских сообщений ПОСЛЕ ts (Q14-«отвеченность»: импортированные
        строки user_id NULL и бот-сообщения не считаются)."""
        cursor = await self.db.execute(
            "SELECT COUNT(*) AS c FROM smart_messages "
            "WHERE chat_id = ? AND user_id IS NOT NULL AND user_id != ? "
            "AND timestamp > ?",
            (int(chat_id), int(bot_id or 0), int(after_ts)))
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    async def get_chat_history_bounds(self, chat_id: int) -> tuple[int, int] | None:
        """Границы архива чата (min_ts, max_ts) по smart_messages (P0
        NOSTALGIA REWORK W1, NOST-02.1: глубина исторического поиска
        определяется фактическими границами данных КОНКРЕТНОГО чата —
        история каждого чата не начинается в одном и том же году).
        None — сообщений нет. Индекс (chat_id, timestamp)."""
        cursor = await self.db.execute(
            "SELECT MIN(timestamp) AS lo, MAX(timestamp) AS hi "
            "FROM smart_messages WHERE chat_id = ?",
            (int(chat_id),))
        row = await cursor.fetchone()
        if row is None or row["lo"] is None or row["hi"] is None:
            return None
        return int(row["lo"]), int(row["hi"])

    async def count_chat_history_messages(self, chat_id: int, ts_from: int,
                                          ts_to: int,
                                          bot_id: int | None = None) -> int:
        """Счётчик сообщений в историческом диапазоне [ts_from, ts_to] с
        ТОЙ ЖЕ фильтрацией, что get_chat_history_messages (непустой текст,
        строки бота исключены). P0 NOSTALGIA REWORK W2 (NOST-11.3): решение
        о стратификации плотного окна до основной выборки. Индекс
        (chat_id, timestamp)."""
        cursor = await self.db.execute(
            "SELECT COUNT(*) AS c FROM smart_messages "
            "WHERE chat_id = ? AND timestamp BETWEEN ? AND ? "
            "AND text IS NOT NULL AND TRIM(text) != '' "
            "AND (user_id IS NULL OR user_id != ?)",
            (int(chat_id), int(ts_from), int(ts_to), int(bot_id or 0)))
        row = await cursor.fetchone()
        return int(row["c"]) if row else 0

    async def get_chat_history_messages(self, chat_id: int, ts_from: int,
                                        ts_to: int, limit: int = 600,
                                        bot_id: int | None = None) -> list:
        """Сырые сообщения чата в историческом диапазоне [ts_from, ts_to]
        (P0 NOSTALGIA REWORK W1, NOST-02/03/04: многолетний поиск и
        реконструкция эпизодов; замена модели «один год назад — три
        ближайших»). Непустой текст. Строки импорта истории (user_id NULL)
        участвуют — главный источник старого контента (edge 7); строки
        бота исключены (user_id != bot_id; NOST-07.2 self-echo: собственные
        ответы бота не становятся историческим свидетельством). ASC по
        timestamp. Достижение `limit` — честный признак усечения окна
        (возвращающий помечает эпизод truncated; стратификация плотных
        окон — следующий этап NOST-11). Поля — полные для реконструкции
        эпизодов (reply/tg-ключи) и provenance-рендера (is_forward/
        forward_source, Epic 28)."""
        cursor = await self.db.execute(
            "SELECT id, user_id, chat_id, text, timestamp, author_name, "
            "reply_to_id, tg_message_id, is_forward, forward_source "
            "FROM smart_messages "
            "WHERE chat_id = ? AND timestamp BETWEEN ? AND ? "
            "AND text IS NOT NULL AND TRIM(text) != '' "
            "AND (user_id IS NULL OR user_id != ?) "
            "ORDER BY timestamp ASC, id ASC LIMIT ?",
            (int(chat_id), int(ts_from), int(ts_to), int(bot_id or 0),
             int(limit)))
        return await cursor.fetchall()

    async def get_recent_user_messages(self, chat_id: int,
                                       bot_id: int | None,
                                       limit: int = 5) -> list:
        """Последние limit ЮЗЕРСКИХ сообщений чата (ts DESC) — «последняя
        тема диалога» для «золотых» кандидатов (§3.5.2). Непустой текст."""
        cursor = await self.db.execute(
            "SELECT id, user_id, chat_id, text, timestamp, author_name "
            "FROM smart_messages "
            "WHERE chat_id = ? AND user_id IS NOT NULL AND user_id != ? "
            "AND text IS NOT NULL AND TRIM(text) != '' "
            "ORDER BY timestamp DESC, id DESC LIMIT ?",
            (int(chat_id), int(bot_id or 0), int(limit)))
        return await cursor.fetchall()

    async def search_golden_facts_fts(self, chat_id, match_query, limit,
                                      now_ts, *, min_importance,
                                      max_age_ts) -> list:
        """FTS-поиск «золотых» фактов (§3.5.1/E1, §3.5.2/E2): тот же путь,
        что search_graph_facts_fts, но с SQL-фильтром золотых —
        `f.kind='fact'` (beliefs исключены: даты события нет) И
        `f.importance >= min_importance` И
        `COALESCE(f.message_timestamp, f.created_at) < max_age_ts`
        (давность ≥ порога). Отбирает по рангу; importance/kind/ts в SELECT
        для рендера/весов вызывающего. Раунд 10.14 (F1, ADR-1014-2 D6):
        self-факты («золотые» не должны быть собственными словами бота)
        исключены по origin."""
        sql = (
            "SELECT f.id, f.fact, f.origin, f.created_at, f.target_user, "
            "f.weight, f.last_confirmed_at, f.message_timestamp, f.importance, "
            "COALESCE(f.message_timestamp, f.created_at) AS rag_ts "
            "FROM graph_facts_fts "
            "JOIN graph_facts f ON f.id = graph_facts_fts.rowid "
            "WHERE graph_facts_fts MATCH ? AND f.chat_id = ? "
            "AND (f.expires_at IS NULL OR f.expires_at > ?) "
            "AND f.status = 'confirmed' AND f.kind = 'fact' "
            "AND f.importance >= ? "
            "AND COALESCE(f.message_timestamp, f.created_at) < ? "
            "AND f.origin != 'bot_direct_reply' "
            "AND f.origin != 'bot_self_reply' "
            "ORDER BY graph_facts_fts.rank LIMIT ?")
        cursor = await self.db.execute(
            sql, (match_query, chat_id, now_ts, int(min_importance),
                  int(max_age_ts), int(limit)))
        return await cursor.fetchall()


    async def search_graph_facts_fts(self, chat_id, match_query, limit, now_ts,
                                     include_direct_reply=False,
                                     include_archived=False,
                                     include_self=False,
                                     include_expired=None,
                                     exclude_years=None) -> list:
        """FTS-фолбек RAG с ленивым TTL-фильтром (D175). Epic 50 (58.8, D206):
        include_direct_reply=False (default) → origin='bot_direct_reply' НЕ
        подмешивается в чужие пайплайны; + created_at/target_user в SELECT.
        Epic 60 (64.2): статус-фильтр — unconfirmed-факты в RAG НЕ участвуют.
        Epic 60 (66.3, T-481): + weight/last_confirmed_at — время-взвешивание
        (пересортировка по w_eff) происходит в Python (SQL не меняем).
        F2/T-1426 (spec §2): include_archived=True (dig_into_lore — прямое
        копание) → status ∈ ('confirmed','archived_belief','archived_fact');
        обычный RAG (False) архив не видит.
        P0-квота: 'archived_fact' — факты, вытесненные квотой без удаления
        (`archive_graph_fact_for_quota`); видны ТОЛЬКО при include_archived
        (историческое копание), из живой выдачи исключены.
        Раунд 10.14 (F1, ADR-1014-2 D7): include_self=False (default) →
        origin='bot_self_reply' невидим (Сон/золотые/чужие пайплайны);
        direct-путь передаёт include_self=True (свои прошлые слова с меткой).
        Раунд 10.18 (F5, ADR-1018-5 D7): в SELECT добавлена ``f.importance`` —
        вызывающий (`summary_memory._search_graph_facts`) домножает Python-ранг
        на ``_importance_factor(imp)=0.5+0.05·imp ∈ [0.55,1.0]``, чтобы
        мета-факты (imp=1) не перебивали важные (SQL-порядок по FTS-рангу не
        меняется; множитель накладывается при пересортировке в Python).
        B03.1/B03.2 (v6.3): include_expired — retrieval-eligibility
        просроченных ОТДЕЛЬНО от retention: None → наследует include_archived
        (историческое копание видит и expired-версии — «что говорили в 2022»
        находит их полноценно); False (default RAG) → только свежие; True →
        expired участвуют всегда. SELECT аддитивно несёт ``f.expires_at`` —
        вызывающий отличает archive-hit (``expires_at <= now_ts``) от свежих
        и помечает trust/as-of на своей стороне.

        VMQ-MEM next stage (§1, 11.11.2026): ``exclude_years`` — дешёвое
        SQL-окно по годам у ОДНОГО периодного вызывающего (периодный добор
        direct-RAG). Предикат тот же (`COALESCE(message_timestamp,
        created_at)`), применяется ДО `ORDER BY rank LIMIT`, годы приходят
        целыми из базового среза, а не текстом вопроса. ``None``/пусто →
        прежний SQL байт-в-байт (`NOT IN ()` не строится)."""
        # P0-квота: include_archived=True — историческое/архивное копание
        # (dig_into_lore) видит и архивные beliefs, и неразрушающе вытесненные
        # квотой факты ('archived_fact', см. archive_graph_fact_for_quota);
        # обычный RAG (False) архив не видит вовсе.
        statuses = ("('confirmed', 'archived_belief', 'archived_fact')"
                    if include_archived else "('confirmed')")
        expired_visible = (include_archived if include_expired is None
                           else bool(include_expired))
        ttl_clause = ("" if expired_visible
                      else "AND (f.expires_at IS NULL OR f.expires_at > ?) ")
        # VMQ-MEM next stage (§1): окно по годам — только у периодного добора.
        # Годы — целые из базового среза; пустой набор не превращается в
        # `NOT IN ()` (невалидный SQL), предикат просто не добавляется.
        excluded_years: list = []
        for year in (exclude_years or ()):
            try:
                excluded_years.append(int(year))
            except (TypeError, ValueError):
                continue
        excluded_years = sorted(set(excluded_years))
        year_clause = ""
        if excluded_years:
            year_clause = (
                "AND CAST(strftime('%Y', COALESCE(f.message_timestamp, "
                "f.created_at), 'unixepoch') AS INTEGER) NOT IN ("
                + ",".join("?" for _ in excluded_years) + ") ")
        # MCA-22 (ADR-1028-6 D7/C5): SELECT АДДИТИВНО расширен provenance-
        # колонками v17 (subject_ref_id/attribution_method/assertion_kind/
        # speaker_author_id/provenance_channel) — retrieval переносит
        # subject/speaker в RetrievalCandidate (§10); порядок/существующие
        # колонки не меняются (потребители читают по имени).
        sql = (
            "SELECT f.id, f.fact, f.origin, f.created_at, f.target_user, "
            "f.weight, f.last_confirmed_at, f.message_timestamp, f.status, "
            "f.importance, f.tg_message_id, f.forward_from, f.expires_at, "
            "f.subject_ref_id, f.attribution_method, f.assertion_kind, "
            "f.speaker_author_id, f.provenance_channel, "
            "COALESCE(f.message_timestamp, f.created_at) AS rag_ts "
            "FROM graph_facts_fts "
            "JOIN graph_facts f ON f.id = graph_facts_fts.rowid "
            "WHERE graph_facts_fts MATCH ? AND f.chat_id = ? "
            f"{ttl_clause}"
            f"AND f.status IN {statuses} ")
        if not include_direct_reply:
            sql += "AND f.origin != 'bot_direct_reply' "
        if not include_self:
            sql += "AND f.origin != 'bot_self_reply' "
        sql += year_clause
        sql += "ORDER BY graph_facts_fts.rank LIMIT ?"
        params: list = [match_query, chat_id]
        if not expired_visible:
            params.append(now_ts)
        params.extend(excluded_years)
        params.append(limit)
        cursor = await self.db.execute(sql, params)
        return await cursor.fetchall()

    async def get_graph_fact_texts(self, fact_ids, status=None) -> list:
        """[(origin, fact, ts), ...] в порядке fact_ids (порядок KNN
        сохраняется). ts = message_timestamp or created_at (фаза 2, T-759:
        дата-рендер COALESCE — импортированные факты с датой сообщения).
        Epic 50 (58.7): + created_at/target_user (только SELECT).
        Epic 60 (64.2): status='confirmed' → unconfirmed исключаются из RAG."""
        if not fact_ids:
            return []
        placeholders = ",".join("?" for _ in fact_ids)
        sql = (f"SELECT id, fact, origin, created_at, target_user, "
               f"message_timestamp FROM graph_facts WHERE id IN ({placeholders})")
        params: list = list(fact_ids)
        if status:
            sql += " AND status = ?"
            params.append(status)
        cursor = await self.db.execute(sql, params)
        by_id = {
            row["id"]: (row["origin"], row["fact"],
                        row["message_timestamp"] or row["created_at"])
            for row in await cursor.fetchall()
        }
        return [by_id[fid] for fid in fact_ids if fid in by_id]

    @_serialized_write
    async def purge_expired_graph_facts(self, chat_id=None) -> int:
        """Опциональный purge (D175, 55.1 #5): edges истёкших узлов → edges с
        истёкшим expires_at → истёкшие nodes → истёкшие graph_facts (+FTS).
        Epic 60 (66.11, T-489): chat_id=None → глобальный проход по всем чатам
        (пересмотр); с chat_id — piggyback 55.1 #5 (без изменений).
        Фаза 2 (T-756, гейт G3): memory.infinite_retention ON → return 0
        без SQL (TTL-факты не удаляются; единая точка — покрывает всех
        вызывающих: compress_and_purge :1930 и memory_maintenance.review).
        Раунд 8 (E3/T-805, spec §3.E3): гейт защиты graph_facts-строк —
        истёкший факт НЕ удаляется, если выполнено хотя бы одно:
          - вес >= limits.graph_purge_protect_weight (default 0.8) — защищает
            user_memory 1.0 и «вечные» origin, не трогая chat_history 0.5 /
            bot_direct_reply 0.7 (веса по _origin_weight);
          - last_confirmed_at свежее limits.graph_purge_protect_days
            (default 3 дня; подтверждение = недавний дедуп-hit);
          - текст факта совпадает с protected_facts (защищённый факт);
          - expires_at IS NULL (вечные — и не кандидаты по условию).
        FTS-строки чистятся тем же предикатом (иначе защищённый факт
        потерял бы поиск). nodes/edges — общий граф без per-fact-атрибуции,
        их expires_at-каскад не меняется.
        B03.5 (v6.3): per-chat override — в глобальном проходе (chat_id=None)
        чаты с явным chat_params-override `memory.infinite_retention`=true
        исключаются из удаления (bounded: DISTINCT chat_id по кандидатам)."""
        if await _infinite_retention_on():
            logger.info(
                "[database] purge_expired_graph_facts skipped — "
                "memory.infinite_retention ON (T-756)")
            return 0
        now = int(time.time())
        protect_weight = float(hot.get(
            "limits.graph_purge_protect_weight",
            settings.GRAPH_PURGE_PROTECT_WEIGHT) or 0.8)
        protect_days = int(hot.get(
            "limits.graph_purge_protect_days",
            settings.GRAPH_PURGE_PROTECT_DAYS) or 0) or 3
        protect_cutoff = now - protect_days * 86400
        # B03.5: bounded per-chat override-фильтр глобального прохода.
        if chat_id is None:
            cursor = await self.db.execute(
                "SELECT DISTINCT chat_id FROM graph_facts "
                "WHERE expires_at IS NOT NULL AND expires_at <= ?", (now,))
            protected_chats = await _infinite_retention_chat_ids(
                r["chat_id"] for r in await cursor.fetchall())
        else:
            if await _infinite_retention_on(chat_id):
                logger.info(
                    "[database] purge_expired_graph_facts skipped — "
                    "chat %s infinite override (B03.5)", chat_id)
                return 0
            protected_chats = set()
        chat_filter = "AND e.chat_id = ?" if chat_id is not None else ""
        if chat_id is not None:
            node_chat = "AND chat_id = ?"
        elif protected_chats:
            prot_sql = ",".join("?" for _ in protected_chats)
            node_chat = f"AND chat_id NOT IN ({prot_sql})"
        else:
            node_chat = ""
        # edges-джойн по узлам: в глобальном проходе тоже не трогаем рёбра
        # бессрочных чатов (те же chat_id-факты участвуют в графе).
        if chat_id is not None:
            edge_chat_filter = chat_filter
        elif protected_chats:
            edge_chat_filter = node_chat.replace("AND chat_id",
                                                 "AND e.chat_id")
        else:
            edge_chat_filter = ""
        base_params: tuple = (now,)
        if chat_id is not None:
            base_params = (now, chat_id)
        elif protected_chats:
            base_params = (now, *protected_chats)
        params = base_params
        edge_join_params = base_params
        # E3: предикат «факт — кандидат на удаление» (истёкший, слабый,
        # давно не подтверждённый, не защищённый текстом).
        fact_candidate = (
            "expires_at IS NOT NULL AND expires_at <= ? AND "
            "NOT (weight >= ? OR "
            "(last_confirmed_at IS NOT NULL AND last_confirmed_at >= ?) OR "
            "EXISTS (SELECT 1 FROM protected_facts p "
            "WHERE p.chat_id = graph_facts.chat_id AND p.fact = graph_facts.fact))"
        )
        for side in ("source_id", "target_id"):
            await self.db.execute(
                f"DELETE FROM edges WHERE id IN ("
                f"SELECT e.id FROM edges e JOIN nodes n ON n.id = e.{side} "
                f"WHERE n.expires_at IS NOT NULL AND n.expires_at <= ? "
                f"{edge_chat_filter})", edge_join_params)
        await self.db.execute(
            "DELETE FROM edges WHERE expires_at IS NOT NULL AND expires_at <= ?"
            + node_chat,
            params)
        await self.db.execute(
            "DELETE FROM nodes WHERE expires_at IS NOT NULL AND expires_at <= ?"
            + node_chat,
            params)
        fact_params = (now, protect_weight, protect_cutoff) + \
            (() if chat_id is None else (chat_id,)) + \
            (tuple(protected_chats)
             if (chat_id is None and protected_chats) else ())
        await self.db.execute(
            "DELETE FROM graph_facts_fts WHERE rowid IN "
            f"(SELECT id FROM graph_facts WHERE {fact_candidate}{node_chat})",
            fact_params)
        cursor = await self.db.execute(
            f"DELETE FROM graph_facts WHERE {fact_candidate}{node_chat}",
            fact_params)
        await self.db.commit()
        return cursor.rowcount

    async def expired_graph_facts_overview(self, chat_id=None,
                                           now_ts=None) -> dict:
        """B03.3 (v6.3): recency-классификация expired-памяти (данные для
        блока «Просрочено N» и bounded revalidation-приоритизации).

        Разделяет retention (что удаляется), temporal truth (что устарело) и
        retrieval eligibility (что доступно поиску). Bounded агрегаты по
        graph_facts (без re-embedding, без выборки контента):
          expired_total      — истёкшие факты (TTL <= now, still on disk);
          expired_searchable — доступны историческому FTS-поиску (строка+
                               FTS живы; в infinite-режиме это все);
          needs_recheck      — истёкшие confirmed (требуют перепроверки/
                               актуализации, не «мёртвые»);
          superseded_total   — чей-то supersedes-преемник жив (версия);
          infinite_retention — режим хранения (global) на момент среза."""
        now = int(now_ts if now_ts is not None else time.time())
        chat_sql = "AND chat_id = ?" if chat_id is not None else ""
        params: tuple = (now,) if chat_id is None else (now, chat_id)

        async def _count(sql: str, p: tuple) -> int:
            cursor = await self.db.execute(sql, p)
            row = await cursor.fetchone()
            return int(row["n"] or 0)

        expired_total = await _count(
            f"SELECT COUNT(*) AS n FROM graph_facts "
            f"WHERE expires_at IS NOT NULL AND expires_at <= ? {chat_sql}",
            params)
        searchable = await _count(
            f"SELECT COUNT(*) AS n FROM graph_facts f "
            f"JOIN graph_facts_fts t ON t.rowid = f.id "
            f"WHERE f.expires_at IS NOT NULL AND f.expires_at <= ? {chat_sql}",
            params)
        needs_recheck = await _count(
            f"SELECT COUNT(*) AS n FROM graph_facts "
            f"WHERE expires_at IS NOT NULL AND expires_at <= ? "
            f"AND status = 'confirmed' {chat_sql}", params)
        superseded = await _count(
            f"SELECT COUNT(*) AS n FROM graph_facts g "
            f"WHERE g.expires_at IS NOT NULL AND g.expires_at <= ? "
            f"{chat_sql.replace('chat_id', 'g.chat_id') if chat_sql else ''}"
            f" AND EXISTS (SELECT 1 FROM graph_facts s "
            f"WHERE s.supersedes = g.id)",
            params)
        return {
            "now_ts": now,
            "expired_total": expired_total,
            "expired_searchable": searchable,
            "needs_recheck": needs_recheck,
            "superseded_total": superseded,
            "infinite_retention": await _infinite_retention_on(chat_id),
        }

    # ── bot_replies (Epic 60, Section 63.1, T-460) ─────────────
    # Персистентный аналог in-memory LRU _bot_replies (TTL 3600с лениво,
    # cap 200 — паттерн TTL+LRU, T-459 тема 8). last_used_at — время записи
    # (write-per-read запрещён: на чтении last_used_at НЕ обновляется — LRU
    # движется только записями, как в старом OrderedDict).

    _BOT_REPLIES_TTL_SECONDS = 3600.0   # 63.1
    _BOT_REPLIES_CAP = 200              # 63.1

    async def upsert_bot_reply(self, chat_id: int, tg_message_id: int,
                               text: str, now: float) -> None:
        """UPSERT текста ответа бота (63.1) + ленивый TTL-sweep + LRU-cap
        (NOT IN … ORDER BY last_used_at DESC LIMIT N — тема 8).

        F0.5: одна логическая транзакция под single-writer + bounded retry."""
        async def _body(conn):
            await conn.execute(
                "DELETE FROM bot_replies WHERE last_used_at < ?",
                (now - self._BOT_REPLIES_TTL_SECONDS,),
            )
            await conn.execute(
                "INSERT INTO bot_replies (chat_id, tg_message_id, text, last_used_at) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(chat_id, tg_message_id) DO UPDATE SET "
                "text = excluded.text, last_used_at = excluded.last_used_at",
                (chat_id, tg_message_id, text, now),
            )
            await conn.execute(
                "DELETE FROM bot_replies WHERE (chat_id, tg_message_id) NOT IN "
                "(SELECT chat_id, tg_message_id FROM bot_replies "
                "ORDER BY last_used_at DESC LIMIT ?)",
                (self._BOT_REPLIES_CAP,),
            )

        await self.write_transaction(
            _body, op_name="upsert_bot_reply", chat_id=chat_id)

    @_serialized_write
    async def get_bot_reply(self, chat_id: int, tg_message_id: int,
                            now: float) -> str | None:
        """Текст ответа бота; None — нет записи. Протухший (> TTL) →
        ленивый DELETE + None (тема 8)."""
        cursor = await self.db.execute(
            "SELECT text, last_used_at FROM bot_replies "
            "WHERE chat_id = ? AND tg_message_id = ?",
            (chat_id, tg_message_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        if now - row["last_used_at"] > self._BOT_REPLIES_TTL_SECONDS:
            await self.db.execute(
                "DELETE FROM bot_replies WHERE chat_id = ? AND tg_message_id = ?",
                (chat_id, tg_message_id),
            )
            await self.db.commit()
            return None
        return row["text"]

    # ── bot_reply_parents (Раунд 8, spec §3.G1/D3, T-800) ─────────
    # Parent-линк «бот-ответ → сообщение, на которое отвечал» — thread-walk
    # продолжает цепочку сквозь бот-сообщения. Тот же TTL/LRU-паттерн, что
    # bot_replies (63.1): ленивый TTL на чтении, cap на записи.

    @_serialized_write
    async def set_bot_reply_parent(self, chat_id: int, tg_message_id: int,
                                   parent_tg_message_id: int | None,
                                   now: float) -> None:
        """Запись parent-линка (UPSERT + TTL-sweep + LRU-cap — паттерн
        upsert_bot_reply). parent=None (edit-путь, родитель неизвестен) →
        no-op: существующая строка линка НЕ перезаписывается (D3/Q9)."""
        if parent_tg_message_id is None:
            return
        await self.db.execute(
            "DELETE FROM bot_reply_parents WHERE last_used_at < ?",
            (now - self._BOT_REPLIES_TTL_SECONDS,),
        )
        await self.db.execute(
            "INSERT INTO bot_reply_parents "
            "(chat_id, tg_message_id, parent_tg_message_id, last_used_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(chat_id, tg_message_id) DO UPDATE SET "
            "parent_tg_message_id = excluded.parent_tg_message_id, "
            "last_used_at = excluded.last_used_at",
            (chat_id, tg_message_id, parent_tg_message_id, now),
        )
        await self.db.execute(
            "DELETE FROM bot_reply_parents WHERE (chat_id, tg_message_id) NOT IN "
            "(SELECT chat_id, tg_message_id FROM bot_reply_parents "
            "ORDER BY last_used_at DESC LIMIT ?)",
            (self._BOT_REPLIES_CAP,),
        )
        await self.db.commit()

    @_serialized_write
    async def get_bot_reply_parent(self, chat_id: int, tg_message_id: int,
                                   now: float) -> int | None:
        """Parent-сообщение бот-ответа; None — нет линка/протух. Протухший
        (> TTL) → ленивый DELETE + None (паттерн get_bot_reply)."""
        cursor = await self.db.execute(
            "SELECT parent_tg_message_id, last_used_at FROM bot_reply_parents "
            "WHERE chat_id = ? AND tg_message_id = ?",
            (chat_id, tg_message_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        if now - row["last_used_at"] > self._BOT_REPLIES_TTL_SECONDS:
            await self.db.execute(
                "DELETE FROM bot_reply_parents "
                "WHERE chat_id = ? AND tg_message_id = ?",
                (chat_id, tg_message_id),
            )
            await self.db.commit()
            return None
        return row["parent_tg_message_id"]

    # ── Активные участники (Раунд 8, spec §3.C2, T-793) ──────────
    # UserResolutionMap строится не только по окну, но и по активным
    # участникам за limits.chat_map_participants_hours: SQL-агрегат по
    # smart_messages. Существующий индекс idx_smart_messages_chat_ts
    # (chat_id, timestamp) покрывает диапазон; GROUP BY/ORDER по cap ≤ 150 —
    # дешёвый temp b-tree (новый индекс НЕ создаём — RUNTIME WARNING).

    async def get_active_participants(self, chat_id: int, since_ts: int,
                                      cap: int) -> list:
        """Участники чата за период: user_id + MAX(author_name) (последний
        канон-самописей) + счётчик сообщений, ORDER BY cnt DESC, user_id ASC
        (стабильно), LIMIT cap."""
        cursor = await self.db.execute(
            "SELECT user_id, MAX(author_name) AS author_name, COUNT(*) AS cnt "
            "FROM smart_messages "
            "WHERE chat_id = ? AND timestamp >= ? AND user_id IS NOT NULL "
            "GROUP BY user_id ORDER BY cnt DESC, user_id ASC LIMIT ?",
            (chat_id, since_ts, cap),
        )
        return await cursor.fetchall()

    # ── users_meta: отношения (Раунд 9, spec §3.1.1/§3.1.2, T-816/T-817) ──
    # «Считаемое» участника чата. Пересчёт — SQL-агрегаты по smart_messages
    # (образец get_active_participants; покрыт idx_smart_messages_chat_ts) +
    # Python-decay по ts окна; touch — инкремент на сообщение (горячий путь,
    # см. save_smart_message). Единственное соединение WAL, короткие
    # транзакции; метод всегда возвращает число строк.

    async def get_users_meta(self, chat_id: int, user_ids=None,
                             limit: int | None = None) -> list[dict]:
        """Строки users_meta чата (user_ids — фильтр-подмножество);
        ORDER BY last_seen DESC, стабильно по user_id (None last)."""
        params: list = [chat_id]
        sql = "SELECT * FROM users_meta WHERE chat_id = ?"
        if user_ids is not None:
            ids = [int(uid) for uid in user_ids if uid]
            if not ids:
                return []
            sql += " AND user_id IN (%s)" % ",".join("?" * len(ids))
            params.extend(ids)
        sql += " ORDER BY last_seen DESC, user_id ASC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))
        cursor = await self.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]

    async def get_user_meta(self, chat_id: int, user_id: int) -> dict | None:
        """Строка users_meta одного юзера (None — нет записи)."""
        rows = await self.get_users_meta(chat_id, [user_id])
        return rows[0] if rows else None

    @_serialized_write
    async def touch_user_meta(self, chat_id: int, user_id: int, ts: int) -> None:
        """«Касание» на сообщение юзера (spec §3.1.1): новая строка с
        first_seen=ts/last_seen=ts/msg_count=1; существующая — last_seen
        растёт (max), first_seen — минимум (min), msg_count+1. Коммит в
        конце (в save_smart_message лишний коммит — no-op)."""
        await self.db.execute(
            "INSERT INTO users_meta "
            "(chat_id, user_id, first_seen, last_seen, msg_count, "
            "last_recalc_at) VALUES (?, ?, ?, ?, 1, 0) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET "
            "first_seen = min(first_seen, excluded.first_seen), "
            "last_seen = max(last_seen, excluded.last_seen), "
            "msg_count = msg_count + 1",
            (chat_id, user_id, ts, ts),
        )
        await self.db.commit()

    @_serialized_write
    async def refresh_users_meta(self, chat_id: int, user_ids=None, *,
                                 now: int | None = None) -> int:
        """Полный пересчёт карточек чата/подмножества (spec §3.1.1).

        Один SQL-агрегат по smart_messages (all-time: total/first_ts/last_ts
        + 30д-окно msg30/active_days30 — «старики» импорта корректно выходят
        на veteran, Q5) + лёгкий SELECT ts окна для activity_score
        (Σ 0.5**((now−ts)/half_life), 14д; окно 30д, при переполнении
        relations_scan_max_rows — сжатие вдвое до 3 итераций) → батч-UPSERT
        с правилом стадии и анти-откатом §3.1.2 (decide_stage). last_recalc_at
        = now. Возврат — число обновлённых строк. Пустой user_ids → 0."""
        if user_ids is not None:
            ids = [int(uid) for uid in user_ids if uid]
            if not ids:
                return 0
        else:
            ids = None
        now = int(now) if now is not None else int(time.time())
        limits = relations_limits()
        win30 = now - 30 * 86400
        in_clause = ""
        args: list = [win30, win30, chat_id]
        if ids is not None:
            in_clause = " AND user_id IN (%s)" % ",".join("?" * len(ids))
            args.extend(ids)
        if ids is None:
            tail = " GROUP BY user_id ORDER BY msg30 DESC, user_id ASC LIMIT ?"
            args.append(int(limits["api_max_users"]))
        else:
            tail = " GROUP BY user_id ORDER BY msg30 DESC, user_id ASC"
        sql = (
            "SELECT user_id, COUNT(*) AS total, MIN(timestamp) AS first_ts, "
            "MAX(timestamp) AS last_ts, "
            "COUNT(CASE WHEN timestamp >= ? THEN 1 END) AS msg30, "
            "COUNT(DISTINCT CASE WHEN timestamp >= ? THEN timestamp / 86400 "
            "END) AS active_days30 "   # целочисленное деление SQLite
            "FROM smart_messages "
            "WHERE chat_id = ? AND user_id IS NOT NULL" + in_clause + tail)
        cursor = await self.db.execute(sql, args)
        rows = await cursor.fetchall()
        if not rows:
            return 0
        stored = {row["user_id"]: row
                  for row in await self.get_users_meta(chat_id)}
        decay = await self._fetch_decay_ts(chat_id, win30, now, ids, limits)
        half_life = float(limits["decay_half_life_days"])
        upserts: list[tuple] = []
        for row in rows:
            uid = row["user_id"]
            first_ts = row["first_ts"]
            last_ts = row["last_ts"]
            total = int(row["total"])
            msg30 = int(row["msg30"])
            prev = stored.get(uid) or {}
            candidate = stage_candidate(
                total, max(0, now - first_ts) // 86400,
                acquaintance_min_msg=int(limits["acquaintance_min_msg"]),
                acquaintance_min_days=int(limits["acquaintance_min_days"]),
                regular_min_msg=int(limits["regular_min_msg"]),
                regular_min_days=int(limits["regular_min_days"]),
                veteran_min_msg=int(limits["veteran_min_msg"]),
                veteran_min_days=int(limits["veteran_min_days"]),
            )
            stage, changed = decide_stage(
                prev.get("relationship_stage") or "stranger", candidate,
                now=now, last_seen=last_ts,
                last_stage_change=prev.get("last_stage_change"),
                msg_30d=msg30,
                hold_absent_days=int(limits["hold_absent_days"]),
                stage_change_min_days=int(limits["stage_change_min_days"]),
                downgrade_msg_30d=int(limits["downgrade_msg_30d"]),
            )
            score = sum(
                decay_weight(now, ts, half_life) for ts in decay.get(uid, ()))
            upserts.append((
                chat_id, uid, first_ts, last_ts, total,
                int(row["active_days30"]), score, stage,
                now if changed else prev.get("last_stage_change"), now,
            ))
        await self.db.executemany(
            "INSERT INTO users_meta (chat_id, user_id, first_seen, last_seen, "
            "msg_count, active_days, activity_score, relationship_stage, "
            "last_stage_change, last_recalc_at) VALUES (?, ?, ?, ?, ?, ?, ?, "
            "?, ?, ?) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET "
            "first_seen = excluded.first_seen, last_seen = excluded.last_seen, "
            "msg_count = excluded.msg_count, active_days = excluded.active_days, "
            "activity_score = excluded.activity_score, "
            "relationship_stage = excluded.relationship_stage, "
            "last_stage_change = excluded.last_stage_change, "
            "last_recalc_at = excluded.last_recalc_at",
            upserts,
        )
        await self.db.commit()
        return len(upserts)

    # ── MODERATION-MTPROTO-IDENTITY-01: каноническая identity/membership ──
    # Глобальная идентичность пользователя и его членство в чате разделены.
    # Эти методы — единственный путь записи; потребители (addressee
    # resolution, модерация, диагностика) читают отсюда, а не из ограниченной
    # выборки недавно активных участников.
    @staticmethod
    def normalize_tg_username(value) -> str:
        return str(value or "").strip().lstrip("@").casefold()

    @_serialized_write
    async def upsert_tg_identity(
        self,
        user_id: int,
        *,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        is_bot: bool | None = None,
        access_hash: int | None = None,
        source: str = "",
        confidence: float = 0.0,
        now: int | None = None,
    ) -> None:
        """UPSERT глобальной identity; username=None/… — «не менять».

        ``username=""`` — явное «username сейчас отсутствует» (его смена
        сохраняется в историю как поисковая подсказка, не как доказательство).
        """
        uid = int(user_id)
        if uid <= 0:
            return
        ts = int(now) if now is not None else int(time.time())
        cursor = await self.db.execute(
            "SELECT username, username_norm, first_name, last_name, is_bot, "
            "access_hash, source FROM tg_identity WHERE user_id = ?", (uid,))
        previous = await cursor.fetchone()
        # Evidence ordering for the immutable Telegram "is bot" flag.  A
        # lower-authority observation must never change it (a real human must
        # not be turned into a bot by a stale/partial message-author write),
        # while an equal-or-higher authority reconciles a previously wrong
        # value.  ``source`` is kept as the highest-authority provenance so a
        # later comparison is not silently degraded by a low-authority write.
        incoming_authority = self._tg_source_authority(source)
        stored_authority = (
            self._tg_source_authority(str(previous["source"] or ""))
            if previous is not None else 0)
        apply_is_bot = True
        if previous is not None and is_bot is not None:
            previous_flag = int(previous["is_bot"] or 0)
            if int(bool(is_bot)) != previous_flag \
                    and incoming_authority < stored_authority:
                apply_is_bot = False
        new_username = None
        new_norm = None
        if username is not None:
            new_username = str(username or "").strip().lstrip("@")
            new_norm = self.normalize_tg_username(new_username)
            if previous is not None:
                old_norm = str(previous["username_norm"] or "")
                # Keep the old name as a search hint even when the account
                # currently has no username at all (explicit clear).
                if old_norm and old_norm != (new_norm or ""):
                    await self.db.execute(
                        "INSERT INTO tg_identity_username_history "
                        "(user_id, username_norm, first_seen, last_seen) "
                        "VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(user_id, username_norm) DO UPDATE SET "
                        "last_seen = excluded.last_seen",
                        (uid, old_norm, ts, ts))
        if previous is None:
            await self.db.execute(
                "INSERT INTO tg_identity "
                "(user_id, username, username_norm, first_name, last_name, "
                "is_bot, access_hash, source, confidence, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (uid, new_username or "", new_norm or "",
                 str(first_name or ""), str(last_name or ""),
                 int(bool(is_bot)) if is_bot is not None else 0,
                 int(access_hash or 0), str(source or ""),
                 float(confidence or 0.0), ts))
        else:
            sets: list[str] = []
            params: list = []
            if username is not None:
                sets.extend(("username = ?", "username_norm = ?"))
                params.extend((new_username, new_norm))
            if first_name is not None:
                sets.append("first_name = ?")
                params.append(str(first_name or ""))
            if last_name is not None:
                sets.append("last_name = ?")
                params.append(str(last_name or ""))
            if is_bot is not None and apply_is_bot:
                sets.append("is_bot = ?")
                params.append(int(bool(is_bot)))
            if access_hash:
                sets.append("access_hash = ?")
                params.append(int(access_hash))
            if source and incoming_authority >= stored_authority:
                sets.append("source = ?")
                params.append(str(source))
            if confidence:
                sets.append("confidence = max(confidence, ?)")
                params.append(float(confidence))
            sets.append("updated_at = ?")
            params.append(ts)
            params.append(uid)
            await self.db.execute(
                "UPDATE tg_identity SET " + ", ".join(sets) +
                " WHERE user_id = ?", tuple(params))
        await self.db.commit()

    async def get_tg_identity(self, user_id: int) -> dict | None:
        cursor = await self.db.execute(
            "SELECT * FROM tg_identity WHERE user_id = ?", (int(user_id),))
        row = await cursor.fetchone()
        return dict(row) if row is not None else None

    async def find_tg_identities_by_username(self, username: str) -> list[dict]:
        norm = self.normalize_tg_username(username)
        if not norm:
            return []
        cursor = await self.db.execute(
            "SELECT * FROM tg_identity WHERE username_norm = ? "
            "ORDER BY updated_at DESC", (norm,))
        return [dict(row) for row in await cursor.fetchall()]

    async def find_tg_identities_by_username_history(
            self, username: str) -> list[dict]:
        """Исторический username — только поисковая подсказка, не proof."""
        norm = self.normalize_tg_username(username)
        if not norm:
            return []
        cursor = await self.db.execute(
            "SELECT i.* FROM tg_identity_username_history h "
            "JOIN tg_identity i ON i.user_id = h.user_id "
            "WHERE h.username_norm = ? ORDER BY h.last_seen DESC", (norm,))
        return [dict(row) for row in await cursor.fetchall()]

    @staticmethod
    def _tg_source_authority(source: str) -> int:
        return int(_TG_AUTHORITY_BY_SOURCE.get(str(source or ""), 0))

    async def _rollback_open_write(self) -> None:
        """Best-effort rollback after a failed write on the shared connection."""
        try:
            if self.db is not None and self.db.in_transaction:
                await self.db.rollback()
        except Exception:      # noqa: BLE001 — cleanup must not mask original
            logger.debug("[database] rollback after failed write skipped",
                         exc_info=True)

    @_serialized_write
    async def upsert_tg_membership(
        self,
        chat_id: int,
        user_id: int,
        *,
        status: str | None = None,
        is_member: bool | None = None,
        rights_json: str | None = None,
        clear_rights: bool = False,
        authority: int = 0,
        source: str = "",
        confidence: float = 0.0,
        now: int | None = None,
        expected_generation: int | None = None,
        expected_absent: bool = False,
    ) -> bool:
        """UPSERT membership with source authority priority.

        ``None`` status/is_member/rights means "keep".  A live/full Telegram
        fact may demote an admin; a low-authority observation (message author)
        never can.  ``clear_rights`` clears a stale admin snapshot for
        authoritative member/left updates.

        ``expected_generation`` / ``expected_absent`` add an atomic CAS: the
        row is mutated only if its DB generation still equals the observation
        generation (or the row is still absent).  The conditional UPDATE and
        the generation bump are one SQL statement, so the check and mutation
        cannot be split by another connection.  Returns ``True`` when the
        mutation was applied, ``False`` on a version/insertion conflict.
        """
        if expected_generation is not None and expected_absent:
            raise ValueError(
                "expected_generation and expected_absent are mutually exclusive")
        ts = int(now) if now is not None else int(time.time())
        incoming_authority = max(int(authority or 0),
                                 self._tg_source_authority(source))

        async def _exec(sql, params=()):
            try:
                return await self.db.execute(sql, params)
            except Exception:
                await self._rollback_open_write()
                raise

        async def _commit():
            try:
                await self.db.commit()
            except Exception:
                await self._rollback_open_write()
                raise

        for _attempt in range(2):
            cursor = await _exec(
                "SELECT * FROM tg_chat_membership "
                "WHERE chat_id = ? AND user_id = ?",
                (int(chat_id), int(user_id)))
            current = await cursor.fetchone()
            if current is None:
                if expected_generation is not None:
                    return False
                # INSERT OR IGNORE keeps a concurrent insertion from raising;
                # rowcount==0 then falls through to the normal update path so
                # authority/preservation semantics are still applied.
                cursor = await _exec(
                    "INSERT OR IGNORE INTO tg_chat_membership "
                    "(chat_id, user_id, status, is_member, rights_json, source, "
                    "confidence, authority, generation, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
                    (int(chat_id), int(user_id), str(status or "unknown"),
                     None if is_member is None else int(bool(is_member)),
                     "" if clear_rights else str(rights_json or ""),
                     str(source or ""), float(confidence or 0.0),
                     incoming_authority, ts))
                inserted = int(cursor.rowcount or 0) > 0
                await _commit()
                if inserted:
                    return True
                if expected_absent:
                    return False
                continue
            row = dict(current)
            existing_generation = int(row.get("generation") or 0)
            if expected_absent:
                return False
            if (expected_generation is not None
                    and existing_generation != int(expected_generation)):
                return False
            existing_status = str(row.get("status") or "unknown")
            existing_authority = max(
                int(row.get("authority") or 0),
                self._tg_source_authority(row.get("source") or ""))
            next_status = str(status) if status else existing_status
            next_is_member = (row.get("is_member") if is_member is None
                              else int(bool(is_member)))
            next_rights = ("" if clear_rights
                           else (str(rights_json) if rights_json is not None
                                 else str(row.get("rights_json") or "")))
            # An admin/creator can be demoted only by a live event or a full
            # sync, never by partial/addressed/low-authority evidence.
            admin_status = existing_status in ("creator", "administrator")
            demoting = next_status not in ("creator", "administrator")
            preserved = (admin_status and demoting
                         and incoming_authority < _TG_AUTHORITY_FULL_SYNC)
            if preserved:
                next_status = existing_status
                next_is_member = row.get("is_member")
                next_rights = str(row.get("rights_json") or "")
            next_source = (str(row.get("source") or "") if preserved
                           else str(source or row.get("source") or ""))
            next_confidence = max(float(row.get("confidence") or 0.0),
                                  float(confidence or 0.0))
            next_authority = max(existing_authority, incoming_authority)
            params = (next_status, next_is_member, next_rights, next_source,
                      next_confidence, next_authority, ts,
                      int(chat_id), int(user_id))
            if expected_generation is not None:
                # Check + mutation + generation bump in one statement.
                cursor = await _exec(
                    "UPDATE tg_chat_membership SET status = ?, is_member = ?, "
                    "rights_json = ?, source = ?, confidence = ?, authority = ?, "
                    "generation = generation + 1, updated_at = ? "
                    "WHERE chat_id = ? AND user_id = ? AND generation = ?",
                    params + (int(expected_generation),))
            else:
                cursor = await _exec(
                    "UPDATE tg_chat_membership SET status = ?, is_member = ?, "
                    "rights_json = ?, source = ?, confidence = ?, authority = ?, "
                    "generation = generation + 1, updated_at = ? "
                    "WHERE chat_id = ? AND user_id = ?",
                    params)
            applied = int(cursor.rowcount or 0) > 0
            await _commit()
            return applied
        return False

    async def get_tg_membership(self, chat_id: int, user_id: int) -> dict | None:
        cursor = await self.db.execute(
            "SELECT * FROM tg_chat_membership WHERE chat_id = ? AND user_id = ?",
            (int(chat_id), int(user_id)))
        row = await cursor.fetchone()
        return dict(row) if row is not None else None

    async def get_tg_memberships(self, chat_id: int, *,
                                 statuses=None, limit: int | None = None
                                 ) -> list[dict]:
        sql = "SELECT * FROM tg_chat_membership WHERE chat_id = ?"
        params: list = [int(chat_id)]
        if statuses:
            items = [str(s) for s in statuses]
            sql += " AND status IN (%s)" % ",".join("?" * len(items))
            params.extend(items)
        sql += " ORDER BY updated_at DESC, user_id ASC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))
        cursor = await self.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]

    async def count_tg_memberships(self, chat_id: int, *,
                                   member_only: bool = True) -> int:
        sql = "SELECT COUNT(*) FROM tg_chat_membership WHERE chat_id = ?"
        if member_only:
            sql += " AND (is_member = 1 OR status IN "
            sql += "('member','restricted','administrator','creator'))"
        cursor = await self.db.execute(sql, (int(chat_id),))
        row = await cursor.fetchone()
        return int(row[0] or 0) if row is not None else 0

    async def find_tg_chat_members_by_name(self, chat_id: int,
                                           name: str) -> list[dict]:
        """Точное совпадение display name среди известных участников чата.

        Возвращает только реальные identity-строки; пустое имя — не матч.
        """
        norm = " ".join(str(name or "").split()).casefold()
        if not norm:
            return []
        cursor = await self.db.execute(
            "SELECT i.*, m.status AS membership_status, "
            "m.is_member AS membership_is_member "
            "FROM tg_identity i JOIN tg_chat_membership m "
            "ON m.user_id = i.user_id WHERE m.chat_id = ? "
            "AND (m.is_member = 1 OR m.status IN "
            "('member','restricted','administrator','creator')) "
            "AND lower(trim(i.first_name || ' ' || i.last_name)) = ?",
            (int(chat_id), norm))
        return [dict(row) for row in await cursor.fetchall()]

    async def find_tg_chat_identities_by_name(self, chat_id: int,
                                              name: str) -> list[dict]:
        """Exact display-name match among *all* known identities of a chat.

        Includes former members (left/kicked) so callers can distinguish
        "known target who left" from "unknown user"; membership must still be
        verified live before any action.
        """
        norm = " ".join(str(name or "").split()).casefold()
        if not norm:
            return []
        # SQLite lower()/NOCASE are ASCII-only, so Cyrillic names must be
        # compared in Python after a narrow chat-scoped read.
        cursor = await self.db.execute(
            "SELECT i.*, m.status AS membership_status, "
            "m.is_member AS membership_is_member "
            "FROM tg_identity i JOIN tg_chat_membership m "
            "ON m.user_id = i.user_id WHERE m.chat_id = ? "
            "AND trim(i.first_name || ' ' || i.last_name) <> ''",
            (int(chat_id),))
        rows = [dict(row) for row in await cursor.fetchall()]
        return [
            row for row in rows
            if " ".join((str(row.get("first_name") or "") + " "
                         + str(row.get("last_name") or "")).split()
                        ).casefold() == norm]

    async def list_tg_identity_members(self, chat_id: int,
                                       limit: int | None = None) -> list[dict]:
        sql = ("SELECT i.*, m.status AS membership_status, "
               "m.is_member AS membership_is_member, m.updated_at AS member_at "
               "FROM tg_chat_membership m JOIN tg_identity i "
               "ON i.user_id = m.user_id WHERE m.chat_id = ? "
               "AND (m.is_member = 1 OR m.status IN "
               "('member','restricted','administrator','creator')) "
               "ORDER BY i.first_name COLLATE NOCASE, i.user_id")
        params: list = [int(chat_id)]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))
        cursor = await self.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]

    async def list_tg_identity_chat_rows(self, chat_id: int,
                                         limit: int | None = None
                                         ) -> list[dict]:
        """All known identities of a chat, including left/banned former members.

        This is the canonical full-access lookup used when identity (not current
        membership) is what needs resolving. Availability is not capped by the
        recent-activity context sample; callers must still verify membership.
        """
        sql = ("SELECT i.*, m.status AS membership_status, "
               "m.is_member AS membership_is_member, m.updated_at AS member_at "
               "FROM tg_chat_membership m JOIN tg_identity i "
               "ON i.user_id = m.user_id WHERE m.chat_id = ? "
               "ORDER BY i.first_name COLLATE NOCASE, i.user_id")
        params: list = [int(chat_id)]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))
        cursor = await self.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]

    @_serialized_write
    async def mark_tg_memberships_absent(self, chat_id: int,
                                         present_ids, *,
                                         source: str = "mtproto_full_sync",
                                         now: int | None = None) -> int:
        """Полная выборка Telegram не содержит участника → left (confidence
        средняя). Вызывать ТОЛЬКО при доказанной полноте списка."""
        ts = int(now) if now is not None else int(time.time())
        ids = {int(x) for x in present_ids or () if x}
        rows = await self.get_tg_memberships(
            chat_id, statuses=("member", "restricted", "administrator",
                               "creator"))
        changed = 0
        for row in rows:
            uid = int(row["user_id"])
            if uid in ids:
                continue
            await self.db.execute(
                "UPDATE tg_chat_membership SET status = 'left', is_member = 0, "
                "rights_json = '', source = ?, confidence = 0.5, "
                "authority = max(authority, ?), generation = generation + 1, "
                "updated_at = ? WHERE chat_id = ? AND user_id = ?",
                (str(source or ""), _TG_AUTHORITY_FULL_SYNC, ts,
                 int(chat_id), uid))
            changed += 1
        if changed:
            await self.db.commit()
        return changed

    async def get_tg_chat_sync_state(self, chat_id: int) -> dict | None:
        cursor = await self.db.execute(
            "SELECT * FROM tg_chat_sync_state WHERE chat_id = ?",
            (int(chat_id),))
        row = await cursor.fetchone()
        return dict(row) if row is not None else None

    @_serialized_write
    async def upsert_tg_chat_sync_state(
        self,
        chat_id: int,
        *,
        peer_json: str | None = None,
        telegram_count: int | None = None,
        known_count: int | None = None,
        completeness: str | None = None,
        reason: str | None = None,
        source: str | None = None,
        last_sync_at: int | None = None,
        last_attempt_at: int | None = None,
        retry_after_at: int | None = None,
        now: int | None = None,
    ) -> None:
        ts = int(now) if now is not None else int(time.time())

        def _keep(value, current):
            return current if value is None else value

        cursor = await self.db.execute(
            "SELECT * FROM tg_chat_sync_state WHERE chat_id = ?",
            (int(chat_id),))
        row = await cursor.fetchone()
        current = dict(row) if row is not None else {}
        values = {
            "peer_json": _keep(peer_json, current.get("peer_json", "")),
            "telegram_count": _keep(telegram_count,
                                    current.get("telegram_count")),
            "known_count": _keep(known_count, current.get("known_count", 0)),
            "completeness": _keep(completeness,
                                  current.get("completeness", "unknown")),
            "reason": _keep(reason, current.get("reason", "")),
            "source": _keep(source, current.get("source", "")),
            "last_sync_at": _keep(last_sync_at,
                                  current.get("last_sync_at", 0)),
            "last_attempt_at": _keep(last_attempt_at,
                                     current.get("last_attempt_at", 0)),
            "retry_after_at": _keep(retry_after_at,
                                    current.get("retry_after_at", 0)),
        }
        await self.db.execute(
            "INSERT INTO tg_chat_sync_state "
            "(chat_id, peer_json, telegram_count, known_count, completeness, "
            "reason, source, last_sync_at, last_attempt_at, retry_after_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET "
            "peer_json = excluded.peer_json, "
            "telegram_count = excluded.telegram_count, "
            "known_count = excluded.known_count, "
            "completeness = excluded.completeness, "
            "reason = excluded.reason, source = excluded.source, "
            "last_sync_at = excluded.last_sync_at, "
            "last_attempt_at = excluded.last_attempt_at, "
            "retry_after_at = excluded.retry_after_at, "
            "updated_at = excluded.updated_at",
            (int(chat_id), str(values["peer_json"] or ""),
             values["telegram_count"], int(values["known_count"] or 0),
             str(values["completeness"] or "unknown"),
             str(values["reason"] or ""), str(values["source"] or ""),
             int(values["last_sync_at"] or 0),
             int(values["last_attempt_at"] or 0),
             int(values["retry_after_at"] or 0), ts))
        await self.db.commit()

    @_serialized_write
    async def clear_tg_peer_cache(self) -> None:
        """Access hashes are account-scoped: discard them with an invalidated
        session so the next sync re-resolves real InputPeers."""
        await self.db.execute(
            "UPDATE tg_chat_sync_state SET peer_json = '', updated_at = ?",
            (int(time.time()),))
        await self.db.commit()

    async def get_tg_known_chat_ids(self) -> list[int]:
        """Все чаты, по которым уже есть identity/membership-данные."""
        cursor = await self.db.execute(
            "SELECT DISTINCT chat_id FROM tg_chat_membership")
        return [int(row[0]) for row in await cursor.fetchall()]

    async def count_user_msg30(self, chat_id: int, user_id: int, *,
                               now: int | None = None) -> int:
        """Фикс-раунд (D-14): COUNT сообщений юзера за 30д-окно — для
        карточки `<user_relations>` («N сообщ. за 30 дней»). Отдельный лёгкий
        агрегат (значение не хранится в users_meta — состав колонок §3.1.1
        без изменений); вызывается только на редком пути инжекта (гейты
        relations_tone_enabled + per-chat)."""
        win = (int(now) if now is not None else int(time.time())) - 30 * 86400
        cursor = await self.db.execute(
            "SELECT COUNT(*) FROM smart_messages "
            "WHERE chat_id = ? AND user_id = ? AND timestamp >= ?",
            (chat_id, int(user_id), win))
        row = await cursor.fetchone()
        return int(row[0]) if row else 0

    async def recalc_user_meta(self, chat_id: int, user_id: int, *,
                               now: int | None = None) -> int:
        """Пересчёт карточки одного юзера (удобная обёртка refresh)."""
        return await self.refresh_users_meta(chat_id, [user_id], now=now)

    async def recalc_chat_users(self, chat_id: int, *,
                                now: int | None = None) -> int:
        """Пересчёт активных участников (get_active_participants, окно 30д)
        + всех, у кого уже есть строка users_meta."""
        now = int(now) if now is not None else int(time.time())
        active = await self.get_active_participants(chat_id, now - 30 * 86400,
                                                    cap=_REFRESH_ACTIVE_CAP)
        ids = {row["user_id"] for row in active}
        ids.update(row["user_id"]
                   for row in await self.get_users_meta(chat_id))
        if not ids:
            return 0
        return await self.refresh_users_meta(chat_id, sorted(ids), now=now)

    async def _fetch_decay_ts(self, chat_id: int, win_start: int, now: int,
                              ids, limits) -> dict[int, list[int]]:
        """ts сообщений окна для decay: {user_id: [ts, ...]}. При строках
        окна > limits.relations_scan_max_rows окно сжимается вдвое (до 3
        итераций) — вклад отброшенных < 0.35 и затухает (деградация
        осознанная, spec §3.1.1)."""
        in_clause = ""
        args: list = [chat_id, win_start]
        if ids is not None:
            in_clause = " AND user_id IN (%s)" % ",".join("?" * len(ids))
            args.extend(ids)
        scan_max = int(limits["scan_max_rows"])
        length = now - win_start
        window = win_start
        for _ in range(3):
            args[1] = window
            cursor = await self.db.execute(
                "SELECT COUNT(*) FROM smart_messages "
                "WHERE chat_id = ? AND user_id IS NOT NULL AND timestamp >= ?"
                + in_clause, args)
            count = (await cursor.fetchone())[0]
            if count is not None and int(count) <= scan_max:
                break
            length = max(86400, length // 2)   # сжатие окна вдвое
            window = now - length
        cursor = await self.db.execute(
            "SELECT user_id, timestamp FROM smart_messages "
            "WHERE chat_id = ? AND user_id IS NOT NULL AND timestamp >= ?"
            + in_clause, args)
        ts_by_user: dict[int, list[int]] = {}
        async for row in cursor:
            ts_by_user.setdefault(row["user_id"], []).append(row["timestamp"])
        return ts_by_user

    # ── Epic 60 Фаза C (65.4/65.5/65.8/65.10) ─────────────────
    # Стилевые якоря, пресеты тона (user_prefs), /clear, /forget,
    # защищённые факты (protected_facts).

    async def last_bot_replies(self, chat_id: int, limit: int, now: float) -> list[str]:
        """65.4: последние (по last_used_at) НЕ протухшие ответы бота чата,
        ASC (от старейшего к свежайшему) — для <style_anchors>."""
        cursor = await self.db.execute(
            "SELECT text FROM bot_replies "
            "WHERE chat_id = ? AND last_used_at > ? "
            "ORDER BY last_used_at DESC LIMIT ?",
            (chat_id, now - self._BOT_REPLIES_TTL_SECONDS, limit),
        )
        return [row["text"] for row in (await cursor.fetchall())][::-1]

    async def get_user_tone_preset(self, chat_id: int, user_id: int) -> str | None:
        """65.8: tone_preset из user_prefs (None — нет записи)."""
        cursor = await self.db.execute(
            "SELECT tone_preset FROM user_prefs WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id),
        )
        row = await cursor.fetchone()
        return row["tone_preset"] if row is not None else None

    @_serialized_write
    async def set_user_tone_preset(self, chat_id: int, user_id: int,
                                   preset: str) -> None:
        """65.5/65.8: UPSERT tone_preset в user_prefs (/tone — единственная
        команда записи)."""
        await self.db.execute(
            "INSERT INTO user_prefs (chat_id, user_id, tone_preset) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET "
            "tone_preset = excluded.tone_preset",
            (chat_id, user_id, preset),
        )
        await self.db.commit()

    async def get_protected_facts(self, chat_id: int, user_name: str,
                                  include_chat_level: bool = True,
                                  *, user_id: int | None = None) -> list[str]:
        """65.10: защищённые факты юзера (подмешиваются в контекст; /forget
        их НЕ трогает). include_chat_level=True (default, раунд 5/T-732):
        + чат-уровневые факты (user_name IS NULL — «лор чата»), они идут
        ПЕРВЫМИ (не тонут при обрезке блока). False — старое поведение
        (только факты юзера). Порядок: чат-уровневые → ASC по created_at, id.

        P0 corrective 25.10.2026 (F5): при известном Telegram ID личные
        строки читаются по `subject_ref_id`, а строки без ID — по прежнему
        имени (fallback). После переименования свои факты не теряются."""
        where = ["chat_id = ?"]
        params: list = [chat_id]
        if user_id is not None:
            where.append("(subject_ref_id = ? "
                         "OR (subject_ref_id IS NULL AND user_name = ?))")
            params.extend([int(user_id), user_name])
            if include_chat_level:
                where[-1] = "(" + where[-1] + " OR user_name IS NULL)"
        else:
            if include_chat_level:
                where.append("(user_name = ? OR user_name IS NULL)")
            else:
                where.append("user_name = ?")
            params.append(user_name)
        cursor = await self.db.execute(
            "SELECT fact FROM protected_facts WHERE " + " AND ".join(where) +
            " ORDER BY (user_name IS NULL) DESC, created_at ASC, id ASC",
            params)
        return [row["fact"] for row in await cursor.fetchall()]

    async def _user_source_ref_id(self, chat_id: int,
                                  user_id: int | None) -> int | None:
        """`mca_source_refs.source_ref_id` для Telegram user_id (та же связка,
        что `_person_scope_clause`). Нет строки/ошибка → None (честный
        fallback на имя)."""
        if user_id is None:
            return None
        try:
            cursor = await self.db.execute(
                "SELECT source_ref_id FROM mca_source_refs WHERE "
                "store = 'telegram' AND entity_type = 'user' AND "
                "entity_id = ? AND COALESCE(chat_id, -1) = "
                "COALESCE(?, -1) LIMIT 1", (str(int(user_id)), chat_id))
            row = await cursor.fetchone()
            return int(row["source_ref_id"]) if row is not None else None
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("[database] user source_ref resolve failed",
                         exc_info=True)
            return None

    @_serialized_write
    async def clear_direct_dialogue(self, chat_id: int, target_user: str,
                                    *, target_user_id: int | None = None) -> int:
        """/clear (65.5): стереть цепочки чата (bot_replies) + graph_facts с
        origin='bot_direct_reply' AND target_user=имя юзера (+FTS-строки).
        chat_history-факты НЕ трогаем. Возвращает число удалённых фактов.

        P0 corrective 25.10.2026 (F5): при известном Telegram ID факты
        ищутся по `subject_ref_id` (source_ref_id этого uid), строки без ID —
        по прежнему имени. После переименования /clear находит старые
        записи."""
        await self.db.execute("DELETE FROM bot_replies WHERE chat_id = ?", (chat_id,))
        ref_id = await self._user_source_ref_id(chat_id, target_user_id)
        if ref_id is not None:
            where = ("chat_id = ? AND origin = 'bot_direct_reply' AND "
                     "((subject_ref_id = ?) OR "
                     "(subject_ref_id IS NULL AND target_user = ?))")
            params = (chat_id, ref_id, target_user)
        else:
            where = ("chat_id = ? AND origin = 'bot_direct_reply' AND "
                     "target_user = ?")
            params = (chat_id, target_user)
        cursor = await self.db.execute(
            "SELECT id FROM graph_facts WHERE " + where, params)
        fact_ids = [row["id"] for row in await cursor.fetchall()]
        for fact_id in fact_ids:
            await self.db.execute(
                "DELETE FROM graph_facts_fts WHERE rowid = ?", (fact_id,))
            await self.db.execute(
                "DELETE FROM graph_facts WHERE id = ?", (fact_id,))
        await self.db.commit()
        return len(fact_ids)

    @staticmethod
    def _fts_forget_query(phrase: str) -> str:
        """FTS5-prefix-запрос для /forget (прецедент build_fts_query из
        summary_memory: `"слово"*` OR …; кавычки/`*` юзера вырезаны,
        слова <2 симв. отброшены — unicode61 их не токенизирует)."""
        cleaned = []
        for word in re.findall(r"[0-9a-zа-яё]+", phrase.lower()):
            word = word.replace('"', "").replace("*", "")
            if len(word) >= 2:
                cleaned.append(f'"{word}"*')
        return " OR ".join(cleaned)

    @_serialized_write
    async def forget_direct_facts(self, chat_id: int, target_user: str,
                                  phrase: str, now_ts: int, *,
                                  target_user_id: int | None = None) -> int:
        """/forget (65.5/65.10): FTS-поиск по bot_direct_reply-фактам юзера →
        DELETE + запись в graph_fact_compressions (reason='forget').
        Защищённые факты (точное совпадение fact с protected_facts) НЕ
        удаляются. Fail-open: ошибка FTS → WARNING + 0. Возвращает число
        удалённых фактов.

        P0 corrective 25.10.2026 (F5): при известном Telegram ID scope —
        `subject_ref_id` этого uid; строки без ID — по имени (fallback)."""
        match_query = self._fts_forget_query(phrase)
        if not match_query:
            return 0
        ref_id = await self._user_source_ref_id(chat_id, target_user_id)
        if ref_id is not None:
            scope = ("AND ((f.subject_ref_id = ?) OR "
                     "(f.subject_ref_id IS NULL AND f.target_user = ?))")
            scope_params: tuple = (ref_id, target_user)
        else:
            scope = "AND f.target_user = ?"
            scope_params = (target_user,)
        try:
            cursor = await self.db.execute(
                "SELECT f.id, f.fact FROM graph_facts_fts "
                "JOIN graph_facts f ON f.id = graph_facts_fts.rowid "
                "WHERE graph_facts_fts MATCH ? AND f.chat_id = ? "
                "AND f.origin = 'bot_direct_reply' "
                f"{scope} "
                "AND (f.expires_at IS NULL OR f.expires_at > ?) "
                "AND NOT EXISTS (SELECT 1 FROM protected_facts p "
                "WHERE p.chat_id = f.chat_id AND p.user_name = f.target_user "
                "AND p.fact = f.fact)",
                (match_query, chat_id, *scope_params, now_ts),
            )
            rows = await cursor.fetchall()
        except Exception:
            logger.warning(
                "direct: /forget FTS search failed — fail-open | chat=%s",
                chat_id, exc_info=True)
            return 0
        for row in rows:
            await self.db.execute(
                "DELETE FROM graph_facts_fts WHERE rowid = ?", (row["id"],))
            await self.db.execute(
                "DELETE FROM graph_facts WHERE id = ?", (row["id"],))
            await self.log_fact_compression(
                chat_id, row["id"], row["fact"], None, "forget")
        await self.db.commit()
        return len(rows)

    # ── Раунд 4 (T-714, FR-D3, spec 3.4.5): «забудь» — user_memory ──

    @staticmethod
    def _memory_forget_words(phrase: str) -> list[str]:
        """Слова запроса «забудь»: [0-9a-zа-яё]+ из lower(phrase), длина >= 3,
        срез до 5 (AND-семантика; fail-open → [])."""
        return [
            w for w in re.findall(r"[0-9a-zа-яё]+", str(phrase or "").lower())
            if len(w) >= 3
        ][:5]

    @_serialized_write
    async def forget_memory_facts(self, chat_id: int, words: list[str],
                                  target_user: str | None = None,
                                  now_ts: int = 0) -> int:
        """«забудь» (T-714/FR-D3): ТОЛЬКО origin='user_memory'. words — слова
        запроса (>=3 симв, до 5). FTS-prefix первого слова (fail-open → 0) →
        кандидаты; Python-фильтр: КАЖДОЕ слово содержится в lower(fact) (AND).
        target_user None → весь чат; иначе — свои факты юзера (scope по
        канон-имени). Удаление: graph_facts_fts → graph_facts → best-effort
        graph_facts_vec (vec-таблицы может не быть — FTS-режим); на каждый
        удалённый факт — журнал graph_fact_compressions (reason='user_forget').
        protected_facts в выборку НЕ попадают (отдельная таблица; запрос
        ограничен origin='user_memory'). Повторный вызов безвреден.
        Граница: chat_history/bot_direct_reply/прочее НЕ трогаются."""
        if now_ts <= 0:
            now_ts = int(time.time())
        words = [w for w in (words or []) if len(w) >= 3][:5]
        if not words:
            return 0
        match_query = f'"{words[0]}"*'
        sql = (
            "SELECT f.id, f.fact FROM graph_facts_fts "
            "JOIN graph_facts f ON f.id = graph_facts_fts.rowid "
            "WHERE graph_facts_fts MATCH ? AND f.chat_id = ? "
            "AND f.origin = 'user_memory' "
            "AND (f.expires_at IS NULL OR f.expires_at > ?) ")
        params: list = [match_query, chat_id, now_ts]
        if target_user is not None:
            sql += "AND f.target_user = ? "
            params.append(target_user)
        sql += "LIMIT 500"
        try:
            cursor = await self.db.execute(sql, params)
            rows = await cursor.fetchall()
        except Exception:
            logger.warning(
                "direct: «забудь» FTS search failed — fail-open | chat=%s",
                chat_id, exc_info=True)
            return 0
        removed = 0
        for row in rows:
            fact_lower = str(row["fact"] or "").lower()
            if not all(w in fact_lower for w in words):
                continue
            await self.db.execute(
                "DELETE FROM graph_facts_fts WHERE rowid = ?", (row["id"],))
            await self.db.execute(
                "DELETE FROM graph_facts WHERE id = ?", (row["id"],))
            try:
                await self.db.execute(
                    "DELETE FROM graph_facts_vec WHERE rowid = ?", (row["id"],)
                )
            except Exception:
                pass                        # vec-таблицы может не быть (FTS-режим)
            await self.log_fact_compression(
                chat_id, row["id"], row["fact"], None, "user_forget")
            removed += 1
        await self.db.commit()
        return removed

    # ── Epic 60 Фаза B (64.1/64.2/64.6, T-462/T-463/T-467) ─────

    @staticmethod
    def _like_escape(value: str) -> str:
        """Экранирование LIKE-паттерна (ESCAPE '!')."""
        return (str(value).replace("!", "!!").replace("%", "!%").replace("_", "!_"))

    async def find_graph_fact_exact(self, chat_id: int, key: str, now_ts: int):
        """64.1: точный дубль — строка graph_facts того же чата с фактом
        's p o' или 's p o (context)', не протухшая. Возвращает row
        (id/fact/weight/status) или None."""
        pattern = self._like_escape(key) + "%"
        cursor = await self.db.execute(
            "SELECT id, fact, weight, status, expires_at FROM graph_facts "
            "WHERE chat_id = ? AND fact LIKE ? ESCAPE '!' "
            "AND (expires_at IS NULL OR expires_at > ?) "
            "ORDER BY created_at DESC LIMIT 5",
            (chat_id, pattern, now_ts),
        )
        for row in await cursor.fetchall():
            if row["fact"] == key or row["fact"].startswith(key + " ("):
                return row
        return None

    @_serialized_write
    async def confirm_graph_fact(self, fact_id: int, now_ts: int,
                                 bonus: float) -> None:
        """64.1/64.2: noop-подтверждение — weight += bonus (cap 1.0, floor
        0.1), last_confirmed_at = now, status → 'confirmed'."""
        await self.db.execute(
            "UPDATE graph_facts SET "
            "weight = MIN(MAX(weight + ?, 0.1), 1.0), "
            "last_confirmed_at = ?, status = 'confirmed' WHERE id = ?",
            (bonus, now_ts, fact_id),
        )
        await self.db.commit()

    @_serialized_write
    async def invalidate_graph_fact(self, fact_id: int, now_ts: int) -> None:
        """64.2: инвалидация (НЕ удаление) — expires_at = now; vec-строка
        удаляется (иначе KNN продолжил бы выдавать старый текст — TTL в
        vec-таблице живёт своей копией).
        B03.1 (v6.3): при memory.infinite_retention ON vec-строка СОХРАНЯЕТСЯ
        (embeddings не удаляются) — вместо DELETE её auxiliary `expires_at`
        актуализируется: свежий KNN её не выдаёт (TTL-фильтр), а архивный/
        expired-aware retrieval находит с пометкой устаревания."""
        await self.db.execute(
            "UPDATE graph_facts SET expires_at = ? WHERE id = ?",
            (now_ts, fact_id),
        )
        try:
            if await _infinite_retention_on():
                await self.db.execute(
                    "UPDATE graph_facts_vec SET expires_at = ? "
                    "WHERE rowid = ?", (now_ts, fact_id))
            else:
                await self.db.execute(
                    "DELETE FROM graph_facts_vec WHERE rowid = ?", (fact_id,))
        except Exception:
            pass                        # vec-таблицы может не быть (FTS-режим)
        await self.db.commit()

    @_serialized_write
    async def log_fact_compression(self, chat_id: int, fact_id, fact_before: str,
                                   fact_after, reason: str) -> None:
        """64.2: журнал «что во что» (supersede/сжатие/forget/conflict) —
        обратимость антиотравления. fact_id — id нового/пережившего факта."""
        await self.db.execute(
            "INSERT INTO graph_fact_compressions "
            "(chat_id, fact_id, fact_before, fact_after, reason, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (chat_id, fact_id, fact_before, fact_after, reason, time.time()),
        )
        await self.db.commit()

    async def get_graph_fact_rows(self, fact_ids: list) -> list:
        """Строки graph_facts по id (для дедупа 64.1): id/fact/status/weight/
        expires_at."""
        if not fact_ids:
            return []
        placeholders = ",".join("?" for _ in fact_ids)
        cursor = await self.db.execute(
            f"SELECT id, fact, status, weight, expires_at FROM graph_facts "
            f"WHERE id IN ({placeholders})", fact_ids,
        )
        return await cursor.fetchall()

    async def get_running_summary(self, chat_id: int, now: float) -> dict | None:
        """64.6: конспект чата (chat_running_summary) или None — нет строки.
        Раунд 8 (E4/T-806, Q11): expires_at при ЧТЕНИИ НЕ «убивает» конспект —
        lazy-DELETE по TTL убран (в тихом чате конспект живёт и остаётся в
        Global_Context; пересборка — по заполнению окна новыми сообщениями,
        триггер get_window_messages). expires_at продолжает писаться
        (диагностика/запасной механизм), колонки не меняются. Раунд 8
        (D5/T-802): SELECT несёт created_at (для логов; метке объёма нужен
        raw_count — уже был в выборке)."""
        cursor = await self.db.execute(
            "SELECT summary, window_start_ts, window_end_ts, raw_count, "
            "created_at, expires_at FROM chat_running_summary WHERE chat_id = ?",
            (chat_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        return row

    @_serialized_write
    async def upsert_running_summary(self, chat_id: int, summary: str,
                                     window_start_ts: int, window_end_ts: int,
                                     raw_count: int, created_at: float,
                                     expires_at: float) -> bool:
        """64.6: UPSERT конспекта (chat_id — PRIMARY KEY).

        Раунд 10.27 (MCA-07, ADR-1027-7 D8): при `MCA_SUMMARY_SINGLEFLIGHT_
        ENABLED` ON запись становится **high-watermark/CAS** — поздний старый
        запрос (меньший `window_end_ts`, при равенстве — меньший `raw_count`)
        НЕ перезаписывает более новую версию (A03). Возвращает True, если
        строка записана, False — если CAS её отклонил. OFF → прежний слепой
        UPSERT (паритет baseline), возвращает True."""
        params = (chat_id, summary, window_start_ts, window_end_ts, raw_count,
                  created_at, expires_at)
        if not _summary_singleflight_enabled():
            await self.db.execute(
                "INSERT INTO chat_running_summary "
                "(chat_id, summary, window_start_ts, window_end_ts, raw_count, "
                "created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET "
                "summary = excluded.summary, "
                "window_start_ts = excluded.window_start_ts, "
                "window_end_ts = excluded.window_end_ts, "
                "raw_count = excluded.raw_count, "
                "created_at = excluded.created_at, "
                "expires_at = excluded.expires_at",
                params,
            )
            await self.db.commit()
            return True
        # CAS: высокий watermark (window_end_ts, затем raw_count) побеждает.
        cursor = await self.db.execute(
            "INSERT INTO chat_running_summary "
            "(chat_id, summary, window_start_ts, window_end_ts, raw_count, "
            "created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET "
            "summary = excluded.summary, "
            "window_start_ts = excluded.window_start_ts, "
            "window_end_ts = excluded.window_end_ts, "
            "raw_count = excluded.raw_count, "
            "created_at = excluded.created_at, "
            "expires_at = excluded.expires_at "
            "WHERE excluded.window_end_ts > chat_running_summary.window_end_ts "
            "OR (excluded.window_end_ts = chat_running_summary.window_end_ts "
            "AND excluded.raw_count >= chat_running_summary.raw_count)",
            params,
        )
        written = cursor.rowcount != 0
        await self.db.commit()
        if not written:
            logger.info("[database] running summary CAS dropped (stale) | "
                        "chat_id=%s | end_ts=%s", chat_id, window_end_ts)
        return written

    # ── Уровни конспекта (Раунд 8, spec §3.E2, T-804) ─────────
    # chat_summary_levels: level 2 = «широкий фон» — сжатие ПРЕДЫДУЩЕГО level 1
    # (running_summary) тем же COMPRESS_PROMPT. msg_count_highwater защищает
    # от перезаписи более узким окном. TTL уровня не вводится (E2.4).

    async def get_summary_level(self, chat_id: int, level: int) -> dict | None:
        """E2/T-804: строка уровня конспекта (None — уровня нет)."""
        cursor = await self.db.execute(
            "SELECT summary, updated_at, msg_count_highwater "
            "FROM chat_summary_levels WHERE chat_id = ? AND level = ?",
            (chat_id, level),
        )
        return await cursor.fetchone()

    @_serialized_write
    async def upsert_summary_level(self, chat_id: int, level: int,
                                   summary: str, updated_at: float,
                                   msg_count_highwater: int) -> None:
        """E2/T-804: UPSERT уровня конспекта (PK chat_id+level)."""
        await self.db.execute(
            "INSERT INTO chat_summary_levels "
            "(chat_id, level, summary, updated_at, msg_count_highwater) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(chat_id, level) DO UPDATE SET "
            "summary = excluded.summary, "
            "updated_at = excluded.updated_at, "
            "msg_count_highwater = excluded.msg_count_highwater",
            (chat_id, level, summary, updated_at, msg_count_highwater),
        )
        await self.db.commit()

    # ── Epic 60 Фаза D (66.1–66.12, T-479…T-490) ───────────────

    async def get_graph_fact_records(self, fact_ids, status=None) -> list:
        """66.1/66.3: полные строки graph_facts по id (id/fact/origin/
        created_at/target_user/weight/status/last_confirmed_at) — для
        weight×decay-ранжирования KNN-пути в Python. status-фильтр — как в
        get_graph_fact_texts (64.2). Фаза 2 (T-759): + message_timestamp
        (рендер COALESCE делает вызывающий — _knn_graph_facts).
        F2/T-1427 (spec §4.2): + belief_meta/kind — KNN-путь различает
        архивные beliefs (status='archived_belief', пенальти) и читает
        base_weight из belief_meta при воскрешении. status=None → без
        SQL-фильтра (фильтрация статусов — на стороне вызывающего).
        B03.2 (v6.3): + expires_at — as-of-пометка архивного top-up.
        SPEECH-P0-A2: + provenance-колонки v17 (chat_id/subject_ref_id/
        speaker_author_id/assertion_kind/attribution_method/provenance_channel)
        — аддитивно, для `with_meta`-выдачи direct-RAG (`read_policy_rank`)."""
        if not fact_ids:
            return []
        placeholders = ",".join("?" for _ in fact_ids)
        sql = (f"SELECT id, fact, origin, created_at, target_user, weight, "
               f"status, last_confirmed_at, message_timestamp, belief_meta, "
               f"kind, importance, tg_message_id, forward_from, expires_at, "
               f"chat_id, subject_ref_id, speaker_author_id, assertion_kind, "
               f"attribution_method, provenance_channel "
               f"FROM graph_facts "
               f"WHERE id IN ({placeholders})")
        params: list = list(fact_ids)
        if status:
            sql += " AND status = ?"
            params.append(status)
        cursor = await self.db.execute(sql, params)
        return await cursor.fetchall()

    async def touch_graph_facts(self, fact_ids, extend_days: int,
                                direct_ttl_days, archive_ttl_days: int,
                                now_ts: int) -> int:
        """66.5 (T-483): «используется — живёт» — RAG-hit продлевает
        expires_at на extend_days, cap: не дальше created_at + 2 × базовый TTL
        (вечное протухание невозможно). Только факты с expires_at NOT NULL
        (chat_history/вечные не трогаем). Базовая TTL по origin: direct —
        direct_ttl_days (None → пропуск), архивные — archive_ttl_days.
        Обновление по id списком (батч, без write-per-read)."""
        if not fact_ids:
            return 0
        placeholders = ",".join("?" for _ in fact_ids)
        extend = extend_days * 86400.0

        async def _body(conn):
            touched = 0
            for origins, ttl_days in ((
                ("'search_fact'", "'youtube_content'", "'web_content'"),
                archive_ttl_days), (("'bot_direct_reply'",), direct_ttl_days)):
                if ttl_days in (None, 0):
                    continue
                origin_sql = ",".join(origins)
                cursor = await conn.execute(
                    f"UPDATE graph_facts SET expires_at = "
                    f"MIN(expires_at + ?, created_at + ?) "
                    f"WHERE id IN ({placeholders}) AND expires_at IS NOT NULL "
                    f"AND origin IN ({origin_sql})",
                    (extend, 2 * ttl_days * 86400.0, *fact_ids))
                touched += cursor.rowcount
            return touched

        # F0.5: сериализация + bounded retry (single-writer). commit_if —
        # baseline-паритет: коммит ТОЛЬКО если были изменения (touched > 0),
        # как в исходном коде (`if touched: commit`).
        return await self.write_transaction(
            _body, op_name="touch_graph_facts",
            commit_if=lambda touched: bool(touched))

    @_serialized_write
    async def delete_graph_fact(self, fact_id: int) -> None:
        """66.4/66.11: полное удаление факта — graph_facts_fts + vec-строка
        (rowid == fact_id) + строка graph_facts."""
        await self.db.execute(
            "DELETE FROM graph_facts_fts WHERE rowid = ?", (fact_id,))
        try:
            await self.db.execute(
                "DELETE FROM graph_facts_vec WHERE rowid = ?", (fact_id,))
        except Exception:
            pass                        # vec-таблицы может не быть (FTS-режим)
        await self.db.execute(
            "DELETE FROM graph_facts WHERE id = ?", (fact_id,))
        await self.db.commit()

    async def is_fact_protected(self, chat_id: int, fact_text: str) -> bool:
        """65.10/66.2/66.10: факт совпадает с защищённым (по тексту, чат-скоп) —
        дедуп/слияние/пересмотр его НЕ трогают."""
        cursor = await self.db.execute(
            "SELECT 1 FROM protected_facts WHERE chat_id = ? AND fact = ? LIMIT 1",
            (chat_id, fact_text))
        return await cursor.fetchone() is not None

    async def get_quota_victim(self, chat_id: int, target_user: str, quota: int,
                               now_ts: int):
        """66.4 (T-482): вытеснение — при live-фактах юзера >= quota вернуть
        самого лёгкого и старого: score = weight / (age_days + 1) MIN.
        Защищённые факты — вне кандидатов на вытеснение (65.10).
        Раунд 8 (E3/T-805): расширение защищённого множества — высоковесные
        (weight >= limits.graph_purge_protect_weight) и недавно подтверждённые
        (last_confirmed_at свежее limits.graph_purge_protect_days) тоже не
        выбираются жертвой (гейт purge/eviction spec §3.E3.2). None — квота
        не превышена / все кандидаты защищены.
        P0-квота: и счётчик, и выборка — ТОЛЬКО live ``status='confirmed'``:
        уже вытесненные (``archived_fact``) и архивные beliefs не занимают
        квоту и не выбираются повторно (иначе квота «съедала» бы архив)."""
        protect_weight = float(hot.get(
            "limits.graph_purge_protect_weight",
            settings.GRAPH_PURGE_PROTECT_WEIGHT) or 0.8)
        protect_days = int(hot.get(
            "limits.graph_purge_protect_days",
            settings.GRAPH_PURGE_PROTECT_DAYS) or 0) or 3
        protect_cutoff = now_ts - protect_days * 86400
        cursor = await self.db.execute(
            "SELECT COUNT(*) AS c FROM graph_facts "
            "WHERE chat_id = ? AND target_user = ? AND status = 'confirmed' "
            "AND (expires_at IS NULL OR expires_at > ?)",
            (chat_id, target_user, now_ts))
        if (await cursor.fetchone())["c"] < quota:
            return None
        cursor = await self.db.execute(
            "SELECT id, fact FROM graph_facts "
            "WHERE chat_id = ? AND target_user = ? AND status = 'confirmed' "
            "AND (expires_at IS NULL OR expires_at > ?) "
            "AND NOT EXISTS (SELECT 1 FROM protected_facts p "
            "WHERE p.chat_id = graph_facts.chat_id "
            "AND p.user_name = graph_facts.target_user "
            "AND p.fact = graph_facts.fact) "
            "AND NOT (weight >= ? OR "
            "(last_confirmed_at IS NOT NULL AND last_confirmed_at >= ?)) "
            "ORDER BY (weight / (((? - created_at) / 86400.0) + 1.0)) ASC, "
            "id ASC LIMIT 1",
            (chat_id, target_user, now_ts, protect_weight, protect_cutoff,
             now_ts))
        return await cursor.fetchone()

    async def archive_graph_fact_for_quota(self, fact_id: int, chat_id: int,
                                           target_user: str) -> bool:
        """P0-квота: НЕразрушающее вытеснение — ``confirmed`` →
        ``archived_fact`` вместо физического удаления.

        Единая атомарная операция через существующий ``write_transaction``
        (тот же single-writer/retry, новой блокировки/connection нет):
        условный UPDATE строки, совпадающей одновременно по
        ``id + chat_id + target_user`` (NULL-safe ``IS``: вызов с пустым
        target_user не может задеть чужие строки) и только из
        ``status='confirmed'``, и
        ровно одна запись журнала ``graph_fact_compressions``
        (``reason='quota'``, ``fact_before`` = текущий текст факта,
        ``fact_after=NULL``) коммитятся вместе либо не коммитятся вовсе
        (ошибка → rollback, частичного состояния нет).

        Ничего не удаляется физически: ни строка ``graph_facts``, ни FTS-,
        ни vec-строка, ни provenance/refs/edges — факт остаётся адресуемым и
        находится историческим копанием (``include_archived=True``), но не
        попадает в обычную выдачу (live-запросы ``confirmed``-only).

        True — строка реально перешла в архив (и журнал записан). False —
        строка уже архивная/отсутствует/чужая область (id+chat+user), БЕЗ
        второго журнала. Не общий заменитель ``delete_graph_fact``: явное
        забывание/приватность/retention остаются разрушающими."""
        async def _body(conn):
            cursor = await conn.execute(
                "UPDATE graph_facts SET status = 'archived_fact' "
                "WHERE id = ? AND chat_id = ? AND target_user IS ? "
                "AND status = 'confirmed'",
                (fact_id, chat_id, target_user))
            if cursor.rowcount != 1:
                return False
            cursor = await conn.execute(
                "SELECT fact FROM graph_facts WHERE id = ?", (fact_id,))
            row = await cursor.fetchone()
            await conn.execute(
                "INSERT INTO graph_fact_compressions "
                "(chat_id, fact_id, fact_before, fact_after, reason, "
                "created_at) VALUES (?, ?, ?, NULL, 'quota', ?)",
                (chat_id, fact_id,
                 (str(row["fact"]) if row is not None else ""), time.time()))
            return True

        return await self.write_transaction(
            _body, op_name="archive_graph_fact_for_quota", chat_id=chat_id,
            commit_if=lambda archived: bool(archived))

    async def get_live_graph_facts(self, chat_id: int, now_ts: int) -> list:
        """66.2/66.11: живые (не протухшие) confirmed-факты чата для слияния/
        пересмотра. Раунд 10.14 (F1, ADR-1014-2 D6): self-факты исключены по
        origin (собственные слова бота не «подтверждаются» слиянием).
        S10.18-35 (F5): + ``importance`` в SELECT — merge-путь (`_merge_cluster`)
        переносит F5-пенальти мета-фактов в слитую строку (кластер из фактов
        с imp<=1 → merged imp=1), а не теряет его в ``rule_importance``."""
        cursor = await self.db.execute(
            "SELECT id, fact, origin, expires_at, created_at, weight, "
            "target_user, last_confirmed_at, importance FROM graph_facts "
            "WHERE chat_id = ? AND status = 'confirmed' "
            "AND origin != 'bot_self_reply' "
            "AND (expires_at IS NULL OR expires_at > ?)",
            (chat_id, now_ts))
        return await cursor.fetchall()

    async def get_graph_chat_ids(self) -> list[int]:
        """66.11: чаты, в которых есть graph_facts (пересмотр по всем)."""
        cursor = await self.db.execute(
            "SELECT DISTINCT chat_id FROM graph_facts")
        return [row["chat_id"] for row in await cursor.fetchall()]

    async def find_exact_dup_groups(self, chat_id: int, now_ts: int) -> list:
        """66.11 (T-489): точные дубли (идентичный текст факта) живых
        confirmed-фактов чата — группы ≥2 (для склейки пересмотром).
        Раунд 10.14 (F1, ADR-1014-2 D6): self-факты исключены по origin."""
        cursor = await self.db.execute(
            "SELECT id, fact, weight, created_at FROM graph_facts "
            "WHERE chat_id = ? AND status = 'confirmed' "
            "AND origin != 'bot_self_reply' "
            "AND (expires_at IS NULL OR expires_at > ?)",
            (chat_id, now_ts))
        groups: dict[str, list] = {}
        for row in await cursor.fetchall():
            key = str(row["fact"]).casefold().strip()
            groups.setdefault(key, []).append(row)
        return [rows for rows in groups.values() if len(rows) >= 2]

    @_serialized_write
    async def purge_unconfirmed_graph_facts(self, now_ts: int,
                                            retention_days: int) -> int:
        """66.11 (T-489): выброс unconfirmed старше retention (64.2) — по всем
        чатам; vec/FTS-строки чистим вместе (иначе KNN выдавал бы текст).
        Фаза 2 (T-756, гейт G4): memory.infinite_retention ON → return 0
        без SQL. B03.5 (v6.3): per-chat override — бессрочные чаты защищены
        и в глобальном проходе."""
        if await _infinite_retention_on():
            logger.info(
                "[database] purge_unconfirmed_graph_facts skipped — "
                "memory.infinite_retention ON (T-756)")
            return 0
        cursor = await self.db.execute(
            "SELECT id, chat_id FROM graph_facts WHERE status = 'unconfirmed' "
            "AND created_at <= ?",
            (now_ts - retention_days * 86400,))
        rows = await cursor.fetchall()
        protected = await _infinite_retention_chat_ids(
            r["chat_id"] for r in rows)
        ids = [r["id"] for r in rows if r["chat_id"] not in protected]
        for fact_id in ids:
            await self.db.execute(
                "DELETE FROM graph_facts_fts WHERE rowid = ?", (fact_id,))
            try:
                await self.db.execute(
                    "DELETE FROM graph_facts_vec WHERE rowid = ?", (fact_id,))
            except Exception:
                pass
            await self.db.execute(
                "DELETE FROM graph_facts WHERE id = ?", (fact_id,))
        await self.db.commit()
        return len(ids)

    @_serialized_write
    async def trim_compression_log(self, now: float, retention_days: int) -> int:
        """66.11 (T-489): усечение graph_fact_compressions старше retention —
        лог не растёт вечно. Фаза 2 (T-756, гейт G5): memory.infinite_retention
        ON → return 0 без SQL. B03.5 (v6.3): строки бессрочных чатов
        (история версий) защищены и в глобальном проходе."""
        if await _infinite_retention_on():
            logger.info(
                "[database] trim_compression_log skipped — "
                "memory.infinite_retention ON (T-756)")
            return 0
        cutoff = now - retention_days * 86400.0
        cursor = await self.db.execute(
            "SELECT DISTINCT chat_id FROM graph_fact_compressions "
            "WHERE created_at < ?", (cutoff,))
        protected = await _infinite_retention_chat_ids(
            r["chat_id"] for r in await cursor.fetchall())
        if protected:
            placeholders = ",".join("?" for _ in protected)
            cursor = await self.db.execute(
                f"DELETE FROM graph_fact_compressions WHERE created_at < ? "
                f"AND chat_id NOT IN ({placeholders})",
                (cutoff, *protected))
        else:
            cursor = await self.db.execute(
                "DELETE FROM graph_fact_compressions WHERE created_at < ?",
                (cutoff,))
        await self.db.commit()
        return cursor.rowcount

    async def get_persona_card(self, chat_id: int, name: str, limit: int,
                               now_ts: int, *, user_id: int | None = None,
                               alias_names: tuple[str, ...] = ()
                               ) -> dict:
        """66.9 (T-487): карточка человека БЕЗ отдельной таблицы — агрегация:
        прямые факты (target_user = имя, weight DESC) + связи графа (edges по
        user-узлу с entity_name = имя, weight DESC). Без техдеталей (id/весов
        в ответе нет).

        MCA-04a FIX п.2 (spec §4.6): при `MCA_FACT_ATTRIBUTION_ENABLED` факты
        читаются субъект-ориентированно (`subject_ref_id` устойчивого ID);
        legacy-строки без `subject_ref_id` — по имени (честный unknown);
        общие знания и self-referential ответы бота исключены всегда (A85).

        RC6a (C2, 23.11.2026): facts остаются строками в прежнем порядке;
        параллельный `facts_meta` добавляет `message_timestamp`/`created_at`/
        `source_ref_id`/`tg_message_id`. `alias_names` расширяет links-поиск
        канон/алиасами, не заменяя exact `name`; только read-path."""
        scope, excl, sparams = await self._person_scope_clause(
            chat_id, name, user_id=user_id)
        cursor = await self.db.execute(
            "SELECT fact, message_timestamp, created_at, subject_ref_id, "
            "tg_message_id FROM graph_facts "
            f"WHERE chat_id = ? AND {scope} AND {excl} "
            "AND status = 'confirmed' "
            "AND (expires_at IS NULL OR expires_at > ?) "
            "ORDER BY weight DESC, created_at DESC",
            [chat_id, *sparams, now_ts])
        rows = await cursor.fetchall()
        facts = [row["fact"] for row in rows]
        facts_meta = [{
            "fact": row["fact"],
            "message_timestamp": row["message_timestamp"],
            "created_at": row["created_at"],
            # graph_facts не имеет отдельной source_ref колонки; устойчивый
            # subject_ref_id — существующая типизированная ссылка карточки.
            "source_ref_id": row["subject_ref_id"],
            "tg_message_id": row["tg_message_id"],
        } for row in rows]
        names: list[str] = []
        for value in (name, *(alias_names or ())):
            text = " ".join(str(value or "").split())
            if text and text not in names:
                names.append(text)
        names = names[:8] or [str(name or "")]
        placeholders = ",".join("?" for _ in names)
        cursor = await self.db.execute(
            "SELECT e.relation_type, "
            "e.id AS edge_id, e.fact_id, e.origin, e.weight, "
            "e.last_updated, "
            "s.entity_name AS source_name, t.entity_name AS target_name "
            "FROM edges e "
            "JOIN nodes s ON s.id = e.source_id "
            "JOIN nodes t ON t.id = e.target_id "
            "WHERE e.chat_id = ? "
            f"AND ((s.entity_name IN ({placeholders}) "
            "AND s.entity_type = 'user') "
            f"OR (t.entity_name IN ({placeholders}) "
            "AND t.entity_type = 'user')) "
            "AND e.origin != 'bot_direct_reply' "
            "AND s.origin != 'bot_direct_reply' AND t.origin != 'bot_direct_reply' "
            "ORDER BY e.weight DESC, e.id DESC LIMIT ?",
            (chat_id, *names, *names, limit))
        links = [dict(row) for row in await cursor.fetchall()]
        return {"facts": facts, "facts_meta": facts_meta, "links": links}

    async def _subject_ref_id(self, chat_id, name, *, user_id=None):
        """Устойчивый `mca_source_refs.source_ref_id` субъекта (или None).

        Nothing is guessed: ref exists only when provenance resolved the uid
        and the source ref row exists for this chat. Legacy rows are filtered
        by `target_user`/`subject_ref_id IS NULL` in the caller.
        """
        from services import mca_gates, provenance
        if not mca_gates.fact_attribution_enabled():
            return None
        if user_id is None:
            try:
                ref = await provenance.resolve_subject_ref(self, chat_id, name)
                if ref.resolution == "resolved":
                    user_id = ref.entity_id
            except Exception:
                logger.debug("[database] subject resolve failed",
                             exc_info=True)
        if user_id is None:
            return None
        try:
            cursor = await self.db.execute(
                "SELECT source_ref_id FROM mca_source_refs WHERE "
                "store = 'telegram' AND entity_type = 'user' AND "
                "entity_id = ? AND COALESCE(chat_id, -1) = "
                "COALESCE(?, -1) LIMIT 1", (str(user_id), chat_id))
            row = await cursor.fetchone()
        except Exception:
            logger.debug("[database] subject ref lookup failed", exc_info=True)
            return None
        return int(row["source_ref_id"]) if row is not None else None

    async def _person_scope_clause(self, chat_id, name, *, user_id=None):
        """Субъект-scope для чтения личных фактов (MCA-04a FIX п.2, spec §4.6).

        Возврат `(scope_sql, exclude_sql, params)`. Provenance-строки — по
        `subject_ref_id` (устойчивый ID); legacy (`subject_ref_id IS NULL`) —
        по `target_user`-имени. Общие знания (`world_knowledge`) и ответы бота
        (`bot_self_reply`) исключаются всегда (A85)."""
        ref_id = await self._subject_ref_id(chat_id, name, user_id=user_id)
        clauses = []
        params: list = []
        if ref_id is not None:
            clauses.append("subject_ref_id = ?")
            params.append(ref_id)
        clauses.append("(subject_ref_id IS NULL AND target_user = ?)")
        params.append(name)
        scope = "(" + " OR ".join(clauses) + ")"
        exclude = ("COALESCE(attribution_method, '') != 'world_knowledge' "
                   "AND COALESCE(assertion_kind, '') != 'world_knowledge' "
                   "AND COALESCE(origin, '') != 'bot_self_reply'")
        return scope, exclude, params

    async def get_user_context_facts(self, chat_id: int, target_user: str,
                                     limit: int, now_ts: int, *,
                                     user_id: int | None = None,
                                     scope: str = "operative") -> list:
        """A6/ADR-1026-18 D4 (read-only): confirmed-факты участника с
        провенанс-метаданными для envelope `get_user_context` (sources/
        confidence §3.3/D4).

        MCA-04a FIX п.2 (spec §4.6): субъект-scope по `subject_ref_id` вместо
        `target_user`-имени (устойчивый ID); legacy без `subject_ref_id` —
        по имени; `world_knowledge`/`bot_self_reply` исключены. Сортировка
        `weight DESC, created_at DESC`. Только чтение.

        VMQ-MEM-TIME (§5, уточнение владельца 10.11.2026): `scope` —
        `operative` (прежний SQL байт-в-байт: только действующее сейчас) или
        `historical` (профиль строится из НЕСКОЛЬКИХ периодов истории).
        Историческое чтение — одно чтение с оконной функцией SQLite
        (`ROW_NUMBER() OVER (PARTITION BY год …)`): не более `limit//5`
        строк на год, действующие строки впереди, год берётся из
        `message_timestamp`/`created_at`, NULL-год — отдельная последняя
        группа. `limit` НЕ растёт (бюджет envelope не расширяется),
        вытесненные квотой `archived_fact` участвуют (квота — оперативный
        набор, не граница истории). Старый SQLite без оконных функций →
        тот же контракт детерминированно в Python (bounded-чтение, без
        второго поиска).

        TIME-03 natural memory (контракт 2026-11-20 §4.4): `scope='whole'` —
        ОДИН bounded-запрос по человеку без годового partition и без
        «половины непривязанной истории»: порядок `valid_now, weight, id`,
        статусы `confirmed` + `archived_fact`. Год/период строки не решает,
        попадёт ли она в профиль. Прямой путь ответа использует именно
        `whole`; `operative`/`historical` сохраняются для прежних
        потребителей (tool-router и др.).
        """
        target = str(target_user or "").strip()
        if not target:
            return []
        scope_kind = str(scope or "").strip().lower()
        scope, exclude, sparams = await self._person_scope_clause(
            chat_id, target, user_id=user_id)
        if scope_kind == "whole":
            return await self._user_context_facts_whole(
                int(chat_id), scope, exclude, sparams, int(limit), int(now_ts))
        if scope_kind == "historical":
            return await self._user_context_facts_multiperiod(
                int(chat_id), scope, exclude, sparams, int(limit), int(now_ts))
        cursor = await self.db.execute(
            "SELECT id, fact, origin, created_at, target_user, weight, status, "
            "last_confirmed_at, tg_message_id, message_timestamp, kind, "
            "subject_ref_id, attribution_method, assertion_kind, "
            "speaker_author_id, provenance_channel "
            f"FROM graph_facts WHERE chat_id = ? AND {scope} AND {exclude} "
            "AND status = 'confirmed' "
            "AND (expires_at IS NULL OR expires_at > ?) "
            "ORDER BY weight DESC, created_at DESC LIMIT ?",
            [int(chat_id), *sparams, int(now_ts), int(limit)])
        return [dict(row) for row in await cursor.fetchall()]

    async def get_subject_profile_facts(self, chat_id: int, target_user: str,
                                        limit: int, now_ts: int, *,
                                        user_id: int | None = None,
                                        scope: str = "historical") -> list:
        """VMQ-MEM/TIME Slice B: субъектный материал НЕСКОЛЬКИХ периодов.

        Отличие от `get_user_context_facts(scope='historical')`: кроме фактов
        О субъекте (`subject_ref_id`/legacy `target_user`) читается его
        собственная атрибуция `speaker_author_id` — факты, которые человек
        сам сообщил. Это НЕ fallback `author=subject`: роль строки
        возвращается явно (`subject_role=subject|speaker`), устойчивые ссылки
        (`subject_ref_id`/`speaker_author_id`) сохраняются, а строки другого
        автора не подмешиваются.

        `historical` (default) — одно bounded-чтение с годовой квотой
        `limit//5` (та же политика §5, что у профиля): покрытие 2023/2024 не
        достигается повышением квоты или снятием возрастного штрафа.
        `archived_fact` участвует (квота — оперативный набор, не граница
        истории); expired/unconfirmed — нет. Реальные источники
        (`message_timestamp`/`created_at`, `tg_message_id`) остаются в строке.
        Read-only, без DDL и без второго поиска.

        TIME-03 natural memory (контракт 2026-11-20 §4.4): `scope='whole'` —
        ОДИН bounded-запрос (subject + speaker) без `PARTITION BY год` и без
        годовой квоты: порядок `valid_now, weight, время, id`, год строки не
        выбирает. Прямой путь ответа использует `whole`; default `historical`
        сохраняет прежних потребителей.
        """
        target = str(target_user or "").strip()
        if not target:
            return []
        limit = max(1, int(limit))
        scope_kind = str(scope or "").strip().lower()
        scope, exclude, sparams = await self._person_scope_clause(
            chat_id, target, user_id=user_id)
        ref_id = await self._subject_ref_id(chat_id, target, user_id=user_id)
        speaker_sql = ""
        params: list = []
        if user_id is not None:
            speaker_sql = " OR speaker_author_id = ?"
            params.append(int(user_id))
        year_expr = ("CAST(strftime('%Y', COALESCE(NULLIF(message_timestamp,0),"
                     "NULLIF(created_at,0)),'unixepoch') AS INT)")
        valid_now = ("CASE WHEN status='confirmed' "
                     "AND (expires_at IS NULL OR expires_at > ?) "
                     "THEN 1 ELSE 0 END")
        columns = self._USER_CONTEXT_COLUMNS
        base_where = (
            f"FROM graph_facts WHERE chat_id = ? AND (({scope}){speaker_sql}) "
            f"AND {exclude} "
            "AND ((status='confirmed' AND (expires_at IS NULL "
            "OR expires_at > ?)) OR status='archived_fact')")
        if scope_kind == "whole":
            cursor = await self.db.execute(
                f"SELECT {columns}, {year_expr} AS yr, {valid_now} AS valid_now "
                f"{base_where} "
                "ORDER BY valid_now DESC, weight DESC, "
                "COALESCE(NULLIF(message_timestamp,0), created_at) DESC, "
                "id DESC LIMIT ?",
                [int(now_ts), int(chat_id), *sparams, *params,
                 int(now_ts), int(limit)])
            rows = [dict(row) for row in await cursor.fetchall()]
            for row in rows:
                is_subject = (
                    (ref_id is not None and row.get("subject_ref_id") == ref_id)
                    or (row.get("subject_ref_id") is None
                        and str(row.get("target_user") or "") == target))
                row["subject_role"] = "subject" if is_subject else "speaker"
            return rows
        per_year = max(1, limit // 5)
        import sqlite3 as _sqlite3
        if _sqlite3.sqlite_version_info >= (3, 25):
            sql = (
                "WITH cand AS ("
                f"SELECT {columns}, {year_expr} AS yr, {valid_now} AS valid_now "
                f"{base_where}), "
                "ranked AS (SELECT *, ROW_NUMBER() OVER ("
                "PARTITION BY COALESCE(yr,0) ORDER BY valid_now DESC, "
                "weight DESC, COALESCE(NULLIF(message_timestamp,0), "
                "created_at) DESC, id DESC) AS rn FROM cand) "
                "SELECT * FROM ranked "
                "ORDER BY CASE WHEN rn <= ? THEN 0 ELSE 1 END, "
                "COALESCE(yr,0) DESC, rn LIMIT ?")
            cursor = await self.db.execute(
                sql, [int(now_ts), int(chat_id), *sparams, *params,
                      int(now_ts), int(per_year), int(limit)])
            rows = [dict(row) for row in await cursor.fetchall()]
        else:                                             # pragma: no cover
            sql = (
                f"SELECT {columns}, {year_expr} AS yr, {valid_now} AS valid_now "
                f"{base_where} "
                "ORDER BY valid_now DESC, weight DESC, "
                "COALESCE(NULLIF(message_timestamp,0), created_at) DESC, "
                "id DESC LIMIT ?")
            cursor = await self.db.execute(
                sql, [int(now_ts), int(chat_id), *sparams, *params,
                      int(now_ts), int(per_year) * max(1, limit)])
            rows = [dict(row) for row in await cursor.fetchall()]
            rank_by_year: dict = {}
            for row in rows:
                key = int(row.get("yr") or 0)
                rank_by_year[key] = rank_by_year.get(key, 0) + 1
                row["rn"] = rank_by_year[key]
            rows.sort(key=lambda row: (
                int(row.get("rn") or 0) > per_year,
                -int(row.get("yr") or 0), int(row.get("rn") or 0)))
            rows = rows[:limit]
        for row in rows:
            is_subject = (
                (ref_id is not None and row.get("subject_ref_id") == ref_id)
                or (row.get("subject_ref_id") is None
                    and str(row.get("target_user") or "") == target))
            row["subject_role"] = "subject" if is_subject else "speaker"
        return rows

    async def get_author_message_periods(self, chat_id: int, user_id: int,
                                         limit: int, *,
                                         reference_year: int | None = None,
                                         years=None) -> list:
        """VMQ-MEM/TIME Slice B: bounded сообщения АВТОРА по годам.

        Профиль человека строится не только из `graph_facts`: у известного
        автора (P1: 44 577 сообщений 2023-2024) канонический материал этих лет
        существует в `smart_messages`, даже если фактов о нём за те годы нет.
        Это чтение по ТОЧНОМУ `user_id` (не `author=subject` fallback): каждая
        строка — его собственное сообщение с `speaker_author_id=user_id`.

        P0 memory-relevance (2026-11-25): аддитивный ``years`` — явный набор
        лет ЗАПРОСА (retrieval берёт его из уже принятого периодного
        намерения). Без него — прежняя семантика профиля (три последних
        завершённых года до ``reference_year``). Чтение то же: диапазон
        индекса `(chat_id, timestamp)` + `LIMIT` годовой квоты ``limit//5``;
        ``ORDER BY timestamp DESC`` — берутся СВЕЖИЕ строки года, а не первые
        строки окна (на плотном архиве один год — это первые часы суток).
        `limit` не растёт; годовая квота та же, что у профиля. Read-only,
        без DDL."""
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return []
        limit = max(1, int(limit))
        per_year = max(1, limit // 5)
        try:
            base_year = int(reference_year) if reference_year is not None \
                else datetime.datetime.now(datetime.timezone.utc).year
        except (TypeError, ValueError):                   # pragma: no cover
            base_year = datetime.datetime.now(datetime.timezone.utc).year
        out: list = []
        explicit_years: list = []
        for value in (years or ()):
            try:
                explicit_years.append(int(value))
            except (TypeError, ValueError):
                continue
        # Три последних завершённых года до `reference_year` (2026 →
        # 2023/2024/2025), от старого к новому: профиль читает историю
        # человека, а освободившиеся слоты reply-среза должны получать
        # известные старые годы (2023/2024), а не вытеснять их самым свежим
        # завершённым годом. Прежний диапазон начинался с base_year-2 и вообще
        # не содержал 2025.
        for year in (sorted(set(explicit_years)) if explicit_years
                     else range(base_year - 3, base_year)):
            bounds = None
            try:
                start = int(datetime.datetime(
                    year, 1, 1, tzinfo=datetime.timezone.utc).timestamp())
                end = int(datetime.datetime(
                    year, 12, 31, 23, 59, 59,
                    tzinfo=datetime.timezone.utc).timestamp())
                bounds = (start, end)
            except (ValueError, OverflowError, OSError):
                continue
            cursor = await self.db.execute(
                "SELECT id, user_id, chat_id, text, timestamp, author_name, "
                "tg_message_id "
                "FROM smart_messages WHERE chat_id = ? AND user_id = ? "
                "AND timestamp >= ? AND timestamp <= ? AND text <> '' "
                "ORDER BY timestamp DESC, id DESC LIMIT ?",
                (int(chat_id), uid, bounds[0], bounds[1], per_year))
            for row in await cursor.fetchall():
                item = dict(row)
                item["fact"] = str(item.get("text") or "")
                item["message_timestamp"] = item.get("timestamp")
                item["created_at"] = item.get("timestamp")
                item["origin"] = "chat_history"
                item["speaker_author_id"] = uid
                item["subject_role"] = "speaker"
                item["authored_by_subject"] = True
                item["as_of_year"] = year
                out.append(item)
            if len(out) >= limit:
                break
        return out

    async def _user_context_facts_whole(self, chat_id: int, scope: str,
                                        exclude: str, sparams: list,
                                        limit: int, now_ts: int) -> list:
        """TIME-03 natural memory (§4.4): весь доступный профиль человека.

        Один bounded-запрос без годового partition/квоты и без добора
        «непривязанной» истории чата: только строки самого человека
        (`subject_ref_id`/legacy `target_user`), статусы `confirmed` +
        `archived_fact`, expiry соблюдается. Порядок — действующие впереди,
        затем вес и id; год не выбирает строки. `limit` остаётся прежним
        бюджетом envelope (не повышается). Read-only, без DDL.
        """
        limit = max(1, int(limit))
        valid_now = ("CASE WHEN status='confirmed' "
                     "AND (expires_at IS NULL OR expires_at > ?) "
                     "THEN 1 ELSE 0 END")
        columns = self._USER_CONTEXT_COLUMNS
        cursor = await self.db.execute(
            f"SELECT {columns}, {valid_now} AS valid_now "
            f"FROM graph_facts WHERE chat_id = ? AND {scope} AND {exclude} "
            "AND ((status='confirmed' AND (expires_at IS NULL "
            "OR expires_at > ?)) OR status='archived_fact') "
            "ORDER BY valid_now DESC, weight DESC, id DESC LIMIT ?",
            [int(now_ts), int(chat_id), *sparams, int(now_ts), int(limit)])
        return [dict(row) for row in await cursor.fetchall()]

    async def _user_context_facts_multiperiod(self, chat_id: int, scope: str,
                                              exclude: str, sparams: list,
                                              limit: int, now_ts: int) -> list:
        """Профиль нескольких периодов + честный добор без привязки (§5).

        Реальность архива (измерение на копии прод-БД 10.11.2026): старые
        `confirmed`-факты импортированы (`origin='history_import'`) БЕЗ
        `subject_ref_id`, `target_user`, `speaker_author_id` и
        `tg_message_id` — привязать их к человеку нечем (нет ни ссылки на
        сообщение, ни автора), и выдумывать принадлежность запрещено.

        Поэтому: (1) строки субъекта (`subject_ref_id`/legacy `target_user`)
        выдаются как раньше, `unattributed=0`; (2) свободные слоты
        добираются историей ЧАТА за несколько периодов с пометкой
        `unattributed=1` — потребитель обязан подать их как общий контекст
        чата, а не как сведения о человеке. Оперативный режим не затрагивается.
        """
        limit = max(1, int(limit))
        # Половина среза — собственные bound-факты субъекта (прежняя
        # семантика чтения), остальное — периоды истории чата. Без деления
        # bound-строки занимают весь срез (`bot_direct_reply` — самые
        # «тяжёлые» по весу) и профиль снова схлопывается в один год.
        person_slots = max(1, limit // 2)
        rows = await self._user_context_facts_historical(
            chat_id, scope, exclude, sparams, person_slots, now_ts)
        for row in rows:
            row["unattributed"] = 0
        free = limit - len(rows)
        if free <= 0:
            return rows
        extra = await self._user_context_facts_historical(
            chat_id, "1=1", exclude, [], free, now_ts,
            skip_ids={row.get("id") for row in rows})
        for row in extra:
            row["unattributed"] = 1
        rows.extend(extra)
        return rows

    #: Поля envelope профиля, общие для оперативного и исторического чтения.
    _USER_CONTEXT_COLUMNS = (
        "id, fact, origin, created_at, target_user, weight, status, "
        "last_confirmed_at, tg_message_id, message_timestamp, kind, "
        "subject_ref_id, attribution_method, assertion_kind, "
        "speaker_author_id, provenance_channel, expires_at")

    async def _user_context_facts_historical(self, chat_id: int, scope: str,
                                             exclude: str, sparams: list,
                                             limit: int, now_ts: int,
                                             *, skip_ids=None) -> list:
        """Профиль из нескольких периодов: годовая квота `limit//5` (§5).

        Годовая квота — ГАРАНТИЯ покрытия периодов, а не жёсткий срез: сначала
        в выдачу идут первые `limit//5` строк каждого года, затем свободные
        места добираются остальными строками (иначе профиль одного периода
        схлопывался бы до 2 строк, теряя уже известные факты).

        `skip_ids` — уже выданные строки (добор «непривязанной» истории не
        повторяет факты субъекта).
        """
        limit = max(1, int(limit))
        per_year = max(1, limit // 5)
        skip_sql = ""
        skip_params: list = []
        if skip_ids:
            ids = sorted({int(value) for value in skip_ids})
            if ids:
                skip_sql = " AND id NOT IN (" + ",".join("?" * len(ids)) + ")"
                skip_params = ids
        import sqlite3 as _sqlite3
        year_expr = ("CAST(strftime('%Y', COALESCE(NULLIF(message_timestamp,0),"
                     "NULLIF(created_at,0)),'unixepoch') AS INT)")
        valid_now = ("CASE WHEN status='confirmed' "
                     "AND (expires_at IS NULL OR expires_at > ?) "
                     "THEN 1 ELSE 0 END")
        columns = self._USER_CONTEXT_COLUMNS
        # Порядок: сначала годовая доля (rn <= per_year), затем добор; внутри —
        # действующие впереди, годы по убыванию, вес/время/id.
        order = ("ORDER BY CASE WHEN rn <= ? THEN 0 ELSE 1 END, "
                 "valid_now DESC, COALESCE(yr,0) DESC, rn")
        if _sqlite3.sqlite_version_info >= (3, 25):
            sql = (
                "WITH cand AS ("
                f"SELECT {columns}, {year_expr} AS yr, {valid_now} AS valid_now "
                f"FROM graph_facts WHERE chat_id = ? AND {scope} AND {exclude}"
                f"{skip_sql} "
                "AND ((status='confirmed' AND (expires_at IS NULL "
                "OR expires_at > ?)) OR status='archived_fact')), "
                "ranked AS (SELECT *, ROW_NUMBER() OVER ("
                "PARTITION BY COALESCE(yr,0) ORDER BY valid_now DESC, "
                "weight DESC, "
                "COALESCE(NULLIF(message_timestamp,0), created_at) DESC, "
                "id DESC) AS rn FROM cand) "
                f"SELECT * FROM ranked {order} LIMIT ?")
            cursor = await self.db.execute(
                sql, [int(now_ts), int(chat_id), *sparams, *skip_params,
                      int(now_ts), int(per_year), int(limit)])
            return [dict(row) for row in await cursor.fetchall()]
        # Degraded (SQLite < 3.25 без оконных функций): тот же контракт —
        # годовая доля и «действующее впереди» — детерминированно в Python
        # поверх bounded-чтения. Второго поиска/новых таблиц нет.
        sql = (
            f"SELECT {columns}, {year_expr} AS yr, {valid_now} AS valid_now "
            f"FROM graph_facts WHERE chat_id = ? AND {scope} AND {exclude}"
            f"{skip_sql} "
            "AND ((status='confirmed' AND (expires_at IS NULL "
            "OR expires_at > ?)) OR status='archived_fact') "
            "ORDER BY valid_now DESC, weight DESC, "
            "COALESCE(NULLIF(message_timestamp,0), created_at) DESC, id DESC "
            "LIMIT ?")
        cursor = await self.db.execute(
            sql, [int(now_ts), int(chat_id), *sparams, *skip_params,
                  int(now_ts), int(per_year) * max(1, limit)])
        rows = [dict(row) for row in await cursor.fetchall()]
        rank_by_year: dict = {}
        for row in rows:
            key = int(row.get("yr") or 0)
            rank_by_year[key] = rank_by_year.get(key, 0) + 1
            row["rn"] = rank_by_year[key]
        ordered: list = []
        for quota_pass in (True, False):
            for valid in (1, 0):
                for key in sorted(rank_by_year, reverse=True):
                    for row in rows:
                        if int(row.get("yr") or 0) != key:
                            continue
                        if int(row.get("valid_now") or 0) != valid:
                            continue
                        if (row["rn"] <= per_year) != quota_pass:
                            continue
                        ordered.append(row)
                        if len(ordered) >= limit:
                            return ordered
        return ordered

    async def get_persona_names(self, chat_id: int, now_ts: int) -> list:
        """66.9: /persona list (только админ) — имена + счётчики прямых фактов
        (живых, confirmed)."""
        cursor = await self.db.execute(
            "SELECT target_user AS name, COUNT(*) AS c FROM graph_facts "
            "WHERE chat_id = ? AND target_user IS NOT NULL "
            "AND status = 'confirmed' "
            "AND (expires_at IS NULL OR expires_at > ?) "
            "GROUP BY target_user ORDER BY name ASC",
            (chat_id, now_ts))
        return [(row["name"], row["c"]) for row in await cursor.fetchall()]

    # ── Раунд 10.20 (БЛОК 3.2/T-1896): ручные правки Досье ─────────────────
    # Аддитивные read/write над persona_dossier_overrides. Fail-open — на
    # уровне вызывающего (API) исключения → 503/деградация.

    async def get_dossier_override(self, chat_id: int, user_id: int) -> str:
        """Ручная правка досье участника (пустая строка — правок нет)."""
        cursor = await self.db.execute(
            "SELECT traits FROM persona_dossier_overrides "
            "WHERE chat_id = ? AND user_id = ?",
            (int(chat_id), int(user_id)))
        row = await cursor.fetchone()
        return str(row["traits"]) if row and row["traits"] else ""

    @_serialized_write
    async def set_dossier_override(self, chat_id: int, user_id: int,
                                   traits: str, now_ts: int) -> None:
        """Upsert ручной правки досье (id — ключ; R16)."""
        await self.db.execute(
            "INSERT OR REPLACE INTO persona_dossier_overrides "
            "(chat_id, user_id, traits, updated_at) VALUES (?, ?, ?, ?)",
            (int(chat_id), int(user_id), str(traits or ""), int(now_ts)))
        await self.db.commit()

    @_serialized_write
    async def delete_dossier_override(self, chat_id: int,
                                      user_id: int) -> None:
        """Сброс ручной правки досье участника (откат к авто-досье)."""
        await self.db.execute(
            "DELETE FROM persona_dossier_overrides "
            "WHERE chat_id = ? AND user_id = ?",
            (int(chat_id), int(user_id)))
        await self.db.commit()

    async def dossier_feed(self, limit: int = 12,
                           chat_id: int | None = None,
                           now_ts: int | None = None) -> list:
        """EVOL-007: живые confirmed-факты досье, новые первыми.

        Раньше (10.20/M3) это была случайная выборка из пула ``limit*20``.
        Виджет «Новые факты» так не может показать, когда запись появилась.
        Теперь порядок — ``created_at DESC, id DESC`` (время записи
        экстракции, не дата события). Даты не подменяются: ``message_timestamp``
        и ``last_confirmed_at`` возвращаются как есть, NULL остаётся NULL.

        chat_id None → строки всех чатов (вызывающий обязан пометить scope
        как global; эта функция scope-ярлык не выдумывает). Иначе — только
        этот чат. Популяция та же: confirmed, непустой fact, живой TTL,
        target_user задан. Ошибки доступа к БД НЕ глотаются.

        Конверт с честным пустым состоянием и датой последнего прохода —
        ``services.memory_diagnostics.new_facts_widget`` (HTTP-роут виджета
        этот конверт пока не собирает)."""
        ts = int(now_ts if now_ts is not None else time.time())
        cap = max(1, int(limit))
        sql = ("SELECT chat_id, target_user AS name, fact, id, kind, "
               "created_at, message_timestamp, last_confirmed_at "
               "FROM graph_facts "
               "WHERE target_user IS NOT NULL AND fact IS NOT NULL "
               "AND fact != '' AND status = 'confirmed' "
               "AND (expires_at IS NULL OR expires_at > ?) ")
        params: list = [ts]
        if chat_id is not None:
            sql += "AND chat_id = ? "
            params.append(int(chat_id))
        sql += "ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(cap)
        cursor = await self.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]

    # ── F8 (cognition-irony-dossier-round1013, spec §3/§6): chat_memes ──────
    # Мемы живут в ТОЙ ЖЕ graph_facts со status='chat_meme' (status без CHECK,
    # нулевой DDL). Все читающие пути со status='confirmed' их не видят —
    # «real vs meme» разделение бесплатно (spec §3).

    async def meme_exists(self, chat_id: int, target_user: str,
                          fact: str) -> bool:
        """F8: есть ли уже такой мем (`status='chat_meme'`) — идемпотентность
        повторных классификаций досье. Fail-open: ошибка → False (мем будет
        записан, дубль допустимее пропажи)."""
        cursor = await self.db.execute(
            "SELECT 1 FROM graph_facts WHERE chat_id = ? AND target_user = ? "
            "AND fact = ? AND status = 'chat_meme' LIMIT 1",
            (chat_id, target_user, fact))
        return await cursor.fetchone() is not None

    async def person_fact_exists(self, chat_id: int, fact: str,
                                 provenance_channel: str | None = None
                                 ) -> bool:
        """MCA-04a FIX п.3: есть ли уже такой личный факт Layer A
        (`status='unconfirmed'`, опционально по каналу) — идемпотентность
        повторных прогонов досье. Fail-open: ошибка → False."""
        sql = ("SELECT 1 FROM graph_facts WHERE chat_id = ? AND fact = ? "
               "AND status = 'unconfirmed' ")
        params: list = [chat_id, fact]
        if provenance_channel is not None:
            sql += "AND provenance_channel = ? "
            params.append(provenance_channel)
        sql += "LIMIT 1"
        cursor = await self.db.execute(sql, params)
        return await cursor.fetchone() is not None

    async def list_chat_memes(self, chat_id: int,
                              target_user: str | None = None,
                              limit: int = 50,
                              now_ts: int | None = None) -> list:
        """F8: мемы чата (`status='chat_meme'`), свежие первыми. target_user
        None → все мемы чата. Возвращает list[dict]: id/fact/target_user/
        created_at/weight/status (без служебных деталей), как get_rag_facts."""
        ts = int(now_ts if now_ts is not None else time.time())
        sql = ("SELECT id, fact, target_user, created_at, weight, status "
               "FROM graph_facts WHERE chat_id = ? AND status = 'chat_meme' "
               "AND (expires_at IS NULL OR expires_at > ?) ")
        params: list = [chat_id, ts]
        if target_user is not None:
            sql += "AND target_user = ? "
            params.append(target_user)
        sql += "ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(int(limit))
        cursor = await self.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]

    # ── F1 раунд 10.21 (spec §3.2.1, ADR-1021-1 §8): сгенерированный портрет
    #    Слоя Б — производная строка graph_facts.status='dossier_portrait'
    #    (нулевой DDL, v12). Статус ≠ 'confirmed' изолирует её от FTS-RAG/KNN/
    #    get_persona_card/get_persona_names/get_dream_candidates/list_chat_memes/
    #    _list_orphan_facts. Ручные persona_dossier_overrides НЕ трогаются.

    async def get_generated_dossier(self, chat_id: int,
                                    target_user: str) -> dict | None:
        """Сгенерированный портрет Слоя Б для (chat, target) или None.

        Fail-open: ошибка чтения/битый `belief_meta` → None / пустые списки.
        Возврат: {portrait, patterns, themes, generated, generator,
        updated_at}."""
        target = str(target_user or "").strip()
        if not target:
            return None
        try:
            cursor = await self.db.execute(
                "SELECT fact, belief_meta, created_at FROM graph_facts "
                "WHERE chat_id = ? AND target_user = ? "
                "AND status = 'dossier_portrait' ORDER BY id DESC LIMIT 1",
                (int(chat_id), target))
            row = await cursor.fetchone()
        except Exception:
            logger.warning(
                "[database] generated dossier read failed — fail-open | "
                "chat=%s", chat_id, exc_info=True)
            return None
        if not row:
            return None
        meta: dict = {}
        raw_meta = row["belief_meta"]
        if raw_meta:
            try:
                parsed = json.loads(raw_meta)
                if isinstance(parsed, dict):
                    meta = parsed
            except (TypeError, ValueError):
                meta = {}

        def _strings(key: str) -> list[str]:
            value = meta.get(key)
            if not isinstance(value, (list, tuple)):
                return []
            return [str(x).strip() for x in value if str(x).strip()]

        return {
            "portrait": str(row["fact"] or ""),
            "patterns": _strings("patterns"),
            "themes": _strings("themes"),
            "generated": bool(meta.get("generated")),
            "generator": meta.get("generator"),
            "updated_at": int(meta.get("updated_at")
                              or row["created_at"] or 0),
        }

    @_serialized_write
    async def upsert_generated_dossier(self, chat_id: int, target_user: str,
                                       portrait: str | None, patterns=(),
                                       themes=(), now_ts: int | None = None
                                       ) -> int:
        """Идемпотентная запись портрета Слоя Б (spec §3.2.1).

        Ровно одна строка `graph_facts.status='dossier_portrait'` на
        (chat, target): SELECT → FTS-safe UPDATE либо insert_graph_fact.
        `fact`=непустой портрет, иначе детерминированный рендер
        patterns/themes; если всё пусто — строка НЕ создаётся (0). Схема/DDL
        не меняются (v12). Возвращает id строки (0 — нечего писать).

        FIX mca-04b (инвариант 10, §8.3.3/§8.3.4): обновление НЕ стирает
        долгосрочную картину — прежний текст портрета сохраняется в
        `belief_meta.previous_text` + bounded-истории `portrait_history`
        (версионирование изменений во времени; старое место работы не
        удаляется только потому, что появилось новое). Накопленные личные
        факты (`unconfirmed` person_facts) этой функцией не трогаются."""
        from services.dossier_prompts import render_generated_portrait

        target = str(target_user or "").strip()
        if not target:
            return 0
        pat = [str(x).strip() for x in (patterns or []) if str(x).strip()]
        th = [str(x).strip() for x in (themes or []) if str(x).strip()]
        text = render_generated_portrait(portrait, pat, th)
        if not text:
            return 0
        now = int(now_ts if now_ts is not None else time.time())
        cursor = await self.db.execute(
            "SELECT id, belief_meta FROM graph_facts WHERE chat_id = ? "
            "AND target_user = ? AND status = 'dossier_portrait' "
            "ORDER BY id DESC LIMIT 1", (int(chat_id), target))
        row = await cursor.fetchone()
        if row is None:
            meta_json = json.dumps({
                "generated": True,
                "generator": "layer_b",
                "contract_version": 2,
                "patterns": pat,
                "themes": th,
                "previous_text": text,
                "updated_at": now,
            }, ensure_ascii=False)
            return await self.insert_graph_fact(
                chat_id, text, "chat_history", None, target_user=target,
                status="dossier_portrait", kind="fact", weight=0.3,
                belief_meta=meta_json)
        fact_id = int(row["id"])
        prev_meta: dict = {}
        try:
            parsed = json.loads(row["belief_meta"] or "{}")
            if isinstance(parsed, dict):
                prev_meta = parsed
        except (TypeError, ValueError):
            prev_meta = {}
        history = list(prev_meta.get("portrait_history") or [])
        prev_text = prev_meta.get("previous_text")
        if prev_text:
            history.append({"text": str(prev_text)[:400],
                            "updated_at": int(prev_meta.get("updated_at")
                                              or 0)})
        history = history[-4:]
        prev_meta.update({
            "generated": True,
            "generator": "layer_b",
            "contract_version": 2,
            "patterns": pat,
            "themes": th,
            "previous_text": text,
            "portrait_history": history,
            "updated_at": now,
        })
        meta_json = json.dumps(prev_meta, ensure_ascii=False)
        await self.db.execute(
            "DELETE FROM graph_facts_fts WHERE rowid = ?", (fact_id,))
        await self.db.execute(
            "UPDATE graph_facts SET fact = ?, belief_meta = ?, weight = ?, "
            "created_at = ? WHERE id = ?",
            (text, meta_json, 0.3, now, fact_id))
        await self.db.execute(
            "INSERT INTO graph_facts_fts(rowid, fact) VALUES (?, ?)",
            (fact_id, text))
        await self.db.commit()
        return fact_id

    # ── F5 (cognition-dashboard-round1013, spec §3.3–§3.5): read-хелперы
    #    дашборда «Осмысление» (граф/статистика/время последнего сна).
    #    Только аддитивные SELECT: ноль DDL, R16/R17-safe (id/имена/типы/
    #    счётчики — без эмбеддингов и сырых секретов). ────────────────────

    async def last_run_at(self, kinds: tuple[str, ...],
                          chat_id: int | None = None) -> int | None:
        """MAX(run_at) по выбранным kind из memory_dream_log (spec §3.2:
        last_run_at обычного/глубокого сна). kinds пусто → None."""
        if not kinds:
            return None
        placeholders = ",".join("?" for _ in kinds)
        sql = ("SELECT MAX(run_at) AS ts FROM memory_dream_log "
               "WHERE kind IN (" + placeholders + ")")
        params: list = list(kinds)
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["ts"]) if row and row["ts"] is not None else None

    async def sum_dream_tokens(self, since_ts: int,
                               chat_id: int | None = None) -> int:
        """Сумма tokens memory_dream_log за период (spec §3.2: state
        'limit_exhausted' — суточный бюджет токенов сна). Fail-safe 0."""
        sql = ("SELECT COALESCE(SUM(tokens), 0) AS t FROM memory_dream_log "
               "WHERE run_at >= ?")
        params: list = [int(since_ts)]
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        cursor = await self.db.execute(sql, params)
        row = await cursor.fetchone()
        return int(row["t"]) if row else 0

    async def _belief_participation_blob(self, chat_id: int | None) -> str:
        """Текст живых Убеждений/Парадигм чата (casefold, ё→е, '\\n'-склейка).

        F3 (ADR-1018-3 D4): узел «участвует в Убеждении/Парадигме», если его
        entity_name встречается в тексте живого belief (`kind='belief'`,
        `status='confirmed'`, `supersedes IS NULL` — заменённые не считаем).
        Живых beliefs немного → bounded-выборка; матчинг в Python (SQLite
        lower() не умеет кириллицу). B3-4: нормализуем ё→е заранее — сравнение
        идёт по ГРАНИЦАМ ТОКЕНОВ (regex в `graph_snapshot`), а не по подстроке
        (иначе «тема» матчилась бы внутри «система», «дом» — внутри
        «домашний»). Пусто/ошибка → '' (множитель ×1, fail-open).
        """
        try:
            sql = ("SELECT fact FROM graph_facts "
                   "WHERE kind = 'belief' AND status = 'confirmed' "
                   "AND supersedes IS NULL")
            params: list = []
            if chat_id is not None:
                sql += " AND chat_id = ?"
                params.append(int(chat_id))
            cursor = await self.db.execute(sql, params)
            rows = await cursor.fetchall()
        except Exception:
            logger.warning("[database] belief blob failed — ×1 (fail-open)",
                           exc_info=True)
            return ""
        return "\n".join(
            str(r["fact"] or "").casefold().replace("ё", "е") for r in rows)

    _BELIEF_WORD_RE = re.compile(r"[\wё]+")

    @classmethod
    def _belief_phrase_windows(cls, tokens: list[str],
                               lengths: set[int]) -> dict[int, set[str]]:
        """Множества непрерывных последовательностей токенов belief-блоба.

        Для каждого запрошенного числа слов строится один set за O(len(tokens)):
        проверка многословного имени становится O(1) вместо `phrase in padded`,
        которое на крупном блобе давало секунды синхронной работы в event loop.
        """
        out: dict[int, set[str]] = {}
        for k in lengths:
            if k <= 0 or k > len(tokens):
                out[k] = set()
            else:
                out[k] = {" ".join(tokens[i:i + k])
                          for i in range(len(tokens) - k + 1)}
        return out

    @classmethod
    def _belief_name_participates(cls, name: str, token_set: set[str],
                                  padded: str, *,
                                  phrase_windows: dict[int, set[str]] | None = None) -> bool:
        """S10.18-30: O(1)-аналог прежнего `re.search` по belief-блоба.

        Семантика та же (границы токенов, B3-4):
          * однословное имя — точное совпадение с токеном блоба: «тема» ⊄
            «система», «дом» ⊄ «домашний» (подстрока ×2 не даёт);
          * многословное имя (пробел/дефис/иной не-словный разделитель) —
            непрерывная последовательность его слов внутри токенов блоба.

        `name` уже casefold + ё→е; `token_set`/`padded` строятся один раз на
        весь вызов `graph_snapshot`. `phrase_windows` — индекс фраз по длине;
        без него сохранён прежний поиск по padded для прямых вызовов.
        """
        if not token_set or len(name) < 2:
            return False
        words = cls._BELIEF_WORD_RE.findall(name)
        if not words:
            return False
        if len(words) == 1:
            return name in token_set
        if phrase_windows is not None:
            return " ".join(words) in phrase_windows.get(len(words), set())
        return f" {' '.join(words)} " in padded

    async def graph_snapshot(self, chat_id: int | None = None,
                             max_nodes: int = 800,
                             max_edges: int = 2400,
                             seed_nodes: int = 150) -> dict:
        """Узлы/рёбра SQLite GraphRAG для force-directed графа (F3 —
        graph-density-scoring-stoplist, ADR-1018-3; SUPERSEDE ADR-1015-2).

        Алгоритм (read-only):
          1. Score узла = **Σ importance** инцидентных рёбер (НЕ degree):
             importance ребра = `COALESCE(graph_facts.importance, edges.weight)`
             через новый `edges.fact_id` (v10). Legacy-рёбра с NULL `fact_id`
             деградируют к повторяемости (`weight`) — не «фейковый вес», а
             честная обработка исторических данных без provenance.
          2. Сиды — топ-`seed_nodes` по `score DESC, degree DESC, id ASC`
             ПОСЛЕ фильтра STOP_LIST центров (`services.graph_stoplist`;
             периферия сохраняется) и с ×2 для узлов-участников Убеждений/
             Парадигм. Кандидатный пул для ранжирования — bounded
             `max(seed_nodes × 10, 2000)`.
          3. Все смежные сидам узлы (окрестность 1 шаг).
          4. Рёбра — только с ОБОИМИ концами внутри набора узлов (S10.13-14:
             висячих рёбер нет).
          5. Сироты (узел без рёбер внутри итоговой выборки) удаляются.
          6. Финальный cap `max_nodes`/`max_edges` — ПОСЛЕ раскрытия/очистки.

        R16: id — ключ, label — entity_name, group — entity_type, degree
        сохранён (фронт `_graphSignature`; degree — отдельная метрика, НЕ
        сортировка). `truncated` — упёрлись в cap узлов/рёбер либо отброшены
        сироты."""
        chat = int(chat_id) if chat_id is not None else None
        seed_n = max(1, int(seed_nodes))
        pool_n = max(seed_n * 10, 2000)
        scope = " AND e.chat_id = ?" if chat is not None else ""
        scope_params: list = [chat, chat] if chat is not None else []

        nwhere = ["n.entity_name IS NOT NULL", "n.entity_name != ''"]
        nparams: list = []
        if chat is not None:
            nwhere.append("n.chat_id = ?")
            nparams.append(chat)

        # (1) Кандидатный пул: score = Σ importance инцидентных рёбер.
        # Один JOIN graph_facts на направление ребра (было три прохода по
        # edges: re ×2 + imp и join re×imp по eid). Семантика тождественна:
        # degree — число инцидентных направлений, score — сумма eimp.
        score_sql = (
            "WITH re AS ("
            "  SELECT e.source_id AS nid, e.target_id AS oid,"
            "         COALESCE(f.importance, e.weight) AS eimp"
            "   FROM edges e LEFT JOIN graph_facts f ON f.id = e.fact_id"
            "   WHERE e.origin != 'bot_direct_reply'" + scope +
            "  UNION ALL"
            "  SELECT e.target_id AS nid, e.source_id AS oid,"
            "         COALESCE(f.importance, e.weight) AS eimp"
            "   FROM edges e LEFT JOIN graph_facts f ON f.id = e.fact_id"
            "   WHERE e.origin != 'bot_direct_reply'" + scope + "),"
            " deg AS (SELECT nid, COUNT(*) AS degree, SUM(eimp) AS s"
            "         FROM re GROUP BY nid)"
            " SELECT n.id AS id, n.entity_name AS label, d.degree AS degree,"
            "        d.s AS score"
            "  FROM deg d"
            "  JOIN nodes n ON n.id = d.nid"
            " WHERE " + " AND ".join(nwhere) +
            " ORDER BY d.s DESC, d.degree DESC, n.id ASC LIMIT ?")
        cursor = await self.db.execute(
            score_sql,
            scope_params + nparams + [int(pool_n)])
        rows = [dict(r) for r in await cursor.fetchall()]

        # (2) STOP_LIST центров (только сиды!) + ×2 за Убеждение/Парадигму.
        #     Ranking в Python: SQLite lower() не понижает кириллицу.
        # S10.18-30 (perf): прежде ×2-фаза делала per-node `re.search(name, blob)`
        # — доминирующая стоимость (≈176 мс на 2000 строк при blob 5 КБ; до
        # секунд при росте числа beliefs) и выполнялась в event loop на каждый
        # `GET /api/memory/graph`. Теперь токены блоба строятся ОДИН раз, а
        # проверка — O(1) на узел (границы токенов сохранены, см.
        # `_belief_name_participates`).
        belief_blob = await self._belief_participation_blob(chat)
        belief_tokens = (self._BELIEF_WORD_RE.findall(belief_blob)
                         if belief_blob else [])
        token_set = set(belief_tokens)
        padded = (" " + " ".join(belief_tokens) + " ") if belief_tokens else ""
        ranked_input = []
        phrase_lengths: set[int] = set()
        for r in rows:
            label = str(r["label"] or r["id"])
            if is_center_stopword(label):
                continue
            name = label.strip().casefold().replace("ё", "е")
            words = self._BELIEF_WORD_RE.findall(name)
            if len(words) > 1:
                phrase_lengths.add(len(words))
            ranked_input.append((r, name))
        phrase_windows = (self._belief_phrase_windows(
            belief_tokens, phrase_lengths) if phrase_lengths else None)
        ranked: list[tuple[float, int, int]] = []
        for r, name in ranked_input:
            score = float(r["score"] or 0)
            # B3-4: матч по ГРАНИЦАМ ТОКЕНОВ, не подстрокой. «тема» не должна
            # получать ×2 от «система», «дом» — от «домашний». Многословные
            # имена поддерживаются (границы `\w` на краях строки).
            if self._belief_name_participates(
                    name, token_set, padded,
                    phrase_windows=phrase_windows):
                score *= 2.0
            ranked.append((score, int(r["degree"] or 0), int(r["id"])))
        ranked.sort(key=lambda t: (-t[0], -t[1], t[2]))
        seed_ids = [t[2] for t in ranked[:seed_n]]
        if not seed_ids:
            return {"nodes": [], "edges": [], "truncated": False}

        # (3-4) Окрестность сидов + рёбра строго с обоими концами (S10.13-14).
        # Прежний adj SQL заново строил `re` по ВСЕМ рёбрам и группировал все
        # узлы только чтобы взять соседей 150 сидов. Теперь обход идёт от
        # сидов и кандидатов по индексам idx_edges_source/target, а degree
        # считается только по инцидентным кандидатам направлениям.
        seed_values = ",".join("(?)" for _ in seed_ids)
        scope_one = [chat] if chat is not None else []
        adj_sql = (
            "WITH seed(nid) AS (VALUES " + seed_values + "),"
            " nbr AS ("
            "  SELECT e.target_id AS nid FROM edges e"
            "   INDEXED BY idx_edges_source"
            "   WHERE e.source_id IN (SELECT nid FROM seed)"
            "     AND e.origin != 'bot_direct_reply'" + scope +
            "  UNION"
            "  SELECT e.source_id AS nid FROM edges e"
            "   INDEXED BY idx_edges_target"
            "   WHERE e.target_id IN (SELECT nid FROM seed)"
            "     AND e.origin != 'bot_direct_reply'" + scope + "),"
            " cand AS (SELECT nid FROM seed UNION SELECT nid FROM nbr),"
            " inc AS ("
            "  SELECT e.source_id AS nid FROM cand c"
            "   JOIN edges e INDEXED BY idx_edges_source"
            "    ON e.source_id = c.nid"
            "   WHERE e.origin != 'bot_direct_reply'" + scope +
            "  UNION ALL"
            "  SELECT e.target_id AS nid FROM cand c"
            "   JOIN edges e INDEXED BY idx_edges_target"
            "    ON e.target_id = c.nid"
            "   WHERE e.origin != 'bot_direct_reply'" + scope + "),"
            " deg AS (SELECT nid, COUNT(*) AS degree FROM inc GROUP BY nid)"
            " SELECT n.id AS id, n.entity_name AS label,"
            "        n.entity_type AS grp, deg.degree AS degree"
            "  FROM cand c"
            "  JOIN nodes n ON n.id = c.nid"
            "  LEFT JOIN deg ON deg.nid = n.id"
            " WHERE " + " AND ".join(nwhere) +
            " ORDER BY (c.nid IN (SELECT nid FROM seed)) DESC,"
            "          COALESCE(deg.degree, 0) DESC, n.id ASC LIMIT ?")
        # Текстовый порядок параметров: seed VALUES → scope ×2 в nbr →
        # scope ×2 в inc → nwhere chat → LIMIT.
        cursor = await self.db.execute(
            adj_sql,
            seed_ids + scope_one + scope_one + scope_one + scope_one
            + nparams + [int(max_nodes) + 1])
        rows = [dict(r) for r in await cursor.fetchall()]
        truncated_nodes = len(rows) > max_nodes
        rows = rows[:max_nodes]
        nodes = [{"id": int(r["id"]),
                  "label": str(r["label"] or r["id"]),
                  "group": str(r["grp"] or "topic"),
                  "degree": int(r["degree"] or 0)} for r in rows]
        node_ids = [n["id"] for n in nodes]
        if not node_ids:
            return {"nodes": [], "edges": [], "truncated": False}

        # Рёбра строго с обоими концами в наборе (S10.13-14).
        marks = ",".join("?" for _ in node_ids)
        ewhere = ["source_id IN (" + marks + ")",
                  "target_id IN (" + marks + ")",
                  "origin != 'bot_direct_reply'"]
        eparams: list = node_ids + node_ids
        if chat is not None:
            ewhere.append("chat_id = ?")
            eparams.append(chat)
        cursor = await self.db.execute(
            "SELECT source_id, target_id, relation_type, weight FROM edges "
            "WHERE " + " AND ".join(ewhere) +
            " ORDER BY weight DESC, id DESC LIMIT ?",
            eparams + [int(max_edges) + 1])
        erows = [dict(r) for r in await cursor.fetchall()]
        truncated_edges = len(erows) > max_edges
        erows = erows[:max_edges]
        edges = [{"from": int(r["source_id"]), "to": int(r["target_id"]),
                  "label": str(r["relation_type"] or ""),
                  "weight": int(r["weight"] or 1)} for r in erows]

        # Очистка сирот: узел без рёбер ВНУТРИ выборки (после edge-cap).
        edge_nodes = {e["from"] for e in edges} | {e["to"] for e in edges}
        orphans = [n for n in nodes if n["id"] not in edge_nodes]
        if orphans:
            nodes = [n for n in nodes if n["id"] in edge_nodes]

        return {"nodes": nodes, "edges": edges,
                "truncated": bool(truncated_nodes or truncated_edges
                                  or orphans)}

    async def graph_stats(self, chat_id: int | None = None) -> dict:
        """Счётчики «Интеллект и Память» (spec §3.4) + граф-статистика для
        «Модулей» (§4.4). R17-safe — только числа; chat_id=None → вся база."""

        def _scope(sql: str) -> tuple[str, list]:
            params: list = []
            if chat_id is not None:
                sql += " AND chat_id = ?"
                params.append(int(chat_id))
            return sql, params

        async def _one(sql: str, params: list) -> int:
            cursor = await self.db.execute(sql, params)
            row = await cursor.fetchone()
            return int(row["c"]) if row and row["c"] is not None else 0

        out = {"facts": 0, "beliefs": 0, "archived_beliefs": 0,
               "protected_facts": 0, "paradigms": 0, "memes": 0,
               "graph_nodes": 0, "graph_edges": 0, "relation_types": 0,
               # Раунд 10.14 (F1, spec §3.6): отдельный счётчик self-фактов
               # (мониторинг F4) — из «facts» они исключены.
               "bot_self_replies": 0}
        sql, p = _scope("SELECT COUNT(*) AS c FROM graph_facts "
                        "WHERE kind = 'fact' AND status = 'confirmed' "
                        "AND origin != 'bot_self_reply'")
        out["facts"] = await _one(sql, p)
        sql, p = _scope("SELECT COUNT(*) AS c FROM graph_facts "
                        "WHERE origin = 'bot_self_reply'")
        out["bot_self_replies"] = await _one(sql, p)
        # S10.13-6: «Убеждений» = kind='belief' без F3-парадигм (у них свой
        # счётчик `paradigms`), иначе парадигмы считались дважды.
        sql, p = _scope("SELECT COUNT(*) AS c FROM graph_facts "
                        "WHERE kind = 'belief' "
                        "AND (belief_meta IS NULL OR (belief_meta NOT LIKE ? "
                        "AND belief_meta NOT LIKE ?))")
        out["beliefs"] = await _one(
            sql, ['%"type":"paradigm"%', '%"type": "paradigm"%'] + list(p))
        # S10.13-6b: `archived_beliefs` — тот же фильтр F3-парадигм, что у
        # `beliefs`/`count_beliefs_by_status`, иначе счётчики расходятся.
        sql, p = _scope("SELECT COUNT(*) AS c FROM graph_facts "
                        "WHERE kind = 'belief' AND status = 'archived_belief' "
                        "AND (belief_meta IS NULL OR (belief_meta NOT LIKE ? "
                        "AND belief_meta NOT LIKE ?))")
        out["archived_beliefs"] = await _one(
            sql, ['%"type":"paradigm"%', '%"type": "paradigm"%'] + list(p))
        sql, p = _scope("SELECT COUNT(*) AS c FROM protected_facts WHERE 1=1")
        out["protected_facts"] = await _one(sql, p)
        out["paradigms"] = await self.count_paradigms(chat_id)
        sql, p = _scope("SELECT COUNT(*) AS c FROM graph_facts "
                        "WHERE status = 'chat_meme'")
        out["memes"] = await _one(sql, p)
        # Граф-статистика (узлы/рёбра/типы связей) — для «Модулей».
        nwhere = "WHERE entity_name IS NOT NULL AND entity_name != ''"
        nparams: list = []
        if chat_id is not None:
            nwhere += " AND chat_id = ?"
            nparams.append(int(chat_id))
        out["graph_nodes"] = await _one("SELECT COUNT(*) AS c FROM nodes "
                                        + nwhere, nparams)
        ewhere = "WHERE origin != 'bot_direct_reply'"
        eparams: list = []
        if chat_id is not None:
            ewhere += " AND chat_id = ?"
            eparams.append(int(chat_id))
        out["graph_edges"] = await _one("SELECT COUNT(*) AS c FROM edges "
                                        + ewhere, eparams)
        out["relation_types"] = await _one(
            "SELECT COUNT(DISTINCT relation_type) AS c FROM edges " + ewhere,
            eparams)
        return out