"""Single-owner Telegram E2E gateway.

One process owns the durable Telethon session (MTProto, primary) and the
durable Playwright profile (UI screenshots/navigation, secondary).  Callers
talk to it over a Unix socket (or loopback TCP) with the structured protocol in
:mod:`tools.telegram_e2e.protocol`; the local ``gateway_cli`` reaches that
socket through the existing SSH deploy path.

Guarantees:

* one gateway process (advisory file lock), one operation at a time;
* an optional scenario lock with a TTL for checkout/moderation flows, released
  automatically on restart because it is in-memory;
* the canonical test chat is the only target; any other chat id, raw peer id or
  username is rejected before Telethon is called;
* no code execution: the op whitelist and per-op argument validation are the
  whole interface;
* transient transport failures reconnect with a bounded policy; a non-idempotent
  action is never blindly repeated (see :mod:`tools.telegram_e2e.reconnect`);
* normal shutdown disconnects, never logs out, never resets the profile and
  never creates a new session per request.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import importlib.util
import json
import logging
import os
import secrets
import signal
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

from config.test_environment import TEST_CHAT_ID, TEST_CHAT_TITLE
from tools.telegram_e2e import browser_auth, diagnostics
from tools.telegram_e2e.adminbot_checks import (
    read_bot_outputs,
    read_media_assets,
)
from tools.telegram_e2e.browser import (
    MODE_CDP,
    BrowserRunner,
    BrowserSession,
    open_browser_runner,
    profile_persistence,
    resolve_browser_target,
)
from tools.telegram_e2e.client import (
    UserInfo,
    build_client,
    connect_client,
    resolve_session_path,
    safe_disconnect,
)
from tools.telegram_e2e.errors import (
    BrowserAuthError,
    BrowserLoginRequired,
    BrowserSessionRevoked,
    BrowserUiError,
    BrowserUnavailable,
    ChecksUnavailable,
    CredentialsMissing,
    EmbeddedTabUnavailable,
    FloodWaitExceeded,
    GatewayBusy,
    GatewayUnavailable,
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
from tools.telegram_e2e.protocol import (
    ADMINBOT_ERROR,
    ARTIFACTS_CLEANUP,
    AUTH_STATUS,
    BAD_REQUEST,
    BUSY,
    CLEANUP,
    CLICK,
    DELIVERY,
    DIAGNOSE,
    EMBEDDED_TAB_UNAVAILABLE,
    INTERNAL_ERROR,
    LOGIN,
    LOCK_ACQUIRE,
    LOCK_RELEASE,
    LOCK_STATUS,
    MAX_LINE_BYTES,
    MESSAGES,
    MEMBER_STATE,
    NETWORK_UNAVAILABLE,
    NOT_AUTHORIZED,
    NAVIGATE,
    PING,
    PROTOCOL_VERSION,
    RATE_LIMITED,
    REPLY,
    RETRY_VERIFIED_OPS,
    SAFETY_ERROR,
    SCENARIO,
    SCREENSHOT,
    SEND,
    SESSION_REVOKED,
    STATUS,
    TIMEOUT,
    UI_AUTOMATION_ERROR,
    VOTE,
    WAIT,
    MUTATING_OPS,
    Request,
    Response,
    decode_request_line,
    error_response,
)
from tools.telegram_e2e.reconnect import ReconnectGuard, is_transient
from tools.telegram_e2e.runner import (
    MessageRecord,
    TelegramRunner,
    run_scenario_spec,
)
from tools.telegram_e2e.safety import assert_test_chat

logger = logging.getLogger("tools.telegram_e2e.gateway")

DEFAULT_DATA_DIR_POSIX = Path("/var/lib/adminbot-e2e")
DEFAULT_SOCKET_POSIX = Path("/run/adminbot-e2e/gateway.sock")
DEFAULT_TCP = ("127.0.0.1", 8799)
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GatewayConfig:
    data_dir: Path
    uploads_dir: Path
    screenshots_dir: Path
    lock_path: Path
    socket_path: Path | None = None
    tcp_host: str | None = None
    tcp_port: int | None = None
    connect_timeout: float = 12.0
    handshake_timeout: float = 15.0
    scenario_ttl: float = 300.0
    log_level: str = "INFO"

    @property
    def endpoint(self) -> str:
        if self.socket_path is not None:
            return f"unix:{self.socket_path}"
        return f"tcp:{self.tcp_host}:{self.tcp_port}"


def _default_data_dir() -> Path:
    raw = os.getenv("ADMINBOT_E2E_DATA_DIR")
    if raw and raw.strip():
        return Path(raw).expanduser().resolve()
    if os.name == "posix":
        return DEFAULT_DATA_DIR_POSIX
    return (
        Path.home()
        / ".config"
        / "opencode"
        / "WorkspaceData"
        / "telegram-e2e"
        / "gateway"
    )


def _parse_tcp(raw: str) -> tuple[str, int]:
    text = raw.strip()
    if ":" not in text:
        raise ValueError("ADMINBOT_E2E_TCP must be host:port")
    host, port_text = text.rsplit(":", 1)
    host = host.strip("[]")
    if host not in LOOPBACK_HOSTS:
        raise ValueError("the gateway may bind only to a loopback address")
    try:
        port = int(port_text)
    except ValueError as exc:
        raise ValueError("ADMINBOT_E2E_TCP port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise ValueError("ADMINBOT_E2E_TCP port is out of range")
    return host, port


def resolve_config() -> GatewayConfig:
    """Resolve the gateway endpoint/state from the environment.

    Only a Unix socket or a loopback TCP address is accepted: the gateway is
    never exposed publicly.
    """
    data_dir = _default_data_dir()
    uploads_dir = data_dir / "uploads"
    screenshots_dir = data_dir / "screenshots"

    tcp_raw = os.getenv("ADMINBOT_E2E_TCP", "").strip()
    socket_raw = os.getenv("ADMINBOT_E2E_SOCKET", "").strip()

    socket_path: Path | None = None
    tcp_host: str | None = None
    tcp_port: int | None = None
    if tcp_raw:
        tcp_host, tcp_port = _parse_tcp(tcp_raw)
        socket_path = None
    elif socket_raw:
        socket_path = Path(socket_raw).expanduser().resolve()
    elif os.name == "posix":
        socket_path = DEFAULT_SOCKET_POSIX
    else:
        tcp_host, tcp_port = DEFAULT_TCP

    if socket_path is not None:
        lock_path = socket_path.parent / "gateway.lock"
    else:
        lock_path = data_dir / "gateway.lock"

    try:
        connect_timeout = float(os.getenv("ADMINBOT_E2E_CONNECT_TIMEOUT", "12"))
    except ValueError:
        connect_timeout = 12.0
    try:
        handshake_timeout = float(
            os.getenv("ADMINBOT_E2E_HANDSHAKE_TIMEOUT", "15")
        )
    except ValueError:
        handshake_timeout = 15.0
    try:
        scenario_ttl = float(os.getenv("ADMINBOT_E2E_SCENARIO_TTL", "300"))
    except ValueError:
        scenario_ttl = 300.0

    return GatewayConfig(
        data_dir=data_dir,
        uploads_dir=uploads_dir,
        screenshots_dir=screenshots_dir,
        lock_path=lock_path,
        socket_path=socket_path,
        tcp_host=tcp_host,
        tcp_port=tcp_port,
        connect_timeout=max(1.0, connect_timeout),
        handshake_timeout=max(1.0, handshake_timeout),
        scenario_ttl=max(10.0, scenario_ttl),
        log_level=os.getenv("ADMINBOT_E2E_LOG_LEVEL", "INFO").upper(),
    )


# ---------------------------------------------------------------------------
# Locks
# ---------------------------------------------------------------------------


class ProcessLock:
    """Advisory single-owner lock released by the OS on process death."""

    def __init__(self, path: str | os.PathLike[str]):
        self.path = Path(path)
        self._handle: Any = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._handle = open(self.path, "a+", encoding="utf-8")
        except OSError:
            return False
        try:
            if os.name == "nt":
                import msvcrt

                try:
                    # Lock byte 0 on every process: locking from the current
                    # (end) offset could lock a different byte and succeed.
                    self._handle.seek(0)
                    msvcrt.locking(self._handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    self._close()
                    return False
            else:
                import fcntl

                try:
                    fcntl.flock(
                        self._handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB
                    )
                except OSError:
                    self._close()
                    return False
            try:
                self._handle.seek(0)
                self._handle.truncate()
                self._handle.write(str(os.getpid()))
                self._handle.flush()
            except OSError:
                pass
            if os.name == "posix":
                try:
                    os.chmod(self.path, 0o600)
                except OSError:
                    pass
            return True
        except OSError:
            self._close()
            return False

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self._close()

    def _close(self) -> None:
        try:
            if self._handle is not None:
                self._handle.close()
        finally:
            self._handle = None


@dataclass
class _ScenarioState:
    token: str
    owner: str
    acquired_at: float
    expires_at: float


class ScenarioLock:
    """In-memory exclusive scenario ownership with a TTL.

    A crash or restart drops the lock with the process.  The token is returned
    only to the owner; ``status()`` never exposes it.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._state: _ScenarioState | None = None

    def expire(self) -> None:
        if self._state is not None and self.clock() >= self._state.expires_at:
            self._state = None

    @property
    def held(self) -> bool:
        self.expire()
        return self._state is not None

    def owns(self, token: str | None) -> bool:
        self.expire()
        return bool(
            token
            and self._state is not None
            and secrets.compare_digest(self._state.token, token)
        )

    def acquire(self, owner: str, ttl: float) -> str:
        self.expire()
        if self._state is not None:
            raise GatewayBusy(
                "a scenario lock is already held", self.status()
            )
        token = secrets.token_urlsafe(18)
        now = self.clock()
        self._state = _ScenarioState(
            token=token,
            owner=str(owner)[:64] or "anonymous",
            acquired_at=now,
            expires_at=now + max(1.0, float(ttl)),
        )
        return token

    def release(self, token: str) -> bool:
        self.expire()
        if self._state is None:
            return False
        if not secrets.compare_digest(self._state.token, token):
            return False
        self._state = None
        return True

    def status(self) -> dict[str, Any]:
        self.expire()
        if self._state is None:
            return {"held": False, "owner": None, "expires_in": None}
        return {
            "held": True,
            "owner": self._state.owner,
            "expires_in": round(
                max(0.0, self._state.expires_at - self.clock()), 1
            ),
        }


