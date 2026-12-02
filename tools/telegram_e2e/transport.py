"""Transport selection for the permanent Telegram E2E harness.

Two executors share one primitive surface:

``telethon``
    MTProto through the dedicated session file. Preferred whenever Telethon is
    installed, reachable and authorized.
``browser``
    Telegram Web in a browser that already holds the authenticated test
    account (attached over CDP or a dedicated persistent profile).

``auto`` tries Telethon first with a bounded probe and falls back to the
browser.  The explicit ``telethon``/``browser`` values never fall back: a
requested transport that cannot be opened fails with its own typed error, so a
silent switch cannot hide a broken executor.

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

TRANSPORTS: tuple[str, ...] = ("telethon", "browser", "auto")
DEFAULT_TRANSPORT = "auto"
DEFAULT_PROBE_TIMEOUT = 8.0

# ``auto`` falls back only when Telethon cannot be used as a transport:
# unreachable/timed out, not authorized, revoked, rate-limited, or the tool
# dependency is missing.  Misconfiguration (credentials, safety, paths) is a
# real error and must surface instead of being masked by a browser attempt.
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

    ``probe_timeout`` bounds only the Telethon attempt used by ``auto``.  An
    explicit ``telethon`` request is not time-boxed here because the caller may
    legitimately need a slower proxy handshake; its caller-level timeout still
    applies.  A ``probe_timeout <= 0`` disables the bound.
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
                reason="explicit_telethon",
            ),
        )

    if transport == "browser":
        handle = await open_browser()
        return OpenedTransport(
            name="browser",
            handle=handle,
            choice=TransportChoice(
                name="browser",
                requested=transport,
                reason="explicit_browser",
            ),
        )

    telethon_error: str | None = None
    try:
        if probe_timeout and probe_timeout > 0:
            handle = await asyncio.wait_for(open_telethon(), probe_timeout)
        else:
            handle = await open_telethon()
    except asyncio.CancelledError:
        raise
    except BaseException as exc:  # noqa: BLE001 - classified below
        # ``KeyboardInterrupt``/``SystemExit`` are BaseExceptions too; only a
        # deliberate TimeoutError and transport/auth failures become a
        # fallback.  Misconfiguration surfaces unchanged.
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        if not should_fallback(exc):
            raise
        telethon_error = (
            "timeout" if isinstance(exc, asyncio.TimeoutError)
            else _error_name(exc)
        )
    else:
        return OpenedTransport(
            name="telethon",
            handle=handle,
            choice=TransportChoice(
                name="telethon",
                requested=transport,
                reason="telethon_available",
            ),
        )

    try:
        handle = await open_browser()
    except asyncio.CancelledError:
        raise
    except BaseException as exc:  # noqa: BLE001 - typed summary below
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        browser_error = _error_name(exc)
        hint = ""
        if isinstance(exc, (BrowserLoginRequired, BrowserSessionRevoked)):
            hint = (
                "; the durable browser profile needs attention. A subagent "
                "still has browse/Playwright/browser-use tools, but the "
                "authenticated embedded Telegram Web tab is exposed only to the "
                "top-level session, so it is top-level only - run "
                "`python -m tools.telegram_e2e diagnose`"
            )
        raise TransportUnavailable(
            "no Telegram E2E transport could be opened: "
            f"telethon={telethon_error}, browser={browser_error}{hint}"
        ) from exc

    return OpenedTransport(
        name="browser",
        handle=handle,
        choice=TransportChoice(
            name="browser",
            requested=transport,
            reason="telethon_unavailable_browser_fallback",
            telethon_error=telethon_error,
        ),
    )
