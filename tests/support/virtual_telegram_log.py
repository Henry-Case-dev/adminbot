"""Durable, read-only run log for the virtual Telegram simulator.

This is deliberately a small observability seam, not a viewer and not a second
test runner.  Each scenario writes one directory:

    <WorkspaceData>/evidence/virtual-telegram-sim/<run_id>/
        run.json          scenario config, seed, tested commit, start time
        events.jsonl      append-only, one actual virtual event per line
        final_state.json  final virtual chat state (Telegram side)
        timeline.md       compact human-readable rendering of the events

The events are emitted from the virtual Telegram session and from observed
scenario checks.  They are independent of the bot's own claims: a viewer can
replay ``events.jsonl`` without re-running the bot and without any LLM call.

Location: ``ADMINBOT_VIRTUAL_SIM_ROOT`` (or ``OPENCODE_WORKSPACE_DATA``) when
set; otherwise the standard OpenCode ``WorkspaceData`` under the user's
config directory; otherwise the repository's own ``WorkspaceData``.  Nothing
is written to production or to the bot's databases.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

EVIDENCE_SUBDIR = ("evidence", "virtual-telegram-sim")
_REPO_ROOT = Path(__file__).resolve().parents[2]


def evidence_root() -> Path:
    override = os.environ.get("ADMINBOT_VIRTUAL_SIM_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    workspace = os.environ.get("OPENCODE_WORKSPACE_DATA")
    if workspace:
        return (Path(workspace).expanduser().resolve()
                / EVIDENCE_SUBDIR[0] / EVIDENCE_SUBDIR[1])
    standard = (Path.home() / ".config" / "opencode" / "WorkspaceData"
                / EVIDENCE_SUBDIR[0] / EVIDENCE_SUBDIR[1])
    if standard.parent.parent.exists():
        return standard
    return _REPO_ROOT / "WorkspaceData" / EVIDENCE_SUBDIR[0] \
        / EVIDENCE_SUBDIR[1]


def tested_version(repo_root: Path | None = None) -> dict[str, Any]:
    """Commit/ref actually checked out for this run (read-only)."""
    root = Path(repo_root or _REPO_ROOT)
    info: dict[str, Any] = {"repo": str(root), "commit": "", "dirty": None}
    try:
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=15, check=False)
        if commit.returncode == 0:
            info["commit"] = commit.stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            capture_output=True, text=True, timeout=15, check=False)
        if status.returncode == 0:
            info["dirty"] = bool(status.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return info


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value)).strip("-")
    return (cleaned or "scenario")[:48]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      default=str, separators=(",", ":"))


@dataclass
class ScenarioRun:
    """One scenario run: metadata + append-only events + final state."""

    run_id: str
    directory: Path
    scenario: str
    seed: int
    config: Mapping[str, Any]
    expected: str = ""
    version: Mapping[str, Any] = field(default_factory=dict)
    started_at: str = ""
    checks: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    _seq: int = 0
    _handle: Any = None
    _session: Any = None

    # -- lifecycle ----------------------------------------------------------
    def open(self) -> "ScenarioRun":
        self.directory.mkdir(parents=True, exist_ok=True)
        metadata = {
            "run_id": self.run_id,
            "scenario": self.scenario,
            "expected": self.expected,
            "seed": int(self.seed),
            "config": dict(self.config),
            "version": dict(self.version),
            "started_at": self.started_at or _utc_now(),
        }
        _atomic_write(self.directory / "run.json",
                      json.dumps(metadata, ensure_ascii=False, indent=2,
                                 sort_keys=True, default=str) + "\n")
        self._handle = (self.directory / "events.jsonl").open(
            "a", encoding="utf-8", newline="\n")
        return self

    def attach_session(self, session: Any) -> None:
        """Route actual virtual-Telegram changes into this run log."""
        self._session = session

        def _sink(kind: str, payload: Mapping[str, Any]) -> None:
            self.event(kind, source="virtual_telegram", **dict(payload))

        session.event_sink = _sink

    def event(self, kind: str, *, source: str = "scenario",
              at: int | None = None, **data: Any) -> dict[str, Any]:
        self._seq += 1
        if at is None and self._session is not None:
            try:
                at = int(self._session.clock["now"])
            except (KeyError, TypeError, ValueError):
                at = None
        event = {
            "seq": self._seq,
            "recorded_at": _utc_now(),
            "virtual_time": at,
            "source": str(source),
            "type": str(kind),
            "data": data,
        }
        self.events.append(event)
        if self._handle is not None:
            self._handle.write(_json(event) + "\n")
            self._handle.flush()
            os.fsync(self._handle.fileno())
        return event

    def check(self, name: str, *, expected: Any, actual: Any,
              ok: bool | None = None) -> bool:
        passed = bool(expected == actual) if ok is None else bool(ok)
        record = {"name": str(name), "expected": expected, "actual": actual,
                  "ok": passed}
        self.checks.append(record)
        self.event("check", source="check", **record)
        return passed

    def error(self, message: str, **data: Any) -> None:
        record = {"message": str(message), **data}
        self.errors.append(record)
        self.event("error", source="scenario", **record)

    def finish(self, verdict: str, *, virtual_state: Mapping[str, Any] | None
               = None, notes: str = "") -> dict[str, Any]:
        verdict = str(verdict).upper()
        if verdict not in ("PASS", "FAIL", "PARTIAL"):
            raise ValueError(f"unknown verdict: {verdict}")
        if virtual_state is not None:
            _atomic_write(
                self.directory / "final_state.json",
                json.dumps(virtual_state, ensure_ascii=False, indent=2,
                           sort_keys=True, default=str) + "\n")
        summary = {
            "run_id": self.run_id,
            "scenario": self.scenario,
            "verdict": verdict,
            "checks": len(self.checks),
            "failed_checks": [c["name"] for c in self.checks if not c["ok"]],
            "errors": list(self.errors),
            "finished_at": _utc_now(),
            "notes": notes,
        }
        self.event("verdict", source="check", **summary)
        _atomic_write(self.directory / "summary.json",
                      json.dumps(summary, ensure_ascii=False, indent=2,
                                 sort_keys=True, default=str) + "\n")
        if virtual_state is not None:
            states: Mapping[str, Any] = virtual_state
        else:
            states = {}
        lines = [f"# Virtual Telegram run {self.run_id}", "",
                 f"- Scenario: {self.scenario}",
                 f"- Verdict: {verdict}",
                 f"- Seed: {self.seed}",
                 f"- Commit: {self.version.get('commit', '')}",
                 f"- Checks: {len(self.checks)} "
                 f"({len([c for c in self.checks if c['ok']])} ok)", ""]
        if states:
            lines.append(f"- Final virtual time: {states.get('virtual_time')}")
            lines.append("")
        for event in self.events:
            lines.append(render_event(event))
        _atomic_write(self.directory / "timeline.md", "\n".join(lines) + "\n")
        if self._handle is not None:
            self._handle.flush()
            os.fsync(self._handle.fileno())
            self._handle.close()
            self._handle = None
        if self._session is not None:
            try:
                self._session.event_sink = None
            except Exception:  # pragma: no cover - defensive
                pass
        return summary


def start_run(*, scenario: str, seed: int = 0,
              config: Mapping[str, Any] | None = None, expected: str = "",
              version: Mapping[str, Any] | None = None,
              root: Path | None = None) -> ScenarioRun:
    """Create a durable run directory and return the open logger."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"vtsim-{stamp}-{_slug(scenario)}-{uuid.uuid4().hex[:6]}"
    base = Path(root) if root is not None else evidence_root()
    run = ScenarioRun(
        run_id=run_id, directory=base / run_id, scenario=str(scenario),
        seed=int(seed), config=dict(config or {}), expected=str(expected),
        version=dict(version if version is not None else tested_version()),
        started_at=_utc_now())
    return run.open()


