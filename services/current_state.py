"""CURRENT-STATE-AWARENESS-01 — read-only composition of existing registries.

This module is **not** a store, scheduler, registry, cache or second executor.
It answers one question — "what does the bot actually have active right now?" —
by reading the durable sources that already own those facts:

* ``action_directives`` — pending/scheduled/periodic/indefinite obligations
  (through the existing ``obligations_admin`` read model);
* ``obligation_effects`` — applied/unknown external moderation effects
  (mute/ban) written by the moderation executor;
* ``shop_orders`` + ``shop_service_claims`` — actually active services and
  deferred/pending orders (a paid order is not automatically an active service);
* ``shop_votes`` — open/finalizing votes and approved/executing votes pending
  execution (pending execution is not an active external effect);
* ``chat_params`` personality overlay — a purchased temporary Core (chat-wide or
  the current viewer's own participant overlay);
* Telegram ``getChatMember`` — the **actual** external restriction state.

Separations required by the owner source (§8/§9):

* recorded obligation vs scheduled action vs actual external effect vs
  historical operation are distinct facts and are reported separately;
* remaining time is computed deterministically here from the authoritative
  ``expires_at``/``logical_end`` and the current instant — never by an LLM;
* an unavailable source is reported as unavailable, never as "none";
* the actual Telegram state wins for a question about a real restriction;
  a mismatch with the internal journal is surfaced, not hidden.

The module performs **no writes**: it never buys, applies, resumes, lifts or
cancels anything.  Callers that need to mutate keep using the owning services.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

logger = logging.getLogger(__name__)

#: Moderation capabilities that map to a durable participant restriction.
RESTRICTION_CAPABILITIES = ("mute", "ban")

#: Internal source codes reused by the tool result / compact block.
SOURCE_OK = "ok"
SOURCE_UNAVAILABLE = "unavailable"
SOURCE_UNKNOWN = "unknown"


def now_ts(now: float | int | None = None) -> int:
    return int(now if now is not None else time.time())


def remaining_seconds(expires_at: Any, now: float | int | None = None) -> int | None:
    """Deterministic remaining time; ``None`` only for an indefinite/absent end."""
    end = _int_or_none(expires_at)
    if end is None:
        return None
    return max(0, end - now_ts(now))


def format_duration(seconds: Any) -> str:
    """Human remaining duration from an exact number of seconds (code, not LLM)."""
    value = _int_or_none(seconds)
    if value is None:
        return ""
    value = max(0, int(value))
    if value == 0:
        return "0 мин"
    days, rem = divmod(value, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    parts: list[str] = []
    if days:
        parts.append(f"{days} дн")
    if hours:
        parts.append(f"{hours} ч")
    if minutes and not days:
        parts.append(f"{minutes} мин")
    if not parts:
        parts.append("меньше минуты")
    return " ".join(parts)


def _zone(name: Any):
    text = str(name or "").strip()
    if not text:
        return timezone.utc
    try:
        import zoneinfo
        return zoneinfo.ZoneInfo(text)
    except Exception:      # noqa: BLE001 — unknown zone = honest UTC
        try:
            return datetime.now().astimezone().tzinfo or timezone.utc
        except Exception:      # pragma: no cover - defensive
            return timezone.utc


def format_clock(ts: Any, tz_name: Any = "") -> str:
    """Absolute instant in the chat zone (or UTC) — never a fake local guess."""
    value = _int_or_none(ts)
    if value is None:
        return ""
    zone = _zone(tz_name)
    try:
        moment = datetime.fromtimestamp(value, tz=timezone.utc).astimezone(zone)
    except (OverflowError, OSError, ValueError):
        return ""
    label = str(getattr(zone, "key", "") or "")
    stamp = moment.strftime("%d.%m %H:%M")
    if label and label != "UTC":
        return f"{stamp} {label}"
    return f"{stamp} UTC"


def end_fact(expires_at: Any, *, indefinite: bool, now: float | int | None = None,
             tz_name: Any = "") -> dict[str, Any]:
    """Structured, deterministic end fact shared by context and tool output."""
    moment = now_ts(now)
    if bool(indefinite):
        return {"indefinite": True, "expires_at": None, "remaining_seconds": None,
                "remaining_label": "", "end_label": "бессрочно",
                "end_clock": ""}
    end = _int_or_none(expires_at)
    if end is None:
        # A missing end for a non-indefinite term is not "forever": report it
        # honestly as an unknown end instead of inventing permanence.
        return {"indefinite": False, "expires_at": None, "remaining_seconds": None,
                "remaining_label": "", "end_label": "",
                "end_clock": "", "unknown_end": True}
    remaining = max(0, end - moment)
    return {
        "indefinite": False,
        "expires_at": end,
        "remaining_seconds": remaining,
        "remaining_label": format_duration(remaining),
        "end_label": ("истёк" if remaining == 0 else
                      f"до {format_clock(end, tz_name)}"),
        "end_clock": format_clock(end, tz_name),
    }


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _conn_of(db):
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None and hasattr(db, "execute"):
        conn = db
    return conn if hasattr(conn, "execute") else None


def _row_value(row: Any, key: str, default: Any = None) -> Any:
    if row is None:
        return default
    try:
        keys = row.keys()
    except AttributeError:
        keys = ()
    if keys and key not in keys:
        return default
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


def _json_load(raw: Any, default: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _missing_schema(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "no such table" in text or "no such column" in text


@dataclass(frozen=True)
class ActiveEffect:
    capability: str
    target_user_id: int | None
    state: str
    end: dict[str, Any] = field(default_factory=dict)
    source: str = "recorded"
    applied_at: int | None = None
    effect_key: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "capability": self.capability,
            "target_user_id": self.target_user_id,
            "state": self.state,
            "source": self.source,
            "applied_at": self.applied_at,
            **self.end,
        }


@dataclass(frozen=True)
class ActiveVote:
    vote_id: str
    kind: str
    state: str
    question: str
    closes_at: int | None
    end: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"vote_id": self.vote_id, "kind": self.kind, "state": self.state,
                "question": self.question, **self.end}


@dataclass(frozen=True)
class ActiveObligation:
    directive_id: str
    label: str
    description: str
    target_label: str
    state: str
    recurrence_label: str
    next_run_ts: int | None
    end: dict[str, Any] = field(default_factory=dict)
    run_count: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "directive_id": self.directive_id,
            "label": self.label,
            "description": self.description,
            "target": self.target_label,
            "state": self.state,
            "recurrence": self.recurrence_label,
            "next_run_ts": self.next_run_ts,
            "next_run_clock": format_clock(self.next_run_ts),
            "run_count": int(self.run_count),
            **self.end,
        }


@dataclass
class StateSummary:
    chat_id: int
    now: int
    effects: list[ActiveEffect] = field(default_factory=list)
    votes: list[ActiveVote] = field(default_factory=list)
    obligations: list[ActiveObligation] = field(default_factory=list)
    personality: dict[str, Any] | None = None
    personality_participant: dict[str, Any] | None = None
    services: list[ActiveService] = field(default_factory=list)
    pending_execution: list[dict[str, Any]] = field(default_factory=list)
    refunds: list[dict[str, Any]] = field(default_factory=list)
    sources: dict[str, str] = field(default_factory=dict)
    #: False when the caller did not supply a readable store handle (test
    #: double / pre-DB path). Unavailable sections are then not surfaced as a
    #: warning in the shared context; the addressed tool still reports them.
    connected: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "chat_id": self.chat_id,
            "now": self.now,
            "effects": [item.as_dict() for item in self.effects],
            "votes": [item.as_dict() for item in self.votes],
            "obligations": [item.as_dict() for item in self.obligations],
            "personality": self.personality,
            "personality_participant": self.personality_participant,
            "services": [item.as_dict() for item in self.services],
            "pending_execution": list(self.pending_execution),
            "refunds": list(self.refunds),
            "sources": dict(self.sources),
        }

    @property
    def active_services(self) -> list[ActiveService]:
        return [item for item in self.services if item.phase == "active"]

    @property
    def pending_services(self) -> list[ActiveService]:
        return [item for item in self.services if item.phase == "pending"]

    @property
    def has_active(self) -> bool:
        return bool(self.effects or self.votes or self.obligations
                    or self.personality or self.personality_participant
                    or self.services or self.pending_execution
                    or self.refunds)

    @property
    def unavailable_sections(self) -> list[str]:
        return [key for key, value in self.sources.items()
                if value == SOURCE_UNAVAILABLE]

    @property
    def coverage_gaps(self) -> list[str]:
        """Unavailable sources that must be surfaced as a real coverage gap."""
        return self.unavailable_sections if self.connected else []


# ---------------------------------------------------------------------------
# registry readers (read-only; each returns [] on a missing schema)
# ---------------------------------------------------------------------------


async def read_active_effects(db, *, chat_id: int, now: float | int | None = None,
                              tz_name: Any = "") -> tuple[list[ActiveEffect], str]:
    """Applied/unknown mute/ban rows of one chat from the effect journal."""
    conn = _conn_of(db)
    if conn is None:
        return [], SOURCE_UNAVAILABLE
    prefix = "moderation:%d:" % int(chat_id)
    try:
        cursor = await conn.execute(
            "SELECT effect_key, resource_key, effect_kind, state, desired_json, "
            "expected_until, applied_at, updated_at FROM obligation_effects "
            "WHERE resource_key LIKE ? AND state IN ('applied','unknown') "
            "ORDER BY updated_at ASC",
            (prefix + "%",))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001 — pre-v62 schemas are a no-op
        if _missing_schema(exc):
            return [], SOURCE_UNAVAILABLE
        raise
    moment = now_ts(now)
    latest: dict[tuple[str, int | None], ActiveEffect] = {}
    for row in rows:
        capability = str(_row_value(row, "effect_kind") or "")
        if capability not in RESTRICTION_CAPABILITIES:
            continue
        desired = _json_load(_row_value(row, "desired_json"), {})
        if not isinstance(desired, Mapping):
            desired = {}
        target = _int_or_none(desired.get("target_user_id"))
        if target is None:
            parts = str(_row_value(row, "resource_key") or "").split(":")
            # moderation:<chat>:<uid>:<capability>
            if len(parts) >= 4 and parts[0] == "moderation":
                target = _int_or_none(parts[2])
        if target is None:
            continue
        indefinite = bool(desired.get("indefinite"))
        logical_end = _int_or_none(desired.get("logical_end"))
        expected = _int_or_none(_row_value(row, "expected_until"))
        candidates = [value for value in (expected, logical_end) if value]
        end_ts = max(candidates) if candidates else None
        end = end_fact(end_ts, indefinite=indefinite, now=moment,
                       tz_name=tz_name)
        active = indefinite or (end.get("expires_at") is not None
                                and int(end["expires_at"]) > moment)
        if not active:
            continue
        effect = ActiveEffect(
            capability=capability, target_user_id=target,
            state=str(_row_value(row, "state") or ""), end=end,
            applied_at=_int_or_none(_row_value(row, "applied_at")),
            effect_key=str(_row_value(row, "effect_key") or ""))
        latest[(capability, target)] = effect
    ordered = sorted(
        latest.values(),
        key=lambda item: ((item.applied_at or 0), item.target_user_id or 0))
    return ordered, SOURCE_OK


async def read_open_votes(db, *, chat_id: int, now: float | int | None = None,
                          tz_name: Any = "") -> tuple[list[ActiveVote], str]:
    """Open/finalizing votes of one chat (same ``shop_votes`` table)."""
    conn = _conn_of(db)
    if conn is None:
        return [], SOURCE_UNAVAILABLE
    try:
        from services import shop_votes as votes
        states = (votes.VOTE_PUBLISHING, votes.VOTE_OPEN, votes.VOTE_FINALIZING)
    except Exception:      # pragma: no cover - defensive
        states = ("publishing", "open", "finalizing")
    placeholders = ",".join("?" for _ in states)
    try:
        cursor = await conn.execute(
            "SELECT vote_id, kind, state, question, closes_at FROM shop_votes "
            f"WHERE chat_id=? AND state IN ({placeholders}) "
            "ORDER BY created_at, vote_id",
            (int(chat_id), *states))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001
        if _missing_schema(exc):
            return [], SOURCE_UNAVAILABLE
        raise
    moment = now_ts(now)
    result: list[ActiveVote] = []
    for row in rows:
        closes = _int_or_none(_row_value(row, "closes_at"))
        end = end_fact(closes, indefinite=False, now=moment, tz_name=tz_name)
        result.append(ActiveVote(
            vote_id=str(_row_value(row, "vote_id") or ""),
            kind=str(_row_value(row, "kind") or ""),
            state=str(_row_value(row, "state") or ""),
            question=str(_row_value(row, "question") or ""),
            closes_at=closes, end=end))
    return result, SOURCE_OK


async def read_active_obligations(db, *, chat_id: int,
                                  now: float | int | None = None,
                                  like_filter: str = "",
                                  ) -> tuple[list[ActiveObligation], str]:
    """Live obligations of one chat via the existing admin read model."""
    try:
        from services import obligations_admin as admin
    except Exception:      # pragma: no cover - defensive
        return [], SOURCE_UNAVAILABLE
    if db is None:
        return [], SOURCE_UNAVAILABLE
    try:
        entries, note = await admin.list_obligations(
            db, chat_id=int(chat_id), include_global=True)
    except Exception:      # noqa: BLE001 — unknown, never a fake empty
        logger.warning("[current-state] obligations read failed | chat=%s",
                       chat_id, exc_info=True)
        return [], SOURCE_UNAVAILABLE
    if str(note or "").strip():
        # `obligations_admin` catches store errors and returns a human note; a
        # non-empty note means the store did not answer. Never present that as
        # an empty (proven-none) list.
        logger.warning("[current-state] obligations unavailable | chat=%s",
                       chat_id)
        return [], SOURCE_UNAVAILABLE
    needle = str(like_filter or "").strip().casefold()
    result: list[ActiveObligation] = []
    for entry in entries:
        if not getattr(entry, "live", False):
            continue
        if needle and needle not in (
                f"{entry.description} {entry.source_text} "
                f"{entry.target_label}").casefold():
            continue
        result.append(ActiveObligation(
            directive_id=str(entry.directive_id or ""),
            label=str(entry.kind_label or ""),
            description=str(entry.description or ""),
            target_label=str(entry.target_label or ""),
            state=str(entry.state_label or ""),
            recurrence_label=str(entry.recurrence_label or ""),
            next_run_ts=_int_or_none(entry.next_run_ts),
            end=end_fact(entry.end_ts, indefinite=bool(entry.indefinite),
                         now=now),
            run_count=int(getattr(entry, "run_count", 0) or 0)))
    return result, SOURCE_OK


async def read_obligation_history(db, *, chat_id: int, now: float | int | None = None
                                  ) -> tuple[list[dict[str, Any]], str]:
    """Finished/cancelled/failed obligations of one chat (history view)."""
    try:
        from services import managed_directives as md
        from services import obligations_admin as admin
    except Exception:      # pragma: no cover - defensive
        return [], SOURCE_UNAVAILABLE
    if db is None:
        return [], SOURCE_UNAVAILABLE
    try:
        rows = await md.list_terminal_for_chat(
            db, chat_id=int(chat_id), since=0, include_global=True)
    except Exception:      # noqa: BLE001 — unknown, never a fake empty
        logger.warning("[current-state] history read failed | chat=%s",
                       chat_id, exc_info=True)
        return [], SOURCE_UNAVAILABLE
    history: list[dict[str, Any]] = []
    for directive in rows:
        entry = admin.entry_from_directive(directive)
        if getattr(entry, "live", False):
            continue
        history.append({
            "directive_id": str(entry.directive_id or ""),
            "label": str(entry.kind_label or ""),
            "description": str(entry.description or ""),
            "target": str(entry.target_label or ""),
            "state": str(entry.state_label or ""),
            "created_ts": _int_or_none(entry.created_ts),
            "end_ts": _int_or_none(entry.end_ts),
            "indefinite": bool(entry.indefinite),
        })
    return history, SOURCE_OK


async def read_active_personality(chat_id: int, *, now: float | int | None = None,
                                  user_id: int | None = None,
                                  tz_name: Any = "") -> dict[str, Any] | None:
    """Purchased temporary Core (chat-wide or participant-scoped), read-only."""
    try:
        from services import chat_params
        from services.shop_personality_session import (
            PERSONALITY_OVERRIDE_KEY, active_personality, core_text_of,
            personality_user_key)
    except Exception:      # pragma: no cover - defensive
        return None
    key = (personality_user_key(int(user_id)) if user_id is not None
           else PERSONALITY_OVERRIDE_KEY)
    try:
        raw = await chat_params.get_chat_param(int(chat_id), key, None)
    except Exception:      # noqa: BLE001 — PG down = unknown, not "none"
        return None
    document = active_personality(raw, now=now)
    if not isinstance(document, dict):
        return None
    expires = document.get("expires_at")
    end = end_fact(expires, indefinite=False, now=now, tz_name=tz_name)
    text = ""
    try:
        text = str(core_text_of(document) or "")
    except Exception:      # pragma: no cover - defensive
        text = ""
    return {
        "scope": "participant" if user_id is not None else "chat",
        "target_user_id": (int(user_id) if user_id is not None else None),
        "revision": document.get("revision"),
        "summary": " ".join(text.split())[:240],
        **end,
    }


# ---------------------------------------------------------------------------
# shop services / pending operations (existing shop_orders + claims)
# ---------------------------------------------------------------------------

#: Order statuses that represent a real post-authorization commitment. Pre-
#: purchase carts (draft/quoted/awaiting_payment) stay private and are not
#: listed as the bot's current obligations.
_SERVICE_STATUSES = ("authorized_unpaid", "paid", "executing", "delivered")
#: Financial facts that prove the order is a real paid/free authorization.
_PAID_FINANCIAL = frozenset({"stars_paid"})
_FREE_FINANCIAL = frozenset({"zero_price", "admin_bypass"})


@dataclass(frozen=True)
class ActiveService:
    order_id: str
    product_key: str
    title: str
    status: str
    phase: str                     # active | pending | finished
    paid: bool                     # real Stars payment fact
    free: bool                     # zero-price / admin-bypass authorization
    end: dict[str, Any] = field(default_factory=dict)
    claim: dict[str, Any] | None = None
    owner_user_id: int | None = None

    def as_dict(self) -> dict[str, Any]:
        data = {
            "order_id": self.order_id,
            "product_key": self.product_key,
            "title": self.title,
            "status": self.status,
            "phase": self.phase,
            "paid": self.paid,
            "free": self.free,
            **self.end,
        }
        if self.owner_user_id is not None:
            data["owner_user_id"] = self.owner_user_id
        if self.claim is not None:
            data["claim"] = dict(self.claim)
        return data


def _parse_iso(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _quote_doc(raw: Any) -> dict[str, Any]:
    doc = _json_load(raw, {})
    return doc if isinstance(doc, Mapping) else {}


async def read_active_services(db, *, chat_id: int,
                               now: float | int | None = None,
                               tz_name: Any = "",
                               viewer_user_id: int | None = None,
                               ) -> tuple[list[ActiveService], str]:
    """Active shop services + deferred/pending orders of one chat.

    Reads the existing ``shop_orders`` rows and live ``shop_service_claims``.
    A paid/authorized order is NOT the same as an actually active service: the
    service is active only when its real term (or a held claim) is live. Paid
    but not-yet-started orders are reported as ``pending``. Only this chat's
    orders are read; the buyer id is exposed only to the buyer himself.
    """
    conn = _conn_of(db)
    if conn is None:
        return [], SOURCE_UNAVAILABLE
    try:
        cursor = await conn.execute(
            "SELECT order_id, product_key, buyer_user_id, chat_id, "
            "origin_chat_id, status, financial_state, quote_json, "
            "failure_reason, created_at, updated_at FROM shop_orders "
            "WHERE (chat_id=? OR origin_chat_id=?) "
            "AND status IN (?,?,?,?)",
            (int(chat_id), int(chat_id), *_SERVICE_STATUSES))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001
        if _missing_schema(exc):
            return [], SOURCE_UNAVAILABLE
        raise
    from services import shop_catalog as catalog
    try:
        from services.shop_orders import ACTIVE_SESSION_CANCELLED_REASON
    except Exception:      # pragma: no cover - defensive
        ACTIVE_SESSION_CANCELLED_REASON = "buyer_cancelled_active_session"
    moment = now_ts(now)
    claims = await _service_claims_map(conn, chat_id=chat_id, now=moment)
    result: list[ActiveService] = []
    for row in rows:
        order_id = str(_row_value(row, "order_id") or "")
        quote = _quote_doc(_row_value(row, "quote_json"))
        status = str(_row_value(row, "status") or "")
        financial = str(_row_value(row, "financial_state") or "")
        buyer = _int_or_none(_row_value(row, "buyer_user_id"))
        product_key = str(_row_value(row, "product_key") or "")
        term_seconds = _int_or_none(quote.get("duration_seconds")) or 0
        terms = quote.get("terms") if isinstance(quote.get("terms"),
                                                 Mapping) else {}
        indefinite = bool(quote.get("indefinite")
                          or terms.get("indefinite"))
        claim = claims.get(order_id)
        anchor = _parse_iso(quote.get("frozen_at")) \
            or _parse_iso(_row_value(row, "updated_at"))
        if product_key == "personality":
            updated = _parse_iso(_row_value(row, "updated_at"))
            if updated is not None and (anchor is None or updated > anchor):
                anchor = updated
        claim_active = bool(claim and claim.get("state") == "held")
        claim_until = _int_or_none(claim.get("active_until")) if claim else None
        if indefinite or (claim_active and claim_until in (None, 0)):
            end = end_fact(None, indefinite=True, now=moment, tz_name=tz_name)
            active_term = True
        else:
            end_ts = claim_until if claim_until else None
            if end_ts is None and anchor is not None and term_seconds > 0:
                end_ts = int(anchor.timestamp()) + int(term_seconds)
            end = end_fact(end_ts, indefinite=False, now=moment,
                           tz_name=tz_name)
            active_term = bool(end.get("expires_at") is not None
                               and int(end["expires_at"]) > moment)
        cancelled = (status == "delivered"
                     and str(_row_value(row, "failure_reason") or "")
                     == ACTIVE_SESSION_CANCELLED_REASON)
        actual_active = (bool(active_term or claim_active)
                         and status in ("executing", "delivered")
                         and not cancelled)
        if actual_active:
            phase = "active"
        elif status in ("authorized_unpaid", "paid", "executing"):
            phase = "pending"
        else:
            phase = "finished"
        spec = None
        try:
            spec = catalog.PRODUCT_SPECS.get(catalog.ProductKey(product_key))
        except Exception:      # noqa: BLE001 — unknown product id is honest
            spec = None
        result.append(ActiveService(
            order_id=order_id, product_key=product_key,
            title=str(getattr(spec, "title", "") or product_key),
            status=status, phase=phase,
            paid=financial in _PAID_FINANCIAL,
            free=financial in _FREE_FINANCIAL,
            end=end, claim=claim,
            owner_user_id=(buyer if (viewer_user_id is not None
                                     and buyer == int(viewer_user_id))
                           else None)))
    result.sort(key=lambda item: (item.phase != "active", item.order_id))
    return result, SOURCE_OK


async def read_recent_refunds(db, *, chat_id: int,
                              viewer_user_id: int | None = None,
                              now: float | int | None = None,
                              limit: int = 5) -> tuple[
                                  list[dict[str, Any]], str]:
    """Recent refund/cancel outcomes for the *current viewer's* own orders.

    Refunds are financial facts: they are private to the buyer.  The shared
    chat context only ever carries the viewer's own refunded orders, so the
    Writer can truthfully answer "куда делись Stars" without enumerating other
    participants' payments.  Read-only; no order is created or mutated.
    """
    if viewer_user_id is None:
        return [], SOURCE_OK
    conn = _conn_of(db)
    if conn is None:
        return [], SOURCE_UNAVAILABLE
    try:
        cursor = await conn.execute(
            "SELECT order_id, product_key, buyer_user_id, status, "
            "financial_state, failure_reason, updated_at FROM shop_orders "
            "WHERE (chat_id=? OR origin_chat_id=?) AND buyer_user_id=? "
            "AND status IN ('refunded','cancelled','failed') "
            "ORDER BY updated_at DESC, order_id DESC LIMIT ?",
            (int(chat_id), int(chat_id), int(viewer_user_id),
             max(1, int(limit))))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001
        if _missing_schema(exc):
            return [], SOURCE_UNAVAILABLE
        logger.warning("[current-state] refund read failed | chat=%s",
                       chat_id, exc_info=True)
        return [], SOURCE_UNAVAILABLE
    from services import shop_catalog as catalog
    #: Financial states that represent real Stars money in flight/returned.
    paid_states = {"stars_paid", "refund_pending", "refund_attention",
                   "refunded"}
    result: list[dict[str, Any]] = []
    for row in rows:
        financial = str(_row_value(row, "financial_state") or "")
        if financial not in paid_states:
            continue
        product_key = str(_row_value(row, "product_key") or "")
        spec = None
        try:
            spec = catalog.PRODUCT_SPECS.get(catalog.ProductKey(product_key))
        except Exception:      # noqa: BLE001 — unknown id is honest
            spec = None
        if financial == "refunded" \
                or str(_row_value(row, "status") or "") == "refunded":
            refund_state = "refunded"
        elif financial == "refund_attention":
            refund_state = "attention"
        else:
            refund_state = "pending"
        result.append({
            "order_id": str(_row_value(row, "order_id") or ""),
            "product_key": product_key,
            "title": str(getattr(spec, "title", "") or product_key),
            "status": str(_row_value(row, "status") or ""),
            "financial_state": financial,
            "refund_state": refund_state,
            "failure_reason": str(_row_value(row, "failure_reason") or ""),
            "updated_at": str(_row_value(row, "updated_at") or ""),
        })
    return result, SOURCE_OK


async def _service_claims_map(conn, *, chat_id: int,
                              now: int) -> dict[str, dict[str, Any]]:
    """Live held/pending claims for this chat's resources (aiosqlite)."""
    try:
        cursor = await conn.execute(
            "SELECT resource_key, holder_order_id, mode, state, protected, "
            "active_until FROM shop_service_claims "
            "WHERE state IN ('pending','held') "
            "AND (active_until = 0 OR active_until > ?) "
            "ORDER BY resource_key, holder_order_id", (int(now),))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001 — pre-v59 table = legacy
        if _missing_schema(exc):
            return {}
        return {}
    marker = ":chat:%d" % int(chat_id)
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        resource = str(_row_value(row, "resource_key") or "")
        if marker not in resource and resource != (
                "personality.core:chat:%d" % int(chat_id)):
            continue
        order_id = str(_row_value(row, "holder_order_id") or "")
        until = _int_or_none(_row_value(row, "active_until"))
        result[order_id] = {
            "state": str(_row_value(row, "state") or ""),
            "mode": str(_row_value(row, "mode") or ""),
            "protected": bool(_row_value(row, "protected")),
            "active_until": until,
            "end": end_fact(until, indefinite=(until in (None, 0)), now=now),
        }
    return result


