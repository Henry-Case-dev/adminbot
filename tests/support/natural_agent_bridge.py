"""Agent-in-the-loop bridge for real product prompts (C1-C2 natural check).

The product asks a configured LLM for decisions/answers at ``generate``
boundaries (Direct L1 plan, bounded Tool Orchestrator steps, L2 writer).  In a
container without a product LLM key, an agent can act as the *available
model*: this adapter records every real prompt (messages, step, kwargs) and
returns the agent's recorded response from a JSONL file.  When no recorded
response exists yet in capture mode, it writes the pending prompt to disk and
terminates the process without letting product fallbacks swallow the lack of
a model.  Re-running from a fresh isolated stack replays the same deterministic
product path and consumes recorded decisions in order.

Only the external environment is simulated: controlled web search/article
extraction and the virtual Telegram session from the existing test stand.
The Direct pipeline, L1 planning, orchestrator, ToolRouter capabilities,
chart renderer, artifact store and delivery mechanics are real product code.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import struct
import subprocess
import tempfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
# External search provider presence for the simulated environment: the real
# product capability truth reads this key to decide whether web_search is
# configured.  The actual network call is replaced by the controlled
# _ScenarioSearch injected into ToolRouter; no real provider is contacted.
os.environ.setdefault("TAVILY_API_KEY", "simulated-test-key-not-real")

SCENARIOS = (
    "scenario-a-research",
    "scenario-b-unit-conflict",
    "scenario-c-gap",
    "scenario-d-user-data",
)

PENDING_EXIT_CODE = 42


class BridgeMissingResponse(BaseException):
    """Replay mode hit a call with no recorded agent response."""


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


class _SimulatedConfigCache:
    """Read-only configured-key presence for the simulated environment.

    Represents an external search provider being configured in the product
    (capability truth reads ``keys.tavily_api_key`` through hot_config).  The
    actual search call is still replaced by ``_ScenarioSearch`` injected into
    ToolRouter; no provider is contacted.
    """

    def __init__(self, values: dict[str, Any]):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    # Read-only role/permission surface used by chat_access/roles helpers;
    # the simulated environment has no extra configured roles.
    def get_role(self, telegram_id: int):
        return None

    def roles(self) -> dict:
        return {}

    def get_permissions(self, role_name: str):
        return None

    def get_permissions_by_telegram_id(self, telegram_id: int):
        return None


class _ScenarioSearch:
    """Controlled external search environment (returns configured text)."""

    def __init__(self, text: str):
        self.text = text
        self.calls: list[str] = []

    async def search(self, query, max_symbols=None, **kwargs):
        self.calls.append(str(query))
        return self.text


class _ScenarioExtractor:
    """Controlled external article extractor (returns configured document)."""

    def __init__(self, text: str):
        self.text = text
        self.calls: list[tuple[str, Any]] = []

    async def extract_document(self, url, *, ceiling=None):
        from services.web_content_extractor import ExtractedDocument
        self.calls.append((str(url), ceiling))
        return ExtractedDocument(url=str(url), text=self.text,
                                 total_chars=len(self.text), ceiling=ceiling)


class FileBridgeLLM:
    """LLM seam backed by recorded agent responses (one JSONL per scenario)."""

    def __init__(self, *, scenario: str, responses_path: Path,
                 pending_path: Path, transcript_path: Path | None,
                 allow_pending: bool):
        self.scenario = scenario
        self.responses_path = Path(responses_path)
        self.pending_path = Path(pending_path)
        self.transcript_path = (Path(transcript_path)
                                if transcript_path is not None else None)
        self.allow_pending = allow_pending
        self.responses = self._load_responses()
        self.index = 0
        self.transcript: list[dict[str, Any]] = []

    def _load_responses(self) -> list[dict[str, Any]]:
        if not self.responses_path.exists():
            return []
        items: list[dict[str, Any]] = []
        for line_no, line in enumerate(
                self.responses_path.read_text(encoding="utf-8").splitlines(),
                start=1):
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            if not isinstance(item, dict) or "response" not in item:
                raise ValueError(
                    f"{self.responses_path}:{line_no}: bad response record")
            items.append(item)
        return items

    def _write_transcript(self) -> None:
        if self.transcript_path is None:
            return
        self.transcript_path.parent.mkdir(parents=True, exist_ok=True)
        self.transcript_path.write_text(
            json.dumps({
                "scenario": self.scenario,
                "responses_file": self.responses_path.name,
                "calls": self.transcript,
            }, ensure_ascii=False, indent=2),
            encoding="utf-8")

    async def generate(self, messages, temperature=None, chat_id=None,
                       module=None, step=None, correlation_id=None, **kwargs):
        request = {
            "index": self.index,
            "scenario": self.scenario,
            "step": step,
            "module": module,
            "chat_id": chat_id,
            "correlation_id": correlation_id,
            "messages": _json_safe(messages),
            "kwargs": _json_safe(kwargs),
        }
        if self.index >= len(self.responses):
            self._write_pending(request)
            if self.allow_pending:
                self._write_transcript()
                digest = format_pending_digest(request)
                print(digest, flush=True)
                print(f"PENDING_JSON={self.pending_path}", flush=True)
                os._exit(PENDING_EXIT_CODE)
            raise BridgeMissingResponse(
                f"{self.scenario}: missing recorded agent response for "
                f"call {self.index} step={step} "
                f"({self.responses_path})")
        record = self.responses[self.index]
        if int(record.get("index", self.index)) != self.index:
            raise BridgeMissingResponse(
                f"{self.scenario}: response index mismatch at {self.index}")
        if record.get("step") not in (None, step):
            raise BridgeMissingResponse(
                f"{self.scenario}: response step mismatch at {self.index}: "
                f"recorded={record.get('step')} actual={step}")
        response = str(record["response"])
        self.transcript.append({"request": request, "response": response})
        self.index += 1
        self._write_transcript()
        return response

    def _write_pending(self, request: dict[str, Any]) -> None:
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "request": request,
            "next_index": self.index,
            "responses_file": str(self.responses_path),
            "model": {
                "provider": "DeepSeek V4.1 Flash",
                "model": "deepseek-flash",
                "note": ("agent-in-the-loop: response authored by the "
                         "available agent model, not a product provider"),
            },
        }
        tmp = self.pending_path.with_suffix(self.pending_path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(self.pending_path)
        text_path = self.pending_path.with_suffix(".txt")
        text_path.write_text(format_pending_text(request), encoding="utf-8")

    def assert_fully_consumed(self) -> None:
        if self.index != len(self.responses):
            raise AssertionError(
                f"{self.scenario}: consumed {self.index} responses, file has "
                f"{len(self.responses)}")


def _message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False, indent=2)


def format_pending_text(request: dict[str, Any]) -> str:
    lines = [
        f"SCENARIO: {request.get('scenario')}",
        f"INDEX: {request.get('index')}",
        f"STEP: {request.get('step')}",
        f"MODULE: {request.get('module')}",
        f"CHAT_ID: {request.get('chat_id')}",
        f"KWARGS: {json.dumps(request.get('kwargs') or {}, ensure_ascii=False)}",
        "",
    ]
    for idx, message in enumerate(request.get("messages") or []):
        role = message.get("role")
        lines.append(f"--- MESSAGE {idx} role={role} ---")
        lines.append(_message_text(message))
        lines.append("")
    return "\n".join(lines)


def format_pending_digest(request: dict[str, Any]) -> str:
    lines = [
        f"STEP={request.get('step')} MODULE={request.get('module')} "
        f"INDEX={request.get('index')} "
        f"KWARGS={json.dumps(request.get('kwargs') or {}, ensure_ascii=False)}",
    ]
    for idx, message in enumerate(request.get("messages") or []):
        role = message.get("role")
        text = _message_text(message)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        if role == "system" and len(text) > 4000 \
                and request.get("step") != "orchestrator":
            lines.append(
                f"--- [{idx}] system len={len(text)} sha256={digest} "
                f"(full in pending .txt) ---")
            continue
        lines.append(f"--- [{idx}] {role} len={len(text)} sha256={digest} ---")
        lines.append(text)
    return "\n".join(lines)


def _participants():
    from tests.support import virtual_semantic as vs
    from tests.test_moderation_production_fix import BUYER
    return (
        vs.VirtualParticipant(9001, "owner", first_name="Владелец",
                              username="owner"),
        vs.VirtualParticipant(BUYER, "member", first_name="Ирина",
                              username="irina"),
        vs.VirtualParticipant(30000, "bot", first_name="Adminbot",
                              username=vs.BOT_USERNAME),
    )


class _TraceRouter:
    """Record real ToolRouter dispatch arguments/results without alteration."""

    def __init__(self, router):
        self.router = router
        self.trace: list[dict[str, Any]] = []
        self._real = router.dispatch

    async def _dispatch(self, name, arguments, ctx):
        result = await self._real(name, arguments, ctx)
        self.trace.append({
            "tool": name,
            "arguments": _json_safe(arguments or {}),
            "result": result,
        })
        return result

    def install(self) -> None:
        self.router.dispatch = self._dispatch


def _parse_tool_results(trace: list[dict[str, Any]], tool: str
                        ) -> list[dict[str, Any]]:
    found = []
    for row in trace:
        if row["tool"] != tool:
            continue
        parsed = None
        try:
            parsed = json.loads(row["result"])
        except Exception:
            parsed = None
        found.append({"arguments": row["arguments"], "result": row["result"],
                      "json": parsed})
    return found


def _tool_trace(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for row in trace:
        parsed = None
        try:
            parsed = json.loads(row["result"])
        except Exception:
            parsed = None
        rows.append({
            "tool": row["tool"],
            "arguments": row["arguments"],
            "result": parsed if parsed is not None else row["result"],
        })
    return rows


def _failed_bool_checks(checks: dict[str, Any]) -> list[str]:
    return [name for name, value in checks.items()
            if isinstance(value, bool) and not value]


def decode_png_rgb(data: bytes) -> tuple[int, int, list[bytes]]:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG")
    pos = 8
    idat = bytearray()
    width = height = None
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            width, height, depth, ctype, _comp, _flt, _inter = (
                struct.unpack(">IIBBBBB", chunk))
            if depth != 8 or ctype != 2:
                raise ValueError(f"unsupported PNG format depth={depth} "
                                 f"ctype={ctype}")
        elif tag == b"IDAT":
            idat.extend(chunk)
        elif tag == b"IEND":
            break
    raw = zlib.decompress(bytes(idat))
    stride = int(width) * 3
    rows: list[bytes] = []
    cursor = 0
    for _ in range(int(height)):
        filter_type = raw[cursor]
        cursor += 1
        if filter_type != 0:
            raise ValueError(f"unsupported PNG filter {filter_type}")
        rows.append(raw[cursor:cursor + stride])
        cursor += stride
    return int(width), int(height), rows


def count_series_pixels_in_region(png_bytes: bytes, *, x0: int, x1: int,
                                  y0: int = 70, y1: int = 510
                                  ) -> int:
    width, height, rows = decode_png_rgb(png_bytes)
    target = bytes((31, 119, 180))
    count = 0
    for y in range(max(0, y0), min(height, y1 + 1)):
        row = rows[y]
        for x in range(max(0, x0), min(width, x1 + 1)):
            if row[x * 3:x * 3 + 3] == target:
                count += 1
    return count


def _artifact_meta(ma, asset_id: str, chat_id: int) -> dict[str, Any]:
    artifact = ma.load_artifact(asset_id, chat_id=int(chat_id))
    if artifact is None or not artifact.stored:
        raise AssertionError(f"artifact {asset_id} not stored")
    disk = Path(artifact.path).read_bytes()
    if not disk.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AssertionError("artifact is not PNG")
    sha = hashlib.sha256(disk).hexdigest()
    if sha != artifact.sha256:
        raise AssertionError("artifact sha mismatch")
    return {
        "asset_id": str(asset_id),
        "sha256": sha,
        "length": len(disk),
        "bytes": disk,
    }


def _external_env_summary(search: _ScenarioSearch,
                          extractor: _ScenarioExtractor) -> dict[str, Any]:
    return {
        "search_calls": list(search.calls),
        "extractor_calls": [[u, c] for u, c in extractor.calls],
    }


async def _run_scenario_a(llm: FileBridgeLLM, tmp_path: Path) -> dict[str, Any]:
    from tests.support import virtual_semantic as vs
    from tests.test_moderation_production_fix import BUYER
    from services import media_artifacts as ma

    doc_url = "https://data.example/key-rate-2024"
    search = _ScenarioSearch(
        "ЦБ РФ — ключевая ставка\nАналитический обзор, декабрь 2024\n"
        + doc_url)
    extractor = _ScenarioExtractor(
        "Ключевая ставка ЦБ РФ\n"
        f"Источник: {doc_url}\n"
        "Год: 2024\nЗначение: 12.5%")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=71,
        enable_tool_router=True, tool_search=search)
    try:
        sem.direct.tool_router.deps.extractor = extractor
        tracer = _TraceRouter(sem.direct.tool_router)
        tracer.install()
        trace = tracer.trace

        await sem.send_text(
            BUYER,
            "Бот, посмотри, какие сейчас данные по ключевой ставке "
            "за 2024 год, и пришли график.",
            message_id=7101)
        turn1_end = len(trace)
        turn1_charts = _parse_tool_results(trace[:turn1_end], "render_chart")
        turn1_sends = _parse_tool_results(trace[:turn1_end], "send_media")
        if not turn1_charts or not turn1_sends:
            raise AssertionError(
                f"research turn did not render/send: {trace[:turn1_end]}")
        chart1 = turn1_charts[-1]["json"]
        send1 = turn1_sends[-1]["json"]
        asset1 = chart1["artifact"]["asset_id"]
        meta1 = _artifact_meta(ma, asset1, sem.chat_id)
        media1 = list(sem.stack.session.media_sent)
        sent1 = dict(media1[-1])

        doc_url2 = "https://data.example/key-rate-2024?v=2"
        search.text = ("ЦБ РФ — ключевая ставка (обновление)\n" + doc_url2)
        extractor.text = (
            "Ключевая ставка ЦБ РФ (обновлённые данные)\n"
            f"Источник: {doc_url2}\n"
            "Год: 2024\nЗначение: 16.0%")
        await sem.send_text(
            BUYER,
            "Бот, там вышли обновлённые данные — проверь ещё раз "
            "и пришли новый график.",
            message_id=7102)
        turn2_trace = trace[turn1_end:]
        turn2_charts = _parse_tool_results(turn2_trace, "render_chart")
        turn2_sends = _parse_tool_results(turn2_trace, "send_media")
        if not turn2_charts or not turn2_sends:
            raise AssertionError(
                f"updated research turn did not render/send: {turn2_trace}")
        chart2 = turn2_charts[-1]["json"]
        send2 = turn2_sends[-1]["json"]
        asset2 = chart2["artifact"]["asset_id"]
        meta2 = _artifact_meta(ma, asset2, sem.chat_id)
        media2 = list(sem.stack.session.media_sent)
        if len(media2) <= len(media1):
            raise AssertionError("second turn produced no new media delivery")
        sent2 = dict(media2[-1])

        fetch_rows = _parse_tool_results(trace, "fetch_article")
        search_rows = _parse_tool_results(trace, "execute_web_search")
        if not fetch_rows or not search_rows:
            raise AssertionError("research turn missed search/fetch")

        point1 = chart1["series"][0]["points"][0]
        point2 = chart2["series"][0]["points"][0]
        checks = {
            "first_point_y": point1["y"],
            "first_point_source": point1.get("source"),
            "second_point_y": point2["y"],
            "second_point_source": point2.get("source"),
            "first_source_propagated": point1.get("source") == doc_url,
            "second_source_propagated": point2.get("source") == doc_url2,
            "first_value_from_article": point1["y"] == 12.5,
            "second_value_from_article": point2["y"] == 16.0,
            "chart_value_changed": point1["y"] != point2["y"],
            "chart_source_changed": (
                point1.get("source") != point2.get("source")),
            "artifact_changed": asset1 != asset2,
            "artifact_sha_changed": meta1["sha256"] != meta2["sha256"],
            "delivered_bytes_changed": sent1["data"] != sent2["data"],
            "delivered_sha_matches_artifact_1": (
                sent1.get("sha256") == meta1["sha256"]),
            "delivered_sha_matches_artifact_2": (
                sent2.get("sha256") == meta2["sha256"]),
            "delivered_bytes_match_artifact_1": (
                sent1["data"] == meta1["bytes"]),
            "delivered_bytes_match_artifact_2": (
                sent2["data"] == meta2["bytes"]),
            "sent_chat_1": int(sent1.get("chat_id", 0)) == int(sem.chat_id),
            "sent_chat_2": int(sent2.get("chat_id", 0)) == int(sem.chat_id),
            "send1_status_success": send1.get("status") == "success",
            "send2_status_success": send2.get("status") == "success",
            "send1_message_matches": (
                int(send1.get("message_id", 0))
                == int(sent1.get("message_id", 0))),
            "send2_message_matches": (
                int(send2.get("message_id", 0))
                == int(sent2.get("message_id", 0))),
            "no_generate_image": all(
                row["tool"] != "generate_image" for row in trace),
        }
        failed = _failed_bool_checks(checks)
        return {
            "status": "PASS" if not failed else "FAIL",
            "failed_checks": failed,
            "user_turns": [
                "Бот, посмотри, какие сейчас данные по ключевой ставке "
                "за 2024 год, и пришли график.",
                "Бот, там вышли обновлённые данные — проверь ещё раз "
                "и пришли новый график.",
            ],
            "tool_sequence_turn1": [r["tool"] for r in trace[:turn1_end]],
            "tool_sequence_turn2": [r["tool"] for r in turn2_trace],
            "tool_trace_turn1": _tool_trace(trace[:turn1_end]),
            "tool_trace_turn2": _tool_trace(turn2_trace),
            "search_calls": list(search.calls),
            "extractor_calls": [[u, c] for u, c in extractor.calls],
            "fetched_markdown_turn1": (
                fetch_rows[0]["json"].get("markdown")
                if fetch_rows[0]["json"] else fetch_rows[0]["result"]),
            "fetched_markdown_turn2": (
                fetch_rows[-1]["json"].get("markdown")
                if fetch_rows[-1]["json"] else fetch_rows[-1]["result"]),
            "render_chart_arguments_turn1": turn1_charts[-1]["arguments"],
            "render_chart_arguments_turn2": turn2_charts[-1]["arguments"],
            "render_chart_result_turn1": chart1,
            "render_chart_result_turn2": chart2,
            "send_media_result_turn1": send1,
            "send_media_result_turn2": send2,
            "artifact_turn1": {
                "asset_id": meta1["asset_id"],
                "sha256": meta1["sha256"],
                "length": meta1["length"],
            },
            "artifact_turn2": {
                "asset_id": meta2["asset_id"],
                "sha256": meta2["sha256"],
                "length": meta2["length"],
            },
            "delivered_turn1": {
                "chat_id": int(sent1.get("chat_id", 0)),
                "message_id": int(sent1.get("message_id", 0)),
                "sha256": sent1.get("sha256"),
                "length": len(sent1.get("data") or b""),
            },
            "delivered_turn2": {
                "chat_id": int(sent2.get("chat_id", 0)),
                "message_id": int(sent2.get("message_id", 0)),
                "sha256": sent2.get("sha256"),
                "length": len(sent2.get("data") or b""),
            },
            "checks": checks,
        }
    finally:
        await sem.close()


async def _run_scenario_b(llm: FileBridgeLLM, tmp_path: Path
                          ) -> dict[str, Any]:
    from tests.support import virtual_semantic as vs
    from tests.test_moderation_production_fix import BUYER

    search = _ScenarioSearch("unused search")
    extractor = _ScenarioExtractor("unused extract")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=72,
        enable_tool_router=True, tool_search=search)
    try:
        sem.direct.tool_router.deps.extractor = extractor
        tracer = _TraceRouter(sem.direct.tool_router)
        tracer.install()
        trace = tracer.trace
        await sem.send_text(
            BUYER,
            "Бот, построй один график по этим данным: выручка "
            "120000 рублей и вес 80 кг за 2024 год.",
            message_id=7201)
        charts = _parse_tool_results(trace, "render_chart")
        if not charts:
            raise AssertionError(
                f"conflict turn did not invoke render_chart: {trace}")
        chart_row = charts[-1]
        result = chart_row["json"]
        if not isinstance(result, dict):
            raise AssertionError("render_chart result is not JSON")
        artifact_root = Path(os.environ["IMAGE_ARTIFACT_DIR"])
        png_files = list(artifact_root.rglob("*.png")) \
            if artifact_root.exists() else []
        checks = {
            "status_is_error": result.get("status") == "error",
            "reason_chart_unit_conflict": (
                result.get("reason") == "chart_unit_conflict"),
            "no_artifact_in_result": "artifact" not in result,
            "no_media_sent": len(sem.stack.session.media_sent) == 0,
            "no_search": not search.calls and not extractor.calls,
            "no_fetch": all(r["tool"] != "fetch_article" for r in trace),
            "no_png_persisted": len(png_files) == 0,
        }
        failed = _failed_bool_checks(checks)
        return {
            "status": "PASS" if not failed else "FAIL",
            "failed_checks": failed,
            "user_turns": [
                "Бот, построй один график по этим данным: выручка "
                "120000 рублей и вес 80 кг за 2024 год."],
            "tool_sequence": [r["tool"] for r in trace],
            "tool_trace": _tool_trace(trace),
            "search_calls": list(search.calls),
            "extractor_calls": [[u, c] for u, c in extractor.calls],
            "render_chart_arguments": chart_row["arguments"],
            "render_chart_result": result,
            "checks": checks,
        }
    finally:
        await sem.close()


async def _run_scenario_c(llm: FileBridgeLLM, tmp_path: Path
                          ) -> dict[str, Any]:
    from tests.support import virtual_semantic as vs
    from tests.test_moderation_production_fix import BUYER
    from services import media_artifacts as ma
    from services import chart_renderer as charts

    search = _ScenarioSearch("unused search")
    extractor = _ScenarioExtractor("unused extract")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=73,
        enable_tool_router=True, tool_search=search)
    try:
        sem.direct.tool_router.deps.extractor = extractor
        tracer = _TraceRouter(sem.direct.tool_router)
        tracer.install()
        trace = tracer.trace
        await sem.send_text(
            BUYER,
            "Бот, построй линейный график по годам: 2021 — 10, "
            "2022 — данных нет, 2023 — 15.",
            message_id=7301)
        chart_rows = _parse_tool_results(trace, "render_chart")
        if not chart_rows:
            raise AssertionError(f"gap turn did not render: {trace}")
        chart_row = chart_rows[-1]
        chart = chart_row["json"]
        if not isinstance(chart, dict) or chart.get("status") != "ok":
            raise AssertionError(f"gap chart not ok: {chart}")
        points = chart["series"][0]["points"]
        if len(points) != 3:
            raise AssertionError(f"unexpected gap points: {points}")
        gap_point = points[1]
        meta = _artifact_meta(ma, chart["artifact"]["asset_id"], sem.chat_id)

        # Independent pixel check on the product-rendered PNG: with 3 x
        # groups at 960x600, series x centers are ~228 and ~782.  Between the
        # two non-missing markers there must be no series-colored line pixels
        # if the gap is preserved.
        gap_pixels = count_series_pixels_in_region(
            meta["bytes"], x0=248, x1=762, y0=70, y1=510)
        control_spec, reason = charts.normalize_spec({
            "chart_type": "line", "title": "Control", "unit": "%",
            "series": [{"label": "Indicator", "points": [
                {"x": "2021", "y": 10}, {"x": "2022", "y": 12},
                {"x": "2023", "y": 15}]}]})
        if control_spec is None:
            raise AssertionError(f"control spec rejected: {reason}")
        control_png = charts.render_png(control_spec)
        control_pixels = count_series_pixels_in_region(
            control_png, x0=248, x1=762, y0=70, y1=510)

        checks = {
            "gap_point_missing_flag": gap_point.get("missing") is True,
            "gap_point_y_none": gap_point.get("y") is None,
            "gap_preserved_as_point": points[1]["x"] == "2022",
            "other_points_values": (
                points[0]["y"] == 10.0 and points[2]["y"] == 15.0),
            "gap_region_has_no_line_pixels": gap_pixels == 0,
            "control_region_has_line_pixels": control_pixels > 0,
            "no_media_sent": len(sem.stack.session.media_sent) == 0,
            "no_search": not search.calls and not extractor.calls,
        }
        failed = _failed_bool_checks(checks)
        return {
            "status": "PASS" if not failed else "FAIL",
            "failed_checks": failed,
            "user_turns": [
                "Бот, построй линейный график по годам: 2021 — 10, "
                "2022 — данных нет, 2023 — 15."],
            "tool_sequence": [r["tool"] for r in trace],
            "tool_trace": _tool_trace(trace),
            "search_calls": list(search.calls),
            "extractor_calls": [[u, c] for u, c in extractor.calls],
            "render_chart_arguments": chart_row["arguments"],
            "render_chart_result": chart,
            "artifact": {
                "asset_id": meta["asset_id"],
                "sha256": meta["sha256"],
                "length": meta["length"],
            },
            "gap_pixel_check": {
                "gap_region_x": [248, 762],
                "gap_region_series_pixels": gap_pixels,
                "control_continuous_series_pixels": control_pixels,
            },
            "checks": checks,
        }
    finally:
        await sem.close()


async def _run_scenario_d(llm: FileBridgeLLM, tmp_path: Path
                          ) -> dict[str, Any]:
    from tests.support import virtual_semantic as vs
    from tests.test_moderation_production_fix import BUYER
    from services import media_artifacts as ma

    search = _ScenarioSearch("unused search")
    extractor = _ScenarioExtractor("unused extract")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=74,
        enable_tool_router=True, tool_search=search)
    try:
        sem.direct.tool_router.deps.extractor = extractor
        tracer = _TraceRouter(sem.direct.tool_router)
        tracer.install()
        trace = tracer.trace
        await sem.send_text(
            BUYER,
            "Бот, построй столбчатый график по моим данным: "
            "A — 3, B — 7, C — 5.",
            message_id=7401)
        chart_rows = _parse_tool_results(trace, "render_chart")
        if not chart_rows:
            raise AssertionError(f"user-data turn did not render: {trace}")
        chart_row = chart_rows[-1]
        chart = chart_row["json"]
        if not isinstance(chart, dict) or chart.get("status") != "ok":
            raise AssertionError(f"user-data chart not ok: {chart}")
        meta = _artifact_meta(ma, chart["artifact"]["asset_id"], sem.chat_id)
        points = chart["series"][0]["points"]
        tools = [r["tool"] for r in trace]
        checks = {
            "chart_type_bar": chart.get("chart_type") == "bar",
            "points_values": [p["y"] for p in points] == [3.0, 7.0, 5.0],
            "no_execute_web_search": "execute_web_search" not in tools,
            "no_fetch_article": "fetch_article" not in tools,
            "no_search_or_extractor_calls": (
                not search.calls and not extractor.calls),
            "no_generate_image": "generate_image" not in tools,
            "artifact_is_png": meta["bytes"].startswith(b"\x89PNG\r\n\x1a\n"),
        }
        failed = _failed_bool_checks(checks)
        return {
            "status": "PASS" if not failed else "FAIL",
            "failed_checks": failed,
            "user_turns": [
                "Бот, построй столбчатый график по моим данным: "
                "A — 3, B — 7, C — 5."],
            "tool_sequence": tools,
            "tool_trace": _tool_trace(trace),
            "search_calls": list(search.calls),
            "extractor_calls": [[u, c] for u, c in extractor.calls],
            "render_chart_arguments": chart_row["arguments"],
            "render_chart_result": chart,
            "artifact": {
                "asset_id": meta["asset_id"],
                "sha256": meta["sha256"],
                "length": meta["length"],
            },
            "checks": checks,
        }
    finally:
        await sem.close()


_RUNNERS = {
    "scenario-a-research": _run_scenario_a,
    "scenario-b-unit-conflict": _run_scenario_b,
    "scenario-c-gap": _run_scenario_c,
    "scenario-d-user-data": _run_scenario_d,
}


async def run_scenario(name: str, *, responses_dir: Path, work_dir: Path,
                       allow_pending: bool = False,
                       transcript_dir: Path | None = None
                       ) -> dict[str, Any]:
    if name not in _RUNNERS:
        raise ValueError(f"unknown scenario {name}")
    work_dir.mkdir(parents=True, exist_ok=True)
    scenario_dir = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=work_dir))
    os.environ["IMAGE_ARTIFACT_DIR"] = str(scenario_dir / "artifacts")
    os.environ["ADMINBOT_SKIP_DOTENV"] = "1"
    responses_path = Path(responses_dir) / f"{name}.responses.jsonl"
    pending_path = Path(work_dir) / f"pending-{name}.json"
    transcript_path = ((Path(transcript_dir) / f"{name}.transcript.json")
                       if transcript_dir is not None
                       else Path(work_dir) / f"{name}.transcript.json")
    llm = FileBridgeLLM(
        scenario=name, responses_path=responses_path,
        pending_path=pending_path, transcript_path=transcript_path,
        allow_pending=allow_pending)
    from services import hot_config
    previous_cache = hot_config.get_config_cache()
    hot_config.set_config_cache(_SimulatedConfigCache({
        "keys.tavily_api_key": "simulated-test-key-not-real",
    }))
    try:
        summary = await _RUNNERS[name](llm, scenario_dir)
    finally:
        hot_config.set_config_cache(previous_cache)
    llm.assert_fully_consumed()
    summary["llm_calls"] = llm.index
    summary["responses_file"] = responses_path.name
    summary["transcript_file"] = transcript_path.name
    return summary


def append_answer(scenario: str, responses_dir: Path, work_dir: Path,
                  answer_file: Path) -> None:
    pending_path = Path(work_dir) / f"pending-{scenario}.json"
    if not pending_path.exists():
        raise SystemExit(f"no pending request at {pending_path}")
    pending = json.loads(pending_path.read_text(encoding="utf-8"))
    request = pending["request"]
    answer = Path(answer_file).read_text(encoding="utf-8")
    responses_path = Path(responses_dir) / f"{scenario}.responses.jsonl"
    responses_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "index": int(request["index"]),
        "scenario": scenario,
        "step": request.get("step"),
        "module": request.get("module"),
        "response": answer,
    }
    with responses_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    pending_path.unlink(missing_ok=True)


def _git_output(*args: str) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(Path(__file__).resolve().parents[2]), *args],
            capture_output=True, text=True, timeout=10)
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:
        return ""


def _summary_meta() -> dict[str, Any]:
    try:
        from config import settings as _settings
        version = str(getattr(_settings, "APP_VERSION", "") or "")
    except Exception:
        version = ""
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "product_version": version,
        "git_head": _git_output("rev-parse", "HEAD"),
        "git_branch": _git_output("branch", "--show-current"),
        "model": {
            "provider": "DeepSeek V4.1 Flash",
            "model": "deepseek-flash",
            "method": ("agent-in-the-loop: responses in responses/*.jsonl "
                       "were authored by the available agent model from the "
                       "real product prompts, then replayed deterministically"),
        },
        "simulated_external_environment": [
            "web search provider response (_ScenarioSearch)",
            "article extractor response (_ScenarioExtractor)",
            "configured search key presence (keys.tavily_api_key)",
            "virtual Telegram session/chat transport (virtual_semantic)",
        ],
        "real_product_components": [
            "DirectChatService/Dispatcher/L1 plan normalization",
            "ToolRouter/capabilities/evidence policy/search axis",
            "render_chart and chart_renderer PNG rendering",
            "media artifact store and send_media delivery mechanics",
        ],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Run C1-C2 natural scenarios with agent-in-the-loop "
                    "recorded model responses.")
    parser.add_argument("--scenario", action="append", choices=SCENARIOS,
                        help="scenario(s) to run (default: all)")
    parser.add_argument("--responses-dir", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--transcript-dir", type=Path, default=None)
    parser.add_argument("--append-answer", type=Path, default=None,
                        help="append raw response file for current pending "
                             "request before running")
    parser.add_argument("--replay", action="store_true",
                        help="require complete recorded responses")
    parser.add_argument("--out-summary", type=Path, default=None)
    args = parser.parse_args(argv)
    names = tuple(args.scenario) if args.scenario else SCENARIOS
    if args.append_answer is not None:
        if len(names) != 1:
            raise SystemExit("--append-answer requires exactly one --scenario")
        append_answer(names[0], args.responses_dir, args.work_dir,
                      args.append_answer)
    results = {}
    any_failed = False
    for name in names:
        try:
            summary = asyncio.run(run_scenario(
                name, responses_dir=args.responses_dir,
                work_dir=args.work_dir, allow_pending=not args.replay,
                transcript_dir=args.transcript_dir))
        except BridgeMissingResponse as exc:
            print(f"BRIDGE_ERROR {exc}", flush=True)
            return 43
        results[name] = summary
        if summary["status"] != "PASS":
            any_failed = True
        print(f"COMPLETE {name} status={summary['status']} "
              f"llm_calls={summary['llm_calls']}", flush=True)
    if args.out_summary is not None:
        args.out_summary.parent.mkdir(parents=True, exist_ok=True)
        args.out_summary.write_text(
            json.dumps({"meta": _summary_meta(), "scenarios": results},
                       ensure_ascii=False, indent=2),
            encoding="utf-8")
    return 2 if any_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
