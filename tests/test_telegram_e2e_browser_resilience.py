"""Focused contracts for the Telegram E2E browser resilience amendment.

These tests are dependency-light: they validate the authoritative registry,
the variant-aware web URL mapping, strict bot identity, the deterministic
lifecycle vocabulary and the loopback viewer launch arguments.  They do not
start Chromium or touch Telegram.
"""
from pathlib import Path

import pytest

from config import test_environment as env
from tools.telegram_e2e import browser_auth
from tools.telegram_e2e.browser_identity import (
    BotIdentity,
    BotIdentityVerdict,
    MISMATCH,
    UNVERIFIED,
    compare_bot_identity,
    require_bot_verified,
)
from tools.telegram_e2e.errors import (
    BrowserBotIdentityMismatch,
    BrowserBotIdentityUnverified,
    BrowserTabConflict,
)
from tools.telegram_e2e.live_viewer import _chromium_command
from tools.telegram_e2e.telegram_web import (
    chat_url,
    chat_url_candidates,
    is_canonical_chat_url,
    parse_dom_messages,
    web_peer_id,
)


def test_variant_aware_web_mapping_is_explicit_and_verified_for_a():
    assert env.TEST_CHAT_WEB_URL_IDS["a"] == env.TEST_CHAT_ID
    assert env.TEST_CHAT_WEB_URL_IDS["k"] == env.TEST_CHAT_WEB_PEER_ID
    assert web_peer_id(env.TEST_CHAT_ID, "a") == env.TEST_CHAT_ID
    assert web_peer_id(env.TEST_CHAT_ID, "k") == env.TEST_CHAT_WEB_PEER_ID
    assert chat_url(env.TEST_CHAT_ID, "a") == (
        f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}"
    )
    candidates = chat_url_candidates(env.TEST_CHAT_ID, "k")
    assert len(candidates) == 2
    assert candidates[0].endswith(f"#{env.TEST_CHAT_WEB_PEER_ID}")
    assert candidates[1].endswith(f"#{env.TEST_CHAT_ID}")


def test_only_explicit_canonical_hashes_are_accepted():
    assert is_canonical_chat_url(
        f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}"
    )
    assert is_canonical_chat_url(
        f"https://web.telegram.org/k/#{env.TEST_CHAT_WEB_PEER_ID}"
    )
    assert not is_canonical_chat_url("https://web.telegram.org/a/#999")
    assert not is_canonical_chat_url("https://example.com/a/#1")


def test_bot_identity_requires_numeric_id_and_username():
    ok = compare_bot_identity(
        BotIdentity(env.TEST_BOT_ID, env.TEST_BOT_USERNAME, "tt-global-state")
    )
    assert ok.verified is True
    assert ok.reason == "verified"
    require_bot_verified(ok)

    username_only = compare_bot_identity(
        BotIdentity(None, env.TEST_BOT_USERNAME, "dom-peer-id")
    )
    assert username_only.verified is False
    assert username_only.reason == UNVERIFIED

    wrong_id = compare_bot_identity(
        BotIdentity(env.TEST_BOT_ID + 1, env.TEST_BOT_USERNAME, "dom-peer-id")
    )
    assert wrong_id.verified is False
    assert wrong_id.reason == MISMATCH

    wrong_name = compare_bot_identity(
        BotIdentity(env.TEST_BOT_ID, "rudenko_math", "dom-peer-id")
    )
    assert wrong_name.verified is False
    assert wrong_name.reason == MISMATCH

    with pytest.raises(BrowserBotIdentityUnverified):
        require_bot_verified(username_only)
    with pytest.raises(BrowserBotIdentityMismatch):
        require_bot_verified(wrong_id)


def test_lifecycle_vocabulary_is_distinct_and_tab_conflict_is_not_logout():
    states = {
        browser_auth.BROWSER_STARTING,
        browser_auth.PAGE_LOADING,
        browser_auth.CONNECTION_LOST,
        browser_auth.TAB_CONFLICT,
        browser_auth.ATTACHMENT_LOST,
        browser_auth.AUTH_REQUIRED,
        browser_auth.AUTHENTICATED_LIFECYCLE,
    }
    assert len(states) == 7
    assert browser_auth.TAB_CONFLICT != browser_auth.AUTH_REQUIRED
    assert BrowserTabConflict.reason == "tab_conflict"
    assert BrowserTabConflict.next_action == "close_extra_telegram_web_tabs"


def test_dom_message_sender_id_is_kept_for_bot_checks():
    records = parse_dom_messages([
        {"id": 10, "own": False, "text": "/shop@PERMsoc_bot",
         "buttons": 2, "senderId": env.TEST_BOT_ID},
        {"id": 11, "own": True, "text": "ok", "buttons": 0,
         "senderId": None},
    ])
    assert records[0]["senderId"] == env.TEST_BOT_ID
    assert records[1]["senderId"] is None


def test_viewer_launch_is_headless_loopback_and_profile_bound(tmp_path):
    profile = tmp_path / "profile"
    args = _chromium_command(
        executable="/usr/bin/chromium",
        profile=profile,
        cdp_port=9222,
        viewer_port=8791,
    )
    assert "--headless=new" in args
    assert "--no-sandbox" in args
    assert f"--user-data-dir={profile}" in args
    assert "--remote-debugging-address=127.0.0.1" in args
    assert "--remote-debugging-port=9222" in args
    assert "--remote-allow-origins=http://127.0.0.1:8791" in args
    assert f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}" in args


# ---------------------------------------------------------------------------
# Resilience corrections (independent review findings R1-R4)
# ---------------------------------------------------------------------------

import asyncio
import os
import signal
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from tools.telegram_e2e import live_viewer
from tools.telegram_e2e.browser import (
    BrowserRunner,
    BrowserSession,
    BrowserTarget,
    MODE_PERSISTENT,
)
from tools.telegram_e2e.browser_gateway import (
    BrowserGatewayConfig,
    BrowserGatewayService,
    BrowserReplayStore,
    BrowserReservationError,
    BrowserReplayUnavailable,
    BrowserRuntime,
    replay_store_for,
    request_fingerprint,
    request_signature,
)
from tools.telegram_e2e.errors import (
    BrowserUiError,
    BrowserUnknownEffect,
    ProtocolError,
)
from tools.telegram_e2e.gateway_client import GatewayClient
from tools.telegram_e2e.protocol import (
    CLICK,
    CLEANUP,
    REPLY,
    RETRACT,
    SCENARIO,
    SEND,
    VOTE,
    Request,
    Response,
    decode_request_line,
)
from tools.telegram_e2e.runner import MessageRecord
from tools.telegram_e2e.telegram_web import detect_tab_conflict


def _record(
    message_id,
    text,
    *,
    out=True,
    reply_to=None,
    media="text",
    chat_id=env.TEST_CHAT_ID,
    sender_id=None,
):
    return MessageRecord(
        message_id=message_id,
        date=None,
        media_kind=media,
        text=text,
        sender_id=sender_id,
        chat_id=chat_id,
        raw={"out": out, "replyTo": reply_to},
    )


def _config(tmp_path, replay_path=None):
    return BrowserGatewayConfig(
        profile_dir=tmp_path / "profile",
        uploads_dir=tmp_path / "uploads",
        screenshots_dir=tmp_path / "screens",
        lock_path=tmp_path / "runner.lock",
        replay_path=replay_path or (tmp_path / "replay.json"),
    )


class _FakeSendRunner:
    def __init__(self, records=None):
        self.records = list(records or [])
        self.sent = []
        self.actions = []
        self.own_ids = None
        self.cleanup_raises = False

    async def get_messages(self, limit: int = 50):
        return list(self.records)

    async def get_message(self, message_id):
        for record in self.records:
            if record.message_id == message_id:
                return record
        raise BrowserUiError("message not visible")

    def _next_record(self, text, reply_to=None):
        next_id = max([r.message_id or 0 for r in self.records] + [0]) + 1
        record = _record(next_id, text, reply_to=reply_to)
        self.records.append(record)
        return record

    async def send_text(self, text, reply_to=None):
        self.sent.append(("text", text, reply_to))
        return self._next_record(text, reply_to)

    async def reply_to(self, message_id, text=None, photo=None, caption=None):
        self.sent.append(("reply", message_id, text))
        return self._next_record(text or "", message_id)

    async def send_photo(self, path, caption=None, reply_to=None):
        self.sent.append(("photo", str(path), caption, reply_to))
        return self._next_record(caption or "[photo]", reply_to)

    async def send_album(self, paths, caption=None, reply_to=None):
        self.sent.append(("album", tuple(str(p) for p in paths), caption))
        return [self._next_record(caption or "[album]", reply_to)]

    async def own_message_ids(self, last):
        if self.own_ids is not None:
            return list(self.own_ids)
        return list(range(1, int(last) + 1))

    async def delete_own_messages(self, ids, full_wipe=False):
        self.actions.append(("cleanup", list(ids), full_wipe))
        if self.cleanup_raises:
            raise BrowserUiError("post-cleanup read failed")
        return SimpleNamespace(as_dict=lambda: {
            "deleted": list(ids), "full_wipe": full_wipe,
        })

    async def click_inline_button(self, message_id, index, button_text=None):
        self.actions.append(("click", message_id, index, button_text))
        raise BrowserUiError("post-click read failed")

    async def vote_poll(self, message_id, options):
        self.actions.append(("vote", message_id, list(options)))
        raise BrowserUiError("post-vote read failed")

    async def retract_vote(self, message_id):
        self.actions.append(("retract", message_id))
        raise BrowserUiError("post-retract read failed")

def _runtime_stub(tmp_path, runner, replay=None) -> BrowserRuntime:
    runtime = object.__new__(BrowserRuntime)
    runtime.config = SimpleNamespace(uploads_dir=tmp_path / "uploads")
    runtime.replay = replay or BrowserReplayStore(tmp_path / "replay.json")
    runtime._runner = runner
    runtime._uploads_by_request = {}

    async def ensure_ready(*, require_identity):
        return runner, None

    async def require_bot_target(*args, **kwargs):
        return None

    async def return_to_chat(*args, **kwargs):
        return True

    runtime._ensure_ready = ensure_ready
    runtime._require_bot_target = require_bot_target
    runtime._return_to_chat = return_to_chat
    runtime._record = lambda value: (
        value.as_dict() if isinstance(value, MessageRecord) else value
    )
    runtime._records = lambda values: [
        value.as_dict() if isinstance(value, MessageRecord) else value
        for value in values
    ]
    return runtime