async def read_pending_execution_votes(db, *, chat_id: int,
                                       now: float | int | None = None,
                                       tz_name: Any = "",
                                       ) -> tuple[list[dict[str, Any]], str]:
    """Approved/executing votes: pending execution, not an external effect."""
    conn = _conn_of(db)
    if conn is None:
        return [], SOURCE_UNAVAILABLE
    try:
        from services import shop_votes as votes
        states = (votes.VOTE_APPROVED, votes.VOTE_EXECUTING)
    except Exception:      # pragma: no cover - defensive
        states = ("approved", "executing")
    placeholders = ",".join("?" for _ in states)
    try:
        cursor = await conn.execute(
            "SELECT vote_id, kind, state, question, valid_until, closes_at "
            f"FROM shop_votes WHERE chat_id=? AND state IN ({placeholders}) "
            "ORDER BY created_at, vote_id",
            (int(chat_id), *states))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001
        if _missing_schema(exc):
            return [], SOURCE_UNAVAILABLE
        raise
    moment = now_ts(now)
    result: list[dict[str, Any]] = []
    for row in rows:
        end_ts = _int_or_none(_row_value(row, "valid_until"))
        end = end_fact(end_ts, indefinite=False, now=moment, tz_name=tz_name)
        result.append({
            "vote_id": str(_row_value(row, "vote_id") or ""),
            "kind": str(_row_value(row, "kind") or ""),
            "state": str(_row_value(row, "state") or ""),
            "question": str(_row_value(row, "question") or ""),
            **end,
        })
    return result, SOURCE_OK


