"""Bounded reconnect/retry guard for the Telegram E2E gateway.

The gateway owns one long-lived Telethon client.  Transient network failures
must not kill it and must not duplicate a non-idempotent action.  This module
provides the small, testable policy:

* only transport failures are retried; auth/safety/validation errors are not;
* the number of attempts is explicit and bounded;
* after exhausting them the transport enters a short cooldown so a caller does
  not hammer a known-unavailable network;
* before retrying an operation that may have reached the server, the caller can
  pass a ``verify`` callback that returns the already-produced result.  A
  verified result is returned instead of running the operation a second time.

It deliberately does not import Telethon: errors are recognised by class name,
so the module stays usable in the dependency-free CLI environment.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable

from tools.telegram_e2e.errors import (
    BrowserAuthError,
    BrowserUnavailable,
    ChecksUnavailable,
    CredentialsMissing,
    FloodWaitExceeded,
    GatewayBusy,
    NetworkUnavailable,
    NotAuthorized,
    ProtocolError,
    SafetyError,
    ScenarioError,
    SessionRevoked,
    TelethonUnavailable,
    TransportUnavailable,
    WaitTimeout,
)

# Telethon connection-layer errors are matched by name on the MRO.  Only
# network/timeout conditions belong here: an auth-key problem is not retried.
TRANSIENT_ERROR_NAMES: frozenset[str] = frozenset({
    "ConnectionError",
    "ConnectionResetError",
    "ConnectionAbortedError",
    "BrokenPipeError",
    "TimeoutError",
    "TimedOutError",
    "TransportError",
    "RpcCallFailError",
    "ServerError",
    "ServiceUnavailableError",
    "OSError",
})

NON_TRANSIENT_ERRORS: tuple[type[BaseException], ...] = (
    NotAuthorized,
    SessionRevoked,
    CredentialsMissing,
    SafetyError,
    ProtocolError,
    GatewayBusy,
    ScenarioError,
    WaitTimeout,
    FloodWaitExceeded,
    ChecksUnavailable,
    BrowserAuthError,
    BrowserUnavailable,
    TelethonUnavailable,
    TransportUnavailable,
    NetworkUnavailable,
    ValueError,
)

VERIFY = Callable[[], Awaitable[Any]]
RECONNECT = Callable[[], Awaitable[Any]]

DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BASE_DELAY = 0.5
DEFAULT_MAX_DELAY = 4.0
DEFAULT_COOLDOWN = 15.0


def is_transient(exc: BaseException) -> bool:
    """True only for bounded-retryable transport failures."""
    if isinstance(exc, NON_TRANSIENT_ERRORS):
        return False
    if isinstance(exc, (OSError, asyncio.TimeoutError)):
        return True
    for cls in type(exc).__mro__:
        if cls.__name__ in TRANSIENT_ERROR_NAMES:
            return True
    return False


class ReconnectGuard:
    """Run one operation with bounded reconnect and optional verification."""

    def __init__(
        self,
        reconnect: RECONNECT,
        *,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        base_delay: float = DEFAULT_BASE_DELAY,
        max_delay: float = DEFAULT_MAX_DELAY,
        cooldown: float = DEFAULT_COOLDOWN,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        self._reconnect = reconnect
        self.max_attempts = int(max_attempts)
        self.base_delay = max(0.0, float(base_delay))
        self.max_delay = max(self.base_delay, float(max_delay))
        self.cooldown = max(0.0, float(cooldown))
        self.sleep = sleep
        self.clock = clock
        self._unavailable_until = 0.0
        self._reconnect_lock = asyncio.Lock()

    @property
    def in_cooldown(self) -> bool:
        return self.clock() < self._unavailable_until

    def clear_cooldown(self) -> None:
        self._unavailable_until = 0.0

    def _enter_cooldown(self) -> None:
        self._unavailable_until = self.clock() + self.cooldown

    async def run(
        self,
        operation: Callable[[], Awaitable[Any]],
        *,
        verify: VERIFY | None = None,
        max_attempts: int | None = None,
    ) -> Any:
        """Run ``operation`` within the retry policy.

        ``max_attempts=1`` disables retries but still surfaces a typed
        :class:`NetworkUnavailable` after one transient failure.
        """
        attempts = self.max_attempts if max_attempts is None else int(
            max_attempts
        )
        attempts = max(1, attempts)

        if self.in_cooldown:
            raise NetworkUnavailable(
                "the Telegram transport is in reconnect cooldown"
            )

        for attempt in range(1, attempts + 1):
            try:
                result = await operation()
            except Exception as exc:
                if not is_transient(exc):
                    raise
                if attempt >= attempts:
                    self._enter_cooldown()
                    raise NetworkUnavailable(
                        "the Telegram transport is unavailable after "
                        f"{attempt} attempt(s)"
                    ) from exc
                delay = min(
                    self.base_delay * (2 ** (attempt - 1)), self.max_delay
                )
                if delay:
                    await self.sleep(delay)
                try:
                    async with self._reconnect_lock:
                        await self._reconnect()
                except Exception as reconnect_exc:
                    if not is_transient(reconnect_exc):
                        raise
                    self._enter_cooldown()
                    raise NetworkUnavailable(
                        "the Telegram transport could not be reconnected"
                    ) from reconnect_exc
                if verify is not None:
                    try:
                        found = await verify()
                    except Exception as verify_exc:
                        if not is_transient(verify_exc):
                            raise
                        continue
                    if found is not None:
                        self.clear_cooldown()
                        return found
                continue
            else:
                self.clear_cooldown()
                return result

        # The loop always returns or raises; this keeps type-checkers happy.
        raise NetworkUnavailable("the Telegram transport is unavailable")


__all__ = [
    "DEFAULT_COOLDOWN",
    "DEFAULT_MAX_ATTEMPTS",
    "ReconnectGuard",
    "is_transient",
]