# -- loader / replay helper (for a future read-only viewer) ------------------
def _resolve_run(run: str | Path, root: Path | None = None) -> Path:
    candidate = Path(run)
    if candidate.is_dir() and (candidate / "events.jsonl").exists():
        return candidate
    base = Path(root) if root is not None else evidence_root()
    direct = base / str(run)
    if direct.is_dir():
        return direct
    raise FileNotFoundError(f"virtual telegram run not found: {run}")


def list_runs(root: Path | None = None) -> list[str]:
    base = Path(root) if root is not None else evidence_root()
    if not base.exists():
        return []
    return sorted((path.name for path in base.iterdir()
                   if path.is_dir() and (path / "events.jsonl").exists()),
                  reverse=True)


@dataclass
class LoadedRun:
    run_id: str
    directory: Path
    metadata: dict[str, Any]
    events: list[dict[str, Any]]
    final_state: dict[str, Any]
    summary: dict[str, Any]

    def replay(self) -> Iterator[dict[str, Any]]:
        """Display recorded events only; never re-executes or calls an LLM."""
        return iter(self.events)

    def timeline(self) -> str:
        return "\n".join(render_event(event) for event in self.events)


def load_run(run: str | Path, root: Path | None = None) -> LoadedRun:
    directory = _resolve_run(run, root=root)
    metadata = {}
    run_json = directory / "run.json"
    if run_json.exists():
        metadata = json.loads(run_json.read_text(encoding="utf-8"))
    events: list[dict[str, Any]] = []
    with (directory / "events.jsonl").open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    final_state: dict[str, Any] = {}
    state_json = directory / "final_state.json"
    if state_json.exists():
        final_state = json.loads(state_json.read_text(encoding="utf-8"))
    summary: dict[str, Any] = {}
    summary_json = directory / "summary.json"
    if summary_json.exists():
        summary = json.loads(summary_json.read_text(encoding="utf-8"))
    return LoadedRun(run_id=directory.name, directory=directory,
                     metadata=metadata, events=events,
                     final_state=final_state, summary=summary)


