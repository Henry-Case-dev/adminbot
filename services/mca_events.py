"""Раунд 10.27 (MCA Wave 0, `mca-13-event-contract`) — контракт события §17.

Единая система наблюдаемости §17 (ADR-1027-2 D1–D11): структурированный JSON
event (`start` + терминальный `outcome`), стабильный расширяемый словарь
`reason_code` §17.2, ошибки/агрегация §17.3, маскирование R17, ретенция
14d/90d, метрики §17.4.

Границы (REUSE, вторая система запрещена):
  * точка эмиссии — расширение существующего `services/agentic_events.py`
    (этот модуль — его контрактный слой, не второй emitter);
  * durable-стор — `mca_events`/`mca_event_aggregates` (v15, единственный;
    `mca-17a` читает ЕГО);
  * подробные start/стадии — структурный лог (bounded ring + файл/journald);
  * запись — через общий write-механизм `mca-01` (`write_transaction`).

Kill-switch (env-only, default ON, per-call, не бросают):
  * `MCA_EVENT_CONTRACT_ENABLED` — OFF → контракт не активен;
  * `MCA_TELEMETRY_STORE_ENABLED` — OFF → без durable-персистенции;
  * существующий `AGENTIC_EVENTS_ENABLED` уважается.
"""
from __future__ import annotations

import asyncio
import collections
import datetime
import hashlib
import json
import logging
import os
import tempfile
import time

from services import mca_gates
from services.agentic_events import _safe_value
from services.log_ring import sanitize

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "2"

# ── уровни/исходы (§17.1) ───────────────────────────────────────────────────
LEVEL_INFO = "INFO"
LEVEL_WARN = "WARN"
LEVEL_ERROR = "ERROR"
LEVELS = frozenset({LEVEL_INFO, LEVEL_WARN, LEVEL_ERROR})

OUTCOME_START = "start"
OUTCOME_SUCCESS = "success"
OUTCOME_SILENT = "silent"
OUTCOME_SKIPPED = "skipped"
OUTCOME_FAILED = "failed"
OUTCOME_CANCELLED = "cancelled"
OUTCOME_PENDING_EXTERNAL = "pending_external"
OUTCOME_INTERRUPTED = "interrupted"
TERMINAL_OUTCOMES = frozenset({
    OUTCOME_SUCCESS, OUTCOME_SILENT, OUTCOME_SKIPPED, OUTCOME_FAILED,
    OUTCOME_CANCELLED, OUTCOME_PENDING_EXTERNAL, OUTCOME_INTERRUPTED,
})
ALL_OUTCOMES = frozenset(TERMINAL_OUTCOMES | {OUTCOME_START})