def test_probe_reports_verified_bot_identity_from_runner():
    from tools.telegram_e2e.browser_auth import PageState
    from tools.telegram_e2e.browser_identity import BotIdentity, WebIdentity

    class _Page:
        async def snapshot(self):
            return PageState(
                url=f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}",
                has_composer=True,
                chat_title=env.TEST_CHAT_TITLE,
                peer_id=env.TEST_CHAT_ID,
            )

    class _Runner:
        page = _Page()

        async def read_identity(self):
            return WebIdentity(9191771888, None, "user_auth")

        async def read_bot_identity(self):
            # BrowserRunner returns an already parsed BotIdentity; the probe
            # must compare it directly instead of parsing it a second time.
            return BotIdentity(
                env.TEST_BOT_ID, env.TEST_BOT_USERNAME, "tt-global-state"
            )

    runtime = object.__new__(BrowserRuntime)
    runtime._runner = _Runner()
    runtime._session = None
    runtime._lifecycle = browser_auth.AUTHENTICATED
    runtime._tab_count = 1
    runtime._tab_conflict = False
    runtime._profile_was_persisted = True
    runtime.last_failure = None

    async def ensure_session():
        return None

    runtime.ensure_session = ensure_session
    probe = asyncio.run(runtime.probe())
    assert probe.identity.verified is True
    assert probe.bot_identity is not None
    assert probe.bot_identity.verified is True
    assert probe.bot_identity.bot_id_matches is True
    assert probe.bot_identity.username_matches is True


def _fp(tmp_path, op, args):
    return request_fingerprint(op, args, tmp_path / "uploads")


def _sig(op, args):
    return request_signature(op, args)


# ---------------------------------------------------------------------------
# R1 / R2.1 / R2.2 — real send branch, durable reservation, payload binding
# ---------------------------------------------------------------------------


def test_send_text_branch_reserves_before_effect_and_has_no_runtime_attr(
    tmp_path,
):
    runner = _FakeSendRunner()
    runtime = _runtime_stub(tmp_path, runner)
    result = asyncio.run(
        runtime._send(
            {"kind": "text", "text": "привет"},
            reply=False,
            request_id="req-1",
        )
    )
    assert result["text"] == "привет"
    assert runner.sent == [("text", "привет", None)]
    record = runtime.replay.reservation("req-1")
    assert record is not None and record["state"] == "reserved"
    assert record["reservation"]["text"] == "привет"
    assert record["reservation"]["baseline"] == 0


def test_reservation_persistence_failure_has_zero_external_effect(tmp_path):
    runner = _FakeSendRunner()
    runtime = _runtime_stub(tmp_path, runner)
    runtime.replay._save = lambda: False
    with pytest.raises(BrowserReservationError):
        asyncio.run(
            runtime._send(
                {"kind": "text", "text": "never"},
                reply=False,
                request_id="req-fail",
            )
        )
    assert runner.sent == []
    assert runtime.replay.reservation("req-fail") is None


def test_completion_persistence_failure_keeps_prior_reservation(tmp_path):
    path = tmp_path / "replay.json"
    store = BrowserReplayStore(path)
    fp = _fp(tmp_path, SEND, {"kind": "text", "text": "x"})
    sig = _sig(SEND, {"kind": "text", "text": "x"})
    store.reserve(
        "r-1",
        sig,
        fp,
        "send",
        {"kind": "text", "text": "x", "baseline": 0,
         "message_id": None, "reply": False},
        [],
    )
    store._save = lambda: False
    assert store.complete(
        "r-1",
        sig,
        fp,
        {"ok": True, "op": "send", "request_id": "r-1", "result": {"message_id": 3}},
        [],
    ) is False
    reloaded = BrowserReplayStore(path)
    assert reloaded.reservation("r-1") is not None
    assert reloaded.completed("r-1") is None


def test_idempotency_is_not_evicted_at_old_count_boundaries(tmp_path):
    store = BrowserReplayStore(None)
    for index in range(700):
        store.requests[f"id-{index}"] = {
            "state": "completed",
            "fingerprint": f"fp-{index}",
            "op": "send",
            "reservation": None,
            "response": {"result": {"message_id": index + 1}},
        }
    for index in range(200):
        store.requests[f"pending-{index}"] = {
            "state": "reserved",
            "fingerprint": f"fp-{index}",
            "op": "send",
            "reservation": {"kind": "text", "text": "x"},
            "response": None,
        }
    assert store.completed("id-0") is not None
    assert store.reservation("pending-0") is not None
    assert len(store.requests) == 900


def test_payload_fingerprint_binds_text_reply_target_and_media(tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    first = uploads / "a.bin"
    second = uploads / "b.bin"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    base = {"kind": "text", "text": "hi"}
    assert _fp(tmp_path, SEND, base) == _fp(tmp_path, SEND, dict(base))
    assert _sig(SEND, base) == _sig(
        SEND, {"kind": "text", "text": "hi", "reply_to": None}
    )
    assert _fp(tmp_path, SEND, base) != _fp(
        tmp_path, SEND, {"kind": "text", "text": "hi!"}
    )
    assert _fp(tmp_path, SEND, base) != _fp(
        tmp_path, SEND, {"kind": "text", "text": "hi", "reply_to": 9}
    )
    photo_a = {"kind": "photo", "path": str(first)}
    photo_b = {"kind": "photo", "path": str(second)}
    assert _fp(tmp_path, SEND, photo_a) != _fp(tmp_path, SEND, photo_b)


def test_concurrent_same_request_id_executes_once(tmp_path):
    class CountingRuntime:
        def __init__(self, path):
            self.replay = BrowserReplayStore(path)
            self.calls = 0
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def execute(self, op, args, *, request_id=None, signature=None, fingerprint=None, parts=None):
            self.calls += 1
            self.started.set()
            await self.release.wait()
            return {"op": op, "request_id": request_id}

        def prune_artifacts(self, hours):
            return {}

    async def scenario():
        runtime = CountingRuntime(tmp_path / "replay.json")
        service = BrowserGatewayService(_config(tmp_path), runtime)
        request = Request(
            op=SEND,
            args={"kind": "text", "text": "once"},
            request_id="shared-request",
        )
        first = asyncio.create_task(service.dispatch_async(request))
        await runtime.started.wait()
        second = asyncio.create_task(service.dispatch_async(request))
        await asyncio.sleep(0)
        runtime.release.set()
        responses = await asyncio.gather(first, second)
        return runtime, responses

    runtime, responses = asyncio.run(scenario())
    assert runtime.calls == 1
    assert responses[0].ok and responses[1].ok
    assert responses[0].result == responses[1].result


def test_completed_response_and_store_survive_runner_restart(tmp_path):
    class ImmediateRuntime:
        def __init__(self, path):
            self.replay = replay_store_for(path)
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None, fingerprint=None, parts=None):
            self.calls += 1
            return {"op": op, "request_id": request_id, "text": args.get("text")}

        def prune_artifacts(self, hours):
            return {}

    path = tmp_path / "replay.json"
    config = _config(tmp_path, path)
    request = Request(
        op=SEND,
        args={"kind": "text", "text": "durable"},
        request_id="restart-request",
    )

    async def first_run():
        runtime = ImmediateRuntime(path)
        return await BrowserGatewayService(config, runtime).dispatch_async(request)

    first = asyncio.run(first_run())
    assert first.ok

    async def second_run():
        runtime = ImmediateRuntime(path)
        response = await BrowserGatewayService(config, runtime).dispatch_async(request)
        return runtime, response

    runtime, second = asyncio.run(second_run())
    assert runtime.calls == 0
    assert second.result == first.result
    assert replay_store_for(path) is runtime.replay


def test_same_id_different_payload_is_rejected_before_effect(tmp_path):
    class CountingRuntime:
        def __init__(self):
            self.replay = replay_store_for(tmp_path / "replay.json")
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None, fingerprint=None, parts=None):
            self.calls += 1
            return {"op": op, "text": args.get("text")}

        def prune_artifacts(self, hours):
            return {}

    runtime = CountingRuntime()
    service = BrowserGatewayService(_config(tmp_path), runtime)
    first = asyncio.run(
        service.dispatch_async(
            Request(
                op=SEND,
                args={"kind": "text", "text": "first"},
                request_id="same-id",
            )
        )
    )
    second = asyncio.run(
        service.dispatch_async(
            Request(
                op=SEND,
                args={"kind": "text", "text": "second"},
                request_id="same-id",
            )
        )
    )
    assert first.ok
    assert second.ok is False
    assert second.error["details"]["reason"] == "request_id_mismatch"
    assert runtime.calls == 1


def test_pending_payload_mismatch_is_rejected_without_resend(tmp_path):
    runner = _FakeSendRunner()
    runtime = _runtime_stub(tmp_path, runner)
    fp = _fp(tmp_path, SEND, {"kind": "text", "text": "original"})
    runtime.replay.reserve(
        "pending-mismatch",
        _sig(SEND, {"kind": "text", "text": "original"}),
        fp,
        "send",
        {"kind": "text", "text": "original", "message_id": None,
         "reply": False, "baseline": 0},
        [],
    )
    with pytest.raises(Exception) as info:
        asyncio.run(
            runtime._send(
                {"kind": "text", "text": "different"},
                reply=False,
                request_id="pending-mismatch",
            )
        )
    assert "different payload" in str(info.value)
    assert runner.sent == []


# ---------------------------------------------------------------------------
# R2.3 — safe send reconciliation (no false confirmation)
# ---------------------------------------------------------------------------


def test_pending_text_send_reconciles_only_one_unclaimed_match(tmp_path):
    runner = _FakeSendRunner([_record(1, "hi")])
    runtime = _runtime_stub(tmp_path, runner)
    fp = _fp(tmp_path, SEND, {"kind": "text", "text": "hi"})
    runtime.replay.reserve(
        "p-ok",
        _sig(SEND, {"kind": "text", "text": "hi"}),
        fp,
        "send",
        {"kind": "text", "text": "hi", "message_id": None,
         "reply": False, "baseline": 0},
        [],
    )
    result = asyncio.run(
        runtime._send(
            {"kind": "text", "text": "hi"}, reply=False, request_id="p-ok"
        )
    )
    assert result["message_id"] == 1
    assert runner.sent == []


def test_pending_reply_is_not_confirmed_by_independent_same_text_send(
    tmp_path,
):
    runner = _FakeSendRunner([_record(5, "ok", reply_to=None)])
    runtime = _runtime_stub(tmp_path, runner)
    fp = _fp(tmp_path, REPLY, {"kind": "text", "text": "ok", "message_id": 10})
    runtime.replay.reserve(
        "p-reply",
        _sig(REPLY, {"kind": "text", "text": "ok", "message_id": 10}),
        fp,
        "reply",
        {"kind": "text", "text": "ok", "message_id": 10,
         "reply": True, "baseline": 0},
        [],
    )
    with pytest.raises(BrowserUnknownEffect):
        asyncio.run(
            runtime._send(
                {"kind": "text", "text": "ok", "message_id": 10},
                reply=True,
                request_id="p-reply",
            )
        )
    assert runner.sent == []


def test_pending_reply_accepts_proven_reply_target(tmp_path):
    runner = _FakeSendRunner([_record(7, "ok", reply_to=10)])
    runtime = _runtime_stub(tmp_path, runner)
    fp = _fp(tmp_path, REPLY, {"kind": "text", "text": "ok", "message_id": 10})
    runtime.replay.reserve(
        "p-reply-ok",
        _sig(REPLY, {"kind": "text", "text": "ok", "message_id": 10}),
        fp,
        "reply",
        {"kind": "text", "text": "ok", "message_id": 10,
         "reply": True, "baseline": 0},
        [],
    )
    result = asyncio.run(
        runtime._send(
            {"kind": "text", "text": "ok", "message_id": 10},
            reply=True,
            request_id="p-reply-ok",
        )
    )
    assert result["message_id"] == 7
    assert runner.sent == []


