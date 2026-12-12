"""Standalone durable Telegram Web runner for the Telegram E2E harness.

The runner is the owner-side replacement for the Telethon-first gateway.  It
opens a **persistent** Chromium profile (never a temporary context), keeps it
alive for the lifetime of the process, and exposes the *existing* gateway
protocol over a loopback socket.  Agents keep using the same project CLI::

    python -m tools.telegram_e2e.gateway_cli --mode local status

Lifecycle modes (``ADMINBOT_E2E_BROWSER_MODE``):

``launch`` (default)
    The runner starts the durable profile itself.

``attach``
    The runner starts **no browser**.  A prepared Explorer shortcut / Task
    Scheduler job starts Chrome with the durable profile and a loopback
    DevTools port; the runner connects over CDP (``ADMINBOT_E2E_CDP``) and uses
    the existing Telegram Web tab.  This keeps the browser outside the agent
    process tree, whose VPN tunnelling may differ.  A missing browser or a
    foreign tab is a typed ``browser_not_running``/``foreign_origin`` failure
    naming the shortcut; there is no fallback launch.

The runner intentionally has no login automation: the owner signs in once in
the visible Chromium window.  The process never reads login codes, never
manages devices/sessions, never logs out and cannot navigate to account,
security or device pages (see :mod:`tools.telegram_e2e.browser_guards`).

Every mutating operation is refused unless the signed-in account identity
matches the canonical test account (:mod:`tools.telegram_e2e.browser_identity`).
Failure semantics are explicit: ``not_signed_in``, ``profile_missing`` and
``transport_unavailable`` are distinct, and a network error is never reported
as a logout.
"""
from __future__ import annotations

import argparse
import asyncio
import errno
import hashlib
import json
import logging
import os
import signal
import sys
import time
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from config.test_environment import (
    TEST_BOT_ID,
    TEST_BOT_USERNAME,
    TEST_CHAT_ID,
    TEST_CHAT_TITLE,
)
from tools.telegram_e2e import browser_auth
from tools.telegram_e2e.attach import (
    BROWSER_NOT_RUNNING,
    DEFAULT_ATTACH_CDP,
    FOREIGN_ORIGIN,
    MODE_ATTACH,
    MODE_LAUNCH,
    NEXT_START_SHORTCUT,
    resolve_browser_mode,
    validate_attach_cdp,
)
from tools.telegram_e2e.adminbot_checks import (
    read_bot_outputs,
    read_media_assets,
)
from tools.telegram_e2e.browser import (
    MODE_PERSISTENT,
    CONFIG_SUBDIR,
    DEFAULT_RUNNER_LOCK,
    DEFAULT_SCREENSHOT_DIR,
    DEFAULT_UPLOADS_DIR,
    E2E_HOME,
    LOGS_SUBDIR,
    STATE_SUBDIR,
    TEMP_SUBDIR,
    BrowserLaunch,
    BrowserRunner,
    BrowserSession,
    BrowserTarget,
    profile_persistence,
    resolve_browser_profile_dir,
    resolve_launch_options,
)
from tools.telegram_e2e import browser_auth
from tools.telegram_e2e.browser_auth import PageState, classify_auth
from tools.telegram_e2e.browser_guards import (
    ATTACHMENT_LOST,
    AUTH_REQUIRED,
    BrowserFailure,
    CHROMIUM_MISSING,
    CLOSE_EXTRA_TABS,
    CONNECTION_LOST,
    DOM_CHANGED,
    NOT_SIGNED_IN,
    PAGE_LOADING,
    PROFILE_MISSING,
    SECURITY_NOTICE,
    SERVER_REVOKED,
    TAB_CONFLICT,
    TRANSPORT_UNAVAILABLE,
    UI_AUTOMATION_ERROR,
    UNKNOWN_STATE,
    WRONG_ACCOUNT,
    assert_allowed_chat,
    assert_scenario_allowed,
    classify_auth_failure,
    classify_transport_exception,
    is_transport_exception,
)
from tools.telegram_e2e.browser_identity import (
    EXPECTED_USER_ID,
    BotIdentityVerdict,
    IdentityVerdict,
    WebIdentity,
    compare_bot_identity,
    compare_identity,
    parse_bot_identity_payload,
    require_verified,
)
from tools.telegram_e2e.endpoint import (
    LOOPBACK_HOSTS,
    RunnerEndpoint,
    clear_endpoint,
    endpoint_file_path,
    parse_tcp_endpoint,
    read_endpoint,
    write_endpoint,
)
from tools.telegram_e2e.errors import (
    BrowserAttachConfigError,
    BrowserAttachError,
    BrowserBotIdentityMismatch,
    BrowserIdentityMismatch,
    BrowserIdentityUnverified,
    BrowserLaunchConfigError,
    BrowserNotSignedIn,
    BrowserProfileInUse,
    BrowserProfileMissing,
    BrowserSessionRevoked,
    BrowserTabConflict,
    BrowserTransportUnavailable,
    BrowserUiError,
    BrowserUnavailable,
    BrowserUnknownEffect,
    ChecksUnavailable,
    ForbiddenAction,
    ForbiddenNavigation,
    GatewayBusy,
    PollRevoteNotAllowed,
    ProtocolError,
    SafetyError,
    ScenarioError,
    TransportRetired,
    WaitTimeout,
    TelegramE2EError,
)
from tools.telegram_e2e.gateway import ProcessLock, ScenarioLock
from tools.telegram_e2e.gateway_client import GatewayClient
from tools.telegram_e2e.protocol import (
    ADMINBOT_ERROR,
    ARTIFACTS_CLEANUP,
    AUTH_STATUS,
    BAD_REQUEST,
    BUSY,
    CLEANUP,
    CLICK,
    DELIVERY,
    DIAGNOSE,
    INTERNAL_ERROR,
    LOGIN,
    LOCK_ACQUIRE,
    LOCK_RELEASE,
    LOCK_STATUS,
    MAX_LINE_BYTES,
    MESSAGES,
    MEMBER_STATE,
    MUTATING_OPS,
    NAVIGATE,
    NETWORK_UNAVAILABLE,
    NOT_AUTHORIZED,
    PING,
    PROTOCOL_VERSION,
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
    UI_AUTOMATION_ERROR as UI_AUTOMATION_CODE,
    UPLOAD,
    VOTE,
    WAIT,
    Request,
    Response,
    decode_request_line,
    error_response,
)
from tools.telegram_e2e.runner import MessageRecord, run_scenario_spec

logger = logging.getLogger("tools.telegram_e2e.browser_gateway")

DEFAULT_TCP = ("127.0.0.1", 8799)
DEFAULT_UPLOADS = DEFAULT_UPLOADS_DIR
DEFAULT_SCREENSHOTS = DEFAULT_SCREENSHOT_DIR
DEFAULT_LOCK_PATH = DEFAULT_RUNNER_LOCK
# Durable idempotency metadata: completed responses and in-flight send
# markers.  It never contains cookies, storage, tokens or CDP endpoints.
DEFAULT_REPLAY_PATH = E2E_HOME / STATE_SUBDIR / "browser_replay.json"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
# Bounded wait for the canonical chat after an attach/recovery navigation; a
# fresh Telegram Web tab may legitimately spend a few seconds on the chat list.
ATTACH_CHAT_TIMEOUT_MS = 10000
# A chat can be "authenticated" while the center pane is still the chat list:
# the header stays in the DOM and the hash may be empty.  Operations must wait
# for a visible composer (the real chat surface) and then fail typed.
CHAT_SURFACE_TIMEOUT_MS = 10000
CHAT_SURFACE_POLL_S = 0.1

# Canonical operation allowlist for the browser runner.  ``login`` and
# ``navigate`` are retired: there is no generic navigation and no login flow.
ALLOWED_OPS: frozenset[str] = frozenset({
    STATUS, PING, AUTH_STATUS, DIAGNOSE,
    SEND, REPLY, UPLOAD, CLICK, VOTE, RETRACT, MESSAGES, WAIT, DELIVERY,
    MEMBER_STATE, SCREENSHOT, SCENARIO, CLEANUP,
    LOCK_ACQUIRE, LOCK_RELEASE, LOCK_STATUS, ARTIFACTS_CLEANUP,
})
RETIRED_OPS: frozenset[str] = frozenset({LOGIN, NAVIGATE})


class BrowserReservationError(TelegramE2EError):
    """The durable request/effect reservation could not be written.

    The caller must treat this as a failure and retry later: no external
    effect has been performed, and no success may be reported.
    """


class BrowserReplayUnavailable(TelegramE2EError):
    """The durable replay ledger exists but cannot be trusted.

    A malformed, partial, unreadable or unknown-schema file is never treated
    as an empty ledger: old ids must not repeat effects and the bad file is
    preserved for inspection.  The caller fails closed before any effect.
    """


REPLAY_STORES: dict[str, "BrowserReplayStore"] = {}


def replay_store_for(path: Path | None) -> "BrowserReplayStore":
    """Return the one in-process store for a durable replay path.

    Two runtimes/services in one process must not keep divergent copies of the
    same idempotency ledger.  Cross-process single ownership is already
    enforced by the runner ``ProcessLock`` (``serve``/``check``); this registry
    closes the in-process duplicate-runtime gap.
    """
    if path is None:
        return BrowserReplayStore(None)
    resolved = Path(path).expanduser().resolve()
    key = str(resolved)
    store = REPLAY_STORES.get(key)
    if store is None:
        store = BrowserReplayStore(resolved)
        REPLAY_STORES[key] = store
    return store


_SERVICE_LOCKS: "weakref.WeakKeyDictionary[Any, dict[str, asyncio.Lock]]" = (
    weakref.WeakKeyDictionary()
)