# ── словарь reason_code §17.2 (базовый минимум 27 + алиасы расширения) ───────
REASON_CODES = frozenset({
    "no_relevant_memory", "ambiguous_identity", "source_missing",
    "source_revision_changed", "insufficient_evidence",
    "contradictory_evidence", "already_answered", "wrong_moment",
    "no_new_contribution", "intent_not_due", "intent_expired",
    "intent_closed", "stale_context", "no_eligible_alternative",
    "queue_coalesced", "queue_full", "deadline_exceeded", "tool_step_limit",
    "provider_unavailable", "provider_unconfigured", "random_fallback",
    "delivery_unknown", "financial_limit_disabled", "financial_limit_reached",
    "context_compacted", "archive_checkpoint_saved",
    "cleanup_deferred_dependency_unverified",
    # расширение QND-NONDET/10.11.2026 (расписание и вероятность публикации:
    # коды состояний расписания/событийного пути/случайного исхода; §17.2 —
    # словарь расширяемый, имена стабильные).
    "no_state", "stale_deadline", "lease_held", "settings_rescaled",
    "event_dropped_busy", "event_dropped_debounce", "event_deferred_floor",
    "random_miss", "random_unavailable", "semantic_none", "module_off",
    # дополнительные коды, используемые кодом волны 0 (расширение разрешено).
    "worker_lost", "lock_exhausted", "rollback_failed",
    "connection_unrecoverable", "queue_rejected",
    # расширение ASAP 8/F6 (инициатива: writer-failure, direct-обращение,
    # генерация/recheck/delivery плечи funnel; §17.2 расширяемый).
    "writer_failed", "direct_pending", "recheck_passed", "writer_generated",
    "initiative_sent",
    # расширение MCA-03/10.27 (WARN при legacy-дублях identity, ADR-1027-4 D7).
    "duplicate_identity_rows",
    # расширение MCA-02/10.27 (SafeFetcher: SSRF/redirect/egress/лимиты,
    # ADR-1027-5 D7/D12; §17.2 — словарь расширяемый).
    "scheme_not_allowed", "credentials_in_url", "invalid_url",
    "destination_blocked", "metadata_endpoint_blocked", "redirect_blocked",
    "too_many_redirects", "resolve_failed", "too_many_bytes",
    "decompressed_too_large", "safe_fetch_timeout", "egress_guard_unavailable",
    "client_error",
    # расширение MCA-04a/10.27 (provenance: связь/резолв/восстановление/
    # конфликт/невалидное evidence — ADR-1027-6 D12; §17.2 расширяемый).
    "provenance_linked", "provenance_unresolved", "evidence_invalid",
    "provenance_reconstructed", "provenance_conflict",
    # расширение MCA-07/10.27 (retrieval/reranker/bundle/budget/summary —
    # ADR-1027-7 D11; §17.2 расширяемый; ровно 10 кодов из spec §4.9).
    "retrieval_empty", "rerank_invalid", "rerank_timeout", "budget_exceeded",
    "context_overflow", "embedding_generation_changed",
    "summary_stale_dropped", "answer_cache_disabled", "exact_match_used",
    "episodes_used",
    # расширение MCA-17a/10.27 (ADR-1027-8 D3/§4.9): стадии/run/heartbeat/
    # takeover/recovery/spool/incidents/fallback/deny/idempotent-replay.
    "stage_queued", "stage_waiting_external", "stage_retry_scheduled",
    "stage_skipped", "run_partial", "run_degraded", "run_stalled",
    "heartbeat_stale", "progress_stall", "takeover_recovered",
    "recovery_from_checkpoint", "checkpoint_missing", "telemetry_degraded",
    "telemetry_gap", "spool_exhausted", "incident_opened",
    "incident_acknowledged", "incident_resolved", "incident_reopened",
    "fallback_engaged", "job_not_allowed", "action_idempotent_replay",
    # расширение mca-17c/10.28 (ADR-1028-23 D10/D13; санкция spec §7 — ровно
    # +1, 279→280): actor/audit диагностического действия владельца над job
    # (POST /api/oversight/jobs/{id}/action — cancel/resume/retry через
    # существующий TaskSupervisor; свой контрольный контур запрещён).
    "oversight_job_action",
    # расширение EXTRA/10.28 (cover style pipeline, ADR-1028-4 D9; §96):
    # fallback ladder + capability-gated style stage; §17.2 расширяемый.
    "style_failed", "base_failed", "rich_failed", "edit_unsupported",
    "cover_style_unavailable",
    # расширение mca-04b/10.27 (dossier rebuild: стадии/состояния/каскад —
    # ADR-1027-9 D11/D3; §17.2 расширяемый; interrupted/cancelled/
    # evidence_invalid/provenance_unresolved/embedding_generation_changed
    # переиспользуются из блоков выше).
    # H-2 (review round 1): честная финализация по spec §3.2 — коды
    # `model_unavailable` (недоступность модели) и `parse_error` добавлены
    # в словарь явно (комментарий раньше ошибочно считал их существующими).
    "model_unavailable", "parse_error",
    # EVOL-011/013 (30.10.2026): пустой content ответа модели ≠ битый JSON —
    # отдельная честная причина терминального parse-отказа vision-анализа
    # (см. `mca_vision.parse_analysis_payload`); §17.2 расширяемый.
    "empty_content",
    # EVOL-010 (30.10.2026): детерминированная ошибка кода embed-пути
    # (`EmbeddingCodeDefect`, `embedding_control_plane._on_error`) — честная
    # причина вместо unknown (не транспорт и не квота, ретраи бессмысленны);
    # §17.2 расширяемый.
    "code_defect",
    "dossier_rebuild_started", "dossier_batch_processed",
    "dossier_paused_budget", "dossier_interrupted", "dossier_partial_range",
    "dossier_reclassified", "dossier_staging_activated",
    "dossier_generation_superseded", "dossier_cascade_scheduled",
    "dossier_identity_unresolved",
    # H-1 (review round 1): персистентация кандидатов прерванного прогона
    # в staging до паузы не удалась — пауза молча теряла бы сегмент
    # (честный failed вместо paused).
    "dossier_pending_staging_failed",
    # расширение mca-05/10.27 (episodes/stories: стадии пайплайна/склейки/
    # legacy-маппинг/backfill/перепроверка — ADR-1027-12, санкции §Санкции;
    # §17.2 расширяемый; parse_error/model_unavailable/evidence_invalid/
    # provenance_unresolved/source_revision_changed/cancelled/
    # insufficient_evidence/contradictory_evidence переиспользуются из
    # блоков выше). Финальный набор +10.
    "episode_extracted", "story_segment_empty",
    "story_continuation_confirmed", "story_continuation_rejected",
    "story_contradiction_found", "story_legacy_unmapped",
    "story_backfill_paused_budget", "story_source_recheck_queued",
    "story_merged", "story_split",
    # расширение mca-22/10.27 (FINAL INTEGRATION: freshness/quote/claim/
    # ledger/correction — ADR-1028-6 D10; §17.2 расширяемый; имена событий
    # `DIRECT_*` — свободная ось event_name mca-13, словаря не требуют).
    "direct_update_dedup_hit", "direct_final_replay_blocked",
    "direct_fresh_generation", "direct_freshness_retry",
    "direct_intermediate_cache_hit", "quote_resolved", "quote_ambiguous",
    "quote_unresolved", "subject_unresolved_skipped",
    "correction_revalidation_queued", "bot_output_recorded",
    "bot_output_undelivered_skipped",
    # расширение asap-4/волна A (Embedding Control Plane, spec §1 A.2/A.5/A.6,
    # ADR-1028-7 D1/AM-1/D2; §17.2 расширяемый). 429-policy: пауза/resume
    # вместо honest-terminal; quota-группы; KNN-диагностика §28 (distinct
    # reason codes вместо generic `knn_smoke_failed`).
    "paused_rate_limit", "paused_provider", "quota_group_cooling_down",
    "quota_group_exhausted", "quota_group_recovered", "embed_deferred",
    "auth_failed", "validation_failed", "rebuild_lease_waiting",
    "rebuild_quota_conversion", "knn_source_empty", "knn_dim_mismatch",
    "knn_vec_extension_missing", "knn_zero_results", "knn_row_corrupt",
    "knn_query_vector_failed", "knn_index_schema_mismatch", "knn_smoke_ok",
    # расширение asap-4/волна B (Cover Style production path, spec §2 B.1/B.4,
    # ADR-1028-7 D6; §17.2 расширяемый). Видимый fail-open: каждый ранний
    # выход Style stage — отдельный reason code вместо generic-схлопывания
    # в `style_failed` (прод-факт Q14/Q15: `not_configured` тонул в generic).
    # `style_failed`/`edit_unsupported` остаются (совместимость/umbrella).
    "no_style", "profile_missing", "disabled", "connection_missing",
    "reference_missing", "capability_unknown", "not_configured",
    # расширение asap-4/волна C (Summary full-window, spec §3 C.1–C.4,
    # ADR-1028-7 D7; §17.2 расширяемый). Quote-контур §53.1: distinct reason
    # codes вместо generic-схлопывания в `quote_attribution` (umbrella
    # остаётся для совместимости логов; Analytics видит подпричину);
    # capacity guard §51 (deterministic repair вместо whole-run invalid);
    # Legacy full-window §56/§57 (видимый coverage вместо тихого XML-cap).
    "quote_text_not_found", "quote_speaker_unresolved",
    "quote_speaker_mismatch", "quote_source_ambiguous",
    "quote_attribution_repaired",
    "l1_capacity_sharded", "l1_capacity_repaired",
    "legacy_full_window", "legacy_coverage_degraded",
    # расширение asap-4/волна D (Hybrid L2 Writer/Reviewer bounded revision,
    # spec §4 D.4/D.5, ADR-1028-7 D3/D5; §17.2 расширяемый). Review/revision
    # исходы вместо generic-схлопывания: bounded revision исчерпан (≤2) —
    # Legacy; reviewer outage — publish degraded (ADR D3.5, не success).
    "l2_review_rejected", "l2_review_unusable", "review_degraded",
    # расширение asap-4/волна E (Pipeline Analytics, spec §5 E.1, ADR-1028-7
    # D8; §17.2 расширяемый). Коды стадий текстовой ветки Саммари: контракты
    # L1 (summary_l1_contract) и mapped-классы LLM-ошибок для стадийных
    # событий SUMMARY_* (§61.3: человеческие переводы по коду).
    "too_many_facts", "too_many_threads", "too_many_facts_total",
    "rate_limit", "timeout",
    # расширение asap-4.1/волна 2 (зона A: SourceWindow + capacity engine,
    # ADR-1028-8 D1/D2; §17.2 расширяемый). Source window / capacity /
    # coverage ledger: distinct reason codes вместо generic-схлопывания
    # (правило честных кодов ADR-1028-7 D6.3 сохраняется).
    "fits_effective_context",
    "serialized_payload_exceeds_effective_context",
    "capacity_cache_invalidated", "capacity_overflow",
    "fits_after_fallback", "segment_artifacts_exist",
    "segment_restored", "segment_failed_after_restore",
    "coverage_ledger_missing",
    # расширение asap-4.1/волна 3 (зона B: L1 semantic map v1, ADR-1028-8
    # D3; §17.2 расширяемый). Компактность карты: compaction/minimal-map —
    # честный degraded рядом с результатом (никогда не ok-маска).
    "map_compacted", "map_degraded", "semantic_map_unavailable",
    "minimal_map_synthesized",
    # расширение asap-4.1/волна 4 (зона D: LLMExecutionSupervisor,
    # ADR-1028-8 D5; §17.2 расширяемый). Честные time/retry-причины вместо
    # misleading `total_budget_exceeded` (§30 ТЗ: «budget» не должен
    # выглядеть как денежный balance): fuse / исчерпание попыток / stall /
    # отказ слать oversized payload в меньший fallback.
    "execution_deadline_exceeded", "retry_time_budget_exhausted",
    "provider_stalled", "fallback_capacity_smaller",
    # расширение mca-06/10.33 (sleep paradigms: единый gate-resolver, 8 причин
    # §3.3 + counters_error §3.4 + исторический профиль/возраст/enrichment §4;
    # ADR-1028-9 D1/D2/D3; §17.2 расширяемый). Словарь один — второй не
    # создаётся; `_DEEP_REASON_MAP` не дублируется.
    "master_sleep_off", "deep_sleep_off", "rag_off",
    "memory_service_missing", "schedule_outside_window", "queue_busy",
    "cooldown", "resource_limit", "counters_error",
    "missing_timestamp", "enrichment_paused", "enrichment_completed",
    "history_fts_fallback", "history_profile_empty",
    # расширение mca-06/блоки F+G (T-4724/T-4725): backoff ошибок ≠ cooldown
    # (различимая причина в detail/отчёте) и anti-race manual-прогона.
    "backoff", "manual_recheck",
    # расширение mca-08/блоки A+B (ADR-1028-11 D7/D9; санкции §9.4 — ровно +9
    # на фичу, единый словарь): notable-события политики уточнения
    # (per-reply «успехов» read-side нет).
    "clarification_asked", "clarification_assumption_used",
    # mca-08/блоки C+D (ADR-1028-11 D3–D8; те же +9 — добирают оставшиеся 7):
    # CRUD scoped-просьб (notable-only) + form-гарды постпроцессора
    # («форма только»; reason_code form-гарда = эквивалент meaning_changed,
    # отдельного кода сверх санкции нет).
    "style_request_recorded", "style_request_ambiguous_skipped",
    "style_request_denied", "style_request_superseded",
    "style_request_expired",
    "form_guard_rejected", "form_guard_leak_blocked",
    # расширение mca-15/блоки A+B (ADR-1028-12 D9; санкции §9.4 — до +11
    # на фичу, единый словарь; блоки C+D добирают numeric_claim_*):
    # intent-цель (три кода), статусы измерения (ошибка ≠ 0, частичный
    # корпус ≠ точный счёт, unsupported ≠ «ничего не найдено») и truncation.
    "chat_stats_intent", "historical_evidence_intent", "social_banter_intent",
    "stats_count_error", "stats_partial_corpus", "stats_unsupported",
    "insufficient_output_budget",
    # mca-15/блоки C+D (ADR-1028-12 D9; те же +11 — добирают ровно 4):
    # numeric-гард на всех путях отправки (нарушение/коррекция/fallback) и
    # перепроверка старых lore-агрегатов (lore не удаляется).
    "numeric_claim_mismatch", "numeric_claim_corrected",
    "numeric_claim_fallback", "lore_stats_recheck_flagged",
    # расширение mca-11/блоки A+B (ADR-1028-13 D8; санкции §9.4 — ровно +1
    # на фичу, единый словарь): расход с неизвестной ценой честно отделён от
    # нуля (unknown ≠ 0); прочие причины переиспользуются (delivery_unknown/
    # financial_limit_reached/tool_step_limit/deadline_exceeded/...).
    "cost_unknown",
    # расширение mca-10a (ADR-1028-14 D10; санкция §13.4 — ровно +2 в единый
    # словарь): активация подтверждена реальной валидной партией (не HTTP 200/
    # mock/fallback) и квота провайдера исчерпана/429. Прочие причины
    # (provider_*/auth_failed/validation_failed/timeout/rate_limit/
    # delivery_unknown/random_fallback/disabled/no_eligible_alternative/
    # invalid_url/scheme_not_allowed/redirect_blocked) переиспользуются.
    "quantum_activated", "quota_exhausted",
    # расширение mca-16 (ADR-1028-15 D10; санкция §12.4 — ровно +10 в единый
    # словарь): notable-события банка опыта. `validation_failed` переиспользуется
    # из словаря выше; `source_revision_changed`/`insufficient_evidence`/
    # `contradictory_evidence`/`stale_context`/`no_relevant_memory`/
    # `budget_exceeded`/`retrieval_empty` — существующие. Второй словарь
    # запрещён; per-turn `retrieved`/`applied` — ≤1 на ход (не per-item).
    "experience_recorded", "lesson_proposed", "validation_passed",
    "activated", "retrieved", "applied", "feedback_linked",
    "utility_updated", "suspended", "superseded",
    # расширение mca-09 (ADR-1028-16 D9; санкция §11.4 — ровно +6 в единый
    # словарь): notable-события Intent/инициативы. `stale_context`/
    # `already_answered`/`intent_closed`/`intent_not_due`/`intent_expired`/
    # `wrong_moment`/`no_new_contribution`/`insufficient_evidence`/
    # `random_fallback`/`delivery_unknown`/`direct_update_dedup_hit` —
    # существующие, переиспользуются; второй словарь запрещён.
    "intent_created", "intent_merged", "intent_fulfilled", "intent_abandoned",
    "intent_archived", "recheck_deferred",
    # расширение mca-10b (ADR-1028-17 D14; санкция spec §13.4 — ровно +10 в
    # единый словарь, 237→247): lifecycle/outcome применений случайности.
    # Переиспользуются без добавления: `no_eligible_alternative`, `disabled`,
    # `delivery_unknown`, `random_fallback`, `quantum_activated`/
    # `quota_exhausted`, коды пересмотра mca-06 (`superseded` и др.).
    # Второй словарь причин запрещён.
    "exploration_accepted", "exploration_rejected", "exploration_deferred",
    "exploration_failed", "exploration_used_in_reply", "exploration_stored_only",
    "exploration_not_used", "exploration_type_unavailable", "association_stale",
    "belief_review_unchanged",
    # расширение mca-18/блоки A+B (ADR-1028-18 §8.4; санкция T-5074 — ровно
    # +10 в единый словарь, 247→257; блоки A+B добавляют подмножество 3,
    # испускаемое их путями: disabled-статус мастера, ошибка сборки snapshot
    # (никогда не маскируется в пустоту — D2), неоднозначная атрибуция
    # («бот» без референта → ambiguous, D4). Блоки C–F добирают оставшиеся 7
    # (self_model_unavailable/self_model_stale/trait_conflict_core/
    # trait_step_limit/trait_reinforcement_dedup/legacy_trait_unverified/
    # trait_rule_rejected). Переиспользуется `disabled`. Второй словарь
    # причин запрещён.
    "self_model_disabled", "self_model_snapshot_error",
    "trait_attribution_ambiguous",
    # расширение mca-18/блоки C–F (ADR-1028-18 §8.4; те же +10 — добирают
    # оставшиеся 7 до санкционного frontier 247→257): недоступность/устарение
    # fallback'а (§28.5 `:1576`, честный НЕ-тихий-ON), конфликт правила с
    # ядром владельца, кап шага черты, дедуп повторного подкрепления,
    # legacy-запись без доказанного субъекта (candidate), отклонённое правило.
    "self_model_unavailable", "self_model_stale", "trait_conflict_core",
    "trait_step_limit", "trait_reinforcement_dedup",
    "legacy_trait_unverified", "trait_rule_rejected",
    # расширение mca-19 (ADR-1028-19 §8.5/D13; санкция T-5099 — ровно +12
    # в единый словарь, 257→269): честные исходы vision-контура. `no_text`/
    # `pending`/`ready` — статусы MediaAnalysis (v32), НЕ reason-коды.
    # 401/403/429/таймаут ≠ `main_model_no_vision` (spec D6: ошибка доступа/
    # временная недоступность + ограниченный retry — без ложного
    # авто-OFF); кросс-чат-кеш не переносит авторство/права (TH-5).
    # Второй словарь причин запрещён.
    "vision_disabled", "main_model_no_vision", "capability_check_pending",
    "vision_unsupported", "vision_unreadable", "vision_unavailable",
    "vision_failed", "vision_deferred", "vision_skipped_expired",
    "vision_rate_limited", "vision_stale_discarded", "vision_missing_source",
    # расширение mca-20 (ADR-1028-20 §8.5/D13; санкция T-5131 — ровно +10
    # в единый словарь, 269→279): честные исходы временного фактчека.
    # Дата-ОШИБКА извлечения ≠ дата-ОТСУТСТВИЕ (`temporal_date_extract_
    # failed` ≠ `temporal_date_unknown`, `:1805`); extracted-конфликт не
    # разрешается молча; no-false-acceptance: отказ поиска/исчезнувший
    # первоисточник ≠ refuted. Второй словарь причин запрещён.
    "temporal_envelope_rejected", "temporal_date_unknown",
    "temporal_date_extract_failed", "temporal_date_conflict",
    "temporal_insufficient_evidence", "temporal_source_unavailable",
    "temporal_media_pending", "temporal_fallback_mode",
    "temporal_cache_disabled", "fact_check_disabled",
    # расширение CFG-06 06G.3 (спор «кто это сказал»: локальная резолюция
    # по ConversationContext без совпадения → честный отказ, внешний поиск
    # не вызывается; privacy — участники чата не утекают в веб).
    "attribution_not_found",
    # расширение ASAP 8 v6.3 (B01/B02 W1-CHAT-INTEL; §17.2 — словарь
    # расширяемый): честные исходы observer инициативы и семантического
    # опыта; машинные оси при отсутствующем коде несут значение в stage.
    "initiative_writer_unavailable", "no_opportunities_24h",
    "hearsay_or_joke", "no_canonical_rule", "semantic_parse_error",
    # W5 (SOUL-18.2): причины инициативного молчания/отказов на пути
    # decision → L1 → writer → recheck → send. До этого расширения
    # `build_event` МОЛЧА (whitelist miss) выбрасывал `reason_code`, и
    # воронка показывала «silence без причины» — диагностика отсутствующих
    # отправок была невозможна. Значения — те же литералы, что эмитят
    # `mca_intents.note_decision` / `handle_initiative`.
    "default", "recent_reply",
    "l1_unavailable", "l1_silent", "l1_react",
    "recheck_demoted", "delivery_not_text",
    # W5 (SOUL-18.4): исход безопасной проверки «Проверить инициативу».
    "initiative_check_dry_run", "initiative_check_published",
    "initiative_check_no_publish",
    # W5 (SOUL-18.6): сопоставление доставленной инициативы с манифестом
    # Core/Style (ревизии в config_version, не текст).
    "initiative_delivered_manifest",
    # Аудит телеметрии доставки инициативы (24.10.2026, G5): технические
    # исходы привязки цели, выбранной L1 (литералы уже эмитились
    # `_validate_plan_target`/отправкой, но whitelist их выбрасывал → причина
    # отмены терялась). Метки для них уже есть в
    # `initiative_observer.reason_label`. Второй словарь не вводится.
    "target_invalid", "target_missing", "target_no_tg_id", "target_stale",
    "target_addressee_mismatch", "target_unavailable", "target_gone",
    # ASAP-EVIDENCE-ROUTING-01 v3 (§1.4; санкция — РОВНО +3 в единый словарь):
    # честная семантика runtime evidence-политики. Подпричина skip'а едет
    # отдельным полем события (`usage_json`), а не вторым кодом словаря:
    # `evidence_skipped` — внешний вызов не нужен/невозможен по нормальному
    # основанию; `evidence_reused` — свежий claim-bound источник переиспользован.
    #
    # BGS-02: постцензура снята — неподтверждённое утверждение больше НЕ
    # удаляется, поэтому активный код наблюдения — `..._observed` (код + место
    # в событии `EVIDENCE_EGRESS_CHECK`). `..._removed` остаётся ТОЛЬКО
    # декодером уже записанных строк истории: производителя у него нет.
    "evidence_skipped", "evidence_reused",
    "evidence_unverified_claim_observed",
    "evidence_unverified_claim_removed",
    # FC-OBSERVABILITY-01 (07.11.2026): коды, которые ветка допуска фактчека
    # РЕАЛЬНО эмитит в `reason_code` (`tf.stage_event`/deliver-швы), но которых
    # не было в словаре — `build_event` молча выбрасывал причину, и прогон был
    # восстановим только по соседним `factcheck_admission`/entity_ids.
    # Перечень снят с фактических мест эмиссии:
    # `factcheck_orchestrator` (deliver: ambiguous/no_claim/unavailable),
    # `factcheck_service` (temporal_search: единый retrieval),
    # `_guard_outbound` (находки speech-guard — класс события, а не их текст).
    "ambiguous_needs_clarification", "no_claim_after_context",
    "unsafe_or_unavailable_target", "unified_retrieval",
    "speech_guard_flagged",
    # расширение MEMORY-06 (§4.4/§7.1, единый retrieval): честные исходы
    # расширенного запроса и гейтов уместности — `ambiguous_subject` /
    # `subject_mismatch` (память не уместна), `invalid_purpose` /
    # `invalid_limit` / `limit_not_allowed` (невалидный ui_search-запрос).
    "ambiguous_subject", "subject_mismatch", "invalid_purpose",
    "invalid_limit", "limit_not_allowed",
    # MOD-ACL-UX-01 M2 (§2.2 ТЗ, единый словарь): машинные коды состояния
    # capability. Эмитятся проверкой перед side effect (`capability_off` —
    # пользовательский выбор чата выключен; `emergency_block` — аварийная
    # env-ось; `permission_denied` — нет права читать; `consent_required` —
    # чат не подтвердил участие в opt-in; `not_ready` — предпосылки не
    # выполнены без конкретной группы). `<group>_missing:<name>` и
    # `gate_conflict:<x>` остаются динамическими и попадают в словарь через
    # свои точные литералы там, где реально эмитятся, а не как шаблон.
    "capability_off", "emergency_block", "permission_denied",
    "consent_required", "not_ready",
    # SMART-EXECUTION-RELIABILITY-01 I4 (2026-11-14): producer-коды, которые
    # реально уходили в прод с маркером `unmapped:<sha8>` (production recon
    # §8: 18d14796, 4f8aced7, a999e0fd, 373cf2f7, d07c353d, 69e80269,
    # 38dc4799, 54c94ee2) + соседние коды тех же emit-путей, доказанные по
    # коду (тот же `emit_mca_event`). Словарь расширяемый и ОДИН — второго
    # реестра нет; классификация остаётся на outcome/level эмиттера:
    #   * informational/skip (НЕ failure): свежий поток и уроки;
    #   * success: проходы детектора/архива/выборок.
    # Experience: свежий поток/устаревшие уроки (mca_experience_jobs._emit,
    # mca_experience._emit).
    "fresh_stream_lag", "stale_belief", "lesson_contradiction",
    # Experience: детектор обратной связи (закрытый набор классов —
    # DETECTOR_CLASS_*; `detector_<class>` эмитится шаблоном).
    "detector_scan", "detector_preference", "detector_correction",
    "detector_fact_user",
    # Experience: архивный проход (выбор направления/покрытие окна).
    "archive_direction", "archive_coverage",
    # Humor/примеры: отбор few-shot примеров и остановка обучения владельцем.
    "samples_selected", "owner_reset_learning",
    # Cover/Summary стадии (`summary_generator` → `emit_cover_event`).
    "anomaly_recovered", "cover_context_missing", "limit_unknown",
    # Cover/publish: реальный failed исхода publish (Meta-test I4 нашёл
    # этот литерал тем же способом; классификация — failed, как у эмиттера).
    "prompt_limit_exceeded",
    # Fact-check tool-маршрут (`tool_router` → `stage_event`).
    "tool_claim",
    # LP-12-C (§12.6, единый словарь): исходы социальных источников.
    # `no_native_search` — подтверждённое отсутствие нативного поиска
    # у площадки (не сбой и не «ничего не найдено»); `no_native_archive` —
    # отсутствие публичного архива; `board_not_allowed` — доска вне
    # управляемого списка разрешённых (без сети).
    "no_native_search", "no_native_archive", "board_not_allowed",
})