def test_claimed_competing_send_makes_reconciliation_unknown(tmp_path):
    runner = _FakeSendRunner([_record(6, "same")])
    runtime = _runtime_stub(tmp_path, runner)
    # Another completed request already owns message 6.
    other_fp = _fp(tmp_path, SEND, {"kind": "text", "text": "same"})
    runtime.replay.requests["other"] = {
        "state": "completed",
        "fingerprint": other_fp,
        "op": "send",
        "reservation": None,
        "response": {
            "ok": True, "op": "send", "request_id": "other",
            "result": {"message_id": 6},
        },
    }
    fp = _fp(tmp_path, SEND, {"kind": "text", "text": "same"})
    runtime.replay.reserve(
        "pending",
        _sig(SEND, {"kind": "text", "text": "same"}),
        fp,
        "send",
        {"kind": "text", "text": "same", "message_id": None,
         "reply": False, "baseline": 0},
        [],
    )
    with pytest.raises(BrowserUnknownEffect):
        asyncio.run(
            runtime._send(
                {"kind": "text", "text": "same"},
                reply=False,
                request_id="pending",
            )
        )
    assert runner.sent == []


def test_two_independent_requests_with_identical_text_both_send(tmp_path):
    runner = _FakeSendRunner()
    runtime = _runtime_stub(tmp_path, runner)
    asyncio.run(
        runtime._send({"kind": "text", "text": "same"}, reply=False,
                      request_id="first")
    )
    asyncio.run(
        runtime._send({"kind": "text", "text": "same"}, reply=False,
                      request_id="second")
    )
    assert [entry[1] for entry in runner.sent] == ["same", "same"]


# ---------------------------------------------------------------------------
# R2.4 — click/vote/scenario/cleanup reservation at every effect boundary
# ---------------------------------------------------------------------------


def test_click_reservation_prevents_retry_after_partial_effect(tmp_path):
    runner = _FakeSendRunner([_record(4, "btn", sender_id=env.TEST_BOT_ID)])
    runtime = _runtime_stub(tmp_path, runner)
    fp = _fp(tmp_path, CLICK, {"message_id": 4, "button_index": 0})
    with pytest.raises(BrowserUiError):
        asyncio.run(
            runtime._click(
                {"message_id": 4, "button_index": 0},
                request_id="click-1",
                fingerprint=fp,
            )
        )
    assert runner.actions == [("click", 4, 0, None)]
    assert runtime.replay.reservation("click-1") is not None

    second = _runtime_stub(tmp_path, runner)
    with pytest.raises(BrowserUnknownEffect):
        asyncio.run(
            second.execute(
                CLICK, {"message_id": 4, "button_index": 0},
                request_id="click-1", fingerprint=fp,
            )
        )
    assert runner.actions == [("click", 4, 0, None)]


def test_scenario_nested_effect_is_not_rerun_after_restart(tmp_path):
    runner = _FakeSendRunner()
    runtime = _runtime_stub(tmp_path, runner)
    calls = []

    async def fake_scenario(runner_arg, spec):
        calls.append("started")
        raise BrowserUiError("nested click failed")

    import tools.telegram_e2e.browser_gateway as gateway

    original_allowed = gateway.assert_scenario_allowed
    original_run = gateway.run_scenario_spec
    gateway.assert_scenario_allowed = lambda spec: None
    gateway.run_scenario_spec = fake_scenario
    try:
        fp = _fp(tmp_path, SCENARIO, {"spec": {"steps": [{"action": "click"}]}})
        with pytest.raises(BrowserUiError):
            asyncio.run(
                runtime._scenario(
                    {"spec": {"steps": [{"action": "click"}]}},
                    request_id="scenario-1",
                    fingerprint=fp,
                )
            )
        assert calls == ["started"]
        assert runtime.replay.reservation("scenario-1") is not None

        second = _runtime_stub(tmp_path, runner)
        with pytest.raises(BrowserUnknownEffect):
            asyncio.run(
                second.execute(
                    SCENARIO, {"spec": {"steps": [{"action": "click"}]}},
                    request_id="scenario-1", fingerprint=fp,
                )
            )
    finally:
        gateway.assert_scenario_allowed = original_allowed
        gateway.run_scenario_spec = original_run
    assert calls == ["started"]


@pytest.mark.parametrize(
    "op,args",
    [
        (VOTE, {"message_id": 4, "options": [0]}),
        (RETRACT, {"message_id": 4}),
        (CLEANUP, {"ids": [1], "full_wipe": False}),
    ],
)
def test_mutating_entrypoints_refuse_a_reserved_retry(tmp_path, op, args):
    store = BrowserReplayStore(tmp_path / "replay.json")
    fp = _fp(tmp_path, op, args)
    store.reserve(
        "reserved-op", request_signature(op, args), fp, op, {"kind": op}, []
    )
    runtime = _runtime_stub(tmp_path, _FakeSendRunner(), replay=store)
    with pytest.raises(BrowserUnknownEffect):
        asyncio.run(
            runtime.execute(op, args, request_id="reserved-op", fingerprint=fp)
        )


def test_vote_and_cleanup_reserve_before_effect(tmp_path):
    runner = _FakeSendRunner([_record(4, "poll", sender_id=env.TEST_BOT_ID)])
    runtime = _runtime_stub(tmp_path, runner)
    vote_fp = _fp(tmp_path, VOTE, {"message_id": 4, "options": [0]})
    with pytest.raises(BrowserUiError):
        asyncio.run(
            runtime._vote(
                {"message_id": 4, "options": [0]},
                request_id="vote-1", fingerprint=vote_fp,
            )
        )
    assert runtime.replay.reservation("vote-1") is not None

    cleanup_fp = _fp(tmp_path, CLEANUP, {"ids": [1], "full_wipe": False})
    runner.cleanup_raises = True
    second = _runtime_stub(tmp_path, runner)
    with pytest.raises(BrowserUiError):
        asyncio.run(
            second._cleanup(
                {"ids": [1], "full_wipe": False},
                request_id="cleanup-1", fingerprint=cleanup_fp,
            )
        )
    assert second.replay.reservation("cleanup-1") is not None
    assert runner.actions[-1] == ("cleanup", [1], False)


# ---------------------------------------------------------------------------
# R3 — live tabs / conflict
# ---------------------------------------------------------------------------


def test_gateway_client_reuses_caller_request_id_and_generates_otherwise():
    client = GatewayClient(mode="local", tcp_host="127.0.0.1", tcp_port=1)
    captured = []

    def fake_roundtrip(envelope, timeout):
        request = decode_request_line(envelope)
        captured.append(request.request_id)
        return Response(
            ok=True, op=request.op, request_id=request.request_id, result={}
        ).encode()

    client._local_roundtrip = fake_roundtrip
    client.request("send", {"kind": "text", "text": "hi"}, request_id="stable")
    client.request("send", {"kind": "text", "text": "hi"}, request_id="stable")
    client.request("send", {"kind": "text", "text": "hi"})
    client.request("send", {"kind": "text", "text": "hi"})
    assert captured[0] == captured[1] == "stable"
    assert captured[2] != captured[3]


def test_page_reports_parallel_login_conflict_without_false_auth_loss():
    assert detect_tab_conflict("Many logins. So conflict.")
    assert detect_tab_conflict("Telegram [Inactive]")
    assert detect_tab_conflict(["keep only one tab open during login"])
    assert not detect_tab_conflict("Тестовая", "composer is visible")
    runtime = object.__new__(BrowserRuntime)
    runtime._lifecycle = browser_auth.PAGE_LOADING
    runtime._tab_count = 1
    runtime._profile_was_persisted = True
    runtime.last_failure = None
    probe = runtime._tab_conflict_probe("telegram_reported_login_conflict")
    assert probe.lifecycle == browser_auth.TAB_CONFLICT
    assert probe.reason == "tab_conflict"
    assert probe.failure.next_action == "close_extra_telegram_web_tabs"


def test_session_refreshes_live_tab_count_and_dedups_owned_profile():
    class FakePage:
        def __init__(self, url, pages, closes):
            self.url = url
            self._pages = pages
            self._closes = closes

        def on(self, *args, **kwargs):
            return None

        async def close(self):
            self._closes.append(self)
            if self in self._pages:
                self._pages.remove(self)

    attach_pages = []
    attach = object.__new__(BrowserSession)
    attach.target = BrowserTarget(mode="attach")
    attach.adapter = None
    attach._page = None
    attach.tab_count = 0
    attach.tab_conflict = False
    attach._context = SimpleNamespace(pages=attach_pages)
    attach_pages.append(
        FakePage(f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}",
                 attach_pages, [])
    )
    asyncio.run(attach.refresh_telegram_tabs())
    assert (attach.tab_count, attach.tab_conflict) == (1, False)
    attach_pages.append(
        FakePage(f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}",
                 attach_pages, [])
    )
    asyncio.run(attach.refresh_telegram_tabs())
    assert (attach.tab_count, attach.tab_conflict) == (2, True)
    attach_pages.pop()
    asyncio.run(attach.refresh_telegram_tabs())
    assert (attach.tab_count, attach.tab_conflict) == (1, False)

    closes = []
    owned_pages = []
    canonical = FakePage(
        f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}", owned_pages, closes
    )
    duplicate = FakePage(
        f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}", owned_pages, closes
    )
    owned_pages.extend([canonical, duplicate])
    owned = object.__new__(BrowserSession)
    owned.target = BrowserTarget(mode=MODE_PERSISTENT)
    owned.adapter = None
    owned._page = canonical
    owned._context = SimpleNamespace(pages=owned_pages)
    owned.tab_count = 0
    owned.tab_conflict = False
    asyncio.run(owned.refresh_telegram_tabs())
    assert (owned.tab_count, owned.tab_conflict) == (1, False)
    assert closes == [duplicate]
    assert owned._page is canonical


# ---------------------------------------------------------------------------
# R4 — fixed-port ownership without DevToolsActivePort; foreign CDP rejected
# ---------------------------------------------------------------------------


class _ForeignHandler(BaseHTTPRequestHandler):
    seen: list[str] = []

    def do_GET(self):  # noqa: N802
        type(self).seen.append(self.path)
        body = b'{"webSocketDebuggerUrl":"ws://127.0.0.1:1/devtools/browser/x"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return