def _capability_of_actual(actual: Mapping[str, Any]) -> str:
    if actual.get("banned"):
        return "ban"
    if actual.get("muted"):
        return "mute"
    return ""


def compare_moderation(actual: Mapping[str, Any],
                       recorded: Mapping[str, Any] | None) -> dict[str, Any]:
    """Compare ACTUAL Telegram restriction with the recorded one.

    Distinguishes active/inactive, capability, finite/indefinite and unknown
    end. A manual admin duration change while both are active is a real
    mismatch. The verified Telegram end is the authoritative remaining time.
    """
    if not isinstance(actual, Mapping) or actual.get("status") != SOURCE_OK:
        return {"mismatch": None, "reason": "actual_unknown",
                "authoritative": None}
    actual_active = bool(actual.get("muted") or actual.get("banned"))
    recorded_active = recorded is not None
    actual_cap = _capability_of_actual(actual)
    recorded_cap = (str(recorded.get("capability") or "")
                    if isinstance(recorded, Mapping) else "")
    actual_end = actual.get("ban") if actual_cap == "ban" else actual.get("mute")
    if not isinstance(actual_end, Mapping):
        actual_end = {}
    recorded_end = (recorded.get("end")
                    if isinstance(recorded, Mapping) else None)
    if not isinstance(recorded_end, Mapping):
        recorded_end = {}
    base = {
        "actual_active": actual_active,
        "recorded_active": recorded_active,
        "actual_capability": actual_cap,
        "recorded_capability": recorded_cap,
        "actual_indefinite": bool(actual_end.get("indefinite")),
        "recorded_indefinite": bool(recorded_end.get("indefinite")),
        "actual_remaining_seconds": actual_end.get("remaining_seconds"),
        "recorded_remaining_seconds": recorded_end.get("remaining_seconds"),
    }
    if actual_active != recorded_active:
        return {**base, "mismatch": True,
                "reason": ("external_only" if actual_active
                           else "recorded_only"),
                "authoritative": actual_end if actual_active else None}
    if not actual_active:
        return {**base, "mismatch": False, "reason": "both_inactive",
                "authoritative": None}
    if actual_cap and recorded_cap and actual_cap != recorded_cap:
        return {**base, "mismatch": True, "reason": "capability_mismatch",
                "authoritative": actual_end}
    a_indef = bool(actual_end.get("indefinite"))
    r_indef = bool(recorded_end.get("indefinite"))
    if a_indef != r_indef:
        reason = ("unknown_vs_indefinite" if (a_indef or r_indef)
                  and (actual_end.get("unknown_end")
                       or recorded_end.get("unknown_end"))
                  else "indefinite_mismatch")
        return {**base, "mismatch": True, "reason": reason,
                "authoritative": actual_end}
    a_until = _int_or_none(actual_end.get("expires_at"))
    r_until = _int_or_none(recorded_end.get("expires_at"))
    if a_indef and r_indef:
        return {**base, "mismatch": False, "reason": "both_indefinite",
                "authoritative": actual_end}
    if a_until is None or r_until is None:
        # One side has no provable end while the other is finite: unknown is
        # never silently treated as an indefinite/equal term.
        if a_until is None and r_until is None:
            return {**base, "mismatch": False, "reason": "both_unknown_end",
                    "authoritative": actual_end}
        return {**base, "mismatch": True, "reason": "unknown_vs_finite",
                "authoritative": actual_end}
    if abs(int(a_until) - int(r_until)) > 5:
        return {**base, "mismatch": True, "reason": "end_mismatch",
                "authoritative": actual_end}
    return {**base, "mismatch": False, "reason": "match",
            "authoritative": actual_end}