# ---------------------------------------------------------------------------
# Read-only Adminbot correlation adapter
# ---------------------------------------------------------------------------


class _DefaultChecks:
    @staticmethod
    def _db_path() -> str | None:
        return os.getenv("ADMINBOT_E2E_DB_PATH") or None

    def bot_outputs(self, **kwargs: Any) -> list[dict[str, Any]]:
        return read_bot_outputs(
            db_path=self._db_path(), chat_id=TEST_CHAT_ID, **kwargs
        )

    def media_assets(self, **kwargs: Any) -> list[dict[str, Any]]:
        return read_media_assets(
            db_path=self._db_path(), chat_id=TEST_CHAT_ID, **kwargs
        )


# ---------------------------------------------------------------------------
# Error mapping
# ---------------------------------------------------------------------------


def map_error(exc: BaseException, op: str | None = None) -> tuple[
    str, str, bool, dict[str, Any] | None
]:
    """Map an exception to the protocol failure taxonomy.

    Messages are authored here or validated by the gateway; third-party
    exception text is not copied because it may contain a session path.
    """
    if isinstance(exc, SafetyError):
        return SAFETY_ERROR, str(exc), False, None
    if isinstance(exc, ProtocolError):
        return BAD_REQUEST, str(exc), False, None
    if isinstance(exc, GatewayBusy):
        return BUSY, str(exc), True, getattr(exc, "details", None)
    if isinstance(exc, SessionRevoked):
        return SESSION_REVOKED, str(exc), False, None
    if isinstance(exc, NotAuthorized):
        return NOT_AUTHORIZED, str(exc), False, None
    if isinstance(exc, CredentialsMissing):
        return (
            NOT_AUTHORIZED,
            "Telegram API credentials are not configured for the gateway",
            False,
            None,
        )
    if isinstance(exc, TelethonUnavailable):
        return (
            NETWORK_UNAVAILABLE,
            "Telethon is not installed in the gateway environment",
            False,
            None,
        )
    if isinstance(exc, TransportUnavailable):
        return NETWORK_UNAVAILABLE, str(exc), False, None
    if isinstance(exc, NetworkUnavailable):
        details = None
        if op in MUTATING_OPS:
            details = {"may_have_succeeded": True}
            retryable = op in RETRY_VERIFIED_OPS
        else:
            retryable = True
        return NETWORK_UNAVAILABLE, str(exc), retryable, details
    if isinstance(exc, FloodWaitExceeded):
        return RATE_LIMITED, str(exc), True, None
    if isinstance(exc, WaitTimeout):
        return TIMEOUT, str(exc), True, None
    if isinstance(exc, ChecksUnavailable):
        return ADMINBOT_ERROR, str(exc), False, None
    if isinstance(exc, EmbeddedTabUnavailable):
        return (
            EMBEDDED_TAB_UNAVAILABLE,
            str(exc),
            False,
            {"top_level_only": True},
        )
    if isinstance(exc, (BrowserLoginRequired, BrowserSessionRevoked)):
        return (
            EMBEDDED_TAB_UNAVAILABLE,
            "a UI-only operation needs an authenticated gateway browser; the "
            "OpenCode embedded tab is top-level only",
            False,
            {"top_level_only": True},
        )
    if isinstance(exc, BrowserUnavailable):
        return UI_AUTOMATION_ERROR, str(exc), False, None
    if isinstance(exc, BrowserUiError):
        return UI_AUTOMATION_ERROR, str(exc), False, None
    if isinstance(exc, BrowserAuthError):
        return UI_AUTOMATION_ERROR, str(exc), False, None
    if isinstance(exc, ScenarioError):
        return BAD_REQUEST, str(exc), False, None
    if isinstance(exc, ValueError):
        return BAD_REQUEST, str(exc), False, None
    if is_transient(exc):
        details = None
        if op in MUTATING_OPS:
            details = {"may_have_succeeded": True}
            retryable = op in RETRY_VERIFIED_OPS
        else:
            retryable = True
        return (
            NETWORK_UNAVAILABLE,
            "the Telegram transport is unavailable",
            retryable,
            details,
        )
    return INTERNAL_ERROR, "internal gateway error", False, None