def test_foreign_cdp_is_rejected_before_any_http_or_tab_access(tmp_path):
    _ForeignHandler.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ForeignHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    dummy = subprocess.Popen(["sleep", "10"])
    try:
        def forbidden(*args, **kwargs):
            raise AssertionError("foreign CDP must not be inspected")

        original = live_viewer._http_json
        live_viewer._http_json = forbidden
        try:
            with pytest.raises(RuntimeError):
                live_viewer._wait_owned_cdp(
                    dummy, tmp_path / "profile", expected_port=port, timeout=0.3
                )
        finally:
            live_viewer._http_json = original
        assert _ForeignHandler.seen == []
    finally:
        dummy.terminate()
        try:
            dummy.wait(timeout=5)
        except Exception:
            dummy.kill()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.skipif(
    os.name != "posix" or not Path("/usr/bin/chromium").exists(),
    reason="requires the isolated Linux Chromium",
)
def test_real_chromium_fixed_port_ownership_without_active_port_file(tmp_path):
    profile = tmp_path / "profile"
    profile.mkdir()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()
    log_path = tmp_path / "chromium.log"
    log = open(log_path, "wb")
    process = subprocess.Popen(
        [
            "/usr/bin/chromium",
            "--headless=new",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--no-default-browser-check",
            "--enable-automation",
            f"--user-data-dir={profile}",
            "--remote-debugging-address=127.0.0.1",
            f"--remote-debugging-port={port}",
            "about:blank",
        ],
        stdout=log,
        stderr=log,
        start_new_session=True,
    )
    try:
        assert live_viewer._wait_owned_cdp(
            process, profile, expected_port=port, timeout=20
        ) == port
        # Fixed-port Chromium does not create this file; ownership came from
        # the child process/open socket instead.
        assert not (profile / "DevToolsActivePort").exists()
    finally:
        log.close()
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        except OSError:
            process.terminate()
        try:
            process.wait(timeout=10)
        except Exception:
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            except Exception:
                pass


def test_viewer_refuses_a_live_profile_owner_and_keeps_stale_recovery(
    tmp_path,
):
    profile = tmp_path / "profile"
    profile.mkdir()
    lock = profile / "SingletonLock"
    os.symlink(f"myhost-{os.getpid()}", lock)
    assert live_viewer._singleton_owner_alive(profile) is True
    live_viewer._clear_stale_profile_lock(profile)
    assert os.path.islink(lock)
    lock.unlink()
    os.symlink("myhost-99999999", lock)
    assert live_viewer._singleton_owner_alive(profile) is False
    live_viewer._clear_stale_profile_lock(profile)
    assert not os.path.lexists(lock)


def test_service_unknown_effect_keeps_reservation_without_false_ack(tmp_path):
    class UnknownRuntime:
        def __init__(self, path):
            self.replay = replay_store_for(path)
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None, fingerprint=None, parts=None):
            self.calls += 1
            self.replay.reserve(
                request_id, signature, fingerprint, op, {"kind": op}, []
            )
            exc = BrowserUiError("post-click read failed")
            exc.unknown_effect = True
            raise exc

        def prune_artifacts(self, hours):
            return {}

    path = tmp_path / "replay.json"
    config = _config(tmp_path, path)
    args = {"message_id": 4, "button_index": 0}
    request = Request(op=CLICK, args=args, request_id="click-unknown")
    runtime = UnknownRuntime(path)
    first = asyncio.run(
        BrowserGatewayService(config, runtime).dispatch_async(request)
    )
    assert first.ok is False
    assert first.error["details"]["reason"] == "unknown_effect"
    assert runtime.replay.reservation("click-unknown") is not None
    assert runtime.replay.completed("click-unknown") is None

    second_runtime = UnknownRuntime(path)
    second = asyncio.run(
        BrowserGatewayService(config, second_runtime).dispatch_async(request)
    )
    assert second.ok is False
    assert second.error["details"]["reason"] == "unknown_effect"
    assert second_runtime.calls == 0


def test_pending_pre_effect_error_is_not_cached_completed(tmp_path):
    class PendingErrorRuntime:
        def __init__(self, path):
            self.replay = replay_store_for(path)
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None, fingerprint=None, parts=None):
            self.calls += 1
            raise BrowserUiError("transport died before the send call")

        def prune_artifacts(self, hours):
            return {}

    path = tmp_path / "replay.json"
    config = _config(tmp_path, path)
    args = {"kind": "text", "text": "x"}
    request = Request(op=SEND, args=args, request_id="pending-error")
    fp = _fp(tmp_path, SEND, args)
    runtime = PendingErrorRuntime(path)
    runtime.replay.reserve(
        "pending-error",
        _sig(SEND, {"kind": "text", "text": "x"}),
        fp,
        "send",
        {"kind": "text", "text": "x", "message_id": None,
         "reply": False, "baseline": 0},
        [],
    )
    first = asyncio.run(
        BrowserGatewayService(config, runtime).dispatch_async(request)
    )
    second = asyncio.run(
        BrowserGatewayService(config, runtime).dispatch_async(request)
    )
    assert first.ok is False and second.ok is False
    assert runtime.calls == 2
    assert runtime.replay.completed("pending-error") is None
    assert runtime.replay.reservation("pending-error") is not None


def test_completed_photo_replays_after_upload_was_consumed(tmp_path):
    class PhotoRuntime:
        def __init__(self, path):
            self.replay = replay_store_for(path)
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None,
                          fingerprint=None, parts=None):
            self.calls += 1
            Path(args["path"]).unlink()  # _send drops the consumed upload
            return {"message_id": 9, "media_kind": "photo"}

        def prune_artifacts(self, hours):
            return {}

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    photo = uploads / "shot.png"
    photo.write_bytes(b"image-bytes")
    path = tmp_path / "replay.json"
    config = _config(tmp_path, path)
    request = Request(
        op=SEND,
        args={"kind": "photo", "path": str(photo)},
        request_id="photo-1",
    )

    async def first_run():
        runtime = PhotoRuntime(path)
        response = await BrowserGatewayService(config, runtime).dispatch_async(
            request
        )
        return runtime, response

    first_runtime, first = asyncio.run(first_run())
    assert first.ok and first_runtime.calls == 1
    assert not photo.exists()

    async def second_run():
        runtime = PhotoRuntime(path)
        response = await BrowserGatewayService(config, runtime).dispatch_async(
            request
        )
        return runtime, response

    runtime, second = asyncio.run(second_run())
    assert runtime.calls == 0
    assert second.result == first.result


def test_completed_photo_rejects_changed_content_at_same_path(tmp_path):
    class PhotoRuntime:
        def __init__(self, path):
            self.replay = replay_store_for(path)
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None,
                          fingerprint=None, parts=None):
            self.calls += 1
            return {"message_id": 9, "media_kind": "photo"}

        def prune_artifacts(self, hours):
            return {}

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    photo = uploads / "shot.png"
    photo.write_bytes(b"first-bytes")
    path = tmp_path / "replay.json"
    config = _config(tmp_path, path)
    request = Request(
        op=SEND,
        args={"kind": "photo", "path": str(photo)},
        request_id="photo-2",
    )
    runtime = PhotoRuntime(path)
    first = asyncio.run(
        BrowserGatewayService(config, runtime).dispatch_async(request)
    )
    assert first.ok
    photo.write_bytes(b"different-bytes")

    second_runtime = PhotoRuntime(path)
    second = asyncio.run(
        BrowserGatewayService(config, second_runtime).dispatch_async(request)
    )
    assert second.ok is False
    assert second.error["details"]["reason"] == "request_id_mismatch"
    assert second_runtime.calls == 0


def test_dynamic_port_ownership_uses_active_port_and_socket(
    tmp_path, monkeypatch
):
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "DevToolsActivePort").write_text(
        "45678\n/devtools/browser/owned\n", encoding="utf-8"
    )
    process = SimpleNamespace(pid=1234, poll=lambda: None)
    monkeypatch.setattr(
        live_viewer,
        "_proc_cmdline",
        lambda pid: [
            f"--user-data-dir={profile}",
            "--remote-debugging-port=0",
        ],
    )
    monkeypatch.setattr(
        live_viewer, "_child_owns_listening_port", lambda pid, port: True
    )
    monkeypatch.setattr(
        live_viewer, "_owned_browser_identity", lambda *args: True
    )
    monkeypatch.setattr(
        live_viewer,
        "_http_json",
        lambda url, **kwargs: {
            "webSocketDebuggerUrl": (
                "ws://127.0.0.1:45678/devtools/browser/owned"
            )
        },
    )
    assert live_viewer._wait_owned_cdp(
        process, profile, expected_port=0, timeout=1
    ) == 45678


def test_two_services_sharing_a_ledger_do_not_execute_twice(tmp_path):
    class Shared:
        def __init__(self):
            self.calls = 0
            self.started = asyncio.Event()
            self.release = asyncio.Event()

    class Runtime:
        def __init__(self, store, shared):
            self.replay = store
            self.shared = shared

        async def execute(self, op, args, *, request_id=None, signature=None,
                          fingerprint=None, parts=None):
            self.shared.calls += 1
            self.shared.started.set()
            await self.shared.release.wait()
            return {"op": op, "request_id": request_id}

        def prune_artifacts(self, hours):
            return {}

    async def scenario():
        path = tmp_path / "replay.json"
        store = replay_store_for(path)
        shared = Shared()
        config = _config(tmp_path, path)
        first_service = BrowserGatewayService(
            config, Runtime(store, shared)
        )
        second_service = BrowserGatewayService(
            config, Runtime(store, shared)
        )
        request = Request(
            op=SEND,
            args={"kind": "text", "text": "shared-ledger"},
            request_id="shared-ledger-id",
        )
        first = asyncio.create_task(first_service.dispatch_async(request))
        await shared.started.wait()
        second = asyncio.create_task(second_service.dispatch_async(request))
        await asyncio.sleep(0)
        shared.release.set()
        return shared, await asyncio.gather(first, second)

    shared, responses = asyncio.run(scenario())
    assert shared.calls == 1
    assert all(response.ok for response in responses)
    assert responses[0].result == responses[1].result


def test_refresh_rebinds_page_and_adapter_after_working_tab_closed(tmp_path):
    class FakePage:
        def __init__(self, url, pages, closes):
            self.url = url
            self._pages = pages
            self._closes = closes
            self.closed = False

        def on(self, *args, **kwargs):
            return None

        async def close(self):
            self.closed = True
            self._closes.append(self)
            if self in self._pages:
                self._pages.remove(self)

    for mode in ("attach", MODE_PERSISTENT):
        pages = []
        closes = []
        working = FakePage(
            f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}", pages, closes
        )
        survivor = FakePage(
            f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}", pages, closes
        )
        pages.extend([working, survivor])
        session = object.__new__(BrowserSession)
        session.target = BrowserTarget(mode=mode)
        session._page = working
        session.adapter = SimpleNamespace(_page=working)
        session._build_adapter = lambda page: SimpleNamespace(_page=page)
        session._context = SimpleNamespace(pages=pages)
        session.tab_count = 2
        session.tab_conflict = False

        # The working tab is closed externally (not by reconcile).
        pages.remove(working)
        working.closed = True
        asyncio.run(session.refresh_telegram_tabs())

        assert session._page is survivor, mode
        assert session.adapter._page is survivor, mode
        assert survivor not in closes, mode
        assert working not in closes, mode
        assert session.tab_count == 1 and session.tab_conflict is False, mode