# ---------------------------------------------------------------------------
# composed summary + compact rendering
# ---------------------------------------------------------------------------


async def read_summary(db, *, chat_id: int, now: float | int | None = None,
                       tz_name: Any = "",
                       viewer_user_id: int | None = None) -> StateSummary:
    moment = now_ts(now)
    summary = StateSummary(chat_id=int(chat_id), now=moment,
                           connected=_conn_of(db) is not None)
    effects, effects_src = await read_active_effects(
        db, chat_id=chat_id, now=moment, tz_name=tz_name)
    summary.effects, summary.sources["effects"] = effects, effects_src
    votes, votes_src = await read_open_votes(
        db, chat_id=chat_id, now=moment, tz_name=tz_name)
    summary.votes, summary.sources["votes"] = votes, votes_src
    obligations, ob_src = await read_active_obligations(
        db, chat_id=chat_id, now=moment)
    summary.obligations, summary.sources["obligations"] = obligations, ob_src
    summary.personality = await read_active_personality(
        chat_id, now=moment, tz_name=tz_name)
    if viewer_user_id is not None:
        # Only the current authorized viewer's own participant overlay; never
        # enumerate every participant's confidential per-user setting.
        summary.personality_participant = await read_active_personality(
            chat_id, now=moment, user_id=int(viewer_user_id), tz_name=tz_name)
    services, services_src = await read_active_services(
        db, chat_id=chat_id, now=moment, tz_name=tz_name,
        viewer_user_id=viewer_user_id)
    summary.services, summary.sources["services"] = services, services_src
    pending, pending_src = await read_pending_execution_votes(
        db, chat_id=chat_id, now=moment, tz_name=tz_name)
    summary.pending_execution, summary.sources["pending_execution"] = (
        pending, pending_src)
    refunds, refunds_src = await read_recent_refunds(
        db, chat_id=chat_id, viewer_user_id=viewer_user_id, now=moment)
    summary.refunds, summary.sources["refunds"] = refunds, refunds_src
    return summary


