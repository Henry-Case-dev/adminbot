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
from types import SimpleNamespace

from tools.telegram_e2e import live_viewer
from tools.telegram_e2e.browser import BrowserSession, BrowserTarget, MODE_PERSISTENT
from tools.telegram_e2e.browser_gateway import (
    BrowserGatewayConfig,
    BrowserGatewayService,
    BrowserReplayStore,
    BrowserRuntime,
)
from tools.telegram_e2e.errors import BrowserUiError, BrowserUnknownEffect
from tools.telegram_e2e.gateway_client import GatewayClient
from tools.telegram_e2e.protocol import (
    REPLY,
    SEND,
    Request,
    Response,
    decode_request_line,
)
from tools.telegram_e2e.runner import MessageRecord
from tools.telegram_e2e.telegram_web import detect_tab_conflict


class _FakeSendRunner:
    def __init__(self, records=None):
        self.records = list(records or [])
        self.sent: list[tuple] = []

    async def get_messages(self, limit: int = 50):
        return list(self.records)

    def _next_record(self, text: str) -> MessageRecord:
        next_id = max([r.message_id or 0 for r in self.records] + [0]) + 1
        record = MessageRecord(
            message_id=next_id,
            date=None,
            media_kind="text",
            text=text,
            sender_id=None,
            chat_id=env.TEST_CHAT_ID,
            raw={"out": True},
        )
        self.records.append(record)
        return record

    async def send_text(self, text, reply_to=None):
        self.sent.append(("text", text, reply_to))
        return self._next_record(text)

    async def reply_to(self, message_id, text=None, photo=None, caption=None):
        self.sent.append(("reply", message_id, text))
        return self._next_record(text or "")


def _runtime_stub(tmp_path, runner: _FakeSendRunner) -> BrowserRuntime:
    runtime = object.__new__(BrowserRuntime)
    runtime.replay = BrowserReplayStore(tmp_path / "replay.json")
    runtime._runner = runner

    async def ensure_ready(*, require_identity):
        return runner, None

    async def require_bot_target(*args, **kwargs):
        return None

    runtime._ensure_ready = ensure_ready
    runtime._require_bot_target = require_bot_target
    runtime._record = lambda value: (
        value.as_dict() if isinstance(value, MessageRecord) else value
    )
    return runtime


def test_send_text_branch_records_pending_and_does_not_touch_missing_runtime(
    tmp_path,
):
    """R1: the real text send branch must not reference a nonexistent runtime."""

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
    pending = runtime.replay.pending("req-1")
    assert pending == {
        "kind": "text",
        "text": "привет",
        "message_id": None,
        "reply": False,
        "baseline": 0,
    }


def test_concurrent_same_request_id_executes_once(tmp_path):
    """R2: the second check inside the serialization lock prevents a duplicate."""

    class CountingRuntime:
        def __init__(self, path):
            self.replay = BrowserReplayStore(path)
            self.calls = 0
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def execute(self, op, args, *, request_id=None):
            self.calls += 1
            self.started.set()
            await self.release.wait()
            return {"op": op, "request_id": request_id}

        def prune_artifacts(self, hours):
            return {}

    async def scenario():
        runtime = CountingRuntime(tmp_path / "replay.json")
        config = BrowserGatewayConfig(
            profile_dir=tmp_path / "profile",
            uploads_dir=tmp_path / "uploads",
            screenshots_dir=tmp_path / "screens",
            lock_path=tmp_path / "runner.lock",
            replay_path=tmp_path / "replay.json",
        )
        service = BrowserGatewayService(config, runtime)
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


def test_completed_response_survives_runner_restart(tmp_path):
    """R2: the replay cache is durable, not memory-only."""

    class ImmediateRuntime:
        def __init__(self, path):
            self.replay = BrowserReplayStore(path)
            self.calls = 0

        async def execute(self, op, args, *, request_id=None):
            self.calls += 1
            return {"op": op, "request_id": request_id, "text": args.get("text")}

        def prune_artifacts(self, hours):
            return {}

    path = tmp_path / "replay.json"
    config = BrowserGatewayConfig(
        profile_dir=tmp_path / "profile",
        uploads_dir=tmp_path / "uploads",
        screenshots_dir=tmp_path / "screens",
        lock_path=tmp_path / "runner.lock",
        replay_path=path,
    )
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
        response = await BrowserGatewayService(config, runtime).dispatch_async(
            request
        )
        return runtime, response

    runtime, second = asyncio.run(second_run())
    assert runtime.calls == 0
    assert second.result == first.result


