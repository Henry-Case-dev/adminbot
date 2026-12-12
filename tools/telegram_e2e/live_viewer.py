"""Loopback-only live viewer for the durable Telegram Web Chromium profile.

The viewer uses the *existing* Chromium binary and the *existing* persistent
profile.  It starts Chromium headless with a loopback DevTools endpoint and
serves a local page that mirrors the live page over CDP screencast.  Mouse,
wheel and keyboard input are forwarded to the same page.  No Xvfb/noVNC and no
new browser runtime are required.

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
import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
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
from tools.telegram_e2e.telegram_web import chat_url

VIEWER_LOCK = E2E_HOME / STATE_SUBDIR / "viewer.lock"
VIEWER_STATE = E2E_HOME / STATE_SUBDIR / "viewer.json"
VIEWER_HTML = Path(__file__).resolve().parent / "viewer" / "index.html"
DEFAULT_VIEWER_PORT = 8791
DEFAULT_CDP_PORT = 9222
DEFAULT_CHROMIUM = "/usr/bin/chromium"
CHROMIUM_ENV = "ADMINBOT_E2E_BROWSER_EXECUTABLE"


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
    from a marker file.  Playwright is already the tool dependency used by the
    Gateway; closing this CDP connection does not close the browser.
    """
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(
                f"http://127.0.0.1:{port}", timeout=int(timeout * 1000)
            )
            try:
                session = browser.new_browser_cdp_session()
                result = session.send("Browser.getBrowserCommandLine")
            finally:
                browser.close()
    except Exception:
        return None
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


def _find_or_create_target(port: int) -> dict[str, Any]:
    targets = _http_json(f"http://127.0.0.1:{port}/json/list")
    pages = [
        item for item in targets
        if isinstance(item, dict) and _is_telegram(item)
        and item.get("type", "page") == "page"
    ]
    if pages:
        canonical = [
            item for item in pages
            if _target_url(item).endswith(
                f"#{_canonical_peer(TEST_CHAT_ID, 'a')}"
            )
        ]
        return (canonical or pages)[0]
    url = chat_url(TEST_CHAT_ID, "a")
    created = _http_json(
        f"http://127.0.0.1:{port}/json/new?{url}", method="PUT"
    )
    if isinstance(created, dict) and created.get("webSocketDebuggerUrl"):
        return created
    targets = _http_json(f"http://127.0.0.1:{port}/json/list")
    pages = [
        item for item in targets
        if isinstance(item, dict) and _is_telegram(item)
        and item.get("webSocketDebuggerUrl")
    ]
    if not pages:
        raise RuntimeError("Telegram Web tab could not be created")
    return pages[0]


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


class _Handler(BaseHTTPRequestHandler):
    server_version = "AdminbotLiveViewer/1"
    target_ws: str = ""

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
        if path == "/target":
            body = json.dumps({"ws": self.target_ws}).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return
        if path == "/healthz":
            body = json.dumps({"ok": True, "viewer": "live"}).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")


class _ViewerServer(ThreadingHTTPServer):
    daemon_threads = True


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


def _terminate(process: subprocess.Popen[bytes] | None) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        process.terminate()
        process.wait(timeout=10)
    except Exception:
        try:
            process.kill()
        except Exception:
            pass


def serve(args: argparse.Namespace) -> int:
    viewer_port = int(args.viewer_port)
    cdp_port = int(args.cdp_port)
    profile = resolve_browser_profile_dir(args.profile)
    if VIEWER_LOCK.exists():
        raw = VIEWER_LOCK.read_text(encoding="utf-8").strip()
        if raw.isdigit() and _pid_alive(int(raw)):
            print(json.dumps({
                "ok": False,
                "error": "viewer_already_running",
                "viewer_url": f"http://127.0.0.1:{viewer_port}/",
            }))
            return 2
        _clear_state()
    profile.mkdir(parents=True, exist_ok=True)
    _clear_stale_profile_lock(profile)
    if _singleton_owner_alive(profile):
        # A live Chromium (for example a launch-mode Gateway) owns the profile.
        # Never remove its runtime files or start a second instance.
        print(json.dumps({
            "ok": False,
            "error": "profile_in_use",
            "viewer_url": f"http://127.0.0.1:{viewer_port}/",
        }))
        return 2
    process: subprocess.Popen[bytes] | None = None
    server: _ViewerServer | None = None
    try:
        _write_lock(os.getpid())
        # Remove only the transient runtime marker so a previous container
        # cannot make a foreign CDP endpoint look like this child.  Profile
        # data stays.
        _discard_devtools_active_port(profile)
        process = _start_chromium(profile, cdp_port, viewer_port)
        cdp_port = _wait_owned_cdp(process, profile, cdp_port)
        target = _find_or_create_target(cdp_port)
        target_ws = str(target.get("webSocketDebuggerUrl") or "")
        if not target_ws:
            raise RuntimeError("Telegram Web target has no DevTools socket")
        _Handler.target_ws = target_ws
        server = _ViewerServer(("127.0.0.1", viewer_port), _Handler)
        _write_lock(os.getpid())
        VIEWER_STATE.write_text(json.dumps({
            "pid": os.getpid(),
            "viewer_port": viewer_port,
            "chromium_pid": process.pid,
            "profile_persistence": profile_persistence(profile),
        }), encoding="utf-8")
        print(json.dumps({
            "ok": True,
            "viewer_url": f"http://127.0.0.1:{viewer_port}/",
            "pid": os.getpid(),
            "chromium_pid": process.pid,
            "profile_persistence": profile_persistence(profile),
            "loopback_only": True,
        }), flush=True)
        stop = threading.Event()

        def _signal(_signum: int, _frame: Any) -> None:
            stop.set()

        signal.signal(signal.SIGINT, _signal)
        signal.signal(signal.SIGTERM, _signal)
        serve_thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.25},
            daemon=True,
        )
        serve_thread.start()
        while not stop.wait(0.25):
            if process.poll() is not None:
                break
        return 0
    except Exception as exc:  # noqa: BLE001 - reported as a typed failure
        print(json.dumps({
            "ok": False,
            "error": "viewer_start_failed",
            "detail": type(exc).__name__,
        }))
        return 1
    finally:
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        _terminate(process)
        _clear_state()

def status(args: argparse.Namespace) -> int:
    state = _read_state() or {}
    pid = state.get("pid")
    alive = isinstance(pid, int) and _pid_alive(pid)
    healthy = False
    if alive:
        try:
            _http_json(
                f"http://127.0.0.1:{int(args.viewer_port)}/healthz",
                timeout=1.0,
            )
            healthy = True
        except Exception:
            healthy = False
    print(json.dumps({
        "ok": bool(alive and healthy),
        "viewer_url": f"http://127.0.0.1:{int(args.viewer_port)}/",
        "pid": pid,
        "alive": alive,
        "healthy": healthy,
        "profile_persistence": state.get("profile_persistence"),
    }, ensure_ascii=False, indent=2))
    return 0 if alive and healthy else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.telegram_e2e.live_viewer",
        description=(
            "Loopback-only live view of the durable Telegram Web Chromium "
            "profile (existing browser/profile; no Xvfb or noVNC required)"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("serve", "status"):
        command = sub.add_parser(name)
        command.add_argument("--profile", default=None)
        command.add_argument("--viewer-port", type=int, default=DEFAULT_VIEWER_PORT)
        command.add_argument("--cdp-port", type=int, default=DEFAULT_CDP_PORT)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "serve":
        return serve(args)
    return status(args)


if __name__ == "__main__":
    raise SystemExit(main())
