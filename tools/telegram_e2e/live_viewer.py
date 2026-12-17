"""Loopback-only live viewer for the durable Telegram Web Chromium profile.

The viewer uses the *existing* Chromium binary and the *existing* persistent
profile.  It starts Chromium headless with a loopback DevTools endpoint and
serves a local page that mirrors the live page over CDP screencast.  Mouse,
wheel and keyboard input are forwarded to the same page.  No Xvfb/noVNC and no
new browser runtime are required.

Lifecycle contract
------------------

The HTTP surface is started *before* Chromium.  It therefore stays available
(200 + typed state) while the browser is starting, loading, disconnected, in
a tab conflict or waiting for a manual sign-in.  A wrapper that calls
``serve`` can present a stable localhost URL instead of an upstream 502.

``serve`` is a supervisor: it keeps the HTTP surface up and restarts its own
Chromium after a crash.  A stale ``SingletonLock``/``DevToolsActivePort`` left
by a dead container is removed, and a viewer-owned Chromium orphaned by a
killed viewer is reaped, so the next start is not blocked.  The profile data
itself is never cleared, copied or reset.  A live foreign profile owner is
never touched.

The CDP endpoint is not published.  The page talks to the viewer over the
same origin (``/cdp``); the viewer relays the loopback DevTools WebSocket.  A
remote browser panel therefore needs only the one published loopback port.

Security boundaries:

* HTTP and DevTools bind only to ``127.0.0.1``.
* No QR image, token, cookie or CDP URL is written to stdout/evidence/files.
* The page is served only to a loopback Host header.
* The profile is never cleared, copied or reset.
* The viewer owns the profile only while it runs; it never runs a second
  Chromium for the same user-data directory.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from config.test_environment import TEST_CHAT_ID
from tools.telegram_e2e.browser import (
    E2E_HOME,
    LOGS_SUBDIR,
    STATE_SUBDIR,
    profile_persistence,
    resolve_browser_profile_dir,
)
from tools.telegram_e2e.browser_auth import (
    AUTHENTICATED_LIFECYCLE,
    AUTH_REQUIRED,
    BROWSER_STARTING,
    CONNECTION_LOST,
    PAGE_LOADING,
    TAB_CONFLICT,
)
from tools.telegram_e2e.telegram_web import (
    COMPOSER_SELECTORS,
    LOGIN_FORM_SELECTORS,
    QR_SELECTORS,
    chat_url,
    is_canonical_chat_url,
)

VIEWER_LOCK = E2E_HOME / STATE_SUBDIR / "viewer.lock"
VIEWER_STATE = E2E_HOME / STATE_SUBDIR / "viewer.json"
VIEWER_HTML = Path(__file__).resolve().parent / "viewer" / "index.html"
DEFAULT_VIEWER_PORT = 8791
DEFAULT_CDP_PORT = 9222
DEFAULT_CHROMIUM = "/usr/bin/chromium"
CHROMIUM_ENV = "ADMINBOT_E2E_BROWSER_EXECUTABLE"

# Viewer-specific lifecycle states beyond the shared browser vocabulary.
PROFILE_IN_USE = "profile_in_use"
VIEWER_ALREADY_RUNNING = "viewer_already_running"
VIEWER_PORT_IN_USE = "viewer_port_in_use"
VIEWER_STALE_LOCK = "viewer_stale_lock"
VIEWER_START_FAILED = "viewer_start_failed"

# A page that is still on the chat list (or a fresh Telegram Web shell) is
# ``page_loading``; only positive DOM evidence changes the state.
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
# CDP commands the viewer page may relay.  Everything else is refused, so a
# malicious page cannot ask the browser to read cookies or close itself.
_ALLOWED_RELAY_METHODS = frozenset({
    "Page.enable",
    "Page.bringToFront",
    "Page.startScreencast",
    "Page.stopScreencast",
    "Page.screencastFrameAck",
    "Input.dispatchMouseEvent",
    "Input.dispatchKeyEvent",
    "Input.insertText",
    "Runtime.enable",
})


def _relay_message_allowed(payload: bytes) -> bool:
    """True when a browser->CDP message may cross the viewer relay."""
    try:
        message = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return False
    if not isinstance(message, dict):
        return False
    method = message.get("method")
    if method is None:
        # A CDP response from the page has no method.  It cannot cause an
        # action; the page is not expected to send one.
        return isinstance(message.get("id"), int) and (
            "result" in message or "error" in message
        )
    if method not in _ALLOWED_RELAY_METHODS:
        return False
    return isinstance(message.get("id"), int)


_LOOPBACK_ORIGIN_HOSTS = frozenset({"127.0.0.1", "localhost"})


def _origin_allowed(origin: str, viewer_port: int) -> bool:
    """True only for the viewer page's exact own HTTP origin.

    The page is served over plain HTTP on one loopback host and one known
    port.  Another loopback port, another scheme, a path-bearing or missing
    Origin is not this viewer page, so a different local page cannot borrow
    the input/CDP relay.
    """
    value = (origin or "").strip()
    if not value:
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    if parts.scheme.lower() != "http":
        return False
    if parts.username or parts.password:
        return False
    if parts.path or parts.query or parts.fragment:
        return False
    if (parts.hostname or "").lower() not in _LOOPBACK_ORIGIN_HOSTS:
        return False
    try:
        port = parts.port
    except ValueError:
        return False
    if port is None:
        port = 80
    return int(port) == int(viewer_port)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _read_state() -> dict[str, Any] | None:
    try:
        return json.loads(VIEWER_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except OSError:
            pass


def _singleton_owner_alive(profile: Path) -> bool:
    """True when a live Chromium already owns this user-data directory."""
    try:
        target = os.readlink(profile / "SingletonLock")
    except OSError:
        return False
    try:
        pid = int(str(target).rsplit("-", 1)[-1])
    except (TypeError, ValueError):
        return False
    return _pid_alive(pid)


def _clear_stale_profile_lock(profile: Path) -> None:
    """Remove only a Chromium SingletonLock whose owning pid is dead.

    A Docker restart can leave the profile's singleton symlink pointing at a
    process from the previous container.  The profile data itself is preserved;
    only stale runtime locks are removed so one live Chromium can start.
    """
    lock = profile / "SingletonLock"
    try:
        target = os.readlink(lock)
    except OSError:
        return
    try:
        pid = int(str(target).rsplit("-", 1)[-1])
    except (TypeError, ValueError):
        return
    if _pid_alive(pid):
        return
    for name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
        try:
            (profile / name).unlink()
        except OSError:
            pass


def _write_lock(pid: int) -> None:
    VIEWER_LOCK.parent.mkdir(parents=True, exist_ok=True)
    VIEWER_LOCK.write_text(str(pid), encoding="utf-8")
    try:
        os.chmod(VIEWER_LOCK, 0o600)
    except OSError:
        pass


def _clear_state() -> None:
    try:
        VIEWER_LOCK.unlink()
    except OSError:
        pass
    try:
        VIEWER_STATE.unlink()
    except OSError:
        pass


def _http_json(url: str, *, method: str = "GET", timeout: float = 2.0) -> Any:
    request = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def _devtools_active_port_path(profile: Path) -> Path:
    return profile / "DevToolsActivePort"


def _read_devtools_active_port(profile: Path) -> tuple[int, str] | None:
    """Return ``(port, browser_ws_path)`` written by the launched Chromium.

    Chromium writes this file into the user-data directory it owns; a foreign
    browser listening on the same fixed port cannot produce it.  The second
    line is the browser-level DevTools path and is compared with
    ``/json/version`` before any target is listed or created.
    """
    try:
        raw = _devtools_active_port_path(profile).read_text(encoding="utf-8")
    except OSError:
        return None
    lines = raw.splitlines()
    if not lines:
        return None
    try:
        port = int(lines[0].strip())
    except ValueError:
        return None
    browser_path = lines[1].strip() if len(lines) > 1 else ""
    return port, browser_path


def _discard_devtools_active_port(profile: Path) -> None:
    """Remove a stale runtime file; profile data itself is never touched.

    The file only appears while a Chromium owns the profile.  Removing it
    before launch makes a leftover value from a previous container unable to
    masquerade as the endpoint of the new child.
    """
    try:
        _devtools_active_port_path(profile).unlink()
    except OSError:
        pass


def _proc_cmdline(pid: int) -> list[str]:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    return [
        part.decode("utf-8", "replace")
        for part in raw.split(b"\0") if part
    ]


def _process_tree_pids(pid: int) -> list[int]:
    """Return ``pid`` and its live descendants (Linux ``/proc``)."""
    seen: set[int] = set()
    pending = [pid]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        children = Path(f"/proc/{current}/task/{current}/children")
        try:
            raw = children.read_text(encoding="utf-8").split()
        except OSError:
            continue
        pending.extend(int(value) for value in raw if value.isdigit())
    return sorted(seen)


def _listening_socket_inodes(port: int) -> set[str]:
    """Inodes of LISTEN sockets on ``port`` in this network namespace."""
    inodes: set[str] = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lines = Path(table).read_text(encoding="utf-8").splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) < 10 or parts[3] != "0A":
                continue
            try:
                local_port = int(parts[1].rsplit(":", 1)[1], 16)
            except (IndexError, ValueError):
                continue
            if local_port == port:
                inodes.add(parts[9])
    return inodes


def _socket_inodes_for_pids(pids: list[int]) -> set[str]:
    inodes: set[str] = set()
    for pid in pids:
        try:
            fds = os.listdir(f"/proc/{pid}/fd")
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if target.startswith("socket:[") and target.endswith("]"):
                inodes.add(target[8:-1])
    return inodes


def _child_owns_listening_port(pid: int, port: int) -> bool:
    """True only when the launched process tree owns the listening socket.

    Fixed-port Chromium does not write ``DevToolsActivePort``, so this is the
    ownership proof for the ordinary viewer path.  A foreign browser on the
    same port is not a descendant and its socket inode is not in our tree.
    """
    if os.name != "posix" or not Path("/proc/net/tcp").exists():
        return False
    listening = _listening_socket_inodes(port)
    if not listening:
        return False
    pids = _process_tree_pids(pid)
    return bool(listening & _socket_inodes_for_pids(pids))


def _browser_command_line(port: int, timeout: float = 3.0) -> list[str] | None:
    """Ask the endpoint's browser process for its real command line.

    This is the current-launch identity that a foreign listener cannot
    fabricate: the response comes from the browser behind the endpoint, not
    from a marker file.  It uses the same minimal CDP WebSocket client as the
    page relay, so the viewer needs no Playwright install of its own.
    """
    try:
        version = _http_json(f"http://127.0.0.1:{port}/json/version")
    except Exception:
        return None
    ws_url = str(version.get("webSocketDebuggerUrl") or "")
    if not ws_url:
        return None
    result = _cdp_command(
        ws_url, "Browser.getBrowserCommandLine", timeout=timeout
    )
    arguments = result.get("arguments") if isinstance(result, dict) else None
    if not isinstance(arguments, list):
        return None
    return [str(value) for value in arguments]


def _owned_browser_identity(
    port: int, profile: Path, requested_port: int
) -> bool:
    """True only when the endpoint browser names this exact launch/profile."""
    arguments = _browser_command_line(port)
    if arguments is None:
        return False
    profile_value = None
    port_value = None
    for argument in arguments:
        if argument.startswith("--user-data-dir="):
            profile_value = argument.split("=", 1)[1]
        elif argument.startswith("--remote-debugging-port="):
            port_value = argument.split("=", 1)[1]
    if port_value != str(requested_port):
        return False
    if profile_value is None:
        return False
    try:
        return Path(profile_value).resolve() == profile.resolve()
    except OSError:
        return False


def _wait_owned_cdp(
    process: subprocess.Popen[bytes],
    profile: Path,
    expected_port: int,
    timeout: float = 20.0,
) -> int:
    """Wait until the *launched child* owns the loopback CDP endpoint.

    Fixed-port Chromium does not create ``DevToolsActivePort`` (verified with
    the isolated Chromium in this container), so ownership is proven from the
    child process command line plus the listening socket inode in
    ``/proc/<pid>``.  A dynamically chosen port additionally checks the
    ``DevToolsActivePort`` websocket path.  ``/json/version`` is queried only
    after ownership is proven; ``/json/list``/``/json/new`` are never called
    on an unowned endpoint.
    """
    deadline = time.monotonic() + timeout
    last: str = "ownership not proven yet"
    profile_arg = f"--user-data-dir={profile}"
    if expected_port > 0:
        port_arg = f"--remote-debugging-port={expected_port}"
    else:
        port_arg = "--remote-debugging-port=0"
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                "the launched Chromium exited before proving its own "
                "DevTools endpoint; a foreign browser was not touched"
            )
        pid = getattr(process, "pid", None)
        if pid is not None:
            cmdline = _proc_cmdline(pid)
            if profile_arg not in cmdline or port_arg not in cmdline:
                last = (
                    "child command line does not match the requested "
                    "profile/port"
                )
                time.sleep(0.2)
                continue
        if expected_port > 0:
            port = expected_port
            browser_path = ""
            if pid is None or not _child_owns_listening_port(pid, port):
                # A marker file alone, even with a matching websocket path, is
                # not current-launch binding: it may be stale or belong to a
                # recycled endpoint.  The launched child must own the socket.
                last = "child does not own the listening DevTools socket"
                time.sleep(0.2)
                continue
        else:
            info = _read_devtools_active_port(profile)
            if info is None:
                last = "no DevToolsActivePort for the dynamic port"
                time.sleep(0.2)
                continue
            port, browser_path = info
            if pid is None or not _child_owns_listening_port(pid, port):
                last = "child does not own the dynamic DevTools socket"
                time.sleep(0.2)
                continue
        try:
            version = _http_json(f"http://127.0.0.1:{port}/json/version")
        except Exception as exc:  # noqa: BLE001
            last = f"owned endpoint not answering ({type(exc).__name__})"
            time.sleep(0.2)
            continue
        ws = str(version.get("webSocketDebuggerUrl") or "")
        if browser_path and not ws.endswith(browser_path):
            last = "endpoint websocket is not the launched browser"
            time.sleep(0.2)
            continue
        if expected_port > 0 and f":{port}/" not in ws:
            last = "endpoint websocket names a different port"
            time.sleep(0.2)
            continue
        if not _owned_browser_identity(port, profile, expected_port):
            last = "endpoint browser command line is not this launch"
            time.sleep(0.2)
            continue
        return port
    raise RuntimeError(
        f"the launched Chromium did not own the DevTools endpoint ({last})"
    )


def _target_url(target: dict[str, Any]) -> str:
    return str(target.get("url") or "")


def _is_telegram(target: dict[str, Any]) -> bool:
    return "web.telegram.org" in _target_url(target)


def _canonical_peer(chat_id: int, variant: str) -> int:
    from config.test_environment import TEST_CHAT_WEB_URL_IDS

    return int(TEST_CHAT_WEB_URL_IDS.get(variant, chat_id))


def _telegram_targets(port: int) -> list[dict[str, Any]]:
    targets = _http_json(f"http://127.0.0.1:{port}/json/list")
    return [
        item for item in targets
        if isinstance(item, dict) and _is_telegram(item)
        and item.get("type", "page") == "page"
    ]


def _select_telegram_target(
    pages: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, int, bool]:
    """Pick one Telegram tab from a live target list.

    Returns ``(target, telegram_tab_count, close_duplicates)``.  A canonical
    tab is preferred.  Duplicates may be closed only when a canonical tab
    exists: the viewer owns this profile, so a canonical tab is the one to
    keep.  Without a canonical tab the duplicates are a deterministic
    conflict and nothing is closed.
    """
    canonical = [
        item for item in pages
        if is_canonical_chat_url(_target_url(item))
    ]
    if not pages:
        return None, 0, False
    if canonical:
        return canonical[0], len(pages), len(pages) > 1
    return pages[0], len(pages), False


def _close_extra_targets(port: int, keep: dict[str, Any], pages: list[dict[str, Any]]) -> int:
    """Close duplicate Telegram tabs in the profile the viewer owns."""
    closed = 0
    for item in pages:
        if item.get("id") == keep.get("id"):
            continue
        try:
            _http_json(
                f"http://127.0.0.1:{port}/json/close/{item.get('id')}",
                timeout=2.0,
            )
            closed += 1
        except Exception:
            continue
    return closed


def _create_telegram_target(port: int) -> dict[str, Any]:
    url = chat_url(TEST_CHAT_ID, "a")
    created = _http_json(
        f"http://127.0.0.1:{port}/json/new?{url}", method="PUT"
    )
    if isinstance(created, dict) and created.get("webSocketDebuggerUrl"):
        return created
    raise RuntimeError("Telegram Web tab could not be created")


def _preflight_telegram_target(
    port: int,
) -> tuple[dict[str, Any], int, bool]:
    """Inventory every Telegram tab before mutating any of them.

    Returns ``(target, telegram_tab_count, conflict)``.  Nothing is navigated
    or closed until the complete target list has been read and the conflict
    decision is fixed:

    * no tab: create the one canonical tab;
    * one tab: use it (the caller may open the canonical chat in that sole tab);
    * a canonical tab plus extras: close *only* the extras;
    * several noncanonical tabs: deterministic conflict, no tab is touched.
    """
    pages = _telegram_targets(port)
    target, count, close_duplicates = _select_telegram_target(pages)
    if target is None:
        _create_telegram_target(port)
        pages = _telegram_targets(port)
        target, count, close_duplicates = _select_telegram_target(pages)
    if target is None:
        raise RuntimeError("Telegram Web tab could not be created")
    if close_duplicates:
        _close_extra_targets(port, target, pages)
        pages = _telegram_targets(port)
        target, count, _close_again = _select_telegram_target(pages)
        if target is None:
            raise RuntimeError("canonical Telegram Web tab disappeared")
    return target, count, count > 1


def _find_or_create_target(port: int) -> dict[str, Any]:
    target, _count, _conflict = _preflight_telegram_target(port)
    return target


def _chromium_command(
    *,
    executable: str,
    profile: Path,
    cdp_port: int,
    viewer_port: int,
) -> list[str]:
    return [
        executable,
        "--headless=new",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--no-first-run",
        "--no-default-browser-check",
        "--enable-automation",
        "--disable-background-networking",
        "--disable-features=Translate",
        f"--user-data-dir={profile}",
        "--remote-debugging-address=127.0.0.1",
        f"--remote-debugging-port={cdp_port}",
        f"--remote-allow-origins=http://127.0.0.1:{viewer_port}",
        "--window-size=1280,900",
        chat_url(TEST_CHAT_ID, "a"),
    ]


def _viewer_chromium_matches(
    cmdline: list[str], profile: Path, viewer_port: int
) -> bool:
    """True only for a Chromium launched by this viewer for this profile.

    A Gateway launch-mode Chromium has no viewer ``--remote-allow-origins``
    and must never be killed by the viewer.  The fixed viewer port is also
    part of the marker.
    """
    return (
        f"--user-data-dir={profile}" in cmdline
        and f"--remote-allow-origins=http://127.0.0.1:{viewer_port}" in cmdline
        and "--remote-debugging-address=127.0.0.1" in cmdline
    )


def _reap_orphan_chromium(profile: Path, viewer_port: int) -> int | None:
    """Terminate only a Chromium that a dead viewer left behind.

    The previous viewer pid and the child pid come from the viewer's own
    ``viewer.json``.  The child command line must match this viewer's exact
    launch arguments, so a Gateway-owned or foreign browser is not touched.
    Profile data is never removed.  Returns the reaped pid or ``None``.
    """
    state = _read_state() or {}
    viewer_pid = state.get("pid")
    chromium_pid = state.get("chromium_pid")
    if not isinstance(chromium_pid, int):
        return None
    if isinstance(viewer_pid, int) and _pid_alive(viewer_pid):
        return None
    if not _pid_alive(chromium_pid):
        return None
    marker_port = state.get("viewer_port")
    if not isinstance(marker_port, int):
        marker_port = viewer_port
    cmdline = _proc_cmdline(chromium_pid)
    if not _viewer_chromium_matches(cmdline, profile, marker_port):
        return None
    try:
        os.killpg(os.getpgid(chromium_pid), signal.SIGTERM)
    except OSError:
        try:
            os.kill(chromium_pid, signal.SIGTERM)
        except OSError:
            return None
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        if not _pid_alive(chromium_pid):
            return chromium_pid
        time.sleep(0.2)
    try:
        os.killpg(os.getpgid(chromium_pid), signal.SIGKILL)
    except OSError:
        pass
    return chromium_pid


# ---------------------------------------------------------------------------
# Minimal same-origin WebSocket relay (browser page <-> loopback CDP)
# ---------------------------------------------------------------------------


def _ws_accept_key(key: str) -> str:
    digest = hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sock.recv(size - len(chunks))
        if not chunk:
            raise EOFError("websocket closed")
        chunks.extend(chunk)
    return bytes(chunks)


def _read_ws_frame(sock: socket.socket) -> tuple[int, bytes]:
    """Read one complete WebSocket message (handles fragmentation)."""
    fragments = bytearray()
    first_opcode: int | None = None
    while True:
        header = _recv_exact(sock, 2)
        first, second = header[0], header[1]
        fin = bool(first & 0x80)
        opcode = first & 0x0F
        masked = bool(second & 0x80)
        length = second & 0x7F
        if length == 126:
            length = struct.unpack("!H", _recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
        mask = _recv_exact(sock, 4) if masked else None
        payload = _recv_exact(sock, length)
        if mask:
            payload = bytes(
                value ^ mask[index % 4] for index, value in enumerate(payload)
            )
        if opcode == 0x8:
            raise EOFError("websocket close")
        if opcode == 0x9:
            _send_ws_frame(sock, 0xA, payload, mask=not masked)
            continue
        if opcode == 0xA:
            continue
        if opcode == 0x0:
            fragments.extend(payload)
        else:
            first_opcode = opcode
            fragments.extend(payload)
        if fin and first_opcode is not None:
            return first_opcode, bytes(fragments)


def _send_ws_frame(
    sock: socket.socket, opcode: int, payload: bytes, *, mask: bool
) -> None:
    header = bytearray([0x80 | (opcode & 0x0F)])
    length = len(payload)
    mask_bit = 0x80 if mask else 0
    if length < 126:
        header.append(mask_bit | length)
    elif length < (1 << 16):
        header.append(mask_bit | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack("!Q", length))
    mask_key = os.urandom(4) if mask else None
    if mask_key:
        header.extend(mask_key)
        payload = bytes(
            value ^ mask_key[index % 4]
            for index, value in enumerate(payload)
        )
    sock.sendall(bytes(header) + payload)


def _connect_cdp_websocket(ws_url: str, timeout: float = 5.0) -> socket.socket:
    """Open the loopback DevTools WebSocket; reject non-loopback URLs."""
    parts = urlsplit(ws_url)
    if parts.scheme != "ws":
        raise ValueError("CDP websocket URL must use ws on loopback")
    host = parts.hostname or ""
    if host not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("CDP websocket URL must be loopback")
    port = parts.port or 80
    path = parts.path + (("?" + parts.query) if parts.query else "")
    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(request.encode("ascii"))
        header = bytearray()
        while b"\r\n\r\n" not in header:
            chunk = sock.recv(4096)
            if not chunk:
                raise EOFError("CDP websocket handshake closed")
            header.extend(chunk)
        head, _sep, rest = bytes(header).partition(b"\r\n\r\n")
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status:
            raise ConnectionError("CDP websocket handshake was not upgraded")
        if rest:
            # CDP does not send data before our first command; treat any
            # early bytes as an unsupported extension rather than silently
            # dropping them.
            raise ConnectionError("CDP websocket sent unsolicited handshake data")
        return sock
    except BaseException:
        sock.close()
        raise


def _cdp_command(
    ws_url: str,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 3.0,
) -> dict[str, Any] | None:
    """Send one CDP command and return its result (no page content logging)."""
    sock = _connect_cdp_websocket(ws_url, timeout=timeout)
    try:
        sock.settimeout(timeout)
        message = json.dumps({
            "id": 1,
            "method": method,
            "params": params or {},
        }).encode("utf-8")
        _send_ws_frame(sock, 0x1, message, mask=True)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            opcode, payload = _read_ws_frame(sock)
            if opcode != 0x1:
                continue
            try:
                decoded = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            if decoded.get("id") != 1:
                continue
            if "error" in decoded:
                return None
            result = decoded.get("result")
            return result if isinstance(result, dict) else None
        return None
    except Exception:
        return None
    finally:
        try:
            sock.close()
        except OSError:
            pass


_AUTH_PROBE_JS = """
(() => {
  const visible = (sel) => Array.from(document.querySelectorAll(sel)).some((el) => {
    const box = el.getBoundingClientRect();
    const css = getComputedStyle(el);
    return box.width > 0 && box.height > 0 && css.visibility !== 'hidden' && css.display !== 'none';
  });
  const composer = %s.some(visible);
  const qr = %s.some(visible);
  const login = %s.some(visible);
  const body = document.body ? document.body.innerText.slice(0, 2000) : '';
  const conflict = /many logins|so conflict|\\[inactive\\]|keep only one tab open/i.test(body);
  return {composer, qr, login, conflict};
})()
""" % (
    json.dumps(list(COMPOSER_SELECTORS)),
    json.dumps(list(QR_SELECTORS)),
    json.dumps(list(LOGIN_FORM_SELECTORS)),
)


_CANONICAL_ROW_RECT_JS = """
(() => {
  const peer = %s;
  const selectors = [
    '#column-left .chat-list a[href="#' + peer + '"]',
    '.LeftColumn .chat-list a[href="#' + peer + '"]',
    '.chat-list a[href="#' + peer + '"]',
  ];
  for (const selector of selectors) {
    const link = document.querySelector(selector);
    if (!link) continue;
    const rect = link.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) continue;
    return {
      x: rect.left + rect.width / 2,
      y: rect.top + rect.height / 2,
    };
  }
  return null;
})()
""" % json.dumps(str(_canonical_peer(TEST_CHAT_ID, "a")))


def _click_canonical_row(ws_url: str) -> bool:
    """Open the chat row whose href is the explicit canonical peer.

    Title and display name are never used: a foreign bot in the same list can
    share the visible name.  The peer comes from the project registry.  A real
    trusted mouse event is required; an untrusted ``element.click()`` does not
    open Telegram Web's chat pane in the current A client.
    """
    result = _cdp_command(
        ws_url,
        "Runtime.evaluate",
        {
            "expression": _CANONICAL_ROW_RECT_JS,
            "returnByValue": True,
            "awaitPromise": False,
        },
        timeout=5.0,
    )
    if not result:
        return False
    rect = result.get("result", {}).get("value")
    if not isinstance(rect, dict):
        return False
    try:
        x = float(rect["x"])
        y = float(rect["y"])
    except (KeyError, TypeError, ValueError):
        return False
    for params in (
        {"type": "mouseMoved", "x": x, "y": y, "button": "none"},
        {
            "type": "mousePressed", "x": x, "y": y, "button": "left",
            "clickCount": 1, "buttons": 1,
        },
        {
            "type": "mouseReleased", "x": x, "y": y, "button": "left",
            "clickCount": 1, "buttons": 0,
        },
    ):
        _cdp_command(ws_url, "Input.dispatchMouseEvent", params, timeout=5.0)
    return True


def _page_probe(ws_url: str) -> dict[str, Any] | None:
    result = _cdp_command(
        ws_url,
        "Runtime.evaluate",
        {
            "expression": _AUTH_PROBE_JS,
            "returnByValue": True,
            "awaitPromise": False,
        },
        timeout=3.0,
    )
    if not result:
        return None
    value = result.get("result", {}).get("value")
    return value if isinstance(value, dict) else None


def _state_for_probe(
    probe: dict[str, Any] | None, *, tab_conflict: bool
) -> str:
    if tab_conflict:
        return TAB_CONFLICT
    if not probe:
        return PAGE_LOADING
    if probe.get("conflict") and not probe.get("composer"):
        return TAB_CONFLICT
    if probe.get("composer"):
        return AUTHENTICATED_LIFECYCLE
    if probe.get("qr") or probe.get("login"):
        return AUTH_REQUIRED
    return PAGE_LOADING


# ---------------------------------------------------------------------------
# Supervisor
# ---------------------------------------------------------------------------


@dataclass
class ViewerStatus:
    state: str = BROWSER_STARTING
    detail: str = "starting_viewer"
    next_action: str = "wait"
    viewer_port: int = DEFAULT_VIEWER_PORT
    chromium_pid: int | None = None
    profile_persistence: str = "unknown"
    telegram_tab_count: int = 0
    target_ready: bool = False
    restart_count: int = 0
    updated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": True,
            "viewer": "live",
            "state": self.state,
            "detail": self.detail,
            "next_action": self.next_action,
            "viewer_url": (
                f"http://127.0.0.1:{self.viewer_port}/"
            ),
            "viewer_port": self.viewer_port,
            "chromium_pid": self.chromium_pid,
            "profile_persistence": self.profile_persistence,
            "telegram_tab_count": self.telegram_tab_count,
            "target_ready": self.target_ready,
            "restart_count": self.restart_count,
            "updated_at": self.updated_at,
        }


_NEXT_ACTION = {
    BROWSER_STARTING: "wait_for_the_browser_to_start",
    PAGE_LOADING: "wait_for_telegram_web_to_load",
    AUTHENTICATED_LIFECYCLE: "ready",
    AUTH_REQUIRED: "sign_in_in_this_window",
    CONNECTION_LOST: "wait_for_automatic_reconnect",
    TAB_CONFLICT: "close_extra_telegram_web_tabs",
    PROFILE_IN_USE: "stop_the_other_browser_on_this_profile",
    VIEWER_PORT_IN_USE: "free_the_viewer_port",
}


class ViewerSupervisor:
    """Own the viewer's Chromium and keep the HTTP surface truthful."""

    def __init__(
        self,
        *,
        profile: Path,
        viewer_port: int,
        cdp_port: int,
        stop: threading.Event | None = None,
    ):
        self.profile = profile
        self.viewer_port = int(viewer_port)
        self.cdp_port = int(cdp_port)
        self.stop = stop or threading.Event()
        self._lock = threading.Lock()
        self._status = ViewerStatus(
            viewer_port=self.viewer_port,
            profile_persistence=profile_persistence(profile),
        )
        self._target_ws: str | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._thread: threading.Thread | None = None
        self.first_result = threading.Event()
        self.first_error: BaseException | None = None
        self._stable_since = 0.0
        self._last_navigation = 0.0

    # -- observable state -------------------------------------------------

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._status.as_dict()

    def current_target(self) -> str | None:
        with self._lock:
            return self._target_ws if self._status.target_ready else None

    def _set(
        self,
        state: str,
        *,
        detail: str,
        chromium_pid: int | None = None,
        tab_count: int | None = None,
        target_ready: bool | None = None,
    ) -> None:
        with self._lock:
            self._status.state = state
            self._status.detail = detail
            self._status.next_action = _NEXT_ACTION.get(state, "wait")
            self._status.updated_at = datetime.now(timezone.utc).isoformat()
            if chromium_pid is not None:
                self._status.chromium_pid = chromium_pid
            if tab_count is not None:
                self._status.telegram_tab_count = tab_count
            if target_ready is not None:
                self._status.target_ready = target_ready
            payload = self._status.as_dict()
            # The durable marker is also the crash-recovery record: a new
            # viewer needs the old viewer/child pids to reap only its own
            # orphaned Chromium.
            payload["pid"] = os.getpid()
        try:
            _write_json_atomic(VIEWER_STATE, payload)
        except OSError:
            pass

    def _bump_restart(self) -> None:
        with self._lock:
            self._status.restart_count += 1

    # -- lifecycle --------------------------------------------------------

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._run, name="viewer-supervisor", daemon=True
        )
        self._thread.start()

    def stop_now(self) -> None:
        self.stop.set()
        self._stop_child()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=12)

    def _stop_child(self) -> None:
        process = self._process
        self._process = None
        with self._lock:
            self._target_ws = None
            self._status.target_ready = False
        _terminate(process)

    def _run(self) -> None:
        backoff = 1.0
        while not self.stop.is_set():
            try:
                self._start_once()
                # ``_start_once`` returns only when the child exited, the
                # page was lost for too long or a stop was requested.
            except BaseException as exc:  # noqa: BLE001 - typed status
                self._set(
                    CONNECTION_LOST,
                    detail=f"browser_start_failed:{type(exc).__name__}",
                    target_ready=False,
                )
                if not self.first_result.is_set():
                    # The first launch never produced a usable browser:
                    # report a typed startup failure so the caller/wrapper can
                    # restart the process instead of serving a silent shell.
                    self.first_error = exc
                    self.first_result.set()
                    self._stop_child()
                    return
            finally:
                self._stop_child()
            if self.stop.is_set():
                return
            if self.status().get("state") != PROFILE_IN_USE:
                self._bump_restart()
                self._set(
                    CONNECTION_LOST,
                    detail="browser_restarting",
                    target_ready=False,
                )
            # A clean, long-lived connection resets the backoff; a crash loop
            # is bounded instead of spinning.
            if time.monotonic() - self._stable_since > 30:
                backoff = 1.0
            self.stop.wait(backoff)
            backoff = min(backoff * 2, 10.0)
        self._stop_child()

    def _start_once(self) -> None:
        self.profile.mkdir(parents=True, exist_ok=True)
        _clear_stale_profile_lock(self.profile)
        if _singleton_owner_alive(self.profile):
            # A live Chromium (a launch-mode Gateway or another viewer) owns
            # the profile.  Never remove its runtime files or start a second
            # instance; keep the surface up and retry later.
            self._set(
                PROFILE_IN_USE,
                detail="profile_owned_by_live_chromium",
                target_ready=False,
            )
            self.first_result.set()
            self.stop.wait(5.0)
            return
        _discard_devtools_active_port(self.profile)
        self._set(
            BROWSER_STARTING,
            detail="launching_chromium",
            target_ready=False,
        )
        process = _start_chromium(self.profile, self.cdp_port, self.viewer_port)
        self._process = process
        self._set(
            BROWSER_STARTING,
            detail="waiting_for_owned_devtools",
            chromium_pid=getattr(process, "pid", None),
            target_ready=False,
        )
        try:
            self.cdp_port = _wait_owned_cdp(
                process, self.profile, self.cdp_port
            )
        except RuntimeError as exc:
            raise RuntimeError(
                f"viewer could not own its Chromium DevTools endpoint: {exc}"
            ) from exc
        target, tab_count, conflict = _preflight_telegram_target(
            self.cdp_port
        )
        target_ws = str(target.get("webSocketDebuggerUrl") or "")
        if not target_ws:
            raise RuntimeError("Telegram Web target has no DevTools socket")
        # A sole noncanonical tab may be opened on the canonical chat.  With a
        # conflict no tab is navigated: any of them could be the recoverable
        # login tab, so the inventory decision stays read-only.
        if not conflict and not is_canonical_chat_url(_target_url(target)):
            if not _click_canonical_row(target_ws):
                _cdp_command(
                    target_ws,
                    "Page.navigate",
                    {"url": chat_url(TEST_CHAT_ID, "a")},
                    timeout=5.0,
                )
        with self._lock:
            self._target_ws = target_ws
            self._status.target_ready = True
        self._set(
            TAB_CONFLICT if conflict else PAGE_LOADING,
            detail=(
                "multiple_telegram_web_tabs"
                if conflict
                else "waiting_for_telegram_web"
            ),
            chromium_pid=getattr(process, "pid", None),
            tab_count=tab_count,
            target_ready=True,
        )
        if not self.first_result.is_set():
            self.first_result.set()
        self._stable_since = time.monotonic()
        self._monitor(process)

    def _monitor(self, process: subprocess.Popen[bytes]) -> None:
        failures = 0
        while not self.stop.is_set():
            if process.poll() is not None:
                self._set(
                    CONNECTION_LOST,
                    detail="chromium_exited",
                    chromium_pid=getattr(process, "pid", None),
                    target_ready=False,
                )
                return
            try:
                pages = _telegram_targets(self.cdp_port)
                target, tab_count, conflict = _select_telegram_target(pages)
                if target is None:
                    target = _find_or_create_target(self.cdp_port)
                    pages = _telegram_targets(self.cdp_port)
                    target, tab_count, conflict = _select_telegram_target(pages)
                assert target is not None
                target_ws = str(target.get("webSocketDebuggerUrl") or "")
                if not target_ws:
                    raise RuntimeError("target has no DevTools socket")
                if conflict:
                    _close_extra_targets(self.cdp_port, target, pages)
                    pages = _telegram_targets(self.cdp_port)
                    target, tab_count, conflict = _select_telegram_target(pages)
                    assert target is not None
                    target_ws = str(target.get("webSocketDebuggerUrl") or "")
                with self._lock:
                    self._target_ws = target_ws
                probe = _page_probe(target_ws)
                tab_conflict = tab_count > 1
                state = _state_for_probe(probe, tab_conflict=tab_conflict)
                if (
                    state == PAGE_LOADING
                    and not tab_conflict
                    and time.monotonic() - self._last_navigation > 15.0
                ):
                    # A fresh Telegram Web tab can stay on the chat list even
                    # though the profile is signed in.  Click the row whose
                    # href is the explicit canonical peer first (the chat list
                    # uses a same-document hash, so Page.navigate alone does
                    # not open it).  A login/QR screen is never navigated
                    # away from.
                    self._last_navigation = time.monotonic()
                    if not _click_canonical_row(target_ws):
                        _cdp_command(
                            target_ws,
                            "Page.navigate",
                            {"url": chat_url(TEST_CHAT_ID, "a")},
                            timeout=5.0,
                        )
                if state == AUTHENTICATED_LIFECYCLE:
                    self._stable_since = time.monotonic()
                self._set(
                    state,
                    detail=(
                        "telegram_web_ready"
                        if state == AUTHENTICATED_LIFECYCLE
                        else "telegram_web_loading"
                        if state == PAGE_LOADING
                        else "telegram_web_auth_required"
                        if state == AUTH_REQUIRED
                        else "multiple_telegram_web_tabs"
                    ),
                    tab_count=tab_count,
                    target_ready=True,
                )
                failures = 0
            except Exception as exc:  # noqa: BLE001 - typed status
                failures += 1
                self._set(
                    CONNECTION_LOST,
                    detail=f"page_probe_failed:{type(exc).__name__}",
                    target_ready=False,
                )
                if failures >= 3:
                    return
            self.stop.wait(2.0)


