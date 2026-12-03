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
import shlex
import shutil
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tools.telegram_e2e.errors import (
    GatewayUnavailable,
    ProtocolError,
    TransportRetired,
)
from tools.telegram_e2e.paths import repo_root, repository_roots
from tools.telegram_e2e.protocol import (
    MAX_LINE_BYTES,
    Response,
    decode_response,
    encode_request,
    error_response,
    parse_request,
)

DEFAULT_MODE = "local"
DEFAULT_REMOTE_PYTHON = "/opt/adminbot-e2e/venv/bin/python"
DEFAULT_REMOTE_DIR = "/var/www/admin_bot"
DEFAULT_REMOTE_UPLOADS = "/var/lib/adminbot-e2e/uploads"
DEFAULT_REMOTE_OWNER = "adminbot-e2e"
DEFAULT_SOCKET = "/run/adminbot-e2e/gateway.sock"
DEFAULT_TCP = ("127.0.0.1", 8799)
MAX_UPLOAD_BYTES = 50 * 1024 * 1024

_SAFE_REMOTE_PATH = re.compile(r"^[A-Za-z0-9_./-]+$")
_SAFE_OWNER = re.compile(r"^[a-z_][a-z0-9_-]*$")
_IPV4 = re.compile(r"^[0-9]{1,3}(?:\.[0-9]{1,3}){3}$")


@dataclass(frozen=True)
class SshSettings:
    host: str
    port: int
    user: str
    password: str | None
    key_filename: str | None
    known_hosts: str | None
    remote_python: str
    remote_dir: str
    remote_uploads: str
    remote_owner: str

    def describe(self) -> dict[str, Any]:
        # Never include the password or key material.
        return {
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "auth": "key" if self.key_filename else "password",
            "remote_python": self.remote_python,
            "remote_dir": self.remote_dir,
            "remote_uploads": self.remote_uploads,
            "remote_owner": self.remote_owner,
        }


def find_deploy_commands() -> Path | None:
    explicit = os.getenv("ADMINBOT_DEPLOY_COMMANDS")
    if explicit and Path(explicit).expanduser().is_file():
        return Path(explicit).expanduser().resolve()
    candidates: list[Path] = [Path.cwd() / "deploy_commands.txt"]
    for root in (repo_root(), *repository_roots()):
        candidates.append(root / "deploy_commands.txt")
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        try:
            if candidate.is_file():
                return candidate.resolve()
        except OSError:
            continue
    return None