def shared_service_lock(store: "BrowserReplayStore") -> asyncio.Lock:
    """Serialize services that share one ledger in the same event loop.

    This is the in-process half of single-runner ownership; the cross-process
    half remains the existing runner ``ProcessLock``.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.Lock()
    per_loop = _SERVICE_LOCKS.get(loop)
    if per_loop is None:
        per_loop = {}
        _SERVICE_LOCKS[loop] = per_loop
    key = (
        str(store.path) if store.path is not None else f"mem:{id(store)}"
    )
    lock = per_loop.get(key)
    if lock is None:
        lock = asyncio.Lock()
        per_loop[key] = lock
    return lock


def _result_message_ids(result: Any) -> set[int]:
    ids: set[int] = set()
    if isinstance(result, dict):
        value = result.get("message_id")
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            ids.add(value)
    elif isinstance(result, (list, tuple)):
        for item in result:
            ids.update(_result_message_ids(item))
    return ids


def _stable_json(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        default=str,
    )


def _artifact_identity(path: str | Path, uploads_dir: str | Path) -> dict[str, Any]:
    """Content identity of one staged artifact, without exposing its content."""
    try:
        resolved = Path(path).expanduser().resolve()
        uploads = Path(uploads_dir).expanduser().resolve()
        relative = resolved.relative_to(uploads)
    except (OSError, ValueError) as exc:
        raise SafetyError(
            "media must be staged under the runner uploads directory"
        ) from exc
    if not resolved.is_file():
        raise ProtocolError("staged upload does not exist")
    digest = hashlib.sha256()
    try:
        with resolved.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        size = resolved.stat().st_size
    except OSError as exc:
        raise ProtocolError("staged upload is not readable") from exc
    return {"name": str(relative), "sha256": digest.hexdigest(), "size": size}


def _request_material(op: str, args: dict[str, Any]) -> dict[str, Any]:
    # Optional kwargs omitted by the protocol and explicitly passed as None
    # must fingerprint identically; a real value (including False/0/"") stays.
    normalized = {
        str(key): value for key, value in args.items() if value is not None
    }
    return {
        "op": op,
        "chat_id": int(TEST_CHAT_ID),
        "bot_id": int(TEST_BOT_ID),
        "account_id": int(EXPECTED_USER_ID),
        "args": normalized,
    }


def request_signature(op: str, args: dict[str, Any]) -> str:
    """Cheap path/argument signature used to reject a different payload.

    It binds every validated argument verbatim (including media paths as
    strings) but does not read the artifact, so a completed request whose
    staged upload was already consumed can still be safely replayed/checked.
    """
    return hashlib.sha256(
        _stable_json(_request_material(op, args)).encode("utf-8")
    ).hexdigest()


def _media_entries(op: str, args: dict[str, Any]) -> list[tuple[str, str]]:
    if op not in {SEND, REPLY}:
        return []
    kind = args.get("kind")
    if kind == "photo" and args.get("path") is not None:
        return [("path", str(args["path"]))]
    if kind == "album":
        return [
            (f"paths/{index}", str(path))
            for index, path in enumerate(args.get("paths") or [])
        ]
    return []


def request_binding_parts(
    op: str, args: dict[str, Any], uploads_dir: str | Path
) -> list[dict[str, Any]]:
    """Content identity for every media part; fails if any part is missing."""
    parts: list[dict[str, Any]] = []
    for key, path in _media_entries(op, args):
        identity = _artifact_identity(path, uploads_dir)
        parts.append({
            "key": key,
            "name": identity["name"],
            "sha256": identity["sha256"],
            "size": identity["size"],
        })
    return parts


def _binding_material(
    op: str, args: dict[str, Any], parts: list[dict[str, Any]]
) -> dict[str, Any]:
    material = _request_material(op, args)
    by_key = {part["key"]: part for part in parts}
    canonical = material["args"]
    if op in {SEND, REPLY}:
        if canonical.get("kind") == "photo" and "path" in by_key:
            canonical["path"] = {
                "name": by_key["path"]["name"],
                "sha256": by_key["path"]["sha256"],
                "size": by_key["path"]["size"],
            }
        elif canonical.get("kind") == "album":
            canonical["paths"] = [
                {
                    "name": by_key[key]["name"],
                    "sha256": by_key[key]["sha256"],
                    "size": by_key[key]["size"],
                }
                for key in (
                    f"paths/{index}"
                    for index in range(len(canonical.get("paths") or []))
                )
                if key in by_key
            ]
    return material


def request_binding(
    op: str, args: dict[str, Any], uploads_dir: str | Path
) -> tuple[str, list[dict[str, Any]]]:
    """Return the full content fingerprint and per-part binding metadata."""
    parts = request_binding_parts(op, args, uploads_dir)
    material = _binding_material(op, args, parts)
    fingerprint = hashlib.sha256(
        _stable_json(material).encode("utf-8")
    ).hexdigest()
    return fingerprint, parts


def request_fingerprint(
    op: str, args: dict[str, Any], uploads_dir: str | Path
) -> str:
    """Deterministic fingerprint of the validated logical request.

    It binds the operation, canonical chat/bot/account target and every
    material argument, including media content identity.  Only the hash is
    reported; raw text/paths never appear in errors or logs.
    """
    return request_binding(op, args, uploads_dir)[0]


def verify_media_parts(
    parts: Any, op: str, args: dict[str, Any]
) -> str:
    """Check every still-available artifact against its stored binding.

    Returns ``match`` (all available parts match; disposed files are allowed),
    ``mismatch`` (an available part changed) or ``unknown`` (no complete
    binding / unreadable part).  A missing first part never skips the remaining
    checks.
    """
    if not isinstance(parts, list):
        return "unknown"
    stored = {
        part.get("key"): part for part in parts if isinstance(part, dict)
    }
    current = dict(_media_entries(op, args))
    if set(stored) != set(current):
        return "unknown"
    for key, path in current.items():
        part = stored.get(key) or {}
        digest = part.get("sha256")
        size = part.get("size")
        if not isinstance(digest, str) or not isinstance(size, int):
            return "unknown"
        artifact = Path(path).expanduser()
        if not artifact.is_file():
            continue
        hasher = hashlib.sha256()
        try:
            with artifact.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    hasher.update(chunk)
            actual_size = artifact.stat().st_size
        except OSError:
            return "unknown"
        if hasher.hexdigest() != digest or actual_size != size:
            return "mismatch"
    return "match"


def _valid_media_parts(parts: Any) -> bool:
    if not isinstance(parts, list):
        return False
    for part in parts:
        if not isinstance(part, dict):
            return False
        key = part.get("key")
        name = part.get("name")
        digest = part.get("sha256")
        size = part.get("size")
        if not isinstance(key, str) or not key:
            return False
        if not isinstance(name, str) or not name:
            return False
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(ch not in "0123456789abcdef" for ch in digest)
        ):
            return False
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            return False
    return True


def _valid_int(value: Any, *, minimum: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _valid_reservation(op: str, reservation: Any) -> bool:
    """Validate the actual producer reservation contract for one op."""
    if not isinstance(reservation, dict):
        return False
    if op in {SEND, REPLY}:
        kind = reservation.get("kind")
        target = reservation.get("message_id")
        if target is not None and not _valid_int(target, minimum=1):
            return False
        if kind == "text":
            if not isinstance(reservation.get("text"), str) or not reservation["text"]:
                return False
            reply_flag = reservation.get("reply")
            if not isinstance(reply_flag, bool):
                return False
            if reply_flag and target is None:
                return False
            if op == REPLY and (not reply_flag or target is None):
                return False
            return _valid_int(reservation.get("baseline"), minimum=0)
        if kind == "photo":
            if not isinstance(reservation.get("path"), str) or not reservation["path"]:
                return False
            caption = reservation.get("caption")
            return caption is None or isinstance(caption, str)
        if kind == "album":
            paths = reservation.get("paths")
            if not isinstance(paths, list) or not 2 <= len(paths) <= 10:
                return False
            if not all(isinstance(item, str) and item for item in paths):
                return False
            caption = reservation.get("caption")
            return caption is None or isinstance(caption, str)
        return False
    if op == "click":
        return (
            _valid_int(reservation.get("message_id"), minimum=1)
            and _valid_int(reservation.get("button_index"), minimum=0)
            and (
                reservation.get("button_text") is None
                or isinstance(reservation.get("button_text"), str)
            )
        )
    if op == "vote":
        return (
            _valid_int(reservation.get("message_id"), minimum=1)
            and isinstance(reservation.get("options"), list)
            and bool(reservation.get("options"))
        )
    if op == "retract":
        return _valid_int(reservation.get("message_id"), minimum=1)
    if op == "cleanup":
        ids = reservation.get("ids")
        if not isinstance(ids, list) or not all(_valid_int(i, minimum=1) for i in ids):
            return False
        if reservation.get("last") is not None and not _valid_int(
            reservation.get("last"), minimum=1
        ):
            return False
        if not isinstance(reservation.get("full_wipe"), bool):
            return False
        request_args = reservation.get("request_args")
        if request_args is not None:
            if not isinstance(request_args, dict):
                return False
            has_ids = (
                "ids" in request_args and request_args.get("ids") is not None
            )
            has_last = (
                "last" in request_args and request_args.get("last") is not None
            )
            if has_ids == has_last:
                return False
            if has_ids:
                requested_ids = request_args.get("ids")
                if not isinstance(requested_ids, list) or not all(
                    _valid_int(i, minimum=1) for i in requested_ids
                ):
                    return False
            elif not _valid_int(request_args.get("last"), minimum=1):
                return False
            if "full_wipe" in request_args and not isinstance(
                request_args.get("full_wipe"), bool
            ):
                return False
        return True
    if op == "scenario":
        return reservation.get("kind") == "scenario"
    return False


def _reservation_signature_matches(
    op: str, signature: str, reservation: dict[str, Any]
) -> bool:
    """Bind the stored reservation fields to the stored request signature."""
    candidates: list[tuple[str, dict[str, Any]]] = []
    if op in {SEND, REPLY}:
        kind = reservation.get("kind")
        target = reservation.get("message_id")
        reply_flag = reservation.get("reply")
        if kind == "text":
            if reply_flag is True:
                if target is None:
                    return False
                candidates.append((REPLY, {
                    "kind": "text", "text": reservation.get("text"),
                    "message_id": target,
                }))
            else:
                args = {"kind": "text", "text": reservation.get("text")}
                if target is not None:
                    args["reply_to"] = target
                candidates.append((SEND, args))
        elif kind == "photo":
            args = {"kind": "photo", "path": reservation.get("path")}
            caption = reservation.get("caption")
            if caption is not None:
                args["caption"] = caption
            if target is None:
                candidates.append((SEND, args))
            else:
                candidates.append((SEND, {**args, "reply_to": target}))
                candidates.append((REPLY, {**args, "message_id": target}))
        elif kind == "album":
            args = {"kind": "album", "paths": list(reservation.get("paths") or [])}
            caption = reservation.get("caption")
            if caption is not None:
                args["caption"] = caption
            if target is not None:
                args["reply_to"] = target
            candidates.append((SEND, args))
        else:
            return False
    elif op == "click":
        args = {
            "message_id": reservation.get("message_id"),
            "button_index": reservation.get("button_index"),
        }
        if reservation.get("button_text") is not None:
            args["button_text"] = reservation.get("button_text")
        candidates.append((op, args))
    elif op == "vote":
        candidates.append((op, {
            "message_id": reservation.get("message_id"),
            "options": list(reservation.get("options") or []),
        }))
    elif op == "retract":
        candidates.append((op, {"message_id": reservation.get("message_id")}))
    elif op == "cleanup":
        request_args = reservation.get("request_args")
        if isinstance(request_args, dict):
            candidates.append((op, dict(request_args)))
        else:
            full_wipe = reservation.get("full_wipe")
            ids = list(reservation.get("ids") or [])
            last = reservation.get("last")
            base_variants: list[dict[str, Any]] = []
            if ids:
                base_variants.append({"ids": ids})
            if last is not None:
                base_variants.append({"last": last})
            for base in base_variants:
                candidates.append((op, dict(base)))
                candidates.append((op, {**base, "full_wipe": full_wipe}))
    elif op == "scenario":
        # A scenario reservation does not retain the spec; its completed
        # response is still bound by the stored request signature.
        return True
    else:
        return False
    return any(
        request_signature(candidate_op, candidate_args) == signature
        for candidate_op, candidate_args in candidates
    )


def _normalize_v2_record(
    record: Any,
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate/normalize one v2 record; never silently drop it.

    A 31df v2 text/reply record has signature/fingerprint but no ``parts``
    field at all.  That exact legacy shape is accepted as a no-attachment
    binding.  A present but null/invalid ``parts`` is corruption.  Media
    records without parts are accepted only as unbound (never invented).
    """
    if not isinstance(record, dict):
        return None, "invalid_record"
    state = record.get("state")
    if state not in {"reserved", "completed"}:
        return None, "invalid_state"
    signature = record.get("signature")
    fingerprint = record.get("fingerprint")
    op = record.get("op")
    marked_legacy = record.get("binding") == "legacy_unbound"
    # The old v1 migrator persisted this exact v2 shape: both binding hashes
    # null and no media parts.  It is historically unbound, not corruption.
    null_binding = signature is None and fingerprint is None
    if marked_legacy or null_binding:
        if not marked_legacy and record.get("parts") is not None:
            return None, "invalid_binding"
        if signature is not None or fingerprint is not None:
            return None, "invalid_binding"
        if op is not None and not isinstance(op, str):
            return None, "invalid_binding"
        if state == "completed":
            response = record.get("response")
            if not isinstance(response, dict) or not isinstance(
                response.get("ok"), bool
            ):
                return None, "invalid_record"
        elif not isinstance(record.get("reservation"), dict):
            return None, "invalid_record"
        normalized = dict(record)
        normalized["binding"] = "legacy_unbound"
        normalized["parts"] = None
        normalized.pop("signature", None)
        normalized.pop("fingerprint", None)
        return normalized, None
    if not isinstance(signature, str) or not signature:
        return None, "invalid_binding"
    if not isinstance(fingerprint, str) or not fingerprint:
        return None, "invalid_binding"
    if not isinstance(op, str) or not op or op not in MUTATING_OPS:
        return None, "invalid_binding"
    reservation = record.get("reservation")
    kind = reservation.get("kind") if isinstance(reservation, dict) else None
    attachment_shape = isinstance(reservation, dict) and (
        "path" in reservation or "paths" in reservation
    )
    if "parts" in record:
        parts = record.get("parts")
        if not _valid_media_parts(parts):
            return None, "invalid_binding"
        normalized_parts: list[dict[str, Any]] | None = parts
        if op in {SEND, REPLY} and normalized_parts == [] and attachment_shape:
            # Do not let an empty parts list erase an attachment-shaped text
            # reservation into a text-only binding.
            normalized_parts = None
    else:
        if op in {SEND, REPLY}:
            # Exact 31df text/reply shape.  A text record that also carries
            # attachment-like path/paths fields must not be normalized to a
            # text-only binding; it stays unbound.  Media lacking parts also
            # stays unbound (never invented).
            normalized_parts = (
                [] if kind == "text" and not attachment_shape else None
            )
        else:
            normalized_parts = []
    if state == "completed":
        response = record.get("response")
        if not isinstance(response, dict):
            return None, "invalid_record"
        if not isinstance(response.get("ok"), bool):
            return None, "invalid_record"
        response_op = response.get("op")
        if response_op is not None and response_op != op:
            return None, "invalid_record"
        reservation = record.get("reservation")
        if reservation is not None:
            if not _valid_reservation(op, reservation):
                return None, "invalid_reservation"
            if not _reservation_signature_matches(op, signature, reservation):
                return None, "invalid_binding"
    else:
        reservation = record.get("reservation")
        if not isinstance(reservation, dict) or not _valid_reservation(
            op, reservation
        ):
            return None, "invalid_reservation"
        if not _reservation_signature_matches(op, signature, reservation):
            return None, "invalid_binding"
    normalized = dict(record)
    if normalized_parts is not None:
        normalized["parts"] = normalized_parts
    else:
        normalized.pop("parts", None)
    normalized.pop("binding", None)
    return normalized, None


