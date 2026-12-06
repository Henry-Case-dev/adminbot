"""OBLIGATIONS-CORE — the single durable journal of external effects.

This module owns the additive v62 DDL (columns + ``obligation_effects`` table)
and the small, explicit state machine for observed external effects.  It is a
*journal*, not a second executor: the existing ``managed_directives`` runner,
``task_jobs`` queue, ``shop_ledger`` refund outbox and ``shop_service_claims``
claim registry keep their jobs.

Effect key (contract §2.3)::

    effect_key = logical_run_key + ':' + step_index + ':' + occurrence_index

Missing parts are ``-1`` (never NULL), so ``UNIQUE (logical_run_key,
step_index, occurrence_index)`` actually deduplicates.  ``resource_key`` is
metadata on the effect, not part of its identity; one step may occupy several
resources by using several steps/effects.

Same-transaction rule (contract §2.4): the journal helpers accept the raw
connection of the caller's write transaction.  A step transition and its
``pending``/terminal effect row therefore commit or roll back together.  The
helpers are deliberately quiet when the v62 schema is absent (a pre-v62 test
fixture or a code-only rollback): they return ``False`` instead of breaking
the still-valid old behaviour.  In production the v62 migration runs before
workers start.

State machine::

    pending -> applied | unknown | failed | superseded
    applied -> reverted | superseded
    unknown -> applied | failed | superseded | reverted
    failed  -> (terminal)
    superseded / reverted -> (terminal)
"""
from __future__ import annotations

import time
from typing import Any, Mapping

from services import obligation_model as model


class EffectJournalError(RuntimeError):
    """A required durable effect-journal write could not be proven.

    The journal is part of the same transaction as a step transition.  A
    caller that receives this error must roll the transition back (or leave the
    step owned by a stale lease) instead of performing an external effect with
    no durable marker.
    """


#: ``(table, [(column, declaration), ...])`` — each ALTER is guarded by
#: ``PRAGMA table_info`` because SQLite has no ``ADD COLUMN IF NOT EXISTS``.
OBLIGATION_ADDITIVE_COLUMNS: tuple[
        tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("action_directives", (
        ("obligation_id", "TEXT NOT NULL DEFAULT ''"),
        ("indefinite", "INTEGER NOT NULL DEFAULT 0"),
        ("terms_version", "INTEGER NOT NULL DEFAULT 0"),
        ("plan_hash", "TEXT NOT NULL DEFAULT ''"),
        ("effect_state", "TEXT NOT NULL DEFAULT 'none'"),
        ("reconcile_state", "TEXT NOT NULL DEFAULT 'none'"),
        ("last_reconciled_at", "INTEGER"),
    )),
    ("shop_orders", (("obligation_id", "TEXT"),)),
    ("action_grants", (("obligation_id", "TEXT"),)),
    ("action_managed_actions", (("obligation_id", "TEXT"),)),
    ("shop_service_claims", (("obligation_id", "TEXT"),)),
    ("shop_replacements", (("obligation_id", "TEXT"),)),
    ("shop_votes", (("obligation_id", "TEXT"),)),
    ("action_directive_steps", (
        ("logical_run_key", "TEXT NOT NULL DEFAULT ''"),
        ("operation_key", "TEXT NOT NULL DEFAULT ''"),
        ("effect_ref", "TEXT NOT NULL DEFAULT ''"),
        ("effect_state", "TEXT NOT NULL DEFAULT 'none'"),
    )),
    ("task_jobs", (("logical_run_key", "TEXT"),)),
)