def _last_match(pattern: str, text: str) -> str | None:
    matches = re.findall(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
    if not matches:
        return None
    value = matches[-1]
    if isinstance(value, tuple):
        value = next((item for item in value if item), "")
    return str(value).strip() or None


def _read_deploy_fields() -> dict[str, str]:
    path = find_deploy_commands()
    if path is None:
        return {}
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return {}
    fields: dict[str, str] = {}
    host = _last_match(
        r"^\s*(?:New\s+VPS\s+IP|IP|SSH\s+host|Host)\s*[:=]\s*([0-9A-Fa-f:.]+)\s*$",
        text,
    )
    port = _last_match(
        r"^\s*(?:SSH\s+port|Port)\s*[:=]\s*([0-9]{1,5})\s*$", text
    )
    user = _last_match(
        r"^\s*SSH\s+user\s*[:=]\s*([A-Za-z0-9_.-]+)", text
    )
    password = _last_match(
        r"^\s*(?:SSH\s+password[^:\n]*|pass)\s*[:=]\s*(\S+)\s*$", text
    )
    if host:
        fields["host"] = host
    if port:
        fields["port"] = port
    if user:
        fields["user"] = user
    if password:
        fields["password"] = password
    return fields


def load_ssh_settings() -> SshSettings:
    """Resolve SSH settings from env, then the untracked deploy file.

    Environment variables take precedence:
    ``ADMINBOT_E2E_SSH_HOST``, ``_PORT``, ``_USER``, ``_PASSWORD``, ``_KEY``,
    ``_KNOWN_HOSTS``.  ``DEPLOY_SSH_PASSWORD`` is accepted as a fallback.
    Values are never logged or returned in ``describe()``.
    """
    fields = _read_deploy_fields()

    host = (
        os.getenv("ADMINBOT_E2E_SSH_HOST")
        or fields.get("host")
        or ""
    ).strip()
    if not host:
        raise GatewayUnavailable(
            "the gateway SSH host is not configured; set "
            "ADMINBOT_E2E_SSH_HOST or place deploy_commands.txt"
        )
    raw_port = os.getenv("ADMINBOT_E2E_SSH_PORT") or fields.get("port") or "22"
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise GatewayUnavailable("the gateway SSH port is not an integer") from exc
    if not 1 <= port <= 65535:
        raise GatewayUnavailable("the gateway SSH port is out of range")

    user = (
        os.getenv("ADMINBOT_E2E_SSH_USER") or fields.get("user") or "root"
    ).strip()
    password = (
        os.getenv("ADMINBOT_E2E_SSH_PASSWORD")
        or os.getenv("DEPLOY_SSH_PASSWORD")
        or fields.get("password")
        or None
    )
    key = os.getenv("ADMINBOT_E2E_SSH_KEY") or None
    known_hosts = os.getenv("ADMINBOT_E2E_SSH_KNOWN_HOSTS") or None

    remote_python = os.getenv(
        "ADMINBOT_E2E_REMOTE_PYTHON", DEFAULT_REMOTE_PYTHON
    )
    remote_dir = os.getenv("ADMINBOT_E2E_REMOTE_DIR", DEFAULT_REMOTE_DIR)
    remote_uploads = os.getenv(
        "ADMINBOT_E2E_REMOTE_UPLOADS", DEFAULT_REMOTE_UPLOADS
    )
    remote_owner = os.getenv("ADMINBOT_E2E_REMOTE_OWNER", DEFAULT_REMOTE_OWNER)
    for name, value in (
        ("remote python", remote_python),
        ("remote dir", remote_dir),
        ("remote uploads", remote_uploads),
    ):
        if not _SAFE_REMOTE_PATH.match(value):
            raise GatewayUnavailable(
                f"the configured {name} path contains unsafe characters"
            )
    if not _SAFE_OWNER.match(remote_owner):
        raise GatewayUnavailable("the gateway remote owner name is unsafe")

    return SshSettings(
        host=host,
        port=port,
        user=user,
        password=str(password) if password else None,
        key_filename=str(key) if key else None,
        known_hosts=str(known_hosts) if known_hosts else None,
        remote_python=str(remote_python),
        remote_dir=str(remote_dir),
        remote_uploads=str(remote_uploads),
        remote_owner=str(remote_owner),
    )


def _resolve_local_endpoint() -> tuple[Path | None, str | None, int | None]:
    tcp = os.getenv("ADMINBOT_E2E_TCP", "").strip()
    if tcp:
        host, _, port_text = tcp.rpartition(":")
        if host and port_text.isdigit():
            return None, host.strip("[]"), int(port_text)
        raise GatewayUnavailable("ADMINBOT_E2E_TCP must be host:port")
    socket = os.getenv("ADMINBOT_E2E_SOCKET", "").strip()
    if socket:
        return Path(socket).expanduser(), None, None
    if os.name == "posix":
        return Path(DEFAULT_SOCKET), None, None
    return None, DEFAULT_TCP[0], DEFAULT_TCP[1]


class GatewayClient:
    """Synchronous client used by the CLI and any optional MCP adapter."""

    def __init__(
        self,
        *,
        mode: str | None = None,
        timeout: float = 60.0,
        ssh: SshSettings | None = None,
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
        self._ssh = ssh
        self._ssh_client: Any = None
        self._lock = threading.RLock()
        self._local_uploads = (
            Path(local_uploads).expanduser()
            if local_uploads is not None
            else (
                Path(os.getenv("ADMINBOT_E2E_UPLOADS")).expanduser()
                if os.getenv("ADMINBOT_E2E_UPLOADS")
                else None
            )
        )
        if local_socket is not None:
            self._socket_path = Path(local_socket).expanduser()
            self._tcp_host = None
            self._tcp_port = None
        elif tcp_host is not None and tcp_port is not None:
            self._socket_path = None
            self._tcp_host = str(tcp_host)
            self._tcp_port = int(tcp_port)
        else:
            self._socket_path, self._tcp_host, self._tcp_port = (
                _resolve_local_endpoint()
            )

    # -- public API --------------------------------------------------------

    def describe(self) -> dict[str, Any]:
        data: dict[str, Any] = {"mode": self.mode, "timeout": self.timeout}
        if self.mode == "ssh":
            data["ssh"] = self._settings().describe()
        else:
            data["endpoint"] = self._endpoint_label()
        return data

    def request(
        self,
        op: str,
        args: dict[str, Any] | None = None,
        *,
        owner: str | None = None,
        scenario_token: str | None = None,
        wait_seconds: float = 0.0,
        timeout: float | None = None,
    ) -> Response:
        request = parse_request(
            {
                "protocol": 1,
                "op": op,
                "args": args or {},
                "request_id": uuid.uuid4().hex,
                "owner": owner or self.owner,
                "scenario_token": scenario_token,
                "wait_seconds": wait_seconds,
            }
        )
        envelope = encode_request(request)
        effective_timeout = max(1.0, float(timeout or self.timeout))
        if self.mode == "local":
            raw = self._local_roundtrip(envelope, effective_timeout)
        else:
            raw = self._ssh_roundtrip(envelope, effective_timeout)
        return decode_response(raw)

    def stage_upload(
        self, local_path: str | os.PathLike[str], *, timeout: float | None = None
    ) -> str:
        """Copy a local file to the gateway uploads dir and return its path."""
        path = Path(local_path).expanduser()
        if not path.is_file():
            raise ProtocolError(f"file does not exist: {path.name}")
        size = path.stat().st_size
        if size > MAX_UPLOAD_BYTES:
            raise ProtocolError("upload is too large")
        if self.mode == "local":
            return self._stage_local(path)
        return self._stage_ssh(path, timeout=timeout)

    def close(self) -> None:
        if self._ssh_client is not None:
            try:
                self._ssh_client.close()
            except Exception:
                pass
            self._ssh_client = None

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
        if uploads is None:
            raise GatewayUnavailable(
                "local mode needs ADMINBOT_E2E_UPLOADS pointing at the "
                "gateway uploads directory"
            )
        try:
            resolved = path.resolve()
            uploads_resolved = uploads.resolve()
            if _is_relative_to(resolved, uploads_resolved):
                return str(resolved)
        except OSError:
            pass
        uploads.mkdir(parents=True, exist_ok=True)
        target = uploads / _safe_filename(path.name)
        shutil.copy2(path, target)
        return str(target.resolve())

    # -- SSH transport -----------------------------------------------------

    def _settings(self) -> SshSettings:
        if self._ssh is None:
            self._ssh = load_ssh_settings()
        return self._ssh

    def _ensure_ssh(self) -> Any:
        client = self._ssh_client
        if client is not None:
            transport = client.get_transport()
            if transport is not None and transport.is_active():
                return client
            self.close()
        try:
            import paramiko
        except ImportError as exc:  # pragma: no cover - local env dependent
            raise GatewayUnavailable(
                "Paramiko is required for the SSH client path; install it in "
                "the local tool environment"
            ) from exc
        settings = self._settings()
        ssh = paramiko.SSHClient()
        if settings.known_hosts:
            ssh.load_host_keys(settings.known_hosts)
        else:
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            ssh.connect(
                settings.host,
                port=settings.port,
                username=settings.user,
                password=settings.password,
                key_filename=settings.key_filename,
                timeout=self.timeout,
                banner_timeout=self.timeout,
                auth_timeout=self.timeout,
                allow_agent=True,
                look_for_keys=settings.key_filename is None,
            )
        except Exception as exc:
            try:
                ssh.close()
            except Exception:
                pass
            # Never include the exception text: it can contain host/user.
            raise GatewayUnavailable(
                "could not open the SSH channel to the gateway host"
            ) from exc
        self._ssh_client = ssh
        return ssh

    def _relay_command(self) -> str:
        settings = self._settings()
        env_prefix = ""
        for name in ("ADMINBOT_E2E_SOCKET", "ADMINBOT_E2E_TCP"):
            value = os.getenv(name)
            if value:
                env_prefix += f"{name}={shlex.quote(value)} "
        return (
            f"cd {shlex.quote(settings.remote_dir)} && "
            f"{env_prefix}"
            f"PYTHONPATH={shlex.quote(settings.remote_dir)} "
            f"{shlex.quote(settings.remote_python)} "
            "-m tools.telegram_e2e.gateway relay"
        )

    def _ssh_roundtrip(self, envelope: bytes, timeout: float) -> bytes:
        with self._lock:
            return self._ssh_roundtrip_locked(envelope, timeout)

    def _ssh_roundtrip_locked(
        self, envelope: bytes, timeout: float
    ) -> bytes:
        ssh = self._ensure_ssh()
        try:
            stdin, stdout, stderr = ssh.exec_command(
                self._relay_command(), timeout=timeout
            )
            stdin.write(envelope)
            stdin.flush()
            try:
                stdin.channel.shutdown_write()
            except Exception:
                pass
            channel = stdout.channel
            channel.settimeout(timeout)
            buffer = b""
            while b"\n" not in buffer:
                chunk = channel.recv(65536)
                if not chunk:
                    break
                buffer += chunk
                if len(buffer) > 4 * 1024 * 1024:
                    break
        except Exception as exc:
            self.close()
            raise GatewayUnavailable(
                "the SSH relay to the gateway failed"
            ) from exc
        if not buffer.strip():
            self.close()
            raise GatewayUnavailable(
                "the gateway relay returned no response"
            )
        return buffer

    def _stage_ssh(self, path: Path, *, timeout: float | None) -> str:
        with self._lock:
            return self._stage_ssh_locked(path, timeout=timeout)

    def _stage_ssh_locked(self, path: Path, *, timeout: float | None) -> str:
        settings = self._settings()
        ssh = self._ensure_ssh()
        effective_timeout = max(1.0, float(timeout or self.timeout))
        remote_dir = settings.remote_uploads
        target = f"{remote_dir.rstrip('/')}/{_safe_filename(path.name)}"
        try:
            sftp = ssh.open_sftp()
        except Exception as exc:
            raise GatewayUnavailable("SFTP is not available on the gateway") from exc
        try:
            sftp.get_channel().settimeout(effective_timeout)
            try:
                sftp.stat(remote_dir)
            except OSError:
                # Parent must already exist (created by the systemd unit).
                sftp.mkdir(remote_dir)
            sftp.put(str(path), target)
            try:
                sftp.chmod(target, 0o600)
            except OSError:
                pass
        except Exception as exc:
            raise GatewayUnavailable(
                "the upload could not be staged on the gateway host"
            ) from exc
        finally:
            try:
                sftp.close()
            except Exception:
                pass

        # The gateway runs as its own service user; hand the staged file over
        # so it can read it.  The deploy SSH user is expected to be root or a
        # member/owner of the gateway data dir.
        command = (
            f"chown {shlex.quote(settings.remote_owner)}:"
            f"{shlex.quote(settings.remote_owner)} {shlex.quote(target)} && "
            f"chmod 0600 {shlex.quote(target)}"
        )
        try:
            stdin, stdout, _ = ssh.exec_command(command, timeout=effective_timeout)
            stdin.close()
            if stdout.channel.recv_exit_status() != 0:
                raise GatewayUnavailable(
                    "the upload could not be handed to the gateway user"
                )
        except GatewayUnavailable:
            raise
        except Exception as exc:
            raise GatewayUnavailable(
                "the upload ownership handoff failed"
            ) from exc
        return target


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
            details={"reason": "runner_unreachable"},
        )
    return error_response(
        None, None, "internal_error", "local gateway client error"
    )


def decode_local_response(raw: bytes) -> Response:
    return decode_response(raw)


__all__ = [
    "DEFAULT_MODE",
    "DEFAULT_REMOTE_DIR",
    "DEFAULT_REMOTE_PYTHON",
    "DEFAULT_REMOTE_UPLOADS",
    "GatewayClient",
    "SshSettings",
    "find_deploy_commands",
    "load_ssh_settings",
    "transport_error_response",
]