def _terminate(process: subprocess.Popen[bytes] | None) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
    except OSError:
        try:
            process.terminate()
        except OSError:
            pass
    try:
        process.wait(timeout=10)
        return
    except Exception:
        pass
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except OSError:
        try:
            process.kill()
        except OSError:
            pass


def _start_chromium(
    profile: Path, cdp_port: int, viewer_port: int
) -> subprocess.Popen[bytes]:
    executable = os.getenv(CHROMIUM_ENV, DEFAULT_CHROMIUM)
    log_path = E2E_HOME / LOGS_SUBDIR / "viewer.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, "ab", buffering=0)
    try:
        return subprocess.Popen(  # noqa: S603
            _chromium_command(
                executable=executable,
                profile=profile,
                cdp_port=cdp_port,
                viewer_port=viewer_port,
            ),
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    finally:
        log.close()


# ---------------------------------------------------------------------------
# HTTP surface
# ---------------------------------------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    server_version = "AdminbotLiveViewer/2"
    target_ws: str = ""
    supervisor: ViewerSupervisor | None = None

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        # Never log frame data, page content or a CDP URL.
        return

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return host in {"127.0.0.1", "localhost", "::1"}

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _state(self) -> dict[str, Any]:
        supervisor = self.supervisor
        if supervisor is None:
            return ViewerStatus().as_dict()
        return supervisor.status()

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            self._send(403, b"loopback only", "text/plain; charset=utf-8")
            return
        path = urlsplit(self.path).path
        if path in {"/", "/index.html"}:
            try:
                body = VIEWER_HTML.read_bytes()
            except OSError:
                self._send(500, b"viewer asset missing", "text/plain")
                return
            self._send(200, body, "text/html; charset=utf-8")
            return
        if path == "/state":
            body = json.dumps(self._state(), ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return
        if path == "/healthz":
            # The surface is healthy while it serves the typed state; the
            # browser is reported separately.  A container healthcheck must
            # not restart a viewer that is correctly waiting for a sign-in.
            payload = self._state()
            payload["ok"] = True
            payload["surface"] = "live"
            payload["pid"] = os.getpid()
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return
        if path == "/target":
            payload = self._state()
            body = json.dumps({
                "ws": "/cdp" if payload.get("target_ready") else None,
                "state": payload.get("state"),
            }).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return
        if path == "/cdp":
            self._relay_cdp()
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")

    # -- websocket relay --------------------------------------------------

    def _origin_ok(self) -> bool:
        server = getattr(self.server, "server_address", None)
        if server is None:
            return False
        return _origin_allowed(
            self.headers.get("Origin") or "", int(server[1])
        )

    def _relay_cdp(self) -> None:
        if not self._origin_ok():
            self._send(403, b"loopback origin only", "text/plain; charset=utf-8")
            return
        if (self.headers.get("Upgrade") or "").lower() != "websocket":
            self._send(426, b"websocket upgrade required", "text/plain")
            return
        key = self.headers.get("Sec-WebSocket-Key") or ""
        if not key:
            self._send(400, b"missing websocket key", "text/plain")
            return
        supervisor = self.supervisor
        target = supervisor.current_target() if supervisor else None
        if not target:
            self._send(
                503,
                json.dumps(
                    {"error": "viewer_not_ready", "state": self._state()}
                ).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        try:
            upstream = _connect_cdp_websocket(target, timeout=3.0)
        except Exception:
            self._send(
                503,
                json.dumps(
                    {"error": "cdp_unavailable", "state": self._state()}
                ).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        accept = _ws_accept_key(key)
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.close_connection = True
        browser = self.connection
        stop = threading.Event()

        def pump(source: socket.socket, destination: socket.socket, mask: bool) -> None:
            try:
                while not stop.is_set():
                    opcode, payload = _read_ws_frame(source)
                    if opcode == 0x1 and mask:
                        # Browser -> CDP: only the viewer's own allowlist may
                        # be relayed.  A page must not be able to read cookies
                        # or close the browser through arbitrary CDP.
                        if not _relay_message_allowed(payload):
                            raise ConnectionError("CDP message not allowed")
                    _send_ws_frame(destination, opcode, payload, mask=mask)
                    if opcode == 0x8:
                        return
            except Exception:
                pass
            finally:
                stop.set()
                for sock in (source, destination):
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

        to_upstream = threading.Thread(
            target=pump, args=(browser, upstream, True), daemon=True
        )
        to_browser = threading.Thread(
            target=pump, args=(upstream, browser, False), daemon=True
        )
        to_upstream.start()
        to_browser.start()
        to_upstream.join()
        to_browser.join()


class _ViewerServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _build_server(
    supervisor: ViewerSupervisor, viewer_port: int
) -> _ViewerServer:
    _Handler.supervisor = supervisor
    return _ViewerServer(("127.0.0.1", int(viewer_port)), _Handler)


def _healthy_viewer(port: int) -> bool:
    try:
        _http_json(f"http://127.0.0.1:{int(port)}/healthz", timeout=1.0)
        return True
    except Exception:
        return False


def _owned_viewer_process(pid: int) -> bool:
    cmdline = " ".join(_proc_cmdline(pid))
    return (
        "tools.telegram_e2e.live_viewer" in cmdline
        or "tools/telegram_e2e/live_viewer.py" in cmdline
    )


def _terminate_owned_viewer(pid: int) -> None:
    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            return
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return
        time.sleep(0.2)
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
    except OSError:
        pass


def serve(args: argparse.Namespace) -> int:
    viewer_port = int(args.viewer_port)
    cdp_port = int(args.cdp_port)
    profile = resolve_browser_profile_dir(args.profile)

    # -- crash recovery before the state marker is cleared ----------------
    _reap_orphan_chromium(profile, viewer_port)

    # -- lock and stale-state handling -----------------------------------
    if VIEWER_LOCK.exists():
        raw = VIEWER_LOCK.read_text(encoding="utf-8").strip()
        pid = int(raw) if raw.isdigit() else None
        if pid is not None and _pid_alive(pid):
            old = _read_state() or {}
            old_port = int(old.get("viewer_port") or viewer_port)
            if _healthy_viewer(old_port):
                print(json.dumps({
                    "ok": False,
                    "error": VIEWER_ALREADY_RUNNING,
                    "state": AUTHENTICATED_LIFECYCLE,
                    "viewer_url": f"http://127.0.0.1:{old_port}/",
                }))
                return 2
            if _owned_viewer_process(pid):
                # A hung viewer from a previous run blocks the port but is
                # not serving.  Stop only a process whose command line is this
                # viewer; a foreign listener is never killed.
                _terminate_owned_viewer(pid)
            else:
                print(json.dumps({
                    "ok": False,
                    "error": VIEWER_STALE_LOCK,
                    "detail": "lock held by an unrelated process",
                }))
                return 1
        _clear_state()

    profile.mkdir(parents=True, exist_ok=True)
    _clear_stale_profile_lock(profile)
    if _singleton_owner_alive(profile):
        # The HTTP surface still comes up so the owner sees the typed state
        # instead of an upstream 502.
        pass

    stop = threading.Event()
    supervisor = ViewerSupervisor(
        profile=profile,
        viewer_port=viewer_port,
        cdp_port=cdp_port,
        stop=stop,
    )
    try:
        server = _build_server(supervisor, viewer_port)
    except OSError as exc:
        print(json.dumps({
            "ok": False,
            "error": VIEWER_PORT_IN_USE,
            "detail": type(exc).__name__,
            "viewer_url": f"http://127.0.0.1:{viewer_port}/",
        }))
        return 1

    _write_lock(os.getpid())
    supervisor._set(BROWSER_STARTING, detail="starting_viewer", target_ready=False)
    server_thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.25},
        name="viewer-http",
        daemon=True,
    )
    server_thread.start()
    supervisor.start()
    print(json.dumps({
        "ok": True,
        "viewer_url": f"http://127.0.0.1:{viewer_port}/",
        "pid": os.getpid(),
        "profile_persistence": profile_persistence(profile),
        "loopback_only": True,
        "state": BROWSER_STARTING,
    }), flush=True)

    def _signal(_signum: int, _frame: Any) -> None:
        stop.set()

    signal.signal(signal.SIGINT, _signal)
    signal.signal(signal.SIGTERM, _signal)

    try:
        # Wait for the first launch result, but keep serving the typed state
        # in the meantime.  A slow/blocked first launch is not fatal: the
        # surface remains available and the supervisor retries.
        supervisor.first_result.wait(timeout=45.0)
        if supervisor.first_error is not None:
            return 1
        while not stop.wait(0.25):
            if not supervisor._thread or not supervisor._thread.is_alive():
                return 1
        return 0
    finally:
        stop.set()
        supervisor.stop_now()
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass
        _clear_state()


def status(args: argparse.Namespace) -> int:
    state = _read_state() or {}
    pid = state.get("pid")
    alive = isinstance(pid, int) and _pid_alive(pid)
    payload: dict[str, Any] = {}
    healthy = False
    try:
        payload = _http_json(
            f"http://127.0.0.1:{int(args.viewer_port)}/healthz",
            timeout=1.0,
        )
        healthy = True
    except Exception:
        payload = {}
    if not payload:
        payload = {
            "ok": False,
            "viewer_url": f"http://127.0.0.1:{int(args.viewer_port)}/",
            "pid": pid,
            "alive": alive,
            "healthy": healthy,
            "state": state.get("state", "stopped"),
            "detail": state.get("detail"),
            "next_action": state.get("next_action"),
            "profile_persistence": state.get("profile_persistence"),
        }
    else:
        payload.setdefault("pid", pid)
        payload.setdefault("alive", True)
        payload.setdefault("healthy", True)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if healthy else 1


def ensure(args: argparse.Namespace) -> int:
    """Idempotently start a detached viewer for an existing wrapper.

    The wrapper/compose service remains the durable owner of the process; this
    command only guarantees that exactly one viewer is running and that a
    concurrent caller does not start a duplicate.
    """
    viewer_port = int(args.viewer_port)
    if _healthy_viewer(viewer_port):
        print(json.dumps({
            "ok": True,
            "state": "already_running",
            "viewer_url": f"http://127.0.0.1:{viewer_port}/",
        }))
        return 0
    if VIEWER_LOCK.exists():
        raw = VIEWER_LOCK.read_text(encoding="utf-8").strip()
        if raw.isdigit() and _pid_alive(int(raw)):
            print(json.dumps({
                "ok": False,
                "error": VIEWER_STALE_LOCK,
                "detail": "viewer process exists but is not healthy",
            }))
            return 1
    command = [
        sys.executable,
        "-m",
        "tools.telegram_e2e.live_viewer",
        "serve",
        "--viewer-port",
        str(viewer_port),
        "--cdp-port",
        str(int(args.cdp_port)),
    ]
    if args.profile:
        command.extend(["--profile", str(args.profile)])
    subprocess.Popen(  # noqa: S603
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        if _healthy_viewer(viewer_port):
            print(json.dumps({
                "ok": True,
                "state": "started",
                "viewer_url": f"http://127.0.0.1:{viewer_port}/",
            }))
            return 0
        time.sleep(0.25)
    print(json.dumps({
        "ok": False,
        "error": VIEWER_START_FAILED,
        "viewer_url": f"http://127.0.0.1:{viewer_port}/",
    }))
    return 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.telegram_e2e.live_viewer",
        description=(
            "Loopback-only live view of the durable Telegram Web Chromium "
            "profile (existing browser/profile; no Xvfb or noVNC required)"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("serve", "status", "ensure"):
        command = sub.add_parser(name)
        command.add_argument("--profile", default=None)
        command.add_argument("--viewer-port", type=int, default=DEFAULT_VIEWER_PORT)
        command.add_argument("--cdp-port", type=int, default=DEFAULT_CDP_PORT)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "serve":
        return serve(args)
    if args.command == "ensure":
        return ensure(args)
    return status(args)


if __name__ == "__main__":
    raise SystemExit(main())