#: Indexes that depend on one of the additive columns above.
OBLIGATION_ADDITIVE_INDEXES: tuple[tuple[str, str], ...] = (
    ("action_directives",
     "CREATE INDEX IF NOT EXISTS idx_action_directives_obligation "
     "ON action_directives(obligation_id)"),
    ("shop_orders",
     "CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_orders_obligation "
     "ON shop_orders(obligation_id) WHERE obligation_id IS NOT NULL"),
    ("action_grants",
     "CREATE INDEX IF NOT EXISTS idx_action_grants_obligation "
     "ON action_grants(obligation_id)"),
    ("shop_service_claims",
     "CREATE INDEX IF NOT EXISTS idx_shop_claims_obligation "
     "ON shop_service_claims(obligation_id)"),
    ("shop_replacements",
     "CREATE INDEX IF NOT EXISTS idx_shop_replacements_obligation "
     "ON shop_replacements(obligation_id)"),
    ("shop_votes",
     "CREATE INDEX IF NOT EXISTS idx_shop_votes_obligation "
     "ON shop_votes(obligation_id)"),
    ("task_jobs",
     "CREATE UNIQUE INDEX IF NOT EXISTS idx_task_jobs_logical_run_active "
     "ON task_jobs(logical_run_key) WHERE logical_run_key IS NOT NULL "
     "AND status IN ('queued','running')"),
    ("task_jobs",
     "CREATE INDEX IF NOT EXISTS idx_task_jobs_owner_kind_run "
     "ON task_jobs(owner, kind, logical_run_key)"),
    ("task_jobs",
     "CREATE INDEX IF NOT EXISTS idx_task_jobs_logical_run_terminal "
     "ON task_jobs(logical_run_key, status) WHERE logical_run_key IS NOT NULL "
     "AND status IN ('completed','failed','cancelled','interrupted')"),
)

#: Effect journal table (additive; old code never reads it).
OBLIGATION_EFFECTS_TABLE = "obligation_effects"
OBLIGATION_EFFECTS_DDL = """
CREATE TABLE IF NOT EXISTS obligation_effects (
    effect_key        TEXT PRIMARY KEY,
    obligation_id     TEXT NOT NULL,
    order_id          TEXT,
    logical_run_key   TEXT NOT NULL,
    occurrence_index  INTEGER NOT NULL DEFAULT -1,
    step_index        INTEGER NOT NULL DEFAULT -1,
    resource_key      TEXT NOT NULL DEFAULT '',
    effect_kind       TEXT NOT NULL,
    desired_json      TEXT NOT NULL DEFAULT '{}',
    observed_json     TEXT NOT NULL DEFAULT '{}',
    state             TEXT NOT NULL
        CHECK (state IN ('pending','applied','unknown','superseded','reverted','failed')),
    provider_receipt  TEXT NOT NULL DEFAULT '',
    applied_at        INTEGER,
    expected_until    INTEGER,
    reconciled_at     INTEGER,
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL,
    resource_seq      INTEGER,
    UNIQUE (logical_run_key, step_index, occurrence_index)
)
"""
#: Columns added to an already-existing v62 effect journal.  ``resource_seq`` is
#: the durable monotonic settlement order: a stale executor can only settle
#: rows older than its own effect, never a newer operation's provenance.
OBLIGATION_EFFECTS_ADDITIVE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("resource_seq", "INTEGER"),
)
OBLIGATION_EFFECTS_INDEXES: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_obligation_effects_state "
    "ON obligation_effects(state, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_obligation_effects_order "
    "ON obligation_effects(order_id)",
    "CREATE INDEX IF NOT EXISTS idx_obligation_effects_resource "
    "ON obligation_effects(resource_key, state)",
    "CREATE INDEX IF NOT EXISTS idx_obligation_effects_obligation "
    "ON obligation_effects(obligation_id, state)",
)

#: Terminal/settled states are never rewritten by a late stale writer.
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    model.EFFECT_PENDING: frozenset({
        model.EFFECT_APPLIED, model.EFFECT_UNKNOWN, model.EFFECT_FAILED,
        model.EFFECT_SUPERSEDED,
    }),
    model.EFFECT_APPLIED: frozenset({
        model.EFFECT_REVERTED, model.EFFECT_SUPERSEDED,
    }),
    model.EFFECT_UNKNOWN: frozenset({
        model.EFFECT_APPLIED, model.EFFECT_FAILED, model.EFFECT_SUPERSEDED,
        model.EFFECT_REVERTED,
    }),
    model.EFFECT_FAILED: frozenset(),
    model.EFFECT_SUPERSEDED: frozenset(),
    model.EFFECT_REVERTED: frozenset(),
}