# FC-OBSERVABILITY-01: whitelist-miss больше НЕ теряет причину. Неизвестный код
# остаётся в событии стабильным маркером `unmapped:<sha256[:8]>`; сам код в
# события/логи не попадает (поле причины в общем случае приходит из свободного
# поля — текст чата/секреты логировать запрещено, R17).
UNMAPPED_REASON_PREFIX = "unmapped:"


def unmapped_reason_marker(value) -> str:
    """Стабильный fallback-маркер для кода вне словаря (без утечки текста).

    Один и тот же неизвестный код → один и тот же маркер (корреляция событий
    сохраняется), а сырое значение восстановимо только у владельца кода.
    """
    text = str(value)
    digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:8]
    return f"{UNMAPPED_REASON_PREFIX}{digest}"


# ── контракт полей §17.1 ────────────────────────────────────────────────────
# R17-safe типы (id/числа/enum/короткие строки) — реиспользуем валидатор
# `agentic_events._safe_value` (единый whitelist-механизм).
_ID_FIELDS = frozenset({
    "trace_id", "operation_id", "parent_operation_id", "chat_id",
    "message_id", "trigger_ref", "entity_id",
    # v19 (`mca-17a`): span-контракт §27.3 — идентификаторы/link-safe строки.
    "pipeline_run_id", "span_id", "parent_span_id", "job_id", "attempt_id",
    "causation_id", "checkpoint_ref",
    # asap-4 волна E (spec §61.9: drill-down «selected style»; R17-safe id).
    "style_id",
})
_NUMERIC_FIELDS = frozenset({
    "duration_ms", "attempt", "cost_usd", "input_tokens", "output_tokens",
    "queue_depth", "queue_age_ms",
    # v19 (`mca-17a`): sequence/heartbeat/progress/deadline (unix/счётчик).
    "event_sequence", "heartbeat_at", "progress_at", "deadline_at",
    # asap-4 волна E (spec §61.9: «style revision» в drill-down; число).
    "style_revision",
})
_CODE_FIELDS = frozenset({
    "level", "outcome", "component", "stage", "reason_code", "config_version",
    "model", "provider", "status",
    # v19 (`mca-17a`): тип/версия pipeline (§27.3).
    "pipeline_type", "pipeline_version",
})
_JSON_FIELDS = frozenset({
    "entity_ids", "usage_json", "error_json", "source_ref_json",
    # v19 (`mca-17a`): JSON-массив linked span id (§27.3).
    "linked_span_ids",
})
_SHORT_FIELDS = frozenset({"event_name"})