# ---------------------------------------------------------------------------
# Gateway service
# ---------------------------------------------------------------------------


async def _default_open_telethon() -> TelegramRunner:
    client = await connect_client()
    return TelegramRunner(client, TEST_CHAT_ID)


def _record_dict(value: Any) -> Any:
    if isinstance(value, MessageRecord):
        return value.as_dict()
    if isinstance(value, list):
        return [
            item.as_dict() if isinstance(item, MessageRecord) else item
            for item in value
        ]
    return value


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


class GatewayService:
    """Serialized operation dispatcher around one Telethon/browser owner."""

    def __init__(
        self,
        config: GatewayConfig,
        *,
        telethon_opener: Callable[[], Awaitable[TelegramRunner]] | None = None,
        browser_opener: Callable[[], Awaitable[tuple[Any, Any]]] | None = None,
        checks: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        require_session_file: bool = True,
    ):
        self.config = config
        self.chat_id = assert_test_chat(TEST_CHAT_ID)
        self._opener = telethon_opener or _default_open_telethon
        self._browser_opener = browser_opener or self._default_browser_opener
        self._checks = checks or _DefaultChecks()
        self.clock = clock
        self.sleep = sleep
        self.require_session_file = bool(require_session_file)

        self._runner: TelegramRunner | None = None
        self._me: UserInfo | None = None
        self._connect_lock = asyncio.Lock()
        self._op_lock = asyncio.Lock()
        self._scenario = ScenarioLock(clock=clock)
        self._guard = ReconnectGuard(
            self._reconnect, clock=clock, sleep=sleep
        )
        self._started_at = clock()
        self._active_ops = 0
        self._last_error: str | None = None

    # -- lifecycle ---------------------------------------------------------

    async def start(self) -> None:
        for directory in (self.config.data_dir, self.config.uploads_dir,
                          self.config.screenshots_dir):
            directory.mkdir(parents=True, exist_ok=True)
            if os.name == "posix":
                try:
                    directory.chmod(0o700)
                except OSError:
                    pass
        await asyncio.to_thread(self._prune_artifacts, 72)

    async def stop(self) -> None:
        runner = self._runner
        self._runner = None
        self._me = None
        if runner is not None:
            await safe_disconnect(getattr(runner, "client", None))

    # -- connection management --------------------------------------------

    def _session_present(self) -> bool:
        try:
            base = resolve_session_path()
        except Exception:
            return False
        return base.is_file() or Path(str(base) + ".session").is_file()

    async def _runner_or_raise(self) -> TelegramRunner:
        if self._runner is not None:
            if self._me is None:
                self._me = await asyncio.wait_for(
                    self._runner.whoami(), self.config.connect_timeout
                )
            return self._runner
        async with self._connect_lock:
            if self._runner is not None:
                if self._me is None:
                    self._me = await asyncio.wait_for(
                        self._runner.whoami(), self.config.connect_timeout
                    )
                return self._runner
            if self.require_session_file and not self._session_present():
                raise NotAuthorized(
                    "no Telethon session is present; authorize the dedicated "
                    "test account first"
                )
            runner = await asyncio.wait_for(
                self._opener(), self.config.connect_timeout
            )
            try:
                me = await asyncio.wait_for(
                    runner.whoami(), self.config.connect_timeout
                )
            except Exception:
                await safe_disconnect(getattr(runner, "client", None))
                raise
            self._runner = runner
            self._me = me
            return runner

    async def _reconnect(self) -> None:
        runner = self._runner
        self._runner = None
        self._me = None
        if runner is not None:
            await safe_disconnect(getattr(runner, "client", None))
        await self._runner_or_raise()

    async def _invalidate_connection(self) -> None:
        runner = self._runner
        self._runner = None
        self._me = None
        if runner is not None:
            await safe_disconnect(getattr(runner, "client", None))

    async def _with_runner(
        self,
        operation: Callable[[TelegramRunner], Awaitable[Any]],
        *,
        verify: Callable[[TelegramRunner], Awaitable[Any]] | None = None,
        max_attempts: int = 3,
    ) -> Any:
        async def run() -> Any:
            runner = await self._runner_or_raise()
            return await operation(runner)

        async def verify_run() -> Any:
            runner = await self._runner_or_raise()
            if verify is None:
                return None
            return await verify(runner)

        return await self._guard.run(
            run,
            verify=verify_run if verify is not None else None,
            max_attempts=max_attempts,
        )

    # -- response framing --------------------------------------------------

    async def dispatch_line(self, line: bytes | str) -> Response:
        try:
            request = decode_request_line(line)
        except ProtocolError as exc:
            return error_response(None, None, BAD_REQUEST, str(exc))
        return await self.dispatch_async(request)

    async def dispatch_async(self, request: Request) -> Response:
        started = time.perf_counter()
        try:
            result = await self._dispatch_async(request)
        except Exception as exc:
            code, message, retryable, details = map_error(exc, request.op)
            self._last_error = code
            logger.warning(
                "op failed op=%s request_id=%s code=%s error=%s",
                request.op, request.request_id, code,
                type(exc).__name__,
            )
            return error_response(
                request.op,
                request.request_id,
                code,
                message,
                retryable=retryable,
                details=details,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        return Response(
            ok=True,
            op=request.op,
            request_id=request.request_id,
            result=result,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )

    async def _dispatch_async(self, request: Request) -> Any:
        op = request.op
        if op in MUTATING_OPS:
            # Defence in depth: no argument can change the target, and the
            # canonical id is asserted before Telethon is touched.
            assert_test_chat(self.chat_id)

        if op in MUTATING_OPS:
            await self._wait_for_scenario_slot(request)
        elif op == LOCK_ACQUIRE:
            await self._wait_for_lock_free(request)

        async with self._op_lock:
            self._active_ops += 1
            ephemeral: str | None = None
            try:
                # Read-only/status/lock operations must remain usable while
                # another caller owns an exclusive scenario.
                if request.op in MUTATING_OPS:
                    ephemeral = self._enter_scenario(request)
                return await self._dispatch_op(request)
            finally:
                if ephemeral is not None:
                    self._scenario.release(ephemeral)
                self._active_ops -= 1

    async def _wait_for_scenario_slot(self, request: Request) -> None:
        deadline = self.clock() + request.wait_seconds
        while True:
            self._scenario.expire()
            if self._scenario.owns(request.scenario_token):
                return
            if not self._scenario.held:
                return
            if self.clock() >= deadline:
                raise GatewayBusy(
                    "the canonical chat is owned by another scenario",
                    self._scenario.status(),
                )
            remaining = max(0.0, deadline - self.clock())
            await self.sleep(min(0.1, remaining))

    async def _wait_for_lock_free(self, request: Request) -> None:
        deadline = self.clock() + request.wait_seconds
        while True:
            self._scenario.expire()
            if not self._scenario.held:
                return
            if self.clock() >= deadline:
                raise GatewayBusy(
                    "a scenario lock is already held",
                    self._scenario.status(),
                )
            remaining = max(0.0, deadline - self.clock())
            await self.sleep(min(0.1, remaining))

    def _enter_scenario(self, request: Request) -> str | None:
        self._scenario.expire()
        if self._scenario.held and not self._scenario.owns(
            request.scenario_token
        ):
            raise GatewayBusy(
                "the canonical chat is owned by another scenario",
                self._scenario.status(),
            )
        if request.op == SCENARIO and not self._scenario.held:
            owner = request.owner or f"scenario:{request.request_id}"
            return self._scenario.acquire(owner, self.config.scenario_ttl)
        return None

    # -- operation dispatch ------------------------------------------------

    async def _dispatch_op(self, request: Request) -> Any:
        op = request.op
        args = request.args
        if op == PING:
            return {"pong": True}
        if op == STATUS:
            return self._status()
        if op == AUTH_STATUS:
            return await self._auth_status()
        if op == LOGIN:
            return await self._login_status()
        if op == DIAGNOSE:
            return await self._diagnose()
        if op == SEND:
            return await self._dispatch_send(args, reply=False)
        if op == REPLY:
            return await self._dispatch_send(args, reply=True)
        if op == CLICK:
            return await self._dispatch_nonretryable(
                lambda runner: runner.click_inline_button(
                    args["message_id"], args["button_index"]
                )
            )
        if op == VOTE:
            return await self._dispatch_nonretryable(
                lambda runner: runner.vote_poll(
                    args["message_id"], args["options"]
                )
            )
        if op == MESSAGES:
            return await self._dispatch_messages(args)
        if op == WAIT:
            return await self._dispatch_wait(args)
        if op == DELIVERY:
            return await self._dispatch_delivery(args)
        if op == MEMBER_STATE:
            return await self._dispatch_member_state(args)
        if op == SCREENSHOT:
            return await self._dispatch_screenshot(args["label"])
        if op == NAVIGATE:
            return await self._dispatch_navigate()
        if op == SCENARIO:
            return await self._dispatch_scenario(args["spec"])
        if op == CLEANUP:
            return await self._dispatch_cleanup(args)
        if op == LOCK_ACQUIRE:
            return self._lock_acquire(args, request)
        if op == LOCK_RELEASE:
            return self._lock_release(args)
        if op == LOCK_STATUS:
            return self._scenario.status()
        if op == ARTIFACTS_CLEANUP:
            return await asyncio.to_thread(
                self._prune_artifacts, args["older_than_hours"]
            )
        raise ProtocolError(f"op {op!r} is not implemented")

    # -- status / auth -----------------------------------------------------

    def _status(self) -> dict[str, Any]:
        me = self._me
        browser = self._browser_status()
        return {
            "gateway": {
                "pid": os.getpid(),
                "protocol": PROTOCOL_VERSION,
                "uptime_s": round(self.clock() - self._started_at, 1),
            },
            "telethon": {
                "connected": self._runner is not None,
                "authorized": me is not None,
                "user": me.as_dict() if me is not None else None,
                "last_error": self._last_error,
            },
            "browser": browser,
            "canonical_chat": {
                "id": self.chat_id,
                "title": TEST_CHAT_TITLE,
            },
            "scenario_lock": self._scenario.status(),
            "operation_queue": {
                # The status call itself holds the operation lock, so report
                # the number of *other* operations currently executing.
                "serialized": True,
                "other_active_ops": max(0, self._active_ops - 1),
            },
            "session": {"present": self._session_present()},
        }

    def _browser_status(self) -> dict[str, Any]:
        try:
            spec_available = (
                importlib.util.find_spec("playwright") is not None
            )
        except Exception:
            spec_available = False
        persistence = browser_auth.PROFILE_UNKNOWN
        cdp = False
        try:
            target = resolve_browser_target()
            cdp = target.mode == MODE_CDP
            if target.profile_dir is not None:
                persistence = profile_persistence(target.profile_dir)
        except Exception:
            pass
        return {
            "playwright_available": spec_available,
            "profile_state": persistence,
            "cdp_configured": cdp,
        }

    async def _telethon_state(self) -> tuple[str, UserInfo | None]:
        if self._runner is not None and self._me is not None:
            return diagnostics.TELE_READY, self._me
        if (
            self._runner is None
            and self.require_session_file
            and not self._session_present()
        ):
            return diagnostics.TELE_SESSION_MISSING, None
        try:
            runner = await self._runner_or_raise()
            return diagnostics.TELE_READY, await runner.whoami()
        except SessionRevoked:
            await self._invalidate_connection()
            return diagnostics.TELE_REVOKED, None
        except NotAuthorized:
            await self._invalidate_connection()
            return diagnostics.TELE_NOT_AUTHORIZED, None
        except CredentialsMissing:
            return diagnostics.TELE_CREDENTIALS_MISSING, None
        except (TelethonUnavailable, TransportUnavailable, NetworkUnavailable,
                OSError, asyncio.TimeoutError):
            return diagnostics.TELE_UNAVAILABLE, None
        except Exception:
            return diagnostics.TELE_UNAVAILABLE, None

    async def _auth_status(self) -> dict[str, Any]:
        state, me = await self._telethon_state()
        authorized = state == diagnostics.TELE_READY
        known = {
            diagnostics.TELE_READY: ("ready", "use the telethon transport"),
            diagnostics.TELE_NOT_AUTHORIZED: (
                "interactive_login_required",
                "authorize the dedicated test account once in a TTY",
            ),
            diagnostics.TELE_SESSION_MISSING: (
                "interactive_login_required",
                "authorize the dedicated test account once in a TTY",
            ),
            diagnostics.TELE_REVOKED: (
                "reauthorize_test_account",
                "re-authorize the dedicated test account once in a TTY",
            ),
            diagnostics.TELE_CREDENTIALS_MISSING: (
                "configure_telethon_credentials",
                "configure TELEGRAM_API_ID/TELEGRAM_API_HASH for the gateway",
            ),
            diagnostics.TELE_UNAVAILABLE: (
                "network_unavailable",
                "the Telegram transport is not reachable now",
            ),
        }
        next_action, note = known.get(
            state, ("inspect", "check the gateway status")
        )
        return {
            "authorized": authorized,
            "state": state,
            "transport": "telethon",
            "user": me.as_dict() if me is not None else None,
            "next_action": next_action,
            "note": note,
        }

    async def _login_status(self) -> dict[str, Any]:
        status = await self._auth_status()
        if status["authorized"]:
            return {
                "authorized": True,
                "interactive_required": False,
                "state": status["state"],
                "user": status["user"],
            }
        return {
            "authorized": False,
            "interactive_required": True,
            "state": status["state"],
            "next_action": status["next_action"],
            "note": (
                "Run `python -m tools.telegram_e2e.gateway login` in an "
                "interactive TTY (owner only). QR codes and login codes must "
                "stay on that terminal; never paste them into a prompt, log or "
                "artifact. The gateway service must be stopped while logging in."
            ),
        }

    async def _diagnose(self) -> dict[str, Any]:
        state, _ = await self._telethon_state()
        browser = self._browser_status()
        if not browser["playwright_available"]:
            browser_state = diagnostics.BROWSER_UNAVAILABLE
            browser_reason = ""
        elif browser["cdp_configured"] or (
            browser["profile_state"] == browser_auth.PERSISTED_PROFILE
        ):
            browser_state = diagnostics.BROWSER_NOT_CHECKED
            browser_reason = ""
        else:
            # A fresh/missing persistent profile is not launched by a
            # read-only diagnostic; that would create browser files.
            browser_state = browser_auth.LOGIN_REQUIRED
            browser_reason = "fresh_context_login_required"
        diagnosis = diagnostics.plan_diagnosis(
            telethon_state=state,
            browser_state=browser_state,
            browser_reason=browser_reason,
        )
        payload = diagnosis.as_dict()
        payload["browser_checked"] = False
        payload["note"] = (
            "Read-only diagnosis: no session or profile is created, reset or "
            "logged out. UI screenshots/navigation require an already "
            "authenticated gateway browser profile."
        )
        return payload

    # -- Telegram primitives ----------------------------------------------

    async def _baseline_id(self) -> int:
        async def fetch(runner: TelegramRunner) -> int:
            records = await runner.get_messages(limit=1)
            return max(
                (record.message_id or 0 for record in records), default=0
            )

        return await self._with_runner(fetch)

    def _resolve_upload(self, raw: str) -> str:
        path = Path(raw).expanduser()
        try:
            resolved = path.resolve()
        except OSError as exc:
            raise ProtocolError("upload path is not usable") from exc
        uploads = self.config.uploads_dir.resolve()
        if not _is_relative_to(resolved, uploads):
            raise SafetyError(
                "media must be staged under the gateway uploads directory"
            )
        if not resolved.is_file():
            raise ProtocolError("staged upload does not exist")
        try:
            size = resolved.stat().st_size
        except OSError as exc:
            raise ProtocolError("staged upload is not readable") from exc
        if size > MAX_UPLOAD_BYTES:
            raise ProtocolError("staged upload is too large")
        return str(resolved)

    def _drop_upload(self, raw: str) -> None:
        try:
            path = Path(raw).resolve()
        except OSError:
            return
        if not _is_relative_to(path, self.config.uploads_dir.resolve()):
            return
        try:
            if path.is_file() and not path.is_symlink():
                path.unlink()
        except OSError:
            pass

    async def _find_sent(
        self,
        runner: TelegramRunner,
        *,
        baseline: int,
        text: str | None = None,
        caption: str | None = None,
        media: str | None = None,
    ) -> Any:
        records = await runner.get_messages(limit=20)
        me = await runner.whoami()
        for record in records:
            if (record.message_id or 0) <= baseline:
                continue
            if record.sender_id is not None and record.sender_id != me.user_id:
                continue
            if text is not None:
                if record.text != text:
                    continue
            elif caption is not None:
                if record.text != caption:
                    continue
            elif media is not None and media != "text":
                if record.media_kind != media:
                    continue
            return record.as_dict()
        return None

    async def _dispatch_send(
        self, args: dict[str, Any], *, reply: bool
    ) -> dict[str, Any]:
        kind = args["kind"]
        caption = args.get("caption")
        uploads: list[str] = []
        prepared_path: str | None = None
        prepared_paths: list[str] | None = None
        # Validate/stage locations before touching the network: an unsafe or
        # missing upload is rejected without a single Telethon call.
        if kind == "album":
            prepared_paths = [
                self._resolve_upload(path) for path in args["paths"]
            ]
            uploads.extend(prepared_paths)
        elif kind != "text":
            prepared_path = self._resolve_upload(args["path"])
            uploads.append(prepared_path)
        baseline = await self._baseline_id()
        parse_mode = args.get("parse_mode")
        link_preview = args.get("link_preview")
        reply_to = args.get("message_id") if reply else args.get("reply_to")

        if reply:
            media_arg = None if kind == "text" else prepared_path

            async def operation(runner: TelegramRunner) -> Any:
                if kind == "text":
                    return await runner.reply_to(
                        args["message_id"],
                        text=args["text"],
                        parse_mode=parse_mode,
                        link_preview=link_preview,
                    )
                kwargs = {kind: media_arg, "caption": caption}
                return await runner.reply_to(args["message_id"], **kwargs)

            verify_text = args.get("text") if kind == "text" else None
            verify_caption = caption if kind != "text" else None
        elif kind == "album":
            paths = prepared_paths or []

            async def operation(runner: TelegramRunner) -> Any:
                return await runner.send_album(
                    paths, caption=caption, reply_to=reply_to
                )

            verify_text = None
            verify_caption = caption
        elif kind == "text":
            async def operation(runner: TelegramRunner) -> Any:
                return await runner.send_text(
                    args["text"],
                    reply_to=reply_to,
                    parse_mode=parse_mode,
                    link_preview=link_preview,
                )

            verify_text = args["text"]
            verify_caption = None
        else:
            path = prepared_path
            send_method = self._send_method(kind)

            async def operation(runner: TelegramRunner) -> Any:
                return await send_method(
                    runner, path, caption=caption, reply_to=reply_to
                )

            verify_text = None
            verify_caption = caption

        async def verify(runner: TelegramRunner) -> Any:
            if kind == "album":
                # Album delivery is not atomic; allow a short settle window
                # before deciding the attempt did not reach the server.
                for _ in range(10):
                    records = await runner.get_messages(limit=20)
                    matched = [
                        record.as_dict()
                        for record in records
                        if (record.message_id or 0) > baseline
                        and (caption is None or record.text == caption)
                    ][: len(uploads)]
                    if len(matched) >= len(uploads):
                        return matched
                    await self.sleep(0.2)
                return None
            return await self._find_sent(
                runner,
                baseline=baseline,
                text=verify_text,
                caption=verify_caption,
                media=kind,
            )

        result = await self._with_runner(
            operation, verify=verify, max_attempts=3
        )
        for upload in uploads:
            self._drop_upload(upload)
        return _record_dict(result)

    @staticmethod
    def _send_method(kind: str) -> Callable[..., Awaitable[Any]]:
        return {
            "photo": TelegramRunner.send_photo,
            "video": TelegramRunner.send_video,
            "document": TelegramRunner.send_document,
            "voice": TelegramRunner.send_voice,
        }[kind]

    async def _dispatch_nonretryable(
        self, operation: Callable[[TelegramRunner], Awaitable[Any]]
    ) -> Any:
        try:
            return await self._with_runner(operation, max_attempts=1)
        except NetworkUnavailable:
            await self._invalidate_connection()
            raise NetworkUnavailable(
                "the action may have reached Telegram; verify the message "
                "state before retrying"
            )

    async def _dispatch_messages(self, args: dict[str, Any]) -> Any:
        async def operation(runner: TelegramRunner) -> Any:
            return await runner.get_messages(
                limit=args.get("limit"),
                ids=args.get("ids"),
                search=args.get("search"),
            )

        return _record_dict(await self._with_runner(operation))

    async def _dispatch_wait(self, args: dict[str, Any]) -> Any:
        async def operation(runner: TelegramRunner) -> Any:
            return await runner.wait_for_message(
                query=args.get("query"),
                timeout=args["timeout"],
                limit=args["limit"],
                since_id=args.get("since_id"),
                from_self=args.get("from_self"),
            )

        record = await self._with_runner(operation, max_attempts=2)
        return record.as_dict() if isinstance(record, MessageRecord) else record

    async def _dispatch_delivery(self, args: dict[str, Any]) -> dict[str, Any]:
        def read() -> dict[str, Any]:
            return {
                "chat_id": self.chat_id,
                "bot_outputs": self._checks.bot_outputs(
                    tg_message_id=args.get("message_id"),
                    correlation_id=args.get("correlation_id"),
                    limit=args["limit"],
                ),
                "media_assets": self._checks.media_assets(
                    tg_message_id=args.get("message_id"),
                    limit=args["limit"],
                ),
            }

        return await asyncio.to_thread(read)

    async def _dispatch_member_state(self, args: dict[str, Any]) -> Any:
        user_id = args["user_id"]

        async def operation(runner: TelegramRunner) -> Any:
            client = runner.client
            return await client.get_permissions(self.chat_id, user_id)

        try:
            permissions = await self._with_runner(operation)
        except Exception as exc:
            if type(exc).__name__ in {
                "UserNotParticipantError",
                "ChannelPrivateError",
            }:
                return {"user_id": user_id, "status": "not_participant"}
            raise
        result: dict[str, Any] = {
            "user_id": user_id,
            "status": type(permissions).__name__,
        }
        for name in ("is_admin", "is_creator", "is_banned"):
            value = getattr(permissions, name, None)
            if isinstance(value, bool):
                result[name] = value
        return result

    async def _dispatch_scenario(self, spec: dict[str, Any]) -> Any:
        async def operation(runner: TelegramRunner) -> Any:
            return await run_scenario_spec(runner, spec)

        try:
            result = await self._with_runner(operation, max_attempts=1)
        except NetworkUnavailable:
            await self._invalidate_connection()
            raise
        return result.as_dict()

    async def _dispatch_cleanup(self, args: dict[str, Any]) -> dict[str, Any]:
        async def operation(runner: TelegramRunner) -> Any:
            if "ids" in args:
                return await runner.delete_own_messages(args["ids"])
            return await runner.delete_last_own(args["last"])

        deleted = await self._dispatch_nonretryable(operation)
        return {"deleted": list(deleted)}

    # -- browser operations ------------------------------------------------

    async def _default_browser_opener(self) -> tuple[Any, Any]:
        return await open_browser_runner(
            TEST_CHAT_ID, screenshot_dir=self.config.screenshots_dir
        )

    async def _dispatch_screenshot(self, label: str) -> dict[str, Any]:
        runner: BrowserRunner | None = None
        session: BrowserSession | None = None
        try:
            runner, session = await self._browser_opener()
            auth = runner.authentication
            if auth is None or auth.state != browser_auth.AUTHENTICATED:
                raise BrowserLoginRequired(
                    "the gateway browser profile is not authenticated"
                )
            path = await runner.capture_failure_screenshot(label)
            if not path:
                raise BrowserUiError("screenshot could not be written")
            return {
                "path": path,
                "chat_title": runner.chat_title,
                "transport": "browser",
                "authenticated": True,
            }
        except (BrowserUnavailable, BrowserLoginRequired,
                BrowserSessionRevoked) as exc:
            raise EmbeddedTabUnavailable(
                "a UI-only screenshot needs the gateway browser; it is "
                "unavailable, and the OpenCode embedded tab is top-level only"
            ) from exc
        finally:
            if session is not None:
                await session.close()

    async def _dispatch_navigate(self) -> dict[str, Any]:
        session: BrowserSession | None = None
        try:
            runner, session = await self._browser_opener()
            return {
                "opened": True,
                "chat_id": self.chat_id,
                "chat_title": runner.chat_title,
                "transport": "browser",
                "authenticated": True,
            }
        except (BrowserUnavailable, BrowserLoginRequired,
                BrowserSessionRevoked) as exc:
            raise EmbeddedTabUnavailable(
                "a UI-only navigation needs the gateway browser; it is "
                "unavailable, and the OpenCode embedded tab is top-level only"
            ) from exc
        finally:
            if session is not None:
                await session.close()

    # -- locks -------------------------------------------------------------

    def _lock_acquire(
        self, args: dict[str, Any], request: Request
    ) -> dict[str, Any]:
        owner = args.get("owner") or request.owner or "anonymous"
        token = self._scenario.acquire(owner, args["ttl"])
        return {
            "token": token,
            "owner": owner,
            "expires_in": args["ttl"],
        }

    def _lock_release(self, args: dict[str, Any]) -> dict[str, Any]:
        released = self._scenario.release(args["token"])
        if not released:
            raise ProtocolError("unknown or expired scenario lock token")
        return {"released": True}

    # -- artifacts ---------------------------------------------------------

    def _prune_artifacts(self, older_than_hours: int) -> dict[str, Any]:
        cutoff = time.time() - max(1, int(older_than_hours)) * 3600
        removed_files = 0
        removed_bytes = 0
        for directory in (self.config.uploads_dir, self.config.screenshots_dir):
            if not directory.is_dir():
                continue
            for entry in directory.iterdir():
                try:
                    if entry.is_symlink() or not entry.is_file():
                        continue
                    stat = entry.stat()
                except OSError:
                    continue
                if stat.st_mtime >= cutoff:
                    continue
                try:
                    entry.unlink()
                except OSError:
                    continue
                removed_files += 1
                removed_bytes += int(stat.st_size)
        return {
            "removed_files": removed_files,
            "removed_bytes": removed_bytes,
            "older_than_hours": older_than_hours,
        }


# ---------------------------------------------------------------------------
# Server
# ---------------------------------------------------------------------------


async def _handle_client(
    service: GatewayService,
    config: GatewayConfig,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    try:
        try:
            line = await asyncio.wait_for(
                reader.readline(), config.handshake_timeout
            )
        except (asyncio.TimeoutError, ConnectionError, ValueError):
            return
        if not line:
            return
        if len(line) > MAX_LINE_BYTES:
            response = error_response(
                None, None, BAD_REQUEST, "request line is too large"
            )
        else:
            response = await service.dispatch_line(line)
        writer.write(response.encode())
        await writer.drain()
        logger.info(
            "request op=%s ok=%s duration_ms=%s",
            response.op, response.ok, response.duration_ms,
        )
    except Exception:
        logger.exception("connection handler failed")
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


def _install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass


async def serve(config: GatewayConfig) -> int:
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    lock = ProcessLock(config.lock_path)
    if not lock.acquire():
        logger.error("another gateway process already owns %s", config.lock_path)
        return 1

    config.data_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            config.data_dir.chmod(0o700)
        except OSError:
            pass

    service = GatewayService(config)
    await service.start()

    server: asyncio.AbstractServer | None = None
    try:
        if config.socket_path is not None:
            if not hasattr(asyncio, "start_unix_server"):
                logger.error("Unix sockets are not supported on this platform")
                return 1
            config.socket_path.parent.mkdir(parents=True, exist_ok=True)
            if os.name == "posix":
                try:
                    config.socket_path.parent.chmod(0o750)
                except OSError:
                    pass
            try:
                if config.socket_path.exists() or config.socket_path.is_symlink():
                    config.socket_path.unlink()
            except OSError:
                pass
            server = await asyncio.start_unix_server(
                lambda r, w: _handle_client(service, config, r, w),
                path=str(config.socket_path),
                limit=MAX_LINE_BYTES,
            )
            if os.name == "posix":
                try:
                    os.chmod(config.socket_path, 0o660)
                except OSError:
                    pass
        else:
            server = await asyncio.start_server(
                lambda r, w: _handle_client(service, config, r, w),
                host=config.tcp_host,
                port=config.tcp_port,
                limit=MAX_LINE_BYTES,
            )
        logger.info(
            "gateway listening endpoint=%s pid=%s", config.endpoint, os.getpid()
        )
        stop = asyncio.Event()
        _install_signal_handlers(stop)
        await stop.wait()
        return 0
    finally:
        if server is not None:
            server.close()
            try:
                await server.wait_closed()
            except Exception:
                pass
        await service.stop()
        if os.name == "posix" and config.socket_path is not None:
            try:
                config.socket_path.unlink()
            except OSError:
                pass
        lock.release()


async def _connect_gateway(config: GatewayConfig) -> tuple[
    asyncio.StreamReader, asyncio.StreamWriter
]:
    if config.socket_path is not None:
        return await asyncio.open_unix_connection(
            path=str(config.socket_path), limit=MAX_LINE_BYTES
        )
    return await asyncio.open_connection(
        config.tcp_host, config.tcp_port, limit=MAX_LINE_BYTES
    )


async def relay(config: GatewayConfig) -> int:
    """Forward one JSON line from stdin to the running gateway and back."""
    raw = sys.stdin.buffer.readline(MAX_LINE_BYTES + 1)
    if not raw or len(raw) > MAX_LINE_BYTES:
        sys.stdout.buffer.write(
            error_response(
                None, None, BAD_REQUEST, "relay received no valid request line"
            ).encode()
        )
        sys.stdout.buffer.flush()
        return 2
    try:
        reader, writer = await _connect_gateway(config)
    except (OSError, ConnectionError, asyncio.TimeoutError):
        sys.stdout.buffer.write(
            error_response(
                None,
                None,
                NETWORK_UNAVAILABLE,
                "the gateway is not reachable over its local socket",
                retryable=True,
            ).encode()
        )
        sys.stdout.buffer.flush()
        return 5
    try:
        writer.write(raw if raw.endswith(b"\n") else raw + b"\n")
        await writer.drain()
        response = await asyncio.wait_for(
            reader.readline(), config.handshake_timeout
        )
    except (OSError, ConnectionError, asyncio.TimeoutError):
        response = error_response(
            None,
            None,
            NETWORK_UNAVAILABLE,
            "the gateway did not answer in time",
            retryable=True,
        ).encode()
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
    if not response:
        response = error_response(
            None, None, NETWORK_UNAVAILABLE, "empty gateway response"
        ).encode()
    sys.stdout.buffer.write(response)
    if not response.endswith(b"\n"):
        sys.stdout.buffer.write(b"\n")
    sys.stdout.buffer.flush()
    return 0


# ---------------------------------------------------------------------------
# One-time interactive login (owner action)
# ---------------------------------------------------------------------------


async def interactive_login(
    config: GatewayConfig, *, qr: bool = False, phone: str | None = None
) -> int:
    """Authorize the dedicated test account in a real TTY.

    QR codes and login codes are printed only to the owner's terminal.  They
    are never written to a log, artifact or prompt.
    """
    if not sys.stdin.isatty():
        raise ProtocolError(
            "interactive login requires a TTY; run it directly over SSH"
        )
    # ``/run/adminbot-e2e`` is a systemd RuntimeDirectory and disappears when
    # the service stops.  Fall back to the durable data dir for the login lock
    # so a non-root service user can still run the one-time authorization.
    lock_path = config.lock_path
    if not lock_path.parent.exists():
        try:
            config.data_dir.mkdir(parents=True, exist_ok=True)
            lock_path = config.data_dir / "gateway.lock"
        except OSError:
            pass
    lock = ProcessLock(lock_path)
    if not lock.acquire():
        raise GatewayBusy(
            "the gateway service is running; stop it before interactive login"
        )
    client = None
    try:
        client = build_client()
        await client.connect()
        if await client.is_user_authorized():
            me = await client.get_me()
            print(
                json.dumps(
                    {
                        "authorized": True,
                        "already_authorized": True,
                        "user_id": getattr(me, "id", None),
                        "username": getattr(me, "username", None),
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if qr:
            qr_login = await client.qr_login()
            print(qr_login.url)
            try:
                await qr_login.wait()
            except Exception as exc:
                if type(exc).__name__ == "SessionPasswordNeededError":
                    await client.sign_in(
                        password=getpass.getpass("Telegram 2FA password: ")
                    )
                else:
                    raise
        else:
            start_kwargs: dict[str, Any] = {
                "password": lambda: getpass.getpass(
                    "Telegram 2FA password: "
                ),
                "code_callback": lambda: input("Telegram login code: "),
            }
            if phone:
                start_kwargs["phone"] = phone
            await client.start(**start_kwargs)
        authorized = await client.is_user_authorized()
        me = await client.get_me() if authorized else None
        print(
            json.dumps(
                {
                    "authorized": bool(authorized),
                    "user_id": getattr(me, "id", None),
                    "username": getattr(me, "username", None),
                },
                ensure_ascii=False,
            )
        )
        return 0 if authorized else 3
    finally:
        if client is not None:
            # Never log out: this is the durable session.
            try:
                await client.disconnect()
            except Exception:
                pass
        lock.release()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.telegram_e2e.gateway",
        description="Single-owner Telegram E2E gateway (adminbot «Тестовая»)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="run the long-lived gateway")
    sub.add_parser("relay", help="forward one JSON request over stdin/stdout")
    login = sub.add_parser(
        "login", help="interactive QR/code login (owner, TTY only)"
    )
    login.add_argument("--qr", action="store_true", help="use QR login")
    login.add_argument("--phone", default=None, help="phone number (TTY only)")
    args = parser.parse_args(argv)

    try:
        config = resolve_config()
        if args.command == "serve":
            return asyncio.run(serve(config))
        if args.command == "relay":
            return asyncio.run(relay(config))
        if args.command == "login":
            return asyncio.run(
                interactive_login(config, qr=args.qr, phone=args.phone)
            )
    except (ProtocolError, GatewayBusy, SafetyError, ValueError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    except (OSError, GatewayUnavailable) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 5
    except Exception as exc:  # login/transport failures without secrets
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