def _now(now: float | int | None = None) -> int:
    return int(now if now is not None else time.time())


def _missing_schema(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "no such table" in text or "no such column" in text


async def _table_exists(conn, table: str) -> bool:
    cursor = await conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (str(table),))
    return await cursor.fetchone() is not None


async def _columns(conn, table: str) -> set[str]:
    cursor = await conn.execute(f"PRAGMA table_info({table})")
    names: set[str] = set()
    for row in await cursor.fetchall():
        try:
            names.add(str(row["name"]))
        except (TypeError, KeyError, IndexError):
            try:
                names.add(str(row[1]))
            except (TypeError, IndexError):
                continue
    return names


def _obligation_for_row(order_id: Any, directive_id: Any) -> str:
    return model.legacy_obligation_id(
        order_id=order_id, directive_id=directive_id)


async def _backfill_column(conn, table: str, *,
                           anchor_expr: str,
                           directive_anchor: bool = False,
                           fallback_anchor_expr: str | None = None,
                           require_anchor: bool = False) -> None:
    """Fill an empty ``obligation_id`` deterministically.

    Rows are read in Python because SQLite has no SHA-256 function; the update
    is scoped to rows still holding the additive default so a rerun is a no-op
    and a later explicit id is never overwritten.

    ``fallback_anchor_expr`` gives the directive-namespace anchor for rows
    whose primary (order) anchor is empty; an orderless directive must never be
    hashed through the order namespace (contract §2.1.1).  ``require_anchor``
    skips rows with no real anchor instead of writing a hash of an empty string
    (the contract keeps ``action_grants.obligation_id`` empty where
    ``order_id`` is NULL).
    """
    columns = f"rowid AS _rid, {anchor_expr} AS _anchor"
    if fallback_anchor_expr is not None:
        columns += f", {fallback_anchor_expr} AS _fallback"
    try:
        cursor = await conn.execute(
            f"SELECT {columns} FROM {table} "
            "WHERE obligation_id IS NULL OR obligation_id=''")
    except Exception as exc:      # noqa: BLE001 — table/column absent
        if _missing_schema(exc):
            return
        raise
    rows = await cursor.fetchall()
    for row in rows:
        fallback = None
        try:
            rid = row["_rid"]
            anchor = row["_anchor"]
            if fallback_anchor_expr is not None:
                fallback = row["_fallback"]
        except (TypeError, KeyError, IndexError):
            rid, anchor = row[0], row[1]
            if fallback_anchor_expr is not None:
                fallback = row[2]
        use_directive_anchor = directive_anchor
        if fallback_anchor_expr is not None and not str(anchor or ""):
            anchor = fallback
            use_directive_anchor = True
        if require_anchor and not str(anchor or ""):
            continue
        obligation_id = (
            model.legacy_obligation_id_for_directive(anchor)
            if use_directive_anchor
            else model.legacy_obligation_id_for_order(anchor))
        await conn.execute(
            f"UPDATE {table} SET obligation_id=? WHERE rowid=? "
            "AND (obligation_id IS NULL OR obligation_id='')",
            (obligation_id, rid))