ALLOWED_FIELDS = (
    _ID_FIELDS | _NUMERIC_FIELDS | _CODE_FIELDS | _JSON_FIELDS
    | _SHORT_FIELDS | frozenset({"schema_version", "ts"})
)

# ── bounded in-memory буфер терминальных событий (A53: неограниченный запрещён)
_PENDING_MAX = 256
_pending: "collections.deque[dict]" = collections.deque(maxlen=_PENDING_MAX)
# Счётчик отброшенных при переполнении буфера (видимый gap/degraded, A53).
_dropped_total = 0

# ── ограниченный дисковый spool (§27.7/D11) ─────────────────────────────────
# При недоступном хранилище события уходят в bounded JSONL-spool (не в
# бесконечный RAM); переполнение → видимые `gaps`. Счётчики недоставленных/
# потерянных + `telemetry_degraded` отдаются адаптером метрик.
_spooled_total = 0
_gaps_total = 0
_degraded = False


def _spool_path() -> str:
    """Путь spool-файла (env `MCA_TELEMETRY_SPOOL_PATH` либо tempdir)."""
    path = os.getenv("MCA_TELEMETRY_SPOOL_PATH")
    if path:
        return path
    return os.path.join(tempfile.gettempdir(), "adminbot_mca_events_spool.jsonl")


def dropped_total() -> int:
    """Число событий, потерянных из-за переполнения bounded-буфера (A53)."""
    return _dropped_total


def spooled_total() -> int:
    """Число событий, отложенных в дисковый spool (не потерянных)."""
    return _spooled_total


def gaps_total() -> int:
    """Число событий, потерянных из-за исчерпания spool/буфера (A53)."""
    return _gaps_total


def telemetry_degraded() -> bool:
    """Телеметрия деградирована (flush падал/spool непуст) — A53."""
    return _degraded


def spool_size() -> int:
    path = _spool_path()
    try:
        if not os.path.exists(path):
            return 0
        with open(path, "r", encoding="utf-8") as fh:
            return sum(1 for line in fh if line.strip())
    except Exception:
        return 0


def pending_size() -> int:
    return len(_pending)


def reset_pending() -> None:
    """Очистить буфер и счётчики spool (тесты)."""
    global _dropped_total, _spooled_total, _gaps_total, _degraded
    _pending.clear()
    _dropped_total = 0
    _spooled_total = 0
    _gaps_total = 0
    _degraded = False


def _spool_append(events: list[dict]) -> None:
    """Дописать события в bounded spool; переполнение → drop oldest (gaps)."""
    global _spooled_total, _gaps_total, _degraded
    if not mca_gates.telemetry_spool_enabled():
        _degraded = True
        _gaps_total += len(events)
        return
    max_events = mca_gates.telemetry_spool_max_events()
    path = _spool_path()
    try:
        existing: list[str] = []
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                existing = [line for line in fh if line.strip()]
        lines = existing + [json.dumps(e, ensure_ascii=False) for e in events]
        if len(lines) > max_events:
            drop = len(lines) - max_events
            _gaps_total += drop
            lines = lines[drop:]
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + ("\n" if lines else ""))
        os.replace(tmp, path)
        _spooled_total += len(events)
        _degraded = True
    except Exception:
        # Spool недоступен → не бесконечный RAM-буфер: считаем как gap.
        _gaps_total += len(events)
        _degraded = True


def _read_spool_events() -> list[dict]:
    """Прочитать события из spool (JSONL); битые строки пропускаются."""
    path = _spool_path()
    events: list[dict] = []
    try:
        if not os.path.exists(path):
            return events
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                    if isinstance(ev, dict):
                        events.append(ev)
                except Exception:
                    continue
    except Exception:
        return events
    return events


def _clear_spool() -> None:
    try:
        path = _spool_path()
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass





