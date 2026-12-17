"""Local CLI for the Telegram E2E runner.

Any agent uses this CLI.  It never contains Telegram logic: the runner owns the
durable browser profile, the canonical-chat/identity guard, serialization and
the scenario lock.  The CLI only builds a validated request, stages uploads,
and prints the structured response.

Examples::

    python -m tools.telegram_e2e.gateway_cli status
    python -m tools.telegram_e2e.gateway_cli auth-status
    python -m tools.telegram_e2e.gateway_cli send --text "hello"
    python -m tools.telegram_e2e.gateway_cli send --photo shot.png --caption "ui"
    python -m tools.telegram_e2e.gateway_cli reply --message-id 123 --text "ok"
    python -m tools.telegram_e2e.gateway_cli click --message-id 456 --text "OK"
    python -m tools.telegram_e2e.gateway_cli vote --message-id 789 --option 0
    python -m tools.telegram_e2e.gateway_cli retract --message-id 789
    python -m tools.telegram_e2e.gateway_cli wait --query "готово" --seconds 120
    python -m tools.telegram_e2e.gateway_cli cleanup --last 5  # refuses product messages
    python -m tools.telegram_e2e.gateway_cli lock acquire --ttl 180
    python -m tools.telegram_e2e.gateway_cli scenario --file scenario.json
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from tools.telegram_e2e.endpoint import parse_tcp_endpoint
from tools.telegram_e2e.errors import (
    GatewayUnavailable,
    ProtocolError,
    TransportRetired,
)
from tools.telegram_e2e.gateway_client import (
    GatewayClient,
    transport_error_response,
)
from tools.telegram_e2e.protocol import (
    ARTIFACTS_CLEANUP,
    AUTH_STATUS,
    BAD_REQUEST,
    CLEANUP,
    CLICK,
    DELIVERY,
    DIAGNOSE,
    EMBEDDED_TAB_UNAVAILABLE,
    INTERNAL_ERROR,
    LOCK_ACQUIRE,
    LOCK_RELEASE,
    LOCK_STATUS,
    MESSAGES,
    MEMBER_STATE,
    NETWORK_UNAVAILABLE,
    NOT_AUTHORIZED,
    PING,
    RATE_LIMITED,
    REPLY,
    RETRACT,
    SAFETY_ERROR,
    SCENARIO,
    SCREENSHOT,
    SEND,
    SESSION_REVOKED,
    STATUS,
    TIMEOUT,
    TRANSPORT_RETIRED,
    UI_AUTOMATION_ERROR,
    UPLOAD,
    VOTE,
    WAIT,
    Response,
    parse_request,
)

EXIT_CODES = {
    BAD_REQUEST: 2,
    SAFETY_ERROR: 2,
    TRANSPORT_RETIRED: 2,
    NOT_AUTHORIZED: 3,
    SESSION_REVOKED: 4,
    NETWORK_UNAVAILABLE: 5,
    "busy": 6,
    UI_AUTOMATION_ERROR: 7,
    EMBEDDED_TAB_UNAVAILABLE: 7,
    "adminbot_error": 8,
    TIMEOUT: 9,
    RATE_LIMITED: 9,
    INTERNAL_ERROR: 1,
}

_MEDIA_KINDS = ("photo", "video", "document", "voice")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.telegram_e2e.gateway_cli",
        description="Structured client for the Telegram E2E gateway",
    )
    parser.add_argument(
        "--mode", choices=("local", "ssh"), default=None,
        help="local browser runner (default) or retired SSH gateway",
    )
    parser.add_argument("--owner", default=None, help="human/agent label for logs and locks")
    parser.add_argument("--scenario-token", default=None)
    parser.add_argument(
        "--request-id", default=None,
        help=(
            "stable logical request id; reuse it when retrying the same "
            "mutating operation so the runner replays the recorded response "
            "instead of repeating the side effect"
        ),
    )
    parser.add_argument(
        "--wait-lock", type=float, default=0.0,
        help="bounded seconds to wait for the scenario lock",
    )
    parser.add_argument(
        "--timeout", type=float, default=None,
        help="transport/request timeout; auto-sized for wait/scenario",
    )
    parser.add_argument(
        "--tcp", default=None,
        help=(
            "explicit runner loopback host:port; overrides the endpoint the "
            "runner publishes (default: discover it automatically)"
        ),
    )
    parser.add_argument("--dry-run", action="store_true")

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("auth-status")
    sub.add_parser("diagnose")

    send = sub.add_parser("send")
    send_payload = send.add_mutually_exclusive_group(required=True)
    send_payload.add_argument("--text")
    send_payload.add_argument("--photo")
    send_payload.add_argument("--video")
    send_payload.add_argument("--document")
    send_payload.add_argument("--voice")
    send_payload.add_argument("--album", nargs="+")
    send.add_argument("--caption")
    send.add_argument("--reply-to", type=int)

    reply = sub.add_parser("reply")
    reply.add_argument("--message-id", type=int, required=True)
    reply_payload = reply.add_mutually_exclusive_group(required=True)
    reply_payload.add_argument("--text")
    reply_payload.add_argument("--photo")
    reply_payload.add_argument("--video")
    reply_payload.add_argument("--document")
    reply_payload.add_argument("--voice")
    reply.add_argument("--caption")

    click = sub.add_parser("click")
    click.add_argument("--message-id", type=int, required=True)
    click.add_argument("--index", type=int, default=0)
    click.add_argument("--text", default=None)

    vote = sub.add_parser("vote")
    vote.add_argument("--message-id", type=int, required=True)
    vote.add_argument("--option", type=int, action="append", default=[])

    retract = sub.add_parser("retract")
    retract.add_argument("--message-id", type=int, required=True)

    messages = sub.add_parser("messages")
    messages.add_argument("--limit", type=int, default=20)
    messages.add_argument("--ids", type=int, nargs="+")
    messages.add_argument("--search")

    wait = sub.add_parser("wait")
    wait.add_argument("--query")
    wait.add_argument("--seconds", type=float, default=30.0)
    wait.add_argument("--limit", type=int, default=50)
    wait.add_argument("--since-id", type=int)
    wait.add_argument("--from-self", action="store_true", default=None)

    delivery = sub.add_parser("delivery")
    delivery.add_argument("--message-id", type=int)
    delivery.add_argument("--correlation-id")
    delivery.add_argument("--limit", type=int, default=20)

    member = sub.add_parser("member")
    member.add_argument("--user-id", type=int, required=True)

    screenshot = sub.add_parser("screenshot")
    screenshot.add_argument("--label", default="manual")

    upload = sub.add_parser("upload")
    upload.add_argument("--file", required=True)

    scenario = sub.add_parser("scenario")
    scenario_group = scenario.add_mutually_exclusive_group(required=True)
    scenario_group.add_argument("--file")
    scenario_group.add_argument("--json")

    cleanup = sub.add_parser(
        "cleanup",
        help=(
            "refuse product-message deletion; --full-wipe is only for a "
            "separate owner instruction"
        ),
    )
    cleanup_group = cleanup.add_mutually_exclusive_group(required=True)
    cleanup_group.add_argument("--message-id", type=int, nargs="+")
    cleanup_group.add_argument("--last", type=int)
    cleanup.add_argument(
        "--full-wipe",
        action="store_true",
        help=(
            "delete own product messages; requires a separate explicit owner "
            "instruction, never runs after a successful test by default"
        ),
    )

    lock = sub.add_parser("lock")
    lock_sub = lock.add_subparsers(dest="lock_command", required=True)
    lock_sub.add_parser("status")
    acquire = lock_sub.add_parser("acquire")
    acquire.add_argument("--ttl", type=int, default=120)
    release = lock_sub.add_parser("release")
    release.add_argument("--token", required=True)

    artifacts = sub.add_parser("artifacts-cleanup")
    artifacts.add_argument("--older-than-hours", type=int, default=72)

    return parser


def _require_file(value: str) -> str:
    path = Path(value).expanduser()
    if not path.is_file():
        raise ProtocolError(f"file does not exist: {path.name}")
    return str(path)


def _load_spec(args: argparse.Namespace) -> dict[str, Any]:
    raw = args.file if getattr(args, "file", None) else getattr(args, "json", None)
    if args.file:
        try:
            # Windows editors commonly add a UTF-8 BOM; accept it.
            raw = Path(args.file).read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise ProtocolError("scenario file is not readable") from exc
    try:
        spec = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ProtocolError("scenario JSON is invalid") from exc
    if not isinstance(spec, dict):
        raise ProtocolError("scenario spec must be a JSON object")
    return spec


def _media_kind(args: argparse.Namespace) -> str | None:
    for kind in _MEDIA_KINDS:
        if getattr(args, kind, None):
            return kind
    if getattr(args, "album", None):
        return "album"
    return None


def build_operation(args: argparse.Namespace) -> tuple[str, dict[str, Any]]:
    """Translate CLI arguments into one protocol operation (no network)."""
    command = args.command
    if command in {"status", "ping", "auth-status", "diagnose"}:
        return {
            "status": STATUS,
            "ping": PING,
            "auth-status": AUTH_STATUS,
            "diagnose": DIAGNOSE,
        }[command], {}
    if command in {"send", "reply"}:
        kind = _media_kind(args)
        payload: dict[str, Any] = {}
        if args.text is not None:
            payload = {"kind": "text", "text": args.text}
        elif kind == "album":
            payload = {
                "kind": "album",
                "paths": [_require_file(path) for path in args.album],
                "caption": args.caption,
            }
        elif kind:
            payload = {
                "kind": kind,
                "path": _require_file(getattr(args, kind)),
                "caption": args.caption,
            }
        else:
            raise ProtocolError("no payload selected")
        if command == "reply":
            payload["message_id"] = args.message_id
            return REPLY, payload
        if getattr(args, "reply_to", None) is not None:
            payload["reply_to"] = args.reply_to
        return SEND, payload
    if command == "click":
        payload = {
            "message_id": args.message_id,
            "button_index": args.index,
        }
        if args.text is not None:
            payload["button_text"] = args.text
        return CLICK, payload
    if command == "vote":
        if not args.option:
            raise ProtocolError("vote needs at least one --option")
        return VOTE, {
            "message_id": args.message_id,
            "options": args.option,
        }
    if command == "retract":
        return RETRACT, {"message_id": args.message_id}
    if command == "messages":
        payload: dict[str, Any] = {"limit": args.limit}
        if args.ids:
            payload["ids"] = args.ids
        if args.search:
            payload["search"] = args.search
        return MESSAGES, payload
    if command == "wait":
        payload = {
            "timeout": args.seconds,
            "limit": args.limit,
        }
        if args.query:
            payload["query"] = args.query
        if args.since_id is not None:
            payload["since_id"] = args.since_id
        if args.from_self is not None:
            payload["from_self"] = args.from_self
        return WAIT, payload
    if command == "delivery":
        payload = {"limit": args.limit}
        if args.message_id is not None:
            payload["message_id"] = args.message_id
        if args.correlation_id:
            payload["correlation_id"] = args.correlation_id
        return DELIVERY, payload
    if command == "member":
        return MEMBER_STATE, {"user_id": args.user_id}
    if command == "screenshot":
        return SCREENSHOT, {"label": args.label}
    if command == "upload":
        return UPLOAD, {"path": _require_file(args.file)}
    if command == "scenario":
        return SCENARIO, {"spec": _load_spec(args)}
    if command == "cleanup":
        payload = {"full_wipe": bool(args.full_wipe)}
        if args.message_id:
            payload["ids"] = args.message_id
        else:
            payload["last"] = args.last
        return CLEANUP, payload
    if command == "lock":
        if args.lock_command == "status":
            return LOCK_STATUS, {}
        if args.lock_command == "acquire":
            payload = {"ttl": args.ttl}
            if args.owner:
                payload["owner"] = args.owner
            return LOCK_ACQUIRE, payload
        return LOCK_RELEASE, {"token": args.token}
    if command == "artifacts-cleanup":
        return ARTIFACTS_CLEANUP, {
            "older_than_hours": args.older_than_hours
        }
    raise ProtocolError(f"unknown command {command!r}")


def _redact(text: str) -> str:
    secrets: list[str] = []
    for name in (
        "TELEGRAM_API_HASH",
        "TELEGRAM_API_ID",
        "ADMINBOT_TELEGRAM_SESSION",
        "TELEGRAM_E2E_BROWSER_PROFILE",
        "TELEGRAM_E2E_CDP",
        "ADMINBOT_E2E_SSH_PASSWORD",
        "DEPLOY_SSH_PASSWORD",
        "ADMINBOT_E2E_SSH_KEY",
    ):
        value = os.getenv(name)
        if value:
            secrets.append(str(value))
    try:
        from tools.telegram_e2e.browser import resolve_browser_profile_dir

        profile = resolve_browser_profile_dir()
        secrets.append(str(profile))
    except Exception:
        pass
    for secret in sorted({item for item in secrets if item}, key=len, reverse=True):
        text = text.replace(secret, "<redacted>")
    return text


def _print_response(response: Response) -> None:
    print(
        _redact(
            json.dumps(
                response.as_dict(), ensure_ascii=False, indent=2
            )
        )
    )


def _exit_code(response: Response) -> int:
    if response.ok:
        result = response.result
        if isinstance(result, dict) and result.get("ok") is False:
            return 1
        return 0
    code = (response.error or {}).get("code", INTERNAL_ERROR)
    return EXIT_CODES.get(str(code), 1)


def _effective_timeout(
    args: argparse.Namespace, op: str, payload: dict[str, Any]
) -> float:
    if args.timeout is not None:
        return max(1.0, float(args.timeout))
    if op == WAIT:
        return max(60.0, float(payload.get("timeout", 30)) + 30.0)
    if op == SCENARIO:
        spec = payload.get("spec") or {}
        total = 0.0
        for step in spec.get("steps", []):
            if not isinstance(step, dict):
                continue
            if step.get("action") != "wait_for_message":
                continue
            step_args = step.get("args") or {}
            try:
                total += float(step_args.get("timeout", 0) or 0)
            except (TypeError, ValueError):
                continue
        return min(900.0, max(60.0, total + 60.0))
    return 60.0


def _stage_payload(
    client: GatewayClient, op: str, payload: dict[str, Any]
) -> dict[str, Any]:
    if op == UPLOAD:
        payload["path"] = client.stage_upload(payload["path"])
        return payload
    if op not in {SEND, REPLY}:
        return payload
    kind = payload.get("kind")
    if kind == "album":
        payload["paths"] = [
            client.stage_upload(path) for path in payload["paths"]
        ]
    elif kind in _MEDIA_KINDS:
        payload["path"] = client.stage_upload(payload["path"])
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        op, payload = build_operation(args)
        if args.dry_run:
            request = parse_request(
                {
                    "protocol": 1,
                    "op": op,
                    "args": payload,
                    "request_id": args.request_id,
                    "owner": args.owner,
                    "scenario_token": args.scenario_token,
                    "wait_seconds": args.wait_lock,
                }
            )
            print(
                _redact(
                    json.dumps(
                        {"dry_run": True, "request": request.as_dict()},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            )
            return 0
        effective_timeout = _effective_timeout(args, op, payload)
        client_kwargs: dict[str, Any] = {
            "mode": args.mode,
            "timeout": effective_timeout,
            "owner": args.owner,
        }
        if getattr(args, "tcp", None):
            try:
                tcp_host, tcp_port = parse_tcp_endpoint(args.tcp)
            except ValueError as exc:
                raise ProtocolError(str(exc)) from exc
            client_kwargs["tcp_host"] = tcp_host
            client_kwargs["tcp_port"] = tcp_port
        client = GatewayClient(**client_kwargs)
        try:
            payload = _stage_payload(client, op, payload)
            response = client.request(
                op,
                payload,
                owner=args.owner,
                scenario_token=args.scenario_token,
                wait_seconds=args.wait_lock,
                timeout=effective_timeout,
                request_id=args.request_id,
            )
        finally:
            client.close()
        _print_response(response)
        return _exit_code(response)
    except (ProtocolError, GatewayUnavailable, TransportRetired) as exc:
        response = transport_error_response(exc)
        _print_response(response)
        return _exit_code(response)
    except Exception as exc:
        response = transport_error_response(
            GatewayUnavailable(
                f"local gateway client error ({type(exc).__name__})"
            )
        )
        _print_response(response)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
