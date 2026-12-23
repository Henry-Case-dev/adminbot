"""Раунд 10.27 (MCA Wave 0 — остаток, `mca-17a-observability-core`) — реестр
процессов §27.1 и контракты pipeline-version §27.4.

**Code-declared (ADR-1027-8 D1).** Единственный источник правды — этот модуль;
доменная таблица `mca_process_registry` НЕ создаётся (вторая копия в БД
дрейфует от кода и нарушает REUSE). Viewer получает реестр из code-контракта
через read-only API.

Реестр сверяется с фактическими handlers/workers/расписаниями/инструментами/
путями отправки. Runtime-статус (`implemented`/`disabled`/`not_run`/
`not_instrumented`) вычисляется **при чтении** из декларации + резолва
kill-switch per-call + наличия событий/стадий. «Новый процесс без
наблюдаемости = незавершённая интеграция».

REUSE: стадии/виджет-ID закрытых фич (`mca-03`/`mca-02`/`mca-04a`/`mca-07`)
регистрируются ссылками на их уже существующие события (без переизобретения).
Процессы будущих фич присутствуют как `not_run`/`not_instrumented` до
реализации.

Kill-switch: `MCA_PROCESS_REGISTRY_ENABLED` (default ON, master-aware).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from services import mca_gates

logger = logging.getLogger(__name__)

# ── статусы регистрации (§4.1) ──────────────────────────────────────────────
STATUS_IMPLEMENTED = "implemented"
STATUS_DISABLED = "disabled"
STATUS_NOT_RUN = "not_run"
STATUS_NOT_INSTRUMENTED = "not_instrumented"
REGISTRATION_STATUSES = frozenset({
    STATUS_IMPLEMENTED, STATUS_DISABLED, STATUS_NOT_RUN, STATUS_NOT_INSTRUMENTED,
})

# Режимы триггера (§4.1).
TRIGGER_KINDS = frozenset({
    "per_message", "schedule", "on_write", "per_request", "manual",
    "background", "event", "on_demand",
})

# Виджеты (REUSE widget-map/`_TAB_BY_GROUP`; не-UI — явный маркер).
WIDGET_NONE = "—"


@dataclass(frozen=True)
class ProcessDefinition:
    """Запись реестра §27.1: фактический процесс из кода."""

    process_id: str
    version: str
    purpose: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    stages: tuple[str, ...]
    branches: tuple[str, ...] = ()
    trigger_kind: str = "background"
    schedule: str = ""
    settings_ref: tuple[str, ...] = ()
    state_source: tuple[str, ...] = ()
    recovery_ops: tuple[str, ...] = ()
    widget_id: str = WIDGET_NONE
    stages_to_events: dict = field(default_factory=dict)
    instrumentation: tuple[str, ...] = ()
    owner_feature: str = ""
    enabled_gate: str = ""      # имя kill-switch процесса ("" = всегда активен)
    event_names: tuple[str, ...] = ()
    note: str = ""

    @property
    def declared_instrumented(self) -> bool:
        return bool(self.instrumentation and self.event_names)


@dataclass(frozen=True)
class PipelineStageSpec:
    """Стадия pipeline-version (§4.4): имя + обязательность + тип + fallback."""

    name: str
    required: bool = True
    stage_type: str = "generic"   # generic|llm|video|archive
    has_fallback: bool = False


@dataclass(frozen=True)
class PipelineVersion:
    """Контракт pipeline-version: стадии + ветви (§4.4/D5)."""

    pipeline_type: str
    version: str
    stages: tuple[PipelineStageSpec, ...]

    def stage(self, name: str) -> PipelineStageSpec | None:
        for s in self.stages:
            if s.name == name:
                return s
        return None

    @property
    def required_stages(self) -> tuple[str, ...]:
        return tuple(s.name for s in self.stages if s.required)

    @property
    def optional_stages(self) -> tuple[str, ...]:
        return tuple(s.name for s in self.stages if not s.required)


# ── контракты pipeline-version (§4.4) ───────────────────────────────────────

PIPELINE_VERSIONS: dict[tuple[str, str], PipelineVersion] = {}


def _register_pipeline(pv: PipelineVersion) -> None:
    PIPELINE_VERSIONS[(pv.pipeline_type, pv.version)] = pv


# `direct.reply` — прямой ответ (decision → tool chain → память → lesson).
_register_pipeline(PipelineVersion(
    pipeline_type="direct.reply",
    version="1",
    stages=(
        PipelineStageSpec("queued", required=True, stage_type="generic"),
        PipelineStageSpec("retrieval", required=False, stage_type="llm",
                          has_fallback=True),
        PipelineStageSpec("decision", required=True, stage_type="llm"),
        PipelineStageSpec("tools", required=False, stage_type="llm",
                          has_fallback=True),
        PipelineStageSpec("llm", required=True, stage_type="llm"),
        PipelineStageSpec("write", required=True, stage_type="generic"),
        PipelineStageSpec("deliver", required=True, stage_type="generic"),
    ),
))

# `archive.rebuild` — длительный архивный job (root + batch).
_register_pipeline(PipelineVersion(
    pipeline_type="archive.rebuild",
    version="1",
    stages=(
        PipelineStageSpec("queued", required=True),
        PipelineStageSpec("batch", required=True, stage_type="archive"),
        PipelineStageSpec("finalize", required=True),
    ),
))

# `summary.window` — окно/сводка.
_register_pipeline(PipelineVersion(
    pipeline_type="summary.window",
    version="1",
    stages=(
        PipelineStageSpec("queued", required=True),
        PipelineStageSpec("collect", required=True),
        PipelineStageSpec("summarize", required=True, stage_type="llm"),
        PipelineStageSpec("persist", required=True),
        PipelineStageSpec("publish", required=False, stage_type="generic",
                          has_fallback=True),
    ),
))

# `sleep.deep` — ночной глубокий сон (mca-06, ADR-1028-9 D11): стадии
# «собрать пакет → якоря/мост → LLM → запись парадигм». LLM-стадия допускает
# законную длительность (progress-stall по типу, §8.5).
_register_pipeline(PipelineVersion(
    pipeline_type="sleep.deep",
    version="1",
    stages=(
        PipelineStageSpec("queued", required=True),
        PipelineStageSpec("collect", required=True),
        PipelineStageSpec("anchors", required=True),
        PipelineStageSpec("bridge", required=True, stage_type="llm"),
        PipelineStageSpec("write", required=True),
    ),
))

# `random.uses` — применения случайности (mca-10b, ADR-1028-17 D12):
# стадии = lifecycle §14.5 (выбор ≠ вердикт; `selected` ≠ публикация).
_register_pipeline(PipelineVersion(
    pipeline_type="random.uses",
    version="1",
    stages=(
        PipelineStageSpec("candidate", required=True),
        PipelineStageSpec("selected", required=True),
        PipelineStageSpec("checking", required=True),
        PipelineStageSpec("accepted", required=False, has_fallback=True),
        PipelineStageSpec("rejected", required=False),
        PipelineStageSpec("deferred", required=False, has_fallback=True),
        PipelineStageSpec("failed", required=False),
    ),
))


def get_pipeline(pipeline_type: str, version: str | None = None
                 ) -> PipelineVersion | None:
    """Контракт pipeline-version (последний доступный, если version=None)."""
    if version is not None:
        return PIPELINE_VERSIONS.get((pipeline_type, str(version)))
    candidates = [pv for (pt, _), pv in PIPELINE_VERSIONS.items()
                  if pt == pipeline_type]
    if not candidates:
        return None
    return max(candidates, key=lambda pv: str(pv.version))


def known_pipeline_types() -> tuple[str, ...]:
    return tuple(sorted({pt for (pt, _) in PIPELINE_VERSIONS}))


# ── обязательный минимум реестра (§4.2; Builder сверяет построчно) ──────────
# `event_names`/`stages_to_events` указывают ТОЛЬКО фактически эмитируемые
# имена событий `mca_events` (реальная сверка — регресс-тест
# `test_registry_event_names_exist_in_code`). Процессы без подключённого к
# `mca_events` инструментирования честно помечаются пустыми
# `instrumentation`/`event_names` → runtime-статус `not_instrumented`
# (§27.1: отсутствие данных не выдаётся за норму; имя события не выдумывается).

PROCESS_REGISTRY: tuple[ProcessDefinition, ...] = (
    # ── mca-03: идентичность сообщений (реальные события message_identity.py) ─
    ProcessDefinition(
        process_id="ingestion.live", version="1",
        purpose="Приём живых сообщений из чата в хранилище памяти",
        inputs=("telegram update",), outputs=("smart_messages",),
        stages=("receive", "identity", "persist"),
        trigger_kind="per_message", schedule="по сообщению",
        settings_ref=("MCA_MESSAGE_IDENTITY_ENABLED",),
        state_source=("smart_messages", "message_source_records"),
        recovery_ops=("resume_stream",),
        widget_id="Приём/импорт/редакции",
        stages_to_events={"persist": "ingestion_live"},
        instrumentation=("persist",),
        owner_feature="mca-03",
        enabled_gate="MCA_MESSAGE_IDENTITY_ENABLED",
        event_names=("ingestion_live",),
        note="mca-17 (handlers/summary._emit_ingest): терминалы success/"
             "failed после persist — notable-only, горячего пути start нет "
             "(R17: id/длительность/коды, тексты не переносятся)",
    ),
    ProcessDefinition(
        process_id="ingestion.import", version="1",
        purpose="Импорт истории из экспорта (парсер → LLM-worker → загрузка)",
        inputs=("export file",), outputs=("smart_messages",),
        stages=("parse", "extract", "load"),
        trigger_kind="manual",
        settings_ref=("IMPORT_RETENTION_ENABLED",),
        state_source=("import_checkpoints", "task_jobs"),
        recovery_ops=("resume_checkpoint",),
        widget_id="Приём/импорт/редакции",
        stages_to_events={"load": "import_history_batch"},
        instrumentation=("load",),
        owner_feature="mca-03",
        event_names=("import_history_batch", "import_history_fts"),
        note="mca-17 (tools/history_import/loader._emit_import): "
             "import_history_batch — notable-only failed; import_history_fts "
             "— терминал импорта (silent при dry_run / success / failed)",
    ),
    ProcessDefinition(
        process_id="identity.resolve", version="1",
        purpose="Каноническая идентичность (chat_id, tg_message_id) и редакции",
        inputs=("message",), outputs=("message_revisions",),
        stages=("resolve", "version", "migrate"),
        trigger_kind="on_write",
        settings_ref=("MCA_MESSAGE_REVISION_TRACKING_ENABLED",),
        state_source=("smart_messages", "message_revisions"),
        recovery_ops=("recompute_identity",),
        widget_id="Идентичность и адресаты",
        stages_to_events={"version": "message_revision",
                          "migrate": "message_identity_migration"},
        instrumentation=("version", "migrate"),
        owner_feature="mca-03",
        enabled_gate="MCA_MESSAGE_IDENTITY_ENABLED",
        event_names=("message_revision", "message_identity_migration"),
    ),
    ProcessDefinition(
        process_id="chat.lifecycle", version="1",
        purpose="Миграции/жизненный цикл чата (смена chat_id и т.п.)",
        inputs=("event",), outputs=("chat_id_migrations",),
        stages=("detect", "migrate"),
        trigger_kind="event",
        settings_ref=("MCA_MESSAGE_IDENTITY_ENABLED",),
        state_source=("smart_messages", "chat_id_migrations"),
        recovery_ops=("reconcile",),
        widget_id="Приём/импорт",
        owner_feature="mca-03",
        enabled_gate="MCA_MESSAGE_IDENTITY_ENABLED",
        stages_to_events={"migrate": "chat_id_migration"},
        instrumentation=("migrate",),
        event_names=("chat_id_migration",),
        note="mca-17 (handlers/chat_lifecycle._emit_lifecycle): терминал "
             "success/failed записи chat_id_migrations при "
             "migrate_to_chat_id",
    ),
    # ── процессы памяти/сводок (инструментирование mca_events не подключено) ──
    ProcessDefinition(
        process_id="summary.window", version="1",
        purpose="Накопление окна сообщений и построение running-summary",
        inputs=("smart_messages",), outputs=("chat_running_summary",),
        stages=("collect", "summarize", "persist"),
        trigger_kind="schedule", schedule="по давлению окна",
        settings_ref=("CHAT_RUNNING_SUMMARY_ENABLED",),
        state_source=("chat_running_summary",),
        recovery_ops=("rebuild_window",),
        widget_id="Окно/summary",
        stages_to_events={"collect": "SUMMARY_WINDOW_BUILD",
                          "summarize": "SUMMARY_WINDOW_BUILD",
                          "persist": "SUMMARY_WINDOW_BUILD"},
        instrumentation=("collect", "summarize", "persist"),
        owner_feature="summary",
        event_names=("SUMMARY_WINDOW_BUILD",),
        note="mca-17 (summary_memory._emit_mca): run-событие окна — start + "
             "терминалы success / skipped (summary_stale_dropped, "
             "parse_error, no_new_contribution) / failed (model_unavailable, "
             "unexpected)",
    ),
    ProcessDefinition(
        process_id="summary.hybrid", version="1",
        purpose="Гибридные уровни сводок (L1-кластеризация → L2-писатель)",
        inputs=("smart_messages",), outputs=("chat_summary_levels",),
        stages=("filter", "l1", "l2", "format"),
        trigger_kind="schedule", schedule="по давлению",
        settings_ref=("SUMMARY_FILTER_ENABLED", "SUMMARY_HYBRID_L2_ENABLED"),
        state_source=("chat_summary_levels",),
        recovery_ops=("rebuild_level",),
        widget_id="Summary Hybrid",
        stages_to_events={"filter": "SUMMARY_SOURCE_WINDOW",
                          "l1": "SUMMARY_L1_STAGE",
                          "l2": "SUMMARY_L2_STAGE",
                          "format": "SUMMARY_TEXT_READY"},
        instrumentation=("filter", "l1", "l2", "format"),
        owner_feature="summary",
        enabled_gate="SUMMARY_HYBRID_L2_ENABLED",
        event_names=("SUMMARY_RUN_START", "SUMMARY_SOURCE_WINDOW",
                     "SUMMARY_SOURCE_WINDOW_READY",
                     "SUMMARY_CAPACITY_RESOLVED",
                     "SUMMARY_EXECUTION_MODE_SELECTED", "SUMMARY_SEGMENT_PLAN",
                     "SUMMARY_SEGMENT_RESULT", "SUMMARY_SEGMENT_LEDGER",
                     "SUMMARY_L1_STAGE", "SUMMARY_L2_STAGE",
                     "SUMMARY_L2_REVIEW", "SUMMARY_LEGACY_FALLBACK",
                     "SUMMARY_L1_ACTIVITY", "SUMMARY_WRITER_ACTIVITY",
                     "SUMMARY_LLM_SUPERVISOR", "SUMMARY_TEXT_READY",
                     "SUMMARY_REVISION_RESULT", "SUMMARY_RUN_DONE"),
        note="mca-17: единая точка эмиссии текстовой ветки — pipeline_events."
             "py (EV_*-константы, fail-open _emit → mca_trace.emit_stage): "
             "run-обрамление, окно/сегменты, l1/l2/review, liveness "
             "(L1_ACTIVITY/WRITER_ACTIVITY), LLM_SUPERVISOR, legacy-fallback; "
             "mca07_summary — стадия retrieval-контура, сюда не относится",
    ),
    ProcessDefinition(
        process_id="facts.extract", version="1",
        purpose="Извлечение фактов из истории в граф памяти",
        inputs=("messages",), outputs=("graph_facts",),
        stages=("extract", "persist"),
        trigger_kind="background", schedule="очередь",
        settings_ref=("GRAPH_RAG_ENABLED",),
        state_source=("graph_facts",),
        recovery_ops=("reprocess_batch",),
        widget_id="Факты/граф",
        stages_to_events={"extract": "FACTS_EXTRACT"},
        instrumentation=("extract",),
        owner_feature="factext",
        event_names=("FACTS_EXTRACT",),
        note="mca-17 (summary_memory._emit_mca): start + терминалы success / "
             "skipped (disabled, validation_failed, parse_error, "
             "no_new_contribution) / failed (model_unavailable)",
    ),
    ProcessDefinition(
        process_id="dossier.rebuild", version="2",
        purpose="Полная пересборка/исправление досье: full rebuild (keyset), "
                "backfill архива, реклассификация, staging-активация, каскад",
        inputs=("smart_messages", "graph_facts",),
        outputs=("graph_facts", "mca_dossier_generations",
                 "mca_dossier_staging_items",),
        stages=("snapshot", "extract", "synthesize", "activate", "cascade",
                "finalize"),
        trigger_kind="manual", schedule="по кнопке + фоновый backfill",
        settings_ref=("DOSSIER_REBUILD_UI_ENABLED",
                      "MCA_DOSSIER_REBUILD_ENABLED",
                      "MCA_DOSSIER_STAGING_ACTIVATION_ENABLED",
                      "MCA_DOSSIER_BACKGROUND_PASS_ENABLED",
                      "MCA_DOSSIER_RECLASSIFY_ENABLED"),
        state_source=("DossierRebuildJobStore", "task_jobs",
                      "mca_dossier_generations"),
        recovery_ops=("resume_checkpoint", "rollback_snapshot",
                      "reactivate_generation"),
        widget_id="Досье/архив",
        owner_feature="dossier",
        stages_to_events={"extract": "dossier_rebuild",
                          "cascade": "dossier_cascade"},
        instrumentation=("extract", "cascade"),
        event_names=("dossier_rebuild", "dossier_cascade"),
        enabled_gate="MCA_DOSSIER_REBUILD_ENABLED",
        note="mca-04b (ADR-1027-9): инструментирование dossier_rebuild/"
             "dossier_cascade (start+терминальный outcome, reason_code); "
             "прогресс — progress_cb + job-store (batch-состояния "
             "queued/running/paused/interrupted/failed/completed)",
    ),
    # ── mca-04a: provenance (реальное событие memory_provenance) ─────────────
    ProcessDefinition(
        process_id="provenance.record", version="1",
        purpose="Типизированные ссылки на источник и связь «объект↔источник»",
        inputs=("fact/message",), outputs=("mca_source_refs",),
        stages=("record", "link", "status"),
        trigger_kind="on_write",
        settings_ref=("MCA_PROVENANCE_ENABLED",),
        state_source=("mca_source_refs", "mca_evidence_links",
                      "mca_provenance_status"),
        recovery_ops=("reconstruct",),
        widget_id="Provenance",
        stages_to_events={"record": "memory_provenance"},
        instrumentation=("record",),
        owner_feature="mca-04a",
        enabled_gate="MCA_PROVENANCE_ENABLED",
        event_names=("memory_provenance",),
    ),
    ProcessDefinition(
        process_id="embeddings.index", version="1",
        purpose="Генерация/кэширование эмбеддингов и реестр поколений индекса",
        inputs=("text",), outputs=("embedding_cache",),
        stages=("embed", "index", "generation"),
        trigger_kind="on_write",
        settings_ref=("MCA_RETRIEVAL_CONTEXT_ENABLED", "EMBED_CACHE_ENABLED"),
        state_source=("embedding_cache", "mca_embedding_index_generations"),
        recovery_ops=("rebuild_index",),
        widget_id="Embeddings/индексы",
        stages_to_events={"embed": "EMBED_API_FAILED",
                          "generation": "EMBEDDING_GENERATION_BUILD_START"},
        instrumentation=("embed", "generation"),
        owner_feature="mca-07",
        enabled_gate="MCA_RETRIEVAL_CONTEXT_ENABLED",
        event_names=("EMBED_API_FAILED", "EMBED_API_DEFERRED",
                     "EMBEDDING_GENERATION_BUILD_START",
                     "EMBEDDING_GENERATION_PROGRESS",
                     "EMBEDDING_GENERATION_VALIDATED",
                     "EMBEDDING_GENERATION_ACTIVATED",
                     "EMBEDDING_GENERATION_FAILED"),
        note="mca-17: embed-путь summary_memory (EMBED_API_FAILED — failed, "
             "EMBED_API_DEFERRED — skipped/deferred) + поколения индекса "
             "graphrag_rebuild (BUILD_START/PROGRESS/VALIDATED/ACTIVATED/"
             "FAILED; PAUSED — silent-ветка вне декларации); mca07_* — "
             "стадии retrieval-контура",
    ),
    # ── mca-07: retrieval (реальные события mca07_<stage>) ──────────────────
    ProcessDefinition(
        process_id="retrieval.query", version="1",
        purpose="Единый retrieval-контракт: сбор EvidenceBundle по запросу",
        inputs=("query",), outputs=("EvidenceBundle",),
        stages=("channels", "rerank", "bundle", "budget"),
        trigger_kind="per_request",
        settings_ref=("MCA_RETRIEVAL_CONTEXT_ENABLED",
                      "MCA_TYPED_RERANKER_ENABLED",
                      "MCA_ADAPTIVE_CONTEXT_BUDGET_ENABLED"),
        state_source=("in-memory bundle", "mca_source_refs"),
        recovery_ops=("fallback_channels",),
        widget_id="Retrieval/RAG",
        stages_to_events={"channels": "mca07_retrieval",
                          "rerank": "mca07_reranker",
                          "bundle": "mca07_bundle",
                          "budget": "mca07_budget"},
        instrumentation=("channels", "rerank", "bundle", "budget"),
        owner_feature="mca-07",
        enabled_gate="MCA_RETRIEVAL_CONTEXT_ENABLED",
        event_names=("mca07_retrieval", "mca07_reranker", "mca07_bundle",
                     "mca07_budget"),
    ),
    ProcessDefinition(
        process_id="nostalgia.run", version="1",
        purpose="Ностальгические подборки по истории чата",
        inputs=("graph_facts",), outputs=("nostalgia_posts",),
        stages=("select", "render"),
        trigger_kind="schedule",
        settings_ref=("NOSTALGIA_ENABLED",),
        state_source=("task_jobs", "graph_facts"),
        recovery_ops=("resume_job",),
        widget_id="Ностальгия",
        stages_to_events={"select": "nostalgia_run", "render": "nostalgia_run"},
        instrumentation=("select", "render"),
        owner_feature="nostalgia", enabled_gate="NOSTALGIA_ENABLED",
        event_names=("nostalgia_run",),
        note="mca-17 (nostalgia_worker._emit): start + терминалы success/"
             "skipped/failed (reason_code)",
    ),
    ProcessDefinition(
        process_id="lore.compile", version="1",
        purpose="Компиляция эпизодов/лора из истории",
        inputs=("smart_messages",), outputs=("lore_stories",),
        stages=("select", "compile", "persist"),
        trigger_kind="schedule",
        settings_ref=("LORE_COMPILER_ENABLED", "LORE_WORKER_ENABLED"),
        state_source=("lore_stories",),
        recovery_ops=("resume_job",),
        widget_id="Эпизоды/lore",
        stages_to_events={"select": "lore_compile", "compile": "lore_compile",
                          "persist": "lore_compile"},
        instrumentation=("select", "compile", "persist"),
        owner_feature="lore", enabled_gate="LORE_WORKER_ENABLED",
        event_names=("lore_compile",),
        note="mca-17 (lore_worker._emit): start + терминалы success/skipped/"
             "failed (reason_code)",
    ),
    ProcessDefinition(
        process_id="sleep.dream", version="1",
        purpose="Ночная обработка убеждений на основе памяти",
        inputs=("graph_facts",), outputs=("graph_facts(derived_belief)",),
        stages=("collect", "dream", "persist"),
        trigger_kind="schedule",
        settings_ref=("DREAM_ENABLED",),
        state_source=("task_jobs",),
        recovery_ops=("resume_job",),
        widget_id="Сон/убеждения",
        stages_to_events={"collect": "sleep_dream", "dream": "sleep_dream",
                          "persist": "sleep_dream"},
        instrumentation=("collect", "dream", "persist"),
        owner_feature="dream", enabled_gate="DREAM_ENABLED",
        event_names=("sleep_dream",),
        note="mca-17 (dream_worker._emit): start + терминалы (stats-aware "
             "outcome/reason_code)",
    ),
    ProcessDefinition(
        process_id="sleep.deep", version="1",
        purpose="Глубокий сон: парадигмы/самоосмысление",
        inputs=("graph_facts",), outputs=("paradigms",),
        stages=("collect", "anchors", "bridge", "write"),
        trigger_kind="schedule",
        settings_ref=("DEEP_SLEEP_ENABLED", "MCA_DREAM_RUN_REPORTS_ENABLED"),
        state_source=("mca_pipeline_runs", "memory_dream_log"),
        recovery_ops=("resume_job",),
        widget_id="Глубокий сон/парадигмы",
        stages_to_events={"collect": "DREAM_DEEP_RUN",
                          "anchors": "DREAM_DEEP_RUN",
                          "bridge": "DREAM_DEEP_RUN",
                          "write": "DREAM_DEEP_RUN"},
        instrumentation=("collect", "anchors", "bridge", "write"),
        owner_feature="dream", enabled_gate="DEEP_SLEEP_ENABLED",
        event_names=("DREAM_DEEP_RUN",),
        note="mca-06 (ADR-1028-9 D11): run-строка на каждый запуск + "
             "span-события стадий (v19/v25); OFF `MCA_DREAM_RUN_REPORTS_ENABLED` "
             "→ только `_trace_deep`/лог, реестр честный `not_run`",
    ),
    ProcessDefinition(
        process_id="persona.traits", version="1",
        purpose="Черты личности/интересы бота",
        inputs=("memory",), outputs=("persona_*",),
        stages=("derive", "persist"),
        trigger_kind="on_demand",
        settings_ref=("PERSONA_ENABLED",),
        state_source=("persona_*",),
        recovery_ops=("recompute",),
        widget_id="Личность/интересы",
        stages_to_events={"derive": "persona_traits", "persist":
                          "persona_traits"},
        instrumentation=("derive", "persist"),
        owner_feature="persona", enabled_gate="PERSONA_ENABLED",
        event_names=("persona_traits",),
        note="mca-17 (dream_worker._emit, шаг persona-traits): start + "
             "терминалы (stats-aware outcome/reason_code)",
    ),
    ProcessDefinition(
        process_id="anticliche.run", version="1",
        purpose="Анти-клише: подбор свежих формулировок",
        inputs=("chat context",), outputs=("anticliche_cache",),
        stages=("detect", "generate", "persist"),
        trigger_kind="schedule",
        settings_ref=("DYNAMIC_ANTICLICHE_ENABLED",),
        state_source=("anticliche_cache",),
        recovery_ops=("recompute",),
        widget_id="Анти-клише",
        stages_to_events={"detect": "anticliche_run",
                          "generate": "anticliche_run",
                          "persist": "anticliche_run"},
        instrumentation=("detect", "generate", "persist"),
        owner_feature="anticliche", enabled_gate="DYNAMIC_ANTICLICHE_ENABLED",
        event_names=("anticliche_run",),
        note="mca-17 (anticliche_worker._emit): start + терминалы success/"
             "skipped/failed (reason_code); agentic_events — отдельный "
             "контракт ExecutionGraph",
    ),
    ProcessDefinition(
        process_id="goodmorning.run", version="1",
        purpose="Планировщик утренних сообщений",
        inputs=("schedule",), outputs=("telegram send",),
        stages=("due_check", "send"),
        trigger_kind="schedule", schedule="cron",
        settings_ref=(),
        state_source=("task_jobs",),
        recovery_ops=("resume_job",),
        widget_id="Планировщики",
        stages_to_events={"due_check": "goodmorning_run",
                          "send": "goodmorning_run"},
        instrumentation=("due_check", "send"),
        owner_feature="goodmorning",
        event_names=("goodmorning_run",),
        note="mca-17 (goodmorning_scheduler._emit_goodmorning): skipped/"
             "failed + терминалы success/silent",
    ),
    ProcessDefinition(
        process_id="scheduler.reactions", version="0",
        purpose="Реакции бота на события чата (синхронный per-message контур)",
        inputs=("message/event",), outputs=("telegram reaction",),
        stages=(), trigger_kind="per_message",
        settings_ref=("REACTION_MECHANICS_ENABLED",),
        state_source=(),
        recovery_ops=(),
        widget_id=WIDGET_NONE,
        owner_feature="scheduler",
        note="честный аменд (mca-17): выделенного планировщика due_check в "
             "коде нет — контур реакций синхронный per-message путь "
             "(smartmodule_utils/direct_chat); декларация stages снята, "
             "события не выдумываются",
    ),
    # ── direct_chat: стадия answer_cache снята вместе с кешем ответов ────────
    # RLR-04 (R-04.1/§4, owner corrective 2026-11-05): стадия `form_guard` и
    # событие `postprocess_form` DEPRECATED — post-L2 form-reroll снят, в коде
    # нет эмиттера (форма проверяется только при явной трансформации внутри
    # `verbalize_validated`). Декларация не висит: стадия/событие убраны из
    # active-набора; реконсиляция манифеста — RLR-06.
    # Incidental (pre-existing, EVOL-031): стадия `answer_cache`/событие
    # `mca07_answer_cache` тоже без эмиттера — legacy text-replay удалён,
    # поэтому висячая декларация снята в том же проходе.
    ProcessDefinition(
        process_id="direct.reply", version="2",
        purpose="Прямой ответ: решение → tool chain → память → ответ",
        inputs=("user message",), outputs=("telegram reply",),
        stages=("queued", "decision", "character", "speech", "llm",
                "claim_check", "write", "deliver"),
        branches=("retrieval", "tools"),
        trigger_kind="per_message",
        settings_ref=("DIRECT_DECISION_MAKING_ENABLED",
                      "MCA_CHARACTER_LAYERS_ENABLED",
                      "MCA_CHARACTER_SPEECH_ENABLED",
                      "MCA_NUMERIC_CLAIM_GUARD_ENABLED"),
        state_source=("task_jobs", "mca_events"),
        recovery_ops=("resume_job", "delivery_reconcile"),
        widget_id="Ответы (decision/System2)",
        stages_to_events={"speech": "speech_understanding",
                          "claim_check": "numeric_claim_guard"},
        instrumentation=("speech", "claim_check"),
        owner_feature="direct_chat",
        enabled_gate="DIRECT_DECISION_MAKING_ENABLED",
        event_names=("speech_understanding", "numeric_claim_guard"),
        note="mca-08 (ADR-1028-11 D9): стадии character/speech; notable-only "
             "— read-side `character` без per-reply success-события (урок "
             "M-ASAP31-2), событие speech — на clarify. mca-15 (ADR-1028-12 "
             "D7): AMEND stage `claim_check` (numeric_claim_guard — "
             "notable-only, только при нарушении). RLR-04: `form_guard`/"
             "`postprocess_form` DEPRECATED (эмиттера нет; см. коммент выше); "
             "`answer_cache` снята вместе с legacy text-replay (EVOL-031).",
    ),
    # ── mca-08: scoped-просьбы по стилю/темам (CRUD notable-only) ───────────
    ProcessDefinition(
        process_id="style.scope", version="1",
        purpose="Scoped-просьбы по стилю/темам (участник/чат/тема): "
                "ingestion → resolve → apply → expire",
        inputs=("message", "command"),
        outputs=("mca_style_requests", "prompt block"),
        stages=("ingest", "resolve", "apply", "expire"),
        trigger_kind="per_message",
        settings_ref=("MCA_STYLE_SCOPE_ENABLED",
                      "MCA_STYLE_SCOPE_CHAT_TTL_DAYS",
                      "MCA_STYLE_SCOPE_TOPIC_TTL_DAYS"),
        state_source=("mca_style_requests",),
        recovery_ops=("reset",),
        widget_id="Личность/интересы",
        stages_to_events={"ingest": "style_scope", "expire": "style_scope"},
        instrumentation=("ingest", "expire"),
        owner_feature="mca-08",
        enabled_gate="MCA_STYLE_SCOPE_ENABLED",
        event_names=("style_scope",),
        note="CRUD-события notable-only (recorded/superseded/expired/"
             "denied/ambiguous_skipped); resolve/apply — read-side без "
             "per-reply success; виджет-ID для mca-17c (UI не делается)",
    ),
    ProcessDefinition(
        process_id="tools.chain", version="2",
        purpose="Tool chain: маршрутизация и исполнение инструментов",
        inputs=("tool calls",), outputs=("tool results",),
        stages=("route", "execute", "deliver", "account"),
        trigger_kind="per_request",
        settings_ref=("TOOL_CHAIN_LIMITS_ENABLED", "MCA_TOOL_RESULT_ENABLED",
                      "MCA_COST_ACCOUNTING_ENABLED"),
        state_source=("mca_events", "task_jobs"),
        recovery_ops=("fallback_single",),
        widget_id="Tool chain",
        stages_to_events={"execute": "tool_call",
                          "deliver": "tool_delivery",
                          "account": "tool_accounting"},
        instrumentation=("execute", "deliver", "account"),
        owner_feature="tools",
        enabled_gate="MCA_TOOL_CHAIN_STAGES_ENABLED",
        event_names=("tool_call", "tool_delivery", "tool_accounting"),
        note="mca-11 (ADR-1028-13 D6): v2 — стадии route/execute/deliver/"
             "account; notable-only (терминал вызова с ошибкой/отказом, "
             "`delivery_unknown`, accounting-unknown), R17-safe (коды/числа/"
             "`args_fingerprint`); widget-ID — контракт mca-17c (UI не "
             "делается); K4 OFF → стадийных событий нет (честный disabled/"
             "not_run)",
    ),
    # ── mca-10a: источник поведенческой случайности (ADR-1028-14 D10) ──────
    # Стадии по санкции: activate → receive → buffer → draw → select →
    # fallback → result. События — только notable (единый `emit_mca_event`,
    # компонент `random`): random_activation (activate), random_batch
    # (receive), random_fallback (fallback). draw/select/result — durable-
    # журнал `mca_random_draws` (per-draw событий НЕТ: без нового шума).
    ProcessDefinition(
        process_id="random.source", version="1",
        purpose="Источник поведенческой случайности (quantum ANU | "
                "pseudorandom): партия → durable-запас → draw → выбор → "
                "честный fallback",
        inputs=("refill job", "draw request"),
        outputs=("mca_random_draws", "mca_random_batches"),
        stages=("activate", "receive", "buffer", "draw", "select",
                "demand", "fallback", "result"),
        trigger_kind="background",
        settings_ref=("MCA_RANDOM_SOURCE_ENABLED", "MCA_RANDOM_QUANTUM_ENABLED",
                      "MCA_RANDOM_REFILL_ENABLED",
                      "MCA_RANDOM_EXPLORATION_ENABLED",
                      "MCA_DREAM_RANDOM_EXPLORE_ENABLED"),
        state_source=("mca_random_batches", "mca_random_draws",
                      "mca_random_quota_state", "task_jobs"),
        recovery_ops=("refill_resume", "draw_reconcile"),
        widget_id="Источник случайности",
        stages_to_events={"activate": "random_activation",
                          "receive": "random_batch",
                          "demand": "random_ibm_demand",
                          "fallback": "random_fallback"},
        instrumentation=("activate", "receive", "demand", "fallback"),
        owner_feature="mca-10a",
        enabled_gate="MCA_RANDOM_SOURCE_ENABLED",
        event_names=("random_activation", "random_batch",
                     "random_ibm_demand", "random_fallback"),
        note="draw/result — durable-журнал (per-draw событий нет; "
             "random_ibm_demand — notable Q-03 on-demand-first решение "
             "primary=IBM, только коды/id/счётчики); widget-ID — контракт "
             "mca-17c (UI не делается); K1 OFF → событий/стадий нет (честный "
             "disabled/not_run); ключ ANU в события/стадии не попадает (R17)",
    ),
    # ── mca-02: safe_fetch (реальное событие safe_fetch) ────────────────────
    ProcessDefinition(
        process_id="web.fetch", version="1",
        purpose="Безопасная загрузка веб-страниц/медиа (SSRF/лимиты)",
        inputs=("url",), outputs=("extracted content",),
        stages=("validate_url", "resolve", "fetch", "extract"),
        trigger_kind="per_request",
        settings_ref=("MCA_SAFE_FETCH_ENABLED", "MCA_EGRESS_GUARD_ENABLED"),
        state_source=("mca_events",),
        recovery_ops=("retry_bounded",),
        widget_id="Web/видео/медиа",
        stages_to_events={"fetch": "safe_fetch"},
        instrumentation=("fetch",),
        owner_feature="mca-02",
        enabled_gate="MCA_SAFE_FETCH_ENABLED",
        event_names=("safe_fetch",),
    ),
    ProcessDefinition(
        process_id="media.download", version="1",
        purpose="Загрузка видео/транскриптов",
        inputs=("url",), outputs=("media file",),
        stages=("prepare", "download", "transcribe"),
        trigger_kind="per_request",
        settings_ref=("DOWNLOAD_ENABLED", "YTDLP_FOR_YOUTUBE"),
        state_source=("task_jobs", "filesystem"),
        recovery_ops=("resume_download",),
        widget_id="Web/видео/медиа",
        stages_to_events={"prepare": "media_download",
                          "download": "media_download",
                          "transcribe": "media_download"},
        instrumentation=("prepare", "download", "transcribe"),
        owner_feature="media",
        enabled_gate="DOWNLOAD_ENABLED",
        event_names=("media_download",),
        note="mca-17 (tools/video_downloader._emit_download): терминал "
             "media-job (outcome/duration_ms/error_json, R17-safe); "
             "MEDIA_JOB_* media_execution — ExecutionGraph-контракт, в "
             "декларацию не входит",
    ),
    ProcessDefinition(
        process_id="image.generate", version="1",
        purpose="Генерация изображений по запросу",
        inputs=("prompt",), outputs=("image file",),
        stages=("reserve", "generate", "deliver"),
        trigger_kind="per_request",
        settings_ref=("IMAGE_GENERATION_ENABLED", "IMAGE_DAILY_LIMIT_ENABLED"),
        state_source=("mca_events", "reservation"),
        recovery_ops=("release_reservation",),
        widget_id="Tool chain",
        stages_to_events={"reserve": "image_generate",
                          "generate": "image_generate",
                          "deliver": "image_generate"},
        instrumentation=("reserve", "generate", "deliver"),
        owner_feature="image",
        enabled_gate="IMAGE_GENERATION_ENABLED",
        event_names=("image_generate",),
        note="mca-17 (image_generation._emit_image): терминал генерации "
             "(outcome, R17-safe)",
    ),
    ProcessDefinition(
        process_id="summary.publish", version="1",
        purpose="Публикация rich/plain сводки",
        inputs=("summary text",), outputs=("telegram message",),
        stages=("render", "send"),
        trigger_kind="event",
        settings_ref=("SUMMARY_ENABLED",),
        state_source=("mca_events",),
        recovery_ops=("delivery_reconcile",),
        widget_id="Публикация",
        stages_to_events={"send": "SUMMARY_PUBLISH"},
        instrumentation=("send",),
        owner_feature="summary", enabled_gate="SUMMARY_ENABLED",
        event_names=("SUMMARY_PUBLISH",),
        note="mca-17 (summary_generator._emit_publish): fail-open вокруг "
             "ядра rich-доставки — start + терминалы success (rich/plain/"
             "degraded, fallback_engaged) / skipped (action_idempotent_"
             "replay) / failed",
    ),
    ProcessDefinition(
        process_id="factcheck.run", version="1",
        purpose="Проверка фактов (CoVe/grounding)",
        inputs=("claim",), outputs=("verdict",),
        stages=("extract_claims", "verify", "summary"),
        trigger_kind="per_request",
        settings_ref=("FACTCHECK_ENABLED", "SYSTEM2_FACTCHECK_ENABLED"),
        state_source=("in-memory", "mca_events"),
        recovery_ops=("fallback_single",),
        widget_id="Фактчек",
        stages_to_events={"extract_claims": "factcheck_run",
                          "verify": "factcheck_run",
                          "summary": "factcheck_run"},
        instrumentation=("extract_claims", "verify", "summary"),
        owner_feature="factcheck", enabled_gate="FACTCHECK_ENABLED",
        event_names=("factcheck_run",),
        note="mca-17 (factcheck_service._emit): терминал вердикта "
             "(outcome/reason_code, контракт не рвёт вердикт)",
    ),
    ProcessDefinition(
        process_id="maintenance.retention", version="1",
        purpose="Ретенция памяти/диска",
        inputs=("schedule",), outputs=("deleted rows/files",),
        stages=("select", "delete"),
        trigger_kind="schedule",
        settings_ref=("DISK_RETENTION_ENABLED",),
        state_source=("task_jobs", "filesystem"),
        recovery_ops=("resume_job",),
        widget_id="Сохранение/ресурсы",
        stages_to_events={"select": "maintenance_retention",
                          "delete": "maintenance_retention"},
        instrumentation=("select", "delete"),
        owner_feature="maintenance",
        event_names=("maintenance_retention",),
        note="mca-17 (disk_retention._emit_retention): терминал очистки "
             "(outcome, контракт не рвёт очистку)",
    ),
    ProcessDefinition(
        process_id="backup.memory", version="1",
        purpose="Резервное копирование памяти/БД",
        inputs=("schedule",), outputs=("backup files",),
        stages=("snapshot", "verify"),
        trigger_kind="schedule",
        settings_ref=("MEMORY_BACKUP_ENABLED",),
        state_source=("filesystem", "task_jobs"),
        recovery_ops=("restore",),
        widget_id="Сохранение/ресурсы",
        stages_to_events={"snapshot": "memory_backup",
                          "verify": "memory_backup"},
        instrumentation=("snapshot", "verify"),
        owner_feature="backup", enabled_gate="MEMORY_BACKUP_ENABLED",
        event_names=("memory_backup",),
        note="mca-17 (memory_backup._emit_backup): терминалы бэкап-прогона "
             "(outcome/reason_code)",
    ),
    ProcessDefinition(
        process_id="uptime.heartbeat", version="1",
        purpose="Внешний heartbeat/uptime-наблюдение",
        inputs=("schedule",), outputs=("heartbeat file",),
        stages=("ping",),
        trigger_kind="schedule",
        settings_ref=(),
        state_source=("filesystem", "task_jobs"),
        recovery_ops=("restart_notice",),
        widget_id="Сохранение/ресурсы",
        owner_feature="uptime",
        note="not_instrumented осознанно: наблюдаемость — собственный "
             "durable-журнал uptime_events (PG); дублирование в mca_events "
             "не требуется",
    ),
    ProcessDefinition(
        process_id="telemetry.events", version="1",
        purpose="Durable-персистенция и ретенция событий телеметрии",
        inputs=("terminal events",), outputs=("mca_events",),
        stages=("buffer", "flush", "prune"),
        trigger_kind="background",
        settings_ref=("MCA_EVENT_CONTRACT_ENABLED",
                      "MCA_TELEMETRY_STORE_ENABLED",
                      "MCA_TELEMETRY_SPOOL_ENABLED"),
        state_source=("mca_events", "spool"),
        recovery_ops=("spool_drain",),
        widget_id="Сохранение/ресурсы",
        owner_feature="mca-17a",
        enabled_gate="MCA_TELEMETRY_STORE_ENABLED",
        note="flush/prune не эмитят mca_events (структурный лог + счётчики)",
    ),
    # ── mca-17a: собственные инструментированные процессы ───────────────────
    ProcessDefinition(
        process_id="watchdog.jobs", version="1",
        purpose="Проверка stale-lease/heartbeat, takeover и recovery задач",
        inputs=("durable job state",), outputs=("interrupted/retry",),
        stages=("sweep", "takeover"),
        trigger_kind="background", schedule="старт + периодически",
        settings_ref=("MCA_HEARTBEAT_WATCHDOG_ENABLED",
                      "MCA_JOB_STALE_SECONDS"),
        state_source=("task_jobs", "mca_pipeline_runs"),
        recovery_ops=("recover_stale", "resume_checkpoint"),
        widget_id="Сохранение/ресурсы",
        stages_to_events={"sweep": "WATCHDOG_SWEEP",
                          "takeover": "WATCHDOG_TAKEOVER"},
        instrumentation=("sweep", "takeover"),
        owner_feature="mca-17a",
        enabled_gate="MCA_HEARTBEAT_WATCHDOG_ENABLED",
        event_names=("WATCHDOG_SWEEP", "WATCHDOG_TAKEOVER"),
    ),
    ProcessDefinition(
        process_id="incidents.delivery", version="1",
        purpose="Группировка инцидентов и их доставка в миниапп (polling)",
        inputs=("error events",), outputs=("mca_incidents",),
        stages=("group", "deliver"),
        trigger_kind="background", schedule="polling ≤10s",
        settings_ref=("MCA_INCIDENTS_ENABLED", "MCA_INCIDENT_PUSH_ENABLED"),
        state_source=("mca_incidents",),
        recovery_ops=("cursor_reconcile",),
        widget_id="Инциденты",
        stages_to_events={"group": "INCIDENT"},
        instrumentation=("group",),
        owner_feature="mca-17a",
        enabled_gate="MCA_INCIDENTS_ENABLED",
        event_names=("INCIDENT",),
    ),
    # ── mca-05: episodes/stories (ADR-1027-12 D12; стадии пайплайна) ─────────
    ProcessDefinition(
        process_id="episodes.build", version="1",
        purpose="Сборка эпизодов/историй: сегментация → извлечение → "
                "подтверждение продолжений → assemble → provenance/индекс",
        inputs=("smart_messages",), outputs=("mca_episodes", "mca_stories",),
        stages=("segment", "extract", "confirm", "assemble", "link",
                "index"),
        trigger_kind="background", schedule="batch/backfill",
        settings_ref=("MCA_EPISODES_ENABLED",
                      "MCA_EPISODES_CONTINUATION_ENABLED"),
        state_source=("mca_episodes", "mca_stories", "task_jobs"),
        recovery_ops=("resume_checkpoint",),
        widget_id="Эпизоды/lore",
        stages_to_events={"segment": "episodes_build",
                          "extract": "episodes_build",
                          "confirm": "episodes_build",
                          "assemble": "episodes_build",
                          "link": "episodes_build",
                          "index": "episodes_build"},
        instrumentation=("segment", "extract", "confirm", "assemble",
                         "link", "index"),
        owner_feature="mca-05",
        enabled_gate="MCA_EPISODES_ENABLED",
        event_names=("episodes_build", "story_discovered", "story_extended",
                     "source_linked", "contradiction_found", "story_rebuilt"),
        note="mca-05 (ADR-1027-12): стадии/события start+terminal outcome, "
             "reason_code; single-writer mca-01, короткие транзакции",
    ),
    ProcessDefinition(
        process_id="episodes.backfill", version="1",
        purpose="Resumable backfill эпизодов/историй по архиву чата "
                "(durable task_jobs, checkpoint, честная финализация)",
        inputs=("smart_messages (archive)",),
        outputs=("mca_episodes", "mca_stories",),
        stages=("segment", "extract", "confirm", "assemble", "link",
                "index"),
        trigger_kind="manual", schedule="по задаче (coalesce per-chat)",
        settings_ref=("MCA_EPISODES_ENABLED",
                      "MCA_EPISODES_BACKFILL_ENABLED",
                      "MCA_EPISODES_BATCH_MAX_MESSAGES"),
        state_source=("task_jobs", "mca_episodes"),
        recovery_ops=("resume_checkpoint",),
        widget_id="Эпизоды/lore",
        stages_to_events={"segment": "episodes_build",
                          "extract": "episodes_build",
                          "confirm": "episodes_build",
                          "assemble": "episodes_build",
                          "index": "episodes_build"},
        instrumentation=("segment", "extract", "confirm", "assemble",
                         "index"),
        owner_feature="mca-05",
        enabled_gate="MCA_EPISODES_BACKFILL_ENABLED",
        event_names=("episodes_build", "story_discovered", "story_extended",
                     "story_rebuilt"),
        note="unique key episodes.backfill:<chat_id>; paused при "
             "budget/LLM-ошибке — никогда ложный completed; send-path нет",
    ),
    # ── будущие фичи: not_run/not_instrumented до реализации (§1.2/§4.1) ────
    ProcessDefinition(
        process_id="context.compress", version="0",
        purpose="Сжатие контекста (mca-09)",
        inputs=(), outputs=(), stages=(), trigger_kind="background",
        owner_feature="mca-09", widget_id=WIDGET_NONE,
        note="не реализовано (mca-09)",
    ),
    ProcessDefinition(
        process_id="context.selective", version="0",
        purpose="Выборочная подача контекста (mca-10a)",
        inputs=(), outputs=(), stages=(), trigger_kind="background",
        owner_feature="mca-10a", widget_id=WIDGET_NONE,
        note="не реализовано (mca-10a)",
    ),
    ProcessDefinition(
        process_id="memory.lifecycle", version="0",
        purpose="Жизненный цикл памяти (mca-10b)",
        inputs=(), outputs=(), stages=(), trigger_kind="background",
        owner_feature="mca-10b", widget_id=WIDGET_NONE,
        note="не реализовано (mca-10b)",
    ),
    ProcessDefinition(
        process_id="relations.semantic", version="0",
        purpose="Семантические отношения участников (mca-11)",
        inputs=(), outputs=(), stages=(), trigger_kind="background",
        owner_feature="mca-11", widget_id=WIDGET_NONE,
        note="не реализовано (mca-11)",
    ),
    # ── mca-15: достоверные измерения чата + numeric-гард (ADR-1028-12 D7) ──
    ProcessDefinition(
        process_id="chat.statistics", version="1",
        purpose="Достоверные измерения чата: intent → measurement → "
                "claim check → delivery (MetricResult/NumericClaim)",
        inputs=("user message", "smart_messages"),
        outputs=("MetricResult", "verified phrase", "telegram reply"),
        stages=("intent", "measurement", "claim_check", "delivery"),
        trigger_kind="per_message",
        settings_ref=("MCA_CHAT_STATISTICS_ENABLED",
                      "MCA_NUMERIC_CLAIM_GUARD_ENABLED",
                      "MCA_STATS_INTENT_ENABLED"),
        state_source=("mca_events",),
        widget_id="Измерения, проверки и отказы",
        stages_to_events={"intent": "stats_intent",
                          "measurement": "chat_statistics",
                          "claim_check": "numeric_claim_guard"},
        instrumentation=("intent", "measurement", "claim_check"),
        owner_feature="mca-15",
        enabled_gate="MCA_CHAT_STATISTICS_ENABLED",
        event_names=("stats_intent", "chat_statistics", "numeric_claim_guard"),
        note="mca-15 (ADR-1028-12 D7): widget ID — контракт для mca-17c "
             "(рендер не здесь); notable-only (per-reply success-событий "
             "нет); K1 OFF → disabled/not_run; SQL/сырой текст не журналятся",
    ),
    ProcessDefinition(
        process_id="self_learning.run", version="1",
        purpose="Опыт и уроки: эпизод → review → кандидат → проверка → "
                "активация → применение → исход → полезность",
        inputs=("trace/feedback", "tool_call notable-терминалы", "review job"),
        outputs=("mca_experience_episodes", "mca_lessons",
                 "mca_lesson_applications"),
        stages=("capture", "review", "propose", "validate", "activate",
                "select", "apply", "outcome", "utility", "suspend"),
        trigger_kind="background",
        settings_ref=("MCA_EXPERIENCE_LESSONS_ENABLED",
                      "MCA_EXPERIENCE_FEEDBACK_ENABLED",
                      "MCA_EXPERIENCE_REVIEW_ENABLED",
                      "MCA_EXPERIENCE_CONTEXT_ENABLED",
                      "memory.experience_learning_enabled",
                      "memory.experience_review_cadence"),
        state_source=("mca_experience_episodes", "mca_lessons",
                      "mca_lesson_applications", "task_jobs"),
        recovery_ops=("review_resume", "outcome_reconcile"),
        widget_id="Опыт и уроки",
        stages_to_events={"capture": "experience_recorded",
                          "propose": "lesson_proposed",
                          "validate": "validation_passed",
                          "activate": "activated",
                          "select": "retrieved",
                          "apply": "applied",
                          "outcome": "feedback_linked",
                          "utility": "utility_updated",
                          "suspend": "suspended"},
        instrumentation=("review", "propose", "validate", "activate",
                         "suspend"),
        owner_feature="mca-16",
        enabled_gate="MCA_EXPERIENCE_LESSONS_ENABLED",
        event_names=("experience_recorded", "lesson_proposed",
                     "validation_passed", "validation_failed", "activated",
                     "retrieved", "applied", "feedback_linked",
                     "utility_updated", "suspended", "superseded"),
        note="mca-16 (ADR-1028-15 D10): notable-only (per-turn retrieved/"
             "applied — ≤1 на ход; применения — durable-журнал "
             "mca_lesson_applications); review — kind experience.review в "
             "существующей очереди (не сон/парадигмы); widget-ID — контракт "
             "mca-17c (UI не здесь); K1 OFF → событий/стадий нет (честный "
             "disabled/not_run); R17-safe (ID/коды/числа)",
    ),
    # ── mca-09: намерения и инициатива (ADR-1028-16 D9) ─────────────────────
    # Плейсхолдер `context.compress` v0 (owner mca-09) — НЕ этот процесс и не
    # амendится (устаревшая метка; инцидентал-наблюдение для reconcile).
    ProcessDefinition(
        process_id="intent.initiative", version="1",
        purpose="Намерения и инициатива: триггер → кандидат → решение → "
                "проверка → доставка/отсрочка/закрытие",
        inputs=("new message/direct address", "significant event",
                "intent condition (heartbeat 300s)", "search completion",
                "nostalgia candidate"),
        outputs=("mca_intents", "initiative decision (CoordinatorDecision)",
                 "telegram send (single transport)"),
        stages=("trigger", "candidate", "decide", "recheck", "deliver",
                "close"),
        trigger_kind="event",
        schedule="heartbeat 300s + события",
        settings_ref=("MCA_INTENTS_ENABLED", "MCA_INTENT_HEARTBEAT_ENABLED",
                      "MCA_INTENT_DECISION_ENABLED", "MCA_SEND_RECHECK_ENABLED",
                      "MCA_INTENT_HEARTBEAT_BATCH_MAX",
                      "MCA_INTENT_MAX_ATTEMPTS", "MCA_INTENT_CANDIDATES_MAX",
                      "MCA_INTENT_RETENTION_DAYS",
                      "MCA_INTENT_DEFER_BACKOFF_SECONDS"),
        state_source=("mca_intents", "mca_events", "task_jobs"),
        recovery_ops=("intent_rescan", "deferred_resume"),
        widget_id="Намерения и инициатива",
        stages_to_events={"trigger": "intent_created",
                          "decide": "initiative_decided",
                          "recheck": "recheck_deferred",
                          "close": "intent_fulfilled"},
        instrumentation=("trigger", "decide", "recheck", "close"),
        owner_feature="mca-09",
        enabled_gate="MCA_INTENTS_ENABLED",
        event_names=("intent_created", "intent_merged", "intent_fulfilled",
                     "intent_abandoned", "intent_archived",
                     "initiative_decided", "recheck_deferred"),
        note="mca-09 (ADR-1028-16 D9): notable-only через единый "
             "emit_mca_event; widget-ID «Намерения и инициатива» — контракт "
             "mca-12/mca-17c (рендер не здесь); K1 OFF → disabled/not_run; "
             "R17-safe (ID/коды/enum/числа/refs); per-intent task_jobs НЕ "
             "создаются (due-скан по durable-состоянию)",
    ),
    # ── mca-10b: применения случайности (ADR-1028-17 D12) — стадии =
    # lifecycle §14.5: candidate→selected→checking→accepted/rejected/
    # deferred/failed (+ финал used_in_reply|stored_only|not_used).
    # Второй RandomSource/координатор/контур отправки НЕ создаются:
    # процесс — применения ЕДИНОГО источника 10a (random.source).
    ProcessDefinition(
        process_id="random.uses", version="1",
        purpose="Применения случайности (mca-10b): разговор/воспоминание/"
                "архив/убеждения/перекличка — выбор ≠ вердикт; исходы → "
                "память/кандидаты, не Telegram",
        inputs=("exploration request (14.5)", "sleep package completion"),
        outputs=("mca_events", "task_jobs (exploration.*)",
                 "mca_belief_reviews", "mca_associations",
                 "mca_archive_coverage", "random_metadata (v22, read-only)"),
        stages=("candidate", "selected", "checking", "accepted",
                "rejected", "deferred", "failed"),
        trigger_kind="background",
        schedule="после пакета сна + этап Decision",
        settings_ref=("MCA_RANDOM_USES_ENABLED",
                      "MCA_RANDOM_SOURCE_ENABLED",
                      "MCA_RANDOM_EXPLORATION_ENABLED",
                      "MCA_DREAM_RANDOM_EXPLORE_ENABLED"),
        state_source=("task_jobs", "mca_events", "mca_belief_reviews",
                      "mca_associations", "mca_archive_coverage"),
        recovery_ops=("job_coalesce",),
        widget_id="Случайность и её применения",
        stages_to_events={"selected": "random_uses",
                          "checking": "random_uses_lifecycle",
                          "accepted": "random_uses_lifecycle",
                          "rejected": "random_uses_lifecycle",
                          "deferred": "random_uses_lifecycle",
                          "failed": "random_uses_lifecycle"},
        instrumentation=("selected", "checking", "accepted", "rejected",
                         "failed"),
        owner_feature="mca-10b",
        enabled_gate="MCA_RANDOM_USES_ENABLED",
        event_names=("random_uses", "random_uses_lifecycle",
                     "random_uses_background"),
        note="mca-10b (ADR-1028-17 D12): notable-only; widget-ID «Случайность "
             "и её применения» — строка §27.1, контракт mca-17c (рендер не "
             "здесь); master OFF → disabled/not_run (честно); trace "
             "mca_pipeline_runs — сквозной выбор→проверка→исход; R17-safe "
             "(ID/коды/enum/числа/refs); рекурсия exploration→exploration "
             "запрещена",
    ),
    ProcessDefinition(
        process_id="self.model", version="1",
        purpose="SelfModel: наблюдение черты → атрибуция → кандидат → "
                "валидация → активация → отбор → рендер кадра → финальная "
                "проверка (mca-18, ADR-1028-18 D5/D6/D10)",
        inputs=("self-факты сна (bot_self_reply)", "persona_traits (legacy)",
                "владелец (manual)"),
        outputs=("mca_trait_observations", "mca_behavior_rules",
                 "BehaviorFrame/версия кадра"),
        stages=("observation_read", "attribution", "candidate_compile",
                "validation", "activation", "selection", "prompt_render",
                "final_check"),
        trigger_kind="background",
        schedule="шаг сна (traits) + тик legacy-разбора 3600с + per-reply",
        settings_ref=("MCA_SELF_MODEL_ENABLED", "MCA_TRAIT_RULES_ENABLED",
                      "MCA_LEGACY_TRAITS_MIGRATION_ENABLED"),
        state_source=("mca_trait_observations", "mca_behavior_rules",
                      "mca_self_identity"),
        recovery_ops=("legacy_parse_resume",),
        widget_id="Что сейчас формирует характер",
        stages_to_events={"observation_read": "self_model",
                          "attribution": "self_model",
                          "candidate_compile": "self_model",
                          "validation": "self_model",
                          "activation": "self_model",
                          "selection": "self_model",
                          "prompt_render": "self_model"},
        instrumentation=("observation_read", "attribution", "candidate_compile",
                         "validation", "activation", "selection",
                         "prompt_render"),
        owner_feature="mca-18",
        enabled_gate="MCA_SELF_MODEL_ENABLED",
        event_names=("self_model",),
        note="mca-18 (ADR-1028-18 D10; amended placeholder self_model.update "
             "v0 — реализовано): per-rule included/excluded/conflict/stale + "
             "причина + frame version в событии `self_model` (stage=...); "
             "final_check в stages_to_events НЕ входит — постпроцессор "
             "form-guard mca-08 K4 не трогается (CA-18: не второй редактор); "
             "применение кадра фиксируется prompt_render + ledger-маркировкой "
             "(rule_tag); widget-ID — контракт mca-17c; три статуса различимы: "
             "«передано модели» (prompt_render) ≠ «проявилось» (оценка) ≠ "
             "«доказан эффект» (replay, вне процесса); K1 OFF → честный "
             "disabled/not_run; R17-safe (ID/коды/числа/refs)",
    ),
    # MCA-19 (round 10.43, ADR-1028-19 D15/§8.7, T-5116): placeholder
    # vision.analyze v0 АМЕНДИРОВАН до реального процесса vision.media v1
    # (прецедент mca-18: self_model.update v0 → self.model v1). Стадии —
    # ровно `:1699`; события — `vision_media` (component="vision.media",
    # stage=...); widget-ID — контракт mca-17c.
    ProcessDefinition(
        process_id="vision.media", version="1",
        purpose="Понимание изображений (mca-19): intake-реестр → durable "
                "очередь (singleflight) → безопасная загрузка → единый "
                "vision-анализ → CAS-store → обогащение на месте исходника "
                "(ADR-1028-19 D18–D20)",
        inputs=("входящие изображения (summary observer intake)",
                "manual/tool запросы (recognize_image)",
                "владелец (manual re-request)", "архивный backfill"),
        outputs=("mca_media_assets", "mca_media_analyses",
                 "task_jobs (vision.media/vision.backfill)", "mca_events",
                 "usage_events (vision.media)"),
        stages=("ingest", "download", "decode", "vision", "validate",
                "store", "project", "reindex", "consumers"),
        trigger_kind="background",
        schedule="тик планировщика 5с (heartbeat mca-09) + intake live + "
                 "backfill ниже live",
        settings_ref=("MCA_VISION_ENABLED", "MCA_VISION_AUTO_ENABLED",
                      "MCA_VISION_BACKFILL_ENABLED",
                      "MCA_VISION_TOOL_ENABLED"),
        state_source=("mca_media_assets", "mca_media_analyses", "task_jobs"),
        recovery_ops=("job_coalesce", "recover_stale", "deferred_ttl"),
        widget_id="Распознавание изображений",
        stages_to_events={"ingest": "vision_media", "download": "vision_media",
                          "decode": "vision_media", "vision": "vision_media",
                          "validate": "vision_media", "store": "vision_media",
                          "project": "vision_media", "reindex": "vision_media",
                          "consumers": "vision_media"},
        instrumentation=("ingest", "download", "decode", "vision", "validate",
                         "store", "project", "reindex", "consumers"),
        owner_feature="mca-19",
        enabled_gate="MCA_VISION_ENABLED",
        event_names=("vision_media", "vision_capability_probe"),
        note="mca-19 (ADR-1028-19 D15): стадии `:1699` точно; события — "
             "только id/коды/стадии/модель (R17: без bytes/base64/OCR "
             "приватного); reindex — домен mca-04/07 по требованию (честный "
             "skipped), consumers — renderer/tool читают resolve_ready_for_"
             "asset; cache hit — 0 vision-токенов; завершение фонового "
             "распознавания само не отправляет сообщение (D18); K1 OFF → "
             "честный disabled/not_run",
    ),
    ProcessDefinition(
        process_id="temporal.factcheck", version="1",
        purpose="ClaimEnvelope/TemporalVerdict: временной фактчек — "
                "проверка утверждения в его временном контексте",
        inputs=("trigger/target message (chat)", "free text (tool)"),
        outputs=("verdict reply (chat)", "mca_factcheck_runs/evidence (v33)"),
        stages=("target_resolve", "origin_date_resolve", "claim_decompose",
                "temporal_search", "evidence_validate", "verdict",
                "verbalize", "deliver"),
        branches=("analyst", "single_fallback", "bypass"),
        trigger_kind="on_demand",
        settings_ref=("MCA_TEMPORAL_FACTCHECK_ENABLED",
                      "MCA_TEMPORAL_FACTCHECK_TOOL_ENABLED",
                      "TEMPORAL_DEFAULT_MODE",
                      "TEMPORAL_TOOL_ENABLED"),
        state_source=("mca_factcheck_runs", "mca_factcheck_evidence"),
        recovery_ops=("single_fallback",),
        widget_id="Временной фактчек",
        stages_to_events={s: "factcheck_temporal" for s in (
            "target_resolve", "origin_date_resolve", "claim_decompose",
            "temporal_search", "evidence_validate", "verdict", "verbalize",
            "deliver")},
        instrumentation=("target_resolve", "origin_date_resolve",
                         "claim_decompose", "temporal_search",
                         "evidence_validate", "verdict", "verbalize",
                         "deliver"),
        owner_feature="mca-20",
        enabled_gate="MCA_TEMPORAL_FACTCHECK_ENABLED",
        event_names=("factcheck_temporal",),
        note="mca-20 (ADR-1028-20 D11/D13; AMEND плейсхолдера v0, прецедент "
             "vision.analyze→vision.media): стадии `:1805` ровно 8; события — "
             "только id/коды/стадии/refs (R17: без claim-текста/evidence-"
             "цитат); датa-ошибка извлечения ≠ дата-отсутствие "
             "(temporal_date_extract_failed ≠ temporal_date_unknown); "
             "fallback не меняет historical↔current молча "
             "(temporal_fallback_mode + assessment_mode); кеш готовых "
             "вердиктов удалён (FC-06C §6.3, повторная проверка — новый "
             "анализ); K1 OFF → честный "
             "disabled/not_run",
    ),
)
_PROCESS_BY_ID = {p.process_id: p for p in PROCESS_REGISTRY}


def get_process(process_id: str) -> ProcessDefinition | None:
    return _PROCESS_BY_ID.get(process_id)


# Имя kill-switch → функция-резолвер `mca_gates` (для runtime-статуса).
_GATE_RESOLVERS = {
    "MCA_MESSAGE_IDENTITY_ENABLED": "message_identity_enabled",
    "MCA_MESSAGE_REVISION_TRACKING_ENABLED": "message_revision_tracking_enabled",
    "MCA_PROVENANCE_ENABLED": "provenance_enabled",
    "MCA_RETRIEVAL_CONTEXT_ENABLED": "retrieval_context_enabled",
    "MCA_TYPED_RERANKER_ENABLED": "typed_reranker_enabled",
    "MCA_ADAPTIVE_CONTEXT_BUDGET_ENABLED": "adaptive_context_budget_enabled",
    "MCA_SAFE_FETCH_ENABLED": "safe_fetch_enabled",
    "MCA_EGRESS_GUARD_ENABLED": "egress_guard_enabled",
    "MCA_TELEMETRY_STORE_ENABLED": "telemetry_store_enabled",
    "MCA_HEARTBEAT_WATCHDOG_ENABLED": "heartbeat_watchdog_enabled",
    "MCA_INCIDENTS_ENABLED": "incidents_enabled",
    "MCA_INCIDENT_PUSH_ENABLED": "incident_push_enabled",
    "MCA_TELEMETRY_SPOOL_ENABLED": "telemetry_spool_enabled",
    # mca-05 (ADR-1027-12 D13): episodes/stories.
    "MCA_EPISODES_ENABLED": "episodes_enabled",
    "MCA_EPISODES_BACKFILL_ENABLED": "episodes_backfill_enabled",
    "MCA_EPISODES_CONTINUATION_ENABLED": "episodes_continuation_enabled",
    "MCA_EPISODES_COMPILER_FACADE_ENABLED": "episodes_compiler_facade_enabled",
    # mca-08 (ADR-1028-11 D10) блоки A+B: K1/K2 (стадии реестра — T-4910).
    "MCA_CHARACTER_LAYERS_ENABLED": "character_layers_enabled",
    "MCA_CHARACTER_SPEECH_ENABLED": "character_speech_enabled",
    # mca-08 блоки C+D: K3/K4.
    "MCA_STYLE_SCOPE_ENABLED": "style_scope_enabled",
    "MCA_POSTPROCESS_FORM_GUARD_ENABLED": "postprocess_form_guard_enabled",
    # mca-15 (ADR-1028-12 D8): K1/K2/K3.
    "MCA_CHAT_STATISTICS_ENABLED": "chat_statistics_enabled",
    "MCA_NUMERIC_CLAIM_GUARD_ENABLED": "numeric_claim_guard_enabled",
    "MCA_STATS_INTENT_ENABLED": "stats_intent_enabled",
    # mca-11 (ADR-1028-13 D6): K4 стадий tools.chain v2.
    "MCA_TOOL_CHAIN_STAGES_ENABLED": "tool_chain_stages_enabled",
    # mca-10a (ADR-1028-14 D10): master-гейт процесса random.source v1.
    "MCA_RANDOM_SOURCE_ENABLED": "random_source_enabled",
    # mca-16 (ADR-1028-15 D10): master-гейт процесса self_learning.run v1.
    "MCA_EXPERIENCE_LESSONS_ENABLED": "experience_lessons_enabled",
    # mca-09 (ADR-1028-16 D9): master-гейт процесса intent.initiative v1.
    "MCA_INTENTS_ENABLED": "intents_enabled",
    # mca-10b (ADR-1028-17 D12): master-гейт процесса random.uses v1.
    "MCA_RANDOM_USES_ENABLED": "random_uses_enabled",
    # mca-18 (ADR-1028-18 D10): гейты процесса self.model v1.
    "MCA_SELF_MODEL_ENABLED": "self_model_enabled",
    "MCA_TRAIT_RULES_ENABLED": "trait_rules_enabled",
    "MCA_LEGACY_TRAITS_MIGRATION_ENABLED": "legacy_traits_migration_enabled",
    # mca-20 (ADR-1028-20 D11/D13): master-гейт процесса temporal.factcheck v1.
    "MCA_TEMPORAL_FACTCHECK_ENABLED": "temporal_factcheck_enabled",
    # product-гейты из `config.settings` (не mca_gates) — резолв через settings.
}


def runtime_status(process: ProcessDefinition, *,
                   event_names_present: frozenset | None = None) -> str:
    """Вычислить runtime-статус процесса (§4.1).

    * declared-инструментирование отсутствует → `not_instrumented`;
    * процесс выключен гейтом → `disabled`;
    * есть инструментирование, но не зарегистрировано ни одного события →
      `not_run`;
    * иначе → `implemented`.

    `event_names_present` — множество имён событий, реально встреченных в
    durable-сторе (None → проверка «наличия событий» недоступна, статус
    вычисляется только по декларации/гейту)."""
    if process.version == "0" or not process.stages:
        return STATUS_NOT_RUN
    if not process.declared_instrumented:
        return STATUS_NOT_INSTRUMENTED
    if not _process_enabled(process):
        return STATUS_DISABLED
    if event_names_present is not None:
        if not (set(process.event_names) & set(event_names_present)):
            return STATUS_NOT_RUN
    return STATUS_IMPLEMENTED


def _settings_gate(gate: str) -> bool:
    from config.settings import settings
    return bool(getattr(settings, gate, True))


def _process_enabled(process: ProcessDefinition) -> bool:
    """Kill-switch процесса (master-aware; mca_gates-резолвер либо settings)."""
    if not mca_gates.process_registry_enabled():
        return False
    gate = process.enabled_gate
    if not gate:
        return True
    resolver = _GATE_RESOLVERS.get(gate)
    if resolver:
        fn = getattr(mca_gates, resolver, None)
        if fn is not None:
            try:
                return bool(fn())
            except Exception:      # pragma: no cover
                return True
    return _settings_gate(gate)


async def event_names_present(db) -> frozenset:
    """Имена событий, реально присутствующие в `mca_events` (bounded).

    Fail-open: недоступный store → пустое множество (статус по декларации)."""
    if db is None:
        return frozenset()
    try:
        cursor = await db.db.execute(
            "SELECT DISTINCT event_name FROM mca_events LIMIT 500")
        return frozenset(str(r["event_name"]) for r in await cursor.fetchall())
    except Exception:
        return frozenset()


async def registry_snapshot(db=None) -> dict:
    """Read-only выдача реестра + runtime-статуса (для `mca-17c`/витрины).

    Не бросает; при OFF-гейте реестр не публикуется."""
    result = {
        "enabled": mca_gates.process_registry_enabled(),
        "count": len(PROCESS_REGISTRY),
        "processes": [],
        "pipelines": [],
        "coverage": {},
    }
    if not result["enabled"]:
        return result
    present = await event_names_present(db)
    have_store = db is not None
    statuses: dict = {}
    for p in PROCESS_REGISTRY:
        status = runtime_status(
            p, event_names_present=present if have_store else None)
        statuses[status] = statuses.get(status, 0) + 1
        result["processes"].append({
            "process_id": p.process_id,
            "version": p.version,
            "purpose": p.purpose,
            "inputs": list(p.inputs),
            "outputs": list(p.outputs),
            "stages": list(p.stages),
            "branches": list(p.branches),
            "trigger_kind": p.trigger_kind,
            "schedule": p.schedule,
            "settings_ref": list(p.settings_ref),
            "state_source": list(p.state_source),
            "recovery_ops": list(p.recovery_ops),
            "widget_id": p.widget_id,
            "stages_to_events": dict(p.stages_to_events),
            "instrumentation": list(p.instrumentation),
            "owner_feature": p.owner_feature,
            "event_names": list(p.event_names),
            "status": status,
            "note": p.note,
        })
    for pv in PIPELINE_VERSIONS.values():
        result["pipelines"].append({
            "pipeline_type": pv.pipeline_type,
            "version": pv.version,
            "required": list(pv.required_stages),
            "optional": list(pv.optional_stages),
            "stages": [{"name": s.name, "required": s.required,
                        "stage_type": s.stage_type,
                        "has_fallback": s.has_fallback} for s in pv.stages],
        })
    active = [p for p in PROCESS_REGISTRY if p.stages and p.version != "0"]
    result["coverage"] = {
        "active": len(active),
        "implemented": statuses.get(STATUS_IMPLEMENTED, 0),
        "disabled": statuses.get(STATUS_DISABLED, 0),
        "not_run": statuses.get(STATUS_NOT_RUN, 0),
        "not_instrumented": statuses.get(STATUS_NOT_INSTRUMENTED, 0),
    }
    return result


def coverage_report() -> dict:
    """Отчёт покрытия «реализовано/выключено/не запускается/не инструментировано»."""
    counters = {STATUS_IMPLEMENTED: 0, STATUS_DISABLED: 0, STATUS_NOT_RUN: 0,
                STATUS_NOT_INSTRUMENTED: 0}
    rows = []
    for p in PROCESS_REGISTRY:
        status = runtime_status(p)
        counters[status] = counters.get(status, 0) + 1
        rows.append({"process_id": p.process_id, "status": status,
                     "owner_feature": p.owner_feature,
                     "reason": p.note or (
                         "declared без инструментирования"
                         if status == STATUS_NOT_INSTRUMENTED else "")})
    return {"counters": counters, "processes": rows}
