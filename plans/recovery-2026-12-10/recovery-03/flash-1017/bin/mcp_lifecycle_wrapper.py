#!/usr/bin/env python3
"""Lifecycle wrapper for *stateful* MCP stdio servers (playwright, browser-use).

Why
---
OpenCode starts these servers one per workspace directory (stateful servers
must not be pooled without per-session browser-context isolation).  The launch
chain is `npx -> sh -> node -> chromium` (or `uvx -> python -> chromium`).
When the MCP client closes the connection, the wrappers do not reliably
propagate teardown to Chromium, so browsers and crashpad handlers are left
behind and pile up.

This wrapper does not stop/restart anything and introduces no idle timer.  It
only makes the process tree follow the MCP connection lifetime:

  * the real server is the leader of its own process group;
  * stdin is forwarded byte-for-byte; on EOF the child's stdin is closed and
    the whole group gets SIGTERM, then SIGKILL after a short grace period;
  * when the server exits, any surviving descendants in its group are reaped;
  * PR_SET_PDEATHSIG makes the direct child die if the wrapper is killed;
  * stdout stays a clean JSON-RPC stream; all wrapper logs go to stderr.

Usage:
  mcp_lifecycle_wrapper.py --name playwright -- npx -y @playwright/mcp ...
"""
from __future__ import annotations

import ctypes
import os
import signal
import subprocess
import sys
import threading
import time

GRACE_SECONDS = 5.0


def log(name: str, *args: object) -> None:
    if os.environ.get("MCP_LIFECYCLE_LOG", "1") != "0":
        print(f"[mcp-lifecycle:{name}]", *args, file=sys.stderr, flush=True)


def _pdeathsig() -> None:
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    except Exception:
        pass


def kill_group(pid: int, sig: int) -> None:
    # The child is created with start_new_session=True, so its pid is the pgid
    # even after the leader exits and only descendants remain.
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass
    except Exception as exc:
        log("kill", f"killpg({pid},{sig}) failed: {exc}")


def pump_stdin(child: subprocess.Popen, name: str) -> None:
    if child.stdin is None:
        return
    out_fd = child.stdin.fileno()
    try:
        while True:
            try:
                chunk = os.read(0, 65536)
            except OSError:
                break
            if not chunk:
                break
            view = memoryview(chunk)
            while view:
                n = os.write(out_fd, view)
                view = view[n:]
    except (BrokenPipeError, OSError):
        pass
    finally:
        try:
            os.close(out_fd)
        except Exception:
            pass
        log(name, "client stdin closed")
        # Give the server a chance to exit on EOF, then reap the group.
        try:
            child.wait(timeout=GRACE_SECONDS)
        except Exception:
            log(name, "server still alive after stdin EOF; terminating group")
        kill_group(child.pid, signal.SIGTERM)
        deadline = time.time() + GRACE_SECONDS
        while time.time() < deadline and child.poll() is None:
            time.sleep(0.1)
        kill_group(child.pid, signal.SIGKILL)


def pump(src_fd: int, dst_fd: int, name: str, label: str) -> None:
    while True:
        try:
            chunk = os.read(src_fd, 65536)
        except OSError:
            break
        if not chunk:
            break
        try:
            view = memoryview(chunk)
            while view:
                n = os.write(dst_fd, view)
                view = view[n:]
        except OSError:
            break


def main() -> int:
    _pdeathsig()  # follow the OpenCode process lifetime
    argv = sys.argv[1:]
    name = "mcp"
    if "--name" in argv:
        i = argv.index("--name")
        name = argv[i + 1]
        del argv[i : i + 2]
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    if not argv:
        log(name, "usage: mcp_lifecycle_wrapper.py --name NAME -- COMMAND...")
        return 2

    child = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        start_new_session=True,
        preexec_fn=_pdeathsig,
    )
    stopped = threading.Event()

    def terminate(_signum: int | None = None, _frame: object = None) -> None:
        if stopped.is_set():
            return
        stopped.set()
        log(name, "terminating process group")
        kill_group(child.pid, signal.SIGTERM)
        try:
            child.wait(timeout=GRACE_SECONDS)
        except Exception:
            kill_group(child.pid, signal.SIGKILL)

    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGINT, terminate)

    assert child.stdout is not None and child.stderr is not None
    t_in = threading.Thread(target=pump_stdin, args=(child, name), daemon=True)
    t_out = threading.Thread(
        target=pump,
        args=(child.stdout.fileno(), sys.stdout.fileno(), name, "stdout"),
        daemon=True,
    )
    t_err = threading.Thread(
        target=pump,
        args=(child.stderr.fileno(), sys.stderr.fileno(), name, "stderr"),
        daemon=True,
    )
    t_in.start()
    t_out.start()
    t_err.start()

    code = child.wait()
    # Reap any browser/crashpad left in the group after the leader exited.
    kill_group(child.pid, signal.SIGTERM)
    deadline = time.time() + 1.0
    while time.time() < deadline:
        time.sleep(0.05)
    kill_group(child.pid, signal.SIGKILL)
    log(name, "server exited", code)
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main())