def test_viewer_startup_failure_cleans_its_own_lock_and_state(
    tmp_path, monkeypatch
):
    lock = tmp_path / "viewer.lock"
    state = tmp_path / "viewer.json"
    profile = tmp_path / "profile"
    monkeypatch.setattr(live_viewer, "VIEWER_LOCK", lock)
    monkeypatch.setattr(live_viewer, "VIEWER_STATE", state)
    monkeypatch.setattr(
        live_viewer, "resolve_browser_profile_dir", lambda _: profile
    )

    def boom(*args, **kwargs):
        raise FileNotFoundError("chromium executable missing")

    monkeypatch.setattr(live_viewer, "_start_chromium", boom)
    args = SimpleNamespace(viewer_port=0, cdp_port=0, profile=str(profile))
    assert live_viewer.serve(args) == 1
    assert not lock.exists()
    assert not state.exists()


def _album_runtime(records, path):
    class AlbumRuntime:
        def __init__(self):
            self.replay = replay_store_for(path)
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None,
                          fingerprint=None, parts=None):
            self.calls += 1
            return {"items": [{"message_id": 1}, {"message_id": 2}]}

        def prune_artifacts(self, hours):
            return {}

    return AlbumRuntime()


def test_completed_album_checks_every_available_part(tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    first = uploads / "first.bin"
    second = uploads / "second.bin"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    path = tmp_path / "replay.json"
    config = _config(tmp_path, path)
    request = Request(
        op=SEND,
        args={"kind": "album", "paths": [str(first), str(second)]},
        request_id="album-1",
    )

    runtime = _album_runtime([], path)
    first_response = asyncio.run(
        BrowserGatewayService(config, runtime).dispatch_async(request)
    )
    assert first_response.ok and runtime.calls == 1

    # First artifact disposed, second unchanged: legitimate replay.
    first.unlink()
    second.write_bytes(b"second")
    replay_runtime = _album_runtime([], path)
    replay = asyncio.run(
        BrowserGatewayService(config, replay_runtime).dispatch_async(request)
    )
    assert replay.ok and replay_runtime.calls == 0

    # First still disposed, second changed: must reject, not replay.
    second.write_bytes(b"second-changed")
    changed_runtime = _album_runtime([], path)
    changed = asyncio.run(
        BrowserGatewayService(config, changed_runtime).dispatch_async(request)
    )
    assert changed.ok is False
    assert changed.error["details"]["reason"] == "request_id_mismatch"
    assert changed_runtime.calls == 0


def test_album_first_part_missing_fails_before_effect(tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    missing = uploads / "missing.bin"
    present = uploads / "present.bin"
    present.write_bytes(b"present")
    path = tmp_path / "replay.json"
    config = _config(tmp_path, path)
    runtime = _album_runtime([], path)
    request = Request(
        op=SEND,
        args={"kind": "album", "paths": [str(missing), str(present)]},
        request_id="album-missing",
    )
    response = asyncio.run(
        BrowserGatewayService(config, runtime).dispatch_async(request)
    )
    assert response.ok is False
    assert runtime.calls == 0


def test_completed_record_without_parts_is_not_replayed(tmp_path):
    store = BrowserReplayStore(tmp_path / "replay.json")
    fp = _fp(tmp_path, SEND, {"kind": "text", "text": "x"})
    store.requests["legacy-parts"] = {
        "state": "completed",
        "signature": _sig(SEND, {"kind": "text", "text": "x"}),
        "fingerprint": fp,
        "op": "send",
        "reservation": None,
        "response": {"ok": True, "op": "send", "request_id": "legacy-parts",
                     "result": {"message_id": 1}},
    }
    runtime = _album_runtime([], tmp_path / "unused.json")
    runtime.replay = store
    service = BrowserGatewayService(_config(tmp_path, tmp_path / "replay.json"), runtime)
    response = asyncio.run(
        service.dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "x"},
                    request_id="legacy-parts")
        )
    )
    assert response.ok is False
    assert response.error["details"]["reason"] == "request_id_unbound"
    assert runtime.calls == 0


def test_corrupt_ledger_fails_closed_and_preserves_the_bad_file(tmp_path):
    path = tmp_path / "replay.json"
    path.write_text("{not-json", encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is False
    assert store.load_error == "malformed"

    runner = _FakeSendRunner()
    runtime = _runtime_stub(tmp_path, runner)
    runtime.replay = store
    with pytest.raises(BrowserReplayUnavailable):
        asyncio.run(
            runtime._send(
                {"kind": "text", "text": "must-not-send"},
                reply=False,
                request_id="corrupt-1",
            )
        )
    assert runner.sent == []
    assert path.read_text(encoding="utf-8") == "{not-json"


def test_untrusted_ledger_shapes_fail_closed_without_overwrite(tmp_path):
    cases = {
        "empty.json": "",
        "object.json": "{}",
        "schema.json": '{"version":99,"requests":{}}',
        "list.json": "[1,2,3]",
    }
    for name, body in cases.items():
        path = tmp_path / name
        path.write_text(body, encoding="utf-8")
        store = BrowserReplayStore(path)
        assert store.available is False, name
        with pytest.raises(BrowserReplayUnavailable):
            store.reserve("r", "sig", "fp", "send", {"kind": "text"})
        assert path.read_text(encoding="utf-8") == body, name


def test_valid_empty_v2_store_and_fresh_missing_store_are_usable(tmp_path):
    valid = tmp_path / "valid.json"
    valid.write_text('{"version":2,"requests":{}}', encoding="utf-8")
    store = BrowserReplayStore(valid)
    assert store.available is True
    store.reserve("r", "sig", "fp", "send", {"kind": "text"}, [])
    assert store.reservation("r") is not None

    fresh = BrowserReplayStore(tmp_path / "fresh.json")
    assert fresh.available is True
    fresh.reserve("f", "sig", "fp", "send", {"kind": "text"}, [])
    assert (tmp_path / "fresh.json").exists()


def test_read_error_marks_the_ledger_unavailable(tmp_path, monkeypatch):
    path = tmp_path / "replay.json"
    path.write_text('{"version":2,"requests":{}}', encoding="utf-8")
    original = Path.read_text

    def reader(self, *args, **kwargs):
        if self == path:
            raise PermissionError("unreadable")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", reader)
    store = BrowserReplayStore(path)
    assert store.available is False
    assert store.load_error == "unreadable"


def test_transient_save_failure_does_not_block_a_later_reservation(tmp_path):
    path = tmp_path / "replay.json"
    store = BrowserReplayStore(path)
    original = BrowserReplayStore._save
    store._save = lambda: False
    meta = {"kind": "text", "text": "x", "message_id": None,
            "reply": False, "baseline": 0}
    sig = _sig(SEND, {"kind": "text", "text": "x"})
    fp = _fp(tmp_path, SEND, {"kind": "text", "text": "x"})
    with pytest.raises(BrowserReservationError):
        store.reserve("first", sig, fp, "send", meta, [])
    assert store.available is True
    store._save = original.__get__(store, BrowserReplayStore)
    store.reserve("second", sig, fp, "send", meta, [])
    assert store.reservation("second") is not None
    reloaded = BrowserReplayStore(path)
    assert reloaded.available is True
    assert reloaded.reservation("second") is not None


def test_service_refuses_corrupt_ledger_before_dispatch(tmp_path):
    path = tmp_path / "replay.json"
    path.write_text("{corrupt", encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is False

    class Runtime:
        def __init__(self):
            self.replay = store
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None,
                          fingerprint=None, parts=None):
            self.calls += 1
            return {"message_id": 1}

        def prune_artifacts(self, hours):
            return {}

    runtime = Runtime()
    service = BrowserGatewayService(_config(tmp_path, path), runtime)
    response = asyncio.run(
        service.dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "x"},
                    request_id="corrupt-service")
        )
    )
    assert response.ok is False
    assert response.error["details"]["reason"] == "ledger_unavailable"
    assert runtime.calls == 0
    assert path.read_text(encoding="utf-8") == "{corrupt"


def test_actual_adapter_reply_target_survives_to_gateway_reconciliation(
    tmp_path,
):
    parsed = parse_dom_messages([
        {"id": 7, "own": True, "text": "ok", "media": "text", "replyTo": 42}
    ])
    producer = object.__new__(BrowserRunner)
    producer.chat_id = env.TEST_CHAT_ID
    record = producer._record(parsed[0])
    assert record.raw["replyTo"] == 42
    assert record.raw["out"] is True
    assert record.chat_id == env.TEST_CHAT_ID

    runtime = _runtime_stub(tmp_path, _FakeSendRunner([record]))
    fp = _fp(tmp_path, REPLY, {"kind": "text", "text": "ok", "message_id": 42})
    runtime.replay.reserve(
        "adapter-reply",
        _sig(REPLY, {"kind": "text", "text": "ok", "message_id": 42}),
        fp,
        "reply",
        {"kind": "text", "text": "ok", "message_id": 42,
         "reply": True, "baseline": 0},
        [],
    )
    result = asyncio.run(
        runtime._send(
            {"kind": "text", "text": "ok", "message_id": 42},
            reply=True,
            request_id="adapter-reply",
        )
    )
    assert result["message_id"] == 7
    assert runtime._runner.sent == []


def test_adapter_reply_proof_rejects_wrong_nonreply_and_ambiguous(tmp_path):
    cases = [
        (43, "wrong reply target"),
        (None, "non-reply"),
    ]
    for reply_to, label in cases:
        parsed = parse_dom_messages([
            {"id": 8, "own": True, "text": "ok", "media": "text",
             "replyTo": reply_to}
        ])
        producer = object.__new__(BrowserRunner)
        producer.chat_id = env.TEST_CHAT_ID
        record = producer._record(parsed[0])
        runtime = _runtime_stub(tmp_path / label.replace(" ", "-"),
                                _FakeSendRunner([record]))
        fp = _fp(tmp_path, REPLY, {"kind": "text", "text": "ok",
                                   "message_id": 42})
        runtime.replay.reserve(
            "adapter-bad",
            _sig(REPLY, {"kind": "text", "text": "ok", "message_id": 42}),
            fp,
            "reply",
            {"kind": "text", "text": "ok", "message_id": 42,
             "reply": True, "baseline": 0},
            [],
        )
        with pytest.raises(BrowserUnknownEffect):
            asyncio.run(
                runtime._send(
                    {"kind": "text", "text": "ok", "message_id": 42},
                    reply=True,
                    request_id="adapter-bad",
                )
            )
        assert runtime._runner.sent == []

    first = parse_dom_messages([
        {"id": 8, "own": True, "text": "ok", "media": "text", "replyTo": 42}
    ])[0]
    second = parse_dom_messages([
        {"id": 9, "own": True, "text": "ok", "media": "text", "replyTo": 42}
    ])[0]
    producer = object.__new__(BrowserRunner)
    producer.chat_id = env.TEST_CHAT_ID
    runner = _FakeSendRunner([producer._record(first), producer._record(second)])
    runtime = _runtime_stub(tmp_path / "ambiguous", runner)
    fp = _fp(tmp_path, REPLY, {"kind": "text", "text": "ok", "message_id": 42})
    runtime.replay.reserve(
        "adapter-ambiguous",
        _sig(REPLY, {"kind": "text", "text": "ok", "message_id": 42}),
        fp,
        "reply",
        {"kind": "text", "text": "ok", "message_id": 42,
         "reply": True, "baseline": 0},
        [],
    )
    with pytest.raises(BrowserUnknownEffect):
        asyncio.run(
            runtime._send(
                {"kind": "text", "text": "ok", "message_id": 42},
                reply=True,
                request_id="adapter-ambiguous",
            )
        )
    assert runner.sent == []


