"""EPIC-LIVING-PERSONALITY v0.6 §3/§5.4/§6/§7/§9 — durable action grants.

The single server-side store and control path for capabilities whose auth
class is ``grant`` (``moderation`` / ``paid_directive`` /
``identity_change`` / ``external_send``). It deliberately does **not**
implement moderation polls, the shop, directives, prompts or a second
executor; it is the durable authorization/stop foundation those features
consume.

Invariants:

* a grant is bound to ``kind`` (auth class), actor, chat scope, explicit
  capability ids and typed params; only server code may put its id into
  ``ToolContext.authorization_ref``. Model arguments never select a grant;
* ``action_policy.decide`` consults a verification result bound for the
  current dispatch (``bind_dispatch_decision``), so a forged
  ``grant_id``/``authorization_ref``/``authorized`` field cannot authorize;
* expiry, revocation, consumption, generation fencing and emergency stop
  are read from the durable store at dispatch time. Long-running or queued
  executors must call ``check_generation`` immediately before each side
  effect and ``managed_action_gate`` before a managed step;
* emergency stop is a server-side switch, not an LLM prompt: it revokes
  active grants, bumps generations, cancels queued/in-flight managed
  actions and blocks new issuance. An explicit verified admin bypass is
  possible and logged;
* ``admin_verified``/``access_ctx`` are caller proofs, never request data:
  only server code that has already consulted the existing ACL (the web
  admin dependency or ``services.roles.access_for``) may pass them. The
  admin control route derives the flag from ``requires_global_admin`` and
  records the operator id/source of every stop/clear in
  ``action_control_audit``;
* one additive SQLite migration (v52) owns the schema; PG is a no-op
  because this is the operational SQLite registry.

No SQL driver is imported here: callers pass the project's DatabaseService
(or a raw aiosqlite connection), exactly like other service modules.

Caller obligation: only trusted server code issues grants, after the real
payment/vote/admin check. This module stores and re-checks the resulting
authorization; it does not by itself run a poll, charge Stars or bypass the
moderation-vote requirement. ``source_kind="moderation_vote"`` means the
poll was already approved and the narrow action scope was frozen.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import dataclasses
import functools
import hashlib
import json
import logging
import time
import uuid
from typing import Any

logger = logging.getLogger(__name__)


class ControlDatabaseUnavailable(RuntimeError):
    """The explicit action-control database dependency is not bound.

    The control path must never borrow an unrelated fail-open runtime slot
    (previously ``lore_runtime.get_lore_db()``): a missing binding is a
    startup wiring error and the route fails closed with 503.
    """


# ── explicit control-path database dependency (bound in bot.py) ───────────
_control_db = None

# ── kinds (auth classes that require a server grant) ──────────────────────
KIND_MODERATION = "moderation"
KIND_PAID_DIRECTIVE = "paid_directive"
KIND_IDENTITY_CHANGE = "identity_change"
KIND_EXTERNAL_SEND = "external_send"
GRANT_KINDS = frozenset({
    KIND_MODERATION, KIND_PAID_DIRECTIVE, KIND_IDENTITY_CHANGE,
    KIND_EXTERNAL_SEND})
#: Kill-class capabilities must carry explicit typed params; an empty scope
#: must never authorize an arbitrary target. Future sensitive kinds can join.
SENSITIVE_SCOPE_KINDS = frozenset({KIND_MODERATION, KIND_EXTERNAL_SEND})

# ── states ────────────────────────────────────────────────────────────────
STATE_ACTIVE = "active"
STATE_REVOKED = "revoked"
STATE_EXPIRED = "expired"
STATE_CONSUMED = "consumed"
GRANT_STATES = frozenset({
    STATE_ACTIVE, STATE_REVOKED, STATE_EXPIRED, STATE_CONSUMED})

# ── authorization sources (payment path evidence) ─────────────────────────
SOURCE_STARS_ORDER = "stars_order"
SOURCE_ZERO_PRICE = "zero_price"
SOURCE_ADMIN_FREE = "admin_free"
SOURCE_MODERATION_VOTE = "moderation_vote"
SOURCE_MANUAL_ADMIN = "manual_admin"
SOURCE_SYSTEM = "system"
SOURCE_KINDS = frozenset({
    SOURCE_STARS_ORDER, SOURCE_ZERO_PRICE, SOURCE_ADMIN_FREE,
    SOURCE_MODERATION_VOTE, SOURCE_MANUAL_ADMIN, SOURCE_SYSTEM})
AUTHORIZATION_ADMIN_BYPASS = "admin_bypass"

# ── scope ─────────────────────────────────────────────────────────────────
SCOPE_GLOBAL = "global"

# ── reason codes (machine codes, never user prose) ────────────────────────
REASON_GRANT_NOT_FOUND = "grant_not_found"
REASON_GRANT_INVALID = "grant_invalid"
REASON_GRANT_EXPIRED = "grant_expired"
REASON_GRANT_REVOKED = "grant_revoked"
REASON_GRANT_CONSUMED = "grant_consumed"
REASON_GRANT_ACTOR_MISMATCH = "grant_actor_mismatch"
REASON_GRANT_CHAT_MISMATCH = "grant_chat_mismatch"
REASON_GRANT_CAPABILITY_MISMATCH = "grant_capability_mismatch"
REASON_GRANT_PARAM_MISMATCH = "grant_param_mismatch"
REASON_GRANT_KIND_MISMATCH = "grant_kind_mismatch"
REASON_GRANT_GENERATION_MISMATCH = "grant_generation_mismatch"
REASON_GRANT_EMERGENCY_STOP = "emergency_stop"
REASON_GRANT_STORE_UNAVAILABLE = "grant_store_unavailable"
REASON_GRANT_IDEMPOTENCY_CONFLICT = "grant_idempotency_conflict"
REASON_GRANT_INVALID_KIND = "grant_invalid_kind"
REASON_GRANT_INVALID_SCOPE = "grant_invalid_scope"
REASON_ADMIN_REQUIRED = "admin_required"
REASON_STALE_CONTROL_GENERATION = "stale_control_generation"
REASON_MANAGED_ACTION_INVALID = "managed_action_invalid"
REASON_MANAGED_ACTION_UNKNOWN = "managed_action_unknown"
REASON_MANAGED_ACTION_CANCELLED = "managed_action_cancelled"
REASON_MANAGED_ACTION_SCOPE_MISMATCH = "managed_action_scope_mismatch"
REASON_MANAGED_ACTION_STATE_INVALID = "managed_action_state_invalid"

# ── schema (owned here; applied by database v52) ──────────────────────────
ACTION_GRANTS_SCHEMA_VERSION = 52
ACTION_GRANTS_MIGRATION_STEP_NAME = "action_grants_v52"
ACTION_GRANTS_TABLE = "action_grants"
ACTION_GRANT_USAGES_TABLE = "action_grant_usages"
ACTION_CONTROL_TABLE = "action_control_state"
ACTION_CONTROL_AUDIT_TABLE = "action_control_audit"
ACTION_MANAGED_ACTIONS_TABLE = "action_managed_actions"

ACTION_GRANTS_DDL_SQLITE: tuple[str, ...] = (
    "CREATE TABLE IF NOT EXISTS action_grants ("
    " grant_id            TEXT PRIMARY KEY,"
    " kind                TEXT NOT NULL,"
    " owner_user_id       INTEGER,"
    " chat_id             INTEGER,"
    " scope_key           TEXT NOT NULL,"
    " capabilities        TEXT NOT NULL DEFAULT '[]',"
    " scope_json          TEXT NOT NULL DEFAULT '{}',"
    " source_kind         TEXT NOT NULL DEFAULT '',"
    " order_id            TEXT,"
    " session_id          TEXT,"
    " intent_id           TEXT,"
    " revision            INTEGER NOT NULL DEFAULT 1,"
    " issued_at           INTEGER NOT NULL,"
    " expires_at          INTEGER,"
    " generation          INTEGER NOT NULL DEFAULT 1,"
    " state               TEXT NOT NULL DEFAULT 'active',"
    " reason              TEXT NOT NULL DEFAULT '',"
    " idempotency_key     TEXT NOT NULL,"
    " authorization_source TEXT NOT NULL DEFAULT '',"
    " created_by          INTEGER,"
    " max_uses            INTEGER,"
    " UNIQUE (idempotency_key)"
    ")",

    "CREATE TABLE IF NOT EXISTS action_grant_usages ("
    " grant_id    TEXT NOT NULL,"
    " action_key  TEXT NOT NULL,"
    " used_at     INTEGER NOT NULL,"
    " result      TEXT NOT NULL DEFAULT 'consumed',"
    " PRIMARY KEY (grant_id, action_key)"
    ")",

    "CREATE TABLE IF NOT EXISTS action_control_state ("
    " scope_key           TEXT PRIMARY KEY,"
    " stopped             INTEGER NOT NULL DEFAULT 0,"
    " generation          INTEGER NOT NULL DEFAULT 1,"
    " reason              TEXT NOT NULL DEFAULT '',"
    " updated_at          INTEGER NOT NULL DEFAULT 0,"
    " updated_by          INTEGER,"
    " updated_by_source   TEXT NOT NULL DEFAULT ''"
    ")",

    "CREATE TABLE IF NOT EXISTS action_control_audit ("
    " audit_id        INTEGER PRIMARY KEY AUTOINCREMENT,"
    " scope_key       TEXT NOT NULL,"
    " action          TEXT NOT NULL,"
    " stopped         INTEGER NOT NULL,"
    " generation      INTEGER NOT NULL,"
    " reason          TEXT NOT NULL DEFAULT '',"
    " actor_user_id   INTEGER,"
    " actor_source    TEXT NOT NULL DEFAULT '',"
    " request_id      TEXT NOT NULL DEFAULT '',"
    " created_at      INTEGER NOT NULL"
    ")",

    "CREATE TABLE IF NOT EXISTS action_managed_actions ("
    " action_ref  TEXT PRIMARY KEY,"
    " grant_id    TEXT NOT NULL DEFAULT '',"
    " scope_key   TEXT NOT NULL,"
    " state       TEXT NOT NULL DEFAULT 'queued',"
    " generation  INTEGER NOT NULL DEFAULT 1,"
    " reason      TEXT NOT NULL DEFAULT '',"
    " created_at  INTEGER NOT NULL,"
    " updated_at  INTEGER NOT NULL"
    ")",
)

ACTION_GRANTS_INDEX_DDL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_action_grants_scope_state "
    "ON action_grants(scope_key, state)",
    "CREATE INDEX IF NOT EXISTS idx_action_grants_owner "
    "ON action_grants(owner_user_id)",
    "CREATE INDEX IF NOT EXISTS idx_action_grants_order "
    "ON action_grants(order_id)",
    "CREATE INDEX IF NOT EXISTS idx_action_grants_expiry "
    "ON action_grants(expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_action_grant_usages_grant "
    "ON action_grant_usages(grant_id)",
    "CREATE INDEX IF NOT EXISTS idx_action_managed_scope_state "
    "ON action_managed_actions(scope_key, state)",
    "CREATE INDEX IF NOT EXISTS idx_action_control_audit_scope_time "
    "ON action_control_audit(scope_key, created_at)",
)


@dataclasses.dataclass(frozen=True)
class ActionGrant:
    """Durable server grant (R17-safe ids/codes only)."""

    grant_id: str
    kind: str
    owner_user_id: int | None = None
    chat_id: int | None = None
    scope_key: str = SCOPE_GLOBAL
    capabilities: tuple[str, ...] = ()
    scope: dict = dataclasses.field(default_factory=dict)
    source_kind: str = ""
    order_id: str | None = None
    session_id: str | None = None
    intent_id: str | None = None
    revision: int = 1
    issued_at: int = 0
    expires_at: int | None = None
    generation: int = 1
    state: str = STATE_ACTIVE
    reason: str = ""
    idempotency_key: str = ""
    authorization_source: str = ""
    created_by: int | None = None
    max_uses: int | None = None

    @property
    def active(self) -> bool:
        return self.state == STATE_ACTIVE

    def as_dict(self) -> dict:
        return {
            "grant_id": self.grant_id, "kind": self.kind,
            "owner_user_id": self.owner_user_id, "chat_id": self.chat_id,
            "scope_key": self.scope_key,
            "capabilities": list(self.capabilities), "scope": dict(self.scope),
            "source_kind": self.source_kind, "order_id": self.order_id,
            "session_id": self.session_id, "intent_id": self.intent_id,
            "revision": int(self.revision), "issued_at": int(self.issued_at),
            "expires_at": self.expires_at,
            "generation": int(self.generation), "state": self.state,
            "reason": self.reason,
            "authorization_source": self.authorization_source,
            "created_by": self.created_by, "max_uses": self.max_uses,
        }


@dataclasses.dataclass(frozen=True)
class GrantIssueResult:
    issued: bool
    grant: ActionGrant | None = None
    reason_code: str = ""
    created: bool = False


@dataclasses.dataclass(frozen=True)
class GrantDecision:
    """R17-safe result of grant verification for one dispatch."""

    allowed: bool
    reason_code: str = ""
    grant_id: str = ""
    kind: str = ""
    generation: int = 0
    tool: str = ""
    capability: str = ""
    auth_class: str = ""

    def as_dict(self) -> dict:
        return {"allowed": self.allowed,
                "reason_code": self.reason_code,
                "grant_id": self.grant_id, "kind": self.kind,
                "generation": int(self.generation), "tool": self.tool,
                "capability": self.capability,
                "auth_class": self.auth_class}


@dataclasses.dataclass(frozen=True)
class ConsumeResult:
    ok: bool
    reason_code: str = ""
    already_consumed: bool = False
    uses_count: int = 0


@dataclasses.dataclass(frozen=True)
class StopResult:
    stopped: bool
    scope_key: str = SCOPE_GLOBAL
    generation: int = 0
    revoked_grants: int = 0
    cancelled_actions: int = 0
    reason_code: str = ""

    def __bool__(self) -> bool:
        """``True`` when the control operation actually took effect."""
        return not bool(self.reason_code)


# Per-dispatch verification result. A ContextVar keeps it attached to the
# current async dispatch and out of model-visible arguments/context.
_DISPATCH_DECISION: contextvars.ContextVar[GrantDecision | None] = (
    contextvars.ContextVar("action_grant_dispatch_decision", default=None))
# Local cancellation signals complement the durable flag for runners that
# are already executing in this process. DB state remains authoritative.
_CANCEL_EVENTS: dict[str, "asyncio.Event"] = {}


def bind_dispatch_decision(decision: GrantDecision | None):
    """Bind a verified decision for the current dispatch; returns token."""
    return _DISPATCH_DECISION.set(decision)


def reset_dispatch_decision(token) -> None:
    """Reset the decision bound by ``bind_dispatch_decision``."""
    try:
        _DISPATCH_DECISION.reset(token)
    except (ValueError, LookupError):      # pragma: no cover - defensive
        pass


def pending_dispatch_decision() -> GrantDecision | None:
    """Decision bound for the current dispatch (``None`` — not checked)."""
    return _DISPATCH_DECISION.get()


def reset_local_state() -> None:
    """Reset in-process signals (tests/restart); DB state is untouched."""
    _CANCEL_EVENTS.clear()
    _DISPATCH_DECISION.set(None)


def scope_key_for(chat_id) -> str:
    """Durable scope key: ``global`` or ``chat:<id>``."""
    if chat_id is None:
        return SCOPE_GLOBAL
    return "chat:%d" % int(chat_id)


def _normalize_scope_key(scope_key) -> str:
    if isinstance(scope_key, bool) or scope_key is None:
        return SCOPE_GLOBAL
    if isinstance(scope_key, int):
        return scope_key_for(scope_key)
    text = str(scope_key).strip()
    return text or SCOPE_GLOBAL


def _conn_of(db):
    """aiosqlite connection from DatabaseService (or a raw connection)."""
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None and hasattr(db, "execute"):
        conn = db
    return conn if hasattr(conn, "execute") else None


def set_control_db(db) -> None:
    """Bind the operational SQLite database used by the control route.

    Called once from ``bot.py`` immediately after ``DatabaseService.initialize``
    so the emergency-stop API does not depend on an unrelated fail-open
    runtime component. Tests bind/replace/reset it explicitly.
    """
    global _control_db
    _control_db = db


def reset_control_db() -> None:
    """Clear the control DB binding (shutdown/tests)."""
    global _control_db
    _control_db = None


def get_control_db():
    """Return the bound control DB or raise a typed fail-closed error."""
    db = _control_db
    if db is None:
        raise ControlDatabaseUnavailable(
            "action_grants: control database is not bound; "
            "call set_control_db() during startup")
    return db


async def _rollback_quietly(db) -> None:
    """Best-effort rollback so an aborted mutation leaves no open transaction."""
    conn = _conn_of(db)
    if conn is None:
        return
    try:
        await conn.rollback()
    except BaseException:      # never mask the original failure
        logger.warning("[action-grants] rollback after aborted mutation "
                       "failed", exc_info=True)


@contextlib.asynccontextmanager
async def _write_scope(db):
    """Serialize one mutation so no other coroutine interleaves its writes.

    The project shares one aiosqlite connection between coroutines. A
    multi-statement grant/control mutation must run under the same
    single-writer as the rest of the database, otherwise another task's
    ``COMMIT``/``ROLLBACK TO`` can commit or discard a half-finished
    transaction on that connection. ``DatabaseService.serialized()`` is the
    canonical guard; raw test connections get an equivalent per-connection
    lock so the transaction boundary is still atomic.
    """
    serialize = getattr(db, "serialized", None)
    if callable(serialize):
        async with serialize():
            yield
        return
    conn = _conn_of(db)
    lock = (getattr(conn, "_action_grants_write_lock", None)
            if conn is not None else None)
    if lock is None and conn is not None:
        lock = asyncio.Lock()
        try:
            setattr(conn, "_action_grants_write_lock", lock)
        except Exception:      # pragma: no cover - exotic connection
            lock = None
    if lock is None:
        yield
        return
    async with lock:
        yield


def _serialized_mutation(fn):
    """Run a public DB mutation inside :func:`_write_scope`.

    Any ``BaseException`` (including ``asyncio.CancelledError``) rolls the
    shared connection back before the lock is released, so the next writer
    never inherits an open half-finished transaction.
    """
    @functools.wraps(fn)
    async def wrapper(db, *args, **kwargs):
        async with _write_scope(db):
            try:
                return await fn(db, *args, **kwargs)
            except BaseException:
                await _rollback_quietly(db)
                raise
    return wrapper


async def init_schema(db) -> None:
    """Apply the additive grant schema (migration v52 and tests)."""
    conn = _conn_of(db)
    if conn is None:
        raise ValueError("action_grants: database handle is unavailable")
    for statement in ACTION_GRANTS_DDL_SQLITE:
        await conn.execute(statement)
    for statement in ACTION_GRANTS_INDEX_DDL:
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


def _caps_json(capabilities) -> str:
    caps = tuple(_clean(c, 128) for c in (capabilities or ()) if _clean(c, 128))
    return json.dumps(sorted(set(caps)), ensure_ascii=False,
                      separators=(",", ":"))


def _parse_caps(raw) -> tuple[str, ...]:
    try:
        data = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return ()
    if not isinstance(data, list):
        return ()
    return tuple(str(item) for item in data if str(item or "").strip())


def _scope_json(scope) -> str:
    return json.dumps(scope if isinstance(scope, dict) else {},
                      ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def _parse_scope(raw) -> dict:
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _grant_from_row(row) -> ActionGrant | None:
    if row is None:
        return None
    data = dict(row)
    try:
        return ActionGrant(
            grant_id=str(data["grant_id"]), kind=str(data["kind"]),
            owner_user_id=_int_or_none(data.get("owner_user_id")),
            chat_id=_int_or_none(data.get("chat_id")),
            scope_key=str(data.get("scope_key") or SCOPE_GLOBAL),
            capabilities=_parse_caps(data.get("capabilities")),
            scope=_parse_scope(data.get("scope_json")),
            source_kind=str(data.get("source_kind") or ""),
            order_id=(str(data["order_id"]) if data.get("order_id") else None),
            session_id=(str(data["session_id"])
                        if data.get("session_id") else None),
            intent_id=(str(data["intent_id"])
                       if data.get("intent_id") else None),
            revision=_int_or_none(data.get("revision")) or 1,
            issued_at=_int_or_none(data.get("issued_at")) or 0,
            expires_at=_int_or_none(data.get("expires_at")),
            generation=_int_or_none(data.get("generation")) or 1,
            state=str(data.get("state") or STATE_ACTIVE),
            reason=str(data.get("reason") or ""),
            idempotency_key=str(data.get("idempotency_key") or ""),
            authorization_source=str(
                data.get("authorization_source") or ""),
            created_by=_int_or_none(data.get("created_by")),
            max_uses=_int_or_none(data.get("max_uses")),
        )
    except (KeyError, TypeError, ValueError):      # pragma: no cover
        return None


async def _load_grant(conn, grant_id) -> ActionGrant | None:
    cursor = await conn.execute(
        "SELECT * FROM %s WHERE grant_id=?" % ACTION_GRANTS_TABLE,
        (str(grant_id or ""),))
    return _grant_from_row(await cursor.fetchone())


async def get_grant(db, grant_id) -> ActionGrant | None:
    """Read one grant for a trusted server consumer (never model input).

    Directive creation/execution needs to bind to the durable authority
    without duplicating grant SQL. This is a read-only accessor; it does not
    authorize anything by itself and never changes state.
    """
    conn = _conn_of(db)
    if conn is None:
        return None
    try:
        return await _load_grant(conn, _clean(grant_id))
    except Exception:
        return None


def _ctx_grant_refs(ctx) -> tuple[str, ...]:
    """Trusted grant ids from the server-owned ToolContext (never args)."""
    refs: list[str] = []
    for attr in ("authorization_ref", "grant_ref"):
        value = getattr(ctx, attr, None)
        if isinstance(value, str):
            refs.append(value.strip())
        elif isinstance(value, (list, tuple, set, frozenset)):
            refs.extend(str(item).strip() for item in value if item)
    return tuple(ref for ref in refs if ref)


def _auth_of(tool_name) -> tuple[str, str]:
    """(capability, auth_class) from the existing registries."""
    try:
        from services import action_policy as policy
        capability = policy.capability_of(tool_name)
        return capability, policy.auth_class_of(capability)
    except Exception:      # pragma: no cover - registry unavailable
        return "", ""


def _derive_idempotency_key(*, kind, source_kind, order_id, session_id,
                            intent_id, revision, owner, chat_id, capabilities,
                            scope_json) -> str:
    ref = _clean(order_id) or _clean(session_id) or _clean(intent_id)
    if not ref:
        return ""
    # Deliberately excludes scope/capabilities: reusing the same paid order
    # or session revision with a different target/scope must be a conflict,
    # not a second authorization under the first payment.
    material = "|".join((
        str(kind), str(source_kind), ref, str(int(revision or 1)),
        str(owner if owner is not None else ""),
        str(chat_id if chat_id is not None else "global")))
    return "ag1:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def _authorization_source_for(source_kind: str, explicit: str = "") -> str:
    if explicit:
        return _clean(explicit, 64)
    return {
        SOURCE_STARS_ORDER: "stars",
        SOURCE_ZERO_PRICE: "zero_price",
        SOURCE_ADMIN_FREE: AUTHORIZATION_ADMIN_BYPASS,
        SOURCE_MODERATION_VOTE: "moderation_vote",
        SOURCE_MANUAL_ADMIN: "manual_admin",
        SOURCE_SYSTEM: "system",
    }.get(_clean(source_kind, 64), "")


def _issuance_matches(grant: ActionGrant, *, kind, owner, chat, capabilities,
                      scope_json, source_kind, order_id, session_id,
                      intent_id, revision) -> bool:
    return (
        grant.kind == kind
        and grant.owner_user_id == owner
        and grant.chat_id == chat
        and grant.capabilities == tuple(sorted(set(capabilities)))
        and _scope_json(grant.scope) == scope_json
        and grant.source_kind == _clean(source_kind, 64)
        and (grant.order_id or None) == (_clean(order_id) or None)
        and (grant.session_id or None) == (_clean(session_id) or None)
        and (grant.intent_id or None) == (_clean(intent_id) or None)
        and int(grant.revision) == int(revision or 1)
    )


def _state_reason(grant: ActionGrant) -> str:
    if grant.state == STATE_REVOKED:
        return REASON_GRANT_REVOKED
    if grant.state == STATE_EXPIRED:
        return REASON_GRANT_EXPIRED
    if grant.state == STATE_CONSUMED:
        return REASON_GRANT_CONSUMED
    if grant.state != STATE_ACTIVE:
        return REASON_GRANT_INVALID
    return ""


def _param_matches(actual, expected) -> bool:
    """Strict typed comparison; no string→int coercion."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    if isinstance(actual, int) and isinstance(expected, int):
        return actual == expected
    if actual is None or expected is None:
        return actual is expected
    if isinstance(actual, str) and isinstance(expected, str):
        return actual == expected
    try:
        return json.dumps(actual, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":")) == json.dumps(
            expected, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"))
    except (TypeError, ValueError):      # pragma: no cover - exotic args
        return False


def _scope_reason(grant: ActionGrant, ctx, arguments) -> str:
    # Chat scope: a chat grant is valid only in its chat; a global grant is
    # valid only when it explicitly declares global scope (e.g. avatar).
    chat_id = _int_or_none(getattr(ctx, "chat_id", None))
    if grant.chat_id is None:
        if grant.scope_key != SCOPE_GLOBAL:
            return REASON_GRANT_CHAT_MISMATCH
        if grant.scope.get("global") is not True:
            return REASON_GRANT_CHAT_MISMATCH
    else:
        if chat_id is None or int(chat_id) != int(grant.chat_id):
            return REASON_GRANT_CHAT_MISMATCH
    # Actor scope.
    owner = _int_or_none(grant.owner_user_id)
    if owner is not None:
        actor = _int_or_none(getattr(ctx, "user_id", None))
        if actor is None or int(actor) != int(owner):
            return REASON_GRANT_ACTOR_MISMATCH
    # Typed params: only declared keys are enforced; absent ─ capability +
    # chat + actor still bind the grant. Sensitive kinds MUST have params.
    params = grant.scope.get("params")
    if grant.kind in SENSITIVE_SCOPE_KINDS:
        if not isinstance(params, dict) or not params:
            return REASON_GRANT_PARAM_MISMATCH
    if isinstance(params, dict):
        args = arguments if isinstance(arguments, dict) else {}
        for key, expected in params.items():
            if not _param_matches(args.get(str(key)), expected):
                return REASON_GRANT_PARAM_MISMATCH
    return ""


async def _control_stopped(conn, scope_key: str) -> bool:
    cursor = await conn.execute(
        "SELECT stopped FROM %s WHERE scope_key=?" % ACTION_CONTROL_TABLE,
        (str(scope_key),))
    row = await cursor.fetchone()
    if row is None:
        return False
    value = row["stopped"] if hasattr(row, "keys") else row[0]
    return bool(int(value or 0))


async def _scope_stopped(conn, scope_key: str) -> bool:
    """Exact scope or global stop (global stops everything)."""
    if await _control_stopped(conn, scope_key):
        return True
    if scope_key != SCOPE_GLOBAL and await _control_stopped(
            conn, SCOPE_GLOBAL):
        return True
    return False


async def _grant_stopped(conn, grant: ActionGrant) -> bool:
    if await _control_stopped(conn, SCOPE_GLOBAL):
        return True
    return grant.scope_key != SCOPE_GLOBAL and await _control_stopped(
        conn, grant.scope_key)


async def is_stopped(db, scope_key: str = SCOPE_GLOBAL) -> bool:
    """Durable stop state; a store error is treated as stopped (fail-closed)."""
    try:
        conn = _conn_of(db)
        if conn is None:
            return True
        return await _scope_stopped(conn, _normalize_scope_key(scope_key))
    except Exception:      # fail-closed: unknown must not authorize an effect
        return True


def cancellation_event(scope_key: str = SCOPE_GLOBAL):
    """Local asyncio.Event set by a stop in this process (complementary)."""
    import asyncio
    key = _normalize_scope_key(scope_key)
    event = _CANCEL_EVENTS.get(key)
    if event is None:
        event = asyncio.Event()
        _CANCEL_EVENTS[key] = event
    return event


def _trigger_local_cancel(scope_key: str) -> None:
    cancellation_event(_normalize_scope_key(scope_key)).set()


def _clear_local_cancel(scope_key: str) -> None:
    import asyncio
    key = _normalize_scope_key(scope_key)
    _CANCEL_EVENTS[key] = asyncio.Event()


@_serialized_mutation
async def issue_grant(
        db, *, kind: str, owner_user_id, chat_id, capabilities,
        scope: dict | None = None, source_kind: str = "",
        order_id: str | None = None, session_id: str | None = None,
        intent_id: str | None = None, revision: int = 1,
        expires_at=None, ttl_seconds=None, reason: str = "",
        idempotency_key: str | None = None,
        authorization_source: str = "", created_by=None,
        max_uses: int | None = None, admin_verified: bool = False,
        bypass_emergency_stop: bool = False,
        now: float | int | None = None) -> GrantIssueResult:
    """Atomically issue (or idempotently return) a scoped grant.

    The idempotency key is explicit or derived from the order/session/intent
    reference; concurrent identical calls return one row. A stopped scope
    refuses issuance unless a verified admin bypass is explicit, and that
    bypass is logged.
    """
    kind = _clean(kind, 64)
    if kind not in GRANT_KINDS:
        return GrantIssueResult(False, reason_code=REASON_GRANT_INVALID_KIND)
    capabilities = tuple(sorted({
        _clean(cap, 128) for cap in (capabilities or ()) if _clean(cap, 128)}))
    if not capabilities:
        return GrantIssueResult(False, reason_code=REASON_GRANT_INVALID_SCOPE)
    # Every capability must actually belong to this auth class: a grant for
    # one product never authorizes another class's capability.
    from services import action_policy as policy
    if any(policy.auth_class_of(cap) != kind for cap in capabilities):
        return GrantIssueResult(False, reason_code=REASON_GRANT_KIND_MISMATCH)
    conn = _conn_of(db)
    if conn is None:
        return GrantIssueResult(
            False, reason_code=REASON_GRANT_STORE_UNAVAILABLE)
    scope = scope if isinstance(scope, dict) else {}
    if kind in SENSITIVE_SCOPE_KINDS:
        params = scope.get("params")
        if not isinstance(params, dict) or not params:
            return GrantIssueResult(
                False, reason_code=REASON_GRANT_INVALID_SCOPE)
    scope_json = _scope_json(scope)
    owner = _int_or_none(owner_user_id)
    chat = _int_or_none(chat_id)
    # A grant always has an accountable server-side actor; a missing owner
    # would silently authorize any user of the chat.
    if owner is None:
        return GrantIssueResult(False, reason_code=REASON_GRANT_INVALID_SCOPE)
    # An explicitly supplied chat id must be a real integer: never silently
    # turn a malformed chat scope into the global avatar slot.
    if chat_id is not None and chat is None:
        return GrantIssueResult(False, reason_code=REASON_GRANT_INVALID_SCOPE)
    # A chat-less grant is bot-global (avatar); it must say so explicitly.
    if chat is None and scope.get("global") is not True:
        return GrantIssueResult(False, reason_code=REASON_GRANT_INVALID_SCOPE)
    scope_key = scope_key_for(chat)
    try:
        revision = max(1, int(revision or 1))
    except (TypeError, ValueError):
        return GrantIssueResult(False, reason_code=REASON_GRANT_INVALID_SCOPE)
    source_kind = _clean(source_kind, 64)
    if source_kind and source_kind not in SOURCE_KINDS:
        return GrantIssueResult(False, reason_code=REASON_GRANT_INVALID_SCOPE)
    # The free-use source and an explicit admin bypass are never silent:
    # they require a verified global-admin proof even on the low-level API.
    if source_kind == SOURCE_ADMIN_FREE and not admin_verified:
        return GrantIssueResult(False, reason_code=REASON_ADMIN_REQUIRED)
    if (authorization_source == AUTHORIZATION_ADMIN_BYPASS
            and not admin_verified):
        return GrantIssueResult(False, reason_code=REASON_ADMIN_REQUIRED)
    ts = _now(now)
    if expires_at is not None:
        expires = _int_or_none(expires_at)
        if expires is None:
            return GrantIssueResult(
                False, reason_code=REASON_GRANT_INVALID_SCOPE)
    elif ttl_seconds is not None:
        try:
            expires = ts + int(ttl_seconds)
        except (TypeError, ValueError):
            return GrantIssueResult(
                False, reason_code=REASON_GRANT_INVALID_SCOPE)
    else:
        expires = None
    if max_uses is not None:
        try:
            max_uses = int(max_uses)
        except (TypeError, ValueError):
            return GrantIssueResult(
                False, reason_code=REASON_GRANT_INVALID_SCOPE)
        if max_uses < 1:
            return GrantIssueResult(
                False, reason_code=REASON_GRANT_INVALID_SCOPE)
    idem = _clean(idempotency_key, 256) or _derive_idempotency_key(
        kind=kind, source_kind=source_kind, order_id=order_id,
        session_id=session_id, intent_id=intent_id, revision=revision,
        owner=owner, chat_id=chat, capabilities=capabilities,
        scope_json=scope_json)
    if not idem:
        idem = uuid.uuid4().hex
    try:
        stopped = await _scope_stopped(conn, scope_key)
    except Exception:      # pragma: no cover - store failure is fail-closed
        return GrantIssueResult(
            False, reason_code=REASON_GRANT_STORE_UNAVAILABLE)
    if stopped:
        if not (bypass_emergency_stop and admin_verified):
            return GrantIssueResult(
                False, reason_code=REASON_GRANT_EMERGENCY_STOP)
        logger.warning(
            "[action-grants] emergency-stop bypass by admin | actor=%s | "
            "kind=%s | scope=%s | caps=%s",
            created_by if created_by is not None else owner, kind,
            scope_key, ",".join(capabilities))
    grant_id = "ag1_" + uuid.uuid4().hex
    auth_source = _authorization_source_for(source_kind,
                                             authorization_source)
    await conn.execute(
        "INSERT OR IGNORE INTO %s (grant_id, kind, owner_user_id, chat_id, "
        "scope_key, capabilities, scope_json, source_kind, order_id, "
        "session_id, intent_id, revision, issued_at, expires_at, generation, "
        "state, reason, idempotency_key, authorization_source, created_by, "
        "max_uses) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        % ACTION_GRANTS_TABLE,
        (grant_id, kind, owner, chat, scope_key, _caps_json(capabilities),
         scope_json, source_kind, _clean(order_id) or None,
         _clean(session_id) or None, _clean(intent_id) or None, revision, ts,
         expires, 1, STATE_ACTIVE, _clean(reason, 128), idem, auth_source,
         _int_or_none(created_by), max_uses))
    await conn.commit()
    cursor = await conn.execute(
        "SELECT * FROM %s WHERE idempotency_key=?" % ACTION_GRANTS_TABLE,
        (idem,))
    grant = _grant_from_row(await cursor.fetchone())
    if grant is None:      # pragma: no cover - defensive
        return GrantIssueResult(
            False, reason_code=REASON_GRANT_STORE_UNAVAILABLE)
    if not _issuance_matches(
            grant, kind=kind, owner=owner, chat=chat,
            capabilities=capabilities, scope_json=scope_json,
            source_kind=source_kind, order_id=order_id,
            session_id=session_id, intent_id=intent_id, revision=revision):
        return GrantIssueResult(
            False, grant=grant,
            reason_code=REASON_GRANT_IDEMPOTENCY_CONFLICT)
    if grant.state != STATE_ACTIVE:
        return GrantIssueResult(
            False, grant=grant, reason_code=_state_reason(grant))
    if grant.expires_at is not None and ts >= int(grant.expires_at):
        return GrantIssueResult(
            False, grant=grant, reason_code=REASON_GRANT_EXPIRED)
    created = bool(grant_id == grant.grant_id)
    if created:
        logger.info(
            "[action-grants] issued | grant=%s | kind=%s | owner=%s | "
            "chat=%s | caps=%s | source=%s | expires=%s",
            grant.grant_id, grant.kind, grant.owner_user_id,
            grant.chat_id if grant.chat_id is not None else "global",
            ",".join(grant.capabilities), grant.source_kind or "-",
            grant.expires_at if grant.expires_at is not None else "-")
    return GrantIssueResult(True, grant=grant, created=created)


async def issue_admin_free_grant(
        db, *, admin_user_id, chat_id, kind: str, capabilities,
        scope: dict | None = None, reason: str = "admin_free",
        order_id: str | None = None, session_id: str | None = None,
        intent_id: str | None = None, revision: int = 1,
        expires_at=None, ttl_seconds=None, idempotency_key: str | None = None,
        admin_verified: bool | None = None, access_ctx=None,
        bypass_emergency_stop: bool = False,
        now: float | int | None = None) -> GrantIssueResult:
    """Explicit admin free-use path (no Stars), still fully scope-checked.

    ``admin_verified`` must come from the existing ACL; when omitted it is
    resolved through ``services.roles.access_for`` (global admin only).
    """
    if admin_verified is None:
        admin_verified = await _resolve_global_admin(
            admin_user_id, chat_id, access_ctx)
    if not admin_verified:
        return GrantIssueResult(False, reason_code=REASON_ADMIN_REQUIRED)
    logger.info(
        "[action-grants] admin_free | admin=%s | kind=%s | chat=%s | caps=%s",
        admin_user_id, kind,
        chat_id if chat_id is not None else "global",
        ",".join(str(c) for c in (capabilities or ())))
    return await issue_grant(
        db, kind=kind, owner_user_id=admin_user_id, chat_id=chat_id,
        capabilities=capabilities, scope=scope, source_kind=SOURCE_ADMIN_FREE,
        order_id=order_id, session_id=session_id, intent_id=intent_id,
        revision=revision, expires_at=expires_at, ttl_seconds=ttl_seconds,
        reason=reason, idempotency_key=idempotency_key,
        authorization_source=AUTHORIZATION_ADMIN_BYPASS,
        created_by=admin_user_id, admin_verified=True,
        bypass_emergency_stop=bypass_emergency_stop, now=now)


async def _resolve_global_admin(user_id, chat_id, access_ctx=None) -> bool:
    """Existing ACL truth: global admin only (chat admin is not enough)."""
    if access_ctx is not None:
        return bool(getattr(access_ctx, "is_global_admin", False))
    if _int_or_none(user_id) is None:
        return False
    try:
        from services.roles import access_for
        actor = await access_for(int(user_id), chat_id)
        return bool(getattr(actor, "is_global_admin", False))
    except Exception:      # pragma: no cover - ACL unavailable = deny
        return False


def _verify_candidate(grant: ActionGrant, ctx, arguments, *, now,
                      tool, capability, auth_class) -> str:
    reason = _state_reason(grant)
    if reason:
        return reason
    if grant.expires_at is not None and int(now) >= int(grant.expires_at):
        return REASON_GRANT_EXPIRED
    if grant.kind != auth_class:
        return REASON_GRANT_KIND_MISMATCH
    if str(capability or "") not in grant.capabilities:
        return REASON_GRANT_CAPABILITY_MISMATCH
    return _scope_reason(grant, ctx, arguments)


async def _mark_expired_core(db, grant: ActionGrant) -> None:
    """Unlocked expiry mark; the caller owns the write scope and commit.

    Used both by the decorated top-level :func:`_mark_expired` and from
    :func:`consume_for_action`, which already runs inside ``_write_scope``.
    Re-entering the decorated mutation there would self-deadlock on the
    non-reentrant per-connection lock of a raw connection and would commit
    in the middle of the ``DatabaseService`` unit of work.
    """
    try:
        conn = _conn_of(db)
        if conn is None:
            return
        await conn.execute(
            "UPDATE %s SET state=?, reason=? WHERE grant_id=? "
            "AND state=?" % ACTION_GRANTS_TABLE,
            (STATE_EXPIRED, REASON_GRANT_EXPIRED, grant.grant_id,
             STATE_ACTIVE))
    except Exception:      # pragma: no cover - verification still denies
        pass


@_serialized_mutation
async def _mark_expired(db, grant: ActionGrant, now: int) -> None:
    """Top-level expiry mark: take the write scope, then commit as its owner."""
    await _mark_expired_core(db, grant)
    conn = _conn_of(db)
    if conn is not None:
        await conn.commit()


async def verify_dispatch(db, ctx, tool_name, arguments=None, *,
                          now: float | int | None = None
                          ) -> GrantDecision | None:
    """Verify a grant for one dispatch.

    Returns ``None`` for non-grant capabilities (ordinary policy applies);
    otherwise a decision that ``action_policy.decide`` consumes. The grant
    id comes only from trusted ``ToolContext`` fields, never arguments.
    """
    capability, auth_class = _auth_of(tool_name)
    if auth_class not in GRANT_KINDS:
        return None
    tool = _clean(tool_name, 128)
    ts = _now(now)
    base = dict(tool=tool, capability=capability, auth_class=auth_class)
    conn = _conn_of(db)
    if conn is None:
        return GrantDecision(
            False, reason_code=REASON_GRANT_STORE_UNAVAILABLE, **base)
    refs = _ctx_grant_refs(ctx)
    try:
        if await _control_stopped(conn, SCOPE_GLOBAL):
            return GrantDecision(
                False, reason_code=REASON_GRANT_EMERGENCY_STOP, **base)
        if not refs:
            ctx_chat = _int_or_none(getattr(ctx, "chat_id", None))
            if ctx_chat is not None and await _control_stopped(
                    conn, scope_key_for(ctx_chat)):
                return GrantDecision(
                    False, reason_code=REASON_GRANT_EMERGENCY_STOP, **base)
            from services import action_policy as policy
            return GrantDecision(
                False, reason_code=policy.REASON_GRANT_REQUIRED, **base)
        last_reason = REASON_GRANT_NOT_FOUND
        for ref in refs:
            grant = await _load_grant(conn, ref)
            if grant is None:
                last_reason = REASON_GRANT_NOT_FOUND
                continue
            if await _grant_stopped(conn, grant):
                return GrantDecision(
                    False, reason_code=REASON_GRANT_EMERGENCY_STOP, **base)
            reason = _verify_candidate(
                grant, ctx, arguments, now=ts, tool=tool,
                capability=capability, auth_class=auth_class)
            if not reason:
                return GrantDecision(
                    True, grant_id=grant.grant_id, kind=grant.kind,
                    generation=int(grant.generation), **base)
            if reason == REASON_GRANT_EXPIRED:
                await _mark_expired(db, grant, ts)
            last_reason = reason
        return GrantDecision(False, reason_code=last_reason, **base)
    except Exception:
        logger.warning("[action-grants] verification failed — fail closed",
                       exc_info=True)
        return GrantDecision(
            False, reason_code=REASON_GRANT_STORE_UNAVAILABLE, **base)


async def check_generation(db, grant_id, generation, *,
                           now: float | int | None = None
                           ) -> tuple[bool, str]:
    """Executor recheck before a side effect: token, state, expiry, stop."""
    conn = _conn_of(db)
    if conn is None:
        return False, REASON_GRANT_STORE_UNAVAILABLE
    try:
        grant = await _load_grant(conn, grant_id)
        if grant is None:
            return False, REASON_GRANT_NOT_FOUND
        try:
            expected = int(generation)
        except (TypeError, ValueError):
            return False, REASON_GRANT_INVALID
        reason = _state_reason(grant)
        if reason:
            return False, reason
        if int(grant.generation) != expected:
            return False, REASON_GRANT_GENERATION_MISMATCH
        ts = _now(now)
        if grant.expires_at is not None and ts >= int(grant.expires_at):
            await _mark_expired(db, grant, ts)
            return False, REASON_GRANT_EXPIRED
        if await _grant_stopped(conn, grant):
            return False, REASON_GRANT_EMERGENCY_STOP
        return True, ""
    except Exception:
        logger.warning("[action-grants] generation check failed — fail closed",
                       exc_info=True)
        return False, REASON_GRANT_STORE_UNAVAILABLE


@_serialized_mutation
async def extend_grant_expiry(db, grant_id, *, not_before,
                              now: float | int | None = None) -> bool:
    """Extend an ACTIVE grant's expiry to ``not_before`` (never shortens).

    The shop task bridge issues the grant from the paid term before the typed
    plan exists. A one-off scheduled occurrence can land exactly on that term
    boundary, so the already-authorized capability would expire at the instant
    the task becomes due (live defect P2). Extending only the expiry keeps the
    grant valid for the whole *bounded* directive without changing its scope,
    capabilities, owner, state or generation. A revoked/consumed/stopped or
    already-expired grant is never resurrected (fail-closed).
    """
    conn = _conn_of(db)
    if conn is None:
        return False
    grant_id = _clean(grant_id)
    target = _int_or_none(not_before)
    if not grant_id or target is None:
        return False
    ts = _now(now)
    try:
        cursor = await conn.execute(
            "UPDATE %s SET expires_at=? WHERE grant_id=? AND state=? "
            "AND expires_at IS NOT NULL AND expires_at > ? AND expires_at < ?"
            % ACTION_GRANTS_TABLE,
            (int(target), grant_id, STATE_ACTIVE, ts, int(target)))
        await conn.commit()
        return int(cursor.rowcount or 0) > 0
    except Exception:
        logger.warning("[action-grants] expiry extension failed | grant=%s",
                       grant_id, exc_info=True)
        return False


@_serialized_mutation
async def revoke_grant(db, grant_id, *, reason: str = "",
                       actor_user_id=None, bump_generation: bool = True,
                       now: float | int | None = None) -> bool:
    """Revoke an active grant atomically; already-revoked is idempotent."""
    conn = _conn_of(db)
    if conn is None:
        return False
    grant_id = _clean(grant_id)
    if not grant_id:
        return False
    ts = _now(now)
    try:
        cursor = await conn.execute(
            "UPDATE %s SET state=?, reason=?, generation=generation+%d "
            "WHERE grant_id=? AND state=?" % (
                ACTION_GRANTS_TABLE, 1 if bump_generation else 0),
            (STATE_REVOKED, _clean(reason, 128) or "revoked", grant_id,
             STATE_ACTIVE))
        await conn.commit()
        revoked_now = int(cursor.rowcount or 0) > 0
        if revoked_now:
            logger.info(
                "[action-grants] revoked | grant=%s | actor=%s | reason=%s",
                grant_id, actor_user_id if actor_user_id is not None else "-",
                _clean(reason, 128) or "-")
        else:
            grant = await _load_grant(conn, grant_id)
            return bool(grant is not None and grant.state == STATE_REVOKED)
        return True
    except Exception:
        await _rollback_quietly(db)
        logger.warning("[action-grants] revoke failed | grant=%s", grant_id,
                       exc_info=True)
        return False


async def _usage_count(conn, grant_id) -> int:
    cursor = await conn.execute(
        "SELECT COUNT(*) AS c FROM %s WHERE grant_id=? "
        "AND result='consumed'" % ACTION_GRANT_USAGES_TABLE,
        (str(grant_id),))
    row = await cursor.fetchone()
    if row is None:
        return 0
    return int(row["c"] if hasattr(row, "keys") else row[0] or 0)


@_serialized_mutation
async def consume_for_action(db, grant_id, action_key, *,
                             now: float | int | None = None
                             ) -> ConsumeResult:
    """Idempotently consume one action key; max_uses enforces no double spend."""
    conn = _conn_of(db)
    if conn is None:
        return ConsumeResult(False, REASON_GRANT_STORE_UNAVAILABLE)
    grant = await _load_grant(conn, _clean(grant_id))
    if grant is None:
        return ConsumeResult(False, REASON_GRANT_NOT_FOUND)
    key = _clean(action_key, 256)
    if not key:
        return ConsumeResult(False, REASON_GRANT_INVALID)
    ts = _now(now)
    # An exact retry of an already-consumed action is idempotent; it must not
    # spend a second use. A revoked/expired/stopped grant still denies.
    cursor = await conn.execute(
        "SELECT 1 FROM %s WHERE grant_id=? AND action_key=?" % (
            ACTION_GRANT_USAGES_TABLE),
        (grant.grant_id, key))
    duplicate = await cursor.fetchone() is not None
    if duplicate:
        if await _grant_stopped(conn, grant):
            return ConsumeResult(False, REASON_GRANT_EMERGENCY_STOP,
                                 True, await _usage_count(conn, grant.grant_id))
        if grant.state in (STATE_REVOKED, STATE_EXPIRED):
            return ConsumeResult(False, _state_reason(grant), True,
                                 await _usage_count(conn, grant.grant_id))
        return ConsumeResult(True, "", True,
                             await _usage_count(conn, grant.grant_id))
    reason = _state_reason(grant)
    if reason:
        return ConsumeResult(False, reason, False,
                             await _usage_count(conn, grant.grant_id))
    if grant.expires_at is not None and ts >= int(grant.expires_at):
        # Already inside ``_write_scope``: use the unlocked core and let this
        # outer unit of work commit the marking (no nested commit/lock).
        await _mark_expired_core(conn, grant)
        await conn.commit()
        return ConsumeResult(False, REASON_GRANT_EXPIRED)
    if await _grant_stopped(conn, grant):
        return ConsumeResult(False, REASON_GRANT_EMERGENCY_STOP)
    max_uses = grant.max_uses
    # Single statement: insert only while the max has not been reached.
    cursor = await conn.execute(
        "INSERT OR IGNORE INTO %s (grant_id, action_key, used_at, result) "
        "SELECT ?, ?, ?, 'consumed' WHERE ? IS NULL OR ("
        " SELECT COUNT(*) FROM %s u WHERE u.grant_id=? "
        " AND u.result='consumed') < ?" % (
            ACTION_GRANT_USAGES_TABLE, ACTION_GRANT_USAGES_TABLE),
        (grant.grant_id, key, ts, max_uses, grant.grant_id, max_uses))
    await conn.commit()
    inserted = int(cursor.rowcount or 0) > 0
    count = await _usage_count(conn, grant.grant_id)
    if max_uses is not None and count >= int(max_uses):
        await conn.execute(
            "UPDATE %s SET state=?, reason=? WHERE grant_id=? AND state=?" % (
                ACTION_GRANTS_TABLE),
            (STATE_CONSUMED, REASON_GRANT_CONSUMED, grant.grant_id,
             STATE_ACTIVE))
        await conn.commit()
    if not inserted:
        return ConsumeResult(False, REASON_GRANT_CONSUMED, False, count)
    return ConsumeResult(True, "", False, count)


async def _managed_action_identity(conn, ref: str) -> tuple[str, str] | None:
    """Durable ``(grant_id, scope_key)`` bound to ``action_ref``, if any."""
    cursor = await conn.execute(
        "SELECT grant_id, scope_key FROM %s WHERE action_ref=?" % (
            ACTION_MANAGED_ACTIONS_TABLE), (ref,))
    row = await cursor.fetchone()
    if row is None:
        return None
    keys = getattr(row, "keys", None)
    return (str(row["grant_id"] if keys else row[0] or ""),
            str(row["scope_key"] if keys else row[1] or ""))


@_serialized_mutation
async def register_managed_action(
        db, *, action_ref: str, grant_id: str = "",
        scope_key: str = SCOPE_GLOBAL, generation: int = 0,
        now: float | int | None = None) -> bool:
    """Register a queued/running managed action for emergency cancellation.

    Registration is idempotent for the same durable identity: retrying an
    ``action_ref`` that is already bound to the same ``grant_id`` and
    ``scope_key`` reports success instead of failure. That row *is* the state
    the retry needs (a crash between registration and the effect must resume
    the approved action), and the executor gate still re-reads the live row,
    so an emergency-stopped row stays denied. A different grant or scope for
    an existing ``action_ref`` is a real conflict and fails closed.
    """
    conn = _conn_of(db)
    if conn is None:
        return False
    ref = _clean(action_ref)
    if not ref:
        return False
    grant = _clean(grant_id)
    scope = _normalize_scope_key(scope_key)
    ts = _now(now)
    try:
        cursor = await conn.execute(
            "INSERT OR IGNORE INTO %s (action_ref, grant_id, scope_key, "
            "state, generation, reason, created_at, updated_at) "
            "VALUES (?,?,?, 'queued', ?, '', ?, ?)" % (
                ACTION_MANAGED_ACTIONS_TABLE),
            (ref, grant, scope, int(generation or 0), ts, ts))
        await conn.commit()
        if int(cursor.rowcount or 0) > 0:
            return True
        existing = await _managed_action_identity(conn, ref)
        if existing == (grant, scope):
            logger.info("[action-grants] managed action already registered | "
                        "action=%s", ref)
            return True
        logger.warning("[action-grants] managed action ref conflict — fail "
                       "closed | action=%s", ref)
        return False
    except Exception:
        logger.warning("[action-grants] managed action register failed | "
                       "action=%s", ref, exc_info=True)
        return False


async def managed_action_cancelled(db, action_ref: str) -> bool:
    """True when the durable stop marked this managed action cancelled."""
    conn = _conn_of(db)
    if conn is None:
        return False
    cursor = await conn.execute(
        "SELECT state FROM %s WHERE action_ref=?" % ACTION_MANAGED_ACTIONS_TABLE,
        (_clean(action_ref),))
    row = await cursor.fetchone()
    return bool(row is not None and str(
        row["state"] if hasattr(row, "keys") else row[0]) == "cancelled")


@_serialized_mutation
async def mark_managed_action_running(
        db, action_ref: str, *, now: float | int | None = None) -> bool:
    """Transition queued→running (checked by ``managed_action_gate``)."""
    conn = _conn_of(db)
    if conn is None:
        return False
    ref = _clean(action_ref)
    if not ref:
        return False
    try:
        cursor = await conn.execute(
            "UPDATE %s SET state='running', updated_at=? "
            "WHERE action_ref=? AND state='queued'" % (
                ACTION_MANAGED_ACTIONS_TABLE),
            (_now(now), ref))
        await conn.commit()
        return int(cursor.rowcount or 0) > 0
    except Exception:
        logger.warning("[action-grants] managed action start failed | "
                       "action=%s", ref, exc_info=True)
        return False


@_serialized_mutation
async def finish_managed_action(
        db, action_ref: str, *, state: str = "completed",
        reason: str = "", now: float | int | None = None) -> bool:
    """Close a managed action after its step actually settled.

    Only the two live states may be closed; an emergency stop that already
    marked the row ``cancelled`` is never overwritten. This keeps a later
    stop from reporting already-finished steps as cancelled work.
    """
    ref = _clean(action_ref)
    target = _clean(state, 32) or "completed"
    if not ref or target not in ("completed", "failed"):
        return False
    conn = _conn_of(db)
    if conn is None:
        return False
    try:
        cursor = await conn.execute(
            "UPDATE %s SET state=?, reason=?, updated_at=? "
            "WHERE action_ref=? AND state IN ('queued','running')" % (
                ACTION_MANAGED_ACTIONS_TABLE),
            (target, _clean(reason, 128), _now(now), ref))
        await conn.commit()
        return int(cursor.rowcount or 0) > 0
    except Exception:
        await _rollback_quietly(db)
        logger.warning("[action-grants] managed action finish failed | "
                       "action=%s", ref, exc_info=True)
        return False


@_serialized_mutation
async def cancel_managed_action(
        db, action_ref: str, *, reason: str = "admin_cancel",
        actor_user_id=None, now: float | int | None = None) -> bool:
    """Cancel one queued/running managed action (per-action admin control).

    An emergency stop cancels a whole scope; this targets a single logical
    action without touching other work. The executor gate reads the durable
    row, so an already-cancelled action cannot resume even after a stop is
    cleared. Already-cancelled is idempotent; finished/unknown is not cancel.
    """
    ref = _clean(action_ref)
    if not ref:
        return False
    conn = _conn_of(db)
    if conn is None:
        return False
    try:
        cursor = await conn.execute(
            "UPDATE %s SET state='cancelled', reason=?, updated_at=? "
            "WHERE action_ref=? AND state IN ('queued','running')" % (
                ACTION_MANAGED_ACTIONS_TABLE),
            (_clean(reason, 128) or "cancelled", _now(now), ref))
        await conn.commit()
        if int(cursor.rowcount or 0) > 0:
            logger.info("[action-grants] managed action cancelled | "
                        "action=%s | actor=%s", ref,
                        actor_user_id if actor_user_id is not None else "-")
            return True
        cursor = await conn.execute(
            "SELECT state FROM %s WHERE action_ref=?" % (
                ACTION_MANAGED_ACTIONS_TABLE), (ref,))
        row = await cursor.fetchone()
        return bool(row is not None and str(
            row["state"] if hasattr(row, "keys") else row[0]) == "cancelled")
    except Exception:
        await _rollback_quietly(db)
        logger.warning("[action-grants] managed action cancel failed | "
                       "action=%s", ref, exc_info=True)
        return False


async def managed_action_gate(
        db, action_ref: str, *, scope_key: str) -> tuple[bool, str]:
    """Executor gate before a managed side effect.

    ``action_ref`` and ``scope_key`` are mandatory. Unknown, cancelled or
    foreign-scope actions are denied; any store error is denied. This closes
    the window where a stop is cleared but the cancelled action would resume.
    """
    ref = _clean(action_ref)
    scope = _normalize_scope_key(scope_key) if scope_key is not None else ""
    if not ref or not scope:
        return False, REASON_MANAGED_ACTION_INVALID
    conn = _conn_of(db)
    if conn is None:
        return False, REASON_GRANT_STORE_UNAVAILABLE
    try:
        if await _scope_stopped(conn, scope):
            return False, REASON_GRANT_EMERGENCY_STOP
        cursor = await conn.execute(
            "SELECT state, scope_key FROM %s WHERE action_ref=?" % (
                ACTION_MANAGED_ACTIONS_TABLE),
            (ref,))
        row = await cursor.fetchone()
        if row is None:
            return False, REASON_MANAGED_ACTION_UNKNOWN
        keys = getattr(row, "keys", None)
        state = str(row["state"] if keys else row[0])
        row_scope = str(row["scope_key"] if keys else row[1])
        if row_scope != scope:
            return False, REASON_MANAGED_ACTION_SCOPE_MISMATCH
        if state == "cancelled":
            return False, REASON_MANAGED_ACTION_CANCELLED
        if state not in ("queued", "running"):
            return False, REASON_MANAGED_ACTION_STATE_INVALID
        return True, ""
    except Exception:
        logger.warning("[action-grants] managed action gate failed — fail "
                       "closed | action=%s", ref, exc_info=True)
        return False, REASON_GRANT_STORE_UNAVAILABLE


def _affected_where(scope_key: str) -> tuple[str, tuple]:
    if str(scope_key or SCOPE_GLOBAL) == SCOPE_GLOBAL:
        return "1=1", ()
    return "scope_key=?", (str(scope_key),)


async def _control_generation(conn, scope_key: str) -> int:
    cursor = await conn.execute(
        "SELECT generation FROM %s WHERE scope_key=?" % ACTION_CONTROL_TABLE,
        (str(scope_key),))
    row = await cursor.fetchone()
    if row is None:
        return 0
    return int(row["generation"] if hasattr(row, "keys") else row[0] or 0)


async def _read_control_state(conn, scope_key: str):
    """Durable ``(stopped, generation)`` for a scope, or ``None`` if absent."""
    cursor = await conn.execute(
        "SELECT stopped, generation FROM %s WHERE scope_key=?" % (
            ACTION_CONTROL_TABLE),
        (str(scope_key),))
    row = await cursor.fetchone()
    if row is None:
        return None
    keys = getattr(row, "keys", None)
    stopped = bool(int((row["stopped"] if keys else row[0]) or 0))
    generation = int((row["generation"] if keys else row[1]) or 0)
    return stopped, generation


async def _audit_control(conn, *, scope_key: str, action: str, stopped: bool,
                         generation: int, reason: str, actor_user_id,
                         actor_source: str, request_id: str,
                         ts: int) -> None:
    await conn.execute(
        "INSERT INTO %s (scope_key, action, stopped, generation, reason, "
        "actor_user_id, actor_source, request_id, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)" % ACTION_CONTROL_AUDIT_TABLE,
        (str(scope_key), str(action), 1 if stopped else 0, int(generation),
         _clean(reason, 128), _int_or_none(actor_user_id),
         _clean(actor_source, 64), _clean(request_id, 128), int(ts)))


async def control_generation(db, scope_key: str = SCOPE_GLOBAL) -> int:
    """Current durable generation for a scope (``-1`` on store error)."""
    try:
        conn = _conn_of(db)
        if conn is None:
            return -1
        return await _control_generation(
            conn, _normalize_scope_key(scope_key))
    except Exception:
        return -1


@_serialized_mutation
async def engage_emergency_stop(
        db, *, scope_key: str = SCOPE_GLOBAL, reason: str = "",
        actor_user_id=None, actor_source: str = "admin",
        admin_verified: bool = False, expected_generation: int | None = None,
        request_id: str = "", now: float | int | None = None
        ) -> StopResult:
    """Server-side stop: no LLM, revokes grants and cancels managed actions.

    ``expected_generation`` is an optional compare-and-set token for callers
    that need replay protection; the admin route uses it for clear/resume.
    ``admin_verified`` must come from the existing ACL, never request data.
    """
    scope_key = _normalize_scope_key(scope_key)
    if not admin_verified:
        return StopResult(False, scope_key=scope_key,
                          reason_code=REASON_ADMIN_REQUIRED)
    conn = _conn_of(db)
    if conn is None:
        return StopResult(False, scope_key=scope_key,
                          reason_code=REASON_GRANT_STORE_UNAVAILABLE)
    ts = _now(now)
    where, params = _affected_where(scope_key)
    try:
        current = await _control_generation(conn, scope_key)
        if expected_generation is not None:
            try:
                expected = int(expected_generation)
            except (TypeError, ValueError):
                return StopResult(False, scope_key=scope_key,
                                  generation=current,
                                  reason_code=REASON_STALE_CONTROL_GENERATION)
            if expected != current:
                return StopResult(False, scope_key=scope_key,
                                  generation=current,
                                  reason_code=REASON_STALE_CONTROL_GENERATION)
        reason_text = _clean(reason, 128) or "emergency_stop"
        control_cursor = await conn.execute(
            "INSERT INTO %s (scope_key, stopped, generation, reason, "
            "updated_at, updated_by, updated_by_source) "
            "VALUES (?,1,1,?,?,?,?) "
            "ON CONFLICT(scope_key) DO UPDATE SET stopped=1, "
            "generation=action_control_state.generation+1, "
            "reason=excluded.reason, updated_at=excluded.updated_at, "
            "updated_by=excluded.updated_by, "
            "updated_by_source=excluded.updated_by_source "
            "WHERE action_control_state.generation = ?" % (
                ACTION_CONTROL_TABLE),
            (scope_key, reason_text, ts,
             _int_or_none(actor_user_id), _clean(actor_source, 64),
             current))
        if int(control_cursor.rowcount or 0) != 1:
            await _rollback_quietly(db)
            return StopResult(
                False, scope_key=scope_key,
                generation=await _control_generation(conn, scope_key),
                reason_code=REASON_STALE_CONTROL_GENERATION)
        generation = current + 1
        grants_cursor = await conn.execute(
            "UPDATE %s SET state=?, reason=?, generation=generation+1 "
            "WHERE state=? AND %s" % (
                ACTION_GRANTS_TABLE, where),
            (STATE_REVOKED, reason_text, STATE_ACTIVE) + params)
        actions_cursor = await conn.execute(
            "UPDATE %s SET state='cancelled', reason=?, "
            "generation=generation+1, updated_at=? "
            "WHERE state IN ('queued','running') AND %s" % (
                ACTION_MANAGED_ACTIONS_TABLE, where),
            (reason_text, ts) + params)
        await _audit_control(
            conn, scope_key=scope_key, action="stop", stopped=True,
            generation=generation, reason=reason_text,
            actor_user_id=actor_user_id, actor_source=actor_source,
            request_id=request_id, ts=ts)
        await conn.commit()
        # Return what is durable, not a value computed before the commit.
        durable = await _read_control_state(conn, scope_key)
        if durable is None:
            logger.error("[action-grants] stop committed but control row is "
                         "missing | scope=%s", scope_key)
            return StopResult(False, scope_key=scope_key,
                              reason_code=REASON_GRANT_STORE_UNAVAILABLE)
        durable_stopped, durable_generation = durable
        if not durable_stopped:
            logger.error("[action-grants] stop returned success but durable "
                         "state is not stopped | scope=%s | generation=%d",
                         scope_key, durable_generation)
            return StopResult(False, scope_key=scope_key,
                              generation=durable_generation,
                              reason_code=REASON_GRANT_STORE_UNAVAILABLE)
        _trigger_local_cancel(scope_key)
        revoked_count = int(grants_cursor.rowcount or 0)
        cancelled_count = int(actions_cursor.rowcount or 0)
        logger.warning(
            "[action-grants] EMERGENCY STOP | scope=%s | actor=%s | "
            "source=%s | reason=%s | generation=%d | revoked=%d | "
            "cancelled=%d | request=%s",
            scope_key, actor_user_id if actor_user_id is not None else "-",
            _clean(actor_source, 64) or "-", reason_text, durable_generation,
            revoked_count, cancelled_count, _clean(request_id, 128) or "-")
        return StopResult(
            True, scope_key=scope_key, generation=durable_generation,
            revoked_grants=revoked_count, cancelled_actions=cancelled_count)
    except Exception:
        await _rollback_quietly(db)
        logger.warning("[action-grants] emergency stop failed | scope=%s",
                       scope_key, exc_info=True)
        return StopResult(False, scope_key=scope_key,
                          reason_code=REASON_GRANT_STORE_UNAVAILABLE)



@_serialized_mutation
async def clear_emergency_stop(
        db, *, scope_key: str = SCOPE_GLOBAL, actor_user_id=None,
        actor_source: str = "admin", reason: str = "",
        admin_verified: bool = False, expected_generation: int | None = None,
        request_id: str = "", now: float | int | None = None
        ) -> StopResult:
    """Clear a stop for the exact scope; revoked grants are not revived.

    ``expected_generation`` is the replay guard: an old clear captured before
    a newer stop does not match the current generation and is rejected.
    """
    scope_key = _normalize_scope_key(scope_key)
    if not admin_verified:
        return StopResult(False, scope_key=scope_key,
                          reason_code=REASON_ADMIN_REQUIRED)
    conn = _conn_of(db)
    if conn is None:
        return StopResult(False, scope_key=scope_key,
                          reason_code=REASON_GRANT_STORE_UNAVAILABLE)
    ts = _now(now)
    try:
        current = await _control_generation(conn, scope_key)
        if expected_generation is None:
            return StopResult(False, scope_key=scope_key,
                              generation=current,
                              reason_code=REASON_STALE_CONTROL_GENERATION)
        try:
            expected = int(expected_generation)
        except (TypeError, ValueError):
            return StopResult(False, scope_key=scope_key,
                              generation=current,
                              reason_code=REASON_STALE_CONTROL_GENERATION)
        if expected != current:
            return StopResult(False, scope_key=scope_key,
                              generation=current,
                              reason_code=REASON_STALE_CONTROL_GENERATION)
        reason_text = _clean(reason, 128)
        control_cursor = await conn.execute(
            "INSERT INTO %s (scope_key, stopped, generation, reason, "
            "updated_at, updated_by, updated_by_source) "
            "VALUES (?,0,1,?,?,?,?) "
            "ON CONFLICT(scope_key) DO UPDATE SET stopped=0, "
            "generation=action_control_state.generation+1, "
            "reason=excluded.reason, updated_at=excluded.updated_at, "
            "updated_by=excluded.updated_by, "
            "updated_by_source=excluded.updated_by_source "
            "WHERE action_control_state.generation = ?" % (
                ACTION_CONTROL_TABLE),
            (scope_key, reason_text, ts,
             _int_or_none(actor_user_id), _clean(actor_source, 64),
             current))
        if int(control_cursor.rowcount or 0) != 1:
            await _rollback_quietly(db)
            return StopResult(
                False, scope_key=scope_key,
                generation=await _control_generation(conn, scope_key),
                reason_code=REASON_STALE_CONTROL_GENERATION)
        generation = current + 1
        await _audit_control(
            conn, scope_key=scope_key, action="clear", stopped=False,
            generation=generation, reason=reason_text,
            actor_user_id=actor_user_id, actor_source=actor_source,
            request_id=request_id, ts=ts)
        await conn.commit()
        # Return what is durable, not a value computed before the commit.
        durable = await _read_control_state(conn, scope_key)
        if durable is None:
            logger.error("[action-grants] clear committed but control row is "
                         "missing | scope=%s", scope_key)
            return StopResult(False, scope_key=scope_key,
                              reason_code=REASON_GRANT_STORE_UNAVAILABLE)
        durable_stopped, durable_generation = durable
        if durable_stopped:
            logger.error("[action-grants] clear returned success but durable "
                         "state is still stopped | scope=%s | generation=%d",
                         scope_key, durable_generation)
            return StopResult(True, scope_key=scope_key,
                              generation=durable_generation,
                              reason_code=REASON_GRANT_STORE_UNAVAILABLE)
        _clear_local_cancel(scope_key)
        logger.warning(
            "[action-grants] emergency stop cleared | scope=%s | actor=%s | "
            "source=%s | generation=%d | request=%s", scope_key,
            actor_user_id if actor_user_id is not None else "-",
            _clean(actor_source, 64) or "-", durable_generation,
            _clean(request_id, 128) or "-")
        return StopResult(False, scope_key=scope_key,
                          generation=durable_generation, reason_code="")
    except Exception:
        await _rollback_quietly(db)
        logger.warning("[action-grants] emergency stop clear failed | "
                       "scope=%s", scope_key, exc_info=True)
        return StopResult(False, scope_key=scope_key,
                          reason_code=REASON_GRANT_STORE_UNAVAILABLE)



__all__ = [
    "KIND_MODERATION", "KIND_PAID_DIRECTIVE", "KIND_IDENTITY_CHANGE",
    "KIND_EXTERNAL_SEND", "GRANT_KINDS", "STATE_ACTIVE", "STATE_REVOKED",
    "STATE_EXPIRED", "STATE_CONSUMED", "GRANT_STATES", "SOURCE_STARS_ORDER",
    "SOURCE_ZERO_PRICE", "SOURCE_ADMIN_FREE", "SOURCE_MODERATION_VOTE",
    "SOURCE_MANUAL_ADMIN", "SOURCE_SYSTEM", "SOURCE_KINDS",
    "AUTHORIZATION_ADMIN_BYPASS", "SCOPE_GLOBAL", "REASON_GRANT_NOT_FOUND",
    "REASON_GRANT_INVALID", "REASON_GRANT_EXPIRED", "REASON_GRANT_REVOKED",
    "REASON_GRANT_CONSUMED", "REASON_GRANT_ACTOR_MISMATCH",
    "REASON_GRANT_CHAT_MISMATCH", "REASON_GRANT_CAPABILITY_MISMATCH",
    "REASON_GRANT_PARAM_MISMATCH", "REASON_GRANT_KIND_MISMATCH",
    "REASON_GRANT_GENERATION_MISMATCH", "REASON_GRANT_EMERGENCY_STOP",
    "REASON_GRANT_STORE_UNAVAILABLE", "REASON_GRANT_IDEMPOTENCY_CONFLICT",
    "REASON_GRANT_INVALID_KIND", "REASON_GRANT_INVALID_SCOPE",
    "REASON_ADMIN_REQUIRED", "REASON_STALE_CONTROL_GENERATION",
    "REASON_MANAGED_ACTION_INVALID", "REASON_MANAGED_ACTION_UNKNOWN",
    "REASON_MANAGED_ACTION_CANCELLED",
    "REASON_MANAGED_ACTION_SCOPE_MISMATCH",
    "REASON_MANAGED_ACTION_STATE_INVALID",
    "SENSITIVE_SCOPE_KINDS", "ACTION_GRANTS_SCHEMA_VERSION",
    "ACTION_GRANTS_MIGRATION_STEP_NAME", "ACTION_GRANTS_TABLE",
    "ACTION_GRANT_USAGES_TABLE", "ACTION_CONTROL_TABLE",
    "ACTION_CONTROL_AUDIT_TABLE", "ACTION_MANAGED_ACTIONS_TABLE",
    "ACTION_GRANTS_DDL_SQLITE", "ACTION_GRANTS_INDEX_DDL",
    "ActionGrant", "GrantIssueResult",
    "GrantDecision", "ConsumeResult", "StopResult", "scope_key_for",
    "init_schema", "bind_dispatch_decision", "reset_dispatch_decision",
    "pending_dispatch_decision", "reset_local_state", "cancellation_event",
    "issue_grant", "issue_admin_free_grant", "verify_dispatch",
    "check_generation", "extend_grant_expiry", "revoke_grant",
    "consume_for_action", "get_grant",
    "register_managed_action", "managed_action_cancelled",
    "mark_managed_action_running", "finish_managed_action",
    "cancel_managed_action",
    "managed_action_gate", "is_stopped",
    "control_generation", "engage_emergency_stop", "clear_emergency_stop",
    "ControlDatabaseUnavailable", "set_control_db", "get_control_db",
    "reset_control_db",
]

def grant_authority_view(grant: ActionGrant) -> dict:
    """Read-only formal bindings of a durable grant (EFFECT-AUTHORITY-01).

    Единая проекция для ``effect_authority``/UI: ids, состояние, срок,
    generation, source/basis и замороженные scope params/binding. Сама по
    себе ничего не разрешает и не меняет; решение принимает guard.
    """
    scope = grant.scope if isinstance(grant.scope, dict) else {}
    params = scope.get("params")
    binding = scope.get("binding")
    return {
        "grant_id": grant.grant_id,
        "kind": grant.kind,
        "owner_user_id": grant.owner_user_id,
        "chat_id": grant.chat_id,
        "scope_key": grant.scope_key,
        "capabilities": tuple(grant.capabilities),
        "order_id": grant.order_id,
        "session_id": grant.session_id,
        "intent_id": grant.intent_id,
        "revision": int(grant.revision),
        "generation": int(grant.generation),
        "state": grant.state,
        "expires_at": grant.expires_at,
        "source_kind": grant.source_kind,
        "authorization_source": grant.authorization_source,
        "global": scope.get("global") is True,
        "params": dict(params) if isinstance(params, dict) else {},
        "binding": dict(binding) if isinstance(binding, dict) else {},
        "obligation_id": str(getattr(grant, "obligation_id", "") or ""),
    }
