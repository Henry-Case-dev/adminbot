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


#: Explicit run modes.  ``deterministic`` drives the real shop/vote/effect
#: services with scenario-supplied typed inputs (no LLM).  ``semantic`` feeds
#: natural participant messages through the real handlers/Observer/L1/Writer/
#: tools and the configured real text LLM(s).  ``combined`` runs both in one
#: scenario.  The mode is data, not a decorative label: the viewer must be able
#: to tell whether real model calls happened.
RUN_MODES = ("deterministic", "semantic", "combined")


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
    mode: str = "deterministic"
    checks: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    _seq: int = 0
    _handle: Any = None
    _session: Any = None

    # -- lifecycle ----------------------------------------------------------
    def open(self) -> "ScenarioRun":
        self.directory.mkdir(parents=True, exist_ok=True)
        if str(self.mode) not in RUN_MODES:
            raise ValueError(f"unknown run mode: {self.mode!r}")
        metadata = {
            "run_id": self.run_id,
            "scenario": self.scenario,
            "expected": self.expected,
            "mode": str(self.mode),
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
            "mode": str(self.mode),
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
                 f"- Mode: {self.mode}",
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
              root: Path | None = None, mode: str = "deterministic"
              ) -> ScenarioRun:
    """Create a durable run directory and return the open logger.

    ``mode`` is the explicit run mode (``deterministic`` / ``semantic`` /
    ``combined``).  It is stored in ``run.json`` and every summary so a viewer
    can tell whether the run exercised the real semantic pipeline and models.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"vtsim-{stamp}-{_slug(scenario)}-{uuid.uuid4().hex[:6]}"
    base = Path(root) if root is not None else evidence_root()
    run = ScenarioRun(
        run_id=run_id, directory=base / run_id, scenario=str(scenario),
        seed=int(seed), config=dict(config or {}), expected=str(expected),
        version=dict(version if version is not None else tested_version()),
        started_at=_utc_now(), mode=str(mode))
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
    elif kind == "user_message":
        detail = (f"user={data.get('user_id')} "
                  f"name={data.get('name')!r} text={str(data.get('text') or '')[:80]!r}")
    elif kind == "llm_call":
        detail = (f"step={data.get('step')} model={data.get('model')} "
                  f"ok={data.get('ok')} ms={data.get('elapsed_ms')} "
                  f"in={data.get('input_tokens')} out={data.get('output_tokens')} "
                  f"out_head={str(data.get('output_head') or '')[:60]!r}")
    elif kind == "tool_call":
        detail = (f"tool={data.get('tool')} ok={data.get('ok')} "
                  f"args={_json(data.get('args') or {})[:80]} "
                  f"result_head={str(data.get('result_head') or '')[:60]!r}")
    elif kind == "l1_plan":
        detail = (f"action={data.get('action')} "
                  f"request_kind={data.get('request_kind')} "
                  f"source={data.get('source')} model={data.get('model')}")
    elif kind == "intake_describe":
        detail = (f"status={data.get('status')} "
                  f"session={data.get('session_id')} "
                  f"target={data.get('target_label')!r} "
                  f"capability={data.get('capability')} "
                  f"duration={data.get('duration_seconds')} "
                  f"missing={data.get('missing')}")
    elif kind == "intake_confirm":
        detail = (f"status={data.get('status')} "
                  f"order={data.get('order_id')} "
                  f"reason={data.get('reason')}")
    elif kind == "current_state_block":
        detail = str(data.get("text") or "")[:300]
    elif kind == "intake_parse":
        detail = (f"ref={data.get('target_ref')!r} "
                  f"mention={data.get('target_mention')!r} "
                  f"username={data.get('target_username')!r} "
                  f"uid={data.get('target_user_id')} "
                  f"res={data.get('target_resolution')!r} "
                  f"cap={data.get('capability')} "
                  f"dur={data.get('duration_seconds')} "
                  f"clar={data.get('needs_clarification')}")
    elif kind == "invoice_created":
        detail = (f"Счёт выставлен: {data.get('title')!r} — "
                  f"{data.get('amount')} ⭐ (виртуальные Stars), "
                  f"ожидает оплаты")
    elif kind == "precheckout_opened":
        detail = (f"Окно оплаты открыто: покупатель {data.get('payer')}, "
                  f"{data.get('amount')} ⭐ (виртуальные Stars)")
    elif kind == "precheckout_answered":
        detail = ("Проверка оплаты пройдена" if data.get("ok")
                  else "Проверка оплаты не пройдена")
    elif kind == "payment_succeeded":
        detail = (f"Оплата получена: {data.get('amount')} ⭐ "
                  f"(виртуальные Stars); "
                  f"баланс покупателя {data.get('payer_balance')}, "
                  f"баланс бота {data.get('bot_balance')}")
    elif kind == "payment_failed":
        detail = (f"Оплата не выполнена: {data.get('reason')} "
                  "(виртуальные Stars)")
    elif kind == "refund_succeeded":
        detail = (f"Stars возвращены: {data.get('amount')} ⭐ "
                  f"(виртуальные Stars); "
                  f"баланс покупателя {data.get('payer_balance')}, "
                  f"баланс бота {data.get('bot_balance')}")
    elif kind == "refund_failed":
        detail = (f"Возврат не выполнен: {data.get('reason')} "
                  "(виртуальные Stars)")
    elif kind == "refund_response_lost":
        detail = ("Возврат выполнен, но ответ Telegram потерян — "
                  "результат подтверждается сверкой (виртуальные Stars)")
    elif kind == "stars_balance":
        detail = (f"Балансы (виртуальные Stars): покупатель "
                  f"{data.get('payer_balance')}, бот "
                  f"{data.get('bot_balance')}")
    elif kind == "reconcile":
        detail = (f"Сверка Stars: проверено {data.get('checked')}, "
                  f"учтено платежей {data.get('matched_credits')}, "
                  f"возвратов {data.get('matched_refunds')}, "
                  f"расхождений "
                  f"{len(data.get('unrecorded_credits') or ()) + len(data.get('unmatched_refunds') or ()) + len(data.get('missing_refunds') or ())}"
                  + (" (неполные данные)" if data.get("truncated") else ""))
    elif kind == "vote_ballot":
        detail = (f"poll={data.get('poll_id')} user={data.get('user_id')} "
                  f"options={data.get('options')}")
    elif kind == "vote_poll_closed":
        detail = (f"poll={data.get('poll_id')} "
                  f"native_total={data.get('native_total')}")
    elif kind == "vote_finalized":
        detail = (f"vote={data.get('vote_id')} state={data.get('state')} "
                  f"decided={data.get('decided')} "
                  f"result={_json(data.get('result') or {})[:100]}")
    elif kind in ("chat_action", "message_reaction", "message_edited"):
        detail = _json({k: v for k, v in data.items() if k != "text"})[:140]
    elif kind == "writer":
        detail = (f"model={data.get('model')} ok={data.get('ok')} "
                  f"text={str(data.get('text') or '')[:80]!r}")
    elif kind == "semantic_stage":
        detail = (f"{data.get('stage')} -> {data.get('outcome')} "
                  f"{_json({k: v for k, v in data.items() if k not in ('stage', 'outcome')})[:120]}")
    elif kind == "pipeline_log":
        detail = str(data.get("message") or "")[:160]
    elif kind == "verdict":
        detail = f"verdict={data.get('verdict')}"
    elif kind == "error":
        detail = str(data.get("message") or "")
    else:
        detail = _json(data)
    when_text = "" if when is None else f" t={when}"
    return f"[{seq:04d}]{when_text} {source}:{kind} {detail}"


__all__ = [
    "EVIDENCE_SUBDIR", "LoadedRun", "RUN_MODES", "ScenarioRun", "evidence_root",
    "list_runs", "load_run", "render_event", "start_run", "tested_version",
]