def _end_phrase(end: Mapping[str, Any]) -> str:
    if not isinstance(end, Mapping):
        return ""
    if end.get("indefinite"):
        return "бессрочно"
    if end.get("unknown_end"):
        return "срок не установлен"
    if end.get("remaining_seconds") is not None:
        end_label = str(end.get("end_label") or "").strip()
        remaining = str(end.get("remaining_label") or "").strip()
        if int(end.get("remaining_seconds") or 0) <= 0:
            return "истёк"
        if end_label and remaining:
            return f"{end_label} (осталось {remaining})"
        if remaining:
            return f"осталось {remaining}"
    end_label = str(end.get("end_label") or "").strip()
    return end_label


#: Human labels for the formal capability enum (not a phrase table).
_CAPABILITY_LABELS = {"mute": "мут", "ban": "бан", "kick": "исключение"}

#: Human labels for unavailable source sections (honest coverage note).
_SOURCE_LABELS = {
    "effects": "ограничения",
    "votes": "голосования",
    "obligations": "поручения",
    "services": "услуги",
    "pending_execution": "ожидающие действия",
    "refunds": "возвраты",
}


def render_block(summary: StateSummary) -> str:
    """Compact ACTIVE-only representation; empty when nothing is active.

    Only existence + target/action/end are included.  Full history, order
    details and per-request lookups stay behind the ``get_current_state`` tool.
    No unavailable-source note is emitted to keep the normal context identical
    when there is no active state; the tool reports source availability.
    """
    lines: list[str] = []
    if summary.effects:
        parts: list[str] = []
        for effect in summary.effects:
            label = _CAPABILITY_LABELS.get(effect.capability, effect.capability)
            target = (f"участник {effect.target_user_id}"
                      if effect.target_user_id is not None else "участник")
            end = _end_phrase(effect.end)
            item = f"{label} — {target}"
            if end:
                item += f", {end}"
            if effect.state == "unknown":
                item += " (результат в Telegram не подтверждён)"
            parts.append(item)
        lines.append("Действующие ограничения (журнал эффектов): "
                     + "; ".join(parts))
    if summary.votes:
        parts = []
        for vote in summary.votes:
            title = vote.question.strip() or vote.kind or "голосование"
            end = _end_phrase(vote.end)
            item = f"«{title[:80]}»"
            if end:
                item += f" — {end}"
            parts.append(item)
        lines.append("Активные голосования: " + "; ".join(parts))
    if summary.obligations:
        parts = []
        for obligation in summary.obligations:
            title = obligation.description.strip() or obligation.label
            item = f"«{title[:80]}»"
            target = obligation.target_label.strip()
            if target and target not in ("—", "-"):
                item += f" (цель: {target})"
            if obligation.recurrence_label:
                item += f" ({obligation.recurrence_label}"
                if obligation.next_run_ts:
                    item += f", следующее {format_clock(obligation.next_run_ts)}"
                item += ")"
            if int(getattr(obligation, "run_count", 0) or 0) > 0:
                item += f", выполнено {int(obligation.run_count)}"
            end = _end_phrase(obligation.end)
            if end:
                item += f" — {end}"
            parts.append(item)
        lines.append("Действующие поручения: " + "; ".join(parts))
    personality = summary.personality
    if personality:
        end = _end_phrase(personality)
        scope = ("для участника %s" % personality.get("target_user_id")
                 if personality.get("scope") == "participant" else "в чате")
        line = f"Временная личность {scope}"
        if end:
            line += f" — {end}"
        lines.append(line)
    participant = summary.personality_participant
    if participant:
        end = _end_phrase(participant)
        line = ("Временная личность для текущего участника %s"
                % participant.get("target_user_id"))
        if end:
            line += f" — {end}"
        lines.append(line)
    active_services = [item for item in summary.services
                       if item.phase == "active"]
    pending_services = [item for item in summary.services
                        if item.phase == "pending"]
    if active_services:
        parts = []
        for service in active_services:
            item = service.title or service.product_key
            end = _end_phrase(service.end)
            if end:
                item += f" — {end}"
            parts.append(item)
        lines.append("Активные услуги: " + "; ".join(parts))
    if pending_services or summary.pending_execution:
        # Pending purchases may be private to the buyer; the shared context
        # gets an aggregate count, details stay behind the addressed tool.
        lines.append("Ожидают исполнения: %d" % (
            len(pending_services) + len(summary.pending_execution)))
    if summary.refunds:
        refund_labels = {"refunded": "Stars возвращены",
                         "pending": "возврат ожидается",
                         "attention": "результат возврата не подтверждён"}
        parts = []
        for refund in summary.refunds:
            item = f'«{str(refund.get("title") or "").strip()[:80]}»'
            item += " — " + refund_labels.get(
                str(refund.get("refund_state") or ""), "возврат")
            parts.append(item)
        lines.append("Возвраты: " + "; ".join(parts))
    unavailable = summary.coverage_gaps
    if unavailable:
        labels = ", ".join(_SOURCE_LABELS.get(key, key)
                           for key in unavailable)
        # Never let the writer infer "none" from a failed source read.
        lines.append("Сведения недоступны: " + labels)
    return "\n".join(lines)


