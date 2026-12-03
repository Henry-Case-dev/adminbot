"""Transport selection for the permanent Telegram E2E harness.

The canonical executor is the durable Telegram Web browser runner.  Telethon
is retired: ``auto`` **never** probes or falls back to it.  Only an explicit
legacy ``telethon`` request still reaches the old code path, and that path is
not used by the browser runner or by any current runbook.

``browser`` and ``auto`` open the browser transport directly.  There is no
silent switch that could hide a broken browser executor.

Exception text from third-party libraries is never copied into a decision
reason: only the exception type name is recorded, because e.g. ``OSError`` may
contain the session path.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from tools.telegram_e2e.errors import (
    BrowserLoginRequired,
    BrowserSessionRevoked,
    CredentialsMissing,
    FloodWaitExceeded,
    NotAuthorized,
    SafetyError,
    ScenarioError,
    SessionRevoked,
    TelethonUnavailable,
    TransportUnavailable,
)

TRANSPORTS: tuple[str, ...] = ("browser", "telethon", "auto")
DEFAULT_TRANSPORT = "browser"
DEFAULT_PROBE_TIMEOUT = 8.0

# Kept for the explicit legacy path only.  ``auto`` never uses these.
FALLBACK_ERRORS: tuple[type[BaseException], ...] = (
    asyncio.TimeoutError,
    OSError,
    TelethonUnavailable,
    NotAuthorized,
    SessionRevoked,
    FloodWaitExceeded,
)
NON_FALLBACK_ERRORS: tuple[type[BaseException], ...] = (
    CredentialsMissing,
    SafetyError,
    ScenarioError,
    ValueError,
)

# Opening a transport returns an opaque runner/client.  These aliases keep the
# callable signatures readable without coupling to Telethon or Playwright.
OpenCallable = Callable[[], Awaitable[Any]]


def normalize_transport(value: str | None) -> str:
    """Validate a ``--transport`` value (case-insensitive, default ``auto``)."""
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
    telethon_error: str | None = None
    browser_error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "transport": self.name,
            "requested": self.requested,
            "reason": self.reason,
        }
        if self.telethon_error:
            result["telethon_error"] = self.telethon_error
        if self.browser_error:
            result["browser_error"] = self.browser_error
        return result


@dataclass(frozen=True)
class OpenedTransport:
    name: str
    handle: Any
    choice: TransportChoice


def _error_name(exc: BaseException) -> str:
    return type(exc).__name__


def should_fallback(exc: BaseException) -> bool:
    """True only for transport/auth failures that justify the browser."""
    if isinstance(exc, NON_FALLBACK_ERRORS):
        return False
    return isinstance(exc, FALLBACK_ERRORS)


async def open_transport(
    requested: str | None,
    *,
    open_telethon: OpenCallable,
    open_browser: OpenCallable,
    probe_timeout: float = DEFAULT_PROBE_TIMEOUT,
) -> OpenedTransport:
    """Open the requested transport and report the concrete decision.

    ``auto`` is the canonical browser executor: it never probes Telethon and
    there is no fallback path to the retired MTProto login.  ``probe_timeout``
    is accepted for interface compatibility but is unused by ``auto``.
    """
    transport = normalize_transport(requested)

    if transport == "telethon":
        handle = await open_telethon()
        return OpenedTransport(
            name="telethon",
            handle=handle,
            choice=TransportChoice(
                name="telethon",
                requested=transport,
                reason="explicit_legacy_telethon",
            ),
        )

    if transport in {"browser", "auto"}:
        try:
            handle = await open_browser()
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 - typed summary below
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            reason = type(exc).__name__
            hint = ""
            if isinstance(exc, (BrowserLoginRequired, BrowserSessionRevoked)):
                hint = (
                    "; the durable browser profile needs attention. Sign in "
                    "manually once in the visible runner window. Telethon is "
                    "retired and is never used as a fallback"
                )
            raise TransportUnavailable(
                "the Telegram Web transport could not be opened: "
                f"browser={reason}; Telethon is retired and is never used as a "
                f"fallback{hint}"
            ) from exc
        return OpenedTransport(
            name="browser",
            handle=handle,
            choice=TransportChoice(
                name="browser",
                requested=transport,
                reason=(
                    "explicit_browser"
                    if transport == "browser"
                    else "browser_primary_no_telethon_fallback"
                ),
            ),
        )

    raise ValueError("transport must be one of: " + ", ".join(TRANSPORTS))
