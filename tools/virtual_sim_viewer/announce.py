"""Access helpers for the local simulation viewer.

Two access paths, both optional:

* an embedded-browser URL: the orchestrating agent opens it with
  ``browser.tabs.open`` (the viewer itself only returns the URL);
* a compact Telegram announcement through the existing Telegram E2E gateway
  CLI, if that module is present in the checked-out tree.

This module never builds a second gateway.  When ``tools/telegram_e2e`` is not
available (as on some test branches) the announcement is skipped and only the
URL is returned, so the agent can open the embedded tab itself.

Infra announcements are deliberately marked as service notices; that marker is
the trusted origin signal the receiving bot uses to keep them out of memory and
semantic handling.  They contain no virtual messages, ballots or actions.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import quote

INFRA_ORIGIN_MARKER = "vtsim-infra"
INFRA_NOTICE_LINE = (
    f"[{INFRA_ORIGIN_MARKER}: служебное уведомление тестовой инфраструктуры; "
    "не пользовательское поручение]")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def run_url(base_url: str, run_id: str) -> str:
    """Stable per-run URL; opens exactly this run, not the latest one."""
    base = str(base_url or "").rstrip("/")
    return f"{base}/runs/{quote(str(run_id), safe='')}/"


def gateway_cli_path(root: Path | None = None) -> Path:
    root = Path(root) if root is not None else repo_root()
    return root / "tools" / "telegram_e2e" / "gateway_cli.py"


def gateway_available(root: Path | None = None) -> bool:
    return gateway_cli_path(root).exists()


def _announcement_text(*, title: str, url: str, version: str,
                       participants: Any, mode: str, state: str,
                       verdict: str | None = None,
                       checks: str | None = None) -> str:
    lines = [f"Симуляция чата: {title}"]
    if verdict:
        lines.append(f"Итог: {verdict}")
    else:
        lines.append(f"Запуск проверки · {mode or 'симуляция'}")
    bits = []
    if participants not in (None, ""):
        bits.append(f"участников: {participants}")
    bits.append(f"состояние: {state}")
    if version:
        bits.append(f"версия {version}")
    if bits:
        lines.append(" · ".join(bits))
    if checks:
        lines.append(f"Проверки: {checks}")
    lines.append(f"Смотреть: {url} (открывается на этой машине)")
    lines.append(INFRA_NOTICE_LINE)
    return "\n".join(lines)


def _extract_message_id(stdout: str) -> int | None:
    for line in reversed((stdout or "").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        found = _find_message_id(payload)
        if found is not None:
            return found
    return None


def _find_message_id(value: Any) -> int | None:
    if isinstance(value, Mapping):
        if isinstance(value.get("message_id"), int):
            return int(value["message_id"])
        for nested in value.values():
            found = _find_message_id(nested)
            if found is not None:
                return found
    elif isinstance(value, list):
        for nested in value:
            found = _find_message_id(nested)
            if found is not None:
                return found
    return None


def _run_gateway(command: list[str], root: Path, runner: Callable[..., Any],
                 timeout: float) -> tuple[bool, str, str, int]:
    try:
        completed = runner(command, cwd=str(root), capture_output=True,
                           text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "", f"{exc.__class__.__name__}: {exc}", -1
    return (completed.returncode == 0,
            completed.stdout or "",
            completed.stderr or "",
            completed.returncode)


def announce_start(base_url: str, run_id: str, *, title: str,
                   version: str = "", participants: Any = None,
                   mode: str = "", state: str = "идёт",
                   root: Path | None = None,
                   python: str | None = None,
                   runner: Callable[..., Any] | None = None,
                   timeout: float = 60.0) -> dict[str, Any]:
    """Return the run URL and, when possible, post a compact start notice.

    The caller is expected to open ``result["url"]`` in the embedded browser.
    """
    url = run_url(base_url, run_id)
    result: dict[str, Any] = {
        "url": url,
        "run_id": str(run_id),
        "embedded_browser": {"action": "browser.tabs.open", "url": url},
        "gateway": False,
        "delivered": False,
        "message_id": None,
        "note": "",
    }
    root = Path(root) if root is not None else repo_root()
    if not gateway_available(root):
        result["note"] = (
            "Telegram E2E gateway недоступен в этой ветке; "
            "откройте url встроенным браузером.")
        return result
    text = _announcement_text(
        title=title, url=url, version=version, participants=participants,
        mode=mode, state=state)
    command = [python or sys.executable, "-m",
               "tools.telegram_e2e.gateway_cli", "--mode", "local",
               "send", "--text", text]
    ok, stdout, stderr, code = _run_gateway(
        command, root, runner or subprocess.run, timeout)
    result.update({
        "gateway": True,
        "delivered": bool(ok),
        "message_id": _extract_message_id(stdout),
        "note": "" if ok else f"gateway exit {code}: {stderr.strip()[:200]}",
    })
    return result


def announce_finish(base_url: str, run_id: str, *, title: str,
                    verdict: str, checks: str = "", version: str = "",
                    participants: Any = None, mode: str = "", state: str = "завершён",
                    start_message_id: int | None = None,
                    prefer_edit: bool = False,
                    root: Path | None = None,
                    python: str | None = None,
                    runner: Callable[..., Any] | None = None,
                    timeout: float = 60.0) -> dict[str, Any]:
    """Keep the same link and add the result, editing when the gateway allows.

    The current gateway CLI has no message-edit subcommand, so the default is a
    single compact follow-up notice that repeats the run link.  When
    ``prefer_edit`` is set and a message id is known, an ``edit`` call is tried
    first and a failed attempt falls back to the follow-up.
    """
    url = run_url(base_url, run_id)
    result: dict[str, Any] = {
        "url": url,
        "run_id": str(run_id),
        "gateway": False,
        "delivered": False,
        "edited": False,
        "message_id": None,
        "note": "",
    }
    root = Path(root) if root is not None else repo_root()
    if not gateway_available(root):
        result["note"] = (
            "Telegram E2E gateway недоступен в этой ветке; "
            "итог доступен по url.")
        return result
    text = _announcement_text(
        title=title, url=url, version=version, participants=participants,
        mode=mode, state=state, verdict=verdict, checks=checks)
    run = runner or subprocess.run
    if prefer_edit and start_message_id is not None:
        edit_command = [python or sys.executable, "-m",
                        "tools.telegram_e2e.gateway_cli", "--mode", "local",
                        "edit", "--message-id", str(int(start_message_id)),
                        "--text", text]
        ok, stdout, _stderr, _code = _run_gateway(
            edit_command, root, run, timeout)
        if ok:
            result.update({"gateway": True, "delivered": True, "edited": True,
                           "message_id": _extract_message_id(stdout)
                           or int(start_message_id), "note": "сообщение обновлено"})
            return result
    command = [python or sys.executable, "-m",
               "tools.telegram_e2e.gateway_cli", "--mode", "local",
               "send", "--text", text]
    ok, stdout, stderr, code = _run_gateway(command, root, run, timeout)
    result.update({
        "gateway": True,
        "delivered": bool(ok),
        "message_id": _extract_message_id(stdout),
        "note": "" if ok else f"gateway exit {code}: {stderr.strip()[:200]}",
    })
    return result


__all__ = [
    "INFRA_ORIGIN_MARKER",
    "INFRA_NOTICE_LINE",
    "announce_finish",
    "announce_start",
    "gateway_available",
    "repo_root",
    "run_url",
]