async def ensure_journal_schema(conn) -> None:
    """Idempotently install/upgrade the v62 effect-journal shape.

    The original v62 migration step is skipped once a database is marked v62,
    so later additive columns need their own forward step.  This function only
    creates the table/indexes and adds nullable columns; it never rewrites or
    deletes existing rows and is safe to repeat.
    """
    await conn.execute(OBLIGATION_EFFECTS_DDL)
    columns = await _columns(conn, OBLIGATION_EFFECTS_TABLE)
    for name, declaration in OBLIGATION_EFFECTS_ADDITIVE_COLUMNS:
        if name in columns:
            continue
        try:
            await conn.execute(
                f"ALTER TABLE {OBLIGATION_EFFECTS_TABLE} "
                f"ADD COLUMN {name} {declaration}")
        except Exception as exc:      # noqa: BLE001 - concurrent starter
            if "duplicate column name" not in str(exc).lower():
                raise
    for statement in OBLIGATION_EFFECTS_INDEXES:
        await conn.execute(statement)
    await conn.commit()


async def apply_v62(conn) -> None:
    """Apply the additive v62 obligation substrate idempotently.

    ``conn`` is the canonical database connection (``DatabaseService.db``).
    The function is safe on a repeat run and on a database where some owner
    tables are absent (a pre-shop/pre-grants fixture); it never drops or
    rewrites existing rows.
    """
    # 1) additive columns + their indexes
    for table, columns in OBLIGATION_ADDITIVE_COLUMNS:
        if not await _table_exists(conn, table):
            continue
        existing = await _columns(conn, table)
        for name, declaration in columns:
            if name not in existing:
                await conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
    await conn.commit()
    for table, statement in OBLIGATION_ADDITIVE_INDEXES:
        if await _table_exists(conn, table):
            await conn.execute(statement)
    await conn.commit()

    # 2) one effect journal + indexes
    await ensure_journal_schema(conn)

    # 3) deterministic legacy backfill (one ``ob1_`` namespace)
    if await _table_exists(conn, "action_directives"):
        # Order-anchored rows use the order namespace; an orderless direct/free
        # directive uses ``legacy:directive:`` (contract §2.1.1), never the
        # order namespace with an empty anchor.
        await _backfill_column(
            conn, "action_directives", anchor_expr="order_id",
            fallback_anchor_expr="directive_id")
    if await _table_exists(conn, "shop_orders"):
        await _backfill_column(conn, "shop_orders", anchor_expr="order_id")
    if await _table_exists(conn, "shop_votes"):
        await _backfill_column(conn, "shop_votes", anchor_expr="order_id")
    if await _table_exists(conn, "shop_service_claims"):
        await _backfill_column(conn, "shop_service_claims",
                               anchor_expr="holder_order_id")
    if await _table_exists(conn, "shop_replacements"):
        await _backfill_column(conn, "shop_replacements",
                               anchor_expr="new_order_id")
    if await _table_exists(conn, "action_grants"):
        # Contract: ``hash(order_id) WHERE order_id IS NOT NULL``.
        await _backfill_column(conn, "action_grants", anchor_expr="order_id",
                               require_anchor=True)
    await conn.commit()

    # 4) legacy step logical run key (header must be backfilled first)
    if await _table_exists(conn, "action_directive_steps") \
            and await _table_exists(conn, "action_directives"):
        await _backfill_step_run_keys(conn)
    await conn.commit()


async def _backfill_step_run_keys(conn) -> None:
    try:
        header_cursor = await conn.execute(
            "SELECT directive_id, obligation_id, revision "
            "FROM action_directives")
        headers = {}
        for row in await header_cursor.fetchall():
            try:
                headers[str(row["directive_id"])] = (
                    str(row["obligation_id"] or ""),
                    int(row["revision"] or 1))
            except (TypeError, KeyError, IndexError):
                headers[str(row[0])] = (str(row[1] or ""), int(row[2] or 1))
        cursor = await conn.execute(
            "SELECT rowid AS _rid, directive_id, revision, occurrence "
            "FROM action_directive_steps "
            "WHERE logical_run_key IS NULL OR logical_run_key=''")
        rows = await cursor.fetchall()
    except Exception as exc:      # noqa: BLE001 — table/column absent
        if _missing_schema(exc):
            return
        raise
    for row in rows:
        try:
            rid = row["_rid"]
            directive_id = str(row["directive_id"])
            revision = int(row["revision"] or 1)
            occurrence = int(row["occurrence"] or 0)
        except (TypeError, KeyError, IndexError):
            rid, directive_id = row[0], str(row[1])
            revision, occurrence = int(row[2] or 1), int(row[3] or 0)
        obligation_id, header_revision = headers.get(directive_id, ("", revision))
        if not obligation_id:
            obligation_id = model.legacy_obligation_id_for_directive(
                directive_id)
            header_revision = revision
        key = model.logical_run_key(
            obligation_id=obligation_id,
            plan_version=header_revision,
            slot_or_event_key=occurrence)
        await conn.execute(
            "UPDATE action_directive_steps SET logical_run_key=?, "
            "operation_key=? WHERE rowid=? "
            "AND (logical_run_key IS NULL OR logical_run_key='')",
            (key, key, rid))


