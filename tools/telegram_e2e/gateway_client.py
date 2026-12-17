"""Local client for the Telegram E2E browser runner.

The canonical runner is a local process on the owner's machine.  The old SSH
Telethon gateway and its relay are retired: ``mode="ssh"`` is a typed
``TransportRetired`` error and never opens a network/MTProto channel.  This
module only frames one JSON request/response for the local runner.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any

from tools.telegram_e2e.browser import DEFAULT_UPLOADS_DIR
from tools.telegram_e2e.endpoint import parse_tcp_endpoint, read_endpoint
from tools.telegram_e2e.errors import (
    GatewayUnavailable,
    ProtocolError,
    TransportRetired,
)
from tools.telegram_e2e.protocol import (
    MAX_LINE_BYTES,
    Response,
    decode_response,
    encode_request,
    error_response,
    parse_request,
)

DEFAULT_MODE = "local"
DEFAULT_SOCKET = "/run/adminbot-e2e/gateway.sock"
DEFAULT_TCP = ("127.0.0.1", 8799)
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def _resolve_local_endpoint_detail(
) -> tuple[Path | None, str | None, int | None, str]:
    """Resolve the local runner endpoint and where it came from.

    Precedence: explicit env override, then the endpoint published by the
    running ``browser_gateway serve``, then the platform default.  The runner
    may have fallen back to another loopback port when the default was busy,
    so the published file is authoritative over the hardcoded default.
    """
    tcp = os.getenv("ADMINBOT_E2E_TCP", "").strip()
    if tcp:
        try:
            host, port = parse_tcp_endpoint(tcp)
        except ValueError as exc:
            raise GatewayUnavailable(
                "ADMINBOT_E2E_TCP must be host:port"
            ) from exc
        return None, host, port, "env"
    socket = os.getenv("ADMINBOT_E2E_SOCKET", "").strip()
    if socket:
        return Path(socket).expanduser(), None, None, "env"
    published = read_endpoint()
    if published is not None:
        return None, published.host, published.port, "state"
    if os.name == "posix":
        return Path(DEFAULT_SOCKET), None, None, "default"
    return None, DEFAULT_TCP[0], DEFAULT_TCP[1], "default"


def _resolve_local_endpoint() -> tuple[Path | None, str | None, int | None]:
    socket_path, host, port, _source = _resolve_local_endpoint_detail()
    return socket_path, host, port


class GatewayClient:
    """Synchronous client used by the CLI and any optional MCP adapter."""

    def __init__(
        self,
        *,
        mode: str | None = None,
        timeout: float = 60.0,
        owner: str | None = None,
        local_uploads: str | os.PathLike[str] | None = None,
        local_socket: str | os.PathLike[str] | None = None,
        tcp_host: str | None = None,
        tcp_port: int | None = None,
    ):
        resolved_mode = (mode or os.getenv("ADMINBOT_E2E_MODE") or DEFAULT_MODE)
        resolved_mode = resolved_mode.strip().lower()
        if resolved_mode not in {"local", "ssh"}:
            raise ProtocolError("mode must be 'local' or 'ssh'")
        if resolved_mode == "ssh":
            raise TransportRetired(
                "the SSH Telethon gateway is retired; use --mode local with "
                "the Telegram Web runner"
            )
        self.mode = resolved_mode
        self.timeout = max(1.0, float(timeout))
        self.owner = owner or os.getenv("ADMINBOT_E2E_OWNER") or "agent"
        self._lock = threading.RLock()
        self._local_uploads = self._resolve_uploads(local_uploads)
        if local_socket is not None:
            self._socket_path = Path(local_socket).expanduser()
            self._tcp_host = None
            self._tcp_port = None
            self._endpoint_source = "explicit"
        elif tcp_host is not None and tcp_port is not None:
            self._socket_path = None
            self._tcp_host = str(tcp_host)
            self._tcp_port = int(tcp_port)
            self._endpoint_source = "explicit"
        else:
            (
                self._socket_path,
                self._tcp_host,
                self._tcp_port,
                self._endpoint_source,
            ) = _resolve_local_endpoint_detail()

    # -- public API --------------------------------------------------------

    @staticmethod
    def _resolve_uploads(
        explicit: str | os.PathLike[str] | None,
    ) -> Path:
        """Explicit argument -> env override -> canonical default uploads."""
        if explicit is not None:
            return Path(explicit).expanduser()
        env = os.getenv("ADMINBOT_E2E_UPLOADS", "").strip()
        if env:
            return Path(env).expanduser()
        return DEFAULT_UPLOADS_DIR

    def describe(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "timeout": self.timeout,
            "endpoint": self._endpoint_label(),
        }

    def request(
        self,
        op: str,
        args: dict[str, Any] | None = None,
        *,
        owner: str | None = None,
        scenario_token: str | None = None,
        wait_seconds: float = 0.0,
        timeout: float | None = None,
        request_id: str | None = None,
    ) -> Response:
        """Send one request.

        ``request_id`` is the stable logical request identity.  A caller that
        may retry the same logical mutating operation must reuse it so the
        runner replays the recorded response (or refuses to resend an
        ambiguous effect) instead of repeating it.  Omitting it creates a new
        identity; two independent sends with identical text are separate
        requests and remain independent.
        """
        request = parse_request(
            {
                "protocol": 1,
                "op": op,
                "args": args or {},
                "request_id": request_id or uuid.uuid4().hex,
                "owner": owner or self.owner,
                "scenario_token": scenario_token,
                "wait_seconds": wait_seconds,
            }
        )
        envelope = encode_request(request)
        effective_timeout = max(1.0, float(timeout or self.timeout))
        raw = self._local_roundtrip(envelope, effective_timeout)
        return decode_response(raw)

    def stage_upload(
        self, local_path: str | os.PathLike[str], *, timeout: float | None = None
    ) -> str:
        """Copy a local file to the shared uploads dir and return its path."""
        path = Path(local_path).expanduser()
        if not path.is_file():
            raise ProtocolError(f"file does not exist: {path.name}")
        size = path.stat().st_size
        if size > MAX_UPLOAD_BYTES:
            raise ProtocolError("upload is too large")
        return self._stage_local(path)

    def close(self) -> None:
        return None

    # -- local transport ---------------------------------------------------

    def _endpoint_label(self) -> str:
        if self._socket_path is not None:
            return "unix-socket"
        return f"tcp:{self._tcp_host}:{self._tcp_port}"

    def _local_roundtrip(self, envelope: bytes, timeout: float) -> bytes:
        return asyncio.run(self._local_roundtrip_async(envelope, timeout))

    async def _local_roundtrip_async(
        self, envelope: bytes, timeout: float
    ) -> bytes:
        try:
            if self._socket_path is not None:
                reader, writer = await asyncio.open_unix_connection(
                    path=str(self._socket_path), limit=MAX_LINE_BYTES
                )
            else:
                reader, writer = await asyncio.open_connection(
                    self._tcp_host, self._tcp_port, limit=MAX_LINE_BYTES
                )
        except (OSError, ConnectionError) as exc:
            if self._endpoint_source == "state":
                raise GatewayUnavailable(
                    "the runner endpoint published by `browser_gateway serve` "
                    "has no listener; start the runner again",
                    reason="endpoint_stale",
                ) from exc
            raise GatewayUnavailable(
                "the gateway is not reachable at its local endpoint"
            ) from exc
        try:
            writer.write(envelope)
            await writer.drain()
            raw = await asyncio.wait_for(reader.readline(), timeout)
        except (OSError, ConnectionError, asyncio.TimeoutError) as exc:
            raise GatewayUnavailable(
                "the gateway did not answer in time"
            ) from exc
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
        if not raw:
            raise GatewayUnavailable("the gateway returned an empty response")
        return raw

    def _stage_local(self, path: Path) -> str:
        uploads = self._local_uploads
        try:
            resolved = path.resolve()
            uploads_resolved = uploads.resolve()
            if _is_relative_to(resolved, uploads_resolved):
                return str(resolved)
        except OSError:
            pass
        try:
            if uploads.exists() and not uploads.is_dir():
                raise GatewayUnavailable(
                    "the local uploads path is not a directory"
                )
            uploads.mkdir(parents=True, exist_ok=True)
            target = uploads / _safe_filename(path.name)
            shutil.copy2(path, target)
        except GatewayUnavailable:
            raise
        except OSError as exc:
            raise GatewayUnavailable(
                "the local uploads directory is not usable"
            ) from exc
        return str(target.resolve())

    # -- SSH transport -----------------------------------------------------

def _safe_filename(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name))[:80].strip("._")
    if not stem:
        stem = "upload"
    return f"{uuid.uuid4().hex}-{stem}"


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def transport_error_response(exc: BaseException) -> Response:
    """Turn a client-side transport failure into a protocol response."""
    if isinstance(exc, ProtocolError):
        return error_response(None, None, "bad_request", str(exc))
    if isinstance(exc, TransportRetired):
        return error_response(
            None,
            None,
            "transport_retired",
            str(exc),
            details={"reason": "telethon_retired", "use": "browser_runner"},
        )
    if isinstance(exc, GatewayUnavailable):
        return error_response(
            None,
            None,
            "network_unavailable",
            str(exc),
            retryable=True,
            details={
                "reason": getattr(exc, "reason", "runner_unreachable")
            },
        )
    return error_response(
        None, None, "internal_error", "local gateway client error"
    )


def decode_local_response(raw: bytes) -> Response:
    return decode_response(raw)


__all__ = [
    "DEFAULT_MODE",
    "GatewayClient",
    "transport_error_response",
]
