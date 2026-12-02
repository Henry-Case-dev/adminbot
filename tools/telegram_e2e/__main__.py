"""CLI for the permanent Telegram E2E harness.

Examples::

    python -m tools.telegram_e2e whoami
    python -m tools.telegram_e2e diagnose
    python -m tools.telegram_e2e send --text "hello"
    python -m tools.telegram_e2e send --album a.jpg b.jpg --caption "album"
    python -m tools.telegram_e2e reply --message-id 123 --text "reply"
    python -m tools.telegram_e2e wait --query "answer" --timeout 60
    python -m tools.telegram_e2e cleanup --last 5
    python -m tools.telegram_e2e scenario --file scenario.json
    python -m tools.telegram_e2e --dry-run send --text "validated only"

``--dry-run`` validates the canonical chat and payload without connecting or
sending.  The CLI never prints the API hash or the session path.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from tools.telegram_e2e import browser_auth
from tools.telegram_e2e.browser import (
    MODE_PERSISTENT,
    PROFILE_ENV,
    BrowserRunner,
    BrowserSession,
    check_browser_auth,
    open_browser_runner,
    profile_persistence,
    resolve_browser_profile_dir,
    resolve_browser_target,
)
from tools.telegram_e2e.client import (
    connect_client,
    parse_proxy,
    resolve_session_path,
    safe_disconnect,
)
from tools.telegram_e2e.diagnostics import (
    BROWSER_NOT_CHECKED,
    BROWSER_UNAVAILABLE,
    EMBEDDED_TAB_TOP_LEVEL_ONLY,
    FIX_CREDENTIALS,
    REAUTHORIZE_ACCOUNT,
    TELE_CREDENTIALS_MISSING,
    TELE_NOT_AUTHORIZED,
    TELE_READY,
    TELE_REVOKED,
    TELE_SESSION_MISSING,
    TELE_UNAVAILABLE,
    USE_BROWSER,
    USE_TELETHON,
    plan_diagnosis,
)
from tools.telegram_e2e.errors import (
    BrowserAuthError,
    BrowserUnavailable,
    CredentialsMissing,
    NotAuthorized,
    SafetyError,
    ScenarioError,
    SessionRevoked,
    TelegramE2EError,
    TelethonUnavailable,
)
from tools.telegram_e2e.runner import (
    TelegramRunner,
    run_scenario_spec,
)
from tools.telegram_e2e.safety import TEST_CHAT_ID, assert_test_chat
from tools.telegram_e2e.transport import (
    DEFAULT_PROBE_TIMEOUT,
    TRANSPORTS,
    normalize_transport,
    open_transport,
)

_MEDIA_ACTIONS = ("photo", "video", "document", "voice")
_BROWSER_EXIT_CODES = {
    "authenticated": 0,
    "login_required": 3,
    "server_revoked": 4,
    "unknown": 5,
    "security_notice": 7,
}
_DIAGNOSE_EXIT_CODES = {
    USE_TELETHON: 0,
    USE_BROWSER: 0,
    EMBEDDED_TAB_TOP_LEVEL_ONLY: 6,
    REAUTHORIZE_ACCOUNT: 4,
    FIX_CREDENTIALS: 2,
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.telegram_e2e",
        description="Telegram E2E runner for the canonical Adminbot test chat",
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="validate chat and payload without connecting")
    parser.add_argument("--chat-id", type=int, default=None,
                        help="must equal config.test_environment.TEST_CHAT_ID")
    parser.add_argument("--session", default=None,
                        help="Telethon session path (default outside repo)")
    parser.add_argument("--proxy", default=None,
                        help="optional MTProto proxy URL")
    parser.add_argument("--max-flood-retries", type=int, default=2)
    parser.add_argument("--max-flood-wait", type=float, default=60.0)
    parser.add_argument(
        "--transport", default="auto", choices=TRANSPORTS,
        help="telethon, browser, or auto (telethon preferred when usable)",
    )
    parser.add_argument(
        "--cdp", default=None,
        help="attach to a running browser over CDP (or TELEGRAM_E2E_CDP)",
    )
    parser.add_argument(
        "--browser-profile", default=None,
        help="dedicated persistent profile (or TELEGRAM_E2E_BROWSER_PROFILE)",
    )
    parser.add_argument(
        "--browser-headless", action="store_true", default=None,
        help="launch the dedicated profile headless (login must already exist)",
    )
    parser.add_argument(
        "--telethon-probe-timeout", type=float,
        default=DEFAULT_PROBE_TIMEOUT,
        help="bounded Telethon probe for --transport auto; <=0 disables it",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("whoami", help="show the authorized test account")
    sub.add_parser(
        "browser-check",
        help="report authenticated / login_required / server_revoked",
    )
    diagnose = sub.add_parser(
        "diagnose",
        help="probe MTProto and browser read-only and recommend the next transport",
    )
    diagnose.add_argument(
        "--skip-browser", action="store_true",
        help="do not launch/attach the browser (report telethon only)",
    )

    send = sub.add_parser("send", help="send a text or media message")
    payload = send.add_mutually_exclusive_group(required=True)
    payload.add_argument("--text")
    payload.add_argument("--photo")
    payload.add_argument("--video")
    payload.add_argument("--document")
    payload.add_argument("--voice")
    payload.add_argument("--album", nargs="+")
    send.add_argument("--caption")
    send.add_argument("--reply-to", type=int)

    reply = sub.add_parser("reply", help="reply to a specific message")
    reply.add_argument("--message-id", type=int, required=True)
    reply_payload = reply.add_mutually_exclusive_group(required=True)
    reply_payload.add_argument("--text")
    reply_payload.add_argument("--photo")
    reply_payload.add_argument("--video")
    reply_payload.add_argument("--document")
    reply_payload.add_argument("--voice")
    reply.add_argument("--caption")

    wait = sub.add_parser("wait", help="wait for a matching message")
    wait.add_argument("--query")
    wait.add_argument("--timeout", type=float, default=30.0)
    wait.add_argument("--limit", type=int, default=50)
    wait.add_argument("--since-id", type=int)
    wait.add_argument("--from-self", action="store_true")

    cleanup = sub.add_parser("cleanup", help="delete own test messages")
    cleanup_group = cleanup.add_mutually_exclusive_group(required=True)
    cleanup_group.add_argument("--message-id", nargs="+", type=int)
    cleanup_group.add_argument("--last", type=int)

    scenario = sub.add_parser("scenario", help="run a declarative scenario")
    scenario_group = scenario.add_mutually_exclusive_group(required=True)
    scenario_group.add_argument("--file")
    scenario_group.add_argument("--json")

    return parser


def _validate_file(value: str) -> str:
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(f"file does not exist: {path}")
    return str(path)


def _payload_from_args(args: argparse.Namespace) -> dict[str, Any]:
    if args.text is not None:
        if not args.text:
            raise ValueError("text must not be empty")
        return {"kind": "text", "text": args.text}
    for kind in _MEDIA_ACTIONS:
        value = getattr(args, kind, None)
        if value is not None:
            return {
                "kind": kind,
                "path": _validate_file(value),
                "caption": getattr(args, "caption", None),
            }
    album = getattr(args, "album", None)
    if album is not None:
        if not 2 <= len(album) <= 10:
            raise ValueError("a Telegram album needs 2..10 files")
        return {
            "kind": "album",
            "paths": [_validate_file(value) for value in album],
            "caption": getattr(args, "caption", None),
        }
    raise ValueError("no payload selected")


def _load_spec(args: argparse.Namespace) -> dict[str, Any]:
    raw = args.file if getattr(args, "file", None) else getattr(args, "json", None)
    if raw is None:
        raise ScenarioError("scenario needs --file or --json")
    if getattr(args, "file", None):
        try:
            raw = Path(raw).read_text(encoding="utf-8")
        except OSError as exc:
            raise ScenarioError("scenario file is not readable") from exc
    try:
        spec = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ScenarioError("scenario JSON is invalid") from exc
    if not isinstance(spec, dict):
        raise ScenarioError("scenario spec must be a JSON object")
    return spec


def _transport_plan(args: argparse.Namespace) -> dict[str, Any]:
    """Describe the transport without opening anything (safe for --dry-run)."""
    requested = normalize_transport(getattr(args, "transport", None))
    plan: dict[str, Any] = {"requested": requested}
    if requested in {"telethon", "auto"}:
        plan["preferred"] = "telethon"
    if requested in {"browser", "auto"}:
        target = resolve_browser_target(
            cdp=getattr(args, "cdp", None),
            profile=getattr(args, "browser_profile", None),
        )
        plan["browser"] = target.as_dict()
        plan["fallback"] = "browser"
    return plan


def _dry_run(args: argparse.Namespace, chat_id: int) -> int:
    result: dict[str, Any] = {
        "dry_run": True,
        "command": args.command,
        "chat_id": chat_id,
        "transport_plan": _transport_plan(args),
    }
    if args.command in {"send", "reply"}:
        payload = _payload_from_args(args)
        result["payload"] = payload
        if args.command == "reply":
            if args.message_id <= 0:
                raise ValueError("message id must be positive")
            result["message_id"] = args.message_id
    elif args.command == "wait":
        if args.timeout < 0:
            raise ValueError("timeout must be >= 0")
        result["query"] = args.query
        result["timeout"] = args.timeout
        result["since_id"] = args.since_id
    elif args.command == "cleanup":
        if args.last is not None and args.last <= 0:
            raise ValueError("--last must be > 0")
        result["message_id"] = args.message_id
        result["last"] = args.last
    elif args.command == "scenario":
        spec = _load_spec(args)
        from tools.telegram_e2e.runner import Scenario

        parsed = Scenario.from_spec(spec)
        result["scenario"] = parsed.name
        result["steps"] = [step.name for step in parsed.steps]
    elif args.command == "whoami":
        result["note"] = "would connect and read the authorized account"
    elif args.command == "browser-check":
        result["note"] = (
            "would open the browser transport and report the auth state"
        )
    elif args.command == "diagnose":
        result["note"] = (
            "would probe MTProto and the browser read-only and recommend the "
            "next transport without resetting any profile or session"
        )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


async def _send_payload(
    runner: TelegramRunner,
    payload: dict[str, Any],
    *,
    reply_to: int | None = None,
) -> Any:
    kind = payload["kind"]
    caption = payload.get("caption")
    if kind == "text":
        return await runner.send_text(payload["text"], reply_to=reply_to)
    if kind == "album":
        return await runner.send_album(
            payload["paths"], caption=caption, reply_to=reply_to
        )
    method = getattr(runner, f"send_{kind}")
    return await method(payload["path"], caption=caption, reply_to=reply_to)


def _compact_result(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return [
            item.as_dict() if hasattr(item, "as_dict") else item
            for item in value
        ]
    if hasattr(value, "as_dict"):
        return value.as_dict()
    return value


async def _dispatch(args: argparse.Namespace, runner: TelegramRunner) -> Any:
    if args.command == "whoami":
        return (await runner.whoami()).as_dict()
    if args.command == "send":
        payload = _payload_from_args(args)
        return _compact_result(
            await _send_payload(runner, payload, reply_to=args.reply_to)
        )
    if args.command == "reply":
        payload = _payload_from_args(args)
        if payload["kind"] == "text":
            return (
                await runner.reply_to(args.message_id, text=payload["text"])
            ).as_dict()
        return (
            await runner.reply_to(
                args.message_id,
                **{payload["kind"]: payload["path"]},
                caption=payload.get("caption"),
            )
        ).as_dict()
    if args.command == "wait":
        record = await runner.wait_for_message(
            query=args.query,
            timeout=args.timeout,
            limit=args.limit,
            since_id=args.since_id,
            from_self=True if args.from_self else None,
        )
        return record.as_dict()
    if args.command == "cleanup":
        if args.message_id:
            deleted = await runner.delete_own_messages(args.message_id)
        else:
            deleted = await runner.delete_last_own(args.last)
        return {"deleted": deleted}
    if args.command == "scenario":
        spec = _load_spec(args)
        return (await run_scenario_spec(runner, spec)).as_dict()
    raise ValueError(f"unknown command: {args.command}")


@dataclass
class _BrowserHandle:
    runner: BrowserRunner
    session: BrowserSession


async def _open_telethon(args: argparse.Namespace) -> TelegramRunner:
    client = await connect_client(
        session_path=args.session, proxy=args.proxy
    )
    return TelegramRunner(
        client,
        assert_test_chat(
            args.chat_id if args.chat_id is not None else TEST_CHAT_ID
        ),
        max_flood_retries=args.max_flood_retries,
        max_flood_wait_seconds=args.max_flood_wait,
    )


async def _open_browser(args: argparse.Namespace) -> _BrowserHandle:
    runner, session = await open_browser_runner(
        assert_test_chat(
            args.chat_id if args.chat_id is not None else TEST_CHAT_ID
        ),
        cdp=args.cdp,
        profile=args.browser_profile,
        headless=args.browser_headless,
    )
    return _BrowserHandle(runner=runner, session=session)


async def _close_opened(opened: Any) -> None:
    handle = opened.handle
    if isinstance(handle, _BrowserHandle):
        await handle.session.close()
        return
    await safe_disconnect(getattr(handle, "client", handle))


async def _run_browser_check(args: argparse.Namespace) -> int:
    report = await check_browser_auth(
        cdp=args.cdp,
        profile=args.browser_profile,
        headless=args.browser_headless,
    )
    print(
        _redact(
            json.dumps(report, ensure_ascii=False, indent=2, default=str),
            args,
        )
    )
    return _BROWSER_EXIT_CODES.get(str(report.get("state")), 5)


def _telethon_session_present(base: Path) -> bool:
    """Check for an existing session file without creating one."""
    if base.is_file():
        return True
    return Path(str(base) + ".session").is_file()


async def _probe_telethon_state(args: argparse.Namespace) -> str:
    """Read-only MTProto probe; never authorizes or creates a session."""
    base = resolve_session_path(args.session)
    if not _telethon_session_present(base):
        return TELE_SESSION_MISSING
    try:
        probe = connect_client(session_path=args.session, proxy=args.proxy)
        timeout = getattr(args, "telethon_probe_timeout", 0) or 0
        if timeout and timeout > 0:
            client = await asyncio.wait_for(probe, timeout)
        else:
            client = await probe
    except asyncio.TimeoutError:
        return TELE_UNAVAILABLE
    except CredentialsMissing:
        return TELE_CREDENTIALS_MISSING
    except TelethonUnavailable:
        return TELE_UNAVAILABLE
    except SessionRevoked:
        return TELE_REVOKED
    except NotAuthorized:
        return TELE_NOT_AUTHORIZED
    except SafetyError:
        raise
    except (OSError, ValueError):
        return TELE_UNAVAILABLE
    except Exception:
        # Third-party transport errors are reduced to a fixed state; their
        # text can contain a session path and is never printed.
        return TELE_UNAVAILABLE
    try:
        return TELE_READY
    finally:
        await safe_disconnect(client)


async def _probe_browser_state(
    args: argparse.Namespace,
) -> tuple[str, str, bool]:
    """Read-only browser probe; never resets or deletes the profile.

    A persistent profile that does not exist yet is reported as a fresh
    login-required context *without launching Chromium*: launching would
    create the profile directory and write browser files, which a read-only
    diagnostic must not do.  An existing profile (or CDP attach) is probed
    normally.
    """
    if getattr(args, "skip_browser", False):
        return BROWSER_NOT_CHECKED, "", False
    try:
        target = resolve_browser_target(
            cdp=getattr(args, "cdp", None),
            profile=getattr(args, "browser_profile", None),
        )
        if (
            target.mode == MODE_PERSISTENT
            and profile_persistence(target.profile_dir)
            == browser_auth.FRESH_CONTEXT
        ):
            return (
                browser_auth.LOGIN_REQUIRED,
                "fresh_context_login_required",
                False,
            )
        report = await check_browser_auth(
            cdp=args.cdp,
            profile=args.browser_profile,
            headless=args.browser_headless,
        )
    except (BrowserUnavailable, BrowserAuthError, OSError):
        return BROWSER_UNAVAILABLE, "", False
    state = str(report.get("state") or "unknown")
    reason = str(report.get("reason") or "")
    return state, reason, bool(report.get("security_notice"))


async def _run_diagnose(args: argparse.Namespace) -> int:
    telethon_state = await _probe_telethon_state(args)
    browser_state, browser_reason, security_notice = await _probe_browser_state(args)
    diagnosis = plan_diagnosis(
        telethon_state=telethon_state,
        browser_state=browser_state,
        browser_reason=browser_reason,
        security_notice=security_notice,
    )
    payload = diagnosis.as_dict()
    payload["browser_checked"] = not getattr(args, "skip_browser", False)
    print(
        _redact(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            args,
        )
    )
    return _DIAGNOSE_EXIT_CODES.get(diagnosis.recommended_transport, 5)


async def _run(args: argparse.Namespace) -> int:
    chat_id = assert_test_chat(
        args.chat_id if args.chat_id is not None else TEST_CHAT_ID
    )
    if args.dry_run:
        return _dry_run(args, chat_id)
    if args.command == "browser-check":
        return await _run_browser_check(args)
    if args.command == "diagnose":
        return await _run_diagnose(args)

    opened = await open_transport(
        args.transport,
        open_telethon=lambda: _open_telethon(args),
        open_browser=lambda: _open_browser(args),
        probe_timeout=args.telethon_probe_timeout,
    )
    handle = opened.handle
    runner = handle.runner if isinstance(handle, _BrowserHandle) else handle
    try:
        result = await _dispatch(args, runner)
        print(
            _redact(
                json.dumps(result, ensure_ascii=False, indent=2, default=str),
                args,
            )
        )
        # A scenario step failure is a real failure even though it is a
        # normal JSON result, so automation must see a non-zero exit code.
        if isinstance(result, dict) and result.get("ok") is False:
            return 1
        return 0
    except Exception:
        if isinstance(runner, BrowserRunner):
            screenshot = await runner.capture_failure_screenshot("cli-failure")
            if screenshot:
                print(f"screenshot: {_redact(screenshot, args)}",
                      file=sys.stderr)
        raise
    finally:
        await _close_opened(opened)


def _redact(text: str, args: argparse.Namespace | None = None) -> str:
    secrets: list[str] = []
    for name in ("TELEGRAM_API_HASH", "TELEGRAM_API_ID"):
        value = os.getenv(name)
        if value:
            secrets.append(value)
    proxy = getattr(args, "proxy", None) if args is not None else None
    if not proxy:
        proxy = os.getenv("ADMINBOT_TELEGRAM_PROXY")
    if proxy:
        proxy_text = str(proxy)
        secrets.append(proxy_text)
        try:
            parsed_proxy = parse_proxy(proxy_text)
        except Exception:
            parsed_proxy = None
        if isinstance(parsed_proxy, dict):
            for key in ("username", "password"):
                value = parsed_proxy.get(key)
                if value:
                    secrets.append(str(value))
    try:
        session = str(resolve_session_path())
        secrets.extend([session, session + ".session"])
    except Exception:
        pass
    # Browser transport locations can identify the account/profile; redact the
    # CDP endpoint (and any embedded credentials) and the profile directory.
    cdp = getattr(args, "cdp", None) if args is not None else None
    if not cdp:
        cdp = os.getenv("TELEGRAM_E2E_CDP")
    if cdp:
        cdp_text = str(cdp)
        secrets.append(cdp_text)
        try:
            parts = urlsplit(cdp_text)
            for value in (parts.username, parts.password):
                if value:
                    secrets.append(unquote(value))
        except Exception:
            pass
    profile = getattr(args, "browser_profile", None) if args is not None else None
    env_profile = os.getenv(PROFILE_ENV)
    if profile:
        secrets.append(str(profile))
    if env_profile:
        secrets.append(str(env_profile))
    try:
        if profile or not cdp:
            secrets.append(str(resolve_browser_profile_dir(profile)))
    except Exception:
        pass
    # Replace the longest secret first so a full proxy URL is redacted
    # before its individual username/password parts.
    for secret in sorted({s for s in secrets if s}, key=len, reverse=True):
        text = text.replace(secret, "<redacted>")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except TelegramE2EError as exc:
        print(f"error: {type(exc).__name__}: {_redact(str(exc), args)}",
              file=sys.stderr)
        return 2
    except (ValueError, OSError) as exc:
        print(f"error: {type(exc).__name__}: {_redact(str(exc), args)}",
              file=sys.stderr)
        return 2
    except Exception as exc:  # keep diagnostics without credential material
        print(f"error: {type(exc).__name__}: {_redact(str(exc), args)}",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
