"""Controlled clock for ``services.action_grants`` in tests.

``action_grants`` reads the wall clock through its module-level ``_now`` seam.
Tests that pin a fixed calendar ``NOW`` (order timestamps, grants issued with
``expires_at`` relative to that instant) must install the matching epoch so the
production expiry checks observe the simulated instant instead of the real
clock.  This is the same mechanism the vote-simulation harness uses; it only
moves the time source, never the grant logic itself.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime

from services import action_grants


def install_grant_clock(clock: dict[str, int]) -> None:
    """Make ``action_grants`` read the simulated epoch, never the wall clock.

    ``clock['now']`` is read on every call, so callers may advance it to cross
    grant-expiry boundaries without touching production code.
    """
    if not hasattr(action_grants, "_sim_clock_original"):
        action_grants._sim_clock_original = action_grants._now

    def _sim_now(now: float | int | None = None) -> int:
        return int(now) if now is not None else int(clock["now"])

    action_grants._now = _sim_now


def restore_grant_clock() -> None:
    original = getattr(action_grants, "_sim_clock_original", None)
    if original is not None:
        action_grants._now = original
        delattr(action_grants, "_sim_clock_original")


@contextmanager
def grant_clock(now: datetime | float | int):
    """Freeze ``action_grants`` at ``now`` for the duration of the block."""
    epoch = int(now.timestamp()) if isinstance(now, datetime) else int(now)
    install_grant_clock({"now": epoch})
    try:
        yield
    finally:
        restore_grant_clock()