def test_ensure_session_rebinds_live_survivor_before_closing_context(tmp_path):
    survivor = object()
    adapter = SimpleNamespace(_page=survivor)

    class Session:
        def __init__(self, revives):
            self.revives = revives
            self.adapter = adapter
            self._page = object()
            self.refresh_calls = 0

        def is_alive(self):
            return self._page is survivor

        async def refresh_telegram_tabs(self):
            self.refresh_calls += 1
            if self.revives:
                self._page = survivor

    class Runner:
        def __init__(self):
            self.page = object()

    runtime = object.__new__(BrowserRuntime)
    runtime._runner = Runner()
    runtime._session = Session(revives=True)
    runtime.close = _counting_async("close")
    runtime._open = _counting_async("open")
    asyncio.run(runtime.ensure_session())
    assert runtime.close.calls == 0
    assert runtime._open.calls == 0
    assert runtime._runner.page is adapter
    assert runtime._session.refresh_calls == 1

    runtime = object.__new__(BrowserRuntime)
    runtime._runner = Runner()
    runtime._session = Session(revives=False)
    runtime.close = _counting_async("close")
    runtime._open = _counting_async("open")
    asyncio.run(runtime.ensure_session())
    assert runtime.close.calls == 1
    assert runtime._open.calls == 1


def _counting_async(label):
    async def call(*args, **kwargs):
        call.calls += 1
        return None

    call.calls = 0
    call.label = label
    return call


def test_ensure_session_real_chromium_keeps_live_survivor(tmp_path):
    playwright_api = pytest.importorskip("playwright.async_api")
    from tools.telegram_e2e.telegram_web import chat_url

    async def scenario():
        profile = tmp_path / "profile"
        async with playwright_api.async_playwright() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                user_data_dir=str(profile),
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            try:
                canonical = chat_url(env.TEST_CHAT_ID, "a")
                html = (
                    "<html><head><title>Тестовая</title></head><body>"
                    "<div class='ChatInfo'><span class='peer-title'>Тестовая"
                    "</span></div>"
                    "<div id='editable-message-text' contenteditable='true'>"
                    "</div></body></html>"
                )

                async def fulfill(route):
                    await route.fulfill(
                        status=200,
                        content_type="text/html; charset=utf-8",
                        body=html,
                    )

                first = context.pages[0] if context.pages else await context.new_page()
                await first.route("**/*", fulfill)
                await first.goto(canonical)
                survivor = await context.new_page()
                await survivor.route("**/*", fulfill)
                await survivor.goto(canonical)

                session = object.__new__(BrowserSession)
                session.target = BrowserTarget(
                    mode=MODE_PERSISTENT, profile_dir=profile
                )
                session._playwright = None
                session._browser = None
                session._context = context
                session._page = first
                session._owned_context = False
                session._owned_page = False
                session._console_lines = []
                session.persistence = "persisted"
                session.timeout_ms = 5000
                session.tab_count = 2
                session.tab_conflict = False
                session.adapter = session._build_adapter(first)

                runner = BrowserRunner(session.adapter, env.TEST_CHAT_ID)
                runtime = object.__new__(BrowserRuntime)
                runtime._runner = runner
                runtime._session = session
                runtime.close = _counting_async("close")
                runtime._open = _counting_async("open")

                await first.close()
                await runtime.ensure_session()

                assert runtime.close.calls == 0
                assert runtime._open.calls == 0
                assert not survivor.is_closed()
                assert survivor in context.pages
                assert session._page is survivor
                assert session.adapter._page is survivor
                assert runner.page._page is survivor
            finally:
                await context.close()

    asyncio.run(scenario())


def test_stale_marker_does_not_approve_a_foreign_fixed_port(tmp_path):
    _ForeignHandler.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ForeignHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "DevToolsActivePort").write_text(
        f"{port}\n/devtools/browser/x\n", encoding="utf-8"
    )
    dummy = subprocess.Popen(["sleep", "10"])
    try:
        with pytest.raises(RuntimeError):
            live_viewer._wait_owned_cdp(
                dummy, profile, expected_port=port, timeout=0.4
            )
        # The stale marker must not trigger even a version probe on the
        # unrelated listener before current-launch ownership is proven.
        assert _ForeignHandler.seen == []
    finally:
        dummy.terminate()
        try:
            dummy.wait(timeout=5)
        except Exception:
            dummy.kill()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.skipif(
    os.name != "posix" or not Path("/usr/bin/chromium").exists(),
    reason="requires the isolated Linux Chromium",
)
def test_real_chromium_port_zero_fresh_ownership(tmp_path):
    profile = tmp_path / "profile"
    profile.mkdir()
    log_path = tmp_path / "chromium.log"
    log = open(log_path, "wb")
    process = subprocess.Popen(
        [
            "/usr/bin/chromium",
            "--headless=new",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--no-default-browser-check",
            "--enable-automation",
            f"--user-data-dir={profile}",
            "--remote-debugging-address=127.0.0.1",
            "--remote-debugging-port=0",
            "about:blank",
        ],
        stdout=log,
        stderr=log,
        start_new_session=True,
    )
    try:
        # Wait for the child to write its own marker and own the socket.
        port = live_viewer._wait_owned_cdp(
            process, profile, expected_port=0, timeout=20
        )
        marker = live_viewer._read_devtools_active_port(profile)
        assert port > 0
        assert marker is not None
        assert marker[0] == port
    finally:
        log.close()
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        except OSError:
            process.terminate()
        try:
            process.wait(timeout=10)
        except Exception:
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            except Exception:
                pass


def test_viewer_rejects_occupied_fixed_cdp_without_adopting_it(
    tmp_path, monkeypatch
):
    class BusyHandler(BaseHTTPRequestHandler):
        counts = {"version": 0, "list": 0, "new": 0}

        def do_GET(self):  # noqa: N802
            if self.path.startswith("/json/version"):
                type(self).counts["version"] += 1
                body = b'{"webSocketDebuggerUrl":"ws://127.0.0.1:1/devtools/browser/foreign"}'
            elif self.path.startswith("/json/list"):
                type(self).counts["list"] += 1
                body = b"[]"
            else:
                body = b"{}"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_PUT(self):  # noqa: N802
            if self.path.startswith("/json/new"):
                type(self).counts["new"] += 1
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            return

    BusyHandler.counts = {"version": 0, "list": 0, "new": 0}
    foreign = ThreadingHTTPServer(("127.0.0.1", 0), BusyHandler)
    foreign_port = foreign.server_address[1]
    thread = threading.Thread(target=foreign.serve_forever, daemon=True)
    thread.start()
    profile = tmp_path / "profile"
    viewer_port = 0
    lock = tmp_path / "viewer.lock"
    state = tmp_path / "viewer.json"
    monkeypatch.setattr(live_viewer, "VIEWER_LOCK", lock)
    monkeypatch.setattr(live_viewer, "VIEWER_STATE", state)
    monkeypatch.setattr(
        live_viewer, "resolve_browser_profile_dir", lambda _: profile
    )
    monkeypatch.setattr(live_viewer, "chat_url", lambda *a, **k: "about:blank")
    real_wait = live_viewer._wait_owned_cdp
    monkeypatch.setattr(
        live_viewer,
        "_wait_owned_cdp",
        lambda process, prof, port, timeout=20: real_wait(
            process, prof, port, timeout=2
        ),
    )
    args = SimpleNamespace(
        viewer_port=viewer_port, cdp_port=foreign_port, profile=str(profile)
    )
    try:
        assert live_viewer.serve(args) == 1
        assert BusyHandler.counts["list"] == 0
        assert BusyHandler.counts["new"] == 0
        assert not lock.exists()
        assert not state.exists()
    finally:
        foreign.shutdown()
        foreign.server_close()
        thread.join(timeout=5)


_FIXTURE_31DF = (
    Path(__file__).resolve().parents[1]
    / "evidence/telegram-resilience-r5/31df-produced-ledger.json"
)


def _copy_31df_fixture(tmp_path):
    import shutil

    target = tmp_path / "31df-ledger.json"
    shutil.copyfile(_FIXTURE_31DF, target)
    return target


def test_31df_v2_text_completed_replays_without_parts(tmp_path):
    fixture = _copy_31df_fixture(tmp_path)
    store = BrowserReplayStore(fixture)
    assert store.available is True
    assert store.completed("completed-text")["parts"] == []

    class Runtime:
        def __init__(self):
            self.replay = store
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None,
                          fingerprint=None, parts=None):
            self.calls += 1
            return {"message_id": 99}

        def prune_artifacts(self, hours):
            return {}

    runtime = Runtime()
    service = BrowserGatewayService(_config(tmp_path, fixture), runtime)
    response = asyncio.run(
        service.dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "completed-text"},
                    request_id="completed-text")
        )
    )
    assert response.ok is True
    assert response.result["message_id"] == 1
    assert runtime.calls == 0


def test_31df_v2_text_and_reply_reserved_recover_without_resend(tmp_path):
    fixture = _copy_31df_fixture(tmp_path)
    store = BrowserReplayStore(fixture)
    assert store.available is True
    assert store.reservation("reserved-text")["parts"] == []
    assert store.reservation("reserved-reply")["parts"] == []

    runner = _FakeSendRunner([
        _record(1, "completed-text"),
        _record(2, "reserved-text"),
        _record(3, "reserved-reply", reply_to=42),
    ])
    runtime = _runtime_stub(tmp_path, runner)
    runtime.replay = store

    text_result = asyncio.run(
        runtime._send(
            {"kind": "text", "text": "reserved-text"},
            reply=False,
            request_id="reserved-text",
        )
    )
    assert text_result["message_id"] == 2
    reply_result = asyncio.run(
        runtime._send(
            {"kind": "text", "text": "reserved-reply", "message_id": 42},
            reply=True,
            request_id="reserved-reply",
        )
    )
    assert reply_result["message_id"] == 3
    assert runner.sent == []