def test_pending_uncertain_send_reconciles_or_refuses_to_resend(tmp_path):
    """R2: an unknown effect is reconciled; it is never blindly resent."""

    found_runner = _FakeSendRunner(
        [MessageRecord(1, None, "text", "hi", None, env.TEST_CHAT_ID,
                       raw={"out": True})]
    )
    found_runtime = _runtime_stub(tmp_path, found_runner)
    found_runtime.replay.set_pending(
        "pending-found", {"kind": "text", "text": "hi", "baseline": 0}
    )
    result = asyncio.run(
        found_runtime._send(
            {"kind": "text", "text": "hi"},
            reply=False,
            request_id="pending-found",
        )
    )
    assert result["message_id"] == 1
    assert found_runner.sent == []

    missing_runner = _FakeSendRunner()
    missing_runtime = _runtime_stub(tmp_path / "missing", missing_runner)
    missing_runtime.replay.set_pending(
        "pending-missing", {"kind": "text", "text": "hi", "baseline": 0}
    )
    with pytest.raises(BrowserUnknownEffect):
        asyncio.run(
            missing_runtime._send(
                {"kind": "text", "text": "hi"},
                reply=False,
                request_id="pending-missing",
            )
        )
    assert missing_runner.sent == []


def test_two_independent_requests_with_identical_text_both_send(tmp_path):
    """R2: only the same logical request id is treated as a retry."""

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


def test_unknown_effect_failure_is_not_cached_as_completed(tmp_path):
    """R2: a send with an unobserved effect keeps its pending marker."""

    class UnknownRuntime:
        def __init__(self, path):
            self.replay = BrowserReplayStore(path)
            self.calls = 0

        async def execute(self, op, args, *, request_id=None):
            self.calls += 1
            self.replay.set_pending(
                request_id, {"kind": "text", "text": "x", "baseline": 0}
            )
            exc = BrowserUiError("composer read failed")
            exc.unknown_effect = True
            raise exc

        def prune_artifacts(self, hours):
            return {}

    path = tmp_path / "replay.json"
    config = BrowserGatewayConfig(
        profile_dir=tmp_path / "profile",
        uploads_dir=tmp_path / "uploads",
        screenshots_dir=tmp_path / "screens",
        lock_path=tmp_path / "runner.lock",
        replay_path=path,
    )
    runtime = UnknownRuntime(path)
    request = Request(
        op=SEND,
        args={"kind": "text", "text": "x"},
        request_id="unknown-request",
    )
    response = asyncio.run(
        BrowserGatewayService(config, runtime).dispatch_async(request)
    )

    assert response.ok is False
    assert response.error["details"]["reason"] == "unknown_effect"
    assert runtime.replay.pending("unknown-request") is not None
    assert runtime.replay.completed("unknown-request") is None


def test_gateway_client_reuses_caller_request_id_and_generates_otherwise():
    """R2: the caller gets a stable logical request id/retry contract."""

    client = GatewayClient(mode="local", tcp_host="127.0.0.1", tcp_port=1)
    captured: list[str] = []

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
    assert all(captured)