def _sanitize_str(value: str, limit: int = 200) -> str:
    """R17: маскировать секреты и усечь; пробелы допустимы (это лог-контракт)."""
    text = str(value)
    if len(text) > limit:
        text = text[:limit]
    return sanitize(text)


def build_event(event_name: str, *, outcome: str, level: str = LEVEL_INFO,
                **fields) -> dict | None:
    """Собрать R17-safe событие контракта §17.1 (или `None` при невалидном).

    Обязательные: `event_name`, `outcome`. Небезопасные ключи/значения
    отбрасываются. `ts` — UTC unix; `trace_id` = run_id/correlation_id."""
    try:
        name = _safe_value("event_name", event_name)
        if not name:
            return None
        if outcome not in ALL_OUTCOMES:
            return None
        if level not in LEVELS:
            level = LEVEL_INFO
        event: dict = {
            "schema_version": SCHEMA_VERSION,
            "ts": int(time.time()),
            "event_name": name,
            "outcome": outcome,
            "level": level,
        }
        for key, value in fields.items():
            if key in ("event_name", "outcome", "level", "schema_version",
                       "ts"):
                continue
            if key not in ALLOWED_FIELDS:
                continue
            if key in _JSON_FIELDS:
                if value is None:
                    continue
                # B-MCA13-1: сериализованный JSON проходит sanitize() —
                # секретоподобные значения в контейнере маскируются.
                event[key] = sanitize(
                    json.dumps(value, ensure_ascii=False))[:2000]
                continue
            if key in _SHORT_FIELDS:
                if isinstance(value, str) and value.strip():
                    event[key] = _sanitize_str(value, 120)
                continue
            if key in _NUMERIC_FIELDS:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    continue
                event[key] = value
                continue
            if key in _CODE_FIELDS:
                if key == "reason_code":
                    # FC-OBSERVABILITY-01: код вне словаря не пропадает молча
                    # (`None`/pop раньше делал прогон невидимым): остаётся
                    # стабильный маркер + WARN без сырого значения.
                    code = "" if value is None else str(value)
                    if code in REASON_CODES:
                        event[key] = code
                    elif code:
                        marker = unmapped_reason_marker(code)
                        event[key] = marker
                        logger.warning(
                            "mca_event unmapped reason_code | event=%s | "
                            "marker=%s | chars=%d", name, marker, len(code))
                    continue
                clean = _safe_value(key, value)
                if clean is not None:
                    # B-MCA13-1: строковые code/enum-поля тоже маскируются —
                    # value может быть regex-совместимым секретом (token).
                    event[key] = _sanitize_str(str(clean), 120)
                continue
            if key in _ID_FIELDS:
                clean = _safe_value(key, value)
                if clean is not None:
                    event[key] = _sanitize_str(str(clean), 120)
        return event
    except Exception:      # fail-open: контракт не рвёт поток
        return None


def _emit_log(event: dict) -> None:
    """Структурная строка лога (R17-safe; start и все стадии).

    B-MCA13-1: строка дополнительно проходит `sanitize()` (defense-in-depth).
    L-MCA13-2: уровень события отражается в логе (WARN/ERROR не как INFO)."""
    try:
        parts = [f"{k}={v}" for k, v in event.items()
                 if k not in ("schema_version",)]
        line = sanitize("mca_event=%s | %s" % (
            event.get("event_name"), " | ".join(parts)))
        level = str(event.get("level") or LEVEL_INFO).upper()
        if level == LEVEL_ERROR:
            logger.error(line)
        elif level == LEVEL_WARN:
            logger.warning(line)
        else:
            logger.info(line)
    except Exception:      # pragma: no cover
        return


def emit_mca_event(event_name: str, *, outcome: str,
                   level: str = LEVEL_INFO, **fields) -> dict | None:
    """Fail-open точка эмиссии контракта §17.1 (по ADR-1027-2 D2).

    Синхронная, никогда не бросает: kill-switch → сборка события → лог →
    (если терминальный и телеметрия ON) bounded-буфер под durable-write.
    Дurable-запись выполняет `flush_events(db)` (фоново/на shutdown) через
    общий write-механизм `mca-01`, чтобы не блокировать hot-path."""
    try:
        if not mca_gates.event_contract_enabled():
            return None
        event = build_event(event_name, outcome=outcome, level=level, **fields)
        if event is None:
            return None
        _emit_log(event)
        # Буфер durable-персистенции: терминальные события (MCA-13) + любые
        # span-события (start/стадии §27.3 — начало/переходы run обязательны,
        # §27.7). При OFF `MCA_TRACE_SPAN_ENABLED` span-полей нет → поведение
        # ровно как в baseline (только терминальные).
        is_span = bool(event.get("pipeline_run_id") or event.get("span_id"))
        if ((event["outcome"] in TERMINAL_OUTCOMES or is_span)
                and mca_gates.telemetry_store_enabled()):
            global _dropped_total
            if len(_pending) >= _PENDING_MAX:
                _dropped_total += 1      # видимый gap (A53), не молчаливая потеря
            _pending.append(event)
        return event
    except Exception:      # fail-open: поток не рвём
        return None


_MCA_EVENTS_INSERT_COLS = (
    "ts", "level", "event_name", "outcome", "trace_id", "operation_id",
    "parent_operation_id", "chat_id", "component", "stage", "reason_code",
    "duration_ms", "attempt", "config_version", "model", "provider",
    "entity_ids", "usage_json", "error_json", "source_ref_json",
    "pipeline_run_id", "pipeline_type", "pipeline_version", "span_id",
    "parent_span_id", "linked_span_ids", "job_id", "attempt_id",
    "causation_id", "event_sequence", "status", "heartbeat_at", "progress_at",
    "deadline_at", "checkpoint_ref",
)
_MCA_EVENTS_INSERT_SQL = (
    "INSERT INTO mca_events (" + ", ".join(_MCA_EVENTS_INSERT_COLS)
    + ") VALUES (" + ",".join("?" * len(_MCA_EVENTS_INSERT_COLS)) + ")")


#: G6 (аудит 24.10.2026): у этих событий `entity_id` — correlation инициативы
#: (Observer передаёт туда correlation_id). Только для них допускается
#: перенос в `trace_id`; остальные события сохраняют §17.1-семантику
#: (`trace_id` = run/correlation, intent/episode/capability id туда не едут).
_ENTITY_ID_CORRELATION_EVENTS = frozenset({
    "initiative_decided", "initiative_sent", "initiative_reacted",
})


async def _insert_event(conn, ev: dict) -> None:
    """Вставить событие (v19-колонки, nullable=честный unknown).

    G6 (аудит 24.10.2026): скалярный `entity_id` — correlation Observer-событий
    инициативы. Отдельной колонки `entity_id` в `mca_events` нет, нового DDL в
    этой правке нет, поэтому для ТОЛЬКО инициативных событий значение не
    теряется: при пустом `trace_id` оно едет в `trace_id` (по контракту §17.1
    `trace_id` = run_id/correlation_id). Заполненный `trace_id` приоритетнее;
    прочие события (`intent_*`, `capability_*`, episodes/experience) не
    переинтерпретируются."""
    row = ev
    entity_id = ev.get("entity_id")
    if (entity_id and not ev.get("trace_id")
            and ev.get("event_name") in _ENTITY_ID_CORRELATION_EVENTS):
        row = dict(ev)
        row["trace_id"] = entity_id
    await conn.execute(_MCA_EVENTS_INSERT_SQL,
                       tuple(row.get(c) for c in _MCA_EVENTS_INSERT_COLS))


async def flush_events(db) -> int:
    """Слить буфер (+spool) событий в `mca_events` (+агрегаты).

    Одна короткая транзакция через write-механизм `mca-01`. Возвращает число
    записанных событий. При недоступном хранилище — ограниченный дисковый
    spool + `telemetry_degraded`/`gaps` (§27.7); бесконечный RAM-буфер
    запрещён. Fail-safe: ошибка БД не роняет вызывающего.

    B-MCA17A-2/F2: буфер **своп-очереди** — снимок и очистка выполняются
    синхронно (без `await` между ними; event-loop однопоточный), поэтому
    события, эмитированные другой корутиной во время `await write_transaction`,
    попадают в УЖЕ пустую очередь и не теряются. Никакого `_pending.clear()`
    после `await` (прежний тихий drop)."""
    global _degraded
    if db is None:
        return 0
    enabled = mca_gates.telemetry_store_enabled()
    if not enabled:
        return 0
    # Снапшот + очистка — синхронно (атомарно относительно event loop).
    pending = list(_pending)
    _pending.clear()
    spool_events = _read_spool_events()
    batch = spool_events + pending
    if not batch:
        _degraded = _dropped_total > 0 or _gaps_total > 0
        return 0

    async def _body(conn):
        written = 0
        for ev in batch:
            await _insert_event(conn, ev)
            written += 1
            if ev.get("level") == LEVEL_ERROR and ev.get("error_json"):
                await _upsert_aggregate(conn, ev)
            # S-03: durable QAN run funnel aggregates in the same transaction
            # as event persistence (survives event TTL/prune). Fail-open per
            # event so an old/partial DB cannot block event delivery.
            if (str(ev.get("component") or "") == "random"
                    and str(ev.get("event_name") or "").startswith(
                        "random_uses")):
                try:
                    from services import mca_exploration as _mx
                    await _mx.record_funnel_event(conn, ev)
                except Exception:
                    logger.debug("[mca_events] funnel aggregate skipped",
                                 exc_info=True)
        return written

    try:
        written = await db.write_transaction(_body, op_name="mca_events_flush")
    except Exception:
        logger.warning("[mca_events] flush failed — events -> bounded spool",
                       exc_info=True)
        # Снимок уже снят из очереди; новые события (после свопа) остаются.
        _spool_append(pending)
        return 0
    # Успех: очистить spool (снимок очереди уже выведен из буфера свопом).
    if spool_events:
        _clear_spool()
    _degraded = _dropped_total > 0 or _gaps_total > 0
    return written