# ---------------------------------------------------------------------------
# Journal helpers (same-transaction; quiet when v62 is not applied)
# ---------------------------------------------------------------------------


async def journal_available(conn) -> bool:
    """True when the v62 effect journal exists on this connection.

    Callers use this to distinguish a genuinely absent pre-v62 schema (a
    compatibility no-op) from a missing/short write on a v62 database (which
    must fail closed).
    """
    try:
        return await _table_exists(conn, OBLIGATION_EFFECTS_TABLE)
    except Exception as exc:      # noqa: BLE001 — connection/schema probe
        if _missing_schema(exc):
            return False
        raise


async def record_pending(conn, *, effect_key: str, obligation_id: str,
                         logical_run_key: str, effect_kind: str,
                         order_id: Any = None, step_index: Any = -1,
                         occurrence_index: Any = -1, resource_key: str = "",
                         desired: Mapping[str, Any] | None = None,
                         expected_until: Any = None,
                         now: float | int | None = None) -> bool:
    """Insert the durable ``pending`` marker before the external call."""
    moment = _now(now)
    try:
        cursor = await conn.execute(
            "INSERT OR IGNORE INTO obligation_effects ("
            "effect_key, obligation_id, order_id, logical_run_key, "
            "occurrence_index, step_index, resource_key, effect_kind, "
            "desired_json, observed_json, state, provider_receipt, "
            "applied_at, expected_until, reconciled_at, created_at, "
            "updated_at, resource_seq) VALUES (?,?,?,?,?,?,?,?,?,'{}',?, '', NULL, ?, "
            "NULL, ?, ?, (SELECT COALESCE(MAX(resource_seq),0)+1 "
            "FROM obligation_effects))",
            (str(effect_key), str(obligation_id),
             (str(order_id) if order_id else None), str(logical_run_key),
             _index(occurrence_index), _index(step_index),
             str(resource_key or ""), str(effect_kind),
             model.canonical_json(dict(desired or {})), model.EFFECT_PENDING,
             expected_until, moment, moment))
        return int(cursor.rowcount or 0) > 0
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if _missing_schema(exc):
            return False
        raise


def _index(value: Any) -> int:
    if value is None or isinstance(value, bool):
        return -1
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