class BrowserReplayStore:
    """Durable request/effect ledger for mutating gateway requests.

    A request id owns one record with a deterministic payload fingerprint and
    one lifecycle:

    * ``reserved`` — persisted **before** the external effect.  A retry must
      reconcile a send or report honest uncertainty; it never repeats an
      ambiguous effect.
    * ``completed`` — the exact recorded response may be replayed for the same
      fingerprint.  A different payload is rejected before any effect.

    Reservations/completions are retained for the life of the state file.  No
    count or time limit may silently forget an id that a caller can still
    retry; safe retention is the only correct compaction here.  The file holds
    no cookies, storage, tokens, CDP endpoints or credentials.
    """

    def __init__(self, path: Path | None):
        self.path = Path(path) if path is not None else None
        self.requests: dict[str, dict[str, Any]] = {}
        self.available = True
        self.load_error: str | None = None
        self._load()

    def require_available(self) -> None:
        if not self.available:
            raise BrowserReplayUnavailable(
                "the durable request ledger is "
                f"{self.load_error or 'unavailable'}; no effect was performed"
            )

    def _load(self) -> None:
        if self.path is None:
            return
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            # A genuinely new store: the first reservation creates the file.
            self.available = True
            return
        except OSError:
            self.available = False
            self.load_error = "unreadable"
            return
        if not raw.strip():
            self.available = False
            self.load_error = "empty"
            return
        try:
            payload = json.loads(raw)
        except ValueError:
            self.available = False
            self.load_error = "malformed"
            return
        if not isinstance(payload, dict):
            self.available = False
            self.load_error = "malformed"
            return
        records = payload.get("requests")
        if "requests" in payload:
            version = payload.get("version")
            if version != 2:
                self.available = False
                self.load_error = "unsupported_schema"
                return
            if not isinstance(records, dict):
                self.available = False
                self.load_error = "malformed"
                return
            normalized: dict[str, dict[str, Any]] = {}
            for key, value in records.items():
                if not isinstance(key, str) or not key:
                    self.available = False
                    self.load_error = "invalid_record"
                    return
                record, error = _normalize_v2_record(value)
                if error is not None or record is None:
                    self.available = False
                    self.load_error = error or "invalid_record"
                    return
                normalized[key] = record
            self.requests = normalized
            return
        # Permitted v1 migration: its records have no payload binding and are
        # therefore never replayed/confirmed; the legacy shape itself is
        # validated before it becomes available.
        completed = payload.get("completed")
        pending = payload.get("pending")
        if completed is not None and not isinstance(completed, dict):
            self.available = False
            self.load_error = "invalid_record"
            return
        if pending is not None and not isinstance(pending, dict):
            self.available = False
            self.load_error = "invalid_record"
            return
        if not isinstance(completed, dict) and not isinstance(pending, dict):
            self.available = False
            self.load_error = "unknown_schema"
            return
        migrated: dict[str, dict[str, Any]] = {}
        if isinstance(completed, dict):
            for key, value in completed.items():
                if (
                    not isinstance(key, str)
                    or not key
                    or not isinstance(value, dict)
                    or not isinstance(value.get("ok"), bool)
                ):
                    self.available = False
                    self.load_error = "invalid_record"
                    return
                migrated[key] = {
                    "state": "completed",
                    "binding": "legacy_unbound",
                    "signature": None,
                    "fingerprint": None,
                    "op": value.get("op"),
                    "parts": None,
                    "reservation": None,
                    "response": value,
                }
        if isinstance(pending, dict):
            for key, value in pending.items():
                if (
                    not isinstance(key, str)
                    or not key
                    or not isinstance(value, dict)
                ):
                    self.available = False
                    self.load_error = "invalid_record"
                    return
                migrated[key] = {
                    "state": "reserved",
                    "binding": "legacy_unbound",
                    "signature": None,
                    "fingerprint": None,
                    "op": None,
                    "parts": None,
                    "reservation": value,
                    "response": None,
                }
        self.requests = migrated

    def _save(self) -> bool:
        if not self.available:
            return False
        if self.path is None:
            return True
        temporary = self.path.with_name(self.path.name + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            body = json.dumps(
                {
                    "version": 2,
                    "requests": self.requests,
                    # Read-only compatibility projection for the frozen
                    # independent probes; ``requests`` is authoritative.
                    "completed": {
                        request_id: record.get("response")
                        for request_id, record in self.requests.items()
                        if record.get("state") == "completed"
                    },
                    "pending": {
                        request_id: record.get("reservation")
                        for request_id, record in self.requests.items()
                        if record.get("state") == "reserved"
                    },
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
            with temporary.open("w", encoding="utf-8") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        except OSError:
            logger.error("could not persist the durable replay ledger")
            return False
        # The atomic replace already committed the file.  A directory fsync is
        # best-effort durability hardening and must not turn a committed
        # reservation into a false failure.
        try:
            directory = os.open(self.path.parent, os.O_RDONLY)
        except OSError:
            return True
        try:
            os.fsync(directory)
        except OSError:
            pass
        finally:
            try:
                os.close(directory)
            except OSError:
                pass
        return True

    def record(self, request_id: str) -> dict[str, Any] | None:
        return self.requests.get(request_id)

    def reservation(self, request_id: str) -> dict[str, Any] | None:
        record = self.requests.get(request_id)
        if record is not None and record.get("state") == "reserved":
            return record
        return None

    # Compatibility name used by the frozen independent diagnostic probes.
    def pending(self, request_id: str) -> dict[str, Any] | None:
        return self.reservation(request_id)

    def completed(self, request_id: str) -> dict[str, Any] | None:
        record = self.requests.get(request_id)
        if record is not None and record.get("state") == "completed":
            return record
        return None

    def set_pending(
        self, request_id: str, meta: dict[str, Any]
    ) -> None:
        """Compatibility fixture for a pre-bound pending effect.

        Production code uses :meth:`reserve` with a real signature/fingerprint.
        This helper binds the common text/photo/album metadata so frozen
        diagnostic probes can seed a pending state without bypassing the
        durable ledger.
        """
        self.require_available()
        kind = meta.get("kind")
        reply = bool(meta.get("reply"))
        op = REPLY if reply else SEND
        args: dict[str, Any] = {"kind": kind} if kind else {}
        if kind == "text":
            args["text"] = meta.get("text")
        elif kind == "photo":
            args["path"] = meta.get("path")
        elif kind == "album":
            args["paths"] = list(meta.get("paths") or [])
        target = meta.get("message_id")
        if target is not None:
            args["message_id" if reply else "reply_to"] = target
        signature = request_signature(op, args)
        try:
            fingerprint = request_fingerprint(
                op, args, Path("/nonexistent-uploads")
            )
        except (ProtocolError, SafetyError):
            # A diagnostic fixture may name an unavailable staged path; the
            # argument signature still binds the pending identity.
            fingerprint = signature
        self.reserve(request_id, signature, fingerprint, op, meta, [])

    def reserve(
        self,
        request_id: str,
        signature: str,
        fingerprint: str,
        op: str,
        reservation: dict[str, Any],
        parts: list[dict[str, Any]] | None = None,
    ) -> None:
        self.require_available()
        previous = self.requests.get(request_id)
        self.requests[request_id] = {
            "state": "reserved",
            "signature": signature,
            "fingerprint": fingerprint,
            "op": op,
            "parts": list(parts) if parts is not None else None,
            "reservation": reservation,
            "response": None,
        }
        if not self._save():
            if previous is None:
                self.requests.pop(request_id, None)
            else:
                self.requests[request_id] = previous
            raise BrowserReservationError(
                "could not durably reserve this operation; no external effect "
                "was performed"
            )

    def complete(
        self,
        request_id: str,
        signature: str,
        fingerprint: str,
        response: dict[str, Any],
        parts: list[dict[str, Any]] | None = None,
    ) -> bool:
        if not self.available:
            return False
        record = self.requests.get(request_id) or {}
        stored_signature = record.get("signature")
        if stored_signature is not None and stored_signature != signature:
            raise ProtocolError(
                "request_id signature mismatch while completing the request"
            )
        stored_fingerprint = record.get("fingerprint")
        if (
            stored_fingerprint is not None
            and stored_fingerprint != fingerprint
        ):
            raise ProtocolError(
                "request_id fingerprint mismatch while completing the request"
            )
        self.requests[request_id] = {
            "state": "completed",
            "signature": signature,
            "fingerprint": fingerprint,
            "op": response.get("op"),
            "parts": (
                list(parts) if parts is not None
                else record.get("parts")
            ),
            "reservation": record.get("reservation"),
            "response": response,
        }
        if not self._save():
            logger.error(
                "completion of %s is not durable; the prior reservation stays "
                "on disk and a retry must reconcile",
                request_id,
            )
            return False
        return True

    def claimed_message_ids(self, *, exclude_request_id: str | None = None) -> set[int]:
        claimed: set[int] = set()
        for request_id, record in self.requests.items():
            if request_id == exclude_request_id:
                continue
            if record.get("state") != "completed":
                continue
            response = record.get("response") or {}
            claimed.update(_result_message_ids(response.get("result")))
        return claimed

    def pending_text_reservations(
        self, *, exclude_request_id: str | None = None
    ) -> list[dict[str, Any]]:
        pending: list[dict[str, Any]] = []
        for request_id, record in self.requests.items():
            if request_id == exclude_request_id:
                continue
            if record.get("state") != "reserved":
                continue
            reservation = record.get("reservation") or {}
            if reservation.get("kind") == "text":
                pending.append(reservation)
        return pending


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BrowserGatewayConfig:
    profile_dir: Path
    uploads_dir: Path
    screenshots_dir: Path
    lock_path: Path
    socket_path: Path | None = None
    tcp_host: str | None = None
    tcp_port: int | None = None
    endpoint_file: Path | None = None
    headless: bool = False
    handshake_timeout: float = 30.0
    scenario_ttl: float = 300.0
    log_level: str = "INFO"
    launch: BrowserLaunch = field(default_factory=BrowserLaunch)
    mode: str = MODE_LAUNCH
    cdp_url: str | None = None
    replay_path: Path | None = DEFAULT_REPLAY_PATH

    @property
    def endpoint(self) -> str:
        if self.socket_path is not None:
            return "unix-socket"
        return f"tcp:{self.tcp_host}:{self.tcp_port}"


def _parse_tcp(raw: str) -> tuple[str, int]:
    return parse_tcp_endpoint(raw)


def resolve_config(args: argparse.Namespace) -> BrowserGatewayConfig:
    mode = resolve_browser_mode()
    # The CDP endpoint is validated only in attach mode; in launch mode the
    # variable is ignored so a stale value cannot change the lifecycle.
    cdp_url = validate_attach_cdp() if mode == MODE_ATTACH else None
    profile = resolve_browser_profile_dir(
        getattr(args, "profile", None)
        or os.getenv("TELEGRAM_E2E_BROWSER_PROFILE")
    )

    socket_raw = (getattr(args, "socket", None) or "").strip()
    tcp_raw = (getattr(args, "tcp", None) or "").strip()
    if not tcp_raw:
        tcp_raw = os.getenv("ADMINBOT_E2E_TCP", "").strip()
    socket_path: Path | None = None
    tcp_host: str | None = None
    tcp_port: int | None = None
    if socket_raw:
        socket_path = Path(socket_raw).expanduser().resolve()
    else:
        if tcp_raw:
            tcp_host, tcp_port = _parse_tcp(tcp_raw)
        else:
            tcp_host, tcp_port = DEFAULT_TCP

    uploads = getattr(args, "uploads", None) or os.getenv(
        "ADMINBOT_E2E_UPLOADS"
    )
    uploads_dir = (
        Path(uploads).expanduser().resolve()
        if uploads
        else DEFAULT_UPLOADS
    )
    return BrowserGatewayConfig(
        profile_dir=profile,
        uploads_dir=uploads_dir,
        screenshots_dir=DEFAULT_SCREENSHOTS,
        lock_path=DEFAULT_LOCK_PATH,
        socket_path=socket_path,
        tcp_host=tcp_host,
        tcp_port=tcp_port,
        endpoint_file=endpoint_file_path(),
        headless=bool(getattr(args, "headless", False)),
        log_level=str(getattr(args, "log_level", "INFO") or "INFO").upper(),
        # Attach mode never launches, so an old channel/executable variable is
        # irrelevant and is not validated; launch mode keeps failing fast on an
        # unknown channel or a missing executable.
        launch=(
            resolve_launch_options() if mode == MODE_LAUNCH else BrowserLaunch()
        ),
        mode=mode,
        cdp_url=cdp_url,
    )


# ---------------------------------------------------------------------------
# Runtime probe
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RuntimeProbe:
    state: str
    reason: str
    profile_persistence: str
    identity: IdentityVerdict
    failure: BrowserFailure | None
    chat_title: str | None = None
    page_url: str | None = None
    page_peer_id: int | None = None
    has_composer: bool = False
    lifecycle: str = browser_auth.UNKNOWN
    telegram_tab_count: int = 0
    bot_identity: BotIdentityVerdict | None = None

    @property
    def authenticated(self) -> bool:
        return self.failure is None and self.state == browser_auth.AUTHENTICATED

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "lifecycle": self.lifecycle,
            "reason": self.reason,
            "profile_persistence": self.profile_persistence,
            "chat_title": self.chat_title,
            "page_url": self.page_url,
            "page_peer_id": self.page_peer_id,
            "has_composer": self.has_composer,
            "telegram_tab_count": self.telegram_tab_count,
            "bot_identity": (
                self.bot_identity.as_dict() if self.bot_identity else None
            ),
            "identity": self.identity.as_dict(),
            "failure": self.failure.as_dict() if self.failure else None,
        }


def _empty_identity() -> IdentityVerdict:
    return compare_identity(WebIdentity(None, None, "none"))


def _transport_failure(
    exc: BaseException, *, phase: str = "snapshot"
) -> BrowserFailure:
    if isinstance(exc, BrowserAttachError):
        # The attach failure already carries a stable reason and the prepared
        # shortcut next action; do not flatten it into transient_network.
        return BrowserFailure(
            reason=exc.reason,
            detail=type(exc).__name__,
            state=TRANSPORT_UNAVAILABLE,
            profile_persistence="unknown",
            next_action=exc.next_action,
        )
    return classify_transport_exception(
        exc, phase=phase, playwright_available=_playwright_available()
    )


class BrowserRuntime:
    """Owns the durable Playwright profile and executes browser primitives."""

    def __init__(
        self,
        config: BrowserGatewayConfig,
        *,
        runner_factory: Callable[[], Awaitable[tuple[Any, Any]]] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.config = config
        self.chat_id = assert_allowed_chat(TEST_CHAT_ID)
        self.profile_dir = resolve_browser_profile_dir(config.profile_dir)
        self.clock = clock
        self._factory = runner_factory or (
            self._open_attach
            if config.mode == MODE_ATTACH
            else self._open_persistent
        )
        self._runner: BrowserRunner | None = None
        self._session: BrowserSession | None = None
        self._profile_was_persisted = False
        self._started_at = clock()
        self.last_failure: dict[str, Any] | None = None
        self._lifecycle = browser_auth.BROWSER_STARTING
        self._tab_conflict = False
        self._tab_count = 0
        self.replay = replay_store_for(
            getattr(config, "replay_path", DEFAULT_REPLAY_PATH)
        )
        self._uploads_by_request: dict[str, list[str]] = {}

    # -- lifecycle ---------------------------------------------------------

    async def start(self) -> None:
        try:
            await self._open()
        except Exception as exc:  # noqa: BLE001 - reported, never swallowed
            if not (
                isinstance(exc, (BrowserUnavailable, BrowserTransportUnavailable))
                or is_transport_exception(exc)
            ):
                raise
            self.last_failure = _transport_failure(exc, phase="launch").as_dict()
            logger.warning(
                "browser could not be opened (%s); the runner stays up and "
                "reports transport_unavailable",
                type(exc).__name__,
            )

    async def _open(self) -> None:
        # Captured before opening: a launch writes browser files, so a
        # post-launch read could never distinguish a fresh context.  In attach
        # mode this is read-only and only informs profile_missing vs
        # not_signed_in if the attached page shows a login screen.
        self._profile_was_persisted = (
            profile_persistence(self.profile_dir)
            == browser_auth.PERSISTED_PROFILE
        )
        self._lifecycle = browser_auth.BROWSER_STARTING
        runner, session = await self._factory()
        self._runner = runner
        self._session = session
        self._tab_count = len(session.telegram_pages())
        self._tab_conflict = bool(getattr(session, "tab_conflict", False))
        self._lifecycle = browser_auth.PAGE_LOADING
        self.last_failure = None

    async def _open_persistent(self) -> tuple[BrowserRunner, BrowserSession]:
        """Launch the durable profile and open the canonical chat URL.

        Authentication is not required here: if the profile is not signed in,
        Telegram Web shows its normal login screen and the owner signs in
        manually in this visible window.  The runner never clicks a login/QR
        control and never reads a code.
        """
        target = BrowserTarget(
            mode=MODE_PERSISTENT,
            profile_dir=self.profile_dir,
            launch=self.config.launch,
        )
        session = BrowserSession(
            target,
            headless=(
                bool(self.config.headless)
                or (os.name == "posix" and not os.getenv("DISPLAY"))
            ),
        )
        try:
            adapter = await session.open()
            runner = BrowserRunner(
                adapter,
                TEST_CHAT_ID,
                screenshot_dir=self.config.screenshots_dir,
                recheck_chat=True,
            )
            await adapter.open_canonical_chat(
                TEST_CHAT_ID, timeout_ms=ATTACH_CHAT_TIMEOUT_MS
            )
        except BaseException:
            await session.close()
            raise
        return runner, session

    async def _open_attach(self) -> tuple[BrowserRunner, BrowserSession]:
        """Attach to the already-running Chrome; never start a browser.

        The page must already be a Telegram Web tab.  A missing endpoint or a
        foreign tab raises :class:`BrowserAttachError`; there is deliberately
        no fallback to ``launch_persistent_context`` in this mode.
        """
        cdp_url = self.config.cdp_url or DEFAULT_ATTACH_CDP
        target = BrowserTarget(
            mode=MODE_ATTACH,
            cdp_url=cdp_url,
            profile_dir=self.profile_dir,
        )
        session = BrowserSession(
            target,
            headless=(
                bool(self.config.headless)
                or (os.name == "posix" and not os.getenv("DISPLAY"))
            ),
        )
        try:
            adapter = await session.open()
            runner = BrowserRunner(
                adapter,
                TEST_CHAT_ID,
                screenshot_dir=self.config.screenshots_dir,
                recheck_chat=True,
            )
            # Same canonical-chat navigation as the launch path, but on the
            # owner-started tab and with an explicit bounded wait: a fresh
            # ``/k/`` tab can stay on the chat list after a hash-only open.
            await adapter.open_canonical_chat(
                TEST_CHAT_ID, timeout_ms=ATTACH_CHAT_TIMEOUT_MS
            )
            await self._wait_for_chat_surface(adapter)
        except BaseException:
            await session.close()
            raise
        return runner, session

    async def _wait_for_chat_surface(self, adapter: Any) -> None:
        """Wait for the canonical chat after an attach navigation (bounded).

        ``TelegramWebPage.wait_for_chat_surface`` returns ``False`` on timeout
        or a login screen; the caller then classifies the page and reports the
        typed state instead of guessing.
        """
        waiter = getattr(adapter, "wait_for_chat_surface", None)
        if callable(waiter):
            await waiter(timeout_ms=ATTACH_CHAT_TIMEOUT_MS)

    async def _open_canonical_chat_once(self) -> PageState:
        """Open the canonical web deep link on the attached page and wait."""
        runner = self._runner
        assert runner is not None
        adapter = runner.page
        await adapter.open_canonical_chat(
            self.chat_id, timeout_ms=ATTACH_CHAT_TIMEOUT_MS
        )
        return await adapter.snapshot()

    async def ensure_session(self) -> None:
        session = self._session
        if (
            self._runner is not None
            and session is not None
            and session.is_alive()
        ):
            return
        if session is not None:
            # The bound page may be closed while the browser/context still
            # owns a live Telegram survivor.  Rebind before any close: closing
            # a persistent context here would destroy that survivor.
            try:
                await session.refresh_telegram_tabs()
            except Exception:
                pass
            if session.is_alive():
                if session.adapter is not None:
                    self._runner.page = session.adapter  # type: ignore[union-attr]
                return
        await self.close()
        await self._open()

    async def close(self) -> None:
        session = self._session
        self._session = None
        self._runner = None
        if session is not None:
            try:
                await session.close()
            except Exception:
                pass

    # -- state -------------------------------------------------------------

    async def probe(self) -> RuntimeProbe:
        phase = "launch" if self._runner is None else "snapshot"
        try:
            await self.ensure_session()
            assert self._runner is not None
            session = self._session
            if session is not None:
                # Tab set is live state: the owner can open/close tabs after
                # the session was created.  Refresh before deciding conflict.
                try:
                    await session.refresh_telegram_tabs()
                    self._tab_count = session.tab_count
                    self._tab_conflict = session.tab_conflict
                    if (
                        getattr(session, "adapter", None) is not None
                        and session.adapter is not self._runner.page
                    ):
                        self._runner.page = session.adapter
                except Exception:
                    # A transient DOM/closed-page error is reported by the
                    # normal transport path below; keep the last known count.
                    logger.debug("could not refresh Telegram tab state")
            if session is not None and getattr(session, "tab_conflict", False):
                return self._tab_conflict_probe("multiple_telegram_web_tabs")
            self._lifecycle = browser_auth.PAGE_LOADING
            state = await self._runner.page.snapshot()
            if (
                getattr(state, "tab_conflict", False)
                and not state.has_composer
            ):
                return self._tab_conflict_probe("telegram_reported_login_conflict")
        except (BrowserUnavailable, BrowserTransportUnavailable) as exc:
            recovered = await self._recover_once(phase)
            if recovered is not None:
                state = recovered
            else:
                failure = _transport_failure(exc, phase=phase)
                self.last_failure = failure.as_dict()
                logger.warning(
                    "browser transport is unavailable (%s/%s); not a logout",
                    failure.reason,
                    type(exc).__name__,
                )
                return self._probe_failure(
                    failure, lifecycle=self._connection_lifecycle()
                )
        except Exception as exc:
            if not is_transport_exception(exc):
                raise
            recovered = await self._recover_once(phase)
            if recovered is not None:
                state = recovered
            else:
                failure = _transport_failure(exc, phase=phase)
                self.last_failure = failure.as_dict()
                logger.warning(
                    "browser transport error (%s/%s); not a logout",
                    failure.reason,
                    type(exc).__name__,
                )
                return self._probe_failure(
                    failure, lifecycle=self._connection_lifecycle()
                )

        report = classify_auth(state)
        if report.state == browser_auth.UNKNOWN and self._runner is not None:
            # A fresh attach can land on the Telegram Web chat list: the hash
            # navigation is same-document and the client may not open the chat
            # by itself.  Actively open the mapped deep link once and wait,
            # then re-classify.  This is what makes auth-status recover after a
            # closed tab/browser restart without a manual click.
            try:
                state = await self._open_canonical_chat_once()
            except (BrowserUnavailable, BrowserTransportUnavailable) as exc:
                failure = _transport_failure(exc, phase="navigate")
                self.last_failure = failure.as_dict()
                logger.warning(
                    "canonical chat could not be opened (%s/%s); not a logout",
                    failure.reason,
                    type(exc).__name__,
                )
                return self._probe_failure(
                    failure, lifecycle=self._connection_lifecycle()
                )
            except Exception as exc:
                if not is_transport_exception(exc):
                    raise
                failure = _transport_failure(exc, phase="navigate")
                self.last_failure = failure.as_dict()
                logger.warning(
                    "canonical chat open failed (%s/%s); not a logout",
                    failure.reason,
                    type(exc).__name__,
                )
                return self._probe_failure(
                    failure, lifecycle=self._connection_lifecycle()
                )
            report = classify_auth(state)
        identity = await self._runner.read_identity()  # type: ignore[union-attr]
        verdict = compare_identity(identity)
        try:
            bot_raw = await self._runner.read_bot_identity()  # type: ignore[union-attr]
            bot_verdict: BotIdentityVerdict | None = compare_bot_identity(
                parse_bot_identity_payload(bot_raw)
            )
        except Exception:
            bot_verdict = None
        failure = classify_auth_failure(
            report, profile_was_persisted=self._profile_was_persisted
        )
        if failure is not None and failure.reason == UNKNOWN_STATE:
            # A page with no composer, no QR and no login form is still
            # loading (or its DOM changed).  It is not a logout; keep the
            # specific lifecycle and let the caller retry/reload.
            failure = BrowserFailure(
                reason=PAGE_LOADING,
                detail=report.reason,
                state=report.state,
                profile_persistence=report.profile_persistence,
                next_action=browser_auth.NEXT_WAIT_PAGE,
            )
            lifecycle = browser_auth.PAGE_LOADING
        elif report.state == browser_auth.AUTHENTICATED:
            lifecycle = browser_auth.AUTHENTICATED_LIFECYCLE
        elif report.state in {
            browser_auth.LOGIN_REQUIRED,
            browser_auth.SERVER_REVOKED,
            browser_auth.SECURITY_NOTICE,
        }:
            lifecycle = browser_auth.AUTH_REQUIRED
        else:
            lifecycle = browser_auth.PAGE_LOADING
        self._lifecycle = lifecycle
        self.last_failure = failure.as_dict() if failure else None
        return RuntimeProbe(
            state=report.state,
            reason=report.reason,
            profile_persistence=report.profile_persistence,
            identity=verdict,
            failure=failure,
            chat_title=state.chat_title,
            page_url=state.url,
            page_peer_id=state.peer_id,
            has_composer=state.has_composer,
            lifecycle=lifecycle,
            telegram_tab_count=self._tab_count,
            bot_identity=bot_verdict,
        )

    def _probe_persistence(self) -> str:
        return (
            browser_auth.PERSISTED_PROFILE
            if self._profile_was_persisted
            else browser_auth.PROFILE_UNKNOWN
        )

    def _tab_conflict_probe(self, detail: str) -> RuntimeProbe:
        """Report a tab/login conflict without ever calling it a logout."""
        self._lifecycle = browser_auth.TAB_CONFLICT
        failure = BrowserFailure(
            reason=TAB_CONFLICT,
            detail=detail,
            state=TAB_CONFLICT,
            profile_persistence=self._probe_persistence(),
            next_action=CLOSE_EXTRA_TABS,
        )
        self.last_failure = failure.as_dict()
        return self._probe_failure(
            failure,
            lifecycle=browser_auth.TAB_CONFLICT,
            state=TAB_CONFLICT,
        )

    def _connection_lifecycle(self) -> str:
        return (
            browser_auth.ATTACHMENT_LOST
            if self.config.mode == MODE_ATTACH
            else browser_auth.CONNECTION_LOST
        )

    def _probe_failure(
        self,
        failure: BrowserFailure,
        *,
        lifecycle: str | None = None,
        state: str | None = None,
    ) -> RuntimeProbe:
        return RuntimeProbe(
            state=state or TRANSPORT_UNAVAILABLE,
            reason=failure.reason,
            profile_persistence="unknown",
            identity=_empty_identity(),
            failure=failure,
            lifecycle=lifecycle or self._lifecycle,
            telegram_tab_count=self._tab_count,
        )

    async def _recover_once(self, phase: str) -> PageState | None:
        """Reopen a closed/crashed page/profile once before declaring failure."""
        try:
            await self.close()
            await self._open()
            assert self._runner is not None
            return await self._runner.page.snapshot()
        except Exception as exc:
            if not (
                isinstance(exc, (BrowserUnavailable, BrowserTransportUnavailable))
                or is_transport_exception(exc)
            ):
                raise
            return None

    def _raise_probe_failure(self, probe: RuntimeProbe) -> None:
        failure = probe.failure
        if failure is None:
            return
        if failure.reason == TAB_CONFLICT:
            raise BrowserTabConflict(
                "more than one Telegram Web tab is open in the durable "
                "profile; this is a tab conflict, not a logout. Keep one "
                "working tab and retry."
            )
        if failure.reason in {
            PAGE_LOADING,
            CONNECTION_LOST,
            ATTACHMENT_LOST,
        }:
            raise BrowserTransportUnavailable(
                "the Telegram Web transport is not ready (page loading or "
                "connection/attachment lost); this is not a logout"
            )
        if failure.reason == PROFILE_MISSING:
            raise BrowserProfileMissing(
                "no durable browser profile sign-in yet; run the visible "
                "runner once and sign in manually"
            )
        if failure.reason == NOT_SIGNED_IN:
            if failure.detail == SERVER_REVOKED:
                raise BrowserSessionRevoked(
                    "Telegram Web reported an explicit revoked/unregistered "
                    "session; sign in again manually in the visible window"
                )
            raise BrowserNotSignedIn(
                "the durable profile exists but Telegram Web shows a login "
                "screen; sign in manually in the visible window"
            )
        if failure.reason == TRANSPORT_UNAVAILABLE:
            raise BrowserTransportUnavailable(
                "the browser transport is unavailable; this is not a logout "
                "and no profile/session was changed"
            )
        if failure.reason in {BROWSER_NOT_RUNNING, FOREIGN_ORIGIN}:
            raise BrowserAttachError(
                "the attached Telegram Web browser is not usable; start the "
                "prepared Chrome shortcut and retry (no browser was launched)",
                reason=failure.reason,
                next_action=failure.next_action or NEXT_START_SHORTCUT,
            )
        if failure.reason == SECURITY_NOTICE:
            raise BrowserUiError(
                "Telegram Web shows a security notice, which is not a logout; "
                "dismiss it and verify the composer"
            )
        if failure.reason == DOM_CHANGED:
            raise BrowserUiError(
                "Telegram Web DOM is not recognizable; the account/profile was "
                "not reset"
            )
        if failure.reason in {
            CHROMIUM_MISSING,
            "page_closed",
            "web_loading",
            "transient_network",
            "profile_corrupted",
        }:
            raise BrowserTransportUnavailable(
                "the browser transport is temporarily unavailable; this is "
                "not a logout and the profile is never cleared automatically"
            )
        raise BrowserUiError("Telegram Web is not recognizable as a chat")

    async def _ensure_ready(
        self, *, require_identity: bool
    ) -> tuple[BrowserRunner, RuntimeProbe]:
        probe = await self.probe()
        if probe.failure is not None:
            self._raise_probe_failure(probe)
        if require_identity:
            require_verified(probe.identity)
        runner = self._runner
        assert runner is not None
        await self._ensure_chat(probe)
        return runner, probe

    async def _ensure_chat(self, probe: RuntimeProbe) -> None:
        if self._chat_surface_ready(
            title=probe.chat_title,
            has_composer=probe.has_composer,
        ):
            return
        # A wrong/absent chat surface means the durable window moved or is
        # showing the chat list while the old header is still in the DOM.
        # Only the canonical chat may be opened; the adapter enforces the URL
        # guard.  Waiting for the composer keeps `messages` from returning a
        # false empty list.
        runner = self._runner
        if runner is None:
            raise BrowserUnavailable("browser transport is not opened")
        await runner.open()
        if await self._wait_for_composer_surface(runner):
            return
        # Web K can keep an empty center pane after a hash-only navigation even
        # though the URL is canonical.  One explicit reload is the documented
        # recovery (setting the hash and reloading) before failing typed.
        reload_page = getattr(runner.page, "reload", None)
        if callable(reload_page):
            await reload_page()
            if await self._wait_for_composer_surface(runner):
                return
        raise BrowserUiError(
            "the canonical test chat is not open (the page is showing the "
            "chat list); no history was read"
        )

    async def _wait_for_composer_surface(self, runner: Any) -> bool:
        deadline = self.clock() + CHAT_SURFACE_TIMEOUT_MS / 1000.0
        while True:
            state = await runner.page.snapshot()
            if self._chat_surface_ready(
                title=state.chat_title,
                has_composer=state.has_composer,
            ):
                return True
            remaining = deadline - self.clock()
            if remaining <= 0:
                return False
            await asyncio.sleep(min(CHAT_SURFACE_POLL_S, remaining))

    def _chat_surface_ready(
        self,
        *,
        title: str | None,
        has_composer: bool,
    ) -> bool:
        lines = (title or "").strip().splitlines()
        if not lines or lines[0].strip() != TEST_CHAT_TITLE:
            return False
        # The URL hash is set by navigation before the chat pane renders, so a
        # matching peer id alone still produced an empty DOM read right after
        # recovery.  A visible composer is the only positive proof that the
        # center pane really shows the chat.
        return bool(has_composer)

    # -- reporting ---------------------------------------------------------

    def _cached_state(self) -> tuple[str, str, str]:
        runner = self._runner
        report = runner.authentication if runner is not None else None
        if report is None:
            return "not_checked", "", "unknown"
        return report.state, report.reason, report.profile_persistence

    async def status(self) -> dict[str, Any]:
        probe: RuntimeProbe | None = None
        try:
            probe = await self.probe()
        except Exception:
            probe = None
        if probe is not None:
            state = probe.state
            reason = probe.reason
            persistence = probe.profile_persistence
            identity = probe.identity
            lifecycle = probe.lifecycle
            tab_count = probe.telegram_tab_count
            bot_identity = probe.bot_identity
            last_failure = (
                probe.failure.as_dict() if probe.failure else None
            )
        else:
            state, reason, persistence = self._cached_state()
            identity = _empty_identity()
            lifecycle = self._lifecycle
            tab_count = self._tab_count
            bot_identity = None
            last_failure = self.last_failure
        return {
            "runner": {
                "pid": os.getpid(),
                "protocol": PROTOCOL_VERSION,
                "transport": "browser",
                "uptime_s": round(self.clock() - self._started_at, 1),
            },
            "browser": {
                "mode": self.config.mode,
                "cdp": self.config.cdp_url,
                "page_url": probe.page_url if probe is not None else None,
                "page_peer_id": (
                    probe.page_peer_id if probe is not None else None
                ),
                "state": state,
                "lifecycle": (
                    probe.lifecycle if probe is not None else self._lifecycle
                ),
                "telegram_tab_count": (
                    probe.telegram_tab_count
                    if probe is not None
                    else self._tab_count
                ),
                "tab_conflict": bool(
                    probe is not None and probe.lifecycle == browser_auth.TAB_CONFLICT
                ),
                "reason": reason,
                "profile_persistence": persistence,
                "profile_present": self.profile_dir.exists(),
                "playwright_available": _playwright_available(),
                "launch": (
                    self.config.launch.as_dict()
                    if self.config.mode == MODE_LAUNCH
                    else None
                ),
                "identity": identity.as_dict(),
                "bot_identity": (
                    probe.bot_identity.as_dict()
                    if probe is not None and probe.bot_identity is not None
                    else None
                ),
                "last_failure": last_failure,
            },
            "canonical_chat": {"id": self.chat_id, "title": TEST_CHAT_TITLE},
        }

    async def auth_status(self) -> dict[str, Any]:
        probe = await self.probe()
        page_authenticated = probe.authenticated
        return {
            "authorized": bool(page_authenticated and probe.identity.verified),
            "page_authenticated": page_authenticated,
            "state": probe.state,
            "lifecycle": probe.lifecycle,
            "telegram_tab_count": probe.telegram_tab_count,
            "tab_conflict": probe.lifecycle == browser_auth.TAB_CONFLICT,
            "reason": probe.reason,
            "transport": "browser",
            "mode": self.config.mode,
            "cdp": self.config.cdp_url,
            "page_url": probe.page_url,
            "page_peer_id": probe.page_peer_id,
            "launch": (
                self.config.launch.as_dict()
                if self.config.mode == MODE_LAUNCH
                else None
            ),
            "profile_persistence": probe.profile_persistence,
            "profile_present": self.profile_dir.exists(),
            "identity": probe.identity.as_dict(),
            "bot_identity": (
                probe.bot_identity.as_dict()
                if probe.bot_identity is not None else None
            ),
            "failure": probe.failure.as_dict() if probe.failure else None,
            "next_action": (
                probe.failure.next_action
                if probe.failure
                else browser_auth.NEXT_READY
            ),
        }

    async def probe_report(self) -> dict[str, Any]:
        probe = await self.probe()
        payload = probe.as_dict()
        payload["mode"] = self.config.mode
        payload["cdp"] = self.config.cdp_url
        payload["profile_present"] = self.profile_dir.exists()
        payload["playwright_available"] = _playwright_available()
        payload["launch"] = (
            self.config.launch.as_dict()
            if self.config.mode == MODE_LAUNCH
            else None
        )
        return payload

    # -- operation dispatch ------------------------------------------------

    async def execute(
        self,
        op: str,
        args: dict[str, Any],
        *,
        request_id: str | None = None,
        signature: str | None = None,
        fingerprint: str | None = None,
        parts: list[dict[str, Any]] | None = None,
    ) -> Any:
        if op not in ALLOWED_OPS:
            if op in RETIRED_OPS:
                raise TransportRetired(
                    f"operation {op!r} is retired; the runner has no login flow "
                    "and no generic navigation"
                )
            raise ProtocolError(f"op {op!r} is not allowed")
        if request_id and op in MUTATING_OPS:
            self.replay.require_available()
            if signature is None:
                signature = request_signature(op, args)
            if fingerprint is None:
                fingerprint = request_fingerprint(
                    op, args, self.config.uploads_dir
                )
            if op not in {SEND, REPLY}:
                record = self.replay.reservation(request_id)
                if record is not None:
                    stored_signature = record.get("signature")
                    stored_fingerprint = record.get("fingerprint")
                    if (
                        stored_signature is not None
                        and stored_signature != signature
                    ) or (
                        stored_fingerprint is not None
                        and stored_fingerprint != fingerprint
                    ):
                        raise ProtocolError(
                            "request_id was reused with a different payload"
                        )
                    raise BrowserUnknownEffect(
                        "the previous operation outcome is unknown; the effect "
                        "was not repeated"
                    )
        if op in {PING, STATUS}:
            return {"pong": True} if op == PING else await self.status()
        if op == AUTH_STATUS:
            return await self.auth_status()
        if op == DIAGNOSE:
            return await self._diagnose()
        if op == MESSAGES:
            return await self._messages(args)
        if op == WAIT:
            return await self._wait(args)
        if op == DELIVERY:
            return await self._delivery(args)
        if op == MEMBER_STATE:
            raise BrowserUiError(
                "member permissions are not available through Telegram Web"
            )
        if op == SEND:
            return await self._send(
                args, reply=False, request_id=request_id,
                signature=signature, fingerprint=fingerprint, parts=parts,
            )
        if op == REPLY:
            return await self._send(
                args, reply=True, request_id=request_id,
                signature=signature, fingerprint=fingerprint, parts=parts,
            )
        if op == UPLOAD:
            return self._upload(args)
        if op == CLICK:
            return await self._click(
                args, request_id=request_id, signature=signature,
                fingerprint=fingerprint, parts=parts,
            )
        if op == VOTE:
            return await self._vote(
                args, request_id=request_id, signature=signature,
                fingerprint=fingerprint, parts=parts,
            )
        if op == RETRACT:
            return await self._retract(
                args, request_id=request_id, signature=signature,
                fingerprint=fingerprint, parts=parts,
            )
        if op == SCENARIO:
            return await self._scenario(
                args, request_id=request_id, signature=signature,
                fingerprint=fingerprint, parts=parts,
            )
        if op == CLEANUP:
            return await self._cleanup(
                args, request_id=request_id, signature=signature,
                fingerprint=fingerprint, parts=parts,
            )
        if op == SCREENSHOT:
            return await self._screenshot(args)
        raise ProtocolError(f"op {op!r} is not implemented by the browser runner")

    async def _diagnose(self) -> dict[str, Any]:
        probe = await self.probe()
        payload = probe.as_dict()
        payload.update({
            "transport": "browser",
            "mode": self.config.mode,
            "cdp": self.config.cdp_url,
            "profile_present": self.profile_dir.exists(),
            "playwright_available": _playwright_available(),
            "launch": (
                self.config.launch.as_dict()
                if self.config.mode == MODE_LAUNCH
                else None
            ),
            "note": (
                "The browser runner never resets, clears or deletes the durable "
                "profile; a login screen is not proof of server-side "
                "revocation, and a network error is never a logout. In attach "
                "mode the browser is started outside the gateway by the "
                "prepared shortcut; the runner only connects to a loopback CDP "
                "endpoint and never launches a fallback browser."
            ),
        })
        return payload

    async def _messages(self, args: dict[str, Any]) -> Any:
        runner, _ = await self._ensure_ready(require_identity=False)
        records = await runner.get_messages(
            limit=args.get("limit"),
            ids=args.get("ids"),
            search=args.get("search"),
        )
        return self._records(records)

    async def _wait(self, args: dict[str, Any]) -> Any:
        runner, _ = await self._ensure_ready(require_identity=False)
        record = await runner.wait_for_message(
            query=args.get("query"),
            timeout=args["timeout"],
            limit=args["limit"],
            since_id=args.get("since_id"),
            from_self=args.get("from_self"),
        )
        return record.as_dict()

    async def _require_bot_target(
        self,
        runner: BrowserRunner,
        *,
        text: str | None = None,
        record: Any = None,
    ) -> None:
        """Verify the canonical bot by numeric id when the action targets it.

        A normal chat message that does not mention the bot needs no bot
        identity.  A command addressing ``@PERMsoc_bot`` or a click/vote on a
        bot message is refused unless the numeric id (and username) matches.
        """
        sender_id = getattr(record, "sender_id", None) if record is not None else None
        if sender_id is not None:
            if int(sender_id) != int(TEST_BOT_ID):
                raise BrowserBotIdentityMismatch(
                    "the message sender is not the canonical Adminbot numeric "
                    "id; the action is refused"
                )
            # The message's own data-peer-id is already authoritative.
            return
        mention = f"@{TEST_BOT_USERNAME}".casefold()
        if record is None and (
            not text or mention not in str(text).casefold()
        ):
            return
        await runner.require_bot_identity()

    async def _send(
        self,
        args: dict[str, Any],
        *,
        reply: bool,
        request_id: str | None = None,
        signature: str | None = None,
        fingerprint: str | None = None,
        parts: list[dict[str, Any]] | None = None,
    ) -> Any:
        if request_id:
            self.replay.require_available()
        runner, _ = await self._ensure_ready(require_identity=True)
        await self._require_bot_target(
            runner, text=args.get("text") or args.get("caption")
        )
        kind = args["kind"]
        if kind not in {"text", "photo", "album"}:
            raise BrowserUiError(
                f"the browser runner does not send {kind}; use text, photo or "
                "album"
            )
        if args.get("parse_mode") is not None:
            raise BrowserUiError("parse_mode is not supported by Telegram Web")
        if args.get("link_preview") is not None:
            raise BrowserUiError("link_preview is not supported by Telegram Web")
        caption = args.get("caption")
        message_id = args.get("message_id") if reply else args.get("reply_to")
        if reply and kind == "album":
            raise ProtocolError("replies do not support albums")
        if request_id and signature is None:
            signature = request_signature(
                REPLY if reply else SEND, args
            )

        # A retry of the same logical request whose effect was never observed
        # must reconcile the page, never repeat the send.  A different payload
        # under the same id is rejected before any effect.  The reservation is
        # checked before any artifact read so a consumed upload can still be
        # reconciled.
        record = self.replay.reservation(request_id) if request_id else None
        if record is not None:
            stored_signature = record.get("signature")
            stored_fingerprint = record.get("fingerprint")
            if stored_signature is not None and stored_signature != signature:
                raise ProtocolError(
                    "request_id was reused with a different payload"
                )
            if fingerprint is None:
                fingerprint = stored_fingerprint
            if (
                stored_fingerprint is not None
                and fingerprint is not None
                and stored_fingerprint != fingerprint
            ):
                raise ProtocolError(
                    "request_id was reused with a different payload"
                )
            if stored_signature is None or stored_fingerprint is None:
                raise BrowserUnknownEffect(
                    "a legacy reservation has an unknown outcome; the message "
                    "was not resent"
                )
            binding = verify_media_parts(
                record.get("parts"), REPLY if reply else SEND, args
            )
            if binding == "mismatch":
                raise ProtocolError(
                    "request_id was reused with a different payload"
                )
            if binding != "match":
                raise ProtocolError(
                    "request_id media binding is incomplete; use a new "
                    "request id"
                )
            return await self._resolve_pending_text_send(record, request_id)
        if request_id and (fingerprint is None or parts is None):
            bound_fingerprint, parts = request_binding(
                REPLY if reply else SEND, args, self.config.uploads_dir
            )
            if fingerprint is None:
                fingerprint = bound_fingerprint

        if kind == "album":
            paths = [
                self._resolve_upload(path) for path in args["paths"]
            ]
            self._reserve_effect(
                request_id,
                signature,
                fingerprint,
                parts,
                "send",
                {
                    "kind": "album",
                    "paths": list(paths),
                    "caption": caption,
                    "message_id": message_id,
                },
            )
            if request_id:
                self._uploads_by_request[request_id] = list(paths)
            try:
                result = await runner.send_album(
                    paths, caption=caption, reply_to=message_id
                )
            except Exception as exc:  # noqa: BLE001 - mark unknown, re-raise
                self._mark_unknown_effect(exc)
                raise
            finally:
                if not request_id:
                    for path in paths:
                        self._drop_upload(path)
            return self._records(result)
        if kind == "photo":
            path = self._resolve_upload(args["path"])
            self._reserve_effect(
                request_id,
                signature,
                fingerprint,
                parts,
                "send",
                {
                    "kind": "photo",
                    "path": path,
                    "caption": caption,
                    "message_id": message_id,
                },
            )
            if request_id:
                self._uploads_by_request[request_id] = [path]
            try:
                if reply:
                    result = await runner.reply_to(
                        message_id, photo=path, caption=caption
                    )
                else:
                    result = await runner.send_photo(
                        path, caption=caption, reply_to=message_id
                    )
            except Exception as exc:  # noqa: BLE001 - mark unknown, re-raise
                self._mark_unknown_effect(exc)
                raise
            finally:
                if not request_id:
                    self._drop_upload(path)
            return self._record(result)

        text = args["text"]
        records = await runner.get_messages(limit=50)
        baseline = max(
            [
                record.message_id or 0 for record in records
                if isinstance(record.raw, dict) and record.raw.get("out")
            ]
            or [0]
        )
        # Record the baseline durably *before* the effect so a runner restart
        # between Enter and the response can reconcile instead of resending.
        self._reserve_effect(
            request_id,
            signature,
            fingerprint,
            parts,
            "send",
            {
                "kind": "text",
                "text": text,
                "message_id": message_id,
                "reply": bool(reply),
                "baseline": baseline,
            },
        )
        try:
            if reply:
                result = await runner.reply_to(message_id, text=text)
            else:
                result = await runner.send_text(text, reply_to=message_id)
        except Exception as exc:  # noqa: BLE001 - mark unknown, re-raise
            self._mark_unknown_effect(exc)
            raise
        return self._record(result)

    def _reserve_effect(
        self,
        request_id: str | None,
        signature: str | None,
        fingerprint: str | None,
        parts: list[dict[str, Any]] | None,
        op: str,
        meta: dict[str, Any],
    ) -> None:
        if not request_id:
            return
        if signature is None or fingerprint is None:
            raise BrowserReservationError(
                "cannot durably reserve an effect without a payload signature"
            )
        self.replay.reserve(
            request_id, signature, fingerprint, op, meta, parts
        )

    def settle_request(self, request_id: str) -> None:
        """Release staged inputs only after a durably recorded completion."""
        uploads = self._uploads_by_request.pop(request_id, [])
        for path in uploads:
            self._drop_upload(path)

    @staticmethod
    def _mark_unknown_effect(exc: BaseException) -> None:
        # The Enter/click may have reached Telegram even though the DOM read
        # failed.  The durable reservation makes the retry reconcile or report
        # uncertainty instead of repeating an ambiguous real effect.
        setattr(exc, "unknown_effect", True)

    async def _resolve_pending_text_send(
        self, record: dict[str, Any], request_id: str | None
    ) -> Any:
        reservation = record.get("reservation") or {}
        if reservation.get("kind") != "text":
            raise BrowserUnknownEffect(
                "the previous media send outcome is unknown; the message was "
                "not resent"
            )
        text = reservation.get("text")
        baseline = reservation.get("baseline")
        reply_to = reservation.get("message_id")
        reply_flag = reservation.get("reply")
        if (
            not isinstance(text, str)
            or not text
            or not isinstance(reply_flag, bool)
            or not _valid_int(baseline, minimum=0)
            or (reply_to is not None and not _valid_int(reply_to, minimum=1))
            or (reply_flag and reply_to is None)
        ):
            raise BrowserUnknownEffect(
                "the previous send reservation is incomplete or not bound to "
                "the requested reply target; the message was not resent"
            )
        found = await self.reconcile_text_send(
            str(text),
            baseline,
            reply_to=reply_to,
            request_id=request_id,
        )
        if found is None:
            raise BrowserUnknownEffect(
                "the previous send outcome is unknown or ambiguous; the "
                "message was not resent. Verify the chat and retry with a new "
                "request id only after confirming the message is absent"
            )
        return self._record(found)

    async def reconcile_text_send(
        self,
        text: str,
        baseline: int,
        *,
        reply_to: int | None = None,
        request_id: str | None = None,
    ) -> Any:
        """Return the one own message that can be safely attributed to a send.

        A single same-text bubble is not enough: another independent request
        may have produced it.  Message ids claimed by completed requests are
        excluded, any competing pending text reservation makes the result
        ambiguous, and a reply must show its own reply target.  When the
        effect cannot be attributed, return ``None`` (honest unknown).
        """
        runner = self._runner
        if runner is None:
            return None
        competing = [
            reservation
            for reservation in self.replay.pending_text_reservations(
                exclude_request_id=request_id
            )
            if reservation.get("text") == text
        ]
        if competing:
            return None
        claimed = self.replay.claimed_message_ids(
            exclude_request_id=request_id
        )
        try:
            records = await runner.get_messages(limit=50)
        except Exception:
            return None
        candidates: list[Any] = []
        for record in records:
            message_id = record.message_id or 0
            if message_id <= baseline:
                continue
            if message_id in claimed:
                continue
            if not isinstance(record.raw, dict) or not record.raw.get("out"):
                continue
            if record.chat_id not in (None, TEST_CHAT_ID):
                continue
            if record.media_kind != "text" or (record.text or "") != text:
                continue
            recorded_reply = record.raw.get("replyTo")
            if recorded_reply is None:
                recorded_reply = record.raw.get("reply_to_message_id")
            if recorded_reply is None:
                recorded_reply = record.raw.get("reply_to")
            if reply_to is not None:
                if recorded_reply != reply_to:
                    continue
            elif recorded_reply not in (None, 0):
                continue
            candidates.append(record)
        if len(candidates) != 1:
            return None
        return candidates[0]

    def _upload(self, args: dict[str, Any]) -> dict[str, Any]:
        path = self._resolve_upload(args["path"])
        try:
            size = Path(path).stat().st_size
        except OSError as exc:
            raise ProtocolError("staged upload is not readable") from exc
        return {"path": path, "size": size, "staged": True}

    async def _click(
        self,
        args: dict[str, Any],
        *,
        request_id: str | None = None,
        signature: str | None = None,
        fingerprint: str | None = None,
        parts: list[dict[str, Any]] | None = None,
    ) -> Any:
        runner, _ = await self._ensure_ready(require_identity=True)
        record = await runner.get_message(int(args["message_id"]))
        await self._require_bot_target(runner, record=record)
        if request_id:
            signature = signature or request_signature(CLICK, args)
            fingerprint = fingerprint or request_fingerprint(
                CLICK, args, self.config.uploads_dir
            )
            if parts is None:
                parts = []
        self._reserve_effect(
            request_id,
            signature,
            fingerprint,
            parts,
            "click",
            {
                "message_id": args["message_id"],
                "button_index": args["button_index"],
                "button_text": args.get("button_text"),
            },
        )
        try:
            return await runner.click_inline_button(
                args["message_id"],
                args["button_index"],
                button_text=args.get("button_text"),
            )
        except Exception as exc:  # noqa: BLE001 - mark unknown, re-raise
            self._mark_unknown_effect(exc)
            raise

    async def _vote(
        self,
        args: dict[str, Any],
        *,
        request_id: str | None = None,
        signature: str | None = None,
        fingerprint: str | None = None,
        parts: list[dict[str, Any]] | None = None,
    ) -> Any:
        runner, _ = await self._ensure_ready(require_identity=True)
        record = await runner.get_message(int(args["message_id"]))
        await self._require_bot_target(runner, record=record)
        if request_id:
            signature = signature or request_signature(VOTE, args)
            fingerprint = fingerprint or request_fingerprint(
                VOTE, args, self.config.uploads_dir
            )
            if parts is None:
                parts = []
        self._reserve_effect(
            request_id,
            signature,
            fingerprint,
            parts,
            "vote",
            {
                "message_id": args["message_id"],
                "options": list(args["options"]),
            },
        )
        try:
            return await runner.vote_poll(args["message_id"], args["options"])
        except Exception as exc:  # noqa: BLE001 - mark unknown, re-raise
            self._mark_unknown_effect(exc)
            raise

    async def _retract(
        self,
        args: dict[str, Any],
        *,
        request_id: str | None = None,
        signature: str | None = None,
        fingerprint: str | None = None,
        parts: list[dict[str, Any]] | None = None,
    ) -> Any:
        runner, _ = await self._ensure_ready(require_identity=True)
        if request_id:
            signature = signature or request_signature(RETRACT, args)
            fingerprint = fingerprint or request_fingerprint(
                RETRACT, args, self.config.uploads_dir
            )
            if parts is None:
                parts = []
        self._reserve_effect(
            request_id,
            signature,
            fingerprint,
            parts,
            "retract",
            {"message_id": args["message_id"]},
        )
        try:
            return await runner.retract_vote(args["message_id"])
        except Exception as exc:  # noqa: BLE001 - mark unknown, re-raise
            self._mark_unknown_effect(exc)
            raise

    async def _scenario(
        self,
        args: dict[str, Any],
        *,
        request_id: str | None = None,
        signature: str | None = None,
        fingerprint: str | None = None,
        parts: list[dict[str, Any]] | None = None,
    ) -> Any:
        spec = args["spec"]
        # Guard before auth so a forbidden capability is a typed safety error,
        # not a generic not_signed_in/diagnostic failure.
        assert_scenario_allowed(spec)
        runner, _ = await self._ensure_ready(require_identity=True)
        if request_id:
            signature = signature or request_signature(SCENARIO, args)
            fingerprint = fingerprint or request_fingerprint(
                SCENARIO, args, self.config.uploads_dir
            )
            if parts is None:
                parts = []
        # A scenario is a bundle of external effects.  It is reserved as one
        # non-resumable effect: a crash/restart must not rerun already executed
        # sends/clicks/votes, and an unknown outcome is reported as such.
        self._reserve_effect(
            request_id, signature, fingerprint, parts, "scenario",
            {"kind": "scenario"},
        )
        try:
            result = (await run_scenario_spec(runner, spec)).as_dict()
        except Exception as exc:  # noqa: BLE001 - mark unknown, re-raise
            self._mark_unknown_effect(exc)
            raise
        finally:
            returned = await self._return_to_chat(runner)
        result["returned_to_chat"] = returned
        if not returned:
            result["ok"] = False
            result["return_error"] = "could not return to the allowed test chat"
        return result

    async def _return_to_chat(self, runner: BrowserRunner) -> bool:
        try:
            state = await runner.page.snapshot()
            title = (state.chat_title or "").strip().splitlines()
            if title and title[0].strip() == TEST_CHAT_TITLE:
                return True
        except Exception:
            pass
        try:
            await runner.open()
            return True
        except Exception:
            return False

    async def _cleanup(
        self,
        args: dict[str, Any],
        *,
        request_id: str | None = None,
        signature: str | None = None,
        fingerprint: str | None = None,
        parts: list[dict[str, Any]] | None = None,
    ) -> Any:
        runner, _ = await self._ensure_ready(require_identity=True)
        # Resolve the id set explicitly so cleanup does not depend on which
        # bubbles happen to be in the current viewport: `--ids` is used as
        # given, `--last` reads the newest own ids from the loaded window.
        full_wipe = bool(args.get("full_wipe", False))
        if "ids" in args:
            ids = [int(value) for value in args["ids"]]
        else:
            ids = await runner.own_message_ids(args["last"])
        if request_id:
            signature = signature or request_signature(CLEANUP, args)
            fingerprint = fingerprint or request_fingerprint(
                CLEANUP, args, self.config.uploads_dir
            )
            if parts is None:
                parts = []
        self._reserve_effect(
            request_id,
            signature,
            fingerprint,
            parts,
            "cleanup",
            {
                "ids": list(ids),
                "last": args.get("last"),
                "full_wipe": full_wipe,
                "request_args": dict(args),
            },
        )
        try:
            outcome = await runner.delete_own_messages(
                ids, full_wipe=full_wipe
            )
        except Exception as exc:  # noqa: BLE001 - mark unknown, re-raise
            self._mark_unknown_effect(exc)
            raise
        return outcome.as_dict()


    async def _screenshot(self, args: dict[str, Any]) -> Any:
        runner, _ = await self._ensure_ready(require_identity=False)
        path = await runner.capture_failure_screenshot(args["label"])
        if not path:
            raise BrowserUiError("screenshot could not be written")
        return {
            "path": path,
            "chat_title": runner.chat_title,
            "transport": "browser",
            "authenticated": True,
        }

    async def _delivery(self, args: dict[str, Any]) -> dict[str, Any]:
        def read() -> dict[str, Any]:
            return {
                "chat_id": self.chat_id,
                "bot_outputs": self._bot_outputs(args),
                "media_assets": self._media_assets(args),
            }

        return await asyncio.to_thread(read)

    @staticmethod
    def _bot_outputs(args: dict[str, Any]) -> list[dict[str, Any]]:
        return read_bot_outputs(
            db_path=os.getenv("ADMINBOT_E2E_DB_PATH") or None,
            chat_id=TEST_CHAT_ID,
            tg_message_id=args.get("message_id"),
            correlation_id=args.get("correlation_id"),
            limit=args["limit"],
        )

    @staticmethod
    def _media_assets(args: dict[str, Any]) -> list[dict[str, Any]]:
        return read_media_assets(
            db_path=os.getenv("ADMINBOT_E2E_DB_PATH") or None,
            chat_id=TEST_CHAT_ID,
            tg_message_id=args.get("message_id"),
            limit=args["limit"],
        )

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _record(value: Any) -> Any:
        if isinstance(value, MessageRecord):
            return value.as_dict()
        return value

    @classmethod
    def _records(cls, values: Any) -> Any:
        if isinstance(values, (list, tuple)):
            return [cls._record(value) for value in values]
        return cls._record(values)

    def _resolve_upload(self, raw: str) -> str:
        path = Path(raw).expanduser()
        try:
            resolved = path.resolve()
        except OSError as exc:
            raise ProtocolError("upload path is not usable") from exc
        uploads = self.config.uploads_dir.resolve()
        if not _is_relative_to(resolved, uploads):
            raise SafetyError(
                "media must be staged under the runner uploads directory"
            )
        if not resolved.is_file():
            raise ProtocolError("staged upload does not exist")
        try:
            size = resolved.stat().st_size
        except OSError as exc:
            raise ProtocolError("staged upload is not readable") from exc
        if size > MAX_UPLOAD_BYTES:
            raise ProtocolError("staged upload is too large")
        return str(resolved)

    def _drop_upload(self, raw: str) -> None:
        try:
            path = Path(raw).resolve()
        except OSError:
            return
        if not _is_relative_to(path, self.config.uploads_dir.resolve()):
            return
        try:
            if path.is_file() and not path.is_symlink():
                path.unlink()
        except OSError:
            pass

    def prune_artifacts(self, older_than_hours: int) -> dict[str, Any]:
        cutoff = time.time() - max(1, int(older_than_hours)) * 3600
        removed_files = 0
        removed_bytes = 0
        for directory in (self.config.uploads_dir, self.config.screenshots_dir):
            if not directory.is_dir():
                continue
            for entry in directory.iterdir():
                try:
                    if entry.is_symlink() or not entry.is_file():
                        continue
                    stat = entry.stat()
                except OSError:
                    continue
                if stat.st_mtime >= cutoff:
                    continue
                try:
                    entry.unlink()
                except OSError:
                    continue
                removed_files += 1
                removed_bytes += int(stat.st_size)
        return {
            "removed_files": removed_files,
            "removed_bytes": removed_bytes,
            "older_than_hours": older_than_hours,
        }


def _playwright_available() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("playwright") is not None
    except Exception:
        return False


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Error mapping
# ---------------------------------------------------------------------------


def _safety_details(reason: str) -> dict[str, Any]:
    return {"reason": reason}


def map_error(exc: BaseException, op: str | None = None) -> tuple[
    str, str, bool, dict[str, Any] | None
]:
    """Map an exception to the existing protocol failure taxonomy.

    The protocol codes are unchanged (the CLI keeps its exit codes); the
    browser-specific ``not_signed_in``/``profile_missing``/
    ``transport_unavailable``/identity reasons are carried in ``details``.
    """
    if isinstance(exc, TransportRetired):
        return (
            TRANSPORT_RETIRED,
            str(exc),
            False,
            {"reason": "telethon_retired", "use": "browser_runner"},
        )
    if isinstance(exc, BrowserReplayUnavailable):
        return (
            UI_AUTOMATION_CODE,
            str(exc),
            False,
            {"reason": "ledger_unavailable", "effect_performed": False},
        )
    if isinstance(exc, BrowserReservationError):
        # The durable reservation could not be written, so the operation was
        # not started.  This is an honest failure with zero external effect.
        return (
            UI_AUTOMATION_CODE,
            str(exc),
            True,
            {"reason": "reservation_failed", "effect_performed": False},
        )
    if getattr(exc, "unknown_effect", False):
        # A send/click may have reached Telegram but its DOM result was not
        # observed.  The caller must reconcile before retrying.
        return (
            UI_AUTOMATION_CODE,
            str(exc) or "the operation outcome is unknown",
            False,
            {"reason": "unknown_effect"},
        )
    if isinstance(exc, ForbiddenAction):
        return SAFETY_ERROR, str(exc), False, _safety_details("forbidden_action")
    if isinstance(exc, ForbiddenNavigation):
        return (
            SAFETY_ERROR,
            str(exc),
            False,
            _safety_details("forbidden_navigation"),
        )
    if isinstance(exc, BrowserIdentityMismatch):
        return (
            SAFETY_ERROR,
            str(exc),
            False,
            _safety_details(WRONG_ACCOUNT),
        )
    if isinstance(exc, BrowserIdentityUnverified):
        return (
            NOT_AUTHORIZED,
            str(exc),
            False,
            _safety_details("identity_unverified"),
        )
    if isinstance(exc, BrowserProfileMissing):
        return (
            NOT_AUTHORIZED,
            str(exc),
            False,
            _safety_details(PROFILE_MISSING),
        )
    if isinstance(exc, BrowserNotSignedIn):
        return (
            NOT_AUTHORIZED,
            str(exc),
            False,
            _safety_details(NOT_SIGNED_IN),
        )
    if isinstance(exc, BrowserSessionRevoked):
        return (
            SESSION_REVOKED,
            str(exc),
            False,
            _safety_details(SERVER_REVOKED),
        )
    if isinstance(exc, BrowserAttachError):
        return (
            NETWORK_UNAVAILABLE,
            "the attached browser is not usable; start the prepared Chrome "
            "shortcut and retry (this is not a logout)",
            True,
            {
                "reason": exc.reason,
                "next_action": exc.next_action,
            },
        )
    if isinstance(exc, SafetyError):
        return SAFETY_ERROR, str(exc), False, None
    if isinstance(exc, ProtocolError):
        return BAD_REQUEST, str(exc), False, None
    if isinstance(exc, GatewayBusy):
        return BUSY, str(exc), True, getattr(exc, "details", None)
    if isinstance(exc, BrowserUnknownEffect):
        return (
            UI_AUTOMATION_CODE,
            str(exc),
            False,
            {"reason": "unknown_effect"},
        )
    if isinstance(exc, BrowserTransportUnavailable):
        return (
            NETWORK_UNAVAILABLE,
            "the browser transport is unavailable; this is not a logout",
            True,
            _safety_details(TRANSPORT_UNAVAILABLE),
        )
    if isinstance(exc, BrowserUnavailable):
        return (
            NETWORK_UNAVAILABLE,
            "the browser could not be opened; this is not a logout",
            True,
            _safety_details(TRANSPORT_UNAVAILABLE),
        )
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        failure = classify_transport_exception(
            exc, phase="snapshot", playwright_available=_playwright_available()
        )
        return (
            NETWORK_UNAVAILABLE,
            "the browser did not respond in time; this is not a logout",
            True,
            {"reason": failure.reason, "detail": failure.detail},
        )
    if isinstance(exc, PollRevoteNotAllowed):
        return (
            UI_AUTOMATION_CODE,
            str(exc),
            False,
            {"reason": exc.reason, "detail": exc.reason},
        )
    if isinstance(exc, BrowserUiError):
        return (
            UI_AUTOMATION_CODE,
            str(exc),
            False,
            _safety_details(UI_AUTOMATION_ERROR),
        )
    if isinstance(exc, WaitTimeout):
        return TIMEOUT, str(exc), True, None
    if isinstance(exc, ScenarioError):
        return BAD_REQUEST, str(exc), False, None
    if isinstance(exc, ChecksUnavailable):
        return ADMINBOT_ERROR, str(exc), False, None
    if isinstance(exc, ValueError):
        return BAD_REQUEST, str(exc), False, None
    if is_transport_exception(exc):
        failure = classify_transport_exception(
            exc, phase="snapshot", playwright_available=_playwright_available()
        )
        return (
            NETWORK_UNAVAILABLE,
            "browser transport error; this is not a logout",
            True,
            {"reason": failure.reason, "detail": failure.detail},
        )
    return INTERNAL_ERROR, "internal browser runner error", False, None


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class BrowserGatewayService:
    """Serialized protocol dispatcher around one durable browser runtime."""

    def __init__(
        self,
        config: BrowserGatewayConfig,
        runtime: BrowserRuntime,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ):
        self.config = config
        self.runtime = runtime
        self.chat_id = assert_allowed_chat(TEST_CHAT_ID)
        self.clock = clock
        self.sleep = sleep
        self._scenario = ScenarioLock(clock=clock)
        self._started_at = clock()
        self._active_ops = 0
        self._last_error: str | None = None
        # Retrying the exact same mutating request_id must not repeat a side
        # effect.  The ledger is durable and shared per replay path, so a
        # runner restart (and a second in-process service instance) keeps the
        # guarantee; an unobserved effect is retained for reconciliation.
        self._replay = getattr(runtime, "replay", None) or replay_store_for(None)
        self._op_lock = shared_service_lock(self._replay)

    async def dispatch_line(self, line: bytes | str) -> Response:
        try:
            request = decode_request_line(line)
        except ProtocolError as exc:
            return error_response(None, None, BAD_REQUEST, str(exc))
        return await self.dispatch_async(request)

    def _signature(self, request: Request) -> str | None:
        if request.op not in MUTATING_OPS or not request.request_id:
            return None
        return request_signature(request.op, request.args)

    def _fingerprint(self, request: Request) -> str | None:
        if request.op not in MUTATING_OPS or not request.request_id:
            return None
        return request_fingerprint(
            request.op, request.args, self.config.uploads_dir
        )

    def _binding(
        self, request: Request
    ) -> tuple[str, list[dict[str, Any]]]:
        return request_binding(
            request.op, request.args, self.config.uploads_dir
        )

    def _cached_response(
        self, request: Request, record: dict[str, Any]
    ) -> Response:
        cached = record.get("response") or {}
        cached_op = cached.get("op")
        if cached_op not in {None, request.op}:
            return error_response(
                request.op,
                request.request_id,
                BAD_REQUEST,
                "request_id was already used for a different operation",
            )
        return Response(
            ok=bool(cached.get("ok")),
            op=request.op,
            request_id=request.request_id,
            result=cached.get("result"),
            error=cached.get("error"),
            duration_ms=int(cached.get("duration_ms") or 0),
        )

    def _replay_decision(
        self,
        request: Request,
        signature: str | None,
        record: dict[str, Any],
    ) -> Response | None:
        """Completed replay / reservation guard for one logical request."""
        stored_signature = record.get("signature")
        state = record.get("state")
        if stored_signature is None:
            # A record from the short-lived pre-fingerprint candidate cannot
            # be safely bound to this payload.  A completed record must not
            # confirm a different request; an old reservation cannot be
            # reconciled and must not be re-executed.
            if state == "reserved":
                return error_response(
                    request.op,
                    request.request_id,
                    UI_AUTOMATION_CODE,
                    "a legacy reservation has an unknown outcome; it was not "
                    "repeated",
                    details={
                        "reason": "unknown_effect",
                        "effect_performed": "unknown",
                    },
                )
            return error_response(
                request.op,
                request.request_id,
                BAD_REQUEST,
                "request_id predates payload binding; use a new request id",
                details={
                    "reason": "request_id_unbound",
                    "effect_performed": False,
                },
            )
        if stored_signature != signature:
            # Same id with different text/media/reply target/options is not a
            # retry.  Reject before any effect; never confirm the old result.
            return error_response(
                request.op,
                request.request_id,
                BAD_REQUEST,
                "request_id was reused with a different payload",
                details={
                    "reason": "request_id_mismatch",
                    "effect_performed": False,
                },
            )
        stored_parts = record.get("parts")
        if not isinstance(stored_parts, list):
            return error_response(
                request.op,
                request.request_id,
                BAD_REQUEST,
                "request_id has no complete media binding; use a new request id",
                details={
                    "reason": "request_id_unbound",
                    "effect_performed": False,
                },
            )
        binding = verify_media_parts(
            stored_parts, request.op, request.args
        )
        if binding == "mismatch":
            return error_response(
                request.op,
                request.request_id,
                BAD_REQUEST,
                "request_id was reused with a different payload",
                details={
                    "reason": "request_id_mismatch",
                    "effect_performed": False,
                },
            )
        if binding != "match":
            return error_response(
                request.op,
                request.request_id,
                BAD_REQUEST,
                "request_id media binding is uncertain; use a new request id",
                details={
                    "reason": "request_id_unbound",
                    "effect_performed": False,
                },
            )
        if state == "completed":
            return self._cached_response(request, record)
        if state == "reserved":
            if request.op in {SEND, REPLY}:
                # The runtime reconciles the visible message before deciding.
                return None
            return error_response(
                request.op,
                request.request_id,
                UI_AUTOMATION_CODE,
                "the previous operation outcome is unknown; the effect was "
                "not repeated",
                details={
                    "reason": "unknown_effect",
                    "effect_performed": "unknown",
                },
            )
        return None

    async def dispatch_async(self, request: Request) -> Response:
        idempotent_key = (
            request.request_id if request.op in MUTATING_OPS else None
        )
        if idempotent_key and not self._replay.available:
            return error_response(
                request.op,
                request.request_id,
                UI_AUTOMATION_CODE,
                "the durable request ledger is unavailable; no effect was "
                "performed",
                details={
                    "reason": "ledger_unavailable",
                    "effect_performed": False,
                },
            )
        signature: str | None = None
        fingerprint: str | None = None
        parts: list[dict[str, Any]] | None = None
        if idempotent_key:
            signature = self._signature(request)
            record = self._replay.record(idempotent_key)
            if record is not None:
                decision = self._replay_decision(
                    request, signature, record
                )
                if decision is not None:
                    return decision
                fingerprint = record.get("fingerprint")
                parts = record.get("parts")
            else:
                try:
                    fingerprint, parts = self._binding(request)
                except Exception as exc:  # noqa: BLE001 - before effect
                    code, message, retryable, details = map_error(
                        exc, request.op
                    )
                    return error_response(
                        request.op,
                        request.request_id,
                        code,
                        message,
                        retryable=retryable,
                        details=details,
                    )
        started = time.perf_counter()
        op = request.op
        if op in MUTATING_OPS:
            assert_allowed_chat(self.chat_id)
            await self._wait_for_scenario_slot(request)
        elif op == LOCK_ACQUIRE:
            await self._wait_for_lock_free(request)

        async with self._op_lock:
            self._active_ops += 1
            ephemeral: str | None = None
            try:
                # Second check inside the serialization lock: two concurrent
                # copies of one request_id must not both execute.  The first
                # records its response before releasing the lock.
                if idempotent_key:
                    record = self._replay.record(idempotent_key)
                    if record is not None:
                        decision = self._replay_decision(
                            request, signature, record
                        )
                        if decision is not None:
                            return decision
                        fingerprint = record.get("fingerprint")
                        parts = record.get("parts")
                    elif fingerprint is None:
                        try:
                            fingerprint, parts = self._binding(request)
                        except Exception as exc:  # noqa: BLE001
                            code, message, retryable, details = map_error(
                                exc, op
                            )
                            return error_response(
                                op,
                                request.request_id,
                                code,
                                message,
                                retryable=retryable,
                                details=details,
                            )
                if op in MUTATING_OPS:
                    ephemeral = self._enter_scenario(request)
                try:
                    result = await self._dispatch_op(
                        request,
                        signature=signature,
                        fingerprint=fingerprint,
                        parts=parts,
                    )
                except Exception as exc:  # noqa: BLE001 - classified below
                    code, message, retryable, details = map_error(exc, op)
                    self._last_error = code
                    logger.warning(
                        "op failed op=%s request_id=%s code=%s error=%s",
                        op,
                        request.request_id,
                        code,
                        type(exc).__name__,
                    )
                    response = error_response(
                        op,
                        request.request_id,
                        code,
                        message,
                        retryable=retryable,
                        details=details,
                        duration_ms=int((time.perf_counter() - started) * 1000),
                    )
                    # Any unobserved effect (or an unpersisted reservation)
                    # must stay retryable for reconciliation and must not be
                    # cached as a completed response.  A definitive pre-effect
                    # error with no reservation may be replayed.
                    unknown_effect = (
                        bool(getattr(exc, "unknown_effect", False))
                        or isinstance(exc, BrowserReservationError)
                        or isinstance(exc, BrowserReplayUnavailable)
                    )
                    record = (
                        self._replay.record(idempotent_key)
                        if idempotent_key else None
                    )
                    reserved = bool(
                        record is not None
                        and record.get("state") == "reserved"
                    )
                    if (
                        idempotent_key
                        and not unknown_effect
                        and not reserved
                        and not retryable
                    ):
                        self._remember_idempotent(
                            idempotent_key, signature, fingerprint,
                            response, parts,
                        )
                    return response
                response = Response(
                    ok=True,
                    op=op,
                    request_id=request.request_id,
                    result=result,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
                if idempotent_key:
                    self._remember_idempotent(
                        idempotent_key, signature, fingerprint,
                        response, parts,
                    )
                return response
            finally:
                if ephemeral is not None:
                    self._scenario.release(ephemeral)
                self._active_ops -= 1

    def _remember_idempotent(
        self,
        request_id: str,
        signature: str | None,
        fingerprint: str | None,
        response: Response,
        parts: list[dict[str, Any]] | None = None,
    ) -> None:
        if signature is None or fingerprint is None:
            return
        try:
            saved = self._replay.complete(
                request_id, signature, fingerprint, response.as_dict(),
                parts,
            )
        except Exception:  # noqa: BLE001 - completion must not break delivery
            logger.exception("could not record the completed request")
            return
        if saved:
            settle = getattr(self.runtime, "settle_request", None)
            if callable(settle):
                settle(request_id)

    async def _dispatch_op(
        self,
        request: Request,
        *,
        signature: str | None = None,
        fingerprint: str | None = None,
        parts: list[dict[str, Any]] | None = None,
    ) -> Any:
        op = request.op
        args = request.args
        if op in {LOCK_STATUS}:
            return self._scenario.status()
        if op == LOCK_ACQUIRE:
            return self._lock_acquire(args, request)
        if op == LOCK_RELEASE:
            return self._lock_release(args)
        if op == ARTIFACTS_CLEANUP:
            return await asyncio.to_thread(
                self.runtime.prune_artifacts, args["older_than_hours"]
            )
        return await self.runtime.execute(
            op,
            args,
            request_id=request.request_id,
            signature=signature,
            fingerprint=fingerprint,
            parts=parts,
        )

    # -- scenario gate (same semantics as the gateway) ---------------------

    async def _wait_for_scenario_slot(self, request: Request) -> None:
        deadline = self.clock() + request.wait_seconds
        while True:
            self._scenario.expire()
            if self._scenario.owns(request.scenario_token):
                return
            if not self._scenario.held:
                return
            if self.clock() >= deadline:
                raise GatewayBusy(
                    "the canonical chat is owned by another scenario",
                    self._scenario.status(),
                )
            remaining = max(0.0, deadline - self.clock())
            await self.sleep(min(0.1, remaining))

    async def _wait_for_lock_free(self, request: Request) -> None:
        deadline = self.clock() + request.wait_seconds
        while True:
            self._scenario.expire()
            if not self._scenario.held:
                return
            if self.clock() >= deadline:
                raise GatewayBusy(
                    "a scenario lock is already held", self._scenario.status()
                )
            remaining = max(0.0, deadline - self.clock())
            await self.sleep(min(0.1, remaining))

    def _enter_scenario(self, request: Request) -> str | None:
        self._scenario.expire()
        if self._scenario.held and not self._scenario.owns(
            request.scenario_token
        ):
            raise GatewayBusy(
                "the canonical chat is owned by another scenario",
                self._scenario.status(),
            )
        if request.op == SCENARIO and not self._scenario.held:
            owner = request.owner or f"scenario:{request.request_id}"
            return self._scenario.acquire(owner, self.config.scenario_ttl)
        return None

    def _lock_acquire(
        self, args: dict[str, Any], request: Request
    ) -> dict[str, Any]:
        owner = args.get("owner") or request.owner or "anonymous"
        token = self._scenario.acquire(owner, args["ttl"])
        return {"token": token, "owner": owner, "expires_in": args["ttl"]}

    def _lock_release(self, args: dict[str, Any]) -> dict[str, Any]:
        if not self._scenario.release(args["token"]):
            raise ProtocolError("unknown or expired scenario lock token")
        return {"released": True}


# ---------------------------------------------------------------------------
# Server
# ---------------------------------------------------------------------------


async def _handle_client(
    service: BrowserGatewayService,
    config: BrowserGatewayConfig,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    try:
        try:
            line = await asyncio.wait_for(
                reader.readline(), config.handshake_timeout
            )
        except (asyncio.TimeoutError, ConnectionError, ValueError):
            return
        if not line:
            return
        if len(line) > MAX_LINE_BYTES:
            response = error_response(
                None, None, BAD_REQUEST, "request line is too large"
            )
        else:
            response = await service.dispatch_line(line)
        writer.write(response.encode())
        await writer.drain()
        logger.info(
            "request op=%s ok=%s duration_ms=%s",
            response.op,
            response.ok,
            response.duration_ms,
        )
    except Exception:
        logger.exception("connection handler failed")
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


def _install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass


def _is_address_in_use(exc: OSError) -> bool:
    if exc.errno in {errno.EADDRINUSE, 10048}:
        return True
    return getattr(exc, "winerror", None) == 10048


async def _start_tcp_server(
    service: BrowserGatewayService, config: BrowserGatewayConfig
) -> tuple[asyncio.AbstractServer, bool]:
    """Bind the configured loopback port, else a free one.

    A port held by an unrelated local process is not an error: the runner
    selects a free ephemeral loopback port and publishes it, so the owner never
    has to free a port or juggle environment variables.
    """

    def handler(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> Awaitable[None]:
        return _handle_client(service, config, reader, writer)

    try:
        server = await asyncio.start_server(
            handler,
            host=config.tcp_host,
            port=config.tcp_port,
            limit=MAX_LINE_BYTES,
        )
        return server, False
    except OSError as exc:
        if not config.tcp_port or not _is_address_in_use(exc):
            raise
        logger.warning(
            "loopback port %s:%s is already in use; binding a free loopback "
            "port instead",
            config.tcp_host,
            config.tcp_port,
        )
    server = await asyncio.start_server(
        handler,
        host=config.tcp_host,
        port=0,
        limit=MAX_LINE_BYTES,
    )
    return server, True


def _bound_tcp_address(
    server: asyncio.AbstractServer, config: BrowserGatewayConfig
) -> tuple[str, int]:
    host = config.tcp_host or "127.0.0.1"
    port = int(config.tcp_port or 0)
    if server.sockets:
        sockname = server.sockets[0].getsockname()
        if sockname:
            host = str(sockname[0] or host)
            port = int(sockname[1])
    return host, port


def _startup_payload(
    config: BrowserGatewayConfig,
    runtime: Any,
    *,
    endpoint: str,
    port_fallback: bool,
    endpoint_published: bool,
    identity_payload: dict[str, Any] | None,
    page_url: str | None = None,
    page_peer_id: int | None = None,
) -> dict[str, Any]:
    """The one-line JSON a starting runner prints, including its launch mode.

    ``launch`` reports the effective channel/executable so the live state is
    observable; it holds no credentials and no profile path.  ``mode``/``cdp``
    say whether the browser was launched or attached, and ``page_url`` is the
    selected Telegram Web page (query/fragment already stripped).
    """
    startup_state = runtime._cached_state()[0]
    if startup_state == "not_checked" and getattr(runtime, "last_failure", None):
        # Attach failed before a runner existed: report the same honest
        # transport state as status instead of pretending "not checked".
        startup_state = TRANSPORT_UNAVAILABLE
    return {
        "ok": True,
        "runner": "browser",
        "mode": config.mode,
        "cdp": config.cdp_url,
        "page_url": page_url,
        "page_peer_id": page_peer_id,
        "endpoint": endpoint,
        "port_fallback": port_fallback,
        "endpoint_published": endpoint_published,
        "profile_persistence": (
            "persisted" if runtime._profile_was_persisted else "fresh"
        ),
        "launch": (
            config.launch.as_dict() if config.mode == MODE_LAUNCH else None
        ),
        "state": startup_state,
        "last_failure": getattr(runtime, "last_failure", None),
        "identity": identity_payload,
        "hint": (
            "Owner: sign in manually once in the visible browser window. "
            "Agents: use `python -m tools.telegram_e2e.gateway_cli "
            "--mode local ...`; the runner publishes its loopback endpoint "
            "and the CLI discovers it (no port juggling)."
        ),
    }


async def serve(config: BrowserGatewayConfig) -> int:
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    lock = ProcessLock(config.lock_path)
    if not lock.acquire():
        logger.error(
            "another browser runner already owns %s", config.lock_path
        )
        return 1

    endpoint_file = config.endpoint_file or endpoint_file_path()
    # We hold the single-owner lock, so a publication found now belongs to a
    # process that no longer owns the profile (a force-killed runner leaves it
    # behind).  Remove it before binding: otherwise a fresh start or a CLI can
    # chase a dead port until the new endpoint is written.
    if clear_endpoint(endpoint_file):
        logger.info("cleared a stale published runner endpoint")

    for directory in (
        E2E_HOME / CONFIG_SUBDIR,
        E2E_HOME / LOGS_SUBDIR,
        E2E_HOME / TEMP_SUBDIR,
        E2E_HOME / STATE_SUBDIR,
        config.uploads_dir,
        config.screenshots_dir,
    ):
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

    runtime = BrowserRuntime(config)
    try:
        await runtime.start()
    except Exception as exc:  # noqa: BLE001 - fail closed with a typed reason
        logger.error("browser runtime could not start (%s)", type(exc).__name__)
        lock.release()
        return 1

    service = BrowserGatewayService(config, runtime)
    server: asyncio.AbstractServer | None = None
    published: RunnerEndpoint | None = None
    port_fallback = False
    endpoint_published = False
    try:
        if config.socket_path is not None:
            if not hasattr(asyncio, "start_unix_server"):
                logger.error("Unix sockets are not supported on this platform")
                return 1
            config.socket_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                if config.socket_path.exists() or config.socket_path.is_symlink():
                    config.socket_path.unlink()
            except OSError:
                pass
            server = await asyncio.start_unix_server(
                lambda r, w: _handle_client(service, config, r, w),
                path=str(config.socket_path),
                limit=MAX_LINE_BYTES,
            )
            if os.name == "posix":
                try:
                    os.chmod(config.socket_path, 0o660)
                except OSError:
                    pass
            endpoint = config.endpoint
        else:
            server, port_fallback = await _start_tcp_server(service, config)
            host, port = _bound_tcp_address(server, config)
            published = RunnerEndpoint(host, port, os.getpid())
            endpoint = published.label
            try:
                write_endpoint(published, endpoint_file)
                endpoint_published = True
            except OSError as exc:
                logger.warning(
                    "could not publish the runner endpoint (%s); agents must "
                    "pass --tcp %s:%s explicitly",
                    type(exc).__name__,
                    host,
                    port,
                )
        identity_payload: dict[str, Any] | None = None
        page_url: str | None = None
        page_peer_id: int | None = None
        if runtime._runner is not None:
            try:
                probe = await runtime.probe()
                identity_payload = probe.identity.as_dict()
                page_url = probe.page_url
                page_peer_id = probe.page_peer_id
            except Exception:
                identity_payload = None
        startup = _startup_payload(
            config,
            runtime,
            endpoint=endpoint,
            port_fallback=port_fallback,
            endpoint_published=endpoint_published,
            identity_payload=identity_payload,
            page_url=page_url,
            page_peer_id=page_peer_id,
        )
        print(json.dumps(startup, ensure_ascii=False), flush=True)
        logger.info(
            "browser runner listening endpoint=%s pid=%s port_fallback=%s",
            endpoint,
            os.getpid(),
            port_fallback,
        )
        stop = asyncio.Event()
        _install_signal_handlers(stop)
        await stop.wait()
        return 0
    finally:
        if server is not None:
            server.close()
            try:
                await server.wait_closed()
            except Exception:
                pass
        await runtime.close()
        if published is not None:
            clear_endpoint(endpoint_file, endpoint=published)
        if os.name == "posix" and config.socket_path is not None:
            try:
                config.socket_path.unlink()
            except OSError:
                pass
        lock.release()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.telegram_e2e.browser_gateway",
        description=(
            "Standalone durable Telegram Web runner for Adminbot «Тестовая»"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def common(target: argparse.ArgumentParser) -> None:
        target.add_argument("--profile", default=None)
        target.add_argument("--headless", action="store_true")
        target.add_argument("--log-level", default="INFO")

    serve_parser = sub.add_parser(
        "serve", help="run the long-lived visible browser runner"
    )
    common(serve_parser)
    serve_parser.add_argument(
        "--tcp", default=None,
        help=(
            "preferred loopback host:port (default 127.0.0.1:8799 or "
            "ADMINBOT_E2E_TCP); a busy port falls back to a free loopback port"
        ),
    )
    serve_parser.add_argument(
        "--socket", default=None, help="Unix socket path instead of TCP"
    )
    serve_parser.add_argument("--uploads", default=None)

    check = sub.add_parser(
        "check", help="open the profile once and report auth + identity"
    )
    common(check)
    check.add_argument("--uploads", default=None)
    return parser


def _runner_client(config: BrowserGatewayConfig) -> GatewayClient:
    if config.socket_path is not None:
        return GatewayClient(
            mode="local",
            local_socket=config.socket_path,
            timeout=10.0,
        )
    # A live runner may have fallen back to another loopback port; its
    # publication is the authoritative endpoint while the lock is held.
    published = read_endpoint(config.endpoint_file or endpoint_file_path())
    if published is not None:
        return GatewayClient(
            mode="local",
            tcp_host=published.host,
            tcp_port=published.port,
            timeout=10.0,
        )
    return GatewayClient(
        mode="local",
        tcp_host=config.tcp_host,
        tcp_port=config.tcp_port,
        timeout=10.0,
    )


def _exit_for_status(result: dict[str, Any]) -> int:
    identity = result.get("identity") or {}
    if result.get("authorized") and identity.get("verified"):
        return 0
    if result.get("authorized") or result.get("page_authenticated"):
        return 2
    state = result.get("state")
    if state == browser_auth.SERVER_REVOKED:
        return 4
    if state in {PROFILE_MISSING, NOT_SIGNED_IN, browser_auth.LOGIN_REQUIRED}:
        return 3
    if state == TRANSPORT_UNAVAILABLE:
        return 5
    return 5


def _run_check(config: BrowserGatewayConfig) -> int:
    lock = ProcessLock(config.lock_path)
    if not lock.acquire():
        # Never launch a second Chromium on a profile owned by a live runner.
        try:
            client = _runner_client(config)
            try:
                response = client.request(AUTH_STATUS, {})
            finally:
                client.close()
        except Exception as exc:
            payload = {
                "ok": False,
                "error": {
                    "code": BUSY,
                    "message": (
                        "a runner already owns the profile and its local IPC "
                        "did not answer; use `gateway_cli --mode local "
                        "auth-status`"
                    ),
                    "details": {"reason": "runner_active"},
                },
                "exception": type(exc).__name__,
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 6
        payload = response.as_dict()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        if not response.ok:
            return 3 if (response.error or {}).get("code") == NOT_AUTHORIZED else 5
        return _exit_for_status(response.result or {})

    async def run() -> int:
        runtime = BrowserRuntime(config)
        try:
            await runtime.start()
            report = await runtime.probe_report()
        finally:
            await runtime.close()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return _exit_for_status(report)

    try:
        return asyncio.run(run())
    finally:
        lock.release()


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        config = resolve_config(args)
        if args.command == "serve":
            return asyncio.run(serve(config))
        if args.command == "check":
            return _run_check(config)
    except (
        ProtocolError,
        SafetyError,
        BrowserAttachConfigError,
        BrowserLaunchConfigError,
        ValueError,
    ) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return 5
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