def render_event(event: Mapping[str, Any]) -> str:
    """One stable human-readable line for timeline.md and future viewers."""
    seq = int(event.get("seq") or 0)
    when = event.get("virtual_time")
    source = str(event.get("source") or "")
    kind = str(event.get("type") or "?")
    data = event.get("data") or {}
    if kind == "check":
        mark = "OK" if data.get("ok") else "MISMATCH"
        detail = (f"{data.get('name')}: expected={data.get('expected')!r} "
                  f"actual={data.get('actual')!r} {mark}")
    elif kind == "ballot":
        options = data.get("options") or []
        detail = (f"user={data.get('user_id')} poll={data.get('poll_id')} "
                  f"options={options}"
                  + (" RETRACTED" if data.get("retracted") else ""))
    elif kind == "message_sent":
        reply = data.get("reply_to_message_id")
        detail = (f"chat={data.get('chat_id')} msg={data.get('message_id')} "
                  f"reply_to={reply} text={str(data.get('text') or '')[:70]!r}")
    elif kind == "poll_created":
        detail = (f"poll={data.get('poll_id')} msg={data.get('message_id')} "
                  f"open_period={data.get('open_period')} "
                  f"closes_at={data.get('closes_at')}")
    elif kind in ("restriction_applied", "restriction_expired",
                  "ban_applied", "unban_applied"):
        detail = (f"user={data.get('user_id')} status={data.get('status')} "
                  f"until_date={data.get('until_date')}")
    elif kind == "poll_closed_by_timer":
        detail = (f"poll={data.get('poll_id')} closed_at="
                  f"{data.get('closed_at')} total={data.get('total')}")
    elif kind == "verdict":
        detail = f"verdict={data.get('verdict')}"
    elif kind == "error":
        detail = str(data.get("message") or "")
    else:
        detail = _json(data)
    when_text = "" if when is None else f" t={when}"
    return f"[{seq:04d}]{when_text} {source}:{kind} {detail}"


__all__ = [
    "EVIDENCE_SUBDIR", "LoadedRun", "ScenarioRun", "evidence_root",
    "list_runs", "load_run", "render_event", "start_run", "tested_version",
]