async def transition(conn, effect_key: str, new_state: str, *,
                     observed: Mapping[str, Any] | None = None,
                     provider_receipt: str | None = None,
                     applied_at: Any = None, reconciled_at: Any = None,
                     expected_until: Any = None,
                     now: float | int | None = None) -> bool:
    """CAS one effect into ``new_state`` if the current state allows it.

    Returns ``False`` when the row is absent, already terminal, or the current
    state does not allow the requested transition; a late/stale worker therefore
    cannot resurrect a settled effect.
    """
    if new_state not in model.EFFECT_STATES:
        raise ValueError(f"unknown effect state: {new_state!r}")
    allowed_from = [state for state, targets in ALLOWED_TRANSITIONS.items()
                    if new_state in targets]
    if not allowed_from:
        return False
    moment = _now(now)
    assignments = ["state=?", "updated_at=?"]
    params: list[Any] = [str(new_state), moment]
    if observed is not None:
        assignments.append("observed_json=?")
        params.append(model.canonical_json(dict(observed)))
    if provider_receipt is not None:
        assignments.append("provider_receipt=?")
        params.append(str(provider_receipt))
    if applied_at is not None:
        assignments.append("applied_at=?")
        params.append(int(applied_at))
    if reconciled_at is not None:
        assignments.append("reconciled_at=?")
        params.append(int(reconciled_at))
    if expected_until is not None:
        assignments.append("expected_until=?")
        params.append(int(expected_until))
    placeholders = ",".join("?" * len(allowed_from))
    params.extend([str(effect_key), *allowed_from])
    try:
        cursor = await conn.execute(
            "UPDATE obligation_effects SET " + ", ".join(assignments)
            + f" WHERE effect_key=? AND state IN ({placeholders})",
            tuple(params))
        return int(cursor.rowcount or 0) == 1
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if _missing_schema(exc):
            return False
        raise


async def mark_applied(conn, effect_key: str, **kwargs: Any) -> bool:
    kwargs.setdefault("applied_at", kwargs.get("applied_at") or _now(
        kwargs.get("now")))
    return await transition(conn, effect_key, model.EFFECT_APPLIED, **kwargs)


async def mark_unknown(conn, effect_key: str, **kwargs: Any) -> bool:
    return await transition(conn, effect_key, model.EFFECT_UNKNOWN, **kwargs)


async def claim_moderation_resource(conn, *, token: str, resource_key: str,
                                    operation_key: str, now: int) -> bool:
    """Reserve one target in the existing journal, across DB connections.

    One INSERT/SELECT arbitrates the read/compute/send interval. Pending can
    be fenced before send; unknown means send was armed and cannot be stolen
    on a timer: Telegram has no fencing token or idempotent restriction API.
    """
    cursor = await conn.execute(
        "INSERT INTO obligation_effects (effect_key,obligation_id,logical_run_key,"
        "resource_key,effect_kind,desired_json,state,created_at,updated_at) "
        "SELECT ?,?,?,?,'moderation_resource',?,'pending',?,? WHERE NOT EXISTS ("
        "SELECT 1 FROM obligation_effects WHERE resource_key=? "
        "AND effect_kind='moderation_resource' AND state IN ('pending','unknown'))",
        (token, operation_key, token, resource_key,
         model.canonical_json({'operation_key': operation_key}), now, now,
         resource_key))
    return cursor.rowcount == 1


async def arm_moderation_resource(conn, token: str, *, now: int) -> bool:
    cursor = await conn.execute(
        "UPDATE obligation_effects SET state='unknown',updated_at=? "
        "WHERE effect_key=? AND effect_kind='moderation_resource' "
        "AND state='pending'", (now, token))
    return cursor.rowcount == 1


async def mark_failed(conn, effect_key: str, **kwargs: Any) -> bool:
    return await transition(conn, effect_key, model.EFFECT_FAILED, **kwargs)


async def mark_superseded(conn, effect_key: str,
                          reason: str = "") -> bool:
    return await transition(conn, effect_key, model.EFFECT_SUPERSEDED,
                            provider_receipt=reason or None)


async def mark_reverted(conn, effect_key: str, **kwargs: Any) -> bool:
    kwargs.setdefault("reconciled_at", kwargs.get("reconciled_at") or _now(
        kwargs.get("now")))
    return await transition(conn, effect_key, model.EFFECT_REVERTED, **kwargs)