async def context_block(db, *, chat_id: int, now: float | int | None = None,
                        tz_name: Any = "",
                        viewer_user_id: int | None = None) -> str:
    """Compact block for the normal (writer/tool) context; '' when empty."""
    try:
        summary = await read_summary(db, chat_id=chat_id, now=now,
                                     tz_name=tz_name,
                                     viewer_user_id=viewer_user_id)
    except Exception:      # noqa: BLE001 — never break a reply on a read
        logger.warning("[current-state] context block failed | chat=%s",
                       chat_id, exc_info=True)
        return ""
    if not summary.has_active and not summary.coverage_gaps:
        return ""
    return ("<Current_State>\n" + render_block(summary) + "\n</Current_State>")


# ---------------------------------------------------------------------------
# address lookup (exact/current value on demand)
# ---------------------------------------------------------------------------


async def effective_end(db, *, chat_id: int, user_id: int,
                        now: float | int | None = None,
                        tz_name: Any = "") -> dict[str, Any] | None:
    """Best recorded end for one participant's mute/ban (deterministic)."""
    effects, _src = await read_active_effects(
        db, chat_id=chat_id, now=now, tz_name=tz_name)
    for capability in RESTRICTION_CAPABILITIES:
        for effect in effects:
            if effect.target_user_id == int(user_id) \
                    and effect.capability == capability:
                return {"capability": capability,
                        "target_user_id": effect.target_user_id,
                        "state": effect.state,
                        "end": dict(effect.end)}
    return None


