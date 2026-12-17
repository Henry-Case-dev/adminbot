"""Outgoing delivery receipts and link integrity.

A Telegram send can accept a ``reply_to_message_id`` and still deliver a
plain message (the target disappeared and the existing fallback strips the
reply).  Rich/other channels may not carry a reply at all.  This module keeps
one truthful receipt for each delivery and centralizes how that receipt is
written into the existing stores:

* ``bot_replies`` / ``bot_reply_parents`` - parent only when Telegram actually
  applied the reply;
* ``mca_bot_outputs`` (ledger) - ``parent_message_ref`` only for the actual
  applied Telegram reply;
* humor metadata - the same actual reply parent (or None).

The causal incoming message id (``smart_messages``/memorize) stays separate
from the Telegram reply parent.  No new table, queue or logging system.
"""
from __future__ import annotations

import dataclasses
import inspect
import logging
import time
from typing import Any

logger = logging.getLogger(__name__)


def declared_receipt_kwargs(fn, receipt) -> dict:
    """Return ``{"receipt": ...}`` only for functions that declare it.

    Existing test/custom transports accept ``**kwargs`` and snapshot their
    keywords; injecting an internal receipt object there would alter the public
    Telegram kwargs.  Real primitives declare ``receipt=None`` explicitly.
    """
    if receipt is None:
        return {}
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return {}
    if "receipt" in params:
        return {"receipt": receipt}
    return {}


@dataclasses.dataclass
class SendReceipt:
    """Mutable result sink for one outgoing send (single message or chunks)."""

    channel: str = ""
    requested_reply_to: int | None = None
    reply_applied: bool = False
    reply_parent_tg_id: int | None = None
    sent_ids: list[int] = dataclasses.field(default_factory=list)
    reason: str = ""

    @property
    def first_message_id(self) -> int | None:
        return self.sent_ids[0] if self.sent_ids else None

    def as_trace_fields(self) -> dict:
        return {
            "channel": self.channel,
            "requested_reply_to": self.requested_reply_to,
            "reply_applied": bool(self.reply_applied),
            "reply_parent_tg_id": (self.reply_parent_tg_id
                                   if self.reply_applied else None),
            "sent_ids": list(self.sent_ids[:8]),
            "reason": self.reason,
        }


def new_receipt(*, channel: str = "",
                requested_reply_to: int | None = None) -> SendReceipt:
    return SendReceipt(channel=str(channel or ""),
                       requested_reply_to=_pos_int(requested_reply_to))


def _pos_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value.is_integer() and value > 0 else None
    if isinstance(value, str):
        text = value.strip()
        return int(text) if text.isdigit() and int(text) > 0 else None
    return None


def _message_id(sent) -> int | None:
    if sent is None or isinstance(sent, bool):
        return None
    if isinstance(sent, int):
        return sent if sent > 0 else None
    if isinstance(sent, dict):
        return _pos_int(sent.get("message_id"))
    return _pos_int(getattr(sent, "message_id", None))


def _actual_parent_from_message(sent) -> int | None:
    """Read Telegram's returned reply parent when the Message exposes it."""
    parent = None
    if isinstance(sent, dict):
        parent = sent.get("reply_to_message")
    else:
        parent = getattr(sent, "reply_to_message", None)
    if parent is None:
        return None
    if isinstance(parent, dict):
        return _pos_int(parent.get("message_id"))
    return _pos_int(getattr(parent, "message_id", None))


_UNSET = object()


def observe_sent_message(receipt: SendReceipt | None, sent,
                         *, requested_reply_to=_UNSET, channel: str = ""
                         ) -> None:
    """Record one actually returned Telegram message into the receipt."""
    if not isinstance(receipt, SendReceipt):
        return
    sink = receipt
    if requested_reply_to is _UNSET:
        req = sink.requested_reply_to
    else:
        req = _pos_int(requested_reply_to)
        if req is not None and sink.requested_reply_to is None:
            sink.requested_reply_to = req
    if channel and not sink.channel:
        sink.channel = str(channel)
    msg_id = _message_id(sent)
    if msg_id is not None and msg_id not in sink.sent_ids:
        sink.sent_ids.append(int(msg_id))
    if req is not None:
        actual = _actual_parent_from_message(sent)
        if actual is not None:
            sink.reply_applied = True
            sink.reply_parent_tg_id = int(actual)
        elif msg_id is not None:
            # Telegram accepted the requested reply and did not report a
            # different parent; the requested target is the applied parent.
            sink.reply_applied = True
            sink.reply_parent_tg_id = int(req)
        else:
            sink.reply_applied = False
            sink.reply_parent_tg_id = None


def mark_reply_not_applied(receipt: SendReceipt | None, reason: str) -> None:
    if receipt is None:
        return
    receipt.reply_applied = False
    receipt.reply_parent_tg_id = None
    if reason:
        receipt.reason = str(reason)


def mark_channel_without_reply(receipt: SendReceipt | None,
                               reason: str = "") -> None:
    if receipt is None:
        return
    if receipt.requested_reply_to is None:
        if reason and not receipt.reason:
            receipt.reason = str(reason)
        return
    if not receipt.reply_applied:
        receipt.reply_parent_tg_id = None
        if reason and not receipt.reason:
            receipt.reason = str(reason)


def actual_reply_parent(receipt: SendReceipt | dict | None) -> int | None:
    if isinstance(receipt, SendReceipt):
        if receipt.reply_applied and receipt.reply_parent_tg_id is not None:
            return _pos_int(receipt.reply_parent_tg_id)
        return None
    return None


def ledger_parent_ref(receipt: SendReceipt | dict | None) -> str | None:
    parent = actual_reply_parent(receipt)
    return f"tg:{parent}" if parent is not None else None


async def persist_bot_reply_links(db, chat_id: int, tg_message_id: int,
                                  text: str,
                                  receipt: SendReceipt | dict | None,
                                  *, now: float | None = None) -> None:
    """Single coordinator for bot_replies / bot_reply_parents.

    The parent link is written only when the receipt proves the Telegram reply
    was actually applied.  Fail-open like the previous method.
    """
    moment = float(now if now is not None else time.time())
    try:
        await db.upsert_bot_reply(int(chat_id), int(tg_message_id),
                                  str(text or ""), moment)
        parent = actual_reply_parent(receipt)
        if parent is not None:
            await db.set_bot_reply_parent(
                int(chat_id), int(tg_message_id), int(parent), moment)
    except Exception:
        logger.warning(
            "direct: bot_replies persist failed | chat=%s msg=%s",
            chat_id, tg_message_id, exc_info=True)


__all__ = [
    "SendReceipt", "new_receipt", "declared_receipt_kwargs",
    "observe_sent_message", "mark_reply_not_applied",
    "mark_channel_without_reply", "actual_reply_parent", "ledger_parent_ref",
    "persist_bot_reply_links",
]
