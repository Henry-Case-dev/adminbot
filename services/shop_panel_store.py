"""SHOP-INTERFACE-LIFECYCLE-01 — durable panel checkout drafts.

The native shop panel used to keep personal checkout drafts in a process-local
dict with a short TTL.  A visible preview therefore died on bot restart, and a
later ``/shop`` start (same user, another product/tariff) replaced it, so the
old inline button answered "Оформление устарело" and no order could be placed.

This module owns the additive durable store (schema v58, table
``shop_panel_drafts``) and the in-memory fallback used by unit tests.  It is
deliberately independent from payment/execution logic: it only persists the UI
draft (owner, product, typed text/target, preview, token, state, expiry,
revision, panel/session message ids).

Safety properties:
  * a draft row is never deleted by inactivity; expiry only changes UI state
    (``stage="expired"``) so the typed text survives;
  * ownership is always ``(chat_id, user_id)`` + token, never one global FSM;
  * ``claim_confirm`` is a CAS so a double confirm creates at most one order;
  * opening/starting another draft marks the previous active draft
    ``superseded`` instead of deleting it; its old buttons stay recoverable.
"""
from __future__ import annotations

import contextlib
import asyncio
import json
import secrets
import sqlite3
import logging
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from services import shop_checkout_claim
from services import sqlite_write_gate as _write_gate
from services.shop_catalog import ProductKey
from services.shop_votes import DEFAULT_SESSION_TTL_SECONDS

logger = logging.getLogger(__name__)

#: Checkout drafts wait for the buyer's clarification/confirmation only for a
#: short window (default three minutes, editable through the existing scoped
#: ``shop.votes.session_ttl_seconds`` setting).  Expiry is terminal for that
#: checkout: the row remains as evidence, but it no longer waits for input or
#: resumes from a later ordinary message.
PANEL_SESSION_TTL = timedelta(seconds=DEFAULT_SESSION_TTL_SECONDS)

#: Process-local in-flight checkout protection.  While a real model/external
#: checkout call is running, a timeout sweep/read must not close that checkout
#: just because the call outlived the short buyer-wait window.  This is a
#: crash lease, not a user goal/task budget: it is cleared explicitly when the
#: call finishes and a process restart drops it, so expired work is never
#: reactivated and abandoned drafts still expire.
_CHECKOUT_PROCESSING_LEASES: dict[str, tuple[int, datetime]] = {}


def begin_checkout_processing(token: str, until: datetime) -> None:
    key = str(token or "")
    if not key:
        return
    moment = _as_utc(until)
    if moment is None:
        return
    count = 0
    current = _CHECKOUT_PROCESSING_LEASES.get(key)
    if current is not None:
        count = max(0, int(current[0]))
    _CHECKOUT_PROCESSING_LEASES[key] = (count + 1, moment)


def finish_checkout_processing(token: str | None = None) -> None:
    key = str(token or "")
    if not key:
        return
    current = _CHECKOUT_PROCESSING_LEASES.get(key)
    if current is None:
        return
    count = max(0, int(current[0]) - 1)
    if count <= 0:
        _CHECKOUT_PROCESSING_LEASES.pop(key, None)
    else:
        _CHECKOUT_PROCESSING_LEASES[key] = (count, current[1])


def active_checkout_processing_tokens(
        moment: datetime | None = None) -> set[str]:
    check = _as_utc(moment) or datetime.now(timezone.utc)
    active: set[str] = set()
    for token, value in list(_CHECKOUT_PROCESSING_LEASES.items()):
        until = value[1] if isinstance(value, tuple) and len(value) > 1 \
            else value
        if until is None or until > check:
            active.add(token)
        else:
            _CHECKOUT_PROCESSING_LEASES.pop(token, None)
    return active


def clear_checkout_processing() -> None:
    _CHECKOUT_PROCESSING_LEASES.clear()


def _checkout_processing_active(token: str, moment: datetime) -> bool:
    key = str(token or "")
    if not key:
        return False
    value = _CHECKOUT_PROCESSING_LEASES.get(key)
    if value is None:
        return False
    until = value[1] if isinstance(value, tuple) and len(value) > 1 else value
    if until is None or until > moment:
        return True
    _CHECKOUT_PROCESSING_LEASES.pop(key, None)
    return False

#: Independent visual-window lifetime.  The interactive checkout message is a
#: transient Telegram window: after this much inactivity it is deleted (or its
#: keyboard removed), while the draft remains subject to the short checkout
#: clarification wait below.  Cleanup runs on the existing shop maintenance
#: loop (no new scheduler).
#:
#: Owner 2026-12-08: default is two minutes and the value is editable through
#: the existing scoped ``shop.panel.idle_ttl_seconds`` setting.
PANEL_WINDOW_TTL = timedelta(minutes=2)

#: Owner 2026-12-08: how long the "no exact tariff" warning waits for the user
#: to pick another real term before continuing with the nearest finite one.
#: Editable through the existing ``shop.panel.tier_wait_seconds`` setting.
DEFAULT_PANEL_TIER_WAIT_SECONDS = 30
DEFAULT_PANEL_WINDOW_TTL_SECONDS = 120
PANEL_TIER_WAIT_STAGE = "awaiting_tier"
PANEL_TIER_RESOLVING_STAGE = "tier_resolving"
_TIER_WAIT_KEY = "_tier_wait"
_CONTENT_REQUIRED_KEY = "_content_required"
_CONTENT_CONFIRMED_KEY = "_content_confirmed"
_TARIFF_DEADLINE_KEY = "_tariff_deadline"
_TARGET_CHAT_KEY = "_target_chat_label"
_THREAD_ID_KEY = "_thread_id"
_CLARIFY_GUARD_KEY = "_clarify_guard"

SHOP_PANEL_DRAFTS_SCHEMA_VERSION = 58
SHOP_PANEL_DRAFTS_TABLE = "shop_panel_drafts"
SHOP_PANEL_DRAFTS_MIGRATION_STEP_NAME = "shop_panel_drafts_v58"

#: Additive v61 registry of the single current shop window per user in a chat.
SHOP_PANEL_WINDOWS_SCHEMA_VERSION = 61
SHOP_PANEL_WINDOWS_TABLE = "shop_panel_windows"
SHOP_PANEL_WINDOWS_MIGRATION_STEP_NAME = "shop_panel_windows_v61"

