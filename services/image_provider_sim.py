"""IMG-SIM-01 — isolated simulator of the EXTERNAL image provider.

Boundary (owner directive
`plans/owner_inputs/2026-12-05-image-provider-test-simulation.md`, project
rule in `AGENTS.md` §5.1):

* Only the provider network call/response is simulated: the generation POST,
  the GET generation endpoint, the provider CDN download and the provider
  discovery metadata.  Product semantics (routing, tool choice, prompt
  assembly, response parsing, artifacts, delivery, budgets) run unchanged.
* The simulator is activated ONLY by trusted server configuration
  (``IMAGE_PROVIDER_SIMULATION_ENABLED``) plus a trusted test context set by
  a harness (``activate``).  No user text, callback or public API can activate
  it; there is no handler for that here.
* The simulator is chat-scoped.  Only the canonical test chat (and chats met
  by a trusted ``SimulationContext``) are test operations.  Every other chat
  keeps the real provider even while the server flag is ON, so a shared
  production process cannot block ordinary users during a test run.
* If simulation is enabled and the context for a *test* operation is missing
  or belongs to another chat, the provider call fails closed with
  ``SimulationContextLost`` — it never falls through to the paid API.  The
  same holds for retries, background tasks and the image fallback contour.
  Ordinary chats are not test operations and are never blocked.
* Scenario selection comes from the trusted context, never from the prompt.
* Synthetic pixels are marked ``TEST/SIMULATED`` (visible border + PNG tEXt).

The module is intentionally dependency-free (stdlib PNG encoder; optional
ffmpeg for JPEG when the environment already ships it).
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import contextvars
import hashlib
import json
import logging
import os
import pathlib
import shutil
import struct
import subprocess
import time
import uuid
import zlib
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx

from config.settings import settings

logger = logging.getLogger(__name__)

# ── closed sets ────────────────────────────────────────────────────────────
OPERATION_GENERATE = "generate"
OPERATION_EDIT = "edit"
OPERATIONS = (OPERATION_GENERATE, OPERATION_EDIT)

SCENARIO_SUCCESS = "success"
SCENARIO_SUCCESS_JPEG = "success_jpeg"
SCENARIO_402 = "error_402"
SCENARIO_429 = "error_429"
SCENARIO_500 = "error_500"
SCENARIO_503 = "error_503"
SCENARIO_TEMP_UNAVAILABLE = "temporary_unavailable"
SCENARIO_NETWORK = "network_break"
SCENARIO_TIMEOUT = "timeout"
SCENARIO_INDETERMINATE = "indeterminate"
SCENARIO_BAD_JSON = "bad_json"
SCENARIO_NO_IMAGE = "no_image"
SCENARIO_BAD_B64 = "bad_b64"
SCENARIO_CORRUPTED = "corrupted_file"
SCENARIO_UNSUPPORTED_FORMAT = "unsupported_format"
SCENARIO_REFS_UNSUPPORTED = "references_unsupported"
SCENARIO_EMPTY = "empty"

SCENARIOS = frozenset({
    SCENARIO_SUCCESS, SCENARIO_SUCCESS_JPEG, SCENARIO_402, SCENARIO_429,
    SCENARIO_500, SCENARIO_503, SCENARIO_TEMP_UNAVAILABLE, SCENARIO_NETWORK,
    SCENARIO_TIMEOUT, SCENARIO_INDETERMINATE, SCENARIO_BAD_JSON,
    SCENARIO_NO_IMAGE, SCENARIO_BAD_B64, SCENARIO_CORRUPTED,
    SCENARIO_UNSUPPORTED_FORMAT, SCENARIO_REFS_UNSUPPORTED, SCENARIO_EMPTY,
})

#: Error scenarios that must produce a concrete failure (no image).
ERROR_SCENARIOS = frozenset({
    SCENARIO_402, SCENARIO_429, SCENARIO_500, SCENARIO_503,
    SCENARIO_TEMP_UNAVAILABLE, SCENARIO_NETWORK, SCENARIO_TIMEOUT,
    SCENARIO_INDETERMINATE, SCENARIO_BAD_JSON, SCENARIO_NO_IMAGE,
    SCENARIO_BAD_B64, SCENARIO_CORRUPTED, SCENARIO_UNSUPPORTED_FORMAT,
    SCENARIO_REFS_UNSUPPORTED, SCENARIO_EMPTY,
})

MARKER = "TEST/SIMULATED"
SIM_BASE = "https://sim.invalid/image-provider"
STATE_ENV = "IMAGE_PROVIDER_SIMULATION_STATE"
FLAG_NAME = "IMAGE_PROVIDER_SIMULATION_ENABLED"
#: Image formats the simulator can actually emit.
FORMAT_PNG = "png"
FORMAT_JPEG = "jpeg"
FORMATS = (FORMAT_PNG, FORMAT_JPEG)
#: Response envelopes the OpenAI-compatible provider supports.
FORM_B64 = "b64"
FORM_URL = "url"
FORMS = (FORM_B64, FORM_URL)


class SimulationContextLost(RuntimeError):
    """Simulation enabled but the trusted context is gone — fail closed."""

    def __init__(self, operation: str) -> None:
        super().__init__(f"image provider simulation context lost: {operation}")
        self.operation = str(operation or "")


class SimulatedProviderError(RuntimeError):
    """Typed provider failure raised by the simulator for a scenario."""

    def __init__(self, reason: str) -> None:
        super().__init__(str(reason or "error"))
        self.reason = str(reason or "error")


def is_context_lost(exc: BaseException) -> bool:
    return isinstance(exc, SimulationContextLost)


# ── context ────────────────────────────────────────────────────────────────
@dataclass
class SimulationContext:
    """Trusted test context for ONE provider operation.

    ``scenario`` is the closed machine id; ``attempts`` optionally overrides it
    per provider attempt (e.g. ``["error_429", "success"]``).  Runtime fields
    (``attempt_count``/``issued``) are never serialised.
    """

    operation: str = OPERATION_GENERATE
    scenario: str = SCENARIO_SUCCESS
    attempts: list[str] = field(default_factory=list)
    delay_seconds: float = 0.0
    width: int = 512
    height: int = 512
    image_format: str = FORMAT_PNG
    response_form: str = FORM_B64
    download_scenario: str = ""
    run_id: str = ""
    chat_id: int | None = None
    model: str = ""
    max_input_images: int = 8
    metadata: dict[str, Any] = field(default_factory=dict)
    # runtime only
    attempt_count: int = 0
    issued: dict[str, bytes] = field(default_factory=dict, repr=False)
    call_seq: int = 0

    def __post_init__(self) -> None:
        self.operation = (self.operation
                          if self.operation in OPERATIONS
                          else OPERATION_GENERATE)
        if self.scenario not in SCENARIOS:
            self.scenario = SCENARIO_SUCCESS
        self.attempts = [s for s in (self.attempts or [])
                         if s in SCENARIOS]
        self.image_format = (self.image_format
                             if self.image_format in FORMATS else FORMAT_PNG)
        self.response_form = (self.response_form
                              if self.response_form in FORMS else FORM_B64)
        self.width = max(1, int(self.width or 1))
        self.height = max(1, int(self.height or 1))
        self.delay_seconds = max(0.0, float(self.delay_seconds or 0.0))
        self.max_input_images = max(0, int(self.max_input_images or 0))

    def next_scenario(self) -> str:
        idx = self.attempt_count
        self.attempt_count += 1
        if self.attempts:
            return self.attempts[min(idx, len(self.attempts) - 1)]
        return self.scenario

    def as_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "scenario": self.scenario,
            "attempts": list(self.attempts),
            "delay_seconds": self.delay_seconds,
            "width": self.width,
            "height": self.height,
            "image_format": self.image_format,
            "response_form": self.response_form,
            "download_scenario": self.download_scenario,
            "run_id": self.run_id,
            "chat_id": self.chat_id,
            "model": self.model,
            "max_input_images": self.max_input_images,
            "metadata": dict(self.metadata or {}),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SimulationContext":
        data = data if isinstance(data, dict) else {}
        known = {f for f in cls.__dataclass_fields__ if f not in (
            "attempt_count", "issued", "call_seq")}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class SimulatedCall:
    """One recorded provider call (test observability, R17-safe for logs)."""

    operation: str
    provider_call_id: str
    scenario: str
    prompt: str
    prompt_sha256: str
    model: str
    params: dict[str, Any]
    reference_sha256: list[str]
    reference_order: list[int]
    attempt: int
    response_form: str
    width: int
    height: int
    image_format: str
    metadata: dict[str, Any]
    created_at: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "provider_call_id": self.provider_call_id,
            "scenario": self.scenario,
            "prompt_sha256": self.prompt_sha256,
            "model": self.model,
            "params": dict(self.params),
            "reference_sha256": list(self.reference_sha256),
            "reference_order": list(self.reference_order),
            "attempt": self.attempt,
            "response_form": self.response_form,
            "width": self.width,
            "height": self.height,
            "image_format": self.image_format,
            "metadata": dict(self.metadata),
            "created_at": self.created_at,
        }


_ACTIVE: contextvars.ContextVar[dict[str, SimulationContext] | None] = (
    contextvars.ContextVar("image_provider_sim_context", default=None))
#: Actual chat_id of the current provider operation (set at the operation
#: entry; contextvars propagate to background/child tasks).
_CURRENT_CHAT_ID: contextvars.ContextVar[int | None] = contextvars.ContextVar(
    "image_provider_sim_chat_id", default=None)
_DURABLE_CACHE: dict[str, Any] = {"mtime": None, "contexts": None}
_CALLS: list[SimulatedCall] = []


@contextlib.contextmanager
def operation_chat(chat_id):
    """Bind the actual chat_id of the provider operation (trusted call site).

    The simulator context is chat-scoped (B2): a context activated for the
    canonical test chat must never serve a different chat."""
    try:
        value = int(chat_id) if chat_id is not None else None
    except (TypeError, ValueError):
        value = None
    token = _CURRENT_CHAT_ID.set(value)
    try:
        yield value
    finally:
        _CURRENT_CHAT_ID.reset(token)


def current_chat_id() -> int | None:
    return _CURRENT_CHAT_ID.get()


def _chat_matches(ctx: SimulationContext, chat_id) -> bool:
    """Strict chat scoping: unscoped context or unscoped call is a mismatch."""
    if ctx.chat_id is None or chat_id is None:
        return False
    try:
        return int(ctx.chat_id) == int(chat_id)
    except (TypeError, ValueError):
        return False


def _resolve_chat(chat_id) -> int | None:
    """Resolve the ACTUAL chat of an operation (explicit or contextvar)."""
    if chat_id is None:
        chat_id = current_chat_id()
    try:
        return int(chat_id) if chat_id is not None else None
    except (TypeError, ValueError):
        return None


def test_chat_ids(mapping=None) -> frozenset[int]:
    """Chats a trusted test run may occupy.

    The canonical «Тестовая» chat is always test-scoped, and every chat met by
    an active/durable trusted ``SimulationContext`` is added for the duration
    of the run.  This set is the ONLY reason a lost context can fail closed; a
    chat outside it is an ordinary user chat and must reach the real provider.
    """
    ids: set[int] = set()
    try:
        from config.test_environment import TEST_CHAT_ID
        ids.add(int(TEST_CHAT_ID))
    except Exception:      # pragma: no cover - registry must not break calls
        pass
    for ctx in (mapping or {}).values():
        if ctx.chat_id is None:
            continue
        try:
            ids.add(int(ctx.chat_id))
        except (TypeError, ValueError):
            continue
    return frozenset(ids)


def scope_state(operation: str, chat_id=None) -> str:
    """Classify a provider operation: ``off|simulate|lost|real``.

    * ``off``      — server flag is OFF; the production route is untouched.
    * ``simulate`` — a chat-matched trusted context selects the simulator.
    * ``lost``     — a TEST operation lost its context (or the call has no
      chat identity).  Fail closed: never a paid fallback.
    * ``real``     — a concrete ordinary user chat; always the real provider,
      even while the global simulation flag is ON.

    ``lost`` is limited to the canonical test chat and trusted context chats
    (``test_chat_ids``) plus unscoped calls.  A scoped test context for chat A
    must never block chat B: chat B is ``real``.
    """
    if not simulation_enabled():
        return "off"
    mapping = _ACTIVE.get()
    if mapping is None:
        mapping = _load_durable()
    mapping = mapping or {}
    ctx = mapping.get(str(operation or ""))
    chat = _resolve_chat(chat_id)
    if ctx is not None and _chat_matches(ctx, chat):
        return "simulate"
    # No chat-matched context for this operation.
    if chat is None:
        return "lost"       # ambiguous/scoped-less internal call: fail closed
    if chat in test_chat_ids(mapping):
        return "lost"       # test chat, operation context gone: fail closed
    return "real"           # ordinary user chat: real provider


def simulated_operation(operation: str, chat_id=None) -> bool:
    """True only when this exact operation is served by the simulator.

    Cache guards use this precise predicate: a simulated SUCCESS must not be
    cached, while a real ordinary-chat result must still be cached.
    """
    return scope_state(operation, chat_id=chat_id) == "simulate"


def test_operation(operation: str, chat_id=None) -> bool:
    """True for any TEST operation: actively simulated or fail-closed lost.

    Finance/estimator guards use this broader predicate: neither a synthetic
    success nor a fail-closed test attempt may touch production counters.
    """
    return scope_state(operation, chat_id=chat_id) in ("simulate", "lost")


def simulation_enabled() -> bool:
    """Server-side switch; default OFF so the production route is unchanged."""
    try:
        return bool(getattr(settings, FLAG_NAME, False))
    except Exception:      # pragma: no cover - config must not break calls
        return False


def _state_path() -> pathlib.Path | None:
    raw = str(getattr(settings, "IMAGE_PROVIDER_SIMULATION_STATE", "")
              or os.getenv(STATE_ENV, "") or "").strip()
    if not raw:
        return None
    try:
        return pathlib.Path(raw)
    except Exception:      # pragma: no cover - defensive
        return None


def _write_state(contexts: dict[str, SimulationContext]) -> None:
    path = _state_path()
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "saved_at": time.time(),
                   "contexts": {op: ctx.as_dict()
                                for op, ctx in contexts.items()}}
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(path)
        _DURABLE_CACHE["mtime"] = path.stat().st_mtime
        _DURABLE_CACHE["contexts"] = contexts
    except OSError:      # pragma: no cover - durability is best effort
        logger.warning("[image_sim] durable state write failed")


def _load_durable() -> dict[str, SimulationContext] | None:
    path = _state_path()
    if path is None:
        return None
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    if _DURABLE_CACHE["mtime"] == mtime and _DURABLE_CACHE["contexts"]:
        return _DURABLE_CACHE["contexts"]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        contexts = {
            op: SimulationContext.from_dict(data)
            for op, data in (raw.get("contexts") or {}).items()
            if op in OPERATIONS and isinstance(data, dict)}
    except (OSError, ValueError):
        return None
    _DURABLE_CACHE["mtime"] = mtime
    _DURABLE_CACHE["contexts"] = contexts or None
    return contexts or None


def activate(contexts, *, durable: bool = True):
    """Set the trusted test context (harness/tests only).

    ``contexts`` is one ``SimulationContext`` or an iterable of them.  Returns
    the contextvar token for ``deactivate``.  Does not check the server flag:
    the flag is checked at interception time, so a misconfigured environment
    still cannot reach the paid API (it fails closed).
    """
    if isinstance(contexts, SimulationContext):
        items = [contexts]
    else:
        items = list(contexts or [])
    mapping = {ctx.operation: ctx for ctx in items
               if isinstance(ctx, SimulationContext)}
    token = _ACTIVE.set(mapping)
    if durable:
        _write_state(mapping)
    return token


def deactivate(token=None) -> None:
    """Drop the trusted context (and its durable marker)."""
    try:
        if token is not None:
            _ACTIVE.reset(token)
        else:
            _ACTIVE.set(None)
    except (ValueError, LookupError):      # pragma: no cover - defensive
        _ACTIVE.set(None)
    path = _state_path()
    if path is not None:
        try:
            path.unlink()
        except OSError:
            pass
    _DURABLE_CACHE["mtime"] = None
    _DURABLE_CACHE["contexts"] = None


def current(operation: str) -> SimulationContext | None:
    mapping = _ACTIVE.get()
    if mapping is None:
        mapping = _load_durable()
    return (mapping or {}).get(str(operation or ""))


def context_valid(operation: str, chat_id=None) -> bool:
    """True — simulation is ON and a chat-matched context exists.

    Used by cache/ discovery guards (B4): results produced without a valid
    context are fail-closed and must not be cached globally.  A concrete
    ordinary chat is simply ``False`` (real provider), never ``lost``."""
    return scope_state(operation, chat_id=chat_id) == "simulate"


def intercept(operation: str, chat_id=None):
    """Return a session for an active simulation, else ``None``.

    ``chat_id`` is the ACTUAL chat of the provider operation (explicit or from
    ``operation_chat``).  A chat-matched trusted context selects the
    simulator.  A **test** operation with a missing/foreign context is
    fail-closed (``SimulationContextLost``) — never a paid API call.  A
    concrete ordinary chat returns ``None`` so it reaches the real provider,
    even while the global flag is ON.
    """
    state = scope_state(operation, chat_id=chat_id)
    if state == "simulate":
        return SimulatorSession(current(operation))
    if state == "lost":
        raise SimulationContextLost(operation)
    return None


def calls() -> list[SimulatedCall]:
    return list(_CALLS)


def reset() -> None:
    _CALLS.clear()
    for ctx in (_ACTIVE.get() or {}).values():
        ctx.attempt_count = 0
        ctx.issued.clear()
        ctx.call_seq = 0


# ── synthetic pixels ───────────────────────────────────────────────────────
def _color_from(text: str) -> tuple[int, int, int]:
    digest = hashlib.sha256(str(text or "").encode("utf-8")).digest()
    return (64 + digest[0] % 160, 64 + digest[1] % 160, 64 + digest[2] % 160)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def png_bytes(width: int, height: int, *, color: tuple[int, int, int],
              border: tuple[int, int, int] | None = None,
              bands: list[tuple[int, int, int]] | None = None,
              label: str = MARKER) -> bytes:
    """Encode a valid 8-bit RGB PNG with a visible marker border/bands."""
    width = max(1, int(width))
    height = max(1, int(height))
    border_w = max(2, min(width, height) // 32)
    rows = bytearray()
    band_count = len(bands or [])
    for y in range(height):
        rows.append(0)                      # filter: none
        edge_y = y < border_w or y >= height - border_w
        for x in range(width):
            if edge_y or x < border_w or x >= width - border_w:
                px = border or (255, 0, 0)
            elif band_count:
                band = min(band_count - 1, (y - border_w) * band_count
                           // max(1, height - 2 * border_w))
                px = bands[band]
            else:
                px = color
            rows.extend(px)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    text = (b"Software\x00Adminbot Image Provider Simulator (" +
            str(label).encode("utf-8", "replace") + b")")
    return (b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"tEXt", text)
            + _png_chunk(b"IDAT", zlib.compress(bytes(rows), 6))
            + _png_chunk(b"IEND", b""))


def _ffmpeg_path() -> str | None:
    try:
        return shutil.which("ffmpeg")
    except Exception:      # pragma: no cover - defensive
        return None


def jpeg_bytes(width: int, height: int, **kwargs) -> bytes | None:
    """Encode JPEG through the environment's existing ffmpeg, if present.

    Pillow is not a runtime dependency of Adminbot; production already uses
    ffmpeg for video.  When no codec is available the caller falls back to PNG
    (honest capability, not a silent wrong format).
    """
    exe = _ffmpeg_path()
    if not exe:
        return None
    source = png_bytes(width, height, **kwargs)
    try:
        proc = subprocess.run(
            [exe, "-y", "-loglevel", "error", "-f", "image2pipe",
             "-vcodec", "png", "-i", "pipe:0", "-frames:v", "1",
             "-q:v", "3", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"],
            input=source, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    return proc.stdout


def synthetic_image(width: int, height: int, *, image_format: str = FORMAT_PNG,
                    color: tuple[int, int, int] | None = None,
                    border: tuple[int, int, int] | None = None,
                    bands: list[tuple[int, int, int]] | None = None,
                    label: str = MARKER) -> bytes:
    """Valid PNG/JPEG bytes of the requested size (JPEG falls back to PNG)."""
    color = color or (120, 160, 200)
    if image_format == FORMAT_JPEG:
        out = jpeg_bytes(width, height, color=color, border=border,
                         bands=bands, label=label)
        if out:
            return out
    return png_bytes(width, height, color=color, border=border,
                     bands=bands, label=label)


def _image_size(data: bytes) -> tuple[int, int] | None:
    """Width/height from PNG/JPEG/GIF headers (no decode, no dependency)."""
    blob = bytes(data or b"")
    try:
        if blob.startswith(b"\x89PNG\r\n\x1a\n") and len(blob) >= 24:
            width, height = struct.unpack(">II", blob[16:24])
            return int(width), int(height)
        if blob.startswith(b"\xff\xd8"):
            i = 2
            while i + 9 < len(blob):
                if blob[i] != 0xFF:
                    i += 1
                    continue
                marker = blob[i + 1]
                i += 2
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    continue
                if i + 2 > len(blob):
                    break
                seg_len = struct.unpack(">H", blob[i:i + 2])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                              0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    height, width = struct.unpack(">HH", blob[i + 3:i + 7])
                    return int(width), int(height)
                i += max(2, seg_len)
        if blob[:6] in (b"GIF87a", b"GIF89a") and len(blob) >= 10:
            width, height = struct.unpack("<HH", blob[6:10])
            return int(width), int(height)
    except (struct.error, IndexError):
        return None
    return None


def _decode_data_url(value) -> bytes | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    try:
        return base64.b64decode(text, validate=False) or None
    except Exception:
        return None


def _reference_hashes(payload: dict) -> list[str]:
    values: list = []
    for key in ("imageDataUrl", "imageDataUrls", "input_references",
                "image", "images"):
        raw = payload.get(key)
        if isinstance(raw, str):
            values.append(raw)
        elif isinstance(raw, list):
            values.extend(raw)
    hashes: list[str] = []
    for value in values:
        data = _decode_data_url(value)
        if data:
            hashes.append(hashlib.sha256(data).hexdigest())
    return hashes


# ── response helpers ───────────────────────────────────────────────────────
def _json_response(url: str, status: int, payload: dict,
                   headers: dict | None = None) -> httpx.Response:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    hdrs = {"content-type": "application/json"}
    hdrs.update(headers or {})
    return httpx.Response(status, content=body, headers=hdrs,
                          request=httpx.Request("POST", url))


def _bytes_response(url: str, status: int, body: bytes,
                    headers: dict | None = None,
                    method: str = "GET") -> httpx.Response:
    hdrs = {"content-type": "image/png"}
    hdrs.update(headers or {})
    return httpx.Response(status, content=bytes(body or b""), headers=hdrs,
                          request=httpx.Request(method, url))


def _raise_for_scenario(scenario: str) -> None:
    if scenario == SCENARIO_NETWORK:
        raise httpx.ConnectError("simulated provider network break")
    if scenario == SCENARIO_TIMEOUT:
        raise httpx.ReadTimeout("simulated provider timeout")
    if scenario == SCENARIO_INDETERMINATE:
        raise httpx.RemoteProtocolError(
            "simulated provider connection closed before response")


def _generation_payload(ctx: SimulationContext, prompt: str, model: str,
                        scenario: str, image: bytes,
                        image_format: str | None = None) -> tuple[int, dict, dict]:
    """(status, JSON body, headers) for a generation/edit provider response."""
    call_id = f"sim_{uuid.uuid4().hex}"
    out_size = _image_size(image) if image else None
    out_w, out_h = out_size or (ctx.width, ctx.height)
    fmt = image_format or ctx.image_format
    metadata = {
        "provider": "simulator",
        "simulated": True,
        "marker": MARKER,
        "operation": ctx.operation,
        "scenario": scenario,
        "provider_call_id": call_id,
        "model": model,
        "width": out_w,
        "height": out_h,
        "image_format": fmt,
        "response_form": ctx.response_form,
        "prompt_sha256": hashlib.sha256(
            str(prompt or "").encode("utf-8")).hexdigest(),
        "references": list(ctx.metadata.get("references") or []),
        "params": dict(ctx.metadata.get("params") or {}),
    }
    if scenario == SCENARIO_BAD_JSON:
        return (200, {}, {"content-type": "text/html"})
    if scenario == SCENARIO_NO_IMAGE:
        return (200, {"created": int(time.time()), "id": call_id,
                      "data": [{}], "metadata": metadata}, {})
    if scenario == SCENARIO_BAD_B64:
        return (200, {"created": int(time.time()), "id": call_id,
                      "data": [{"b64_json": "A"}],
                      "metadata": metadata}, {})
    if scenario == SCENARIO_EMPTY:
        url = f"{SIM_BASE}/{call_id}.empty"
        ctx.issued[url] = b""
        return (200, {"created": int(time.time()), "id": call_id,
                      "data": [{"url": url}], "metadata": metadata}, {})
    if scenario == SCENARIO_REFS_UNSUPPORTED:
        return (400, {"error": {
            "message": "reference images are not supported by this model",
            "type": "invalid_request_error", "code": "references_unsupported"}},
            {})
    if scenario in (SCENARIO_402, SCENARIO_429, SCENARIO_500,
                    SCENARIO_503, SCENARIO_TEMP_UNAVAILABLE):
        status = {SCENARIO_402: 402, SCENARIO_429: 429, SCENARIO_500: 500,
                  SCENARIO_503: 503, SCENARIO_TEMP_UNAVAILABLE: 503}[scenario]
        return (status, {"error": {"message": f"simulated {scenario}",
                                   "type": "simulated"}},
                {"retry-after": "0"} if scenario in (
                    SCENARIO_429, SCENARIO_503,
                    SCENARIO_TEMP_UNAVAILABLE) else {})
    if scenario == SCENARIO_CORRUPTED:
        corrupt = b"TEST/SIMULATED corrupted image payload"
        image = corrupt
    if scenario == SCENARIO_UNSUPPORTED_FORMAT:
        image = b"II*\x00TEST/SIMULATED unsupported tiff payload"
    if ctx.response_form == FORM_URL:
        url = f"{SIM_BASE}/{call_id}.{fmt}"
        ctx.issued[url] = image
        return (200, {"created": int(time.time()), "id": call_id,
                      "data": [{"url": url}], "metadata": metadata}, {})
    return (200, {"created": int(time.time()), "id": call_id,
                  "data": [{"b64_json": base64.b64encode(image).decode()}],
                  "metadata": metadata}, {})


def _record_call(ctx: SimulationContext, *, prompt: str, model: str,
                 scenario: str, params: dict, reference_hashes: list[str],
                 attempt: int, width: int | None = None,
                 height: int | None = None,
                 image_format: str | None = None) -> SimulatedCall:
    ctx.call_seq += 1
    call = SimulatedCall(
        operation=ctx.operation,
        provider_call_id=f"sim_{uuid.uuid4().hex}",
        scenario=scenario,
        prompt=str(prompt or ""),
        prompt_sha256=hashlib.sha256(
            str(prompt or "").encode("utf-8")).hexdigest(),
        model=str(model or ""),
        params=dict(params or {}),
        reference_sha256=list(reference_hashes),
        reference_order=list(range(1, len(reference_hashes) + 1)),
        attempt=int(attempt),
        response_form=ctx.response_form,
        width=int(width or ctx.width),
        height=int(height or ctx.height),
        image_format=str(image_format or ctx.image_format),
        metadata=dict(ctx.metadata or {}),
        created_at=time.time())
    _CALLS.append(call)
    _emit_call_event(call, run_id=ctx.run_id, chat_id=ctx.chat_id)
    return call


def _emit_call_event(call: SimulatedCall, *, run_id: str,
                     chat_id: int | None) -> None:
    """Reuse the existing agentic observability (R17-safe fields only)."""
    if not run_id:
        return
    try:
        from services.agentic_events import emit_agentic_event
        emit_agentic_event(
            "IMAGE_PROVIDER_SIMULATED", run_id=str(run_id), chat_id=chat_id,
            operation=call.operation, scenario=call.scenario,
            provider_call_id=call.provider_call_id,
            prompt_sha256=call.prompt_sha256, model=call.model,
            references=len(call.reference_sha256),
            response_form=call.response_form, width=call.width,
            height=call.height, image_format=call.image_format,
            source="simulated")
    except Exception:      # pragma: no cover - observability is fail-open
        pass


# ── session ────────────────────────────────────────────────────────────────
class SimulatorSession:
    """One interception; shares mutable state through its context."""

    def __init__(self, ctx: SimulationContext) -> None:
        self.ctx = ctx

    async def _delay(self) -> None:
        if self.ctx.delay_seconds > 0:
            await asyncio.sleep(self.ctx.delay_seconds)

    # -- generation --------------------------------------------------------
    async def http_request(self, method: str, url: str, *,
                           json_body: dict | None = None,
                           headers: dict | None = None) -> httpx.Response:
        await self._delay()
        method = str(method or "GET").upper()
        if method == "POST":
            return self._generation_post(url, json_body or {})
        issued = self.ctx.issued.get(str(url))
        if issued is not None:
            return _bytes_response(url, 200, self._download_payload(url))
        if "/image/" in str(url):
            return self._generation_get(url)
        # Unknown GET: the simulated provider has nothing at this address.
        return _json_response(url, 404, {"error": {"message": "simulated 404"}})

    def _generation_post(self, url: str, body: dict) -> httpx.Response:
        prompt = str(body.get("prompt") or "")
        model = str(body.get("model") or self.ctx.model or "")
        scenario = self.ctx.next_scenario()
        fmt = (FORMAT_JPEG if scenario == SCENARIO_SUCCESS_JPEG
               else self.ctx.image_format)
        _record_call(self.ctx, prompt=prompt, model=model, scenario=scenario,
                     params={"n": body.get("n", 1),
                             "size": [self.ctx.width, self.ctx.height],
                             "format": fmt},
                     reference_hashes=[], attempt=self.ctx.attempt_count,
                     image_format=fmt)
        _raise_for_scenario(scenario)
        if scenario in ERROR_SCENARIOS and scenario not in (
                SCENARIO_CORRUPTED, SCENARIO_UNSUPPORTED_FORMAT):
            status, payload, hdrs = _generation_payload(
                self.ctx, prompt, model, scenario, b"", image_format=fmt)
            if scenario == SCENARIO_BAD_JSON:
                return httpx.Response(
                    200, content=b"<html>not json</html>",
                    headers={"content-type": "text/html"},
                    request=httpx.Request("POST", url))
            return _json_response(url, status, payload, hdrs)
        image = self._image(prompt, [], image_format=fmt)
        status, payload, hdrs = _generation_payload(
            self.ctx, prompt, model, scenario, image, image_format=fmt)
        return _json_response(url, status, payload, hdrs)

    def _generation_get(self, url: str) -> httpx.Response:
        parts = urlsplit(str(url))
        path = unquote(parts.path)
        prompt = path.split("/image/", 1)[1] if "/image/" in path else ""
        scenario = self.ctx.next_scenario()
        fmt = (FORMAT_JPEG if scenario == SCENARIO_SUCCESS_JPEG
               else self.ctx.image_format)
        _record_call(self.ctx, prompt=prompt, model=self.ctx.model,
                     scenario=scenario,
                     params={"query": parts.query,
                             "size": [self.ctx.width, self.ctx.height],
                             "format": fmt},
                     reference_hashes=[], attempt=self.ctx.attempt_count,
                     image_format=fmt)
        _raise_for_scenario(scenario)
        if scenario in (SCENARIO_402, SCENARIO_429, SCENARIO_500,
                        SCENARIO_503, SCENARIO_TEMP_UNAVAILABLE):
            status, payload, hdrs = _generation_payload(
                self.ctx, prompt, self.ctx.model, scenario, b"",
                image_format=fmt)
            return _json_response(url, status, payload, hdrs)
        if scenario == SCENARIO_EMPTY:
            return _bytes_response(url, 200, b"")
        if scenario == SCENARIO_CORRUPTED:
            return _bytes_response(url, 200,
                                   b"TEST/SIMULATED corrupted image payload")
        if scenario == SCENARIO_UNSUPPORTED_FORMAT:
            return _bytes_response(
                url, 200, b"II*\x00TEST/SIMULATED unsupported tiff payload")
        return _bytes_response(url, 200, self._image(prompt, [],
                                                     image_format=fmt))

    # -- edit --------------------------------------------------------------
    async def edit_request(self, url: str, payload: dict) -> httpx.Response:
        await self._delay()
        payload = payload if isinstance(payload, dict) else {}
        prompt = str(payload.get("prompt") or "")
        model = str(payload.get("model") or self.ctx.model or "")
        refs = _reference_hashes(payload)
        scenario = self.ctx.next_scenario()
        self.ctx.metadata["references"] = refs
        image = b""
        if (scenario not in ERROR_SCENARIOS
                or scenario in (SCENARIO_CORRUPTED,
                                SCENARIO_UNSUPPORTED_FORMAT)):
            image = self._edit_image(prompt, refs, payload)
        size = _image_size(image) if image else None
        _record_call(self.ctx, prompt=prompt, model=model, scenario=scenario,
                     params={"n": payload.get("n", 1),
                             "references": len(refs),
                             "size": list(size or
                                          [self.ctx.width, self.ctx.height]),
                             "format": self.ctx.image_format},
                     reference_hashes=refs, attempt=self.ctx.attempt_count,
                     width=size[0] if size else None,
                     height=size[1] if size else None)
        _raise_for_scenario(scenario)
        if scenario in ERROR_SCENARIOS and scenario not in (
                SCENARIO_CORRUPTED, SCENARIO_UNSUPPORTED_FORMAT):
            if scenario == SCENARIO_BAD_JSON:
                return httpx.Response(
                    200, content=b"<html>not json</html>",
                    headers={"content-type": "text/html"},
                    request=httpx.Request("POST", url))
            status, body, hdrs = _generation_payload(
                self.ctx, prompt, model, scenario, b"")
            return _json_response(url, status, body, hdrs)
        status, body, hdrs = _generation_payload(
            self.ctx, prompt, model, scenario, image)
        return _json_response(url, status, body, hdrs)

    # -- download ----------------------------------------------------------
    def _download_payload(self, url: str) -> bytes:
        scenario = self.ctx.download_scenario or SCENARIO_SUCCESS
        if scenario == SCENARIO_NETWORK:
            raise httpx.ConnectError(
                "simulated provider download network break")
        if scenario == SCENARIO_TIMEOUT:
            raise httpx.ReadTimeout("simulated provider download timeout")
        if scenario == SCENARIO_EMPTY:
            return b""
        if scenario == SCENARIO_CORRUPTED:
            return b"TEST/SIMULATED corrupted image payload"
        if scenario == SCENARIO_UNSUPPORTED_FORMAT:
            return b"II*\x00TEST/SIMULATED unsupported tiff payload"
        issued = self.ctx.issued.get(str(url))
        if issued is not None:
            return issued
        # A download URL that is not in the issued map still has to be served
        # deterministically (e.g. after a restart): derive from the URL.
        return self._image(str(url), [])

    async def download(self, url: str) -> bytes:
        await self._delay()
        return self._download_payload(url)

    # -- pixels ------------------------------------------------------------
    def _image(self, prompt: str, refs: list[str],
               image_format: str | None = None) -> bytes:
        color = _color_from(prompt)
        border = _color_from("border:" + prompt)
        bands = [_color_from("ref:" + h) for h in refs] or None
        return synthetic_image(
            self.ctx.width, self.ctx.height,
            image_format=image_format or self.ctx.image_format,
            color=color, border=border, bands=bands)

    def _edit_image(self, prompt: str, refs: list[str],
                    payload: dict) -> bytes:
        # Output dimensions follow the first input image when readable, so a
        # real source photo is demonstrably used (not a fixed canvas).
        base_data = None
        for key in ("imageDataUrl", "input_references", "imageDataUrls"):
            raw = payload.get(key)
            if isinstance(raw, str):
                base_data = _decode_data_url(raw)
            elif isinstance(raw, list) and raw:
                base_data = _decode_data_url(raw[0])
            if base_data:
                break
        size = _image_size(base_data) if base_data else None
        width, height = size or (self.ctx.width, self.ctx.height)
        # A coloured frame + one band per reference proves every input reached
        # the provider, and the label marks the pixels as synthetic.
        color = _color_from(prompt)
        border = _color_from("edit-border:" + prompt)
        bands = [_color_from("ref:" + h) for h in refs] or None
        return synthetic_image(
            width, height, image_format=self.ctx.image_format, color=color,
            border=border, bands=bands)


# ── provider discovery (external metadata) ─────────────────────────────────
def discovery_capabilities(provider: str, model: str, chat_id=None):
    """Simulated capability metadata for the active edit context (or None).

    With simulation ON and a TEST operation but no valid, chat-matched edit
    context this is a hard fail-closed: discovery must not create a real
    network client.  An ordinary user chat returns ``None`` and uses real
    provider discovery.
    """
    state = scope_state(OPERATION_EDIT, chat_id=chat_id)
    if state in ("off", "real"):
        return None
    if state == "lost":
        raise SimulationContextLost(OPERATION_EDIT)
    ctx = current(OPERATION_EDIT)
    try:
        from services import image_capabilities as cap
        entry = {
            "id": str(model or ""),
            "architecture": {"input_modalities": ["text", "image"]},
            "capabilities": {"image_generation": True,
                             "image_to_image": True, "inpainting": True},
            "supported_parameters": {
                "max_input_images": int(ctx.max_input_images or 8),
                "resolutions": ["512x512", "768x432", "1024x1024"]},
        }
        endpoints = {
            "id": str(model or ""),
            "endpoints": [{
                "path": "/images/edits",
                "method": "POST",
                "supported_parameters": {
                    "max_input_images": int(ctx.max_input_images or 8)},
                "input_reference_constraints": {
                    "max_items": int(ctx.max_input_images or 8)},
            }],
        }
        return cap.parse_discovery(entry, endpoints)
    except Exception:      # pragma: no cover - fail-open to real discovery
        return None


def discovery_endpoints(model: str, chat_id=None) -> dict | None:
    """Simulated endpoint metadata for the active edit context (or None).

    Same scope rule as ``discovery_capabilities``: simulated only for a
    chat-matched test operation; ordinary chats use real discovery.
    """
    state = scope_state(OPERATION_EDIT, chat_id=chat_id)
    if state in ("off", "real"):
        return None
    if state == "lost":
        raise SimulationContextLost(OPERATION_EDIT)
    ctx = current(OPERATION_EDIT)
    return {
        "id": str(model or ""),
        "endpoints": [{
            "path": "/images/edits",
            "method": "POST",
            "supported_parameters": {
                "max_input_images": int(ctx.max_input_images or 8)},
            "input_reference_constraints": {
                "max_items": int(ctx.max_input_images or 8)},
        }],
    }


__all__ = [
    "OPERATION_GENERATE", "OPERATION_EDIT", "OPERATIONS", "SCENARIOS",
    "ERROR_SCENARIOS", "MARKER", "FORMAT_PNG", "FORMAT_JPEG", "FORM_B64",
    "FORM_URL", "SimulationContext", "SimulatedCall", "SimulationContextLost",
    "SimulatedProviderError", "is_context_lost", "simulation_enabled",
    "activate", "deactivate", "current", "intercept", "calls", "reset",
    "operation_chat", "current_chat_id", "context_valid", "scope_state",
    "simulated_operation", "test_operation", "test_chat_ids",
    "png_bytes", "jpeg_bytes", "synthetic_image", "discovery_capabilities",
    "discovery_endpoints",
]