async def moderation_actual(bot, *, chat_id: int, user_id: int,
                            now: float | int | None = None,
                            tz_name: Any = "") -> dict[str, Any]:
    """ACTUAL Telegram restriction state of one participant."""
    if bot is None:
        return {"status": SOURCE_UNAVAILABLE, "member": None,
                "muted": None, "banned": None}
    try:
        from services import shop_moderation_intent as intent
        state = await intent.read_moderation_state(
            bot, chat_id=int(chat_id), user_id=int(user_id), now=now)
    except Exception:      # noqa: BLE001 — unknown, not "none"
        logger.warning("[current-state] getChatMember failed | chat=%s",
                       chat_id, exc_info=True)
        return {"status": SOURCE_UNKNOWN, "member": None,
                "muted": None, "banned": None}
    if state is None:
        return {"status": SOURCE_UNKNOWN, "member": None,
                "muted": None, "banned": None}
    mute_end = end_fact(state.mute_until, indefinite=bool(state.mute_indefinite),
                        now=now, tz_name=tz_name)
    ban_end = end_fact(state.ban_until, indefinite=bool(state.ban_indefinite),
                       now=now, tz_name=tz_name)
    return {
        "status": SOURCE_OK,
        "member": bool(state.member),
        "muted": bool(state.muted),
        "mute": mute_end if state.muted else None,
        "banned": bool(state.banned),
        "ban": ban_end if state.banned else None,
    }