async def reconcile_plan(conn, *, obligation_id: str, plan_version: Any,
                         target_state: str, reason: str = "",
                         now: float | int | None = None) -> int:
    """Reconcile every effect of one immutable plan version.

    Used by the durable lifecycle, not by a second executor:

    * replan -> ``superseded`` for pending/applied/unknown occurrences of the
      old plan version (the new version gets a fresh effect key);
    * cancellation -> ``reverted`` for applied/unknown and ``superseded`` for
      a pending occurrence, so a cancelled plan can never be re-applied.

    Returns the number of rows actually transitioned.  A pre-v62 database is a
    quiet no-op.
    """
    if target_state not in (model.EFFECT_SUPERSEDED, model.EFFECT_REVERTED):
        raise ValueError(f"unsupported plan reconcile state: {target_state!r}")
    if not str(obligation_id or ""):
        return 0
    prefix = f"{obligation_id}:{int(plan_version)}:"
    try:
        cursor = await conn.execute(
            "SELECT effect_key, state FROM obligation_effects "
            "WHERE obligation_id=? AND logical_run_key LIKE ?",
            (str(obligation_id), prefix + "%"))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if _missing_schema(exc):
            return 0
        raise
    changed = 0
    for row in rows:
        try:
            effect_key = str(row["effect_key"])
            state = str(row["state"] or "")
        except (TypeError, KeyError, IndexError):
            effect_key, state = str(row[0]), str(row[1] or "")
        if target_state == model.EFFECT_SUPERSEDED:
            if state in (model.EFFECT_PENDING, model.EFFECT_APPLIED,
                         model.EFFECT_UNKNOWN):
                if await mark_superseded(conn, effect_key, reason=reason):
                    changed += 1
            continue
        if state == model.EFFECT_PENDING:
            if await mark_superseded(conn, effect_key, reason=reason):
                changed += 1
        elif state in (model.EFFECT_APPLIED, model.EFFECT_UNKNOWN):
            if await mark_reverted(conn, effect_key, provider_receipt=reason,
                                   now=now):
                changed += 1
    return changed


async def reconcile_resource(conn, *, resource_key: str,
                             target_state: str, reason: str = "",
                             exclude_effect_key: str = "",
                             max_resource_seq: int | None = None,
                             now: float | int | None = None) -> int:
    """Reconcile every effect occupying one resource (target+capability).

    Used by an authorized lift/override: the reverse action owns the native
    call, this only settles the durable journal so a stale obligation cannot be
    re-applied.  ``reverted`` maps a pending row to ``superseded`` and an
    applied/unknown row to ``reverted``; ``superseded`` maps all three to
    ``superseded``.  The effect currently being written can be excluded.

    ``max_resource_seq`` fences a stale executor: only rows settled at or
    before the owning operation (``resource_seq`` not greater than the bound)
    may be moved; the caller excludes its own effect key when it must not
    settle itself.  A newer operation's provenance is never rewritten.
    """
    if target_state not in (model.EFFECT_SUPERSEDED, model.EFFECT_REVERTED):
        raise ValueError("unsupported resource reconcile state: %r"
                         % (target_state,))
    key = str(resource_key or "")
    if not key:
        return 0
    sql = ("SELECT effect_key, state FROM obligation_effects "
           "WHERE resource_key=? AND state IN ('pending','applied','unknown')")
    params: list[Any] = [key]
    if max_resource_seq is not None:
        sql += " AND COALESCE(resource_seq, 0) <= ?"
        params.append(int(max_resource_seq))
    try:
        cursor = await conn.execute(sql, tuple(params))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if _missing_schema(exc):
            return 0
        raise
    changed = 0
    for row in rows:
        try:
            effect_key = str(row["effect_key"])
            state = str(row["state"] or "")
        except (TypeError, KeyError, IndexError):
            effect_key, state = str(row[0]), str(row[1] or "")
        if exclude_effect_key and effect_key == str(exclude_effect_key):
            continue
        if target_state == model.EFFECT_SUPERSEDED:
            if await mark_superseded(conn, effect_key, reason=reason):
                changed += 1
            continue
        if state == model.EFFECT_PENDING:
            if await mark_superseded(conn, effect_key, reason=reason):
                changed += 1
        elif await mark_reverted(conn, effect_key, provider_receipt=reason,
                                 now=now):
            changed += 1
    return changed


