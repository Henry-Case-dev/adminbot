"""Structured JSON protocol for the permanent Telegram E2E gateway.

The gateway is the single owner of the Telethon session and the durable
browser profile.  Callers (the local CLI, an optional MCP adapter, tests) send
one JSON object per request and receive one JSON object per response.  There is
no Python-code channel: ``op`` must be one of :data:`OPS` and ``args`` is
validated per operation.

Every request that can mutate the canonical test chat is validated again by
the gateway's canonical-chat guard before it reaches Telethon.  Requests never
carry the API hash, the session path, cookies or storage values.

The module is dependency-free so the CLI can validate a request with
``--dry-run`` on a machine that has neither Telethon nor Playwright.
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from tools.telegram_e2e.errors import ProtocolError

PROTOCOL_VERSION = 1
MAX_LINE_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARS = 4096
MAX_CAPTION_CHARS = 1024
MAX_SCENARIO_BYTES = 1024 * 1024
MAX_WAIT_LOCK_SECONDS = 30.0
MAX_OWNER_CHARS = 64
MAX_TOKEN_CHARS = 128

# Operations.  Anything not listed is rejected; this is the whole interface.
STATUS = "status"
PING = "ping"
AUTH_STATUS = "auth_status"
LOGIN = "login"
DIAGNOSE = "diagnose"
SEND = "send"
REPLY = "reply"
CLICK = "click"
VOTE = "vote"
RETRACT = "retract"
MESSAGES = "messages"
WAIT = "wait"
DELIVERY = "delivery"
MEMBER_STATE = "member_state"
SCREENSHOT = "screenshot"
NAVIGATE = "navigate"
SCENARIO = "scenario"
CLEANUP = "cleanup"
UPLOAD = "upload"
LOCK_ACQUIRE = "lock_acquire"
LOCK_RELEASE = "lock_release"
LOCK_STATUS = "lock_status"
ARTIFACTS_CLEANUP = "artifacts_cleanup"

OPS: frozenset[str] = frozenset({
    STATUS, PING, AUTH_STATUS, LOGIN, DIAGNOSE,
    SEND, REPLY, CLICK, VOTE, RETRACT, MESSAGES, WAIT, DELIVERY, MEMBER_STATE,
    SCREENSHOT, NAVIGATE, SCENARIO, CLEANUP, UPLOAD,
    LOCK_ACQUIRE, LOCK_RELEASE, LOCK_STATUS, ARTIFACTS_CLEANUP,
})

# Operations that change Telegram state.  They need the canonical-chat guard
# and the exclusive scenario gate.  ``scenario`` is a multi-step mutating flow.
MUTATING_OPS: frozenset[str] = frozenset({
    SEND, REPLY, CLICK, VOTE, RETRACT, SCENARIO, CLEANUP,
})

# Mutating operations whose automatic retry after a reconnect is unsafe unless
# the gateway verified the actual state.  ``send``/``reply`` are retried only
# with a duplicate check; click/vote/retract/scenario/cleanup are never retried.
RETRY_VERIFIED_OPS: frozenset[str] = frozenset({SEND, REPLY})

READ_ONLY_OPS: frozenset[str] = OPS - MUTATING_OPS - {
    LOCK_ACQUIRE, LOCK_RELEASE, ARTIFACTS_CLEANUP,
}

# Failure taxonomy.  The first six are the required project-level codes; the
# rest are precise extensions used by the gateway.
NETWORK_UNAVAILABLE = "network_unavailable"
NOT_AUTHORIZED = "not_authorized"
SESSION_REVOKED = "session_revoked"
EMBEDDED_TAB_UNAVAILABLE = "embedded_tab_unavailable"
UI_AUTOMATION_ERROR = "ui_automation_error"
ADMINBOT_ERROR = "adminbot_error"
BAD_REQUEST = "bad_request"
SAFETY_ERROR = "safety_error"
BUSY = "busy"
TIMEOUT = "timeout"
RATE_LIMITED = "rate_limited"
INTERNAL_ERROR = "internal_error"
TRANSPORT_RETIRED = "transport_retired"

ERROR_CODES: frozenset[str] = frozenset({
    NETWORK_UNAVAILABLE, NOT_AUTHORIZED, SESSION_REVOKED,
    EMBEDDED_TAB_UNAVAILABLE, UI_AUTOMATION_ERROR, ADMINBOT_ERROR,
    BAD_REQUEST, SAFETY_ERROR, BUSY, TIMEOUT, RATE_LIMITED, INTERNAL_ERROR,
    TRANSPORT_RETIRED,
})

# Operators that may be supplied as a normalized argument.  No operation
# accepts a chat target: the gateway always acts on ``TEST_CHAT_ID``.
_CHAT_TARGET_KEYS = frozenset({
    "chat_id", "chat", "peer", "target", "target_chat", "username",
    "invite_link", "phone",
})

_MEDIA_KINDS = frozenset({"text", "photo", "video", "document", "voice"})
_SEND_KINDS = _MEDIA_KINDS | {"album"}


@dataclass(frozen=True)
class Request:
    """A validated gateway request."""

    op: str
    args: dict[str, Any]
    request_id: str
    owner: str | None = None
    scenario_token: str | None = None
    wait_seconds: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "protocol": PROTOCOL_VERSION,
            "op": self.op,
            "args": self.args,
            "request_id": self.request_id,
            "owner": self.owner,
            "scenario_token": self.scenario_token,
            "wait_seconds": self.wait_seconds,
        }


@dataclass
class Response:
    """A gateway response; ``ok=False`` always carries ``error``."""

    ok: bool
    op: str | None
    request_id: str | None
    result: Any = None
    error: dict[str, Any] | None = None
    duration_ms: int = 0
    protocol: int = PROTOCOL_VERSION
    gateway_pid: int = field(default_factory=os.getpid)
    produced_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "ok": self.ok,
            "op": self.op,
            "request_id": self.request_id,
            "result": self.result,
            "error": self.error,
            "duration_ms": self.duration_ms,
            "gateway_pid": self.gateway_pid,
            "produced_at": self.produced_at,
        }

    def encode(self) -> bytes:
        return (
            json.dumps(
                self.as_dict(), ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
            + b"\n"
        )


def error_response(
    op: str | None,
    request_id: str | None,
    code: str,
    message: str,
    *,
    retryable: bool = False,
    details: dict[str, Any] | None = None,
    duration_ms: int = 0,
) -> Response:
    if code not in ERROR_CODES:
        code = INTERNAL_ERROR
    error: dict[str, Any] = {
        "code": code,
        "message": message,
        "retryable": bool(retryable),
    }
    if details:
        error["details"] = details
    return Response(
        ok=False,
        op=op,
        request_id=request_id,
        error=error,
        duration_ms=duration_ms,
    )


def _text(value: Any, name: str, *, maximum: int, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ProtocolError(f"{name} must be a string")
    if not allow_empty and not value:
        raise ProtocolError(f"{name} must not be empty")
    if "\x00" in value:
        raise ProtocolError(f"{name} must not contain NUL")
    if len(value) > maximum:
        raise ProtocolError(f"{name} is too long (max {maximum} characters)")
    return value


def _int(
    value: Any,
    name: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProtocolError(f"{name} must be an integer")
    if minimum is not None and value < minimum:
        raise ProtocolError(f"{name} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise ProtocolError(f"{name} must be <= {maximum}")
    return value


def _bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ProtocolError(f"{name} must be a boolean")
    return value


def _object(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ProtocolError(f"{name} must be an object")
    return value


def _reject_unknown(args: dict[str, Any], allowed: set[str] | frozenset[str]) -> None:
    for key in args:
        if key in _CHAT_TARGET_KEYS:
            raise ProtocolError(
                "the gateway never accepts a chat target; it acts only on the "
                "canonical test chat"
            )
        if key not in allowed:
            raise ProtocolError(f"unknown argument {key!r}")


def _validate_send(args: dict[str, Any], *, reply: bool) -> dict[str, Any]:
    allowed = {
        "kind", "text", "path", "paths", "caption",
        "parse_mode", "link_preview",
    }
    allowed.add("message_id" if reply else "reply_to")
    _reject_unknown(args, allowed)
    kind = args.get("kind")
    if kind not in _SEND_KINDS:
        raise ProtocolError(
            "kind must be one of: " + ", ".join(sorted(_SEND_KINDS))
        )
    if reply and kind == "album":
        raise ProtocolError("replies do not support albums")
    normalized: dict[str, Any] = {"kind": kind}
    caption = args.get("caption")
    if caption is not None:
        normalized["caption"] = _text(
            caption, "caption", maximum=MAX_CAPTION_CHARS, allow_empty=True
        )
    if kind == "text":
        normalized["text"] = _text(
            args.get("text"), "text", maximum=MAX_TEXT_CHARS
        )
    elif kind == "album":
        paths = args.get("paths")
        if not isinstance(paths, list) or not 2 <= len(paths) <= 10:
            raise ProtocolError("an album needs a paths list of 2..10 files")
        normalized["paths"] = [
            _text(path, "paths entry", maximum=1024) for path in paths
        ]
    else:
        normalized["path"] = _text(args.get("path"), "path", maximum=1024)
    parse_mode = args.get("parse_mode")
    if parse_mode is not None:
        if parse_mode not in {"HTML", "Markdown"}:
            raise ProtocolError("parse_mode must be HTML or Markdown")
        normalized["parse_mode"] = parse_mode
    link_preview = args.get("link_preview")
    if link_preview is not None:
        normalized["link_preview"] = _bool(link_preview, "link_preview")
    if reply:
        normalized["message_id"] = _int(
            args.get("message_id"), "message_id", minimum=1
        )
    else:
        reply_to = args.get("reply_to")
        if reply_to is not None:
            normalized["reply_to"] = _int(
                reply_to, "reply_to", minimum=1
            )
    return normalized


def _validate_messages(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"limit", "ids", "search"})
    normalized: dict[str, Any] = {}
    limit = args.get("limit", 20)
    normalized["limit"] = _int(limit, "limit", minimum=1, maximum=1000)
    ids = args.get("ids")
    if ids is not None:
        if isinstance(ids, int) and not isinstance(ids, bool):
            normalized["ids"] = _int(ids, "ids", minimum=1)
        elif isinstance(ids, list) and 1 <= len(ids) <= 100:
            normalized["ids"] = [
                _int(value, "ids entry", minimum=1) for value in ids
            ]
        else:
            raise ProtocolError("ids must be a positive integer or a 1..100 list")
    search = args.get("search")
    if search is not None:
        normalized["search"] = _text(search, "search", maximum=256)
    return normalized


def _validate_wait(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"query", "timeout", "limit", "since_id", "from_self"})
    raw_timeout = args.get("timeout", 30)
    if isinstance(raw_timeout, bool) or not isinstance(
        raw_timeout, (int, float)
    ):
        raise ProtocolError("timeout must be a number")
    if not 0 <= float(raw_timeout) <= 600:
        raise ProtocolError("timeout must be between 0 and 600")
    normalized: dict[str, Any] = {
        "timeout": float(raw_timeout),
        "limit": _int(args.get("limit", 50), "limit", minimum=1, maximum=100),
    }
    query = args.get("query")
    if query is not None:
        normalized["query"] = _text(query, "query", maximum=256)
    since_id = args.get("since_id")
    if since_id is not None:
        normalized["since_id"] = _int(since_id, "since_id", minimum=0)
    from_self = args.get("from_self")
    if from_self is not None:
        normalized["from_self"] = _bool(from_self, "from_self")
    return normalized


def _validate_delivery(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"message_id", "correlation_id", "limit"})
    normalized: dict[str, Any] = {
        "limit": _int(args.get("limit", 20), "limit", minimum=1, maximum=200)
    }
    message_id = args.get("message_id")
    if message_id is not None:
        normalized["message_id"] = _int(message_id, "message_id", minimum=1)
    correlation_id = args.get("correlation_id")
    if correlation_id is not None:
        normalized["correlation_id"] = _text(
            correlation_id, "correlation_id", maximum=128
        )
    return normalized


def _validate_scenario(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"spec"})
    spec = _object(args.get("spec"), "spec")
    encoded = json.dumps(spec, ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_SCENARIO_BYTES:
        raise ProtocolError("scenario spec is too large")
    steps = spec.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ProtocolError("scenario needs a non-empty steps list")
    return {"spec": spec}


def _validate_upload(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"path"})
    return {"path": _text(args.get("path"), "path", maximum=1024)}


def _validate_cleanup(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"ids", "last", "full_wipe"})
    has_ids = "ids" in args and args.get("ids") is not None
    has_last = "last" in args and args.get("last") is not None
    if has_ids == has_last:
        raise ProtocolError("cleanup needs exactly one of ids or last")
    full_wipe = args.get("full_wipe", False)
    if not isinstance(full_wipe, bool):
        raise ProtocolError("full_wipe must be a boolean")
    if has_ids:
        ids = args.get("ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
            raise ProtocolError("ids must be a list of 1..100 message ids")
        return {
            "ids": [_int(value, "ids entry", minimum=1) for value in ids],
            "full_wipe": full_wipe,
        }
    return {
        "last": _int(args.get("last"), "last", minimum=1, maximum=100),
        "full_wipe": full_wipe,
    }


def _validate_member(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"user_id"})
    return {"user_id": _int(args.get("user_id"), "user_id", minimum=1)}


def _validate_screenshot(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"label"})
    label = args.get("label", "manual")
    return {"label": _text(label, "label", maximum=64)}


def _validate_lock_acquire(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"owner", "ttl"})
    owner = args.get("owner")
    if owner is not None:
        owner = _text(owner, "owner", maximum=MAX_OWNER_CHARS)
    return {
        "owner": owner,
        "ttl": _int(args.get("ttl", 120), "ttl", minimum=1, maximum=900),
    }


def _validate_lock_release(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"token"})
    return {
        "token": _text(
            args.get("token"), "token", maximum=MAX_TOKEN_CHARS
        )
    }


def _validate_artifacts_cleanup(args: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(args, {"older_than_hours"})
    return {
        "older_than_hours": _int(
            args.get("older_than_hours", 72),
            "older_than_hours",
            minimum=1,
            maximum=720,
        )
    }


def validate_args(op: str, args: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and normalize ``args`` for one operation."""
    if op not in OPS:
        raise ProtocolError(
            "unknown op; allowed: " + ", ".join(sorted(OPS))
        )
    payload = {} if args is None else _object(args, "args")

    if op in {STATUS, PING, AUTH_STATUS, LOGIN, DIAGNOSE, NAVIGATE, LOCK_STATUS}:
        _reject_unknown(payload, set())
        return {}
    if op in {SEND, REPLY}:
        return _validate_send(payload, reply=(op == REPLY))
    if op == CLICK:
        _reject_unknown(payload, {"message_id", "button_index", "button_text"})
        normalized: dict[str, Any] = {
            "message_id": _int(
                payload.get("message_id"), "message_id", minimum=1
            ),
            "button_index": _int(
                payload.get("button_index", 0),
                "button_index",
                minimum=0,
                maximum=1000,
            ),
        }
        button_text = payload.get("button_text")
        if button_text is not None:
            normalized["button_text"] = _text(
                button_text, "button_text", maximum=256
            )
        return normalized
    if op == RETRACT:
        _reject_unknown(payload, {"message_id"})
        return {
            "message_id": _int(
                payload.get("message_id"), "message_id", minimum=1
            ),
        }
    if op == VOTE:
        _reject_unknown(payload, {"message_id", "options"})
        options = payload.get("options")
        if not isinstance(options, list) or not 1 <= len(options) <= 10:
            raise ProtocolError("options must be a list of 1..10 indexes")
        normalized_options = [
            _int(value, "options entry", minimum=0, maximum=100)
            for value in options
        ]
        if len(set(normalized_options)) != len(normalized_options):
            raise ProtocolError("poll option indexes must be unique")
        return {
            "message_id": _int(
                payload.get("message_id"), "message_id", minimum=1
            ),
            "options": normalized_options,
        }
    if op == MESSAGES:
        return _validate_messages(payload)
    if op == WAIT:
        return _validate_wait(payload)
    if op == DELIVERY:
        return _validate_delivery(payload)
    if op == MEMBER_STATE:
        return _validate_member(payload)
    if op == SCREENSHOT:
        return _validate_screenshot(payload)
    if op == SCENARIO:
        return _validate_scenario(payload)
    if op == CLEANUP:
        return _validate_cleanup(payload)
    if op == UPLOAD:
        return _validate_upload(payload)
    if op == LOCK_ACQUIRE:
        return _validate_lock_acquire(payload)
    if op == LOCK_RELEASE:
        return _validate_lock_release(payload)
    if op == ARTIFACTS_CLEANUP:
        return _validate_artifacts_cleanup(payload)
    raise ProtocolError(f"op {op!r} is not implemented")