async def _upsert_aggregate(conn, ev: dict) -> None:
    """Агрегат повторяющейся ошибки (fingerprint) — сбой НЕ исчезает (D6)."""
    try:
        fingerprint = ":".join([
            str(ev.get("event_name") or ""),
            str(ev.get("component") or ""),
            str(ev.get("reason_code") or ""),
            _error_type(ev.get("error_json")),
        ])[:200]
        await conn.execute(
            "INSERT INTO mca_event_aggregates (fingerprint, count, first_ts, "
            "last_ts, first_trace_id, first_error_json) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(fingerprint) DO UPDATE SET "
            "count = count + 1, last_ts = excluded.last_ts",
            (fingerprint, 1, ev.get("ts"), ev.get("ts"),
             ev.get("trace_id"), ev.get("error_json")))
    except Exception:      # pragma: no cover - агрегат не должен рвать flush
        return


def _error_type(error_json) -> str:
    try:
        data = json.loads(error_json) if isinstance(error_json, str) \
            else (error_json or {})
        return str(data.get("type") or "")[:64]
    except Exception:
        return ""


def build_error_metadata(exc: BaseException, *, stage: str | None = None,
                         retryable: bool | None = None,
                         recovery: str | None = None) -> dict:
    """§17.3: тип/очищенный stack/cause chain/стадия/retryability/восстановление.

    R17: stack маскируется; сырые значения не переносятся."""
    import traceback
    try:
        cleaned = sanitize("".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__)))
        cause = exc.__cause__ or exc.__context__
        return {
            "type": type(exc).__name__,
            "stack": cleaned[:2000],
            "cause": type(cause).__name__ if cause is not None else None,
            "stage": stage,
            "retryable": retryable,
            "recovery": recovery,
        }
    except Exception:      # pragma: no cover
        return {"type": type(exc).__name__}


# ── ретенция / чтение / метрики (v15) ───────────────────────────────────────

async def prune_events(db) -> int:
    """Ретенция терминальных событий `MCA_TERMINAL_EVENT_RETENTION_DAYS` (90d).

    События ручного изменения и происхождение памяти этой ротацией **не**
    удаляются (у них `component` из protected-набора — см. §17.3). Уважает
    kill-switch `MCA_TELEMETRY_STORE_ENABLED` (OFF → no-op)."""
    if db is None or not mca_gates.telemetry_store_enabled():
        return 0
    days = mca_gates.terminal_event_retention_days()
    cutoff = int(time.time()) - days * 86400
    protected = ("memory_manual", "memory_provenance")

    async def _body(conn):
        placeholders = ",".join("?" for _ in protected)
        cursor = await conn.execute(
            "DELETE FROM mca_events WHERE ts < ? AND (component IS NULL OR "
            f"component NOT IN ({placeholders}))",
            (cutoff, *protected))
        await conn.execute(
            "DELETE FROM mca_event_aggregates WHERE last_ts < ?", (cutoff,))
        return cursor.rowcount

    return int(await db.write_transaction(_body, op_name="mca_events_prune")
               or 0)


async def query_events(db, *, trace_id=None, chat_id=None, component=None,
                       reason_code=None, pipeline_run_id=None, span_id=None,
                       status=None, limit: int = 200,
                       offset: int = 0) -> list[dict]:
    """Фильтры §17.4/§27.3 (bounded LIMIT + серверная пагинация `offset`).

    Дополнительно (carry-over §94.5/SC-14): `pipeline_run_id`/`span_id`/
    `status` — связь событий по ID/sequence, а не по timestamp."""
    if db is None:
        return []
    clauses, params = [], []
    if trace_id is not None:
        clauses.append("trace_id = ?"); params.append(trace_id)
    if chat_id is not None:
        clauses.append("chat_id = ?"); params.append(chat_id)
    if component is not None:
        clauses.append("component = ?"); params.append(component)
    if reason_code is not None:
        clauses.append("reason_code = ?"); params.append(reason_code)
    if pipeline_run_id is not None:
        clauses.append("pipeline_run_id = ?"); params.append(pipeline_run_id)
    if span_id is not None:
        clauses.append("span_id = ?"); params.append(span_id)
    if status is not None:
        clauses.append("status = ?"); params.append(status)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(max(1, min(1000, int(limit))))
    params.append(max(0, int(offset)))
    order = ("ORDER BY pipeline_run_id, event_sequence"
             if pipeline_run_id is not None else "ORDER BY ts DESC")
    cursor = await db.db.execute(
        f"SELECT * FROM mca_events{where} {order} LIMIT ? OFFSET ?", params)
    return [dict(r) for r in await cursor.fetchall()]


async def capability_last_activity(db, chat_id: int, capability: str,
                                   key: str = "") -> str | None:
    """Последний chat-scoped факт работы capability из durable `mca_events`.

    Единственный production-источник оси `observed` (MOD-ACL-UX-01
    MAC-S2-AX-05): только реальные события этого чата с компонентом,
    закреплённым за capability в `module_registry`. Нет компонента/строки —
    честный None (не выводится из desired/effective_runtime)."""
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None:
        return None
    try:
        from services import module_registry
        components = module_registry.activity_components_for(capability, key)
    except Exception:
        return None
    if not components or chat_id is None:
        return None
    placeholders = ", ".join("?" for _ in components)
    cursor = await conn.execute(
        "SELECT MAX(ts) FROM mca_events "
        f"WHERE chat_id = ? AND component IN ({placeholders})",
        (int(chat_id), *components))
    row = await cursor.fetchone()
    ts = row[0] if row else None
    if ts is None:
        return None
    return datetime.datetime.fromtimestamp(
        int(ts), tz=datetime.timezone.utc).isoformat()


def make_activity_provider(db):
    """Провайдер `chat_params.set_activity_provider` поверх `mca_events`."""
    async def _provider(chat_id, capability, key):
        return await capability_last_activity(db, chat_id, capability, key)
    return _provider


async def query_run_events(db, run_id: str, *, limit: int = 500) -> list[dict]:
    """Связанные события одного run в порядке `event_sequence` (§27.3)."""
    return await query_events(db, pipeline_run_id=run_id, limit=limit)


# ── background-контур: wiring flush/prune (carry-over §94.5 п.4) ────────────
# Уважает ОБА kill-switch (`MCA_EVENT_CONTRACT_ENABLED` + `MCA_TELEMETRY_STORE_ENABLED`).
# Reassessment триггера «конкуренция записи» (§94.5 п.5): подключение flush в
# worker-loop активирует кандидат R2→R3 — запись батчей конкурирует за
# single-writer lock с direct flow (зафиксировано в evidence/threat).

_telemetry_task = None
_telemetry_stop = None
_full_flush_count = 0


def _telemetry_enabled() -> bool:
    # F6 (master-aware): `MCA_OBSERVABILITY_ENABLED` OFF → фоновый контур
    # flush/prune выключен (точный паритет baseline; carry-over mca-13 сам по
    # себе не запускает запись без mca-17a). Уважаются ОБА mca-13-гейта.
    return (mca_gates.observability_enabled()
            and mca_gates.event_contract_enabled()
            and mca_gates.telemetry_store_enabled())


async def flush_and_prune(db, *, prune: bool = False) -> dict:
    """Один проход фонового контура: flush (+ периодически prune). Fail-open."""
    if db is None or not _telemetry_enabled():
        return {"flushed": 0, "pruned": 0, "enabled": False}
    flushed = await flush_events(db)
    pruned = await prune_events(db) if prune else 0
    return {"flushed": flushed, "pruned": pruned, "enabled": True}


async def telemetry_loop(db, *, flush_interval_seconds: int = 60,
                         prune_every: int = 60, stop_event=None) -> None:
    """Периодический flush (+ редкий prune) в фоне (не на hot-path)."""
    global _full_flush_count
    iterations = 0
    while True:
        if stop_event is not None and stop_event.is_set():
            return
        try:
            iterations += 1
            await flush_and_prune(db, prune=(iterations % max(1, prune_every)
                                            == 0))
            _full_flush_count = iterations
        except Exception:
            logger.warning("[mca_events] telemetry loop iteration failed",
                           exc_info=True)
        try:
            if stop_event is not None:
                try:
                    await asyncio.wait_for(stop_event.wait(),
                                           timeout=flush_interval_seconds)
                    return
                except asyncio.TimeoutError:
                    continue
            await asyncio.sleep(flush_interval_seconds)
        except asyncio.CancelledError:
            return