SHOP_PANEL_DRAFTS_DDL = (
    f"""
    CREATE TABLE IF NOT EXISTS {SHOP_PANEL_DRAFTS_TABLE} (
        token             TEXT PRIMARY KEY,
        chat_id           INTEGER NOT NULL,
        user_id           INTEGER NOT NULL,
        product_key       TEXT NOT NULL,
        duration_seconds  INTEGER,
        stage             TEXT NOT NULL,
        description       TEXT NOT NULL DEFAULT '',
        image_file_id     TEXT,
        reply_target_json TEXT NOT NULL DEFAULT '{{}}',
        preview_text      TEXT NOT NULL DEFAULT '',
        order_id          TEXT NOT NULL DEFAULT '',
        intake_session_id TEXT NOT NULL DEFAULT '',
        panel_message_id  INTEGER,
        session_message_id INTEGER,
        revision          INTEGER NOT NULL DEFAULT 1,
        superseded        INTEGER NOT NULL DEFAULT 0,
        expires_at        INTEGER NOT NULL,
        created_at        INTEGER NOT NULL,
        updated_at        INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_shop_panel_drafts_owner "
    f"ON {SHOP_PANEL_DRAFTS_TABLE} (chat_id, user_id, superseded, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_shop_panel_drafts_expiry "
    f"ON {SHOP_PANEL_DRAFTS_TABLE} (stage, expires_at)",
)

SHOP_PANEL_WINDOWS_DDL = (
    f"""
    CREATE TABLE IF NOT EXISTS {SHOP_PANEL_WINDOWS_TABLE} (
        chat_id     INTEGER NOT NULL,
        user_id     INTEGER NOT NULL,
        kind        TEXT NOT NULL DEFAULT 'main',
        message_id  INTEGER NOT NULL,
        created_at  INTEGER NOT NULL,
        updated_at  INTEGER NOT NULL,
        expires_at  INTEGER NOT NULL,
        PRIMARY KEY (chat_id, user_id, kind)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_shop_panel_windows_expiry "
    f"ON {SHOP_PANEL_WINDOWS_TABLE} (kind, expires_at)",
)

#: SHOP-PRIVATE-WINDOWS-2026-12-23: additive per-recipient delivery records
#: and opaque private-continuation links (v65).  One row per recipient copy.
SHOP_WINDOW_DELIVERIES_SCHEMA_VERSION = 66
SHOP_WINDOW_DELIVERIES_TABLE = "shop_panel_deliveries"
SHOP_WINDOW_LINKS_TABLE = "shop_panel_links"
SHOP_WINDOW_DELIVERIES_MIGRATION_STEP_NAME = "shop_window_deliveries_v66"

SHOP_WINDOW_DELIVERIES_DDL = (
    f"""
    CREATE TABLE IF NOT EXISTS {SHOP_WINDOW_DELIVERIES_TABLE} (
        id                    INTEGER PRIMARY KEY AUTOINCREMENT,
        logical_window        TEXT NOT NULL,
        generation            INTEGER NOT NULL DEFAULT 1,
        state_version         INTEGER NOT NULL DEFAULT 1,
        purpose               TEXT NOT NULL,
        source_chat_id        INTEGER NOT NULL,
        source_thread_id      INTEGER,
        owner_user_id         INTEGER NOT NULL,
        recipient_user_id     INTEGER NOT NULL,
        recipient_role        TEXT NOT NULL DEFAULT 'buyer',
        transport             TEXT NOT NULL,
        delivery_chat_id      INTEGER NOT NULL,
        telegram_message_id   INTEGER,
        ephemeral_message_id  INTEGER,
        delete_due_at         INTEGER,
        expires_at            INTEGER,
        cleanup_state         TEXT NOT NULL DEFAULT 'active',
        retry_after           INTEGER,
        sweep_not_before      INTEGER,
        sweep_lease_until     INTEGER,
        created_at            INTEGER NOT NULL,
        updated_at            INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_shop_window_deliveries_logical "
    f"ON {SHOP_WINDOW_DELIVERIES_TABLE} (logical_window, recipient_role)",
    "CREATE INDEX IF NOT EXISTS idx_shop_window_deliveries_due "
    f"ON {SHOP_WINDOW_DELIVERIES_TABLE} (cleanup_state, expires_at)",
    f"""
    CREATE TABLE IF NOT EXISTS {SHOP_WINDOW_LINKS_TABLE} (
        token              TEXT PRIMARY KEY,
        owner_user_id      INTEGER NOT NULL,
        source_chat_id     INTEGER NOT NULL,
        source_thread_id   INTEGER,
        session_token      TEXT NOT NULL DEFAULT '',
        generation         INTEGER NOT NULL DEFAULT 1,
        expires_at         INTEGER NOT NULL,
        consumed_at        INTEGER,
        created_at         INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_shop_window_links_owner "
    f"ON {SHOP_WINDOW_LINKS_TABLE} (owner_user_id, expires_at)",
)

#: F2 hardening: at most one non-terminal, non-superseded draft per owner.
#: Repair legacy duplicates first (keep the newest by updated_at/revision/rowid),
#: then enforce it with a partial unique index.  The same statements run in the
#: v61 migration and in ``ensure_schema`` so a store opened on an older database
#: cannot silently keep two active rows.
SHOP_PANEL_DRAFTS_REPAIR_ACTIVE_SQL = f"""
    UPDATE {SHOP_PANEL_DRAFTS_TABLE}
    SET superseded = 1, revision = revision + 1
    WHERE superseded = 0 AND stage NOT IN ('done', 'cancelled')
      AND token NOT IN (
        SELECT token FROM (
          SELECT token,
                 ROW_NUMBER() OVER (
                   PARTITION BY chat_id, user_id
                   ORDER BY updated_at DESC, revision DESC, rowid DESC
                 ) AS rn
          FROM {SHOP_PANEL_DRAFTS_TABLE}
          WHERE superseded = 0 AND stage NOT IN ('done', 'cancelled')
        ) WHERE rn = 1
      )
"""

SHOP_PANEL_DRAFTS_SINGLE_ACTIVE_DDL = (
    SHOP_PANEL_DRAFTS_REPAIR_ACTIVE_SQL,
    f"CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_panel_drafts_one_active "
    f"ON {SHOP_PANEL_DRAFTS_TABLE} (chat_id, user_id) "
    "WHERE superseded = 0 AND stage NOT IN ('done', 'cancelled')",
)

#: Stages that can still be confirmed/edited.  ``done``/``cancelled`` are
#: terminal for the current checkout but stay in the table as evidence.
ACTIVE_STAGES = frozenset({
    "awaiting_description", "awaiting_image", "awaiting_clarification",
    "awaiting_duration", "awaiting_content_confirm",
    PANEL_TIER_WAIT_STAGE, PANEL_TIER_RESOLVING_STAGE,
    "preview", "intake_preview", "intake_error", "submitting",
})
RECOVERABLE_STAGES = ACTIVE_STAGES
TERMINAL_STAGES = frozenset({"done", "cancelled"})

_ACTIVE_WHERE = "superseded = 0 AND stage NOT IN ('done', 'cancelled')"

#: Reserved key inside the existing ``reply_target_json`` blob.  It keeps the
#: pre-payment task plan/outcome durable without a new column or migration.
#: Reserved key inside the existing ``reply_target_json`` blob.  Keeps the
#: selected canonical tier id without DDL (stable across restart/confirmation).
_TIER_ID_KEY = "_tier_id"
_TASK_PLAN_STATE_KEY = "_task_plan_state"
#: Reserved key: durable model-visible media references attached to the
#: checkout/task (opaque asset ids; no raw Telegram file ids).
_TASK_MEDIA_REFS_KEY = "_media_refs"
#: Reserved key: server-verified addressee chosen by the buyer for an open
#: task-plan clarification (opaque numeric user id from the real roster).
_TASK_ADDRESSEE_KEY = "_task_addressee_user_id"
#: Reserved key: server-verified event-author choice for the task-plan
#: clarification.  Kept separate from the recipient choice so confirming one
#: role never silently changes the other.
_TASK_AUTHOR_KEY = "_task_author_user_id"
#: Reserved key: structured, privacy-safe observer copy of the current stage
#: (service/target/selected conditions/question only; never private input).
_OBSERVER_TEXT_KEY = "_observer_text"
#: Reserved key: the checkout was started from a bot panel message (safe to
#: retire on edit failure) rather than from a user's own message.
_PANEL_FROM_BOT_KEY = "_panel_message_from_bot"
#: Reserved key: durable provenance of the checkout anchor
#: (``panel_message_id``).  ``"bot"`` means the anchor was a shop-owned card at
#: creation and may be retired as temporary UI; ``"user"`` means it is the
#: buyer's own message.  An absent value marks a row created before this rule:
#: its anchor is unknown, so cleanup must never delete it.
_PANEL_ANCHOR_KEY = "_panel_anchor_provenance"
#: Reserved key: the durable draft lost its visual window (edit+resend failed,
#: idle cleanup, or explicit close).  /shop must offer resume from this state
#: even if a stale message id was not cleared for some reason.
_WINDOW_LOST_KEY = "_window_lost"
#: The session's old public window was closed by the startup/migration pass.
#: Its legacy token callbacks must stay stale even when no delivery row for
#: that public message ever existed.
_WINDOW_REVOKED_KEY = "_window_revoked"
#: Reserved keys for the durable low-volume window sweep (R-312-03).  A failed
#: Telegram attempt keeps ``session_message_id``; the row is skipped until the
#: delay elapsed (``_sweep_not_before``) and a crashed attempt is retried after
#: a short lease (``_sweep_lease``).  Both live inside the existing
#: ``reply_target_json`` blob, so no schema change is needed.
_SWEEP_NOT_BEFORE_KEY = "_sweep_not_before"
_SWEEP_LEASE_KEY = "_sweep_lease"

#: One sweep attempt holds the row for this long.  Basis: crash safety, not a
#: product limit — after a crash the row is retried by the next maintenance
#: cycle (300s) because the lease has already expired; a live attempt is never
#: skipped.  Repeating a deactivate/delete is idempotent.
SWEEP_LEASE_SECONDS = 120.0


@dataclass
class PanelSession:
    token: str
    chat_id: int
    user_id: int
    product_key: ProductKey
    duration_seconds: int | None
    stage: str
    panel_message_id: int | None = None
    session_message_id: int | None = None
    #: True when ``panel_message_id`` is a bot-owned shop panel (safe to
    #: retire); False when checkout was started from the user's own message.
    panel_message_from_bot: bool = False
    #: Creation-time provenance of the anchor: ``"bot"`` / ``"user"`` / ``""``
    #: (legacy unknown).  Only ``"bot"`` anchors may be deleted by cleanup.
    panel_anchor_provenance: str = ""
    #: The visual checkout window is gone (edit+resend failed / idle cleanup).
    window_lost: bool = False
    #: The old public window was explicitly revoked by migration/startup.
    window_revoked: bool = False
    description: str = ""
    image_file_id: str | None = None
    order_id: str | None = None
    intake_session_id: str | None = None
    reply_target: dict | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    expires_at: datetime | None = None
    revision: int = 1
    superseded: bool = False
    preview_text: str = ""
    #: SHOP-PREVIEW-TERM-01: pre-payment plan/outcome cached for the shown
    #: preview and reused at confirmation.  Persisted inside the existing
    #: ``reply_target_json`` blob under a reserved key, so no DDL is added.
    task_plan_state: dict | None = None
    #: SHOP-UNIVERSAL-MEDIA-EVENTS: durable media references (public
    #: asset_id/kind/mime/...) attached to this checkout/task. Persisted in the
    #: same reserved reply_target_json blob (no DDL).
    media_refs: list[dict] | None = None
    #: Verified addressee chosen from a task-plan clarification button.
    task_addressee_user_id: int | None = None
    #: Verified event author chosen from a task-plan clarification button.
    task_author_user_id: int | None = None
    #: Privacy-safe observer summary for the current step.
    observer_text: str = ""
    #: Retry state of the window sweep; ``None`` means "eligible now".
    sweep_not_before: datetime | None = None
    sweep_lease_until: datetime | None = None
    #: SHOP-DYNAMIC-CATALOG-CORE-01: выбранный канонический tier id (в т.ч.
    #: бессрочный тариф), сохраняется в reserved-ключе reply_target_json.
    tier_id: str | None = None
    #: SHOP-INTERFACE-LIFECYCLE-01 rev8: durable "no exact tariff" wait.
    #: ``requested_seconds``, ``chosen_tier_id``/``chosen_duration_seconds``,
    #: ``deadline_epoch`` and the resolved winner live in the same reserved
    #: ``reply_target_json`` blob (no DDL).
    tier_wait: dict | None = None
    #: SHOP-UX-FINAL-OVERHAUL-01: the personality sequence confirms the exact
    #: description before any tariff/commerce.  These markers are durable in
    #: the existing blob and are cleared whenever the description changes.
    content_required: bool = False
    content_confirmed: bool = False
    #: Deadline (epoch seconds) shown on the tariff screen.  Expiry cancels an
    #: incomplete selection; no automatic tariff is chosen.
    tariff_deadline_epoch: int | None = None
    #: Human target-chat label shown in the checkout («Личность для {чат}»).
    target_chat_label: str | None = None
    #: Forum topic of the checkout; durable in the same blob so a replacement
    #: or restart re-sends into the same topic instead of General.
    thread_id: int | None = None
    #: Durable guard for semantically unusable answers to the same open
    #: checkout question: {"key": str, "count": int}.  Reset by any meaningful
    #: progress or a changed question; never a general agent budget.
    clarify_guard: dict | None = None


@dataclass
class PanelWindow:
    """One live Telegram message that a shop surface currently owns.

    The registry stores only transport identity and activity time.  Draft
    content, order state and authorization stay in their existing tables.
    """

    chat_id: int
    user_id: int
    kind: str
    message_id: int
    created_at: datetime | None = None
    updated_at: datetime | None = None
    expires_at: datetime | None = None
    #: Forum topic id; ``None`` means the non-forum/General window.
    thread_id: int | None = None


@dataclass
class WindowDelivery:
    """One transport delivery of a shop window to one recipient."""

    id: int = 0
    logical_window: str = ""
    generation: int = 1
    state_version: int = 1
    purpose: str = "owner_interactive"
    source_chat_id: int = 0
    source_thread_id: int | None = None
    owner_user_id: int = 0
    recipient_user_id: int = 0
    recipient_role: str = "buyer"
    transport: str = "private"
    delivery_chat_id: int = 0
    telegram_message_id: int | None = None
    ephemeral_message_id: int | None = None
    delete_due_at: datetime | None = None
    expires_at: datetime | None = None
    cleanup_state: str = "active"
    retry_after: int | None = None
    sweep_not_before: datetime | None = None
    sweep_lease_until: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class WindowLink:
    token: str = ""
    owner_user_id: int = 0
    source_chat_id: int = 0
    source_thread_id: int | None = None
    session_token: str = ""
    generation: int = 1
    expires_at: datetime | None = None
    consumed_at: datetime | None = None
    created_at: datetime | None = None


def _as_utc(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return (moment.replace(tzinfo=timezone.utc)
            if moment.tzinfo is None else moment)


def _epoch(moment: datetime | None) -> int:
    value = _as_utc(moment)
    return int(value.timestamp()) if value is not None else 0


def _moment(value: int | float | None) -> datetime | None:
    if value is None:
        return None
    try:
        stamp = int(value)
        if stamp <= 0:
            # ``_epoch(None)`` stores 0 for nullable time columns; epoch 0 is
            # "absent", never a 1970 deadline that would fire an immediate wake.
            return None
        return datetime.fromtimestamp(stamp, tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _loads(value, fallback):
    try:
        parsed = json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback
    return parsed if isinstance(parsed, type(fallback)) else fallback


def _session_reply_blob(session: PanelSession) -> dict:
    """Persist ``reply_target`` plus reserved task-plan/panel-source keys."""
    data = dict(session.reply_target or {})
    state = session.task_plan_state
    if isinstance(state, dict) and state:
        data[_TASK_PLAN_STATE_KEY] = state
    else:
        data.pop(_TASK_PLAN_STATE_KEY, None)
    refs = getattr(session, "media_refs", None)
    if isinstance(refs, list) and refs:
        data[_TASK_MEDIA_REFS_KEY] = [dict(item) for item in refs
                                      if isinstance(item, dict)]
    else:
        data.pop(_TASK_MEDIA_REFS_KEY, None)
    if getattr(session, "task_addressee_user_id", None) is not None:
        data[_TASK_ADDRESSEE_KEY] = int(session.task_addressee_user_id)
    else:
        data.pop(_TASK_ADDRESSEE_KEY, None)
    if getattr(session, "task_author_user_id", None) is not None:
        data[_TASK_AUTHOR_KEY] = int(session.task_author_user_id)
    else:
        data.pop(_TASK_AUTHOR_KEY, None)
    observer_text = str(getattr(session, "observer_text", "") or "")
    if observer_text:
        data[_OBSERVER_TEXT_KEY] = observer_text
    else:
        data.pop(_OBSERVER_TEXT_KEY, None)
    if session.panel_message_from_bot:
        data[_PANEL_FROM_BOT_KEY] = True
    else:
        data.pop(_PANEL_FROM_BOT_KEY, None)
    anchor_provenance = str(
        getattr(session, "panel_anchor_provenance", "") or "")
    if anchor_provenance in ("bot", "user"):
        data[_PANEL_ANCHOR_KEY] = anchor_provenance
    else:
        data.pop(_PANEL_ANCHOR_KEY, None)
    if session.window_lost:
        data[_WINDOW_LOST_KEY] = True
    else:
        data.pop(_WINDOW_LOST_KEY, None)
    if getattr(session, "window_revoked", False):
        data[_WINDOW_REVOKED_KEY] = True
    else:
        data.pop(_WINDOW_REVOKED_KEY, None)
    if session.sweep_not_before is not None:
        data[_SWEEP_NOT_BEFORE_KEY] = _epoch(session.sweep_not_before)
    else:
        data.pop(_SWEEP_NOT_BEFORE_KEY, None)
    if session.sweep_lease_until is not None:
        data[_SWEEP_LEASE_KEY] = _epoch(session.sweep_lease_until)
    else:
        data.pop(_SWEEP_LEASE_KEY, None)
    if session.tier_id:
        data[_TIER_ID_KEY] = session.tier_id
    else:
        data.pop(_TIER_ID_KEY, None)
    if isinstance(session.tier_wait, dict) and session.tier_wait:
        data[_TIER_WAIT_KEY] = dict(session.tier_wait)
    else:
        data.pop(_TIER_WAIT_KEY, None)
    if session.content_required:
        data[_CONTENT_REQUIRED_KEY] = True
    else:
        data.pop(_CONTENT_REQUIRED_KEY, None)
    if session.content_confirmed:
        data[_CONTENT_CONFIRMED_KEY] = True
    else:
        data.pop(_CONTENT_CONFIRMED_KEY, None)
    if session.tariff_deadline_epoch:
        data[_TARIFF_DEADLINE_KEY] = int(session.tariff_deadline_epoch)
    else:
        data.pop(_TARIFF_DEADLINE_KEY, None)
    if session.target_chat_label:
        data[_TARGET_CHAT_KEY] = str(session.target_chat_label)
    else:
        data.pop(_TARGET_CHAT_KEY, None)
    if session.thread_id is not None:
        data[_THREAD_ID_KEY] = int(session.thread_id)
    else:
        data.pop(_THREAD_ID_KEY, None)
    if isinstance(getattr(session, "clarify_guard", None), dict) \
            and session.clarify_guard:
        data[_CLARIFY_GUARD_KEY] = dict(session.clarify_guard)
    else:
        data.pop(_CLARIFY_GUARD_KEY, None)
    return data


def _sweep_ready(session: PanelSession, moment: datetime) -> bool:
    """True when the row is not waiting out a Telegram ``retry_after``."""
    return (session.sweep_not_before is None
            or session.sweep_not_before <= moment)


def _panel_setting_int(chat_id: int | None, key: str, default: int) -> int:
    """Read one scoped integer setting through the existing resolver.

    The chat override comes from the same ``ChatParamsCache``/``ConfigCache``
    snapshot the rest of the shop uses; there is no second settings store.  A
    malformed value falls back to the default instead of disabling the window.
    """
    raw: object = default
    try:
        from services.shop_config import get_shop_config_resolver

        resolver = get_shop_config_resolver()
    except Exception:      # noqa: BLE001 — resolver optional in unit callers
        resolver = None
    if resolver is not None:
        try:
            raw = resolver.setting_for(chat_id, key, default)
        except Exception:      # noqa: BLE001
            raw = default
    else:
        try:
            from services import hot_config as hot

            raw = hot.get(key, default)
        except Exception:      # noqa: BLE001
            raw = default
        if chat_id is not None:
            try:
                from services import chat_params

                cache = chat_params.get_chat_params_cache()
                root = cache.peek_chat_params(int(chat_id)) if cache else None
                overrides = (root.get("overrides")
                             if isinstance(root, dict) else None)
                if isinstance(overrides, dict) and key in overrides:
                    raw = overrides[key]
            except Exception:      # noqa: BLE001 — peek is best effort
                pass
    try:
        return max(1, int(float(raw)))
    except (TypeError, ValueError):
        return max(1, int(default))


def resolve_panel_window_ttl(chat_id: int | None) -> timedelta:
    """Effective idle UI TTL; default two minutes, editable per scope."""
    seconds = _panel_setting_int(
        chat_id, "shop.panel.idle_ttl_seconds",
        DEFAULT_PANEL_WINDOW_TTL_SECONDS)
    return timedelta(seconds=seconds)


def resolve_panel_tier_wait_seconds(chat_id: int | None) -> int:
    """Effective "no exact tariff" wait; default 30 seconds, editable."""
    return _panel_setting_int(
        chat_id, "shop.panel.tier_wait_seconds",
        DEFAULT_PANEL_TIER_WAIT_SECONDS)


def resolve_panel_session_ttl(chat_id: int | None) -> timedelta:
    """Effective clarification/confirmation wait for one checkout.

    Uses the existing scoped checkout-session setting
    ``shop.votes.session_ttl_seconds`` (same key and same valid range as the
    durable intake policy), so there is one timer configuration for every shop
    service.  Default is three minutes; an out-of-range/malformed value falls
    back to the default instead of turning the checkout into a permanent wait.
    """
    seconds = _panel_setting_int(
        chat_id, "shop.votes.session_ttl_seconds",
        DEFAULT_SESSION_TTL_SECONDS)
    value = int(seconds)
    if value < 60 or value > 7 * 86400:
        return timedelta(seconds=DEFAULT_SESSION_TTL_SECONDS)
    return timedelta(seconds=value)


def _window_kind_for_topic(kind: str, thread_id: int | None) -> str:
    """Encode a forum topic into the existing ``kind`` column (no DDL).

    Non-forum/General windows keep the historical ``main`` value.  A forum
    topic gets a stable suffix so one user can keep independent live windows
    in different topics.
    """
    base = str(kind or "main")
    if thread_id is None:
        return base
    try:
        topic = int(thread_id)
    except (TypeError, ValueError):
        return base
    return f"{base}@{topic}"


def _split_window_kind(value: str) -> tuple[str, int | None]:
    raw = str(value or "main")
    base, sep, suffix = raw.partition("@")
    if not sep:
        return raw, None
    try:
        return base or "main", int(suffix)
    except (TypeError, ValueError):
        return raw, None


class SessionStore:
    """In-memory fallback for tests; durable store is used in production.

    It exposes the same operations as :class:`SQLitePanelDraftStore` so the
    handler does not depend on the backing implementation.
    """

    def __init__(self, *, ttl: timedelta | None = None,
                 window_ttl: timedelta = PANEL_WINDOW_TTL, now_fn=None,
                 window_ttl_fn=None, session_ttl_fn=None):
        self._ttl_override = ttl
        self._ttl = ttl or PANEL_SESSION_TTL
        self._window_ttl = window_ttl
        self._window_ttl_fn = window_ttl_fn
        self._session_ttl_fn = session_ttl_fn
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self._items: dict[str, PanelSession] = {}
        self._windows: dict[tuple[int, int, str], PanelWindow] = {}
        self._deliveries: dict[int, WindowDelivery] = {}
        self._delivery_seq = 0
        self._links: dict[str, WindowLink] = {}
        self._lock = threading.RLock()

    def set_session_ttl_provider(self, provider) -> None:
        """Use the existing scoped checkout timer for new/checked deadlines."""
        self._session_ttl_fn = provider

    def _session_ttl_for(self, chat_id: int | None) -> timedelta:
        if self._ttl_override is not None:
            return self._ttl_override
        provider = self._session_ttl_fn
        if provider is None:
            try:
                return resolve_panel_session_ttl(chat_id)
            except Exception:      # noqa: BLE001 — unreadable setting = default
                return self._ttl
        try:
            value = provider(chat_id)
        except Exception:      # noqa: BLE001
            return self._ttl
        if isinstance(value, timedelta) and value.total_seconds() > 0:
            return value
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            return self._ttl
        return timedelta(seconds=max(1.0, seconds))

    def _effective_deadline(self, session: PanelSession) -> datetime | None:
        ttl = self._session_ttl_for(session.chat_id)
        deadlines: list[datetime] = []
        expires = _as_utc(session.expires_at)
        if expires is not None and _epoch(expires) > 0:
            deadlines.append(expires)
        updated = _as_utc(session.updated_at)
        if updated is not None:
            deadlines.append(updated + ttl)
        return min(deadlines) if deadlines else None

    def _is_due_expired(self, session: PanelSession, moment: datetime) -> bool:
        if session.stage in TERMINAL_STAGES or session.stage == "expired":
            return False
        if _checkout_processing_active(session.token, moment):
            return False
        if session.stage in (PANEL_TIER_WAIT_STAGE,
                             PANEL_TIER_RESOLVING_STAGE):
            # The nearest-term warning has its own delivered/editable wait
            # and its server resolving step; neither is an abandoned
            # free-form buyer answer.
            return False
        deadline = self._effective_deadline(session)
        return bool(deadline is not None and deadline <= moment)

    def set_window_ttl_provider(self, provider) -> None:
        """Use the scoped setting resolver for new/checked window deadlines."""
        self._window_ttl_fn = provider

    def _ttl_for(self, chat_id: int | None) -> timedelta:
        provider = self._window_ttl_fn
        if provider is None:
            return self._window_ttl
        try:
            value = provider(chat_id)
        except Exception:      # noqa: BLE001 — unreadable setting = default
            return self._window_ttl
        if isinstance(value, timedelta) and value.total_seconds() > 0:
            return value
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            return self._window_ttl
        return timedelta(seconds=max(1.0, seconds))

    def _now(self) -> datetime:
        return _as_utc(self._now_fn())

    def _purge(self) -> None:
        moment = self._now()
        for session in self._items.values():
            if session.stage in TERMINAL_STAGES or session.stage == "expired":
                continue
            if session.stage in ("submitting", PANEL_TIER_RESOLVING_STAGE,
                                 "checkout_choice_applying"):
                continue
            if self._is_due_expired(session, moment):
                session.stage = "expired"
                session.updated_at = moment
                session.revision += 1

    def _active_for(self, chat_id: int, user_id: int) -> PanelSession | None:
        candidates = [
            session for session in self._items.values()
            if int(session.chat_id) == int(chat_id)
            and int(session.user_id) == int(user_id)
            and not session.superseded
            and session.stage not in TERMINAL_STAGES
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda item: (item.updated_at or item.created_at
                                          or self._now()), reverse=True)
        return candidates[0]

    @staticmethod
    def _anchor_provenance(panel_message_id: int | None,
                           panel_message_from_bot: bool,
                           provenance: str | None = None) -> str:
        """Creation-time anchor provenance; never inferred on later reads."""
        explicit = str(provenance or "").strip().lower()
        if explicit in ("bot", "user"):
            return explicit
        if panel_message_id is None:
            return ""
        return "bot" if panel_message_from_bot else "user"

    def create(self, *, chat_id: int, user_id: int,
               product_key: ProductKey, duration_seconds: int | None,
               stage: str, panel_message_id: int | None = None,
               panel_message_from_bot: bool = False,
               tier_id: str | None = None,
               thread_id: int | None = None,
               panel_anchor_provenance: str | None = None) -> PanelSession:
        with self._lock:
            self._purge()
            moment = self._now()
            current = self._active_for(chat_id, user_id)
            if current is not None:
                current.superseded = True
                current.updated_at = moment
                current.revision = int(current.revision or 0) + 1
            token = secrets.token_hex(4)
            while token in self._items:
                token = secrets.token_hex(4)
            session = PanelSession(
                token=token, chat_id=int(chat_id), user_id=int(user_id),
                product_key=product_key, duration_seconds=duration_seconds,
                stage=stage, panel_message_id=panel_message_id,
                panel_message_from_bot=panel_message_from_bot,
                panel_anchor_provenance=self._anchor_provenance(
                    panel_message_id, panel_message_from_bot,
                    panel_anchor_provenance),
                created_at=moment, updated_at=moment,
                expires_at=moment + self._session_ttl_for(chat_id), revision=1,
                tier_id=(str(tier_id).strip() if tier_id else None),
                thread_id=(int(thread_id) if thread_id is not None else None))
            self._items[token] = session
            return session

    async def run_async(self, op: str, *args, **kwargs):
        """Run a blocking store write off the event loop.

        SQLite acquisition can wait on ``busy_timeout``; calling it on the
        async handler thread freezes the bot and prevents the lock holder's
        coroutine from making progress.  The store is thread-safe (``RLock``,
        and the durable connection uses ``check_same_thread=False``), so the
        write runs in a worker thread while the event loop stays responsive.
        """
        return await asyncio.to_thread(getattr(self, op), *args, **kwargs)

    def get(self, chat_id: int, user_id: int) -> PanelSession | None:
        with self._lock:
            self._purge()
            return self._active_for(chat_id, user_id)

    def peek(self, chat_id: int, user_id: int) -> PanelSession | None:
        return self.get(chat_id, user_id)

    def by_token(self, token: str, chat_id: int,
                 user_id: int) -> PanelSession | None:
        with self._lock:
            self._purge()
            session = self.by_token_any(token)
            if session is None:
                return None
            if (int(session.chat_id) != int(chat_id)
                    or int(session.user_id) != int(user_id)):
                return None
            return session

    def by_token_any(self, token: str) -> PanelSession | None:
        if not token:
            return None
        with self._lock:
            self._purge()
            return self._items.get(str(token))

    def by_card(self, chat_id: int, message_id: int) -> PanelSession | None:
        """The live draft whose card is this message, regardless of owner.

        Used only for a reply to a shop card: the card itself is the formal
        product/question context, while identity and authorization still come
        from the current sender and the durable intake.
        """
        if message_id is None:
            return None
        with self._lock:
            self._purge()
            candidates = [
                session for session in self._items.values()
                if int(session.chat_id) == int(chat_id)
                and not session.superseded
                and session.stage not in TERMINAL_STAGES
                and (session.session_message_id == int(message_id)
                     or session.panel_message_id == int(message_id))
            ]
            if not candidates:
                return None
            candidates.sort(
                key=lambda item: (item.updated_at or item.created_at
                                  or self._now()), reverse=True)
            return candidates[0]

    def touch_activity(self, token: str,
                       now: datetime | None = None) -> datetime | None:
        """Renew only the waiting deadline from real buyer activity.

        Does not change the revision (an in-flight model result keeps its
        CAS fence) and never revives an expired/cancelled/replaced checkout.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            stored = self._items.get(str(token))
            if stored is None or stored.superseded:
                return None
            if stored.stage in TERMINAL_STAGES or stored.stage == "expired":
                return None
            if stored.stage in ("submitting", PANEL_TIER_RESOLVING_STAGE,
                                "checkout_choice_applying"):
                return None
            if self._is_due_expired(stored, moment):
                return None
            expires = moment + self._session_ttl_for(stored.chat_id)
            stored.expires_at = expires
            stored.updated_at = moment
            return expires

    def save(self, session: PanelSession, *,
             touch_activity: bool = False) -> PanelSession | None:
        """CAS-save mutable fields; never resurrect a superseded draft.

        ``superseded`` is monotonic: an ordinary save does not write it at all.
        Ordinary saves (including late model results and bot-side renders)
        never extend the clarification deadline; only an explicit buyer action
        through ``touch_activity`` (or ``touch_activity=True`` on the same
        meaningful save) does.  The caller must render only when this returns
        the session, not ``None``.
        """
        with self._lock:
            stored = self._items.get(session.token)
            if stored is None:
                return None
            if session.superseded or stored.superseded:
                return None
            if stored.stage == "expired":
                return None
            if session.stage == "expired":
                return None
            if stored is not session \
                    and int(stored.revision or 0) != int(session.revision or 0):
                return None
            moment = self._now()
            if self._is_due_expired(stored, moment) \
                    and stored.stage != "submitting":
                return None
            if touch_activity:
                new_expires = moment + self._session_ttl_for(session.chat_id)
                session.expires_at = new_expires
                stored.expires_at = new_expires
            else:
                session.expires_at = stored.expires_at
            session.updated_at = moment
            session.revision = int(stored.revision or 0) + 1
            session.superseded = stored.superseded
            self._items[session.token] = session
            return session

    def claim_confirm(self, token: str) -> bool:
        with self._lock:
            session = self.by_token_any(token)
            if session is None or session.stage not in ("preview",
                                                        "intake_preview"):
                return False
            session.stage = "submitting"
            session.revision += 1
            session.updated_at = self._now()
            return True

    def mark_done(self, token: str, order_id: str | None) -> None:
        with self._lock:
            session = self.by_token_any(token)
            if session is None:
                return
            session.stage = "done"
            session.order_id = order_id or session.order_id
            session.updated_at = self._now()
            session.revision += 1

    def claim_current(self, token: str, revision: int) -> bool:
        """Synchronous fence: is this exact confirm generation still owner?"""
        with self._lock:
            session = self._items.get(str(token))
            return (session is not None and session.stage == "submitting"
                    and int(session.revision or 0) == int(revision))

    def release_claim(self, token: str, *, expected_revision: int | None = None
                      ) -> bool:
        """Release only the claim generation owned by this worker."""
        with self._lock:
            session = self.by_token_any(token)
            if session is None or session.stage != "submitting":
                return False
            if expected_revision is not None \
                    and int(session.revision or 0) != int(expected_revision):
                return False
            session.stage = "preview"
            session.updated_at = self._now()
            session.revision += 1
            return True

    def complete_claim(self, token: str, order_id: str | None, *,
                       expected_revision: int) -> bool:
        """Finish only the exact claim generation that created the order."""
        with self._lock:
            session = self.by_token_any(token)
            if session is None or session.stage != "submitting":
                return False
            if int(session.revision or 0) != int(expected_revision):
                return False
            session.stage = "done"
            session.order_id = order_id or session.order_id
            session.updated_at = self._now()
            session.revision += 1
            return True

    def release_stale_claim(self, token: str, *, seconds: int = 120) -> bool:
        """In-memory has no durable claim age; never reuse a stale claim."""
        del token, seconds
        return False

    def activate(self, token: str) -> PanelSession | None:
        with self._lock:
            session = self.by_token_any(token)
            if session is None or session.stage == "expired":
                return None
            moment = self._now()
            for item in self._items.values():
                if (item.token != session.token
                        and int(item.chat_id) == int(session.chat_id)
                        and int(item.user_id) == int(session.user_id)
                        and not item.superseded
                        and item.stage not in TERMINAL_STAGES):
                    item.superseded = True
                    item.updated_at = moment
            session.superseded = False
            session.updated_at = moment
            session.expires_at = moment + self._session_ttl_for(session.chat_id)
            session.revision += 1
            return session

    def cancel(self, token: str, *, allow_submitting: bool = False
               ) -> PanelSession | None:
        """Atomically cancel only a draft that is still cancellable.

        ``submitting`` is the panel's purchase claim: once confirm owns it, a
        user cancel must lose and report the in-progress state instead of
        overwriting the card.  The in-memory store mirrors the durable CAS.

        ``allow_submitting`` is only for the intake path *after* the separate
        purchase-boundary CAS proved cancellation won (no order can be
        created), so a panel claim left by the losing confirm can be retired.
        """
        with self._lock:
            session = self.by_token_any(token)
            if session is None:
                return None
            if session.stage in TERMINAL_STAGES:
                return None
            if session.stage == "submitting" and not allow_submitting:
                return None
            session.stage = "cancelled"
            session.superseded = True
            session.updated_at = self._now()
            session.revision += 1
            return session

    def pop(self, chat_id: int, user_id: int) -> PanelSession | None:
        with self._lock:
            session = self._active_for(chat_id, user_id)
            if session is None:
                return None
            return self.cancel(session.token)

    # ── visual window registry ─────────────────────────────────────────
    @staticmethod
    def _window_key(chat_id: int, user_id: int, kind: str,
                    thread_id: int | None = None) -> tuple[int, int, str]:
        return (int(chat_id), int(user_id),
                _window_kind_for_topic(kind, thread_id))

    def register_window(self, chat_id: int, user_id: int, message_id: int,
                        *, kind: str = "main",
                        thread_id: int | None = None) -> PanelWindow | None:
        """Record the current window; return the displaced one, if any."""
        with self._lock:
            now = self._now()
            key = self._window_key(chat_id, user_id, kind, thread_id)
            previous = self._windows.get(key)
            created = (previous.created_at
                       if previous is not None
                       and int(previous.message_id) == int(message_id)
                       else now)
            window = PanelWindow(
                chat_id=int(chat_id), user_id=int(user_id), kind=str(kind),
                message_id=int(message_id), created_at=created,
                updated_at=now, expires_at=now + self._ttl_for(chat_id),
                thread_id=thread_id)
            self._windows[key] = window
            if previous is not None \
                    and int(previous.message_id) == int(message_id):
                return None
            return previous

    def window(self, chat_id: int, user_id: int, *,
               kind: str = "main",
               thread_id: int | None = None) -> PanelWindow | None:
        with self._lock:
            return self._windows.get(
                self._window_key(chat_id, user_id, kind, thread_id))

    def touch_window(self, chat_id: int, user_id: int, message_id: int, *,
                     kind: str = "main",
                     thread_id: int | None = None) -> bool:
        with self._lock:
            key = self._window_key(chat_id, user_id, kind, thread_id)
            window = self._windows.get(key)
            if window is None or int(window.message_id) != int(message_id):
                return False
            now = self._now()
            window.updated_at = now
            window.expires_at = now + self._ttl_for(chat_id)
            return True

    def close_window(self, chat_id: int, user_id: int, *,
                     kind: str = "main",
                     thread_id: int | None = None) -> PanelWindow | None:
        with self._lock:
            return self._windows.pop(
                self._window_key(chat_id, user_id, kind, thread_id), None)

    def expired_windows(self, now: datetime | None = None, *,
                        kind: str = "main") -> tuple[PanelWindow, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            return tuple(
                window for key, window in self._windows.items()
                if _split_window_kind(key[2])[0] == str(kind)
                and window.expires_at is not None
                and window.expires_at <= moment)

    def claim_expired_window(self, chat_id: int, user_id: int,
                             message_id: int, now: datetime | None = None, *,
                             kind: str = "main",
                             thread_id: int | None = None,
                             lease_seconds: float = SWEEP_LEASE_SECONDS
                             ) -> PanelWindow | None:
        """Atomically lease an idle window without dropping its registration.

        The registration must survive until Telegram confirms the external
        delete; a retryable failure keeps the row (``expires_at`` is pushed to
        the retry moment) and a confirmed/permanent outcome removes it via
        :meth:`finish_expired_window`.  Deleting the SQLite row before the
        Telegram call would otherwise lose the only retry handle.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            key = self._window_key(chat_id, user_id, kind, thread_id)
            window = self._windows.get(key)
            if window is None or int(window.message_id) != int(message_id):
                return None
            if window.expires_at is None or window.expires_at > moment:
                return None
            window.expires_at = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            return window

    def defer_expired_window(self, chat_id: int, user_id: int,
                             message_id: int, not_before: datetime,
                             *, kind: str = "main",
                             thread_id: int | None = None) -> bool:
        """Keep an undeleted window registered and retry it after the gap."""
        with self._lock:
            key = self._window_key(chat_id, user_id, kind, thread_id)
            window = self._windows.get(key)
            if window is None or int(window.message_id) != int(message_id):
                return False
            window.expires_at = _as_utc(not_before)
            return True

    def finish_expired_window(self, chat_id: int, user_id: int,
                              message_id: int, *, kind: str = "main",
                              thread_id: int | None = None) -> bool:
        """Drop a registration only after its Telegram message is handled."""
        with self._lock:
            key = self._window_key(chat_id, user_id, kind, thread_id)
            window = self._windows.get(key)
            if window is None or int(window.message_id) != int(message_id):
                return False
            self._windows.pop(key, None)
            return True

    def window_owner(self, chat_id: int, thread_id: int | None,
                     message_id: int | None) -> int | None:
        """Which user, if any, registered this exact message as a main window."""
        if message_id is None:
            return None
        with self._lock:
            for (window_chat, window_user, window_kind), window \
                    in self._windows.items():
                if int(window_chat) != int(chat_id):
                    continue
                base, window_thread = _split_window_kind(window_kind)
                if base != "main" or window_thread != thread_id:
                    continue
                if int(window.message_id) == int(message_id):
                    return int(window_user)
        return None

    def _main_window_points_to(self, chat_id: int, user_id: int,
                               message_id: int | None) -> bool:
        """Is this message the live main window in any topic for the owner?"""
        if message_id is None:
            return False
        with self._lock:
            for (window_chat, window_user, window_kind), window \
                    in self._windows.items():
                if int(window_chat) != int(chat_id) \
                        or int(window_user) != int(user_id):
                    continue
                if _split_window_kind(window_kind)[0] != "main":
                    continue
                if int(window.message_id) == int(message_id):
                    return True
        return False

    def draft_windows_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        """Non-terminal drafts whose visual message outlived the window TTL.

        An active nearest-term warning is not an idle window: its message is
        the promise the user is answering and must survive the whole wait.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            return tuple(
                session for session in self._items.values()
                if session.session_message_id is not None
                and int(session.session_message_id) > 0
                and session.stage not in TERMINAL_STAGES
                and session.stage != "expired"
                and session.stage not in (
                    PANEL_TIER_WAIT_STAGE, PANEL_TIER_RESOLVING_STAGE)
                and session.updated_at is not None
                and session.updated_at
                <= moment - self._ttl_for(session.chat_id)
                and _sweep_ready(session, moment))

    def clear_session_window(self, token: str,
                             message_id: int | None = None, *,
                             clear_panel_anchor: bool = False,
                             revoked: bool = False,
                             mark_lost: bool = True) -> None:
        """Detach a deleted/deactivated checkout message; keep the draft.

        With ``message_id`` the detach happens only while that exact message is
        still the registered one, so a concurrent resume is never clobbered.
        ``clear_panel_anchor`` is for a terminal card that is kept in chat: it
        also drops the anchor pointer so the orphan-panel sweep cannot later
        mistake the preserved card for disposable shop UI.  ``mark_lost=False``
        revokes only the old public token/links while a live private delivery
        keeps the draft window usable.
        """
        with self._lock:
            session = self._items.get(str(token))
            if session is None:
                return
            if message_id is not None \
                    and session.session_message_id is not None \
                    and int(session.session_message_id) != int(message_id):
                return
            session.session_message_id = None
            if clear_panel_anchor:
                session.panel_message_id = None
                session.panel_message_from_bot = False
                session.panel_anchor_provenance = ""
            if mark_lost:
                session.window_lost = True
            if revoked:
                session.window_revoked = True
            session.revision = int(session.revision or 0) + 1

    def mark_window_revoked(self, token: str, *,
                            mark_lost: bool = True) -> bool:
        """Revoke an old public window token without dropping a live delivery."""
        with self._lock:
            session = self._items.get(str(token))
            if session is None:
                return False
            session.window_revoked = True
            if mark_lost:
                session.window_lost = True
            session.revision = int(session.revision or 0) + 1
            return True

    def claim_draft_window(self, token: str, message_id: int,
                           now: datetime | None = None, *,
                           lease_seconds: float = SWEEP_LEASE_SECONDS) -> bool:
        """Atomically lease an unchanged idle checkout window.

        The message id survives a retryable Telegram failure; only a confirmed
        delete (or a permanent error) detaches it through
        :meth:`finish_session_window_retirement`.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            if _checkout_processing_active(session.token, moment):
                return False
            if session.stage in TERMINAL_STAGES:
                return False
            if session.updated_at is None or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if not _sweep_ready(session, moment):
                return False
            if session.sweep_lease_until is not None \
                    and session.sweep_lease_until > moment:
                return False
            session.sweep_lease_until = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            return True

    def defer_draft_window(self, token: str, message_id: int,
                           not_before: datetime,
                           now: datetime | None = None) -> bool:
        """Keep a non-terminal checkout id and retry its delete after a gap."""
        moment = _as_utc(now) or self._now()
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            if session.stage in TERMINAL_STAGES:
                return False
            if session.updated_at is None or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            session.sweep_not_before = _as_utc(not_before)
            session.sweep_lease_until = None
            session.revision = int(session.revision or 0) + 1
            return True

    # ── durable "no exact tariff" wait ─────────────────────────────────
    def warned_tier_waits(self) -> tuple[PanelSession, ...]:
        """Unresolved, delivered tier warnings (for startup wake-up)."""
        with self._lock:
            return tuple(
                session for session in self._items.values()
                if not session.superseded
                and session.stage == PANEL_TIER_WAIT_STAGE
                and isinstance(session.tier_wait, dict)
                and session.tier_wait.get("warned")
                and not session.tier_wait.get("resolved"))

    def tier_waits_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        """Active tier warnings whose editable window elapsed."""
        moment = _as_utc(now) or self._now()
        with self._lock:
            due = []
            for session in self._items.values():
                if session.superseded \
                        or session.stage != PANEL_TIER_WAIT_STAGE:
                    continue
                wait = session.tier_wait
                if (not isinstance(wait, dict) or wait.get("resolved")
                        or not wait.get("warned")):
                    continue
                deadline = wait.get("deadline_epoch")
                try:
                    if float(deadline or 0) > moment.timestamp():
                        continue
                except (TypeError, ValueError):
                    continue
                due.append(session)
            due.sort(key=lambda item: (item.updated_at or item.created_at
                                       or moment))
            return tuple(due)

    def tariff_selections_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        """Open tariff selections whose displayed deadline elapsed."""
        moment = _as_utc(now) or self._now()
        with self._lock:
            return tuple(
                session for session in self._items.values()
                if not session.superseded
                and session.stage in ("awaiting_duration", "intake_preview")
                and session.tariff_deadline_epoch
                and int(session.tariff_deadline_epoch) <= moment.timestamp())

    def expire_tariff_selection(
            self, token: str, now: datetime | None = None
            ) -> PanelSession | None:
        """One atomic winner: an expired selection returns to content confirm.

        The description is preserved, but the old commercial state is cleared
        so the user re-confirms content and a fresh tariff is shown.  The old
        confirm/tariff buttons can no longer activate anything.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.superseded:
                return None
            if session.stage not in ("awaiting_duration", "intake_preview"):
                return None
            deadline = session.tariff_deadline_epoch
            try:
                if deadline is None or int(deadline) > moment.timestamp():
                    return None
            except (TypeError, ValueError):
                return None
            if session.stage == "intake_preview":
                session.stage = "cancelled"
                session.superseded = True
            else:
                session.stage = "awaiting_content_confirm"
            session.content_confirmed = False
            session.duration_seconds = 0
            session.tier_id = None
            session.tariff_deadline_epoch = None
            session.session_message_id = None
            session.window_lost = True
            session.updated_at = moment
            session.revision = int(session.revision or 0) + 1
            return session

    def resolve_tier_wait(self, token: str, now: datetime | None = None, *,
                          tier_id: str | None = None,
                          duration_seconds: int | None = None,
                          next_stage: str = PANEL_TIER_RESOLVING_STAGE
                          ) -> PanelSession | None:
        """Claim the warning exactly once (manual choice or timeout).

        A manual choice may arrive before the deadline; a timeout only after it.
        The stage/revision CAS is the single winner boundary: a losing cancel,
        manual click or repeated sweep never proceeds to an order.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.superseded \
                    or session.stage != PANEL_TIER_WAIT_STAGE:
                return None
            wait = dict(session.tier_wait or {})
            if wait.get("resolved"):
                return None
            manual = tier_id is not None and duration_seconds is not None
            if not manual:
                try:
                    if float(wait.get("deadline_epoch") or 0) \
                            > moment.timestamp():
                        return None
                except (TypeError, ValueError):
                    return None
            chosen_tier = (str(tier_id) if manual
                           else str(wait.get("chosen_tier_id") or "") or None)
            try:
                chosen_duration = (int(duration_seconds) if manual
                                   else int(wait.get("chosen_duration_seconds")))
            except (TypeError, ValueError):
                return None
            if chosen_duration <= 0:
                return None
            session.tier_id = chosen_tier or session.tier_id
            session.duration_seconds = chosen_duration
            session.tier_wait = {
                **wait,
                "resolved": "manual" if manual else "timeout",
                "resolved_at_epoch": int(moment.timestamp()),
                "winning_tier_id": chosen_tier or "",
                "winning_duration_seconds": chosen_duration,
            }
            session.stage = str(next_stage)
            session.updated_at = moment
            session.revision = int(session.revision or 0) + 1
            return session

    def cancel_tier_wait(self, token: str,
                         now: datetime | None = None) -> PanelSession | None:
        """Cancel an unresolved warning; loses to manual choice/timeout."""
        moment = _as_utc(now) or self._now()
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.superseded \
                    or session.stage != PANEL_TIER_WAIT_STAGE:
                return None
            wait = dict(session.tier_wait or {})
            if wait.get("resolved"):
                return None
            session.tier_wait = {
                **wait, "resolved": "cancel",
                "resolved_at_epoch": int(moment.timestamp()),
            }
            session.stage = "cancelled"
            session.updated_at = moment
            session.revision = int(session.revision or 0) + 1
            return session

    def stale_session_windows_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        """Cancelled/superseded checkout windows old enough to retire.

        ``done`` is deliberately absent: a purchase/result confirmation is
        never deleted, only its stale keyboard may be removed by
        :meth:`done_session_windows_due`.  ``draft_windows_due`` already owns
        non-terminal live drafts; this set exists because terminal cancelled
        windows and old superseded windows would otherwise keep their inline
        keyboard forever.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            return tuple(
                session for session in self._items.values()
                if session.session_message_id is not None
                and int(session.session_message_id) > 0
                and session.stage != "done"
                and (session.stage in ("cancelled", "expired")
                     or session.superseded)
                and session.updated_at is not None
                and session.updated_at
                <= moment - self._ttl_for(session.chat_id)
                and _sweep_ready(session, moment))

    def claim_stale_session_window(self, token: str, message_id: int,
                                   now: datetime | None = None, *,
                                   lease_seconds: float = SWEEP_LEASE_SECONDS
                                   ) -> bool:
        """Atomically lease one unchanged cancelled/superseded window.

        The message id is deliberately **not** cleared here: it is only
        detached after Telegram confirmed the keyboard is gone (or the error
        is permanent).  A retryable failure leaves the id for the next cycle.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            if session.stage == "done":
                return False
            if not (session.stage in ("cancelled", "expired")
                    or session.superseded):
                return False
            if session.updated_at is None or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if not _sweep_ready(session, moment):
                return False
            if session.sweep_lease_until is not None \
                    and session.sweep_lease_until > moment:
                return False
            session.sweep_lease_until = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            return True

    def expire_due_drafts(self, now: datetime | None = None, *,
                          skip_tokens: Iterable[str] = ()
                          ) -> tuple[PanelSession, ...]:
        """Atomically move abandoned checkouts to terminal ``expired``."""
        moment = _as_utc(now) or self._now()
        skipped = {str(token) for token in (skip_tokens or ())}
        expired: list[PanelSession] = []
        with self.atomic():
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE stage NOT IN "
                "('done','cancelled','expired','submitting','tier_resolving',"
                "'checkout_choice_applying')").fetchall()
            for row in rows:
                session = self._row_to_session(row)
                if session.token in skipped:
                    continue
                if not self._is_due_expired(session, moment):
                    continue
                cursor = self._conn.execute(
                    f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET stage='expired', "
                    "revision=revision+1, updated_at=? "
                    "WHERE token=? AND revision=? AND stage <> 'expired'",
                    (_epoch(moment), session.token,
                     int(session.revision or 0)))
                if int(cursor.rowcount or 0) > 0:
                    session.stage = "expired"
                    session.revision = int(session.revision or 0) + 1
                    session.updated_at = moment
                    expired.append(session)
            self._conn.commit()
        return tuple(expired)

    def done_session_windows_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        """Old purchase/result confirmations whose keyboard may be retired."""
        moment = _as_utc(now) or self._now()
        with self._lock:
            return tuple(
                session for session in self._items.values()
                if session.session_message_id is not None
                and int(session.session_message_id) > 0
                and session.stage == "done"
                and session.updated_at is not None
                and session.updated_at
                <= moment - self._ttl_for(session.chat_id)
                and _sweep_ready(session, moment))

    def claim_done_session_window(self, token: str, message_id: int,
                                  now: datetime | None = None, *,
                                  lease_seconds: float = SWEEP_LEASE_SECONDS
                                  ) -> bool:
        """Atomically lease a done card so its text is never reprocessed.

        The message id survives a retryable Telegram failure; only a confirmed
        keyboard removal (or a permanent error) detaches it.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            if session.stage != "done":
                return False
            if session.updated_at is None or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if not _sweep_ready(session, moment):
                return False
            if session.sweep_lease_until is not None \
                    and session.sweep_lease_until > moment:
                return False
            session.sweep_lease_until = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            return True

    def defer_session_window(self, token: str, message_id: int,
                             not_before: datetime,
                             now: datetime | None = None) -> bool:
        """Keep the message id and retry it after ``not_before``.

        Called for retryable Telegram failures (FloodWait/RetryAfter, network,
        timeout).  The release lease is cleared so the next due cycle may take
        the row again.  The terminal/due re-check refuses a row that a resume
        replaced or revived between the sweep snapshot and this write.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            if session.updated_at is None \
                    or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if not (session.stage in ("done", "cancelled", "expired")
                    or session.superseded):
                return False
            session.sweep_not_before = _as_utc(not_before)
            session.sweep_lease_until = None
            session.revision = int(session.revision or 0) + 1
            return True

    def finish_session_window_retirement(self, token: str,
                                         message_id: int) -> bool:
        """Detach a window id only after Telegram confirmed the outcome.

        Used for a removed keyboard, a deleted message, or a permanent error
        (message/chat gone, no rights): the row drops out of the sweep without
        an error storm, and the terminal draft stays as evidence.
        """
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            session.session_message_id = None
            session.window_lost = True
            session.sweep_not_before = None
            session.sweep_lease_until = None
            session.revision = int(session.revision or 0) + 1
            return True

    def stale_main_panels_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        """Terminal/superseded drafts with an orphaned bot offer panel.

        Only a bot-owned panel (``panel_message_from_bot``) that is no longer
        the owner's registered main window qualifies: the old offer message is
        shop-owned transport, not a user message and not the live interface.
        Missing registry data is treated as "unknown" and left untouched.
        """
        moment = _as_utc(now) or self._now()
        with self._lock:
            result = []
            for session in self._items.values():
                if not session.panel_message_from_bot:
                    continue
                if session.stage == "done":
                    continue
                if not (session.stage == "cancelled" or session.superseded):
                    continue
                if session.panel_message_id is None \
                        or session.session_message_id \
                        == session.panel_message_id:
                    continue
                if session.updated_at is None \
                        or session.updated_at > moment - self._ttl_for(
                            session.chat_id):
                    continue
                if self._main_window_points_to(
                        session.chat_id, session.user_id,
                        session.panel_message_id):
                    continue
                result.append(session)
            return tuple(result)

    def claim_stale_main_panel(self, token: str, message_id: int,
                               now: datetime | None = None) -> bool:
        """Atomically detach one orphaned bot offer panel pointer."""
        moment = _as_utc(now) or self._now()
        with self._lock:
            session = self._items.get(str(token))
            if session is None or not session.panel_message_from_bot:
                return False
            if session.stage == "done":
                return False
            if not (session.stage in ("cancelled", "expired")
                    or session.superseded):
                return False
            if session.panel_message_id is None \
                    or int(session.panel_message_id) != int(message_id):
                return False
            if session.session_message_id == session.panel_message_id:
                return False
            if session.updated_at is None or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if self._main_window_points_to(
                    session.chat_id, session.user_id, message_id):
                return False
            session.panel_message_id = None
            session.revision = int(session.revision or 0) + 1
            return True

    def expire_due_drafts(self, now: datetime | None = None, *,
                          skip_tokens: Iterable[str] = ()
                          ) -> tuple[PanelSession, ...]:
        """Atomically close abandoned checkouts whose wait deadline elapsed."""
        moment = _as_utc(now) or self._now()
        skipped = {str(token) for token in (skip_tokens or ())}
        expired: list[PanelSession] = []
        with self._lock:
            for session in self._items.values():
                if session.token in skipped:
                    continue
                if session.stage in TERMINAL_STAGES \
                        or session.stage == "expired":
                    continue
                if session.stage in ("submitting", PANEL_TIER_RESOLVING_STAGE,
                                     "checkout_choice_applying"):
                    continue
                if not self._is_due_expired(session, moment):
                    continue
                session.stage = "expired"
                session.updated_at = moment
                session.revision += 1
                expired.append(session)
        return tuple(expired)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._windows.clear()
            self._deliveries.clear()
            self._links.clear()
            self._delivery_seq = 0

    def deliveries_by_telegram_id(self, telegram_message_id: int | None
                                  ) -> tuple[WindowDelivery, ...]:
        """All ordinary deliveries ever bound to one Telegram message id.

        Historical/cleaned rows are retained as scope evidence: a message may
        only be edited/deleted in the chat where its own delivery created it.
        """
        try:
            mid = int(telegram_message_id or 0)
        except (TypeError, ValueError):
            return ()
        if mid <= 0:
            return ()
        with self._lock:
            rows = [row for row in self._deliveries.values()
                    if str(row.transport) != "ephemeral"
                    and row.telegram_message_id is not None
                    and int(row.telegram_message_id) == mid]
            rows.sort(key=lambda item: int(item.id or 0), reverse=True)
            return tuple(WindowDelivery(**row.__dict__) for row in rows)

    def telegram_id_scope_conflict(self, chat_id: int,
                                   message_id: int | None) -> bool:
        """True when the id belongs to an ordinary delivery in another chat."""
        try:
            cid = int(chat_id)
            mid = int(message_id or 0)
        except (TypeError, ValueError):
            return True
        if mid <= 0:
            return False
        rows = self.deliveries_by_telegram_id(mid)
        for row in rows:
            if str(row.transport) == "ephemeral":
                continue
            try:
                row_mid = int(row.telegram_message_id or 0)
                row_chat = int(row.delivery_chat_id)
            except (TypeError, ValueError):
                return True
            if row_mid != mid or row_chat == 0:
                return True
            if row_chat != cid:
                return True
        return False

    def legacy_public_windows(self, include_conflicts: bool = False
                              ) -> tuple[dict, ...]:
        """Registered public group windows from before private delivery.

        Entries whose message id is owned by a delivery created in another
        chat (for example an old private DM id persisted under a group window)
        are inert for group cleanup.  They are omitted by default and marked
        ``scope_conflict`` when requested explicitly for the migration skip
        counter.
        """
        with self._lock:
            out: list[dict] = []
            for key, window in self._windows.items():
                base_kind, thread_id = _split_window_kind(key[2])
                if not (base_kind == "main" and int(window.chat_id) < 0
                        and int(window.message_id) > 0):
                    continue
                conflict = self.telegram_id_scope_conflict(
                    int(window.chat_id), int(window.message_id))
                if conflict and not include_conflicts:
                    continue
                entry = {
                    "kind": "window", "chat_id": int(window.chat_id),
                    "user_id": int(window.user_id),
                    "thread_id": thread_id,
                    "message_id": int(window.message_id), "token": ""}
                if include_conflicts:
                    entry["scope_conflict"] = bool(conflict)
                out.append(entry)
            for session in self._items.values():
                if int(session.chat_id) >= 0:
                    continue
                panel_bot = bool(
                    session.panel_message_from_bot
                    or session.panel_anchor_provenance == "bot")
                has_session = bool(session.session_message_id is not None
                                   and int(session.session_message_id) > 0)
                has_panel = bool(panel_bot and session.panel_message_id
                                 is not None
                                 and int(session.panel_message_id) > 0)
                if not (has_session or has_panel):
                    continue
                session_id = (int(session.session_message_id)
                              if has_session else None)
                panel_id = (int(session.panel_message_id)
                            if has_panel else None)
                conflict = any(
                    self.telegram_id_scope_conflict(int(session.chat_id), mid)
                    for mid in (session_id, panel_id) if mid is not None)
                if conflict and not include_conflicts:
                    continue
                entry = {
                    "kind": "draft", "token": str(session.token),
                    "chat_id": int(session.chat_id),
                    "user_id": int(session.user_id),
                    "thread_id": session.thread_id,
                    "session_message_id": session_id,
                    "panel_message_id": panel_id,
                    "message_id": 0}
                if include_conflicts:
                    entry["scope_conflict"] = bool(conflict)
                out.append(entry)
            return tuple(out)

    def clear_legacy_panel_anchor(self, token: str, message_id: int) -> bool:
        with self._lock:
            session = self._items.get(str(token))
            if session is None or session.panel_message_id is None \
                    or int(session.panel_message_id) != int(message_id):
                return False
            session.panel_message_id = None
            session.panel_message_from_bot = False
            session.panel_anchor_provenance = ""
            session.revision = int(session.revision or 0) + 1
            return True

    # ── per-recipient window deliveries / private continuation links ────
    @staticmethod
    def _delivery_active_state(state: str) -> bool:
        return str(state or "") in ("active", "retry")

    def register_delivery(self, delivery: WindowDelivery) -> WindowDelivery:
        with self._lock:
            now = self._now()
            self._delivery_seq += 1
            row = WindowDelivery(**{**delivery.__dict__})
            row.id = self._delivery_seq
            row.created_at = row.created_at or now
            row.updated_at = row.updated_at or now
            row.cleanup_state = row.cleanup_state or "active"
            self._deliveries[row.id] = row
            return row

    def update_delivery(self, delivery_id: int, **fields) -> WindowDelivery | None:
        with self._lock:
            row = self._deliveries.get(int(delivery_id))
            if row is None:
                return None
            for key, value in fields.items():
                if hasattr(row, key):
                    setattr(row, key, value)
            row.updated_at = self._now()
            return row

    def get_delivery(self, delivery_id: int) -> WindowDelivery | None:
        with self._lock:
            row = self._deliveries.get(int(delivery_id))
            return WindowDelivery(**row.__dict__) if row is not None else None

    def logical_deliveries(self, logical_window: str
                           ) -> tuple[WindowDelivery, ...]:
        with self._lock:
            rows = [row for row in self._deliveries.values()
                    if row.logical_window == str(logical_window)]
            rows.sort(key=lambda item: item.id)
            return tuple(WindowDelivery(**row.__dict__) for row in rows)

    def active_deliveries(self, logical_window: str, *,
                          purpose: str | None = None,
                          recipient_role: str | None = None
                          ) -> tuple[WindowDelivery, ...]:
        with self._lock:
            rows = [row for row in self._deliveries.values()
                    if row.logical_window == str(logical_window)
                    and self._delivery_active_state(row.cleanup_state)
                    and (purpose is None or row.purpose == str(purpose))
                    and (recipient_role is None
                         or row.recipient_role == str(recipient_role))]
            rows.sort(key=lambda item: item.id)
            return tuple(WindowDelivery(**row.__dict__) for row in rows)

    def active_observer_deliveries(self) -> tuple[WindowDelivery, ...]:
        with self._lock:
            rows = [row for row in self._deliveries.values()
                    if self._delivery_active_state(row.cleanup_state)
                    and row.purpose == "observer"
                    and row.recipient_role == "observer"]
            rows.sort(key=lambda item: item.id)
            return tuple(WindowDelivery(**row.__dict__) for row in rows)

    def active_owner_private_deliveries(self, recipient_user_id: int
                                        ) -> tuple[WindowDelivery, ...]:
        with self._lock:
            rows = [row for row in self._deliveries.values()
                    if self._delivery_active_state(row.cleanup_state)
                    and row.recipient_role == "buyer"
                    and row.transport == "private"
                    and int(row.recipient_user_id) == int(recipient_user_id)]
            rows.sort(key=lambda item: item.id)
            return tuple(WindowDelivery(**row.__dict__) for row in rows)

    def active_links(self, owner_user_id: int,
                     now: datetime | None = None) -> tuple[WindowLink, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = [row for row in self._links.values()
                    if int(row.owner_user_id) == int(owner_user_id)
                    and row.consumed_at is None
                    and row.expires_at is not None
                    and row.expires_at > moment]
            rows.sort(key=lambda item: (item.created_at or moment, item.token),
                      reverse=True)
            return tuple(WindowLink(**row.__dict__) for row in rows)

    def active_sessions_for_user(self, user_id: int,
                                 now: datetime | None = None
                                 ) -> tuple[PanelSession, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = []
            for session in self._items.values():
                if int(session.user_id) != int(user_id):
                    continue
                if session.superseded or session.stage in TERMINAL_STAGES:
                    continue
                if session.stage == "expired":
                    continue
                deadline = self._effective_deadline(session)
                if deadline is not None and deadline <= moment:
                    continue
                rows.append(session)
            rows.sort(key=lambda item: ((item.updated_at or moment), item.token),
                      reverse=True)
            return tuple(PanelSession(**row.__dict__) for row in rows)

    def latest_active_link(self, owner_user_id: int,
                           now: datetime | None = None) -> WindowLink | None:
        active = self.active_links(owner_user_id, now=now)
        return active[0] if active else None

    def next_delivery_deadline(self, now: datetime | None = None
                               ) -> datetime | None:
        moment = _as_utc(now) or self._now()
        values: list[datetime] = []
        with self._lock:
            for row in self._deliveries.values():
                if row.cleanup_state in ("deleted", "already_gone",
                                         "keyboard_removed", "unavailable",
                                         "superseded"):
                    continue
                if row.cleanup_state in ("delete_requested", "retry"):
                    when = row.sweep_not_before or row.delete_due_at
                    if when is not None:
                        values.append(when)
                elif row.cleanup_state == "active" \
                        and row.expires_at is not None:
                    when = row.sweep_not_before or row.expires_at
                    values.append(when)
        return min(values) if values else None

    def delivery_by_event(self, *, delivery_chat_id: int,
                          telegram_message_id: int | None = None,
                          ephemeral_message_id: int | None = None,
                          recipient_user_id: int | None = None
                          ) -> WindowDelivery | None:
        """Unique active delivery for a concrete incoming event binding."""
        with self._lock:
            matches: list[WindowDelivery] = []
            moment = self._now()
            for row in self._deliveries.values():
                if not self._delivery_active_state(row.cleanup_state):
                    continue
                if int(row.delivery_chat_id) != int(delivery_chat_id):
                    continue
                if recipient_user_id is not None and int(
                        row.recipient_user_id) != int(recipient_user_id):
                    continue
                if row.transport == "ephemeral":
                    if (ephemeral_message_id is None
                            or not row.ephemeral_message_id
                            or int(row.ephemeral_message_id) != int(
                                ephemeral_message_id)):
                        continue
                else:
                    if (telegram_message_id is None
                            or not row.telegram_message_id
                            or int(row.telegram_message_id) != int(
                                telegram_message_id)):
                        continue
                matches.append(WindowDelivery(**row.__dict__))
            if not matches:
                return None
            live = [row for row in matches
                    if row.expires_at is None or row.expires_at > moment]
            if len(live) == 1:
                return live[0]
            if len(live) > 1:
                return None
            return matches[0] if len(matches) == 1 else None

    def event_deliveries(self, *, delivery_chat_id: int,
                         telegram_message_id: int | None = None,
                         ephemeral_message_id: int | None = None,
                         recipient_user_id: int | None = None
                         ) -> tuple[WindowDelivery, ...]:
        """All historical bindings for one Telegram message surface."""
        with self._lock:
            matches: list[WindowDelivery] = []
            for row in self._deliveries.values():
                if int(row.delivery_chat_id) != int(delivery_chat_id):
                    continue
                if recipient_user_id is not None and int(
                        row.recipient_user_id) != int(recipient_user_id):
                    continue
                if row.transport == "ephemeral":
                    if (ephemeral_message_id is None
                            or not row.ephemeral_message_id
                            or int(row.ephemeral_message_id) != int(
                                ephemeral_message_id)):
                        continue
                else:
                    if (telegram_message_id is None
                            or not row.telegram_message_id
                            or int(row.telegram_message_id) != int(
                                telegram_message_id)):
                        continue
                matches.append(WindowDelivery(**row.__dict__))
            matches.sort(key=lambda item: int(item.id or 0), reverse=True)
            return tuple(matches)

    def revoke_deliveries(self, logical_window: str, *,
                          keep_generation: int | None = None,
                          now: datetime | None = None) -> tuple[WindowDelivery, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            changed: list[WindowDelivery] = []
            for row in self._deliveries.values():
                if row.logical_window != str(logical_window):
                    continue
                if keep_generation is not None                         and int(row.generation) == int(keep_generation):
                    continue
                if not self._delivery_active_state(row.cleanup_state):
                    continue
                row.cleanup_state = "delete_requested"
                row.delete_due_at = moment
                row.updated_at = moment
                changed.append(WindowDelivery(**row.__dict__))
            return tuple(changed)

    def due_deliveries(self, now: datetime | None = None
                       ) -> tuple[WindowDelivery, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            out = []
            for row in self._deliveries.values():
                if row.cleanup_state in ("deleted", "already_gone",
                                         "keyboard_removed", "unavailable",
                                         "superseded"):
                    continue
                if row.sweep_lease_until is not None                         and row.sweep_lease_until > moment:
                    continue
                if row.sweep_not_before is not None                         and row.sweep_not_before > moment:
                    continue
                due = False
                if row.cleanup_state in ("delete_requested", "retry"):
                    due = (row.delete_due_at is None
                           or row.delete_due_at <= moment)
                elif row.cleanup_state == "active":
                    if row.expires_at is not None and row.expires_at <= moment:
                        due = True
                if due:
                    out.append(WindowDelivery(**row.__dict__))
            out.sort(key=lambda item: item.id)
            return tuple(out)

    def claim_delivery_cleanup(self, delivery_id: int, now: datetime | None = None,
                               *, lease_seconds: float = SWEEP_LEASE_SECONDS
                               ) -> WindowDelivery | None:
        moment = _as_utc(now) or self._now()
        with self._lock:
            row = self._deliveries.get(int(delivery_id))
            if row is None:
                return None
            if row.cleanup_state in ("deleted", "already_gone",
                                     "keyboard_removed", "unavailable",
                                     "superseded"):
                return None
            row.sweep_lease_until = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            row.updated_at = moment
            return WindowDelivery(**row.__dict__)

    def keep_link(self, link: WindowLink) -> WindowLink:
        with self._lock:
            row = WindowLink(**link.__dict__)
            row.created_at = row.created_at or self._now()
            self._links[row.token] = row
            return row

    def get_link(self, token: str) -> WindowLink | None:
        with self._lock:
            row = self._links.get(str(token or ""))
            return WindowLink(**row.__dict__) if row is not None else None

    def consume_link(self, token: str, *, owner_user_id: int,
                     now: datetime | None = None) -> WindowLink | None:
        moment = _as_utc(now) or self._now()
        with self._lock:
            row = self._links.get(str(token or ""))
            if row is None or int(row.owner_user_id) != int(owner_user_id):
                # foreign user never consumes the owner's key
                return None
            if row.consumed_at is not None:
                return None
            if row.expires_at is not None and row.expires_at <= moment:
                return None
            row.consumed_at = moment
            return WindowLink(**row.__dict__)


class SQLitePanelDraftStore(SessionStore):
    """Durable v58 store for panel checkout drafts."""

    def __init__(self, db_path: str, *, timeout: float = 5.0,
                 ttl: timedelta | None = None,
                 window_ttl: timedelta = PANEL_WINDOW_TTL, now_fn=None,
                 window_ttl_fn=None, session_ttl_fn=None):
        self._ttl_override = ttl
        self._ttl = ttl or PANEL_SESSION_TTL
        self._window_ttl = window_ttl
        self._window_ttl_fn = window_ttl_fn
        self._session_ttl_fn = session_ttl_fn
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self._path = str(db_path)
        self._lock = threading.RLock()
        self._tx_depth = 0
        self._conn = sqlite3.connect(self._path, timeout=timeout,
                                     check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        # Dedicated read connection: WAL readers do not contend with the write
        # connection or its RLock, so a message routing/peek never waits for a
        # blocked ``BEGIN IMMEDIATE`` on the write path.
        self._read_conn = sqlite3.connect(self._path, timeout=timeout,
                                          check_same_thread=False)
        self._read_conn.row_factory = sqlite3.Row
        self._read_conn.execute("PRAGMA busy_timeout=5000")
        with _write_gate.sync_write_guard(self._path):
            self.ensure_schema(self._conn)
            self._conn.commit()

    @staticmethod
    def ensure_schema(conn: sqlite3.Connection) -> None:
        for statement in SHOP_PANEL_DRAFTS_DDL:
            conn.execute(statement)
        for statement in SHOP_PANEL_DRAFTS_SINGLE_ACTIVE_DDL:
            conn.execute(statement)
        for statement in SHOP_PANEL_WINDOWS_DDL:
            conn.execute(statement)
        for statement in SHOP_WINDOW_DELIVERIES_DDL:
            conn.execute(statement)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
            self._read_conn.close()

    @contextlib.contextmanager
    def atomic(self):
        with _write_gate.sync_write_guard(self._path):
            with self._lock:
                if self._tx_depth:
                    self._tx_depth += 1
                    try:
                        yield self
                    finally:
                        self._tx_depth -= 1
                    return
                try:
                    self._conn.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError as exc:
                    if _write_gate.is_locked_error(exc):
                        _write_gate.note_lock_exhausted(
                            "shop_panel", "begin_immediate", 1, exc, log=logger)
                    raise
                self._tx_depth = 1
                try:
                    yield self
                except BaseException:
                    self._conn.rollback()
                    raise
                else:
                    self._conn.commit()
                finally:
                    self._tx_depth = 0

    # ── row mapping ────────────────────────────────────────────────────
    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> PanelSession:
        reply_target = _loads(row["reply_target_json"], {})
        task_plan_state = None
        media_refs = None
        panel_from_bot = False
        window_lost = False
        window_revoked = False
        sweep_not_before = None
        sweep_lease_until = None
        tier_id = None
        tier_wait = None
        task_addressee_user_id = None
        task_author_user_id = None
        observer_text = ""
        thread_id = None
        content_required = False
        content_confirmed = False
        tariff_deadline_epoch = None
        target_chat_label = None
        clarify_guard = None
        if isinstance(reply_target, dict):
            reply_target = dict(reply_target)
            stored = reply_target.pop(_TASK_PLAN_STATE_KEY, None)
            if isinstance(stored, dict):
                task_plan_state = stored
            stored_refs = reply_target.pop(_TASK_MEDIA_REFS_KEY, None)
            if isinstance(stored_refs, list):
                media_refs = [dict(item) for item in stored_refs
                              if isinstance(item, dict)]
            raw_task_addr = reply_target.pop(_TASK_ADDRESSEE_KEY, None)
            try:
                task_addressee_user_id = (int(raw_task_addr)
                                          if raw_task_addr is not None
                                          else None)
            except (TypeError, ValueError):
                task_addressee_user_id = None
            raw_task_author = reply_target.pop(_TASK_AUTHOR_KEY, None)
            try:
                task_author_user_id = (int(raw_task_author)
                                       if raw_task_author is not None
                                       else None)
            except (TypeError, ValueError):
                task_author_user_id = None
            observer_text = str(
                reply_target.pop(_OBSERVER_TEXT_KEY, "") or "")
            panel_from_bot = bool(reply_target.pop(_PANEL_FROM_BOT_KEY, False))
            anchor_provenance = str(
                reply_target.pop(_PANEL_ANCHOR_KEY, "") or "")
            if anchor_provenance not in ("bot", "user"):
                anchor_provenance = ""
            window_lost = bool(reply_target.pop(_WINDOW_LOST_KEY, False))
            window_revoked = bool(
                reply_target.pop(_WINDOW_REVOKED_KEY, False))
            sweep_not_before = _moment(
                reply_target.pop(_SWEEP_NOT_BEFORE_KEY, None))
            sweep_lease_until = _moment(
                reply_target.pop(_SWEEP_LEASE_KEY, None))
            raw_tier = reply_target.pop(_TIER_ID_KEY, None)
            if isinstance(raw_tier, str) and raw_tier.strip():
                tier_id = raw_tier.strip()
            raw_wait = reply_target.pop(_TIER_WAIT_KEY, None)
            if isinstance(raw_wait, dict) and raw_wait:
                tier_wait = dict(raw_wait)
            content_required = bool(
                reply_target.pop(_CONTENT_REQUIRED_KEY, False))
            content_confirmed = bool(
                reply_target.pop(_CONTENT_CONFIRMED_KEY, False))
            raw_chat_label = reply_target.pop(_TARGET_CHAT_KEY, None)
            if isinstance(raw_chat_label, str) and raw_chat_label.strip():
                target_chat_label = raw_chat_label.strip()
            raw_deadline = reply_target.pop(_TARIFF_DEADLINE_KEY, None)
            try:
                tariff_deadline_epoch = (int(raw_deadline)
                                         if raw_deadline is not None else None)
            except (TypeError, ValueError):
                tariff_deadline_epoch = None
            raw_thread = reply_target.pop(_THREAD_ID_KEY, None)
            try:
                thread_id = (int(raw_thread)
                             if raw_thread is not None else None)
            except (TypeError, ValueError):
                thread_id = None
            raw_guard = reply_target.pop(_CLARIFY_GUARD_KEY, None)
            if isinstance(raw_guard, dict) and raw_guard:
                clarify_guard = dict(raw_guard)
        return PanelSession(
            token=str(row["token"]),
            chat_id=int(row["chat_id"]),
            user_id=int(row["user_id"]),
            product_key=ProductKey(str(row["product_key"])),
            duration_seconds=(int(row["duration_seconds"])
                              if row["duration_seconds"] is not None else None),
            stage=str(row["stage"]),
            panel_message_id=(int(row["panel_message_id"])
                              if row["panel_message_id"] is not None else None),
            panel_message_from_bot=panel_from_bot,
            panel_anchor_provenance=anchor_provenance,
            window_lost=window_lost,
            window_revoked=window_revoked,
            session_message_id=(int(row["session_message_id"])
                                if row["session_message_id"] is not None
                                else None),
            description=str(row["description"] or ""),
            image_file_id=(str(row["image_file_id"])
                           if row["image_file_id"] else None),
            order_id=str(row["order_id"] or ""),
            intake_session_id=str(row["intake_session_id"] or ""),
            reply_target=reply_target,
            created_at=_moment(row["created_at"]),
            updated_at=_moment(row["updated_at"]),
            expires_at=_moment(row["expires_at"]),
            revision=int(row["revision"] or 1),
            superseded=bool(row["superseded"]),
            preview_text=str(row["preview_text"] or ""),
            task_plan_state=task_plan_state,
            media_refs=media_refs,
            task_addressee_user_id=task_addressee_user_id,
            task_author_user_id=task_author_user_id,
            observer_text=observer_text,
            sweep_not_before=sweep_not_before,
            sweep_lease_until=sweep_lease_until,
            tier_id=tier_id,
            tier_wait=tier_wait,
            thread_id=thread_id,
            content_required=content_required,
            content_confirmed=content_confirmed,
            tariff_deadline_epoch=tariff_deadline_epoch,
            target_chat_label=target_chat_label,
            clarify_guard=clarify_guard,
        )

    def _expire_due(self) -> None:
        moment = self._now()
        self._conn.execute(
            f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
            "SET stage = 'expired', revision = revision + 1, updated_at = ? "
            "WHERE stage IN ('awaiting_description', 'awaiting_image', "
            "'awaiting_clarification', 'awaiting_duration', "
            "'awaiting_tier', 'tier_resolving', 'preview', "
            "'intake_preview', "
            "'intake_error') "
            "AND superseded = 0 AND expires_at > 0 AND expires_at <= ?",
            (_epoch(moment), _epoch(moment)))

    def _fetch(self, token: str) -> PanelSession | None:
        row = self._conn.execute(
            f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} WHERE token=?",
            (str(token),)).fetchone()
        return self._row_to_session(row) if row is not None else None

    def _fetch_active(self, chat_id: int,
                      user_id: int) -> PanelSession | None:
        row = self._conn.execute(
            f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
            f"WHERE {_ACTIVE_WHERE} AND chat_id=? AND user_id=? "
            "ORDER BY updated_at DESC LIMIT 1",
            (int(chat_id), int(user_id))).fetchone()
        return self._row_to_session(row) if row is not None else None

    # ── public operations ──────────────────────────────────────────────
    def create(self, *, chat_id: int, user_id: int,
               product_key: ProductKey, duration_seconds: int | None,
               stage: str, panel_message_id: int | None = None,
               panel_message_from_bot: bool = False,
               tier_id: str | None = None,
               thread_id: int | None = None,
               panel_anchor_provenance: str | None = None) -> PanelSession:
        with self.atomic():
            moment = self._now()
            token = secrets.token_hex(4)
            while self._fetch(token) is not None:
                token = secrets.token_hex(4)
            self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET superseded = 1, revision = revision + 1, updated_at = ? "
                f"WHERE chat_id=? AND user_id=? AND {_ACTIVE_WHERE}",
                (_epoch(moment), int(chat_id), int(user_id)))
            reply_blob: dict = {}
            if panel_message_from_bot:
                reply_blob[_PANEL_FROM_BOT_KEY] = True
            provenance = self._anchor_provenance(
                panel_message_id, panel_message_from_bot,
                panel_anchor_provenance)
            if provenance:
                reply_blob[_PANEL_ANCHOR_KEY] = provenance
            if tier_id:
                reply_blob[_TIER_ID_KEY] = str(tier_id).strip()
            if thread_id is not None:
                reply_blob[_THREAD_ID_KEY] = int(thread_id)
            self._conn.execute(
                f"INSERT INTO {SHOP_PANEL_DRAFTS_TABLE} "
                "(token, chat_id, user_id, product_key, duration_seconds, "
                "stage, description, image_file_id, reply_target_json, "
                "preview_text, order_id, intake_session_id, panel_message_id, "
                "session_message_id, revision, superseded, expires_at, "
                "created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, '', NULL, ?, '', '', '', ?, "
                "NULL, 1, 0, ?, ?, ?)",
                (token, int(chat_id), int(user_id), product_key.value,
                 duration_seconds, stage,
                 json.dumps(reply_blob),
                 panel_message_id,
                 _epoch(moment + self._session_ttl_for(chat_id)),
                 _epoch(moment), _epoch(moment)))
            row = self._fetch(token)
        return row if row is not None else PanelSession(
            token=token, chat_id=int(chat_id), user_id=int(user_id),
            product_key=product_key, duration_seconds=duration_seconds,
            stage=stage, panel_message_id=panel_message_id,
            panel_message_from_bot=panel_message_from_bot,
            panel_anchor_provenance=provenance,
            created_at=moment, updated_at=moment,
            expires_at=moment + self._session_ttl_for(chat_id), revision=1,
            tier_id=(str(tier_id).strip() if tier_id else None),
            thread_id=(int(thread_id) if thread_id is not None else None))

    def _expire_view(self, session: PanelSession | None) -> PanelSession | None:
        """Apply logical expiry on a read without taking a write lock.

        The durable ``stage='expired'`` sweep is housekeeping: a reader must
        still see an overdue draft as expired, but it must not issue UPDATE /
        COMMIT on the read path.  Under a concurrent writer that write turned
        a harmless message-routing lookup into ``database is locked`` and
        could drop the whole update (the router filter calls ``peek``).  The
        durable sweep now runs only on a real write path (``create``).
        """
        if session is None:
            return session
        if session.stage in TERMINAL_STAGES or session.stage == "expired":
            return session
        if session.stage in ("submitting", PANEL_TIER_RESOLVING_STAGE,
                             "checkout_choice_applying"):
            return session
        if self._is_due_expired(session, self._now()):
            session.stage = "expired"
        return session

    def _fetch_read(self, token: str) -> PanelSession | None:
        row = self._read_conn.execute(
            f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} WHERE token=?",
            (str(token),)).fetchone()
        return self._row_to_session(row) if row is not None else None

    def _fetch_active_read(self, chat_id: int,
                           user_id: int) -> PanelSession | None:
        row = self._read_conn.execute(
            f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
            f"WHERE {_ACTIVE_WHERE} AND chat_id=? AND user_id=? "
            "ORDER BY updated_at DESC LIMIT 1",
            (int(chat_id), int(user_id))).fetchone()
        return self._row_to_session(row) if row is not None else None

    def get(self, chat_id: int, user_id: int) -> PanelSession | None:
        # Read-only connection: no panel-store write lock and no SQLite
        # busy-wait on the event loop.
        return self._expire_view(self._fetch_active_read(chat_id, user_id))

    def peek(self, chat_id: int, user_id: int) -> PanelSession | None:
        return self.get(chat_id, user_id)

    def by_token_any(self, token: str) -> PanelSession | None:
        if not token:
            return None
        return self._expire_view(self._fetch_read(str(token)))

    def by_card(self, chat_id: int, message_id: int) -> PanelSession | None:
        if message_id is None:
            return None
        row = self._read_conn.execute(
            f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
            f"WHERE {_ACTIVE_WHERE} AND chat_id=? "
            "AND (session_message_id=? OR panel_message_id=?) "
            "ORDER BY updated_at DESC LIMIT 1",
            (int(chat_id), int(message_id), int(message_id))).fetchone()
        return (self._expire_view(self._row_to_session(row))
                if row is not None else None)

    def by_token(self, token: str, chat_id: int,
                 user_id: int) -> PanelSession | None:
        session = self._expire_view(self._fetch_read(str(token)))
        if session is None:
            return None
        if (int(session.chat_id) != int(chat_id)
                or int(session.user_id) != int(user_id)):
            return None
        return session

    def touch_activity(self, token: str,
                       now: datetime | None = None) -> datetime | None:
        moment = _as_utc(now) or self._now()
        with self.atomic():
            stored = self._fetch(str(token))
            if stored is None or stored.superseded:
                return None
            if stored.stage in TERMINAL_STAGES or stored.stage == "expired":
                return None
            if stored.stage in ("submitting", PANEL_TIER_RESOLVING_STAGE,
                                "checkout_choice_applying"):
                return None
            if self._is_due_expired(stored, moment):
                return None
            expires = moment + self._session_ttl_for(stored.chat_id)
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET expires_at=?, updated_at=? "
                "WHERE token=? AND revision=? AND superseded=0 "
                "AND stage NOT IN ('done','cancelled','expired')",
                (_epoch(expires), _epoch(moment), str(token),
                 int(stored.revision or 0)))
            self._conn.commit()
            return expires if int(cursor.rowcount or 0) > 0 else None

    def save(self, session: PanelSession, *,
             touch_activity: bool = False) -> PanelSession | None:
        """CAS-save mutable fields; never resurrect a superseded draft.

        ``superseded`` is monotonic and is deliberately absent from this
        UPDATE.  A stale renderer that loaded an old row loses the CAS (row is
        superseded, terminal or revision moved) and must not redraw its window.
        Ordinary saves never extend ``expires_at``; buyer activity is the only
        source of a renewed wait (``touch_activity``).
        """
        if session.superseded:
            return None
        # SQLITE-LOCK-CONTENTION-01: save is a writer on the shared DB file;
        # it must take the canonical single-writer gate like every other
        # panel-store transaction instead of competing on busy_timeout.
        with self.atomic():
            stored = self._fetch(str(session.token))
            if stored is None or stored.superseded:
                return None
            if stored.stage == "expired" or session.stage == "expired":
                return None
            expected = int(session.revision or 0)
            if expected != int(stored.revision or 0):
                return None
            moment = self._now()
            if self._is_due_expired(stored, moment) \
                    and stored.stage != "submitting":
                return None
            if touch_activity:
                new_expires = moment + self._session_ttl_for(session.chat_id)
                cursor = self._conn.execute(
                    f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET "
                    "duration_seconds=?, stage=?, description=?, "
                    "image_file_id=?, reply_target_json=?, preview_text=?, "
                    "order_id=?, intake_session_id=?, panel_message_id=?, "
                    "session_message_id=?, revision=revision+1, "
                    "expires_at=?, updated_at=? "
                    "WHERE token=? AND revision=? AND superseded=0 "
                    "AND stage <> 'expired'",
                    (session.duration_seconds, session.stage,
                     session.description or "", session.image_file_id,
                     json.dumps(_session_reply_blob(session),
                                ensure_ascii=False),
                     session.preview_text or "", session.order_id or "",
                     session.intake_session_id or "",
                     session.panel_message_id,
                     session.session_message_id,
                     _epoch(new_expires), _epoch(moment),
                     session.token, expected))
                session.expires_at = new_expires
            else:
                cursor = self._conn.execute(
                    f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET "
                    "duration_seconds=?, stage=?, description=?, "
                    "image_file_id=?, reply_target_json=?, preview_text=?, "
                    "order_id=?, intake_session_id=?, panel_message_id=?, "
                    "session_message_id=?, revision=revision+1, "
                    "updated_at=? "
                    "WHERE token=? AND revision=? AND superseded=0 "
                    "AND stage <> 'expired'",
                    (session.duration_seconds, session.stage,
                     session.description or "", session.image_file_id,
                     json.dumps(_session_reply_blob(session),
                                ensure_ascii=False),
                     session.preview_text or "", session.order_id or "",
                     session.intake_session_id or "",
                     session.panel_message_id,
                     session.session_message_id,
                     _epoch(moment), session.token, expected))
                session.expires_at = stored.expires_at
            if int(cursor.rowcount or 0) <= 0:
                self._conn.commit()
                return None
            self._conn.commit()
            session.updated_at = moment
            session.revision = expected + 1
            return session

    def claim_confirm(self, token: str) -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET stage='submitting', "
                "revision=revision+1, updated_at=? "
                "WHERE token=? AND stage IN ('preview', 'intake_preview') "
                "AND superseded=0",
                (_epoch(self._now()), str(token)))
            return int(cursor.rowcount or 0) > 0

    def mark_done(self, token: str, order_id: str | None) -> None:
        with self.atomic():
            self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET stage='done', "
                "order_id=COALESCE(NULLIF(?, ''), order_id), "
                "revision=revision+1, updated_at=? WHERE token=?",
                (str(order_id or ""), _epoch(self._now()), str(token)))

    def claim_current(self, token: str, revision: int) -> bool:
        """Synchronous fence: is this exact confirm generation still owner?

        Uses the read connection and never applies logical expiry: a long
        confirm must remain the owner until a real state transition (release,
        cancel, another claim) changes stage/revision.
        """
        row = self._read_conn.execute(
            f"SELECT stage, revision FROM {SHOP_PANEL_DRAFTS_TABLE} "
            "WHERE token=?", (str(token),)).fetchone()
        return (row is not None and str(row["stage"]) == "submitting"
                and int(row["revision"] or 0) == int(revision))

    def release_claim(self, token: str, *, expected_revision: int | None = None
                      ) -> bool:
        """Release only the claim generation owned by this worker."""
        moment = self._now()
        with self.atomic():
            where = "token=? AND stage='submitting'"
            params: list = [str(token)]
            if expected_revision is not None:
                where += " AND revision=?"
                params.append(int(expected_revision))
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET stage='preview', "
                f"revision=revision+1, updated_at=? WHERE {where}",
                (_epoch(moment), *params))
            return int(cursor.rowcount or 0) > 0

    def complete_claim(self, token: str, order_id: str | None, *,
                       expected_revision: int) -> bool:
        """Finish only the exact claim generation that created the order."""
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET stage='done', "
                "order_id=COALESCE(NULLIF(?, ''), order_id), "
                "revision=revision+1, updated_at=? "
                "WHERE token=? AND stage='submitting' AND revision=?",
                (str(order_id or ""), _epoch(self._now()), str(token),
                 int(expected_revision)))
            return int(cursor.rowcount or 0) > 0

    def release_stale_claim(self, token: str, *, seconds: int = 120) -> bool:
        # Age is not evidence of death: a live same-process executor still
        # owns the claim until a real transition changes stage/revision.
        if shop_checkout_claim.is_active(
                shop_checkout_claim.key_panel(str(token))):
            return False
        moment = self._now()
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET stage='preview', "
                "revision=revision+1, updated_at=? "
                "WHERE token=? AND stage='submitting' AND superseded=0 "
                "AND COALESCE(order_id, '')='' AND updated_at <= ?",
                (_epoch(moment), str(token), _epoch(moment) - max(1, seconds)))
            return int(cursor.rowcount or 0) > 0

    def activate(self, token: str) -> PanelSession | None:
        with self.atomic():
            moment = self._now()
            session = self._fetch(str(token))
            if session is None or session.stage == "expired":
                return None
            self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET superseded=1, updated_at=? "
                f"WHERE chat_id=? AND user_id=? AND token<>? "
                f"AND {_ACTIVE_WHERE}",
                (_epoch(moment), int(session.chat_id), int(session.user_id),
                 session.token))
            self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET superseded=0, "
                "expires_at=?, updated_at=?, revision=revision+1 "
                "WHERE token=?",
                (_epoch(moment + self._session_ttl_for(session.chat_id)),
                 _epoch(moment), session.token))
            self._conn.commit()
            return self._fetch(session.token)

    def cancel(self, token: str, *, allow_submitting: bool = False
               ) -> PanelSession | None:
        """CAS cancel: a confirm claim (``submitting``) is never overwritten.

        One atomic UPDATE decides the race.  A returned row means the draft
        was still cancellable and is now terminal; ``None`` means cancel lost
        (confirm/submitting or an already terminal draft) and the caller must
        report the truthful state instead of rendering a false Cancelled card.

        ``allow_submitting`` is passed only after the intake purchase-boundary
        CAS proved cancellation won, so no confirm can create an order and a
        leftover panel claim may be retired.
        """
        moment = self._now()
        claim_guard = "" if allow_submitting else " AND stage<>'submitting'"
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET stage='cancelled', "
                "superseded=1, revision=revision+1, updated_at=? "
                "WHERE token=? AND stage NOT IN ('done', 'cancelled', 'expired')"
                f"{claim_guard}",
                (_epoch(moment), str(token)))
            if int(cursor.rowcount or 0) <= 0:
                return None
            return self._fetch(str(token))

    def pop(self, chat_id: int, user_id: int) -> PanelSession | None:
        with self.atomic():
            session = self._fetch_active(chat_id, user_id)
            if session is None:
                return None
            return self.cancel(session.token)

    # ── visual window registry ─────────────────────────────────────────
    @staticmethod
    def _row_to_window(row: sqlite3.Row) -> PanelWindow:
        base_kind, thread_id = _split_window_kind(str(row["kind"]))
        return PanelWindow(
            chat_id=int(row["chat_id"]), user_id=int(row["user_id"]),
            kind=base_kind, message_id=int(row["message_id"]),
            created_at=_moment(row["created_at"]),
            updated_at=_moment(row["updated_at"]),
            expires_at=_moment(row["expires_at"]),
            thread_id=thread_id)

    def _fetch_window(self, chat_id: int, user_id: int,
                      kind: str) -> PanelWindow | None:
        row = self._conn.execute(
            f"SELECT * FROM {SHOP_PANEL_WINDOWS_TABLE} "
            "WHERE chat_id=? AND user_id=? AND kind=?",
            (int(chat_id), int(user_id), str(kind))).fetchone()
        return self._row_to_window(row) if row is not None else None

    def register_window(self, chat_id: int, user_id: int, message_id: int,
                        *, kind: str = "main",
                        thread_id: int | None = None) -> PanelWindow | None:
        with self.atomic():
            now = self._now()
            stored_kind = _window_kind_for_topic(kind, thread_id)
            previous = self._fetch_window(chat_id, user_id, stored_kind)
            created = (previous.created_at
                       if previous is not None
                       and int(previous.message_id) == int(message_id)
                       else now)
            self._conn.execute(
                f"INSERT INTO {SHOP_PANEL_WINDOWS_TABLE} "
                "(chat_id, user_id, kind, message_id, created_at, "
                "updated_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(chat_id, user_id, kind) DO UPDATE SET "
                "message_id=excluded.message_id, "
                "created_at=excluded.created_at, "
                "updated_at=excluded.updated_at, "
                "expires_at=excluded.expires_at",
                (int(chat_id), int(user_id), stored_kind, int(message_id),
                 _epoch(created), _epoch(now),
                 _epoch(now + self._ttl_for(chat_id))))
            self._conn.commit()
            if previous is not None \
                    and int(previous.message_id) == int(message_id):
                return None
            return previous

    def window(self, chat_id: int, user_id: int, *,
               kind: str = "main",
               thread_id: int | None = None) -> PanelWindow | None:
        with self._lock:
            return self._fetch_window(
                chat_id, user_id, _window_kind_for_topic(kind, thread_id))

    def touch_window(self, chat_id: int, user_id: int, message_id: int, *,
                     kind: str = "main",
                     thread_id: int | None = None) -> bool:
        stored_kind = _window_kind_for_topic(kind, thread_id)
        with self.atomic():
            now = self._now()
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_WINDOWS_TABLE} SET updated_at=?, "
                "expires_at=? WHERE chat_id=? AND user_id=? AND kind=? "
                "AND message_id=?",
                (_epoch(now), _epoch(now + self._ttl_for(chat_id)),
                 int(chat_id), int(user_id), stored_kind, int(message_id)))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    def close_window(self, chat_id: int, user_id: int, *,
                     kind: str = "main",
                     thread_id: int | None = None) -> PanelWindow | None:
        stored_kind = _window_kind_for_topic(kind, thread_id)
        with self.atomic():
            window = self._fetch_window(chat_id, user_id, stored_kind)
            if window is None:
                return None
            self._conn.execute(
                f"DELETE FROM {SHOP_PANEL_WINDOWS_TABLE} "
                "WHERE chat_id=? AND user_id=? AND kind=?",
                (int(chat_id), int(user_id), stored_kind))
            self._conn.commit()
            return window

    def expired_windows(self, now: datetime | None = None, *,
                        kind: str = "main") -> tuple[PanelWindow, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_WINDOWS_TABLE} "
                "WHERE (kind=? OR kind LIKE ?) "
                "AND expires_at > 0 AND expires_at <= ?",
                (str(kind), f"{str(kind)}@%", _epoch(moment))).fetchall()
            return tuple(self._row_to_window(row) for row in rows)

    def claim_expired_window(self, chat_id: int, user_id: int,
                             message_id: int, now: datetime | None = None, *,
                             kind: str = "main",
                             thread_id: int | None = None,
                             lease_seconds: float = SWEEP_LEASE_SECONDS
                             ) -> PanelWindow | None:
        moment = _as_utc(now) or self._now()
        stored_kind = _window_kind_for_topic(kind, thread_id)
        with self.atomic():
            window = self._fetch_window(chat_id, user_id, stored_kind)
            if window is None or int(window.message_id) != int(message_id):
                return None
            if window.expires_at is None or window.expires_at > moment:
                return None
            retry_at = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_WINDOWS_TABLE} SET expires_at=? "
                "WHERE chat_id=? AND user_id=? AND kind=? AND message_id=? "
                "AND expires_at > 0 AND expires_at <= ?",
                (_epoch(retry_at), int(chat_id), int(user_id), stored_kind,
                 int(message_id), _epoch(moment)))
            self._conn.commit()
            return window if int(cursor.rowcount or 0) > 0 else None

    def defer_expired_window(self, chat_id: int, user_id: int,
                             message_id: int, not_before: datetime,
                             *, kind: str = "main",
                             thread_id: int | None = None) -> bool:
        """Keep an undeleted window and retry it at ``not_before``."""
        stored_kind = _window_kind_for_topic(kind, thread_id)
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_WINDOWS_TABLE} SET expires_at=? "
                "WHERE chat_id=? AND user_id=? AND kind=? AND message_id=?",
                (_epoch(_as_utc(not_before)), int(chat_id), int(user_id),
                 stored_kind, int(message_id)))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    def finish_expired_window(self, chat_id: int, user_id: int,
                              message_id: int, *, kind: str = "main",
                              thread_id: int | None = None) -> bool:
        """Drop a registration only after its message was deleted/deactivated."""
        stored_kind = _window_kind_for_topic(kind, thread_id)
        with self.atomic():
            cursor = self._conn.execute(
                f"DELETE FROM {SHOP_PANEL_WINDOWS_TABLE} "
                "WHERE chat_id=? AND user_id=? AND kind=? AND message_id=?",
                (int(chat_id), int(user_id), stored_kind, int(message_id)))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    def deliveries_by_telegram_id(self, telegram_message_id: int | None
                                  ) -> tuple[WindowDelivery, ...]:
        """All ordinary deliveries ever bound to one Telegram message id."""
        try:
            mid = int(telegram_message_id or 0)
        except (TypeError, ValueError):
            return ()
        if mid <= 0:
            return ()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                "WHERE telegram_message_id=? AND transport!='ephemeral' "
                "ORDER BY id DESC", (mid,)).fetchall()
            return tuple(self._row_to_delivery(row) for row in rows)

    def telegram_id_scope_conflict(self, chat_id: int,
                                   message_id: int | None) -> bool:
        """True when the id belongs to an ordinary delivery in another chat."""
        try:
            cid = int(chat_id)
            mid = int(message_id or 0)
        except (TypeError, ValueError):
            return True
        if mid <= 0:
            return False
        rows = self.deliveries_by_telegram_id(mid)
        for row in rows:
            if str(row.transport) == "ephemeral":
                continue
            try:
                row_mid = int(row.telegram_message_id or 0)
                row_chat = int(row.delivery_chat_id)
            except (TypeError, ValueError):
                return True
            if row_mid != mid or row_chat == 0:
                return True
            if row_chat != cid:
                return True
        return False

    def legacy_public_windows(self, include_conflicts: bool = False
                              ) -> tuple[dict, ...]:
        """Registered public group windows from before private delivery."""
        with self._lock:
            out: list[dict] = []
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_WINDOWS_TABLE} "
                "WHERE chat_id < 0 AND message_id > 0").fetchall()
            for row in rows:
                window = self._row_to_window(row)
                if window.kind != "main" or int(window.message_id) <= 0:
                    continue
                conflict = self.telegram_id_scope_conflict(
                    int(window.chat_id), int(window.message_id))
                if conflict and not include_conflicts:
                    continue
                entry = {
                    "kind": "window", "chat_id": int(window.chat_id),
                    "user_id": int(window.user_id),
                    "thread_id": window.thread_id,
                    "message_id": int(window.message_id), "token": ""}
                if include_conflicts:
                    entry["scope_conflict"] = bool(conflict)
                out.append(entry)
            draft_rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE chat_id < 0").fetchall()
            for row in draft_rows:
                session = self._row_to_session(row)
                panel_bot = bool(
                    session.panel_message_from_bot
                    or session.panel_anchor_provenance == "bot")
                has_session = bool(session.session_message_id is not None
                                   and int(session.session_message_id) > 0)
                has_panel = bool(panel_bot and session.panel_message_id
                                 is not None
                                 and int(session.panel_message_id) > 0)
                if not (has_session or has_panel):
                    continue
                session_id = (int(session.session_message_id)
                              if has_session else None)
                panel_id = (int(session.panel_message_id)
                            if has_panel else None)
                conflict = any(
                    self.telegram_id_scope_conflict(int(session.chat_id), mid)
                    for mid in (session_id, panel_id) if mid is not None)
                if conflict and not include_conflicts:
                    continue
                entry = {
                    "kind": "draft", "token": str(session.token),
                    "chat_id": int(session.chat_id),
                    "user_id": int(session.user_id),
                    "thread_id": session.thread_id,
                    "session_message_id": session_id,
                    "panel_message_id": panel_id,
                    "message_id": 0}
                if include_conflicts:
                    entry["scope_conflict"] = bool(conflict)
                out.append(entry)
            return tuple(out)

    def clear_legacy_panel_anchor(self, token: str, message_id: int) -> bool:
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.panel_message_id is None \
                    or int(session.panel_message_id) != int(message_id):
                return False
            session.panel_message_id = None
            session.panel_message_from_bot = False
            session.panel_anchor_provenance = ""
            session.revision = int(session.revision or 0) + 1
            blob = _session_reply_blob(session)
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET panel_message_id=NULL, reply_target_json=?, "
                "revision=revision+1, updated_at=? "
                "WHERE token=? AND panel_message_id=?",
                (json.dumps(blob, ensure_ascii=False, separators=(",", ":")),
                 _epoch(self._now()), str(token), int(message_id)))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    def window_owner(self, chat_id: int, thread_id: int | None,
                     message_id: int | None) -> int | None:
        """Which user, if any, registered this exact message as a main window."""
        if message_id is None:
            return None
        stored_kind = _window_kind_for_topic("main", thread_id)
        row = self._conn.execute(
            f"SELECT user_id FROM {SHOP_PANEL_WINDOWS_TABLE} "
            "WHERE chat_id=? AND kind=? AND message_id=? LIMIT 1",
            (int(chat_id), stored_kind, int(message_id))).fetchone()
        return int(row["user_id"]) if row is not None else None

    def _main_window_points_to(self, chat_id: int, user_id: int,
                               message_id: int | None) -> bool:
        if message_id is None:
            return False
        row = self._conn.execute(
            f"SELECT 1 FROM {SHOP_PANEL_WINDOWS_TABLE} "
            "WHERE chat_id=? AND user_id=? AND message_id=? "
            "AND (kind='main' OR kind LIKE ?) LIMIT 1",
            (int(chat_id), int(user_id), int(message_id),
             "main@%")).fetchone()
        return row is not None

    def draft_windows_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE session_message_id IS NOT NULL "
                "AND session_message_id > 0 "
                "AND stage NOT IN ('done', 'cancelled', 'expired', "
                "'awaiting_tier', 'tier_resolving') "
                "ORDER BY updated_at ASC").fetchall()
            return tuple(
                session for session in (self._row_to_session(row)
                                        for row in rows)
                if session.updated_at is not None
                and session.updated_at
                <= moment - self._ttl_for(session.chat_id)
                and _sweep_ready(session, moment))

    def clear_session_window(self, token: str,
                             message_id: int | None = None, *,
                             clear_panel_anchor: bool = False,
                             revoked: bool = False,
                             mark_lost: bool = True) -> None:
        with self.atomic():
            session = self._fetch(str(token))
            if session is None:
                return
            if message_id is not None \
                    and session.session_message_id is not None \
                    and int(session.session_message_id) != int(message_id):
                return
            session.session_message_id = None
            if clear_panel_anchor:
                session.panel_message_id = None
                session.panel_message_from_bot = False
                session.panel_anchor_provenance = ""
            if mark_lost:
                session.window_lost = True
            if revoked:
                session.window_revoked = True
            if clear_panel_anchor:
                self._conn.execute(
                    f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                    "SET session_message_id=NULL, panel_message_id=NULL, "
                    "reply_target_json=?, revision=revision+1 WHERE token=?",
                    (json.dumps(_session_reply_blob(session),
                                ensure_ascii=False), str(token)))
            else:
                self._conn.execute(
                    f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                    "SET session_message_id=NULL, reply_target_json=?, "
                    "revision=revision+1 WHERE token=?",
                    (json.dumps(_session_reply_blob(session),
                                ensure_ascii=False), str(token)))
            self._conn.commit()

    def mark_window_revoked(self, token: str, *,
                            mark_lost: bool = True) -> bool:
        """Revoke an old public window token without dropping a live delivery."""
        with self.atomic():
            session = self._fetch(str(token))
            if session is None:
                return False
            session.window_revoked = True
            if mark_lost:
                session.window_lost = True
            self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET reply_target_json=?, revision=revision+1 WHERE token=?",
                (json.dumps(_session_reply_blob(session), ensure_ascii=False),
                 str(token)))
            self._conn.commit()
            return True

    def claim_draft_window(self, token: str, message_id: int,
                           now: datetime | None = None, *,
                           lease_seconds: float = SWEEP_LEASE_SECONDS) -> bool:
        moment = _as_utc(now) or self._now()
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            if _checkout_processing_active(session.token, moment):
                return False
            if session.stage in TERMINAL_STAGES:
                return False
            cutoff = _epoch(moment - self._ttl_for(session.chat_id))
            if session.updated_at is None \
                    or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if not _sweep_ready(session, moment):
                return False
            if session.sweep_lease_until is not None \
                    and session.sweep_lease_until > moment:
                return False
            session.sweep_lease_until = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET reply_target_json=?, revision=revision+1 "
                "WHERE token=? AND session_message_id=? AND updated_at<=? "
                "AND stage NOT IN ('done', 'cancelled')",
                (json.dumps(_session_reply_blob(session),
                            ensure_ascii=False),
                 str(token), int(message_id), cutoff))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    def defer_draft_window(self, token: str, message_id: int,
                           not_before: datetime,
                           now: datetime | None = None) -> bool:
        """Keep a non-terminal checkout id and retry its delete after a gap."""
        moment = _as_utc(now) or self._now()
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            if session.stage in TERMINAL_STAGES:
                return False
            cutoff = _epoch(moment - self._ttl_for(session.chat_id))
            if session.updated_at is None \
                    or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            session.sweep_not_before = _as_utc(not_before)
            session.sweep_lease_until = None
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET reply_target_json=?, revision=revision+1 "
                "WHERE token=? AND session_message_id=? AND updated_at<=? "
                "AND stage NOT IN ('done', 'cancelled')",
                (json.dumps(_session_reply_blob(session),
                            ensure_ascii=False),
                 str(token), int(message_id), cutoff))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    # ── durable "no exact tariff" wait ─────────────────────────────────
    def warned_tier_waits(self) -> tuple[PanelSession, ...]:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE stage=? AND superseded=0",
                (PANEL_TIER_WAIT_STAGE,)).fetchall()
            result = []
            for row in rows:
                session = self._row_to_session(row)
                wait = session.tier_wait
                if (isinstance(wait, dict) and wait.get("warned")
                        and not wait.get("resolved")):
                    result.append(session)
            return tuple(result)

    def tier_waits_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE stage=? AND superseded=0 ORDER BY updated_at ASC",
                (PANEL_TIER_WAIT_STAGE,)).fetchall()
            due = []
            for row in rows:
                session = self._row_to_session(row)
                wait = session.tier_wait
                if (not isinstance(wait, dict) or wait.get("resolved")
                        or not wait.get("warned")):
                    continue
                try:
                    if float(wait.get("deadline_epoch") or 0) \
                            > moment.timestamp():
                        continue
                except (TypeError, ValueError):
                    continue
                due.append(session)
            return tuple(due)

    def tariff_selections_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE stage IN ('awaiting_duration', 'intake_preview') "
                "AND superseded=0 ORDER BY updated_at ASC").fetchall()
            due = []
            for row in rows:
                session = self._row_to_session(row)
                deadline = session.tariff_deadline_epoch
                try:
                    if deadline is None or int(deadline) > moment.timestamp():
                        continue
                except (TypeError, ValueError):
                    continue
                due.append(session)
            return tuple(due)

    def expire_tariff_selection(
            self, token: str, now: datetime | None = None
            ) -> PanelSession | None:
        moment = _as_utc(now) or self._now()
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.superseded \
                    or session.stage not in ("awaiting_duration",
                                             "intake_preview"):
                return None
            deadline = session.tariff_deadline_epoch
            try:
                if deadline is None or int(deadline) > moment.timestamp():
                    return None
            except (TypeError, ValueError):
                return None
            terminal = session.stage == "intake_preview"
            revision = int(session.revision or 0)
            session.stage = "cancelled" if terminal else "awaiting_content_confirm"
            session.superseded = bool(terminal)
            session.content_confirmed = False
            session.duration_seconds = 0
            session.tier_id = None
            session.tariff_deadline_epoch = None
            session.session_message_id = None
            session.window_lost = True
            session.updated_at = moment
            session.revision = revision + 1
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET stage=?, superseded=?, duration_seconds=0, "
                "session_message_id=NULL, reply_target_json=?, "
                "updated_at=?, revision=revision+1 "
                "WHERE token=? AND stage IN ('awaiting_duration', "
                "'intake_preview') AND revision=? AND superseded=0",
                (session.stage, 1 if terminal else 0,
                 json.dumps(_session_reply_blob(session),
                            ensure_ascii=False),
                 _epoch(moment), str(token), revision))
            self._conn.commit()
            return session if int(cursor.rowcount or 0) > 0 else None

    def resolve_tier_wait(self, token: str, now: datetime | None = None, *,
                          tier_id: str | None = None,
                          duration_seconds: int | None = None,
                          next_stage: str = PANEL_TIER_RESOLVING_STAGE
                          ) -> PanelSession | None:
        moment = _as_utc(now) or self._now()
        manual = tier_id is not None and duration_seconds is not None
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.superseded \
                    or session.stage != PANEL_TIER_WAIT_STAGE:
                return None
            wait = dict(session.tier_wait or {})
            if wait.get("resolved"):
                return None
            if not manual:
                try:
                    if float(wait.get("deadline_epoch") or 0) \
                            > moment.timestamp():
                        return None
                except (TypeError, ValueError):
                    return None
            chosen_tier = (str(tier_id) if manual
                           else str(wait.get("chosen_tier_id") or "") or None)
            try:
                chosen_duration = (int(duration_seconds) if manual
                                   else int(wait.get("chosen_duration_seconds")))
            except (TypeError, ValueError):
                return None
            if chosen_duration <= 0:
                return None
            revision = int(session.revision or 0)
            session.tier_id = chosen_tier or session.tier_id
            session.duration_seconds = chosen_duration
            session.tier_wait = {
                **wait,
                "resolved": "manual" if manual else "timeout",
                "resolved_at_epoch": int(moment.timestamp()),
                "winning_tier_id": chosen_tier or "",
                "winning_duration_seconds": chosen_duration,
            }
            session.stage = str(next_stage)
            session.updated_at = moment
            session.revision = revision + 1
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET stage=?, duration_seconds=?, reply_target_json=?, "
                "updated_at=?, revision=revision+1 "
                "WHERE token=? AND stage=? AND revision=? AND superseded=0",
                (str(next_stage), int(chosen_duration),
                 json.dumps(_session_reply_blob(session), ensure_ascii=False),
                 _epoch(moment), str(token), PANEL_TIER_WAIT_STAGE, revision))
            self._conn.commit()
            return session if int(cursor.rowcount or 0) > 0 else None

    def cancel_tier_wait(self, token: str,
                         now: datetime | None = None) -> PanelSession | None:
        moment = _as_utc(now) or self._now()
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.superseded \
                    or session.stage != PANEL_TIER_WAIT_STAGE:
                return None
            wait = dict(session.tier_wait or {})
            if wait.get("resolved"):
                return None
            revision = int(session.revision or 0)
            session.tier_wait = {
                **wait, "resolved": "cancel",
                "resolved_at_epoch": int(moment.timestamp()),
            }
            session.stage = "cancelled"
            session.updated_at = moment
            session.revision = revision + 1
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET stage='cancelled', reply_target_json=?, updated_at=?, "
                "revision=revision+1 "
                "WHERE token=? AND stage=? AND revision=? AND superseded=0",
                (json.dumps(_session_reply_blob(session), ensure_ascii=False),
                 _epoch(moment), str(token), PANEL_TIER_WAIT_STAGE, revision))
            self._conn.commit()
            return session if int(cursor.rowcount or 0) > 0 else None

    def stale_session_windows_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        """Cancelled/superseded checkout windows old enough to retire."""
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE session_message_id IS NOT NULL "
                "AND session_message_id > 0 "
                "AND stage <> 'done' "
                "AND (stage IN ('cancelled', 'expired') OR superseded = 1) "
                "ORDER BY updated_at ASC").fetchall()
            sessions = (self._row_to_session(row) for row in rows)
            return tuple(
                session for session in sessions
                if session.updated_at is not None
                and session.updated_at
                <= moment - self._ttl_for(session.chat_id)
                and _sweep_ready(session, moment))

    def claim_stale_session_window(self, token: str, message_id: int,
                                   now: datetime | None = None, *,
                                   lease_seconds: float = SWEEP_LEASE_SECONDS
                                   ) -> bool:
        """Atomically lease one unchanged cancelled/superseded window.

        The message id is only detached by
        :meth:`finish_session_window_retirement` after Telegram confirmed the
        outcome; a retryable failure keeps it for the next cycle.
        """
        moment = _as_utc(now) or self._now()
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            if session.stage == "done":
                return False
            if not (session.stage in ("cancelled", "expired")
                    or session.superseded):
                return False
            cutoff = _epoch(moment - self._ttl_for(session.chat_id))
            if session.updated_at is None \
                    or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if not _sweep_ready(session, moment):
                return False
            if session.sweep_lease_until is not None \
                    and session.sweep_lease_until > moment:
                return False
            session.sweep_lease_until = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET reply_target_json=?, revision=revision+1 "
                "WHERE token=? AND session_message_id=? AND updated_at<=? "
                "AND stage <> 'done' "
                "AND (stage IN ('cancelled', 'expired') OR superseded = 1)",
                (json.dumps(_session_reply_blob(session),
                            ensure_ascii=False),
                 str(token), int(message_id), cutoff))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    def expire_due_drafts(self, now: datetime | None = None
                          ) -> tuple[PanelSession, ...]:
        """Atomically move abandoned checkouts to terminal ``expired``."""
        moment = _as_utc(now) or self._now()
        expired: list[PanelSession] = []
        with self.atomic():
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE superseded=0 AND stage NOT IN "
                "('done','cancelled','expired','submitting','tier_resolving',"
                "'checkout_choice_applying')").fetchall()
            for row in rows:
                session = self._row_to_session(row)
                if not self._is_due_expired(session, moment):
                    continue
                cursor = self._conn.execute(
                    f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} SET stage='expired', "
                    "revision=revision+1, updated_at=? "
                    "WHERE token=? AND revision=? AND superseded=0 "
                    "AND stage <> 'expired'",
                    (_epoch(moment), session.token,
                     int(session.revision or 0)))
                if int(cursor.rowcount or 0) > 0:
                    session.stage = "expired"
                    session.revision = int(session.revision or 0) + 1
                    session.updated_at = moment
                    expired.append(session)
            self._conn.commit()
        return tuple(expired)

    def done_session_windows_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        """Old purchase/result confirmations whose keyboard may be retired."""
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE session_message_id IS NOT NULL "
                "AND session_message_id > 0 AND stage = 'done' "
                "ORDER BY updated_at ASC").fetchall()
            sessions = (self._row_to_session(row) for row in rows)
            return tuple(
                session for session in sessions
                if session.updated_at is not None
                and session.updated_at
                <= moment - self._ttl_for(session.chat_id)
                and _sweep_ready(session, moment))

    def claim_done_session_window(self, token: str, message_id: int,
                                  now: datetime | None = None, *,
                                  lease_seconds: float = SWEEP_LEASE_SECONDS
                                  ) -> bool:
        """Atomically lease a done card so its text is never reprocessed.

        The message id survives a retryable Telegram failure; only a confirmed
        keyboard removal (or a permanent error) detaches it.
        """
        moment = _as_utc(now) or self._now()
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            if session.stage != "done":
                return False
            cutoff = _epoch(moment - self._ttl_for(session.chat_id))
            if session.updated_at is None \
                    or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if not _sweep_ready(session, moment):
                return False
            if session.sweep_lease_until is not None \
                    and session.sweep_lease_until > moment:
                return False
            session.sweep_lease_until = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET reply_target_json=?, revision=revision+1 "
                "WHERE token=? AND session_message_id=? AND updated_at<=? "
                "AND stage = 'done'",
                (json.dumps(_session_reply_blob(session),
                            ensure_ascii=False),
                 str(token), int(message_id), cutoff))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    def defer_session_window(self, token: str, message_id: int,
                             not_before: datetime,
                             now: datetime | None = None) -> bool:
        """Keep the message id and retry it after ``not_before``.

        Called for retryable Telegram failures (FloodWait/RetryAfter, network,
        timeout).  The release lease is cleared so the next due cycle may take
        the row again; the durable draft (text/photo/receipt) is untouched.
        The terminal/due re-check refuses a row that a resume replaced or
        revived between the sweep snapshot and this write.
        """
        moment = _as_utc(now) or self._now()
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            cutoff = _epoch(moment - self._ttl_for(session.chat_id))
            if session.updated_at is None \
                    or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if not (session.stage in ("done", "cancelled", "expired")
                    or session.superseded):
                return False
            session.sweep_not_before = _as_utc(not_before)
            session.sweep_lease_until = None
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET reply_target_json=?, revision=revision+1 "
                "WHERE token=? AND session_message_id=? AND updated_at<=? "
                "AND (stage = 'done' OR stage = 'cancelled' "
                "OR superseded = 1)",
                (json.dumps(_session_reply_blob(session),
                            ensure_ascii=False),
                 str(token), int(message_id), cutoff))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    def finish_session_window_retirement(self, token: str,
                                         message_id: int) -> bool:
        """Detach a window id only after Telegram confirmed the outcome.

        Used for a removed keyboard, a deleted message, or a permanent error
        (message/chat gone, no rights): the row drops out of the sweep without
        an error storm, and the terminal draft stays as evidence.
        """
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or session.session_message_id is None:
                return False
            if int(session.session_message_id) != int(message_id):
                return False
            session.session_message_id = None
            session.window_lost = True
            session.sweep_not_before = None
            session.sweep_lease_until = None
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET session_message_id=NULL, reply_target_json=?, "
                "revision=revision+1 "
                "WHERE token=? AND session_message_id=?",
                (json.dumps(_session_reply_blob(session),
                            ensure_ascii=False),
                 str(token), int(message_id)))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    def stale_main_panels_due(
            self, now: datetime | None = None) -> tuple[PanelSession, ...]:
        """Terminal/superseded drafts with an orphaned bot offer panel."""
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE panel_message_id IS NOT NULL "
                "AND stage <> 'done' "
                "AND (stage = 'cancelled' OR superseded = 1) "
                "ORDER BY updated_at ASC").fetchall()
            result = []
            for row in rows:
                session = self._row_to_session(row)
                if session.updated_at is None \
                        or session.updated_at > moment - self._ttl_for(
                            session.chat_id):
                    continue
                if not session.panel_message_from_bot:
                    continue
                if session.panel_message_id is None \
                        or session.session_message_id \
                        == session.panel_message_id:
                    continue
                if self._main_window_points_to(
                        session.chat_id, session.user_id,
                        session.panel_message_id):
                    continue
                result.append(session)
            return tuple(result)

    def claim_stale_main_panel(self, token: str, message_id: int,
                               now: datetime | None = None) -> bool:
        """Atomically detach one orphaned bot offer panel pointer."""
        moment = _as_utc(now) or self._now()
        with self.atomic():
            session = self._fetch(str(token))
            if session is None or not session.panel_message_from_bot:
                return False
            if session.stage == "done":
                return False
            if not (session.stage in ("cancelled", "expired")
                    or session.superseded):
                return False
            if session.panel_message_id is None \
                    or int(session.panel_message_id) != int(message_id):
                return False
            if session.session_message_id == session.panel_message_id:
                return False
            cutoff = _epoch(moment - self._ttl_for(session.chat_id))
            if session.updated_at is None \
                    or session.updated_at > \
                    moment - self._ttl_for(session.chat_id):
                return False
            if self._main_window_points_to(
                    session.chat_id, session.user_id, message_id):
                return False
            cursor = self._conn.execute(
                f"UPDATE {SHOP_PANEL_DRAFTS_TABLE} "
                "SET panel_message_id=NULL, revision=revision+1 "
                "WHERE token=? AND panel_message_id=? AND updated_at<=? "
                "AND stage <> 'done' "
                "AND (stage = 'cancelled' OR superseded = 1)",
                (str(token), int(message_id), cutoff))
            self._conn.commit()
            return int(cursor.rowcount or 0) > 0

    @staticmethod
    def _row_to_delivery(row) -> WindowDelivery:
        keys = row.keys()
        def _val(name, default=None):
            return row[name] if name in keys else default
        return WindowDelivery(
            id=int(row["id"]), logical_window=str(row["logical_window"]),
            generation=int(row["generation"] or 1),
            state_version=int(row["state_version"] or 1),
            purpose=str(row["purpose"]),
            source_chat_id=int(row["source_chat_id"]),
            source_thread_id=(int(row["source_thread_id"])
                              if row["source_thread_id"] is not None else None),
            owner_user_id=int(row["owner_user_id"]),
            recipient_user_id=int(row["recipient_user_id"]),
            recipient_role=str(row["recipient_role"] or "buyer"),
            transport=str(row["transport"]),
            delivery_chat_id=int(row["delivery_chat_id"]),
            telegram_message_id=(int(row["telegram_message_id"])
                                 if row["telegram_message_id"] is not None
                                 else None),
            ephemeral_message_id=(int(row["ephemeral_message_id"])
                                  if row["ephemeral_message_id"] is not None
                                  else None),
            delete_due_at=_moment(row["delete_due_at"]),
            expires_at=_moment(row["expires_at"]),
            cleanup_state=str(row["cleanup_state"] or "active"),
            retry_after=(int(row["retry_after"])
                         if row["retry_after"] is not None else None),
            sweep_not_before=_moment(_val("sweep_not_before")),
            sweep_lease_until=_moment(_val("sweep_lease_until")),
            created_at=_moment(row["created_at"]),
            updated_at=_moment(row["updated_at"]))

    @staticmethod
    def _row_to_link(row) -> WindowLink:
        return WindowLink(
            token=str(row["token"]), owner_user_id=int(row["owner_user_id"]),
            source_chat_id=int(row["source_chat_id"]),
            source_thread_id=(int(row["source_thread_id"])
                              if row["source_thread_id"] is not None else None),
            session_token=str(row["session_token"] or ""),
            generation=int(row["generation"] or 1),
            expires_at=_moment(row["expires_at"]),
            consumed_at=_moment(row["consumed_at"]),
            created_at=_moment(row["created_at"]))

    def register_delivery(self, delivery: WindowDelivery) -> WindowDelivery:
        with self.atomic():
            now = self._now()
            created = delivery.created_at or now
            updated = delivery.updated_at or now
            cursor = self._conn.execute(
                f"INSERT INTO {SHOP_WINDOW_DELIVERIES_TABLE} "
                "(logical_window, generation, state_version, purpose, "
                "source_chat_id, source_thread_id, owner_user_id, "
                "recipient_user_id, recipient_role, transport, "
                "delivery_chat_id, telegram_message_id, ephemeral_message_id, "
                "delete_due_at, expires_at, cleanup_state, retry_after, "
                "sweep_not_before, sweep_lease_until, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "?, ?, ?, ?)",
                (delivery.logical_window, int(delivery.generation or 1),
                 int(delivery.state_version or 1), delivery.purpose,
                 int(delivery.source_chat_id),
                 (int(delivery.source_thread_id)
                  if delivery.source_thread_id is not None else None),
                 int(delivery.owner_user_id), int(delivery.recipient_user_id),
                 delivery.recipient_role, delivery.transport,
                 int(delivery.delivery_chat_id),
                 delivery.telegram_message_id, delivery.ephemeral_message_id,
                 _epoch(delivery.delete_due_at),
                 _epoch(delivery.expires_at),
                 delivery.cleanup_state or "active",
                 delivery.retry_after, _epoch(delivery.sweep_not_before),
                 _epoch(delivery.sweep_lease_until),
                 _epoch(created), _epoch(updated)))
            self._conn.commit()
            new_id = int(cursor.lastrowid)
        row = self.get_delivery(new_id)
        assert row is not None
        return row

    def update_delivery(self, delivery_id: int, **fields) -> WindowDelivery | None:
        with self.atomic():
            existing = self.get_delivery(delivery_id)
            if existing is None:
                return None
            for key, value in fields.items():
                if hasattr(existing, key) and key not in ("id",):
                    setattr(existing, key, value)
            existing.updated_at = self._now()
            self._conn.execute(
                f"UPDATE {SHOP_WINDOW_DELIVERIES_TABLE} SET "
                "generation=?, state_version=?, purpose=?, source_chat_id=?, "
                "source_thread_id=?, owner_user_id=?, recipient_user_id=?, "
                "recipient_role=?, transport=?, delivery_chat_id=?, "
                "telegram_message_id=?, ephemeral_message_id=?, "
                "delete_due_at=?, expires_at=?, cleanup_state=?, "
                "retry_after=?, sweep_not_before=?, sweep_lease_until=?, "
                "updated_at=? WHERE id=?",
                (int(existing.generation or 1),
                 int(existing.state_version or 1), existing.purpose,
                 int(existing.source_chat_id),
                 (int(existing.source_thread_id)
                  if existing.source_thread_id is not None else None),
                 int(existing.owner_user_id),
                 int(existing.recipient_user_id), existing.recipient_role,
                 existing.transport, int(existing.delivery_chat_id),
                 existing.telegram_message_id,
                 existing.ephemeral_message_id,
                 _epoch(existing.delete_due_at),
                 _epoch(existing.expires_at), existing.cleanup_state,
                 existing.retry_after,
                 _epoch(existing.sweep_not_before),
                 _epoch(existing.sweep_lease_until),
                 _epoch(existing.updated_at), int(delivery_id)))
            self._conn.commit()
        return self.get_delivery(delivery_id)

    def get_delivery(self, delivery_id: int) -> WindowDelivery | None:
        with self._lock:
            row = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} WHERE id=?",
                (int(delivery_id),)).fetchone()
            return self._row_to_delivery(row) if row is not None else None

    def active_deliveries(self, logical_window: str, *,
                          purpose: str | None = None,
                          recipient_role: str | None = None
                          ) -> tuple[WindowDelivery, ...]:
        with self._lock:
            sql = (f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                   "WHERE logical_window=? AND cleanup_state IN "
                   "('active','retry')")
            params: list = [str(logical_window)]
            if purpose is not None:
                sql += " AND purpose=?"
                params.append(str(purpose))
            if recipient_role is not None:
                sql += " AND recipient_role=?"
                params.append(str(recipient_role))
            sql += " ORDER BY id ASC"
            rows = self._conn.execute(sql, params).fetchall()
            return tuple(self._row_to_delivery(row) for row in rows)

    def logical_deliveries(self, logical_window: str
                           ) -> tuple[WindowDelivery, ...]:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                "WHERE logical_window=? ORDER BY id ASC",
                (str(logical_window),)).fetchall()
            return tuple(self._row_to_delivery(row) for row in rows)

    def next_delivery_deadline(self, now: datetime | None = None
                               ) -> datetime | None:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                "WHERE cleanup_state NOT IN "
                "('deleted','already_gone','keyboard_removed','unavailable',"
                "'superseded')").fetchall()
            values: list[datetime] = []
            for raw in rows:
                row = self._row_to_delivery(raw)
                if row.cleanup_state in ("delete_requested", "retry"):
                    when = row.sweep_not_before or row.delete_due_at
                    if when is not None:
                        values.append(when)
                elif row.cleanup_state == "active" \
                        and row.expires_at is not None:
                    when = row.sweep_not_before or row.expires_at
                    values.append(when)
            return min(values) if values else None

    def active_observer_deliveries(self) -> tuple[WindowDelivery, ...]:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                "WHERE purpose='observer' AND recipient_role='observer' "
                "AND cleanup_state IN ('active','retry') ORDER BY id ASC"
            ).fetchall()
            return tuple(self._row_to_delivery(row) for row in rows)

    def active_owner_private_deliveries(self, recipient_user_id: int
                                        ) -> tuple[WindowDelivery, ...]:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                "WHERE recipient_role='buyer' AND transport='private' "
                "AND recipient_user_id=? AND cleanup_state IN "
                "('active','retry') ORDER BY id ASC",
                (int(recipient_user_id),)).fetchall()
            return tuple(self._row_to_delivery(row) for row in rows)

    def active_links(self, owner_user_id: int,
                     now: datetime | None = None) -> tuple[WindowLink, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_LINKS_TABLE} "
                "WHERE owner_user_id=? "
                "AND (consumed_at IS NULL OR consumed_at = 0) "
                "AND expires_at > ? ORDER BY created_at DESC, rowid DESC",
                (int(owner_user_id), _epoch(moment))).fetchall()
            return tuple(self._row_to_link(row) for row in rows)

    def active_sessions_for_user(self, user_id: int,
                                 now: datetime | None = None
                                 ) -> tuple[PanelSession, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._read_conn.execute(
                f"SELECT * FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE user_id=? AND superseded=0 "
                "AND stage NOT IN ('done','cancelled','expired') "
                "ORDER BY updated_at DESC, token ASC",
                (int(user_id),)).fetchall()
            out: list[PanelSession] = []
            for row in rows:
                session = self._row_to_session(row)
                deadline = self._effective_deadline(session)
                if deadline is not None and deadline <= moment:
                    continue
                out.append(session)
            return tuple(out)

    def latest_active_link(self, owner_user_id: int,
                           now: datetime | None = None) -> WindowLink | None:
        active = self.active_links(owner_user_id, now=now)
        return active[0] if active else None

    def delivery_by_event(self, *, delivery_chat_id: int,
                          telegram_message_id: int | None = None,
                          ephemeral_message_id: int | None = None,
                          recipient_user_id: int | None = None
                          ) -> WindowDelivery | None:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                "WHERE delivery_chat_id=? AND cleanup_state IN "
                "('active','retry')",
                (int(delivery_chat_id),)).fetchall()
            matches: list[WindowDelivery] = []
            moment = self._now()
            for row in rows:
                row_obj = self._row_to_delivery(row)
                if recipient_user_id is not None and int(
                        row_obj.recipient_user_id) != int(recipient_user_id):
                    continue
                if row_obj.transport == "ephemeral":
                    if (ephemeral_message_id is None
                            or not row_obj.ephemeral_message_id
                            or int(row_obj.ephemeral_message_id) != int(
                                ephemeral_message_id)):
                        continue
                else:
                    if (telegram_message_id is None
                            or not row_obj.telegram_message_id
                            or int(row_obj.telegram_message_id) != int(
                                telegram_message_id)):
                        continue
                matches.append(row_obj)
            if not matches:
                return None
            live = [row for row in matches
                    if row.expires_at is None or row.expires_at > moment]
            if len(live) == 1:
                return live[0]
            if len(live) > 1:
                return None
            return matches[0] if len(matches) == 1 else None

    def event_deliveries(self, *, delivery_chat_id: int,
                         telegram_message_id: int | None = None,
                         ephemeral_message_id: int | None = None,
                         recipient_user_id: int | None = None
                         ) -> tuple[WindowDelivery, ...]:
        """All historical bindings for one Telegram message surface.

        Used only to answer a stale callback after cleanup: a deleted/revoked
        delivery row must remain recognizable so an old button cannot become
        usable again when the active lookup no longer returns it.
        """
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                "WHERE delivery_chat_id=? ORDER BY id DESC",
                (int(delivery_chat_id),)).fetchall()
            matches: list[WindowDelivery] = []
            for row in rows:
                row_obj = self._row_to_delivery(row)
                if recipient_user_id is not None and int(
                        row_obj.recipient_user_id) != int(recipient_user_id):
                    continue
                if row_obj.transport == "ephemeral":
                    if (ephemeral_message_id is None
                            or not row_obj.ephemeral_message_id
                            or int(row_obj.ephemeral_message_id) != int(
                                ephemeral_message_id)):
                        continue
                else:
                    if (telegram_message_id is None
                            or not row_obj.telegram_message_id
                            or int(row_obj.telegram_message_id) != int(
                                telegram_message_id)):
                        continue
                matches.append(row_obj)
            return tuple(matches)

    def revoke_deliveries(self, logical_window: str, *,
                          keep_generation: int | None = None,
                          now: datetime | None = None
                          ) -> tuple[WindowDelivery, ...]:
        moment = _as_utc(now) or self._now()
        with self.atomic():
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                "WHERE logical_window=? AND cleanup_state IN "
                "('active','retry')",
                (str(logical_window),)).fetchall()
            changed = []
            for raw in rows:
                row = self._row_to_delivery(raw)
                if keep_generation is not None \
                        and int(row.generation) == int(keep_generation):
                    continue
                self._conn.execute(
                    f"UPDATE {SHOP_WINDOW_DELIVERIES_TABLE} SET "
                    "cleanup_state='delete_requested', "
                    "delete_due_at=?, updated_at=? WHERE id=?",
                    (_epoch(moment), _epoch(moment), int(row.id)))
                row.cleanup_state = "delete_requested"
                row.delete_due_at = moment
                row.updated_at = moment
                changed.append(row)
            self._conn.commit()
            return tuple(changed)

    def due_deliveries(self, now: datetime | None = None
                       ) -> tuple[WindowDelivery, ...]:
        moment = _as_utc(now) or self._now()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_DELIVERIES_TABLE} "
                "WHERE cleanup_state NOT IN "
                "('deleted','already_gone','keyboard_removed','unavailable',"
                "'superseded') ORDER BY id ASC").fetchall()
            out: list[WindowDelivery] = []
            for raw in rows:
                row = self._row_to_delivery(raw)
                if row.sweep_lease_until is not None \
                        and row.sweep_lease_until > moment:
                    continue
                if row.sweep_not_before is not None \
                        and row.sweep_not_before > moment:
                    continue
                due = False
                if row.cleanup_state in ("delete_requested", "retry"):
                    due = (row.delete_due_at is None
                           or row.delete_due_at <= moment)
                elif row.cleanup_state == "active":
                    if row.expires_at is not None and row.expires_at <= moment:
                        due = True
                if due:
                    out.append(row)
            return tuple(out)

    def claim_delivery_cleanup(self, delivery_id: int,
                               now: datetime | None = None, *,
                               lease_seconds: float = SWEEP_LEASE_SECONDS
                               ) -> WindowDelivery | None:
        moment = _as_utc(now) or self._now()
        with self.atomic():
            row = self.get_delivery(delivery_id)
            if row is None or row.cleanup_state in (
                    "deleted", "already_gone", "keyboard_removed",
                    "unavailable", "superseded"):
                return None
            retry_at = moment + timedelta(
                seconds=max(1.0, float(lease_seconds)))
            self._conn.execute(
                f"UPDATE {SHOP_WINDOW_DELIVERIES_TABLE} SET "
                "sweep_lease_until=?, updated_at=? WHERE id=?",
                (_epoch(retry_at), _epoch(moment), int(delivery_id)))
            self._conn.commit()
        row.sweep_lease_until = retry_at
        return row

    def keep_link(self, link: WindowLink) -> WindowLink:
        with self.atomic():
            now = self._now()
            created = link.created_at or now
            # An unconsumed link stores SQL NULL (not the epoch-0 sentinel):
            # ``consumed_at = 0`` only survives for legacy rows.
            consumed_epoch = (_epoch(link.consumed_at)
                              if link.consumed_at is not None else None)
            self._conn.execute(
                f"INSERT OR REPLACE INTO {SHOP_WINDOW_LINKS_TABLE} "
                "(token, owner_user_id, source_chat_id, source_thread_id, "
                "session_token, generation, expires_at, consumed_at, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (link.token, int(link.owner_user_id),
                 int(link.source_chat_id),
                 (int(link.source_thread_id)
                  if link.source_thread_id is not None else None),
                 str(link.session_token or ""), int(link.generation or 1),
                 _epoch(link.expires_at), consumed_epoch,
                 _epoch(created)))
            self._conn.commit()
        return self.get_link(link.token) or link

    def get_link(self, token: str) -> WindowLink | None:
        with self._lock:
            row = self._conn.execute(
                f"SELECT * FROM {SHOP_WINDOW_LINKS_TABLE} WHERE token=?",
                (str(token or ""),)).fetchone()
            return self._row_to_link(row) if row is not None else None

    def consume_link(self, token: str, *, owner_user_id: int,
                     now: datetime | None = None) -> WindowLink | None:
        moment = _as_utc(now) or self._now()
        with self.atomic():
            row = self.get_link(token)
            if row is None or int(row.owner_user_id) != int(owner_user_id):
                return None
            if row.consumed_at is not None:
                return None
            if row.expires_at is not None and row.expires_at <= moment:
                return None
            cursor = self._conn.execute(
                f"UPDATE {SHOP_WINDOW_LINKS_TABLE} SET consumed_at=? "
                "WHERE token=? AND owner_user_id=? "
                "AND (consumed_at IS NULL OR consumed_at = 0)",
                (_epoch(moment), str(token), int(owner_user_id)))
            if int(cursor.rowcount or 0) <= 0:
                return None
            self._conn.commit()
            row.consumed_at = moment
            return row

    def clear(self) -> None:
        with self.atomic():
            self._conn.execute(f"DELETE FROM {SHOP_PANEL_DRAFTS_TABLE}")
            self._conn.execute(f"DELETE FROM {SHOP_PANEL_WINDOWS_TABLE}")
            self._conn.execute(f"DELETE FROM {SHOP_WINDOW_DELIVERIES_TABLE}")
            self._conn.execute(f"DELETE FROM {SHOP_WINDOW_LINKS_TABLE}")
            self._conn.commit()