def test_31df_v2_media_without_parts_is_unbound_not_replayed(tmp_path):
    path = tmp_path / "replay.json"
    payload = {
        "version": 2,
        "requests": {
            "old-photo": {
                "state": "completed",
                "signature": _sig(SEND, {"kind": "photo", "path": "/gone.jpg"}),
                "fingerprint": "fp",
                "op": "send",
                "reservation": {"kind": "photo", "path": "/gone.jpg"},
                "response": {"ok": True, "op": "send",
                             "request_id": "old-photo",
                             "result": {"message_id": 5}},
            }
        },
    }
    path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is True
    assert store.completed("old-photo").get("parts") is None

    class Runtime:
        def __init__(self):
            self.replay = store
            self.calls = 0

        async def execute(self, op, args, **kwargs):
            self.calls += 1
            return {"message_id": 99}

        def prune_artifacts(self, hours):
            return {}

    runtime = Runtime()
    service = BrowserGatewayService(_config(tmp_path, path), runtime)
    response = asyncio.run(
        service.dispatch_async(
            Request(op=SEND, args={"kind": "photo", "path": "/gone.jpg"},
                    request_id="old-photo")
        )
    )
    assert response.ok is False
    assert response.error["details"]["reason"] == "request_id_unbound"
    assert runtime.calls == 0


@pytest.mark.parametrize(
    "mutation",
    [
        "null_entry",
        "invalid_state",
        "parts_null",
        "missing_signature",
        "response_missing",
    ],
)
def test_invalid_v2_record_blocks_the_entire_ledger(tmp_path, mutation):
    valid = {
        "state": "completed",
        "signature": "sig",
        "fingerprint": "fp",
        "op": "send",
        "parts": [],
        "reservation": {"kind": "text", "text": "ok", "baseline": 0,
                        "message_id": None, "reply": False},
        "response": {"ok": True, "op": "send", "request_id": "ok",
                     "result": {"message_id": 1}},
    }
    record = dict(valid)
    if mutation == "null_entry":
        record = None
    elif mutation == "invalid_state":
        record["state"] = "bogus"
    elif mutation == "parts_null":
        record["parts"] = None
    elif mutation == "missing_signature":
        record.pop("signature")
    elif mutation == "response_missing":
        record.pop("response")
    path = tmp_path / f"{mutation}.json"
    body = __import__("json").dumps(
        {"version": 2, "requests": {"used-id": record}}
    )
    path.write_text(body, encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is False, mutation
    with pytest.raises(BrowserReplayUnavailable):
        store.reserve("new", "sig", "fp", "send", {"kind": "text"}, [])
    assert path.read_text(encoding="utf-8") == body


def test_v2_text_missing_parts_is_compatible_but_parts_null_is_not(
    tmp_path,
):
    text_record = {
        "state": "completed",
        "signature": _sig(SEND, {"kind": "text", "text": "old"}),
        "fingerprint": "fp",
        "op": "send",
        "reservation": {"kind": "text", "text": "old", "baseline": 0,
                        "message_id": None, "reply": False},
        "response": {"ok": True, "op": "send", "request_id": "text",
                     "result": {"message_id": 1}},
    }
    good = tmp_path / "good.json"
    good.write_text(__import__("json").dumps(
        {"version": 2, "requests": {"text": text_record}}
    ), encoding="utf-8")
    assert BrowserReplayStore(good).available is True
    assert BrowserReplayStore(good).completed("text")["parts"] == []

    bad_record = dict(text_record)
    bad_record["parts"] = None
    bad = tmp_path / "bad.json"
    bad.write_text(__import__("json").dumps(
        {"version": 2, "requests": {"text": bad_record}}
    ), encoding="utf-8")
    assert BrowserReplayStore(bad).available is False


def test_legacy_media_without_parts_survives_a_ledger_round_trip(tmp_path):
    path = tmp_path / "replay.json"
    payload = {
        "version": 2,
        "requests": {
            "old-photo": {
                "state": "completed",
                "signature": _sig(SEND, {"kind": "photo", "path": "/gone.jpg"}),
                "fingerprint": "fp",
                "op": "send",
                "reservation": {"kind": "photo", "path": "/gone.jpg"},
                "response": {"ok": True, "op": "send",
                             "request_id": "old-photo",
                             "result": {"message_id": 5}},
            }
        },
    }
    path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is True
    assert "parts" not in store.completed("old-photo")
    store.reserve(
        "new-text",
        _sig(SEND, {"kind": "text", "text": "new"}),
        _fp(tmp_path, SEND, {"kind": "text", "text": "new"}),
        "send",
        {"kind": "text", "text": "new", "baseline": 0,
         "message_id": None, "reply": False},
        [],
    )
    reloaded = BrowserReplayStore(path)
    assert reloaded.available is True
    assert "parts" not in reloaded.completed("old-photo")
    assert reloaded.reservation("new-text")["parts"] == []


_V1_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "evidence/telegram-resilience-r6/775cabb-v1-ledger.json"
)


def test_v1_migration_roundtrip_keeps_new_requests_usable(tmp_path):
    import shutil

    fixture = tmp_path / "v1-ledger.json"
    shutil.copyfile(_V1_FIXTURE, fixture)
    store = BrowserReplayStore(fixture)
    assert store.available is True
    assert store.completed("v1-completed")["binding"] == "legacy_unbound"
    assert store.reservation("v1-reserved")["binding"] == "legacy_unbound"
    assert store.completed("v1-completed").get("parts") is None

    class Runtime:
        def __init__(self):
            self.replay = store
            self.calls = 0

        async def execute(self, op, args, *, request_id=None, signature=None,
                          fingerprint=None, parts=None):
            self.calls += 1
            return {"message_id": 99}

        def prune_artifacts(self, hours):
            return {}

    runtime = Runtime()
    service = BrowserGatewayService(_config(tmp_path, fixture), runtime)
    old = asyncio.run(
        service.dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "v1-completed"},
                    request_id="v1-completed")
        )
    )
    assert old.ok is False
    assert old.error["details"]["reason"] == "request_id_unbound"
    assert runtime.calls == 0

    runner = _FakeSendRunner()
    reserved_runtime = _runtime_stub(tmp_path, runner)
    reserved_runtime.replay = store
    with pytest.raises(BrowserUnknownEffect):
        asyncio.run(
            reserved_runtime._send(
                {"kind": "text", "text": "v1-reserved"},
                reply=False,
                request_id="v1-reserved",
            )
        )
    assert runner.sent == []

    # A fresh valid request in the same ledger completes, is saved and is
    # usable after a fresh reload; old ids stay unknown/no-repeat.
    new_runtime = Runtime()
    new_service = BrowserGatewayService(_config(tmp_path, fixture), new_runtime)
    new_response = asyncio.run(
        new_service.dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "new-valid"},
                    request_id="new-valid")
        )
    )
    assert new_response.ok is True

    reloaded = BrowserReplayStore(fixture)
    assert reloaded.available is True
    assert reloaded.completed("new-valid")["parts"] == []
    assert reloaded.completed("v1-completed")["binding"] == "legacy_unbound"

    replay_runtime = Runtime()
    replay_runtime.replay = reloaded
    replay = asyncio.run(
        BrowserGatewayService(_config(tmp_path, fixture), replay_runtime)
        .dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "new-valid"},
                    request_id="new-valid")
        )
    )
    assert replay.ok is True
    assert replay_runtime.calls == 0

    old_again = asyncio.run(
        BrowserGatewayService(_config(tmp_path, fixture), Runtime())
        .dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "v1-completed"},
                    request_id="v1-completed")
        )
    )
    assert old_again.ok is False
    assert old_again.error["details"]["reason"] == "request_id_unbound"


def test_already_v2_migrated_null_binding_shape_is_accepted(tmp_path):
    path = tmp_path / "migrated-v2.json"
    payload = {
        "version": 2,
        "requests": {
            "old-null": {
                "state": "completed",
                "signature": None,
                "fingerprint": None,
                "op": "send",
                "parts": None,
                "reservation": None,
                "response": {"ok": True, "op": "send",
                             "request_id": "old-null",
                             "result": {"message_id": 1}},
            },
            "new-valid": {
                "state": "completed",
                "signature": "sig",
                "fingerprint": "fp",
                "op": "send",
                "parts": [],
                "reservation": None,
                "response": {"ok": True, "op": "send",
                             "request_id": "new-valid",
                             "result": {"message_id": 2}},
            },
        },
    }
    path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is True
    assert store.completed("old-null")["binding"] == "legacy_unbound"
    assert "parts" not in store.completed("new-valid") or (
        store.completed("new-valid")["parts"] == []
    )


def test_v2_text_reservation_missing_baseline_is_corruption(tmp_path):
    args = {"kind": "text", "text": "x"}
    path = tmp_path / "missing-baseline.json"
    payload = {
        "version": 2,
        "requests": {
            "old-id": {
                "state": "reserved",
                "signature": _sig(SEND, args),
                "fingerprint": "fp",
                "op": "send",
                "parts": [],
                "reservation": {"kind": "text", "text": "x",
                                "message_id": None, "reply": False},
                "response": None,
            }
        },
    }
    body = __import__("json").dumps(payload)
    path.write_text(body, encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is False
    assert store.load_error == "invalid_reservation"

    class Runtime:
        def __init__(self):
            self.replay = store
            self.calls = 0

        async def execute(self, op, args, **kwargs):
            self.calls += 1
            return {"message_id": 1}

        def prune_artifacts(self, hours):
            return {}

    runtime = Runtime()
    response = asyncio.run(
        BrowserGatewayService(_config(tmp_path, path), runtime).dispatch_async(
            Request(op=SEND, args=args, request_id="old-id")
        )
    )
    assert response.ok is False
    assert response.error["details"]["reason"] == "ledger_unavailable"
    assert runtime.calls == 0
    assert path.read_text(encoding="utf-8") == body


def test_missing_baseline_is_not_manufactured_as_zero(tmp_path):
    runtime = _runtime_stub(tmp_path, _FakeSendRunner())
    record = {
        "state": "reserved",
        "op": "send",
        "reservation": {"kind": "text", "text": "x",
                        "message_id": None, "reply": False},
    }
    with pytest.raises(BrowserUnknownEffect):
        asyncio.run(runtime._resolve_pending_text_send(record, "id"))


_FAKE_ATTACH_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "evidence/telegram-resilience-r6/31df-fake-attachment-ledger.json"
)


def test_31df_text_with_attachment_shape_is_unbound_not_text_only(tmp_path):
    import shutil

    path = tmp_path / "fake-attach.json"
    shutil.copyfile(_FAKE_ATTACH_FIXTURE, path)
    store = BrowserReplayStore(path)
    assert store.available is True
    record = store.completed("fake-attach")
    assert record.get("parts") is None

    class Runtime:
        def __init__(self):
            self.replay = store
            self.calls = 0

        async def execute(self, op, args, **kwargs):
            self.calls += 1
            return {"message_id": 99}

        def prune_artifacts(self, hours):
            return {}

    runtime = Runtime()
    response = asyncio.run(
        BrowserGatewayService(_config(tmp_path, path), runtime).dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "fake-text"},
                    request_id="fake-attach")
        )
    )
    assert response.ok is False
    assert response.error["details"]["reason"] == "request_id_unbound"
    assert runtime.calls == 0
    assert response.result is None

    # Even an explicit empty parts list must not erase the attachment-shaped
    # reservation into a text-only replay.
    record = store.completed("fake-attach")
    record["parts"] = []
    store.requests["fake-attach"] = record
    assert store._save()
    reloaded = BrowserReplayStore(path)
    assert reloaded.available is True
    assert reloaded.completed("fake-attach").get("parts") is None