def start_telemetry_flusher(db, *, flush_interval_seconds: int = 60,
                            prune_every: int = 60):
    """Запустить фоновый flush/prune (идемпотентно); OFF-гейт → None."""
    global _telemetry_task, _telemetry_stop
    if db is None or not _telemetry_enabled():
        return None
    if _telemetry_task is not None and not _telemetry_task.done():
        return _telemetry_task
    _telemetry_stop = asyncio.Event()
    _telemetry_task = asyncio.create_task(
        telemetry_loop(db, flush_interval_seconds=flush_interval_seconds,
                       prune_every=prune_every, stop_event=_telemetry_stop))
    return _telemetry_task


async def stop_telemetry_flusher(db=None) -> None:
    """Остановить фоновый контур (shutdown); финальный flush."""
    global _telemetry_task, _telemetry_stop
    if _telemetry_stop is not None:
        _telemetry_stop.set()
    if _telemetry_task is not None:
        try:
            await asyncio.wait_for(_telemetry_task, timeout=5)
        except Exception:
            _telemetry_task.cancel()
    _telemetry_task = None
    _telemetry_stop = None
    if db is not None and _telemetry_enabled():
        try:
            await flush_events(db)
        except Exception:
            pass


# ── §17.4: единый адаптер метрик витрины ────────────────────────────────────

# Группы §17.4 (ADR-1027-2 D9). Поле без источника → `available=False` и
# значения `None`: UNKNOWN отображается как «неизвестно», не 0/здоровье.
_METRIC_GROUPS = (
    "tasks", "lock", "cache", "providers", "degradations", "provenance",
    "memory", "archive", "initiatives", "delivery", "random", "cost",
    "downloads", "runtime",
)

# Защитный потолок разбора `usage_json` (bounded; витрина не читает весь стор).
_USAGE_SCAN_LIMIT = 1000


def _metric_group(available: bool = False, **values) -> dict:
    group = {"available": bool(available)}
    group.update(values)
    return group


def _unknown_metrics() -> dict:
    metrics = {name: _metric_group() for name in _METRIC_GROUPS}
    metrics["degradations"] = _metric_group(
        dropped_total=dropped_total(), spooled_total=spooled_total(),
        gaps_total=gaps_total(), degraded=telemetry_degraded())
    return metrics


async def _row(db, sql: str, params=()):
    """Одна строка или `None` (fail-open: адаптер не рвёт витрину)."""
    try:
        cursor = await db.db.execute(sql, params)
        return await cursor.fetchone()
    except Exception:
        return None


async def _rows(db, sql: str, params=()) -> list | None:
    try:
        cursor = await db.db.execute(sql, params)
        return await cursor.fetchall()
    except Exception:
        return None


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


