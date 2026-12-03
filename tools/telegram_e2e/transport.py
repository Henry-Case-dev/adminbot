"""Transport selection for the permanent Telegram E2E harness.

There is exactly one executor: the durable Telegram Web browser runner.
Telethon/MTProto is retired and is **not** a transport value, module path, CLI
flag or environment switch.  ``auto`` is an alias for the browser and never
probes anything else.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from tools.telegram_e2e.errors import (
    BrowserLoginRequired,
    BrowserSessionRevoked,
    TransportUnavailable,
)

TRANSPORTS: tuple[str, ...] = ("browser", "auto")
DEFAULT_TRANSPORT = "browser"

OpenCallable = Callable[[], Awaitable[Any]]


def normalize_transport(value: str | None) -> str:
    """Validate a ``--transport`` value (case-insensitive, default browser)."""
    if value is None or str(value).strip() == "":
        return DEFAULT_TRANSPORT
    normalized = str(value).strip().lower()
    if normalized not in TRANSPORTS:
        raise ValueError(
            "transport must be one of: " + ", ".join(TRANSPORTS)
        )
    return normalized


@dataclass(frozen=True)
class TransportChoice:
    """Which executor was opened and why (safe to log)."""

    name: str
    requested: str
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "transport": self.name,
            "requested": self.requested,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class OpenedTransport:
    name: str
    handle: Any
    choice: TransportChoice


async def open_transport(
    requested: str | None,
    *,
    open_browser: OpenCallable,
) -> OpenedTransport:
    """Open the browser executor; there is no fallback path."""
    transport = normalize_transport(requested)
    try:
        handle = await open_browser()
    except BaseException as exc:  # noqa: BLE001 - typed summary below
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        reason = type(exc).__name__
        hint = ""
        if isinstance(exc, (BrowserLoginRequired, BrowserSessionRevoked)):
            hint = (
                "; the durable browser profile needs attention. Sign in "
                "manually once in the visible runner window"
            )
        raise TransportUnavailable(
            "the Telegram Web transport could not be opened: "
            f"browser={reason}{hint}"
        ) from exc
    return OpenedTransport(
        name="browser",
        handle=handle,
        choice=TransportChoice(
            name="browser",
            requested=transport,
            reason=(
                "explicit_browser" if transport == "browser" else "browser_auto"
            ),
        ),
    )


__all__ = [
    "DEFAULT_TRANSPORT",
    "OpenedTransport",
    "TRANSPORTS",
    "TransportChoice",
    "normalize_transport",
    "open_transport",
]