_MISSING_BASELINE_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "evidence/telegram-resilience-r6/31df-reserved-missing-baseline.json"
)


def test_actual_31df_reserved_missing_baseline_fails_closed(tmp_path):
    import shutil

    path = tmp_path / "missing-baseline.json"
    shutil.copyfile(_MISSING_BASELINE_FIXTURE, path)
    original = path.read_bytes()
    store = BrowserReplayStore(path)
    assert store.available is False
    assert store.load_error == "invalid_reservation"
    assert path.read_bytes() == original

    class Runtime:
        def __init__(self):
            self.replay = store
            self.calls = 0

        async def execute(self, op, args, **kwargs):
            self.calls += 1
            return {"message_id": 1}

        def prune_artifacts(self, hours):
            return {}

    runtime = Runtime()
    response = asyncio.run(
        BrowserGatewayService(_config(tmp_path, path), runtime).dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "reserved-text"},
                    request_id="reserved-text")
        )
    )
    assert response.ok is False
    assert response.error["details"]["reason"] == "ledger_unavailable"
    assert runtime.calls == 0
    assert path.read_bytes() == original


class _UnknownReplyRunner(_FakeSendRunner):
    async def reply_to(self, message_id, text=None, photo=None, caption=None):
        self.sent.append(("reply", message_id, text))
        raise BrowserUiError("post-reply read failed")


def test_reserved_reply_binds_target_and_rejects_ordinary_same_text(tmp_path):
    runner = _UnknownReplyRunner()
    runtime = _runtime_stub(tmp_path, runner)
    args = {"kind": "text", "text": "ok", "message_id": 42}
    with pytest.raises(BrowserUiError):
        asyncio.run(
            runtime._send(args, reply=True, request_id="reply-bind")
        )
    record = runtime.replay.reservation("reply-bind")
    assert record["op"] == "send"
    assert record["reservation"]["reply"] is True
    assert record["reservation"]["message_id"] == 42
    assert isinstance(record["reservation"]["baseline"], int)

    reloaded = BrowserReplayStore(tmp_path / "replay.json")
    assert reloaded.available is True
    ordinary = _FakeSendRunner([_record(1, "ok", reply_to=None)])
    runtime2 = _runtime_stub(tmp_path, ordinary, replay=reloaded)
    with pytest.raises(BrowserUnknownEffect):
        asyncio.run(runtime2._send(args, reply=True, request_id="reply-bind"))
    assert ordinary.sent == []

    correct = _FakeSendRunner([_record(7, "ok", reply_to=42)])
    runtime3 = _runtime_stub(tmp_path, correct, replay=reloaded)
    result = asyncio.run(
        runtime3._send(args, reply=True, request_id="reply-bind")
    )
    assert result["message_id"] == 7
    assert correct.sent == []

    wrong = _runtime_stub(tmp_path, _FakeSendRunner(), replay=reloaded)
    with pytest.raises(ProtocolError):
        asyncio.run(
            wrong._send(
                {"kind": "text", "text": "ok", "message_id": 43},
                reply=True,
                request_id="reply-bind",
            )
        )


def test_reserved_reply_missing_target_is_corrupt(tmp_path):
    runner = _UnknownReplyRunner()
    runtime = _runtime_stub(tmp_path, runner)
    with pytest.raises(BrowserUiError):
        asyncio.run(
            runtime._send(
                {"kind": "text", "text": "ok", "message_id": 42},
                reply=True,
                request_id="reply-missing",
            )
        )
    path = tmp_path / "replay.json"
    data = __import__("json").loads(path.read_text(encoding="utf-8"))
    data["requests"]["reply-missing"]["reservation"].pop("message_id", None)
    body = __import__("json").dumps(data)
    path.write_text(body, encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is False
    assert store.load_error == "invalid_reservation"
    assert path.read_text(encoding="utf-8") == body


@pytest.mark.parametrize("kind", ["photo", "album"])
def test_media_reservation_save_failure_preserves_inputs_then_retries(
    tmp_path, kind
):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    if kind == "photo":
        media = uploads / "photo.jpg"
        media.write_bytes(b"photo-bytes")
        args = {"kind": "photo", "path": str(media)}
    else:
        first = uploads / "a.bin"
        second = uploads / "b.bin"
        first.write_bytes(b"a")
        second.write_bytes(b"b")
        media = [first, second]
        args = {"kind": "album", "paths": [str(first), str(second)]}
    path = tmp_path / "replay.json"
    store = BrowserReplayStore(path)
    runner = _FakeSendRunner()
    runtime = _runtime_stub(tmp_path, runner, replay=store)
    service = BrowserGatewayService(_config(tmp_path, path), runtime)
    original_save = store._save
    calls = {"n": 0}

    def flaky_save():
        calls["n"] += 1
        if calls["n"] == 1:
            return False
        return original_save()

    store._save = flaky_save
    request = Request(op=SEND, args=args, request_id=f"media-{kind}")
    first = asyncio.run(service.dispatch_async(request))
    assert first.ok is False
    assert first.error["details"]["reason"] == "reservation_failed"
    assert runner.sent == []
    if kind == "photo":
        assert media.exists()
    else:
        assert all(item.exists() for item in media)

    store._save = original_save
    runtime2 = _runtime_stub(tmp_path, runner, replay=store)
    service2 = BrowserGatewayService(_config(tmp_path, path), runtime2)
    second = asyncio.run(service2.dispatch_async(request))
    assert second.ok is True
    assert len(runner.sent) == 1
    if kind == "photo":
        assert not media.exists()
    else:
        assert all(not item.exists() for item in media)

    reloaded = BrowserReplayStore(path)
    assert reloaded.available is True
    assert reloaded.completed(f"media-{kind}") is not None
    replay_runner = _FakeSendRunner()
    replay_runtime = _runtime_stub(tmp_path, replay_runner, replay=reloaded)
    replay = asyncio.run(
        BrowserGatewayService(_config(tmp_path, path), replay_runtime)
        .dispatch_async(request)
    )
    assert replay.ok is True
    assert replay_runner.sent == []


def test_reserved_reply_changed_well_typed_target_is_corrupt(tmp_path):
    runner = _UnknownReplyRunner()
    runtime = _runtime_stub(tmp_path, runner)
    with pytest.raises(BrowserUiError):
        asyncio.run(
            runtime._send(
                {"kind": "text", "text": "ok", "message_id": 42},
                reply=True,
                request_id="reply-target",
            )
        )
    path = tmp_path / "replay.json"
    data = __import__("json").loads(path.read_text(encoding="utf-8"))
    data["requests"]["reply-target"]["reservation"]["message_id"] = 43
    body = __import__("json").dumps(data)
    path.write_text(body, encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is False
    assert store.load_error == "invalid_binding"
    assert path.read_text(encoding="utf-8") == body


def test_cleanup_last_signature_replays_with_resolved_ids(tmp_path):
    path = tmp_path / "replay.json"
    store = BrowserReplayStore(path)
    runner = _FakeSendRunner()
    runner.own_ids = [1, 2, 3]
    runtime = _runtime_stub(tmp_path, runner, replay=store)
    service = BrowserGatewayService(_config(tmp_path, path), runtime)
    request = Request(op=CLEANUP, args={"last": 3}, request_id="cleanup-last")
    first = asyncio.run(service.dispatch_async(request))
    assert first.ok is True
    record = store.completed("cleanup-last")
    assert record["reservation"]["ids"] == [1, 2, 3]
    assert record["reservation"]["request_args"] == {"last": 3}
    assert len(runner.actions) == 1

    good_runner = _FakeSendRunner()
    good_runtime = _runtime_stub(tmp_path, good_runner, replay=store)
    good_service = BrowserGatewayService(_config(tmp_path, path), good_runtime)
    good = asyncio.run(
        good_service.dispatch_async(
            Request(op=SEND, args={"kind": "text", "text": "good"},
                    request_id="good-id")
        )
    )
    assert good.ok is True

    fresh = BrowserReplayStore(path)
    assert fresh.available is True
    assert fresh.completed("good-id") is not None
    replay_runner = _FakeSendRunner()
    replay_runtime = _runtime_stub(tmp_path, replay_runner, replay=fresh)
    replay = asyncio.run(
        BrowserGatewayService(_config(tmp_path, path), replay_runtime)
        .dispatch_async(request)
    )
    assert replay.ok is True
    assert replay.result == first.result
    assert replay_runner.actions == []


def test_cleanup_ids_and_empty_last_resolved_positive(tmp_path):
    path = tmp_path / "replay.json"
    store = BrowserReplayStore(path)
    runner = _FakeSendRunner()
    runtime = _runtime_stub(tmp_path, runner, replay=store)
    service = BrowserGatewayService(_config(tmp_path, path), runtime)
    ids_request = Request(
        op=CLEANUP, args={"ids": [1, 2, 3], "full_wipe": False},
        request_id="cleanup-ids",
    )
    assert asyncio.run(service.dispatch_async(ids_request)).ok is True
    assert store.completed("cleanup-ids")["reservation"]["request_args"] == {
        "ids": [1, 2, 3], "full_wipe": False,
    }

    runner.own_ids = []
    empty_last = Request(op=CLEANUP, args={"last": 3},
                         request_id="cleanup-empty-last")
    assert asyncio.run(service.dispatch_async(empty_last)).ok is True
    assert store.completed("cleanup-empty-last")["reservation"]["ids"] == []


def test_cleanup_different_request_still_mismatches(tmp_path):
    path = tmp_path / "replay.json"
    store = BrowserReplayStore(path)
    runner = _FakeSendRunner()
    runner.own_ids = [1, 2, 3]
    runtime = _runtime_stub(tmp_path, runner, replay=store)
    service = BrowserGatewayService(_config(tmp_path, path), runtime)
    first = Request(op=CLEANUP, args={"last": 3}, request_id="cleanup-diff")
    assert asyncio.run(service.dispatch_async(first)).ok is True
    second = Request(op=CLEANUP, args={"last": 4}, request_id="cleanup-diff")
    response = asyncio.run(service.dispatch_async(second))
    assert response.ok is False
    assert response.error["details"]["reason"] == "request_id_mismatch"


def test_cleanup_malformed_request_args_preserves_bytes(tmp_path):
    path = tmp_path / "replay.json"
    payload = {
        "version": 2,
        "requests": {
            "bad-cleanup": {
                "state": "completed",
                "signature": _sig(CLEANUP, {"last": 3}),
                "fingerprint": "fp",
                "op": "cleanup",
                "parts": [],
                "reservation": {
                    "ids": [1, 2, 3], "last": 3, "full_wipe": False,
                    "request_args": {"last": 3, "ids": [1, 2, 3]},
                },
                "response": {"ok": True, "op": "cleanup",
                             "request_id": "bad-cleanup",
                             "result": {"deleted": [1, 2, 3]}},
            }
        },
    }
    body = __import__("json").dumps(payload)
    path.write_text(body, encoding="utf-8")
    store = BrowserReplayStore(path)
    assert store.available is False
    assert path.read_text(encoding="utf-8") == body