async def metrics(db, *, runtime: dict | None = None) -> dict:
    """§17.4: единый адаптер метрик витрины (ADR-1027-2 D9).

    Источники: durable `mca_events` + `task_jobs` (SQLite), in-process
    счётчики `services.database` (`lock exhausted/retry`) и опциональный
    `runtime`-словарь живых источников (`cache_entries`, `rss_mb`,
    `downloads`, `provenance_coverage`, `histories`/`episodes`), который
    поставляет вызывающий контур (MCA-17a). Поле без источника → `None` и
    `available=False`: UNKNOWN ≠ 0/здоровье. Никогда не бросает.
    """
    runtime = runtime or {}
    result: dict = {
        "available": False,
        "source": "mca_events",
        "events_total": None,
        "errors_total": None,
        "degraded_total": None,
        "dropped_total": dropped_total(),
        "spooled_total": spooled_total(),
        "gaps_total": gaps_total(),
        "telemetry_degraded": telemetry_degraded(),
        "degraded_share": None,
        "metrics": _unknown_metrics(),
        "unknown": list(_METRIC_GROUPS),
    }
    if db is None:
        return result
    try:
        row = await _row(db, "SELECT COUNT(*) AS c FROM mca_events")
        if row is None:
            return result
        total = int(row["c"])
        errors = _int_or_none(
            (await _row(db, "SELECT COUNT(*) AS c FROM mca_events "
                            "WHERE level = ?", (LEVEL_ERROR,)))["c"]) or 0
        interrupted = _int_or_none(
            (await _row(db, "SELECT COUNT(*) AS c FROM mca_events "
                            "WHERE outcome = ?",
                        (OUTCOME_INTERRUPTED,)))["c"]) or 0
        dropped = dropped_total()
        result.update({
            "available": True,
            "events_total": total,
            "errors_total": int(errors),
            "degraded_total": int(interrupted),
            "dropped_total": int(dropped),
        })
        if total > 0:
            result["degraded_share"] = round(
                (int(interrupted) + int(dropped)) / total, 6)

        groups: dict = result["metrics"]

        # tasks/archive — durable очередь `task_jobs` (v14, `mca-01`).
        status_rows = await _rows(
            db, "SELECT status, COUNT(*) AS c FROM task_jobs GROUP BY status")
        if status_rows is not None:
            counts = {str(r["status"]): int(r["c"]) for r in status_rows}
            queued = counts.get("queued", 0)
            oldest = await _row(
                db, "SELECT MIN(created_at) AS m FROM task_jobs "
                    "WHERE status = 'queued'")
            queue_age = None
            if oldest is not None and oldest["m"] is not None:
                queue_age = max(0, int(time.time()) - int(oldest["m"]))
            groups["tasks"] = _metric_group(
                True, active=counts.get("running", 0), pending=queued,
                queue_depth=queued, queue_age_seconds=queue_age)
            archive_active = _int_or_none((await _row(
                db, "SELECT COUNT(*) AS c FROM task_jobs WHERE owner = "
                    "'archive' AND status IN ('queued', 'running')"))["c"])
            archive_rows = await _rows(
                db, "SELECT payload FROM task_jobs WHERE owner = 'archive' "
                    "AND status IN ('queued', 'running')")
            processed = 0
            have_processed = False
            for item in archive_rows or []:
                try:
                    data = json.loads(item["payload"])
                except Exception:
                    continue
                if isinstance(data, dict) and data.get("processed") is not None:
                    try:
                        processed += int(data["processed"])
                        have_processed = True
                    except (TypeError, ValueError):
                        continue
            groups["archive"] = _metric_group(
                True, active_jobs=int(archive_active or 0),
                processed=(processed if have_processed else None))

        # lock — in-process счётчики F0.5/MCA-01 (`services.database`).
        try:
            from services.database import (database_lock_exhausted_total,
                                           database_lock_retry_total)
            groups["lock"] = _metric_group(
                True, exhausted_total=database_lock_exhausted_total(),
                retry_total=database_lock_retry_total())
        except Exception:
            pass

        # providers — SYS-MODEL-LATENCY-OBSERVABILITY-01.
        # Раньше сюда попадали ВСЕ строки с provider != '' (включая
        # прогресс-снэпшоты COVER_STYLE_RUNNING с накопленным duration_ms и
        # логические SUMMARY_* вызовы вместе с image-генерацией) — отсюда
        # «средняя задержка модели 66с / максимум 18.5 мин». Теперь:
        #   * только терминальные события с duration_ms (не start/progress);
        #   * отдельно text/model и image/cover, by_event;
        #   * breakdown фаз из usage_json (queue/request/retry/fallback/
        #     primary/generation/network/attempts) — без смешения image.
        provider_rows = await _rows(
            db, "SELECT event_name, component, COUNT(*) AS c, "
                "SUM(CASE WHEN outcome = ? THEN 1 ELSE 0 END) AS e, "
                "AVG(duration_ms) AS a, MAX(duration_ms) AS m, "
                "MIN(duration_ms) AS mn "
                "FROM mca_events WHERE provider IS NOT NULL "
                "AND provider != '' AND duration_ms IS NOT NULL "
                "AND outcome IN (?, ?) "
                "GROUP BY event_name, component",
            (OUTCOME_FAILED, OUTCOME_SUCCESS, OUTCOME_FAILED))
        if provider_rows:
            def _cat(name, component):
                name_s = str(name or "")
                comp_s = str(component or "")
                if comp_s == "cover" or name_s.startswith("COVER_"):
                    return "image"
                if comp_s == "media_execution":
                    return "media"
                return "text"

            by_event: dict = {}
            category_acc: dict = {}
            totals = {"count": 0, "errors": 0, "sum": 0.0,
                      "max": None, "min": None}
            for row in provider_rows:
                name_s = str(row["event_name"] or "")
                comp_s = str(row["component"] or "")
                count = int(row["c"] or 0)
                errors_n = int(row["e"] or 0)
                avg_v = (float(row["a"])
                         if row["a"] is not None else None)
                max_v = _int_or_none(row["m"])
                min_v = _int_or_none(row["mn"])
                cat = _cat(name_s, comp_s)
                bucket = category_acc.setdefault(cat, {
                    "requests": 0, "errors": 0, "sum": 0.0,
                    "max": None, "min": None})
                bucket["requests"] += count
                bucket["errors"] += errors_n
                if avg_v is not None:
                    bucket["sum"] += avg_v * count
                if max_v is not None and (
                        bucket["max"] is None or max_v > bucket["max"]):
                    bucket["max"] = max_v
                if min_v is not None and (
                        bucket["min"] is None or min_v < bucket["min"]):
                    bucket["min"] = min_v
                totals["count"] += count
                totals["errors"] += errors_n
                if avg_v is not None:
                    totals["sum"] += avg_v * count
                if max_v is not None and (
                        totals["max"] is None or max_v > totals["max"]):
                    totals["max"] = max_v
                if min_v is not None and (
                        totals["min"] is None or min_v < totals["min"]):
                    totals["min"] = min_v
                by_event[name_s or comp_s] = {
                    "component": comp_s or None,
                    "category": cat,
                    "requests": count,
                    "errors": errors_n,
                    "latency_avg_ms": (round(avg_v, 3)
                                       if avg_v is not None else None),
                    "latency_max_ms": max_v,
                    "latency_min_ms": min_v,
                }

            def _summary(bucket):
                count = int(bucket["requests"] or 0)
                return {
                    "requests": count,
                    "errors": int(bucket["errors"] or 0),
                    "latency_avg_ms": (round(bucket["sum"] / count, 3)
                                       if count and bucket["sum"] else
                                       (0.0 if count else None)),
                    "latency_max_ms": bucket["max"],
                    "latency_min_ms": bucket["min"],
                }

            # Breakdown фаз из usage_json (bounded recent scan; только text).
            usage_rows = await _rows(
                db, "SELECT event_name, component, usage_json, duration_ms "
                    "FROM mca_events WHERE provider IS NOT NULL "
                    "AND provider != '' AND duration_ms IS NOT NULL "
                    "AND usage_json IS NOT NULL AND outcome IN (?, ?) "
                    "ORDER BY id DESC LIMIT ?",
                (OUTCOME_SUCCESS, OUTCOME_FAILED, 2000))
            phase_acc: dict = {}

            def _add_phase(name, value):
                try:
                    v = float(value)
                except (TypeError, ValueError):
                    return
                if v != v or v < 0:
                    return
                acc = phase_acc.setdefault(name, {
                    "count": 0, "sum": 0.0, "max": 0.0})
                acc["count"] += 1
                acc["sum"] += v
                if v > acc["max"]:
                    acc["max"] = v

            attempts_total = 0
            attempts_max = 0
            retries_total = 0
            fallback_requests = 0
            fallback_attempts = 0
            usage_events = 0
            for row in usage_rows or []:
                if _cat(row["event_name"], row["component"]) != "text":
                    continue
                try:
                    data = json.loads(row["usage_json"])
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                usage_events += 1
                for src_key, phase_name in (
                        ("queue_ms", "queue_ms"),
                        ("request_ms", "request_ms"),
                        ("retry_sleep_ms", "retry_sleep_ms"),
                        ("fallback_ms", "fallback_ms"),
                        ("primary_ms", "primary_ms"),
                        ("leg_duration_ms", "leg_ms"),
                        ("ttfa_ms", "ttfa_ms"),
                        ("generation_ms", "generation_ms"),
                        ("network_ms", "network_ms")):
                    if src_key in data:
                        _add_phase(phase_name, data.get(src_key))
                _add_phase("logical_total_ms", row["duration_ms"])
                try:
                    n_attempts = int(data.get("http_attempts") or 0)
                except (TypeError, ValueError):
                    n_attempts = 0
                if n_attempts > 0:
                    attempts_total += n_attempts
                    attempts_max = max(attempts_max, n_attempts)
                try:
                    retries_total += int(data.get("retries") or 0)
                except (TypeError, ValueError):
                    pass
                if bool(data.get("fallback")):
                    fallback_requests += 1
                try:
                    fallback_attempts += int(
                        data.get("fallback_attempts") or 0)
                except (TypeError, ValueError):
                    pass
            phases = {}
            for name, acc in phase_acc.items():
                count = int(acc["count"])
                phases[name] = {
                    "count": count,
                    "avg_ms": (round(acc["sum"] / count, 3)
                               if count else None),
                    "max_ms": round(acc["max"], 3) if count else None,
                    "total_ms": round(acc["sum"], 3) if count else None,
                }
            text_summary = _summary(category_acc.get("text", {
                "requests": 0, "errors": 0, "sum": 0.0,
                "max": None, "min": None}))
            image_summary = _summary(category_acc.get("image", {
                "requests": 0, "errors": 0, "sum": 0.0,
                "max": None, "min": None}))
            media_summary = _summary(category_acc.get("media", {
                "requests": 0, "errors": 0, "sum": 0.0,
                "max": None, "min": None}))
            all_summary = _summary(totals | {"requests": totals["count"]})
            groups["providers"] = _metric_group(
                True,
                requests=text_summary["requests"],
                errors=text_summary["errors"],
                latency_avg_ms=text_summary["latency_avg_ms"],
                latency_max_ms=text_summary["latency_max_ms"],
                latency_min_ms=text_summary["latency_min_ms"],
                text=text_summary,
                image=image_summary,
                media=media_summary,
                all=all_summary,
                by_event=by_event,
                request_latency_avg_ms=(phases.get("request_ms") or {}).get(
                    "avg_ms"),
                request_latency_max_ms=(phases.get("request_ms") or {}).get(
                    "max_ms"),
                logical_latency_avg_ms=(
                    phases.get("logical_total_ms") or {}).get("avg_ms"),
                logical_latency_max_ms=(
                    phases.get("logical_total_ms") or {}).get("max_ms"),
                breakdown={
                    "events_with_usage": usage_events,
                    "attempts_total": attempts_total,
                    "attempts_max": attempts_max,
                    "retries_total": retries_total,
                    "fallback_requests": fallback_requests,
                    "fallback_attempts": fallback_attempts,
                    "phases": phases,
                })

        # initiatives/delivery/random — распределение причин и исходов.
        reason_rows = await _rows(
            db, "SELECT reason_code, COUNT(*) AS c FROM mca_events "
                "WHERE reason_code IS NOT NULL GROUP BY reason_code "
                "ORDER BY c DESC LIMIT 50")
        if reason_rows is not None and total > 0:
            reasons = {str(r["reason_code"]): int(r["c"])
                       for r in reason_rows}
            groups["initiatives"] = _metric_group(
                True, silence_reasons=reasons)
            groups["random"] = _metric_group(
                True, fallback_total=reasons.get("random_fallback", 0),
                sources=None)
        delivery_rows = await _rows(
            db, "SELECT outcome, COUNT(*) AS c FROM mca_events "
                "WHERE component = 'delivery' GROUP BY outcome")
        if delivery_rows:
            groups["delivery"] = _metric_group(
                True, results={str(r["outcome"]): int(r["c"])
                               for r in delivery_rows})

        # cost — только реально переданный `usage_json` (bounded-скан).
        # ER-08 (решение владельца 02.11.2026): отсутствие тарифа НЕ является
        # нулевым расходом — строки без цены (`price_known=false`/нет
        # `cost_usd`) считаются отдельно (`unknown_rows`), чтобы сумма по
        # `by_category` не выглядела полной.
        usage_rows = await _rows(
            db, "SELECT component, usage_json FROM mca_events "
                "WHERE usage_json IS NOT NULL LIMIT ?", (_USAGE_SCAN_LIMIT,))
        by_category: dict = {}
        have_cost = False
        known_rows = 0
        unknown_rows = 0
        for item in usage_rows or []:
            try:
                data = json.loads(item["usage_json"])
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            cost = data.get("cost_usd", data.get("cost"))
            priced = data.get("price_known")
            if isinstance(cost, bool) or not isinstance(cost, (int, float)) \
                    or priced is False:
                unknown_rows += 1
                continue
            category = str(item["component"] or "unknown")
            by_category[category] = round(
                by_category.get(category, 0.0) + float(cost), 6)
            known_rows += 1
            have_cost = True
        if have_cost or unknown_rows:
            groups["cost"] = _metric_group(
                True, by_category=by_category, known_rows=known_rows,
                unknown_rows=unknown_rows,
                price_known=unknown_rows == 0)

        groups["degradations"] = _metric_group(
            True, interrupted=int(interrupted), dropped=int(dropped),
            spooled=spooled_total(), gaps=gaps_total(),
            degraded=telemetry_degraded(),
            share=result["degraded_share"])

        # Живые источники, поставляемые вызывающим контуром (MCA-17a).
        if runtime.get("cache_entries") is not None:
            groups["cache"] = _metric_group(
                True, entries=int(runtime["cache_entries"]))
        if runtime.get("provenance_coverage") is not None:
            groups["provenance"] = _metric_group(
                True, coverage=float(runtime["provenance_coverage"]))
        if (runtime.get("histories") is not None
                or runtime.get("episodes") is not None):
            groups["memory"] = _metric_group(
                True, histories=runtime.get("histories"),
                episodes=runtime.get("episodes"))
        if runtime.get("downloads") is not None:
            downloads = runtime.get("downloads") or {}
            groups["downloads"] = _metric_group(
                True, count=downloads.get("count"),
                bytes=downloads.get("bytes"))
        if runtime.get("rss_mb") is not None:
            groups["runtime"] = _metric_group(
                True, rss_mb=float(runtime["rss_mb"]))

        result["unknown"] = [name for name, group in groups.items()
                             if not group.get("available")]
        return result
    except Exception:      # fail-open: витрина не рвёт поток
        return result