__all__ = [
    "ACTIVE_STAGES",
    "DEFAULT_PANEL_TIER_WAIT_SECONDS",
    "DEFAULT_PANEL_WINDOW_TTL_SECONDS",
    "PANEL_SESSION_TTL",
    "PANEL_TIER_RESOLVING_STAGE",
    "PANEL_TIER_WAIT_STAGE",
    "PANEL_WINDOW_TTL",
    "PanelSession",
    "PanelWindow",
    "WindowDelivery",
    "WindowLink",
    "RECOVERABLE_STAGES",
    "SessionStore",
    "SQLitePanelDraftStore",
    "active_checkout_processing_tokens",
    "begin_checkout_processing",
    "clear_checkout_processing",
    "finish_checkout_processing",
    "resolve_panel_session_ttl",
    "resolve_panel_tier_wait_seconds",
    "resolve_panel_window_ttl",
    "SHOP_PANEL_DRAFTS_DDL",
    "SHOP_PANEL_DRAFTS_MIGRATION_STEP_NAME",
    "SHOP_PANEL_DRAFTS_REPAIR_ACTIVE_SQL",
    "SHOP_PANEL_DRAFTS_SCHEMA_VERSION",
    "SHOP_PANEL_DRAFTS_SINGLE_ACTIVE_DDL",
    "SHOP_PANEL_DRAFTS_TABLE",
    "SHOP_PANEL_WINDOWS_DDL",
    "SHOP_PANEL_WINDOWS_MIGRATION_STEP_NAME",
    "SHOP_PANEL_WINDOWS_SCHEMA_VERSION",
    "SHOP_PANEL_WINDOWS_TABLE",
    "SHOP_WINDOW_DELIVERIES_DDL",
    "SHOP_WINDOW_DELIVERIES_MIGRATION_STEP_NAME",
    "SHOP_WINDOW_DELIVERIES_SCHEMA_VERSION",
    "SHOP_WINDOW_DELIVERIES_TABLE",
    "SHOP_WINDOW_LINKS_TABLE",
    "SWEEP_LEASE_SECONDS",
    "TERMINAL_STAGES",
]