async def moderation_history(db, *, chat_id: int, user_id: int,
                             now: float | int | None = None) -> tuple[
                                 list[dict[str, Any]], str]:
    """Recorded journal history of one participant's restrictions."""
    conn = _conn_of(db)
    if conn is None:
        return [], SOURCE_UNAVAILABLE
    prefix = "moderation:%d:%d:" % (int(chat_id), int(user_id))
    try:
        cursor = await conn.execute(
            "SELECT effect_key, effect_kind, state, desired_json, "
            "expected_until, applied_at, updated_at FROM obligation_effects "
            "WHERE resource_key LIKE ? ORDER BY updated_at, effect_key",
            (prefix + "%",))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001
        if _missing_schema(exc):
            return [], SOURCE_UNAVAILABLE
        raise
    moment = now_ts(now)
    history: list[dict[str, Any]] = []
    for row in rows:
        capability = str(_row_value(row, "effect_kind") or "")
        if capability not in RESTRICTION_CAPABILITIES:
            continue
        desired = _json_load(_row_value(row, "desired_json"), {})
        if not isinstance(desired, Mapping):
            desired = {}
        logical_end = _int_or_none(desired.get("logical_end"))
        expected = _int_or_none(_row_value(row, "expected_until"))
        candidates = [value for value in (expected, logical_end) if value]
        end_ts = max(candidates) if candidates else None
        history.append({
            "capability": capability,
            "state": str(_row_value(row, "state") or ""),
            "indefinite": bool(desired.get("indefinite")),
            "expected_until": end_ts,
            "applied_at": _int_or_none(_row_value(row, "applied_at")),
            "updated_at": _int_or_none(_row_value(row, "updated_at")),
            "expired": bool(end_ts is not None and int(end_ts) <= moment),
        })
    return history, SOURCE_OK


async def vote_history(db, *, chat_id: int) -> tuple[list[dict[str, Any]], str]:
    conn = _conn_of(db)
    if conn is None:
        return [], SOURCE_UNAVAILABLE
    try:
        from services import shop_votes as votes
        terminal = tuple(sorted(votes.TERMINAL_VOTE_STATES))
    except Exception:      # pragma: no cover - defensive
        terminal = ("approved", "rejected", "executed", "cancelled", "failed",
                    "expired")
    placeholders = ",".join("?" for _ in terminal)
    try:
        cursor = await conn.execute(
            "SELECT vote_id, kind, state, question, closes_at FROM shop_votes "
            f"WHERE chat_id=? AND state IN ({placeholders}) "
            "ORDER BY created_at, vote_id",
            (int(chat_id), *terminal))
        rows = list(await cursor.fetchall())
    except Exception as exc:      # noqa: BLE001
        if _missing_schema(exc):
            return [], SOURCE_UNAVAILABLE
        raise
    return ([{"vote_id": str(_row_value(row, "vote_id") or ""),
              "kind": str(_row_value(row, "kind") or ""),
              "state": str(_row_value(row, "state") or ""),
              "question": str(_row_value(row, "question") or ""),
              "closes_at": _int_or_none(_row_value(row, "closes_at"))}
             for row in rows], SOURCE_OK)


__all__ = [
    "SOURCE_OK", "SOURCE_UNAVAILABLE", "SOURCE_UNKNOWN",
    "now_ts", "remaining_seconds", "format_duration", "format_clock",
    "end_fact", "ActiveEffect", "ActiveVote", "ActiveObligation",
    "ActiveService", "StateSummary", "read_active_effects", "read_open_votes",
    "read_active_obligations", "read_obligation_history",
    "read_active_personality", "read_active_services",
    "read_pending_execution_votes", "compare_moderation",
    "read_summary", "render_block", "context_block",
    "effective_end", "moderation_actual", "moderation_history", "vote_history",
]