async def latest_effect(conn, *, resource_key: str, effect_kind: str = "",
                        states: tuple[str, ...] = (model.EFFECT_APPLIED,),
                        ) -> dict[str, Any] | None:
    """Read the newest journal row occupying a resource.

    Used by the moderation executor to carry forward the permission snapshot
    of the *shop-applied* restriction and to prove that a reverse purchase
    lifts a restriction this shop actually created.  It is read-only and never
    authorizes an effect by itself.
    """
    key = str(resource_key or "")
    if not key:
        return None
    allowed = tuple(str(state) for state in (states or ()))
    if not allowed:
        return None
    placeholders = ",".join("?" for _ in allowed)
    sql = ("SELECT * FROM obligation_effects WHERE resource_key=? "
           "AND state IN (%s)" % placeholders)
    params: list[Any] = [key, *allowed]
    if effect_kind:
        sql += " AND effect_kind=?"
        params.append(str(effect_kind))
    sql += " ORDER BY updated_at DESC, created_at DESC LIMIT 1"
    try:
        cursor = await conn.execute(sql, tuple(params))
        row = await cursor.fetchone()
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if _missing_schema(exc):
            return None
        raise
    if row is None:
        return None
    try:
        return {name: row[name] for name in row.keys()}
    except (AttributeError, TypeError):
        return None


async def list_effects(conn, *, resource_key: str, effect_kind: str = "",
                       states: tuple[str, ...] = (model.EFFECT_APPLIED,),
                       ) -> list[dict[str, Any]]:
    """Read the journal rows occupying one resource (history, read-only)."""
    key = str(resource_key or "")
    allowed = tuple(str(state) for state in (states or ()))
    if not key or not allowed:
        return []
    placeholders = ",".join("?" for _ in allowed)
    sql = ("SELECT * FROM obligation_effects WHERE resource_key=? "
           "AND state IN (%s)" % placeholders)
    params: list[Any] = [key, *allowed]
    if effect_kind:
        sql += " AND effect_kind=?"
        params.append(str(effect_kind))
    sql += " ORDER BY updated_at ASC, created_at ASC"
    try:
        cursor = await conn.execute(sql, tuple(params))
        rows = await cursor.fetchall()
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if _missing_schema(exc):
            return []
        raise
    result: list[dict[str, Any]] = []
    for row in rows:
        try:
            result.append({name: row[name] for name in row.keys()})
        except (AttributeError, TypeError):
            continue
    return result


async def get_effect(conn, effect_key: str) -> dict[str, Any] | None:
    """Read one journal row (diagnostics/reconcile; never an authorization)."""
    try:
        cursor = await conn.execute(
            "SELECT * FROM obligation_effects WHERE effect_key=?",
            (str(effect_key),))
        row = await cursor.fetchone()
    except Exception as exc:      # noqa: BLE001 — pre-v62 schema
        if _missing_schema(exc):
            return None
        raise
    if row is None:
        return None
    try:
        keys = row.keys()
        return {key: row[key] for key in keys}
    except (AttributeError, TypeError):
        return None


__all__ = [
    "OBLIGATION_ADDITIVE_COLUMNS",
    "OBLIGATION_ADDITIVE_INDEXES",
    "OBLIGATION_EFFECTS_TABLE",
    "OBLIGATION_EFFECTS_DDL",
    "OBLIGATION_EFFECTS_INDEXES",
    "ALLOWED_TRANSITIONS",
    "EffectJournalError",
    "apply_v62",
    "ensure_journal_schema",
    "journal_available",
    "record_pending",
    "transition",
    "mark_applied",
    "mark_unknown",
    "mark_failed",
    "mark_superseded",
    "mark_reverted",
    "reconcile_plan",
    "reconcile_resource",
    "get_effect",
    "latest_effect",
    "list_effects",
]