def test_page_reports_parallel_login_conflict_without_false_auth_loss():
    """R3: Telegram's own [Inactive]/Many-logins text is a tab conflict."""

    assert detect_tab_conflict("Many logins. So conflict.")
    assert detect_tab_conflict("Telegram [Inactive]")
    assert detect_tab_conflict(["keep only one tab open during login"])
    assert not detect_tab_conflict("Тестовая", "composer is visible")
    # A visible composer wins over a stale notice in the probe.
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
    """R3: tab state is recomputed on probe, not frozen at session creation."""

    class FakePage:
        def __init__(self, url, pages, closes):
            self.url = url
            self._pages = pages
            self._closes = closes

        async def close(self):
            self._closes.append(self)
            if self in self._pages:
                self._pages.remove(self)

    attach_pages: list = []
    attach = object.__new__(BrowserSession)
    attach.target = BrowserTarget(mode="attach")
    attach.adapter = None
    attach._page = None
    attach.tab_count = 0
    attach.tab_conflict = False
    attach._context = SimpleNamespace(pages=attach_pages)
    attach_pages.append(
        FakePage(
            f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}",
            attach_pages,
            [],
        )
    )
    asyncio.run(attach.refresh_telegram_tabs())
    assert (attach.tab_count, attach.tab_conflict) == (1, False)

    attach_pages.append(
        FakePage(
            f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}",
            attach_pages,
            [],
        )
    )
    asyncio.run(attach.refresh_telegram_tabs())
    assert (attach.tab_count, attach.tab_conflict) == (2, True)

    attach_pages.pop()
    asyncio.run(attach.refresh_telegram_tabs())
    assert (attach.tab_count, attach.tab_conflict) == (1, False)

    closes: list = []
    owned_pages: list = []
    canonical = FakePage(
        f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}",
        owned_pages,
        closes,
    )
    duplicate = FakePage(
        f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}",
        owned_pages,
        closes,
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


def test_live_viewer_refuses_foreign_cdp_before_creating_tabs(tmp_path):
    """R4: only a DevTools endpoint written by the launched child is used."""

    class AliveProcess:
        def poll(self):
            return None

    profile = tmp_path / "profile"
    profile.mkdir()

    def forbidden(*args, **kwargs):
        raise AssertionError("a foreign CDP endpoint must not be inspected")

    original_http = live_viewer._http_json
    live_viewer._http_json = forbidden
    try:
        with pytest.raises(RuntimeError):
            live_viewer._wait_owned_cdp(
                AliveProcess(), profile, expected_port=9222, timeout=0.15
            )
    finally:
        live_viewer._http_json = original_http

    (profile / "DevToolsActivePort").write_text(
        "9222\n/devtools/browser/owned\n", encoding="utf-8"
    )
    assert live_viewer._read_devtools_active_port(profile) == (
        9222,
        "/devtools/browser/owned",
    )

    seen: list[str] = []

    def owned_http(url, **kwargs):
        seen.append(url)
        return {
            "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser/owned"
        }

    live_viewer._http_json = owned_http
    try:
        assert live_viewer._wait_owned_cdp(
            AliveProcess(), profile, expected_port=9222, timeout=0.5
        ) == 9222
    finally:
        live_viewer._http_json = original_http
    assert any("/json/version" in url for url in seen)

    live_viewer._http_json = lambda url, **kwargs: {
        "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser/foreign"
    }
    try:
        with pytest.raises(RuntimeError):
            live_viewer._wait_owned_cdp(
                AliveProcess(), profile, expected_port=9222, timeout=0.3
            )
    finally:
        live_viewer._http_json = original_http


def test_pending_send_failure_is_not_cached_as_completed(tmp_path):
    """R2: a retry after a pending send must still reconcile, not replay an error."""

    class PendingErrorRuntime:
        def __init__(self, path):
            self.replay = BrowserReplayStore(path)
            self.calls = 0

        async def execute(self, op, args, *, request_id=None):
            self.calls += 1
            raise BrowserUiError("transport died before the send call")

        def prune_artifacts(self, hours):
            return {}

    path = tmp_path / "replay.json"
    config = BrowserGatewayConfig(
        profile_dir=tmp_path / "profile",
        uploads_dir=tmp_path / "uploads",
        screenshots_dir=tmp_path / "screens",
        lock_path=tmp_path / "runner.lock",
        replay_path=path,
    )
    runtime = PendingErrorRuntime(path)
    runtime.replay.set_pending(
        "pending-error", {"kind": "text", "text": "x", "baseline": 0}
    )
    request = Request(
        op=SEND,
        args={"kind": "text", "text": "x"},
        request_id="pending-error",
    )

    async def scenario():
        service = BrowserGatewayService(config, runtime)
        first = await service.dispatch_async(request)
        second = await service.dispatch_async(request)
        return first, second

    first, second = asyncio.run(scenario())
    assert first.ok is False and second.ok is False
    assert runtime.calls == 2
    assert runtime.replay.completed("pending-error") is None
    assert runtime.replay.pending("pending-error") is not None


def test_viewer_refuses_a_live_profile_owner_and_keeps_stale_recovery(tmp_path):
    """R4: never start over a live Chromium or remove its runtime files."""

    import os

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
