"""Published loopback endpoint of the local Telegram Web runner.

``browser_gateway serve`` normally binds ``127.0.0.1:8799``.  When that port is
already held by an unrelated process, the runner binds a free loopback port
instead and publishes the *actual* endpoint to a small state file, so agents do
not have to juggle ports: the CLI discovers it automatically.

The file contains only a loopback host, a port, the runner pid and a
timestamp — never credentials, profile paths or session data.  The runner
writes it atomically with owner-only permissions; the CLI treats a missing,
malformed or non-loopback file as "no published endpoint" and falls back to the
documented defaults.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from tools.telegram_e2e.browser import E2E_HOME, STATE_SUBDIR

ENDPOINT_FILE_ENV = "ADMINBOT_E2E_ENDPOINT_FILE"
DEFAULT_ENDPOINT_FILE = E2E_HOME / STATE_SUBDIR / "endpoint.json"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
TRANSPORT_TCP = "tcp"


def endpoint_file_path(explicit: str | os.PathLike[str] | None = None) -> Path:
    """Resolve the endpoint state file (explicit -> env -> canonical default)."""
    raw = explicit if explicit is not None else os.getenv(ENDPOINT_FILE_ENV)
    if raw is None or str(raw).strip() == "":
        return DEFAULT_ENDPOINT_FILE
    return Path(raw).expanduser()


def parse_tcp_endpoint(raw: str) -> tuple[str, int]:
    """Parse ``host:port`` and refuse anything but a loopback address."""
    text = str(raw).strip()
    if ":" not in text:
        raise ValueError("TCP endpoint must be host:port")
    host, port_text = text.rsplit(":", 1)
    host = host.strip("[]")
    if host not in LOOPBACK_HOSTS:
        raise ValueError("the runner may bind only to a loopback address")
    try:
        port = int(port_text)
    except ValueError as exc:
        raise ValueError("TCP port must be an integer") from exc
    if not 0 <= port <= 65535:
        raise ValueError("TCP port is out of range")
    return host, port


@dataclass(frozen=True)
class RunnerEndpoint:
    """Actual loopback endpoint of one running runner process."""

    host: str
    port: int
    pid: int | None = None

    @property
    def label(self) -> str:
        return f"{TRANSPORT_TCP}:{self.host}:{self.port}"

    def as_dict(self) -> dict[str, object]:
        return {
            "transport": TRANSPORT_TCP,
            "host": self.host,
            "port": self.port,
            "pid": self.pid,
            "updated_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
        }


def read_endpoint(
    path: str | os.PathLike[str] | None = None,
) -> RunnerEndpoint | None:
    """Read the published endpoint; ``None`` when absent or not trustworthy."""
    try:
        raw = endpoint_file_path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    transport = data.get("transport")
    if transport not in (None, TRANSPORT_TCP):
        return None
    host = str(data.get("host") or "").strip().strip("[]")
    if host not in LOOPBACK_HOSTS:
        return None
    port = data.get("port")
    if isinstance(port, bool) or not isinstance(port, int):
        return None
    if not 0 < port <= 65535:
        return None
    pid = data.get("pid")
    return RunnerEndpoint(
        host=host, port=port, pid=pid if isinstance(pid, int) else None
    )


def write_endpoint(
    endpoint: RunnerEndpoint,
    path: str | os.PathLike[str] | None = None,
) -> Path:
    """Atomically publish ``endpoint`` with owner-only permissions."""
    target = endpoint_file_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(endpoint.as_dict(), ensure_ascii=False) + "\n"
    handle = tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        prefix=".endpoint-",
        suffix=".json",
        dir=str(target.parent),
        delete=False,
    )
    tmp = Path(handle.name)
    try:
        with handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _chmod_owner_only(tmp)
        os.replace(tmp, target)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    _chmod_owner_only(target)
    return target


def clear_endpoint(
    path: str | os.PathLike[str] | None = None,
    *,
    endpoint: RunnerEndpoint | None = None,
) -> bool:
    """Remove the state file, optionally only when it still names ``endpoint``.

    A runner that exits must not delete a newer runner's publication, so the
    shutdown path passes its own endpoint and the removal is conditional.
    """
    target = endpoint_file_path(path)
    if endpoint is not None:
        current = read_endpoint(target)
        if current is None:
            return False
        if (current.host, current.port) != (endpoint.host, endpoint.port):
            return False
    try:
        target.unlink()
        return True
    except OSError:
        return False


def _chmod_owner_only(path: Path) -> None:
    # POSIX honours 0o600.  Windows only tracks the read-only bit, so this is a
    # best-effort no-op there; the file never contains a secret.
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


__all__ = [
    "DEFAULT_ENDPOINT_FILE",
    "ENDPOINT_FILE_ENV",
    "LOOPBACK_HOSTS",
    "RunnerEndpoint",
    "clear_endpoint",
    "endpoint_file_path",
    "parse_tcp_endpoint",
    "read_endpoint",
    "write_endpoint",
]
