"""Process-local liveness for checkout confirm executions.

The durable claim generation in the panel draft / intake session decides who
may create an order.  This module only answers whether *this process* still
has a confirm worker running for a checkout key, so an age-only stale-claim
recovery cannot steal a claim from a live executor.

It is deliberately not a scheduler, worker or durable store: a lock-protected
set of execution tokens that is empty after a restart, which is exactly what
makes the existing restart/orphan recovery path safe.
"""
from __future__ import annotations

import threading
import uuid

_LOCK = threading.Lock()
_ACTIVE: dict[str, set[str]] = {}


def key_panel(token: str) -> str:
    return f"panel:{token}"


def key_intake(session_id: str) -> str:
    return f"intake:{session_id}"


def begin(key: str) -> str:
    """Register one execution and return its process-local token."""
    token = uuid.uuid4().hex
    with _LOCK:
        _ACTIVE.setdefault(key, set()).add(token)
    return token


def end(key: str, token: str) -> None:
    with _LOCK:
        tokens = _ACTIVE.get(key)
        if tokens is None:
            return
        tokens.discard(token)
        if not tokens:
            _ACTIVE.pop(key, None)


def is_active(key: str) -> bool:
    with _LOCK:
        return bool(_ACTIVE.get(key))


def other_active(key: str, own_token: str) -> bool:
    """True when another execution (not this one) still owns the key."""
    with _LOCK:
        return any(token != own_token for token in _ACTIVE.get(key, ()))


def reset() -> None:
    """Test isolation: forget process-local executions (not durable state)."""
    with _LOCK:
        _ACTIVE.clear()


__all__ = [
    "begin",
    "end",
    "is_active",
    "key_intake",
    "key_panel",
    "other_active",
    "reset",
]