def parse_request(payload: Any) -> Request:
    """Parse and validate one decoded request object."""
    if not isinstance(payload, dict):
        raise ProtocolError("request must be a JSON object")
    allowed = {
        "protocol", "op", "args", "request_id", "owner",
        "scenario_token", "wait_seconds",
    }
    unknown = set(payload) - allowed
    if unknown:
        raise ProtocolError(f"unknown request field {sorted(unknown)[0]!r}")

    protocol = payload.get("protocol", PROTOCOL_VERSION)
    if protocol != PROTOCOL_VERSION:
        raise ProtocolError(
            f"unsupported protocol version {protocol!r}; expected "
            f"{PROTOCOL_VERSION}"
        )

    op = payload.get("op")
    if not isinstance(op, str) or op not in OPS:
        raise ProtocolError(
            "op must be one of: " + ", ".join(sorted(OPS))
        )

    request_id = payload.get("request_id")
    if request_id is None:
        request_id = uuid.uuid4().hex
    else:
        request_id = _text(request_id, "request_id", maximum=128)

    owner = payload.get("owner")
    if owner is not None:
        owner = _text(owner, "owner", maximum=MAX_OWNER_CHARS)
    token = payload.get("scenario_token")
    if token is not None:
        token = _text(token, "scenario_token", maximum=MAX_TOKEN_CHARS)

    wait_seconds = payload.get("wait_seconds", 0)
    if isinstance(wait_seconds, bool) or not isinstance(
        wait_seconds, (int, float)
    ):
        raise ProtocolError("wait_seconds must be a number")
    wait_seconds = float(wait_seconds)
    if not 0 <= wait_seconds <= MAX_WAIT_LOCK_SECONDS:
        raise ProtocolError(
            f"wait_seconds must be between 0 and {MAX_WAIT_LOCK_SECONDS}"
        )

    args = validate_args(op, payload.get("args"))
    return Request(
        op=op,
        args=args,
        request_id=request_id,
        owner=owner,
        scenario_token=token,
        wait_seconds=wait_seconds,
    )


