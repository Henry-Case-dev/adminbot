"""EPIC-LIVING-PERSONALITY v0.6 §6 — durable managed directives.

This module is the single durable store and execution contract for persistent,
scoped directives (an owner/admin request that must actually happen), as
opposed to a free-form personality prompt. It deliberately does **not** add a
second executor, tool loop, scheduler daemon or LLM classifier:

* a directive is a durable, revisioned row (scope, typed steps, trigger,
  limits, state, provenance, grant reference);
* execution reuses the existing ``services.action_grants`` authorization /
  emergency-stop store and the existing ``ToolRouter`` for tool steps;
* composite and deferred work is represented by per-step rows with a durable
  lease, so a restarted scheduler resumes after the last confirmed step and
  never repeats a completed one; a multi-message delivery additionally keeps a
  per-part cursor in its step row, so an interrupted sequence resumes after the
  last confirmed message without re-sending it;
* every side effect is checked through ``managed_action_gate`` +
  ``check_generation`` + ``consume_for_action`` **on the caller's
  ``DatabaseService`` instance** (never a raw connection), then the existing
  managed-action row is closed;
* a stopped scope blocks execution; cancelling a directive drops its pending
  deferred work; expiry is terminal;
* lifecycle changes use compare-and-set generations, and all observability is
  structured log events with machine ids (no message text/prompts); the
  matched event's own content/provenance is stored on its occurrence row
  (``action_directive_events.content_json``) for the authorized executor.

DDL is additive and owned here: `action_directives`,
`action_directive_steps`, `action_directive_events`,
`action_directive_audit`. The v54 migration step in ``services.database`` only
applies this module's DDL; PG is a no-op (operational SQLite registry).

Caller obligation: only trusted server code creates directives, after the real
owner/admin check and after issuing a durable ``paid_directive`` grant. Request
text/model output never becomes a directive by itself.
"""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import hashlib
import json
import logging
import re
import time
import uuid
import zoneinfo
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Mapping

from services import action_grants as _grants
from services import action_policy as _policy
from services import obligation_effects as _effects
from services import obligation_model as _obligations
from services import action_runtime as _ar
from services import capability_registry as _caps
from services import schedule_calendar as _calendar

logger = logging.getLogger(__name__)

# ── schema (owned here; applied by database v54) ──────────────────────────
DIRECTIVES_SCHEMA_VERSION = 54
DIRECTIVES_MIGRATION_STEP_NAME = "managed_directives_v54"
ACTION_DIRECTIVES_TABLE = "action_directives"
ACTION_DIRECTIVE_STEPS_TABLE = "action_directive_steps"
ACTION_DIRECTIVE_EVENTS_TABLE = "action_directive_events"
ACTION_DIRECTIVE_AUDIT_TABLE = "action_directive_audit"

ACTION_DIRECTIVES_DDL_SQLITE: tuple[str, ...] = (
    "CREATE TABLE IF NOT EXISTS action_directives ("
    " directive_id        TEXT PRIMARY KEY,"
    " owner_user_id       INTEGER,"
    " chat_id             INTEGER,"
    " scope_key           TEXT NOT NULL,"
    " source_text         TEXT NOT NULL DEFAULT '',"
    " source_kind         TEXT NOT NULL DEFAULT '',"
    " order_id            TEXT,"
    " session_id          TEXT,"
    " intent_id           TEXT,"
    " revision            INTEGER NOT NULL DEFAULT 1,"
    " generation          INTEGER NOT NULL DEFAULT 1,"
    " state               TEXT NOT NULL DEFAULT 'active',"
    " reason              TEXT NOT NULL DEFAULT '',"
    " trigger_json        TEXT NOT NULL DEFAULT '{}',"
    " steps_json          TEXT NOT NULL DEFAULT '[]',"
    " limits_json         TEXT NOT NULL DEFAULT '{}',"
    " targets_json        TEXT NOT NULL DEFAULT '{}',"
    " grant_id            TEXT NOT NULL DEFAULT '',"
    " grant_generation    INTEGER NOT NULL DEFAULT 0,"
    " run_count           INTEGER NOT NULL DEFAULT 0,"
    " completed_steps     INTEGER NOT NULL DEFAULT 0,"
    " event_counter       INTEGER NOT NULL DEFAULT 0,"
    " event_pending       INTEGER NOT NULL DEFAULT 0,"
    " last_event_key      TEXT NOT NULL DEFAULT '',"
    " next_due_at         INTEGER,"
    " starts_at           INTEGER,"
    " expires_at          INTEGER,"
    " lease_owner         TEXT NOT NULL DEFAULT '',"
    " lease_until         INTEGER,"
    " last_error          TEXT NOT NULL DEFAULT '',"
    " created_at          INTEGER NOT NULL,"
    " updated_at          INTEGER NOT NULL,"
    " idempotency_key     TEXT NOT NULL,"
    " UNIQUE (idempotency_key)"
    ")",

    "CREATE TABLE IF NOT EXISTS action_directive_steps ("
    " directive_id  TEXT NOT NULL,"
    " revision      INTEGER NOT NULL,"
    " occurrence    INTEGER NOT NULL,"
    " step_index    INTEGER NOT NULL,"
    " action_key    TEXT NOT NULL,"
    " state         TEXT NOT NULL DEFAULT 'pending',"
    " reason        TEXT NOT NULL DEFAULT '',"
    " result_json   TEXT NOT NULL DEFAULT '{}',"
    " lease_owner   TEXT NOT NULL DEFAULT '',"
    " lease_until   INTEGER,"
    " updated_at    INTEGER NOT NULL,"
    " PRIMARY KEY (directive_id, revision, occurrence, step_index)"
    ")",

    "CREATE TABLE IF NOT EXISTS action_directive_events ("
    " directive_id  TEXT NOT NULL,"
    " revision      INTEGER NOT NULL,"
    " event_key     TEXT NOT NULL,"
    " chat_id       INTEGER,"
    " user_id       INTEGER,"
    " message_id    INTEGER,"
    " content_json  TEXT NOT NULL DEFAULT '{}',"
    " state         TEXT NOT NULL DEFAULT 'pending',"
    " created_at    INTEGER NOT NULL,"
    " PRIMARY KEY (directive_id, revision, event_key)"
    ")",

    "CREATE TABLE IF NOT EXISTS action_directive_audit ("
    " audit_id      INTEGER PRIMARY KEY AUTOINCREMENT,"
    " directive_id  TEXT NOT NULL,"
    " revision      INTEGER NOT NULL DEFAULT 0,"
    " action        TEXT NOT NULL,"
    " step_index    INTEGER,"
    " state         TEXT NOT NULL DEFAULT '',"
    " reason        TEXT NOT NULL DEFAULT '',"
    " actor_user_id INTEGER,"
    " actor_source  TEXT NOT NULL DEFAULT '',"
    " detail_json   TEXT NOT NULL DEFAULT '{}',"
    " created_at    INTEGER NOT NULL"
    ")",
)

#: Additive columns for the event occurrence row. ``content_json`` keeps the
#: matched event's actual content/provenance (text, kind, media_kind,
#: has_media, reply_to_bot) for the authorized executor. Existing databases
#: created at v54 get the column through the guarded v64 step / init_schema;
#: old rows keep the default and project ids only.
ACTION_DIRECTIVE_EVENT_ADDITIVE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("content_json", "TEXT NOT NULL DEFAULT '{}'"),
)

ACTION_DIRECTIVES_INDEX_DDL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_action_directives_scope_state "
    "ON action_directives(scope_key, state)",
    "CREATE INDEX IF NOT EXISTS idx_action_directives_due "
    "ON action_directives(state, next_due_at)",
    "CREATE INDEX IF NOT EXISTS idx_action_directives_owner "
    "ON action_directives(owner_user_id)",
    "CREATE INDEX IF NOT EXISTS idx_action_directive_steps_state "
    "ON action_directive_steps(directive_id, occurrence, state)",
    "CREATE INDEX IF NOT EXISTS idx_action_directive_events_time "
    "ON action_directive_events(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_action_directive_events_pending "
    "ON action_directive_events(directive_id, revision, state, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_action_directive_audit_directive "
    "ON action_directive_audit(directive_id, created_at)",
)

# ── states ────────────────────────────────────────────────────────────────
STATE_ACTIVE = "active"
STATE_PAUSED = "paused"
STATE_STOPPED = "stopped"
STATE_CANCELLED = "cancelled"
STATE_EXPIRED = "expired"
STATE_COMPLETED = "completed"
STATE_FAILED = "failed"
DIRECTIVE_STATES = frozenset({
    STATE_ACTIVE, STATE_PAUSED, STATE_STOPPED, STATE_CANCELLED,
    STATE_EXPIRED, STATE_COMPLETED, STATE_FAILED})
TERMINAL_STATES = frozenset({
    STATE_CANCELLED, STATE_EXPIRED, STATE_COMPLETED, STATE_FAILED})
LIVE_STATES = frozenset({STATE_ACTIVE, STATE_PAUSED, STATE_STOPPED})

STEP_PENDING = "pending"
STEP_RUNNING = "running"
STEP_DONE = "done"
STEP_FAILED = "failed"
STEP_SKIPPED = "skipped"
STEP_UNKNOWN = "unknown"
STEP_STATES = frozenset({
    STEP_PENDING, STEP_RUNNING, STEP_DONE, STEP_FAILED, STEP_SKIPPED,
    STEP_UNKNOWN})
STEP_TERMINAL = frozenset({
    STEP_DONE, STEP_FAILED, STEP_SKIPPED, STEP_UNKNOWN})

# ── triggers ──────────────────────────────────────────────────────────────
TRIGGER_AT = "at"
TRIGGER_INTERVAL = "interval"
TRIGGER_EVENT = "event"
#: SHOP-SCHEDULE-CALENDAR-01: calendar recurrence is an additive trigger kind
#: (no DDL; the shape lives in the existing ``trigger_json`` blob).
TRIGGER_CALENDAR = "calendar"
TRIGGER_KINDS = frozenset({
    TRIGGER_AT, TRIGGER_INTERVAL, TRIGGER_EVENT, TRIGGER_CALENDAR})
#: A one-off ``at`` directive is bounded by its single occurrence; this is the
#: execution window after that instant. It must be > 0 so the directive (and
#: the authorizing grant) stays valid when the due slot and the paid-term
#: boundary collide (live defect P2).
AT_TRIGGER_GRACE_SECONDS = 300
#: DEF-1 (2.58.303 live acceptance): the last slot of "every P, N times" is
#: scheduled exactly at ``expires_at`` when the paid/confirmed term is N x P,
#: so a worker waking at that instant used to expire the directive instead of
#: running the promised occurrence. The occurrence keeps a bounded grace: never
#: longer than one period and never applied to a genuinely missed slot (the
#: following slot already arrived), so an out-of-order late run cannot appear.
INTERVAL_EXPIRY_GRACE_SECONDS = 300

# ── source kinds ──────────────────────────────────────────────────────────
SOURCE_OWNER = "owner"
SOURCE_ADMIN = "admin"
SOURCE_SHOP_ORDER = "shop_order"
SOURCE_SESSION = "session"
SOURCE_INTENT = "intent"
SOURCE_SYSTEM = "system"
#: FREE-TASK-EXECUTION-01 (05.12.2026): ordinary free task (reminder,
#: deferred message, addressed delivery, history analysis, composite). It uses
#: the SAME durable tables/runner/scheduler but has NO grant and NO paid
#: authority: the grant-gated branches are skipped and only free-safe effects
#: are validated at creation.
SOURCE_FREE = "free"
SOURCE_KINDS = frozenset({
    SOURCE_OWNER, SOURCE_ADMIN, SOURCE_SHOP_ORDER, SOURCE_SESSION,
    SOURCE_INTENT, SOURCE_SYSTEM, SOURCE_FREE})

#: The only capability a directive grant needs. It is not a model-callable
#: tool; it is the server-side authority for this runtime.
MANAGED_DIRECTIVE_CAPABILITY = "managed_directive"
#: A direct personality mutation (``behavior`` step) is a protected effect:
#: the ordinary composite grant never covers it implicitly, the durable grant
#: must name this capability explicitly as well.
MANAGED_BEHAVIOR_CAPABILITY = _caps.MANAGED_BEHAVIOR_CAPABILITY
GRANT_KIND = _grants.KIND_PAID_DIRECTIVE
#: Direct step action → grant capability that must explicitly cover it. Tool
#: steps are classified by ``action_policy`` instead (their own dispatch
#: authorization applies); ``deliver`` stays part of the purchased directive.
PROTECTED_STEP_CAPABILITIES: dict[str, str] = {
    "behavior": MANAGED_BEHAVIOR_CAPABILITY,
    # A renewable sub-interval re-applies the exact native moderation effect;
    # the durable moderation grant must name the same capability.
    "moderation": "shop_moderation_action",
}

# ── reason codes (machine codes; never user prose) ────────────────────────
REASON_DIRECTIVE_NOT_FOUND = "directive_not_found"
REASON_DIRECTIVE_INVALID = "directive_invalid"
REASON_DIRECTIVE_STORE_UNAVAILABLE = "directive_store_unavailable"
REASON_DIRECTIVE_CAS_CONFLICT = "directive_cas_conflict"
REASON_DIRECTIVE_STATE_INVALID = "directive_state_invalid"
REASON_DIRECTIVE_SCOPE_DENIED = "directive_scope_denied"
REASON_DIRECTIVE_GRANT_INVALID = "directive_grant_invalid"
REASON_DIRECTIVE_GRANT_MISMATCH = "directive_grant_mismatch"
REASON_DIRECTIVE_SCOPE_STOPPED = "directive_scope_stopped"
REASON_DIRECTIVE_UNBOUNDED = "directive_unbounded"
REASON_DIRECTIVE_IDEMPOTENCY_CONFLICT = "directive_idempotency_conflict"
REASON_DIRECTIVE_STEP_BUSY = "directive_step_busy"
REASON_DIRECTIVE_STEP_INVALID = "directive_step_invalid"
#: POLICY-DEFAULT-DENY (2026-12-04 §10): a plan step is not classifiable, or a
#: protected effect is not covered by its own authorization.
REASON_DIRECTIVE_TOOL_UNCLASSIFIED = "directive_tool_unclassified"
REASON_DIRECTIVE_EFFECT_UNAUTHORIZED = "directive_effect_unauthorized"
#: FREE-TASK-EXECUTION-01: a free plan may only use free-safe effects; a paid/
#: sensitive capability cannot ride on it.
REASON_DIRECTIVE_FREE_ACTION_INVALID = "directive_free_action_invalid"
REASON_DIRECTIVE_FREE_TOOL_FORBIDDEN = "directive_free_tool_forbidden"
REASON_DIRECTIVE_CHANGED = "directive_changed"
REASON_DIRECTIVE_EXECUTOR_UNAVAILABLE = "directive_executor_unavailable"
REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN = "directive_step_outcome_unknown"

#: Native moderation failures that cannot be fixed by retrying the same
#: obligation: the target/chat/rights/authority no longer permit the effect.
#: A generic transport failure (telegram_failed) is not in this set.
TRANSIENT_MODERATION_RETRY_REASONS = frozenset({
    "bot_cannot_restrict", "bot_rights_unavailable", "bot_unavailable",
    "target_unavailable", "chat_unavailable", "telegram_failed",
    "telegram_retry_after", "moderation_runner_fenced",
})
#: A transient failure keeps renewal/periodic chains alive with a durable
#: retry schedule; this delay is a technical backoff, not an obligation term.
MODERATION_TRANSIENT_RETRY_SECONDS = 5
PERMANENT_MODERATION_REASONS = frozenset({
    "target_not_member", "target_banned", "chat_unavailable",
    "message_already_deleted", "target_protected", "target_self",
    "target_own_bot", "target_admin_immutable", "bot_cannot_edit_admin",
    "chat_not_group", "chat_not_supergroup",
    "bot_cannot_restrict", "bot_cannot_delete", "bot_rights_unavailable",
    "bot_unavailable", "forbidden", "invalid_target", "intent_invalid",
    "unsupported_capability", "term_expired", "term_too_short",
    "duration_required", "duration_too_short", "target_other_restriction",
    "permissions_unverified", "restriction_provenance_missing",
    "moderation_journal_unavailable",
    "directive_effect_journal_unavailable", "effect_failed",
    "effect_terminal", "effect_authority_denied",
    "effect_authority_invalid", "effect_authority_target_mismatch",
    "effect_authority_chat_mismatch", "effect_authority_capability_mismatch",
    "effect_authority_class_mismatch", "effect_authority_order_mismatch",
    "effect_authority_actor_mismatch", "effect_authority_replanned",
    "effect_authority_basis_invalid", "effect_authority_basis_mismatch",
    "effect_authority_admin_required", "effect_authority_grant_not_found",
    "effect_authority_grant_inactive", "effect_authority_grant_expired",
    "telegram_rejected",
})
#: OBligations v62: a step whose journal row already records ``applied`` is
#: reconciled as done, never executed a second time.
REASON_DIRECTIVE_STEP_ALREADY_APPLIED = "directive_step_already_applied"
#: The v62 effect journal exists but its required row could not be written.
#: The claim/settlement transaction is rolled back and no external effect may
#: run on the unmarked step.
REASON_DIRECTIVE_EFFECT_JOURNAL_UNAVAILABLE = "directive_effect_journal_unavailable"
REASON_DIRECTIVE_DELIVERY_UNAVAILABLE = "directive_delivery_unavailable"
REASON_DIRECTIVE_EVENT_INVALID = "directive_event_invalid"
REASON_DIRECTIVE_NO_DUE = "directive_no_due"
#: Typed ``$ref`` binding (additive v54 grammar): the value is not available
#: for this step, or the reference itself is malformed/forbidden.
REASON_DIRECTIVE_REF_INVALID = "directive_ref_invalid"
REASON_DIRECTIVE_REF_UNAVAILABLE = "directive_ref_unavailable"
REASON_DIRECTIVE_REF_CHAT_MISMATCH = "directive_ref_chat_mismatch"
#: ``behavior`` / ``loop`` step outcomes (honest machine codes).
REASON_BEHAVIOR_UNAVAILABLE = "behavior_unavailable"
REASON_BEHAVIOR_CHAT_REQUIRED = "behavior_chat_required"
REASON_BEHAVIOR_EXPIRY_REQUIRED = "behavior_expiry_required"
REASON_BEHAVIOR_EXPIRED = "behavior_expired"
REASON_BEHAVIOR_CONFLICT = "effect_conflict"
REASON_BEHAVIOR_STORE_UNAVAILABLE = "behavior_store_unavailable"
REASON_BEHAVIOR_SCOPE_UNAVAILABLE = "behavior_scope_unavailable"
REASON_BEHAVIOR_TARGET_DENIED = "behavior_target_denied"
REASON_LOOP_UNAVAILABLE = "loop_unavailable"
REASON_LOOP_TOOL_FORBIDDEN = "loop_tool_forbidden"
REASON_LOOP_TOOLS_UNAVAILABLE = "loop_tools_unavailable"
REASON_LOOP_GATE_UNAVAILABLE = "loop_gate_unavailable"
REASON_LOOP_FAILED = "loop_failed"
REASON_LOOP_EMPTY = "loop_empty"
#: The loop produced its final text but the durable authority changed
#: (cancel/stop/expiry/grant) before the final external send.
REASON_LOOP_DELIVERY_BLOCKED = "loop_delivery_blocked"

# ── helpers ───────────────────────────────────────────────────────────────
_UNSET = object()
#: ``notify_event`` sentinel: the event row already existed for this revision
#: (transactional dedup), so nothing was changed.
_EVENT_DUPLICATE = object()
#: ``notify_event`` sentinel: this occurrence would have run, but its source
#: message is under a confirmed/pending deletion requirement; the event row
#: is recorded as ``skipped`` instead of producing a pending publication.
_EVENT_SKIPPED = object()
_DEFAULT_LEASE_SECONDS = 30
_SCHEDULER_INTERVAL_SECONDS = 5.0
_EVENT_DEDUP_RETENTION_SECONDS = 7 * 24 * 3600


class DirectiveStoreUnavailable(RuntimeError):
    """The directive store/connection is not available (fail closed)."""


class _EventCasConflict(Exception):
    """The directive changed between listing and the event insert.

    Raised inside the write transaction so the just-inserted ``pending`` row
    (and the counter/queue updates) are rolled back together instead of
    leaving a row without a counter or due time.
    """


class _OccurrenceCasConflict(Exception):
    """The occurrence changed before its drop committed.

    Raised inside the write transaction so the dropped event, the skipped
    steps and the advanced occurrence counter are rolled back together: a
    half-dropped chain would let a later step of a refused occurrence run in
    another chat.
    """


def _conn_of(db):
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None and hasattr(db, "execute"):
        conn = db
    return conn if hasattr(conn, "execute") else None


#: Shared physical-deletion states that mean the source message is either
#: already gone or required to disappear by an independent moderation rule.
#: A publication/reply derived from that message must yield to deletion.
_DELETION_REQUIRED_STATES = frozenset({
    "pending", "in_flight", "retry_after", "applied", "absent", "unknown"})
_DELETION_DONE_EVENT_STATES = frozenset({"deleted", "absent", "unknown"})


async def _message_deletion_required(conn, chat_id, message_id) -> bool:
    """True when durable moderation facts require/confirm deleting a message.

    Reads the canonical shared deletion coordinator written by the standing
    rule executor and the one-off moderation path; missing tables/rows are
    simply "no deletion fact" (an unrelated message keeps normal delivery).
    """
    chat = _int_or_none(chat_id)
    message = _int_or_none(message_id)
    if conn is None or chat is None or message is None:
        return False
    try:
        cursor = await conn.execute(
            "SELECT state FROM shop_message_deletions "
            "WHERE chat_id=? AND message_id=?", (int(chat), int(message)))
        row = await cursor.fetchone()
        if row is not None and str(
                _row_get(row, "state", 0) or "") in _DELETION_REQUIRED_STATES:
            return True
    except Exception:
        pass
    try:
        cursor = await conn.execute(
            "SELECT state FROM shop_message_deletion_grounds "
            "WHERE chat_id=? AND message_id=?", (int(chat), int(message)))
        rows = await cursor.fetchall()
        for row in rows or ():
            if str(_row_get(row, "state", 0) or "") \
                    in _DELETION_REQUIRED_STATES:
                return True
    except Exception:
        pass
    try:
        cursor = await conn.execute(
            "SELECT state FROM shop_moderation_rule_events "
            "WHERE chat_id=? AND message_id=?", (int(chat), int(message)))
        rows = await cursor.fetchall()
        for row in rows or ():
            if str(_row_get(row, "state", 0) or "") \
                    in _DELETION_DONE_EVENT_STATES:
                return True
    except Exception:
        pass
    return False


async def source_message_deletion_required(db, *, chat_id,
                                             message_id) -> bool:
    """Public read-only guard used by executor gates and runner skip paths."""
    conn = _conn_of(db)
    if conn is None:
        return False
    return await _message_deletion_required(conn, chat_id, message_id)


async def _rollback_quietly(conn) -> None:
    try:
        await conn.rollback()
    except BaseException:      # pragma: no cover - defensive
        logger.warning("[managed-directives] rollback failed", exc_info=True)


async def _write(db, fn, *, op_name: str):
    """Run a multi-statement mutation under the canonical single writer.

    ``DatabaseService.write_transaction`` is reentrant per task, but this
    function is only used for directive-local state. Grant consumption and
    managed-action calls are separate units of work on purpose (their own
    commits must never be folded into an outer directive transaction).
    """
    if db is None:
        raise DirectiveStoreUnavailable("no database handle")
    writer = getattr(db, "write_transaction", None)
    if callable(writer):
        return await writer(fn, op_name=op_name)
    conn = _conn_of(db)
    if conn is None:
        raise DirectiveStoreUnavailable("no database connection")
    lock = getattr(conn, "_managed_directives_write_lock", None)
    if lock is None:
        lock = asyncio.Lock()
        try:
            setattr(conn, "_managed_directives_write_lock", lock)
        except Exception:      # pragma: no cover - exotic connection
            lock = None
    if lock is None:      # pragma: no cover - exotic connection
        try:
            result = await fn(conn)
            await conn.commit()
            return result
        except BaseException:
            await _rollback_quietly(conn)
            raise
    async with lock:
        try:
            result = await fn(conn)
            await conn.commit()
            return result
        except BaseException:
            await _rollback_quietly(conn)
            raise


async def ensure_event_content_schema(conn) -> None:
    """Add the event-content column to an existing directives event table.

    Additive and idempotent: ``PRAGMA table_info`` guards the ALTER, no row is
    rewritten, and old rows keep the ``{}`` default (projection falls back to
    the integer ids). Shared by migration v64 and :func:`init_schema`.
    """
    cursor = await conn.execute(
        "PRAGMA table_info(%s)" % ACTION_DIRECTIVE_EVENTS_TABLE)
    rows = await cursor.fetchall()
    existing = {str(_row_get(row, "name", 1) or "") for row in rows}
    for name, ddl in ACTION_DIRECTIVE_EVENT_ADDITIVE_COLUMNS:
        if name not in existing:
            await conn.execute(
                "ALTER TABLE %s ADD COLUMN %s %s" % (
                    ACTION_DIRECTIVE_EVENTS_TABLE, name, ddl))


async def init_schema(db) -> None:
    """Apply the additive directive schema (migration v54+64 and tests)."""
    conn = _conn_of(db)
    if conn is None:
        raise ValueError("managed_directives: database handle is unavailable")
    for statement in ACTION_DIRECTIVES_DDL_SQLITE:
        await conn.execute(statement)
    await ensure_event_content_schema(conn)
    for statement in ACTION_DIRECTIVES_INDEX_DDL:
        await conn.execute(statement)
    await conn.commit()


def _now(now: float | int | None = None) -> int:
    return int(now if now is not None else time.time())


def _clean(value, limit: int = 256) -> str:
    return str(value or "").strip()[:limit]


def _int_or_none(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _row_get(row, key: str, index: int):
    if row is None:
        return None
    try:
        return row[key]
    except (TypeError, IndexError, KeyError):
        try:
            return row[index]
        except (TypeError, IndexError):
            return None


def _json_load(raw, default):
    try:
        value = json.loads(raw or "")
    except (TypeError, ValueError):
        return default
    return value


def _json_dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def _normalize_scope_key(chat_id) -> str:
    return _grants.scope_key_for(chat_id)


# ── data model ────────────────────────────────────────────────────────────
@dataclasses.dataclass(frozen=True)
class ManagedDirective:
    directive_id: str
    owner_user_id: int | None
    chat_id: int | None
    scope_key: str
    source_text: str
    source_kind: str
    order_id: str | None
    session_id: str | None
    intent_id: str | None
    revision: int
    generation: int
    state: str
    reason: str
    trigger: dict
    steps: tuple[dict, ...]
    #: Internal ``limits_json`` storage: public limits plus the private
    #: delivered/attempted run counters and durable facts. Never expose it
    #: directly; read ``limits``.
    _limits: dict
    targets: dict
    grant_id: str
    grant_generation: int
    run_count: int
    completed_steps: int
    event_counter: int
    event_pending: int
    last_event_key: str
    next_due_at: int | None
    starts_at: int | None
    expires_at: int | None
    lease_owner: str
    lease_until: int | None
    last_error: str
    created_at: int
    updated_at: int
    #: v62 obligation identity of the directive; the moderation executor uses
    #: it as the authority context id without inventing a second key.
    obligation_id: str = ""
    indefinite: bool = False
    terms_version: int = 0
    plan_hash: str = ""
    last_reconciled_at: int | None = None

    @property
    def limits(self) -> dict:
        """The public limits view (never the internal run counter).

        Every consumer of a ``ManagedDirective`` (admin API/UI, diagnostics,
        serializers) reads this property, so the internal
        ``_runs_completed`` key can never leak through the dataclass even
        though it is stored in the same durable ``limits_json`` blob.
        """
        return _public_limits(self._limits)

    @property
    def active(self) -> bool:
        return self.state == STATE_ACTIVE

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    def as_dict(self, *, include_source_text: bool = False) -> dict:
        data = {
            "directive_id": self.directive_id,
            "owner_user_id": self.owner_user_id,
            "chat_id": self.chat_id,
            "scope_key": self.scope_key,
            "source_kind": self.source_kind,
            "order_id": self.order_id,
            "session_id": self.session_id,
            "intent_id": self.intent_id,
            "revision": int(self.revision),
            "generation": int(self.generation),
            "state": self.state,
            "reason": self.reason,
            "trigger": dict(self.trigger),
            "steps": [dict(step) for step in self.steps],
            "limits": _public_limits(self.limits),
            "targets": dict(self.targets),
            "grant_id": self.grant_id,
            "grant_generation": int(self.grant_generation),
            "run_count": int(self.run_count),
            "completed_steps": int(self.completed_steps),
            "event_counter": int(self.event_counter),
            "event_pending": int(self.event_pending),
            "last_event_key": self.last_event_key,
            "next_due_at": self.next_due_at,
            "starts_at": self.starts_at,
            "expires_at": self.expires_at,
            "last_error": self.last_error,
            "created_at": int(self.created_at),
            "updated_at": int(self.updated_at),
        }
        if include_source_text:
            data["source_text"] = self.source_text
        return data


@dataclasses.dataclass(frozen=True)
class DirectiveResult:
    ok: bool
    directive: ManagedDirective | None = None
    reason_code: str = ""
    created: bool = False


@dataclasses.dataclass(frozen=True)
class DirectiveRunResult:
    ok: bool
    directive_id: str = ""
    state: str = ""
    steps_run: int = 0
    reason_code: str = ""
    blocked: bool = False


@dataclasses.dataclass(frozen=True)
class EventNotifyResult:
    scheduled: tuple[str, ...] = ()
    duplicates: tuple[str, ...] = ()
    ignored: tuple[str, ...] = ()
    #: Directives whose event row could not be committed together with the
    #: counter/queue update (revision/pause race). Nothing was persisted.
    conflicts: tuple[str, ...] = ()
    #: Directives completed because their temporary completion condition
    #: matched this event (parameter restoration path).
    completed: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class DirectiveStepContext:
    directive_id: str
    revision: int
    occurrence: int
    step_index: int
    scope_key: str
    chat_id: int | None
    owner_user_id: int | None
    grant_id: str
    action_key: str
    targets: dict
    source_text: str
    #: The managed-action reference the runner registered for this step (the
    #: same ref the durable gate uses). ``action_key`` is the idempotency key.
    action_ref: str = ""
    # ── additive typed-data projection (EPIC v0.6 §6 extension) ──────────
    #: Event-trigger facts for THIS occurrence, projected from the durable
    #: ``action_directive_events`` row: chat/user/message ids, event_key,
    #: whitelisted content/provenance (text, kind, media_kind, has_media,
    #: reply_to_bot) and a canonical media marker. Scoped to the occurrence's
    #: chat/user; never another message/chat or unrelated user content.
    event: dict | None = None
    #: Durable results of already completed earlier steps of this occurrence,
    #: keyed by step index (``{index: result-mapping}``). Read from
    #: ``action_directive_steps`` so it survives a restart between steps.
    step_results: dict = dataclasses.field(default_factory=dict)
    order_id: str = ""
    #: v62 obligation identity of the directive; the moderation executor uses
    #: it as the authority context id without inventing a second key.
    obligation_id: str = ""
    #: The directive's own chat id (``None`` for a global directive); distinct
    #: from ``chat_id`` (the effective execution chat) so ``$ref`` can prove
    #: it never crosses chats.
    directive_chat_id: int | None = None
    expires_at: int | None = None
    #: SHOP-UNIVERSAL-PARAMS-01: stored completion condition of an
    #: at+condition temporary parameter directive (None otherwise).
    condition: dict | None = None
    #: Bounded grace for the last interval occurrence (DEF-1): delivery/loop
    #: gates inside an already admitted run must not turn ``ts == expires_at``
    #: into a blocked external effect. Zero for at/calendar directives.
    expires_grace_seconds: int = 0
    grant_generation: int = 0
    #: The directive generation/revision this step was claimed under. The
    #: loop proxy re-reads them before every inner dispatch so a cancel,
    #: pause, edit or expiry committed mid-run stops the loop.
    directive_generation: int = 0
    directive_revision: int = 0
    #: FREE-TASK-EXECUTION-01: grantless free task. The executor/gates skip
    #: every paid-grant branch; directive state, scope stop and per-send
    #: delivery checkpoints remain authoritative.
    free_task: bool = False
    #: SHOP-SCHEDULE-CALENDAR-01 projection: the scheduled slot this
    #: occurrence covers, how many missed slots it merges and the misfire
    #: policy that produced it. On-time runs carry ``missed_count == 0`` and
    #: an empty ``misfire``.
    scheduled_at: int = 0
    missed_count: int = 0
    misfire: str = ""
    #: Server-clock instant (unix seconds) of this claimed run. The
    #: ``clock.*`` ``$ref`` reads it, so "current time" always comes from the
    #: server clock (never from tool/search output) and is deterministic in
    #: tests through the runner's injected ``now``.
    now: int = 0
    #: Durable result of a previous attempt of THIS step (from
    #: ``action_directive_steps.result_json``). A multi-part delivery resumes
    #: from its persisted cursor instead of re-sending confirmed parts.
    resume_result: dict | None = None
    #: Durable progress checkpoint bound to the runner's worker/lease. It
    #: returns ``False`` when the step is no longer owned by this worker
    #: (cancel/stop/re-claim), in which case the executor stops before the next
    #: external effect.
    checkpoint: Callable | None = None
    #: FREE-TASK-EXECUTION-01: durable ownership guard for every tool call and
    #: every delivery part of a free step. It renews the step/directive lease
    #: only while THIS worker owns the running step and returns ``False`` after
    #: a reclaim/cancel. A stale worker stops before the next external effect.
    lease_guard: Callable | None = None


def _directive_from_row(row) -> ManagedDirective | None:
    if row is None:
        return None
    try:
        directive = ManagedDirective(
            directive_id=str(_row_get(row, "directive_id", 0)),
            owner_user_id=_int_or_none(_row_get(row, "owner_user_id", 1)),
            chat_id=_int_or_none(_row_get(row, "chat_id", 2)),
            scope_key=str(_row_get(row, "scope_key", 3)
                          or _grants.SCOPE_GLOBAL),
            source_text=str(_row_get(row, "source_text", 4) or ""),
            source_kind=str(_row_get(row, "source_kind", 5) or ""),
            order_id=(_clean(_row_get(row, "order_id", 6)) or None),
            session_id=(_clean(_row_get(row, "session_id", 7)) or None),
            intent_id=(_clean(_row_get(row, "intent_id", 8)) or None),
            revision=int(_row_get(row, "revision", 9) or 1),
            generation=int(_row_get(row, "generation", 10) or 1),
            state=str(_row_get(row, "state", 11) or STATE_ACTIVE),
            reason=str(_row_get(row, "reason", 12) or ""),
            trigger=_json_load(_row_get(row, "trigger_json", 13), {}),
            steps=tuple(_json_load(_row_get(row, "steps_json", 14), [])),
            _limits=_json_load(_row_get(row, "limits_json", 15), {}),
            targets=_json_load(_row_get(row, "targets_json", 16), {}),
            grant_id=str(_row_get(row, "grant_id", 17) or ""),
            grant_generation=int(
                _row_get(row, "grant_generation", 18) or 0),
            run_count=int(_row_get(row, "run_count", 19) or 0),
            completed_steps=int(_row_get(row, "completed_steps", 20) or 0),
            event_counter=int(_row_get(row, "event_counter", 21) or 0),
            event_pending=int(_row_get(row, "event_pending", 22) or 0),
            last_event_key=str(_row_get(row, "last_event_key", 23) or ""),
            next_due_at=_int_or_none(_row_get(row, "next_due_at", 24)),
            starts_at=_int_or_none(_row_get(row, "starts_at", 25)),
            expires_at=_int_or_none(_row_get(row, "expires_at", 26)),
            lease_owner=str(_row_get(row, "lease_owner", 27) or ""),
            lease_until=_int_or_none(_row_get(row, "lease_until", 28)),
            last_error=str(_row_get(row, "last_error", 29) or ""),
            created_at=int(_row_get(row, "created_at", 30) or 0),
            updated_at=int(_row_get(row, "updated_at", 31) or 0),
            obligation_id=str(_row_get(row, "obligation_id", 32) or ""),
            indefinite=bool(_row_get(row, "indefinite", 33)),
            terms_version=int(_row_get(row, "terms_version", 34) or 0),
            plan_hash=str(_row_get(row, "plan_hash", 35) or ""),
            last_reconciled_at=_int_or_none(
                _row_get(row, "last_reconciled_at", 38)),
        )
        if not directive.obligation_id:
            # Lazy legacy normalisation: a pre-v62 row keeps a deterministic
            # id even before the backfill runs, so resume cannot create a
            # second run/effect.
            from services import obligation_model as obligations
            object.__setattr__(
                directive, "obligation_id",
                obligations.legacy_obligation_id(
                    order_id=directive.order_id,
                    directive_id=directive.directive_id))
        return directive
    except (TypeError, ValueError):      # pragma: no cover - defensive
        return None


async def _load_directive(conn, directive_id) -> ManagedDirective | None:
    cursor = await conn.execute(
        "SELECT * FROM %s WHERE directive_id=?" % ACTION_DIRECTIVES_TABLE,
        (_clean(directive_id),))
    return _directive_from_row(await cursor.fetchone())


async def get_directive(db, directive_id) -> ManagedDirective | None:
    conn = _conn_of(db)
    if conn is None:
        return None
    return await _load_directive(conn, directive_id)


async def get_directive_by_obligation_id(db, obligation_id
                                         ) -> ManagedDirective | None:
    """Resolve a directive by its durable ``ob1_...`` / external reference."""
    conn = _conn_of(db)
    ref = _clean(obligation_id)
    if conn is None or not ref:
        return None
    cursor = await conn.execute(
        "SELECT * FROM %s WHERE obligation_id=? OR directive_id=? "
        "ORDER BY created_at DESC LIMIT 1" % ACTION_DIRECTIVES_TABLE,
        (ref, ref))
    return _directive_from_row(await cursor.fetchone())


def _row_to_directive(directive) -> ManagedDirective | None:
    return directive if isinstance(directive, ManagedDirective) else None


# ── validation ────────────────────────────────────────────────────────────
_STEP_ALLOWED_KEYS = frozenset({
    "action", "tool", "arguments", "text", "reply_to", "idempotent",
    "mode", "expires_at", "goal", "tools", "target_user_id", "separate",
    "media", "media_ref",
    "key", "value", "domain", "module_id", "parameter_scope",
})
#: Telegram rejects a text message above this many characters.  It is a
#: physical platform limit, not a task/presentation bound: an over-long part is
#: split into consecutive platform-sized messages and the sequence continues.
TELEGRAM_MESSAGE_LIMIT = 4096
#: Durable per-part delivery progress stored inside a step's ``result_json``.
#: It is the resume cursor for a multi-part delivery (``deliver`` text list or
#: ``loop`` with ``separate``) and survives a restart between parts.
_DELIVERY_PROGRESS_KEY = "delivery"
_STEP_ACTIONS = frozenset({
    "tool", "deliver", "noop", "behavior", "loop", "moderation",
    "parameter",
})

#: Typed ``$ref`` grammar (whole value only, never interpolation/JSONPath).
REF_KEY = "$ref"
_REF_EVENT_FIELDS = frozenset({
    "chat_id", "user_id", "message_id", "media_asset_id", "media_kind",
    "thread_id", "media_group_id", "event_at",
})
_REF_DIRECTIVE_FIELDS = frozenset(
    {"id", "chat_id", "order_id", "expires_at"})
_REF_TARGET_FIELDS = frozenset(
    {"reply_to_message_id", "addressed_user_id"})
#: Server clock refs: the authoritative time of the claimed run, formatted in
#: the chat's own zone. The model/tool output can never supply these values.
_REF_CLOCK_FIELDS = frozenset({"local", "utc"})
#: Fields each step kind really produces. A later step may reference only
#: these, so a plan cannot promise data the executor never records.
_REF_STEP_FIELDS: dict[str, frozenset[str]] = {
    "deliver": frozenset({"message_id", "message_ids", "text", "ok",
                          "artifact", "artifact_id", "media_asset_id",
                          "media_kind"}),
    "loop": frozenset({"message_id", "message_ids", "text", "ok",
                       "artifact", "artifact_id", "media_asset_id"}),
    "tool": frozenset({"message_id", "tool", "ok", "artifact",
                       "artifact_id", "media_asset_id", "media_kind",
                       "text"}),
    "moderation": frozenset({"ok", "ref", "capability", "outcome",
                             "reason"}),
    "behavior": frozenset({"ok"}),
    "noop": frozenset({"ok"}),
}
_REF_PREFIXES = frozenset({"event", "directive", "targets", "steps", "clock"})
#: Loop tools may never be taken from these capability auth classes. The
#: classes are existing ``services.action_policy`` metadata, not a scenario
#: table; ``read_source_code`` is excluded by its existing capability too.
LOOP_FORBIDDEN_AUTH_CLASSES = frozenset({
    "admin", "identity_change", "moderation", "external_send",
})
#: Existing tools never part of a purchased task loop: the protected prompt
#: readback exposes protected prompt content. ``read_source_code`` is a safe
#: scoped read-only capability (its own SOURCE_READ_ENABLED gate, SSRF/path
#: denylist and diagnostic policy still apply) and is allowed in agentic loops
#: when the capability is available.
LOOP_FORBIDDEN_TOOLS = frozenset({"prompt_readback"})


#: Event fields persisted with the matched occurrence. Whitelisted content
#: only: no arbitrary caller keys, prompts, auth data or other chats.
_EVENT_CONTENT_KEYS = frozenset({
    "text", "kind", "media_kind", "has_media", "reply_to_bot",
    "source", "media", "thread_id", "event_at", "media_group_id",
    "sender_chat_id",
})
_EVENT_MEDIA_KEYS = frozenset({
    "asset_id", "kind", "mime", "filename", "file_id", "file_unique_id",
    "message_id", "byte_size", "width", "height", "duration",
})


def _event_content(event: Mapping) -> dict:
    """Persistable content/provenance of one matched event occurrence.

    The message text is kept whole (Telegram already caps a message at its
    platform limit; no local truncation). Media facts are stored as typed
    provenance, never as invented text content; an attachment's durable asset
    id and long-lived Telegram file id are persisted with the occurrence so
    the authorized executor can address/use the actual media after restart.
    """
    content: dict = {}
    text = event.get("text")
    if isinstance(text, str) and text:
        content["text"] = text
    kind = _clean(event.get("kind") or "message", 32)
    if kind:
        content["kind"] = kind
    source = _clean(event.get("source"), 32)
    if source and source != "message":
        content["source"] = source
    media_kind = _clean(event.get("media_kind"), 32)
    if media_kind:
        content["media_kind"] = media_kind
    has_media = event.get("has_media")
    if isinstance(has_media, bool):
        content["has_media"] = has_media
    elif media_kind:
        content["has_media"] = True
    reply_to_bot = event.get("reply_to_bot")
    if isinstance(reply_to_bot, bool):
        content["reply_to_bot"] = reply_to_bot
    for key in ("thread_id", "media_group_id", "event_at",
                "sender_chat_id"):
        value = _int_or_none(event.get(key))
        if value is not None:
            content[key] = value
    try:
        from services import media_references as _media_refs
        media = _media_refs.event_media_content(
            _int_or_none(event.get("chat_id")), event,
            message_id=_int_or_none(event.get("message_id")))
    except Exception:
        media = None
    if isinstance(media, Mapping):
        clean_media = {}
        for key in ("asset_id", "kind", "mime", "filename", "file_id",
                    "file_unique_id"):
            value = media.get(key)
            if isinstance(value, str) and value:
                clean_media[key] = value
        for key in ("message_id", "byte_size", "width", "height",
                    "duration"):
            value = _int_or_none(media.get(key))
            if value is not None:
                clean_media[key] = value
        if clean_media.get("asset_id") or clean_media.get("file_id"):
            content["media"] = clean_media
            if not content.get("media_kind") and clean_media.get("kind"):
                content["media_kind"] = _clean(clean_media["kind"], 32)
            content.setdefault("has_media", True)
    return content


def _event_content_json(event: Mapping) -> str:
    return _json_dump(_event_content(event))


def _event_media_marker(media_kind, message_id) -> str:
    """Canonical media marker for the event message (same dialect as context)."""
    kind = _clean(media_kind, 20) or "other"
    ref = ("tg:%d" % int(message_id)) if message_id is not None else ""
    try:
        from services.media_marker import media_marker
        return media_marker(kind, ref or None)
    except Exception:      # noqa: BLE001 — deterministic canonical fallback
        return ("[медиа: %s %s]" % (kind, ref)) if ref \
            else ("[медиа: %s]" % kind)


def _event_projection(pending_event) -> dict | None:
    """Project one durable event occurrence for the authorized executor.

    Integer ids come from the ``action_directive_events`` columns; content and
    provenance come from the row's additive ``content_json`` (old rows without
    it project ids only). The mapping belongs only to this occurrence; no
    other chat/message content is read here.
    """
    if not isinstance(pending_event, Mapping):
        return None
    projected: dict = {}
    for key in ("chat_id", "user_id", "message_id"):
        value = _int_or_none(pending_event.get(key))
        if value is not None:
            projected[key] = value
    event_key = pending_event.get("event_key")
    if isinstance(event_key, str) and event_key:
        projected["event_key"] = event_key
    raw_content = pending_event.get("content_json")
    if isinstance(raw_content, Mapping):
        content = raw_content
    elif isinstance(raw_content, str) and raw_content:
        content = _json_load(raw_content, {})
    else:
        content = {}
    if isinstance(content, Mapping):
        text = content.get("text")
        if isinstance(text, str) and text:
            projected["text"] = text
        for key in ("kind", "media_kind", "source"):
            value = content.get(key)
            if isinstance(value, str) and value.strip():
                projected[key] = value.strip()
        for key in ("has_media", "reply_to_bot"):
            value = content.get(key)
            if isinstance(value, bool):
                projected[key] = value
        for key in ("thread_id", "event_at", "media_group_id",
                    "sender_chat_id"):
            value = _int_or_none(content.get(key))
            if value is not None:
                projected[key] = value
        raw_media = content.get("media")
        if isinstance(raw_media, Mapping):
            media_public: dict = {}
            for key in ("asset_id", "kind", "mime", "filename"):
                value = raw_media.get(key)
                if isinstance(value, str) and value.strip():
                    media_public[key] = value.strip()
            for key in ("message_id", "byte_size", "width", "height",
                        "duration"):
                value = _int_or_none(raw_media.get(key))
                if value is not None:
                    media_public[key] = value
            if media_public.get("asset_id") or media_public.get("file_id"):
                # File id/unique id stay in the durable row and are read by
                # the executor's server-side hydration helper; the model-facing
                # projection/prompt never carries the raw Telegram file id.
                media_public["stored"] = False
                projected["media"] = media_public
                if media_public.get("asset_id"):
                    projected["media_asset_id"] = media_public["asset_id"]
                if media_public.get("kind"):
                    projected.setdefault("media_kind", media_public["kind"])
    media_kind = projected.get("media_kind")
    if media_kind:
        projected["media_marker"] = _event_media_marker(
            media_kind, projected.get("message_id"))
    return projected or None


def is_safe_loop_tool(tool_name) -> bool:
    """True when a tool may run inside a purchased ``loop`` step.

    Uses the existing capability metadata (``services.action_policy``) to
    subtract admin / identity / moderation / external-send classes plus the
    source-code reader. An unknown/unmapped tool is NOT "ordinary by
    omission": it is refused until it is classified (fail-closed).
    """
    name = str(tool_name or "").strip()
    if not name or name in LOOP_FORBIDDEN_TOOLS:
        return False
    try:
        classification = _policy.classify_tool(name)
    except Exception:      # pragma: no cover - defensive import path
        return False
    if not classification.known:
        return False
    return classification.auth_class not in LOOP_FORBIDDEN_AUTH_CLASSES


def is_free_loop_tool(tool_name) -> bool:
    """True when a free (grantless) task may call this tool.

    A free task has no purchased authority at all: paid media, admin, identity,
    moderation, external-send and every other grant-class tool are excluded.
    The classification comes from the existing ``action_policy``/capability
    registry (no scenario table). Unknown/unmapped tools fail closed.
    """
    name = str(tool_name or "").strip()
    if not name or name in LOOP_FORBIDDEN_TOOLS:
        return False
    try:
        classification = _policy.classify_tool(name)
    except Exception:      # pragma: no cover - defensive import path
        return False
    if not classification.known:
        return False
    forbidden = set(_policy.GRANT_AUTH_CLASSES) | {
        _caps.AUTH_PAID_MEDIA, _caps.AUTH_ADMIN}
    return classification.auth_class not in forbidden


def safe_loop_tool_names(schemas) -> tuple[str, ...]:
    """Tool names from an announced schema list that a loop step may use."""
    names: list[str] = []
    for entry in schemas or ():
        function = entry.get("function") if isinstance(entry, Mapping) \
            else None
        if not isinstance(function, Mapping):
            continue
        name = str(function.get("name") or "").strip()
        if name and is_safe_loop_tool(name) and name not in names:
            names.append(name)
    return tuple(names)


def _ref_source(value) -> str | None:
    """Return the declared source of a ``$ref`` value.

    A ref is a mapping whose ONLY key is ``$ref``. A mapping that also carries
    other keys is a malformed ref (``"<invalid>"``); anything else is a plain
    value (``None``). Strings are never interpreted, so no interpolation.
    """
    if not isinstance(value, Mapping):
        return None
    if REF_KEY not in value:
        return None
    if len(value) != 1:
        return "<invalid>"
    source = value.get(REF_KEY)
    if not isinstance(source, str) or not source.strip():
        return "<invalid>"
    return source.strip()


def _collect_ref_sources(value, out: list[str]) -> None:
    source = _ref_source(value)
    if source is not None:
        out.append(source)
        return
    if isinstance(value, Mapping):
        for item in value.values():
            _collect_ref_sources(item, out)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _collect_ref_sources(item, out)


def _step_ref_values(step: Mapping) -> list:
    """Value slots of a step that may carry a typed ``$ref``."""
    action = str(step.get("action") or "tool")
    if action == "tool":
        args = step.get("arguments")
        return list(args.values()) if isinstance(args, Mapping) else []
    if action == "deliver":
        values = [step.get("media")]
        text = step.get("text")
        if isinstance(text, (list, tuple)):
            return values + list(text) + [step.get("reply_to")]
        return values + [text, step.get("reply_to")]
    if action == "behavior":
        return [step.get("text"), step.get("expires_at"),
                step.get("target_user_id")]
    return []


def _validate_ref_source(source: str, *, steps: list[dict], current: int,
                         trigger: Mapping | None) -> str:
    if source == "<invalid>":
        return REASON_DIRECTIVE_REF_INVALID
    prefix, _, rest = source.partition(".")
    if prefix not in _REF_PREFIXES or not rest:
        return REASON_DIRECTIVE_REF_INVALID
    if prefix == "event":
        if rest not in _REF_EVENT_FIELDS:
            return REASON_DIRECTIVE_REF_INVALID
        # Event facts only exist on the event path; an at/interval directive
        # must not compile a ref that can never resolve.
        if not isinstance(trigger, Mapping) \
                or str(trigger.get("kind") or "") != TRIGGER_EVENT:
            return REASON_DIRECTIVE_REF_INVALID
        return ""
    if prefix == "directive":
        return "" if rest in _REF_DIRECTIVE_FIELDS \
            else REASON_DIRECTIVE_REF_INVALID
    if prefix == "targets":
        return "" if rest in _REF_TARGET_FIELDS \
            else REASON_DIRECTIVE_REF_INVALID
    if prefix == "clock":
        return "" if rest in _REF_CLOCK_FIELDS \
            else REASON_DIRECTIVE_REF_INVALID
    # steps.<index>.<field>
    index_text, _, field = rest.partition(".")
    if not index_text.isdigit() or not field:
        return REASON_DIRECTIVE_REF_INVALID
    index = int(index_text)
    if index < 0 or index >= current:
        # Forward/self reference: the value does not exist when validated.
        return REASON_DIRECTIVE_REF_INVALID
    produced = _REF_STEP_FIELDS.get(
        str(steps[index].get("action") or "tool"))
    if produced is None or field not in produced:
        return REASON_DIRECTIVE_REF_INVALID
    return ""


def _validate_step_refs(steps: list[dict],
                        trigger: Mapping | None = None) -> str:
    """Reject unknown sources, forward indices and never-produced fields."""
    for index, step in enumerate(steps):
        sources: list[str] = []
        for value in _step_ref_values(step):
            _collect_ref_sources(value, sources)
        for source in sources:
            reason = _validate_ref_source(
                source, steps=steps, current=index, trigger=trigger)
            if reason:
                return reason
    return ""


_MEDIA_SOURCES = frozenset({"auto", "event", "previous", "saved",
                            "context", "current", "reply", "artifact"})
_MEDIA_REFERENCE_KEYS = ("asset_id", "media", "ref_id", "ref", "token")


def _valid_media_reference_value(value) -> bool:
    """True for a concrete asset id, typed token or explicit source keyword."""
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    if text.lower() in _MEDIA_SOURCES:
        return True
    if re.fullmatch(r"med_[0-9a-f]{32}", text):
        return True
    if text.startswith("ar1:"):
        ref = _ar.decode_ref_token(text)
        return isinstance(ref, _ar.TypedRef) and ref.kind in (
            _ar.KIND_ARTIFACT, _ar.KIND_MEDIA)
    return False


def _validate_media_spec(raw, *, allow_ref: bool = True
                         ) -> tuple[Any, bool]:
    """Validate a deliver-step media reference (string/mapping/``$ref``).

    Every accepted explicit form (asset_id/media/ref_id/ref/token) is checked
    identically here; unsupported forms are rejected at validation instead of
    silently falling back to auto-selection at execution.
    """
    if raw is None:
        return None, True
    if _ref_source(raw) is not None:
        if not allow_ref:
            return None, False
        return dict(raw) if isinstance(raw, Mapping) else raw, True
    if isinstance(raw, str):
        text = raw.strip()
        if not _valid_media_reference_value(text):
            return None, False
        return text, True
    if isinstance(raw, Mapping):
        allowed_keys = frozenset({
            "asset_id", "media", "ref_id", "source", "kind", "message_id",
            "ref", "token"})
        if any(key not in allowed_keys for key in raw):
            return None, False
        cleaned: dict = {}
        reference_values: list[str] = []
        for key, value in raw.items():
            if key in _MEDIA_REFERENCE_KEYS:
                if value is None:
                    continue
                if not _valid_media_reference_value(value):
                    return None, False
                cleaned[key] = value.strip()
                reference_values.append(value.strip())
            elif key == "source":
                if not isinstance(value, str) or \
                        value.strip().lower() not in _MEDIA_SOURCES:
                    return None, False
                cleaned[key] = value.strip().lower()
            elif key == "kind":
                if not isinstance(value, str) or not value.strip():
                    return None, False
                cleaned[key] = value.strip().lower()
            elif key == "message_id":
                number = _int_or_none(value)
                if number is None:
                    return None, False
                cleaned[key] = number
        if not any(key in cleaned for key in (
                * _MEDIA_REFERENCE_KEYS, "source")):
            return None, False
        if len(set(reference_values)) > 1:
            # Contradictory explicit forms must not choose one arbitrarily.
            return None, False
        return cleaned, True
    return None, False


def _validate_steps(steps, *, trigger=None) -> tuple[list[dict] | None, str]:
    if not isinstance(steps, (list, tuple)) or not steps:
        return None, REASON_DIRECTIVE_STEP_INVALID
    clean_steps: list[dict] = []
    for raw in steps:
        if not isinstance(raw, Mapping):
            return None, REASON_DIRECTIVE_STEP_INVALID
        step = dict(raw)
        if any(key not in _STEP_ALLOWED_KEYS for key in step):
            return None, REASON_DIRECTIVE_STEP_INVALID
        action = str(step.get("action") or "tool").strip()
        if action not in _STEP_ACTIONS:
            return None, REASON_DIRECTIVE_STEP_INVALID
        if action == "tool":
            tool = str(step.get("tool") or "").strip()
            if not tool:
                return None, REASON_DIRECTIVE_STEP_INVALID
            # POLICY-DEFAULT-DENY (2026-12-04 §10): a composite plan may carry
            # only tools the server can classify as ordinary. A protected
            # (grant-class) tool cannot ride on the directive's single
            # paid_directive grant; it needs its own dispatch authorization, so
            # the plan is refused here instead of silently downgrading it.
            classification = _policy.classify_tool(tool)
            if not classification.known:
                return None, REASON_DIRECTIVE_TOOL_UNCLASSIFIED
            if classification.auth_class in _policy.GRANT_AUTH_CLASSES:
                return None, REASON_DIRECTIVE_EFFECT_UNAUTHORIZED
            args = step.get("arguments")
            if args is not None and not isinstance(args, Mapping):
                return None, REASON_DIRECTIVE_STEP_INVALID
            # SHOP-UNIVERSAL-SCOPE-01: a tool's own declared schema arguments
            # (e.g. set_parameter's canonical `scope: chat|global` enum) are
            # ordinary typed data; authority/scope names NOT declared by the
            # schema remain rejected. Handlers still enforce server scope.
            declared_args: set[str] = set()
            try:
                from services import action_policy as _ap
                declared_args = set(_ap.schema_properties(tool))
            except Exception:
                declared_args = set()
            for key in (args or {}):
                if (_ar.bind_path_denial(str(key))
                        and str(key) not in declared_args):
                    return None, REASON_DIRECTIVE_STEP_INVALID
            step["action"] = "tool"
            step["tool"] = tool[:128]
            step["arguments"] = dict(args or {})
        elif action == "deliver":
            raw_media = step.get("media", step.get("media_ref"))
            media_spec = None
            if raw_media is not None:
                media_spec, media_ok = _validate_media_spec(raw_media)
                if not media_ok:
                    return None, REASON_DIRECTIVE_STEP_INVALID
            text = step.get("text")
            if isinstance(text, (list, tuple)):
                if not text or media_spec is not None:
                    return None, REASON_DIRECTIVE_STEP_INVALID
                clean_texts: list = []
                for item in text:
                    if isinstance(item, Mapping):
                        if _ref_source(item) is None:
                            return None, REASON_DIRECTIVE_STEP_INVALID
                        clean_texts.append(dict(item))
                        continue
                    item_str = str(item or "")
                    if not item_str.strip():
                        return None, REASON_DIRECTIVE_STEP_INVALID
                    # Full text is kept: a Telegram-sized split happens at
                    # send time, never as silent truncation of the plan.
                    clean_texts.append(item_str)
                text = clean_texts
            elif isinstance(text, Mapping):
                if _ref_source(text) is None:
                    return None, REASON_DIRECTIVE_STEP_INVALID
                text = dict(text)
            else:
                if media_spec is None and not str(text or "").strip():
                    return None, REASON_DIRECTIVE_STEP_INVALID
                text = str(text or "")
            reply_to = step.get("reply_to")
            if _ref_source(reply_to) is None:
                reply_to = _int_or_none(reply_to)
                if step.get("reply_to") is not None and reply_to is None:
                    return None, REASON_DIRECTIVE_STEP_INVALID
            else:
                reply_to = dict(reply_to)
            step["action"] = "deliver"
            step["text"] = text
            step.pop("media_ref", None)
            step.pop("media", None)
            if media_spec is not None:
                step["media"] = media_spec
            step.pop("reply_to", None)
            if reply_to is not None:
                step["reply_to"] = reply_to
        elif action == "behavior":
            mode = str(step.get("mode") or "set").strip()
            if mode not in ("set", "clear"):
                return None, REASON_DIRECTIVE_STEP_INVALID
            text = step.get("text")
            if isinstance(text, Mapping) and _ref_source(text) is None:
                return None, REASON_DIRECTIVE_STEP_INVALID
            if mode == "set":
                if _ref_source(text) is None \
                        and not str(text or "").strip():
                    return None, REASON_DIRECTIVE_STEP_INVALID
            expires = step.get("expires_at")
            if expires is not None and _ref_source(expires) is None:
                expires = _int_or_none(expires)
                if expires is None or expires < 1:
                    return None, REASON_DIRECTIVE_STEP_INVALID
            target_user_id = step.get("target_user_id")
            if target_user_id is not None:
                target_source = _ref_source(target_user_id)
                if target_source is not None:
                    if target_source not in (
                            "targets.addressed_user_id", "event.user_id"):
                        return None, REASON_DIRECTIVE_STEP_INVALID
                    target_user_id = dict(target_user_id)
                else:
                    target_user_id = _int_or_none(target_user_id)
                    if target_user_id is None or target_user_id == 0:
                        return None, REASON_DIRECTIVE_STEP_INVALID
            step["action"] = "behavior"
            step["mode"] = mode
            if isinstance(text, Mapping):
                step["text"] = dict(text)
            elif text is not None:
                step["text"] = str(text)
            else:
                step.pop("text", None)
            step.pop("expires_at", None)
            if expires is not None:
                step["expires_at"] = (dict(expires)
                                      if isinstance(expires, Mapping)
                                      else int(expires))
            step.pop("target_user_id", None)
            if target_user_id is not None:
                step["target_user_id"] = target_user_id
        elif action == "parameter":
            domain = str(step.get("domain") or "override").strip()
            if domain not in ("override", "gate"):
                return None, REASON_DIRECTIVE_STEP_INVALID
            key = str(step.get("key") or "").strip()
            if not key:
                return None, REASON_DIRECTIVE_STEP_INVALID
            parameter_scope = str(
                step.get("parameter_scope") or "chat").strip().lower()
            if parameter_scope not in ("chat", "global"):
                return None, REASON_DIRECTIVE_STEP_INVALID
            if "value" not in step:
                return None, REASON_DIRECTIVE_STEP_INVALID
            module_id = str(step.get("module_id") or "").strip()
            clean_param = {
                "action": "parameter",
                "domain": domain,
                "key": key[:256],
                "value": step.get("value"),
                "parameter_scope": parameter_scope,
            }
            if module_id:
                clean_param["module_id"] = module_id[:128]
            step = clean_param
        elif action == "loop":
            goal = step.get("goal")
            if not isinstance(goal, str) or not goal.strip():
                return None, REASON_DIRECTIVE_STEP_INVALID
            tools = step.get("tools")
            if not isinstance(tools, (list, tuple)) or not tools:
                return None, REASON_DIRECTIVE_STEP_INVALID
            clean_tools: list[str] = []
            for name in tools:
                clean = str(name or "").strip()
                if not clean or not is_safe_loop_tool(clean):
                    return None, REASON_DIRECTIVE_STEP_INVALID
                if clean not in clean_tools:
                    clean_tools.append(clean[:128])
            step["action"] = "loop"
            step["goal"] = goal
            step["tools"] = clean_tools
            if step.get("separate") is not None:
                step["separate"] = bool(step.get("separate"))
        elif action == "moderation":
            # The renewable native moderation sub-interval; the executor and
            # the effect-authority guard re-check the frozen target.
            step["action"] = "moderation"
        else:
            step = {"action": "noop"}
        clean_steps.append(step)
    reason = _validate_step_refs(clean_steps, trigger)
    if reason:
        return None, reason
    return clean_steps, ""


def _validate_free_steps(steps, *, trigger=None) -> tuple[list[dict] | None, str]:
    """Validate a grantless plan: only free-safe effects are allowed.

    ``deliver``/``noop`` are text/no-effect. ``loop`` may use only tools that
    pass :func:`is_free_loop_tool`. Tool/behavior steps are refused outright:
    a free task never carries purchased authority, a live personality mutation
    or an arbitrary side effect. The shared step/ref validation still runs so
    ``$ref`` binding and Telegram text handling stay identical.
    """
    if not isinstance(steps, (list, tuple)) or not steps:
        return None, REASON_DIRECTIVE_STEP_INVALID
    for raw in steps:
        if not isinstance(raw, Mapping):
            return None, REASON_DIRECTIVE_STEP_INVALID
        action = str(raw.get("action") or "tool").strip()
        if action not in ("deliver", "noop", "loop", "parameter"):
            return None, REASON_DIRECTIVE_FREE_ACTION_INVALID
        if action == "loop":
            tools = raw.get("tools")
            if not isinstance(tools, (list, tuple)) or not tools:
                return None, REASON_DIRECTIVE_STEP_INVALID
            for name in tools:
                if not is_free_loop_tool(name):
                    return None, REASON_DIRECTIVE_FREE_TOOL_FORBIDDEN
    clean, reason = _validate_steps(steps, trigger=trigger)
    if clean is None:
        return None, reason
    # ``_validate_steps`` uses ``is_safe_loop_tool``; re-check the stronger
    # free boundary on the normalized plan (defence in depth).
    for step in clean:
        if str(step.get("action") or "") == "parameter":
            if str(step.get("parameter_scope") or "chat") != "chat":
                return None, REASON_DIRECTIVE_STEP_INVALID
            continue
        if str(step.get("action") or "") != "loop":
            continue
        for name in step.get("tools") or ():
            if not is_free_loop_tool(name):
                return None, REASON_DIRECTIVE_FREE_TOOL_FORBIDDEN
    return clean, ""


def _required_effect_capabilities(steps) -> frozenset[str]:
    """Grant capabilities a plan must explicitly name for direct effects."""
    required: set[str] = set()
    for step in steps or ():
        capability = PROTECTED_STEP_CAPABILITIES.get(
            str(step.get("action") or ""))
        if capability:
            required.add(capability)
    return frozenset(required)


def _effect_grant_problem(grant, steps) -> str:
    """``""`` when the grant explicitly covers every protected plan effect.

    The composite grant is not a blanket authority: a direct personality
    mutation needs its own capability id in the durable grant, and that
    capability must belong to the grant's auth class.
    """
    required = _required_effect_capabilities(steps)
    if not required:
        return ""
    if not required.issubset(set(getattr(grant, "capabilities", ()) or ())):
        return REASON_DIRECTIVE_EFFECT_UNAUTHORIZED
    for capability in required:
        if _policy.auth_class_of(capability) != getattr(grant, "kind", ""):
            return REASON_DIRECTIVE_GRANT_MISMATCH
    return ""


def _behavior_has_bound(steps, directive_expires_at: int | None) -> bool:
    """A ``behavior: set`` step needs a real end (step or directive expiry)."""
    for step in steps or ():
        if str(step.get("action") or "") != "behavior":
            continue
        if str(step.get("mode") or "set") != "set":
            continue
        if step.get("expires_at") is None and directive_expires_at is None:
            return False
    return True


def _clean_hhmm(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", text):
        return None
    return text


def _validate_time_window(raw) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        return None
    start = _clean_hhmm(raw.get("start", raw.get("from")))
    end = _clean_hhmm(raw.get("end", raw.get("to")))
    if not start or not end:
        return None
    return {"start": start, "end": end}


def _event_time_matches(trigger: Mapping, event: Mapping, *,
                        now: int | None = None) -> bool:
    weekdays = trigger.get("weekdays")
    window = trigger.get("time_window")
    if weekdays is None and window is None:
        return True
    tz_name = _clean(trigger.get("tz"), 64)
    if not tz_name:
        return False
    try:
        zone = zoneinfo.ZoneInfo(tz_name)
    except Exception:
        return False
    moment = _int_or_none(now)
    if moment is None:
        moment = _int_or_none(event.get("timestamp"))
    if moment is None:
        moment = _int_or_none(event.get("created_at"))
    if moment is None:
        moment = int(_now())
    local = datetime.fromtimestamp(int(moment), tz=zone)
    if weekdays is not None:
        allowed = _calendar.normalize_weekdays(weekdays)
        if allowed is None or local.weekday() not in allowed:
            return False
    if isinstance(window, Mapping):
        start = _clean_hhmm(window.get("start"))
        end = _clean_hhmm(window.get("end"))
        if not start or not end:
            return False
        minutes = local.hour * 60 + local.minute
        start_m = int(start[:2]) * 60 + int(start[3:])
        end_m = int(end[:2]) * 60 + int(end[3:])
        if start_m == end_m:
            return False
        if start_m < end_m:
            if not (start_m <= minutes < end_m):
                return False
        else:
            if not (minutes >= start_m or minutes < end_m):
                return False
    return True


def _trigger_condition(trigger) -> Mapping | None:
    """Stored event-completion condition on an ``at`` directive, if any."""
    if not isinstance(trigger, Mapping):
        return None
    condition = trigger.get("condition")
    return condition if isinstance(condition, Mapping) else None


def _has_parameter_step(steps) -> bool:
    return any(str(step.get("action") or "") == "parameter"
               for step in (steps or ()) if isinstance(step, Mapping))


def _parameter_has_bound(steps, directive_expires_at: int | None,
                         trigger=None) -> bool:
    """A temporary parameter override must carry a finite end or a condition."""
    for step in steps or ():
        if str(step.get("action") or "") != "parameter":
            continue
        if directive_expires_at is None \
                and _trigger_condition(trigger) is None:
            return False
    return True


def _parameter_hold_until(directive) -> int | None:
    """Expiry instant a directive with a parameter step must stay live for."""
    steps = getattr(directive, "steps", ()) or ()
    if not _has_parameter_step(steps):
        return None
    return _int_or_none(getattr(directive, "expires_at", None))


def _validate_event_fields(trigger) -> tuple[dict | None, str]:
    """Validate the shared formal event fields (structured + semantic)."""
    clean: dict[str, Any] = {"kind": TRIGGER_EVENT}
    event = trigger.get("event") or "*"
    if isinstance(event, (list, tuple, set, frozenset)):
        values = [_clean(item, 64) for item in event if _clean(item, 64)]
        if not values:
            return None, REASON_DIRECTIVE_INVALID
        clean["event"] = values
    else:
        clean["event"] = _clean(event, 64)
    for key in ("user_id", "chat_id", "message_id"):
        if trigger.get(key) is not None:
            value = _int_or_none(trigger.get(key))
            if value is None:
                return None, REASON_DIRECTIVE_INVALID
            clean[key] = value
    if trigger.get("topic_scope") is not None:
        # Relative/semantic topic scope must be resolved by the planner against
        # trusted source context into a concrete numeric ``thread_id``.  Never
        # silently drop an unresolved scope and widen a topic condition to the
        # whole chat.
        return None, REASON_DIRECTIVE_INVALID
    if trigger.get("thread_id") is not None:
        thread_id = _int_or_none(trigger.get("thread_id"))
        if thread_id is None or thread_id <= 0:
            return None, REASON_DIRECTIVE_INVALID
        clean["thread_id"] = thread_id
    for key in ("reply_to_bot", "has_media"):
        if trigger.get(key) is not None:
            clean[key] = bool(trigger.get(key))
    media_kind = trigger.get("media_kind")
    if media_kind is not None:
        media_kind = _clean(media_kind, 32)
        if not media_kind:
            return None, REASON_DIRECTIVE_INVALID
        clean["media_kind"] = media_kind
    text_contains = trigger.get("text_contains")
    if text_contains is not None:
        text_contains = str(text_contains)[:200]
        if text_contains:
            clean["text_contains"] = text_contains
    # ``semantic`` is a user-defined *meaning* condition (topic/theme),
    # evaluated by the existing semantic model path, never by substring
    # search. It is a short criterion, not a second schema/migration.
    semantic = trigger.get("semantic")
    if semantic is not None:
        if not isinstance(semantic, str) or not semantic.strip():
            return None, REASON_DIRECTIVE_INVALID
        clean["semantic"] = semantic.strip()[:500]
    every_n = _int_or_none(trigger.get("every_n"))
    if trigger.get("every_n") is not None:
        if every_n is None or every_n < 1:
            return None, REASON_DIRECTIVE_INVALID
        clean["every_n"] = every_n
    source = _clean(trigger.get("source"), 32)
    if trigger.get("source") is not None:
        if not source:
            return None, REASON_DIRECTIVE_INVALID
        clean["source"] = source
    # Event time conditions: local weekdays and/or a local clock window.
    # The zone is frozen from the chat/server (never chosen by the model
    # in production; the planner overwrites tz with the chat zone).
    if trigger.get("weekdays") is not None:
        weekdays = _calendar.normalize_weekdays(trigger.get("weekdays"))
        if weekdays is None:
            return None, REASON_DIRECTIVE_INVALID
        clean["weekdays"] = weekdays
    if trigger.get("time_window") is not None:
        window = _validate_time_window(trigger.get("time_window"))
        if window is None:
            return None, REASON_DIRECTIVE_INVALID
        clean["time_window"] = window
    if trigger.get("tz") is not None:
        tz = _clean(trigger.get("tz"), 64)
        if not _calendar.valid_timezone(tz):
            return None, REASON_DIRECTIVE_INVALID
        clean["tz"] = tz
    if ("weekdays" in clean or "time_window" in clean) \
            and not clean.get("tz"):
        return None, REASON_DIRECTIVE_INVALID
    return clean, ""


def _validate_trigger(trigger) -> tuple[dict | None, str]:
    if not isinstance(trigger, Mapping):
        return None, REASON_DIRECTIVE_INVALID
    kind = str(trigger.get("kind") or "").strip()
    if kind not in TRIGGER_KINDS:
        return None, REASON_DIRECTIVE_INVALID
    if kind != TRIGGER_EVENT and trigger.get("topic_scope") is not None:
        # The semantic topic scope belongs only to event matching (a nested
        # at-condition is validated through _validate_event_fields). Never
        # silently drop it from another trigger kind.
        return None, REASON_DIRECTIVE_INVALID
    clean: dict[str, Any] = {"kind": kind}
    if kind == TRIGGER_AT:
        at = _int_or_none(trigger.get("at"))
        if at is None:
            return None, REASON_DIRECTIVE_INVALID
        clean["at"] = at
        if trigger.get("condition") is not None:
            condition = trigger.get("condition")
            if not isinstance(condition, Mapping):
                return None, REASON_DIRECTIVE_INVALID
            raw_condition = dict(condition)
            raw_condition["kind"] = TRIGGER_EVENT
            clean_condition, condition_reason = _validate_event_fields(
                raw_condition)
            if clean_condition is None:
                return None, condition_reason
            clean["condition"] = clean_condition
    elif kind == TRIGGER_INTERVAL:
        every = _int_or_none(trigger.get("every"))
        if every is None or every < 1:
            return None, REASON_DIRECTIVE_INVALID
        clean["every"] = every
        until = _int_or_none(trigger.get("until"))
        if trigger.get("until") is not None and until is None:
            return None, REASON_DIRECTIVE_INVALID
        if until is not None:
            clean["until"] = until
        # §8 "каждые два часа по будням": the durable grid stays interval, but
        # the local weekday filter needs the resolved chat zone (never chosen
        # by the model). Validation is centralized in the pure calendar module.
        if trigger.get("weekdays") is not None:
            weekdays = _calendar.normalize_weekdays(trigger.get("weekdays"))
            if weekdays is None:
                return None, REASON_DIRECTIVE_INVALID
            tz = _clean(trigger.get("tz"), 64)
            if not _calendar.valid_timezone(tz):
                return None, REASON_DIRECTIVE_INVALID
            clean["weekdays"] = weekdays
            clean["tz"] = tz
        elif trigger.get("tz") is not None:
            tz = _clean(trigger.get("tz"), 64)
            if not _calendar.valid_timezone(tz):
                return None, REASON_DIRECTIVE_INVALID
            clean["tz"] = tz
        if trigger.get("misfire") is not None:
            misfire = _clean(trigger.get("misfire"), 32).lower()
            if misfire not in _calendar.MISFIRE_MODES:
                return None, REASON_DIRECTIVE_INVALID
            clean["misfire"] = misfire
    elif kind == TRIGGER_CALENDAR:
        clean_calendar, _reason = _calendar.validate_calendar_trigger(trigger)
        if clean_calendar is None:
            return None, REASON_DIRECTIVE_INVALID
        clean.update(clean_calendar)
    else:
        event_clean, event_reason = _validate_event_fields(trigger)
        if event_clean is None:
            return None, event_reason
        clean.update({key: value for key, value in event_clean.items()
                      if key != "kind"})
    return clean, ""


def _validate_limits(limits) -> tuple[dict | None, str]:
    if limits is None:
        return {}, ""
    if not isinstance(limits, Mapping):
        return None, REASON_DIRECTIVE_INVALID
    clean: dict[str, Any] = {}
    max_runs = _int_or_none(limits.get("max_runs"))
    if limits.get("max_runs") is not None:
        if max_runs is None or max_runs < 1:
            return None, REASON_DIRECTIVE_INVALID
        clean["max_runs"] = max_runs
    max_steps = _int_or_none(limits.get("max_steps"))
    if limits.get("max_steps") is not None:
        if max_steps is None or max_steps < 1:
            return None, REASON_DIRECTIVE_INVALID
        clean["max_steps"] = max_steps
    if "stop_on_failure" in limits:
        clean["stop_on_failure"] = bool(limits.get("stop_on_failure"))
    return clean, ""


def _bounded(trigger: dict, limits: dict, expires_at: int | None,
             *, indefinite: bool = False) -> bool:
    kind = trigger.get("kind")
    if indefinite:
        return True
    if kind == TRIGGER_AT:
        return True
    if expires_at is not None or limits.get("max_runs"):
        return True
    if kind in (TRIGGER_INTERVAL, TRIGGER_CALENDAR) \
            and trigger.get("until") is not None:
        return True
    return False


def _initial_next_due(trigger: dict, *, starts_at: int | None,
                      now: int, created_at: int | None = None, frozen: bool = False
                      ) -> int | None:
    """First due slot for a freshly created/resumed directive.

    Interval schedules are grid-anchored to ``starts_at`` or the durable
    ``created_at`` (never to the current tick), so a restart or pause/resume
    cannot shift a permanent schedule. Calendar occurrences come straight
    from the pure calendar module (local wall clock in the frozen zone).
    """
    kind = trigger.get("kind")
    if kind == TRIGGER_AT:
        due = int(trigger["at"])
        if starts_at is not None:
            due = max(due, int(starts_at))
        return due
    if kind == TRIGGER_INTERVAL:
        return _calendar.initial_interval_slot(
            trigger, starts_at=starts_at, now=now, created_at=created_at,
            frozen=frozen)
    if kind == TRIGGER_CALENDAR:
        not_before = int(now)
        if starts_at is not None:
            not_before = max(not_before, int(starts_at))
        return _calendar.first_occurrence(trigger, not_before=not_before)
    return None


#: Internal durable counter: occurrences that ran and delivered every step.
#: Compared with :func:`promised_run_count` to detect a paid shortfall. A
#: failed/unknown occurrence must never be counted here.
_RUNS_COMPLETED_KEY = "_runs_completed"
#: Internal durable counter: occurrences actually executed (successful or
#: failed). This is what spends ``max_runs`` so a permanently failing run
#: cannot extend the accepted term; it is not a delivery fact.
_RUNS_ATTEMPTED_KEY = "_runs_attempted"
_CONSECUTIVE_FAILURES_KEY = "_consecutive_failures"
#: Internal durable fact: at least one occurrence completed with every step
#: ``done``, so a real delivery happened. ``run_count`` alone is not delivery
#: (a skipped/failed last step can also advance it). This is not an order-level
#: completion: settlement also requires the delivered-occurrence count to reach
#: the promised grid (``requested_run_shortfall``), so one failed/unknown run
#: after an earlier good one can never confirm the order as delivered.
#: Kept in the existing limits blob, never public.
_DELIVERY_CONFIRMED_KEY = "_delivery_confirmed"
#: Internal durable fact: a step resolved to ``unknown`` (the external effect
#: may already have happened). Kept in the existing limits blob, never public;
#: the shop settlement maps it to a refund-attention case, never an automatic
#: refund, regardless of ``stop_on_failure``.
_OUTCOME_UNKNOWN_KEY = "_outcome_unknown"


def _raw_limits(directive: ManagedDirective) -> dict:
    """Copy the internal limits storage (public limits + internal facts).

    Only durable-state writers use this; readers of a directive's public
    contract use ``directive.limits``.
    """
    limits = getattr(directive, "_limits", None)
    return dict(limits) if isinstance(limits, Mapping) else {}


def _runs_completed(directive: ManagedDirective) -> int:
    """Return the durable number of occurrences that actually delivered.

    An occurrence counts only when every step of it is ``done``: a
    failed/unknown last step executes too but did not deliver, so it must not
    inflate the paid shortfall comparison. ``run_count`` is the occurrence
    index (the key of the step rows), not the run budget: a dropped occurrence
    advances it without executing anything. The counter lives in the existing
    ``limits_json`` blob so a chat-local drop never consumes ``max_runs``. It
    is internal: the public ``directive.limits`` property filters it out.
    """
    value = _int_or_none(_raw_limits(directive).get(_RUNS_COMPLETED_KEY))
    return max(0, int(value or 0))


def _runs_attempted(directive: ManagedDirective) -> int:
    """Return the durable number of occurrences that actually executed.

    This is the ``max_runs`` budget counter, not a delivery fact: a failed or
    unknown occurrence was attempted and must not leave the schedule running
    past the accepted count (otherwise a permanent failure could retry
    forever). Directives written before the counter existed counted every
    executed occurrence as completed, so their completed counter is the
    legacy attempt count.
    """
    raw = _raw_limits(directive)
    value = _int_or_none(raw.get(_RUNS_ATTEMPTED_KEY))
    if value is None:
        value = _int_or_none(raw.get(_RUNS_COMPLETED_KEY))
    return max(0, int(value or 0))


def completed_run_count(directive: ManagedDirective) -> int:
    """Durable number of occurrences that actually delivered (public fact)."""
    return _runs_completed(directive)


def _limits_with_runs(limits: Mapping, runs: int) -> dict:
    clean = dict(limits) if isinstance(limits, Mapping) else {}
    clean[_RUNS_COMPLETED_KEY] = max(0, int(runs))
    return clean


def _limits_with_attempts(limits: Mapping, runs: int) -> dict:
    clean = dict(limits) if isinstance(limits, Mapping) else {}
    clean[_RUNS_ATTEMPTED_KEY] = max(0, int(runs))
    return clean


def _public_limits(limits: Mapping) -> dict:
    """Copy limits without internal durable counters/facts."""
    if not isinstance(limits, Mapping):
        return {}
    internal = {_RUNS_COMPLETED_KEY, _RUNS_ATTEMPTED_KEY,
                _DELIVERY_CONFIRMED_KEY, _OUTCOME_UNKNOWN_KEY,
                _CONSECUTIVE_FAILURES_KEY}
    return {key: value for key, value in limits.items()
            if key not in internal}


def delivery_confirmed(directive: ManagedDirective) -> bool:
    """True only after an occurrence completed with every step ``done``."""
    return bool(_raw_limits(directive).get(_DELIVERY_CONFIRMED_KEY))


def promised_run_count(directive: ManagedDirective) -> int | None:
    """Occurrences the accepted plan promised, or ``None`` when unbounded.

    One formal count for the whole promise: the canonical runtime grid
    (``schedule_calendar.scheduled_run_window``) of the frozen plan, anchored
    exactly as the plan was accepted. An explicit ``starts_at`` is an exact
    promise, so a slot missed after acceptance is a missed send. Without
    ``starts_at`` the grid is anchored at the durable creation (payment)
    instant — the same anchor the runner uses — which is the estimate the
    pre-purchase card honestly labels as depending on the launch moment; a
    delayed payment therefore reduces the promised count itself instead of
    becoming a shortfall.

    Only schedules with a finite horizon (``trigger.until`` and/or
    ``limits.max_runs``) have a promised count. An open-ended interval task,
    a one-off ``at`` run and an ``event`` rule have no count.
    """
    trigger = (directive.trigger
               if isinstance(directive.trigger, Mapping) else {})
    kind = str(trigger.get("kind") or "")
    if kind not in (TRIGGER_INTERVAL, TRIGGER_CALENDAR):
        return None
    limits = (directive.limits
              if isinstance(directive.limits, Mapping) else {})
    max_runs = _int_or_none(limits.get("max_runs"))
    until = _int_or_none(trigger.get("until"))
    if max_runs is None and until is None:
        return None
    starts_at = _int_or_none(directive.starts_at)
    anchor = starts_at if starts_at is not None else int(directive.created_at)
    try:
        return int(_calendar.scheduled_runs(
            trigger, starts_at=starts_at, now=int(anchor), until=until,
            max_runs=max_runs))
    except Exception:      # noqa: BLE001 — a count never breaks settlement
        _emit("shortfall", directive,
              reason="promised_count_unavailable")
        return None


def requested_run_shortfall(directive: ManagedDirective) -> bool:
    """True when a directive ended before the runs its accepted plan promised.

    Every occurrence may have delivered, yet a bounded paid task that ends
    early (``completed``/``expired``/``failed``) sent fewer occurrences than
    the buyer confirmed — a restart, a merged/skipped misfire, the term or a
    failed/unknown run (even under ``stop_on_failure=False``) can drop paid
    runs. ``run_count`` alone cannot tell (a skipped occurrence advances it
    without executing), so the delivered-occurrence counter is compared with
    :func:`promised_run_count`. A failed/unknown occurrence spends the run
    budget but never increments that counter, so one undelivered promised run
    always leaves a shortfall.

    A user/admin ``stopped``/``cancelled`` directive is a deliberate end and
    is never a shortfall; an open-ended schedule has no promised count.
    """
    state = str(getattr(directive, "state", "") or "")
    if state not in (STATE_COMPLETED, STATE_EXPIRED, STATE_FAILED):
        return False
    promised = promised_run_count(directive)
    if promised is None or int(promised) <= 0:
        return False
    return _runs_completed(directive) < int(promised)


def outcome_unknown(directive: ManagedDirective) -> bool:
    """True when any step resolved to ``unknown`` (effect may have happened).

    Durable and independent of ``stop_on_failure``: an unknown outcome must
    never settle as an automatic full refund.
    """
    return bool(_raw_limits(directive).get(_OUTCOME_UNKNOWN_KEY))


def _schedule_anchor(directive: ManagedDirective) -> int:
    """Durable grid anchor: explicit start, else the row's creation time."""
    return int(directive.starts_at or directive.created_at)


def _inclusive_calendar_end(source_kind, trigger, expires) -> bool:
    return (source_kind == SOURCE_SHOP_ORDER
            and trigger.get('kind') == TRIGGER_CALENDAR
            and expires is not None and trigger.get('until') == expires)


def _schedule_expiry_grace(directive: ManagedDirective) -> int:
    if (_inclusive_calendar_end(
            directive.source_kind, directive.trigger, directive.expires_at)
            and directive.next_due_at == directive.expires_at):
        return 1
    return _interval_expiry_grace(directive)


def _interval_expiry_grace(directive: ManagedDirective) -> int:
    """Bounded grace for the last interval occurrence at the term boundary.

    ``min(period, INTERVAL_EXPIRY_GRACE_SECONDS)``: for a 60 s "every minute"
    grid the last slot may still run up to one minute after the term end, for
    a long period the constant keeps a genuinely late run from firing hours
    later. Other trigger kinds get no grace.
    """
    trigger = directive.trigger if isinstance(directive.trigger, Mapping) else {}
    if trigger.get("kind") != TRIGGER_INTERVAL:
        return 0
    period = _calendar.schedule_period_seconds(trigger) or 0
    if int(period) <= 0:
        return 0
    return max(0, min(int(period), INTERVAL_EXPIRY_GRACE_SECONDS))


def _scheduled_term_floor(
        trigger: Mapping, limits: Mapping, *,
        first_due: int | None) -> int | None:
    """Last scheduled slot of a bounded interval directive, or ``None``.

    This is the single schedule-derived invariant shared by the directive
    *term* and the authorizing *grant*: a bounded interval plan ("every P, N
    times") authorizes exactly ``N`` grid occurrences, so its last occurrence
    is ``first_due + (N - 1) * P`` clamped by ``trigger.until``. The grid is
    anchored at the durable directive creation (``created_at``, or an explicit
    ``starts_at``), never at the activation/quote instant, so that is the
    authoritative anchor here as well.

    A directive whose term is shorter than this floor ends before the
    occurrence the user paid for (live N=2 defect: quote term 60 s measured
    from activation while the two-run grid spanned ``created_at + 120``). The
    caller raises the directive's own ``expires_at`` to this floor and derives
    the grant window from the same value, so the two bounds cannot disagree.
    The floor never exceeds ``until``, never adds runs and is not an arbitrary
    TTL.
    """
    if not isinstance(trigger, Mapping) \
            or trigger.get("kind") != TRIGGER_INTERVAL or first_due is None:
        return None
    period = _calendar.schedule_period_seconds(trigger) or 0
    if int(period) <= 0:
        return None
    max_runs = _int_or_none((limits or {}).get("max_runs"))
    if max_runs is None:
        return None
    last_slot = int(first_due) + (int(max_runs) - 1) * int(period)
    until = _int_or_none(trigger.get("until"))
    if until is not None:
        last_slot = min(last_slot, int(until))
    return int(last_slot)


def _scheduled_authorization_floor(
        trigger: Mapping, limits: Mapping, *,
        first_due: int | None) -> int | None:
    """Latest instant an interval directive's grant must stay valid.

    The grant must cover the directive's last scheduled slot
    (:func:`_scheduled_term_floor`) plus the same bounded grace the runner
    uses, otherwise the step fails ``grant_expired`` and the paid task loses
    its final run.

    It is never an arbitrary TTL, and it is only applied while the grant is
    still active (``extend_grant_expiry`` never resurrects an expired one).
    Interval schedules without a run budget keep the existing term-based
    authorization, so no unrelated grant is broadened.
    """
    last_slot = _scheduled_term_floor(
        trigger, limits, first_due=first_due)
    if last_slot is None:
        return None
    period = _calendar.schedule_period_seconds(trigger) or 0
    grace = max(0, min(int(period), INTERVAL_EXPIRY_GRACE_SECONDS))
    return int(last_slot) + int(grace)


def _past_shop_deadline(directive: ManagedDirective, now: int) -> bool:
    # The execution grace for a tariff must not extend a buyer's explicit end.
    if directive.source_kind != SOURCE_SHOP_ORDER:
        return False
    until = _int_or_none(directive.trigger.get("until"))
    return until is not None and int(now) > until


def _run_expired(directive: ManagedDirective, *, now: int) -> bool:
    """True when this claimed occurrence may no longer run.

    An interval occurrence scheduled inside the term is allowed to execute at
    the exact ``expires_at`` boundary (and within the bounded grace), but only
    while it is not missed: once the following grid slot has arrived the
    directive expires instead of running the old slot late/out of order.
    """
    if _past_shop_deadline(directive, now):
        return True
    expires = _int_or_none(directive.expires_at)
    if expires is None or int(now) < int(expires):
        return False
    trigger = directive.trigger if isinstance(directive.trigger, Mapping) else {}
    grace = _schedule_expiry_grace(directive)
    slot = _int_or_none(directive.next_due_at)
    if grace and trigger.get("kind") in (TRIGGER_INTERVAL, TRIGGER_CALENDAR) \
            and slot is not None and int(now) < int(expires) + int(grace):
        if not _calendar.is_missed(trigger, now=int(now),
                                   next_due_at=int(slot),
                                   anchor=_schedule_anchor(directive)):
            return False
    return True


def _next_due_after_run(directive: ManagedDirective, *, now: int,
                        completed_runs: int) -> tuple[str, int | None]:
    """Return ``(state, next_due_at)`` for the run that just completed.

    ``completed_runs`` is passed in already incremented exactly once, so the
    ``max_runs`` budget is never double-counted and never consumed by a
    dropped occurrence.

    Interval schedules use the durable grid anchor (``starts_at`` or
    ``created_at``), never ``now + every``: a restart or a slow run must not
    drift a permanent schedule. ``catch_up`` advances one missed slot per
    tick; every other policy jumps to the next future slot (the skipped slots
    are audited by the caller, never silently dropped).
    """
    limits = directive.limits
    max_runs = _int_or_none(limits.get("max_runs"))
    if max_runs is not None and int(completed_runs) >= max_runs:
        return STATE_COMPLETED, None
    trigger = directive.trigger
    kind = trigger.get("kind")
    if _trigger_condition(trigger) is not None and kind == TRIGGER_AT:
        # A condition-terminated temporary parameter stays active without a
        # polling clock; the existing event notification path completes it
        # and clears the holder.  An optional expiry still acts as a deadline.
        expires = _int_or_none(directive.expires_at)
        if expires is not None:
            if int(expires) > int(now):
                return STATE_ACTIVE, int(expires)
            return STATE_COMPLETED, None
        return STATE_ACTIVE, None
    hold_until = _parameter_hold_until(directive)
    if hold_until is not None and kind == TRIGGER_AT:
        # A temporary parameter override stays a live, visible obligation
        # until its expiry instant; the scheduler then expires it (read-time
        # restore already happened at expires_at).
        if int(hold_until) > int(now):
            return STATE_ACTIVE, int(hold_until)
        return STATE_COMPLETED, None
    if kind == TRIGGER_EVENT:
        return STATE_ACTIVE, None
    if kind == TRIGGER_AT:
        return STATE_COMPLETED, None
    anchor = directive.starts_at or directive.created_at
    policy = _calendar.misfire_policy(trigger)
    slot = _int_or_none(directive.next_due_at)
    if kind == TRIGGER_INTERVAL:
        until = _int_or_none(trigger.get("until"))
        if policy == _calendar.MISFIRE_CATCH_UP and slot is not None:
            next_due = _calendar.next_interval_slot(
                trigger, after=int(slot), anchor=anchor)
        else:
            next_due = _calendar.next_interval_slot(
                trigger, after=int(now), anchor=anchor)
        if next_due is None:
            return STATE_COMPLETED, None
        if until is not None and next_due > until:
            return STATE_COMPLETED, None
        return STATE_ACTIVE, next_due
    if kind == TRIGGER_CALENDAR:
        if policy == _calendar.MISFIRE_CATCH_UP and slot is not None:
            next_due = _calendar.next_occurrence(trigger, int(slot))
        else:
            next_due = _calendar.next_occurrence(trigger, int(now))
        if next_due is None:
            return STATE_COMPLETED, None
        return STATE_ACTIVE, next_due
    return STATE_COMPLETED, None


# ── audit / logs ──────────────────────────────────────────────────────────
async def _audit(conn, *, directive_id: str, revision: int, action: str,
                 step_index: int | None = None, state: str = "",
                 reason: str = "", actor_user_id=None,
                 actor_source: str = "server", detail=None, ts: int) -> None:
    await conn.execute(
        "INSERT INTO %s (directive_id, revision, action, step_index, state, "
        "reason, actor_user_id, actor_source, detail_json, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)" % ACTION_DIRECTIVE_AUDIT_TABLE,
        (_clean(directive_id), int(revision or 0), _clean(action, 64),
         step_index, _clean(state, 32), _clean(reason, 128),
         _int_or_none(actor_user_id), _clean(actor_source, 64),
         _json_dump(detail or {}), ts))


def _emit(event: str, directive: ManagedDirective | None = None, *,
          step_index: int | None = None, state: str = "", reason: str = "") -> None:
    """R17-safe structured log event (never source text or arguments)."""
    directive_id = getattr(directive, "directive_id", "-") if directive else "-"
    revision = getattr(directive, "revision", "-") if directive else "-"
    scope = getattr(directive, "scope_key", "-") if directive else "-"
    run = getattr(directive, "run_count", "-") if directive else "-"
    resolved_state = state or (getattr(directive, "state", "") if directive
                               else "")
    logger.info(
        "[managed-directives] directive.%s | directive=%s | revision=%s | "
        "scope=%s | run=%s | step=%s | state=%s | reason=%s",
        event, directive_id, revision, scope, run,
        step_index if step_index is not None else "-",
        resolved_state, reason or "-")


# ── create/update/lifecycle ───────────────────────────────────────────────
def _idempotency_material(*, owner, chat, source_kind, ref, revision,
                          steps_json, trigger_json, limits_json="",
                          targets_json="", expires_at=None,
                          grant_id="") -> str:
    material = "|".join((
        str(owner if owner is not None else ""),
        str(chat if chat is not None else "global"),
        str(source_kind or ""), str(ref or ""), str(int(revision or 1)),
        steps_json, trigger_json, limits_json, targets_json,
        str(expires_at if expires_at is not None else ""),
        str(grant_id or "")))
    return "md1:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


async def _grant_problem(db, *, grant_id, owner, chat, grant_generation,
                         now: int, steps=None) -> tuple[Any, str, int]:
    grant = await _grants.get_grant(db, grant_id)
    if grant is None:
        return None, REASON_DIRECTIVE_GRANT_INVALID, 0
    required = _required_effect_capabilities(steps or ())
    moderation_only = (
        grant.kind == getattr(_grants, "KIND_MODERATION", "moderation")
        and required == frozenset({"shop_moderation_action"})
        and required.issubset(set(getattr(grant, "capabilities", ()) or ())))
    if grant.kind != GRANT_KIND:
        # A renewable native moderation sub-interval may reuse its own
        # durable moderation grant. This is not a generic directive grant: the
        # plan must require exactly the moderation effect capability, which the
        # grant must already name. Any other kind stays a mismatch.
        if not moderation_only:
            return None, REASON_DIRECTIVE_GRANT_MISMATCH, 0
    elif MANAGED_DIRECTIVE_CAPABILITY not in grant.capabilities:
        return None, REASON_DIRECTIVE_GRANT_MISMATCH, 0
    if grant.owner_user_id != owner or grant.chat_id != chat:
        return None, REASON_DIRECTIVE_GRANT_MISMATCH, 0
    expected = int(grant_generation if grant_generation is not None
                   else grant.generation)
    ok, reason = await _grants.check_generation(
        db, grant.grant_id, expected, now=now)
    if not ok:
        return None, reason or REASON_DIRECTIVE_GRANT_INVALID, expected
    return grant, "", expected


async def create_directive(
        db, *, owner_user_id, chat_id, steps, trigger, grant_id,
        grant_generation: int | None = None, source_text: str = "",
        source_kind: str = SOURCE_OWNER, order_id=None, session_id=None,
        intent_id=None, revision: int = 1, limits=None, targets=None,
        starts_at=None, expires_at=None, idempotency_key=None,
        admin_verified: bool = False, actor_source: str = "server",
        obligation_id: str | None = None, indefinite: bool = False,
        terms_version: int = 0, plan_hash: str = "",
        now: float | int | None = None) -> DirectiveResult:
    """Create a durable directive, or idempotently return the same one.

    Global scope requires an explicit verified admin proof. The directive is
    bound to an existing active ``paid_directive`` grant with the same owner
    and chat scope; a directive never creates its own authority.
    """
    owner = _int_or_none(owner_user_id)
    if owner is None:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    chat = _int_or_none(chat_id)
    if chat_id is not None and chat is None:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_SCOPE_DENIED)
    if chat is None and not admin_verified:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_SCOPE_DENIED)
    source_kind = _clean(source_kind, 64)
    if source_kind not in SOURCE_KINDS:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    clean_trigger, trigger_reason = _validate_trigger(trigger)
    if clean_trigger is None:
        return DirectiveResult(False, reason_code=trigger_reason)
    clean_steps, step_reason = _validate_steps(steps, trigger=clean_trigger)
    if clean_steps is None:
        return DirectiveResult(False, reason_code=step_reason)
    clean_limits, limits_reason = _validate_limits(limits)
    if clean_limits is None:
        return DirectiveResult(False, reason_code=limits_reason)
    if clean_limits.get("max_steps") is not None:
        if len(clean_steps) > int(clean_limits["max_steps"]):
            return DirectiveResult(False,
                                   reason_code=REASON_DIRECTIVE_INVALID)
    ts = _now(now)
    try:
        revision = max(1, int(revision or 1))
    except (TypeError, ValueError):
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    if bool(indefinite):
        if str(clean_trigger.get("kind") or "") not in (
                TRIGGER_INTERVAL, TRIGGER_CALENDAR, TRIGGER_EVENT):
            return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
        if expires_at is not None or clean_trigger.get("until") is not None \
                or clean_limits.get("max_runs"):
            return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    starts = _int_or_none(starts_at)
    if starts_at is not None and starts is None:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    expires = _int_or_none(expires_at)
    if expires_at is not None and expires is None:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    if clean_trigger.get("kind") in (TRIGGER_INTERVAL, TRIGGER_CALENDAR):
        until = _int_or_none(clean_trigger.get("until"))
        if expires is None and until is not None:
            expires = until
        if clean_trigger.get("kind") == TRIGGER_INTERVAL \
                and expires is None:
            expires = ts + int(clean_trigger["every"]) * int(
                clean_limits.get("max_runs") or 1) \
                if clean_limits.get("max_runs") else None
    # Authoritative schedule anchor: the durable grid starts at the directive's
    # own creation (or the explicit ``starts_at``), not at the activation or
    # quote instant. The term must therefore cover the last requested grid
    # slot; otherwise a bounded "every P, N times" plan expires before the
    # occurrence the user paid for (live N=2 defect). The grant derives its
    # window from the same floor below, so the two bounds cannot disagree.
    next_due = _initial_next_due(
        clean_trigger, starts_at=starts, now=ts, created_at=ts,
        frozen=source_kind == SOURCE_SHOP_ORDER)
    if clean_trigger.get("kind") in (TRIGGER_INTERVAL, TRIGGER_CALENDAR) \
            and next_due is None:
        # A permanent schedule with no computable occurrence (impossible
        # weekday grid or an anchor beyond ``until``) is refused honestly at
        # creation instead of staying active forever without firing.
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    term_floor = _scheduled_term_floor(
        clean_trigger, clean_limits, first_due=next_due)
    if term_floor is not None and (expires is None
                                   or int(expires) < int(term_floor)):
        expires = int(term_floor)
    # A shop schedule may have one remaining slot exactly at its inclusive
    # deadline. The runner checks the deadline again at every delivery.
    inclusive_end = (source_kind == SOURCE_SHOP_ORDER
                     and clean_trigger.get("kind") in (
                         TRIGGER_INTERVAL, TRIGGER_CALENDAR)
                     and expires is not None and next_due == expires
                     and clean_trigger.get("until") == expires)
    if expires is not None and (expires < ts or (expires == ts and not inclusive_end)):
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    if starts is not None and expires is not None and starts >= expires and not inclusive_end:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    if not _bounded(clean_trigger, clean_limits, expires,
                    indefinite=bool(indefinite)):
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_UNBOUNDED)
    if not _behavior_has_bound(clean_steps, expires):
        # A behavior overlay mutates the chat's live personality; it must have
        # a real end even when the trigger itself is one-shot.
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_UNBOUNDED)
    if not _parameter_has_bound(clean_steps, expires, clean_trigger):
        # A temporary parameter override mutates live configuration; it must
        # carry a finite end or a completion condition.
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_UNBOUNDED)
    if _trigger_condition(clean_trigger) is not None \
            and not _has_parameter_step(clean_steps):
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    targets = targets or {}
    if not isinstance(targets, dict):
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    targets = dict(targets)
    grant, grant_reason, grant_generation = await _grant_problem(
        db, grant_id=grant_id, owner=owner, chat=chat,
        grant_generation=grant_generation, now=ts, steps=clean_steps)
    if grant is None:
        return DirectiveResult(False, reason_code=grant_reason)
    effect_reason = _effect_grant_problem(grant, clean_steps)
    if effect_reason:
        return DirectiveResult(False, reason_code=effect_reason)
    scope_key = _normalize_scope_key(chat)
    try:
        stopped = await _grants.is_stopped(db, scope_key)
    except Exception:
        stopped = True
    if stopped:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_SCOPE_STOPPED)
    steps_json = _json_dump(clean_steps)
    trigger_json = _json_dump(clean_trigger)
    limits_json = _json_dump(clean_limits)
    targets_json = _json_dump(targets)
    ref = _clean(order_id) or _clean(session_id) or _clean(intent_id)
    idem = _clean(idempotency_key, 256) or _idempotency_material(
        owner=owner, chat=chat, source_kind=source_kind, ref=ref,
        revision=revision, steps_json=steps_json,
        trigger_json=trigger_json, limits_json=limits_json,
        targets_json=targets_json, expires_at=expires,
        grant_id=grant.grant_id)
    directive_id = "md1_" + uuid.uuid4().hex
    resolved_obligation = _clean(obligation_id) or (
        _obligations.legacy_obligation_id(
            order_id=_clean(order_id), directive_id=directive_id))
    resolved_terms = int(terms_version or revision)
    resolved_plan = _clean(plan_hash) or idem
    # The grant was issued from the paid term before this typed plan existed;
    # its expiry can therefore precede the directive's own last grid slot by
    # the checkout->plan lag. Keep the authorization valid for exactly the
    # schedule's last occurrence plus the runner's bounded grace.
    authorization_floor = _scheduled_authorization_floor(
        clean_trigger, clean_limits, first_due=next_due)
    if _inclusive_calendar_end(source_kind, clean_trigger, expires):
        # Grant expiry is exclusive, whereas the last calendar second is due.
        authorization_floor = expires + 1

    async def op(conn):
        cursor = await conn.execute(
            "INSERT OR IGNORE INTO %s (directive_id, owner_user_id, chat_id, "
            "scope_key, source_text, source_kind, order_id, session_id, "
            "intent_id, revision, generation, state, reason, trigger_json, "
            "steps_json, limits_json, targets_json, grant_id, "
            "grant_generation, run_count, completed_steps, event_counter, "
            "event_pending, last_event_key, next_due_at, starts_at, "
            "expires_at, indefinite, lease_owner, lease_until, last_error, "
            "created_at, updated_at, idempotency_key) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,"
            "'',NULL,'',?,?,?)" % ACTION_DIRECTIVES_TABLE,
            (directive_id, owner, chat, scope_key,
             str(source_text or "").strip(),
             source_kind, _clean(order_id) or None,
             _clean(session_id) or None, _clean(intent_id) or None,
             revision, 1, STATE_ACTIVE, "", trigger_json, steps_json,
             limits_json, targets_json, _clean(grant.grant_id),
             grant_generation, 0, 0, 0, 0, "", next_due, starts, expires,
             1 if indefinite else 0, ts, ts, idem))
        if int(cursor.rowcount or 0) > 0:
            await _audit(
                conn, directive_id=directive_id, revision=revision,
                action="create", state=STATE_ACTIVE,
                actor_user_id=owner, actor_source=actor_source,
                detail={"steps": len(clean_steps),
                        "trigger": clean_trigger.get("kind"),
                        "bounded": not bool(indefinite)}, ts=ts)
            await _apply_new_row_obligation(
                conn, directive_id, obligation_id=str(resolved_obligation),
                indefinite=bool(indefinite),
                terms_version=int(resolved_terms),
                plan_hash_value=str(resolved_plan))
        return int(cursor.rowcount or 0) > 0

    try:
        created = await _write(db, op, op_name="directive_create")
    except DirectiveStoreUnavailable:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_STORE_UNAVAILABLE)
    directive = await get_directive(db, directive_id)
    if directive is None:
        cursor = None
        conn = _conn_of(db)
        if conn is not None:
            cursor = await conn.execute(
                "SELECT * FROM %s WHERE idempotency_key=?" % (
                    ACTION_DIRECTIVES_TABLE), (idem,))
            directive = _directive_from_row(
                await cursor.fetchone() if cursor is not None else None)
    if directive is None:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_STORE_UNAVAILABLE)
    if (directive.owner_user_id != owner or directive.chat_id != chat
            or directive.revision != revision
            or _json_dump(list(directive.steps)) != steps_json
            or directive.expires_at != expires
            or _json_dump(directive.trigger) != trigger_json
            or _json_dump(_public_limits(directive.limits)) != limits_json
            or _json_dump(directive.targets) != targets_json):
        return DirectiveResult(
            False, directive=directive,
            reason_code=REASON_DIRECTIVE_IDEMPOTENCY_CONFLICT)
    if authorization_floor is not None and grant.expires_at is not None \
            and int(grant.expires_at) < int(authorization_floor):
        # Extend only while the grant is active and unexpired; a revoked,
        # consumed or already expired grant is never resurrected (the guarded
        # update fails and the last run then fails closed as before).
        try:
            if await _grants.extend_grant_expiry(
                    db, grant.grant_id,
                    not_before=int(authorization_floor), now=ts):
                logger.info(
                    "[managed-directives] grant expiry extended to the "
                    "last scheduled run | directive=%s | grant=%s | until=%s",
                    directive_id, grant.grant_id, authorization_floor)
        except Exception:      # noqa: BLE001 — creation still succeeded
            logger.warning(
                "[managed-directives] grant expiry extension failed | "
                "directive=%s | grant=%s", directive_id, grant.grant_id,
                exc_info=True)
    if not created:
        return DirectiveResult(True, directive=directive, created=False)
    _emit("planned", directive)
    return DirectiveResult(True, directive=directive, created=True)


async def create_free_directive(
        db, *, owner_user_id, chat_id, steps, trigger, source_text: str = "",
        source_kind: str = SOURCE_FREE, intent_id=None, limits=None,
        targets=None, starts_at=None, expires_at=None, indefinite: bool = False,
        idempotency_key=None, actor_source: str = "server",
        claim_worker_id: str | None = None,
        claim_lease_seconds: int = _DEFAULT_LEASE_SECONDS,
        now: float | int | None = None) -> DirectiveResult:
    """Create a durable GRANTLESS free task in the same scheduler/store.

    A free task is an ordinary user request (reminder, deferred message,
    addressed delivery, analysis/composite). It never gets a paid/sensitive
    grant: ``grant_id`` stays empty and the runner skips every grant-gated
    branch. Only the validated free-safe step surface can execute, so a plan
    cannot obtain Stars, admin, moderation or external-send authority.

    Deferred survival, per-step leases, event dedup and the multi-part delivery
    cursor are exactly the existing directive mechanism; no second scheduler
    or parallel queue is created. An interval without an explicit user count
    is ``indefinite``: a durable scheduled obligation until cancelled, not a
    busy loop (OWNER-LIMITS-REMOVAL-01).
    """
    owner = _int_or_none(owner_user_id)
    if owner is None:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    chat = _int_or_none(chat_id)
    if chat is None:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_SCOPE_DENIED)
    if str(source_kind or "") != SOURCE_FREE:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_INVALID)
    clean_trigger, trigger_reason = _validate_trigger(trigger)
    if clean_trigger is None:
        return DirectiveResult(False, reason_code=trigger_reason)
    trigger_kind = clean_trigger.get("kind")
    if trigger_kind not in (TRIGGER_AT, TRIGGER_INTERVAL):
        # Free tasks are one-off or a user-requested interval (finite or
        # indefinite); an event/calendar schedule is not part of the free
        # contract.
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_INVALID)
    if indefinite and trigger_kind != TRIGGER_INTERVAL:
        # A one-off occurrence is already finite; an indefinite flag on it
        # would be a contradictory term.
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_INVALID)
    clean_steps, step_reason = _validate_free_steps(
        steps, trigger=clean_trigger)
    if clean_steps is None:
        return DirectiveResult(False, reason_code=step_reason)
    if _trigger_condition(clean_trigger) is not None \
            and not _has_parameter_step(clean_steps):
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    clean_limits, limits_reason = _validate_limits(limits)
    if clean_limits is None:
        return DirectiveResult(False, reason_code=limits_reason)
    if clean_limits.get("max_steps") is not None \
            and len(clean_steps) > int(clean_limits["max_steps"]):
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    ts = _now(now)
    starts = _int_or_none(starts_at)
    if starts_at is not None and starts is None:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    expires = _int_or_none(expires_at)
    if expires_at is not None and expires is None:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    if trigger_kind == TRIGGER_AT:
        due = _int_or_none(clean_trigger.get("at"))
        if due is None:
            return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
        has_parameter = any(
            str(step.get("action") or "") == "parameter"
            for step in clean_steps or ())
        if has_parameter:
            # A temporary parameter override keeps its exact user term; it is
            # not extended by the one-off delivery grace.  A completion
            # condition is itself a valid bound, so expiry may be omitted.
            has_condition = _trigger_condition(clean_trigger) is not None
            if expires is None and not has_condition:
                return DirectiveResult(
                    False, reason_code=REASON_DIRECTIVE_INVALID)
            if expires is not None and expires <= ts:
                return DirectiveResult(
                    False, reason_code=REASON_DIRECTIVE_INVALID)
        else:
            # A one-off free task is bounded by its own occurrence (plus the
            # same bounded grace the runner uses); it is never an eternal row.
            default_expiry = max(ts, int(due)) + AT_TRIGGER_GRACE_SECONDS
            if expires is None or expires < default_expiry:
                expires = default_expiry
        next_due = int(due)
    else:
        # An interval free task reuses the EXISTING durable interval trigger.
        # A finite user count/until is honoured; without one the schedule is
        # indefinite (OWNER-LIMITS-REMOVAL-01): a durable obligation until
        # cancelled, not an invented run count and not a busy loop.
        if bool(indefinite) and (expires_at is not None
                                 or clean_trigger.get("until") is not None):
            # An indefinite obligation has no end; a finite term contradicts it.
            return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
        if not _bounded(clean_trigger, clean_limits, expires,
                        indefinite=bool(indefinite)):
            return DirectiveResult(False,
                                   reason_code=REASON_DIRECTIVE_UNBOUNDED)
        next_due = _initial_next_due(
            clean_trigger, starts_at=starts, now=ts, created_at=ts)
        if next_due is None:
            return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
        if not indefinite:
            if expires is None:
                until = _int_or_none(clean_trigger.get("until"))
                if until is not None:
                    expires = until
                elif clean_limits.get("max_runs"):
                    expires = ts + int(clean_trigger["every"]) * int(
                        clean_limits["max_runs"])
            term_floor = _scheduled_term_floor(
                clean_trigger, clean_limits, first_due=next_due)
            if term_floor is not None and (expires is None
                                           or int(expires) < int(term_floor)):
                expires = int(term_floor)
            if expires is None:
                return DirectiveResult(False,
                                       reason_code=REASON_DIRECTIVE_UNBOUNDED)
    if expires is not None and expires <= ts:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    if starts is not None and expires is not None and starts >= expires:
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    if not _parameter_has_bound(clean_steps, expires, clean_trigger):
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_UNBOUNDED)
    scope_key = _normalize_scope_key(chat)
    try:
        stopped = await _grants.is_stopped(db, scope_key)
    except Exception:
        stopped = True
    if stopped:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_SCOPE_STOPPED)
    targets = targets or {}
    if not isinstance(targets, dict):
        return DirectiveResult(False, reason_code=REASON_DIRECTIVE_INVALID)
    targets = dict(targets)
    steps_json = _json_dump(clean_steps)
    trigger_json = _json_dump(clean_trigger)
    limits_json = _json_dump(clean_limits)
    targets_json = _json_dump(targets)
    ref = _clean(intent_id)
    explicit_idem = _clean(idempotency_key, 256)
    idem = explicit_idem or _idempotency_material(
        owner=owner, chat=chat, source_kind=SOURCE_FREE, ref=ref,
        revision=1, steps_json=steps_json, trigger_json=trigger_json,
        limits_json=limits_json, targets_json=targets_json,
        expires_at=expires)
    directive_id = "md1_" + uuid.uuid4().hex
    # Atomic create+claim for an immediate task: the row is inserted already
    # leased by the in-turn worker, so the background ``claim_due`` cannot
    # steal it between create and execution. If the process dies, the lease
    # expires and the normal scheduler recovery applies.
    claim_owner = (str(claim_worker_id)
                   if claim_worker_id and trigger_kind == TRIGGER_AT
                   and int(next_due) <= ts else "")
    claim_until = (ts + max(1, int(claim_lease_seconds))
                   if claim_owner else None)

    async def op(conn):
        cursor = await conn.execute(
            "INSERT OR IGNORE INTO %s (directive_id, owner_user_id, chat_id, "
            "scope_key, source_text, source_kind, order_id, session_id, "
            "intent_id, revision, generation, state, reason, trigger_json, "
            "steps_json, limits_json, targets_json, grant_id, "
            "grant_generation, run_count, completed_steps, event_counter, "
            "event_pending, last_event_key, next_due_at, starts_at, "
            "expires_at, indefinite, lease_owner, lease_until, last_error, "
            "created_at, updated_at, idempotency_key) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,"
            "?,?,?,'',?,?,?)" % ACTION_DIRECTIVES_TABLE,
            (directive_id, owner, chat, scope_key,
             str(source_text or "").strip(), SOURCE_FREE, None, None,
             _clean(intent_id) or None, 1, 1, STATE_ACTIVE, "",
             trigger_json, steps_json, limits_json, targets_json, "", 0, 0,
             0, 0, 0, "", int(next_due), starts, expires,
             1 if indefinite else 0, claim_owner, claim_until, ts, ts, idem))
        if int(cursor.rowcount or 0) > 0:
            await _audit(
                conn, directive_id=directive_id, revision=1,
                action="create", state=STATE_ACTIVE, actor_user_id=owner,
                actor_source=actor_source,
                detail={"steps": len(clean_steps), "trigger": trigger_kind,
                        "authority": "free",
                        "bounded": not bool(indefinite)}, ts=ts)
            await _apply_new_row_obligation(
                conn, directive_id,
                obligation_id=_obligations.legacy_obligation_id_for_directive(
                    directive_id),
                indefinite=bool(indefinite), terms_version=0,
                plan_hash_value="")
        return int(cursor.rowcount or 0) > 0

    try:
        created = await _write(db, op, op_name="free_directive_create")
    except DirectiveStoreUnavailable:
        return DirectiveResult(
            False, reason_code=REASON_DIRECTIVE_STORE_UNAVAILABLE)
    directive = await get_directive(db, directive_id)
    if directive is None:
        conn = _conn_of(db)
        if conn is not None:
            cursor = await conn.execute(
                "SELECT * FROM %s WHERE idempotency_key=?" % (
                    ACTION_DIRECTIVES_TABLE), (idem,))
            directive = _directive_from_row(await cursor.fetchone())
    if directive is None:
        return DirectiveResult(
            False, reason_code=REASON_DIRECTIVE_STORE_UNAVAILABLE)
    trigger_mismatch = (not explicit_idem and
                        _json_dump(directive.trigger) != trigger_json)
    if directive.source_kind != SOURCE_FREE or directive.grant_id \
            or directive.owner_user_id != owner \
            or directive.chat_id != chat \
            or _json_dump(list(directive.steps)) != steps_json \
            or trigger_mismatch \
            or _json_dump(_public_limits(directive.limits)) != limits_json \
            or _json_dump(directive.targets) != targets_json:
        return DirectiveResult(
            False, directive=directive,
            reason_code=REASON_DIRECTIVE_IDEMPOTENCY_CONFLICT)
    if not created:
        return DirectiveResult(True, directive=directive, created=False)
    _emit("planned", directive)
    return DirectiveResult(True, directive=directive, created=True)


async def update_directive(
        db, directive_id, *, expected_revision: int,
        expected_generation: int | None = None, steps=None, trigger=None,
        limits=None, targets=None, source_text=None, expires_at=_UNSET,
        actor_user_id=None, actor_source: str = "server",
        now: float | int | None = None) -> DirectiveResult:
    """CAS update of a live directive; bumps revision and generation.

    Editing semantics for the run budget (§6.1: editing is part of the term
    and never extends it):

    * the durable completed-run counter is **never** reset by an update;
    * ``limits=None`` (steps/trigger-only edit) keeps the stored limits blob
      and the counter exactly as they are;
    * an explicit ``limits`` change replaces only the public limit keys and
      keeps the counter, so raising ``max_runs`` is an explicit owner decision
      while lowering it spends from what already ran; if the counter has
      already reached the new ``max_runs`` the directive is settled
      ``completed`` in the same update.
    """
    ts = _now(now)

    async def op(conn):
        row = await _load_directive(conn, directive_id)
        if row is None:
            return DirectiveResult(False,
                                   reason_code=REASON_DIRECTIVE_NOT_FOUND)
        if row.state not in (STATE_ACTIVE, STATE_PAUSED):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_STATE_INVALID)
        if int(expected_revision) != int(row.revision):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_CAS_CONFLICT)
        if (expected_generation is not None
                and int(expected_generation) != int(row.generation)):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_CAS_CONFLICT)
        new_trigger = row.trigger if trigger is None else None
        if trigger is not None:
            clean_trigger, reason = _validate_trigger(trigger)
            if clean_trigger is None:
                return DirectiveResult(False, directive=row,
                                       reason_code=reason)
            new_trigger = clean_trigger
        new_steps = row.steps if steps is None else None
        if steps is not None:
            if str(row.source_kind) == SOURCE_FREE and not row.grant_id:
                clean_steps, reason = _validate_free_steps(
                    steps, trigger=new_trigger)
            else:
                clean_steps, reason = _validate_steps(
                    steps, trigger=new_trigger)
            if clean_steps is None:
                return DirectiveResult(False, directive=row,
                                       reason_code=reason)
            new_steps = tuple(clean_steps)
            if not (str(row.source_kind) == SOURCE_FREE and not row.grant_id):
                grant = await _grants.get_grant(db, row.grant_id)
                if grant is None:
                    return DirectiveResult(
                        False, directive=row,
                        reason_code=REASON_DIRECTIVE_GRANT_INVALID)
                effect_reason = _effect_grant_problem(grant, new_steps)
                if effect_reason:
                    return DirectiveResult(False, directive=row,
                                           reason_code=effect_reason)
        # An edit never resets the durable run counters. They are part of the
        # directive's term (how much of ``max_runs`` is already spent), not of
        # its editable public limits: a steps-only edit keeps the raw blob
        # untouched, and an explicit limits change keeps both counters so
        # ``max_runs`` can be lowered but never silently reset/extended.
        runs_completed = _runs_completed(row)
        runs_attempted = _runs_attempted(row)
        if limits is None:
            new_limits = _raw_limits(row)
        else:
            clean_limits, reason = _validate_limits(limits)
            if clean_limits is None:
                return DirectiveResult(False, directive=row,
                                       reason_code=reason)
            new_limits = _limits_with_attempts(clean_limits, runs_attempted)
            new_limits = _limits_with_runs(new_limits, runs_completed)
            if _raw_limits(row).get(_DELIVERY_CONFIRMED_KEY):
                # A delivery that already happened is not erased by an edit.
                new_limits[_DELIVERY_CONFIRMED_KEY] = True
            if _raw_limits(row).get(_OUTCOME_UNKNOWN_KEY):
                # An unknown step already observed must keep its attention
                # signal: an edit cannot make it look delivered.
                new_limits[_OUTCOME_UNKNOWN_KEY] = True
        if new_limits.get("max_steps") is not None:
            if len(new_steps) > int(new_limits["max_steps"]):
                return DirectiveResult(False, directive=row,
                                       reason_code=REASON_DIRECTIVE_INVALID)
        new_targets = row.targets if targets is None else None
        if targets is not None:
            if not isinstance(targets, Mapping):
                return DirectiveResult(False, directive=row,
                                       reason_code=REASON_DIRECTIVE_INVALID)
            new_targets = dict(targets)
        new_source = row.source_text if source_text is None \
            else str(source_text or "").strip()
        new_expires = row.expires_at if expires_at is _UNSET \
            else _int_or_none(expires_at)
        if expires_at is not _UNSET and expires_at is not None \
                and new_expires is None:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_INVALID)
        if bool(row.indefinite) and expires_at is not _UNSET \
                and new_expires is not None:
            # An indefinite obligation has no end; a later finite date is a
            # contradictory term, not an edit.
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_INVALID)
        if new_expires is not None and new_expires <= ts:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_INVALID)
        if not _bounded(new_trigger, new_limits, new_expires,
                        indefinite=bool(row.indefinite)):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_UNBOUNDED)
        if not _behavior_has_bound(new_steps, new_expires):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_UNBOUNDED)
        if not _parameter_has_bound(new_steps, new_expires, new_trigger):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_UNBOUNDED)
        if _trigger_condition(new_trigger) is not None \
                and not _has_parameter_step(new_steps):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_INVALID)
        new_revision = int(row.revision) + 1
        new_generation = int(row.generation) + 1
        # The preserved counters apply to the edited directive too: if the
        # explicit ``max_runs`` is already spent by executed occurrences, the
        # edit settles it as completed instead of leaving it active with an
        # exhausted budget.
        max_runs = _int_or_none(new_limits.get("max_runs"))
        budget_exhausted = (max_runs is not None
                            and runs_attempted >= int(max_runs))
        new_state = STATE_COMPLETED if budget_exhausted else row.state
        next_due = None if budget_exhausted else _initial_next_due(
            new_trigger, starts_at=row.starts_at, now=ts,
            created_at=row.created_at)
        if not budget_exhausted \
                and new_trigger.get("kind") in (TRIGGER_INTERVAL,
                                                TRIGGER_CALENDAR) \
                and next_due is None:
            # The edited schedule has no further occurrence within its own
            # bounds; settle it instead of leaving an active/paused row that
            # can never fire (same honesty as an exhausted run budget).
            new_state = STATE_COMPLETED
        new_terms_version = int(row.terms_version or row.revision) + 1
        new_plan_hash = _idempotency_material(
            owner=row.owner_user_id, chat=row.chat_id,
            source_kind=row.source_kind,
            ref=_clean(row.order_id) or _clean(row.session_id)
            or _clean(row.intent_id), revision=new_revision,
            steps_json=_json_dump(list(new_steps)),
            trigger_json=_json_dump(new_trigger),
            limits_json=_json_dump(new_limits),
            targets_json=_json_dump(new_targets),
            expires_at=new_expires, grant_id=row.grant_id)
        cursor = await conn.execute(
            "UPDATE %s SET revision=?, generation=?, terms_version=?, "
            "plan_hash=?, steps_json=?, trigger_json=?, limits_json=?, "
            "targets_json=?, source_text=?, state=?, expires_at=?, "
            "next_due_at=?, completed_steps=0, event_counter=0, "
            "event_pending=0, last_event_key='', lease_owner='', "
            "lease_until=NULL, updated_at=? "
            "WHERE directive_id=? AND revision=? AND generation=? "
            "AND state IN (?,?)" % ACTION_DIRECTIVES_TABLE,
            (new_revision, new_generation, new_terms_version, new_plan_hash,
             _json_dump(list(new_steps)), _json_dump(new_trigger),
             _json_dump(new_limits), _json_dump(new_targets), new_source,
             new_state, new_expires, next_due, ts, directive_id, row.revision,
             row.generation, STATE_ACTIVE, STATE_PAUSED))
        if int(cursor.rowcount or 0) != 1:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_CAS_CONFLICT)
        # Only a committed replan supersedes the old plan's effects. The new
        # immutable version owns the next effect key, so recovery cannot
        # re-use an applied occurrence of the previous version.
        if row.obligation_id:
            await _effects.reconcile_plan(
                conn, obligation_id=row.obligation_id,
                plan_version=int(row.terms_version or 0) or int(row.revision),
                target_state=_obligations.EFFECT_SUPERSEDED,
                reason=f"replanned:{new_revision}", now=ts)
        await conn.execute(
            "DELETE FROM %s WHERE directive_id=? AND revision<>?" % (
                ACTION_DIRECTIVE_EVENTS_TABLE), (directive_id, new_revision))
        await conn.execute(
            "DELETE FROM %s WHERE directive_id=? AND revision<>?" % (
                ACTION_DIRECTIVE_STEPS_TABLE), (directive_id, new_revision))
        await _audit(
            conn, directive_id=directive_id, revision=new_revision,
            action="update", state=new_state, actor_user_id=actor_user_id,
            actor_source=actor_source,
            detail={"steps": len(new_steps),
                    "trigger": new_trigger.get("kind")}, ts=ts)

        async def _load():
            return await _load_directive(conn, directive_id)
        return _load

    try:
        result_or_loader = await _write(db, op, op_name="directive_update")
    except DirectiveStoreUnavailable:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_STORE_UNAVAILABLE)
    if isinstance(result_or_loader, DirectiveResult):
        return result_or_loader
    directive = await result_or_loader()
    _emit("updated", directive)
    return DirectiveResult(True, directive=directive)


async def set_retry_marker(
        db, directive_id, marker, *, expected_marker: str | None = None,
        now: float | int | None = None) -> bool:
    """Record an in-session recovery marker in the existing ``last_error``.

    A retry marker must not change the directive's creation identity: an
    idempotent ``create_directive`` compares owner/chat/revision/steps/trigger/
    limits/targets/expiry, so a runtime compensation flag stored there would
    make a legitimate retry look like a conflicting create.  ``last_error`` is
    the durable diagnostic slot outside that identity and is preserved by
    ``update_directive``/state transitions.  Only a live row is touched;
    ``expected_marker`` makes a clear conditional so it never erases a
    different concurrent error.
    """
    clean_marker = _clean(marker, 128)
    ts = _now(now)
    sql = ("UPDATE %s SET last_error=?, updated_at=? WHERE directive_id=? "
           "AND state IN (?,?)" % ACTION_DIRECTIVES_TABLE)
    params = [clean_marker, ts, _clean(directive_id),
              STATE_ACTIVE, STATE_PAUSED]
    if expected_marker is not None:
        sql = ("UPDATE %s SET last_error=?, updated_at=? WHERE directive_id=? "
               "AND state IN (?,?) AND last_error=?" % ACTION_DIRECTIVES_TABLE)
        params.append(_clean(expected_marker, 128))

    async def op(conn):
        cursor = await conn.execute(sql, tuple(params))
        return int(cursor.rowcount or 0) == 1

    try:
        return bool(await _write(db, op, op_name="directive_retry_marker"))
    except DirectiveStoreUnavailable:
        return False


async def _transition(
        db, directive_id, *, expected_generation: int | None,
        from_states, to_state: str, reason: str,
        actor_user_id=None, actor_source: str = "server",
        event: str = "", now: float | int | None = None,
        require_scope_clear: bool = False,
        audit_action: str = "",
        detail: Mapping | None = None) -> DirectiveResult:
    ts = _now(now)

    async def op(conn):
        row = await _load_directive(conn, directive_id)
        if row is None:
            return DirectiveResult(False,
                                   reason_code=REASON_DIRECTIVE_NOT_FOUND)
        if row.state == to_state:
            # Idempotent success: the row is already in the requested state and
            # no transition happens here. The typed code lets a caller report
            # "already X" instead of claiming it performed the stop itself.
            return DirectiveResult(
                True, directive=row,
                reason_code=REASON_DIRECTIVE_ALREADY_TARGET)
        if row.state not in from_states:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_STATE_INVALID)
        if (expected_generation is not None
                and int(expected_generation) != int(row.generation)):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_CAS_CONFLICT)
        if require_scope_clear:
            # The grant stop table is read on the same durable state; a
            # concurrent stop/clear is ordered by the single writer.
            stopped = await _grants.is_stopped(db, row.scope_key)
            if stopped:
                return DirectiveResult(
                    False, directive=row,
                    reason_code=REASON_DIRECTIVE_SCOPE_STOPPED)
        next_due = row.next_due_at
        target_state = to_state
        if to_state == STATE_ACTIVE:
            next_due = _initial_next_due(
                row.trigger, starts_at=row.starts_at, now=ts,
                created_at=row.created_at)
            if row.trigger.get("kind") == TRIGGER_EVENT:
                next_due = None
            elif row.trigger.get("kind") in (TRIGGER_INTERVAL,
                                             TRIGGER_CALENDAR) \
                    and next_due is None:
                # No future occurrence remains inside the term: resume is an
                # honest completion, never an active row that can never fire.
                target_state = STATE_COMPLETED
        elif to_state in (STATE_PAUSED, STATE_STOPPED):
            next_due = row.next_due_at
        else:
            next_due = None
        cursor = await conn.execute(
            "UPDATE %s SET state=?, reason=?, generation=generation+1, "
            "next_due_at=?, lease_owner='', lease_until=NULL, "
            "updated_at=? WHERE directive_id=? AND generation=? AND state=?"
            % ACTION_DIRECTIVES_TABLE,
            (target_state, _clean(reason, 128), next_due, ts, directive_id,
             row.generation, row.state))
        if int(cursor.rowcount or 0) != 1:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_CAS_CONFLICT)
        if target_state == STATE_CANCELLED and row.obligation_id:
            # Cancellation is a durable withdrawal of the plan: applied/
            # unknown occurrences are recorded as reverted and a pending
            # marker is superseded, so a retry can never re-apply them.
            await _effects.reconcile_plan(
                conn, obligation_id=row.obligation_id,
                plan_version=int(row.terms_version or 0) or int(row.revision),
                target_state=_obligations.EFFECT_REVERTED,
                reason=f"cancelled:{_clean(reason, 128)}", now=ts)
        if target_state in TERMINAL_STATES or target_state == STATE_STOPPED:
            await _skip_steps_from(
                conn, row, occurrence=row.run_count, start_index=0,
                reason=_clean(reason, 128) or target_state, ts=ts)
        if target_state in TERMINAL_STATES or target_state in (
                STATE_STOPPED, STATE_PAUSED):
            await _drop_pending_events(
                conn, directive_id, revision=row.revision, ts=ts)
            await conn.execute(
                "UPDATE %s SET event_pending=0 WHERE directive_id=?" % (
                    ACTION_DIRECTIVES_TABLE), (directive_id,))
        if target_state in TERMINAL_STATES:
            await conn.execute(
                "DELETE FROM %s WHERE directive_id=?" % (
                    ACTION_DIRECTIVE_EVENTS_TABLE), (directive_id,))
        audit_detail = {"from": row.state}
        if isinstance(detail, Mapping):
            audit_detail.update(dict(detail))
        await _audit(
            conn, directive_id=directive_id, revision=row.revision,
            action=audit_action or target_state, state=target_state,
            reason=reason,
            actor_user_id=actor_user_id, actor_source=actor_source,
            detail=audit_detail, ts=ts)

        async def _load():
            return await _load_directive(conn, directive_id)
        return _load

    try:
        result_or_loader = await _write(db, op, op_name="directive_" + to_state)
    except DirectiveStoreUnavailable:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_STORE_UNAVAILABLE)
    if isinstance(result_or_loader, DirectiveResult):
        return result_or_loader
    directive = await result_or_loader()
    if event:
        _emit(event, directive,
              state=directive.state if directive is not None else to_state,
              reason=reason)
    if directive is not None and to_state in (
            TERMINAL_STATES | {STATE_STOPPED, STATE_PAUSED}):
        await _clear_parameter_effect(db, directive)
    return DirectiveResult(True, directive=directive)


async def pause_directive(db, directive_id, *, expected_generation=None,
                          actor_user_id=None, actor_source="server",
                          reason="paused", now=None) -> DirectiveResult:
    return await _transition(
        db, directive_id, expected_generation=expected_generation,
        from_states=(STATE_ACTIVE,), to_state=STATE_PAUSED, reason=reason,
        actor_user_id=actor_user_id, actor_source=actor_source,
        event="paused", now=now, audit_action="pause")


async def resume_directive(db, directive_id, *, expected_generation=None,
                           actor_user_id=None, actor_source="server",
                           reason="resumed", now=None) -> DirectiveResult:
    return await _transition(
        db, directive_id, expected_generation=expected_generation,
        from_states=(STATE_PAUSED,), to_state=STATE_ACTIVE,
        reason=reason, actor_user_id=actor_user_id,
        actor_source=actor_source, event="resumed", now=now,
        require_scope_clear=True, audit_action="resume")


async def cancel_directive(db, directive_id, *, expected_generation=None,
                           actor_user_id=None, actor_source="server",
                           reason="cancelled", now=None) -> DirectiveResult:
    return await _transition(
        db, directive_id, expected_generation=expected_generation,
        from_states=(STATE_ACTIVE, STATE_PAUSED, STATE_STOPPED),
        to_state=STATE_CANCELLED, reason=reason, actor_user_id=actor_user_id,
        actor_source=actor_source, event="cancelled", now=now,
        audit_action="cancel")


async def expire_directive(db, directive_id, *, expected_generation=None,
                           actor_user_id=None, actor_source="server",
                           reason="expired", now=None) -> DirectiveResult:
    return await _transition(
        db, directive_id, expected_generation=expected_generation,
        from_states=(STATE_ACTIVE, STATE_PAUSED, STATE_STOPPED),
        to_state=STATE_EXPIRED, reason=reason, actor_user_id=actor_user_id,
        actor_source=actor_source, event="expired", now=now,
        audit_action="expire")


async def complete_directive(db, directive_id, *, expected_generation=None,
                             actor_user_id=None, actor_source="server",
                             reason="condition_met", now=None,
                             detail=None) -> DirectiveResult:
    """Complete a live condition-bound directive (holder cleanup included)."""
    return await _transition(
        db, directive_id, expected_generation=expected_generation,
        from_states=(STATE_ACTIVE,), to_state=STATE_COMPLETED,
        reason=reason, actor_user_id=actor_user_id,
        actor_source=actor_source, event="completed", now=now,
        audit_action="complete", detail=detail)


# ── queries ───────────────────────────────────────────────────────────────
async def list_directives(db, *, scope_key=None, owner_user_id=None,
                          states=None, step_action: str | None = None,
                          not_expired_before: int | None = None,
                          limit: int | None = 200
                          ) -> list[ManagedDirective]:
    conn = _conn_of(db)
    if conn is None:
        return []
    clauses: list[str] = []
    params: list[Any] = []
    if scope_key is not None:
        clauses.append("scope_key=?")
        params.append(str(scope_key))
    if owner_user_id is not None:
        clauses.append("owner_user_id=?")
        params.append(int(owner_user_id))
    if states:
        values = tuple(str(state) for state in states)
        clauses.append("state IN (%s)" % ",".join("?" * len(values)))
        params.extend(values)
    if step_action:
        clauses.append("steps_json LIKE ?")
        params.append('%"action":"' + _clean(step_action, 32) + '"%')
    if not_expired_before is not None:
        # Only directives whose term can still matter at that instant; an
        # expired overlay is ignored by readers and needs no cleanup pass.
        clauses.append("(expires_at IS NULL OR expires_at>?)")
        params.append(int(not_expired_before))
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    sql = ("SELECT * FROM %s%s ORDER BY created_at ASC, directive_id ASC"
           % (ACTION_DIRECTIVES_TABLE, where))
    if limit is not None:
        params.append(max(1, int(limit)))
        sql += " LIMIT ?"
    cursor = await conn.execute(sql, tuple(params))
    return [_directive_from_row(row) for row in await cursor.fetchall()
            if _directive_from_row(row) is not None]


async def list_for_chat(db, chat_id, *, states=None,
                        limit: int = 200) -> list[ManagedDirective]:
    conn = _conn_of(db)
    if conn is None:
        return []
    scope_key = _normalize_scope_key(chat_id)
    clauses = ["(scope_key=? OR scope_key=?)"]
    params: list[Any] = [_grants.SCOPE_GLOBAL, scope_key]
    if states:
        values = tuple(str(state) for state in states)
        clauses.append("state IN (%s)" % ",".join("?" * len(values)))
        params.extend(values)
    params.append(max(1, int(limit)))
    cursor = await conn.execute(
        "SELECT * FROM %s WHERE %s ORDER BY created_at ASC, directive_id ASC "
        "LIMIT ?" % (ACTION_DIRECTIVES_TABLE, " AND ".join(clauses)),
        tuple(params))
    return [_directive_from_row(row) for row in await cursor.fetchall()
            if _directive_from_row(row) is not None]


async def active_event_directives(db, chat_id, *, now=None
                                  ) -> list[ManagedDirective]:
    """All active event directives applicable in this chat (no page cap)."""
    conn = _conn_of(db)
    if conn is None:
        return []
    scope_key = _normalize_scope_key(chat_id)
    cursor = await conn.execute(
        "SELECT * FROM %s WHERE state=? AND (scope_key=? OR scope_key=?) "
        "ORDER BY created_at ASC, rowid ASC" % ACTION_DIRECTIVES_TABLE,
        (STATE_ACTIVE, scope_key, _grants.SCOPE_GLOBAL))
    rows = await cursor.fetchall()
    out: list[ManagedDirective] = []
    for row in rows:
        directive = _directive_from_row(row)
        if directive is None:
            continue
        if str(directive.trigger.get("kind") or "") != TRIGGER_EVENT \
                and _trigger_condition(directive.trigger) is None:
            continue
        out.append(directive)
    return out


async def list_by_order(db, order_id, *, limit: int | None = None
                        ) -> list[ManagedDirective]:
    """Directives for one durable order, newest first.

    The order reference is the authoritative link between a shop order and its
    directive: during a cancellation race the worker still holds an order whose
    ``execution_ref`` is not yet bound, and a chat can already contain hundreds
    of older directives.  A bounded oldest-first chat window would therefore
    hide the just-created row.  This lookup is deliberately not scoped to a
    chat/limit window; ``limit`` only exists for explicit bounded callers.
    """
    ref = _clean(order_id)
    if not ref:
        return []
    conn = _conn_of(db)
    if conn is None:
        return []
    sql = ("SELECT * FROM %s WHERE order_id=? "
           "ORDER BY created_at DESC, revision DESC, directive_id DESC"
           % ACTION_DIRECTIVES_TABLE)
    params: list[Any] = [ref]
    if limit is not None:
        sql += " LIMIT ?"
        params.append(max(1, int(limit)))
    cursor = await conn.execute(sql, tuple(params))
    return [_directive_from_row(row) for row in await cursor.fetchall()
            if _directive_from_row(row) is not None]


async def list_by_obligation(db, obligation_id,
                             *, states=None) -> list[ManagedDirective]:
    """All directives sharing one durable obligation id, newest first.

    Renewal/continuation directives and their originating obligation share the
    same external ``obligation_id``; this lookup keeps chain inspection scoped
    to that identity rather than a chat-wide page window.
    """
    ref = _clean(obligation_id)
    if not ref:
        return []
    conn = _conn_of(db)
    if conn is None:
        return []
    sql = ("SELECT * FROM %s WHERE obligation_id=? "
           "ORDER BY created_at DESC, revision DESC, directive_id DESC"
           % ACTION_DIRECTIVES_TABLE)
    params: list[Any] = [ref]
    if states is not None:
        values = tuple(str(state) for state in states)
        if not values:
            return []
        sql = ("SELECT * FROM %s WHERE obligation_id=? AND state IN (%s) "
               "ORDER BY created_at DESC, revision DESC, directive_id DESC"
               % (ACTION_DIRECTIVES_TABLE, ",".join("?" * len(values))))
        params.extend(values)
    cursor = await conn.execute(sql, tuple(params))
    return [_directive_from_row(row) for row in await cursor.fetchall()
            if _directive_from_row(row) is not None]


async def get_step(db, directive_id, *, revision, occurrence,
                   step_index) -> dict | None:
    conn = _conn_of(db)
    if conn is None:
        return None
    cursor = await conn.execute(
        "SELECT * FROM %s WHERE directive_id=? AND revision=? AND "
        "occurrence=? AND step_index=?" % ACTION_DIRECTIVE_STEPS_TABLE,
        (_clean(directive_id), int(revision), int(occurrence),
         int(step_index)))
    row = await cursor.fetchone()
    if row is None:
        return None
    return {
        "directive_id": _row_get(row, "directive_id", 0),
        "revision": _row_get(row, "revision", 1),
        "occurrence": _row_get(row, "occurrence", 2),
        "step_index": _row_get(row, "step_index", 3),
        "action_key": _row_get(row, "action_key", 4),
        "state": _row_get(row, "state", 5),
        "reason": _row_get(row, "reason", 6),
        "result": _json_load(_row_get(row, "result_json", 7), {}),
        "updated_at": _row_get(row, "updated_at", 10),
    }


async def _prior_step_results(db, directive_id, *, revision, occurrence,
                              before_index: int) -> dict[int, dict]:
    """Durable results of earlier completed steps of one occurrence.

    ``$ref`` resolution must survive a restart between steps, so earlier
    results are read from ``action_directive_steps`` instead of kept in
    process memory.
    """
    conn = _conn_of(db)
    if conn is None or int(before_index) <= 0:
        return {}
    try:
        cursor = await conn.execute(
            "SELECT step_index, result_json FROM %s WHERE directive_id=? "
            "AND revision=? AND occurrence=? AND step_index<? AND state=?" % (
                ACTION_DIRECTIVE_STEPS_TABLE),
            (_clean(directive_id), int(revision), int(occurrence),
             int(before_index), STEP_DONE))
        out: dict[int, dict] = {}
        for row in await cursor.fetchall():
            index = _int_or_none(_row_get(row, "step_index", 0))
            result = _json_load(_row_get(row, "result_json", 1), {})
            if index is not None and isinstance(result, Mapping):
                out[int(index)] = dict(result)
        return out
    except Exception:      # noqa: BLE001 — unresolved ref fails honestly
        logger.warning("[managed-directives] prior step results read failed | "
                       "directive=%s", directive_id, exc_info=True)
        return {}


async def behavior_targets(db, directive_id) -> tuple[int, ...]:
    """Participant ids a directive's behavior steps actually targeted.

    Read from durable step results (never from the live overlay), so a
    cancellation/restore can clear the right per-speaker key even after a
    restart and even when the target came from an event ref.
    """
    conn = _conn_of(db)
    if conn is None:
        return ()
    try:
        cursor = await conn.execute(
            "SELECT result_json FROM %s WHERE directive_id=?" % (
                ACTION_DIRECTIVE_STEPS_TABLE), (_clean(directive_id),))
        targets: list[int] = []
        for row in await cursor.fetchall():
            result = _json_load(_row_get(row, "result_json", 0), {})
            if not isinstance(result, Mapping):
                continue
            value = _int_or_none(result.get("target_user_id"))
            if value is not None and value not in targets:
                targets.append(value)
        return tuple(targets)
    except Exception:      # noqa: BLE001 — best-effort restore
        logger.warning("[managed-directives] behavior targets read failed | "
                       "directive=%s", directive_id, exc_info=True)
        return ()


async def _next_pending_event(db, directive_id, *, revision) -> dict | None:
    conn = _conn_of(db)
    if conn is None:
        return None
    try:
        cursor = await conn.execute(
            "SELECT event_key, chat_id, user_id, message_id, content_json, "
            "created_at, rowid "
            "FROM %s WHERE directive_id=? AND revision=? "
            "AND state='pending' "
            "ORDER BY created_at ASC, rowid ASC LIMIT 1" % (
                ACTION_DIRECTIVE_EVENTS_TABLE),
            (_clean(directive_id), int(revision)))
        row = await cursor.fetchone()
    except Exception:
        return None
    if row is None:
        return None
    return {
        "event_key": str(_row_get(row, "event_key", 0) or ""),
        "chat_id": _int_or_none(_row_get(row, "chat_id", 1)),
        "user_id": _int_or_none(_row_get(row, "user_id", 2)),
        "message_id": _int_or_none(_row_get(row, "message_id", 3)),
        "content_json": str(_row_get(row, "content_json", 4) or "{}"),
    }


async def _drop_pending_events(conn, directive_id, *, revision,
                               state: str = "dropped", ts: int) -> None:
    await conn.execute(
        "UPDATE %s SET state=? WHERE directive_id=? AND revision=? "
        "AND state='pending'" % ACTION_DIRECTIVE_EVENTS_TABLE,
        (_clean(state, 32) or "dropped", _clean(directive_id),
         int(revision)))


async def _skip_steps_from(conn, row: ManagedDirective, *, occurrence: int,
                           start_index: int, reason: str, ts: int) -> None:
    """Drop deferred steps truthfully: insert/update durable skipped rows."""
    for index in range(max(0, int(start_index)), len(row.steps)):
        action_key = "md1:%s:%s:%s:%s" % (
            row.directive_id, row.revision, int(occurrence), index)
        await conn.execute(
            "INSERT OR IGNORE INTO %s (directive_id, revision, occurrence, "
            "step_index, action_key, state, reason, result_json, "
            "lease_owner, lease_until, updated_at) "
            "VALUES (?,?,?,?,?,?,?,'{}','',NULL,?)" % (
                ACTION_DIRECTIVE_STEPS_TABLE),
            (row.directive_id, int(row.revision), int(occurrence), index,
             action_key, STEP_SKIPPED, _clean(reason, 128) or "skipped", ts))
        await conn.execute(
            "UPDATE %s SET state=?, reason=?, lease_owner='', "
            "lease_until=NULL, updated_at=? WHERE directive_id=? "
            "AND revision=? AND occurrence=? AND step_index=? "
            "AND state IN (?,?)" % ACTION_DIRECTIVE_STEPS_TABLE,
            (STEP_SKIPPED, _clean(reason, 128) or "skipped", ts,
             row.directive_id, int(row.revision), int(occurrence), index,
             STEP_PENDING, STEP_RUNNING))


# ── scheduling claims ─────────────────────────────────────────────────────
async def claim_due(db, *, now=None, worker_id: str = "scheduler",
                    lease_seconds: int = _DEFAULT_LEASE_SECONDS,
                    limit: int = 1) -> list[dict]:
    """Atomically claim up to ``limit`` due directives for one worker."""
    ts = _now(now)
    lease = max(1, int(lease_seconds))

    async def op(conn):
        cursor = await conn.execute(
            "SELECT directive_id, generation, revision FROM %s "
            "WHERE state=? AND next_due_at IS NOT NULL AND next_due_at<=? "
            "AND (lease_until IS NULL OR lease_until<=?) "
            "ORDER BY next_due_at ASC, directive_id ASC LIMIT ?" % (
                ACTION_DIRECTIVES_TABLE),
            (STATE_ACTIVE, ts, ts, max(1, int(limit))))
        claimed: list[dict] = []
        for row in await cursor.fetchall():
            directive_id = str(_row_get(row, "directive_id", 0))
            generation = int(_row_get(row, "generation", 1) or 0)
            revision = int(_row_get(row, "revision", 2) or 0)
            update = await conn.execute(
                "UPDATE %s SET lease_owner=?, lease_until=?, updated_at=? "
                "WHERE directive_id=? AND generation=? AND state=? "
                "AND next_due_at IS NOT NULL AND next_due_at<=? "
                "AND (lease_until IS NULL OR lease_until<=?)" % (
                    ACTION_DIRECTIVES_TABLE),
                (str(worker_id), ts + lease, ts, directive_id, generation,
                 STATE_ACTIVE, ts, ts))
            if int(update.rowcount or 0) == 1:
                claimed.append({
                    "directive_id": directive_id,
                    "generation": generation,
                    "revision": revision,
                    "lease_until": ts + lease,
                })
        return claimed

    try:
        return await _write(db, op, op_name="directive_claim_due")
    except DirectiveStoreUnavailable:
        return []


async def claim_directive(db, directive_id, *, now=None,
                          worker_id: str = "scheduler",
                          lease_seconds: int = _DEFAULT_LEASE_SECONDS
                          ) -> dict | None:
    """Atomically claim ONE due directive (same lease as ``claim_due``).

    Used by the immediate free-task path so the in-turn executor and the
    background scheduler cannot run the same occurrence twice.
    """
    ts = _now(now)
    lease = max(1, int(lease_seconds))
    directive_id = _clean(directive_id)

    async def op(conn):
        cursor = await conn.execute(
            "SELECT generation, revision FROM %s WHERE directive_id=? "
            "AND state=? AND next_due_at IS NOT NULL AND next_due_at<=? "
            "AND (lease_until IS NULL OR lease_until<=?)" % (
                ACTION_DIRECTIVES_TABLE),
            (directive_id, STATE_ACTIVE, ts, ts))
        row = await cursor.fetchone()
        if row is None:
            return None
        generation = int(_row_get(row, "generation", 0) or 0)
        revision = int(_row_get(row, "revision", 1) or 0)
        update = await conn.execute(
            "UPDATE %s SET lease_owner=?, lease_until=?, updated_at=? "
            "WHERE directive_id=? AND generation=? AND state=? "
            "AND next_due_at IS NOT NULL AND next_due_at<=? "
            "AND (lease_until IS NULL OR lease_until<=?)" % (
                ACTION_DIRECTIVES_TABLE),
            (str(worker_id), ts + lease, ts, directive_id, generation,
             STATE_ACTIVE, ts, ts))
        if int(update.rowcount or 0) != 1:
            return None
        return {"directive_id": directive_id, "generation": generation,
                "revision": revision, "lease_until": ts + lease}

    try:
        return await _write(db, op, op_name="directive_claim_one")
    except DirectiveStoreUnavailable:
        return None


async def _release_lease(db, directive_id, *, worker_id: str,
                         now=None) -> None:
    ts = _now(now)

    async def op(conn):
        await conn.execute(
            "UPDATE %s SET lease_owner='', lease_until=NULL, updated_at=? "
            "WHERE directive_id=? AND lease_owner=?" % (
                ACTION_DIRECTIVES_TABLE), (ts, _clean(directive_id),
                                           str(worker_id)))
    try:
        await _write(db, op, op_name="directive_release")
    except DirectiveStoreUnavailable:
        return


async def _clear_due(db, directive_id, *, worker_id: str, now=None) -> None:
    ts = _now(now)

    async def op(conn):
        await conn.execute(
            "UPDATE %s SET next_due_at=NULL, lease_owner='', "
            "lease_until=NULL, updated_at=? WHERE directive_id=? "
            "AND lease_owner=?" % ACTION_DIRECTIVES_TABLE,
            (ts, _clean(directive_id), str(worker_id)))
    try:
        await _write(db, op, op_name="directive_clear_due")
    except DirectiveStoreUnavailable:
        return


async def _drop_event_row_tx(conn, directive_id, *, revision, event_key,
                             reason: str, ts: int,
                             event_state: str = "dropped") -> int:
    """Mark one event row ``dropped``/``skipped`` inside the caller transaction.

    Returns how many events are still ``pending`` for that revision. The
    caller owns the directive-row update (pending counter, due time), so the
    event state and the schedule it implies commit together.
    """
    await conn.execute(
        "UPDATE %s SET state=? WHERE directive_id=? AND "
        "revision=? AND event_key=?" % ACTION_DIRECTIVE_EVENTS_TABLE,
        (_clean(event_state, 32) or "dropped", _clean(directive_id),
         int(revision), _clean(event_key, 200)))
    cursor = await conn.execute(
        "SELECT COUNT(*) AS c FROM %s WHERE directive_id=? AND "
        "revision=? AND state='pending'" % (
            ACTION_DIRECTIVE_EVENTS_TABLE),
        (_clean(directive_id), int(revision)))
    row = await cursor.fetchone()
    pending = int((row["c"] if hasattr(row, "keys") else row[0])
                  if row is not None else 0)
    await _audit(
        conn, directive_id=_clean(directive_id), revision=int(revision),
        action="event_dropped", state=STATE_ACTIVE, reason=reason,
        detail={"event_key": _clean(event_key, 200)}, ts=ts)
    return pending


async def _drop_event_occurrence(
        db, directive: ManagedDirective, *, event_key, reason: str,
        occurrence: int, step_index: int, now=None,
        event_state: str = "dropped") -> bool:
    """Drop the whole pending occurrence of a global event directive.

    A chat-local stop refuses the triggering occurrence only. In one
    transaction: the event is dropped, every remaining step of that occurrence
    (from ``step_index`` to the last) is settled ``skipped``, and the
    occurrence counter advances, so the next event starts a fresh chain at
    step 0 and no later step of the refused chain can ever execute in another
    chat. The directive stays ``active``; the dropped occurrence executed
    nothing, so it does not consume ``max_runs`` by itself.
    """
    ts = _now(now)
    occurrence = int(occurrence)

    async def op(conn):
        row = await _load_directive(conn, directive.directive_id)
        if row is None or row.state != STATE_ACTIVE \
                or int(row.generation) != int(directive.generation) \
                or int(row.revision) != int(directive.revision) \
                or int(row.run_count) != occurrence:
            raise _OccurrenceCasConflict()
        pending = await _drop_event_row_tx(
            conn, row.directive_id, revision=row.revision,
            event_key=event_key, reason=reason, ts=ts,
            event_state=event_state)
        await _skip_steps_from(
            conn, row, occurrence=occurrence,
            start_index=max(0, int(step_index)), reason=reason, ts=ts)
        cursor = await conn.execute(
            "UPDATE %s SET generation=generation+1, run_count=?, "
            "completed_steps=0, event_pending=?, next_due_at=?, "
            "lease_owner='', lease_until=NULL, updated_at=? "
            "WHERE directive_id=? AND generation=? AND revision=? "
            "AND state=? AND run_count=?" % ACTION_DIRECTIVES_TABLE,
            (occurrence + 1, pending, (ts if pending > 0 else None), ts,
             row.directive_id, int(row.generation), int(row.revision),
             STATE_ACTIVE, occurrence))
        if int(cursor.rowcount or 0) != 1:
            raise _OccurrenceCasConflict()
        await _audit(
            conn, directive_id=row.directive_id, revision=row.revision,
            action="step", step_index=int(step_index), state=STEP_SKIPPED,
            reason=reason, actor_source="scheduler",
            detail={"action_key": "%s:%s:%s" % (
                row.directive_id, occurrence, int(step_index))}, ts=ts)
        await _audit(
            conn, directive_id=row.directive_id, revision=row.revision,
            action=("occurrence_skipped" if event_state == "skipped"
                    else "occurrence_dropped"),
            state=STATE_ACTIVE, reason=reason,
            detail={"event_key": _clean(event_key, 200),
                    "occurrence": occurrence,
                    "from_step": int(step_index),
                    "event_state": _clean(event_state, 32)}, ts=ts)

    try:
        await _write(db, op, op_name="directive_drop_occurrence")
        return True
    except _OccurrenceCasConflict:
        return False
    except DirectiveStoreUnavailable:
        return False


def _free_step_resumable(result) -> bool:
    """True when a reclaimed free step may resume without repeating an effect.

    A confirmed multi-part delivery cursor or a durably generated loop text is
    resumable. An ``in_flight`` send is ambiguous (the effect may already have
    happened) and is never resumed; every other ``executing`` marker is an
    at-most-once decision that must resolve as unknown, not run again.
    """
    if not isinstance(result, Mapping):
        return False
    loop_text = result.get("loop_text")
    if isinstance(loop_text, str) and loop_text.strip():
        return True
    progress = result.get(_DELIVERY_PROGRESS_KEY)
    if not isinstance(progress, Mapping):
        return False
    if progress.get("in_flight") is not None:
        return False
    cursor = _int_or_none(progress.get("cursor"))
    total = _int_or_none(progress.get("total"))
    return (cursor is not None and total is not None
            and 0 <= cursor <= total and total >= 1)


async def claim_step(db, *, directive_id, expected_generation,
                     expected_revision, occurrence, step_index, action_key,
                     worker_id: str, lease_seconds: int = _DEFAULT_LEASE_SECONDS,
                     now=None, free_task: bool = False
                     ) -> tuple[bool, str, dict | None]:
    """Claim one pending step; only one worker can own it at a time.

    The term check is the runner's own ``_run_expired`` rule (DEF-1), so a
    boundary interval occurrence admitted by the runner is also claimable and
    a genuinely missed slot is never claimable through the grace.

    FREE-TASK-EXECUTION-01: a free step that already carries the durable
    ``executing`` marker is at-most-once. If its lease expired and there is no
    resumable delivery/loop checkpoint, a second worker must NOT run it again;
    it gets ``step_outcome_unknown`` and the runner records an honest unknown.
    This is the free equivalent of grant consumption for the paid path.
    """
    ts = _now(now)
    lease = max(1, int(lease_seconds))

    async def op(conn):
        row = await _load_directive(conn, directive_id)
        if row is None:
            return False, REASON_DIRECTIVE_NOT_FOUND, None
        if row.state != STATE_ACTIVE:
            return False, REASON_DIRECTIVE_STATE_INVALID, None
        if (int(row.generation) != int(expected_generation)
                or int(row.revision) != int(expected_revision)):
            return False, REASON_DIRECTIVE_CHANGED, None
        if _run_expired(row, now=ts):
            return False, REASON_DIRECTIVE_STATE_INVALID, None
        cursor = await conn.execute(
            "SELECT state, action_key, lease_until, result_json FROM %s "
            "WHERE directive_id=? AND revision=? AND occurrence=? "
            "AND step_index=?" % ACTION_DIRECTIVE_STEPS_TABLE,
            (directive_id, int(expected_revision), int(occurrence),
             int(step_index)))
        existing = await cursor.fetchone()
        if existing is not None:
            state = str(_row_get(existing, "state", 0) or "")
            if state in STEP_TERMINAL:
                return False, state, None
            existing_key = str(_row_get(existing, "action_key", 1) or "")
            if existing_key and existing_key != action_key:
                return False, REASON_DIRECTIVE_STEP_INVALID, None
            existing_lease = _int_or_none(_row_get(existing, "lease_until", 2))
            if state == STEP_RUNNING and existing_lease is not None \
                    and existing_lease > ts:
                return False, REASON_DIRECTIVE_STEP_BUSY, None
            if state == STEP_RUNNING:
                previous = _json_load(_row_get(existing, "result_json", 3), {})
                if not isinstance(previous, Mapping):
                    previous = {}
                step_def = (row.steps[int(step_index)]
                            if 0 <= int(step_index) < len(row.steps) else {})
                resumable = _delivery_resume_state(step_def, previous) is not None
                if str(step_def.get("action") or "") == "parameter":
                    # Holder apply is idempotent per directive id/revision;
                    # re-running after a crash converges to the same holder.
                    resumable = True
                if free_task and _free_step_resumable(previous):
                    resumable = True
                if previous.get("executing") is True and not resumable:
                    # The previous worker crossed the durable attempt/effect
                    # boundary. Never call the executor again; resolve the
                    # occurrence as an honest unknown.
                    return (False, REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN,
                            None)
            if state == STEP_RUNNING and not _legacy_directive_row(row):
                # Recovery/reconcile: read the durable effect journal in this
                # same claim transaction before any executor sees the step.
                effect_key = _effect_key_for(row, occurrence, step_index)
                try:
                    available = await _effects.journal_available(conn)
                    prior = (await _effects.get_effect(conn, effect_key)
                             if available else None)
                except Exception as exc:
                    raise _effects.EffectJournalError(
                        "effect journal read failed during claim") from exc
                if available:
                    if prior is None:
                        return (False,
                                REASON_DIRECTIVE_EFFECT_JOURNAL_UNAVAILABLE,
                                None)
                    estate = str(prior.get("state") or "")
                    if estate == _obligations.EFFECT_APPLIED:
                        return (False, REASON_DIRECTIVE_STEP_ALREADY_APPLIED,
                                {"effect_state": estate})
                    if estate == _obligations.EFFECT_UNKNOWN:
                        return (False, REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN,
                                {"effect_state": estate})
                    if estate != _obligations.EFFECT_PENDING:
                        return (False, REASON_DIRECTIVE_STEP_INVALID,
                                {"effect_state": estate})
            update = await conn.execute(
                "UPDATE %s SET state=?, reason='', lease_owner=?, "
                "lease_until=?, updated_at=? WHERE directive_id=? AND "
                "revision=? AND occurrence=? AND step_index=? AND state=? "
                "AND (lease_until IS NULL OR lease_until<=?)" % (
                    ACTION_DIRECTIVE_STEPS_TABLE),
                (STEP_RUNNING, str(worker_id), ts + lease, ts, directive_id,
                 int(expected_revision), int(occurrence), int(step_index),
                 state, ts))
            if int(update.rowcount or 0) != 1:
                return False, REASON_DIRECTIVE_STEP_BUSY, None
            await _record_step_pending(
                conn, row, occurrence=int(occurrence),
                step_index=int(step_index), action_key=action_key,
                desired=(row.steps[int(step_index)]
                         if 0 <= int(step_index) < len(row.steps) else None))
            return True, "", {"action_key": action_key}
        cursor = await conn.execute(
            "INSERT OR IGNORE INTO %s (directive_id, revision, occurrence, "
            "step_index, action_key, state, reason, result_json, "
            "lease_owner, lease_until, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)" % ACTION_DIRECTIVE_STEPS_TABLE,
            (directive_id, int(expected_revision), int(occurrence),
             int(step_index), action_key, STEP_RUNNING, "", "{}",
             str(worker_id), ts + lease, ts))
        if int(cursor.rowcount or 0) != 1:
            return False, REASON_DIRECTIVE_STEP_BUSY, None
        await _record_step_pending(
            conn, row, occurrence=int(occurrence), step_index=int(step_index),
            action_key=action_key,
            desired=(row.steps[int(step_index)]
                     if 0 <= int(step_index) < len(row.steps) else None))
        return True, "", {"action_key": action_key}

    try:
        return await _write(db, op, op_name="directive_claim_step")
    except _effects.EffectJournalError:
        return False, REASON_DIRECTIVE_EFFECT_JOURNAL_UNAVAILABLE, None
    except DirectiveStoreUnavailable:
        return False, REASON_DIRECTIVE_STORE_UNAVAILABLE, None


async def renew_step_lease(
        db, *, directive_id, expected_generation, expected_revision,
        occurrence, step_index, worker_id: str, lease_seconds: int,
        now=None, lease_now=None) -> bool:
    """Renew a free step's ownership only while this worker still owns it.

    Both the step row and the directive lease are renewed in one transaction.
    ``False`` means the step was completed/reclaimed/cancelled or the directive
    moved on; the stale executor must stop before its next external effect.
    """
    ts = _now(now)
    lease_ts = _now(lease_now) if lease_now is not None else ts
    lease_until = lease_ts + max(1, int(lease_seconds))

    async def op(conn):
        update = await conn.execute(
            "UPDATE %s SET lease_until=?, updated_at=? WHERE directive_id=? "
            "AND revision=? AND occurrence=? AND step_index=? AND state=? "
            "AND lease_owner=?" % ACTION_DIRECTIVE_STEPS_TABLE,
            (lease_until, ts, _clean(directive_id), int(expected_revision),
             int(occurrence), int(step_index), STEP_RUNNING, str(worker_id)))
        if int(update.rowcount or 0) != 1:
            return False
        await conn.execute(
            "UPDATE %s SET lease_until=?, updated_at=? WHERE directive_id=? "
            "AND generation=? AND revision=? AND state=? AND lease_owner=?" % (
                ACTION_DIRECTIVES_TABLE),
            (lease_until, ts, _clean(directive_id), int(expected_generation),
             int(expected_revision), STATE_ACTIVE, str(worker_id)))
        return True

    try:
        return bool(await _write(db, op, op_name="directive_step_renew"))
    except DirectiveStoreUnavailable:
        return False


async def release_step_lease(
        db, *, directive_id, expected_revision, occurrence, step_index,
        worker_id: str, now=None) -> bool:
    """Release this worker's step/directive lease so a retry can claim it.

    Only the current owner of a running step may release it. This is used when
    the durable attempt marker could not be written (transient store failure):
    the task must stay retryable, not become a false ``completed`` row.
    """
    ts = _now(now)

    async def op(conn):
        update = await conn.execute(
            "UPDATE %s SET lease_owner='', lease_until=NULL, updated_at=? "
            "WHERE directive_id=? AND revision=? AND occurrence=? "
            "AND step_index=? AND state=? AND lease_owner=?" % (
                ACTION_DIRECTIVE_STEPS_TABLE),
            (ts, _clean(directive_id), int(expected_revision),
             int(occurrence), int(step_index), STEP_RUNNING,
             str(worker_id)))
        if int(update.rowcount or 0) != 1:
            return False
        await conn.execute(
            "UPDATE %s SET lease_owner='', lease_until=NULL, updated_at=? "
            "WHERE directive_id=? AND revision=? AND state=? AND lease_owner=?"
            % ACTION_DIRECTIVES_TABLE,
            (ts, _clean(directive_id), int(expected_revision), STATE_ACTIVE,
             str(worker_id)))
        return True

    try:
        return bool(await _write(db, op, op_name="directive_step_release"))
    except DirectiveStoreUnavailable:
        return False


@contextlib.asynccontextmanager
async def step_lease_heartbeat(renew, *, lease_seconds: int):
    """Keep a long free step owned while its executor runs.

    ``renew`` is the same durable ownership check the loop/delivery gates use.
    A generation phase (LLM call) has no per-tool hook, so this heartbeat
    prevents another runner from reclaiming the step before the next tool or
    delivery checkpoint. It stops immediately when ownership is lost.
    """
    interval = max(0.05, float(max(1, int(lease_seconds))) / 3.0)
    stop = asyncio.Event()

    async def _beat():
        while True:
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
                return
            except asyncio.TimeoutError:
                pass
            try:
                if not await renew():
                    return
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning(
                    "[managed-directives] free lease heartbeat failed",
                    exc_info=True)
                return

    task = asyncio.create_task(_beat(), name="free-step-lease")
    try:
        yield
    finally:
        stop.set()
        if not task.done():
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task


async def mark_step_attempt_result(
        db, *, directive_id, expected_revision, occurrence, step_index,
        action_key, worker_id: str, now=None) -> tuple[bool, str]:
    """Durably record the attempt marker; distinguish WHY it failed.

    Returns ``(True, "")`` when this worker owns the running step and the
    marker committed. ``(False, REASON_DIRECTIVE_STORE_UNAVAILABLE)`` is a
    transient storage failure: the caller must NOT complete the step, so the
    directive stays retryable. ``(False, REASON_DIRECTIVE_STEP_BUSY)`` means a
    different owner (or a terminal/cancelled row) won the race: the caller must
    not write anything.
    """
    ts = _now(now)

    async def op(conn):
        cursor = await conn.execute(
            "SELECT result_json FROM %s WHERE directive_id=? AND revision=? "
            "AND occurrence=? AND step_index=? AND state=? AND lease_owner=?"
            % ACTION_DIRECTIVE_STEPS_TABLE,
            (_clean(directive_id), int(expected_revision), int(occurrence),
             int(step_index), STEP_RUNNING, str(worker_id)))
        row = await cursor.fetchone()
        if row is None:
            return False, REASON_DIRECTIVE_STEP_BUSY
        current = _json_load(_row_get(row, "result_json", 0), {})
        if not isinstance(current, Mapping):
            current = {}
        merged = dict(current)
        merged.update({"executing": True, "action_key": action_key,
                       "attempt_at": ts})
        update = await conn.execute(
            "UPDATE %s SET result_json=?, updated_at=? WHERE directive_id=? "
            "AND revision=? AND occurrence=? AND step_index=? AND state=? "
            "AND lease_owner=?" % ACTION_DIRECTIVE_STEPS_TABLE,
            (_json_dump(merged), ts, _clean(directive_id),
             int(expected_revision), int(occurrence), int(step_index),
             STEP_RUNNING, str(worker_id)))
        if int(update.rowcount or 0) != 1:
            return False, REASON_DIRECTIVE_STEP_BUSY
        return True, ""

    try:
        return await _write(db, op, op_name="directive_step_attempt")
    except DirectiveStoreUnavailable:
        return False, REASON_DIRECTIVE_STORE_UNAVAILABLE


async def _mark_step_attempt(
        db, *, directive_id, expected_revision, occurrence, step_index,
        action_key, worker_id: str, now=None) -> bool:
    """Backward-compatible boolean wrapper (paid path ignores the reason)."""
    ok, _reason = await mark_step_attempt_result(
        db, directive_id=directive_id, expected_revision=expected_revision,
        occurrence=occurrence, step_index=step_index,
        action_key=action_key, worker_id=worker_id, now=now)
    return ok


async def _write_step_progress(
        db, *, directive_id, expected_generation, expected_revision,
        occurrence, step_index, worker_id: str, lease_seconds: int,
        payload: Mapping, now=None, lease_now=None) -> bool:
    """Persist a step's progress and renew both leases in one transaction.

    Only the worker that owns the directive and the claimed step may write.
    A cancel/stop/re-claim changes either lease owner or the step state, so the
    write fails and the executor stops before the next external effect. The
    renewed lease also keeps a long, legitimate sequence owned by one runner.
    ``now`` is the run's logical clock; ``lease_now`` is the physical clock used
    for lease expiry (a long sequence must outlive its claim timestamp).
    """
    ts = _now(now)
    lease_ts = _now(lease_now) if lease_now is not None else ts
    lease_until = lease_ts + max(1, int(lease_seconds))
    progress = dict(payload or {})

    async def op(conn):
        # The claimed step row (state + lease owner) is the authoritative
        # ownership guard. The directive lease is renewed opportunistically:
        # ``complete_step`` clears it between steps, so requiring it here would
        # wrongly stop the next step of the same already-claimed chain.
        cursor = await conn.execute(
            "SELECT result_json FROM %s WHERE directive_id=? AND revision=? "
            "AND occurrence=? AND step_index=? AND state=? AND lease_owner=?"
            % ACTION_DIRECTIVE_STEPS_TABLE,
            (_clean(directive_id), int(expected_revision), int(occurrence),
             int(step_index), STEP_RUNNING, str(worker_id)))
        row = await cursor.fetchone()
        if row is None:
            return False
        current = _json_load(_row_get(row, "result_json", 0), {})
        if not isinstance(current, Mapping):
            current = {}
        merged = dict(current)
        merged.update(progress)
        update = await conn.execute(
            "UPDATE %s SET result_json=?, lease_until=?, updated_at=? "
            "WHERE directive_id=? AND revision=? AND occurrence=? "
            "AND step_index=? AND state=? AND lease_owner=?" % (
                ACTION_DIRECTIVE_STEPS_TABLE),
            (_json_dump(merged), lease_until, ts, _clean(directive_id),
             int(expected_revision), int(occurrence), int(step_index),
             STEP_RUNNING, str(worker_id)))
        if int(update.rowcount or 0) != 1:
            return False
        await conn.execute(
            "UPDATE %s SET lease_until=?, updated_at=? WHERE directive_id=? "
            "AND generation=? AND revision=? AND state=? "
            "AND (lease_owner='' OR lease_owner=?)" % (
                ACTION_DIRECTIVES_TABLE),
            (lease_until, ts, _clean(directive_id),
             int(expected_generation), int(expected_revision), STATE_ACTIVE,
             str(worker_id)))
        return True

    try:
        return await _write(db, op, op_name="directive_step_progress")
    except DirectiveStoreUnavailable:
        return False


async def complete_step(
        db, *, directive_id, expected_generation, expected_revision,
        occurrence, step_index, step_state: str, reason: str = "",
        result=None, actor_user_id=None, actor_source: str = "scheduler",
        event_key: str | None = None, now=None,
        expected_worker_id: str | None = None,
        allow_stale_lease: bool = False,
        terminal_failure: bool = False,
        retry_at: int | None = None) -> DirectiveResult:
    """Record one step outcome and advance/settle the directive truthfully.

    ``expected_worker_id`` binds the transition to the current step lease
    owner; a worker that lost ownership cannot overwrite a foreign RUNNING row.
    ``allow_stale_lease`` is the explicit stale-lease recovery path used after
    ``claim_step`` refuses a re-execution: the transition is allowed only while
    the step lease is actually expired, so it can never overwrite a live owner.
    """
    ts = _now(now)
    if step_state not in STEP_TERMINAL:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_STEP_INVALID)

    async def op(conn):
        row = await _load_directive(conn, directive_id)
        if row is None:
            return DirectiveResult(False,
                                   reason_code=REASON_DIRECTIVE_NOT_FOUND)
        cursor = await conn.execute(
            "SELECT state, lease_owner, lease_until FROM %s WHERE "
            "directive_id=? AND revision=? AND occurrence=? AND step_index=?"
            % ACTION_DIRECTIVE_STEPS_TABLE,
            (directive_id, int(expected_revision), int(occurrence),
             int(step_index)))
        current = await cursor.fetchone()
        if current is None:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_STEP_INVALID)
        current_state = str(_row_get(current, "state", 0) or "")
        if current_state in STEP_TERMINAL:
            if current_state == step_state:
                return DirectiveResult(True, directive=row)
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_STEP_INVALID)
        if (int(row.generation) != int(expected_generation)
                or int(row.revision) != int(expected_revision)):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_CHANGED)
        current_owner = str(_row_get(current, "lease_owner", 1) or "")
        current_lease = _int_or_none(_row_get(current, "lease_until", 2))
        if expected_worker_id is not None \
                and current_owner != str(expected_worker_id):
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_STEP_BUSY)
        if allow_stale_lease and current_lease is not None \
                and current_lease > ts:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_STEP_BUSY)
        owner_sql = " AND lease_owner=?" if expected_worker_id is not None else ""
        stale_sql = (" AND (lease_until IS NULL OR lease_until<=?)"
                     if allow_stale_lease else "")
        params = [step_state, _clean(reason, 128), _json_dump(result or {}), ts,
                  directive_id, int(expected_revision), int(occurrence),
                  int(step_index), current_state]
        if expected_worker_id is not None:
            params.append(str(expected_worker_id))
        if allow_stale_lease:
            params.append(ts)
        update = await conn.execute(
            "UPDATE %s SET state=?, reason=?, result_json=?, "
            "lease_owner='', lease_until=NULL, updated_at=? "
            "WHERE directive_id=? AND revision=? AND occurrence=? "
            "AND step_index=? AND state=?" % ACTION_DIRECTIVE_STEPS_TABLE
            + owner_sql + stale_sql,
            tuple(params))
        if int(update.rowcount or 0) != 1:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_STEP_BUSY)
        # Same transaction as the step transition: the external effect's
        # observed state is never written without its step outcome.
        await _settle_step_effect(
            conn, row, occurrence=int(occurrence),
            step_index=int(step_index), step_state=step_state,
            reason=reason, now=ts)
        stop_on_failure = bool(row.limits.get("stop_on_failure", True))
        is_failure = step_state in (STEP_FAILED, STEP_UNKNOWN)
        last_index = len(row.steps) - 1
        new_state = row.state
        new_revision = row.revision
        new_generation = row.generation
        next_due = row.next_due_at
        run_count = row.run_count
        runs_completed = _runs_completed(row)
        new_limits = _raw_limits(row)
        if step_state == STEP_UNKNOWN:
            # The external effect may already have happened (e.g. consumed
            # action with no readable result). Persist that durable fact so
            # settlement can never turn it into an automatic refund.
            new_limits[_OUTCOME_UNKNOWN_KEY] = True
        completed_steps = max(row.completed_steps,
                              int(step_index) + (0 if is_failure else 1))
        last_error = row.last_error
        consecutive_failures = 0
        terminal = bool(terminal_failure)
        if is_failure:
            last_error = _clean(reason, 128) or "step_failed"
            try:
                consecutive_failures = int(
                    new_limits.get(_CONSECUTIVE_FAILURES_KEY, 0) or 0) + 1
            except (TypeError, ValueError):
                consecutive_failures = 1
            new_limits[_CONSECUTIVE_FAILURES_KEY] = consecutive_failures
            if consecutive_failures >= 2:
                # A repeated unresolvable occurrence failure (e.g. a persistent
                # transport/refusal error) must not retry forever or leave a
                # paid obligation silently alive.
                terminal = True
        else:
            # A successful occurrence clears the prior error and the retry
            # streak; the directive must not keep reporting a stale failure.
            new_limits.pop(_CONSECUTIVE_FAILURES_KEY, None)
            last_error = ""
        if is_failure and (stop_on_failure or terminal):
            new_state = STATE_FAILED
            new_generation = row.generation + 1
            next_due = None
            await _skip_steps_from(
                conn, row, occurrence=int(occurrence),
                start_index=int(step_index) + 1, reason=last_error, ts=ts)
            await _drop_pending_events(
                conn, directive_id, revision=row.revision, ts=ts)
        elif int(step_index) >= last_index:
            run_count = row.run_count + 1
            # One occurrence was executed. The attempt always spends the
            # ``max_runs`` budget and advances the schedule, but only a fully
            # ``done`` occurrence is a delivered run: a failed/unknown last
            # step must not inflate the delivered counter (it is the paid
            # shortfall oracle in ``requested_run_shortfall``).
            runs_attempted = _runs_attempted(row) + 1
            new_limits = _limits_with_attempts(new_limits, runs_attempted)
            state_cursor = await conn.execute(
                "SELECT state FROM %s WHERE directive_id=? AND revision=? "
                "AND occurrence=?" % ACTION_DIRECTIVE_STEPS_TABLE,
                (directive_id, int(expected_revision), int(occurrence)))
            occurrence_states = [
                str(_row_get(item, "state", 0) or "")
                for item in await state_cursor.fetchall()]
            all_done = (len(occurrence_states) == len(row.steps)
                        and all(state == STEP_DONE
                                for state in occurrence_states))
            if all_done:
                runs_completed += 1
                new_limits = _limits_with_runs(new_limits, runs_completed)
                # Durable delivery fact: every step of this occurrence
                # actually succeeded. Never derived from run_count alone.
                new_limits[_DELIVERY_CONFIRMED_KEY] = True
            new_state, next_due = _next_due_after_run(
                dataclasses.replace(row, run_count=run_count,
                                    _limits=new_limits),
                now=ts, completed_runs=runs_attempted)
            if all_done and isinstance(result, Mapping) \
                    and bool(result.get("finalize_directive")):
                new_state, next_due = STATE_COMPLETED, None
            if retry_at is not None and not all_done:
                # Transient bot/Telegram availability failure: keep the
                # durable obligation alive and schedule a retry occurrence
                # without consuming/terminating the paid chain.
                new_state, next_due = STATE_ACTIVE, int(retry_at)
                last_error = _clean(reason, 128) or "retry_scheduled"
            new_generation = row.generation + 1
            completed_steps = 0
            if row.trigger.get("kind") == TRIGGER_EVENT:
                if event_key:
                    event_state = (
                        "skipped"
                        if (step_state == STEP_SKIPPED
                            and reason == "source_message_deleted")
                        else "processed")
                    await conn.execute(
                        "UPDATE %s SET state=? WHERE "
                        "directive_id=? AND revision=? AND event_key=?" % (
                            ACTION_DIRECTIVE_EVENTS_TABLE),
                        (event_state, directive_id, int(expected_revision),
                         _clean(event_key, 200)))
                pending_cursor = await conn.execute(
                    "SELECT COUNT(*) AS c FROM %s WHERE directive_id=? "
                    "AND revision=? AND state='pending'" % (
                        ACTION_DIRECTIVE_EVENTS_TABLE),
                    (directive_id, int(expected_revision)))
                pending_row = await pending_cursor.fetchone()
                pending = int((pending_row["c"] if hasattr(
                    pending_row, "keys") else pending_row[0]) or 0) \
                    if pending_row is not None else 0
                if pending > 0 and new_state == STATE_ACTIVE:
                    next_due = ts
                await conn.execute(
                    "UPDATE %s SET event_pending=? WHERE directive_id=?"
                    % ACTION_DIRECTIVES_TABLE, (pending, directive_id))
            if new_state in (STATE_COMPLETED, STATE_FAILED):
                await conn.execute(
                    "DELETE FROM %s WHERE directive_id=? AND occurrence<>?" % (
                        ACTION_DIRECTIVE_STEPS_TABLE),
                    (directive_id, int(occurrence)))
        direct_update = await conn.execute(
            "UPDATE %s SET state=?, generation=?, next_due_at=?, "
            "run_count=?, completed_steps=?, limits_json=?, last_error=?, "
            "lease_owner='', lease_until=NULL, updated_at=? "
            "WHERE directive_id=? AND generation=? AND revision=? "
            "AND state=?" % ACTION_DIRECTIVES_TABLE,
            (new_state, new_generation, next_due, run_count,
             completed_steps, _json_dump(new_limits), last_error, ts,
             directive_id, row.generation,
             row.revision, row.state))
        if int(direct_update.rowcount or 0) != 1:
            # Someone changed the directive while this step was executing.
            # The step outcome remains recorded; the directive transition is
            # left to the winning lifecycle operation.
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_CAS_CONFLICT)
        await _audit(
            conn, directive_id=directive_id, revision=row.revision,
            action="step", step_index=int(step_index), state=step_state,
            reason=reason, actor_user_id=actor_user_id,
            actor_source=actor_source,
            detail={"action_key": "%s:%s:%s" % (
                directive_id, int(occurrence), int(step_index))}, ts=ts)

        async def _load():
            return await _load_directive(conn, directive_id)
        return _load

    try:
        result_or_loader = await _write(db, op, op_name="directive_step")
    except _effects.EffectJournalError:
        # The transaction rolled back: the step transition and its journal
        # settlement are one fact. Never report success without the journal.
        return DirectiveResult(
            False, reason_code=REASON_DIRECTIVE_EFFECT_JOURNAL_UNAVAILABLE)
    except DirectiveStoreUnavailable:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_STORE_UNAVAILABLE)
    if isinstance(result_or_loader, DirectiveResult):
        return result_or_loader
    directive = await result_or_loader()
    _emit("step", directive, step_index=int(step_index),
          state=step_state, reason=reason)
    if directive is not None and (
            directive.state in TERMINAL_STATES
            or directive.state == STATE_STOPPED):
        await _clear_parameter_effect(db, directive)
    return DirectiveResult(True, directive=directive)


async def _stop_running_directive(db, directive, *, reason: str,
                                  actor_user_id=None, now=None
                                  ) -> DirectiveResult:
    ts = _now(now)

    async def op(conn):
        row = await _load_directive(conn, directive.directive_id)
        if row is None:
            return DirectiveResult(False,
                                   reason_code=REASON_DIRECTIVE_NOT_FOUND)
        if row.state != STATE_ACTIVE:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_STATE_INVALID)
        cursor = await conn.execute(
            "UPDATE %s SET state=?, reason=?, generation=generation+1, "
            "next_due_at=NULL, lease_owner='', lease_until=NULL, "
            "updated_at=? WHERE directive_id=? AND generation=? AND state=?"
            % ACTION_DIRECTIVES_TABLE,
            (STATE_STOPPED, _clean(reason, 128), ts, directive.directive_id,
             row.generation, STATE_ACTIVE))
        if int(cursor.rowcount or 0) != 1:
            return DirectiveResult(False, directive=row,
                                   reason_code=REASON_DIRECTIVE_CAS_CONFLICT)
        await _skip_steps_from(
            conn, row, occurrence=row.run_count, start_index=0,
            reason=_clean(reason, 128), ts=ts)
        await _drop_pending_events(
            conn, directive.directive_id, revision=row.revision, ts=ts)
        await _audit(
            conn, directive_id=row.directive_id, revision=row.revision,
            action="stop", state=STATE_STOPPED, reason=reason,
            actor_user_id=actor_user_id, actor_source="scheduler",
            detail={"scope": row.scope_key}, ts=ts)

        async def _load():
            return await _load_directive(conn, row.directive_id)
        return _load

    try:
        result_or_loader = await _write(db, op, op_name="directive_stop")
    except DirectiveStoreUnavailable:
        return DirectiveResult(False,
                               reason_code=REASON_DIRECTIVE_STORE_UNAVAILABLE)
    if isinstance(result_or_loader, DirectiveResult):
        return result_or_loader
    directive_after = await result_or_loader()
    _emit("stopped", directive_after, state=STATE_STOPPED, reason=reason)
    if directive_after is not None:
        await _clear_parameter_effect(db, directive_after)
    return DirectiveResult(True, directive=directive_after)


# ── event path ────────────────────────────────────────────────────────────
def event_matches(trigger: Mapping, event: Mapping, *,
                  now: int | float | None = None) -> bool:
    """Pure structured matcher; no semantic/keyword intent classification.

    A ``trigger.semantic`` meaning condition is *not* decided here: it is
    evaluated by the real model in :func:`semantic_event_matches`, called from
    :func:`notify_event` after the structural fields match. Time windows and
    weekdays are formal calendar conditions (evaluated in the frozen chat
    zone against the event/server instant); ``now`` is the durable notify
    instant, so replay/restart uses the same deterministic boundary.
    """
    if str(trigger.get("kind") or "") != TRIGGER_EVENT:
        return False
    expected = trigger.get("event") or "*"
    kinds = event.get("kinds")
    if not isinstance(kinds, (list, tuple, set, frozenset)):
        kinds = [event.get("kind") or "message"]
    kinds = {str(kind) for kind in kinds}
    if isinstance(expected, (list, tuple, set, frozenset)):
        if not ({str(item) for item in expected} & kinds):
            return False
    elif str(expected) != "*" and str(expected) not in kinds:
        return False
    source = str(trigger.get("source") or "").strip().lower()
    if source:
        event_source = str(event.get("source") or "message").strip().lower()
        if source != event_source:
            return False
    for key in ("user_id", "chat_id", "message_id", "thread_id"):
        if trigger.get(key) is not None:
            if _int_or_none(trigger.get(key)) != _int_or_none(event.get(key)):
                return False
    for key in ("reply_to_bot", "has_media"):
        if trigger.get(key) is not None:
            if bool(trigger.get(key)) != bool(event.get(key)):
                return False
    media_kind = trigger.get("media_kind")
    if media_kind is not None \
            and str(media_kind) != str(event.get("media_kind") or ""):
        return False
    contains = trigger.get("text_contains")
    if contains:
        haystack = str(event.get("text") or "").lower()
        if str(contains).lower() not in haystack:
            return False
    if not _event_time_matches(trigger, event,
                               now=_int_or_none(now)):
        return False
    return True


#: Technical meaning check for ``trigger.semantic``. The model judges the
#: message against the user's own condition; the response is parsed as one
#: boolean. No phrase table, keyword list or scenario routing lives here.
#: Registered as the factory block ``shop.task_event.semantic`` so the
#: instruction is versioned by the existing prompt registry/seal.
_SEMANTIC_EVENT_SYSTEM_PROMPT = (
    "Ты проверяешь, относится ли сообщение участника к условию события. "
    "Условие описывает смысл или тему сообщения, а не дословные слова. "
    "Реши по смыслу: если сообщение соответствует условию, match=true, иначе "
    "match=false. Не объясняй. Верни ровно JSON: {\"match\": true} или "
    "{\"match\": false}."
)


def _event_has_media(event: Mapping) -> bool:
    if not isinstance(event, Mapping):
        return False
    if bool(event.get("has_media")):
        return True
    if _clean(event.get("media_kind"), 32):
        return True
    return isinstance(event.get("media"), Mapping)


def _semantic_event_payload(trigger: Mapping, event: Mapping) -> str:
    """Structured fields for the transient semantic check.

    The matched occurrence's content is persisted on its event row only after
    the match succeeds; unmatched messages are never stored by the event path.
    Media provenance (kind/marker, caption text, public durable media facts)
    lets a semantic content condition judge a captioned/attached message
    without exposing raw file ids. This text-only background check does not
    embed raw pixels; a criterion requiring visual details is judged from the
    available structured facts and caption, never by a hardcoded false gate.
    """
    media_kind = _clean(event.get("media_kind"), 32)
    payload = {
        "condition": str(trigger.get("semantic") or ""),
        "message": str(event.get("text") or ""),
        "kind": str(event.get("kind") or "message"),
    }
    if _event_has_media(event):
        if media_kind:
            payload["media_kind"] = media_kind
        payload["has_media"] = True
        try:
            from services import media_references as _media_refs
            media = _media_refs.event_media_content(
                _int_or_none(event.get("chat_id")), event,
                message_id=_int_or_none(event.get("message_id")))
        except Exception:
            media = None
        if isinstance(media, Mapping):
            payload["media"] = {
                key: media.get(key) for key in
                ("asset_id", "kind", "mime", "filename")
                if media.get(key)
            }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _parse_semantic_match(raw) -> bool:
    """Accept exactly the documented boolean answer (JSON object or bare bool)."""
    text = str(raw or "").strip()
    if not text:
        return False
    lowered = text.lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return False
    if isinstance(data, bool):
        return data
    if isinstance(data, Mapping):
        value = data.get("match")
        if isinstance(value, bool):
            return value
        if isinstance(value, str) \
                and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
    return False


async def semantic_event_matches(llm, trigger: Mapping, event: Mapping) -> bool:
    """Semantic meaning check for one user-defined event condition.

    ``event_matches`` stays a pure structured matcher; this helper is the only
    place that asks the real model to judge *meaning*. Any transport or parse
    problem returns ``False``: an unverified message never fires an external
    effect, and the event is not silently downgraded to a substring match.
    """
    criterion = str(trigger.get("semantic") or "").strip()
    text = str(event.get("text") or "").strip()
    # A captionless media occurrence still carries structured media facts
    # (kind/mime/durable reference). Delegate the meaning decision to the
    # real model instead of dropping it before the call; a truly empty
    # message without media still cannot match anything.
    if not criterion or llm is None or (not text and not _event_has_media(event)):
        return False
    messages = [
        {"role": "system", "content": _SEMANTIC_EVENT_SYSTEM_PROMPT},
        {"role": "user", "content": _semantic_event_payload(trigger, event)},
    ]
    try:
        # Transport timeout/retry/backoff belong to the existing LLM client
        # policy (``generate_background``); this caller introduces no local
        # deadline of its own.
        raw = await llm.generate_background(
            messages, purpose="directive_event_semantic")
    except Exception:      # noqa: BLE001 — unverified event never fires
        logger.warning("[managed-directives] semantic event check failed; "
                       "event ignored", exc_info=True)
        return False
    return _parse_semantic_match(raw)


async def _event_row_exists(db, directive, *, event_key: str) -> bool:
    """Cheap pre-check so a duplicate update cannot re-run the model check."""
    conn = _conn_of(db)
    if conn is None:
        return False
    try:
        cursor = await conn.execute(
            "SELECT 1 FROM %s WHERE directive_id=? AND revision=? "
            "AND event_key=? LIMIT 1" % ACTION_DIRECTIVE_EVENTS_TABLE,
            (_clean(directive.directive_id), int(directive.revision),
             _clean(event_key, 200)))
        return await cursor.fetchone() is not None
    except Exception:      # noqa: BLE001 — the transactional insert still dedups
        logger.warning("[managed-directives] event dedup pre-check failed | "
                       "directive=%s", directive.directive_id, exc_info=True)
        return False


async def notify_event(db, event: Mapping, *, now=None,
                       semantic_llm=None,
                       bot_user_id: int | None = None) -> EventNotifyResult:
    """Offer one structured event to active event directives.

    Returns the exact directive ids that were newly scheduled. Duplicate
    source event keys are ignored transactionally per directive revision.
    Each newly inserted occurrence row stores the matched event's actual
    content/provenance (text, kind, media_kind, has_media, reply_to_bot and
    durable media reference/attachment facts) so the authorized executor can
    use it after persistence/restart.

    ``semantic_llm`` is the project LLM client. It is required only for
    directives whose trigger carries a ``semantic`` meaning condition; those
    are matched by :func:`semantic_event_matches`, not by substring search.
    Bot-authored events (self-trigger) are ignored before any match.
    """
    if not isinstance(event, Mapping):
        return EventNotifyResult()
    chat_id = _int_or_none(event.get("chat_id"))
    if chat_id is None:
        return EventNotifyResult()
    # Self-trigger protection: the bot's own outbound message/initiative must
    # never satisfy a participant-event obligation without a human action.
    event_user = _int_or_none(event.get("user_id"))
    bot_id = _int_or_none(bot_user_id)
    if any(bool(event.get(flag)) for flag in (
            "is_bot", "from_bot", "author_is_bot", "sender_is_bot")) \
            or (bot_id is not None and event_user == bot_id):
        directives = await active_event_directives(db, chat_id)
        return EventNotifyResult(
            ignored=tuple(d.directive_id for d in directives))
    event_key = _clean(event.get("event_key"), 200)
    if not event_key:
        message_id = _int_or_none(event.get("message_id"))
        kind = _clean(event.get("kind") or "message", 32)
        event_key = "msg:%s:%s:%s" % (chat_id, message_id, kind)
    ts = _now(now)
    content_json = _event_content_json(event)
    directives = await active_event_directives(db, chat_id)
    scheduled: list[str] = []
    duplicates: list[str] = []
    ignored: list[str] = []
    conflicts: list[str] = []
    completed: list[str] = []
    event_time = _int_or_none(event.get("event_at")) \
        or _int_or_none(event.get("timestamp")) \
        or _int_or_none(event.get("created_at")) \
        or ts
    event_message_id = _int_or_none(event.get("message_id"))
    for directive in directives:
        trigger = directive.trigger
        condition = _trigger_condition(trigger)
        match_spec = condition if condition is not None else trigger
        boundary = (_int_or_none(directive.starts_at)
                    if directive.starts_at is not None
                    else _int_or_none(directive.created_at))
        if boundary is not None and int(event_time) < int(boundary):
            ignored.append(directive.directive_id)
            continue
        expires = _int_or_none(directive.expires_at)
        if expires is not None and int(event_time) > int(expires):
            ignored.append(directive.directive_id)
            continue
        if not event_matches(match_spec, event, now=int(event_time)):
            ignored.append(directive.directive_id)
            continue
        if condition is not None:
            # A condition-bound directive can only complete after it has been
            # activated/applied; a future-scheduled or not-yet-applied row
            # ignores events that arrive early.
            start_at = _int_or_none(trigger.get("at"))
            if (start_at is not None and int(ts) < int(start_at)) \
                    or int(directive.run_count or 0) < 1:
                ignored.append(directive.directive_id)
                continue
        semantic = str(match_spec.get("semantic") or "").strip()
        if semantic and semantic_llm is None:
            # A meaning condition cannot be verified without the model. Do not
            # silently fall back to a literal match: skip and record the gap.
            logger.warning("[managed-directives] semantic event has no LLM "
                           "matcher; event ignored | directive=%s",
                           directive.directive_id)
            ignored.append(directive.directive_id)
            continue
        group_id = _clean(event.get("media_group_id"), 64)
        stored_event_key = event_key
        if condition is None and group_id:
            stored_event_key = "album:%s:%s:%s" % (
                chat_id, _int_or_none(event.get("user_id")) or 0, group_id)
        if condition is None and await _event_row_exists(
                db, directive, event_key=stored_event_key):
            duplicates.append(directive.directive_id)
            continue
        if semantic and not await semantic_event_matches(
                semantic_llm, match_spec, event):
            ignored.append(directive.directive_id)
            continue
        if condition is not None:
            outcome = await complete_directive(
                db, directive.directive_id,
                expected_generation=directive.generation,
                actor_source="event", reason="condition_met", now=ts,
                detail={
                    "event_key": event_key,
                    "message_id": _int_or_none(event.get("message_id")),
                    "condition": str(condition.get("semantic") or ""),
                })
            if outcome.ok:
                completed.append(directive.directive_id)
            elif outcome.reason_code in (
                    REASON_DIRECTIVE_ALREADY_TARGET,
                    REASON_DIRECTIVE_STATE_INVALID):
                duplicates.append(directive.directive_id)
            else:
                conflicts.append(directive.directive_id)
            continue
        every_n = _int_or_none(trigger.get("every_n")) or 1

        async def op(conn):
            inserted = await conn.execute(
                "INSERT OR IGNORE INTO %s (directive_id, revision, "
                "event_key, chat_id, user_id, message_id, content_json, "
                "state, created_at) VALUES (?,?,?,?,?,?,?,?,?)" % (
                    ACTION_DIRECTIVE_EVENTS_TABLE),
                (directive.directive_id, int(directive.revision),
                 stored_event_key, chat_id, _int_or_none(event.get("user_id")),
                 _int_or_none(event.get("message_id")), content_json,
                 "pending", ts))
            if int(inserted.rowcount or 0) != 1:
                # The row already exists for this revision: nothing changed.
                return _EVENT_DUPLICATE
            cursor = await conn.execute(
                "UPDATE %s SET event_counter=event_counter+1, "
                "last_event_key=?, updated_at=? "
                "WHERE directive_id=? AND revision=? AND generation=? "
                "AND state=?" % ACTION_DIRECTIVES_TABLE,
                (stored_event_key, ts, directive.directive_id,
                 int(directive.revision), int(directive.generation),
                 STATE_ACTIVE))
            if int(cursor.rowcount or 0) != 1:
                # Revision/generation/state changed after the listing. The
                # insert must not survive alone: fail the transaction so the
                # counter, pending marker and event row commit together or
                # not at all.
                raise _EventCasConflict()
            counter_cursor = await conn.execute(
                "SELECT event_counter FROM %s WHERE directive_id=?" % (
                    ACTION_DIRECTIVES_TABLE), (directive.directive_id,))
            counter_row = await counter_cursor.fetchone()
            counter = int(_row_get(counter_row, "event_counter", 0) or 0)
            should_schedule = (counter % every_n) == 0
            deleted_source = bool(
                should_schedule and event_message_id is not None
                and await _message_deletion_required(
                    conn, chat_id, event_message_id))
            if deleted_source:
                # The independent deletion rule/path already owns this source
                # message: keep the event counter progressing, record an
                # explicit visible skip, and never create a pending send.
                await conn.execute(
                    "UPDATE %s SET state='skipped' WHERE directive_id=? "
                    "AND revision=? AND event_key=?" % (
                        ACTION_DIRECTIVE_EVENTS_TABLE),
                    (directive.directive_id, int(directive.revision),
                     stored_event_key))
                await _audit(
                    conn, directive_id=directive.directive_id,
                    revision=directive.revision, action="event_skipped",
                    state=STATE_ACTIVE, reason="source_message_deleted",
                    detail={"event_key": stored_event_key,
                            "scheduled": False,
                            "deleted_source": True,
                            "message_id": event_message_id}, ts=ts)
                return _EVENT_SKIPPED
            if should_schedule:
                await conn.execute(
                    "UPDATE %s SET event_pending=event_pending+1, "
                    "next_due_at=CASE WHEN next_due_at IS NULL "
                    "OR next_due_at>? THEN ? ELSE next_due_at END "
                    "WHERE directive_id=? AND revision=? AND state=?" % (
                        ACTION_DIRECTIVES_TABLE),
                    (ts, ts, directive.directive_id,
                     int(directive.revision), STATE_ACTIVE))
            else:
                await conn.execute(
                    "UPDATE %s SET state='ignored' WHERE directive_id=? "
                    "AND revision=? AND event_key=?" % (
                        ACTION_DIRECTIVE_EVENTS_TABLE),
                    (directive.directive_id, int(directive.revision),
                     stored_event_key))
            await _audit(
                conn, directive_id=directive.directive_id,
                revision=directive.revision, action="event",
                state=STATE_ACTIVE, reason="",
                detail={"event_key": stored_event_key,
                        "scheduled": bool(should_schedule)}, ts=ts)
            return should_schedule

        try:
            result = await _write(db, op, op_name="directive_event")
        except _EventCasConflict:
            # The listing snapshot lost the CAS; log the directive's real
            # durable state (or that it is gone), never the stale 'active'.
            # A failed store read is not proof of deletion, so it is logged
            # as 'unknown' rather than misreported as 'deleted'.
            store_error = False
            try:
                current = await get_directive(db, directive.directive_id)
            except Exception:
                current = None
                store_error = True
            if store_error:
                conflict_state = "unknown"
            elif current is None:
                conflict_state = "deleted"
            else:
                conflict_state = current.state
            _emit("event_conflict", current or directive,
                  state=conflict_state,
                  reason=REASON_DIRECTIVE_CAS_CONFLICT)
            conflicts.append(directive.directive_id)
            continue
        except DirectiveStoreUnavailable:
            ignored.append(directive.directive_id)
            continue
        if result is _EVENT_DUPLICATE:
            duplicates.append(directive.directive_id)
        elif result is _EVENT_SKIPPED:
            ignored.append(directive.directive_id)
        elif result:
            scheduled.append(directive.directive_id)
        else:
            ignored.append(directive.directive_id)
    return EventNotifyResult(tuple(scheduled), tuple(duplicates),
                             tuple(ignored), tuple(conflicts),
                             tuple(completed))


# ── executor ──────────────────────────────────────────────────────────────
Executor = Callable[[dict, DirectiveStepContext], Awaitable[dict]]
#: Optional durable-outcome observer. It runs after a claimed directive has
#: been executed/settled, so a product that materialized a directive (for
#: example a purchased task) can confirm delivery or a truthful failure from
#: the directive's real state instead of treating plan creation as delivery.
Settlement = Callable[[ManagedDirective], Awaitable[None]]
_DEFAULT_SETTLEMENT: Settlement | None = None


def set_settlement_handler(handler: Settlement | None) -> None:
    """Install the process-wide directive outcome observer (or clear it)."""
    global _DEFAULT_SETTLEMENT
    _DEFAULT_SETTLEMENT = handler


def settlement_handler() -> Settlement | None:
    return _DEFAULT_SETTLEMENT


async def _default_executor(step, ctx) -> dict:
    if str(step.get("action") or "tool") == "noop":
        return {"ok": True, "result": {"noop": True, "ok": True}}
    return {"ok": False, "reason": REASON_DIRECTIVE_EXECUTOR_UNAVAILABLE}


class _RefError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class _LoopBlocked(BaseException):
    """Aborts the tool loop when a durable guard refuses the next dispatch.

    Deliberately a ``BaseException``: ``tool_loop`` catches ``Exception`` for
    a tool failure and would otherwise keep the loop running after an
    emergency stop. No other code catches bare ``BaseException`` here.
    """

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _message_id_of(sent) -> int | None:
    """Real Telegram message id from a sender receipt (truthiness-compatible)."""
    if sent is None or sent is False:
        return None
    if isinstance(sent, bool):
        return None
    if isinstance(sent, int):
        return sent
    for attr in ("message_id", "messageId"):
        value = getattr(sent, attr, None)
        if isinstance(value, int):
            return value
    if isinstance(sent, Mapping):
        value = sent.get("message_id")
        if isinstance(value, int):
            return value
    return None


def _resolve_ref_source(source: str, ctx) -> object:
    prefix, _, rest = source.partition(".")
    if prefix == "event":
        event = ctx.event or {}
        if rest not in event:
            raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
        value = event.get(rest)
        if value is None:
            raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
        if rest in ("media_asset_id", "media_kind"):
            text = str(value or "").strip()
            if not text:
                raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
            return text
        number = _int_or_none(value)
        if number is None:
            raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
        if rest == "chat_id" and ctx.chat_id is not None \
                and int(number) != int(ctx.chat_id):
            raise _RefError(REASON_DIRECTIVE_REF_CHAT_MISMATCH)
        return number
    if prefix == "directive":
        if rest == "id":
            return ctx.directive_id
        if rest == "chat_id":
            if ctx.directive_chat_id is None:
                raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
            if ctx.chat_id is not None \
                    and int(ctx.directive_chat_id) != int(ctx.chat_id):
                raise _RefError(REASON_DIRECTIVE_REF_CHAT_MISMATCH)
            return int(ctx.directive_chat_id)
        if rest == "order_id":
            if not ctx.order_id:
                raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
            return str(ctx.order_id)
        if rest == "expires_at":
            if ctx.expires_at is None:
                raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
            return int(ctx.expires_at)
        raise _RefError(REASON_DIRECTIVE_REF_INVALID)
    if prefix == "targets":
        value = (ctx.targets or {}).get(rest)
        number = _int_or_none(value)
        if number is None:
            raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
        return number
    if prefix == "clock":
        # Authoritative server time in the chat's resolved zone. This value is
        # produced only here, from the claimed run's server instant — never
        # from model or web-search output — so a plan can neither pick a
        # timezone nor report a stale/cached "current time".
        if rest not in _REF_CLOCK_FIELDS:
            raise _RefError(REASON_DIRECTIVE_REF_INVALID)
        moment = int(ctx.now or time.time())
        iana = "UTC"
        if rest == "local":
            chat_id = (ctx.directive_chat_id
                       if ctx.directive_chat_id is not None else ctx.chat_id)
            try:
                from services import chat_clock
                resolved, _source, _cv = chat_clock.resolve_chat_timezone_sync(
                    chat_id)
                if resolved:
                    iana = str(resolved)
            except Exception:      # noqa: BLE001 — honest UTC degradation
                iana = "UTC"
        try:
            zone = zoneinfo.ZoneInfo(iana)
        except Exception:      # noqa: BLE001 — tzdata missing → UTC
            zone = timezone.utc
            iana = "UTC"
        local = datetime.fromtimestamp(moment, tz=zone)
        offset = local.utcoffset() or timedelta(0)
        total = int(offset.total_seconds())
        sign = "+" if total >= 0 else "-"
        total = abs(total)
        return "%s (%s, UTC%s%02d:%02d)" % (
            local.strftime("%d.%m.%Y %H:%M"), iana, sign,
            total // 3600, (total % 3600) // 60)
    if prefix == "steps":
        index_text, _, field = rest.partition(".")
        index = _int_or_none(index_text)
        record = (ctx.step_results or {}).get(index)
        if not isinstance(record, Mapping) or field not in record:
            raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
        value = record.get(field)
        if value is None:
            raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
        if field in ("ok",):
            return bool(value)
        if field == "message_id":
            number = _int_or_none(value)
            if number is None:
                raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
            return number
        if field == "ok":
            return bool(value)
        if field in ("artifact", "artifact_id", "media_asset_id"):
            text = str(value or "").strip()
            if not text:
                raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
            return text
        if field in ("tool", "text", "output", "media_kind", "ref",
                     "capability", "outcome", "reason"):
            text = str(value or "")
            if not text.strip():
                raise _RefError(REASON_DIRECTIVE_REF_UNAVAILABLE)
            return text
        return value
    raise _RefError(REASON_DIRECTIVE_REF_INVALID)


def resolve_step_value(value, ctx):
    """Resolve typed ``$ref`` values (whole value only, recursively)."""
    source = _ref_source(value)
    if source == "<invalid>":
        raise _RefError(REASON_DIRECTIVE_REF_INVALID)
    if source is not None:
        return _resolve_ref_source(source, ctx)
    if isinstance(value, Mapping):
        return {key: resolve_step_value(item, ctx)
                for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_step_value(item, ctx) for item in value]
    if isinstance(value, tuple):
        return [resolve_step_value(item, ctx) for item in value]
    return value


def _resolved_str(value, ctx) -> str:
    resolved = resolve_step_value(value, ctx)
    if not isinstance(resolved, str) or not resolved.strip():
        raise _RefError(REASON_DIRECTIVE_REF_INVALID)
    return resolved


def _resolved_int(value, ctx) -> int | None:
    if value is None:
        return None
    resolved = resolve_step_value(value, ctx)
    number = _int_or_none(resolved)
    if number is None:
        raise _RefError(REASON_DIRECTIVE_REF_INVALID)
    return number


class _GatedLoopRouter:
    """Proxy over the existing ToolRouter for one ``loop`` step.

    Every dispatch re-checks the durable guards the runner already uses
    (scope stop, managed-action gate, grant generation) plus the directive
    expiry. ``assert_live`` applies the same checks to the loop's final
    delivery, which is an external effect too. It never authorizes anything
    by itself.
    """

    def __init__(self, inner, *, db, action_ref: str, scope_key: str,
                 grant_id: str, grant_generation: int,
                 expires_at: int | None, directive_id: str = "",
                 directive_generation: int = 0, directive_revision: int = 0,
                 declared_tools=frozenset(), now_fn=None,
                 expires_grace_seconds: int = 0, free_task: bool = False,
                 step_lease_guard=None, deadline_clock=None,
                 source_chat_id=None, source_message_id=None):
        self._inner = inner
        self._deadline_clock = deadline_clock or time.time
        self._free_task = bool(free_task)
        self._step_lease_guard = step_lease_guard
        self._db = db
        self._action_ref = action_ref
        self._scope_key = scope_key
        self._grant_id = grant_id
        self._grant_generation = int(grant_generation or 0)
        self._expires_at = expires_at
        self._expires_grace = max(0, int(expires_grace_seconds or 0))
        self._directive_id = directive_id
        self._directive_generation = int(directive_generation or 0)
        self._directive_revision = int(directive_revision or 0)
        self._declared_tools = frozenset(
            str(name) for name in (declared_tools or ()))
        self._now = now_fn or time.time
        self._source_chat_id = _int_or_none(source_chat_id)
        self._source_message_id = _int_or_none(source_message_id)

    def _expired(self, expires_at) -> bool:
        if expires_at is None:
            return False
        return self._now() >= int(expires_at) + self._expires_grace

    async def _check_live(self) -> None:
        """Raise ``_LoopBlocked`` unless the directive/grant is still live."""
        if self._expired(self._expires_at):
            raise _LoopBlocked("expired")
        if self._db is None:
            raise _LoopBlocked(REASON_LOOP_GATE_UNAVAILABLE)
        try:
            current = await get_directive(self._db, self._directive_id)
        except Exception:
            raise _LoopBlocked(REASON_LOOP_GATE_UNAVAILABLE)
        if current is None or current.state != STATE_ACTIVE \
                or int(current.generation) != self._directive_generation \
                or int(current.revision) != self._directive_revision:
            # Cancel/pause/edit/stop committed while the loop was running.
            raise _LoopBlocked("directive_changed")
        if (self._expired(current.expires_at)
                or _past_shop_deadline(current, self._deadline_clock())):
            raise _LoopBlocked("expired")
        try:
            if await _grants.is_stopped(self._db, self._scope_key):
                raise _LoopBlocked("emergency_stop")
        except _LoopBlocked:
            raise
        except Exception:
            raise _LoopBlocked(REASON_LOOP_GATE_UNAVAILABLE)
        if self._step_lease_guard is not None:
            try:
                owned = await self._step_lease_guard()
            except _LoopBlocked:
                raise
            except Exception:
                raise _LoopBlocked(REASON_LOOP_GATE_UNAVAILABLE)
            if not owned:
                raise _LoopBlocked("step_lease_lost")
        if (self._source_chat_id is not None
                and self._source_message_id is not None):
            try:
                conn = _conn_of(self._db)
                if conn is not None and await _message_deletion_required(
                        conn, self._source_chat_id,
                        self._source_message_id):
                    raise _LoopBlocked("source_message_deleted")
            except _LoopBlocked:
                raise
            except Exception:
                raise _LoopBlocked(REASON_LOOP_GATE_UNAVAILABLE)
        if self._free_task:
            # A grantless free task has no managed-action/grant authority to
            # re-check. Directive liveness, expiry and the emergency stop above
            # are the authoritative guards; the declared tool surface is
            # already limited to free-safe tools at creation.
            return
        try:
            gate_ok, reason = await _grants.managed_action_gate(
                self._db, self._action_ref, scope_key=self._scope_key)
        except _LoopBlocked:
            raise
        except Exception:
            raise _LoopBlocked(REASON_LOOP_GATE_UNAVAILABLE)
        if not gate_ok:
            raise _LoopBlocked(str(reason or "emergency_stop"))
        try:
            grant_ok, reason = await _grants.check_generation(
                self._db, self._grant_id, self._grant_generation,
                now=self._now())
        except Exception:
            raise _LoopBlocked(REASON_LOOP_GATE_UNAVAILABLE)
        if not grant_ok:
            raise _LoopBlocked(str(reason or "grant_unavailable"))

    async def assert_live(self) -> None:
        """Pre-delivery gate for the loop's own final message.

        The last LLM generation can outlive a cancel/stop; the final send is a
        real external effect and must use the same durable checks as an inner
        dispatch, not just the ones made before the generation started.
        """
        await self._check_live()

    async def dispatch(self, name, arguments, ctx):
        if str(name) not in self._declared_tools:
            # The plan chose the tool surface; an injected/hallucinated call
            # must not expand it. This is not an artificial step limit.
            raise _LoopBlocked(REASON_LOOP_TOOL_FORBIDDEN)
        await self._check_live()
        return await self._inner.dispatch(name, arguments, ctx)


def _step_live_gate(ctx, *, db, now_fn):
    """Durable per-send gate for any delivery step, or ``None`` without a store.

    A multi-message batch is several external effects; a cancel/stop/revoke
    committed between them must stop the remaining messages. This reuses the
    exact checks the loop already applies before each send (directive state,
    expiry, emergency stop, managed-action gate, grant generation). ``inner``
    is unused because only ``assert_live`` is called.
    """
    if db is None:
        return None
    # Use the claimed run's server instant when the runner provided it: every
    # check of one occurrence then shares one clock (deterministic in tests and
    # consistent with the pre-step gate). Fall back to the injected clock.
    instant = int(getattr(ctx, "now", 0) or 0)
    clock = (lambda: instant) if instant else now_fn
    event = getattr(ctx, "event", None) or {}
    source_chat_id = (_int_or_none(event.get("chat_id"))
                      if isinstance(event, Mapping) else None)
    if source_chat_id is None:
        source_chat_id = _int_or_none(ctx.chat_id)
    source_message_id = (_int_or_none(event.get("message_id"))
                         if isinstance(event, Mapping) else None)
    return _GatedLoopRouter(
        None, db=db, action_ref=(ctx.action_ref or ctx.action_key),
        scope_key=ctx.scope_key, grant_id=ctx.grant_id,
        grant_generation=ctx.grant_generation, expires_at=ctx.expires_at,
        expires_grace_seconds=int(
            getattr(ctx, "expires_grace_seconds", 0) or 0),
        directive_id=ctx.directive_id,
        directive_generation=ctx.directive_generation,
        directive_revision=ctx.directive_revision,
        declared_tools=frozenset(), now_fn=clock,
        deadline_clock=now_fn,
        free_task=bool(getattr(ctx, "free_task", False)),
        step_lease_guard=getattr(ctx, "lease_guard", None),
        source_chat_id=source_chat_id,
        source_message_id=source_message_id)


def _split_separate_messages(text) -> list[str]:
    """Split a loop answer into per-message paragraphs.

    Only an explicit ``separate: true`` plan reaches here. Blank lines are the
    message boundary; empty parts are dropped. There is no cap and no silent
    truncation: the user asked for each fact in its own message, so the whole
    answer is delivered as the parts it declares (a per-send platform limit is
    applied later, per part). An empty/whitespace answer yields no parts (the
    caller keeps the single already-stripped text).
    """
    parts = [part.strip() for part in re.split(r"\n\s*\n", str(text or ""))]
    return [part for part in parts if part]


def _split_platform_message(text) -> list[str]:
    """Split one logical part into Telegram-sized physical messages.

    ``TELEGRAM_MESSAGE_LIMIT`` is the Bot API's hard per-message ceiling, so an
    over-long part is continued in the next message instead of being dropped or
    truncated. Boundaries prefer a newline, then whitespace; only a single
    token longer than the ceiling is hard-cut. Content is preserved.
    """
    raw = str(text or "")
    if not raw:
        return []
    limit = int(TELEGRAM_MESSAGE_LIMIT)
    if len(raw) <= limit:
        return [raw]
    chunks: list[str] = []
    remaining = raw
    while len(remaining) > limit:
        window = remaining[:limit]
        cut = max(window.rfind("\n"), window.rfind(" "))
        if cut <= 0:
            cut = limit
        chunk = remaining[:cut].rstrip()
        if not chunk:
            cut = limit
            chunk = remaining[:cut]
        chunks.append(chunk)
        remaining = remaining[cut:].lstrip("\n ")
    if remaining.strip():
        chunks.append(remaining)
    return chunks


def _delivery_signature(parts) -> str:
    """Stable fingerprint of the logical parts a delivery must send.

    Used to prove a resumed attempt is the same plan revision/shape; a mismatch
    is resolved honestly as unknown instead of sending a different sequence.
    """
    material = json.dumps(list(parts or ()), ensure_ascii=False,
                          separators=(",", ":"))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _delivery_progress(result) -> dict | None:
    if not isinstance(result, Mapping):
        return None
    progress = result.get(_DELIVERY_PROGRESS_KEY)
    return dict(progress) if isinstance(progress, Mapping) else None


def _delivery_resume_state(step, result) -> dict | None:
    """Return durable progress when this step may resume without duplicates.

    A delivery that was interrupted between parts resumes from its persisted
    cursor. A part that was marked ``in_flight`` (the process died after the
    send started but before the confirmed checkpoint) is ambiguous: it is never
    re-sent, the step resolves as an honest unknown outcome.
    """
    action = str(step.get("action") or "")
    if action not in ("deliver", "loop"):
        return None
    progress = _delivery_progress(result)
    if progress is None:
        return None
    total = _int_or_none(progress.get("total"))
    cursor = _int_or_none(progress.get("cursor"))
    if total is None or cursor is None or total < 1 \
            or cursor < 0 or cursor > total:
        return None
    if progress.get("in_flight") is not None:
        return None
    if action == "loop" and not isinstance(result.get("loop_text"), str):
        return None
    return progress


def _loop_data_block(ctx, media_candidates=None) -> str:
    """User-role data facts for a loop: occurrence event content and results.

    The event text/media/provenance belongs to the claimed occurrence and is
    passed as data (never as a system instruction). Media is represented by
    the canonical marker dialect so existing media/Vision tools can address
    the actual message by id; no content is invented when text is absent.
    """
    lines: list[str] = []
    if isinstance(ctx.event, Mapping) and ctx.event:
        facts = []
        for key in ("chat_id", "user_id", "message_id"):
            value = _int_or_none(ctx.event.get(key))
            if value is not None:
                facts.append("%s=%s" % (key, value))
        for key in ("kind", "media_kind", "source"):
            value = ctx.event.get(key)
            if isinstance(value, str) and value.strip():
                facts.append("%s=%s" % (key, value.strip()))
        for key in ("has_media", "reply_to_bot"):
            value = ctx.event.get(key)
            if isinstance(value, bool):
                facts.append("%s=%s" % (key, "true" if value else "false"))
        if facts:
            lines.append("Событие: " + ", ".join(facts))
        event_text = ctx.event.get("text")
        if isinstance(event_text, str) and event_text:
            lines.append("Текст события:\n" + event_text)
        marker = ctx.event.get("media_marker")
        if not (isinstance(marker, str) and marker.strip()):
            media_kind = ctx.event.get("media_kind")
            marker = (_event_media_marker(
                media_kind, _int_or_none(ctx.event.get("message_id")))
                if isinstance(media_kind, str) and media_kind.strip()
                else "")
        if marker:
            lines.append("Медиа события: " + str(marker))
        media = ctx.event.get("media")
        if isinstance(media, Mapping):
            media_bits = []
            for key in ("asset_id", "kind", "mime", "filename", "message_id"):
                value = media.get(key)
                if value not in (None, ""):
                    media_bits.append(f"{key}={value}")
            if media_bits:
                lines.append("Медиа-ссылка события: " + "; ".join(
                    media_bits))
        elif ctx.event.get("media_asset_id"):
            lines.append("Медиа-ссылка события: asset_id=%s"
                         % ctx.event.get("media_asset_id"))
    for index in sorted((ctx.step_results or {})):
        record = ctx.step_results[index]
        if not isinstance(record, Mapping):
            continue
        parts = []
        if record.get("tool"):
            parts.append(f"tool={record.get('tool')}")
        if isinstance(record.get("output"), str) and record["output"]:
            parts.append("output=" + record["output"])
        if isinstance(record.get("text"), str) and record["text"]:
            parts.append("text=" + record["text"])
        number = _int_or_none(record.get("message_id"))
        if number is not None:
            parts.append(f"message_id={number}")
        for key in ("artifact_id", "media_asset_id"):
            value = record.get(key)
            if isinstance(value, str) and value.strip():
                parts.append(f"{key}={value.strip()}")
                break
        if isinstance(record.get("media_kind"), str) \
                and record["media_kind"].strip():
            parts.append(f"media_kind={record['media_kind'].strip()}")
        if "ok" in record:
            parts.append(f"ok={bool(record.get('ok'))}")
        if parts:
            lines.append(f"Шаг {index}: " + "; ".join(parts))
    if media_candidates:
        try:
            from services import media_references as _media_refs
            block = _media_refs.render_media_references_block(
                media_candidates)
            if block:
                lines.append(block)
        except Exception:
            pass
    return "\n".join(lines)


async def _deliver_parts(parts, *, ctx, sender, reply_to, gate,
                         thread_id: int | None = None) -> dict:
    """Send logical parts in order, checkpointing after every physical message.

    ``parts`` is the user-visible sequence (one ``deliver`` list item, or one
    blank-line paragraph of a ``separate`` loop answer). A part longer than the
    Telegram ceiling becomes several physical messages, so the durable cursor
    counts physical sends while ``parts`` records the user-visible units.

    Invariant: a confirmed part/unit is never sent twice. The cursor and the
    ``in_flight`` marker are written before/after each external effect; a
    restart resumes after the last confirmed unit, and an attempt that died
    mid-send resolves as an honest unknown instead of a duplicate.
    """
    sender_parts = [str(part) for part in parts if str(part).strip()]
    if not sender_parts:
        return {"ok": False, "reason": REASON_DIRECTIVE_STEP_INVALID}
    units: list[str] = []
    unit_part: list[int] = []
    for part_index, part in enumerate(sender_parts):
        for chunk in _split_platform_message(part):
            units.append(chunk)
            unit_part.append(part_index)
    signature = _delivery_signature(sender_parts)
    progress = _delivery_progress(getattr(ctx, "resume_result", None))
    cursor = 0
    sent_count = 0
    message_ids: list[int] = []
    parts_state: dict[str, dict] = {}
    if progress is not None:
        cursor = int(_int_or_none(progress.get("cursor")) or 0)
        sent_count = int(_int_or_none(progress.get("sent_count")) or cursor)
        for value in progress.get("message_ids") or ():
            number = _int_or_none(value)
            if number is not None:
                message_ids.append(number)
        raw_parts = progress.get("parts")
        if isinstance(raw_parts, list):
            for record in raw_parts:
                if not isinstance(record, Mapping):
                    continue
                index = _int_or_none(record.get("index"))
                if index is None:
                    continue
                parts_state[str(index)] = {
                    "message_ids": [int(item) for item in
                                    (record.get("message_ids") or ())
                                    if _int_or_none(item) is not None],
                    "sent": int(_int_or_none(record.get("sent")) or 0),
                }
        total = _int_or_none(progress.get("total"))
        if (str(progress.get("signature") or "") != signature
                or total is None or int(total) != len(units)
                or progress.get("in_flight") is not None):
            # The interrupted attempt may already have produced side effects;
            # a shape/ambiguity mismatch must never be a clean failure that
            # auto-refunds it. No message is re-sent here.
            return {"ok": False, "reason": "delivery_unknown",
                    "outcome_unknown": True,
                    "result": _delivery_result(
                        sender_parts, parts_state, message_ids, sent_count,
                        len(units))}
    checkpoint = getattr(ctx, "checkpoint", None)

    async def _save(**payload) -> bool:
        if checkpoint is None:
            return True
        try:
            return bool(await checkpoint({_DELIVERY_PROGRESS_KEY: {
                "signature": signature,
                "total": len(units),
                "cursor": int(payload.get("cursor", cursor)),
                "sent_count": int(payload.get("sent_count", sent_count)),
                "in_flight": payload.get("in_flight"),
                "message_ids": list(payload.get(
                    "message_ids", message_ids)),
                "parts": list(payload.get("parts", list(
                    parts_state.values()))),
            }}))
        except Exception:      # noqa: BLE001 — an unrecorded send must stop
            logger.warning(
                "[managed-directives] delivery progress write failed | "
                "directive=%s | step=%s", getattr(ctx, "directive_id", ""),
                getattr(ctx, "step_index", ""), exc_info=True)
            return False

    def _parts_payload() -> list[dict]:
        return [{"index": index, **record}
                for index, record in sorted(parts_state.items(),
                                            key=lambda item: int(item[0]))]

    for unit_index in range(cursor, len(units)):
        # SHOP-UNIVERSAL-SCOPE-01: re-check the fresh task delegation scope
        # before each external delivery (a later admin revocation must stop
        # remaining messages of a task batch).
        _is_task_ctx = False
        try:
            from services import task_scope as _task_scope
            _is_task_ctx = _task_scope.is_task_directive_context(ctx)
            if _is_task_ctx:
                _scope_decision = await _task_scope.authorize_directive_step(
                    ctx, "deliver")
                if not _scope_decision.allowed:
                    return {"ok": False,
                            "reason": (_scope_decision.reason_code or
                                       "task_scope_denied"),
                            "outcome_unknown": bool(sent_count),
                            "result": _delivery_result(
                                sender_parts, parts_state, message_ids,
                                sent_count, len(units))}
        except Exception:
            if _is_task_ctx:
                logger.warning(
                    "[managed-directives] task scope delivery check failed | "
                    "directive=%s | step=%s", getattr(ctx, "directive_id", ""),
                    getattr(ctx, "step_index", ""), exc_info=True)
                return {"ok": False, "reason": "scope_unavailable",
                        "outcome_unknown": bool(sent_count),
                        "result": _delivery_result(
                            sender_parts, parts_state, message_ids,
                            sent_count, len(units))}
        if gate is not None:
            try:
                await gate.assert_live()
            except _LoopBlocked as exc:
                logger.warning(
                    "[managed-directives] delivery blocked | "
                    "directive=%s | step=%s | reason=%s",
                    getattr(ctx, "directive_id", ""),
                    getattr(ctx, "step_index", ""), exc.reason)
                if sent_count:
                    return {"ok": False, "reason": "delivery_unknown",
                            "outcome_unknown": True,
                            "result": _delivery_result(
                                sender_parts, parts_state, message_ids,
                                sent_count, len(units))}
                return {"ok": False, "reason": exc.reason,
                        "step_state": (STEP_SKIPPED
                                       if exc.reason ==
                                       "source_message_deleted" else None),
                        "result": _delivery_result(
                            sender_parts, parts_state, message_ids,
                            sent_count, len(units))}
        # Pre-effect intent: a crash after this point is never re-sent.
        if not await _save(cursor=unit_index, sent_count=sent_count,
                           in_flight=unit_index,
                           message_ids=message_ids,
                           parts=_parts_payload()):
            return {"ok": False,
                    "reason": ("delivery_unknown" if sent_count
                               else "delivery_checkpoint_failed"),
                    "outcome_unknown": bool(sent_count),
                    "result": _delivery_result(
                        sender_parts, parts_state, message_ids, sent_count,
                        len(units))}
        if gate is not None:
            try:
                await gate.assert_live()
            except _LoopBlocked as exc:
                # Nothing was sent for this unit yet: clear the intent marker
                # so a later recovery can make an honest decision.
                cleared = await _save(
                    cursor=unit_index, sent_count=sent_count, in_flight=None,
                    message_ids=message_ids, parts=_parts_payload())
                if sent_count or not cleared:
                    return {"ok": False, "reason": "delivery_unknown",
                            "outcome_unknown": True,
                            "result": _delivery_result(
                                sender_parts, parts_state, message_ids,
                                sent_count, len(units))}
                return {"ok": False, "reason": exc.reason,
                        "step_state": (STEP_SKIPPED
                                       if exc.reason ==
                                       "source_message_deleted" else None),
                        "result": _delivery_result(
                            sender_parts, parts_state, message_ids, sent_count,
                            len(units))}
        try:
            sent = await _send_unit(sender, int(ctx.chat_id),
                                    units[unit_index], reply_to, gate,
                                    thread_id=thread_id)
        except _LoopBlocked as exc:
            # The platform sender re-checked the durable gate after a FloodWait
            # and the directive stopped meanwhile: this unit was never sent.
            logger.warning(
                "[managed-directives] delivery blocked after wait | "
                "directive=%s | step=%s | reason=%s",
                getattr(ctx, "directive_id", ""),
                getattr(ctx, "step_index", ""), exc.reason)
            return {"ok": False, "reason": str(exc.reason or "directive_changed"),
                    "outcome_unknown": bool(sent_count),
                    "result": _delivery_result(
                        sender_parts, parts_state, message_ids, sent_count,
                        len(units))}
        except Exception:
            logger.warning(
                "[managed-directives] delivery failed | directive=%s | "
                "step=%s", getattr(ctx, "directive_id", ""),
                getattr(ctx, "step_index", ""), exc_info=True)
            sent = None
        if not sent:
            partial = bool(sent_count)
            return {"ok": False,
                    "reason": ("delivery_unknown" if partial
                               else "delivery_failed"),
                    "outcome_unknown": partial,
                    "result": _delivery_result(
                        sender_parts, parts_state, message_ids, sent_count,
                        len(units))}
        sent_count += 1
        message_id = _message_id_of(sent)
        if message_id is not None:
            message_ids.append(message_id)
        part_index = unit_part[unit_index]
        record = parts_state.setdefault(
            str(part_index), {"message_ids": [], "sent": 0})
        record["sent"] = int(record.get("sent") or 0) + 1
        if message_id is not None:
            record["message_ids"].append(message_id)
        # Confirmed checkpoint: the next restart starts after this unit.
        if not await _save(cursor=unit_index + 1, sent_count=sent_count,
                           in_flight=None, message_ids=message_ids,
                           parts=_parts_payload()):
            return {"ok": False, "reason": "delivery_unknown",
                    "outcome_unknown": True,
                    "result": _delivery_result(
                        sender_parts, parts_state, message_ids, sent_count,
                        len(units))}
    result = _delivery_result(sender_parts, parts_state, message_ids,
                              sent_count, len(units))
    return {"ok": True, "delivered": True, "result": result}


async def _send_unit(sender, chat_id, text, reply_to, gate,
                     thread_id: int | None = None):
    """Send one physical unit through the existing sender/gate protocol."""
    bind = getattr(sender, "with_live_gate", None)
    if gate is not None and callable(bind):
        sender = bind(gate)
    if thread_id:
        try:
            return await sender(chat_id, text, reply_to,
                                message_thread_id=int(thread_id))
        except TypeError:
            pass
    return await sender(chat_id, text, reply_to)


def _event_thread_id(ctx) -> int | None:
    event = getattr(ctx, "event", None) or {}
    thread = _int_or_none(event.get("thread_id"))
    return thread if thread and thread > 0 else None


async def _event_media_descriptor(ctx, db) -> dict | None:
    """Full durable media descriptor of this occurrence (with file id).

    The public ``ctx.event`` projection deliberately omits the raw Telegram
    file id. The executor reads the durable event row (or a directly supplied
    descriptor) server-side to hydrate the actual attachment when needed.
    """
    try:
        from services import media_references as _media_refs
    except Exception:
        return None
    event = ctx.event or {}
    event_key = str(event.get("event_key") or "")
    if db is not None and event_key and getattr(ctx, "directive_id", ""):
        conn = _conn_of(db)
        if conn is not None:
            try:
                cursor = await conn.execute(
                    "SELECT content_json FROM %s WHERE directive_id=? AND "
                    "revision=? AND event_key=?" % ACTION_DIRECTIVE_EVENTS_TABLE,
                    (str(ctx.directive_id), int(ctx.revision),
                     _clean(event_key, 200)))
                row = await cursor.fetchone()
                if row is not None:
                    content = _json_load(
                        _row_get(row, "content_json", 0), {})
                    if isinstance(content, Mapping) and \
                            isinstance(content.get("media"), Mapping):
                        desc = _media_refs.normalize_media_descriptor(
                            content.get("media"),
                            message_id=_int_or_none(event.get("message_id")))
                        if desc is not None:
                            desc["message_id"] = _int_or_none(
                                content["media"].get("message_id")
                                or event.get("message_id"))
                            return desc
            except Exception:
                pass
    desc = _media_refs.descriptor_from_event(event)
    return desc


async def _directive_media_context(ctx, db) -> tuple[dict | None, list[dict], object]:
    """Server-side media facts for tool/loop execution of one occurrence."""
    try:
        from services import media_references as _media_refs
    except Exception:
        return None, [], None
    chat_id = _int_or_none(getattr(ctx, "chat_id", None))
    if chat_id is None:
        return None, [], None
    full_desc = await _event_media_descriptor(ctx, db)
    candidates: list[dict] = []
    if full_desc is not None:
        candidate = _media_refs.collect_event_candidates(
            chat_id, {"media": full_desc,
                      "message_id": full_desc.get("message_id")}, db=db)
        candidates.extend(candidate)
    try:
        saved = _media_refs.collect_saved_candidates(chat_id, db=db)
    except Exception:
        saved = []
    seen = {str(c.get("asset_id") or "") for c in candidates}
    for item in saved:
        aid = str(item.get("asset_id") or "")
        if aid and aid not in seen:
            seen.add(aid)
            candidates.append(item)
    native = _media_refs.native_media_for_descriptor(full_desc)
    return full_desc, candidates, native


def _tool_artifact_facts(tool_ctx, output: str = "") -> dict:
    """Extract durable artifact/media references produced by a tool call."""
    facts: dict = {}
    try:
        bucket = getattr(tool_ctx, _ar.OUTPUTS_ATTR, None)
        if isinstance(bucket, Mapping):
            for outputs in bucket.values():
                if not isinstance(outputs, _ar.TypedOutputs):
                    continue
                for ref in list(outputs.artifacts) + list(outputs.media):
                    asset_id = str(ref.ref_id or "")
                    if not asset_id:
                        continue
                    facts.setdefault("artifact", asset_id)
                    facts.setdefault("artifact_id", asset_id)
                    facts.setdefault("media_asset_id", asset_id)
                    if ref.origin:
                        facts.setdefault("media_kind", str(ref.origin))
                    facts.setdefault("artifact_ref",
                                     _ar.encode_ref_token(ref.as_ref())
                                     if hasattr(ref, "as_ref") else
                                     _ar.encode_ref_token(ref))
                    break
    except Exception:
        facts = {}
    text = str(output or "").strip()
    if not facts.get("artifact_id") and text.startswith("{"):
        try:
            payload = json.loads(text)
        except Exception:
            payload = None
        if isinstance(payload, Mapping):
            art = payload.get("artifact")
            if isinstance(art, Mapping):
                asset_id = str(art.get("asset_id") or "").strip()
                if asset_id:
                    facts["artifact"] = asset_id
                    facts["artifact_id"] = asset_id
                    facts["media_asset_id"] = asset_id
                    if art.get("kind"):
                        facts.setdefault("media_kind", str(art.get("kind")))
            for key in ("artifact_ref", "media_ref"):
                token = str(payload.get(key) or "").strip()
                if token.startswith("ar1:"):
                    ref = _ar.decode_ref_token(token)
                    if isinstance(ref, _ar.TypedRef) and ref.ref_id:
                        facts.setdefault("artifact", str(ref.ref_id))
                        facts.setdefault("artifact_id", str(ref.ref_id))
                        facts.setdefault("media_asset_id", str(ref.ref_id))
                        facts.setdefault("artifact_ref", token)
    return facts


async def _deliver_media_step(step, ctx, *, bot, db, now_fn=None) -> dict:
    """Send a durable media artifact for a ``deliver`` step (exactly-once)."""
    try:
        from services import media_references as _media_refs
    except Exception:
        return {"ok": False, "reason": REASON_DIRECTIVE_DELIVERY_UNAVAILABLE}
    if bot is None:
        return {"ok": False, "reason": REASON_DIRECTIVE_DELIVERY_UNAVAILABLE}
    if ctx.chat_id is None:
        return {"ok": False, "reason": REASON_DIRECTIVE_DELIVERY_UNAVAILABLE}
    try:
        media_spec = resolve_step_value(step.get("media"), ctx)
        raw_text = (resolve_step_value(step.get("text"), ctx)
                    if step.get("text") is not None else "")
        reply_to = _resolved_int(step.get("reply_to"), ctx)
    except _RefError as exc:
        return {"ok": False, "reason": exc.reason}
    if reply_to is None:
        reply_to = _int_or_none((ctx.targets or {}).get(
            "reply_to_message_id"))
    if isinstance(raw_text, (list, tuple)):
        raw_text = "\n\n".join(str(item) for item in raw_text
                               if isinstance(item, str) and item.strip())
    caption = str(raw_text or "") if str(raw_text or "").strip() else ""
    # A durable delivery cursor is the exactly-once boundary. Evaluate it
    # BEFORE the fresh task-scope gate and before media resolution: a step
    # already confirmed delivered (or one whose send is ambiguous) must keep
    # its truthful outcome even if an admin revokes the task scope before
    # recovery. Only a new pending send needs fresh scope authorization.
    resume_result = getattr(ctx, "resume_result", None)
    progress = _delivery_progress(resume_result)
    stored_media_result = (resume_result.get("media_result")
                           if isinstance(resume_result, Mapping) else None)
    if progress is not None:
        progress_asset_id = ""
        if isinstance(stored_media_result, Mapping):
            for key in ("artifact_id", "media_asset_id", "artifact"):
                token = str(stored_media_result.get(key) or "").strip()
                if token:
                    progress_asset_id = token
                    break
        if not progress_asset_id:
            for key in ("artifact_id", "media_asset_id", "artifact"):
                token = str(progress.get(key) or "").strip()
                if token:
                    progress_asset_id = token
                    break
        if progress.get("in_flight") is not None:
            return {"ok": False, "reason": "delivery_unknown",
                    "outcome_unknown": True,
                    "result": {
                        "artifacts": ([progress_asset_id]
                                      if progress_asset_id else []),
                        "media_asset_id": (progress_asset_id or None),
                        "ok": False, "delivered": False}}
        if progress_asset_id:
            stored_signature = _delivery_signature([
                "media", progress_asset_id, caption, str(reply_to or "")])
            if str(progress.get("signature") or "") != stored_signature:
                return {"ok": False, "reason": "delivery_unknown",
                        "outcome_unknown": True,
                        "result": {
                            "artifact_id": progress_asset_id,
                            "media_asset_id": progress_asset_id,
                            "ok": False, "delivered": False}}
        if int(_int_or_none(progress.get("cursor")) or 0) >= 1:
            if isinstance(stored_media_result, Mapping):
                result = dict(stored_media_result)
            else:
                result = {
                    "delivered": True, "ok": True,
                    "message_id": ((progress.get("message_ids") or [None])[-1]),
                    "message_ids": list(progress.get("message_ids") or []),
                    "text": caption,
                    "artifact_id": progress_asset_id or None,
                    "media_asset_id": progress_asset_id or None,
                }
            return {"ok": True, "delivered": True, "result": result}
    # SHOP-UNIVERSAL-SCOPE-01: a new media delivery is an external chat effect
    # and must pass the same fresh task-scope gate as a text delivery before
    # any media resolution or send.
    _is_task_ctx = False
    try:
        from services import task_scope as _task_scope
        _is_task_ctx = _task_scope.is_task_directive_context(ctx)
        if _is_task_ctx:
            _scope_decision = await _task_scope.authorize_directive_step(
                ctx, "deliver", step)
            if not _scope_decision.allowed:
                return {"ok": False,
                        "reason": (_scope_decision.reason_code or
                                   "task_scope_denied"),
                        "delivered": False,
                        "result": {"ok": False, "delivered": False}}
    except Exception:
        if _is_task_ctx:
            return {"ok": False, "reason": "scope_unavailable",
                    "delivered": False,
                    "result": {"ok": False, "delivered": False}}
    event_desc = await _event_media_descriptor(ctx, db)
    try:
        artifact = await _media_refs.resolve_deliver_media(
            media_spec, ctx, chat_id=int(ctx.chat_id), bot=bot, db=db,
            event_media=event_desc)
    except _media_refs.MediaReferenceError as exc:
        return {"ok": False, "reason": exc.reason}
    except Exception as exc:
        logger.warning("[managed-directives] media resolve failed | "
                       "directive=%s | step=%s | error=%s",
                       getattr(ctx, "directive_id", ""),
                       getattr(ctx, "step_index", ""),
                       type(exc).__name__)
        return {"ok": False, "reason": "media_resolution_failed"}
    if artifact is None or not getattr(artifact, "stored", False) \
            or not Path(artifact.path).is_file():
        return {"ok": False, "reason": "media_unavailable"}
    signature = _delivery_signature([
        "media", str(artifact.asset_id), caption, str(reply_to or "")])
    if progress is not None:
        if str(progress.get("signature") or "") != signature:
            return {"ok": False, "reason": "delivery_unknown",
                    "outcome_unknown": True,
                    "result": {"artifact_id": artifact.asset_id,
                               "media_asset_id": artifact.asset_id,
                               "ok": False, "delivered": False}}
        if int(_int_or_none(progress.get("cursor")) or 0) >= 1:
            if isinstance(stored_media_result, Mapping):
                result = dict(stored_media_result)
            else:
                result = {
                    "delivered": True, "ok": True,
                    "message_id": ((progress.get("message_ids") or [None])[-1]),
                    "message_ids": list(progress.get("message_ids") or []),
                    "text": caption, "artifact_id": artifact.asset_id,
                    "media_asset_id": artifact.asset_id,
                    "media_kind": artifact.kind,
                }
            return {"ok": True, "delivered": True, "result": result}
    signature_total = 1
    checkpoint = getattr(ctx, "checkpoint", None)
    gate = _step_live_gate(ctx, db=db, now_fn=now_fn)

    async def _save(**payload) -> bool:
        if checkpoint is None:
            return True
        progress_payload = {
            "signature": signature,
            "total": signature_total,
            "cursor": int(payload.get("cursor", 0)),
            "sent_count": int(payload.get("sent_count", 0)),
            "in_flight": payload.get("in_flight"),
            "message_ids": list(payload.get("message_ids") or []),
            "artifact_id": artifact.asset_id,
            "media_asset_id": artifact.asset_id,
            "parts": [{"index": 0,
                       "message_ids": list(payload.get("message_ids") or []),
                       "sent": int(payload.get("sent_count", 0))}],
        }
        payload_out = {_DELIVERY_PROGRESS_KEY: progress_payload}
        if isinstance(payload.get("media_result"), Mapping):
            payload_out["media_result"] = dict(payload["media_result"])
        try:
            return bool(await checkpoint(payload_out))
        except Exception:
            logger.warning("[managed-directives] media delivery checkpoint "
                           "failed | directive=%s | step=%s",
                           getattr(ctx, "directive_id", ""),
                           getattr(ctx, "step_index", ""), exc_info=True)
            return False

    if gate is not None:
        try:
            await gate.assert_live()
        except _LoopBlocked as exc:
            return {"ok": False, "reason": exc.reason,
                    "step_state": (STEP_SKIPPED
                                   if exc.reason == "source_message_deleted"
                                   else None),
                    "result": {"artifact_id": artifact.asset_id,
                               "media_asset_id": artifact.asset_id,
                               "ok": False, "delivered": False}}
    if not await _save(cursor=0, sent_count=0, in_flight=0):
        return {"ok": False, "reason": "delivery_checkpoint_failed"}
    if gate is not None:
        try:
            await gate.assert_live()
        except _LoopBlocked as exc:
            cleared = await _save(cursor=0, sent_count=0, in_flight=None)
            if not cleared:
                return {"ok": False, "reason": "delivery_unknown",
                        "outcome_unknown": True,
                        "result": {"artifact_id": artifact.asset_id,
                                   "media_asset_id": artifact.asset_id,
                                   "ok": False, "delivered": False}}
            return {"ok": False, "reason": exc.reason,
                    "step_state": (STEP_SKIPPED
                                   if exc.reason == "source_message_deleted"
                                   else None),
                    "result": {"artifact_id": artifact.asset_id,
                               "media_asset_id": artifact.asset_id,
                               "ok": False, "delivered": False}}
    try:
        from services import media_send
        media_kwargs = {
            "path": artifact.path, "mime": artifact.mime,
            "kind": artifact.kind, "filename": artifact.filename,
            "reply_to": reply_to, "caption": caption or None,
        }
        thread_id = _event_thread_id(ctx)
        if thread_id:
            media_kwargs["message_thread_id"] = thread_id
        sent = await media_send.send_media_asset(
            bot, int(ctx.chat_id), **media_kwargs)
    except _LoopBlocked as exc:
        return {"ok": False, "reason": str(exc.reason or
                                           "directive_changed"),
                "result": {"artifact_id": artifact.asset_id,
                           "media_asset_id": artifact.asset_id,
                           "ok": False, "delivered": False}}
    except Exception as exc:
        logger.warning("[managed-directives] media delivery failed | "
                       "directive=%s | step=%s | error=%s",
                       getattr(ctx, "directive_id", ""),
                       getattr(ctx, "step_index", ""),
                       type(exc).__name__)
        sent = None
    if not sent:
        return {"ok": False, "reason": "delivery_failed",
                "result": {"artifact_id": artifact.asset_id,
                           "media_asset_id": artifact.asset_id,
                           "ok": False, "delivered": False}}
    message_id = _message_id_of(sent)
    result = {
        "delivered": True,
        "ok": True,
        "message_id": message_id,
        "message_ids": [message_id] if message_id is not None else [],
        "text": caption,
        "artifact": artifact.asset_id,
        "artifact_id": artifact.asset_id,
        "media_asset_id": artifact.asset_id,
        "media_kind": artifact.kind,
        "media_sha256": artifact.sha256,
    }
    if not await _save(cursor=1, sent_count=1, in_flight=None,
                       message_ids=([message_id] if message_id is not None
                                    else []),
                       media_result=result):
        return {"ok": False, "reason": "delivery_unknown",
                "outcome_unknown": True,
                "result": {**result, "delivered": False, "ok": False}}
    return {"ok": True, "delivered": True, "result": result}


def _delivery_result(parts, parts_state, message_ids, sent_count,
                     unit_total) -> dict:
    """Per-part delivery record; ``delivered`` only for the whole sequence.

    ``sent_count`` counts confirmed physical sends and ``unit_total`` is the
    number of physical messages the logical parts expand to. Comparing against
    the unit total (not against the sum of the same per-part counters that
    produced ``sent_count``) keeps a partial batch honestly incomplete: the
    authoritative step state is UNKNOWN, and the stored result must not claim
    a successful delivery.
    """
    full_parts = []
    for index, text in enumerate(parts):
        record = parts_state.get(str(index), {})
        full_parts.append({
            "index": index,
            "message_ids": list(record.get("message_ids") or ()),
            "sent": int(record.get("sent") or 0),
            "chars": len(text),
        })
    delivered = bool(sent_count) and int(sent_count) == int(unit_total)
    return {
        "delivered": delivered,
        "message_id": (message_ids[-1] if message_ids else None),
        "message_ids": list(message_ids),
        "text": "\n\n".join(parts),
        "ok": delivered,
        "count": len(parts),
        "delivered_count": int(sent_count),
        "parts": full_parts,
    }


async def _execute_moderation_step(step, ctx, *, db, bot, sender=None,
                                   now_fn=None) -> dict:
    """Execute one renewable moderation sub-interval through the executor.

    The durable directive runner already wrote the step's ``pending`` effect
    marker and consumed the same operation key (the action key) before calling
    this executor, so the native call uses the executor's read-only authority
    check (``consume_authority=False`` and ``journal=False``) instead of
    journaling/consuming a second time. The next sub-interval directive is
    created idempotently by the executor helper; no second scheduler exists.
    """
    from services import effect_authority
    from services import moderation_interaction as interaction
    from services import shop_moderation_intent as moderation
    targets = dict(ctx.targets or {})
    if str(targets.get("kind") or "") == "moderation_admin_restore":
        # One durable restoration obligation on the same runner.  It never
        # re-applies the paid restriction and it never re-adds the member.
        return await moderation.execute_admin_restore_step(
            step, ctx=ctx, db=db, bot=bot, sender=sender, now_fn=now_fn)
    if str(targets.get("kind") or "") == "moderation_deferred":
        from services import moderation_deferred
        return await moderation_deferred.execute_deferred_step(
            step, ctx=ctx, db=db, bot=bot, now_fn=now_fn)
    capability = str(targets.get("capability") or "")
    user_id = _int_or_none(targets.get("target_user_id"))
    logical_start = _int_or_none(targets.get("logical_start"))
    logical_end = _int_or_none(targets.get("logical_end"))
    sub_index = _int_or_none(targets.get("sub_index"))
    # M28: periodic moderation.  Each occurrence is one finite native effect
    # whose duration is separate from the obligation schedule/term.  There is
    # no logical_start/end chain here and no second scheduler.
    if logical_start is None and logical_end is None and sub_index is None:
        effect_seconds = _int_or_none(targets.get("effect_duration_seconds"))
        if (not capability or user_id is None or ctx.chat_id is None
                or effect_seconds is None
                or capability not in ("mute", "ban")
                or effect_seconds < int(interaction.SEND_MIN_DURATION_SECONDS)
                or effect_seconds > int(interaction.SUB_INTERVAL_SECONDS)):
            return {"ok": False, "reason": REASON_DIRECTIVE_STEP_INVALID}
        moment = int(ctx.now or (now_fn() if now_fn is not None
                                 else time.time()))
        until = moment + int(effect_seconds)
        try:
            plan = interaction.plan_between(moment, until)
        except ValueError:
            return {"ok": False, "reason": REASON_DIRECTIVE_STEP_INVALID}
        resource_key = str(targets.get("resource_key") or
                           interaction.resource_key(
                               int(ctx.chat_id), int(user_id), capability))
        periodic_authority_target = dict(targets)
        # One periodic occurrence applies a bounded effect (effect_seconds),
        # while the frozen target still names the whole paid term for the
        # grant-params match.  Bind THIS call by its occurrence window so a
        # later occurrence is not rejected as "whole term from now".
        periodic_authority_target["renewal_remaining_seconds"] = int(
            effect_seconds)
        periodic_authority_target["logical_end"] = int(until)
        authority = effect_authority.AuthorityContext(
            obligation_id=str(ctx.obligation_id or ""),
            grant_id=str(ctx.grant_id or ""),
            grant_generation=int(ctx.grant_generation or 0),
            scope_key=str(ctx.scope_key or ""),
            capability=str(targets.get("grant_capability")
                           or "shop_moderation_action"),
            target=periodic_authority_target,
            operation_key=str(ctx.action_key or ""),
            actor_user_id=_int_or_none(ctx.owner_user_id),
            basis=str(targets.get("basis") or effect_authority.BASIS_SYSTEM))
        intent = {
            "capability": capability,
            "target_user_id": int(user_id),
            "duration_seconds": int(effect_seconds),
            "logical_start": int(moment),
            "logical_end": int(until),
            "sub_index": 0,
            "plan_hash": str(plan.plan_hash),
            "resource_key": resource_key,
        }

        _periodic_fence = {"reason": ""}

        async def periodic_before_send():
            if callable(ctx.lease_guard) and not await ctx.lease_guard():
                _periodic_fence["reason"] = "directive_fenced"
                return False
            current = await get_directive(db, ctx.directive_id)
            if not (current is not None and current.state == STATE_ACTIVE
                    and current.generation == ctx.directive_generation
                    and current.revision == ctx.directive_revision):
                _periodic_fence["reason"] = "directive_fenced"
                return False
            facts = await moderation.verify_target(
                bot, chat_id=int(ctx.chat_id), user_id=user_id,
                needs_restrict=True, needs_delete=False,
                buyer_user_id=int(ctx.owner_user_id or 0),
                reverse=False, allow_banned=(capability == "ban"),
                capability=capability, allow_absent=True)
            if not facts.ok:
                _periodic_fence["reason"] = str(
                    facts.reason or "target_unavailable")
                return False
            return True

        confirm_applied = None
        outcome = await moderation.execute_capability(
            bot, chat_id=int(ctx.chat_id), intent=intent,
            until_ts=until, authority=authority, db=db, now=moment,
            consume_authority=False, journal=False, plan=plan, sub_index=0,
            resource_key=resource_key, schedule_renewal=False,
            retryable_occurrence=True,
            before_send=periodic_before_send,
            confirm_applied=confirm_applied)
        effective_reason = str(outcome.reason or "")
        if (not outcome.ok and effective_reason == "moderation_runner_fenced"
                and _periodic_fence.get("reason")):
            effective_reason = str(_periodic_fence["reason"])
        deferrable = capability in interaction.ABSENCE_DEFERRABLE_ACTIONS
        absent_skip = bool(
            not outcome.ok and deferrable
            and effective_reason in ("target_absent_deferred",
                                     "target_not_member"))
        transient = bool(
            not outcome.ok
            and effective_reason in TRANSIENT_MODERATION_RETRY_REASONS)
        permanent = bool(
            not outcome.ok and not absent_skip and not transient
            and effective_reason in PERMANENT_MODERATION_REASONS)
        outcome_unknown = (not outcome.ok) and not permanent \
            and not absent_skip and not transient and effective_reason in (
                "effect_outcome_unknown", "effect_authority_replayed")
        if outcome.ok and capability in interaction.ABSENCE_DEFERRABLE_ACTIONS:
            # Each successful periodic occurrence carries the same join guard
            # for its own effect window: a voluntary exit/return during the
            # active occurrence restores the restriction until that exact
            # occurrence end; after expiry the guard is never resurrected.
            try:
                from services import moderation_deferred
                guard_id, _guard_fail = (
                    await moderation_deferred.create_deferred_directive(
                        db, authority=authority,
                        order_id=str(ctx.order_id or ""),
                        vote_id=str(targets.get("vote_id") or ""),
                        chat_id=int(ctx.chat_id),
                        owner_user_id=int(ctx.owner_user_id or 0),
                        execution_intent={
                            **intent,
                            "indefinite": False,
                        },
                        until_ts=int(until), reason="periodic_occurrence_guard",
                        now=moment, logical_start=moment,
                        idempotency_key=(
                            f"moderation-periodic-guard:{ctx.directive_id}:"
                            f"{ctx.occurrence}"),
                    ))
                if not guard_id:
                    logger.warning(
                        "[managed-directives] periodic occurrence guard not "
                        "created | directive=%s | reason=%s",
                        ctx.directive_id, _guard_fail or "-")
            except Exception:      # noqa: BLE001 — applied effect stays true
                logger.warning(
                    "[managed-directives] periodic occurrence guard failed | "
                    "directive=%s", ctx.directive_id, exc_info=True)
        payload = {
            "ok": bool(outcome.ok),
            "reason": "" if outcome.ok else (
                effective_reason or "moderation_failed"),
            "result": {
                "ok": bool(outcome.ok),
                "ref": str(outcome.ref or ""),
                "capability": capability,
                "effect_seconds": int(effect_seconds),
                "periodic": True,
                "outcome": str(outcome.outcome or ""),
                "reason": effective_reason,
            },
            "outcome_unknown": bool(outcome_unknown),
            "permanent_failure": bool(permanent),
        }
        if absent_skip:
            payload["step_state"] = STEP_SKIPPED
        if transient:
            payload["step_state"] = STEP_SKIPPED
            # Generic transport outage keeps the interval grid (next scheduled
            # occurrence); bot-rights/availability refusals retry promptly so
            # the paid occurrence is not skipped for a whole interval.
            if effective_reason != "telegram_failed":
                retry_after = _int_or_none(
                    getattr(outcome, "retry_after", None))
                delay = max(1, int(retry_after)) if retry_after else int(
                    MODERATION_TRANSIENT_RETRY_SECONDS)
                payload["retry_at"] = int(moment) + delay
        return payload
    if not capability or user_id is None or logical_start is None \
            or logical_end is None or sub_index is None:
        return {"ok": False, "reason": REASON_DIRECTIVE_STEP_INVALID}
    try:
        plan = interaction.plan_between(int(logical_start), int(logical_end))
    except ValueError:
        return {"ok": False, "reason": REASON_DIRECTIVE_STEP_INVALID}
    if sub_index < 0 or sub_index >= plan.count:
        return {"ok": False, "reason": REASON_DIRECTIVE_STEP_INVALID}
    if ctx.chat_id is None:
        return {"ok": False, "reason": REASON_DIRECTIVE_DELIVERY_UNAVAILABLE}
    sub = plan.sub(sub_index)
    moment = int(ctx.now or (now_fn() if now_fn is not None else time.time()))
    # The actual remaining window of THIS call (a renewal may run late); the
    # guard must bound the call by what is still left, never by the scheduled
    # sub-interval length from the frozen directive.
    guard_target = dict(targets)
    # The order row advances its version when the vote transitions to
    # delivered/executing (or when delivery completes).  A frozen renewal
    # directive must use the current authoritative version, not the value
    # captured when the plan was created.
    order_id = str(targets.get("order_id") or ctx.order_id or "")
    if order_id:
        try:
            order_state = await effect_authority._load_order_state(db, order_id)
        except Exception:      # noqa: BLE001 — authority will deny if unknown
            order_state = None
        if order_state is not None and order_state.get("version") is not None:
            guard_target["order_version"] = int(order_state["version"])
    guard_target["renewal_remaining_seconds"] = max(0, int(sub.end) - moment)
    authority = effect_authority.AuthorityContext(
        obligation_id=str(ctx.obligation_id or ""),
        grant_id=str(ctx.grant_id or ""),
        grant_generation=int(ctx.grant_generation or 0),
        scope_key=str(ctx.scope_key or ""),
        capability=str(targets.get("grant_capability")
                       or "shop_moderation_action"),
        target=guard_target,
        operation_key=str(ctx.action_key or ""),
        actor_user_id=_int_or_none(ctx.owner_user_id),
        basis=str(targets.get("basis") or effect_authority.BASIS_SYSTEM))
    intent = {
        "capability": capability,
        "target_user_id": int(user_id),
        "duration_seconds": int(sub.duration),
        "match_media": str(targets.get("match_media") or ""),
        "restricted_fields": [
            str(name) for name in (targets.get("restricted_fields") or ())],
        "logical_start": int(plan.logical_start),
        "logical_end": int(plan.logical_end),
        "sub_index": int(sub_index),
        "plan_hash": str(plan.plan_hash),
        "resource_key": interaction.resource_key(
            int(ctx.chat_id), int(user_id), capability),
    }
    _renewal_fence = {"reason": ""}

    async def before_send():
        if callable(ctx.lease_guard) and not await ctx.lease_guard():
            _renewal_fence["reason"] = "directive_fenced"
            return False
        current = await get_directive(db, ctx.directive_id)
        if (current is None or current.state != STATE_ACTIVE
                or current.generation != ctx.directive_generation
                or current.revision != ctx.directive_revision):
            _renewal_fence["reason"] = "directive_fenced"
            return False
        facts = await moderation.verify_target(
            bot, chat_id=int(ctx.chat_id), user_id=user_id,
            needs_restrict=True, needs_delete=False,
            buyer_user_id=int(ctx.owner_user_id or 0),
            reverse=False, allow_banned=(capability == "ban"),
            capability=capability, allow_absent=True)
        if not facts.ok:
            _renewal_fence["reason"] = str(
                facts.reason or "target_unavailable")
            return False
        origin = await moderation.latest_resource_effect(
            db, resource_key=intent["resource_key"], effect_kind=capability)
        if (not origin or str(origin.get("state") or "") != "applied"
                or origin["obligation_id"] != ctx.obligation_id):
            # Only a durable applied origin of this exact operation authorizes
            # a continuation.  An unknown/replaced/superseded origin must never
            # be blindly re-sent, even at a natural due time.
            _renewal_fence["reason"] = "renewal_origin_invalid"
            return False
        observed = await moderation.read_moderation_state(
            bot, chat_id=int(ctx.chat_id), user_id=user_id, db=db, now=moment)
        if observed is None:
            _renewal_fence["reason"] = "target_unavailable"
            return False
        expected = origin.get("expected_until")
        if expected is not None and int(expected) > moment:
            if moderation.effect_matches_state(
                    origin, observed, capability=capability, now=moment):
                return True
            _renewal_fence["reason"] = "renewal_state_override"
            return False
        # Natural previous sub-interval expiry permits the already purchased
        # continuation, but a new restriction with a different end does not.
        active_until, permanent = moderation.native_term_state(
            observed, capability, now=moment)
        if permanent or (active_until is not None
                         and int(active_until) > moment):
            _renewal_fence["reason"] = "renewal_state_override"
            return False
        return True

    # If the guard already applied this exact window, the renewal completes
    # without a second native call (same until_date).
    check_origin = await moderation.latest_resource_effect(
        db, resource_key=intent["resource_key"], effect_kind=capability)
    check_state = await moderation.read_moderation_state(
        bot, chat_id=int(ctx.chat_id), user_id=user_id, db=db, now=moment)
    if (check_origin is not None
            and str(check_origin.get("state") or "") == "applied"
            and check_state is not None):
        active_until, permanent = moderation.native_term_state(
            check_state, capability, now=moment)
        if not permanent and active_until is not None \
                and int(active_until) == int(sub.end):
            from services import moderation_deferred
            await moderation_deferred.mark_window_applied(
                db, vote_id=str(targets.get("vote_id") or ""),
                ref=f"window:{int(sub_index)}:{int(sub.end)}",
                until_ts=int(plan.logical_end), now=moment)
            return {"ok": True, "result": {
                "ok": True, "already_applied": True,
                "ref": str(check_origin.get("effect_key") or ""),
                "capability": capability,
                "effect_seconds": int(sub.duration),
                "renewal": True}}
    # A voluntary exit during a long finite term is not a reason to fail the
    # renewal chain: the durable join guard owns the remaining original
    # windows and rebuilds the chain when the target returns.  Mark this
    # occurrence skipped (never delivered/applied) so the renewal directive
    # completes truthfully without a false effect.
    if (capability in interaction.ABSENCE_DEFERRABLE_ACTIONS
            and (check_state is None
                 or (not check_state.member
                     and not check_state.banned and not check_state.muted
                     and not check_state.restricted))):
        reason = ("target_unavailable" if check_state is None
                  else "target_absent_deferred")
        if check_state is None:
            # Telegram membership read failed transiently: retry this window.
            retry_after = _int_or_none(getattr(ctx, "retry_after", None))
            payload = {
                "ok": False, "reason": reason,
                "step_state": STEP_SKIPPED, "outcome_unknown": False,
                "result": {
                    "ok": False, "deferred": True, "reason": reason,
                    "capability": capability, "sub_index": int(sub_index),
                    "plan_hash": str(plan.plan_hash),
                },
                "retry_at": int(moment) + max(
                    1, int(MODERATION_TRANSIENT_RETRY_SECONDS)),
            }
            return payload
        # A legacy long-finite chain may have no join guard yet (older
        # release created only ban/absent guards).  Migrate before completing
        # the skipped renewal so the remaining approved windows survive the
        # absence and execute on return.
        try:
            from services import moderation_deferred
            await moderation_deferred.ensure_guard_for_renewal(
                db, ctx, targets, now=moment)
        except Exception:      # noqa: BLE001 — renewal skip still truthful
            logger.warning(
                "[managed-directives] legacy renewal guard migration failed | "
                "directive=%s", ctx.directive_id, exc_info=True)
        return {"ok": False, "reason": reason,
                "step_state": STEP_SKIPPED,
                "result": {
                    "ok": False, "deferred": True,
                    "reason": reason,
                    "capability": capability,
                    "sub_index": int(sub_index),
                    "plan_hash": str(plan.plan_hash),
                }}

    confirm_applied = None
    outcome = await moderation.execute_capability(
        bot, chat_id=int(ctx.chat_id), intent=intent,
        until_ts=int(sub.end), authority=authority, db=db, now=moment,
        consume_authority=False, journal=False, plan=plan,
        sub_index=int(sub_index), resource_key=intent["resource_key"],
        schedule_renewal=True, retryable_occurrence=True,
        before_send=before_send, confirm_applied=confirm_applied)
    if outcome.ok:
        vote_id = str(targets.get("vote_id") or "")
        origin = await moderation.latest_resource_effect(
            db, resource_key=intent["resource_key"], effect_kind=capability)
        if origin and origin["obligation_id"] == ctx.obligation_id:
            async def note_renewal(conn):
                await conn.execute(
                    "UPDATE obligation_effects SET expected_until=?,updated_at=? "
                    "WHERE effect_key=? AND state='applied'",
                    (outcome.expected_until, moment, origin["effect_key"]))
            await moderation._journal_write(db, note_renewal)
        if vote_id:
            from services import moderation_deferred
            await moderation_deferred.mark_window_applied(
                db, vote_id=vote_id,
                ref=f"window:{int(sub_index)}:{int(sub.end)}",
                until_ts=int(plan.logical_end), now=moment)
    effective_reason = str(outcome.reason or "")
    if (not outcome.ok and effective_reason == "moderation_runner_fenced"
            and _renewal_fence.get("reason")):
        effective_reason = str(_renewal_fence["reason"])
    absent_skip = bool(
        not outcome.ok
        and capability in interaction.ABSENCE_DEFERRABLE_ACTIONS
        and effective_reason in ("target_absent_deferred",
                                 "target_not_member"))
    transient = bool(
        not outcome.ok
        and effective_reason in TRANSIENT_MODERATION_RETRY_REASONS)
    permanent = bool(
        not outcome.ok and not absent_skip and not transient
        and effective_reason in PERMANENT_MODERATION_REASONS)
    outcome_unknown = (not outcome.ok) and not absent_skip and not transient \
        and not permanent and effective_reason in (
            "effect_outcome_unknown", "effect_authority_replayed")
    payload = {
        "ok": bool(outcome.ok),
        "reason": "" if outcome.ok else (
            effective_reason or "moderation_failed"),
        "result": {
            "ok": bool(outcome.ok),
            "ref": str(outcome.ref or ""),
            "capability": capability,
            "sub_index": int(sub_index),
            "plan_hash": str(plan.plan_hash),
            "outcome": str(outcome.outcome or ""),
            "reason": effective_reason,
        },
        "outcome_unknown": bool(outcome_unknown),
        "permanent_failure": bool(permanent),
    }
    if absent_skip:
        payload["step_state"] = STEP_SKIPPED
    if transient:
        retry_after = _int_or_none(getattr(outcome, "retry_after", None))
        delay = max(1, int(retry_after)) if retry_after else int(
            MODERATION_TRANSIENT_RETRY_SECONDS)
        payload["step_state"] = STEP_SKIPPED
        payload["retry_at"] = int(moment) + delay
        try:
            from services import moderation_deferred
            await moderation_deferred.ensure_guard_for_renewal(
                db, ctx, targets, now=moment)
        except Exception:      # noqa: BLE001 — retry still scheduled
            logger.warning(
                "[managed-directives] renewal guard migration failed | "
                "directive=%s", ctx.directive_id, exc_info=True)
    return payload


async def _execute_parameter_step(step, ctx, *, now_fn=None) -> dict:
    """Apply one temporary parameter/module holder through the shared contract."""
    from services import universal_capabilities as _uc
    moment = int(getattr(ctx, "now", 0) or
                 (now_fn() if now_fn is not None else time.time()))
    try:
        outcome = await _uc.execute_parameter_step(step, ctx, now=moment)
    except Exception:
        logger.warning(
            "[managed-directives] parameter step failed | directive=%s | "
            "step=%s", getattr(ctx, "directive_id", ""),
            getattr(ctx, "step_index", ""), exc_info=True)
        return {"ok": False, "reason": "parameter_step_failed"}
    if not isinstance(outcome, Mapping):
        return {"ok": False, "reason": "executor_error"}
    return dict(outcome)


async def _clear_parameter_effect(db, directive) -> None:
    """Remove the holder owned by a terminal parameter directive (idempotent)."""
    if directive is None or getattr(directive, "chat_id", None) is None:
        return
    steps = getattr(directive, "steps", ()) or ()
    if not any(str(step.get("action") or "") == "parameter"
               for step in steps if isinstance(step, Mapping)):
        return
    try:
        from services import param_overrides as _po
        await _po.clear_directive_for_chat(
            int(directive.chat_id), str(directive.directive_id or ""))
    except Exception:
        logger.warning(
            "[managed-directives] parameter holder cleanup failed | "
            "directive=%s", getattr(directive, "directive_id", ""),
            exc_info=True)


def _tool_output_text(output: str) -> str:
    """Full user-visible text of a canonical tool result, kept across steps."""
    raw = str(output or "")
    if not raw.strip():
        return ""
    if not raw.strip().startswith("{"):
        return raw
    try:
        payload = json.loads(raw.strip())
    except Exception:
        return raw
    if not isinstance(payload, Mapping):
        return raw
    parts: list[str] = []

    def _collect(value, depth=0):
        if depth > 4 or value is None:
            return
        if isinstance(value, str):
            if value.strip() and value.strip() not in parts:
                parts.append(value.strip())
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                _collect(item, depth + 1)
            return
        if isinstance(value, Mapping):
            for key in ("text", "content", "snippet", "summary", "message",
                        "result", "verdict", "description", "value", "label"):
                if key in value:
                    _collect(value.get(key), depth + 1)
    _collect(payload)
    return "\n".join(parts)


def build_tool_executor(tool_router, bot, *, sender=None, db=None, llm=None,
                        overrides=None, now_fn=None) -> Executor:
    """Build the production step executor over the existing ToolRouter.

    Tool steps dispatch through the same policy/grant hook as any other tool
    call (``authorization_ref`` is the directive grant). Delivery steps use
    the supplied server-side sender; the directive text is data, never a
    system prompt. ``behavior`` uses the existing chat-params personality
    overlay and ``loop`` the existing ``tool_loop.chat_with_tools``; both are
    optional dependencies and fail honestly when not wired.
    """

    async def _execute(step, ctx) -> dict:
        action = str(step.get("action") or "tool")
        if action == "noop":
            return {"ok": True, "result": {"noop": True, "ok": True}}
        if action == "deliver":
            if step.get("media") is not None:
                return await _deliver_media_step(
                    step, ctx, bot=bot, db=db, now_fn=now_fn)
            try:
                raw_text = resolve_step_value(step.get("text"), ctx)
                reply_to = _resolved_int(step.get("reply_to"), ctx)
            except _RefError as exc:
                return {"ok": False, "reason": exc.reason}
            if isinstance(raw_text, (list, tuple)):
                texts = [item for item in raw_text
                         if isinstance(item, str) and item.strip()]
                if len(texts) != len(raw_text) or not texts:
                    return {"ok": False,
                            "reason": REASON_DIRECTIVE_STEP_INVALID}
            elif isinstance(raw_text, str) and raw_text.strip():
                texts = [raw_text]
            else:
                return {"ok": False, "reason": REASON_DIRECTIVE_STEP_INVALID}
            if sender is None:
                return {"ok": False,
                        "reason": REASON_DIRECTIVE_DELIVERY_UNAVAILABLE}
            if ctx.chat_id is None:
                return {"ok": False,
                        "reason": REASON_DIRECTIVE_DELIVERY_UNAVAILABLE}
            if bool(getattr(ctx, "free_task", False)) and llm is not None:
                # R06: a scheduled free delivery is visible authorial speech.
                # Keep every deterministic reminder/message part as a
                # protected token so the active role can add commentary at
                # execution time without changing its content or time.
                try:
                    from services import prompt_composer as _pc
                    spoken_texts: list[str] = []
                    for part in texts:
                        template = _pc.ProtectedText(
                            part, protected=(part,), authorial=True)
                        spoken = await _pc.authorial_template(
                            chat_id=int(ctx.chat_id), llm=llm,
                            template=template,
                            instruction=("Коротко добавь авторский комментарий "
                                         "в действующей роли к этому "
                                         "напоминанию, сохранив его точный "
                                         "текст и время."),
                            situation=part, allow_commentary=True,
                            task_id="direct.writer")
                        spoken_texts.append(str(spoken or part))
                    texts = spoken_texts
                except Exception:      # pragma: no cover - exact text fallback
                    pass
            if reply_to is None:
                # The plan's confirmed reply target is the fallback; an
                # addressed participant is not silently dropped.
                reply_to = _int_or_none(
                    (ctx.targets or {}).get("reply_to_message_id"))
            # A multi-message batch is several external effects. Re-check the
            # durable cancel/stop/grant gate before EVERY send (the runner only
            # checked once before the executor), so a stop committed between
            # messages cannot leak the rest of the batch. The same helper also
            # persists the per-part cursor so a restart resumes, not repeats.
            gate = _step_live_gate(ctx, db=db, now_fn=now_fn)
            return await _deliver_parts(
                texts, ctx=ctx, sender=sender, reply_to=reply_to, gate=gate,
                thread_id=_event_thread_id(ctx))
        if action == "behavior":
            # POLICY-DEFAULT-DENY (2026-12-04 §10): re-check the durable
            # grant's explicit effect capability before live personality
            # mutation. Legacy rows created before this boundary are fenced
            # here too, not only at creation time.
            effect_reason = await _behavior_grant_problem(db, ctx)
            if effect_reason:
                logger.warning(
                    "[managed-directives] behavior effect unauthorized | "
                    "directive=%s | step=%s | reason=%s", ctx.directive_id,
                    ctx.step_index, effect_reason)
                return {"ok": False, "reason": effect_reason}
            _is_task_ctx = False
            try:
                from services import task_scope as _task_scope
                _is_task_ctx = _task_scope.is_task_directive_context(ctx)
                if _is_task_ctx:
                    _scope_decision = await _task_scope.authorize_directive_step(
                        ctx, "behavior", step)
                    if not _scope_decision.allowed:
                        return {"ok": False,
                                "reason": (_scope_decision.reason_code or
                                           "task_scope_denied")}
            except Exception:
                if _is_task_ctx:
                    return {"ok": False, "reason": "scope_unavailable"}
            return await _execute_behavior(
                step, ctx, overrides=overrides, now_fn=now_fn)
        if action == "moderation":
            return await _execute_moderation_step(
                step, ctx, db=db, bot=bot, sender=sender, now_fn=now_fn)
        if action == "loop":
            return await _execute_loop(
                step, ctx, tool_router=tool_router, bot=bot, llm=llm,
                sender=sender, db=db, now_fn=now_fn)
        if action == "parameter":
            return await _execute_parameter_step(step, ctx, now_fn=now_fn)
        if action != "tool":
            return {"ok": False,
                    "reason": REASON_DIRECTIVE_STEP_INVALID}
        tool = str(step.get("tool") or "").strip()
        if not tool:
            return {"ok": False, "reason": REASON_DIRECTIVE_STEP_INVALID}
        try:
            arguments = resolve_step_value(
                dict(step.get("arguments") or {}), ctx)
        except _RefError as exc:
            return {"ok": False, "reason": exc.reason}
        try:
            from services.tool_router import ToolContext
            # The directive's source text is the owner's real instruction; it
            # is the trusted turn signal the action policy uses to distinguish
            # a user-authorized step from an autonomous one.  It is not model
            # input and never comes from step arguments.
            _full_desc, _media_candidates, _native = \
                await _directive_media_context(ctx, db)
            tool_ctx = ToolContext(
                ctx.chat_id, ctx.source_text, bot=bot,
                user_id=ctx.owner_user_id,
                authorization_ref=ctx.grant_id,
                media_target_message_id=(_int_or_none(
                    ctx.event.get("message_id"))
                    if isinstance(ctx.event, Mapping) else None),
                message_thread_id=_event_thread_id(ctx),
                native_media=_native)
            try:
                from services import task_scope as _task_scope
                _task_scope.attach_directive_context(tool_ctx, ctx)
            except Exception:
                pass
            if _media_candidates:
                try:
                    setattr(tool_ctx, "available_media_refs",
                            list(_media_candidates))
                except Exception:
                    pass
            output = await tool_router.dispatch(
                tool, arguments, tool_ctx)
        except Exception:
            logger.warning(
                "[managed-directives] tool step failed | directive=%s | "
                "step=%s | tool=%s", ctx.directive_id, ctx.step_index, tool,
                exc_info=True)
            return {"ok": False, "reason": "tool_error"}
        ok = not (isinstance(output, str) and output.startswith("ОШИБКА"))
        reason = "" if ok else "tool_error"
        if ok and isinstance(output, str) and output.lstrip().startswith("{"):
            # Structured canonical tool denials/errors (scope revocation,
            # forbidden parameter, disabled capability) and media/tool
            # failures are a failed step, not a silent success.
            try:
                parsed = json.loads(output)
            except Exception:
                parsed = None
            if isinstance(parsed, Mapping):
                status = str(parsed.get("status") or "").strip().lower()
                if status in ("error", "failed", "denied", "disabled",
                              "skipped", "unavailable", "missing",
                              "pending", "no_text", "empty", "no_source",
                              "delivery_unknown"):
                    ok = False
                    reason = _clean(
                        parsed.get("reason") or status or "tool_error", 128)
        message_id = None
        receipt = getattr(tool_ctx, "action_delivery_receipt", None)
        if isinstance(receipt, Mapping):
            message_id = _int_or_none(receipt.get("tg_message_id"))
        result = {"tool": tool,
                  "output": (output or "")[:500],
                  "text": _tool_output_text(output or ""),
                  "message_id": message_id,
                  "ok": ok}
        artifact_facts = _tool_artifact_facts(tool_ctx, output or "")
        if artifact_facts:
            for key, value in artifact_facts.items():
                result[key] = value
        return {"ok": ok, "result": result,
                "reason": reason}

    return _execute


async def _behavior_grant_problem(db, ctx) -> str:
    """Durable grant must explicitly cover a live ``behavior`` effect."""
    grant = await _grants.get_grant(db, getattr(ctx, "grant_id", ""))
    if grant is None:
        return REASON_DIRECTIVE_GRANT_INVALID
    return _effect_grant_problem(grant, [{"action": "behavior"}])


async def _execute_behavior(step, ctx, *, overrides, now_fn=None) -> dict:
    """Set/clear the existing chat- or participant-scoped personality overlay."""
    if overrides is None:
        return {"ok": False, "reason": REASON_BEHAVIOR_UNAVAILABLE}
    if ctx.chat_id is None:
        return {"ok": False, "reason": REASON_BEHAVIOR_CHAT_REQUIRED}
    mode = str(step.get("mode") or "set")
    chat_id = int(ctx.chat_id)
    try:
        target_user_id = _resolved_int(step.get("target_user_id"), ctx)
    except _RefError as exc:
        return {"ok": False, "reason": exc.reason}
    if target_user_id is not None \
            and target_user_id != _int_or_none(
                (ctx.targets or {}).get("addressed_user_id")) \
            and str(_ref_source(step.get("target_user_id")) or "") \
            != "event.user_id":
        # The participant must be the plan's addressed user (or the actual
        # event author); an arbitrary id is a cross-participant escalation.
        return {"ok": False, "reason": REASON_BEHAVIOR_TARGET_DENIED}
    has_user_api = (hasattr(overrides, "get_for_user")
                    and hasattr(overrides, "apply_for_user")
                    and hasattr(overrides, "clear_for_user"))
    if target_user_id is not None and not has_user_api:
        # Never apply an addressed behavior to the whole chat.
        return {"ok": False, "reason": REASON_BEHAVIOR_SCOPE_UNAVAILABLE}

    async def _get():
        if target_user_id is not None:
            return await overrides.get_for_user(chat_id, target_user_id)
        return await overrides.get(chat_id)

    if mode == "clear":
        try:
            if target_user_id is not None:
                await overrides.clear_for_user(
                    chat_id, target_user_id, order_id=ctx.order_id or "",
                    directive_id=ctx.directive_id)
            else:
                await overrides.clear(
                    chat_id, order_id=ctx.order_id or "",
                    directive_id=ctx.directive_id)
        except Exception:
            logger.warning(
                "[managed-directives] behavior clear failed | directive=%s",
                ctx.directive_id, exc_info=True)
            return {"ok": False,
                    "reason": REASON_BEHAVIOR_STORE_UNAVAILABLE}
        return {"ok": True, "result": {"behavior": "clear",
                                       "target_user_id": target_user_id,
                                       "ok": True}}
    try:
        text = _resolved_str(step.get("text"), ctx)
        step_expires = _resolved_int(step.get("expires_at"), ctx)
    except _RefError as exc:
        return {"ok": False, "reason": exc.reason}
    bounds = [value for value in (step_expires, ctx.expires_at)
              if value is not None]
    if not bounds:
        return {"ok": False, "reason": REASON_BEHAVIOR_EXPIRY_REQUIRED}
    expires_at = min(int(value) for value in bounds)
    now = (now_fn or time.time)()
    if expires_at <= now:
        return {"ok": False, "reason": REASON_BEHAVIOR_EXPIRED}
    try:
        from services.shop_personality_session import (
            active_personality, compose_overlay, overlay_holders)
        current = await _get()
        active = active_personality(current, now=now)
        holders = overlay_holders(current, now=now)
        if active is not None:
            other = str(active.get("directive_id") or "")
            other_order = str(active.get("order_id") or "")
            ours = (other == ctx.directive_id) or (
                not other and other_order
                and other_order == str(ctx.order_id or ""))
            if not ours:
                # Only a *compatible shared behavior* overlay may coexist with
                # another order. The typed claim model already rejected
                # contradictory values before payment, so every order that
                # reaches execution is compatible; a paid personality overlay
                # is a different effect and is still never silently replaced.
                if str(active.get("source") or "") \
                        != "managed_directive_behavior":
                    return {"ok": False, "reason": REASON_BEHAVIOR_CONFLICT}
        holder = {
            "order_id": str(ctx.order_id or ""),
            "directive_id": str(ctx.directive_id or ""),
            "core_text": text,
            "expires_at": float(expires_at),
            "revision": int(ctx.revision or 1),
            "target_user_id": target_user_id,
            "source": "managed_directive_behavior",
        }
        class _OverlayConflict(Exception):
            pass

        class _OverlayExpired(Exception):
            pass

        # Refresh our own holder in place; keep every other independent
        # holder so one purchase's expiry/cancel cannot remove another's
        # still-purchased effect. The mutator is executed on every CAS retry
        # from the FRESH durable document, so an apply/apply or apply/clear
        # race neither drops a concurrent holder nor resurrects a cleared one.
        def mutate(current_raw):
            fresh_active = active_personality(current_raw, now=now)
            if fresh_active is not None:
                other = str(fresh_active.get("directive_id") or "")
                other_order = str(fresh_active.get("order_id") or "")
                ours = (other == ctx.directive_id) or (
                    not other and other_order
                    and other_order == str(ctx.order_id or ""))
                if not ours and str(fresh_active.get("source") or "") \
                        != "managed_directive_behavior":
                    raise _OverlayConflict()
            fresh_holders = [
                item for item in overlay_holders(current_raw, now=now)
                if not (str(item.get("order_id") or "") == holder["order_id"]
                        and str(item.get("directive_id") or "")
                        == holder["directive_id"])]
            fresh_holders.append(holder)
            document = compose_overlay(
                fresh_holders, now=now, chat_id=chat_id,
                source="managed_directive_behavior",
                target_user_id=target_user_id)
            if document is None:
                raise _OverlayExpired()
            return document

        mutated = (getattr(overrides, "apply_mutated_for_user", None)
                   if target_user_id is not None
                   else getattr(overrides, "apply_mutated", None))
        try:
            if callable(mutated):
                # Production CAS store: recompute on every fresh re-read.
                if target_user_id is not None:
                    applied = await mutated(chat_id, target_user_id, mutate)
                else:
                    applied = await mutated(chat_id, mutate)
            else:
                # Legacy/test double with a Mapping-only Protocol: compose
                # from the current read and apply the fixed document.
                document = mutate(current)
                if target_user_id is not None:
                    applied = await overrides.apply_for_user(
                        chat_id, target_user_id, document)
                else:
                    applied = await overrides.apply(chat_id, document)
        except _OverlayConflict:
            return {"ok": False, "reason": REASON_BEHAVIOR_CONFLICT}
        except _OverlayExpired:
            return {"ok": False, "reason": REASON_BEHAVIOR_EXPIRED}
        if not applied:
            return {"ok": False,
                    "reason": REASON_BEHAVIOR_STORE_UNAVAILABLE}
    except Exception:
        logger.warning(
            "[managed-directives] behavior set failed | directive=%s",
            ctx.directive_id, exc_info=True)
        return {"ok": False, "reason": REASON_BEHAVIOR_STORE_UNAVAILABLE}
    return {"ok": True, "result": {"behavior": "set",
                                   "expires_at": int(expires_at),
                                   "target_user_id": target_user_id,
                                   "ok": True}}


async def _finish_loop_delivery(step, ctx, *, sender, db, now_fn, text,
                                proxy=None, loop_ctx=None) -> dict:
    """Deliver a loop answer through the durable per-part delivery path.

    ``proxy`` is the loop's existing gate; when resuming after a restart the
    loop is not regenerated, so a lightweight gate over the same durable
    checks is built instead.
    """
    if sender is None or ctx.chat_id is None:
        return {"ok": False,
                "reason": REASON_DIRECTIVE_DELIVERY_UNAVAILABLE}
    reply_to = _int_or_none((ctx.targets or {}).get("reply_to_message_id"))
    if reply_to is None and loop_ctx is not None:
        receipt = getattr(loop_ctx, "action_delivery_receipt", None)
        if isinstance(receipt, Mapping):
            reply_to = _int_or_none(receipt.get("tg_message_id"))
    if proxy is None:
        instant = int(getattr(ctx, "now", 0) or 0)
        clock = (lambda: instant) if instant else now_fn
        proxy = _GatedLoopRouter(
            None, db=db, action_ref=(ctx.action_ref or ctx.action_key),
            scope_key=ctx.scope_key, grant_id=ctx.grant_id,
            grant_generation=ctx.grant_generation, expires_at=ctx.expires_at,
            expires_grace_seconds=int(
                getattr(ctx, "expires_grace_seconds", 0) or 0),
            directive_id=ctx.directive_id,
            directive_generation=ctx.directive_generation,
            directive_revision=ctx.directive_revision,
            declared_tools=frozenset(), now_fn=clock,
            deadline_clock=now_fn,
            free_task=bool(getattr(ctx, "free_task", False)),
            step_lease_guard=getattr(ctx, "lease_guard", None))
    # An explicit "each item in its own message" plan asks the loop to deliver
    # its final answer as a batch separated by blank lines. This is an explicit
    # plan flag, never an inference from the text.
    parts = [text]
    if bool(step.get("separate")):
        split = _split_separate_messages(text)
        if split:
            parts = split
    outcome = await _deliver_parts(
        parts, ctx=ctx, sender=sender, reply_to=reply_to, gate=proxy)
    if not outcome.get("ok"):
        delivery_reasons = {
            "delivery_failed", "delivery_unknown",
            "delivery_checkpoint_failed", REASON_DIRECTIVE_STEP_INVALID,
            REASON_DIRECTIVE_DELIVERY_UNAVAILABLE,
        }
        if str(outcome.get("reason") or "") not in delivery_reasons:
            # Preserve the loop step's existing blocked contract for a durable
            # gate refusal (stop/cancel/expiry/revocation) before any send.
            outcome = dict(outcome)
            outcome["reason"] = REASON_LOOP_DELIVERY_BLOCKED
        return outcome
    result = dict(outcome.get("result") or {})
    result.update({"tool": "loop", "output": text[:500]})
    return {"ok": True, "delivered": True, "result": result}


async def _execute_loop(step, ctx, *, tool_router, bot, llm, sender,
                        db=None, now_fn=None) -> dict:
    """Run the existing tool loop under a gated proxy and deliver once."""
    resume_text = None
    if isinstance(getattr(ctx, "resume_result", None), Mapping):
        candidate = ctx.resume_result.get("loop_text")
        if isinstance(candidate, str) and candidate.strip():
            resume_text = candidate.strip()
    if resume_text is not None:
        # Already generated in the interrupted attempt: never call the model
        # (and never pay for the generation) a second time.
        return await _finish_loop_delivery(
            step, ctx, sender=sender, db=db, now_fn=now_fn,
            text=resume_text)
    if llm is None or tool_router is None:
        return {"ok": False, "reason": REASON_LOOP_UNAVAILABLE}
    goal = str(step.get("goal") or "")
    declared = [str(name) for name in step.get("tools") or ()]
    if not goal.strip() or not declared:
        return {"ok": False, "reason": REASON_DIRECTIVE_STEP_INVALID}
    try:
        from services import tool_schemas
        image_on = False
        try:
            from services import image_generation
            image_on = bool(await image_generation.resolve_module_enabled(
                ctx.chat_id))
        except Exception:
            image_on = False
        schemas = await tool_schemas.active_tools_for_chat(
            ctx.chat_id, image_generation_enabled=image_on)
    except Exception:
        logger.warning("[managed-directives] loop tool catalogue failed | "
                       "directive=%s", ctx.directive_id, exc_info=True)
        return {"ok": False, "reason": REASON_LOOP_TOOLS_UNAVAILABLE}
    announced = {}
    safe_names = set(safe_loop_tool_names(schemas))
    for entry in schemas or ():
        function = entry.get("function") if isinstance(entry, Mapping) \
            else None
        if not isinstance(function, Mapping):
            continue
        name = str(function.get("name") or "")
        if name:
            announced[name] = entry
    if any(name not in safe_names or name not in announced
           for name in declared):
        return {"ok": False, "reason": REASON_LOOP_TOOL_FORBIDDEN}
    tools = [announced[name] for name in declared]
    _full_desc, _media_candidates, _native = \
        await _directive_media_context(ctx, db)
    data = _loop_data_block(ctx, media_candidates=_media_candidates)
    content = goal if not data else (goal + "\n\nДанные:\n" + data)
    # General user-visible confirmation contract for every durable loop:
    # authoritative ChatClock context + human wording rule (no per-phrase or
    # post-processing over free speech). Tools return a `confirmation` block
    # with checked human labels/dates; the model must not re-derive or leak
    # internal identifiers.
    try:
        from services import chat_clock
        import datetime as _dt
        instant = int(getattr(ctx, "now", 0) or 0)
        at_utc = (_dt.datetime.fromtimestamp(instant, tz=_dt.timezone.utc)
                  if instant else None)
        snap = await chat_clock.snapshot(ctx.chat_id, at_utc=at_utc)
        time_block = chat_clock.render_chat_time_context(
            snap, phase=chat_clock.PHASE_PLAN)
        if time_block:
            content = content + "\n\n" + time_block
    except Exception:
        pass
    content = content + (
        "\n\nПравила финального ответа пользователю:\n"
        "- Если результат изменения настройки или модуля содержит блок "
        "confirmation, используй только его человеческие формулировки "
        "(название настройки, что изменено, срок/условие, срок окончания и "
        "что восстановится автоматически). Даты, дни недели и длительность "
        "бери оттуда; не пересчитывай их самостоятельно.\n"
        "- Никогда не показывай пользователю внутренние ключи настроек, "
        "идентификаторы поручений, Unix-время, число секунд, английские "
        "служебные слова (chat/scope/override) и внутренние имена модулей; "
        "не называй имена служебных полей ответа.\n"
        "- Если меняешь или отменяешь настройку, назови её человеческое "
        "название и фактическое состояние после действия."
    )
    # R06: visible loop output is authorial speech.  Build the unified chat
    # personality snapshot at the moment the text is created (not at
    # scheduling time) through the existing composer; the durable goal,
    # confirmation rules, clock and delivery semantics remain user data.
    loop_system = ""
    try:
        from services import prompt_composer as _pc
        _loop_run_id = (
            "directive-loop:%s:%s:%s" % (
                ctx.action_key or ctx.directive_id, ctx.step_index,
                int(getattr(ctx, "now", 0) or 0)))
        loop_system, _loop_manifest = await _pc.compose_speech_system(
            chat_id=ctx.chat_id, writer="directive_loop",
            run_id=_loop_run_id, base_prompt="", base_source="code",
            profile=_pc.PROFILE_SPEECH_PLAIN, channel="plain",
            html_safe=False, include_mode_block=False, identity_text="",
            identity_skipped="duplicate_of_persona",
            plan_skip="no_l1_plan_in_genre",
            humor_skip="genre_argued_analysis", include_speech_base=True)
    except Exception:
        logger.warning("[managed-directives] loop speech compose failed — "
                       "base instruction only | directive=%s",
                       ctx.directive_id, exc_info=True)
        loop_system = ""
    messages = []
    if str(loop_system or "").strip():
        messages.append({"role": "system", "content": str(loop_system)})
    messages.append({"role": "user", "content": content})
    try:
        from services.tool_loop import chat_with_tools
        from services.tool_router import ToolContext
    except Exception:
        return {"ok": False, "reason": REASON_LOOP_UNAVAILABLE}
    loop_ctx = ToolContext(
        ctx.chat_id, ctx.source_text, bot=bot, user_id=ctx.owner_user_id,
        authorization_ref=ctx.grant_id,
        reply_to_message_id=_int_or_none(
            (ctx.targets or {}).get("reply_to_message_id")),
        message_thread_id=_event_thread_id(ctx),
        native_media=_native)
    try:
        from services import task_scope as _task_scope
        _task_scope.attach_directive_context(loop_ctx, ctx)
    except Exception:
        pass
    if _media_candidates:
        try:
            setattr(loop_ctx, "available_media_refs", list(_media_candidates))
        except Exception:
            pass
    # DEF-1: the loop gate must see the same bounded interval grace and the
    # same claimed-run instant as the runner/step gate. The executor's
    # ``now_fn`` is a wall clock and would re-expire a boundary occurrence the
    # runner just admitted (and is unrelated in tests with a pinned clock).
    instant = int(getattr(ctx, "now", 0) or 0)
    clock = (lambda: instant) if instant else now_fn
    proxy = _GatedLoopRouter(
        tool_router, db=db, action_ref=(ctx.action_ref or ctx.action_key),
        scope_key=ctx.scope_key, grant_id=ctx.grant_id,
        grant_generation=ctx.grant_generation, expires_at=ctx.expires_at,
        expires_grace_seconds=int(
            getattr(ctx, "expires_grace_seconds", 0) or 0),
        directive_id=ctx.directive_id,
        directive_generation=ctx.directive_generation,
        directive_revision=ctx.directive_revision,
        declared_tools=frozenset(declared), now_fn=clock,
        deadline_clock=now_fn,
        free_task=bool(getattr(ctx, "free_task", False)),
        step_lease_guard=getattr(ctx, "lease_guard", None))
    try:
        result = await chat_with_tools(
            llm, messages, tools=tools, router=proxy, ctx=loop_ctx,
            chat_id=ctx.chat_id,
            module=("free_task" if getattr(ctx, "free_task", False)
                    else "shop_task"),
            correlation_id=ctx.action_key)
    except _LoopBlocked as exc:
        return {"ok": False, "reason": exc.reason}
    except Exception:
        logger.warning("[managed-directives] loop failed | directive=%s | "
                       "step=%s", ctx.directive_id, ctx.step_index,
                       exc_info=True)
        return {"ok": False, "reason": REASON_LOOP_FAILED}
    text = str(result or "").strip()
    if not text:
        return {"ok": False, "reason": REASON_LOOP_EMPTY}
    if ctx.checkpoint is not None:
        try:
            if not await ctx.checkpoint({"loop_text": text}):
                return {"ok": False,
                        "reason": "delivery_checkpoint_failed"}
        except Exception:      # noqa: BLE001 — unrecorded generation stops
            logger.warning(
                "[managed-directives] loop text checkpoint failed | "
                "directive=%s | step=%s", ctx.directive_id, ctx.step_index,
                exc_info=True)
            return {"ok": False, "reason": "delivery_checkpoint_failed"}
    return await _finish_loop_delivery(
        step, ctx, sender=sender, db=db, now_fn=now_fn, text=text,
        proxy=proxy, loop_ctx=loop_ctx)


# ── runner ────────────────────────────────────────────────────────────────
class DirectiveRunner:
    """One scheduler worker; durable leases make concurrent runners safe."""

    def __init__(self, db, *, executor=None, worker_id: str | None = None,
                 lease_seconds: int = _DEFAULT_LEASE_SECONDS,
                 supervisor=None, job_store=None, settlement=None,
                 clock=None):
        self.db = db
        self.executor: Executor = executor or _default_executor
        self.worker_id = str(worker_id or ("directive-" + uuid.uuid4().hex))
        self.lease_seconds = max(1, int(lease_seconds))
        # Physical clock for lease renewal only. The run's logical ``now``
        # stays injectable for deterministic tests; a real long sequence must
        # renew its ownership against wall time, not its claim instant.
        self._lease_clock = clock or time.time
        # Existing concurrency/durable-job machinery; optional so focused
        # tests can drive one claim directly.
        self.supervisor = supervisor
        self.job_store = job_store
        # Optional outcome observer (product settlement, never a second
        # executor): invoked once per claimed directive after its durable
        # steps/state were written.
        self.settlement: Settlement | None = settlement

    async def _check_scope_stopped(self, scope_key: str) -> bool:
        try:
            return await _grants.is_stopped(self.db, scope_key)
        except Exception:
            return True

    async def _drop_global_event_occurrence(
            self, directive: ManagedDirective, *, reason: str, event_key,
            occurrence: int, step_index: int, now: int) -> bool:
        """Refuse one occurrence of a global event directive only.

        A chat-local stop must not stop a global rule for every chat: the
        whole triggering occurrence is dropped in one transaction (its claimed
        step and every later step settled ``skipped``, the occurrence counter
        advanced) and the directive stays ``active``. Mirrors the pre-step
        branch in ``run_claim``. Returns True when the caller must stop this
        run only.
        """
        if directive.chat_id is not None or not event_key:
            return False
        if await self._check_scope_stopped(_grants.SCOPE_GLOBAL):
            # The global scope itself is stopped: this is a genuine stop.
            return False
        dropped = await _drop_event_occurrence(
            self.db, directive, reason=reason, event_key=event_key,
            occurrence=occurrence, step_index=step_index, now=now)
        if dropped:
            _emit("step", directive, step_index=step_index,
                  state=STEP_SKIPPED, reason=reason)
        return True

    async def _claim_next(self, now: int):
        claims = await claim_due(
            self.db, now=now, worker_id=self.worker_id,
            lease_seconds=self.lease_seconds, limit=1)
        return claims[0] if claims else None

    async def _scheduled_misfire(self, directive: ManagedDirective, *,
                                 now: int) -> dict | None:
        """Missed-occurrence facts for a scheduled (non-event) trigger.

        ``at`` is never "missed" (§5.3): a one-off result stays relevant until
        its own ``expires_at``. Interval/calendar occurrences are missed once
        the *following* scheduled slot has arrived. The ``skip`` policy also
        has a bounded relevance window (SCHED-R1-01): a slot older than
        ``min(period, 1h)`` is skipped even before the following slot, so a
        morning alarm never runs at night. ``merge``/``run_late``/``catch_up``
        keep their contract-defined behaviour (one merged/late run or a full
        one-by-one catch-up); the window only decides irrelevance for skip.
        """
        trigger = directive.trigger
        if trigger.get("kind") not in (TRIGGER_INTERVAL, TRIGGER_CALENDAR):
            return None
        slot = _int_or_none(directive.next_due_at)
        if slot is None:
            return None
        anchor = _schedule_anchor(directive)
        policy = _calendar.misfire_policy(trigger)
        missed = _calendar.is_missed(
            trigger, now=now, next_due_at=int(slot), anchor=anchor)
        beyond_grace = _calendar.is_beyond_grace(
            trigger, now=now, scheduled_at=int(slot))
        if policy == _calendar.MISFIRE_SKIP:
            if not (missed or beyond_grace):
                return None
        elif not missed:
            return None
        missed_count = _calendar.count_missed(
            trigger, now=now, next_due_at=int(slot), anchor=anchor)
        return {"policy": policy, "missed_count": int(missed_count),
                "scheduled_at": int(slot),
                "lateness_seconds": _calendar.lateness_seconds(
                    now=now, scheduled_at=int(slot)),
                "beyond_grace": bool(beyond_grace)}

    async def _skip_misfire(self, directive: ManagedDirective, *,
                            misfire: Mapping, now: int
                            ) -> DirectiveRunResult:
        """``skip`` policy: no run, one honest audit, next future slot.

        ``run_count`` is unchanged (no occurrence executed), the lease is
        released in the same transaction, and the generation bump invalidates
        any stale claim.
        """
        next_due = _calendar.next_future_slot(
            directive.trigger, now=now, anchor=_schedule_anchor(directive))
        new_state = STATE_COMPLETED if next_due is None else STATE_ACTIVE

        async def op(conn):
            cursor = await conn.execute(
                "UPDATE %s SET state=?, next_due_at=?, "
                "generation=generation+1, lease_owner='', lease_until=NULL, "
                "updated_at=? WHERE directive_id=? AND generation=? "
                "AND state=? AND lease_owner=?" % ACTION_DIRECTIVES_TABLE,
                (new_state, next_due, now, directive.directive_id,
                 int(directive.generation), STATE_ACTIVE, self.worker_id))
            if int(cursor.rowcount or 0) != 1:
                return False
            await _audit(
                conn, directive_id=directive.directive_id,
                revision=directive.revision, action="misfire",
                state=new_state, reason="missed_slot_skipped",
                detail={"scheduled_at": int(misfire["scheduled_at"]),
                        "missed_count": int(misfire["missed_count"]),
                        "lateness_seconds": int(
                            misfire.get("lateness_seconds") or 0),
                        "beyond_grace": bool(
                            misfire.get("beyond_grace")),
                        "policy": "skip", "next_due_at": next_due}, ts=now)
            return True

        try:
            applied = await _write(self.db, op,
                                   op_name="directive_misfire_skip")
        except DirectiveStoreUnavailable:
            applied = False
        if not applied:
            await _release_lease(self.db, directive.directive_id,
                                 worker_id=self.worker_id, now=now)
            return DirectiveRunResult(
                False, directive_id=directive.directive_id,
                reason_code=REASON_DIRECTIVE_CAS_CONFLICT, blocked=True)
        _emit("misfire", directive, state=new_state,
              reason="missed_slot_skipped")
        return DirectiveRunResult(
            True, directive_id=directive.directive_id, state=new_state,
            steps_run=0, reason_code="misfire_skipped")

    async def _audit_misfire(self, directive: ManagedDirective, *,
                             misfire: Mapping, now: int) -> None:
        """Record a merged/late/catch-up occurrence (never a silent drop)."""
        policy = str(misfire["policy"])
        reason = "misfire_" + policy

        async def op(conn):
            await _audit(
                conn, directive_id=directive.directive_id,
                revision=directive.revision, action="misfire",
                state=directive.state, reason=reason,
                detail={"scheduled_at": int(misfire["scheduled_at"]),
                        "missed_count": int(misfire["missed_count"]),
                        "lateness_seconds": int(
                            misfire.get("lateness_seconds") or 0),
                        "beyond_grace": bool(
                            misfire.get("beyond_grace")),
                        "policy": policy}, ts=now)

        try:
            await _write(self.db, op, op_name="directive_misfire_audit")
        except DirectiveStoreUnavailable:
            logger.warning(
                "[managed-directives] misfire audit unavailable | "
                "directive=%s | policy=%s", directive.directive_id, policy)

    async def run_once(self, *, now=None) -> DirectiveRunResult:
        ts = _now(now)
        claim = await self._claim_next(ts)
        if claim is None:
            try:
                from services import param_overrides as _po
                await _po.reconcile(self.db, now=ts)
            except Exception:
                logger.debug("[managed-directives] parameter reconcile "
                             "failed", exc_info=True)
            return DirectiveRunResult(True,
                                      reason_code=REASON_DIRECTIVE_NO_DUE)
        result = await self.run_claim(claim, now=ts)
        try:
            from services import param_overrides as _po
            await _po.reconcile(self.db, now=ts)
        except Exception:
            logger.debug("[managed-directives] parameter reconcile failed",
                         exc_info=True)
        return result

    async def run_claim(self, claim: Mapping, *, now=None
                        ) -> DirectiveRunResult:
        """Execute one durable claim, then let the product settle its outcome.

        The settlement observer runs even when the run ended in an early
        refund/expiry/stop branch, so a buyer-facing order never depends on a
        successful plan instead of a real execution.
        """
        directive_id = str(claim.get("directive_id") or "")
        try:
            result = await self._run_claim_inner(claim, now=now)
        except asyncio.CancelledError:
            raise
        except Exception:
            await self._settle_quiet(directive_id)
            raise
        await self._settle_quiet(directive_id)
        return result

    async def _settle_quiet(self, directive_id: str) -> None:
        handler = self.settlement or _DEFAULT_SETTLEMENT
        if handler is None or not directive_id:
            return
        try:
            directive = await get_directive(self.db, directive_id)
            if directive is None:
                return
            if directive.source_kind != SOURCE_SHOP_ORDER \
                    or not directive.order_id:
                return
            await handler(directive)
        except Exception:      # noqa: BLE001 — settlement never stops the queue
            logger.warning(
                "[managed-directives] settlement failed | directive=%s",
                directive_id, exc_info=True)

    async def _run_claim_inner(self, claim: Mapping, *, now=None
                               ) -> DirectiveRunResult:
        """The claim executor (durable steps/state only, no product logic)."""
        ts = _now(now)
        directive_id = claim["directive_id"]
        directive = await get_directive(self.db, directive_id)
        if directive is None or directive.state != STATE_ACTIVE \
                or int(directive.generation) != int(claim["generation"]):
            await _release_lease(self.db, directive_id,
                                 worker_id=self.worker_id, now=ts)
            return DirectiveRunResult(
                False, directive_id=directive_id,
                reason_code=REASON_DIRECTIVE_CAS_CONFLICT, blocked=True)
        if _run_expired(directive, now=ts):
            await expire_directive(
                self.db, directive_id,
                expected_generation=directive.generation,
                actor_source="scheduler", reason="expired", now=ts)
            await _release_lease(self.db, directive_id,
                                 worker_id=self.worker_id, now=ts)
            return DirectiveRunResult(False, directive_id=directive_id,
                                      state=STATE_EXPIRED,
                                      reason_code="expired")
        effective_chat = directive.chat_id
        event_key = None
        pending_event = None
        if directive.trigger.get("kind") == TRIGGER_EVENT:
            pending_event = await _next_pending_event(
                self.db, directive_id, revision=directive.revision)
            if pending_event is None:
                await _clear_due(self.db, directive_id,
                                 worker_id=self.worker_id, now=ts)
                return DirectiveRunResult(
                    True, directive_id=directive_id,
                    reason_code=REASON_DIRECTIVE_NO_DUE)
            event_key = pending_event["event_key"]
            if effective_chat is None:
                effective_chat = pending_event["chat_id"]
        effective_scope = (_normalize_scope_key(effective_chat)
                           if effective_chat is not None
                           else directive.scope_key)
        scope_stopped = await self._check_scope_stopped(effective_scope)
        if scope_stopped:
            global_stopped = await self._check_scope_stopped(
                _grants.SCOPE_GLOBAL)
            if (directive.chat_id is None and not global_stopped
                    and effective_chat is not None and event_key):
                # A chat-local stop drops this global directive's occurrence
                # for that chat only; the global rule itself stays active and
                # the next event starts a fresh chain at step 0.
                await _drop_event_occurrence(
                    self.db, directive, reason="emergency_stop",
                    event_key=event_key, occurrence=int(directive.run_count),
                    step_index=0, now=ts)
                await _release_lease(self.db, directive_id,
                                     worker_id=self.worker_id, now=ts)
                return DirectiveRunResult(
                    False, directive_id=directive_id,
                    state=STATE_ACTIVE, reason_code="emergency_stop",
                    blocked=True)
            await _stop_running_directive(
                self.db, directive, reason="emergency_stop", now=ts)
            await _release_lease(self.db, directive_id,
                                 worker_id=self.worker_id, now=ts)
            return DirectiveRunResult(False, directive_id=directive_id,
                                      state=STATE_STOPPED,
                                      reason_code="emergency_stop",
                                      blocked=True)
        if pending_event is not None and effective_chat is not None:
            event_message_id = _int_or_none(pending_event.get("message_id"))
            if event_message_id is not None \
                    and await source_message_deletion_required(
                        self.db, chat_id=int(effective_chat),
                        message_id=int(event_message_id)):
                dropped = await _drop_event_occurrence(
                    self.db, directive, reason="source_message_deleted",
                    event_key=event_key, occurrence=int(directive.run_count),
                    step_index=0, now=ts, event_state="skipped")
                await _release_lease(self.db, directive_id,
                                     worker_id=self.worker_id, now=ts)
                if dropped:
                    return DirectiveRunResult(
                        True, directive_id=directive_id,
                        state=STATE_ACTIVE, steps_run=0,
                        reason_code="source_message_deleted")
        # SHOP-SCHEDULE-CALENDAR-01 §9 (R2): decide the missed/skip policy
        # only after the durable stop check, so an emergency stop (or a
        # chat-local stop) always wins and a stopped schedule is never
        # advanced. ``skip`` settles here (no step rows, run_count
        # unchanged); merge/late/catch-up run once with durable audit + ctx.
        misfire = await self._scheduled_misfire(directive, now=ts)
        if misfire is not None \
                and misfire["policy"] == _calendar.MISFIRE_SKIP:
            return await self._skip_misfire(directive, misfire=misfire,
                                            now=ts)
        if misfire is not None:
            await self._audit_misfire(directive, misfire=misfire, now=ts)
        _emit("started", directive, state=STATE_ACTIVE)
        steps_run = 0
        free_outcome_unknown = False
        occurrence = int(directive.run_count)
        is_free_directive = str(directive.source_kind) == SOURCE_FREE
        for step_index in range(len(directive.steps)):
            # Re-read through a separate short read: lifecycle operations and
            # the previous step may have changed the directive.
            directive = await get_directive(self.db, directive_id)
            if directive is None or directive.state != STATE_ACTIVE:
                break
            if int(directive.generation) != int(claim["generation"]) \
                    or int(directive.revision) != int(claim["revision"]) \
                    or int(directive.run_count) != occurrence:
                break
            if _run_expired(directive, now=ts):
                await expire_directive(
                    self.db, directive_id,
                    expected_generation=directive.generation,
                    actor_source="scheduler", reason="expired", now=ts)
                break
            if pending_event is not None and effective_chat is not None:
                event_message_id = _int_or_none(
                    pending_event.get("message_id"))
                if event_message_id is not None \
                        and await source_message_deletion_required(
                            self.db, chat_id=int(effective_chat),
                            message_id=int(event_message_id)):
                    if await _drop_event_occurrence(
                            self.db, directive,
                            reason="source_message_deleted",
                            event_key=event_key or "",
                            occurrence=occurrence, step_index=step_index,
                            now=ts, event_state="skipped"):
                        break
            existing = await get_step(
                self.db, directive_id, revision=directive.revision,
                occurrence=occurrence, step_index=step_index)
            if existing is not None \
                    and str(existing.get("state") or "") in STEP_TERMINAL:
                continue
            step = directive.steps[step_index]
            action_key = "md1:%s:%s:%s:%s" % (
                directive_id, directive.revision, occurrence, step_index)
            claimed, reason, _ = await claim_step(
                self.db, directive_id=directive_id,
                expected_generation=directive.generation,
                expected_revision=directive.revision,
                occurrence=occurrence, step_index=step_index,
                action_key=action_key, worker_id=self.worker_id,
                lease_seconds=self.lease_seconds, now=ts,
                free_task=is_free_directive)
            if not claimed:
                if reason in STEP_TERMINAL:
                    continue
                if reason in (REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN,
                              REASON_DIRECTIVE_STEP_ALREADY_APPLIED):
                    # Recovery read the journal in the claim transaction: a
                    # previous worker already crossed the effect boundary (or
                    # its outcome is ambiguous). Never run the executor here;
                    # reconcile the durable step from the observed marker.
                    reconcile_state = (
                        STEP_DONE
                        if reason == REASON_DIRECTIVE_STEP_ALREADY_APPLIED
                        else STEP_UNKNOWN)
                    completed = await complete_step(
                        self.db, directive_id=directive_id,
                        expected_generation=directive.generation,
                        expected_revision=directive.revision,
                        occurrence=occurrence, step_index=step_index,
                        step_state=reconcile_state,
                        reason=(reason if reconcile_state == STEP_UNKNOWN
                                else "effect_already_applied"),
                        event_key=event_key, now=ts,
                        allow_stale_lease=True)
                    if not completed.ok:
                        break
                    if reconcile_state == STEP_UNKNOWN:
                        free_outcome_unknown = True
                    steps_run += 1
                    if not completed.directive or \
                            completed.directive.state != STATE_ACTIVE:
                        break
                    continue
                break
            # Re-read the claimed row: a previous attempt may have left durable
            # per-part progress (resume) while this worker only has the stale
            # pre-claim snapshot. The row is now owned by this worker.
            current_step = await get_step(
                self.db, directive_id, revision=directive.revision,
                occurrence=occurrence, step_index=step_index)
            prior_result = current_step.get("result") if isinstance(
                current_step, Mapping) else {}
            if not isinstance(prior_result, Mapping):
                prior_result = {}
            resume = _delivery_resume_state(step, prior_result)
            if await self._check_scope_stopped(effective_scope):
                if await self._drop_global_event_occurrence(
                        directive, reason="emergency_stop",
                        event_key=event_key, occurrence=occurrence,
                        step_index=step_index, now=ts):
                    break
                await complete_step(
                    self.db, directive_id=directive_id,
                    expected_generation=directive.generation,
                    expected_revision=directive.revision,
                    occurrence=occurrence, step_index=step_index,
                    step_state=STEP_SKIPPED, reason="emergency_stop",
                    event_key=event_key, now=ts,
                    expected_worker_id=(self.worker_id
                                        if is_free_directive else None))
                await _stop_running_directive(
                    self.db, directive, reason="emergency_stop", now=ts)
                break
            if str(directive.source_kind) == SOURCE_FREE:
                # ── FREE-TASK-EXECUTION-01: grantless branch ──────────────
                # No paid/sensitive authority exists to check or consume. The
                # durable step row + delivery cursor are the idempotency
                # boundary; directive liveness/expiry and the emergency stop
                # above remain authoritative. A failure/partial delivery is
                # recorded as unknown by the shared completion path.
                if await self._check_scope_stopped(effective_scope):
                    await complete_step(
                        self.db, directive_id=directive_id,
                        expected_generation=directive.generation,
                        expected_revision=directive.revision,
                        occurrence=occurrence, step_index=step_index,
                        step_state=STEP_SKIPPED, reason="emergency_stop",
                        event_key=event_key, now=ts,
                        expected_worker_id=self.worker_id)
                    await _stop_running_directive(
                        self.db, directive, reason="emergency_stop", now=ts)
                    break
                fresh = await get_directive(self.db, directive_id)
                if fresh is None or fresh.state != STATE_ACTIVE \
                        or int(fresh.generation) != int(directive.generation) \
                        or int(fresh.revision) != int(directive.revision) \
                        or int(fresh.run_count) != occurrence:
                    await complete_step(
                        self.db, directive_id=directive_id,
                        expected_generation=directive.generation,
                        expected_revision=directive.revision,
                        occurrence=occurrence, step_index=step_index,
                        step_state=STEP_SKIPPED,
                        reason=REASON_DIRECTIVE_CHANGED,
                        event_key=event_key, now=ts,
                        expected_worker_id=self.worker_id)
                    break
                marked, mark_reason = await mark_step_attempt_result(
                    self.db, directive_id=directive_id,
                    expected_revision=directive.revision,
                    occurrence=occurrence, step_index=step_index,
                    action_key=action_key, worker_id=self.worker_id, now=ts)
                if not marked:
                    if mark_reason == REASON_DIRECTIVE_STORE_UNAVAILABLE:
                        # Transient storage failure: do not complete the step
                        # and do not write a false outcome. Release this
                        # worker's lease (best effort) so the directive stays
                        # retryable; no user-visible effect was produced.
                        await release_step_lease(
                            self.db, directive_id=directive_id,
                            expected_revision=directive.revision,
                            occurrence=occurrence, step_index=step_index,
                            worker_id=self.worker_id, now=ts)
                    # Foreign owner/terminal row: write NOTHING. The real owner
                    # (or the next stale-lease recovery) decides the outcome.
                    break
                if await self._check_scope_stopped(effective_scope):
                    await complete_step(
                        self.db, directive_id=directive_id,
                        expected_generation=directive.generation,
                        expected_revision=directive.revision,
                        occurrence=occurrence, step_index=step_index,
                        step_state=STEP_SKIPPED, reason="emergency_stop",
                        event_key=event_key, now=ts,
                        expected_worker_id=self.worker_id)
                    await _stop_running_directive(
                        self.db, directive, reason="emergency_stop", now=ts)
                    break

                async def _free_checkpoint(payload):
                    return await _write_step_progress(
                        self.db, directive_id=directive_id,
                        expected_generation=directive.generation,
                        expected_revision=directive.revision,
                        occurrence=occurrence, step_index=step_index,
                        worker_id=self.worker_id,
                        lease_seconds=self.lease_seconds,
                        payload=payload, now=ts,
                        lease_now=self._lease_clock())

                async def _free_lease_guard():
                    return await renew_step_lease(
                        self.db, directive_id=directive_id,
                        expected_generation=directive.generation,
                        expected_revision=directive.revision,
                        occurrence=occurrence, step_index=step_index,
                        worker_id=self.worker_id,
                        lease_seconds=self.lease_seconds, now=ts,
                        lease_now=self._lease_clock())

                free_ctx = DirectiveStepContext(
                    directive_id=directive_id, revision=directive.revision,
                    occurrence=occurrence, step_index=step_index,
                    scope_key=effective_scope, chat_id=effective_chat,
                    owner_user_id=directive.owner_user_id,
                    grant_id="", action_key=action_key, action_ref="",
                    targets=dict(directive.targets),
                    source_text=directive.source_text,
                    event=_event_projection(pending_event),
                    step_results=await _prior_step_results(
                        self.db, directive_id, revision=directive.revision,
                        occurrence=occurrence, before_index=step_index),
                    order_id=str(directive.order_id or ""),
                    obligation_id=str(directive.obligation_id or ""),
                    directive_chat_id=directive.chat_id,
                    expires_at=directive.expires_at,
                    condition=(dict(_trigger_condition(directive.trigger))
                               if _trigger_condition(directive.trigger)
                               is not None else None),
                    expires_grace_seconds=_schedule_expiry_grace(directive),
                    grant_generation=0,
                    directive_generation=directive.generation,
                    directive_revision=directive.revision,
                    scheduled_at=int(_int_or_none(
                        directive.next_due_at) or 0),
                    missed_count=int((misfire or {}).get("missed_count") or 0),
                    misfire=str((misfire or {}).get("policy") or ""),
                    now=int(ts),
                    # The delivery cursor is the exactly-once boundary: a
                    # confirmed part is never re-sent, an in-flight part
                    # resolves as an honest unknown.
                    resume_result=(dict(prior_result) if prior_result else None),
                    checkpoint=_free_checkpoint, free_task=True,
                    lease_guard=_free_lease_guard)
                try:
                    # The heartbeat covers the LLM-generation phase (no
                    # per-tool hook there); every tool dispatch and every
                    # delivery part additionally calls the same guard.
                    async with step_lease_heartbeat(
                            _free_lease_guard,
                            lease_seconds=self.lease_seconds):
                        outcome = await self.executor(step, free_ctx)
                    if not isinstance(outcome, Mapping):
                        outcome = {"ok": False, "reason": "executor_error"}
                except asyncio.CancelledError:
                    raise
                except BaseException:
                    logger.warning(
                        "[managed-directives] free executor raised | "
                        "directive=%s | step=%s", directive_id, step_index,
                        exc_info=True)
                    outcome = {"ok": False, "reason": "executor_error"}
                ok = bool(outcome.get("ok"))
                reason = _clean(outcome.get("reason") or "step_failed", 128)
                outcome_unknown = bool(outcome.get("outcome_unknown")) or (
                    not ok and reason in ("delivery_unknown",
                                          REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN))
                if (not ok and not outcome_unknown
                        and reason == "source_message_deleted"):
                    step_state = STEP_SKIPPED
                else:
                    step_state = (STEP_UNKNOWN if outcome_unknown else
                                  (STEP_DONE if ok else STEP_FAILED))
                result = outcome.get("result")
                if not isinstance(result, Mapping):
                    result = {}
                completed = await complete_step(
                    self.db, directive_id=directive_id,
                    expected_generation=directive.generation,
                    expected_revision=directive.revision,
                    occurrence=occurrence, step_index=step_index,
                    step_state=step_state, reason="" if ok else reason,
                    result=dict(result), event_key=event_key, now=ts,
                    expected_worker_id=self.worker_id)
                if not completed.ok:
                    break
                steps_run += 1
                if ok and bool(outcome.get("delivered")):
                    _emit("delivered", completed.directive,
                          step_index=step_index, state=STEP_DONE)
                if not completed.directive or \
                        completed.directive.state != STATE_ACTIVE:
                    break
                continue
            action_ref = "md1-%s-%s-%s" % (
                directive_id, occurrence, step_index)
            try:
                await _grants.register_managed_action(
                    self.db, action_ref=action_ref,
                    grant_id=directive.grant_id,
                    scope_key=effective_scope,
                    generation=directive.grant_generation, now=ts)
                await _grants.mark_managed_action_running(
                    self.db, action_ref, now=ts)
                gate_ok, gate_reason = await _grants.managed_action_gate(
                    self.db, action_ref, scope_key=effective_scope)
            except Exception:
                gate_ok, gate_reason = False, \
                    _grants.REASON_GRANT_STORE_UNAVAILABLE
            if not gate_ok:
                if gate_reason in (_grants.REASON_GRANT_EMERGENCY_STOP,
                                   _grants.REASON_MANAGED_ACTION_CANCELLED):
                    if await self._drop_global_event_occurrence(
                            directive, reason=gate_reason,
                            event_key=event_key, occurrence=occurrence,
                            step_index=step_index, now=ts):
                        break
                    await complete_step(
                        self.db, directive_id=directive_id,
                        expected_generation=directive.generation,
                        expected_revision=directive.revision,
                        occurrence=occurrence, step_index=step_index,
                        step_state=STEP_SKIPPED,
                        reason=gate_reason, event_key=event_key, now=ts)
                    await _stop_running_directive(
                        self.db, directive, reason=gate_reason, now=ts)
                else:
                    await complete_step(
                        self.db, directive_id=directive_id,
                        expected_generation=directive.generation,
                        expected_revision=directive.revision,
                        occurrence=occurrence, step_index=step_index,
                        step_state=STEP_FAILED, reason=gate_reason,
                        event_key=event_key, now=ts)
                break
            grant_ok, grant_reason = await _grants.check_generation(
                self.db, directive.grant_id, directive.grant_generation,
                now=ts)
            if not grant_ok:
                await _finish_action(self.db, action_ref, ok=False, now=ts)
                await complete_step(
                    self.db, directive_id=directive_id,
                    expected_generation=directive.generation,
                    expected_revision=directive.revision,
                    occurrence=occurrence, step_index=step_index,
                    step_state=STEP_FAILED, reason=grant_reason,
                    event_key=event_key, now=ts)
                break
            consume = await _grants.consume_for_action(
                self.db, directive.grant_id, action_key, now=ts)
            if consume.already_consumed and resume is None:
                # Consumed by an earlier attempt (restart, expired step lease
                # or an overlapping worker): the external effect may already
                # have happened. Never call the executor again; resolve the
                # step to an honest unknown outcome and let the directive's
                # stop_on_failure policy decide whether the chain continues.
                await _finish_action(self.db, action_ref, ok=False, now=ts)
                resolved = await complete_step(
                    self.db, directive_id=directive_id,
                    expected_generation=directive.generation,
                    expected_revision=directive.revision,
                    occurrence=occurrence, step_index=step_index,
                    step_state=STEP_UNKNOWN,
                    reason=REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN,
                    event_key=event_key, now=ts)
                if resolved.ok and resolved.directive is not None \
                        and resolved.directive.state == STATE_ACTIVE:
                    continue
                break
            if not consume.ok and not consume.already_consumed:
                await _finish_action(self.db, action_ref, ok=False, now=ts)
                await complete_step(
                    self.db, directive_id=directive_id,
                    expected_generation=directive.generation,
                    expected_revision=directive.revision,
                    occurrence=occurrence, step_index=step_index,
                    step_state=STEP_FAILED,
                    reason=(consume.reason_code or "grant_denied"),
                    event_key=event_key, now=ts)
                break
            # Final directive/CAS check before the external side effect.
            fresh = await get_directive(self.db, directive_id)
            if fresh is None or fresh.state != STATE_ACTIVE \
                    or int(fresh.generation) != int(directive.generation) \
                    or int(fresh.revision) != int(directive.revision) \
                    or int(fresh.run_count) != occurrence:
                await _finish_action(self.db, action_ref, ok=False, now=ts)
                await complete_step(
                    self.db, directive_id=directive_id,
                    expected_generation=directive.generation,
                    expected_revision=directive.revision,
                    occurrence=occurrence, step_index=step_index,
                    step_state=STEP_SKIPPED,
                    reason=REASON_DIRECTIVE_CHANGED, event_key=event_key,
                    now=ts)
                break
            # Decision is already durable (the grant usage row); write the
            # attempt marker on the step before the external side effect.
            await _mark_step_attempt(
                self.db, directive_id=directive_id,
                expected_revision=directive.revision,
                occurrence=occurrence, step_index=step_index,
                action_key=action_key, worker_id=self.worker_id, now=ts)
            # The marker above is an awaited write: an emergency stop (or a
            # grant revocation) may commit while it runs. Re-check the durable
            # guards immediately before the effect so a stop committed first
            # always wins; a refusal never reaches the executor.
            stopped_now = await self._check_scope_stopped(effective_scope)
            if stopped_now:
                gate_ok = False
                gate_reason = _grants.REASON_GRANT_EMERGENCY_STOP
            else:
                try:
                    gate_ok, gate_reason = await _grants.managed_action_gate(
                        self.db, action_ref, scope_key=effective_scope)
                except Exception:
                    gate_ok, gate_reason = False, \
                        _grants.REASON_GRANT_STORE_UNAVAILABLE
            if gate_ok:
                try:
                    grant_ok, grant_reason = await _grants.check_generation(
                        self.db, directive.grant_id,
                        directive.grant_generation, now=ts)
                except Exception:
                    grant_ok, grant_reason = False, \
                        _grants.REASON_GRANT_STORE_UNAVAILABLE
            else:
                grant_ok, grant_reason = False, gate_reason
            if not gate_ok or not grant_ok:
                refusal = gate_reason if not gate_ok else grant_reason
                await _finish_action(self.db, action_ref, ok=False, now=ts)
                if refusal in (_grants.REASON_GRANT_EMERGENCY_STOP,
                               _grants.REASON_MANAGED_ACTION_CANCELLED):
                    if await self._drop_global_event_occurrence(
                            directive, reason=refusal, event_key=event_key,
                            occurrence=occurrence, step_index=step_index,
                            now=ts):
                        break
                    await _stop_running_directive(
                        self.db, directive, reason=refusal, now=ts)
                else:
                    await complete_step(
                        self.db, directive_id=directive_id,
                        expected_generation=directive.generation,
                        expected_revision=directive.revision,
                        occurrence=occurrence, step_index=step_index,
                        step_state=STEP_FAILED, reason=refusal,
                        event_key=event_key, now=ts)
                break
            async def _checkpoint(payload):
                return await _write_step_progress(
                    self.db, directive_id=directive_id,
                    expected_generation=directive.generation,
                    expected_revision=directive.revision,
                    occurrence=occurrence, step_index=step_index,
                    worker_id=self.worker_id,
                    lease_seconds=self.lease_seconds,
                    payload=payload, now=ts,
                    lease_now=self._lease_clock())

            ctx = DirectiveStepContext(
                directive_id=directive_id, revision=directive.revision,
                occurrence=occurrence, step_index=step_index,
                scope_key=effective_scope, chat_id=effective_chat,
                owner_user_id=directive.owner_user_id,
                grant_id=directive.grant_id, action_key=action_key,
                action_ref=action_ref,
                targets=dict(directive.targets),
                source_text=directive.source_text,
                event=_event_projection(pending_event),
                step_results=await _prior_step_results(
                    self.db, directive_id, revision=directive.revision,
                    occurrence=occurrence, before_index=step_index),
                order_id=str(directive.order_id or ""),
                obligation_id=str(directive.obligation_id or ""),
                directive_chat_id=directive.chat_id,
                expires_at=directive.expires_at,
                condition=(dict(_trigger_condition(directive.trigger))
                           if _trigger_condition(directive.trigger)
                           is not None else None),
                expires_grace_seconds=_schedule_expiry_grace(directive),
                grant_generation=directive.grant_generation,
                directive_generation=directive.generation,
                directive_revision=directive.revision,
                scheduled_at=int(_int_or_none(directive.next_due_at) or 0),
                missed_count=int((misfire or {}).get("missed_count") or 0),
                misfire=str((misfire or {}).get("policy") or ""),
                now=int(ts),
                resume_result=(prior_result if resume is not None else None),
                checkpoint=_checkpoint)
            try:
                outcome = await self.executor(step, ctx)
                if not isinstance(outcome, Mapping):
                    outcome = {"ok": False, "reason": "executor_error"}
            except BaseException:
                logger.warning(
                    "[managed-directives] executor raised | directive=%s | "
                    "step=%s", directive_id, step_index, exc_info=True)
                outcome = {"ok": False, "reason": "executor_error"}
            ok = bool(outcome.get("ok"))
            await _finish_action(self.db, action_ref, ok=ok, now=ts)
            reason = _clean(outcome.get("reason") or "step_failed", 128)
            # A partial external effect (some messages already sent, a later
            # send/stop failed) is durable-unknown regardless of the plan's
            # ``stop_on_failure``: ``complete_step`` then persists
            # ``_outcome_unknown`` so settlement requires attention and never
            # auto-refunds a partially delivered order.
            outcome_unknown = bool(outcome.get("outcome_unknown")) or (
                not ok and reason in ("delivery_unknown",
                                      REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN))
            explicit_step_state = str(outcome.get("step_state") or "")
            if explicit_step_state == STEP_SKIPPED or (
                    not ok and not outcome_unknown
                    and reason == "source_message_deleted"):
                step_state = STEP_SKIPPED
            elif outcome_unknown:
                step_state = STEP_UNKNOWN
            else:
                step_state = STEP_DONE if ok else STEP_FAILED
            result = outcome.get("result")
            if not isinstance(result, Mapping):
                result = {}
            completed = await complete_step(
                self.db, directive_id=directive_id,
                expected_generation=directive.generation,
                expected_revision=directive.revision,
                occurrence=occurrence, step_index=step_index,
                step_state=step_state,
                reason="" if ok else reason,
                result=dict(result), event_key=event_key, now=ts,
                terminal_failure=bool(outcome.get("permanent_failure")),
                retry_at=_int_or_none(outcome.get("retry_at")))
            if not completed.ok:
                break
            steps_run += 1
            if ok and bool(outcome.get("delivered")):
                _emit("delivered", completed.directive,
                      step_index=step_index, state=STEP_DONE)
            if not completed.directive or \
                    completed.directive.state != STATE_ACTIVE:
                break
        final = await get_directive(self.db, directive_id)
        await _release_lease(self.db, directive_id,
                             worker_id=self.worker_id, now=ts)
        final_state = final.state if final else ""
        blocked = final_state == STATE_STOPPED
        reason_code = ("emergency_stop" if blocked else
                       (REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN
                        if free_outcome_unknown else ""))
        return DirectiveRunResult(
            True, directive_id=directive_id, state=final_state,
            steps_run=steps_run, reason_code=reason_code, blocked=blocked)

    async def _execute_claims(self, claims, *, now: int
                              ) -> list[DirectiveRunResult]:
        if self.supervisor is None:
            results: list[DirectiveRunResult] = []
            for claim in claims:
                try:
                    results.append(await self.run_claim(claim, now=now))
                except Exception:
                    logger.warning(
                        "[managed-directives] claim failed | directive=%s",
                        claim.get("directive_id"), exc_info=True)
                    await _release_lease(
                        self.db, claim["directive_id"],
                        worker_id=self.worker_id, now=now)
                    results.append(DirectiveRunResult(
                        False, directive_id=claim["directive_id"],
                        reason_code="directive_job_error"))
            return results

        from services.task_supervisor import KIND_IMPORTANT

        async def _run(claim):
            holder: dict[str, DirectiveRunResult] = {}

            async def _job():
                holder["result"] = await self.run_claim(claim, now=now)
                return None

            try:
                await self.supervisor.run(
                    _job, owner="managed_directives", kind=KIND_IMPORTANT,
                    coalesce_key="md1:%s:%s:%s" % (
                        claim["directive_id"], claim["generation"],
                        claim["revision"]),
                    job_store=self.job_store, emit_event=False)
            except Exception:
                logger.warning(
                    "[managed-directives] supervisor job failed | "
                    "directive=%s", claim.get("directive_id"),
                    exc_info=True)
                await _release_lease(
                    self.db, claim["directive_id"],
                    worker_id=self.worker_id, now=now)
                return DirectiveRunResult(
                    False, directive_id=claim["directive_id"],
                    reason_code="directive_job_error")
            return holder.get("result") or DirectiveRunResult(
                False, directive_id=claim["directive_id"],
                reason_code="directive_job_error")

        gathered = await asyncio.gather(
            *(_run(claim) for claim in claims), return_exceptions=True)
        results = []
        for item in gathered:
            if isinstance(item, DirectiveRunResult):
                results.append(item)
            elif isinstance(item, BaseException):
                logger.warning("[managed-directives] run_due task failed",
                               exc_info=item)
        return results

    async def run_directive(self, directive_id, *, now=None
                            ) -> DirectiveRunResult:
        """Claim and execute one specific due directive immediately.

        The atomic lease claim is the same one ``claim_due`` uses, so the
        background tick cannot run the occurrence concurrently. No second
        runner/scheduler is created; this is only an in-turn entry to the
        existing directive executor.
        """
        ts = _now(now)
        claim = await claim_directive(
            self.db, directive_id, now=ts, worker_id=self.worker_id,
            lease_seconds=self.lease_seconds)
        if claim is None:
            return DirectiveRunResult(
                False, directive_id=str(directive_id or ""),
                reason_code=REASON_DIRECTIVE_NO_DUE)
        return await self.run_claim(claim, now=ts)

    async def run_due(self, *, now=None, limit: int = 20
                      ) -> list[DirectiveRunResult]:
        ts = _now(now)
        remaining = max(1, int(limit))
        results: list[DirectiveRunResult] = []
        while remaining > 0:
            claims = await claim_due(
                self.db, now=ts, worker_id=self.worker_id,
                lease_seconds=self.lease_seconds, limit=remaining)
            if not claims:
                break
            remaining -= len(claims)
            results.extend(await self._execute_claims(claims, now=ts))
        try:
            from services import param_overrides as _po
            await _po.reconcile(self.db, now=ts)
        except Exception:
            logger.debug("[managed-directives] parameter reconcile failed",
                         exc_info=True)
        return results


async def _finish_action(db, action_ref: str, *, ok: bool, now=None) -> None:
    try:
        finisher = getattr(_grants, "finish_managed_action", None)
        if finisher is not None:
            await finisher(db, action_ref, state=("completed" if ok
                                                  else "failed"),
                           now=now)
    except Exception:
        logger.warning(
            "[managed-directives] managed action finish failed | action=%s",
            action_ref, exc_info=True)


# ── background scheduler (existing event loop; no second queue) ───────────
_scheduler_task: asyncio.Task | None = None
_scheduler_stop: asyncio.Event | None = None


async def recover_orphan_jobs(db) -> int:
    """Close durable run records left by a previous process.

    Directive state/leases are the execution source of truth; a stale
    ``task_jobs`` row from this feature must not stay 'running' and confuse
    the existing watchdog. This is startup-only and scoped by owner.
    """
    try:
        from services.task_supervisor import JOB_CANCELLED, TaskJobStore
        store = TaskJobStore(db)
        rows = await store.active()
        closed = 0
        for row in rows:
            if str(row.get("owner") or "") != "managed_directives":
                continue
            if await store.finish(
                    str(row.get("job_id") or ""), status=JOB_CANCELLED,
                    reason_code="directive_restart", recovery=True):
                closed += 1
        return closed
    except Exception:
        logger.warning("[managed-directives] orphan job recovery failed",
                       exc_info=True)
        return 0


def start_scheduler(db, *, executor=None, interval_seconds: float | None = None,
                    worker_id: str | None = None,
                    lease_seconds: int = _DEFAULT_LEASE_SECONDS,
                    settlement=None) -> bool:
    """Start the one directive tick loop (idempotent per process)."""
    global _scheduler_task, _scheduler_stop
    if _scheduler_task is not None and not _scheduler_task.done():
        return False
    _scheduler_stop = asyncio.Event()
    try:
        from services.task_supervisor import (TaskJobStore,
                                              get_task_supervisor)
        job_store = TaskJobStore(db)
        supervisor = get_task_supervisor()
    except Exception:      # pragma: no cover - defensive
        job_store = None
        supervisor = None
    runner = DirectiveRunner(db, executor=executor, worker_id=worker_id,
                             lease_seconds=lease_seconds,
                             supervisor=supervisor, job_store=job_store,
                             settlement=settlement)
    interval = float(interval_seconds or _SCHEDULER_INTERVAL_SECONDS)

    async def _loop():
        try:
            await recover_orphan_jobs(db)
        except Exception:
            logger.warning("[managed-directives] startup recovery failed",
                           exc_info=True)
        while not _scheduler_stop.is_set():
            delay = interval
            try:
                tick = _now()
                try:
                    from services import event_ingress as _ingress
                    if _ingress.configured():
                        await _ingress.drain_pending(db, now=tick)
                except Exception:
                    logger.debug("[managed-directives] ingress drain deferred",
                                 exc_info=True)
                await runner.run_due(now=tick, limit=20)
                await prune_event_dedup(db)
                # A final occurrence can have just its scheduled second to
                # run. Include slots crossed during this tick, but don't spin
                # on overdue or leased work already considered by run_due.
                cursor = await _conn_of(db).execute(
                    "SELECT MIN(next_due_at) FROM %s WHERE state=? "
                    "AND next_due_at>?" % ACTION_DIRECTIVES_TABLE,
                    (STATE_ACTIVE, tick))
                due = (await cursor.fetchone())[0]
                if due is not None:
                    delay = min(interval, max(0.0, due - time.time()))
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning(
                    "[managed-directives] scheduler tick failed — fail-open",
                    exc_info=True)
            try:
                await asyncio.wait_for(_scheduler_stop.wait(),
                                       timeout=delay)
            except asyncio.TimeoutError:
                pass

    _scheduler_task = asyncio.create_task(_loop(),
                                          name="managed-directives-scheduler")
    logger.info("[managed-directives] scheduler started | interval=%.1fs",
                interval)
    return True


async def stop_scheduler() -> None:
    global _scheduler_task, _scheduler_stop
    task, stop = _scheduler_task, _scheduler_stop
    _scheduler_task = None
    _scheduler_stop = None
    if stop is not None:
        stop.set()
    if task is not None and not task.done():
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task


def scheduler_running() -> bool:
    return _scheduler_task is not None and not _scheduler_task.done()


async def prune_event_dedup(db, *, now=None,
                            retention_seconds: int =
                            _EVENT_DEDUP_RETENTION_SECONDS) -> int:
    ts = _now(now)
    cutoff = ts - max(1, int(retention_seconds))

    async def op(conn):
        cursor = await conn.execute(
            "DELETE FROM %s WHERE created_at<? AND state<>'pending'" % (
                ACTION_DIRECTIVE_EVENTS_TABLE), (cutoff,))
        return int(cursor.rowcount or 0)

    try:
        return await _write(db, op, op_name="directive_prune_events")
    except DirectiveStoreUnavailable:
        return 0


__all__ = [
    "DIRECTIVES_SCHEMA_VERSION", "DIRECTIVES_MIGRATION_STEP_NAME",
    "ACTION_DIRECTIVES_TABLE", "ACTION_DIRECTIVE_STEPS_TABLE",
    "ACTION_DIRECTIVE_EVENTS_TABLE", "ACTION_DIRECTIVE_AUDIT_TABLE",
    "ACTION_DIRECTIVES_DDL_SQLITE", "ACTION_DIRECTIVES_INDEX_DDL",
    "STATE_ACTIVE", "STATE_PAUSED", "STATE_STOPPED", "STATE_CANCELLED",
    "STATE_EXPIRED", "STATE_COMPLETED", "STATE_FAILED", "DIRECTIVE_STATES",
    "TERMINAL_STATES", "LIVE_STATES", "STEP_PENDING", "STEP_RUNNING",
    "STEP_DONE", "STEP_FAILED", "STEP_SKIPPED", "STEP_UNKNOWN",
    "STEP_STATES", "STEP_TERMINAL", "TRIGGER_AT", "TRIGGER_INTERVAL",
    "TRIGGER_EVENT", "TRIGGER_CALENDAR", "TRIGGER_KINDS",
    "SOURCE_OWNER", "SOURCE_ADMIN",
    "SOURCE_SHOP_ORDER", "SOURCE_SESSION", "SOURCE_INTENT", "SOURCE_SYSTEM",
    "SOURCE_FREE", "SOURCE_KINDS", "MANAGED_DIRECTIVE_CAPABILITY",
    "MANAGED_BEHAVIOR_CAPABILITY", "PROTECTED_STEP_CAPABILITIES", "GRANT_KIND",
    "REASON_DIRECTIVE_TOOL_UNCLASSIFIED",
    "REASON_DIRECTIVE_EFFECT_UNAUTHORIZED",
    "REASON_DIRECTIVE_NOT_FOUND", "REASON_DIRECTIVE_INVALID",
    "REASON_DIRECTIVE_STORE_UNAVAILABLE", "REASON_DIRECTIVE_CAS_CONFLICT",
    "REASON_DIRECTIVE_STATE_INVALID", "REASON_DIRECTIVE_SCOPE_DENIED",
    "REASON_DIRECTIVE_GRANT_INVALID", "REASON_DIRECTIVE_GRANT_MISMATCH",
    "REASON_DIRECTIVE_SCOPE_STOPPED", "REASON_DIRECTIVE_UNBOUNDED",
    "REASON_DIRECTIVE_IDEMPOTENCY_CONFLICT", "REASON_DIRECTIVE_STEP_BUSY",
    "REASON_DIRECTIVE_STEP_INVALID", "REASON_DIRECTIVE_CHANGED",
    "REASON_DIRECTIVE_EXECUTOR_UNAVAILABLE",
    "REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN",
    "REASON_DIRECTIVE_DELIVERY_UNAVAILABLE", "REASON_DIRECTIVE_EVENT_INVALID",
    "REASON_DIRECTIVE_NO_DUE", "DirectiveStoreUnavailable",
    "REASON_DIRECTIVE_REF_INVALID", "REASON_DIRECTIVE_REF_UNAVAILABLE",
    "REASON_DIRECTIVE_REF_CHAT_MISMATCH", "REASON_BEHAVIOR_UNAVAILABLE",
    "REASON_BEHAVIOR_CHAT_REQUIRED", "REASON_BEHAVIOR_EXPIRY_REQUIRED",
    "REASON_BEHAVIOR_EXPIRED", "REASON_BEHAVIOR_CONFLICT",
    "REASON_BEHAVIOR_STORE_UNAVAILABLE", "REASON_LOOP_UNAVAILABLE",
    "REASON_BEHAVIOR_SCOPE_UNAVAILABLE", "REASON_BEHAVIOR_TARGET_DENIED",
    "REASON_LOOP_TOOL_FORBIDDEN", "REASON_LOOP_TOOLS_UNAVAILABLE",
    "REASON_LOOP_GATE_UNAVAILABLE", "REASON_LOOP_FAILED",
    "REASON_LOOP_EMPTY", "REASON_LOOP_DELIVERY_BLOCKED", "REF_KEY", "LOOP_FORBIDDEN_AUTH_CLASSES",
    "LOOP_FORBIDDEN_TOOLS", "is_safe_loop_tool", "is_free_loop_tool",
    "safe_loop_tool_names", "resolve_step_value",
    "REASON_DIRECTIVE_FREE_ACTION_INVALID",
    "REASON_DIRECTIVE_FREE_TOOL_FORBIDDEN",
    "ManagedDirective", "DirectiveResult", "DirectiveRunResult",
    "EventNotifyResult", "DirectiveStepContext", "init_schema",
    "ensure_event_content_schema",
    "get_directive", "get_directive_by_obligation_id",
    "create_directive", "create_free_directive",
    "update_directive", "set_retry_marker",
    "delivery_confirmed", "outcome_unknown", "promised_run_count",
    "completed_run_count", "requested_run_shortfall",
    "pause_directive", "resume_directive", "cancel_directive",
    "expire_directive", "complete_directive", "list_directives", "list_for_chat", "list_by_order",
    "list_by_obligation",
    "get_step",
    "claim_due", "claim_directive", "claim_step", "renew_step_lease",
    "release_step_lease", "step_lease_heartbeat", "complete_step",
    "mark_step_attempt_result",
    "event_matches", "semantic_event_matches",
    "notify_event", "build_tool_executor", "DirectiveRunner",
    "start_scheduler", "stop_scheduler", "scheduler_running",
    "recover_orphan_jobs", "prune_event_dedup", "behavior_targets",
]


# --- moderation support (approved 71d9340f) ---

REASON_DIRECTIVE_ALREADY_TARGET = "directive_already_target_state"


REASON_DIRECTIVE_FREE_BEHAVIOR_SCOPE_DENIED = (
    "directive_free_behavior_scope_denied")


def _delivery_step_signature(step) -> str | None:
    """Structural signature of a ``deliver`` step, or ``None`` otherwise.

    Two separate deliver steps with the same cleaned payload are the same
    message described twice in one occurrence. This is a structural identity
    check, not text understanding: the step dict is compared after the shared
    validator normalized it.
    """
    if not isinstance(step, Mapping):
        return None
    if str(step.get("action") or "tool").strip() != "deliver":
        return None
    try:
        return json.dumps(step, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":"))
    except (TypeError, ValueError):      # pragma: no cover - normalized data
        return None


def identical_delivery_step_pair(steps) -> tuple[int, int] | None:
    """Indices of the first two structurally identical ``deliver`` steps.

    A repeated action belongs to the trigger (interval/calendar/event plus
    ``limits.max_runs``), and several parts of one answer belong to several
    *distinct* deliver steps. Identical separate deliver steps are ambiguous.
    """
    seen: dict[str, int] = {}
    for index, step in enumerate(steps or ()):
        signature = _delivery_step_signature(step)
        if signature is None:
            continue
        first = seen.get(signature)
        if first is not None:
            return first, index
        seen[signature] = index
    return None


def dedupe_identical_delivery_steps(steps) -> list:
    """Collapse structurally identical ``deliver`` steps, keeping the first.

    A deterministic normalization of an already-validated plan: the duplicate
    step is the same message and never an extra repetition. Non-deliver steps
    are preserved in order.
    """
    seen: set[str] = set()
    result: list = []
    for step in steps or ():
        signature = _delivery_step_signature(step)
        if signature is not None:
            if signature in seen:
                continue
            seen.add(signature)
        result.append(step)
    return result


def _is_behavior_only_series(steps) -> bool:
    """True when every step is a ``behavior.set`` (a pure overlay series)."""
    items = list(steps or ())
    if not items:
        return False
    for step in items:
        if not isinstance(step, Mapping):
            return False
        if str(step.get("action") or "") != "behavior":
            return False
        if str(step.get("mode") or "set") != "set":
            return False
    return True


def _has_absolute_only_behavior_set(steps) -> bool:
    """True when a ``behavior.set`` cannot refresh its window per occurrence.

    An indefinite series needs a *relative* window (``duration_seconds``) so
    every occurrence can install a fresh finite overlay. A step with one
    absolute ``expires_at`` is evaluated against that same instant forever, so
    later occurrences are inapplicable. A step carrying both is equally doomed:
    the absolute cap cannot be refreshed. Only a pure duration step is a valid
    indefinite-series member.

    This is a refusal of those executable shapes, not a blanket ban on an
    indefinite sequence of finite personality changes.
    """
    for step in steps or ():
        if not isinstance(step, Mapping):
            continue
        if str(step.get("action") or "") != "behavior":
            continue
        if str(step.get("mode") or "set") != "set":
            continue
        if step.get("duration_seconds") is None \
                or step.get("expires_at") is not None:
            return True
    return False


_BEHAVIOR_DEADLINE_KEY = "_behavior_deadline"


def _behavior_deadline(directive: ManagedDirective) -> int | None:
    """Nominal effect cutoff of a finite free behavior series, if stored.

    This is the user-authorized end captured at creation. It is intentionally
    independent of ``directive.expires_at``, which may be raised by bounded
    delivery grace for a late one-off occurrence.
    """
    return _int_or_none(_raw_limits(directive).get(_BEHAVIOR_DEADLINE_KEY))


def _free_behavior_window_end(directive: ManagedDirective) -> int | None:
    """Earliest end of a free, behavior-only overlay series, else ``None``.

    A free repeating ``behavior`` task is a chain of finite overlays: every
    occurrence installs the same requester-scoped overlay until the absolute
    window end. Only occurrences with ``now < end`` can install a live
    overlay, so the series is not applicable *at* or after that instant.

    The helper is deliberately restricted to free directives whose every step
    is ``behavior``/``set`` with either a static absolute ``expires_at`` or a
    relative ``duration_seconds`` (the series term then comes from the
    directive's own ``expires_at``). Paid schedules, mixed-step plans and
    ``behavior.clear`` keep the existing term/grace semantics. It is a
    scheduling boundary, not a new effect right: the overlay's own expiry
    remains the authority for what readers see.
    """
    if str(getattr(directive, "source_kind", "")) != SOURCE_FREE:
        return None
    steps = getattr(directive, "steps", None) or ()
    if not steps:
        return None
    bounds: list[int] = []
    for step in steps:
        if not isinstance(step, Mapping) \
                or str(step.get("action") or "") != "behavior" \
                or str(step.get("mode") or "set") != "set":
            return None
        expires = step.get("expires_at")
        if expires is not None:
            if isinstance(expires, Mapping):
                # A ref can only be resolved per occurrence; without a static
                # absolute bound this helper cannot prove the series' end.
                return None
            value = _int_or_none(expires)
            if value is None:
                return None
            bounds.append(int(value))
        elif _int_or_none(step.get("duration_seconds")) is None:
            return None
    end = _int_or_none(getattr(directive, "expires_at", None))
    if end is not None:
        bounds.append(int(end))
    deadline = _behavior_deadline(directive)
    if deadline is not None:
        # The nominal effect end wins over a row term raised by delivery
        # grace: grace keeps the row claimable, never the personality live.
        bounds.append(int(deadline))
    return min(bounds) if bounds else None


def _is_missing_column(exc: BaseException) -> bool:
    """True for both SQLite ``ALTER``-less variants of a missing column.

    SQLite reports ``no such column`` for SELECT/UPDATE and ``table X has no
    column named Y`` for INSERT; both mean an additive v62 column is absent on
    a pre-v62 fixture, where the caller must preserve the old behaviour.
    """
    text = str(exc).lower()
    return "no such column" in text or "has no column named" in text


def _plan_document(trigger, steps, limits, targets) -> dict:
    """Canonical plan document whose hash identifies the immutable version."""
    return {
        "trigger": trigger if isinstance(trigger, Mapping) else {},
        "steps": list(steps or []),
        "limits": limits if isinstance(limits, Mapping) else {},
        "targets": targets if isinstance(targets, Mapping) else {},
    }


async def _order_obligation_id(db, order_id) -> str:
    """Read the order's obligation id when the parent order already exists."""
    ref = _clean(order_id)
    if not ref:
        return ""
    conn = _conn_of(db)
    if conn is None:
        return ""
    try:
        cursor = await conn.execute(
            "SELECT obligation_id FROM shop_orders WHERE order_id=?",
            (ref,))
        row = await cursor.fetchone()
    except Exception:      # noqa: BLE001 — pre-v53/v62 schema
        return ""
    if row is None:
        return ""
    try:
        value = row["obligation_id"]
    except (TypeError, KeyError, IndexError):
        try:
            value = row[0]
        except (TypeError, IndexError):
            return ""
    return _clean(value or "")


def _run_key_for(directive: ManagedDirective, occurrence) -> str:
    """Logical run key for a scheduled/event occurrence (legacy-compatible)."""
    version = int(directive.terms_version or 0) or int(directive.revision or 1)
    return _obligations.normalize_logical_run_key(
        obligation_id=directive.obligation_id,
        plan_version=version,
        slot_or_event_key=int(occurrence),
        terms_version=directive.terms_version,
        plan_hash_value=directive.plan_hash)


async def _apply_new_row_obligation(
        conn, directive_id, *, obligation_id: str, indefinite: bool,
        terms_version: int, plan_hash_value: str) -> None:
    """Set the additive v62 columns on a freshly inserted directive row.

    A pre-v62 fixture has no such columns; the write is then a quiet no-op so
    existing behaviour stays valid.  The header row is never updated on an
    idempotent replay (the caller only invokes this for a real insert).
    """
    try:
        await conn.execute(
            "UPDATE %s SET obligation_id=?, indefinite=?, terms_version=?, "
            "plan_hash=? WHERE directive_id=?" % ACTION_DIRECTIVES_TABLE,
            (str(obligation_id), 1 if indefinite else 0,
             int(terms_version), str(plan_hash_value), _clean(directive_id)))
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if not _is_missing_column(exc):
            raise


def _effect_key_for(directive: ManagedDirective, occurrence,
                    step_index) -> str:
    return _obligations.effect_key(
        _run_key_for(directive, occurrence), step_index, -1)


def _legacy_directive_row(directive: ManagedDirective) -> bool:
    """True for a pre-v62 row that predates the durable effect journal.

    Such a row may legitimately have no journal row; a current/new row must
    never silently skip it.
    """
    return _obligations.is_legacy_row(
        terms_version=directive.terms_version,
        plan_hash_value=directive.plan_hash)


async def _record_step_pending(
        conn, directive: ManagedDirective, *, occurrence, step_index,
        action_key: str, desired: Mapping | None = None) -> None:
    """Durable effect marker written in the same transaction as the claim.

    On a v62 database a failure to prove the marker raises
    ``EffectJournalError`` so ``_write`` rolls the claim back.  Only a truly
    absent pre-v62 journal is a compatibility no-op.
    """
    if not directive.obligation_id:
        return
    run_key = _run_key_for(directive, occurrence)
    effect_key = _effect_key_for(directive, occurrence, step_index)
    try:
        await conn.execute(
            "UPDATE %s SET logical_run_key=?, operation_key=?, "
            "effect_ref=?, effect_state=? WHERE directive_id=? AND "
            "revision=? AND occurrence=? AND step_index=?" % (
                ACTION_DIRECTIVE_STEPS_TABLE),
            (run_key, run_key, effect_key, _obligations.EFFECT_PENDING,
             directive.directive_id, int(directive.revision),
             int(occurrence), int(step_index)))
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if not _is_missing_column(exc):
            raise
    try:
        available = await _effects.journal_available(conn)
    except Exception as exc:      # noqa: BLE001 — schema probe raised
        raise _effects.EffectJournalError(
            "effect journal availability check failed") from exc
    if not available:
        return
    try:
        await _effects.record_pending(
            conn, effect_key=effect_key,
            obligation_id=directive.obligation_id,
            order_id=directive.order_id, logical_run_key=run_key,
            step_index=int(step_index), occurrence_index=-1,
            resource_key="", effect_kind="directive_step",
            desired=desired if isinstance(desired, Mapping)
            else {"action_key": action_key})
        row = await _effects.get_effect(conn, effect_key)
    except Exception as exc:      # noqa: BLE001 — real journal write failed
        raise _effects.EffectJournalError(
            "effect pending marker not durable") from exc
    if row is None:
        raise _effects.EffectJournalError(
            "effect pending marker missing after write")


async def _settle_step_effect(
        conn, directive: ManagedDirective, *, occurrence, step_index,
        step_state: str, reason: str, now: int) -> None:
    """Apply the step outcome to the journal (same transaction).

    A v62 journal that cannot be settled raises ``EffectJournalError`` and
    rolls the step transition back; success is never recorded while the
    durable observed effect disagrees.
    """
    if not directive.obligation_id:
        return
    effect_key = _effect_key_for(directive, occurrence, step_index)
    state = {
        STEP_DONE: _obligations.EFFECT_APPLIED,
        STEP_UNKNOWN: _obligations.EFFECT_UNKNOWN,
        STEP_FAILED: _obligations.EFFECT_FAILED,
        STEP_SKIPPED: _obligations.EFFECT_SUPERSEDED,
    }.get(step_state)
    if state is None:
        return
    try:
        await conn.execute(
            "UPDATE %s SET effect_state=? WHERE directive_id=? AND "
            "revision=? AND occurrence=? AND step_index=?" % (
                ACTION_DIRECTIVE_STEPS_TABLE),
            (state, directive.directive_id, int(directive.revision),
             int(occurrence), int(step_index)))
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if not _is_missing_column(exc):
            raise
    try:
        available = await _effects.journal_available(conn)
    except Exception as exc:      # noqa: BLE001 — schema probe raised
        raise _effects.EffectJournalError(
            "effect journal availability check failed") from exc
    if not available:
        return
    try:
        current = await _effects.get_effect(conn, effect_key)
    except Exception as exc:      # noqa: BLE001 — real journal read failed
        raise _effects.EffectJournalError(
            "effect journal read failed while settling") from exc
    if current is None:
        if _legacy_directive_row(directive):
            # A step claimed before v62 has no journal row; keep the old
            # behaviour for that single in-flight legacy occurrence.
            return
        raise _effects.EffectJournalError(
            "effect journal row missing while settling a current step")
    if str(current.get("state") or "") == state:
        return              # idempotent replay of the same settlement
    try:
        settled = await _effects.transition(
            conn, effect_key, state,
            observed={"state": step_state,
                      "reason": _clean(reason, 128)},
            reconciled_at=now, now=now)
    except Exception as exc:      # noqa: BLE001 — real journal write failed
        raise _effects.EffectJournalError(
            "effect journal settlement failed") from exc
    if not settled:
        raise _effects.EffectJournalError(
            "effect journal settlement was refused by the state machine")


async def latest_directive_for_source(db, *, scope_key, owner_user_id,
                                      source_kind, states=None
                                      ) -> ManagedDirective | None:
    """Newest directive of one source for a chat/user, without a page window.

    Used for factual state reporting (e.g. the last free task after the live
    queue is empty). A bounded oldest-first list would silently miss the
    newest row in a long-lived chat.

    ``states`` restricts the read to those directive states in the query. It
    lets a caller ask for the newest *terminal* record without ever returning a
    row that is still live (the same row would otherwise be reported both as
    an active obligation and as "the last record").
    """
    conn = _conn_of(db)
    if conn is None:
        return None
    sql = ("SELECT * FROM %s WHERE scope_key=? AND owner_user_id=? "
           "AND source_kind=?" % ACTION_DIRECTIVES_TABLE)
    params: list[Any] = [str(scope_key), int(owner_user_id), str(source_kind)]
    if states is not None:
        values = tuple(str(state) for state in states)
        if not values:
            return None
        sql += " AND state IN (%s)" % ",".join("?" * len(values))
        params.extend(values)
    sql += " ORDER BY created_at DESC, directive_id DESC LIMIT 1"
    cursor = await conn.execute(sql, tuple(params))
    row = await cursor.fetchone()
    return _directive_from_row(row) if row is not None else None


async def list_live_obligations(db, *, chat_id, owner_user_id
                                ) -> list[ManagedDirective]:
    """Cancellable live obligations of one owner in one chat, newest first.

    Unlike a bounded chat window this query filters live rows *in the data*
    and has no artificial ``LIMIT``: a live obligation the user actually
    created must never fall outside the result (SHOP-CANCEL-ORDER-TRUTH-01
    F5-02). ``created_at`` has one-second resolution, so creation order is
    completed with the append-only ``create`` audit's AUTOINCREMENT id — the
    transaction that inserted the row records its true order even when two
    rows share the same second. A ``LEFT JOIN`` keeps rows created before the
    audit table existed.
    """
    conn = _conn_of(db)
    if conn is None:
        return []
    live = sorted(str(state) for state in LIVE_STATES)
    sql = (
        "SELECT d.* FROM %s d "
        "LEFT JOIN ("
        "SELECT directive_id, MAX(audit_id) AS audit_id "
        "FROM %s WHERE action='create' GROUP BY directive_id"
        ") a ON a.directive_id=d.directive_id "
        "WHERE d.scope_key=? AND d.owner_user_id=? "
        "AND d.state IN (%s) AND d.source_kind IN (?,?) "
        "ORDER BY d.created_at DESC, COALESCE(a.audit_id, 0) DESC, "
        "d.directive_id DESC"
        % (ACTION_DIRECTIVES_TABLE, ACTION_DIRECTIVE_AUDIT_TABLE,
           ",".join("?" * len(live))))
    params: tuple[Any, ...] = (
        _normalize_scope_key(chat_id), int(owner_user_id), *live,
        SOURCE_FREE, SOURCE_SHOP_ORDER)
    cursor = await conn.execute(sql, params)
    return [_directive_from_row(row) for row in await cursor.fetchall()
            if _directive_from_row(row) is not None]


async def list_live_for_chat(db, *, chat_id, owner_user_id=None,
                             include_global: bool = False
                             ) -> list[ManagedDirective]:
    """Live directives visible in one chat, newest first, without a count cap.

    This is the read-only projection the admin/obligations UI needs. It does
    not add a second registry or scheduler: it reads the same durable
    ``action_directives`` rows the runner owns and only selects live states.

    * ``owner_user_id`` filters to that participant (the Telegram viewer sees
      only their own obligations; another owner's row is never returned).
    * ``include_global`` also returns ``scope_key='global'`` rows, which affect
      the chat and are what the existing admin overview already showed.
    * No artificial ``LIMIT``: every live obligation in scope is returned, so a
      UI is free to paginate for the transport instead of silently dropping
      rows. ``created_at`` has one-second resolution, so ``directive_id`` is
      the deterministic tie-breaker.
    """
    conn = _conn_of(db)
    if conn is None:
        return []
    live = sorted(str(state) for state in LIVE_STATES)
    clauses = ["d.state IN (%s)" % ",".join("?" * len(live))]
    params: list[Any] = [*live]
    if chat_id is not None:
        if include_global:
            clauses.append("(d.scope_key=? OR d.scope_key=?)")
            params.extend([_normalize_scope_key(chat_id),
                           _grants.SCOPE_GLOBAL])
        else:
            clauses.append("d.scope_key=?")
            params.append(_normalize_scope_key(chat_id))
    if owner_user_id is not None:
        clauses.append("d.owner_user_id=?")
        params.append(int(owner_user_id))
    sql = (
        "SELECT d.* FROM %s d WHERE %s "
        "ORDER BY d.created_at DESC, d.directive_id DESC"
        % (ACTION_DIRECTIVES_TABLE, " AND ".join(clauses)))
    cursor = await conn.execute(sql, tuple(params))
    return [_directive_from_row(row) for row in await cursor.fetchall()
            if _directive_from_row(row) is not None]


async def list_terminal_for_chat(db, *, chat_id, since: int,
                                 owner_user_id=None,
                                 include_global: bool = False
                                 ) -> list[ManagedDirective]:
    """Terminal directives finished at/after ``since``, newest first.

    This is the same durable table as :func:`list_live_for_chat`; the admin
    "recently finished" summary reads it without inventing a second registry.
    ``since`` is a display window supplied by the caller, never a row cap.
    """
    conn = _conn_of(db)
    if conn is None:
        return []
    live = sorted(str(state) for state in TERMINAL_STATES)
    clauses = [
        "d.state IN (%s)" % ",".join("?" * len(live)),
        "d.updated_at>=?",
    ]
    params: list[Any] = [*live, int(since)]
    if chat_id is not None:
        if include_global:
            clauses.append("(d.scope_key=? OR d.scope_key=?)")
            params.extend([_normalize_scope_key(chat_id),
                           _grants.SCOPE_GLOBAL])
        else:
            clauses.append("d.scope_key=?")
            params.append(_normalize_scope_key(chat_id))
    if owner_user_id is not None:
        clauses.append("d.owner_user_id=?")
        params.append(int(owner_user_id))
    sql = (
        "SELECT d.* FROM %s d WHERE %s "
        "ORDER BY d.updated_at DESC, d.directive_id DESC"
        % (ACTION_DIRECTIVES_TABLE, " AND ".join(clauses)))
    cursor = await conn.execute(sql, tuple(params))
    return [_directive_from_row(row) for row in await cursor.fetchall()
            if _directive_from_row(row) is not None]