def decode_request_line(line: bytes | str) -> Request:
    """Decode one framed request line (without relying on a newline)."""
    if isinstance(line, str):
        raw = line.encode("utf-8")
    else:
        raw = bytes(line)
    if len(raw) > MAX_LINE_BYTES:
        raise ProtocolError("request line is too large")
    if raw.endswith(b"\n"):
        raw = raw[:-1]
    if raw.endswith(b"\r"):
        raw = raw[:-1]
    if not raw.strip():
        raise ProtocolError("empty request line")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError("request is not valid UTF-8 JSON") from exc
    return parse_request(payload)


def encode_request(request: Request) -> bytes:
    return (
        json.dumps(
            request.as_dict(), ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        + b"\n"
    )


def decode_response(line: bytes | str) -> Response:
    if isinstance(line, str):
        raw = line.encode("utf-8")
    else:
        raw = bytes(line)
    if len(raw) > MAX_LINE_BYTES:
        raise ProtocolError("response line is too large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError("response is not valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise ProtocolError("response must be a JSON object")
    if payload.get("protocol") != PROTOCOL_VERSION:
        raise ProtocolError("response protocol version mismatch")
    if not isinstance(payload.get("ok"), bool):
        raise ProtocolError("response is missing a boolean ok")
    return Response(
        ok=bool(payload["ok"]),
        op=payload.get("op"),
        request_id=payload.get("request_id"),
        result=payload.get("result"),
        error=payload.get("error"),
        duration_ms=int(payload.get("duration_ms") or 0),
        protocol=PROTOCOL_VERSION,
        gateway_pid=int(payload.get("gateway_pid") or 0),
        produced_at=str(payload.get("produced_at") or ""),
    )


__all__ = [
    "ADMINBOT_ERROR",
    "BAD_REQUEST",
    "BUSY",
    "EMBEDDED_TAB_UNAVAILABLE",
    "ERROR_CODES",
    "INTERNAL_ERROR",
    "MAX_LINE_BYTES",
    "MUTATING_OPS",
    "NETWORK_UNAVAILABLE",
    "NOT_AUTHORIZED",
    "OPS",
    "PROTOCOL_VERSION",
    "ProtocolError",
    "RATE_LIMITED",
    "READ_ONLY_OPS",
    "RETRY_VERIFIED_OPS",
    "Request",
    "Response",
    "SAFETY_ERROR",
    "SESSION_REVOKED",
    "TIMEOUT",
    "TRANSPORT_RETIRED",
    "UI_AUTOMATION_ERROR",
    "UPLOAD",
    "decode_request_line",
    "decode_response",
    "encode_request",
    "error_response",
    "parse_request",
    "validate_args",
]
